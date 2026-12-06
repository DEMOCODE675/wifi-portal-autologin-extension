const DEFAULT_SETTINGS = {
  portalBaseUrl: "http://192.168.176.1:8090",
  username: "",
  password: "",
  autoLoginEnabled: true,
  autoCloseTab: true,
  keepaliveEnabled: true
};

const KEEPALIVE_ALARM = "wifi-portal-keepalive";
const CUSTOM_CONTENT_SCRIPT_ID = "custom-portal-autofill";
const STATIC_PORTAL_ORIGINS = new Set([
  "http://192.168.176.1:8090",
  "https://192.168.176.1:8090"
]);

const FATAL_AUTH_PATTERNS = [
  "invalid user",
  "invalid username",
  "invalid password",
  "wrong password",
  "incorrect",
  "authentication failed",
  "login failed",
  "maximum login limit",
  "max login limit",
  "data transfer",
  "quota exceeded",
  "account expired",
  "account disabled",
  "access denied",
  "not allowed"
];

function normalizeBaseUrl(rawUrl) {
  const trimmed = (rawUrl || "").trim();
  if (!trimmed) return DEFAULT_SETTINGS.portalBaseUrl;
  try {
    const withProto = trimmed.includes("://") ? trimmed : `http://${trimmed}`;
    const parsed = new URL(withProto);
    return `${parsed.protocol}//${parsed.host}`;
  } catch {
    return DEFAULT_SETTINGS.portalBaseUrl;
  }
}

function extractXmlTag(body, tag) {
  const regex = new RegExp(
    `<${tag}>(?:\\s*<!\\[CDATA\\[([\\s\\S]*?)\\]\\]>\\s*|([^<]*))</${tag}>`,
    "i"
  );
  const match = regex.exec(body || "");
  if (!match) return "";
  return (match[1] || match[2] || "").trim();
}

function classifyPortalResponse(body) {
  const statusText = extractXmlTag(body, "status");
  const message = extractXmlTag(body, "message");
  const combined = `${statusText} ${message} ${body}`.toLowerCase();

  if (FATAL_AUTH_PATTERNS.some((pattern) => combined.includes(pattern))) {
    return {
      outcome: "fatal_auth_error",
      message: message || "Authentication rejected by captive portal.",
      statusText
    };
  }

  if (combined.includes("already logged") || combined.includes("already signed in")) {
    return {
      outcome: "already_logged_in",
      message: message || "Session is already active.",
      statusText
    };
  }

  if (
    statusText.toUpperCase() === "LIVE" ||
    combined.includes("signed in") ||
    combined.includes("logged in") ||
    combined.includes("login successful")
  ) {
    return {
      outcome: "success",
      message: message || "Signed in successfully.",
      statusText
    };
  }

  return {
    outcome: "transient_error",
    message: message || "Unexpected response from captive portal.",
    statusText
  };
}

async function getSettings() {
  const stored = await chrome.storage.local.get(Object.keys(DEFAULT_SETTINGS));
  return { ...DEFAULT_SETTINGS, ...stored };
}

async function updateStatusState(patch) {
  const current = await chrome.storage.local.get({
    status: "idle",
    statusDetail: "Idle",
    authPaused: false,
    lastUpdated: 0
  });
  const next = {
    ...current,
    ...patch,
    lastUpdated: Date.now()
  };
  await chrome.storage.local.set(next);

  const badgeMap = {
    authenticated: { text: "ON", color: "#16A34A" },
    checking: { text: "...", color: "#D97706" },
    paused_auth_error: { text: "ERR", color: "#DC2626" },
    error: { text: "!", color: "#D97706" },
    idle: { text: "", color: "#64748B" }
  };
  const badge = badgeMap[next.status] || badgeMap.idle;
  await chrome.action.setBadgeText({ text: badge.text });
  await chrome.action.setBadgeBackgroundColor({ color: badge.color });
  return next;
}

async function fetchWithTimeout(url, options = {}, timeoutMs = 4500) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function checkLiveSession(baseUrl, username) {
  const params = new URLSearchParams({
    mode: "192",
    username,
    a: String(Date.now()),
    producttype: "0"
  });
  const resp = await fetchWithTimeout(`${baseUrl}/live?${params.toString()}`, {
    method: "GET",
    cache: "no-store"
  });
  if (!resp.ok) return false;
  const text = await resp.text();
  const ack = extractXmlTag(text, "ack").toLowerCase();
  const statusText = extractXmlTag(text, "status").toUpperCase();
  return ack === "ack" || statusText === "LIVE";
}

