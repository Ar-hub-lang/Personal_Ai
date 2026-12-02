"""Classify supported symptoms locally and refine causes with relevant observations."""

import re
import unicodedata
from dataclasses import dataclass

from backend.resolution_guides import (
    APPLE_PRINTER, APPLE_STORAGE, CHECK_ACCOUNT, CHECK_VPN, CONTACT_ACCOUNT_ADMIN, MICROSOFT_MFA,
    MICROSOFT_PASSWORD, OPEN_QUEUE, WINDOWS_PRINTER, WINDOWS_STORAGE, WORKFLOWS, Step,
)

CATEGORIES = {
    "network": ("wifi", "wi fi", "ethernet", "internet", "wireless network", "network cable", "network adapter"),
    "vpn": ("vpn", "globalprotect", "global protect", "anyconnect", "wireguard"),
    "printer": ("printer", "printing", "print job", "print queue", "print page", "print spooler", "paper jam", "cannot print", "cant print", "wont print"),
    "password": ("password", "passcode", "recovery", "locked out", "account locked", "account is locked",
                 "mfa", "2fa", "verification code", "verification method", "authenticator"),
    "software": ("install", "installer", "installing", "installation", "company portal", "software center", "software catalogue", "software catalog", "app catalog", "disk space error"),
    "slow-computer": ("slow", "sluggish", "laggy", "lagging", "freezing", "high cpu", "cpu usage", "ram usage", "memory pressure"),
}

MEASUREMENT_TERMS = {
    "ports": ("port already in use", "address already in use", "tcp port"),
    "docker": ("docker engine", "docker daemon", "docker desktop"),
    "database": ("sqlite", "knowledge index"),
    "git": ("git merge", "merge conflict", "git rebase", "detached head", "git conflict"),
    "python": ("python version", "virtual environment", "venv"),
    "node": ("node js", "nodejs", "npm"),
    "dns": ("dns lookup", "dns resolve", "dns resolution", "dns error", "dns issue", "dns is", "dns failure"),
    "disk": ("low disk space", "low storage", "disk is full", "out of disk space"),
}

SYMPTOMS = {
    "vpn": {
        "resource": ("cant open", "cannot open", "cant access", "cannot access", "cant reach", "cannot reach", "wont open", "resource", "intranet", "internal site", "shared drive"),
        "sign-in": ("sign in", "signing in", "signin", "login", "log in", "mfa", "2fa", "verification", "authentication", "credentials", "password"),
        "cannot-connect": ("cant connect", "cannot connect", "wont connect", "not connecting", "not connect", "connection failed", "connection failure", "connect failed", "connection error", "timeout", "times out", "timed out", "timing out", "disconnects", "disconnected", "keeps disconnecting"),
    },
    "printer": {
        "offline": ("offline", "not responding", "isnt responding", "paper jam", "printer error"),
        "queue": ("queue", "stuck", "pending", "spooling", "spooler", "paused", "waiting to print"),
        "missing": ("missing", "not listed", "cant find", "cannot find", "not found", "disappeared", "wont show", "not showing", "add printer"),
    },
    "password": {
        "locked": ("locked out", "locked", "temporarily blocked", "too many attempts"),
        "verification": ("verification", "authenticator", "lost my phone", "new phone", "mfa", "2fa", "code never", "code did not", "code didnt", "code isnt"),
        "forgot": ("forgot", "forgotten", "dont remember", "cannot remember", "cant remember", "reset my password", "reset password", "password reset", "recover my account"),
    },
    "software": {
        "missing": ("missing", "not listed", "cannot find", "cant find", "not available", "isnt available",
                    "not showing", "wont show"),
        "blocked": ("blocked", "permission", "admin", "administrator", "not allowed", "policy", "denied", "unapproved"),
        "failed": ("failed", "cant install", "cannot install", "wont install", "not installing", "error", "disk space", "insufficient space", "download stuck"),
    },
}

SINGLE_SITE = re.compile(
    r"\b(?:one|this|a single|a specific|that) (?:support )?(?:site|website|service)\b"
)
VPN_CONNECTED = ("vpn connects", "vpn is connected", "vpn says connected", "vpn says its connected")
VPN_RESOURCES = (
    "resource", "resources", "intranet", "internal site", "internal sites", "shared drive", "shared resources",
)

MEASUREMENT_LABELS = {
    "connectivity": "Wi-Fi & Internet", "slow-computer": "Slow computer", "ports": "TCP port usage",
    "docker": "Docker engine", "database": "SQLite connectivity", "git": "Git", "python": "Python environment",
    "node": "Node.js and npm", "dns": "DNS lookup", "disk": "Disk space",
}


def normalize_description(description: str) -> str:
    text = unicodedata.normalize("NFKC", description).casefold().replace("’", "").replace("'", "")
    return f" {' '.join(re.findall(r'[a-z0-9]+', text))} "


def matches(text: str, phrases: tuple[str, ...]) -> bool:
    return any(f" {phrase} " in text for phrase in phrases)


