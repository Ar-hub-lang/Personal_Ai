"""Reproducible macOS release cases across the Resolution and repair APIs."""

import pytest

from backend import (
    diagnostics, finder_repair, macos_repair_demo, network_repair, port_repair,
    python_dependency_repair, repairs, resolution, sample_repairs,
)
from backend.diagnostic_result import Finding
from backend.network_diagnostics import STAGE, NetworkStage
from backend.resolution_experience import ExperienceStore
from test_diagnostics import make_request


@pytest.fixture
def macos_lab(monkeypatch, tmp_path):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(resolution.experience, "store", ExperienceStore(tmp_path / "cases" / "experience.sqlite3"))


def resolve(path, **body):
    return make_request("POST", f"/resolution/{path}", json=body).raise_for_status().json()


@pytest.mark.parametrize("description,workflow,symptom,observation,first_step", [
    pytest.param("WireGuard keeps disconnecting as soon as I try to connect.", "vpn", "cannot-connect",
                 "before-sign-in", "Check the issued VPN profile", id="vpn-profile"),
    pytest.param("AnyConnect refuses my credentials, yet the work portal lets me in.", "vpn", "sign-in",
                 "web-works", "Check the approved VPN profile", id="vpn-account"),
    pytest.param("The printer queue shows my document as pending.", "printer", "queue", "paused",
                 "Check the correct print queue", id="printer-paused"),
    pytest.param("Our printer is offline from both computers.", "printer", "offline", "multiple-devices-fail",
                 "Check the shared printer", id="printer-shared"),
    pytest.param("I have forgotten the password for my work profile.", "password", "forgot", "no-method",
                 "Contact your account administrator", id="password-no-method"),
    pytest.param("My account is locked after too many attempts.", "password", "locked", "locked-message",
                 "Follow the provider’s recovery guidance", id="password-locked"),
    pytest.param("The approved installer says administrator approval is required.", "software", "blocked",
                 "requires-approval", "Request an approved installation", id="software-approval"),
    pytest.param("Company Portal opens, but Teams isn’t available in the catalog.", "software", "missing",
                 "catalog-missing", "Ask IT to check app assignment", id="software-missing"),
])
def test_guided_resolution(macos_lab, monkeypatch, description, workflow, symptom, observation, first_step):
    monkeypatch.setattr(resolution, "supporting_check", lambda _: Finding("Local route present."))
    selection = resolve("classify", description=description)["selection"]
    assert selection and (selection["workflow"], selection["symptom"]) == (workflow, symptom)
    guide = resolve("guide", workflow=workflow, symptom=symptom, observation=observation)
    assert guide["steps"][0]["title"] == first_step
    assert guide["assessment"]["evidence"]["Reported observation"]
    assert guide["verification"] and guide["escalation"]
    assert resolve("outcome", workflow=workflow, symptom=symptom,
                   outcome="still-failing")["escalation"]["next_step"] == guide["escalation"]


@pytest.mark.parametrize("description,choices", [
    pytest.param("The printer is offline and my VPN times out.", {"printer", "vpn"}, id="two-issues"),
    pytest.param("I cannot sign in.", {"password", "vpn"}, id="unknown-sign-in"),
    pytest.param("Something went wrong after lunch.", set(), id="insufficient-context"),
])
def test_resolution_requests_clarification(macos_lab, description, choices):
    result = resolve("classify", description=description)
    assert result["selection"] is None
    assert result["question"]
    assert {choice["workflow"] for choice in result["choices"]} == choices


