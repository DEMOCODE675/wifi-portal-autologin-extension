"""Core auto-login state machine, backoff, wake detection, and Win32 IPC."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from enum import StrEnum

from agent import APP_NAME
from agent.config import AppConfig, ConfigStore, portal_host_port
from agent.credentials import CredentialStore
from agent.network_monitor import NetworkMonitor
from agent.portal_client import LoginOutcome, SophosPortalClient

MUTEX_NAME = "Local\\WifiAutoLoginInstanceMutex"
TRIGGER_EVENT_NAME = "Local\\WifiAutoLoginTriggerEvent"

ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0x00000000
BACKOFF_STEPS_SEC = (5, 15, 30, 60, 120, 300)


class AgentState(StrEnum):
    """Operational states exposed to tray UI and logs."""

    IDLE = "idle"
    CHECKING = "checking"
    AUTHENTICATED = "authenticated"
    PAUSED_AUTH_ERROR = "paused_auth_error"
    BACKOFF = "backoff"
    NO_CREDENTIALS = "no_credentials"


@dataclass
class StatusSnapshot:
    """Immutable view of the agent's latest evaluation."""

    state: AgentState
    detail: str
    ssid: str | None = None
    last_check_ts: float = 0.0
    last_login_ts: float | None = None
    paused_manually: bool = False


