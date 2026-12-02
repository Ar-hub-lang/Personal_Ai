import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import developer_setup
from test_diagnostics import make_request

URL = "/repairs/developer"
ORIGIN = {"Origin": "http://127.0.0.1"}


def post(path, **body):
    return make_request("POST", URL + path, headers=ORIGIN, json=body)


@pytest.fixture
def homebrew(monkeypatch):
    manager = developer_setup.Manager("Homebrew", Path("/opt/homebrew/bin/brew"))
    monkeypatch.setattr(developer_setup.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(developer_setup, "platform_manager", lambda _: manager)
    monkeypatch.setattr(developer_setup, "job", {"state": "idle"})
    monkeypatch.setattr(developer_setup, "offers", {})
    return manager


def test_setup_preview_and_install_are_bound_to_the_allowlisted_recipe(homebrew, monkeypatch):
    calls = []
    state = {"installed": None}

    def run(manager, args, *, install=False):
        assert manager == homebrew
        if install:
            calls.append(args)
            state["installed"] = "3.12.12"
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(
            returncode=0, stdout=f"python@3.12 {state['installed']}" if state["installed"] else "",
        )

    monkeypatch.setattr(developer_setup, "run_manager", run)
    monkeypatch.setattr(developer_setup, "verify_executables", lambda *_: {
        "executables": [{"name": "python3.12", "path": "/test/python3.12", "version": "Python 3.12.12"}],
    })
    assert post("/preview", tool="some-unlisted-package").status_code == 422
    assert post("/preview", tool="python-312", version="3.12.12").status_code == 422
    canceled = post("/preview", tool="python-312").raise_for_status().json()["approval"]
    assert post("/cancel", approval=canceled).raise_for_status().json()["canceled"]
    assert post("/execute", approval=canceled, approved=True).status_code == 409 and not calls
    preview = post("/preview", tool="python-312").raise_for_status().json()
    assert preview["package"] == "python@3.12" and not calls
    approval = preview["approval"]
    assert post("/execute", approval=approval, approved=False).status_code == 403
    foreign = make_request("POST", URL + "/execute", headers={"Origin": "https://example.invalid"},
                           json={"approval": approval, "approved": True})
    assert foreign.status_code == 403 and not calls
    assert post("/execute", approval=approval, approved=True).raise_for_status().json()["state"] == "running"
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        job = make_request("GET", URL + "/status").raise_for_status().json()["job"]
        if job["state"] != "running":
            break
        time.sleep(0.01)
    assert job["state"] == "installed" and job["installed"] == "3.12.12"
    assert calls == [["install", "--formula", "homebrew/core/python@3.12"]]
    assert post("/execute", approval=approval, approved=True).status_code == 409
    assert "approval" not in post("/preview", tool="python-312").raise_for_status().json()


def test_winget_exact_version_uses_the_fixed_source_and_package_id():
    manager = developer_setup.Manager("WinGet", Path("/test/winget.exe"))
    args = developer_setup.install_arguments(manager, "Microsoft.OpenJDK.21", "21.0.8.9")
    assert ["--id", "Microsoft.OpenJDK.21", "--exact", "--source", "winget"] == args[1:6]
    assert "--no-upgrade" in args and args[-2:] == ["--version", "21.0.8.9"]
