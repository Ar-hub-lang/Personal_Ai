import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend import python_dependency_repair as repair
from test_diagnostics import make_request

ORIGIN = {"Origin": "http://127.0.0.1"}
ROUTE = "/repairs/python-dependency"
NATIVE = pytest.mark.skipif(sys.platform != "darwin", reason="Runs the native macOS repair")


@pytest.fixture
def managed(monkeypatch, tmp_path):
    instance = repair.PythonDependencyRepair(tmp_path / "audit")
    monkeypatch.setattr(repair, "manager", instance)
    yield instance
    instance.close()


def post(action, **payload):
    return make_request("POST", f"{ROUTE}/{action}", headers=ORIGIN, json=payload)


def audit_events(managed):
    log = managed.audit_dir / "events.jsonl"
    return [json.loads(line)["event"] for line in log.read_text().splitlines()]


@NATIVE
def test_preview_rejects_a_different_environment(managed, monkeypatch):
    post("seed", approved=True).raise_for_status()
    token = post("preview").raise_for_status().json()["approval"]
    active = managed.active
    with monkeypatch.context() as changed:
        changed.setattr(managed, "active", active.parent)
        assert post("execute", approved=True, approval=token).status_code == 409
    assert managed.active == active
    assert "install_approved" not in audit_events(managed)


@NATIVE
def test_offline_dependency_repair_verifies_import_and_restores_exact_original(managed):
    seed = post("seed", approved=True).raise_for_status().json()
    assert seed["state"] == "missing" and seed["installed_version"] is None
    original = managed.active
    assert original is not None and managed.workspace is not None
    workspace = Path(managed.workspace.name)
    preview = post("preview").raise_for_status().json()
    assert preview["package"] == repair.PACKAGE and preview["expected_version"] == repair.VERSION
    assert post("execute", approved=False, approval=preview["approval"]).status_code == 403
    assert managed.active == original

    result = post("execute", approved=True, approval=preview["approval"]).raise_for_status().json()
    assert result["state"] == "verified" and result["import_ok"] is True
    new_env = managed.active
    assert new_env is not None and new_env != original and new_env.is_relative_to(workspace)
    process = subprocess.run(
        [str(new_env / "bin/python"), "-I", "-c",
         "import importlib.metadata, it_support_repair_sample; "
         "print(importlib.metadata.version('it-support-repair-sample'))"],
        capture_output=True, check=True, text=True, timeout=5,
    )
    assert process.stdout.strip() == repair.VERSION == result["installed_version"]
    assert repair.measure(original).state == "missing"
    assert post("execute", approved=True, approval=preview["approval"]).status_code == 409
    undone = post("rollback", approved=True, repair_id=result["rollback_id"]).raise_for_status().json()
    assert undone["state"] == "missing" and managed.active == original
    assert not new_env.exists()
    assert post("reset", approved=True).raise_for_status().json()["state"] == "idle"
    assert not workspace.exists()
    assert audit_events(managed) == [
        "create_approved", "created", "install_approved", "verified",
        "undo_approved", "rolled_back", "cleanup_approved", "cleaned_up",
    ]


@NATIVE
def test_failed_version_or_import_verification_keeps_original_and_cleans_candidate(managed, monkeypatch):
    post("seed", approved=True).raise_for_status()
    original = managed.active
    monkeypatch.setattr(repair, "install_wheel", lambda path, wheel: None)
    preview = post("preview").raise_for_status().json()
    response = post("execute", approved=True, approval=preview["approval"])
    assert response.status_code == 503
    assert managed.active == original and managed.replacement is None
    assert [path.name for path in original.parent.iterdir()] == ["original"]
    assert managed.status()["can_repair"]
    assert audit_events(managed)[-2:] == ["install_approved", "install_failed"]


@NATIVE
def test_canceled_preview_never_creates_a_replacement(managed):
    post("seed", approved=True).raise_for_status()
    preview = post("preview").raise_for_status().json()
    assert post("cancel", approval=preview["approval"]).raise_for_status().json()["canceled"]
    assert post("execute", approved=True, approval=preview["approval"]).status_code == 409
    assert managed.status()["state"] == "missing" and managed.replacement is None
    assert audit_events(managed) == ["create_approved", "created"]


def test_rejects_foreign_requests_and_keeps_package_source_fixed(managed):
    response = make_request("POST", ROUTE + "/seed", headers={"Origin": "http://example.test"},
                            json={"approved": True})
    assert response.status_code == 403
    assert post("seed", approved=True, environment="/other/env").status_code == 422
    assert post("execute", approved=True, approval="a" * 24, package="another-package").status_code == 422
    assert managed.workspace is None


def test_other_platforms_report_unavailable_without_creating_environment(managed, monkeypatch):
    monkeypatch.setattr(repair.platform, "system", lambda: "Windows")
    assert make_request("GET", ROUTE + "/status").raise_for_status().json()["state"] == "unsupported"
    assert post("seed", approved=True).status_code == 409 and managed.workspace is None
