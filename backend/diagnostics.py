"""On-demand, read-only checks for the computer running IT Support."""

import json
import os
import platform
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import time
from contextlib import closing
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated, Callable

from fastapi import APIRouter, HTTPException, Request, Response
from packaging.requirements import InvalidRequirement, Requirement
from packaging.version import InvalidVersion
from pydantic import BaseModel, ConfigDict, Field

from backend import documents, network_diagnostics, windows_diagnostics
from backend.diagnostic_explanations import sign_finding
from backend.diagnostic_result import CheckUnavailable, Finding
from backend.local_settings import OLLAMA_PORT, local_port

PROJECT = Path(__file__).resolve().parents[1]
LOOPBACK_NAMES = {"127.0.0.1", "::1", "localhost"}
DNS_TEST_NAME = network_diagnostics.TEST_HOST
CHECK_SLOTS = BoundedSemaphore(2)


@dataclass(frozen=True)
class Check:
    feature: int
    label: str
    run: Callable[..., Finding | tuple[Finding, dict[str, str]]]


def command(*args: str, timeout: int = 5, accepted: tuple[int, ...] = (0,)) -> str:
    env = os.environ.copy() if platform.system() == "Windows" else {
        "HOME": str(Path.home()),
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
    }
    env.update(LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    result = subprocess.run(
        args, cwd=PROJECT, capture_output=True, text=True, errors="replace", timeout=timeout, env=env,
    )
    if result.returncode not in accepted or (result.returncode != 0 and result.stderr.strip()):
        raise CheckUnavailable(f"{Path(args[0]).name} could not complete the check.")
    return result.stdout.strip() if result.returncode == 0 else ""


def sysctl(name: str) -> str:
    return command("/usr/sbin/sysctl", "-n", name)


def machine() -> Finding:
    version = platform.mac_ver()[0]
    return Finding("Detected the host and operating system.", {
        "OS": f"macOS {version}", "Architecture": platform.machine(),
        "Model": sysctl("hw.model"), "Logical CPUs": os.cpu_count() or 0,
    })


def cpu() -> Finding:
    samples = re.findall(
        r"CPU usage: (\d+(?:\.\d+)?)% user,\s*(\d+(?:\.\d+)?)% sys,\s*(\d+(?:\.\d+)?)% idle",
        command("/usr/bin/top", "-l", "2", "-n", "0", "-s", "1"),
    )
    if len(samples) < 2:
        raise CheckUnavailable("macOS did not return two CPU samples.")
    user, system, idle = map(float, samples[-1])
    busy = round(100 - idle, 2)
    return Finding("Sampled CPU usage over one second.", {
        "Busy %": busy, "User %": user, "System %": system, "Idle %": idle,
    }, "attention" if busy >= 90 else "ok")


def memory() -> Finding:
    pressure = command("/usr/bin/memory_pressure", "-Q")
    match = re.search(r"System-wide memory free percentage:\s*(\d+)%", pressure)
    if not match:
        raise CheckUnavailable("macOS did not return its memory pressure estimate.")
    free = int(match[1])
    return Finding("Read physical RAM and macOS’s memory pressure estimate.", {
        "Physical RAM (GiB)": round(int(sysctl("hw.memsize")) / 2**30, 2),
        "macOS memory free estimate %": free,
    }, "attention" if free < 15 else "ok")


def disk() -> Finding:
    total, used, free = shutil.disk_usage(PROJECT)
    used_pct = round(100 * used / total, 1)
    return Finding("Measured the volume that holds the IT Support project.", {
        "Capacity (GiB)": round(total / 2**30, 2), "Available (GiB)": round(free / 2**30, 2),
        "Used %": used_pct,
    }, "attention" if free < 5 * 2**30 or used_pct >= 90 else "ok")


def default_interface(family: str) -> str:
    output = command("/sbin/route", "-n", "get", family, "default", accepted=(0, 1))
    match = re.search(r"^\s*interface:\s*(\S+)", output, re.M)
    return match[1] if match else ""


def network() -> Finding:
    routes = {}
    for family in ("inet", "inet6"):
        try:
            routes[family] = default_interface(f"-{family}")
        except CheckUnavailable:
            routes[family] = ""
    details = {label: routes[family] or "No default interface reported"
               for family, label in (("inet", "IPv4"), ("inet6", "IPv6"))}
    if not any(routes.values()):
        return Finding("No default network route was found.", details, "attention")
    return Finding("Found a default network route.", details)


def dns() -> Finding:
    config = command("/usr/sbin/scutil", "--dns")
    resolvers = len(re.findall(r"^resolver #\d+", config, re.M))
    answers = macos_dns_answers()
    return Finding(
        "The system resolver returned an address." if answers else "The system resolver returned no addresses.",
        {"Test hostname": DNS_TEST_NAME, "Configured resolver entries": resolvers, "Addresses returned": answers},
        "ok" if answers else "attention",
    )


def macos_dns_answers() -> int:
    return sum(len(addresses) for addresses in macos_dns_lookup().values())


def macos_dns_lookup() -> dict[str, tuple[str, ...]]:
    resolution = command("/usr/bin/dscacheutil", "-q", "host", "-a", "name", DNS_TEST_NAME)
    return {family: network_diagnostics.dns_addresses(re.findall(rf"^{field}:[ \t]*(\S+)", resolution, re.M))
            for family, field in (("ipv4", "ip_address"), ("ipv6", "ipv6_address"))}


def connectivity(probe_internet: bool) -> tuple[Finding, dict[str, str]]:
    if platform.system() == "Windows":
        inventory = network_diagnostics.windows_inventory(windows_diagnostics.powershell)
        resolve = windows_diagnostics.dns_answers
        curl = str(windows_diagnostics.WINDOWS_ROOT / "System32" / "curl.exe")
    else:
        inventory = network_diagnostics.macos_inventory(command)
        resolve = macos_dns_answers
        curl = "/usr/bin/curl"
    finding = network_diagnostics.assess(
        inventory, probe=probe_internet, resolve=resolve,
        https=lambda: network_diagnostics.https_status(command, curl),
    )
    return finding, network_diagnostics.private_details(inventory)


def listeners(port: int) -> list[str]:
    # A listener can report multiple sockets. Deduplicate by process ID.
    lines = command("/usr/sbin/lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc", accepted=(0, 1))
    processes = {}
    pid = None
    for line in lines.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid = line[1:]
        elif line.startswith("c") and pid is not None:
            processes[pid] = line[1:]
    return [f"{name} (PID {pid})" for pid, name in list(processes.items())[:8]]


def available_loopback_port(excluded: set[int]) -> int | None:
    for candidate in (8001, 8002, 8080, 8081, 8888, 9000):
        if candidate in excluded:
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
                listener.bind(("127.0.0.1", candidate))
            return candidate
        except OSError:
            continue
    return None


def expected_listener(port: int, api_port: int, owners: list[str]) -> str | None:
    if not owners:
        return None
    if port == api_port:
        pids = {int(match[1]) for owner in owners if (match := re.search(r"\(PID (\d+)\)$", owner))}
        if os.getpid() in pids and len(pids) == len(owners) and pids <= {os.getpid(), os.getppid()}:
            return "IT Support"
    if port == OLLAMA_PORT and all(re.fullmatch(r"ollama(?:\.exe)? \(PID \d+\)", owner, re.I)
                                   for owner in owners):
        return "Ollama"
    return None


def ports(port: int | None) -> Finding:
    api_port = local_port("PERSONAL_AI_API_PORT", 8000)
    targets = [port] if port is not None else sorted({api_port, OLLAMA_PORT})
    owners = windows_diagnostics.listeners(targets) if platform.system() == "Windows" else {
        target: listeners(target) for target in targets
    }
    details = {f"TCP {target}": ", ".join(owners[target]) or "No visible listener" for target in targets}
    if port is not None and owners[port]:
        expected = expected_listener(port, api_port, owners[port])
        if expected:
            details["Expected listener"] = expected
            return Finding(f"{expected} is expected to listen on TCP {port}.", details)
        candidate = available_loopback_port({api_port, OLLAMA_PORT, port})
        if candidate is not None:
            details["Suggested IPv4 loopback port"] = candidate
        return Finding(f"TCP {port} has a visible listener. If another app needs that port, use a different one.", details)
    return Finding("Checked TCP listeners and their process owners.", details)


def processes() -> Finding:
    output = command("/bin/ps", "-axo", "pid=,pcpu=,pmem=,comm=")
    rows = []
    for line in output.splitlines():
        columns = line.split(None, 3)
        if len(columns) == 4 and columns[0].isdigit():
            pid, cpu_value, memory_value, executable = columns
            rows.append((float(cpu_value), float(memory_value), int(pid), Path(executable).name))
    if not rows:
        raise CheckUnavailable("No process measurements were returned.")
    highest = sorted(rows, reverse=True)[:5]
    return Finding("Listed the five visible processes with the highest sampled CPU usage.", {
        f"{name} (PID {pid})": f"{cpu_value:g}% CPU, {memory_value:g}% RAM"
        for cpu_value, memory_value, pid, name in highest
    })


def system_logs() -> Finding:
    output = command(
        "/usr/bin/log", "show", "--last", "2m", "--no-pager", "--style", "ndjson",
        "--predicate", '(logType == "error" OR logType == "fault")', timeout=10,
    )
    counts = {"Error": 0, "Fault": 0}
    for row in output.splitlines():
        try:
            level = json.loads(row).get("messageType")
        except (ValueError, AttributeError):
            continue
        if level in counts:
            counts[level] += 1
    return Finding("Counted macOS log errors and faults from the last two minutes.", {
        "Errors": counts["Error"], "Faults": counts["Fault"],
    })


def git() -> Finding:
    binary = shutil.which("git.exe") if platform.system() == "Windows" else "/usr/bin/git"
    if not binary:
        raise CheckUnavailable("Git was not found on PATH.")
    args = (binary, "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(PROJECT))
    try:
        head = command(*args, "rev-parse", "--short", "HEAD")
    except CheckUnavailable:
        head = "No readable commit"
    branch = command(*args, "branch", "--show-current")
    conflicts = {row.split("\t", 1)[-1] for row in command(*args, "ls-files", "-u").splitlines()}
    git_dirs = command(
        *args, "rev-parse", "--path-format=absolute",
        "--git-path", "MERGE_HEAD", "--git-path", "rebase-merge",
        "--git-path", "rebase-apply", "--git-path", "CHERRY_PICK_HEAD", "--git-path", "index.lock",
    ).splitlines()
    operations = [Path(path).name for path in git_dirs[:-1] if Path(path).exists()]
    index_locked = Path(git_dirs[-1]).exists()
    worktree_changed = bool(command(
        *args, "status", "--porcelain=v1", "--untracked-files=normal", "--ignore-submodules=dirty",
    ))
    local_config_keys = command(*args, "config", "--local", "--list", "--name-only", "--null").split("\0")
    return Finding("Checked the Git branch, worktree, index and repository-local author setting.", {
        "Branch": branch or "Detached HEAD", "Commit": head,
        "Files with unresolved conflicts": len(conflicts), "In-progress markers": ", ".join(operations) or "None",
        "Worktree has changes": worktree_changed, "Index lock present": index_locked,
        "Repository-local author name set": "user.name" in local_config_keys,
    }, "attention" if conflicts or operations or not branch or worktree_changed or index_locked else "ok")


def python_environment() -> Finding:
    in_venv = sys.prefix != sys.base_prefix
    details = {
        "Version": platform.python_version(), "Virtual environment": in_venv,
        "Environment": Path(sys.prefix).name,
    }
    requirements = PROJECT / "requirements.txt"
    if not requirements.is_file():
        return Finding("Inspected the Python runtime serving IT Support. No requirements.txt was found.",
                       details, "ok" if in_venv else "attention")
    missing = []
    conflicts = []
    comparisons = {}
    checked = skipped = 0
    for line in requirements.read_text(encoding="utf-8-sig").splitlines():
        declaration = re.split(r"\s+#", line, maxsplit=1)[0].strip()
        if not declaration or declaration.startswith("#"):
            continue
        try:
            requirement = Requirement(declaration)
        except InvalidRequirement:
            skipped += 1
            continue
        if requirement.marker and not requirement.marker.evaluate():
            continue
        if requirement.url or requirement.extras:
            skipped += 1
            continue

        checked += 1
        installed = "Missing"
        mismatch = True
        try:
            installed = metadata.version(requirement.name)
            mismatch = not requirement.specifier.contains(installed, prereleases=True)
            if mismatch:
                conflicts.append(requirement.name)
        except metadata.PackageNotFoundError:
            missing.append(requirement.name)
        except InvalidVersion:
            conflicts.append(requirement.name)
        if mismatch and len(comparisons) < 16:
            name = requirement.name[:100]
            comparisons[f"Required · {name}"] = str(requirement.specifier)[:120] or "Any version"
            comparisons[f"Installed · {name}"] = installed[:120]
    details.update({
        "Direct requirements checked": checked,
        "Missing packages": len(missing), "Packages outside required versions": len(conflicts),
        "Requirements not checked": skipped,
    })
    if missing:
        details["Example missing packages"] = ", ".join(missing[:4])
    if conflicts:
        details["Example version mismatches"] = ", ".join(conflicts[:4])
    details.update(comparisons)
    return Finding("Compared the serving Python environment with its direct requirements.",
                   details, "attention" if missing or conflicts or skipped or not in_venv else "ok")


def node() -> Finding:
    tools = ("node", "npm")
    executables = ("node.exe", "npm.cmd") if platform.system() == "Windows" else tools
    paths = {name: shutil.which(executable) for name, executable in zip(tools, executables)}
    details = {name: command(path, "--version") if path else "Not found"
               for name, path in paths.items()}
    manifest = PROJECT / "package.json"
    if not manifest.is_file():
        return Finding("Checked Node.js and npm versions. The project has no package.json.",
                       details, "ok" if all(paths.values()) else "unavailable")

    try:
        package = node_metadata(manifest)
        dependencies = package.get("dependencies", {})
        optional = package.get("optionalDependencies", {})
        if not isinstance(dependencies, dict) or not isinstance(optional, dict):
            raise ValueError("Invalid dependency map")
        required = sorted(dependencies.keys() - optional.keys())
        if any(not re.fullmatch(r"(?:@[\w~-][\w.~-]*/)?[\w~-][\w.~-]*", name, re.ASCII)
               or not isinstance(dependencies[name], str) for name in required):
            raise ValueError("Invalid package declaration")
    except (OSError, ValueError):
        return Finding("The project's package.json could not be read or validated.", details, "attention")

    missing = [name for name in required if not (PROJECT / "node_modules" / name / "package.json").is_file()]
    details["Direct runtime packages checked"] = len(required)
    details["Missing direct runtime packages"] = len(missing)
    if missing:
        details["Example missing runtime packages"] = ", ".join(missing[:4])

    lock = PROJECT / "package-lock.json"
    lock_invalid = False
    if lock.is_file():
        try:
            lockfile = node_metadata(lock)
            format_version = lockfile.get("lockfileVersion")
            if type(format_version) is not int or format_version < 1:
                raise ValueError("Invalid lockfile version")
            if format_version in {2, 3} and not isinstance(lockfile.get("packages"), dict):
                raise ValueError("Missing lockfile package map")
        except (OSError, ValueError):
            lock_invalid = True
        details["npm lockfile"] = "Unreadable or invalid" if lock_invalid else "Readable"
    else:
        details["npm lockfile"] = "Not present"
    status = "attention" if missing or lock_invalid else ("ok" if all(paths.values()) else "unavailable")
    return Finding("Checked Node.js tooling, direct runtime packages and npm lockfile readability.", details, status)


def node_metadata(path: Path) -> dict:
    with path.open("r", encoding="utf-8-sig") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def database() -> Finding:
    index = documents.DATABASE_PATH.resolve()
    details = {"SQLite version": sqlite3.sqlite_version}
    try:
        if not stat.S_ISREG(index.stat().st_mode):
            return Finding("The configured SQLite index is not a regular file.", {**details, "Index status": "Unreadable"}, "unavailable")
    except FileNotFoundError:
        return Finding("The IT Support SQLite index has not been created.", {**details, "Index status": "Missing"}, "unavailable")
    except OSError:
        return Finding("The configured SQLite index could not be accessed.", {**details, "Index status": "Unreadable"}, "unavailable")
    deadline = time.monotonic() + 3

    def timed_out():
        return time.monotonic() >= deadline

    try:
        with closing(sqlite3.connect(f"{index.as_uri()}?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA query_only = ON")
            db.set_progress_handler(timed_out, 1000)
            details["Schema objects"] = db.execute("SELECT count(*) FROM sqlite_schema").fetchone()[0]
            integrity = db.execute("PRAGMA quick_check(1)").fetchone()
    except sqlite3.Error as error:
        code = (getattr(error, "sqlite_errorcode", 0) or 0) & 0xFF
        if code in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}:
            return Finding("SQLite reported damage in the active knowledge index.",
                           {**details, "Index status": "Damaged", "Quick integrity check": "Failed"}, "attention")
        if code == sqlite3.SQLITE_INTERRUPT:
            return Finding("The SQLite integrity check timed out.", {**details, "Index status": "Check timed out"}, "unavailable")
        if code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
            return Finding("SQLite is busy. Try again after the current operation finishes.",
                           {**details, "Index status": "Busy"}, "attention")
        return Finding("The IT Support SQLite index could not be read.", {**details, "Index status": "Unreadable"}, "unavailable")
    if integrity != ("ok",):
        return Finding("The active SQLite knowledge index failed its read-only integrity check.",
                       {**details, "Index status": "Damaged", "Quick integrity check": "Failed"}, "attention")
    return Finding("The active SQLite knowledge index opened and passed its read-only integrity check.",
                   {**details, "Index status": "Readable", "Quick integrity check": "Passed"})


def docker() -> Finding:
    cli = shutil.which("docker")
    sockets = (Path.home() / ".docker/run/docker.sock", Path("/var/run/docker.sock"))
    for location in sockets:
        if not location.is_socket():
            continue
        try:
            reply = command(
                "/usr/bin/curl", "--disable", "--silent", "--show-error", "--fail", "--noproxy", "*",
                "--max-time", "2", "--unix-socket", str(location), "http://localhost/_ping", timeout=3,
            )
        except CheckUnavailable:
            continue
        if reply == "OK":
            details = {"Docker CLI installed": bool(cli)}
            if cli:
                try:
                    output = command(cli, "--host", f"unix://{location}", "container", "ls", "--all",
                                     "--format", "{{.State}}", timeout=3)
                except (CheckUnavailable, OSError, subprocess.TimeoutExpired):
                    details["Container states"] = "Unavailable"
                else:
                    states = output.lower().splitlines()
                    details.update({
                        "Running containers": states.count("running"),
                        "Exited containers": states.count("exited"),
                        "Dead containers": states.count("dead"),
                    })
            return Finding("The local Docker engine responded.", details)
    return Finding("No local Docker engine responded.", {"Docker CLI installed": bool(cli)}, "unavailable")


CHECKS = {
    "hardware": Check(20, "Hardware and OS", machine),
    "cpu": Check(21, "CPU", cpu),
    "memory": Check(22, "RAM", memory),
    "disk": Check(23, "Disk space", disk),
    "network": Check(24, "Network routes", network),
    "connectivity": Check(24, "Wi-Fi & Internet", connectivity),
    "dns": Check(25, "DNS lookup", dns),
    "ports": Check(26, "TCP port usage", ports),
    "processes": Check(27, "Processes", processes),
    "logs": Check(28, "System log counts", system_logs),
    "git": Check(29, "Git", git),
    "python": Check(30, "Python environment", python_environment),
    "node": Check(31, "Node.js and npm", node),
    "database": Check(32, "SQLite connectivity", database),
    "docker": Check(33, "Docker engine", docker),
}


WINDOWS_CHECKS = {
    "hardware": windows_diagnostics.machine,
    "cpu": windows_diagnostics.cpu,
    "memory": windows_diagnostics.memory,
    "network": windows_diagnostics.network,
    "dns": windows_diagnostics.dns,
    "processes": windows_diagnostics.processes,
    "logs": windows_diagnostics.system_logs,
    "docker": windows_diagnostics.docker,
}


class DiagnosticRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check: Annotated[str, Field(min_length=1, max_length=32)]
    port: Annotated[int, Field(strict=True, ge=1, le=65535)] | None = None
    probe_internet: Annotated[bool, Field(strict=True)] = False


router = APIRouter(prefix="/diagnostics", tags=["diagnostics"])


def require_local(request: Request) -> None:
    # Check both the peer and the Host header so a public hostname cannot use DNS rebinding.
    origin = request.headers.get("origin")
    if (request.client is None or request.client.host not in LOOPBACK_NAMES
            or request.url.hostname not in LOOPBACK_NAMES
            or (origin and origin != f"{request.url.scheme}://{request.url.netloc}")):
        raise HTTPException(403, "Diagnostics are available only from the local app.")


@router.get("")
def diagnostic_catalog(request: Request) -> dict:
    require_local(request)
    return {"checks": [
        {"id": key, "feature": check.feature, "label": check.label}
        for key, check in CHECKS.items()
    ]}


@router.post("/run")
def run_diagnostic(request: Request, response: Response, body: DiagnosticRequest) -> dict:
    require_local(request)
    check = CHECKS.get(body.check)
    if check is None:
        raise HTTPException(422, "Choose a diagnostic from the list.")
    if body.port is not None and body.check != "ports":
        raise HTTPException(422, "The port field applies only to TCP port usage.")
    if body.probe_internet and body.check != "connectivity":
        raise HTTPException(422, "The internet probe applies only to Wi-Fi & Internet.")
    finding, local_details = collect_reading(body, check)
    response.headers["Cache-Control"] = "no-store"
    result = {"check": body.check, "feature": check.feature, "label": check.label, "finding": finding,
              "snapshot": sign_finding(body.check, finding, port=body.port)}
    if local_details is not None:
        result["local_details"] = local_details
    return result


def collect_reading(body: DiagnosticRequest, check: Check) -> tuple[Finding, dict[str, str] | None]:
    if not CHECK_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Other diagnostics are running. Try again in a moment.")
    local_details = None
    try:
        system = platform.system()
        if system not in {"Darwin", "Windows"}:
            finding = Finding("Diagnostics support macOS and Windows.", status="unavailable")
        elif body.check == "connectivity":
            finding, local_details = connectivity(body.probe_internet)
        else:
            collect = WINDOWS_CHECKS.get(body.check, check.run) if system == "Windows" else check.run
            finding = collect(body.port) if body.check == "ports" else collect()
    except subprocess.TimeoutExpired:
        finding = Finding("The check timed out.", status="unavailable")
    except CheckUnavailable as error:
        finding = Finding(str(error), status="unavailable")
    except (OSError, ValueError, TypeError, KeyError):
        finding = Finding("The local tool or its measurements are unavailable.", status="unavailable")
    finally:
        CHECK_SLOTS.release()
    return finding, local_details
