"""Local guided troubleshooting and verification for supported IT issues."""

import platform
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from backend import diagnostics, resolution_measurements as measurements
from backend import repairs, resolution_experience as experience
from backend.diagnostic_explanations import SNAPSHOT_LIMIT, read_finding, sign_finding
from backend.diagnostic_result import Finding
from backend.network_diagnostics import STAGE, TEST_HOST, NetworkStage
from backend.resolution_guides import WORKFLOWS, Symptom, Workflow
from backend.resolution_triage import classify, follow_up_for

router = APIRouter(prefix="/resolution", tags=["resolution"])

APPLE_WIFI = {
    "title": "Apple Support · Wi-Fi connection troubleshooting",
    "url": "https://support.apple.com/en-gb/101588",
}
APPLE_DHCP = {
    "title": "Apple Support · Renew your DHCP lease",
    "url": "https://support.apple.com/en-ca/guide/mac-help/mchlp1545/27/mac/27",
}
APPLE_TCP_IP = {
    "title": "Apple Support · TCP/IP settings on Mac",
    "url": "https://support.apple.com/en-bw/guide/mac-help/mh14129/mac",
}
APPLE_DNS = {
    "title": "Apple Support · DNS settings on Mac",
    "url": "https://support.apple.com/guide/mac-help/change-dns-settings-on-mac-mh14127/mac",
}
WINDOWS_WIFI = {
    "title": "Microsoft Support · Fix Wi-Fi connection issues",
    "url": "https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows",
}
WINDOWS_ETHERNET = {
    "title": "Microsoft Support · Fix Ethernet connection problems",
    "url": "https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-ethernet-connection-problems-in-windows",
}

HYPOTHESES = {
    NetworkStage.LINK: "Wi-Fi may be off or disconnected, or the Ethernet cable may be unplugged.",
    NetworkStage.ADDRESS: "The device may not have received an address from the network.",
    NetworkStage.ROUTE: "The current connection may lack a gateway or have incomplete network settings.",
    NetworkStage.DNS: "The configured resolver may be unreachable or unable to resolve the test name.",
    NetworkStage.HTTPS: "A network policy, proxy requirement, or issue reaching the test site may explain the result.",
}
MEASURED_NETWORK_FIELDS = (
    "Wi-Fi link", "Ethernet link", "Usable local address", "Default route for a usable address",
    "Configured DNS servers", "DNS lookup", "HTTPS reachability",
)
EXTERNAL_STAGES = {NetworkStage.DNS, NetworkStage.HTTPS, NetworkStage.COMPLETE}
REPORTED_SITE = "User-reported failing site"


class NetworkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    probe_internet: Annotated[bool, Field(strict=True)] = False


class ResolutionRequest(NetworkRequest):
    snapshot: Annotated[str, Field(min_length=1, max_length=SNAPSHOT_LIMIT)] | None = None
    check: Annotated[str, Field(min_length=1, max_length=32)] | None = None
    port: Annotated[int, Field(strict=True, ge=1, le=65535)] | None = None
    site_issue: StrictBool = False
    affected_site: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=253, pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]*$",
    )] | None = None


class VerificationRequest(NetworkRequest):
    snapshot: Annotated[str, Field(min_length=1, max_length=SNAPSHOT_LIMIT)]
    site_opened: StrictBool | None = None


def load_reading(snapshot: str) -> dict:
    try:
        reading = read_finding(snapshot)
    except ValueError as error:
        raise HTTPException(409, "This reading expired or changed. Run a new check.") from error
    if reading["check"] not in diagnostics.CHECKS and reading["check"] != "slow-computer":
        raise HTTPException(422, "Choose a listed diagnostic check.")
    return reading


def measure(check: str, probe: bool, port: int | None) -> Finding:
    if check == "slow-computer":
        return measurements.slow_computer()
    body = diagnostics.DiagnosticRequest(check=check, probe_internet=probe, port=port)
    finding, _ = diagnostics.collect_reading(body, diagnostics.CHECKS[check])
    return finding


def validate_measurement(check: str, probe: bool, port: int | None) -> None:
    if check not in diagnostics.CHECKS and check != "slow-computer":
        raise HTTPException(422, "Choose a listed diagnostic check.")
    if port is not None and check != "ports":
        raise HTTPException(422, "A port applies only to TCP port usage.")
    if check == "dns" and not probe:
        raise HTTPException(422, f"Select the checkbox to look up {TEST_HOST}.")
    if probe and check not in {"connectivity", "dns"}:
        raise HTTPException(422, "The internet probe applies only to Wi-Fi & Internet and DNS lookup.")


