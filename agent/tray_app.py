"""System tray UI and tkinter Settings/Credentials dialog for Windows."""

from __future__ import annotations

import os
import subprocess
import threading
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox, ttk

import pystray
from PIL import Image, ImageDraw

from agent import APP_NAME
from agent.autostart import install_autostart, is_autostart_enabled, uninstall_autostart
from agent.config import AppConfig, ConfigStore
from agent.credentials import CredentialStore
from agent.service import AgentState, StatusSnapshot, WifiAutoLoginService, Win32SignalBridge

_STATE_COLORS = {
    AgentState.AUTHENTICATED: "#16A34A",
    AgentState.CHECKING: "#D97706",
    AgentState.BACKOFF: "#D97706",
    AgentState.PAUSED_AUTH_ERROR: "#DC2626",
    AgentState.NO_CREDENTIALS: "#DC2626",
    AgentState.IDLE: "#64748B",
}


def build_status_icon(state: AgentState, size: int = 64) -> Image.Image:
    """Create a color-coded Wi-Fi status icon for the Windows notification area."""
    bg = _STATE_COLORS.get(state, "#64748B")
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    margin = 4
    draw.rounded_rectangle([margin, margin, size - margin, size - margin], radius=14, fill=bg)
    cx = size // 2
    cy = int(size * 0.72)
    for radius_ratio in (0.46, 0.30):
        r = int(size * radius_ratio)
        draw.arc([cx - r, cy - r, cx + r, cy + r], start=225, end=315, fill="#FFFFFF", width=5)
    dot_r = 4
    draw.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill="#FFFFFF")
    return img


def open_settings_dialog(
    config_store: ConfigStore,
    cred_store: CredentialStore,
    on_saved: Callable[[], None] | None = None,
) -> None:
    """Display a modal tkinter dialog for configuring Wi-Fi credentials and portal settings."""
    cfg = config_store.load()
    creds = cred_store.load()
    existing_user, existing_pass = creds if creds else ("", "")

    root = tk.Tk()
    root.title(f"{APP_NAME} — Settings & Credentials")
    root.resizable(False, False)
    root.attributes("-topmost", True)

    frame = ttk.Frame(root, padding=16)
    frame.grid(row=0, column=0, sticky="nsew")

    ttk.Label(frame, text="Portal Base URL:").grid(row=0, column=0, sticky="w", pady=4)
    url_var = tk.StringVar(value=cfg.portal_base_url)
    ttk.Entry(frame, textvariable=url_var, width=36).grid(row=0, column=1, pady=4, padx=(8, 0))

    ttk.Label(frame, text="Username:").grid(row=1, column=0, sticky="w", pady=4)
    user_var = tk.StringVar(value=existing_user)
    ttk.Entry(frame, textvariable=user_var, width=36).grid(row=1, column=1, pady=4, padx=(8, 0))

    ttk.Label(frame, text="Password:").grid(row=2, column=0, sticky="w", pady=4)
    pass_var = tk.StringVar(value=existing_pass)
    ttk.Entry(frame, textvariable=pass_var, show="*", width=36).grid(
        row=2, column=1, pady=4, padx=(8, 0)
    )

    ttk.Label(frame, text="Target Wi-Fi SSIDs (optional):").grid(
        row=3, column=0, sticky="w", pady=4
    )
    ssids_var = tk.StringVar(value=", ".join(cfg.target_ssids))
    ttk.Entry(frame, textvariable=ssids_var, width=36).grid(row=3, column=1, pady=4, padx=(8, 0))

    ttk.Label(frame, text="Check / Keep-Alive (sec):").grid(row=4, column=0, sticky="w", pady=4)
    intervals_frame = ttk.Frame(frame)
    intervals_frame.grid(row=4, column=1, sticky="w", padx=(8, 0), pady=4)
    check_var = tk.StringVar(value=str(cfg.check_interval_sec))
    keepalive_var = tk.StringVar(value=str(cfg.keepalive_interval_sec))
    ttk.Entry(intervals_frame, textvariable=check_var, width=8).pack(side="left")
    ttk.Label(intervals_frame, text=" / ").pack(side="left")
    ttk.Entry(intervals_frame, textvariable=keepalive_var, width=8).pack(side="left")

    auto_var = tk.BooleanVar(value=cfg.auto_login_enabled)
    ttk.Checkbutton(frame, text="Enable background auto-login", variable=auto_var).grid(
        row=5, column=0, columnspan=2, sticky="w", pady=(6, 2)
    )

    verify_tls_var = tk.BooleanVar(value=cfg.verify_tls)
    ttk.Checkbutton(
        frame,
        text="Verify TLS certificates (uncheck only for self-signed HTTPS portals)",
        variable=verify_tls_var,
    ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(0, 2))

    initial_autostart = is_autostart_enabled()
    autostart_var = tk.BooleanVar(value=initial_autostart)
    ttk.Checkbutton(
        frame,
        text="Start automatically on Windows boot, Wi-Fi connect & wake",
        variable=autostart_var,
    ).grid(row=7, column=0, columnspan=2, sticky="w", pady=(0, 8))

    note = ttk.Label(
        frame,
        text="Credentials are stored encrypted in Windows Credential Manager.",
        foreground="#475569",
    )
    note.grid(row=8, column=0, columnspan=2, sticky="w", pady=(0, 10))

    btn_frame = ttk.Frame(frame)
    btn_frame.grid(row=9, column=0, columnspan=2, sticky="e")

    def _save_and_close() -> None:
        username = user_var.get().strip()
        password = pass_var.get()
        if not username or not password:
            messagebox.showerror("Missing Credentials", "Please enter both username and password.")
            return
        try:
            check_sec = int(check_var.get())
            keep_sec = int(keepalive_var.get())
        except ValueError:
            messagebox.showerror(
                "Invalid Interval",
                "Check and keep-alive intervals must be integers.",
            )
            return

        ssids = [item.strip() for item in ssids_var.get().split(",") if item.strip()]
        new_cfg = AppConfig(
            portal_base_url=url_var.get(),
            target_ssids=ssids,
            check_interval_sec=check_sec,
            keepalive_interval_sec=keep_sec,
            verify_tls=verify_tls_var.get(),
            auto_login_enabled=auto_var.get(),
            product_type=cfg.product_type,
        )
        config_store.save(new_cfg)
        cred_store.save(username, password)
        if autostart_var.get() != initial_autostart:
            try:
                if autostart_var.get():
                    install_autostart()
                else:
                    uninstall_autostart()
            except Exception as exc:
                messagebox.showwarning(
                    "Auto-Start Warning",
                    f"Credentials saved, but auto-start setup failed: {exc}",
                )
        root.destroy()
        if on_saved:
            on_saved()

    def _clear_creds() -> None:
        confirmed = messagebox.askyesno(
            "Clear Credentials",
            "Remove saved password from Credential Manager?",
        )
        if confirmed:
            cred_store.delete()
            user_var.set("")
            pass_var.set("")

    ttk.Button(btn_frame, text="Clear Saved", command=_clear_creds).pack(side="left", padx=(0, 8))
    ttk.Button(btn_frame, text="Cancel", command=root.destroy).pack(side="left", padx=(0, 8))
    ttk.Button(btn_frame, text="Save & Login Now", command=_save_and_close).pack(side="left")

    root.mainloop()


