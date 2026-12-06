"""Unit tests for the WifiAutoLoginService state machine and config storage."""

from __future__ import annotations

from pathlib import Path

from agent.config import AppConfig, ConfigStore
from agent.network_monitor import WifiStatus
from agent.portal_client import LoginOutcome, PortalResult
from agent.service import AgentState, WifiAutoLoginService


class _FakeCredStore:
    def __init__(self, creds: tuple[str, str] | None) -> None:
        self.creds = creds

    def load(self) -> tuple[str, str] | None:
        return self.creds


class _FakeNetMonitor:
    def __init__(
        self,
        *,
        ssid: str | None = "Campus-WiFi",
        connected: bool = True,
        reachable: bool = True,
        online: bool = False,
    ) -> None:
        self.ssid = ssid
        self.connected = connected
        self.reachable = reachable
        self.online = online

    def get_wifi_status(self) -> WifiStatus:
        return WifiStatus(
            connected=self.connected,
            ssid=self.ssid if self.connected else None,
            state="connected" if self.connected else "disconnected",
        )

    def is_portal_reachable(self, host: str, port: int) -> bool:
        return self.reachable

    def has_internet_access(self) -> bool:
        return self.online


class _FakePortalClient:
    def __init__(self, outcomes: list[PortalResult], live_ok: bool = True) -> None:
        self.outcomes = outcomes
        self.live_ok = live_ok
        self.login_calls = 0
        self.live_calls = 0

    def login(self, username: str, password: str) -> PortalResult:
        self.login_calls += 1
        return self.outcomes.pop(0)

    def check_live(self, username: str) -> bool:
        self.live_calls += 1
        return self.live_ok

    def logout(self, username: str) -> bool:
        return True


def test_config_round_trip_and_normalization(tmp_path: Path) -> None:
    store = ConfigStore(data_dir=tmp_path)
    saved = store.save(
        AppConfig(
            portal_base_url="http://192.168.176.1:8090/httpclient.html",
            target_ssids=[" Campus-WiFi ", ""],
            check_interval_sec=2,
            keepalive_interval_sec=5,
        )
    )
    assert saved.portal_base_url == "http://192.168.176.1:8090"
    assert saved.target_ssids == ["Campus-WiFi"]
    assert saved.check_interval_sec == 10
    assert saved.keepalive_interval_sec == 30
    assert store.load() == saved


def test_ssid_filter_prevents_login_on_other_wifi(tmp_path: Path) -> None:
    store = ConfigStore(data_dir=tmp_path)
    store.save(AppConfig(target_ssids=["Campus-WiFi"]))
    client = _FakePortalClient([PortalResult(LoginOutcome.SUCCESS, "OK")])
    service = WifiAutoLoginService(
        config_store=store,
        cred_store=_FakeCredStore(("alice", "pw")),  # type: ignore[arg-type]
        network_monitor=_FakeNetMonitor(ssid="Home-WiFi", reachable=True),  # type: ignore[arg-type]
        portal_client_factory=lambda _cfg: client,  # type: ignore[return-value]
    )
    snap = service.evaluate_once()
    assert snap.state == AgentState.IDLE
    assert client.login_calls == 0


def test_fatal_auth_error_pauses_retries_until_credentials_change(tmp_path: Path) -> None:
    store = ConfigStore(data_dir=tmp_path)
    store.save(AppConfig())
    creds = _FakeCredStore(("alice", "wrong"))
    client = _FakePortalClient(
        [
            PortalResult(LoginOutcome.FATAL_AUTH_ERROR, "Invalid user name/Password"),
            PortalResult(LoginOutcome.SUCCESS, "Signed in as alice"),
        ]
    )
    service = WifiAutoLoginService(
        config_store=store,
        cred_store=creds,  # type: ignore[arg-type]
        network_monitor=_FakeNetMonitor(online=False),  # type: ignore[arg-type]
        portal_client_factory=lambda _cfg: client,  # type: ignore[return-value]
    )

    first = service.evaluate_once()
    assert first.state == AgentState.PAUSED_AUTH_ERROR
    assert client.login_calls == 1

    # Subsequent automatic tick must NOT retry with the same failed credentials.
    second = service.evaluate_once()
    assert second.state == AgentState.PAUSED_AUTH_ERROR
    assert client.login_calls == 1

    # Changing credentials automatically clears the pause and authenticates.
    creds.creds = ("alice", "correct")
    third = service.evaluate_once()
    assert third.state == AgentState.AUTHENTICATED
    assert client.login_calls == 2


def test_backoff_and_sleep_resume_detection(tmp_path: Path) -> None:
    store = ConfigStore(data_dir=tmp_path)
    store.save(AppConfig())
    wall = 1000.0
    mono = 100.0
    client = _FakePortalClient([PortalResult(LoginOutcome.TRANSIENT_ERROR, "Timeout")])
    service = WifiAutoLoginService(
        config_store=store,
        cred_store=_FakeCredStore(("alice", "pw")),  # type: ignore[arg-type]
        network_monitor=_FakeNetMonitor(online=False),  # type: ignore[arg-type]
        portal_client_factory=lambda _cfg: client,  # type: ignore[return-value]
        time_fn=lambda: wall,
        mono_fn=lambda: mono,
    )

    snap = service.evaluate_once()
    assert snap.state == AgentState.BACKOFF
    assert service.current_backoff_seconds() == 15

    # Simulate laptop sleeping for 120s wall time while monotonic only advanced 1s
    wall += 120.0
    mono += 1.0
    assert service.detect_sleep_resume() is True
