"""Curated resolution steps and success criteria for common IT support symptoms."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    title: str
    url: str


@dataclass(frozen=True)
class Step:
    title: str
    instruction: str
    source: Source | None = None
    windows_instruction: str | None = None
    windows_source: Source | None = None

    def render(self, windows: bool) -> dict:
        source = self.windows_source if windows and self.windows_source else self.source
        instruction = self.windows_instruction if windows and self.windows_instruction else self.instruction
        result = {"title": self.title, "instruction": instruction}
        if source:
            result["source"] = {"title": source.title, "url": source.url}
        return result


@dataclass(frozen=True)
class Symptom:
    label: str
    possible_cause: str
    steps: tuple[Step, ...]
    check: str | None = None


@dataclass(frozen=True)
class Workflow:
    label: str
    verification: str
    escalation: str
    symptoms: dict[str, Symptom]


APPLE_VPN = Source("Apple Support · Connect to a VPN",
                   "https://support.apple.com/en-ie/guide/mac-help/mchlp15792/27/mac/27")
WINDOWS_VPN = Source("Microsoft Support · Connect to a VPN",
                     "https://support.microsoft.com/en-gb/windows/experience/connectivity-networking/connect-to-a-vpn-in-windows")
APPLE_PRINTER = Source("Apple Support · Solve printing problems",
                       "https://support.apple.com/en-euro/guide/mac-help/mh14002/mac")
WINDOWS_PRINTER = Source("Microsoft Support · Fix printing problems",
                         "https://support.microsoft.com/en-us/windows/hardware/printer/fix-printer-connection-and-printing-problems-in-windows")
WINDOWS_QUEUE = Source("Microsoft Support · Open and check the print queue",
                       "https://support.microsoft.com/en-us/windows/hardware/printer/fix-print-job-stuck-in-queue-errors-in-windows")
WINDOWS_OFFLINE = Source("Microsoft Support · Troubleshoot an offline printer",
                         "https://support.microsoft.com/en-us/windows/hardware/printer/troubleshooting-offline-printer-problems-in-windows")
MICROSOFT_PASSWORD = Source("Microsoft Support · Work or school password reset",
                            "https://support.microsoft.com/en-us/accounts-billing/work-school/reset-your-microsoft-work-or-school-account-password-using-security-info")
MICROSOFT_MFA = Source("Microsoft Support · Troubleshoot verification codes",
                       "https://support.microsoft.com/en-us/accounts-billing/work-school/troubleshoot-verification-codes-for-a-work-or-school-account")
GOOGLE_PASSWORD = Source("Google Account Help · Work or school passwords",
                         "https://support.google.com/accounts/answer/183931?hl=en")
COMPANY_PORTAL = Source("Microsoft Learn · Manage apps from Company Portal",
                        "https://learn.microsoft.com/intune/user-help/apps/manage-apps-company-portal-website")
APPLE_STORAGE = Source("Apple Support · Free up storage space",
                       "https://support.apple.com/en-ie/102624")
WINDOWS_STORAGE = Source("Microsoft Support · Free up drive space",
                         "https://support.microsoft.com/en-us/windows/experience/storage-filemanagement/free-up-drive-space-in-windows")

CHECK_VPN = Step(
    "Check the approved VPN profile",
    "Open your organization's VPN client. For the built-in client, open System Settings → VPN and select the issued profile.",
    APPLE_VPN,
    "Open your organization's VPN client. For the built-in client, open Settings → Network & internet → VPN and select the issued profile.",
    WINDOWS_VPN,
)
CHECK_ACCOUNT = Step(
    "Test your work or school sign-in",
    "Use your organization's usual sign-in page. Check that you selected the correct account and can complete verification there.",
)
CHECK_PRINTER = Step(
    "Check the physical printer",
    "Confirm it is powered on and ready, with paper and no jam. For a network printer, verify it is on the approved network.",
    APPLE_PRINTER, windows_source=WINDOWS_PRINTER,
)
OPEN_QUEUE = Step(
    "Check the correct print queue",
    "Open Print Center and select the intended printer. If your job is paused and the printer is ready, resume your job.",
    APPLE_PRINTER,
    "Open Printers & scanners in Settings, select the intended printer, and open its print queue. Check what status your job shows.",
    WINDOWS_QUEUE,
)
OPEN_RECOVERY = Step(
    "Open your organization's recovery page",
    "Start with the recovery link provided by your IT team. If it uses Microsoft work or school accounts, follow its self-service reset guide.",
    MICROSOFT_PASSWORD,
)
CONTACT_ACCOUNT_ADMIN = Step(
    "Use your official help desk",
    "If your account has no available recovery method or a work or school password is managed by your organization, ask its IT team to verify your identity and help.",
    GOOGLE_PASSWORD,
)
APP_CATALOG = Step(
    "Check the organization’s software catalog",
    "Open the approved self-service catalog for your device. If your employer uses Intune, check Company Portal while signed in with your work account.",
    COMPANY_PORTAL,
)
CHECK_STORAGE = Step(
    "Compare available space with the app requirements",
    "Check System Settings → General → Storage and compare the space on the destination volume with the publisher's stated requirement.",
    APPLE_STORAGE,
    "Check Settings → System → Storage and compare the space on the destination drive with the publisher's stated requirement.",
    WINDOWS_STORAGE,
)

WORKFLOWS = {
    "vpn": Workflow(
        "VPN",
        "Confirm that the VPN client shows Connected and open the approved work resource that previously failed.",
        "Contact your organization's VPN support. Share the time, VPN client name, and any non-sensitive error code.",
        {
            "cannot-connect": Symptom(
                "VPN won’t connect",
                "The local connection, availability of the VPN service, or the selected profile may explain the failure.",
                (CHECK_VPN, Step("Try the approved profile again",
                                 "Retry once in the approved client and note any error code for your IT team.")),
                "connectivity",
            ),
            "sign-in": Symptom(
                "VPN sign-in or verification fails",
                "The assigned account, its verification method, or an access policy may be blocking sign-in.",
                (CHECK_ACCOUNT, CHECK_VPN),
            ),
            "resource": Symptom(
                "VPN connects but a work resource won’t open",
                "The resource could be unavailable or your connected profile may lack access to it.",
                (CHECK_VPN, Step("Check the affected work resource",
                                 "Open the approved address from your organization. Check if another work resource you already use opens.")),
            ),
        },
    ),
    "printer": Workflow(
        "Printer",
        "Print a non-sensitive test page to the intended printer. Confirm the page came out and your job left the queue.",
        "Contact the printer owner or IT support. Share the printer location, time, and status or error code.",
        {
            "offline": Symptom(
                "Printer shows offline",
                "The printer may be asleep, need attention, or be disconnected from its network.",
                (CHECK_PRINTER, Step("Check the printer status",
                                     "Check the printer status in Print Center and confirm you selected the intended printer.",
                                     APPLE_PRINTER,
                                     "Open Printers & scanners in Settings and check the intended printer’s status.",
                                     WINDOWS_OFFLINE)),
                "connectivity",
            ),
            "queue": Symptom(
                "My print job is stuck",
                "Your job, the selected queue, or the physical printer may be paused or waiting for attention.",
                (OPEN_QUEUE, CHECK_PRINTER),
            ),
            "missing": Symptom(
                "Printer is missing",
                "The printer may be unreachable, undiscovered, or managed by your organization.",
                (CHECK_PRINTER, Step("Look for the approved printer",
                                     "Open System Settings → Printers & Scanners and check the available printers. Ask IT for the correct queue if it is missing.",
                                     APPLE_PRINTER,
                                     "Open Printers & scanners in Settings and use the Add device option to look for the approved printer.",
                                     WINDOWS_PRINTER)),
                "connectivity",
            ),
        },
    ),
    "password": Workflow(
        "Password reset",
        "Use your organization's usual sign-in page and confirm that you can finish signing in with your own account.",
        "Contact your official help desk. Share only the sign-in stage and error code. Keep passwords and verification codes private.",
        {
            "forgot": Symptom(
                "I forgot my work or school password",
                "Self-service recovery may be available if it is enabled and you registered a recovery method.",
                (OPEN_RECOVERY, CONTACT_ACCOUNT_ADMIN),
            ),
            "verification": Symptom(
                "Verification method is unavailable",
                "Your registered recovery method may be inaccessible or unable to receive the prompt.",
                (Step("Use another registered method",
                      "If the official recovery page offers another method you already registered, choose it and follow its instructions.",
                      MICROSOFT_MFA), CONTACT_ACCOUNT_ADMIN),
            ),
            "locked": Symptom(
                "My account is locked",
                "Your organization's sign-in rules may be blocking access. Its recovery page or administrator can confirm the next step.",
                (Step("Check the recovery instructions",
                      "Use your organization's sign-in page. Follow its account recovery message and avoid repeated password guesses.",
                      MICROSOFT_PASSWORD), CONTACT_ACCOUNT_ADMIN),
            ),
        },
    ),
    "software": Workflow(
        "Software installation",
        "Open the software catalog or installed apps list to confirm installation completed, then launch the app once.",
        "Contact your software support team. Share the app name, install source, and the error code shown to you.",
        {
            "missing": Symptom(
                "App is missing from the catalog",
                "The app may need to be assigned to your account or may be unavailable for this device.",
                (APP_CATALOG, Step("Check the device and assignment",
                                   "Confirm the app is intended for your operating system and ask IT whether it is assigned to your device or account.",
                                   COMPANY_PORTAL)),
            ),
            "failed": Symptom(
                "Download or installation failed",
                "The installer may need more space or the approved catalog may have reported a software-specific error.",
                (CHECK_STORAGE, Step("Review the installer message",
                                     "Check the error shown in the approved catalog or installer. Retry once from that approved source.",
                                     COMPANY_PORTAL)),
                "disk",
            ),
            "blocked": Symptom(
                "Installation requires permission or is blocked",
                "The software or your device may require an approved installation or administrator review.",
                (APP_CATALOG, Step("Request an approved installation",
                                   "Give IT the app name and vendor so they can approve it or make it available through your software catalog.",
                                   COMPANY_PORTAL)),
            ),
        },
    ),
}
