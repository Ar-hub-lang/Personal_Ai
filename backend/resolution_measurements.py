"""Identify actionable evidence and guided steps for existing diagnostic checks."""

import re

from backend import diagnostics
from backend.diagnostic_result import Finding

PERFORMANCE = ("cpu", "memory", "disk")
MEASUREMENTS = {
    "hardware": (("OS", "Build", "Architecture", "Model", "Logical CPUs"),
                 "Compare system requirements", "Compare the measured OS version and processor architecture with the affected app’s requirements."),
    "cpu": (("Busy %", "User %", "System %", "Idle %"),
            "Check for sustained CPU load", "Watch CPU usage in Activity Monitor on Mac or Task Manager on Windows. Save your work and close a known app normally if it stays busy and you can pause it."),
    "memory": (("Physical RAM (GiB)", "macOS memory free estimate %", "Available RAM (GiB)", "Available %"),
               "Reduce memory use", "Save your work, close unused apps or browser tabs, then repeat this reading while reproducing the slowdown."),
    "disk": (("Capacity (GiB)", "Available (GiB)", "Used %"),
             "Check storage on the affected volume", "Compare the available space with the app’s requirements. Review files and unused apps for items you can safely move or remove."),
    "network": ((), "Check the active connection",
                "Confirm that Wi-Fi is connected or the Ethernet cable is secure. Use Wi-Fi & Internet to check local addressing and the default gateway."),
    "dns": (("Test hostname", "Configured resolver entries", "Configured interface/family entries", "Addresses returned"),
            "Check approved DNS settings",
            "Compare the active connection’s DNS settings with those supplied by your administrator or internet provider. Repeat the lookup if the problem continues."),
    "ports": ((), "Review who should listen on the port",
              "Check the intended port in the app configuration. If another service is using it, review its owner in Diagnostics and choose a free port or coordinate the change with its owner."),
    "processes": ((), "Inspect the busiest processes",
                  "Open Diagnostics for process names, then watch which known app stays busy while the problem occurs. Save your work before closing a known app normally."),
    "logs": (("Errors", "Faults", "Critical", "Reached 200-event limit"),
             "Match the error time to the symptom",
             "Note when the issue happened. Check the affected app’s own diagnostic view for an event near that time. Event counts alone cannot identify the cause."),
    "git": (("Files with unresolved conflicts", "Worktree has changes", "Index lock present",
             "Repository-local author name set"),
            "Check the repository state",
            "Open Source Control and review conflicted files or an in-progress operation. Resolve conflicts deliberately and review the diff before continuing."),
    "python": (("Version", "Virtual environment", "Direct requirements checked", "Missing packages",
                "Packages outside required versions", "Requirements not checked"),
               "Check the project interpreter",
               "Select the project’s virtual environment in your editor or launcher. Compare its Python version with the project requirements."),
    "node": (("node", "npm", "Direct runtime packages checked", "Missing direct runtime packages", "npm lockfile"),
             "Check the Node.js toolchain",
             "Compare the Node.js and npm versions with the project requirements. If a tool is missing, use your approved setup and reopen the terminal."),
    "database": (("SQLite version", "Schema objects", "Index status", "Quick integrity check"),
                 "Check the app’s index",
                 "Confirm that the app is using the intended knowledge collection. If its index is unavailable, locate the intended index and check access before attempting a rebuild."),
    "docker": (("Docker CLI installed", "Engine version", "Running containers", "Exited containers", "Dead containers",
                "Container states"),
               "Check the local Docker engine",
               "Open your approved Docker app and wait for the local engine to report ready. If the check still fails, review engine status and permissions with its owner."),
}


