import json
import socket
import subprocess
import sys

import pytest

from backend import diagnostic_explanations, diagnostics, resolution
from backend.diagnostic_result import Finding
from backend.network_diagnostics import NetworkStage, STAGE
from test_diagnostics import make_request
from test_network_diagnostics import macos


def post(path, **payload):
    return make_request("POST", f"/resolution/{path}", json=payload)


@pytest.mark.parametrize("system, stage, first_step, publisher", [
    ("Darwin", NetworkStage.LINK, "Check the connection", "Apple Support"),
    ("Windows", NetworkStage.LINK, "Check the connection", "Microsoft Support"),
    ("Darwin", NetworkStage.ADDRESS, "Check the connection", "Apple Support"),
    ("Windows", NetworkStage.ROUTE, "Check the gateway settings", "Microsoft Support"),
    ("Darwin", NetworkStage.DNS, "Review DNS settings", "Apple Support"),
    ("Windows", NetworkStage.DNS, "Review DNS settings", "Microsoft Support"),
    ("Darwin", NetworkStage.HTTPS, "Check the affected service", "Apple Support"),
])
def test_plan_ranks_cited_steps_from_signed_network_reading(monkeypatch, system, stage, first_step, publisher):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: system)

    def unexpected_rerun(*args):
        pytest.fail("A diagnostic handoff should reuse the measured result")

    monkeypatch.setattr(diagnostics, "connectivity", unexpected_rerun)
    finding = Finding("Observed a connection issue.", {STAGE: stage, "DNS lookup": "Not requested"}, "attention")
    snapshot = diagnostic_explanations.sign_finding("connectivity", finding)
    response = post("plan", snapshot=snapshot).raise_for_status()
    assert response.headers["Cache-Control"] == "no-store"
    result = response.json()
    assert result["snapshot"] == snapshot
    assert result["assessment"]["stage"] == stage
    assert result["assessment"]["possible_cause"]
    assert result["assessment"]["confidence"] == "Failure observed. Cause unconfirmed."
    assert result["steps"][0]["title"] == first_step
    assert all(step["source"]["title"].startswith(publisher) for step in result["steps"])
    assert all(step["source"]["url"].startswith("https://support.") for step in result["steps"])
    assert "contact your IT support" in result["escalation"]


def test_direct_plan_collects_locally_without_identifiers(macos, monkeypatch):
    def unexpected_probe():
        pytest.fail("An external connection must be opted in")

    monkeypatch.setattr(diagnostics, "macos_dns_answers", unexpected_probe)
    result = post("plan").raise_for_status().json()
    assert result["assessment"]["stage"] == NetworkStage.LOCAL
    assert result["assessment"]["evidence"]["DNS lookup"] == "Not requested"
    assert [step["title"] for step in result["steps"]] == ["Test DNS and HTTPS", "Check the affected site or app"]
    assert result["assessment"]["possible_cause"] is None
    assert result["escalation"] is None
    snapshot = diagnostic_explanations.read_finding(result["snapshot"])
    combined = json.dumps([result, snapshot])
    assert all(value not in combined for value in ["192.0.2.", "2001:db8:", "02:11:22:", "en0", "local_details"])


def test_successful_external_probe_suggests_a_check_for_the_affected_service():
    finding = Finding("Example.com responded.", {STAGE: NetworkStage.COMPLETE})
    snapshot = diagnostic_explanations.sign_finding("connectivity", finding)
    result = post("plan", snapshot=snapshot).raise_for_status().json()
    assert result["assessment"]["possible_cause"] is None
    assert [step["title"] for step in result["steps"]] == ["Check the affected site or app"]


def test_site_report_survives_verification_until_user_confirms_recovery(monkeypatch):
    probe = Finding("Comparison site returned HTTP 200.", {STAGE: NetworkStage.COMPLETE})
    monkeypatch.setattr(resolution, "measure", lambda *_: probe)
    report = post("plan", check="connectivity", probe_internet=True,
                  site_issue=True, affected_site="portal.example.org").raise_for_status().json()
    assert report["assessment"]["status"] == "attention"
    assert "portal.example.org" in report["escalation"]
    assert "example.com passed" in report["escalation"]
    assert post("plan", check="connectivity", affected_site="https://portal.example.org/").status_code == 422
    assert post("plan", check="cpu", affected_site="portal.example.org").status_code == 422
    for opened, expected in ((None, "inconclusive"), (False, "needs_attention"), (True, "reported_resolved")):
        result = post("verify", snapshot=report["snapshot"], probe_internet=True,
                      site_opened=opened).raise_for_status().json()
        assert result["state"] == expected
        assert bool(result["latest"]["escalation"]) == (opened is not True)


