"""Read the host's network settings and summarize them without exposing identifiers to Qwen."""

import ipaddress
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from backend.diagnostic_result import CheckUnavailable, Finding

TEST_HOST = "example.com"
STAGE = "Check stage"


class NetworkStage(StrEnum):
    LINK = "Network link"
    ADDRESS = "IP addressing"
    ROUTE = "Default route"
    DNS = "DNS"
    HTTPS = "HTTPS"
    LOCAL = "Local connection"
    COMPLETE = "Internet probe"
    UNAVAILABLE = "Measurement unavailable"

Address = ipaddress.IPv4Interface | ipaddress.IPv6Interface
ReadCommand = Callable[..., str]

WINDOWS_INVENTORY = """
$routes = @(Get-NetRoute -PolicyStore ActiveStore | Where-Object {
    $_.DestinationPrefix -in @('0.0.0.0/0', '::/0')
} | Sort-Object -Property @{Expression={ [long]$_.RouteMetric + [long]$_.InterfaceMetric }})
$adapters = @(Get-NetAdapter -IncludeHidden | Where-Object {
    $_.HardwareInterface -or $_.ifIndex -in $routes.InterfaceIndex
} | ForEach-Object {
    $kind = 'Network adapter'
    if ($_.NdisPhysicalMedium -in @(1,9) -or $_.NdisMedium -eq 16) { $kind = 'Wi-Fi' }
    elseif ($_.HardwareInterface -and $_.NdisPhysicalMedium -in @(0,14)) { $kind = 'Ethernet' }
    @{ Index = $_.ifIndex; Name = $_.Name; Kind = $kind
       Connected = $_.Status -eq 'Up'; Mac = $_.MacAddress }
})
# A tunnel can install a default route without appearing in Get-NetAdapter.
$known = @($adapters | ForEach-Object { $_.Index })
$adapters += @(Get-NetIPInterface -PolicyStore ActiveStore | Where-Object {
    $_.InterfaceIndex -in $routes.InterfaceIndex -and $_.InterfaceIndex -notin $known
} | Group-Object InterfaceIndex | ForEach-Object {
    $interface = $_.Group[0]
    @{ Index = $interface.InterfaceIndex; Name = $interface.InterfaceAlias
       Kind = 'Network adapter'; Connected = $interface.ConnectionState -eq 'Connected' }
})
$connected = @($adapters | Where-Object { $_.Connected } | ForEach-Object { $_.Index })
$dns = $null
try {
    $dns = @(Get-DnsClientServerAddress | Where-Object { $_.InterfaceIndex -in $connected } |
        ForEach-Object { $_.ServerAddresses })
} catch {}
@{
    Adapters = @($adapters)
    Addresses = @(Get-NetIPAddress -PolicyStore ActiveStore | Where-Object {
        $_.AddressState -in @('Preferred', 'Deprecated')
    } | Select-Object InterfaceIndex, IPAddress, PrefixLength)
    Routes = @($routes | ForEach-Object {
        @{ Index = $_.InterfaceIndex; Prefix = $_.DestinationPrefix; Gateway = $_.NextHop }
    })
    Dns = $dns
} | ConvertTo-Json -Compress -Depth 5
"""


@dataclass
class Adapter:
    key: str
    name: str
    kind: str
    connected: bool
    mac: str = ""
    addresses: list[Address] = field(default_factory=list)


@dataclass(frozen=True)
class Route:
    adapter: str
    family: int
    gateway: str


@dataclass
class NetworkInventory:
    adapters: dict[str, Adapter]
    routes: list[Route]
    dns: tuple[str, ...] | None


def mac_address(value: str) -> str:
    value = value.lower().replace("-", ":")
    if re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", value) and value != "00:00:00:00:00:00":
        return value
    return ""


def ip_literal(value: str) -> str:
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return ""


def dns_addresses(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(address for value in values if (address := ip_literal(value))))


def add_address(adapter: Adapter, address: str, prefix: str | int) -> None:
    try:
        entry = ipaddress.ip_interface(f"{address}/{prefix}")
    except ValueError:
        return
    if entry not in adapter.addresses:
        adapter.addresses.append(entry)


