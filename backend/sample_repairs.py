"""Approval and rollback for fixed, disposable repair fixtures."""

import os
import platform
import secrets
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StrictBool

from backend import diagnostics, repair_samples, repairs

Kind = Literal["sqlite", "dns"]
FAULTS = {
    "sqlite": "SQLite rejected the damaged test database. A verified backup is available.",
    "dns": "The selected test resolver returned NXDOMAIN for repair.test.",
}
FIXES = {
    "sqlite": "Restore the known-good backup to the disposable database.",
    "dns": "Switch the test profile to its known-good loopback resolver.",
}
VERIFICATIONS = {
    "sqlite": "SQLite integrity check passed and the saved row was recovered.",
    "dns": "repair.test resolved to 127.0.0.1 through the restored test profile.",
}
FACTORIES = {"sqlite": repair_samples.sqlite_sample, "dns": repair_samples.dns_sample}


class SampleRepair:
    def __init__(self, kind: Kind, audit_dir: Path):
        self.kind = kind
        self.audit_dir = audit_dir
        self.sample: repair_samples.Sample | None = None
        self.resources = ExitStack()
        self.approval: tuple[str, float, repair_samples.Sample, bytes] | None = None
        self.repair_id: str | None = None
        self.lock = Lock()

    def supported(self) -> bool:
        return platform.system() == "Darwin" and (self.kind != "dns" or Path("/usr/bin/dig").is_file())

    def read(self) -> tuple[str, bytes | None]:
        if not self.supported():
            return "unsupported", None
        if self.sample is None:
            return "idle", None
        try:
            return self.sample.read()
        except (OSError, subprocess.SubprocessError):
            return "unavailable", None

    def snapshot(self, state: str) -> dict:
        message = {
            "idle": "Create a disposable test fault to try the repair.",
            "unsupported": "This repair fixture requires macOS and its local tools.",
            "fault": FAULTS[self.kind],
            "verified": VERIFICATIONS[self.kind],
            "unavailable": "The app could not verify the expected test state.",
        }
        return {
            "state": state, "message": message[state], "fault": FAULTS[self.kind],
            "fix": FIXES[self.kind], "verification": VERIFICATIONS[self.kind],
            "can_repair": state == "fault" and self.repair_id is None,
            "rollback_id": self.repair_id,
        }

    def status(self) -> dict:
        with self.lock:
            return self.snapshot(self.read()[0])

    def record(self, repair_id: str, event: str, before: str, **details: str) -> None:
        repairs.write_audit(self.audit_dir, f"restore-{self.kind}-test-fixture", repair_id, event,
                            before=before, **details)

    def authorize(self, repair_id: str, event: str, before: str) -> None:
        try:
            self.record(repair_id, event, before, risk="low")
        except OSError as error:
            raise HTTPException(503, "The before state could not be recorded.") from error

    def result(self, repair_id: str, event: str, before: str, state: str) -> dict:
        result = self.snapshot(state)
        try:
            self.record(repair_id, event, before, after=state)
        except OSError:
            result["audit_warning"] = "The result could not be written to the audit log."
        return result

    def seed(self) -> dict:
        with self.lock:
            current, _ = self.read()
            if current != "idle":
                raise HTTPException(409, self.snapshot(current)["message"])
            event_id = secrets.token_urlsafe(24)
            self.authorize(event_id, "create_approved", current)
            try:
                with ExitStack() as resources:
                    directory = Path(resources.enter_context(tempfile.TemporaryDirectory(prefix="it-repair-sample-")))
                    sample = FACTORIES[self.kind](directory.resolve(), resources)
                    if sample.read()[0] != "fault":
                        raise ValueError("Fault verification failed")
                    self.resources = resources.pop_all()
                    self.sample = sample
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                self.result(event_id, "create_failed", current, "idle")
                raise HTTPException(503, "The app could not verify the disposable fault.") from error
            return self.result(event_id, "created", current, "fault")

    def preview(self) -> dict:
        with self.lock:
            state, data = self.read()
            if state != "fault" or self.repair_id or self.sample is None or data is None:
                raise HTTPException(409, "An observed test fault is required before repair.")
            token = secrets.token_urlsafe(32)
            self.approval = (token, time.monotonic() + repairs.PREVIEW_SECONDS, self.sample, data)
            return self.snapshot(state) | {"approval": token}

    def cancel(self, token: str) -> dict:
        with self.lock:
            if self.approval and secrets.compare_digest(self.approval[0], token):
                self.approval = None
            return {"canceled": True}

    def replace(self, before: bytes, after: bytes, expected: str) -> None:
        sample = self.sample
        if sample is None:
            raise HTTPException(409, "The test fixture is unavailable.")
        stage = sample.path.with_name("staged")
        try:
            stage.write_bytes(after)
            if sample.probe(stage) != expected:
                raise HTTPException(503, "The staged fixture did not pass the expected check.")
            if sample.path.read_bytes() != before:
                raise HTTPException(409, "The test fixture changed during verification. Check it again.")
            os.replace(stage, sample.path)
            if self.read()[0] != expected:
                # The path belongs to this fixture. Recover the exact measured before bytes.
                stage.write_bytes(before)
                os.replace(stage, sample.path)
                raise HTTPException(503, "The follow-up check was inconclusive. The previous test state was restored.")
        except (OSError, subprocess.SubprocessError) as error:
            raise HTTPException(503, "The app could not complete the test fixture change.") from error
        finally:
            stage.unlink(missing_ok=True)

    def execute(self, token: str) -> dict:
        with self.lock:
            approval = self.approval
            if approval is None or not secrets.compare_digest(approval[0], token):
                raise HTTPException(409, "Review the repair before approving it.")
            self.approval = None
            before, data = self.read()
            _, expiry, target, reviewed_bytes = approval
            if time.monotonic() >= expiry or before != "fault" or self.sample is not target or data != reviewed_bytes:
                raise HTTPException(409, "The preview expired or the test state changed.")
            event_id = secrets.token_urlsafe(24)
            self.authorize(event_id, "repair_approved", before)
            try:
                backup = target.path.with_name("before-repair")
                try:
                    backup.write_bytes(data)
                    if backup.read_bytes() != data:
                        raise OSError("Before image differs from the verified fixture")
                except OSError as error:
                    raise HTTPException(503, "The before image could not be saved. The test state was preserved.") from error
                self.replace(data, target.healthy, "verified")
            except HTTPException:
                self.result(event_id, "repair_failed", before, self.read()[0])
                raise
            self.repair_id = event_id
            return self.result(event_id, "verified", before, "verified")

    def rollback(self, repair_id: str) -> dict:
        with self.lock:
            before, data = self.read()
            if (not self.repair_id or not secrets.compare_digest(self.repair_id, repair_id)
                    or before != "verified" or self.sample is None or data is None):
                raise HTTPException(409, "The verified test state is required to undo this repair.")
            try:
                backup = self.sample.path.with_name("before-repair").read_bytes()
            except OSError as error:
                raise HTTPException(503, "The saved before image is unavailable.") from error
            if backup != self.sample.damaged:
                raise HTTPException(409, "The saved before image changed. The verified state was preserved.")
            self.authorize(repair_id, "undo_approved", before)
            try:
                self.replace(data, backup, "fault")
            except HTTPException:
                self.result(repair_id, "undo_failed", before, self.read()[0])
                raise
            self.repair_id = None
            return self.result(repair_id, "rolled_back", before, "fault")

    def clear(self) -> None:
        self.resources.close()
        self.sample = self.approval = self.repair_id = None

    def reset(self) -> dict:
        with self.lock:
            if self.sample is None:
                raise HTTPException(409, "There is no test fixture to clean up.")
            state, _ = self.read()
            event_id = secrets.token_urlsafe(24)
            self.authorize(event_id, "cleanup_approved", state)
            self.clear()
            return self.result(event_id, "cleaned_up", state, "idle")

    def close(self) -> None:
        with self.lock:
            self.clear()


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: StrictBool


