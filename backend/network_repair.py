"""Approval-gated macOS Wi-Fi power and Wi-Fi DNS changes."""

import ipaddress
import json
import os
import platform
import re
import secrets
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from backend import diagnostics, network_diagnostics, repair_policy, repairs
from backend.diagnostic_result import CheckUnavailable


Kind = Literal["wifi", "dns", "http-proxy", "https-proxy"]
PROXIES = {"http-proxy": "webproxy", "https-proxy": "securewebproxy"}
ACTIONS = {"wifi": "turn-on-macos-wifi", "dns": "restore-automatic-wifi-dns",
           **dict.fromkeys(PROXIES, "restore-wifi-proxy")}
EXPECTED = {"wifi": ("on",), "dns": ()}
PROGRAM = "/usr/sbin/networksetup"


@dataclass(frozen=True)
class Reading:
    location: str
    service: str
    device: str
    values: tuple[str, ...]

    @property
    def target(self):
        return [self.location, self.service, self.device]


def dns_values(lines):
    return tuple(str(ipaddress.ip_address(line)) for line in lines)


def resolver_servers(device: str) -> dict[str, tuple[str, ...] | None]:
    try:
        output = diagnostics.command("/usr/sbin/scutil", "--dns")
    except (CheckUnavailable, OSError, subprocess.SubprocessError):
        return {"default_servers": None, "wifi_servers": None}

    default = []
    wifi = []
    system_config = output.split("DNS configuration (for scoped queries)", 1)[0]
    for resolver in re.finditer(r"^resolver #(\d+)\s*\n(.*?)(?=^resolver #|^DNS configuration|\Z)", output, re.M | re.S):
        block = resolver[2]
        servers = re.findall(r"^\s*nameserver\[\d+\][ \t]*:[ \t]*(\S+)", block, re.M)
        if resolver[1] == "1" and resolver.start() < len(system_config):
            default.extend(servers)
        interface = re.search(r"^\s*if_index[ \t]*:[ \t]*\d+[ \t]+\(([^)]+)\)", block, re.M)
        if interface and interface[1] == device:
            wifi.extend(servers)
    return {"default_servers": network_diagnostics.dns_addresses(default),
            "wifi_servers": network_diagnostics.dns_addresses(wifi)}


def proxy_values(values: tuple[str, ...]) -> tuple[str, ...]:
    if values == ("off",):
        return values
    mode, host, port = values
    if mode != "on" or not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("Invalid proxy mode or port")
    try:
        address = ipaddress.ip_address(host)
        if "%" in host:
            raise ValueError("Scoped addresses are unavailable")
        host = str(address)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\.?", host):
            raise ValueError("Invalid proxy host") from None
        host = host.lower()
    return ("on", host, str(int(port)))


def manual_proxy(output: str) -> tuple[str, ...]:
    fields = dict(line.split(":", 1) for line in output.splitlines() if ":" in line)
    fields = {key: value.strip() for key, value in fields.items()}
    if fields.get("Authenticated Proxy Enabled") != "0":
        raise HTTPException(409, "This check supports manual proxies without authentication.")
    if fields.get("Enabled") == "No":
        return ("off",)
    if fields.get("Enabled") != "Yes":
        raise ValueError("Unknown proxy state")
    return proxy_values(("on", fields.get("Server", ""), fields.get("Port", "")))


def native_read(kind: Kind) -> Reading:
    if platform.system() != "Darwin":
        raise HTTPException(409, "These network changes are available on macOS.")
    try:
        location = diagnostics.command(PROGRAM, "-getcurrentlocation").strip()
        order = diagnostics.command(PROGRAM, "-listnetworkserviceorder")
        services = re.findall(r"^\(\d+\) ([^\r\n]+)\r?\n\(Hardware Port: (?:Wi-Fi|AirPort), Device: (en\d+)\)$", order, re.M)
        if len(services) != 1 or not location:
            raise ValueError("Could not identify one enabled Wi-Fi service")
        service, device = services[0]
        if not service.strip() or service.lstrip().startswith("-"):
            raise ValueError("Invalid Wi-Fi service name")
        if kind == "wifi":
            text = diagnostics.command(PROGRAM, "-getairportpower", device).strip()
            power = re.fullmatch(rf"(?:Wi-Fi|AirPort) Power \({device}\): (On|Off)", text)
            if power is None:
                raise ValueError("Unknown Wi-Fi power state")
            values = (power[1].lower(),)
        elif kind in PROXIES:
            values = manual_proxy(diagnostics.command(PROGRAM, f"-get{PROXIES[kind]}", service))
        else:
            text = diagnostics.command(PROGRAM, "-getdnsservers", service).strip()
            values = () if text == f"There aren't any DNS Servers set on {service}." else dns_values(text.splitlines())
            if not text:
                raise ValueError("Empty DNS query response")
        return Reading(location, service, device, values)
    except (CheckUnavailable, OSError, subprocess.SubprocessError, ValueError) as error:
        raise HTTPException(503, "Could not verify the current Wi-Fi service or network setting in macOS.") from error