class TrayController:
    """Manages the Windows system tray icon and coordinates background service events."""

    def __init__(
        self,
        service: WifiAutoLoginService,
        config_store: ConfigStore,
        cred_store: CredentialStore,
        signal_bridge: Win32SignalBridge,
    ) -> None:
        self.service = service
        self.config_store = config_store
        self.cred_store = cred_store
        self.signal_bridge = signal_bridge
        self._settings_lock = threading.Lock()
        self._settings_open = False
        self._autostart_cached = is_autostart_enabled()

        self.icon = pystray.Icon(
            APP_NAME,
            build_status_icon(AgentState.IDLE),
            f"{APP_NAME}: Starting...",
            menu=self._build_menu(),
        )
        self.service.on_status_change = self._on_status_change

    def _build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(lambda _item: self._status_label(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Login Now", self._on_login_now),
            pystray.MenuItem("Logout", self._on_logout),
            pystray.MenuItem(
                lambda _item: (
                    "Resume Auto-Login"
                    if self.service.snapshot.paused_manually
                    else "Pause Auto-Login"
                ),
                self._on_toggle_pause,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _item: (
                    "Disable Auto-Start on Boot/Wake"
                    if self._autostart_cached
                    else "Enable Auto-Start on Boot/Wake"
                ),
                self._on_toggle_autostart,
            ),
            pystray.MenuItem("Settings & Credentials...", self._on_open_settings),
            pystray.MenuItem("Open Log Folder", self._on_open_logs),
            pystray.MenuItem("Exit", self._on_exit),
        )

    def _status_label(self) -> str:
        snap = self.service.snapshot
        ssid_part = f" [{snap.ssid}]" if snap.ssid else ""
        return f"Status: {snap.detail}{ssid_part}"

    def _on_status_change(self, snapshot: StatusSnapshot) -> None:
        self.icon.icon = build_status_icon(snapshot.state)
        self.icon.title = f"{APP_NAME} — {snapshot.detail}"[:127]
        self.icon.update_menu()

    def _on_login_now(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        threading.Thread(target=self.service.clear_auth_error_and_retry, daemon=True).start()

    def _on_logout(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        threading.Thread(target=self.service.logout, daemon=True).start()

    def _on_toggle_pause(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        currently_paused = self.service.snapshot.paused_manually
        self.service.set_paused(not currently_paused)
        self.signal_bridge.signal_local()

    def _on_toggle_autostart(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        def _worker() -> None:
            if self._autostart_cached:
                uninstall_autostart()
            else:
                install_autostart()
            self._autostart_cached = is_autostart_enabled()
            self.icon.update_menu()

        threading.Thread(target=_worker, daemon=True).start()

    def _on_open_settings(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        with self._settings_lock:
            if self._settings_open:
                return
            self._settings_open = True

        def _launch() -> None:
            try:
                open_settings_dialog(
                    self.config_store,
                    self.cred_store,
                    on_saved=self._after_settings_saved,
                )
            finally:
                with self._settings_lock:
                    self._settings_open = False

        threading.Thread(target=_launch, daemon=True).start()

    def _after_settings_saved(self) -> None:
        self._autostart_cached = is_autostart_enabled()
        self.icon.update_menu()
        self.service.clear_auth_error_and_retry()
        self.signal_bridge.signal_local()

    def _on_open_logs(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self.config_store.log_dir.mkdir(parents=True, exist_ok=True)
        if hasattr(os, "startfile"):
            os.startfile(str(self.config_store.log_dir))
        else:
            subprocess.Popen(["explorer", str(self.config_store.log_dir)])

    def _on_exit(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self.service.stop()
        self.signal_bridge.signal_local()
        self.icon.stop()

    def run(self) -> None:
        """Start the background service thread and run the tray UI loop."""
        worker = threading.Thread(
            target=self.service.run_loop,
            args=(self.signal_bridge,),
            daemon=True,
        )
        worker.start()
        try:
            self.icon.run()
        finally:
            self.service.stop()
            self.signal_bridge.signal_local()
            worker.join(timeout=3.0)