router = APIRouter(prefix="/repairs", tags=["repairs"])
managers = {kind: SampleRepair(kind, repairs.PROJECT / ".repair-state") for kind in FACTORIES}


@router.get("/coverage")
def coverage(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    live = {"ports": "ports-live-check", "python": "python-live-check", "database": "database-live-check"}
    settings = {}
    if platform.system() == "Darwin":
        settings["dns"] = "network-dns-repair"
    return {"fields": [
        {"id": key, "label": check.label, "repair": (live | settings).get(key),
         "level": "live" if key in live else "setting" if key in settings else
         "diagnostic" if key in {"hardware", "logs"} else "guided"}
        for key, check in diagnostics.CHECKS.items()
    ]}


@router.get("/sample/{kind}/status")
def status(kind: Kind, request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return managers[kind].status()


@router.post("/sample/{kind}/seed")
def seed(kind: Kind, body: Consent, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return managers[kind].seed()


@router.post("/sample/{kind}/preview")
def preview(kind: Kind, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return managers[kind].preview()


@router.post("/sample/{kind}/cancel")
def cancel(kind: Kind, body: repairs.ApprovalTokenRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return managers[kind].cancel(body.approval)


@router.post("/sample/{kind}/execute")
def execute(kind: Kind, body: repairs.ApprovalRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return managers[kind].execute(body.approval)


@router.post("/sample/{kind}/rollback")
def rollback(kind: Kind, body: repairs.RollbackRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return managers[kind].rollback(body.repair_id)


@router.post("/sample/{kind}/reset")
def reset(kind: Kind, body: Consent, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return managers[kind].reset()
