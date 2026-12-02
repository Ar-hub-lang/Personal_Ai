import json
import socket
import sys

import pytest

from backend import diagnostics, port_repair
from test_diagnostics import make_request

ORIGIN = {"Origin": "http://127.0.0.1"}
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Requires native macOS TCP inspection")


@pytest.fixture
def managed(monkeypatch, tmp_path):
    instance = port_repair.PortRepair(tmp_path)
    monkeypatch.setattr(port_repair, "manager", instance)
    yield instance
    instance.close()


def post(action, **payload):
    return make_request("POST", f"/repairs/tcp-port/{action}", headers=ORIGIN, json=payload)


def connects(port):
    with socket.socket() as peer:
        peer.settimeout(1)
        return peer.connect_ex(("127.0.0.1", port)) == 0


def test_port_repair_detects_releases_verifies_and_restores_same_native_port(managed):
    seeded = post("seed", approved=True).raise_for_status().json()
    port, pid = seeded["port"], seeded["pid"]
    assert seeded["state"] == "owned" and connects(port)
    measured = make_request("POST", "/diagnostics/run", json={"check": "ports", "port": port})
    assert f"(PID {pid})" in measured.raise_for_status().json()["finding"]["details"][f"TCP {port}"]

    preview = post("preview").raise_for_status().json()
    assert preview["pid"] == pid and connects(port)
    declined = post("execute", approval=preview["approval"], approved=False)
    assert declined.status_code == 403 and connects(port)

    repaired = post("execute", approval=preview["approval"], approved=True).raise_for_status().json()
    assert repaired["state"] == "free" and repaired["stopped_pid"] == pid
    assert not connects(port)
    assert post("execute", approved=True, approval=preview["approval"]).status_code == 409
    restored = post("rollback", approved=True, repair_id=repaired["rollback_id"]).raise_for_status().json()
    assert restored["state"] == "owned" and restored["port"] == port and connects(port)
    assert restored["pid"] != pid
    cleaned = post("reset", approved=True).raise_for_status().json()
    assert cleaned["state"] == "idle" and cleaned["port"] is None and not connects(port)

    events = (managed.audit_dir / "events.jsonl").read_text().splitlines()
    assert [json.loads(event)["event"] for event in events] == [
        "create_approved", "created", "free_port_approved", "verified",
        "undo_approved", "rolled_back", "cleanup_approved", "cleaned_up",
    ]


def test_foreign_listener_blocks_execute_and_survives_cleanup(managed):
    seeded = post("seed", approved=True).raise_for_status().json()
    preview = post("preview").raise_for_status().json()
    managed.stop()  # Simulate the test listener exiting after preview.
    with port_repair.bound_socket(seeded["port"]) as foreign:
        foreign.listen()
        blocked = post("execute", approved=True, approval=preview["approval"])
        assert blocked.status_code == 409
        outcome = make_request("GET", "/repairs/tcp-port/status").raise_for_status().json()
        assert outcome["state"] == "blocked" and outcome["pid"] is None
        assert post("preview").status_code == 409
        assert post("reset", approved=True).raise_for_status().json()["state"] == "idle"
        assert connects(seeded["port"])


def test_preview_binds_the_exact_port(managed, monkeypatch):
    seeded = post("seed", approved=True).raise_for_status().json()
    token = post("preview").raise_for_status().json()["approval"]
    with monkeypatch.context() as changed:
        changed.setattr(managed, "port", seeded["port"] - 1)
        assert post("execute", approved=True, approval=token).status_code == 409
    assert connects(seeded["port"])


def test_undo_leaves_a_foreign_listener_alone_and_keeps_rollback_available(managed):
    seeded = post("seed", approved=True).raise_for_status().json()
    preview = post("preview").raise_for_status().json()
    repaired = post("execute", approval=preview["approval"], approved=True).raise_for_status().json()
    with port_repair.bound_socket(seeded["port"]) as foreign:
        foreign.listen()
        assert post("rollback", repair_id=repaired["rollback_id"], approved=True).status_code == 409
        assert connects(seeded["port"])
    assert post("rollback", repair_id=repaired["rollback_id"], approved=True).raise_for_status().json()["state"] == "owned"


def test_canceled_or_unverifiable_repairs_do_not_stop_the_listener(managed, monkeypatch):
    seeded = post("seed", approved=True).raise_for_status().json()
    preview = post("preview").raise_for_status().json()
    assert post("cancel", approval=preview["approval"]).raise_for_status().json()["canceled"]
    assert post("execute", approved=True, approval=preview["approval"]).status_code == 409

    preview = post("preview").raise_for_status().json()
    monkeypatch.setattr(diagnostics, "listeners", lambda port: [])
    assert post("execute", approved=True, approval=preview["approval"]).status_code == 409
    assert connects(seeded["port"])


def test_port_repair_rejects_external_origins_and_caller_selected_processes(managed):
    response = make_request("POST", "/repairs/tcp-port/seed", json={"approved": True},
                            headers={"Origin": "http://example.test"})
    assert response.status_code == 403
    assert post("seed", approved=True, port=8000).status_code == 422
    assert post("execute", approved=True, approval="A" * 24, pid=12345).status_code == 422
    assert managed.status()["state"] == "idle"
