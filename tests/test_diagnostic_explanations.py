import json

import pytest

from backend import diagnostic_explanations, diagnostics, main
from backend.diagnostic_result import Finding
from test_diagnostics import make_request


def test_explain_uses_the_shown_snapshot_and_selected_model(monkeypatch):
    calls = []

    def cpu():
        calls.append("cpu")
        return Finding("Sampled CPU usage.", {"Busy %": 95, "Idle %": 5}, "attention")

    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setitem(diagnostics.CHECKS, "cpu", diagnostics.Check(21, "CPU", cpu))

    async def explain(prompt, instructions, *, response_format):
        reading = json.loads(prompt)
        assert reading["reading"]["details"] == {"Busy %": 95, "Idle %": 5}
        assert reading["check"] == "CPU"
        assert main.requested_model.get() == "qwen3:1.7b"
        assert response_format["properties"]["next_check"]["enum"] == ["processes", "memory", None]
        return json.dumps({
            "interpretation": "CPU utilization was high at the time of the check.",
            "possible_cause": "One or more programs may be using CPU heavily.",
            "next_check": "processes",
        })

    monkeypatch.setattr(main, "ask_ollama", explain)
    reading = make_request("POST", "/diagnostics/run", json={"check": "cpu"}).raise_for_status().json()
    response = make_request("POST", "/diagnostics/explain",
                            json={"snapshot": reading["snapshot"], "model": "qwen3:1.7b"}).raise_for_status()
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["next_check"] == "Processes"
    assert "high" in response.json()["interpretation"]
    assert calls == ["cpu"]
    assert main.requested_model.get() is None


@pytest.mark.parametrize("options", [
    {"peer": "192.0.2.10"},
    {"host": "other.example"},
    {"headers": {"origin": "http://other.example"}},
])
def test_explain_preserves_the_local_only_boundary(options):
    response = make_request("POST", "/diagnostics/explain", json={"snapshot": "placeholder"}, **options)
    assert response.status_code == 403


def test_explain_rejects_expired_or_altered_snapshots(monkeypatch):
    monkeypatch.setattr(diagnostic_explanations.time, "time", lambda: 1000)
    snapshot = diagnostic_explanations.sign_finding("cpu", Finding("A sample", {"Busy %": 12}))
    changed = ("A" if snapshot[0] != "A" else "B") + snapshot[1:]
    assert make_request("POST", "/diagnostics/explain", json={"snapshot": changed}).status_code == 409
    monkeypatch.setattr(diagnostic_explanations.time, "time", lambda: 1000 + diagnostic_explanations.SNAPSHOT_LIFETIME)
    assert make_request("POST", "/diagnostics/explain", json={"snapshot": snapshot}).status_code == 409


def test_explain_filters_an_unknown_next_check_and_handles_invalid_model_output(monkeypatch):
    snapshot = diagnostic_explanations.sign_finding("ports", Finding("Checked TCP.", {"TCP 8000": "No visible listener"}))
    replies = iter((
        '{"possible_cause":"A speculative cause.", "next_check":"stop-server"}',
        'Invalid JSON',
    ))

    async def explain(prompt, instructions, *, response_format):
        return next(replies)

    monkeypatch.setattr(main, "ask_ollama", explain)
    response = make_request("POST", "/diagnostics/explain", json={"snapshot": snapshot}).raise_for_status()
    assert response.json()["next_check"] is None
    assert response.json()["possible_cause"] is None
    assert response.json()["interpretation"] == "No process was visible listening on TCP 8000."
    assert make_request("POST", "/diagnostics/explain", json={"snapshot": snapshot}).status_code == 502


