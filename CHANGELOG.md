# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-06

### Added
- **Windows Background Agent & System Tray (`agent/`)**:
  - Automatic login, keep-alive (`GET /live?mode=192`), and logout support for Sophos / Cyberoam HTTP client portals.
  - Encrypted credential storage via **Windows Credential Manager** (`advapi32.dll` DPAPI).
  - Built-in Windows Task Scheduler integration (`agent/autostart.py` and PowerShell helpers) for logon, Wi-Fi connect (`NetworkProfile` Event ID `10000`), and laptop wake (`Power-Troubleshooter` Event ID `1`).
  - Account lockout protection that pauses retries on invalid credentials or quota errors.
  - Standalone `WifiAutoLogin.exe` build script via PyInstaller (`scripts/build_exe.py`).
- **Chrome / Edge Manifest V3 Extension (`extension/`)**:
  - Automatic portal autofill, loop guard, and optional auto-close on captive portal pages.
  - Background `chrome.alarms` keep-alive and toolbar status badge.
  - Support for both `192.168.176.1:8090` default and custom portal URLs via `optional_host_permissions` + `scripting`.
  - Accessible light/dark popup UI with credential clearing (`Clear` button).
  - Extension ZIP packager (`scripts/package_extension.py`).
- **Documentation & CI/CD**:
  - `README.md`, `PRIVACY.md`, `CHROMEWEBSTORE.md`, `CONTRIBUTING.md`, MIT `LICENSE`, and GitHub Actions CI + Release workflows.