def macos_adapters(interfaces: str, ports: str) -> dict[str, Adapter]:
    hardware = {device: name for name, device in re.findall(
        r"^Hardware Port: (.+)\nDevice: (\S+)", ports, re.M,
    )}
    adapters = {}
    adapter = None
    for line in interfaces.splitlines():
        match = re.match(r"^(\S+): flags=[^<]*<([^>]+)>", line)
        if match:
            key, flag_text = match.groups()
            flags = set(flag_text.split(","))
            if "LOOPBACK" in flags:
                adapter = None
                continue
            name = hardware.get(key, key)
            kind = "Network adapter"
            if name in {"Wi-Fi", "AirPort"}:
                kind = "Wi-Fi"
            elif "Ethernet" in name or name.startswith("LAN"):
                kind = "Ethernet"
            label = f"{name} ({key})" if name != key else key
            adapter = adapters[key] = Adapter(key, label, kind, {"UP", "RUNNING"} <= flags)
            continue
        if adapter is None or not line.startswith((" ", "\t")):
            continue
        fields = line.split()
        if len(fields) >= 2 and fields[0] == "status:":
            adapter.connected = fields[1] == "active"
        elif len(fields) >= 2 and fields[0] == "ether":
            adapter.mac = mac_address(fields[1])
        elif len(fields) >= 4 and fields[0] == "inet" and fields[2] == "netmask":
            try:
                mask = str(ipaddress.IPv4Address(int(fields[3], 16))) if fields[3].startswith("0x") else fields[3]
                add_address(adapter, fields[1], mask)
            except ValueError:
                continue
        elif len(fields) >= 4 and fields[0] == "inet6" and fields[2] == "prefixlen":
            if not {"tentative", "duplicated", "detached"} & set(fields[4:]):
                add_address(adapter, fields[1], fields[3])
    return adapters


def macos_routes(output: str) -> list[Route]:
    routes = []
    family, interface_column = 0, None
    for line in output.splitlines():
        if line in {"Internet:", "Internet6:"}:
            family = 4 if line == "Internet:" else 6
            interface_column = None
            continue
        fields = line.split()
        if fields and fields[0] == "Destination" and "Netif" in fields:
            interface_column = fields.index("Netif")
        if (family and interface_column is not None and len(fields) > interface_column
                and fields[0] == "default" and "U" in fields[2] and not {"R", "B"} & set(fields[2])):
            gateway = "On-link" if fields[1].startswith("link#") else ip_literal(fields[1])
            if gateway:
                routes.append(Route(fields[interface_column], family, gateway))
    return routes


def macos_inventory(command: ReadCommand) -> NetworkInventory:
    interfaces = command("/sbin/ifconfig", "-a")
    try:
        ports = command("/usr/sbin/networksetup", "-listallhardwareports")
    except (CheckUnavailable, OSError, subprocess.TimeoutExpired):
        ports = ""
    routes = macos_routes(command("/usr/sbin/netstat", "-rn"))
    try:
        resolvers = command("/usr/sbin/scutil", "--dns")
    except (CheckUnavailable, OSError, subprocess.TimeoutExpired):
        dns = None
    else:
        dns = dns_addresses(re.findall(r"^\s*nameserver\[\d+\]\s*:\s*(\S+)", resolvers, re.M))
    return NetworkInventory(macos_adapters(interfaces, ports), routes, dns)


def windows_inventory(powershell: Callable[[str], dict]) -> NetworkInventory:
    data = powershell(WINDOWS_INVENTORY)
    adapters = {
        str(row["Index"]): Adapter(str(row["Index"]), row["Name"], row["Kind"], row["Connected"],
                                   mac_address(row.get("Mac") or ""))
        for row in data["Adapters"]
    }
    for row in data["Addresses"]:
        if adapter := adapters.get(str(row["InterfaceIndex"])):
            add_address(adapter, row["IPAddress"], row["PrefixLength"])
    routes = []
    for row in data["Routes"]:
        gateway = ip_literal(row["Gateway"])
        if gateway:
            routes.append(Route(str(row["Index"]), 4 if row["Prefix"] == "0.0.0.0/0" else 6,
                                "On-link" if gateway in {"0.0.0.0", "::"} else gateway))
    dns = dns_addresses(data["Dns"]) if data["Dns"] is not None else None
    return NetworkInventory(adapters, routes, dns)


def usable(address: Address) -> bool:
    ip = address.ip
    return not (ip.is_unspecified or ip.is_loopback or ip.is_multicast or ip.is_link_local)


def describe_link(adapters: list[Adapter], kind: str) -> str:
    links = [adapter.connected for adapter in adapters if adapter.kind == kind]
    if any(links):
        return "Connected"
    return "Disconnected" if links else "No adapter identified"