def get_stage(finding: Finding) -> NetworkStage:
    return NetworkStage(finding.details.get(STAGE, NetworkStage.UNAVAILABLE))


def troubleshooting_steps(finding: Finding, platform_name: str) -> list[dict]:
    stage = get_stage(finding)
    if finding.status == "unavailable":
        instruction = "Click Run network check to try the measurement again."
        if stage in EXTERNAL_STAGES:
            instruction = "Select the DNS and HTTPS checkbox, then click Run network check to retry the probe."
        return [{"title": "Retry the measurement", "instruction": instruction}]

    affected_service = {
        "title": "Check the affected site or app",
        "instruction": "If the problem continues, try the same site or app on another device using the same network.",
    }
    if finding.status == "ok":
        if stage == NetworkStage.LOCAL:
            return [{
                "title": "Test DNS and HTTPS",
                "instruction": "If you still have internet trouble, select Test DNS and HTTPS at example.com, "
                               "then click Run network check.",
            }, affected_service]
        if stage == NetworkStage.COMPLETE:
            return [affected_service]

    windows = platform_name == "Windows"
    wifi_source = WINDOWS_WIFI if windows else APPLE_WIFI
    compare = {
        "title": "Check another device",
        "instruction": "See whether another device on the same network has the same problem.",
        "source": wifi_source,
    }
    reconnect = {
        "title": "Check the connection",
        "instruction": (
            "Open Settings → Network & internet. Confirm Wi-Fi is on and connect to your usual network, "
            "or check both ends of your Ethernet cable."
            if windows else
            "Open System Settings → Network. Confirm Wi-Fi is connected to your usual network, "
            "or check both ends of your Ethernet cable."
        ),
        "source": wifi_source,
    }
    if stage == NetworkStage.LINK:
        if windows:
            return [reconnect, {
                "title": "Check the Ethernet cable",
                "instruction": "If you use Ethernet, try a known working cable.",
                "source": WINDOWS_ETHERNET,
            }]
        return [reconnect, compare]
    if stage == NetworkStage.ADDRESS and not windows:
        return [reconnect, {
            "title": "Renew the DHCP lease",
            "instruction": "If this network assigns IP addresses automatically, open Network settings, select "
                           "the service, then choose Details → TCP/IP → Renew DHCP Lease.",
            "source": APPLE_DHCP,
        }]
    if stage == NetworkStage.ADDRESS:
        return [reconnect, compare]
    if stage == NetworkStage.ROUTE:
        return [{
            "title": "Check the gateway settings",
            "instruction": (
                "Open the active connection in Network & internet settings and check whether it lists a "
                "default gateway. Ask your network administrator what should be configured if it is missing."
                if windows else
                "Open System Settings → Network, select the active service, then Details → TCP/IP. "
                "Check whether a router is listed. Ask your network administrator if the field is empty."
            ),
            "source": WINDOWS_WIFI if windows else APPLE_TCP_IP,
        }, compare]
    if stage == NetworkStage.DNS:
        return [{
            "title": "Review DNS settings",
            "instruction": (
                "In Network & internet settings, open the active connection and check its DNS configuration "
                "against your organization's approved settings."
                if windows else
                "Open System Settings → Network, select the active service, then Details → DNS. "
                "Compare the entries with the settings provided by your administrator or internet provider."
            ),
            "source": WINDOWS_WIFI if windows else APPLE_DNS,
        }, compare]
    if stage == NetworkStage.HTTPS:
        return [{
            "title": "Check the affected service",
            "instruction": "Open the service you were trying to use in your browser. Check whether the problem "
                           "also occurs on another device using the same network.",
            "source": wifi_source,
        }]
    return []


def assessment(finding: Finding) -> dict:
    stage = get_stage(finding)
    if finding.status == "unavailable":
        confidence = "Inconclusive"
        possible_cause = None
    elif finding.status == "attention":
        confidence = "Failure observed. Cause unconfirmed."
        possible_cause = HYPOTHESES.get(stage)
    else:
        confidence = "Observed within this check"
        possible_cause = None
    return {
        "stage": stage,
        "status": finding.status,
        "summary": finding.summary,
        "confidence": confidence,
        "possible_cause": possible_cause,
        "evidence": {key: finding.details[key] for key in MEASURED_NETWORK_FIELDS if key in finding.details},
    }