def check_choice(check: str) -> dict:
    return {"check": check, "label": MEASUREMENT_LABELS[check]}


def workflow_choice(workflow: str, symptom: str | None = None) -> dict:
    entry = WORKFLOWS[workflow]
    label = f"{entry.label} · {entry.symptoms[symptom].label}" if symptom else entry.label
    return {"workflow": workflow, "symptom": symptom, "label": label}


def classified(selection: dict) -> dict:
    return {"selection": selection, "question": None, "choices": []}


def clarify(question: str, choices=()) -> dict:
    return {"selection": None, "question": question, "choices": list(choices)}


def classify(description: str) -> dict:
    text = normalize_description(description)
    clauses = re.split(r" (?:but|however) ", text, maxsplit=1)
    if len(clauses) == 2:
        before, after = (f" {clause.strip()} " for clause in clauses)
        if (matches(before, ("is working", "works fine", "working fine", "works", "working normally"))
                and not matches(before, ("not", "doesnt", "never", "sometimes"))
                and any(matches(after, terms) for terms in CATEGORIES.values())):
            text = after
    categories = [key for key, terms in CATEGORIES.items() if matches(text, terms)]
    # References to a Wi-Fi password or VPN verification are often part of that workflow.
    if "password" in categories and "printer" not in categories:
        password_context = matches(text, ("wi fi password", "wifi password", "wireless password"))
        vpn_context = ("vpn" in categories and not matches(text, ("forgot", "locked out", "password reset",
                                                                  "reset password", "reset my password")))
        if (password_context and "network" in categories) or vpn_context:
            categories.remove("password")
    if len(categories) > 1:
        choices = [check_choice("connectivity" if key == "network" else key)
                   if key in {"network", "slow-computer"} else workflow_choice(key) for key in categories]
        return clarify("Which part of the issue should we troubleshoot first?", choices)
    if categories:
        workflow = categories[0]
        if workflow == "network":
            choice = check_choice("connectivity")
            if SINGLE_SITE.search(text) and matches(text, (
                "fails", "failing", "will not open", "wont open", "will not load", "wont load", "cannot open",
                "cant open", "cannot reach", "cant reach", "unavailable",
            )):
                choice["site_issue"] = True
            return classified(choice)
        if workflow == "slow-computer":
            return classified(check_choice(workflow))
        symptoms = [key for key, terms in SYMPTOMS[workflow].items() if matches(text, terms)]
        if workflow == "vpn":
            if matches(text, VPN_CONNECTED) and ("resource" in symptoms or matches(text, VPN_RESOURCES)):
                symptoms = ["resource"]
            elif "cannot-connect" in symptoms and re.search(
                r"\bbefore (?:(?:i|we) (?:can )?|asking me to )?(?:sign(?:ing)? in|log(?:ging)? in|authentication)\b",
                text,
            ):
                symptoms = ["cannot-connect"]
        if len(symptoms) == 1:
            return classified(workflow_choice(workflow, symptoms[0]))
        return clarify(f"What happens with {WORKFLOWS[workflow].label.lower()}?",
                       (workflow_choice(workflow, key) for key in symptoms or WORKFLOWS[workflow].symptoms))

    checks = [key for key, terms in MEASUREMENT_TERMS.items() if matches(text, terms)]
    numbered_ports = set(re.findall(r"\bport (\d{1,5})\b", text))
    if len(numbered_ports) == 1:
        port = int(next(iter(numbered_ports)))
        if 1 <= port <= 65535 and ("ports" in checks or matches(text, ("already in use", "in use", "occupied", "conflict"))):
            if not checks or checks == ["ports"]:
                return classified({**check_choice("ports"), "port": port})
    if len(checks) == 1:
        return classified(check_choice(checks[0]))
    if checks:
        return clarify("Which check is most relevant to what failed?", map(check_choice, checks))
    if matches(text, ("cant sign in", "cannot sign in", "cant log in", "cannot log in", "login failed", "sign in failed")):
        return clarify("Where does sign-in fail?", (workflow_choice("password"), workflow_choice("vpn", "sign-in")))
    return clarify("What were you trying to do, and what happened? Add that detail or choose an IT issue below.")


@dataclass(frozen=True)
class Observation:
    label: str
    finding: str
    step: Step


@dataclass(frozen=True)
class FollowUp:
    question: str
    choices: dict[str, Observation]

    def display(self, selected: str | None) -> dict:
        return {"question": self.question, "selected": selected,
                "choices": [{"id": key, "label": observation.label} for key, observation in self.choices.items()]}


