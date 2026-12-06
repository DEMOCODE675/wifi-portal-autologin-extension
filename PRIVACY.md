# Privacy Policy — Wi-Fi Portal Auto-Login

Last updated: 2026-12-06

## What Data Is Stored

When you configure the extension or Windows agent, it stores only the settings you enter:
- Your captive portal URL (default: `http://192.168.176.1:8090`)
- Your Wi-Fi captive portal username and password
- Your automation preferences (auto-login, keep-alive, and auto-close tab toggles)

## How Data Is Stored

- **Chrome / Edge Extension**: Settings and credentials are stored locally on your device using `chrome.storage.local`. Nothing is synced to cloud servers or collected by the extension author.
- **Windows Agent**: Credentials are stored locally in **Windows Credential Manager**, encrypted under your Windows user account. Non-secret settings and logs stay locally under `%LOCALAPPDATA%\WifiAutoLogin`.

## How Data Is Transmitted

Your username and password are sent **only** to the local captive portal URL that you configure (such as `http://192.168.176.1:8090/login.xml`) in order to sign you into your Wi-Fi network.

## Third-Party Services & Data Sharing

- This software does **not** use analytics, telemetry, ads, or third-party tracking.
- No personal data or browsing history is collected, sold, or shared with anyone.

## Deleting Your Data

- **Extension**: Click the **Clear** button inside the extension popup, or uninstall the extension.
- **Windows Agent**: Click **Clear Saved** in Settings, or run `scripts\uninstall_windows_tasks.ps1 -ClearCredentials`.
