import json
import os
import plistlib

import pytest
from fastapi import HTTPException

from backend import macos_repair_demo as demo, main, repairs
from test_diagnostics import make_request

ORIGIN = {"Origin": "http://127.0.0.1"}


@pytest.fixture
def demo_store(tmp_path, monkeypatch):
    if os.name != "posix":
        pytest.skip("The preference repair is available on macOS")
    manager = demo.MacRepairDemo("com.localitsupport.repair-test", tmp_path)
    values = {"UnrelatedKey": "preserve"}
    calls = []

    def defaults(verb, domain, *args):
        assert domain == manager.domain
        calls.append(verb)
        if verb == "export":
            assert args == ("-",)
            return plistlib.dumps(values)
        if verb == "write":
            key, flag, value = args
            assert key == demo.KEY and flag == "-bool"
            values[key] = value == "true"
        elif verb == "delete":
            assert args == (demo.KEY,)
            del values[demo.KEY]
        return b""

    async def recommend(prompt, instructions, *, response_format):
        assert demo.KEY in prompt and manager.domain not in prompt
        assert response_format["properties"]["action"]["enum"] == [demo.ACTION, "leave-unchanged"]
        return json.dumps({"action": demo.ACTION})

    monkeypatch.setattr(demo, "manager", manager)
    monkeypatch.setattr(demo.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(manager, "defaults", defaults)
    monkeypatch.setattr(main, "ask_ollama", recommend)
    return manager, values, calls


def post(path, **payload):
    return make_request("POST", f"/repairs/macos-demo/{path}", headers=ORIGIN, json=payload)


def status():
    return make_request("GET", "/repairs/macos-demo/status").raise_for_status().json()


def test_mac_demo_seed_preview_apply_undo_and_cleanup(demo_store):
    manager, values, calls = demo_store
    assert status()["state"] == "unset"
    assert post("seed", approved=True).raise_for_status().json()["after"] == "off"
    preview = post("preview").raise_for_status().json()
    assert preview["recommended"] and values[demo.KEY] is False
    assert calls.count("write") == 1
    result = post("execute", approved=True, approval=preview["approval"]).raise_for_status().json()
    assert result == {"before": "off", "after": "on", "verified": True}
    assert values[demo.KEY] is True
    assert post("execute", approved=True, approval=preview["approval"]).status_code == 409
    repair_id = status()["rollback_id"]
    assert post("rollback", approved=True, repair_id=repair_id).raise_for_status().json()["after"] == "off"
    assert post("reset", approved=True).raise_for_status().json()["after"] == "unset"
    assert values == {"UnrelatedKey": "preserve"}
    rows = [json.loads(line) for line in (manager.audit_dir / "events.jsonl").read_text().splitlines()]
    assert len(rows) == 8 and rows[2]["before"] == "off" and rows[3]["after"] == "on"
    assert all(row["action"] == demo.ACTION for row in rows)


def test_declined_origin_canceled_and_external_value_change_cannot_apply(demo_store):
    _, values, calls = demo_store
    assert post("seed", approved=False).status_code == 403
    denied = make_request("POST", "/repairs/macos-demo/seed", json={"approved": True},
                          headers={"Origin": "http://other.example"})
    assert denied.status_code == 403
    assert post("seed", approved=True, domain="com.apple.finder").status_code == 422
    assert "write" not in calls
    post("seed", approved=True).raise_for_status()
    preview = post("preview").raise_for_status().json()
    assert post("cancel", approval=preview["approval"]).status_code == 200
    assert post("execute", approval=preview["approval"], approved=True).status_code == 409
    preview = post("preview").raise_for_status().json()
    values[demo.KEY] = True
    assert post("execute", approval=preview["approval"], approved=True).status_code == 409
    assert calls.count("write") == 1


def test_unavailable_model_leaves_a_builtin_preview_without_model_claim(demo_store, monkeypatch):
    _, values, _ = demo_store

    async def unavailable(*args, **kwargs):
        raise HTTPException(503, "Ollama is unavailable.")

    monkeypatch.setattr(main, "ask_ollama", unavailable)
    post("seed", approved=True).raise_for_status()
    preview = post("preview").raise_for_status().json()
    assert preview["recommended"] is False
    assert values[demo.KEY] is False


def test_demo_aborts_without_a_saved_before_state(demo_store, monkeypatch):
    _, values, calls = demo_store

    def blocked(*args, **kwargs):
        raise OSError("audit path unavailable")

    monkeypatch.setattr(repairs, "write_audit", blocked)
    assert post("seed", approved=True).status_code == 503
    assert "write" not in calls and demo.KEY not in values


def test_demo_preserves_a_setting_with_unexpected_type(demo_store):
    _, values, calls = demo_store
    values[demo.KEY] = "existing value"
    assert post("seed", approved=True).status_code == 409
    assert post("reset", approved=True).status_code == 409
    assert "write" not in calls and "delete" not in calls
    assert values[demo.KEY] == "existing value"


def test_model_preview_uses_selected_model_and_requires_approval(demo_store, monkeypatch):
    manager, values, calls = demo_store

    selections = []

    async def recommend(*args, **kwargs):
        assert main.requested_model.get() == "qwen3:1.7b"
        assert values[demo.KEY] is False
        assert calls.count("write") == 1
        selections.append(main.requested_model.get())
        return json.dumps({"action": demo.ACTION})

    monkeypatch.setattr(main, "ask_ollama", recommend)
    post("seed", approved=True).raise_for_status()
    assert post("auto-repair", approved=True).status_code == 422
    preview = post("preview", model="qwen3:1.7b").raise_for_status().json()
    assert (preview["domain"], preview["key"], preview["before"], preview["expected"]) == (
        manager.domain, demo.KEY, "Off", "On",
    )
    assert preview["recommended"] and values[demo.KEY] is False
    response = post("auto-repair", approved=True, approval=preview["approval"]).raise_for_status()
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {"before": "off", "after": "on", "verified": True, "action": demo.ACTION}
    assert status()["state"] == "on" and values[demo.KEY] is True
    assert post("auto-repair", approved=True, approval=preview["approval"]).status_code == 409
    assert selections == ["qwen3:1.7b"]
    assert post("rollback", approved=True, repair_id=status()["rollback_id"]).raise_for_status().json()["after"] == "off"
    events = (manager.audit_dir / "events.jsonl").read_text()
    assert "auto_repair_demo_approved" in events and "auto_repair_demo_result" in events
    assert main.requested_model.get() is None


@pytest.mark.parametrize(("reply", "expected"), [
    ('{"action":"leave-unchanged"}', "declined"),
    ('{"action":"arbitrary-action","command":"unexpected"}', "invalid"),
    ('{"action":"enable-repair-demo-details","command":"unexpected"}', "invalid"),
    ("invalid JSON", "invalid"),
])
def test_model_preview_rejects_wrong_or_invalid_model_output_without_writing(demo_store, monkeypatch, reply, expected):
    _, values, calls = demo_store

    async def respond(*args, **kwargs):
        return reply

    monkeypatch.setattr(main, "ask_ollama", respond)
    post("seed", approved=True).raise_for_status()
    preview = post("preview").raise_for_status().json()
    assert preview["model_status"] == expected
    assert post("auto-repair", approved=True, approval=preview["approval"]).status_code == 409
    assert calls.count("write") == 1 and values[demo.KEY] is False


def test_model_repair_requires_local_approval_and_model_recommendation(demo_store, monkeypatch):
    _, values, calls = demo_store
    model_calls = 0

    async def unavailable(*args, **kwargs):
        nonlocal model_calls
        model_calls += 1
        raise HTTPException(503, "Ollama is unavailable.")

    monkeypatch.setattr(main, "ask_ollama", unavailable)
    post("seed", approved=True).raise_for_status()
    token = "A" * 24
    assert post("auto-repair", approved=False, approval=token).status_code == 403
    assert post("auto-repair", approved=True, approval=token, domain="com.apple.finder").status_code == 422
    denied = make_request("POST", "/repairs/macos-demo/auto-repair", json={"approved": True, "approval": token},
                          headers={"Origin": "http://other.example"})
    assert denied.status_code == 403 and model_calls == 0
    preview = post("preview").raise_for_status().json()
    assert preview["model_status"] == "unavailable" and model_calls == 1
    assert post("auto-repair", approved=True, approval=preview["approval"]).status_code == 409
    assert calls.count("write") == 1 and values[demo.KEY] is False


def test_preview_checks_the_preference_again_after_qwen_returns(demo_store, monkeypatch):
    _, values, calls = demo_store

    async def changed(*args, **kwargs):
        values[demo.KEY] = True
        return json.dumps({"action": demo.ACTION})

    post("seed", approved=True).raise_for_status()
    monkeypatch.setattr(main, "ask_ollama", changed)
    assert post("preview").status_code == 409
    assert calls.count("write") == 1


def test_model_preview_cannot_apply_after_cancel_or_recreation(demo_store):
    _, values, calls = demo_store
    post("seed", approved=True).raise_for_status()
    preview = post("preview").raise_for_status().json()
    post("cancel", approval=preview["approval"]).raise_for_status()
    assert post("auto-repair", approved=True, approval=preview["approval"]).status_code == 409
    old_preview = post("preview").raise_for_status().json()
    post("reset", approved=True).raise_for_status()
    post("seed", approved=True).raise_for_status()
    assert post("auto-repair", approved=True, approval=old_preview["approval"]).status_code == 409
    assert values[demo.KEY] is False and calls.count("write") == 2


def test_expired_model_preview_requires_a_fresh_review(demo_store, monkeypatch):
    _, values, calls = demo_store
    post("seed", approved=True).raise_for_status()
    monkeypatch.setattr(repairs, "PREVIEW_SECONDS", 0)
    preview = post("preview").raise_for_status().json()
    assert post("auto-repair", approved=True, approval=preview["approval"]).status_code == 409
    assert values[demo.KEY] is False and calls.count("write") == 1
