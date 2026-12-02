"""Approval-gated recovery of the project’s local Ollama process on macOS."""

import json
import os
import platform
import secrets
import signal
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

import run_local
from backend import diagnostics, repair_policy
from backend.diagnostic_result import CheckUnavailable
from backend.local_settings import OLLAMA_PORT

ACTION = "start-local-ollama"
PREVIEW_SECONDS = 90
START_SECONDS = 15
PROJECT = Path(__file__).resolve().parents[1]

STATES = {
    "ready": "Local Ollama is responding.",
    "offline": "Local Ollama is stopped and can be started here.",
    "port_busy": "The local port is occupied, but Ollama’s API could not be verified.",
    "missing_runtime": "The project’s Ollama executable or model directory is unavailable.",
    "managed_unavailable": "A repair started a process that is currently unresponsive.",
    "unsupported": "Automatic start is available for the bundled macOS runtime.",
}


def write_audit(directory: Path, action: str, repair_id: str, event: str, **details: str) -> None:
    if (action not in repair_policy.ACTIONS or event not in repair_policy.EVENTS
            or not repair_policy.IDENTIFIER.fullmatch(repair_id)):
        raise OSError("Unknown repair audit event.")
    repair_policy.private_directory(directory, create=True)
    row = {"time": datetime.now(timezone.utc).isoformat(), "id": repair_id, "action": action,
           "event": event, **repair_policy.audit_details(details)}
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = os.open(directory / "events.jsonl", flags, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as file:
        repair_policy.private_file(os.fstat(file.fileno()))
        file.write(json.dumps(row, separators=(",", ":")) + "\n")
        file.flush()
        os.fsync(file.fileno())



class OllamaRepair:
    def __init__(self, project: Path, port: int):
        self.project = project.resolve()
        self.port = port
        self.executable = self.project / ".ollama-runtime" / "ollama"
        self.models = self.project / "models"
        self.audit_dir = self.project / ".repair-state"
        self.lock = Lock()
        self.approval: tuple[str, float, tuple] | None = None
        self.managed: tuple[str, subprocess.Popen] | None = None

    def runtime_available(self) -> bool:
        return (self.executable.is_file() and self.executable.resolve() == self.executable
                and os.access(self.executable, os.X_OK) and self.models.is_dir())

    def state(self) -> str:
        if platform.system() != "Darwin":
            return "unsupported"
        if self.managed and self.managed[1].poll() is not None:
            self.managed = None
        if self.ready():
            return "ready"
        if self.managed:
            return "managed_unavailable"
        if run_local.port_in_use(self.port):
            return "port_busy"
        return "offline" if self.runtime_available() else "missing_runtime"

    def ready(self) -> bool:
        return run_local.service_ready(self.port, "/api/version", require_version=True)

    def status(self) -> dict:
        with self.lock:
            state = self.state()
            return {"state": state, "message": STATES[state], "can_start": state == "offline",
                    "rollback_id": self.managed[0] if self.managed else None}

    def runtime_identity(self) -> tuple | None:
        try:
            executable = self.executable.stat()
            models = self.models.stat()
        except OSError:
            return None
        return (self.port, self.executable, executable.st_dev, executable.st_ino, executable.st_size,
                executable.st_mtime_ns, self.models.resolve(), models.st_dev, models.st_ino)

    def preview(self) -> dict:
        with self.lock:
            state = self.state()
            if state != "offline":
                raise HTTPException(409, STATES[state])
            target = self.runtime_identity()
            if target is None:
                raise HTTPException(409, "The local Ollama installation changed. Check availability again.")
            token = secrets.token_urlsafe(32)
            self.approval = (token, time.monotonic() + PREVIEW_SECONDS, target)
            return {
                "approval": token,
                "expires_in": PREVIEW_SECONDS,
                "title": "Start local Ollama",
                "risk": "Low",
                "before": "Ollama is stopped.",
                "change": f"Launch the project’s Ollama service at 127.0.0.1:{self.port} using the existing models.",
                "recovery": "Undo stops the Ollama process started by this repair. It can interrupt a reply in progress.",
            }

    def cancel(self, approval: str) -> dict:
        with self.lock:
            if self.approval and secrets.compare_digest(self.approval[0], approval):
                self.approval = None
            return {"canceled": True}

    def audit(self, repair_id: str, event: str, **details: str) -> None:
        write_audit(self.audit_dir, ACTION, repair_id, event, **details)

    def record_approval(self, repair_id: str, event: str, before: str) -> None:
        try:
            self.audit(repair_id, event, before=before, risk="low")
        except OSError as error:
            raise HTTPException(503, "The repair audit could not be written. The service was left as it was.") from error

    def result(self, repair_id: str, state: str, before: str, after: str, message: str) -> dict:
        result = {"state": state, "before": before, "after": after, "message": message,
                  "rollback_id": self.managed[0] if self.managed else None}
        try:
            self.audit(repair_id, state, before=before, after=after)
        except OSError:
            result["audit_warning"] = "The outcome could not be written to the repair audit."
        return result

    def start(self) -> subprocess.Popen:
        # Use the same local settings as the normal launcher without inheriting proxy or Ollama overrides.
        env = {name: os.environ[name] for name in ("HOME", "TMPDIR", "USER", "LOGNAME") if name in os.environ}
        env.update(
            PATH="/usr/bin:/bin:/usr/sbin:/sbin",
            OLLAMA_HOST=f"127.0.0.1:{self.port}",
            OLLAMA_MODELS=str(self.models),
            OLLAMA_NO_CLOUD="1",
            OLLAMA_NUM_PARALLEL="1",
        )
        return subprocess.Popen(
            [str(self.executable), "serve"], cwd=self.project, env=env, start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    def verify_process(self, process: subprocess.Popen) -> bool:
        deadline = time.monotonic() + START_SECONDS
        while process.poll() is None and time.monotonic() < deadline:
            if self.ready():
                try:
                    if any(owner.endswith(f"(PID {process.pid})") for owner in diagnostics.listeners(self.port)):
                        return process.poll() is None
                except CheckUnavailable:
                    return False
            time.sleep(0.15)
        return False

    def stop(self) -> None:
        if self.managed is None:
            return
        _, process = self.managed
        if process.poll() is None:
            run_local.signal_group(process, signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if process.poll() is None:
                    run_local.signal_group(process, signal.SIGKILL)
                    process.wait(timeout=2)
        self.managed = None

    def execute(self, approval: str) -> dict:
        with self.lock:
            if not self.approval or not secrets.compare_digest(self.approval[0], approval):
                raise HTTPException(409, "Review a new repair preview before approving.")
            _, expiry, target = self.approval
            self.approval = None
            if time.monotonic() >= expiry:
                raise HTTPException(409, "This preview expired. Review a fresh preview.")
            before = self.state()
            if before != "offline":
                raise HTTPException(409, STATES[before])
            if self.runtime_identity() != target:
                raise HTTPException(409, "The local Ollama installation changed. Review a fresh preview.")
            repair_id = secrets.token_urlsafe(24)
            self.record_approval(repair_id, "start_approved", before)
            try:
                self.managed = (repair_id, self.start())
                if self.verify_process(self.managed[1]):
                    return self.result(repair_id, "verified", before, "ready", "The local Ollama API is responding.")
            except (OSError, subprocess.TimeoutExpired):
                pass
            try:
                self.stop()
            except (OSError, subprocess.TimeoutExpired):
                return self.result(repair_id, "cleanup_incomplete", before, "unknown",
                                   "Ollama could not be verified or stopped. Use Undo or ask for help.")
            after = self.state()
            return self.result(repair_id, "start_failed", before, after,
                               "Ollama did not pass verification. The repair process was stopped.")

    def rollback(self, repair_id: str) -> dict:
        with self.lock:
            before = self.state()
            if platform.system() != "Darwin" or not self.managed or not secrets.compare_digest(self.managed[0], repair_id):
                raise HTTPException(409, "This session has no matching Ollama process to undo.")
            self.record_approval(repair_id, "rollback_approved", before)
            try:
                self.stop()
            except (OSError, subprocess.TimeoutExpired):
                return self.result(repair_id, "cleanup_incomplete", before, "unknown",
                                   "The repair process could not be stopped. Try Undo again.")
            after = self.state()
            return self.result(repair_id, "rolled_back", before, after, "The process started by the repair stopped.")

    def close(self) -> None:
        with self.lock:
            self.approval = None
            self.stop()


Token = Annotated[str, Field(min_length=20, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]


class ApprovalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval: Token


class ApprovalRequest(ApprovalTokenRequest):
    approved: StrictBool


class RollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repair_id: Token
    approved: StrictBool


router = APIRouter(prefix="/repairs/ollama", tags=["repairs"])
policy_router = APIRouter(prefix="/repairs", tags=["repairs"])
manager = OllamaRepair(PROJECT, OLLAMA_PORT)


@policy_router.get("/policy")
def policy(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return {"supported": platform.system() == "Darwin", "actions": repair_policy.catalog()}


@policy_router.get("/audit")
def audit_events(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    if platform.system() != "Darwin":
        return {"events": []}
    try:
        return {"events": repair_policy.recent_events(manager.audit_dir)}
    except OSError as error:
        raise HTTPException(503, "The private audit log could not be read.") from error


def require_browser_approval(request: Request, approved: bool = True) -> None:
    diagnostics.require_local(request)
    if not approved or request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "Approve this action from the local app.")


@router.get("/status")
def repair_status(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.status()


@router.post("/preview")
def repair_preview(request: Request, response: Response) -> dict:
    require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.preview()


@router.post("/cancel")
def cancel_preview(body: ApprovalTokenRequest, request: Request, response: Response) -> dict:
    require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.cancel(body.approval)


@router.post("/execute")
def execute_repair(body: ApprovalRequest, request: Request, response: Response) -> dict:
    require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.execute(body.approval)


@router.post("/rollback")
def rollback_repair(body: RollbackRequest, request: Request, response: Response) -> dict:
    require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.rollback(body.repair_id)