def native_write(kind: Kind, reading: Reading, values: tuple[str, ...]) -> None:
    if kind == "wifi":
        diagnostics.command(PROGRAM, "-setairportpower", reading.device, values[0])
    elif kind in PROXIES:
        setting = PROXIES[kind]
        if values[0] == "on":
            diagnostics.command(PROGRAM, f"-set{setting}", reading.service, *values[1:], "off")
        else:
            diagnostics.command(PROGRAM, f"-set{setting}state", reading.service, "off")
    else:
        diagnostics.command(PROGRAM, "-setdnsservers", reading.service, *(values or ("Empty",)))


def describe(kind, values):
    if kind in PROXIES:
        if values == ("off",):
            return "Off"
        host, port = values[1:]
        return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    return values[0].capitalize() if kind == "wifi" else ", ".join(values) or "Automatic DNS"


def audit_state(kind, values):
    if kind == "wifi" or kind in PROXIES:
        return values[0]
    return "custom" if values else "automatic"


def display_target(reading):
    return f"{reading.service} ({reading.device}) · {reading.location}"


class NetworkRepair:
    def __init__(self, directory: Path):
        self.directory = directory
        self.offers = {}

    def undo_path(self, kind):
        return self.directory / f"{kind}-network-undo.json"

    @contextmanager
    def locked(self):
        if platform.system() != "Darwin":
            raise HTTPException(409, "These network changes are available on macOS.")
        import fcntl

        try:
            repair_policy.private_directory(self.directory, create=True)
            descriptor = os.open(self.directory / "network-settings.lock",
                                 os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            with os.fdopen(descriptor, "rb+") as lock:
                repair_policy.private_file(os.fstat(lock.fileno()))
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                yield
        except OSError as error:
            raise HTTPException(503, "Network repair storage is busy or unavailable.") from error

    def record(self, kind, path):
        try:
            repair_policy.private_directory(self.directory)
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as file:
                repair_policy.private_file(os.fstat(file.fileno()))
                data = json.loads(file.read(16384))
            if (not isinstance(data, dict) or set(data) != {"id", "target", "values"}
                    or not isinstance(data["id"], str) or not repair_policy.IDENTIFIER.fullmatch(data["id"])
                    or not isinstance(data["target"], list) or len(data["target"]) != 3
                    or not all(isinstance(value, str) for value in data["target"])
                    or not isinstance(data["values"], list) or not data["values"]
                    or not all(isinstance(value, str) for value in data["values"])):
                raise ValueError("Invalid recovery record")
            values = tuple(data["values"])
            if ((kind == "wifi" and values != ("off",)) or (kind == "dns" and dns_values(values) != values)
                    or (kind in PROXIES and proxy_values(values) != values)):
                raise ValueError("Invalid previous network settings")
            return data
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise HTTPException(503, "The saved network settings could not be read safely.") from error

    def saved(self, kind):
        return self.record(kind, self.undo_path(kind))

    def write_record(self, path, change_id, before):
        with tempfile.NamedTemporaryFile(mode="w", dir=self.directory, encoding="utf-8", delete=False) as file:
            staged = Path(file.name)
            try:
                json.dump({"id": change_id, "target": before.target, "values": before.values}, file)
                file.flush()
                os.fsync(file.fileno())
                os.replace(staged, path)
            finally:
                staged.unlink(missing_ok=True)

    def baseline_path(self, kind):
        return self.directory / f"{kind}-baseline.json"

    def expected(self, kind, reading):
        if kind not in PROXIES:
            return EXPECTED[kind]
        baseline = self.record(kind, self.baseline_path(kind))
        return tuple(baseline["values"]) if baseline and baseline["target"] == reading.target else None

    def save_baseline(self, kind, target, value):
        if kind not in PROXIES:
            raise HTTPException(404, "Only manual proxy settings have a saved baseline.")
        with self.locked():
            reading = native_read(kind)
            if target != display_target(reading) or value != describe(kind, reading.values):
                raise HTTPException(409, "The proxy changed since it was checked. Check it again before saving.")
            path = self.baseline_path(kind)
            if self.record(kind, path):
                raise HTTPException(409, "A baseline is already saved for this proxy.")
            self.write_record(path, secrets.token_urlsafe(24), reading)
        return {"saved": True}

    def status(self, kind):
        reading = native_read(kind)
        expected = self.expected(kind, reading)
        saved = self.saved(kind)
        undo = saved if saved and saved["target"] == reading.target and reading.values == expected else None
        status = {"target": display_target(reading),
                  "value": describe(kind, reading.values), "can_repair": expected is not None and reading.values != expected,
                  "rollback_id": undo["id"] if undo else None,
                  "restore": describe(kind, undo["values"]) if undo else None}
        if kind == "dns":
            status["dns"] = {"manual_servers": reading.values, **resolver_servers(reading.device)}
        if kind in PROXIES:
            status.update(baseline=describe(kind, expected) if expected is not None else None,
                          can_save=self.record(kind, self.baseline_path(kind)) is None,
                          proxy_on=reading.values[0] == "on")
        return status

    def preview(self, kind):
        with self.locked():
            reading = native_read(kind)
            expected = self.expected(kind, reading)
            if expected is None:
                raise HTTPException(409, "There is no baseline for the current Wi-Fi service.")
            if reading.values == expected:
                raise HTTPException(409, "The requested network setting is already active.")
            token = secrets.token_urlsafe(32)
            self.offers[kind] = (token, time.monotonic() + repairs.PREVIEW_SECONDS, reading, expected)
            return {"approval": token, "expires_in": repairs.PREVIEW_SECONDS, "action": ACTIONS[kind],
                    "target": display_target(reading),
                    "before": describe(kind, reading.values), "expected": describe(kind, expected)}

    def cancel(self, kind, token):
        with self.locked():
            offer = self.offers.get(kind)
            if offer and secrets.compare_digest(offer[0], token):
                self.offers.pop(kind)
            return {"canceled": True}

    def execute(self, kind, token):
        with self.locked():
            offer = self.offers.get(kind)
            if not offer or not secrets.compare_digest(offer[0], token):
                raise HTTPException(409, "Review the network change before approving it.")
            self.offers.pop(kind)
            before = native_read(kind)
            if time.monotonic() >= offer[1] or before != offer[2] or self.expected(kind, before) != offer[3]:
                raise HTTPException(409, "The preview expired or the network setting changed. Review it again.")
            return self.change(kind, before, offer[3], secrets.token_urlsafe(24), undo=False)

    def rollback(self, kind, change_id):
        with self.locked():
            before, saved = native_read(kind), self.saved(kind)
            if (not saved or not secrets.compare_digest(saved["id"], change_id)
                    or before.target != saved["target"] or before.values != self.expected(kind, before)):
                raise HTTPException(409, "The network setting or service no longer matches the saved change.")
            return self.change(kind, before, tuple(saved["values"]), change_id, undo=True)

    def change(self, kind, before, expected, change_id, *, undo):
        event = "undo_approved" if undo else "repair_approved"
        before_state = audit_state(kind, before.values)
        repairs.write_audit(self.directory, ACTIONS[kind], change_id, event, before=before_state, risk="medium")
        if not undo:
            self.write_record(self.undo_path(kind), change_id, before)
        try:
            latest = native_read(kind)
            if latest != before:
                raise HTTPException(409, "The network setting changed while preparing the update.")
        except HTTPException:
            if not undo:
                self.undo_path(kind).unlink(missing_ok=True)
            raise
        try:
            native_write(kind, before, expected)
        except (CheckUnavailable, OSError, subprocess.SubprocessError):
            pass
        try:
            after = native_read(kind)
        except HTTPException:
            after = None
        verified = after is not None and after.target == before.target and after.values == expected
        event = ("rolled_back" if verified else "undo_failed") if undo else ("verified" if verified else "unverified")
        result = {"verified": verified, "before": describe(kind, before.values),
                  "after": describe(kind, after.values) if after and after.target == before.target else "Unavailable"}
        try:
            if (undo and verified) or (not undo and after == before):
                self.undo_path(kind).unlink(missing_ok=True)
            repairs.write_audit(self.directory, ACTIONS[kind], change_id, event, before=before_state,
                                after=audit_state(kind, after.values) if after and after.target == before.target else "unavailable")
        except OSError:
            result["audit_warning"] = "Could not fully save the repair outcome. Check the network setting before retrying."
        return result


router = APIRouter(prefix="/repairs/network", tags=["repairs"])
manager = NetworkRepair(repairs.PROJECT / ".repair-state")


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProxyBaselineRequest(PreviewRequest):
    target: str
    value: str


@router.get("/{kind}/status")
def status(kind: Kind, request: Request, response: Response):
    diagnostics.require_local(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.status(kind)


@router.post("/{kind}/baseline")
def baseline(kind: Kind, body: ProxyBaselineRequest, request: Request, response: Response):
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.save_baseline(kind, body.target, body.value)


@router.post("/https-proxy/probe")
def proxy_probe(request: Request, response: Response):
    repairs.require_browser_approval(request)
    reading = native_read("https-proxy")
    if reading.values == ("off",):
        raise HTTPException(409, "The manual HTTPS proxy is off.")
    if not diagnostics.CHECK_SLOTS.acquire(blocking=False):
        raise HTTPException(503, "Other diagnostics are running. Try again shortly.")
    try:
        proxy = describe("https-proxy", reading.values)
        output = diagnostics.command(
            "/usr/bin/curl", "--disable", "--proxy", f"http://{proxy}", "--noproxy", "",
            "--proto", "=https", "--max-time", "5", "--head", "--silent", "--output", os.devnull,
            "--write-out", "%{http_code}", f"https://{network_diagnostics.TEST_HOST}/", timeout=7,
        )
    except (CheckUnavailable, OSError, subprocess.SubprocessError):
        output = ""
    finally:
        diagnostics.CHECK_SLOTS.release()
    response.headers["Cache-Control"] = "no-store"
    return {"reachable": bool(re.fullmatch(r"[23]\d{2}", output)), "hostname": network_diagnostics.TEST_HOST}


@router.post("/dns/lookup")
def lookup(request: Request, response: Response):
    repairs.require_browser_approval(request)
    if platform.system() != "Darwin":
        raise HTTPException(409, "This DNS lookup is available on macOS.")
    if not diagnostics.CHECK_SLOTS.acquire(blocking=False):
        raise HTTPException(503, "Other diagnostics are running. Try the DNS lookup again shortly.")
    try:
        addresses = diagnostics.macos_dns_lookup()
    except (CheckUnavailable, OSError, subprocess.SubprocessError) as error:
        raise HTTPException(503, "The DNS lookup could not be completed.") from error
    finally:
        diagnostics.CHECK_SLOTS.release()
    response.headers["Cache-Control"] = "no-store"
    return {"hostname": diagnostics.DNS_TEST_NAME, **addresses}


@router.post("/{kind}/preview")
def preview(kind: Kind, request: Request, response: Response, body: PreviewRequest | None = None):
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.preview(kind)


@router.post("/{kind}/cancel")
def cancel(kind: Kind, body: repairs.ApprovalTokenRequest, request: Request, response: Response):
    repairs.require_browser_approval(request)
    response.headers["Cache-Control"] = "no-store"
    return manager.cancel(kind, body.approval)


@router.post("/{kind}/execute")
def execute(kind: Kind, body: repairs.ApprovalRequest, request: Request, response: Response):
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.execute(kind, body.approval)


@router.post("/{kind}/rollback")
def rollback(kind: Kind, body: repairs.RollbackRequest, request: Request, response: Response):
    repairs.require_browser_approval(request, body.approved)
    response.headers["Cache-Control"] = "no-store"
    return manager.rollback(kind, body.repair_id)
