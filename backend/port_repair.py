"""Reversible TCP repair for a disposable loopback listener owned by this app."""

import platform
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StrictBool

from backend import diagnostics, repairs
from backend.diagnostic_result import CheckUnavailable

ACTION = "free-owned-test-port"
STATES = {
    "idle": "Create a disposable listener to see how a port conflict is repaired.",
    "owned": "The app-owned test listener is holding this port.",
    "free": "The test port has no visible listener and accepts a new local bind.",
    "blocked": "Another process is using this port. Choose a different port for your app.",
    "unavailable": "The listener or the port could not be verified. Check again before changing anything.",
    "unsupported": "The disposable TCP repair is available on macOS.",
}

# The child inherits only a loopback listener. EOF on stdin shuts it down if the app exits.
LISTENER = """
import select
import socket
import sys

with socket.socket(fileno=int(sys.argv[1])) as listener:
    while True:
        ready, _, _ = select.select([sys.stdin, listener], [], [])
        if sys.stdin in ready:
            break
        connection, _ = listener.accept()
        connection.close()
"""


def bound_socket(port: int) -> socket.socket:
    listener = socket.socket()
    try:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", port))
    except OSError:
        listener.close()
        raise
    return listener


class PortRepair:
    def __init__(self, audit_dir: Path):
        self.audit_dir = audit_dir
        self.lock = Lock()
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.approval: tuple[str, float, subprocess.Popen, int | None] | None = None
        self.repair_id: str | None = None
        self.stopped_pid: int | None = None

    def observation(self) -> str:
        if platform.system() != "Darwin":
            return "unsupported"
        if self.port is None:
            return "idle"
        try:
            owners = diagnostics.listeners(self.port)
        except (OSError, subprocess.TimeoutExpired, CheckUnavailable):
            return "unavailable"
        if self.process and self.process.poll() is None:
            if len(owners) == 1 and owners[0].endswith(f"(PID {self.process.pid})"):
                return "owned" if self.process.poll() is None else "unavailable"
            return "blocked" if owners else "unavailable"
        if owners:
            return "blocked"
        try:
            with bound_socket(self.port):
                return "free"
        except OSError:
            return "unavailable"

    def snapshot(self, state: str) -> dict:
        return {
            "state": state,
            "message": STATES[state],
            "port": self.port,
            "pid": self.process.pid if state == "owned" and self.process else None,
            "stopped_pid": self.stopped_pid,
            "rollback_id": self.repair_id if state == "free" else None,
        }

    def status(self) -> dict:
        with self.lock:
            return self.snapshot(self.observation())

    def record_before(self, event: str, repair_id: str, state: str) -> None:
        try:
            repairs.write_audit(self.audit_dir, ACTION, repair_id, event,
                                before=state, port=str(self.port or ""), risk="low")
        except OSError as error:
            raise HTTPException(503, "The before state could not be recorded. Try the action again.") from error

    def result(self, event: str, repair_id: str, state: str, observed: str) -> dict:
        result = self.snapshot(observed)
        try:
            repairs.write_audit(self.audit_dir, ACTION, repair_id, event, before=state, after=observed,
                                port=str(self.port or ""))
        except OSError:
            result["audit_warning"] = "The outcome could not be written to the audit log."
        return result

    def start(self, port: int) -> None:
        try:
            with bound_socket(port) as listener:
                listener.listen(8)
                child = subprocess.Popen(
                    [sys.executable, "-I", "-c", LISTENER, str(listener.fileno())],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    pass_fds=(listener.fileno(),),
                )
                self.process = child
                self.port = listener.getsockname()[1]
        except OSError as error:
            raise HTTPException(409, "The test listener could not start. Check port availability again.") from error
        if self.observation() != "owned":
            self.stop()
            raise HTTPException(503, "The app could not verify its new test listener.")

    def stop(self) -> None:
        if self.process is None:
            return
        process = self.process
        if process.stdin and not process.stdin.closed:
            process.stdin.close()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)
        self.process = None

    def seed(self) -> dict:
        with self.lock:
            before = self.observation()
            if before != "idle":
                raise HTTPException(409, STATES[before])
            audit_id = secrets.token_urlsafe(24)
            self.record_before("create_approved", audit_id, before)
            try:
                self.start(0)
            except HTTPException:
                self.port = None
                self.result("create_failed", audit_id, before, "idle")
                raise
            return self.result("created", audit_id, before, "owned")

    def preview(self) -> dict:
        with self.lock:
            state = self.observation()
            if state != "owned" or not self.process:
                raise HTTPException(409, STATES[state])
            token = secrets.token_urlsafe(32)
            self.approval = (token, time.monotonic() + repairs.PREVIEW_SECONDS, self.process, self.port)
            return self.snapshot(state) | {"approval": token}

    def cancel(self, token: str) -> dict:
        with self.lock:
            if self.approval and secrets.compare_digest(self.approval[0], token):
                self.approval = None
            return {"canceled": True}

    def execute(self, token: str) -> dict:
        with self.lock:
            if not self.approval or not secrets.compare_digest(self.approval[0], token):
                raise HTTPException(409, "Review the repair before approving it.")
            _, expiry, process, port = self.approval
            self.approval = None
            if time.monotonic() >= expiry or self.process is not process or self.port != port or self.observation() != "owned":
                raise HTTPException(409, "The preview expired or the port changed. Check the port again.")
            repair_id = secrets.token_urlsafe(24)
            self.record_before("free_port_approved", repair_id, "owned")
            self.stop()
            self.stopped_pid = process.pid
            self.repair_id = repair_id
            after = self.observation()
            return self.result("verified" if after == "free" else "unverified", repair_id, "owned", after)

    def rollback(self, repair_id: str) -> dict:
        with self.lock:
            if not self.repair_id or not secrets.compare_digest(self.repair_id, repair_id) or self.port is None:
                raise HTTPException(409, "There is no matching test repair to undo.")
            before = self.observation()
            if before != "free":
                raise HTTPException(409, STATES[before])
            self.record_before("undo_approved", repair_id, before)
            try:
                self.start(self.port)
            except HTTPException:
                self.result("undo_failed", repair_id, before, self.observation())
                raise
            self.repair_id = None
            self.stopped_pid = None
            return self.result("rolled_back", repair_id, before, "owned")

    def reset(self) -> dict:
        with self.lock:
            before = self.observation()
            if before in {"idle", "unsupported"}:
                raise HTTPException(409, STATES[before])
            audit_id = secrets.token_urlsafe(24)
            self.record_before("cleanup_approved", audit_id, before)
            self.stop()
            self.approval = None
            self.repair_id = None
            self.stopped_pid = None
            finished = self.result("cleaned_up", audit_id, before, "idle")
            self.port = None
            finished["port"] = None
            return finished

    def close(self) -> None:
        with self.lock:
            self.stop()
            self.approval = None
            self.repair_id = None
            self.port = None
            self.stopped_pid = None


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: StrictBool


router = APIRouter(prefix="/repairs/tcp-port", tags=["repairs"])
manager = PortRepair(repairs.PROJECT / ".repair-state")


@router.get("/status")
def status(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.status()


@router.post("/seed")
def seed(body: Consent, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.seed()


@router.post("/preview")
def preview(request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.preview()


@router.post("/cancel")
def cancel(body: repairs.ApprovalTokenRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.cancel(body.approval)


@router.post("/execute")
def execute(body: repairs.ApprovalRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.execute(body.approval)


@router.post("/rollback")
def rollback(body: repairs.RollbackRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.rollback(body.repair_id)


@router.post("/reset")
def reset(body: Consent, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.reset()
