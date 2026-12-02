"""Install a fixed catalog of developer tools after local approval."""

import os
import platform
import re
import secrets
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend import diagnostics, repairs


@dataclass(frozen=True)
class Package:
    label: str
    brew: str | None
    winget: str | None
    executables: tuple[str, ...] = ()


CATALOG = {
    "python-312": Package("Python 3.12", "python@3.12", "Python.Python.3.12", ("python3.12",)),
    "python-313": Package("Python 3.13", "python@3.13", "Python.Python.3.13", ("python3.13",)),
    "git": Package("Git", "git", "Git.Git", ("git",)),
    "node-22": Package("Node.js 22 and npm", "node@22", None, ("node", "npm")),
    "node-24": Package("Node.js 24 and npm", "node@24", None, ("node", "npm")),
    "node-lts": Package("Node.js LTS and npm", None, "OpenJS.NodeJS.LTS"),
    "java-21": Package("Java 21 JDK", "openjdk@21", "Microsoft.OpenJDK.21", ("java", "javac")),
    "cpp": Package("C and C++ compilers (LLVM)", "llvm", "LLVM.LLVM", ("clang", "clang++")),
    "sqlite": Package("SQLite CLI", "sqlite", "SQLite.SQLite", ("sqlite3",)),
    "postgres-17": Package("PostgreSQL 17", "postgresql@17", "PostgreSQL.PostgreSQL.17", ("psql", "postgres")),
}


@dataclass(frozen=True)
class Manager:
    name: str
    executable: Path


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    version: Annotated[str, StringConstraints(pattern=r"^[0-9][A-Za-z0-9.+_-]{0,39}$")] | None = None


def platform_manager(system: str) -> Manager | None:
    if system == "Darwin":
        candidates = (Path("/opt/homebrew/bin/brew"), Path("/usr/local/bin/brew"))
        manager = "Homebrew"
    elif system == "Windows":
        home = Path(os.environ.get("LOCALAPPDATA", ""))
        candidates = (home / "Microsoft" / "WindowsApps" / "winget.exe",) if home.is_absolute() else ()
        manager = "WinGet"
    else:
        return None
    for path in candidates:
        if path.is_file() or (manager == "WinGet" and path.exists()):
            return Manager(manager, path)
    return None


def package_id(package: Package, system: str) -> str | None:
    return {"Darwin": package.brew, "Windows": package.winget}.get(system)