def compare_readings(before: Finding, after: Finding) -> dict:
    before_stage, after_stage = get_stage(before), get_stage(after)
    if after.status == "unavailable":
        return {"state": "inconclusive", "message": "The follow-up check could not complete."}
    if after.status == "attention":
        return {"state": "needs_attention", "message": "The latest check still found a problem."}
    if after_stage == NetworkStage.COMPLETE:
        return {"state": "verified", "message": f"DNS resolved {TEST_HOST} and the host responded over HTTPS."}
    if after_stage == NetworkStage.LOCAL and before_stage in EXTERNAL_STAGES:
        return {
            "state": "inconclusive",
            "message": "The local connection passed. Select the internet probe to verify DNS and HTTPS.",
        }
    if after_stage == NetworkStage.LOCAL:
        return {
            "state": "local_verified",
            "message": "The follow-up verified a usable local IP address and default route.",
        }
    return {"state": "inconclusive", "message": "The follow-up did not verify the connection."}


def measured_plan(check: str, finding: Finding, port: int | None = None,
                  snapshot: str | None = None, *, filtered: bool = False, reported_site: str | None = None) -> dict:
    network = check == "connectivity"
    if network:
        details = assessment(finding)
        steps = troubleshooting_steps(finding, platform.system())
    else:
        details = measurements.general_assessment(check, finding)
        if filtered:
            details["evidence"] = finding.details
        steps = measurements.general_steps(check, finding)
    safe_finding = Finding(finding.summary, details["evidence"], finding.status)
    if network and STAGE in finding.details:
        safe_finding.details = {**safe_finding.details, STAGE: finding.details[STAGE]}
    escalation = (
        "If the issue continues, contact your IT support team. Share the check summary, when it happened, "
        "and whether another device was affected."
        if finding.status != "ok" else None
    )
    if reported_site:
        safe_finding.details = {**safe_finding.details, REPORTED_SITE: reported_site}
        details["evidence"] = {**details["evidence"], REPORTED_SITE: reported_site}
        if finding.status == "ok":
            comparison = (f"DNS and direct HTTPS to {TEST_HOST} passed."
                          if get_stage(finding) == NetworkStage.COMPLETE else
                          "The local connection check passed; internet reachability was not tested.")
            details.update(status="attention", confidence="Site failure reported. Cause unconfirmed.",
                           summary=f"{comparison} You reported that {reported_site} still fails.")
            escalation = (
                f"If the site still fails, contact IT or the service owner. {comparison} "
                f"You reported that {reported_site} could not be opened. Share when it failed and any browser error."
            )
            steps = [{
                "title": "Retry the affected site",
                "instruction": "Open the original site in your browser. Record whether it opens or what error you see.",
            }]
    return {
        "check": check,
        "port": port,
        "assessment": details,
        "steps": steps,
        "escalation": escalation,
        **({"site_issue": True} if reported_site else {}),
        "snapshot": snapshot or sign_finding(check, safe_finding, port=port, purpose="resolution"),
    }


@router.post("/plan")
def plan(request: Request, response: Response, body: ResolutionRequest) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    reported_site = body.affected_site or ("the affected site" if body.site_issue else None)
    if body.snapshot is not None:
        if body.check is not None or body.port is not None or body.probe_internet:
            raise HTTPException(422, "Run a new check to change measurement settings.")
        reading = load_reading(body.snapshot)
        check, port = reading["check"], reading.get("port")
        if reported_site and check != "connectivity":
            raise HTTPException(422, "Report an affected site under Wi-Fi & Internet.")
        reported_site = reported_site or reading["finding"]["details"].get(REPORTED_SITE)
        return measured_plan(
            check, Finding(**reading["finding"]), port,
            body.snapshot if check == "connectivity" and not reported_site else None,
            filtered=reading.get("purpose") == "resolution",
            reported_site=reported_site,
        )
    check = body.check or "connectivity"
    validate_measurement(check, body.probe_internet, body.port)
    if reported_site and check != "connectivity":
        raise HTTPException(422, "Report an affected site under Wi-Fi & Internet.")
    return measured_plan(check, measure(check, body.probe_internet, body.port), body.port, reported_site=reported_site)


