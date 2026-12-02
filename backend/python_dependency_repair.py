"""Offline dependency repair for a disposable virtual environment owned by the app."""

import base64
import hashlib
import json
import os
import platform
import secrets
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StrictBool

from backend import diagnostics, repairs

ACTION = "restore-test-python-dependency"
PACKAGE = "it-support-repair-sample"
MODULE = "it_support_repair_sample"
VERSION = "1.0.0"
MARKER = "it-support-offline-fixture"
STATES = {
    "idle": "Create a test environment with one missing dependency.",
    "missing": "The required test package is missing from this virtual environment.",
    "verified": "The expected version is installed and the import check passed.",
    "unavailable": "The app could not verify the expected test environment or package.",
    "unsupported": "This test repair is available on macOS.",
}

PROBE = """
import importlib
import importlib.metadata
import json
import os
import sys

environment, distribution, module_name, marker = sys.argv[1:]
if os.path.realpath(sys.prefix) != os.path.realpath(environment) or sys.prefix == sys.base_prefix:
    raise SystemExit(1)
try:
    version = importlib.metadata.version(distribution)
except importlib.metadata.PackageNotFoundError:
    version = None
try:
    module = importlib.import_module(module_name)
except ImportError:
    imported = False
else:
    imported = getattr(module, "REPAIR_MARKER", None) == marker
print(json.dumps({"version": version, "import_ok": imported}))
"""


