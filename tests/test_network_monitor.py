"""Unit tests for Wi-Fi SSID parsing and captive portal connectivity probes."""

from __future__ import annotations

from dataclasses import dataclass

from agent.network_monitor import NetworkMonitor, parse_netsh_wlan_output


def test_parse_netsh_connected() -> None:
    sample = """
There is 1 interface on the system:

    Name                   : Wi-Fi
    Description            : Intel(R) Wi-Fi 6E AX211 160MHz
    State                  : connected
    SSID                   : Hostel-WiFi
    BSSID                  : aa:bb:cc:dd:ee:ff
    Network type           : Infrastructure
    Signal                 : 92%
"""
    status = parse_netsh_wlan_output(sample)
    assert status.connected is True
    assert status.ssid == "Hostel-WiFi"
    assert status.state == "connected"


def test_parse_netsh_disconnected() -> None:
    sample = """
    Name                   : Wi-Fi
    State                  : disconnected
"""
    status = parse_netsh_wlan_output(sample)
    assert status.connected is False
    assert status.ssid is None


@dataclass
class _ProbeResp:
    status_code: int
    text: str = ""


class _RedirectingSession:
    def get(self, url: str, allow_redirects: bool, timeout: float) -> _ProbeResp:
        assert allow_redirects is False
        return _ProbeResp(302, "Redirect to 192.168.176.1:8090")


class _OnlineSession:
    def get(self, url: str, allow_redirects: bool, timeout: float) -> _ProbeResp:
        assert allow_redirects is False
        if "msftconnecttest" in url:
            return _ProbeResp(200, "Microsoft Connect Test")
        return _ProbeResp(204, "")


def test_captive_portal_redirect_not_treated_as_online() -> None:
    monitor = NetworkMonitor(session=_RedirectingSession())  # type: ignore[arg-type]
    assert monitor.has_internet_access() is False


def test_genuine_internet_probe_returns_true() -> None:
    monitor = NetworkMonitor(session=_OnlineSession())  # type: ignore[arg-type]
    assert monitor.has_internet_access() is True
