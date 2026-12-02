import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import replace

import pytest

from backend import diagnostics, repair_samples, sample_repairs
from test_diagnostics import make_request

ORIGIN = {"Origin": "http://127.0.0.1"}
NATIVE = pytest.mark.skipif(sys.platform != "darwin", reason="Runs native macOS repair fixtures")


@pytest.fixture
def managed(monkeypatch, tmp_path):
    managers = {kind: sample_repairs.SampleRepair(kind, tmp_path / "audit") for kind in ("dns", "sqlite")}
    monkeypatch.setattr(sample_repairs, "managers", managers)
    yield managers
    for manager in managers.values():
        manager.close()


def post(kind, action, **body):
    return make_request("POST", f"/repairs/sample/{kind}/{action}", headers=ORIGIN, json=body)


@NATIVE
@pytest.mark.parametrize("kind", ["sqlite", "dns"])
def test_preview_rejects_a_replaced_fixture(managed, kind):
    manager = managed[kind]
    if not manager.supported():
        pytest.skip("Native fixture tool is unavailable")
    post(kind, "seed", approved=True).raise_for_status()
    token = post(kind, "preview").raise_for_status().json()["approval"]
    manager.sample = replace(manager.sample)
    assert post(kind, "execute", approved=True, approval=token).status_code == 409
    assert manager.sample.read()[0] == "fault"
    assert not manager.sample.path.with_name("before-repair").exists()


def dns_lookup(path):
    return subprocess.run([
        "/usr/bin/dig", "@127.0.0.1", "-p", path.read_text(), "repair.test.", "A",
        "+noedns", "+norecurse", "+short", "+time=1", "+tries=1",
    ], cwd=path.parent, env={"HOME": str(path.parent)}, capture_output=True, check=True, timeout=3,
        text=True).stdout.strip()


def saved_row(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT value FROM fixture WHERE id = 1").fetchone()[0]


@NATIVE
@pytest.mark.parametrize("kind", ["sqlite", "dns"])
def test_native_fixture_repair_approval_verification_undo_and_cleanup(managed, kind):
    if not managed[kind].supported():
        pytest.skip("Native fixture tool is unavailable")
    seed = post(kind, "seed", approved=True).raise_for_status().json()
    assert seed["state"] == "fault" and seed["can_repair"]
    sample = managed[kind].sample
    path = sample.path
    before = path.read_bytes()
    if kind == "sqlite":
        with pytest.raises(sqlite3.DatabaseError):
            saved_row(path)
    else:
        assert dns_lookup(path) == ""

    preview = post(kind, "preview").raise_for_status().json()
    assert post(kind, "execute", approval=preview["approval"], approved=False).status_code == 403
    assert path.read_bytes() == before
    result = post(kind, "execute", approval=preview["approval"], approved=True).raise_for_status().json()
    assert result["state"] == "verified"
    if kind == "sqlite":
        assert saved_row(path) == repair_samples.SAMPLE_ROW
    else:
        assert dns_lookup(path) == "127.0.0.1"
    assert post(kind, "execute", approval=preview["approval"], approved=True).status_code == 409
    rolled_back = post(kind, "rollback", repair_id=result["rollback_id"], approved=True).raise_for_status().json()
    assert rolled_back["state"] == "fault" and path.read_bytes() == before
    assert post(kind, "reset", approved=True).raise_for_status().json()["state"] == "idle"
    assert not path.parent.exists()


@NATIVE
def test_invalid_sqlite_backup_keeps_the_damaged_file(managed):
    post("sqlite", "seed", approved=True).raise_for_status()
    manager = managed["sqlite"]
    original = manager.sample
    manager.sample = replace(original, healthy=b"unreadable backup")
    preview = post("sqlite", "preview").raise_for_status().json()
    assert post("sqlite", "execute", approval=preview["approval"], approved=True).status_code == 503
    assert original.path.read_bytes() == original.damaged
    assert manager.status()["state"] == "fault"
    assert not original.path.with_name("staged").exists()


def test_coverage_links_to_live_checks_and_settings(monkeypatch):
    monkeypatch.setattr(sample_repairs.platform, "system", lambda: "Darwin")
    data = make_request("GET", "/repairs/coverage").raise_for_status().json()
    by_field = {row["id"]: row for row in data["fields"]}
    assert set(by_field) == set(diagnostics.CHECKS)
    assert {key: row["repair"] for key, row in by_field.items() if row["level"] == "live"} == {
        "ports": "ports-live-check", "python": "python-live-check", "database": "database-live-check",
    }
    assert by_field["dns"]["repair"] == "network-dns-repair" and by_field["dns"]["level"] == "setting"
    assert by_field["hardware"]["level"] == by_field["logs"]["level"] == "diagnostic"
    assert by_field["docker"]["level"] == "guided"
    monkeypatch.setattr(sample_repairs.platform, "system", lambda: "Windows")
    windows = make_request("GET", "/repairs/coverage").raise_for_status().json()
    assert all(row["level"] == "live" for row in windows["fields"] if row["repair"])
    assert next(row for row in windows["fields"] if row["id"] == "dns")["repair"] is None


def test_fixture_routes_require_local_origin_and_fixed_targets(managed):
    response = make_request("POST", "/repairs/sample/sqlite/seed", json={"approved": True},
                            headers={"Origin": "http://foreign.example"})
    assert response.status_code == 403
    assert post("sqlite", "seed", approved=True, path="app.sqlite3").status_code == 422
    assert post("dns", "seed", approved=True, resolver="127.0.0.1").status_code == 422
    assert post("external", "seed", approved=True).status_code == 422
    assert all(manager.sample is None for manager in managed.values())
