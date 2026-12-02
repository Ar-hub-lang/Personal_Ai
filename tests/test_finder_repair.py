import json
import plistlib
import sys
from uuid import uuid4

import pytest

from backend import finder_repair, main, repairs
from test_diagnostics import make_request


ORIGIN = {"Origin": "http://127.0.0.1"}
PREFIX = "/repairs/finder-extensions"


def post(action, **body):
    return make_request("POST", f"{PREFIX}/{action}", headers=ORIGIN, json=body)


def status():
    return make_request("GET", f"{PREFIX}/status").raise_for_status().json()


@pytest.fixture
def preference(monkeypatch, tmp_path):
    manager = finder_repair.FinderExtensions(tmp_path / "audit", "test.finder-extensions")
    monkeypatch.setattr(finder_repair, "manager", manager)
    monkeypatch.setattr(repairs.manager, "audit_dir", manager.audit_dir)
    monkeypatch.setattr(finder_repair.platform, "system", lambda: "Darwin")
    settings = {"OtherSetting": True}

    def defaults(verb, domain, *arguments):
        assert domain == manager.domain
        if verb == "export":
            assert arguments == ("-",)
            return plistlib.dumps(settings)
        if verb == "write":
            key, flag, value = arguments
            assert key == finder_repair.KEY and flag == "-bool"
            settings[key] = value == "true"
        else:
            assert verb == "delete" and arguments == (finder_repair.KEY,)
            settings.pop(finder_repair.KEY)
        return b""

    async def choose(prompt, instructions, response_format):
        assert finder_repair.ACTION in response_format["properties"]["action"]["enum"]
        assert "show all filename extensions" in prompt.lower()
        return json.dumps({"action": finder_repair.ACTION})

    monkeypatch.setattr(manager, "defaults", defaults)
    monkeypatch.setattr(main, "ask_ollama", choose)
    return manager, settings


@pytest.mark.parametrize("initial", [None, False])
def test_approved_change_and_exact_undo_survive_service_restart(preference, monkeypatch, initial):
    manager, values = preference
    if initial is not None:
        values[finder_repair.KEY] = initial
    preview = post("preview", model="qwen3:4b").raise_for_status().json()
    assert preview["model_status"] == "selected" and preview["expected"] == "On"
    assert values.get(finder_repair.KEY) is initial
    assert post("execute", approval=preview["approval"], approved=False).status_code == 403
    result = post("execute", approval=preview["approval"], approved=True).raise_for_status().json()
    assert result["verified"] and result["verification"] == "stored_preference"
    assert post("execute", approval=preview["approval"], approved=True).status_code == 409
    assert values[finder_repair.KEY] is True
    assert post("preview").status_code == 409

    restarted = finder_repair.FinderExtensions(manager.audit_dir, manager.domain)
    monkeypatch.setattr(restarted, "defaults", manager.defaults)
    monkeypatch.setattr(finder_repair, "manager", restarted)
    current = status()
    assert current["restore"] == ("System default" if initial is None else "Off")
    assert post("rollback", repair_id=current["rollback_id"], approved=True).raise_for_status().json()["verified"]
    assert values.get(finder_repair.KEY) is initial and values["OtherSetting"] is True
    assert status()["rollback_id"] is None and not restarted.undo_path.exists()
    audit = make_request("GET", "/repairs/audit").raise_for_status().json()["events"]
    assert [row["event"] for row in audit if row["action"] == "Show all filename extensions"] == [
        "rolled_back", "undo_approved", "verified", "repair_approved",
    ]


def test_rejects_missing_approval_expiry_replay_and_changed_state(preference, monkeypatch):
    _, values = preference
    denied = make_request("POST", f"{PREFIX}/preview", json={}, headers={"Origin": "http://other.invalid"})
    assert denied.status_code == 403
    assert post("preview", domain="com.apple.finder").status_code == 422
    token = post("preview").raise_for_status().json()["approval"]
    assert post("cancel", approval=token).raise_for_status().json() == {"canceled": True}
    assert post("execute", approval=token, approved=True).status_code == 409
    token = post("preview").raise_for_status().json()["approval"]
    values[finder_repair.KEY] = False
    assert post("execute", approval=token, approved=True).status_code == 409
    monkeypatch.setattr(repairs, "PREVIEW_SECONDS", 0)
    token = post("preview").raise_for_status().json()["approval"]
    assert post("execute", approval=token, approved=True).status_code == 409
    assert values[finder_repair.KEY] is False


def test_cannot_change_preference_without_durable_recovery(preference, monkeypatch):
    manager, values = preference

    def fail(*args):
        raise OSError("simulated journal failure")

    monkeypatch.setattr(manager, "save_undo", fail)
    token = post("preview").raise_for_status().json()["approval"]
    assert post("execute", approval=token, approved=True).status_code == 503
    assert finder_repair.KEY not in values


@pytest.mark.skipif(sys.platform != "darwin", reason="Uses a native macOS repair lock")
def test_two_managers_cannot_apply_at_the_same_time(preference, monkeypatch):
    manager, values = preference
    other = finder_repair.FinderExtensions(manager.audit_dir, manager.domain)
    monkeypatch.setattr(other, "defaults", manager.defaults)
    monkeypatch.setattr(finder_repair, "manager", other)
    offer = post("preview").raise_for_status().json()
    with manager.write_lock():
        assert post("execute", approval=offer["approval"], approved=True).status_code == 503
    assert finder_repair.KEY not in values


def test_already_enabled_and_unexpected_value_preserve_preference(preference):
    _, values = preference
    values[finder_repair.KEY] = True
    assert status()["state"] == "on" and not status()["can_repair"]
    assert post("preview").status_code == 409
    values[finder_repair.KEY] = "unexpected"
    assert post("preview").status_code == 409
    assert values[finder_repair.KEY] == "unexpected"


@pytest.mark.skipif(sys.platform != "darwin", reason="Uses native macOS preferences")
def test_native_filename_preference_round_trip_in_disposable_domain(tmp_path):
    domain = f"com.localitsupport.finder-test-{uuid4().hex}"
    manager = finder_repair.FinderExtensions(tmp_path / "audit", domain)
    manager.defaults("write", domain, "FixtureMarker", "-bool", "true")
    try:
        assert manager.state() == "unset"
        approval = manager.review("unset", "selected")["approval"]
        assert manager.execute(approval)["verified"]
        exported = plistlib.loads(manager.defaults("export", domain, "-"))
        assert exported[finder_repair.KEY] is True and exported["FixtureMarker"] is True
        assert manager.rollback(manager.status()["rollback_id"])["verified"]
        assert plistlib.loads(manager.defaults("export", domain, "-")) == {"FixtureMarker": True}
    finally:
        manager.defaults("delete", domain)