@pytest.mark.parametrize("before_stage, after, probe, expected", [
    (NetworkStage.ADDRESS, Finding("Local route present.", {STAGE: NetworkStage.LOCAL}), False, "local_verified"),
    (NetworkStage.DNS, Finding("Local route present.", {STAGE: NetworkStage.LOCAL}), False, "inconclusive"),
    (NetworkStage.HTTPS, Finding("DNS and HTTPS passed.", {STAGE: NetworkStage.COMPLETE}), True, "verified"),
    (NetworkStage.DNS, Finding("No HTTPS response.", {STAGE: NetworkStage.HTTPS}, "attention"), True, "needs_attention"),
    (NetworkStage.LINK, Finding("Timed out.", status="unavailable"), False, "inconclusive"),
])
def test_verification_collects_new_evidence(monkeypatch, before_stage, after, probe, expected):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    probes = []

    def connectivity(probe_internet):
        probes.append(probe_internet)
        return after, {"Adapter MAC": "02:11:22:33:44:55"}

    monkeypatch.setattr(diagnostics, "connectivity", connectivity)
    snapshot = diagnostic_explanations.sign_finding(
        "connectivity", Finding("Original failure.", {STAGE: before_stage}, "attention"),
    )
    response = post("verify", snapshot=snapshot, probe_internet=probe).raise_for_status()
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["state"] == expected
    assert response.json()["before"] == "Original failure."
    assert response.json()["after"] == after.summary
    assert "02:11" not in response.text
    assert probes == [probe]