@router.post("/verify")
def verify(request: Request, response: Response, body: VerificationRequest) -> dict:
    diagnostics.require_local(request)
    reading = load_reading(body.snapshot)
    check, port = reading["check"], reading.get("port")
    validate_measurement(check, body.probe_internet, port)
    before = Finding(**reading["finding"])
    reported_site = before.details.get(REPORTED_SITE) if check == "connectivity" else None
    if body.site_opened is not None and not reported_site:
        raise HTTPException(422, "Run a check with an affected site before reporting its result.")
    after = measure(check, body.probe_internet, port)
    if check == "connectivity":
        outcome = compare_readings(before, after)
        previous_values = assessment(before)["evidence"]
        if reported_site:
            previous_values[REPORTED_SITE] = reported_site
            if after.status == "ok":
                if body.site_opened is True:
                    outcome = {"state": "reported_resolved", "message": f"You confirmed that {reported_site} opens again."}
                    reported_site = None
                elif body.site_opened is False:
                    outcome = {"state": "needs_attention", "message": f"You reported that {reported_site} is still failing."}
                elif outcome["state"] != "inconclusive":
                    outcome = {"state": "inconclusive", "message": f"Retry {reported_site} in your browser to verify the original task."}
    else:
        outcome = measurements.compare_measurements(check, before, after, port)
        if reading.get("purpose") == "resolution" or check == "slow-computer":
            previous_values = before.details
        else:
            previous_values = measurements.safe_evidence(check, before)
    latest = measured_plan(check, after, port, reported_site=reported_site)
    if outcome["state"] == "inconclusive":
        latest["snapshot"] = body.snapshot
    response.headers["Cache-Control"] = "no-store"
    return {
        **outcome,
        "before": before.summary,
        "after": after.summary,
        "measurements": measurements.comparison_rows(previous_values, latest["assessment"]["evidence"]),
        "latest": latest,
    }


WorkflowID = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z-]*$")]


class GuideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: WorkflowID
    symptom: WorkflowID


class RefinedGuideRequest(GuideRequest):
    observation: WorkflowID | None = None


class ClassificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class OutcomeRequest(GuideRequest):
    outcome: Literal["worked", "still-failing"]
    save: StrictBool = False
    case_token: Annotated[str, Field(min_length=1, max_length=SNAPSHOT_LIMIT)] | None = None
    step: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")] | None = None


def resolve_symptom(workflow_id: str, symptom_id: str) -> tuple[Workflow, Symptom]:
    workflow = WORKFLOWS.get(workflow_id)
    if workflow is None or symptom_id not in workflow.symptoms:
        raise HTTPException(422, "Choose a listed issue and symptom.")
    return workflow, workflow.symptoms[symptom_id]


@router.post("/classify")
def classify_issue(request: Request, response: Response, body: ClassificationRequest) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return classify(body.description)


