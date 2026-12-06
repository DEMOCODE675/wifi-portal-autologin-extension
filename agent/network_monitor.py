"""OS Wi-Fi interface, gateway reachability, and captive-portal internet checks."""

from __future__ import annotations

import socket
import subprocess
from dataclasses import dataclass

import requests


@dataclass(frozen=True)
class WifiStatus:
    """Parsed Windows Wi-Fi interface status."""

    connected: bool
    ssid: str | None
    state: str


def parse_netsh_wlan_output(output: str) -> WifiStatus:
    """Parse `netsh wlan show interfaces` output into WifiStatus."""
    state = "unknown"
    ssid: str | None = None
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key_l = key.strip().lower()
        val = value.strip()
        if key_l == "state":
            state = val.lower()
        elif key_l == "ssid" and val:
            ssid = val

    connected = state == "connected"
    return WifiStatus(connected=connected, ssid=ssid if connected else None, state=state)


class NetworkMonitor:
    """Inspect current Wi-Fi association, gateway reachability, and internet access."""

    def __init__(self, session: requests.Session | None = None) -> None:
        self.session = session or requests.Session()

    def get_wifi_status(self) -> WifiStatus:
        """Query Windows WLAN interface state without popping a console window."""
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                ["netsh", "wlan", "show", "interfaces"],
                capture_output=True,
                text=True,
                timeout=3.0,
                creationflags=creationflags,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return WifiStatus(connected=False, ssid=None, state="error")

        if proc.returncode != 0:
            return WifiStatus(connected=False, ssid=None, state="unavailable")
        return parse_netsh_wlan_output(proc.stdout)

    def is_portal_reachable(self, host: str, port: int, timeout: float = 1.5) -> bool:
        """Check whether the captive portal host:port accepts TCP connections."""
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    def has_internet_access(self, timeout: float = 3.0) -> bool:
        """Check connectivity without following captive-portal HTTP redirects."""
        try:
            ms_resp = self.session.get(
                "http://www.msftconnecttest.com/connecttest.txt",
                allow_redirects=False,
                timeout=timeout,
            )
            if ms_resp.status_code == 200 and ms_resp.text.strip() == "Microsoft Connect Test":
                return True
        except requests.RequestException:
            pass

        try:
            g_resp = self.session.get(
                "http://clients3.google.com/generate_204",
                allow_redirects=False,
                timeout=timeout,
            )
            if g_resp.status_code == 204:
                return True
        except requests.RequestException:
            pass

        return False