def test_unavailable_measurements_do_not_generate_speculative_fixes(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")

    def timed_out(probe):
        raise subprocess.TimeoutExpired("network command", 5)

    monkeypatch.setattr(diagnostics, "connectivity", timed_out)
    result = post("plan").raise_for_status().json()
    assert result["assessment"]["stage"] == NetworkStage.UNAVAILABLE
    assert result["assessment"]["confidence"] == "Inconclusive"
    assert result["assessment"]["possible_cause"] is None
    assert [step["title"] for step in result["steps"]] == ["Retry the measurement"]
    assert result["escalation"]


@pytest.mark.parametrize("path", ["plan", "verify"])
def test_only_current_local_connectivity_snapshots_are_accepted(monkeypatch, path):
    assert post(path, snapshot="edited.token").status_code == 409
    mixed = diagnostic_explanations.sign_finding("unknown", Finding("Checked an unlisted tool."))
    assert post(path, snapshot=mixed).status_code == 422

    current = diagnostic_explanations.time.time()
    monkeypatch.setattr(diagnostic_explanations.time, "time", lambda: current)
    snapshot = diagnostic_explanations.sign_finding("connectivity", Finding("Measured."))
    monkeypatch.setattr(diagnostic_explanations.time, "time",
                        lambda: current + diagnostic_explanations.SNAPSHOT_LIFETIME + 1)
    assert post(path, snapshot=snapshot).status_code == 409


@pytest.mark.parametrize("options", [{"host": "remote.example"}, {"peer": "192.0.2.10"},
                                     {"headers": {"origin": "http://remote.example"}}])
@pytest.mark.parametrize("path", ["plan", "verify"])
def test_resolution_only_accepts_local_requests(path, options):
    response = make_request("POST", f"/resolution/{path}", json={"snapshot": "placeholder"}, **options)
    assert response.status_code == 403


@pytest.mark.parametrize("path, body", [
    ("plan", {"probe_internet": "yes"}),
    ("plan", {"target": "example.net"}),
    ("plan", {"snapshot": "placeholder", "probe_internet": True}),
    ("verify", {"snapshot": "placeholder", "command": "reboot"}),
])
def test_request_rejects_controls_other_than_the_fixed_diagnostics(path, body):
    assert post(path, **body).status_code == 422


def test_workflow_catalog_exposes_supported_issues_and_clear_symptoms():
    response = make_request("GET", "/resolution/workflows").raise_for_status()
    assert response.headers["Cache-Control"] == "no-store"
    assert [(item["id"], len(item["symptoms"])) for item in response.json()["workflows"]] == [
        ("vpn", 3), ("printer", 3), ("password", 3), ("software", 3),
    ]


@pytest.mark.parametrize("workflow, symptom, verify_phrase", [
    ("vpn", "cannot-connect", "work resource"),
    ("vpn", "sign-in", "work resource"),
    ("vpn", "resource", "work resource"),
    ("printer", "offline", "test page"),
    ("printer", "queue", "test page"),
    ("printer", "missing", "test page"),
    ("password", "forgot", "usual sign-in page"),
    ("password", "verification", "usual sign-in page"),
    ("password", "locked", "usual sign-in page"),
    ("software", "missing", "launch the app"),
    ("software", "failed", "launch the app"),
    ("software", "blocked", "launch the app"),
])
def test_each_guide_has_ranked_steps_and_verification(macos, workflow, symptom, verify_phrase):
    response = post("guide", workflow=workflow, symptom=symptom).raise_for_status()
    assert response.headers["Cache-Control"] == "no-store"
    result = response.json()
    assessment = result["assessment"]
    assert assessment["summary"] == assessment["evidence"]["Reported symptom"]
    assert assessment["confidence"] == "Reported symptom. Cause unconfirmed."
    assert assessment["possible_cause"] and len(result["steps"]) >= 2
    assert len(set(step["title"] for step in result["steps"])) == len(result["steps"])
    assert any(step.get("source", {}).get("url", "").startswith("https://") for step in result["steps"])
    assert verify_phrase in result["verification"]
    assert result["escalation"]
    assert "snapshot" not in result


@pytest.mark.parametrize("workflow, symptom", [("vpn", "cannot-connect"), ("printer", "offline")])
def test_network_measurement_prioritizes_the_dependency_without_exposing_addresses(monkeypatch, workflow, symptom):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Windows")

    def connectivity(probe):
        assert not probe
        return Finding("No usable local route.", {STAGE: NetworkStage.ROUTE}, "attention"), {
            "Private address": "192.0.2.22", "Adapter MAC": "02:11:22:33:44:55",
        }

    monkeypatch.setattr(diagnostics, "connectivity", connectivity)
    response = post("guide", workflow=workflow, symptom=symptom).raise_for_status()
    result = response.json()
    assert result["steps"][0]["title"] == "Check the local network first"
    assert "https://support.microsoft.com" in result["steps"][1]["source"]["url"]
    assert result["assessment"]["evidence"]["Wi-Fi & Internet check"] == "No usable local route."
    assert "192.0.2.22" not in response.text and "02:11:22" not in response.text


@pytest.mark.parametrize("status, free, first_step", [
    ("attention", 3.25, "Compare available space with the app requirements"),
    ("ok", 75.0, "Review the installer message"),
])
def test_installation_guide_uses_disk_evidence_to_rank_steps(monkeypatch, status, free, first_step):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setitem(diagnostics.CHECKS, "disk", diagnostics.Check(
        23, "Disk space", lambda: Finding("Measured the project volume.", {"Available (GiB)": free}, status),
    ))
    result = post("guide", workflow="software", symptom="failed").raise_for_status().json()
    assert result["assessment"]["evidence"]["Free space on IT Support volume (GiB)"] == free
    assert result["assessment"]["confidence"] == "Reported symptom. Cause unconfirmed."
    assert result["steps"][0]["title"] == first_step


def test_password_guide_uses_only_the_reported_symptom(monkeypatch):
    def unexpected_reading(*args):
        pytest.fail("Account recovery uses the official provider and does not query it from the app")

    monkeypatch.setattr(diagnostics, "collect_reading", unexpected_reading)
    result = post("guide", workflow="password", symptom="forgot").raise_for_status().json()
    assert result["assessment"]["evidence"] == {"Reported symptom": "I forgot my work or school password"}


@pytest.mark.parametrize("workflow, symptom", [
    ("vpn", "resource"), ("printer", "queue"), ("password", "locked"), ("software", "blocked"),
])
def test_manual_verification_and_escalation(workflow, symptom):
    succeeded = post("outcome", workflow=workflow, symptom=symptom, outcome="worked").raise_for_status()
    assert succeeded.json()["state"] == "reported_resolved"
    assert succeeded.json()["escalation"] is None
    assert succeeded.headers["Cache-Control"] == "no-store"
    failed = post("outcome", workflow=workflow, symptom=symptom, outcome="still-failing").raise_for_status().json()
    assert failed["state"] == "needs_attention"
    assert failed["escalation"]["outcome"] == "Still failing after guided troubleshooting"
    assert all(failed["escalation"][key] for key in ("issue", "symptom", "next_step"))


@pytest.mark.parametrize("path, body", [
    ("guide", {"workflow": "printer", "symptom": "locked"}),
    ("guide", {"workflow": "password", "symptom": "locked", "password": "example"}),
    ("guide", {"workflow": "vpn", "symptom": "cannot-connect", "target": "example.net"}),
    ("outcome", {"workflow": "vpn", "symptom": "cannot-connect", "outcome": "auto-repaired"}),
])
def test_guides_reject_unknown_symptoms_and_unexpected_fields(path, body):
    assert post(path, **body).status_code == 422


@pytest.mark.parametrize("method, path, fields", [
    ("GET", "workflows", {}),
    ("POST", "guide", {"json": {"workflow": "vpn", "symptom": "resource"}}),
    ("POST", "outcome", {"json": {"workflow": "vpn", "symptom": "resource", "outcome": "worked"}}),
])
def test_guided_workflows_preserve_the_local_boundary(method, path, fields):
    response = make_request(method, f"/resolution/{path}", host="remote.example", **fields)
    assert response.status_code == 403


def test_resolution_includes_every_existing_diagnostic():
    checks = make_request("GET", "/resolution/workflows").raise_for_status().json()["checks"]
    assert {item["id"] for item in checks} | {"connectivity"} == set(diagnostics.CHECKS)


@pytest.mark.parametrize("check", [
    "hardware", "cpu", "memory", "disk", "network", "dns", "ports", "processes", "logs",
    "git", "python", "node", "database", "docker",
])
def test_every_diagnostic_has_a_plan_and_a_fresh_verification(monkeypatch, check):
    calls = []

    def collect(body, check):
        calls.append((body.check, body.probe_internet))
        return Finding("Collected local reading."), {}

    monkeypatch.setattr(diagnostics, "collect_reading", collect)
    probe = check == "dns"
    result = post("plan", check=check, probe_internet=probe).raise_for_status().json()
    assert result["check"] == check
    assert result["assessment"]["stage"] == diagnostics.CHECKS[check].label
    assert result["steps"]
    verified = post("verify", snapshot=result["snapshot"], probe_internet=probe).raise_for_status().json()
    assert verified["state"] == "checked_again"
    assert verified["latest"]["check"] == check
    assert verified["latest"]["steps"]
    assert calls == [(check, probe), (check, probe)]


def test_port_handoff_preserves_the_port_and_drops_process_identity(monkeypatch):
    calls = []

    def collect(body, check):
        calls.append(body.port)
        listener = "SensitiveProcess (PID 27654)" if len(calls) == 1 else "No visible listener"
        return Finding("Checked the local port.", {f"TCP {body.port}": listener}), {}

    monkeypatch.setattr(diagnostics, "collect_reading", collect)
    diagnostic = make_request("POST", "/diagnostics/run", json={"check": "ports", "port": 9123}).raise_for_status().json()
    plan = post("plan", snapshot=diagnostic["snapshot"]).raise_for_status().json()
    assert plan["assessment"]["evidence"] == {"TCP 9123": "Listening"}
    before = diagnostic_explanations.read_finding(plan["snapshot"])
    assert "SensitiveProcess" not in json.dumps(before)
    verified = post("verify", snapshot=plan["snapshot"]).raise_for_status().json()
    assert verified["measurements"] == [{"label": "TCP 9123", "before": "Listening", "after": "No visible listener"}]
    assert verified["state"] == "condition_cleared"
    assert calls == [9123, 9123]


@pytest.mark.skipif(sys.platform != "darwin", reason="Uses native macOS TCP listener inspection")
def test_week5_verifies_the_same_live_port_after_the_listener_closes():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        plan = post("plan", check="ports", port=port).raise_for_status().json()
        assert plan["assessment"]["evidence"] == {f"TCP {port}": "Listening"}
        occupied = post("verify", snapshot=plan["snapshot"]).raise_for_status().json()
        assert occupied["state"] == "needs_attention"
    freed = post("verify", snapshot=occupied["latest"]["snapshot"]).raise_for_status().json()
    assert freed["state"] == "condition_cleared"
    assert freed["measurements"] == [
        {"label": f"TCP {port}", "before": "Listening", "after": "No visible listener"},
    ]


def test_week5_prioritizes_dns_configuration_and_verifies_a_recovered_lookup(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    readings = iter([
        Finding("The test name returned no address.", {"Addresses returned": 0}, "attention"),
        Finding("The test name resolved.", {"Addresses returned": 1}),
    ])
    monkeypatch.setitem(diagnostics.CHECKS, "dns",
                        diagnostics.Check(25, "DNS lookup", lambda: next(readings)))
    plan = post("plan", check="dns", probe_internet=True).raise_for_status().json()
    assert plan["steps"][0]["title"] == "Compare the active DNS configuration"
    assert plan["assessment"]["possible_cause"] is None
    assert post("verify", snapshot=plan["snapshot"]).status_code == 422
    verified = post("verify", snapshot=plan["snapshot"], probe_internet=True).raise_for_status().json()
    assert verified["state"] == "condition_cleared"
    assert {"label": "Addresses returned", "before": 0, "after": 1} in verified["measurements"]


def test_week5_rechecks_the_missing_python_requirement_before_declaring_it_clear(monkeypatch, tmp_path):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics, "PROJECT", tmp_path)
    monkeypatch.setattr(diagnostics.sys, "prefix", str(tmp_path / ".venv"))
    installed = {}

    def version(name):
        if name not in installed:
            raise diagnostics.metadata.PackageNotFoundError(name)
        return installed[name]

    monkeypatch.setattr(diagnostics.metadata, "version", version)
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("example-demo-package==2.0\n", encoding="utf-8")
    plan = post("plan", check="python").raise_for_status().json()
    assert plan["steps"][0]["title"] == "Restore the project’s declared Python dependencies"
    assert plan["assessment"]["evidence"]["Missing packages"] == 1
    requirements.rename(tmp_path / "requirements.saved")
    verified = post("verify", snapshot=plan["snapshot"]).raise_for_status().json()
    assert verified["state"] == "inconclusive"
    assert verified["latest"]["snapshot"] == plan["snapshot"]
    (tmp_path / "requirements.saved").rename(requirements)
    installed["example-demo-package"] = "2.0"
    verified = post("verify", snapshot=plan["snapshot"]).raise_for_status().json()
    assert verified["state"] == "condition_cleared"
    assert {"label": "Missing packages", "before": 1, "after": 0} in verified["measurements"]


@pytest.mark.parametrize("check, details, title", [
    ("git", {"Index lock present": True}, "Check for an active Git operation"),
    ("node", {"npm lockfile": "Unreadable or invalid", "Missing direct runtime packages": 1}, "Review the npm lockfile"),
    ("node", {"npm lockfile": "Readable", "Missing direct runtime packages": 1}, "Restore the project’s Node runtime dependencies"),
])
def test_week5_ranks_the_next_step_using_the_measured_issue(check, details, title):
    snapshot = diagnostic_explanations.sign_finding(check, Finding("Measured issue.", details, "attention"))
    plan = post("plan", snapshot=snapshot).raise_for_status().json()
    assert plan["steps"][0]["title"] == title
    assert plan["assessment"]["possible_cause"] is None


def test_slow_computer_ranks_the_flagged_measurement_and_verifies_each_field(monkeypatch):
    samples = {"cpu": [Finding("CPU sampled.", {"Busy %": 95}, "attention"),
                       Finding("CPU sampled.", {"Busy %": 35})],
               "memory": [Finding("RAM sampled.", {"Available %": 25})] * 2,
               "disk": [Finding("Storage measured.", {"Available (GiB)": 40})] * 2}

    def collect(body, check):
        return samples[body.check].pop(0), {}

    monkeypatch.setattr(diagnostics, "collect_reading", collect)
    plan = post("plan", check="slow-computer").raise_for_status().json()
    assert plan["assessment"]["evidence"]["CPU status"] == "attention"
    assert plan["steps"][0]["title"] == "Check for sustained CPU load"
    verified = post("verify", snapshot=plan["snapshot"]).raise_for_status().json()
    assert verified["state"] == "condition_cleared"
    assert {"label": "Busy %", "before": 95, "after": 35} in verified["measurements"]
    assert {"label": "Available %", "before": 25, "after": 25} in verified["measurements"]
    assert {"label": "Available (GiB)", "before": 40, "after": 40} in verified["measurements"]


def test_network_verification_updates_guidance_and_retains_external_scope(monkeypatch):
    readings = [
        Finding("Route recovered, DNS returned no addresses.",
                {STAGE: NetworkStage.DNS, "Default route for a usable address": True,
                 "DNS lookup": "No addresses returned"}, "attention"),
        Finding("Only local networking checked.", {STAGE: NetworkStage.LOCAL,
                 "Default route for a usable address": True, "DNS lookup": "Not requested"}),
    ]
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics, "connectivity", lambda probe: (readings.pop(0), {}))
    original = diagnostic_explanations.sign_finding("connectivity", Finding(
        "Missing default route.", {STAGE: NetworkStage.ROUTE, "Default route for a usable address": False}, "attention",
    ))
    verified = post("verify", snapshot=original, probe_internet=True).raise_for_status().json()
    assert verified["latest"]["steps"][0]["title"] == "Review DNS settings"
    assert {"label": "Default route for a usable address", "before": False, "after": True} in verified["measurements"]
    latest = verified["latest"]["snapshot"]
    local_only = post("verify", snapshot=latest).raise_for_status().json()
    assert local_only["state"] == "inconclusive"
    assert local_only["latest"]["snapshot"] == latest


