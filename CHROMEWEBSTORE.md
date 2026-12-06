# Chrome Web Store Listing — Wi-Fi Portal Auto-Login

> Last Updated: 2026-12-06

## Store Listing

**Extension Name**
Wi-Fi Portal Auto-Login

**Short Description**
Automatically signs into Sophos and Cyberoam captive Wi-Fi portals and keeps your connection active after sleep or disconnects.

**Detailed Description**
Wi-Fi Portal Auto-Login eliminates repetitive manual sign-ins on Sophos and Cyberoam Wi-Fi login pages.

Key Features:
Automatically fills and submits your captive portal login page when Wi-Fi connects or wakes from sleep.
Keeps your Wi-Fi session active so you are not disconnected while idle.
Supports custom captive portal addresses so it works across different campus, hostel, or office networks.
Automatically pauses retries if your login is rejected to protect your account from lockouts.
Optionally closes the captive portal tab after signing in.

How to Use:
1. Click the extension icon in the toolbar.
2. Enter your captive portal address, username, and password, then click Save & Login.
3. Whenever you reconnect to Wi-Fi or wake your laptop, the extension handles sign-in automatically.

Privacy:
Your credentials stay strictly on your device and are only sent to the captive portal URL you configure.

**Category**
Productivity

**Single Purpose**
Automatically authenticates and maintains sessions on Sophos/Cyberoam Wi-Fi captive portals.

**Primary Language**
English

---

## Graphics & Assets

| Asset | Dimensions | Status | Filename |
| :--- | :--- | :--- | :--- |
| Store Icon [REQUIRED] | 128×128 PNG | ✅ Ready | `extension/icons/icon-128.png` |
| Screenshot 1 [REQUIRED] | 1280×800 or 640×400 | ⬜ Capture before publishing | — |

---

## Permissions Justification

| Permission | Type | Justification |
| :--- | :--- | :--- |
| `storage` | permissions | Saves the user's portal URL, login credentials, and auto-login preferences locally on their device. |
| `alarms` | permissions | Schedules periodic session keep-alive checks so the user's Wi-Fi connection stays signed in. |
| `tabs` | permissions | Allows the optional auto-close feature to close the captive portal tab after sign-in completes. |
| `notifications` | permissions | Alerts the user when login is paused due to invalid credentials or account limits. |
| `scripting` | permissions | Enables autofill on a custom captive portal URL only after the user grants permission for that portal address. |
| `http://192.168.176.1:8090/*`, `https://192.168.176.1:8090/*` | host_permissions | Connects to the default Sophos/Cyberoam captive portal gateway to submit sign-in and keep-alive requests. |
| `http://*/*`, `https://*/*` | optional_host_permissions | Allows users on other networks to grant access solely to their specific custom captive portal URL at runtime. |

---

## Privacy & Data Use

**Does the extension collect user data?** No — all credentials and settings stay locally on the user's device and are transmitted only directly to the user's configured captive portal gateway.

- [x] Data is NOT sold to third parties
- [x] Data is NOT used for purposes unrelated to the extension's core functionality
- [x] Data is NOT used for creditworthiness or lending purposes

**Privacy Policy**: See `PRIVACY.md` (host on GitHub / GitHub Pages when submitting to the store).

## Version History

- **1.0.0** (2026-12-06): Initial release supporting `192.168.176.1:8090` default portal, custom portal origin permissions, keep-alive checks, and lockout protection.