@router.get("/workflows")
def workflow_catalog(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return {"checks": [
        {"id": key, "label": diagnostics.CHECKS[key].label}
        for key in measurements.MEASUREMENTS
    ], "workflows": [
        {"id": key, "label": workflow.label, "symptoms": [
            {"id": symptom_id, "label": symptom.label}
            for symptom_id, symptom in workflow.symptoms.items()
        ]}
        for key, workflow in WORKFLOWS.items()
    ]}


def supporting_check(check_id: str) -> Finding:
    return measurements.take_measurement(check_id)


def experience_for_guide(body: RefinedGuideRequest, steps: list[dict], pinned: int) -> tuple[list[dict], dict | None]:
    if platform.system() != "Darwin":
        return steps, None
    observation = body.observation or ""
    try:
        cases = experience.store.similar(body.workflow, body.symptom, observation)
    except (OSError, sqlite3.Error):
        cases = []
    steps, related = experience.rank(steps, cases, observation, pinned)
    return steps, {
        **related, "token": experience.prepare_case(body.workflow, body.symptom, observation, steps),
        "options": [{"id": experience.step_id(step["title"]), "title": step["title"]} for step in steps],
    }


@router.post("/guide")
def guide(request: Request, response: Response, body: RefinedGuideRequest) -> dict:
    diagnostics.require_local(request)
    workflow, symptom = resolve_symptom(body.workflow, body.symptom)
    follow_up = follow_up_for(body.workflow, body.symptom)
    observation = follow_up.choices.get(body.observation) if body.observation else None
    if body.observation and observation is None:
        raise HTTPException(422, "Choose a listed observation for this symptom.")
    windows = platform.system() == "Windows"
    steps = [step.render(windows) for step in symptom.steps]
    evidence = {"Reported symptom": symptom.label}
    possible_cause = symptom.possible_cause
    network_step = None
    disk_priority = False
    confidence = "Reported symptom. Cause unconfirmed."
    if observation:
        evidence["Reported observation"] = observation.label
        possible_cause = observation.finding
        confidence = "Cause narrowed by your report."
    if symptom.check == "connectivity":
        reading = supporting_check("connectivity")
        evidence["Wi-Fi & Internet check"] = reading.summary
        evidence.update(assessment(reading)["evidence"])
        if reading.status == "attention" and body.observation in {None, "before-sign-in", "all-resources"}:
            if body.workflow == "vpn" and body.observation != "all-resources":
                confidence = "Local network problem measured."
                possible_cause = (
                    "The local check found a connectivity problem. Retest the VPN after the local connection passes "
                    "to check whether a separate VPN problem remains."
                )
            instruction = "Choose Wi-Fi & Internet in Resolution and run the network check before retrying the VPN."
            if body.workflow == "printer":
                instruction = ("If this printer uses the network, choose Wi-Fi & Internet in Resolution "
                               "and check your connection before retrying the printer.")
            network_step = {"title": "Check the local network first", "instruction": instruction}
    elif symptom.check == "disk":
        reading = supporting_check("disk")
        evidence["Disk space check"] = reading.summary
        if "Available (GiB)" in reading.details:
            evidence["Free space on IT Support volume (GiB)"] = reading.details["Available (GiB)"]
        if reading.status == "ok":
            steps.reverse()
            disk_priority = True

    if body.workflow == "software" and body.observation == "incompatible":
        hardware = supporting_check("hardware")
        evidence["Hardware and OS check"] = hardware.summary
        evidence.update({key: hardware.details[key] for key in ("OS", "Architecture") if key in hardware.details})

    if observation:
        priority = observation.step.render(windows)
        if not steps or steps[0]["title"] != priority["title"]:
            steps = [priority, *(step for step in steps if step["title"] != priority["title"])]
    if network_step:
        steps.insert(0, network_step)
    pinned = int(network_step is not None) + int(observation is not None) + int(disk_priority)
    steps, related = experience_for_guide(body, steps, pinned)

    response.headers["Cache-Control"] = "no-store"
    return {
        "assessment": {
            "stage": workflow.label,
            "status": "attention",
            "summary": symptom.label,
            "confidence": confidence,
            "possible_cause": possible_cause,
            "evidence": evidence,
        },
        "steps": steps,
        "escalation": workflow.escalation,
        "verification": workflow.verification,
        "follow_up": follow_up.display(body.observation),
        "experience": related,
    }


def save_outcome(body: OutcomeRequest, request: Request) -> bool:
    if not body.save:
        return False
    repairs.require_browser_approval(request)
    if platform.system() != "Darwin":
        raise HTTPException(409, "Saved case outcomes are available on macOS.")
    if not body.case_token or not body.step:
        raise HTTPException(422, "Choose the step you tried before saving the outcome.")
    try:
        case = experience.read_case(body.case_token, body.workflow, body.symptom, body.step)
    except ValueError as error:
        raise HTTPException(409, "This feedback no longer matches a current guide. Open the guide again.") from error
    try:
        experience.store.record(case, body.step, body.outcome)
    except experience.DuplicateOutcome as error:
        raise HTTPException(409, "This guide already has a saved outcome. Open a new case to report another result.") from error
    except (OSError, sqlite3.Error) as error:
        raise HTTPException(503, "The private case history could not be updated.") from error
    return True


@router.post("/outcome")
def report_outcome(request: Request, response: Response, body: OutcomeRequest) -> dict:
    diagnostics.require_local(request)
    workflow, symptom = resolve_symptom(body.workflow, body.symptom)
    response.headers["Cache-Control"] = "no-store"
    saved = save_outcome(body, request)
    if body.outcome == "worked":
        return {
            "state": "reported_resolved",
            "message": "You confirmed the result after following the verification step.",
            "escalation": None,
            "saved": saved,
        }
    return {
        "state": "needs_attention",
        "message": "You reported the problem is still happening.",
        "saved": saved,
        "escalation": {
            "issue": workflow.label,
            "symptom": symptom.label,
            "outcome": "Still failing after guided troubleshooting",
            "next_step": workflow.escalation,
        },
    }


def experience_history(limit: int = -1) -> list[dict]:
    if platform.system() != "Darwin":
        return []
    try:
        return experience.store.history(limit)
    except (OSError, sqlite3.Error) as error:
        raise HTTPException(503, "The private case history could not be read.") from error


@router.get("/experience")
def case_history(request: Request, response: Response) -> dict:
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return {"cases": experience_history(20)}


@router.get("/experience/export")
def case_export(request: Request) -> JSONResponse:
    diagnostics.require_local(request)
    return JSONResponse(
        {"schema_version": 1, "source": "locally-approved-outcomes", "cases": experience_history()},
        headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="it-support-cases.json"'},
    )
