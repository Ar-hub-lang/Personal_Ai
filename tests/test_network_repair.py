import sys
from dataclasses import replace

import pytest

from backend import network_repair, repairs
from backend.diagnostic_result import CheckUnavailable
from test_diagnostics import make_request


ORIGIN = {"Origin": "http://127.0.0.1"}
PREFIX = "/repairs/network"
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Uses native macOS private repair locking")


def post(kind, action, **body):
    return make_request("POST", f"{PREFIX}/{kind}/{action}", headers=ORIGIN, json=body)


@pytest.fixture
def configured(monkeypatch, tmp_path):
    manager = network_repair.NetworkRepair(tmp_path / "audit")
    state = {kind: network_repair.Reading("Automatic", "Wi-Fi", "en0", values) for kind, values in {
        "wifi": ("off",), "dns": ("192.0.2.4", "2001:db8::4"),
    }.items()}

    def write(kind, before, expected):
        assert before == state[kind]
        state[kind] = replace(before, values=expected)

    monkeypatch.setattr(network_repair, "manager", manager)
    monkeypatch.setattr(network_repair, "native_read", state.__getitem__)
    monkeypatch.setattr(network_repair, "native_write", write)
    monkeypatch.setattr(repairs.manager, "audit_dir", manager.directory)
    return manager, state


@pytest.mark.parametrize("kind", ["wifi", "dns"])
def test_explicit_approval_verify_and_exact_undo_after_restart(configured, monkeypatch, kind):
    manager, state = configured
    original = state[kind]
    offer = post(kind, "preview").raise_for_status().json()
    assert state[kind] == original and "Wi-Fi (en0)" in offer["target"]
    assert post(kind, "execute", approval=offer["approval"], approved=False).status_code == 403
    assert state[kind] == original
    result = post(kind, "execute", approval=offer["approval"], approved=True).raise_for_status().json()
    assert result["verified"] and state[kind].values == network_repair.EXPECTED[kind]
    assert post(kind, "execute", approval=offer["approval"], approved=True).status_code == 409
    restarted = network_repair.NetworkRepair(manager.directory)
    monkeypatch.setattr(network_repair, "manager", restarted)
    record = make_request("GET", f"{PREFIX}/{kind}/status").raise_for_status().json()
    assert record["restore"] == offer["before"]
    assert post(kind, "rollback", approved=True, repair_id=record["rollback_id"]).raise_for_status().json()["verified"]
    assert state[kind] == original and not restarted.undo_path(kind).exists()
    audit = make_request("GET", "/repairs/audit").raise_for_status().text
    assert "192.0.2.4" not in audit and "2001:db8::4" not in audit


def test_target_change_cancel_and_expiry_require_fresh_approval(configured, monkeypatch):
    manager, state = configured
    assert post("dns", "preview", service="Other service").status_code == 422
    offer = post("dns", "preview").raise_for_status().json()
    assert post("dns", "cancel", approval=offer["approval"]).raise_for_status().json()["canceled"]
    assert post("dns", "execute", approved=True, approval=offer["approval"]).status_code == 409
    offer = post("dns", "preview").raise_for_status().json()
    state["dns"] = replace(state["dns"], location="Work")
    assert post("dns", "execute", approved=True, approval=offer["approval"]).status_code == 409
    assert not manager.undo_path("dns").exists()
    denied = make_request("POST", f"{PREFIX}/wifi/preview", headers={"Origin": "http://other.invalid"})
    assert denied.status_code == 403
    monkeypatch.setattr(repairs, "PREVIEW_SECONDS", 0)
    offer = post("wifi", "preview").raise_for_status().json()
    assert post("wifi", "execute", approved=True, approval=offer["approval"]).status_code == 409
    assert state["wifi"].values == ("off",)


def test_auth_denied_by_macos_is_never_reported_as_verified(configured, monkeypatch):
    manager, state = configured

    def denied(*args):
        raise CheckUnavailable("Administrator approval is required")

    monkeypatch.setattr(network_repair, "native_write", denied)
    offer = post("wifi", "preview").raise_for_status().json()
    result = post("wifi", "execute", approved=True, approval=offer["approval"]).raise_for_status().json()
    assert not result["verified"] and state["wifi"].values == ("off",)
    assert not manager.undo_path("wifi").exists()