def test_dns_verification_requires_explicit_consent_for_each_lookup(monkeypatch):
    calls = []

    def collect(body, check):
        calls.append(body.check)
        return Finding("Looked up test host.", {"Addresses returned": 1}), {}

    monkeypatch.setattr(diagnostics, "collect_reading", collect)
    assert post("plan", check="dns").status_code == 422
    ready = post("plan", check="dns", probe_internet=True).raise_for_status().json()
    assert post("verify", snapshot=ready["snapshot"]).status_code == 422
    assert calls == ["dns"]


def test_resolution_snapshot_does_not_accept_qwen_explanation():
    snapshot = diagnostic_explanations.sign_finding("slow-computer", Finding("Measured."), purpose="resolution")
    response = make_request("POST", "/diagnostics/explain", json={"snapshot": snapshot})
    assert response.status_code == 422


@pytest.mark.parametrize("description,expected", [
    ("My print job is stuck in the queue.", {"workflow": "printer", "symptom": "queue"}),
    ("The printer disappeared from my devices.", {"workflow": "printer", "symptom": "missing"}),
    ("The printer says OFFLINE.", {"workflow": "printer", "symptom": "offline"}),
    ("GlobalProtect won’t connect.", {"workflow": "vpn", "symptom": "cannot-connect"}),
    ("My VPN times out before I can sign in.", {"workflow": "vpn", "symptom": "cannot-connect"}),
    ("My VPN times out before authentication.", {"workflow": "vpn", "symptom": "cannot-connect"}),
    ("Wi-Fi works fine, but GlobalProtect keeps timing out.", {"workflow": "vpn", "symptom": "cannot-connect"}),
    ("The VPN says connected but I can't access the intranet.", {"workflow": "vpn", "symptom": "resource"}),
    ("The VPN rejects my MFA verification.", {"workflow": "vpn", "symptom": "sign-in"}),
    ("I don't remember my work password.", {"workflow": "password", "symptom": "forgot"}),
    ("I'm locked out of my account.", {"workflow": "password", "symptom": "locked"}),
    ("My work account verification code never arrives.", {"workflow": "password", "symptom": "verification"}),
    ("The approved installer needs admin permission.", {"workflow": "software", "symptom": "blocked"}),
    ("An app is not listed in Company Portal.", {"workflow": "software", "symptom": "missing"}),
    ("Installing the downloaded package failed.", {"workflow": "software", "symptom": "failed"}),
    ("The Wi-Fi password is being rejected.", {"check": "connectivity"}),
    ("Ethernet is not working here.", {"check": "connectivity"}),
    ("This computer is running very slowly and freezing.", {"check": "slow-computer"}),
    ("The server says address already in use.", {"check": "ports"}),
    ("Port 8080 is already in use.", {"check": "ports", "port": 8080}),
    ("My project has a Git merge conflict.", {"check": "git"}),
    ("My DNS lookup keeps failing.", {"check": "dns"}),
])
def test_classifies_supported_descriptions_without_collecting_data(monkeypatch, description, expected):
    def unexpected_tool(*args):
        pytest.fail("Classification must only suggest a workflow")

    monkeypatch.setattr(diagnostics, "collect_reading", unexpected_tool)
    response = post("classify", description=description).raise_for_status()
    result = response.json()
    assert expected.items() <= result["selection"].items()
    assert result["question"] is None
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("description, expected_workflows", [
    ("Nothing works.", []),
    ("I can't sign in.", ["password", "vpn"]),
    ("The printer and VPN are both broken.", ["vpn", "printer"]),
    ("Problem with printer", ["printer", "printer", "printer"]),
])
def test_ambiguous_descriptions_ask_before_selecting(description, expected_workflows):
    result = post("classify", description=description).raise_for_status().json()
    assert result["selection"] is None and result["question"]
    assert [choice["workflow"] for choice in result["choices"]] == expected_workflows


