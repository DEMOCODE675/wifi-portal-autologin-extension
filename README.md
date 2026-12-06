# wifi-portal-autologin-extension

[![CI](https://github.com/DEMOCODE675/wifi-portal-autologin-extension/actions/workflows/ci.yml/badge.svg)](https://github.com/DEMOCODE675/wifi-portal-autologin-extension/actions/workflows/ci.yml)
[![Release Packages](https://github.com/DEMOCODE675/wifi-portal-autologin-extension/actions/workflows/release.yml/badge.svg)](https://github.com/DEMOCODE675/wifi-portal-autologin-extension/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Chrome%20%7C%20Edge-0f766e.svg)](#quick-start-no-coding-required)

Automatic captive portal sign-in and session keep-alive for **Sophos / Cyberoam HTTP client portals** (default: `http://192.168.176.1:8090/httpclient.html`, configurable for any portal URL) whenever your laptop boots, wakes from sleep, or reconnects to Wi-Fi.

---

## Screenshots

| Light Mode | Dark Mode |
| :---: | :---: |
| ![Extension Popup Light](docs/screenshots/extension-popup-light.png) | ![Extension Popup Dark](docs/screenshots/extension-popup-dark.png) |

---

## Features

- **Two complementary ways to stay signed in**:
  1. **Standalone Windows Tray App (`WifiAutoLogin.exe`)**: Authenticates at the OS level on Windows logon, Wi-Fi connect, and laptop wake before you even open a browser.
  2. **Chrome / Edge Manifest V3 Extension (`wifi-portal-autologin-extension.zip`)**: Auto-fills/submits portal tabs, runs background keep-alive via `chrome.alarms`, and optionally closes the captive portal tab once online.
- **Works on any Sophos/Cyberoam portal URL**: Pre-configured for `192.168.176.1:8090`, with runtime origin permission support in the extension and configurable URL + SSID allowlist in the Windows app.
- **Account lockout protection**: Immediately pauses automatic retries if the portal rejects credentials (`Invalid user name/Password`, `Maximum Login Limit`, `Data transfer exceeded`) until credentials are updated or retried manually.
- **Privacy first**: Zero hardcoded secrets, zero telemetry. Credentials stay strictly on your device (Windows Credential Manager for the `.exe`/agent; `chrome.storage.local` for the extension). See [PRIVACY.md](PRIVACY.md).

---

## Quick Start (No Coding Required)

Download the pre-built release files from [**Releases**](https://github.com/DEMOCODE675/wifi-portal-autologin-extension/releases/latest):

### Option 1 — Standalone Windows App (`WifiAutoLogin.exe`)

1. Download **`WifiAutoLogin.exe`** from the latest Release.
2. Double-click `WifiAutoLogin.exe` (opens Settings on first launch).
3. Enter your **Username**, **Password**, and **Portal URL** (default `http://192.168.176.1:8090`).
4. Check **"Start automatically on Windows boot, Wi-Fi connect & wake"** and click **Save & Login Now**.
5. Right-click the system tray icon anytime for **Login Now**, **Logout**, **Pause**, **Auto-Start**, or **Settings**.

### Option 2 — Chrome / Edge Extension (`wifi-portal-autologin-extension.zip`)

1. Download and extract **`wifi-portal-autologin-extension.zip`** from the latest Release.
2. Open `chrome://extensions` (or `edge://extensions`) and enable **Developer mode**.
3. Click **Load unpacked** and select the extracted folder.
4. Click the extension toolbar icon, enter your credentials (and custom portal URL if different from `192.168.176.1:8090`), and click **Save & Login**.

---

## Architecture

```mermaid
flowchart TD
    Trigger["Windows Logon / Wi-Fi Connect / Wake / Keep-Alive"] --> Net["Check SSID Allowlist & Portal Reachability"]
    Net -->|Portal Unreachable| Idle["Idle (Credentials Never Sent)"]
    Net -->|Portal Reachable| Online{"Internet / live?mode=192"}
    Online -->|Active| Ready["Authenticated (Green Tray)"]
    Online -->|Captive Portal Blocking| Auth["POST /login.xml (mode=191)"]
    Auth -->|LIVE| Ready
    Auth -->|Invalid Creds / Quota| Lock["Pause Retries (Prevent Lockout)"]
    Browser["Chrome / Edge Opens Portal URL"] --> Ext["MV3 Content Script + Service Worker"]
    Ext -->|Authenticated| Close["Toast + Optional Auto-Close Tab"]
```

---

## Developer Setup (Run & Build From Source)

```powershell
# 1. Create virtual environment and install runtime + dev/build tools
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"

# 2. Verify live portal endpoints while connected to your target Wi-Fi
.\.venv\Scripts\python scripts\probe_portal.py

# 3. Run automated tests and linters
.\.venv\Scripts\python -m pytest -v
.\.venv\Scripts\python -m ruff check agent tests scripts
node --check extension/background/service-worker.js
node --check extension/content/portal-autofill.js
node --check extension/popup/popup.js

# 4. Build distributable artifacts in dist/
.\.venv\Scripts\python scripts\package_extension.py
.\.venv\Scripts\python scripts\build_exe.py
```

### CLI Flags (`WifiAutoLogin.exe` or `python -m agent.main`)

```powershell
--tray               # Start system tray agent (default)
--setup              # Open Settings & Credentials window
--once               # Run a single check/login or wake running tray
--status             # Print current Wi-Fi, portal reachability, and auto-start status
--logout             # Sign out of the captive portal
--install-startup    # Register Windows logon, Wi-Fi connect, and wake tasks
--uninstall-startup  # Remove Windows scheduled tasks
```

---

## Documentation

- [PRIVACY.md](PRIVACY.md) — Local-only credential & data policy
- [CHROMEWEBSTORE.md](CHROMEWEBSTORE.md) — Chrome Web Store listing copy & permission justifications
- [CHANGELOG.md](CHANGELOG.md) — Version history
- [CONTRIBUTING.md](CONTRIBUTING.md) — Contributor & testing workflow
- [LICENSE](LICENSE) — MIT License