def safe_evidence(check: str, finding: Finding) -> dict:
    details = finding.details
    keys, _, _ = MEASUREMENTS[check]
    evidence = {key: details[key] for key in keys if key in details}
    if check == "network":
        evidence = {f"{family} default route": bool(details[family]) and details[family] != "No default interface reported"
                    for family in ("IPv4", "IPv6") if family in details}
    if check == "ports":
        evidence = {key: "No visible listener" if value == "No visible listener" else "Listening"
                    for key, value in details.items() if re.fullmatch(r"TCP \d{1,5}", key)}
        if "Expected listener" in details:
            evidence["Expected listener"] = details["Expected listener"]
    if check == "processes":
        samples = [value for value in details.values() if re.fullmatch(r"[\d.]+% CPU, [\d.]+(?:%| MiB) RAM", str(value))]
        evidence = {f"Rank {rank} (by CPU)": value for rank, value in enumerate(samples, 1)}
    if check == "git" and details:
        if "Branch" in details:
            evidence["Detached HEAD"] = details["Branch"] == "Detached HEAD"
        if "In-progress markers" in details:
            evidence["Operation in progress"] = details["In-progress markers"] != "None"
    return evidence


def take_measurement(check: str, port: int | None = None) -> Finding:
    body = diagnostics.DiagnosticRequest(check=check, port=port)
    finding, _ = diagnostics.collect_reading(body, diagnostics.CHECKS[check])
    return finding


def slow_computer() -> Finding:
    evidence = {}
    for check in PERFORMANCE:
        finding = take_measurement(check)
        label = diagnostics.CHECKS[check].label
        evidence[f"{label} status"] = finding.status
        evidence.update(safe_evidence(check, finding))
    statuses = [evidence[f"{diagnostics.CHECKS[check].label} status"] for check in PERFORMANCE]
    if "attention" in statuses:
        return Finding("One or more CPU, RAM, or disk measurements need attention.", evidence, "attention")
    if "unavailable" in statuses:
        return Finding("One or more CPU, RAM, or disk measurements were unavailable.", evidence, "unavailable")
    return Finding("CPU, RAM, and project disk readings were within the check thresholds.", evidence)


def general_assessment(check: str, finding: Finding) -> dict:
    combined = check == "slow-computer"
    return {
        "stage": "Slow computer" if combined else diagnostics.CHECKS[check].label,
        "status": finding.status,
        "summary": finding.summary,
        "confidence": {
            "ok": "Measured on this computer",
            "attention": "Check flagged an issue. Cause unconfirmed.",
            "unavailable": "Measurement incomplete",
        }[finding.status],
        "possible_cause": None,
        "evidence": finding.details if combined else safe_evidence(check, finding),
    }


def general_steps(check: str, finding: Finding) -> list[dict]:
    checks = [check]
    if check == "slow-computer":
        checks = sorted(PERFORMANCE, key=lambda name:
                        finding.details.get(f"{diagnostics.CHECKS[name].label} status") != "attention")
    steps = [{"title": MEASUREMENTS[name][1], "instruction": MEASUREMENTS[name][2]} for name in checks]
    steps[:0] = evidence_steps(check, finding)
    if finding.status == "unavailable":
        steps.append({"title": "Repeat the check", "instruction": "Try again after confirming the required app or service is available."})
    return steps