async function performLogin({ force = false } = {}) {
  const settings = await getSettings();
  const state = await chrome.storage.local.get({ authPaused: false });

  if (!settings.username || !settings.password) {
    return await updateStatusState({
      status: "idle",
      statusDetail: "Enter credentials in extension popup."
    });
  }

  if (state.authPaused && !force) {
    return await chrome.storage.local.get(["status", "statusDetail", "authPaused", "lastUpdated"]);
  }

  const baseUrl = normalizeBaseUrl(settings.portalBaseUrl);
  await updateStatusState({
    status: "checking",
    statusDetail: `Signing in as ${settings.username}...`
  });

  const body = new URLSearchParams({
    mode: "191",
    username: settings.username,
    password: settings.password,
    a: String(Date.now()),
    producttype: "0"
  });

  try {
    const resp = await fetchWithTimeout(`${baseUrl}/login.xml`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: body.toString(),
      cache: "no-store"
    });
    const text = await resp.text();
    const classified = classifyPortalResponse(text);

    if (classified.outcome === "success" || classified.outcome === "already_logged_in") {
      return await updateStatusState({
        status: "authenticated",
        statusDetail: `Signed in as ${settings.username}`,
        authPaused: false
      });
    }

    if (classified.outcome === "fatal_auth_error") {
      await chrome.notifications.create("wifi-auth-error", {
        type: "basic",
        iconUrl: chrome.runtime.getURL("icons/icon-128.png"),
        title: "Wi-Fi Login Paused",
        message: classified.message
      });
      return await updateStatusState({
        status: "paused_auth_error",
        statusDetail: classified.message,
        authPaused: true
      });
    }

    return await updateStatusState({
      status: "error",
      statusDetail: classified.message
    });
  } catch (err) {
    const msg = err && err.name === "AbortError" ? "Portal timed out (not on Wi-Fi?)" : "Portal unreachable";
    return await updateStatusState({
      status: "idle",
      statusDetail: msg
    });
  }
}

async function performLogout() {
  const settings = await getSettings();
  if (!settings.username) {
    return await updateStatusState({ status: "idle", statusDetail: "No username configured." });
  }
  const baseUrl = normalizeBaseUrl(settings.portalBaseUrl);
  const body = new URLSearchParams({
    mode: "193",
    username: settings.username,
    a: String(Date.now()),
    producttype: "0"
  });
  try {
    await fetchWithTimeout(`${baseUrl}/logout.xml`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: body.toString(),
      cache: "no-store"
    });
  } catch {
    // Best-effort sign-out
  }
  return await updateStatusState({
    status: "idle",
    statusDetail: "Signed out"
  });
}

async function syncCustomContentScript(portalBaseUrl) {
  const baseUrl = normalizeBaseUrl(portalBaseUrl);
  try {
    await chrome.scripting.unregisterContentScripts({ ids: [CUSTOM_CONTENT_SCRIPT_ID] });
  } catch {
    // Script was not registered yet
  }
  if (STATIC_PORTAL_ORIGINS.has(baseUrl)) {
    return;
  }
  const originPattern = `${baseUrl}/*`;
  const hasPermission = await chrome.permissions.contains({ origins: [originPattern] });
  if (!hasPermission) {
    return;
  }
  await chrome.scripting.registerContentScripts([
    {
      id: CUSTOM_CONTENT_SCRIPT_ID,
      matches: [originPattern],
      js: ["content/portal-autofill.js"],
      runAt: "document_idle",
      persistAcrossSessions: true
    }
  ]);
}

async function ensureKeepaliveAlarm() {
  const existing = await chrome.alarms.get(KEEPALIVE_ALARM);
  if (!existing) {
    await chrome.alarms.create(KEEPALIVE_ALARM, { periodInMinutes: 1 });
  }
}

async function handleKeepaliveTick() {
  const settings = await getSettings();
  if (!settings.autoLoginEnabled || !settings.keepaliveEnabled) return;
  if (!settings.username || !settings.password) return;

  const { authPaused = false } = await chrome.storage.local.get("authPaused");
  if (authPaused) return;

  const baseUrl = normalizeBaseUrl(settings.portalBaseUrl);
  try {
    const isLive = await checkLiveSession(baseUrl, settings.username);
    if (isLive) {
      await updateStatusState({
        status: "authenticated",
        statusDetail: `Session active (${settings.username})`,
        authPaused: false
      });
      return;
    }
    await performLogin({ force: false });
  } catch {
    await updateStatusState({
      status: "idle",
      statusDetail: "Portal not reachable on current network"
    });
  }
}

