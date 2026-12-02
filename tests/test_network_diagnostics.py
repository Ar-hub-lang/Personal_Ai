import json
import platform

import pytest

from backend import diagnostic_explanations, diagnostics, main, network_diagnostics, windows_diagnostics
from backend.diagnostic_result import CheckUnavailable
from test_diagnostics import make_request


MACOS_OUTPUT = {
    "/sbin/ifconfig": """lo0: flags=8049<UP,LOOPBACK,RUNNING>
    inet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST>
    ether 02:11:22:33:44:55
    inet 192.0.2.22 netmask 0xffffff00 broadcast 192.0.2.255
    inet6 fe80::22%en0 prefixlen 64 secured scopeid 0xb
    inet6 2001:db8::22 prefixlen 64 autoconf
    inet6 2001:db8::33 prefixlen 64 tentative
    status: active
en1: flags=8863<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST>
    status: inactive""",
    "/usr/sbin/networksetup": "Hardware Port: Wi-Fi\nDevice: en0\n\nHardware Port: Ethernet\nDevice: en1",
    "/usr/sbin/netstat": """Routing tables

Internet:
Destination        Gateway            Flags        Netif Expire
default            192.0.2.1          UGScg          en0
default            192.0.2.2          UGR            en1

Internet6:
Destination        Gateway            Flags        Refs  Use  Mtu  Netif Expire
default            fe80::1%en0         UGcg          0     1    1500 en0""",
    "/usr/sbin/scutil": """
resolver #1
  nameserver[0] : 192.0.2.53
  nameserver[1] : 2001:db8::53
resolver #2
  nameserver[0] : 192.0.2.53""",
}

WINDOWS_OUTPUT = {
    "Adapters": [
        {"Index": 3, "Name": "Office WLAN", "Kind": "Wi-Fi", "Connected": True, "Mac": "02-11-22-33-44-55"},
        {"Index": 4, "Name": "VPN adapter", "Kind": "Network adapter", "Connected": True},
    ],
    "Addresses": [
        {"InterfaceIndex": 3, "IPAddress": "192.0.2.22", "PrefixLength": 24},
        {"InterfaceIndex": 4, "IPAddress": "2001:db8::22", "PrefixLength": 64},
        {"InterfaceIndex": 1, "IPAddress": "127.0.0.1", "PrefixLength": 8},
    ],
    "Routes": [
        {"Index": 3, "Prefix": "0.0.0.0/0", "Gateway": "192.0.2.1"},
        {"Index": 4, "Prefix": "::/0", "Gateway": "::"},
    ],
    "Dns": ["192.0.2.53", "192.0.2.53", "2001:db8::53"],
}


@pytest.fixture
def macos(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics, "command", lambda program, *args: MACOS_OUTPUT[program])


def run_connectivity(**fields):
    return make_request("POST", "/diagnostics/run", json={"check": "connectivity", **fields}).raise_for_status()


def test_macos_network_fields_and_default_privacy(macos, monkeypatch):
    def unexpected_probe():
        pytest.fail("DNS must be opt-in")

    monkeypatch.setattr(diagnostics, "macos_dns_answers", unexpected_probe)
    response = run_connectivity()
    assert response.headers["Cache-Control"] == "no-store"
    result = response.json()
    assert result["finding"]["details"]["Wi-Fi link"] == "Connected"
    assert result["finding"]["details"]["Ethernet link"] == "Disconnected"
    assert result["finding"]["details"]["DNS lookup"] == "Not requested"
    assert result["finding"]["details"]["HTTPS reachability"] == "Not requested"
    details = result["local_details"]
    assert details["Wi-Fi (en0) MAC address"] == "02:11:22:33:44:55"
    assert details["Wi-Fi (en0) IPv4 (with prefix)"] == "192.0.2.22/24"
    assert details["Wi-Fi (en0) IPv6 (with prefix)"] == "fe80::22%en0/64, 2001:db8::22/64"
    assert details["IPv4 default gateway"] == "192.0.2.1 via Wi-Fi (en0)"
    assert details["IPv6 default gateway"] == "fe80::1%en0 via Wi-Fi (en0)"
    assert details["Configured DNS server addresses"] == "192.0.2.53, 2001:db8::53"


def test_inaccessible_dns_settings_preserve_other_results(monkeypatch):
    def command(program, *args):
        if program == "/usr/sbin/scutil":
            raise CheckUnavailable("Could not read DNS config.")
        return MACOS_OUTPUT[program]

    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics, "command", command)
    result = run_connectivity().json()
    assert result["finding"]["status"] == "ok"
    assert result["finding"]["details"]["Configured DNS servers"] == "Unavailable"
    assert result["local_details"]["IPv4 default gateway"] == "192.0.2.1 via Wi-Fi (en0)"
    assert result["local_details"]["Configured DNS server addresses"] == "Unavailable"