VPN_CONNECTION = FollowUp("What does the VPN client show?", {
    "before-sign-in": Observation(
        "It times out before asking me to sign in",
        "The failure occurs before sign-in. The VPN profile, route to the gateway, or gateway availability may be involved.",
        Step("Check the issued VPN profile", "Compare the client profile with your organization's setup guide and ask IT whether the gateway is available.",
             CHECK_VPN.source, windows_source=CHECK_VPN.windows_source),
    ),
    "sign-in-rejected": Observation(
        "It rejects my sign-in or verification",
        "The client reached sign-in. Account verification or an access policy is the next area to check.",
        CHECK_ACCOUNT,
    ),
    "one-resource": Observation(
        "It says Connected and only one work resource fails",
        "The client reported a connected tunnel. A single failed resource points toward that service or its access rules.",
        Step("Check the affected resource", "Confirm the approved address and ask the service owner whether access or availability changed."),
    ),
    "all-resources": Observation(
        "It says Connected but several work resources fail",
        "The client reported a connected tunnel. Several failures suggest checking internal routing, DNS, or policy with VPN support.",
        Step("Compare two approved resources", "Try two work resources you already use and share the failure pattern with VPN support."),
    ),
})

VPN_SIGN_IN = FollowUp("Can you sign in to your organization's usual web portal?", {
    "web-works": Observation(
        "The web portal works, but VPN sign-in fails",
        "Your reported web sign-in succeeded. VPN enrollment, the client profile, or an access rule specific to VPN is a better lead.",
        CHECK_VPN,
    ),
    "web-fails": Observation(
        "The web portal also rejects my sign-in",
        "The reported failure is shared by the VPN and web portal. Start with your organization's account recovery process.",
        CONTACT_ACCOUNT_ADMIN,
    ),
})

PRINTER = FollowUp("What have you observed about the affected printer?", {
    "paused": Observation(
        "My job or queue shows Paused",
        "A paused job or queue explains why the job is waiting. Confirm that the intended printer is ready before resuming.",
        OPEN_QUEUE,
    ),
    "paper-error": Observation(
        "The printer itself reports a jam or paper error",
        "A printer-side paper error can hold the queue even when the computer is connected.",
        Step("Check the printer’s paper status", "Follow the instructions on the printer for the reported paper or jam error.",
             APPLE_PRINTER, windows_source=WINDOWS_PRINTER),
    ),
    "other-device-works": Observation(
        "Another device can print to the same printer",
        "The printer is reported to work from another device. Check this computer’s selected queue, connection, or access.",
        OPEN_QUEUE,
    ),
    "multiple-devices-fail": Observation(
        "Another device also fails with the same printer",
        "A failure from more than one device points toward the shared printer or print service.",
        Step("Check the shared printer", "Report the cross-device result to the printer owner so they can check the printer and its connection.",
             APPLE_PRINTER, windows_source=WINDOWS_PRINTER),
    ),
})

PASSWORD = FollowUp("What does your organization's recovery page report?", {
    "no-method": Observation(
        "I cannot use any listed verification method",
        "The reported blocker is account verification. Your help desk can verify your identity using its recovery process.",
        Step("Contact your account administrator", "Use your organization's official help desk for recovery and keep verification codes private.",
             MICROSOFT_MFA),
    ),
    "admin-only": Observation(
        "It sends me to the administrator",
        "The page indicates that this recovery needs administrator assistance.",
        CONTACT_ACCOUNT_ADMIN,
    ),
    "locked-message": Observation(
        "It explicitly says the account is locked",
        "The provider reports an account lock. Follow the provider's recovery instructions or ask your help desk.",
        Step("Follow the provider’s recovery guidance", "Use the official recovery page and avoid repeated password guesses.",
             MICROSOFT_PASSWORD),
    ),
})

SOFTWARE = FollowUp("What does the installer or software catalog say?", {
    "space": Observation(
        "It reports insufficient space on the destination",
        "The installer reports insufficient space. Check the installation destination and compare it with the app's storage requirement.",
        Step("Check the installation destination", "Review available space on the selected drive or volume before retrying.",
             APPLE_STORAGE, windows_source=WINDOWS_STORAGE),
    ),
    "requires-approval": Observation(
        "It requests administrator approval or says blocked by policy",
        "The reported blocker is approval. Ask IT to make the app available through the approved catalog.",
        Step("Request an approved installation", "Share the app name and vendor with the software support team."),
    ),
    "incompatible": Observation(
        "It reports an unsupported OS or processor",
        "The reported blocker is compatibility. Compare the OS version and processor type with the publisher’s requirements.",
        Step("Verify system requirements", "Use Diagnostics → Hardware and OS to check for a supported version before retrying."),
    ),
    "catalog-missing": Observation(
        "I can open the catalog but the app is missing",
        "Catalog access works according to your report. Assignment or device eligibility is the next area to check.",
        Step("Ask IT to check app assignment", "Tell your software help desk which approved app is missing from the catalog."),
    ),
})

FOLLOW_UPS = {"vpn": VPN_CONNECTION, "printer": PRINTER, "password": PASSWORD, "software": SOFTWARE}


def follow_up_for(workflow: str, symptom: str) -> FollowUp:
    return VPN_SIGN_IN if workflow == "vpn" and symptom == "sign-in" else FOLLOW_UPS[workflow]
