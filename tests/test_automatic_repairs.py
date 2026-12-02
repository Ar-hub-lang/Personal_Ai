import json
import os
import signal

import pytest

import run_local
from backend import repairs
from test_diagnostics import make_request

ORIGIN = {"Origin": "http://127.0.0.1"}


@pytest.fixture
def service(monkeypatch, tmp_path):
    if os.name != "posix":
        pytest.skip("Automatic Ollama recovery is enabled on macOS")
    manager = repairs.OllamaRepair(tmp_path, 11434)
    state = {"process": None, "occupied": False, "ready": False, "owns_port": True, "starts": 0, "signals": []}

    class Process:
        pid = 137

        def poll(self):
            return 0 if state["process"] is None else None

        def wait(self, timeout):
            assert state["process"] is None
            return 0

    def start():
        assert manager.audit_dir.joinpath("events.jsonl").is_file()
        state["starts"] += 1
        state["process"] = Process()
        state["ready"] = state["owns_port"]
        return state["process"]

    def signal_group(process, signum):
        assert process is state["process"]
        state["signals"].append(signum)
        state["process"] = None
        state["ready"] = False

    monkeypatch.setattr(repairs, "manager", manager)
    monkeypatch.setattr(repairs.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(manager, "runtime_available", lambda: True)
    monkeypatch.setattr(manager, "runtime_identity", lambda: (manager.port, manager.executable, manager.models))
    monkeypatch.setattr(manager, "ready", lambda: state["ready"])
    monkeypatch.setattr(manager, "start", start)
    monkeypatch.setattr(run_local, "port_in_use", lambda port: state["occupied"] or state["process"] is not None)
    monkeypatch.setattr(run_local, "signal_group", signal_group)
    monkeypatch.setattr(repairs.diagnostics, "listeners", lambda port: ["ollama (PID 137)"])
    return manager, state


def post(route, **fields):
    return make_request("POST", f"/repairs/ollama/{route}", headers=ORIGIN, json=fields)


def preview():
    return post("preview").raise_for_status().json()


def test_changed_launch_target_requires_new_approval(service):
    manager, observed = service
    offer = preview()
    manager.port += 1
    assert post("execute", approved=True, approval=offer["approval"]).status_code == 409
    assert observed["starts"] == 0


def test_approved_repair_verifies_and_only_undoes_its_own_process(service):
    manager, observed = service
    status = make_request("GET", "/repairs/ollama/status").raise_for_status().json()
    assert status["state"] == "offline"
    offer = preview()
    assert offer["risk"] == "Low" and offer["recovery"]
    assert observed["starts"] == 0
    executed = post("execute", approval=offer["approval"], approved=True).raise_for_status().json()
    assert executed["state"] == "verified"
    assert (executed["before"], executed["after"]) == ("offline", "ready")
    assert post("execute", approval=offer["approval"], approved=True).status_code == 409
    assert post("rollback", repair_id="A" * 24, approved=True).status_code == 409
    assert observed["signals"] == []
    rolled_back = post("rollback", repair_id=executed["rollback_id"], approved=True).raise_for_status().json()
    assert (rolled_back["state"], rolled_back["after"]) == ("rolled_back", "offline")
    assert observed["signals"] == [signal.SIGTERM]
    events = [json.loads(line) for line in manager.audit_dir.joinpath("events.jsonl").read_text().splitlines()]
    assert [event["event"] for event in events] == ["start_approved", "verified", "rollback_approved", "rolled_back"]
    assert events[0]["before"] == "offline"
    assert offer["approval"] not in str(events)


def test_expired_declined_and_canceled_previews_cannot_execute(service, monkeypatch):
    _, observed = service
    offer = preview()
    assert post("execute", approval=offer["approval"], approved=False).status_code == 403
    assert post("cancel", approval=offer["approval"]).raise_for_status().json()["canceled"]
    assert post("execute", approval=offer["approval"], approved=True).status_code == 409
    monkeypatch.setattr(repairs.time, "monotonic", lambda: 0)
    offer = preview()
    monkeypatch.setattr(repairs.time, "monotonic", lambda: repairs.PREVIEW_SECONDS)
    assert post("execute", approval=offer["approval"], approved=True).status_code == 409
    assert observed["starts"] == 0


@pytest.mark.parametrize("headers, host, peer", [
    ({}, "127.0.0.1", "127.0.0.1"),
    ({"Origin": "http://foreign.example"}, "127.0.0.1", "127.0.0.1"),
    ({"Origin": "http://foreign.example"}, "foreign.example", "127.0.0.1"),
    (ORIGIN, "127.0.0.1", "192.0.2.5"),
])
def test_repair_approval_requires_same_origin_and_loopback(headers, host, peer):
    assert make_request("POST", "/repairs/ollama/preview", headers=headers, host=host, peer=peer).status_code == 403


def test_changed_precondition_and_arbitrary_command_are_rejected(service):
    _, observed = service
    offer = preview()
    result = post("execute", approval=offer["approval"], approved=True, command="unexpected")
    assert result.status_code == 422
    observed["occupied"] = True
    assert post("execute", approval=offer["approval"], approved=True).status_code == 409
    assert observed["starts"] == 0


def test_failed_verification_stops_owned_process_and_records_failure(service, monkeypatch):
    manager, observed = service
    monkeypatch.setattr(manager, "verify_process", lambda process: False)
    offer = preview()
    result = post("execute", approval=offer["approval"], approved=True).raise_for_status().json()
    assert result["state"] == "start_failed" and result["after"] == "offline"
    assert result["rollback_id"] is None and observed["signals"] == [signal.SIGTERM]
    assert "start_failed" in (manager.audit_dir / "events.jsonl").read_text()


def test_repair_failure_to_write_before_state_aborts_launch(service, monkeypatch):
    manager, observed = service
    offer = preview()

    def unavailable(*args, **kwargs):
        raise OSError("audit unavailable")

    monkeypatch.setattr(manager, "audit", unavailable)
    assert post("execute", approved=True, approval=offer["approval"]).status_code == 503
    assert observed["starts"] == 0


def test_repair_status_preserves_an_existing_server(service):
    _, observed = service
    observed["ready"] = True
    assert make_request("GET", "/repairs/ollama/status").json()["state"] == "ready"
    assert post("preview").status_code == 409
    assert observed["starts"] == 0 and observed["signals"] == []


def test_windows_automatic_repair_is_unavailable(monkeypatch):
    monkeypatch.setattr(repairs.platform, "system", lambda: "Windows")
    assert make_request("GET", "/repairs/ollama/status").json()["state"] == "unsupported"
    assert post("preview").status_code == 409


def test_launch_environment_uses_only_configured_loopback(tmp_path, monkeypatch):
    manager = repairs.OllamaRepair(tmp_path, 17567)
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0:11434")
    monkeypatch.setenv("HTTPS_PROXY", "http://example.invalid")
    observed = {}

    def launch(args, **options):
        observed.update(options)
        assert args == [str(tmp_path.resolve() / ".ollama-runtime" / "ollama"), "serve"]

    monkeypatch.setattr(repairs.subprocess, "Popen", launch)
    manager.start()
    assert observed["env"]["OLLAMA_HOST"] == "127.0.0.1:17567"
    assert observed["env"]["OLLAMA_NO_CLOUD"] == "1"
    assert "HTTPS_PROXY" not in observed["env"]
    assert observed["start_new_session"]


def test_macos_launcher_keeps_fastapi_available_after_ollama_exits(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(run_local.sys, "platform", "darwin")
    monkeypatch.setattr(run_local, "PROJECT_ROOT", tmp_path)
    executable = tmp_path / "ollama"
    executable.touch()
    monkeypatch.setattr(run_local, "OLLAMA", executable)
    monkeypatch.setattr(run_local, "port_in_use", lambda port: False)
    monkeypatch.setenv("PERSONAL_AI_COLLECTION", "0")
    signals = {}
    stopped = []

    class Process:
        def __init__(self, code):
            self.code = code

        def poll(self):
            return self.code

    ollama = Process(1)
    backend = Process(None)
    answers = iter([ollama, backend])

    def wait(name, port, path, services, should_stop):
        assert services[name].poll() == (1 if name == "Ollama" else None)

    monkeypatch.setattr(run_local.signal, "signal", lambda number, callback: signals.update({number: callback}))
    monkeypatch.setattr(run_local.subprocess, "Popen", lambda *args, **kwargs: next(answers))
    monkeypatch.setattr(run_local, "wait_until_ready", wait)
    monkeypatch.setattr(run_local, "stop_services", lambda services: stopped.append(tuple(services)))
    monkeypatch.setattr(run_local.time, "sleep", lambda delay: signals[signal.SIGINT](None, None))
    assert run_local.main() == 0
    assert "FastAPI is still running" in capsys.readouterr().out
    assert stopped == [("FastAPI",)]
