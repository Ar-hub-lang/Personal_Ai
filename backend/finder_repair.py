"""Approval-gated repair of the current user's filename-extension preference."""

import json
import os
import platform
import plistlib
import secrets
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, HTTPException, Request, Response

from backend import diagnostics, repair_policy, repairs


ACTION = "show-finder-filename-extensions"
DOMAIN = "NSGlobalDomain"
KEY = "AppleShowAllExtensions"
BEFORE_STATES = {"off", "unset"}
LABELS = {"off": "Off", "unset": "System default", "on": "On"}


class FinderExtensions:
    def __init__(self, audit_dir: Path, domain: str = DOMAIN):
        self.audit_dir = audit_dir
        self.domain = domain
        self.undo_path = audit_dir / "finder-extensions-undo.json"
        self.lock = Lock()
        self.offer: tuple[str, float, str] | None = None

    def defaults(self, *arguments: str) -> bytes:
        result = subprocess.run(["/usr/bin/defaults", *arguments], capture_output=True, check=True, timeout=4)
        return result.stdout

    def state(self) -> str:
        if platform.system() != "Darwin":
            raise HTTPException(409, "Finder preferences are available on macOS.")
        try:
            preferences = plistlib.loads(self.defaults("export", self.domain, "-"))
            if not isinstance(preferences, dict):
                raise ValueError("Invalid preference domain")
        except (OSError, subprocess.SubprocessError, ValueError, plistlib.InvalidFileException) as error:
            raise HTTPException(503, "The filename-extension preference could not be read.") from error
        value = preferences.get(KEY)
        if value is None:
            return "unset"
        if type(value) is not bool:
            raise HTTPException(409, "The filename-extension preference has an unexpected value. Review it in Finder Settings.")
        return "on" if value else "off"

    def read_undo(self) -> dict | None:
        try:
            repair_policy.private_directory(self.audit_dir)
            descriptor = os.open(self.undo_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(descriptor, "rb") as file:
            repair_policy.private_file(os.fstat(file.fileno()))
            record = json.loads(file.read(512))
        if (not isinstance(record, dict) or set(record) != {"id", "before"}
                or not isinstance(record["id"], str) or not repair_policy.IDENTIFIER.fullmatch(record["id"])
                or record["before"] not in ("off", "unset")):
            raise ValueError("Invalid Finder undo record")
        return record

    def undo_record(self) -> dict | None:
        try:
            return self.read_undo()
        except (OSError, ValueError) as error:
            raise HTTPException(503, "The saved Finder preference could not be read safely.") from error

    def save_undo(self, repair_id: str, before: str) -> None:
        repair_policy.private_directory(self.audit_dir, create=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=self.audit_dir, encoding="utf-8", delete=False) as file:
            staged = Path(file.name)
            try:
                json.dump({"id": repair_id, "before": before}, file)
                file.flush()
                os.fsync(file.fileno())
                os.replace(staged, self.undo_path)
            finally:
                staged.unlink(missing_ok=True)

    def status(self) -> dict:
        if platform.system() != "Darwin":
            return {"state": "unsupported", "can_repair": False, "rollback_id": None}
        with self.lock:
            before = self.state()
            saved = self.undo_record() if before == "on" else None
            return {"state": before, "can_repair": before in BEFORE_STATES,
                    "rollback_id": saved["id"] if saved else None,
                    "restore": LABELS[saved["before"]] if saved else None}

    def review(self, before: str, model_status: str) -> dict:
        with self.lock:
            if before not in BEFORE_STATES or self.state() != before:
                raise HTTPException(409, "The Finder preference changed. Check the current value and review it again.")
            token = secrets.token_urlsafe(32)
            self.offer = (token, time.monotonic() + repairs.PREVIEW_SECONDS, before)
            return {"approval": token, "action": ACTION, "title": "Show all filename extensions",
                    "before": LABELS[before], "expected": "On", "model_status": model_status,
                    "expires_in": repairs.PREVIEW_SECONDS}

    def cancel(self, token: str) -> dict:
        with self.lock:
            if self.offer and secrets.compare_digest(self.offer[0], token):
                self.offer = None
            return {"canceled": True}

    @contextmanager
    def write_lock(self):
        if platform.system() != "Darwin":
            raise HTTPException(409, "Finder preferences are available on macOS.")
        import fcntl

        try:
            repair_policy.private_directory(self.audit_dir, create=True)
            path = self.audit_dir / "finder-extensions.lock"
            descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            with os.fdopen(descriptor, "rb+") as lock:
                repair_policy.private_file(os.fstat(lock.fileno()))
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                yield
        except OSError as error:
            raise HTTPException(503, "The Finder preference is busy or private repair storage is unavailable.") from error

    def change(self, before: str, expected: str, repair_id: str, *, undo: bool = False) -> dict:
        try:
            repairs.write_audit(self.audit_dir, ACTION, repair_id, "undo_approved" if undo else "repair_approved",
                                before=before, risk="low")
            if not undo:
                self.save_undo(repair_id, before)
        except OSError as error:
            raise HTTPException(503, "The before state could not be saved. The Finder preference was preserved.") from error
        try:
            current = self.state()
        except HTTPException:
            if not undo:
                self.undo_path.unlink(missing_ok=True)
            raise
        if current != before:
            if not undo:
                self.undo_path.unlink(missing_ok=True)
            raise HTTPException(409, "The Finder preference changed before approval could be applied. Review it again.")
        try:
            if expected == "unset":
                self.defaults("delete", self.domain, KEY)
            else:
                self.defaults("write", self.domain, KEY, "-bool", "true" if expected == "on" else "false")
        except (OSError, subprocess.SubprocessError):
            pass  # Use a fresh native reading to establish the result.
        try:
            after = self.state()
        except HTTPException:
            after = "unavailable"
        verified = after == expected
        result = {"before": before, "after": after, "verified": verified, "verification": "stored_preference"}
        event = ("rolled_back" if verified else "undo_failed") if undo else ("verified" if verified else "unverified")
        try:
            if (undo and verified) or (not undo and after == before):
                self.undo_path.unlink(missing_ok=True)
            repairs.write_audit(self.audit_dir, ACTION, repair_id, event, before=before, after=after)
        except OSError:
            result["audit_warning"] = "The outcome could not be fully saved. Check the Finder preference before retrying."
        return result

    def execute(self, token: str) -> dict:
        with self.lock:
            offer = self.offer
            if offer is None or not secrets.compare_digest(offer[0], token):
                raise HTTPException(409, "Review the Finder change before approving it.")
            self.offer = None
            _, expires, before = offer
            with self.write_lock():
                if time.monotonic() >= expires or self.state() != before:
                    raise HTTPException(409, "The preview expired or the Finder preference changed. Review it again.")
                return self.change(before, "on", secrets.token_urlsafe(24))

    def rollback(self, repair_id: str) -> dict:
        with self.lock, self.write_lock():
            saved = self.undo_record()
            if saved is None or not secrets.compare_digest(saved["id"], repair_id) or self.state() != "on":
                raise HTTPException(409, "There is no matching verified Finder setting to undo.")
            return self.change("on", saved["before"], repair_id, undo=True)


router = APIRouter(prefix="/repairs/finder-extensions", tags=["repairs"])
manager = FinderExtensions(repairs.PROJECT / ".repair-state")


@router.get("/status")
def status(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.status()


@router.post("/execute")
def execute(body: repairs.ApprovalRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.execute(body.approval)


@router.post("/cancel")
def cancel(body: repairs.ApprovalTokenRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.cancel(body.approval)


@router.post("/rollback")
def rollback(body: repairs.RollbackRequest, request: Request, response: Response) -> dict:
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.rollback(body.repair_id)