def test_classification_keeps_description_out_of_response_and_rejects_remote_requests():
    description = "My printer is offline, internal identifier INTERNAL-CASE-891."
    response = post("classify", description=description).raise_for_status()
    assert "INTERNAL-CASE-891" not in response.text
    assert post("classify", description="a" * 501).status_code == 422
    denied = make_request("POST", "/resolution/classify", json={"description": description},
                          headers={"origin": "http://remote.example"})
    assert denied.status_code == 403


@pytest.mark.parametrize("workflow, symptom, observation, first_step, evidence_phrase", [
    ("vpn", "resource", "one-resource", "Check the affected resource", "connected tunnel"),
    ("vpn", "sign-in", "web-fails", "Use your official help desk", "shared by the VPN and web portal"),
    ("printer", "offline", "paper-error", "Check the printer’s paper status", "printer-side paper error"),
    ("printer", "queue", "paused", "Check the correct print queue", "paused job or queue"),
    ("password", "locked", "admin-only", "Use your official help desk", "administrator assistance"),
    ("software", "failed", "space", "Check the installation destination", "insufficient space"),
])
def test_observation_narrows_the_guide_and_prioritizes_the_matching_step(macos, workflow, symptom, observation,
                                                                       first_step, evidence_phrase):
    initial = post("guide", workflow=workflow, symptom=symptom).raise_for_status().json()
    assert initial["follow_up"]["selected"] is None
    assert observation in {choice["id"] for choice in initial["follow_up"]["choices"]}
    result = post("guide", workflow=workflow, symptom=symptom, observation=observation).raise_for_status().json()
    assert result["follow_up"]["selected"] == observation
    assert result["assessment"]["confidence"] == "Cause narrowed by your report."
    assert result["assessment"]["evidence"]["Reported observation"]
    assert evidence_phrase in result["assessment"]["possible_cause"]
    assert result["steps"][0]["title"] == first_step
    assert len({step["title"] for step in result["steps"]}) == len(result["steps"])