def manager_env(manager: Manager, binary: Path | None = None) -> dict:
    env = {key: value for key, value in os.environ.items() if not key.startswith("HOMEBREW_")}
    if manager.name == "Homebrew":
        paths = [str(manager.executable.parent), "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
        if binary:
            paths.insert(0, str(binary))
        env.update(PATH=os.pathsep.join(paths), HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_INSTALL_UPGRADE="1",
                   HOMEBREW_NO_INSTALL_CLEANUP="1", HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK="1",
                   HOMEBREW_NO_ENV_HINTS="1", HOMEBREW_NO_ANALYTICS="1")
    return env


def run_manager(manager: Manager, args: list[str], *, install: bool = False):
    with TemporaryDirectory(prefix="it-support-developer-setup-") as work:
        return subprocess.run(
            [str(manager.executable), *args], cwd=work, env=manager_env(manager),
            timeout=1800 if install else 10, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL if install else subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, errors="replace", check=False,
        )


def installed_version(manager: Manager, identifier: str) -> str | None:
    if manager.name == "Homebrew":
        result = run_manager(manager, ["list", "--versions", "--formula", identifier])
        match = re.search(rf"^{re.escape(identifier)}[ \t]+([^\r\n]+)", result.stdout, re.M)
        if match:
            return match[1].strip()
        if result.returncode in {0, 1} and not result.stdout.strip():
            return None
    else:
        result = run_manager(manager, ["list", "--id", identifier, "--exact", "--source", "winget", "--disable-interactivity"])
        match = re.search(rf"(?:^|\s){re.escape(identifier)}[ \t]+(\S+)", result.stdout, re.I | re.M)
        if match and result.returncode == 0:
            return match[1]
        if (result.returncode & 0xFFFFFFFF) == 0x8A150014:
            return None
    raise HTTPException(503, "The package manager could not confirm the installed version. Check its availability and source setup.")


def install_arguments(manager: Manager, identifier: str, version: str | None) -> list[str]:
    if manager.name == "Homebrew":
        return ["install", "--formula", f"homebrew/core/{identifier}"]
    return ["install", "--id", identifier, "--exact", "--source", "winget", "--no-upgrade", "--interactive",
            "--accept-source-agreements", "--accept-package-agreements",
            *(["--version", version] if version else [])]


def verify_executables(manager, identifier, package):
    if manager.name != "Homebrew":
        return {"executables": [], "usage": "Open a new terminal to use the executables provided by the Windows installer."}
    binary = manager.executable.parent.parent / "opt" / identifier / "bin"
    checks = []
    for name in package.executables:
        path = binary / name
        try:
            result = subprocess.run(
                [str(path), "--version"], env=manager_env(manager, binary), cwd=manager.executable.parent,
                capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=7, check=False,
            )
            output = result.stdout or result.stderr
            version = output.splitlines()[0].strip()[:160] if result.returncode == 0 and output.strip() else ""
        except (OSError, subprocess.SubprocessError):
            version = ""
        checks.append({"name": name, "path": str(path), "version": version or None})
    return {"executables": checks, "bin": str(binary)}


@dataclass(frozen=True)
class Offer:
    token: str
    expires: float
    selection: Selection
    manager: Manager
    identifier: str


def select_package(selection: Selection):
    system = platform.system()
    package = CATALOG.get(selection.tool)
    identifier = package_id(package, system) if package else None
    manager = platform_manager(system)
    if not identifier:
        raise HTTPException(422, "Choose a developer tool available for this operating system.")
    if not manager:
        raise HTTPException(409, "Install the operating system's package manager before using Developer setup.")
    if selection.version is not None and manager.name != "WinGet":
        raise HTTPException(422, "Choose a supported Homebrew version channel on macOS.")
    return manager, package, identifier


router = APIRouter(prefix="/repairs/developer", tags=["repairs"])
lock = Lock()
offers: dict[str, Offer] = {}
job: dict = {"state": "idle"}


@router.get("/status")
def status(request: Request, response: Response):
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    system = platform.system()
    manager = platform_manager(system)
    with lock:
        current_job = job.copy()
    return {"system": system, "manager": manager.name if manager else None, "job": current_job,
            "tools": [{"id": tool, "label": item.label, "package": identifier}
                      for tool, item in CATALOG.items() if (identifier := package_id(item, system))]}


@router.post("/preview")
def preview(selection: Selection, request: Request, response: Response):
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    manager, package, identifier = select_package(selection)
    with lock:
        if job["state"] == "running":
            raise HTTPException(409, "A setup is already running.")
    try:
        installed = installed_version(manager, identifier)
    except (OSError, subprocess.SubprocessError) as error:
        raise HTTPException(503, "The package manager could not check the current installation.") from error
    if installed:
        return {"tool": package.label, "package": identifier, "manager": manager.name, "installed": installed,
                **verify_executables(manager, identifier, package)}
    with lock:
        if job["state"] == "running":
            raise HTTPException(409, "A setup is already running.")
        now = time.monotonic()
        for key, item in list(offers.items()):
            if item.expires <= now:
                offers.pop(key)
        if len(offers) >= 32:
            raise HTTPException(429, "Too many previews are open. Wait for an earlier preview to expire.")
        token = secrets.token_urlsafe(24)
        offers[token] = Offer(token, now + 90, selection, manager, identifier)
    return {"tool": package.label, "package": identifier, "manager": manager.name, "approval": token,
            "version": selection.version or "Current release in selected channel", "expires_in": 90}


def run_install(offer: Offer):
    manager, identifier = offer.manager, offer.identifier
    package = CATALOG[offer.selection.tool]
    result = {"state": "failed", "tool": package.label, "message": "The installation could not be verified."}
    try:
        before = installed_version(manager, identifier)
        if before:
            result["message"] = "The package was installed after preview. Check the current version again."
        else:
            completed = run_manager(manager, install_arguments(manager, identifier, offer.selection.version), install=True)
            installed = installed_version(manager, identifier)
            if completed.returncode:
                result["message"] = "The installer did not complete successfully. Check the package manager or installer and retry."
            elif not installed or (offer.selection.version and installed != offer.selection.version):
                result["message"] = "The manager did not report the selected version after installation."
            else:
                verified = verify_executables(manager, identifier, package)
                checked = all(item["version"] for item in verified["executables"])
                result = {"state": "installed" if checked else "verification_incomplete",
                          "tool": package.label, "installed": installed, **verified}
    except (HTTPException, OSError, subprocess.SubprocessError) as error:
        result["message"] = ("Developer setup timed out. Check the package manager before retrying."
                             if isinstance(error, subprocess.TimeoutExpired) else
                             "The package manager could not complete or verify setup. Check its status before retrying.")
    finally:
        with lock:
            job.clear()
            job.update(result)


@router.post("/execute")
def execute(body: repairs.ApprovalRequest, request: Request, response: Response):
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    with lock:
        if job["state"] == "running":
            raise HTTPException(409, "A setup is already running.")
        offer = offers.pop(body.approval, None)
        if not offer or not secrets.compare_digest(offer.token, body.approval) or offer.expires <= time.monotonic():
            raise HTTPException(409, "The preview expired. Review the installation again.")
        if platform_manager(platform.system()) != offer.manager:
            raise HTTPException(409, "The package manager changed since preview.")
        job.clear()
        job.update(state="running", tool=CATALOG[offer.selection.tool].label)
        offers.clear()
        try:
            Thread(target=run_install, args=(offer,), daemon=True).start()
        except RuntimeError as error:
            job.update(state="failed", message="The installation task could not start. Review the setup again.")
            raise HTTPException(503, job["message"]) from error
        return job.copy()


@router.post("/cancel")
def cancel(body: repairs.ApprovalTokenRequest, request: Request, response: Response):
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    with lock:
        offers.pop(body.approval, None)
    return {"canceled": True}
