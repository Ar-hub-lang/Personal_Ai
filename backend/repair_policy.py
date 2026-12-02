"""Allowlisted repairs and private local audit data."""

import json
import os
import re
import stat
from pathlib import Path

ACTIONS = {
    "restore-wifi-proxy": ("Restore a saved Wi-Fi proxy", "Current Mac Wi-Fi service, manual HTTP or HTTPS",
                           "Restore the previous effective manual proxy setting."),
    "turn-on-macos-wifi": ("Turn on Wi-Fi", "Current Mac Wi-Fi adapter", "Restore the previous Off state."),
    "restore-automatic-wifi-dns": ("Restore automatic Wi-Fi DNS", "Current Mac Wi-Fi service",
                                  "Restore the previously saved DNS server list."),
    "show-finder-filename-extensions": ("Show all filename extensions", "Current Mac user",
                                        "Restore the previous filename-extension preference."),
    "start-local-ollama": ("Start local Ollama", "App service", "Stop the instance started by the repair."),
    "enable-repair-demo-details": ("Restore the macOS demo setting", "Disposable test", "Restore the saved value."),
    "free-owned-test-port": ("Release a test TCP port", "Disposable test", "Restart the app-owned listener."),
    "restore-test-python-dependency": ("Restore a missing test dependency", "Disposable test",
                                       "Use the original virtual environment."),
    "restore-sqlite-test-fixture": ("Restore a test SQLite database", "Disposable test",
                                   "Restore the exact before image."),
    "restore-dns-test-fixture": ("Restore a test DNS profile", "Disposable test", "Restore the saved test profile."),
}
NETWORK_ACTIONS = {"turn-on-macos-wifi", "restore-automatic-wifi-dns", "restore-wifi-proxy"}
EVENTS = {
    "start_approved", "start_failed", "rollback_approved", "cleanup_incomplete",
    "create_approved", "create_failed", "created", "repair_approved", "repair_failed",
    "install_approved", "install_failed", "free_port_approved", "verified", "unverified",
    "undo_approved", "undo_failed", "rolled_back", "cleanup_approved", "cleaned_up",
} | {f"{action}_{suffix}" for action in ("seed_demo", "repair_demo", "auto_repair_demo", "undo_demo", "clean_demo")
     for suffix in ("approved", "result")}
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{20,64}\Z")
STATES = {"blocked", "free", "idle", "managed_unavailable", "missing", "missing_runtime", "off",
          "offline", "on", "owned", "ready", "unavailable", "unknown", "unset", "unsupported",
          "verified", "fault", "port_busy", "custom", "automatic"}


def private_directory(directory: Path, create: bool = False) -> None:
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if (directory.resolve() != directory or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise OSError("Expected a private local directory.")


def private_file(info: os.stat_result) -> None:
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise OSError("Expected a private local file.")


def audit_details(details: dict[str, str]) -> dict[str, str]:
    clean = {key: details[key] for key in ("before", "after") if details.get(key) in STATES}
    for key, allowed in (("risk", {"low", "medium"}), ("result", {"verified", "unverified"})):
        if details.get(key) in allowed:
            clean[key] = details[key]
    port = details.get("port", "")
    if re.fullmatch(r"[0-9]{1,5}", port) and 1 <= int(port) <= 65535:
        clean["port"] = port
    return clean


def catalog() -> list[dict]:
    return [{"action": action, "title": title, "scope": scope,
             "risk": "medium" if action in NETWORK_ACTIONS else "low", "rollback": rollback}
            for action, (title, scope, rollback) in ACTIONS.items()]


def recent_events(directory: Path) -> list[dict]:
    try:
        private_directory(directory)
        descriptor = os.open(directory / "events.jsonl", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return []
    events = []
    with os.fdopen(descriptor, "rb") as file:
        info = os.fstat(file.fileno())
        private_file(info)
        offset = max(0, info.st_size - 65536)
        file.seek(offset)
        lines = file.read(65536).splitlines()
    for line in reversed(lines[1:] if offset else lines):
        try:
            data = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("action"), str) or data["action"] not in ACTIONS:
            continue
        event = data.get("event")
        timestamp = data.get("time")
        if not isinstance(event, str) or event not in EVENTS or not isinstance(timestamp, str):
            continue
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?\+00:00", timestamp):
            continue
        clean = audit_details({key: value for key, value in data.items() if isinstance(value, str)})
        clean.pop("port", None)
        events.append({"action": ACTIONS[data["action"]][0], "event": event, "time": timestamp, **clean})
        if len(events) == 20:
            break
    return events