def test_software_compatibility_refinement_reads_only_safe_hardware_fields(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")

    def collect(body, check):
        assert body.check == "hardware" and not body.probe_internet
        return Finding("Measured the operating system.", {"OS": "macOS Example", "Architecture": "arm64",
                                                          "Model": "private-device-name"}), {}

    monkeypatch.setattr(diagnostics, "collect_reading", collect)
    response = post("guide", workflow="software", symptom="blocked", observation="incompatible").raise_for_status()
    evidence = response.json()["assessment"]["evidence"]
    assert evidence["OS"] == "macOS Example" and evidence["Architecture"] == "arm64"
    assert "private-device-name" not in response.text


def test_measured_network_failure_is_prioritized_without_claiming_the_vpn_server_failed(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")

    def connectivity(probe):
        assert not probe
        return Finding("No default route.", {STAGE: NetworkStage.ROUTE}, "attention"), {}

    monkeypatch.setattr(diagnostics, "connectivity", connectivity)
    early = post("guide", workflow="vpn", symptom="cannot-connect", observation="before-sign-in").raise_for_status().json()
    assert early["assessment"]["confidence"] == "Local network problem measured."
    assert "separate VPN problem" in early["assessment"]["possible_cause"]
    assert early["steps"][0]["title"] == "Check the local network first"
    aware = post("guide", workflow="vpn", symptom="cannot-connect", observation="one-resource").raise_for_status().json()
    assert aware["assessment"]["confidence"] == "Cause narrowed by your report."
    assert aware["steps"][0]["title"] == "Check the affected resource"


def test_invalid_observation_is_rejected_before_running_checks(monkeypatch):
    def unexpected_check(*args):
        pytest.fail("Unrecognized observations must not run a check")

    monkeypatch.setattr(diagnostics, "collect_reading", unexpected_check)
    response = post("guide", workflow="vpn", symptom="cannot-connect", observation="admin-only")
    assert response.status_code == 422