def test_reads_native_wifi_power_and_automatic_dns_without_mutations(monkeypatch):
    def command(program, action, *args):
        assert program == "/usr/sbin/networksetup" and not action.startswith("-set")
        return {"-getcurrentlocation": "Automatic", "-listnetworkserviceorder":
                "(1) Bluetooth PAN\n(Hardware Port: Bluetooth PAN, Device: en3)\n\n"
                "(2) Wi-Fi\n(Hardware Port: Wi-Fi, Device: en0)\n",
                "-getairportpower": "Wi-Fi Power (en0): Off",
                "-getdnsservers": "There aren't any DNS Servers set on Wi-Fi."}[action]

    monkeypatch.setattr(network_repair.diagnostics, "command", command)
    assert network_repair.native_read("wifi").values == ("off",)
    assert network_repair.native_read("dns").values == ()


def test_dns_status_shows_manual_default_and_wifi_resolvers(configured, monkeypatch):
    _, state = configured

    def command(*args):
        assert args == ("/usr/sbin/scutil", "--dns")
        return """DNS configuration

resolver #1
  nameserver[0] : 192.0.2.1
  nameserver[1] : 2001:db8::1
  if_index : 12 (en1)

resolver #2
  nameserver[0] : 192.0.2.99
  if_index : 14 (utun1)

DNS configuration (for scoped queries)

resolver #1
  nameserver[0] : 192.0.2.2
  nameserver[1] : fe80::1%en0
  nameserver[2] : 192.0.2.2
  if_index : 6 (en0)
"""

    monkeypatch.setattr(network_repair.diagnostics, "command", command)
    response = make_request("GET", f"{PREFIX}/dns/status").raise_for_status()
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["dns"] == {
        "manual_servers": ["192.0.2.4", "2001:db8::4"],
        "default_servers": ["192.0.2.1", "2001:db8::1"],
        "wifi_servers": ["192.0.2.2", "fe80::1%en0"],
    }
    state["dns"] = replace(state["dns"], values=())
    assert make_request("GET", f"{PREFIX}/dns/status").json()["dns"]["manual_servers"] == []
    assert "dns" not in make_request("GET", f"{PREFIX}/wifi/status").json()


def test_dns_lookup_is_local_and_returns_both_address_families(monkeypatch):
    calls = []

    def command(*args):
        calls.append(args)
        return "name: example.com\nip_address: 192.0.2.4\nip_address: 192.0.2.4\nipv6_address: 2001:db8::4"

    monkeypatch.setattr(network_repair.diagnostics, "command", command)
    denied = make_request("POST", f"{PREFIX}/dns/lookup", headers={"Origin": "http://other.invalid"})
    assert denied.status_code == 403 and not calls
    response = post("dns", "lookup").raise_for_status()
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {"hostname": "example.com", "ipv4": ["192.0.2.4"], "ipv6": ["2001:db8::4"]}
    assert calls == [("/usr/bin/dscacheutil", "-q", "host", "-a", "name", "example.com")]


def test_wifi_dns_repair_rechecks_native_settings_and_restores_both_servers(monkeypatch, tmp_path):
    original = ("192.0.2.4", "2001:db8::4")
    servers = original
    writes = []

    def simulate_networksetup(program, action, *args):
        nonlocal servers
        if (program, action, args) == ("/usr/sbin/scutil", "--dns", ()):
            return "No DNS configuration available"
        assert program == "/usr/sbin/networksetup"
        if action == "-getcurrentlocation":
            return "Support pilot"
        if action == "-listnetworkserviceorder":
            return "(1) Test Wi-Fi\n(Hardware Port: Wi-Fi, Device: en9)"
        assert args[0] == "Test Wi-Fi"
        if action == "-getdnsservers":
            return "\n".join(servers) or "There aren't any DNS Servers set on Test Wi-Fi."
        assert action == "-setdnsservers"
        writes.append(args[1:])
        servers = () if args[1:] == ("Empty",) else args[1:]
        return ""

    monkeypatch.setattr(network_repair.diagnostics, "command", simulate_networksetup)
    monkeypatch.setattr(network_repair, "manager", network_repair.NetworkRepair(tmp_path / "repair"))
    status_path = f"{PREFIX}/dns/status"
    assert make_request("GET", status_path).raise_for_status().json()["dns"]["manual_servers"] == list(original)
    approval = post("dns", "preview").raise_for_status().json()["approval"]
    assert post("dns", "execute", approved=False, approval=approval).status_code == 403
    assert not writes
    result = post("dns", "execute", approved=True, approval=approval).raise_for_status().json()
    assert result["verified"] and writes == [("Empty",)]
    automatic = make_request("GET", status_path).raise_for_status().json()
    assert automatic["dns"]["manual_servers"] == [] and automatic["value"] == "Automatic DNS"
    restored = post("dns", "rollback", approved=True, repair_id=automatic["rollback_id"]).raise_for_status().json()
    assert restored["verified"] and writes == [("Empty",), original]
    assert make_request("GET", status_path).raise_for_status().json()["dns"]["manual_servers"] == list(original)


