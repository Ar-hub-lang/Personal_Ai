"""Reversible repair of one app-owned preference in the macOS defaults database."""

import platform
import plistlib
import secrets
import subprocess
import time
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StrictBool

import run_local
from backend import diagnostics, repairs

KEY = "ShowRepairDetails"
ACTION = "enable-repair-demo-details"
STATES = {
    "unset": "No test issue has been created.",
    "off": "Test issue detected. The demo preference is off.",
    "on": "The demo preference is on.",
    "unsupported": "The test uses the macOS preferences database.",
}


class MacRepairDemo:
    def __init__(self, domain: str, audit_dir: Path):
        self.domain = domain
        self.audit_dir = audit_dir
        self.lock = Lock()
        self.revision = 0
        self.approval: tuple[str, float, tuple[str, int], bool] | None = None
        self.repair_id: str | None = None

    def defaults(self, *arguments: str) -> bytes:
        try:
            result = subprocess.run(
                ["/usr/bin/defaults", *arguments], capture_output=True, check=True, timeout=4,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise HTTPException(503, "macOS could not complete the test preference operation.") from error
        return result.stdout

    def state(self) -> str:
        if platform.system() != "Darwin":
            return "unsupported"
        try:
            values = plistlib.loads(self.defaults("export", self.domain, "-"))
            if not isinstance(values, dict):
                raise ValueError
            value = values.get(KEY)
        except (ValueError, plistlib.InvalidFileException) as error:
            raise HTTPException(503, "macOS returned an unreadable demo preference.") from error
        if value is None:
            return "unset"
        if type(value) is not bool:
            raise HTTPException(409, "The demo key has an unexpected type. Its value was preserved.")
        return "on" if value else "off"

    def status(self) -> dict:
        with self.lock:
            state = self.state()
            return {"state": state, "message": STATES[state],
                    "rollback_id": self.repair_id if state == "on" else None}

    def change(self, event: str, before: str, expected: str, repair_id: str) -> dict:
        try:
            repairs.write_audit(self.audit_dir, ACTION, repair_id, event + "_approved", before=before, risk="low")
        except OSError as error:
            raise HTTPException(503, "Could not save the before state. The preference was preserved.") from error
        self.revision += 1
        try:
            if expected == "unset":
                self.defaults("delete", self.domain, KEY)
            else:
                self.defaults("write", self.domain, KEY, "-bool", "true" if expected == "on" else "false")
        except HTTPException:
            pass
        try:
            after = self.state()
        except HTTPException:
            after = "unavailable"
        result = {"before": before, "after": after, "verified": after == expected}
        try:
            repairs.write_audit(self.audit_dir, ACTION, repair_id, event + "_result",
                                before=before, after=after, result="verified" if result["verified"] else "unverified")
        except OSError:
            result["audit_warning"] = "The result could not be written to the audit log."
        return result

    def seed(self) -> dict:
        with self.lock:
            before = self.state()
            if before != "unset":
                raise HTTPException(409, STATES[before])
            return self.change("seed_demo", before, "off", secrets.token_urlsafe(24))

    def review_target(self) -> tuple[str, int]:
        with self.lock:
            if self.state() != "off":
                raise HTTPException(409, "Create the test issue before reviewing the repair.")
            return self.domain, self.revision

    def preview(self, target: tuple[str, int], model_status: str) -> dict:
        with self.lock:
            if target != (self.domain, self.revision) or self.state() != "off":
                raise HTTPException(409, "The test preference changed during review. Review a fresh reading.")
            approval = secrets.token_urlsafe(32)
            recommended = model_status == "selected"
            self.approval = (approval, time.monotonic() + repairs.PREVIEW_SECONDS, target, recommended)
            return {"approval": approval, "expires_in": repairs.PREVIEW_SECONDS, "recommended": recommended,
                    "model_status": model_status, "action": ACTION, "domain": target[0], "key": KEY,
                    "before": "Off", "expected": "On"}

    def cancel(self, token: str) -> dict:
        with self.lock:
            if self.approval and secrets.compare_digest(self.approval[0], token):
                self.approval = None
            return {"canceled": True}

    def execute(self, token: str, *, model_required: bool = False) -> dict:
        with self.lock:
            if not self.approval or not secrets.compare_digest(self.approval[0], token):
                raise HTTPException(409, "Review the test repair before approving.")
            _, expiry, target, recommended = self.approval
            self.approval = None
            if time.monotonic() >= expiry or target != (self.domain, self.revision) or self.state() != "off":
                raise HTTPException(409, "The preview expired or the setting changed. Review it again.")
            if model_required and not recommended:
                raise HTTPException(409, "This preview did not contain a Qwen recommendation.")
            return self.repair("auto_repair_demo" if model_required else "repair_demo")

    def repair(self, event: str) -> dict:
        repair_id = secrets.token_urlsafe(24)
        result = self.change(event, "off", "on", repair_id)
        self.repair_id = repair_id
        return result

    def rollback(self, repair_id: str) -> dict:
        with self.lock:
            if not self.repair_id or not secrets.compare_digest(self.repair_id, repair_id) or self.state() != "on":
                raise HTTPException(409, "There is no matching on-state to undo.")
            result = self.change("undo_demo", "on", "off", self.repair_id)
            if result["verified"]:
                self.repair_id = None
            return result

    def reset(self) -> dict:
        with self.lock:
            before = self.state()
            if before not in {"on", "off"}:
                raise HTTPException(409, STATES[before])
            self.approval = None
            result = self.change("clean_demo", before, "unset", secrets.token_urlsafe(24))
            if result["verified"]:
                self.repair_id = None
            return result


class DemoConsent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: StrictBool


router = APIRouter(prefix="/repairs/macos-demo", tags=["repairs"])
manager = MacRepairDemo(f"com.localitsupport.repair-demo-{run_local.API_PORT}", repairs.PROJECT / ".repair-state")


@router.get("/status")
def status(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.status()


@router.post("/seed")
def seed(request: Request, response: Response, body: DemoConsent) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.seed()


@router.post("/execute")
def execute(request: Request, response: Response, body: repairs.ApprovalRequest) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.execute(body.approval)


@router.post("/cancel")
def cancel(request: Request, response: Response, body: repairs.ApprovalTokenRequest) -> dict:
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.cancel(body.approval)


@router.post("/rollback")
def rollback(request: Request, response: Response, body: repairs.RollbackRequest) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.rollback(body.repair_id)


@router.post("/reset")
def reset(request: Request, response: Response, body: DemoConsent) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.reset()