class Win32SignalBridge:
    """Single-instance mutex and cross-process wakeup event using Win32 kernel objects."""

    def __init__(
        self,
        mutex_name: str = MUTEX_NAME,
        event_name: str = TRIGGER_EVENT_NAME,
    ) -> None:
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._configure_api()
        self.mutex_name = mutex_name
        self.event_name = event_name
        self._mutex_handle: wintypes.HANDLE | None = None
        self._event_handle: wintypes.HANDLE | None = None

    def _configure_api(self) -> None:
        self._kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.CreateMutexW.restype = wintypes.HANDLE

        self._kernel32.CreateEventW.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        self._kernel32.CreateEventW.restype = wintypes.HANDLE

        self._kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.OpenEventW.restype = wintypes.HANDLE

        self._kernel32.SetEvent.argtypes = [wintypes.HANDLE]
        self._kernel32.SetEvent.restype = wintypes.BOOL

        self._kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self._kernel32.WaitForSingleObject.restype = wintypes.DWORD

        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.restype = wintypes.BOOL

    def acquire_primary_instance(self) -> bool:
        """Acquire primary instance mutex; returns False if another instance owns it."""
        handle = self._kernel32.CreateMutexW(None, False, self.mutex_name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        already_exists = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
        if already_exists:
            self._kernel32.CloseHandle(handle)
            return False
        self._mutex_handle = handle
        self._event_handle = self._kernel32.CreateEventW(None, False, False, self.event_name)
        return True

    def trigger_existing_instance(self) -> bool:
        """Wake a running tray instance if its event object exists."""
        EVENT_MODIFY_STATE = 0x0002
        handle = self._kernel32.OpenEventW(EVENT_MODIFY_STATE, False, self.event_name)
        if not handle:
            return False
        try:
            return bool(self._kernel32.SetEvent(handle))
        finally:
            self._kernel32.CloseHandle(handle)

    def signal_local(self) -> None:
        """Wake the local wait loop."""
        if self._event_handle:
            self._kernel32.SetEvent(self._event_handle)

    def wait_for_trigger(self, timeout_sec: float) -> bool:
        """Wait until signaled or timeout expires; returns True if signaled."""
        if not self._event_handle:
            time.sleep(timeout_sec)
            return False
        timeout_ms = max(100, int(timeout_sec * 1000))
        result = self._kernel32.WaitForSingleObject(self._event_handle, timeout_ms)
        return result == WAIT_OBJECT_0

    def close(self) -> None:
        """Release Win32 kernel handles."""
        if self._event_handle:
            self._kernel32.CloseHandle(self._event_handle)
            self._event_handle = None
        if self._mutex_handle:
            self._kernel32.CloseHandle(self._mutex_handle)
            self._mutex_handle = None


class WifiAutoLoginService:
    """State machine managing portal authentication, keep-alive, and sleep/wake recovery."""

    def __init__(
        self,
        config_store: ConfigStore,
        cred_store: CredentialStore,
        network_monitor: NetworkMonitor,
        portal_client_factory: Callable[[AppConfig], SophosPortalClient] | None = None,
        logger: logging.Logger | None = None,
        on_status_change: Callable[[StatusSnapshot], None] | None = None,
        time_fn: Callable[[], float] = time.time,
        mono_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config_store = config_store
        self.cred_store = cred_store
        self.network_monitor = network_monitor
        self.portal_client_factory = portal_client_factory or self._default_client_factory
        self.logger = logger or logging.getLogger(APP_NAME)
        self.on_status_change = on_status_change
        self._time = time_fn
        self._mono = mono_fn

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._paused_manually = False
        self._backoff_index = 0
        self._failed_creds: tuple[str, str] | None = None
        self._last_keepalive_mono = 0.0
        self._last_wall_ts = self._time()
        self._last_mono_ts = self._mono()
        self.snapshot = StatusSnapshot(state=AgentState.IDLE, detail="Starting...")

    @staticmethod
    def _default_client_factory(config: AppConfig) -> SophosPortalClient:
        return SophosPortalClient(
            config.portal_base_url,
            product_type=config.product_type,
            verify_tls=config.verify_tls,
        )

    def _publish(self, snapshot: StatusSnapshot) -> StatusSnapshot:
        self.snapshot = snapshot
        if self.on_status_change:
            try:
                self.on_status_change(snapshot)
            except Exception:
                self.logger.exception("Status callback failed")
        return snapshot

    def set_paused(self, paused: bool) -> None:
        """Pause or resume automatic checks from the tray menu."""
        with self._lock:
            self._paused_manually = paused
            if not paused and self.snapshot.state == AgentState.PAUSED_AUTH_ERROR:
                self.snapshot = StatusSnapshot(
                    state=AgentState.IDLE,
                    detail="Resuming...",
                    ssid=self.snapshot.ssid,
                )
        self.request_immediate_check()

    def clear_auth_error_and_retry(self) -> StatusSnapshot:
        """Clear fatal auth-error pause (e.g. after updating credentials) and evaluate."""
        with self._lock:
            self._backoff_index = 0
            self._failed_creds = None
            if self.snapshot.state == AgentState.PAUSED_AUTH_ERROR:
                self.snapshot = StatusSnapshot(state=AgentState.IDLE, detail="Retrying...")
        return self.evaluate_once(force_login=True)

    def request_immediate_check(self) -> None:
        """Interrupt any idle wait to run an evaluation immediately."""
        self._wake_event.set()

    def stop(self) -> None:
        """Signal the background loop to exit cleanly."""
        self._stop_event.set()
        self._wake_event.set()

    def detect_sleep_resume(self) -> bool:
        """Detect laptop sleep/hibernate by comparing wall clock against monotonic clock."""
        now_wall = self._time()
        now_mono = self._mono()
        wall_delta = now_wall - self._last_wall_ts
        mono_delta = now_mono - self._last_mono_ts
        self._last_wall_ts = now_wall
        self._last_mono_ts = now_mono
        return (wall_delta - mono_delta) > 15.0

    def evaluate_once(self, force_login: bool = False) -> StatusSnapshot:
        """Run a single check/login/keep-alive cycle safely."""
        with self._lock:
            now_ts = self._time()
            now_mono = self._mono()
            config = self.config_store.load()

            if self._paused_manually:
                return self._publish(
                    StatusSnapshot(
                        state=AgentState.IDLE,
                        detail="Paused by user",
                        last_check_ts=now_ts,
                        last_login_ts=self.snapshot.last_login_ts,
                        paused_manually=True,
                    )
                )

            if not config.auto_login_enabled and not force_login:
                return self._publish(
                    StatusSnapshot(
                        state=AgentState.IDLE,
                        detail="Auto-login disabled in settings",
                        last_check_ts=now_ts,
                        last_login_ts=self.snapshot.last_login_ts,
                    )
                )

            wifi = self.network_monitor.get_wifi_status()
            if config.target_ssids:
                allowed = {s.casefold() for s in config.target_ssids}
                if not wifi.connected or not wifi.ssid or wifi.ssid.casefold() not in allowed:
                    self._backoff_index = 0
                    ssid_label = wifi.ssid or "Not connected"
                    return self._publish(
                        StatusSnapshot(
                            state=AgentState.IDLE,
                            detail=f"Waiting for target Wi-Fi ({ssid_label})",
                            ssid=wifi.ssid,
                            last_check_ts=now_ts,
                            last_login_ts=self.snapshot.last_login_ts,
                        )
                    )

            host, port = portal_host_port(config.portal_base_url)
            if not self.network_monitor.is_portal_reachable(host, port):
                self._backoff_index = 0
                return self._publish(
                    StatusSnapshot(
                        state=AgentState.IDLE,
                        detail=f"Portal {host}:{port} not reachable on current network",
                        ssid=wifi.ssid,
                        last_check_ts=now_ts,
                        last_login_ts=self.snapshot.last_login_ts,
                    )
                )

            creds = self.cred_store.load()
            if not creds:
                return self._publish(
                    StatusSnapshot(
                        state=AgentState.NO_CREDENTIALS,
                        detail="Credentials not set — open Settings to sign in",
                        ssid=wifi.ssid,
                        last_check_ts=now_ts,
                        last_login_ts=self.snapshot.last_login_ts,
                    )
                )
            username, password = creds

            if self.snapshot.state == AgentState.PAUSED_AUTH_ERROR and not force_login:
                if self._failed_creds == creds:
                    return self.snapshot
                self._failed_creds = None

            client = self.portal_client_factory(config)
            online = self.network_monitor.has_internet_access()
            keepalive_due = (now_mono - self._last_keepalive_mono) >= config.keepalive_interval_sec

            if online and not force_login:
                if keepalive_due:
                    live_ok = client.check_live(username)
                    self._last_keepalive_mono = now_mono
                    if not live_ok:
                        self.logger.info("Keep-alive returned inactive; refreshing login")
                        return self._perform_login(
                            client, username, password, wifi.ssid, now_ts, now_mono
                        )
                return self._publish(
                    StatusSnapshot(
                        state=AgentState.AUTHENTICATED,
                        detail=f"Authenticated as {username}",
                        ssid=wifi.ssid,
                        last_check_ts=now_ts,
                        last_login_ts=self.snapshot.last_login_ts or now_ts,
                    )
                )

            return self._perform_login(client, username, password, wifi.ssid, now_ts, now_mono)

    def _perform_login(
        self,
        client: SophosPortalClient,
        username: str,
        password: str,
        ssid: str | None,
        now_ts: float,
        now_mono: float,
    ) -> StatusSnapshot:
        self._publish(
            StatusSnapshot(
                state=AgentState.CHECKING,
                detail=f"Signing in as {username}...",
                ssid=ssid,
                last_check_ts=now_ts,
                last_login_ts=self.snapshot.last_login_ts,
            )
        )
        result = client.login(username, password)
        if result.outcome in (LoginOutcome.SUCCESS, LoginOutcome.ALREADY_LOGGED_IN):
            self._backoff_index = 0
            self._failed_creds = None
            self._last_keepalive_mono = now_mono
            self.logger.info(
                "Portal authentication succeeded (%s): %s",
                result.outcome.value,
                result.message,
            )
            return self._publish(
                StatusSnapshot(
                    state=AgentState.AUTHENTICATED,
                    detail=f"Authenticated as {username}",
                    ssid=ssid,
                    last_check_ts=now_ts,
                    last_login_ts=now_ts,
                )
            )

        if result.outcome == LoginOutcome.FATAL_AUTH_ERROR:
            self._backoff_index = 0
            self._failed_creds = (username, password)
            self.logger.error("Portal authentication paused due to error: %s", result.message)
            return self._publish(
                StatusSnapshot(
                    state=AgentState.PAUSED_AUTH_ERROR,
                    detail=f"Auth paused: {result.message}",
                    ssid=ssid,
                    last_check_ts=now_ts,
                    last_login_ts=self.snapshot.last_login_ts,
                )
            )

        delay = self.current_backoff_seconds()
        self._backoff_index = min(self._backoff_index + 1, len(BACKOFF_STEPS_SEC) - 1)
        self.logger.warning("Portal login failed (%s); retry in %ss", result.message, delay)
        return self._publish(
            StatusSnapshot(
                state=AgentState.BACKOFF,
                detail=f"Retrying in {delay}s ({result.message})",
                ssid=ssid,
                last_check_ts=now_ts,
                last_login_ts=self.snapshot.last_login_ts,
            )
        )

    def current_backoff_seconds(self) -> int:
        """Return the active backoff duration in seconds."""
        return BACKOFF_STEPS_SEC[self._backoff_index]

    def next_wait_seconds(self) -> float:
        """Compute wait interval before next scheduled evaluation."""
        config = self.config_store.load()
        if self.snapshot.state == AgentState.BACKOFF:
            return float(self.current_backoff_seconds())
        return float(config.check_interval_sec)

    def logout(self) -> bool:
        """Sign out of the portal if credentials exist."""
        creds = self.cred_store.load()
        if not creds:
            return False
        username, _ = creds
        config = self.config_store.load()
        client = self.portal_client_factory(config)
        ok = client.logout(username)
        self.logger.info("Manual logout for %s -> %s", username, ok)
        self._publish(
            StatusSnapshot(
                state=AgentState.IDLE,
                detail="Signed out" if ok else "Logout attempted",
                ssid=self.snapshot.ssid,
                last_check_ts=self._time(),
            )
        )
        return ok

    def run_loop(self, signal_bridge: Win32SignalBridge | None = None) -> None:
        """Continuously monitor Wi-Fi connectivity, wake events, and portal sessions."""
        self.logger.info("Background service loop started")
        while not self._stop_event.is_set():
            woke_from_sleep = self.detect_sleep_resume()
            if woke_from_sleep:
                self.logger.info("System resume from sleep detected; forcing portal check")
            self.evaluate_once(force_login=woke_from_sleep)

            wait_sec = self.next_wait_seconds()
            if signal_bridge is not None:
                # Poll _stop_event in short slices or wait on Win32 handle.
                deadline = self._mono() + wait_sec
                while not self._stop_event.is_set():
                    remaining = deadline - self._mono()
                    if remaining <= 0 or self._wake_event.is_set():
                        self._wake_event.clear()
                        break
                    if signal_bridge.wait_for_trigger(min(remaining, 2.0)):
                        self.logger.info("External trigger event received; running immediate check")
                        self._wake_event.clear()
                        break
            else:
                self._wake_event.wait(timeout=wait_sec)
                self._wake_event.clear()

        self.logger.info("Background service loop stopped")