def test_writes_use_only_the_native_adapter_and_reviewed_values(monkeypatch):
    calls = []
    monkeypatch.setattr(network_repair.diagnostics, "command", lambda *args: calls.append(args))
    reading = network_repair.Reading("Test", "Test Wi-Fi", "en7", ())
    network_repair.native_write("wifi", reading, ("on",))
    network_repair.native_write("dns", reading, ())
    network_repair.native_write("dns", reading, ("192.0.2.4",))
    assert calls == [
        ("/usr/sbin/networksetup", "-setairportpower", "en7", "on"),
        ("/usr/sbin/networksetup", "-setdnsservers", "Test Wi-Fi", "Empty"),
        ("/usr/sbin/networksetup", "-setdnsservers", "Test Wi-Fi", "192.0.2.4"),
    ]


@pytest.mark.parametrize("kind, original", [
    ("http-proxy", ("off",)),
    ("https-proxy", ("on", "original.invalid", "8080")),
])
def test_proxy_baseline_detects_drift_restores_and_undoes(configured, monkeypatch, kind, original):
    manager, state = configured
    state[kind] = network_repair.Reading("Automatic", "Wi-Fi", "en0", original)
    status_path = f"{PREFIX}/{kind}/status"
    current = make_request("GET", status_path).raise_for_status().json()
    snapshot = {"target": current["target"], "value": current["value"]}
    assert post(kind, "baseline", **{**snapshot, "value": "stale"}).status_code == 409
    assert post(kind, "baseline", **snapshot).raise_for_status().json()["saved"]
    assert post(kind, "baseline", **snapshot).status_code == 409
    assert not manager.baseline_path(kind).stat().st_mode & 0o077

    wrong = ("on", "proxy.invalid", "3128")
    state[kind] = replace(state[kind], values=wrong)
    monkeypatch.setattr(network_repair, "manager", network_repair.NetworkRepair(manager.directory))
    current = make_request("GET", status_path).raise_for_status().json()
    assert current["can_repair"] and current["value"] == "proxy.invalid:3128"
    preview = post(kind, "preview").raise_for_status().json()
    assert post(kind, "execute", approval=preview["approval"], approved=False).status_code == 403
    state[kind] = replace(state[kind], location="Work")
    assert post(kind, "execute", approval=preview["approval"], approved=True).status_code == 409
    assert not make_request("GET", status_path).raise_for_status().json()["can_repair"]
    state[kind] = replace(state[kind], location="Automatic")
    preview = post(kind, "preview").raise_for_status().json()
    assert post(kind, "execute", approval=preview["approval"], approved=True).raise_for_status().json()["verified"]
    assert state[kind].values == original
    current = make_request("GET", status_path).raise_for_status().json()
    assert not current["can_repair"] and current["value"] == current["baseline"]
    assert post(kind, "rollback", approved=True, repair_id=current["rollback_id"]).raise_for_status().json()["verified"]
    assert state[kind].values == wrong
    assert "proxy.invalid" not in make_request("GET", "/repairs/audit").text


def test_proxy_probe_uses_only_reviewed_native_address_and_fixed_https_destination(configured, monkeypatch):
    _, state = configured
    state["https-proxy"] = network_repair.Reading("Automatic", "Wi-Fi", "en0", ("on", "2001:db8::1", "8080"))
    calls = []

    def command(*args, **kwargs):
        calls.append(args)
        return "200"

    monkeypatch.setattr(network_repair.diagnostics, "command", command)
    denied = make_request("POST", f"{PREFIX}/https-proxy/probe", headers={"Origin": "http://other.invalid"})
    assert denied.status_code == 403 and not calls
    assert post("https-proxy", "probe").raise_for_status().json() == {"reachable": True, "hostname": "example.com"}
    assert calls[0][calls[0].index("--proxy") + 1] == "http://[2001:db8::1]:8080"
    assert calls[0][-1] == "https://example.com/"
    assert network_repair.manual_proxy("Enabled: No\nServer: \nPort: 0\nAuthenticated Proxy Enabled: 0") == ("off",)
    with pytest.raises(network_repair.HTTPException):
        network_repair.manual_proxy("Enabled: Yes\nServer: proxy.invalid\nPort: 80\nAuthenticated Proxy Enabled: 1")