def make_wheel(directory: Path) -> Path:
    """Create the fixed local fixture wheel. No package name or source comes from the request."""
    info = f"{MODULE}-{VERSION}.dist-info"
    files = {
        f"{MODULE}/__init__.py": f"REPAIR_MARKER = {MARKER!r}\n",
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {PACKAGE}\nVersion: {VERSION}\n\n",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    path = directory / f"{MODULE}-{VERSION}-py3-none-any.whl"
    with ZipFile(path, "w") as wheel:
        rows = []
        for name, content in files.items():
            data = content.encode("utf-8")
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            rows.append(f"{name},sha256={digest},{len(data)}")
            wheel.writestr(name, data)
        wheel.writestr(f"{info}/RECORD", "\n".join([*rows, f"{info}/RECORD,,", ""]))
    return path


def run_local(args: list[str], directory: Path, timeout: int) -> str:
    env = {name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR") if name in os.environ}
    env["PIP_CONFIG_FILE"] = os.devnull
    try:
        result = subprocess.run(args, cwd=directory, env=env, capture_output=True, check=True,
                                text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        raise HTTPException(503, "The local Python test operation failed. Try the action again.") from error
    return result.stdout


def create_environment(path: Path) -> None:
    run_local([sys.executable, "-I", "-m", "venv", str(path)], path.parent, timeout=30)


def install_wheel(path: Path, wheel: Path) -> None:
    run_local([
        str(path / "bin/python"), "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
        "install", "--no-index", "--no-deps", "--no-cache-dir", str(wheel),
    ], path.parent, timeout=30)


@dataclass(frozen=True)
class Reading:
    state: str
    version: str | None = None
    import_ok: bool = False


def measure(path: Path) -> Reading:
    raw = run_local([str(path / "bin/python"), "-I", "-c", PROBE, str(path), PACKAGE, MODULE, MARKER],
                    path.parent, timeout=5)
    try:
        info = json.loads(raw)
        version, import_ok = info["version"], info["import_ok"]
    except (TypeError, ValueError, KeyError) as error:
        raise HTTPException(503, STATES["unavailable"]) from error
    if version is None and import_ok is False:
        return Reading("missing")
    if version == VERSION and import_ok is True:
        return Reading("verified", version, True)
    return Reading("unavailable", version, import_ok is True)


class PythonDependencyRepair:
    def __init__(self, audit_dir: Path):
        self.audit_dir = audit_dir
        self.lock = Lock()
        self.workspace: tempfile.TemporaryDirectory | None = None
        self.active: Path | None = None
        self.replacement: tempfile.TemporaryDirectory | None = None
        self.approval: tuple[str, float, tuple[Path, int, int]] | None = None
        self.repair_id: str | None = None

    def observe(self) -> Reading:
        if platform.system() != "Darwin":
            return Reading("unsupported")
        if self.active is None:
            return Reading("idle")
        try:
            return measure(self.active)
        except HTTPException:
            return Reading("unavailable")

    def snapshot(self, reading: Reading) -> dict:
        return {"state": reading.state, "message": STATES[reading.state], "package": PACKAGE,
                "expected_version": VERSION, "installed_version": reading.version, "import_ok": reading.import_ok,
                "can_repair": reading.state == "missing" and self.repair_id is None,
                "rollback_id": self.repair_id}

    def status(self) -> dict:
        with self.lock:
            return self.snapshot(self.observe())

    def record_before(self, repair_id: str, event: str, before: str) -> None:
        try:
            repairs.write_audit(self.audit_dir, ACTION, repair_id, event, before=before, risk="low")
        except OSError as error:
            raise HTTPException(503, "The before state could not be recorded. Try the action again.") from error

    def result(self, repair_id: str, event: str, before: str, reading: Reading) -> dict:
        result = self.snapshot(reading)
        try:
            repairs.write_audit(self.audit_dir, ACTION, repair_id, event, before=before, after=reading.state)
        except OSError:
            result["audit_warning"] = "The outcome could not be written to the audit log."
        return result

    def seed(self) -> dict:
        with self.lock:
            before = self.observe().state
            if before != "idle":
                raise HTTPException(409, STATES[before])
            event_id = secrets.token_urlsafe(24)
            self.record_before(event_id, "create_approved", before)
            workspace = tempfile.TemporaryDirectory(prefix="it-support-python-")
            path = Path(workspace.name) / "original"
            try:
                create_environment(path)
                reading = measure(path)
                if reading.state != "missing":
                    raise HTTPException(503, "The app could not establish the missing-package test condition.")
            except HTTPException:
                workspace.cleanup()
                self.result(event_id, "create_failed", before, Reading("idle"))
                raise
            self.workspace = workspace
            self.active = path
            return self.result(event_id, "created", before, reading)

    def target_identity(self) -> tuple[Path, int, int] | None:
        if self.active is None:
            return None
        try:
            details = self.active.stat()
        except OSError:
            return None
        return self.active, details.st_dev, details.st_ino

    def preview(self) -> dict:
        with self.lock:
            reading = self.observe()
            target = self.target_identity()
            if reading.state != "missing" or self.repair_id or target is None:
                raise HTTPException(409, "Create a missing-dependency test before approving the repair.")
            token = secrets.token_urlsafe(32)
            self.approval = (token, time.monotonic() + repairs.PREVIEW_SECONDS, target)
            return self.snapshot(reading) | {"approval": token}

    def cancel(self, token: str) -> dict:
        with self.lock:
            if self.approval and secrets.compare_digest(self.approval[0], token):
                self.approval = None
            return {"canceled": True}

    def execute(self, token: str) -> dict:
        with self.lock:
            if not self.approval or not secrets.compare_digest(self.approval[0], token):
                raise HTTPException(409, "Review the repair before approving it.")
            _, expiry, target = self.approval
            self.approval = None
            if time.monotonic() >= expiry or target != self.target_identity():
                raise HTTPException(409, "The preview expired or the test environment changed. Check it again.")
            before = self.observe().state
            if before != "missing" or not self.workspace or self.repair_id:
                raise HTTPException(409, "The preview expired or the test environment changed. Check it again.")
            repair_id = secrets.token_urlsafe(24)
            self.record_before(repair_id, "install_approved", before)
            staged = tempfile.TemporaryDirectory(prefix="replacement-", dir=self.workspace.name)
            directory = Path(staged.name)
            path = directory / "venv"
            try:
                create_environment(path)
                install_wheel(path, make_wheel(directory))
                reading = measure(path)
                if reading.state != "verified":
                    raise HTTPException(503, "The replacement did not pass the version and import checks.")
            except (HTTPException, OSError) as error:
                staged.cleanup()
                self.result(repair_id, "install_failed", before, self.observe())
                if isinstance(error, HTTPException):
                    raise
                raise HTTPException(503, "The app could not prepare the offline test package.") from error
            self.replacement = staged
            self.active = path
            self.repair_id = repair_id
            return self.result(repair_id, "verified", before, reading)

    def rollback(self, repair_id: str) -> dict:
        with self.lock:
            if not self.workspace or not self.repair_id or not secrets.compare_digest(self.repair_id, repair_id):
                raise HTTPException(409, "There is no matching dependency repair to undo.")
            original = Path(self.workspace.name) / "original"
            reading = measure(original)
            if reading.state != "missing":
                raise HTTPException(409, "The original test environment did not match its saved before state.")
            before = self.observe().state
            self.record_before(repair_id, "undo_approved", before)
            self.active = original
            self.repair_id = None
            if self.replacement:
                self.replacement.cleanup()
                self.replacement = None
            return self.result(repair_id, "rolled_back", before, reading)

    def clear(self) -> None:
        if self.replacement:
            self.replacement.cleanup()
        if self.workspace:
            self.workspace.cleanup()
        self.workspace = self.active = self.replacement = None
        self.approval = self.repair_id = None

    def reset(self) -> dict:
        with self.lock:
            if not self.workspace:
                raise HTTPException(409, "There is no test environment to clean up.")
            before = self.observe().state
            event_id = secrets.token_urlsafe(24)
            self.record_before(event_id, "cleanup_approved", before)
            self.clear()
            return self.result(event_id, "cleaned_up", before, Reading("idle"))

    def close(self) -> None:
        with self.lock:
            self.clear()


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: StrictBool


router = APIRouter(prefix="/repairs/python-dependency", tags=["repairs"])
manager = PythonDependencyRepair(repairs.PROJECT / ".repair-state")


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