def private_details(inventory: NetworkInventory) -> dict[str, str]:
    details = {}
    route_adapters = {route.adapter for route in inventory.routes}
    for adapter in inventory.adapters.values():
        if (adapter.kind == "Network adapter" and adapter.key not in route_adapters
                and not (adapter.connected and any(map(usable, adapter.addresses)))):
            continue
        prefix = adapter.name
        details[f"{prefix} link"] = "Connected" if adapter.connected else "Disconnected"
        details[f"{prefix} MAC address"] = adapter.mac or "Unavailable"
        for family in (4, 6):
            addresses = [str(address) for address in adapter.addresses if address.version == family]
            details[f"{prefix} IPv{family} (with prefix)"] = ", ".join(addresses) or "None reported"
    for family in (4, 6):
        routes = []
        for route in inventory.routes:
            if route.family == family:
                adapter = inventory.adapters.get(route.adapter)
                routes.append(f"{route.gateway} via {adapter.name if adapter else route.adapter}")
        details[f"IPv{family} default gateway"] = ", ".join(dict.fromkeys(routes)) or "None reported"
    details["Configured DNS server addresses"] = (
        "Unavailable" if inventory.dns is None else ", ".join(inventory.dns) or "None reported"
    )
    return details


def https_status(command: ReadCommand, curl: str) -> int | None:
    output = command(
        curl, "--disable", "--noproxy", "*", "--max-time", "5", "--head", "--silent",
        "--output", os.devnull, "--write-out", "%{http_code}", f"https://{TEST_HOST}/", timeout=7,
    )
    return int(output) if re.fullmatch(r"[2-5]\d{2}", output) else None


def assess(
    inventory: NetworkInventory, *, probe: bool, resolve: Callable[[], int],
    https: Callable[[], int | None],
) -> Finding:
    adapters = list(inventory.adapters.values())
    active = [adapter for adapter in adapters if adapter.connected]
    available = {(adapter.key, address.version) for adapter in active
                 for address in adapter.addresses if usable(address)}
    route_ready = any((route.adapter, route.family) in available for route in inventory.routes)
    skipped = "Skipped because the local route was unavailable" if probe else "Not requested"
    details = {
        STAGE: NetworkStage.LINK,
        "Wi-Fi link": describe_link(adapters, "Wi-Fi"),
        "Ethernet link": describe_link(adapters, "Ethernet"),
        "Usable local address": bool(available),
        "Default route for a usable address": route_ready,
        "Configured DNS servers": "Unavailable" if inventory.dns is None else len(inventory.dns),
        "DNS lookup": skipped,
        "HTTPS reachability": skipped,
    }
    if not active:
        return Finding("No active network adapter was detected.", details, "attention")
    if not available:
        details[STAGE] = NetworkStage.ADDRESS
        return Finding("An adapter is active, but it has no usable local IP address.", details, "attention")
    if not route_ready:
        details[STAGE] = NetworkStage.ROUTE
        return Finding("No default route was found for a connected adapter’s usable IP address.", details, "attention")
    if not probe:
        details[STAGE] = NetworkStage.LOCAL
        return Finding("A local IP address and default route were found. Internet reachability was not tested.", details)

    details[STAGE] = NetworkStage.DNS
    details["HTTPS reachability"] = "Skipped because DNS did not succeed"
    try:
        resolved = resolve() > 0
    except (CheckUnavailable, OSError, subprocess.TimeoutExpired):
        details["DNS lookup"] = "Unavailable"
        return Finding("The DNS test could not be completed.", details, "unavailable")
    details["DNS lookup"] = "Resolved test hostname" if resolved else "No addresses returned"
    if not resolved:
        return Finding(f"The system resolver returned no addresses for {TEST_HOST}.", details, "attention")

    details[STAGE] = NetworkStage.HTTPS
    try:
        status = https()
    except (CheckUnavailable, subprocess.TimeoutExpired):
        status = None
    except OSError:
        details["HTTPS reachability"] = "Unavailable"
        return Finding("DNS succeeded, but the HTTPS test could not be started.", details, "unavailable")
    if status is None:
        details["HTTPS reachability"] = "No HTTP response"
        return Finding(f"DNS resolved {TEST_HOST}, but the HTTPS test received no response.", details, "attention")
    details[STAGE] = NetworkStage.COMPLETE
    details["HTTPS reachability"] = f"HTTP {status}"
    return Finding(f"{TEST_HOST} responded over direct HTTPS (HTTP {status}). Proxy settings were not tested.", details)