def evidence_steps(check: str, finding: Finding) -> list[dict]:
    details = finding.details
    if check == "database" and details.get("Quick integrity check") == "Failed":
        return [{"title": "Review the approved SQLite backup",
                 "instruction": "Keep a copy of the affected index and ask the index owner to verify a backup before "
                                "restoring or rebuilding. Repeat the integrity check after recovery."}]
    if check == "database" and details.get("Index status") in {"Missing", "Busy", "Unreadable", "Check timed out"}:
        title, instruction = {
            "Missing": ("Locate the configured knowledge index",
                        "Confirm that the app is using the intended collection and that its index has been created."),
            "Busy": ("Wait for the current SQLite operation",
                     "Let the current operation finish, then repeat the index check."),
            "Unreadable": ("Review access to the index",
                           "Ask the index owner to confirm the configured file and its read permissions."),
            "Check timed out": ("Repeat after indexing finishes",
                                "Wait for any document imports to finish, then repeat the integrity check."),
        }[details["Index status"]]
        return [{"title": title, "instruction": instruction}]
    if check == "ports" and (port := details.get("Suggested IPv4 loopback port")):
        return [{"title": "Check the suggested alternative port",
                 "instruction": f"TCP {port} was available on IPv4 loopback during the check. Recheck it, then configure "
                                "the affected app to use it if that app can change ports."}]
    if check == "dns" and details.get("Addresses returned") == 0:
        return [{"title": "Compare the active DNS configuration",
                 "instruction": "Check the DNS settings of the active network adapter against the approved settings. "
                                "After correcting any mismatch, repeat the lookup and confirm the affected site opens."}]
    if check == "git" and details.get("Index lock present"):
        return [{"title": "Check for an active Git operation",
                 "instruction": "Wait for any running Git command or editor operation to finish, then verify the lock status. "
                                "Ask the repository owner to review a lock that persists."}]
    if check == "python":
        if details.get("Virtual environment") is False:
            return []
        if details.get("Missing packages", 0) or details.get("Packages outside required versions", 0):
            return [{"title": "Restore the project’s declared Python dependencies",
                     "instruction": "In the virtual environment serving the app, follow the project’s requirements setup. "
                                    "Repeat the check and confirm it reports zero missing packages and version mismatches."}]
    if check == "node":
        if details.get("npm lockfile") == "Unreadable or invalid":
            return [{"title": "Review the npm lockfile",
                     "instruction": "Compare package-lock.json with the version in source control and restore the approved "
                                    "copy if it was damaged. Repeat the check before reinstalling dependencies."}]
        if details.get("Missing direct runtime packages", 0):
            return [{"title": "Restore the project’s Node runtime dependencies",
                     "instruction": "Follow the project’s documented install steps for its approved package manager. "
                                    "Repeat the check and verify the app starts."}]
    return []


def explicit_port_outcome(before: Finding, after: Finding, port: int) -> dict | None:
    label = f"TCP {port}"
    before_value = safe_evidence("ports", before).get(label)
    after_value = safe_evidence("ports", after).get(label)
    if after.status == "unavailable" or after_value is None:
        return {"state": "inconclusive", "message": f"The follow-up could not establish whether TCP {port} has a listener."}
    if after_value == "Listening":
        if expected := after.details.get("Expected listener"):
            return {"state": "checked_again", "message": f"{expected} is expected to listen on TCP {port}."}
        return {"state": "needs_attention",
                "message": f"TCP {port} has a visible listener. If your app cannot start, check who owns the port."}
    if before_value == "Listening":
        return {"state": "condition_cleared",
                "message": f"The previous listener on TCP {port} is no longer visible. Retry starting the affected app."}
    return None


def comparable_scope(check: str, before: Finding, after: Finding) -> bool:
    if check == "python":
        key = "Direct requirements checked"
        return after.details.get(key, 0) >= before.details.get(key, 0)
    if check == "node":
        key = "Direct runtime packages checked"
        return (after.details.get(key, 0) >= before.details.get(key, 0)
                and (before.details.get("npm lockfile") != "Unreadable or invalid"
                     or after.details.get("npm lockfile") == "Readable"))
    return True


def compare_measurements(check: str, before: Finding, after: Finding, port: int | None = None) -> dict:
    if check == "ports" and port is not None:
        outcome = explicit_port_outcome(before, after, port)
        if outcome:
            return outcome
    if after.status == "unavailable":
        return {"state": "inconclusive", "message": "The latest check could not collect a complete result."}
    if after.status == "attention":
        return {"state": "needs_attention", "message": "The latest reading still needs attention."}
    if before.status == "attention":
        if not comparable_scope(check, before, after):
            return {"state": "inconclusive",
                    "message": "The follow-up did not cover the same requirements or files. Restore the expected project files and repeat the check."}
        return {"state": "condition_cleared",
                "message": "The previous condition was clear in the latest reading. Retry the task that was failing."}
    return {"state": "checked_again", "message": "The measurement was repeated. Retry the affected task to confirm the result."}


def comparison_rows(before: dict, after: dict) -> list[dict]:
    return [
        {"label": label, "before": before.get(label), "after": after.get(label)}
        for label in dict.fromkeys((*before, *after))
    ]