@pytest.mark.parametrize("check,scope,before,after,evidence,first_step,expected", [
    pytest.param("connectivity", {},
                 Finding("No gateway.", {STAGE: NetworkStage.ROUTE, "Default route for a usable address": False}, "attention"),
                 Finding("Local route restored.", {STAGE: NetworkStage.LOCAL, "Default route for a usable address": True}),
                 "Default route for a usable address",
                 "Check the gateway settings", "local_verified", id="network-route-recovered"),
    pytest.param("dns", {"probe_internet": True}, Finding("No results.", {"Addresses returned": 0}, "attention"),
                 Finding("Still no results.", {"Addresses returned": 0}, "attention"), "Addresses returned",
                 "Compare the active DNS configuration", "needs_attention", id="dns-still-failing"),
    pytest.param("ports", {"port": 45678}, Finding("Port occupied.", {"TCP 45678": "Owned fixture listener"}, "attention"),
                 Finding("Listener closed.", {"TCP 45678": "No visible listener"}), "TCP 45678",
                 "Review who should listen on the port", "condition_cleared", id="port-released"),
    pytest.param("python", {}, Finding("Dependency missing.", {"Direct requirements checked": 2, "Missing packages": 1}, "attention"),
                 Finding("Only one requirement was checked.", {"Direct requirements checked": 1, "Missing packages": 0}),
                 "Missing packages", "Restore the project’s declared Python dependencies", "inconclusive", id="python-scope-changed"),
    pytest.param("node", {}, Finding("Lockfile damaged.", {"npm lockfile": "Unreadable or invalid"}, "attention"),
                 Finding("Lockfile readable.", {"npm lockfile": "Readable"}), "npm lockfile",
                 "Review the npm lockfile", "condition_cleared", id="npm-lockfile-restored"),
    pytest.param("git", {}, Finding("Index lock present.", {"Index lock present": True}, "attention"),
                 Finding("Index lock still present.", {"Index lock present": True}, "attention"), "Index lock present",
                 "Check for an active Git operation", "needs_attention", id="git-wait-for-operation"),
    pytest.param("disk", {}, Finding("Low space.", {"Available (GiB)": 2}, "attention"),
                 Finding("Disk check timed out.", {}, "unavailable"), "Available (GiB)",
                 "Check storage on the affected volume", "inconclusive", id="disk-recheck-unavailable"),
])
def test_measured_resolution(macos_lab, monkeypatch, check, scope, before, after, evidence, first_step, expected):
    readings = iter((before, after))

    def measure(check_id, probe, port):
        assert (check_id, probe, port) == (check, scope.get("probe_internet", False), scope.get("port"))
        return next(readings)

    monkeypatch.setattr(resolution, "measure", measure)
    plan = resolve("plan", check=check, **scope)
    assert plan["steps"][0]["title"] == first_step
    assert evidence in plan["assessment"]["evidence"]
    verification = resolve("verify", snapshot=plan["snapshot"], probe_internet=scope.get("probe_internet", False))
    assert verification["state"] == expected
    assert any(row["label"] == evidence for row in verification["measurements"])


@pytest.mark.parametrize("path,manager", [
    ("ollama", repairs.manager),
    ("macos-demo", macos_repair_demo.manager),
    ("tcp-port", port_repair.manager),
    ("python-dependency", python_dependency_repair.manager),
    ("sample/sqlite", sample_repairs.managers["sqlite"]),
    ("sample/dns", sample_repairs.managers["dns"]),
    ("finder-extensions", finder_repair.manager),
    ("network/wifi", network_repair.manager),
    ("network/dns", network_repair.manager),
])
def test_repair_execution_rejects_unapproved_or_unexpected_input(monkeypatch, path, manager):
    def unexpected(*args):
        pytest.fail("A rejected request reached the repair implementation")

    monkeypatch.setattr(manager, "execute", unexpected)
    base = {"approval": "A" * 30, "approved": True}
    url = f"/repairs/{path}/execute"
    for payload, origin, status in (
        ({**base, "approved": False}, "http://127.0.0.1", 403),
        (base, "https://test-origin.invalid", 403),
        ({**base, "target": "unapproved-test-target"}, "http://127.0.0.1", 422),
    ):
        response = make_request("POST", url, json=payload, headers={"Origin": origin})
        assert response.status_code == status, response.text