chrome.runtime.onInstalled.addListener(async (details) => {
  if (details.reason === "install") {
    const existing = await chrome.storage.local.get(Object.keys(DEFAULT_SETTINGS));
    await chrome.storage.local.set({ ...DEFAULT_SETTINGS, ...existing });
  }
  await ensureKeepaliveAlarm();
});

chrome.runtime.onStartup.addListener(async () => {
  await ensureKeepaliveAlarm();
  const settings = await getSettings();
  if (settings.autoLoginEnabled && settings.username && settings.password) {
    await performLogin({ force: false });
  }
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === KEEPALIVE_ALARM) {
    await handleKeepaliveTick();
  }
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  (async () => {
    try {
      switch (message?.type) {
        case "GET_STATE": {
          const settings = await getSettings();
          const state = await chrome.storage.local.get({
            status: "idle",
            statusDetail: "Idle",
            authPaused: false,
            lastUpdated: 0
          });
          sendResponse({ ok: true, settings, state });
          break;
        }
        case "SAVE_SETTINGS": {
          const payload = message.payload || {};
          const next = {
            portalBaseUrl: normalizeBaseUrl(payload.portalBaseUrl),
            username: String(payload.username || "").trim(),
            password: String(payload.password || ""),
            autoLoginEnabled: Boolean(payload.autoLoginEnabled),
            autoCloseTab: Boolean(payload.autoCloseTab),
            keepaliveEnabled: Boolean(payload.keepaliveEnabled),
            authPaused: false
          };
          await chrome.storage.local.set(next);
          await syncCustomContentScript(next.portalBaseUrl);
          await ensureKeepaliveAlarm();
          const resultState = next.autoLoginEnabled && next.username && next.password
            ? await performLogin({ force: true })
            : await updateStatusState({ status: "idle", statusDetail: "Settings saved" });
          sendResponse({ ok: true, state: resultState });
          break;
        }
        case "CLEAR_DATA": {
          await chrome.storage.local.set({
            ...DEFAULT_SETTINGS,
            status: "idle",
            statusDetail: "Saved credentials cleared",
            authPaused: false
          });
          await syncCustomContentScript(DEFAULT_SETTINGS.portalBaseUrl);
          const resultState = await updateStatusState({
            status: "idle",
            statusDetail: "Saved credentials cleared",
            authPaused: false
          });
          sendResponse({ ok: true, state: resultState });
          break;
        }
        case "LOGIN_NOW": {
          const resultState = await performLogin({ force: true });
          sendResponse({ ok: true, state: resultState });
          break;
        }
        case "LOGOUT_NOW": {
          const resultState = await performLogout();
          sendResponse({ ok: true, state: resultState });
          break;
        }
        case "PORTAL_PAGE_STATUS": {
          const settings = await getSettings();
          if (message.alreadySignedIn) {
            await updateStatusState({
              status: "authenticated",
              statusDetail: `Signed in${settings.username ? ` as ${settings.username}` : ""}`,
              authPaused: false
            });
            if (settings.autoCloseTab && sender?.tab?.id) {
              const tabId = sender.tab.id;
              setTimeout(async () => {
                try {
                  await chrome.tabs.remove(tabId);
                } catch {
                  // Tab was already closed by user
                }
              }, 1200);
            }
          } else if (message.fatalError) {
            await updateStatusState({
              status: "paused_auth_error",
              statusDetail: String(message.fatalError),
              authPaused: true
            });
          }
          sendResponse({ ok: true });
          break;
        }
        case "CONTENT_REQUEST_LOGIN": {
          const settings = await getSettings();
          const { authPaused = false } = await chrome.storage.local.get("authPaused");
          if (!settings.autoLoginEnabled) {
            sendResponse({ ok: false, reason: "disabled" });
            break;
          }
          if (authPaused) {
            sendResponse({ ok: false, reason: "auth_paused" });
            break;
          }
          if (!settings.username || !settings.password) {
            sendResponse({ ok: false, reason: "missing_credentials" });
            break;
          }
          const resultState = await performLogin({ force: false });
          if (resultState.status === "authenticated" && settings.autoCloseTab && sender?.tab?.id) {
            const tabId = sender.tab.id;
            setTimeout(async () => {
              try {
                await chrome.tabs.remove(tabId);
              } catch {
                // Tab was already closed by user
              }
            }, 1200);
          }
          sendResponse({ ok: true, state: resultState, username: settings.username, password: settings.password });
          break;
        }
        default:
          sendResponse({ ok: false, error: "Unknown message type" });
      }
    } catch (err) {
      sendResponse({ ok: false, error: String(err) });
    }
  })();
  return true;
});