def test_explain_retries_incomplete_model_text(monkeypatch):
    snapshot = diagnostic_explanations.sign_finding("cpu", Finding(
        "Measured current CPU usage.", {"Busy %": 95}, "attention",
    ))
    calls = []

    async def explain(prompt, instructions, *, response_format):
        calls.append(instructions)
        text = "One or two short sentences explaining the reading." if len(calls) == 1 else (
            "CPU usage reached 95% during the check."
        )
        return json.dumps({"interpretation": text, "possible_cause": None, "next_check": "processes"})

    monkeypatch.setattr(main, "ask_ollama", explain)
    response = make_request("POST", "/diagnostics/explain", json={"snapshot": snapshot}).raise_for_status()
    assert "95%" in response.json()["interpretation"]
    assert len(calls) == 2


@pytest.mark.parametrize("cause", [
    "null",
    "Windows reported 9.4% RAM available at the time of the check. Available memory was low.",
])
def test_windows_memory_shows_available_ram_and_filters_repeated_advice(monkeypatch, cause):
    snapshot = diagnostic_explanations.sign_finding("memory", Finding(
        "Read available RAM.", {"Available %": 9.4, "Available RAM (GiB)": 0.75}, "attention",
    ))

    async def explain(prompt, instructions, *, response_format):
        assert "interpretation" not in response_format["properties"]
        assert "9.4% RAM available" in json.loads(prompt)["verified_interpretation"]
        return json.dumps({"possible_cause": cause, "next_check": "processes"})

    monkeypatch.setattr(main, "ask_ollama", explain)
    result = make_request("POST", "/diagnostics/explain", json={"snapshot":snapshot}).raise_for_status().json()
    assert result == {
        "interpretation": "Windows reported 9.4% RAM available at the time of the check. Available memory was low.",
        "possible_cause": None,
        "next_check": "Processes",
    }


@pytest.mark.parametrize(("check", "finding", "text"), [
    ("git", Finding("Checked Git.", {"Branch": "Detached HEAD", "Commit": "bef5f07",
                                    "Index lock present": True}, "attention"),
     "Current commit bef5f07."),
    ("database", Finding("The IT Support SQLite index could not be read.", status="unavailable"),
     "The IT Support SQLite index could not be read."),
    ("python", Finding("Checked Python.", {"Version": "3.12.7", "Virtual environment": False,
                                            "Direct requirements checked": 2, "Missing packages": 0,
                                            "Packages outside required versions": 1,
                                            "Requirements not checked": 0}, "attention"),
     "Python 3.12.7 is serving the app without an active virtual environment."),
    ("processes", Finding("Sampled visible processes.", {
        "fixture (PID 51)": "91.7% CPU, 0.1% RAM", "fixture 2 (PID 52)": "17.5% CPU, 0.3% RAM",
    }), "fixture (PID 51), measured at 91.7% CPU, 0.1% RAM."),
    ("node", Finding("Checked Node.js tooling.", {
        "node": "v20.20.2", "npm": "10.8.2", "Missing direct runtime packages": 1,
        "Example missing runtime packages": "fixture", "npm lockfile": "Unreadable or invalid",
    }, "attention"), "Missing direct runtime packages (1) include fixture."),
])
def test_explanations_preserve_measured_facts(monkeypatch, check, finding, text):
    snapshot = diagnostic_explanations.sign_finding(check, finding)

    async def explain(prompt, instructions, *, response_format):
        assert "interpretation" not in response_format["properties"]
        assert response_format["properties"]["possible_cause"] == {"type": "null"}
        assert text in json.loads(prompt)["verified_interpretation"]
        return json.dumps({"possible_cause": "The disk is full.", "next_check": None})

    monkeypatch.setattr(main, "ask_ollama", explain)
    result = make_request("POST", "/diagnostics/explain", json={"snapshot": snapshot}).raise_for_status().json()
    assert text in result["interpretation"]
    assert result["possible_cause"] is None
    if check == "git":
        assert "An index lock exists." in result["interpretation"]
    if check == "python":
        assert "1 had version mismatches." in result["interpretation"]
    if check == "processes":
        assert "A single sample cannot establish a fault." in result["interpretation"]
    if check == "node":
        assert "The npm lockfile could not be read or validated." in result["interpretation"]