def test_windows_routes_and_addresses(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Windows")
    monkeypatch.setattr(windows_diagnostics, "powershell", lambda script: WINDOWS_OUTPUT)
    result = run_connectivity().json()
    assert result["finding"]["status"] == "ok"
    details = result["local_details"]
    assert details["Office WLAN MAC address"] == "02:11:22:33:44:55"
    assert details["Office WLAN IPv4 (with prefix)"] == "192.0.2.22/24"
    assert details["VPN adapter IPv6 (with prefix)"] == "2001:db8::22/64"
    assert details["IPv6 default gateway"] == "On-link via VPN adapter"
    assert "127.0.0.1" not in str(details)


def test_qwen_receives_only_the_network_summary(macos, monkeypatch):
    result = run_connectivity().json()
    reading = diagnostic_explanations.read_finding(result["snapshot"])

    private = ["192.0.2.", "2001:db8:", "02:11:22:", "en0"]
    assert all(value not in json.dumps(reading) for value in private)

    async def explain(prompt, instructions, *, response_format):
        assert all(value not in prompt for value in private)
        assert json.loads(prompt)["reading"]["details"]["DNS lookup"] == "Not requested"
        return '{"possible_cause":null,"next_check":null}'

    monkeypatch.setattr(main, "ask_ollama", explain)
    response = make_request("POST", "/diagnostics/explain",
                            json={"snapshot": result["snapshot"]}).raise_for_status()
    assert response.json()["interpretation"] == result["finding"]["summary"]


@pytest.mark.parametrize("addresses, connected, routes, expected", [
    ([], False, [], "No active network adapter"),
    (["169.254.0.22/16", "fe80::22/64"], True, [], "no usable local IP address"),
    (["192.0.2.22/24"], True, [network_diagnostics.Route("en0", 6, "On-link")], "No default route"),
])
def test_local_failures_skip_external_probes(addresses, connected, routes, expected):
    adapter = network_diagnostics.Adapter("en0", "Wi-Fi", "Wi-Fi", connected)
    for address in addresses:
        host, prefix = address.split("/")
        network_diagnostics.add_address(adapter, host, prefix)
    inventory = network_diagnostics.NetworkInventory({"en0": adapter}, routes, ())

    def unexpected_probe():
        pytest.fail("There is no usable route")

    result = network_diagnostics.assess(inventory, probe=True, resolve=unexpected_probe, https=unexpected_probe)
    assert expected in result.summary
    assert result.status == "attention"
    assert result.details["DNS lookup"].startswith("Skipped")


@pytest.mark.parametrize("answers, status, expected", [
    (0, None, "Skipped because DNS did not succeed"),
    (2, None, "No HTTP response"),
    (2, 204, "HTTP 204"),
])
def test_opt_in_checks_dns_then_https(monkeypatch, answers, status, expected):
    seen = []

    def command(program, *args, **kwargs):
        if program in MACOS_OUTPUT:
            return MACOS_OUTPUT[program]
        seen.append("https")
        assert program == "/usr/bin/curl"
        assert args[0] == "--disable"
        assert args[-1] == "https://example.com/"
        assert "--head" in args and "--location" not in args
        assert kwargs["timeout"] == 7
        return str(status or "000")

    def resolve():
        seen.append("dns")
        return answers

    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics, "command", command)
    monkeypatch.setattr(diagnostics, "macos_dns_answers", resolve)
    finding = run_connectivity(probe_internet=True).json()["finding"]
    assert finding["details"]["HTTPS reachability"] == expected
    assert finding["status"] == ("ok" if status else "attention")
    assert seen == (["dns", "https"] if answers else ["dns"])


def test_foreign_origin_cannot_read_network_details():
    response = make_request("POST", "/diagnostics/run", headers={"origin": "http://other.example"},
                            json={"check": "connectivity"})
    assert response.status_code == 403
    assert "local_details" not in response.json()


@pytest.mark.skipif(platform.system() != "Windows", reason="Requires native Windows networking cmdlets")
def test_native_windows_network_measurements():
    result = run_connectivity().json()
    assert result["finding"]["status"] in {"ok", "attention"}
    assert "Configured DNS server addresses" in result["local_details"]
    assert result["finding"]["details"]["HTTPS reachability"] == "Not requested"
