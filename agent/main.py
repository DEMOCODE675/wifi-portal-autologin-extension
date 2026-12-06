"""CLI and launcher entry point for the Wi-Fi captive portal auto-login agent."""

from __future__ import annotations

import argparse
import ctypes
import sys

from agent.autostart import install_autostart, is_autostart_enabled, uninstall_autostart
from agent.config import ConfigStore, configure_logging, portal_host_port
from agent.credentials import CredentialStore
from agent.network_monitor import NetworkMonitor
from agent.service import AgentState, WifiAutoLoginService, Win32SignalBridge


def _attach_console_if_detached() -> None:
    """Attach to parent console when a --noconsole EXE is invoked from a terminal."""
    if sys.stdout is not None or sys.platform != "win32":
        return
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        if kernel32.AttachConsole(-1):
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
    except OSError:
        pass


def build_service(
    config_store: ConfigStore,
    cred_store: CredentialStore,
) -> WifiAutoLoginService:
    """Create a configured WifiAutoLoginService instance."""
    logger = configure_logging(config_store.log_dir)
    return WifiAutoLoginService(
        config_store=config_store,
        cred_store=cred_store,
        network_monitor=NetworkMonitor(),
        logger=logger,
    )


def print_status(config_store: ConfigStore, cred_store: CredentialStore) -> int:
    """Print diagnostic status for current Wi-Fi, portal reachability, and internet."""
    cfg = config_store.load()
    net = NetworkMonitor()
    wifi = net.get_wifi_status()
    host, port = portal_host_port(cfg.portal_base_url)
    reachable = net.is_portal_reachable(host, port)
    online = net.has_internet_access()
    creds = cred_store.load()

    ssids_text = ", ".join(cfg.target_ssids) or "(any Wi-Fi where portal is reachable)"
    print(f"Portal URL       : {cfg.portal_base_url}")
    print(f"Target SSIDs     : {ssids_text}")
    print(f"Wi-Fi Connected  : {wifi.connected} (SSID: {wifi.ssid or 'N/A'})")
    print(f"Portal Reachable : {reachable} ({host}:{port})")
    print(f"Internet Access  : {online}")
    print(f"Saved User       : {creds[0] if creds else '(not configured)'}")
    print(f"Auto-Start Tasks : {'Enabled' if is_autostart_enabled() else 'Disabled'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the selected agent mode."""
    effective_argv = sys.argv[1:] if argv is None else argv
    if any(
        flag in effective_argv
        for flag in (
            "-h",
            "--help",
            "--status",
            "--once",
            "--logout",
            "--install-startup",
            "--uninstall-startup",
        )
    ):
        _attach_console_if_detached()

    parser = argparse.ArgumentParser(description="Wi-Fi Captive Portal Auto-Login Agent")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--tray",
        action="store_true",
        help="Start system tray background agent (default)",
    )
    group.add_argument(
        "--once",
        action="store_true",
        help="Run a single check/login or wake running tray",
    )
    group.add_argument("--setup", action="store_true", help="Open Settings & Credentials window")
    group.add_argument("--logout", action="store_true", help="Sign out of the captive portal")
    group.add_argument(
        "--status",
        action="store_true",
        help="Print current network and credential status",
    )
    group.add_argument(
        "--install-startup",
        action="store_true",
        help="Register Windows logon, Wi-Fi connect, and wake tasks",
    )
    group.add_argument(
        "--uninstall-startup",
        action="store_true",
        help="Remove Windows logon, Wi-Fi connect, and wake tasks",
    )
    args = parser.parse_args(effective_argv)

    config_store = ConfigStore()
    cred_store = CredentialStore()

    if args.status:
        return print_status(config_store, cred_store)

    if args.install_startup:
        install_autostart()
        print("Registered Windows auto-start and wake tasks.")
        return 0

    if args.uninstall_startup:
        uninstall_autostart()
        print("Removed Windows auto-start tasks.")
        return 0

    if args.setup:
        from agent.tray_app import open_settings_dialog

        bridge = Win32SignalBridge()
        open_settings_dialog(
            config_store,
            cred_store,
            on_saved=lambda: bridge.trigger_existing_instance(),
        )
        return 0

    if args.logout:
        service = build_service(config_store, cred_store)
        ok = service.logout()
        print("Signed out." if ok else "Logout failed or no credentials saved.")
        return 0 if ok else 1

    bridge = Win32SignalBridge()
    if args.once:
        if bridge.trigger_existing_instance():
            return 0
        service = build_service(config_store, cred_store)
        snapshot = service.evaluate_once(force_login=True)
        print(f"{snapshot.state.value}: {snapshot.detail}")
        return 0 if snapshot.state in (AgentState.AUTHENTICATED, AgentState.IDLE) else 1

    # Default: --tray
    if not bridge.acquire_primary_instance():
        bridge.trigger_existing_instance()
        return 0

    try:
        from agent.tray_app import TrayController

        service = build_service(config_store, cred_store)
        if not cred_store.load():
            from agent.tray_app import open_settings_dialog

            open_settings_dialog(config_store, cred_store)
        controller = TrayController(service, config_store, cred_store, bridge)
        controller.run()
    finally:
        bridge.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
