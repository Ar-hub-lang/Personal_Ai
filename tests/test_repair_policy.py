import json
import os
import sys

import pytest

from backend import repairs, sample_repairs
from test_diagnostics import make_request

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Uses the macOS repair audit")


def test_audit_policy_filters_payloads_and_hides_internal_ids(monkeypatch, tmp_path):
    private = tmp_path / "repair"
    monkeypatch.setattr(repairs.manager, "audit_dir", private)
    monkeypatch.setattr(repairs.platform, "system", lambda: "Darwin")
    token = "A" * 28
    repairs.write_audit(private, repairs.ACTION, token, "verified", before="offline", after="ready",
                        raw_path="/very/private", password="secret", risk="low", port="11434")
    logged = json.loads((private / "events.jsonl").read_text())
    assert set(logged) == {"time", "id", "action", "event", "before", "after", "risk", "port"}
    result = make_request("GET", "/repairs/audit").raise_for_status().json()["events"]
    assert result[0]["before"] == "offline" and result[0]["after"] == "ready"
    assert set(result[0]) == {"time", "action", "event", "before", "after", "risk"}
    assert token not in json.dumps(result)
    actions = make_request("GET", "/repairs/policy").raise_for_status().json()["actions"]
    assert len(actions) == 10 and all(action["rollback"] for action in actions)
    assert {action["action"] for action in actions if action["risk"] == "medium"} == {
        "turn-on-macos-wifi", "restore-automatic-wifi-dns", "restore-wifi-proxy",
    }


def test_unknown_actions_and_nonprivate_audit_files_are_denied(monkeypatch, tmp_path):
    private = tmp_path / "repair"
    monkeypatch.setattr(repairs.manager, "audit_dir", private)
    monkeypatch.setattr(repairs.platform, "system", lambda: "Darwin")
    with pytest.raises(OSError):
        repairs.write_audit(private, "unknown", "A" * 28, "verified")
    assert not private.exists()
    private.mkdir(mode=0o700)
    (private / "events.jsonl").write_text("[]")
    os.chmod(private / "events.jsonl", 0o644)
    assert make_request("GET", "/repairs/audit").status_code == 503
    assert make_request("GET", "/repairs/audit", host="remote.example").status_code == 403


def test_sqlite_repair_saves_the_exact_before_image_and_rejects_a_changed_backup(monkeypatch, tmp_path):
    monkeypatch.setattr(sample_repairs.platform, "system", lambda: "Darwin")
    manager = sample_repairs.SampleRepair("sqlite", tmp_path / "repair")
    try:
        manager.seed()
        before = manager.sample.path.read_bytes()
        result = manager.execute(manager.preview()["approval"])
        backup = manager.sample.path.with_name("before-repair")
        assert backup.read_bytes() == before
        verified = manager.sample.path.read_bytes()
        backup.write_bytes(b"changed before image")
        with pytest.raises(sample_repairs.HTTPException) as error:
            manager.rollback(result["rollback_id"])
        assert error.value.status_code == 409
        assert manager.sample.path.read_bytes() == verified
    finally:
        manager.close()
