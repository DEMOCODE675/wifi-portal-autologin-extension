const form = document.getElementById("settings-form");
const portalUrlInput = document.getElementById("portal-url");
const usernameInput = document.getElementById("username");
const passwordInput = document.getElementById("password");
const autoLoginCheckbox = document.getElementById("auto-login");
const keepaliveCheckbox = document.getElementById("keepalive");
const autoCloseCheckbox = document.getElementById("auto-close");

const togglePasswordBtn = document.getElementById("toggle-password");
const saveBtn = document.getElementById("save-btn");
const loginNowBtn = document.getElementById("login-now-btn");
const logoutBtn = document.getElementById("logout-btn");
const clearBtn = document.getElementById("clear-btn");
const statusBadge = document.getElementById("status-badge");
const statusDetail = document.getElementById("status-detail");

const STATIC_PORTAL_ORIGINS = new Set([
  "http://192.168.176.1:8090/*",
  "https://192.168.176.1:8090/*"
]);

function getOriginPattern(rawUrl) {
  const parsed = new URL(rawUrl.includes("://") ? rawUrl.trim() : `http://${rawUrl.trim()}`);
  return `${parsed.protocol}//${parsed.host}/*`;
}

const BADGE_CONFIG = {
  authenticated: { label: "Online", className: "badge badge-ok" },
  checking: { label: "Signing in", className: "badge badge-warn" },
  paused_auth_error: { label: "Paused", className: "badge badge-err" },
  error: { label: "Retry", className: "badge badge-warn" },
  idle: { label: "Idle", className: "badge badge-idle" }
};

function renderStatus(state) {
  const info = BADGE_CONFIG[state?.status] || BADGE_CONFIG.idle;
  statusBadge.textContent = info.label;
  statusBadge.className = info.className;
  statusDetail.textContent = state?.statusDetail || "Idle";
}

function syncFieldAria(el) {
  const errorId = el.dataset.error;
  const isInvalid = el.matches(":user-invalid") || el.classList.contains("user-invalid-fallback");
  el.setAttribute("aria-invalid", isInvalid ? "true" : "false");
  if (!errorId) return;
  const ids = (el.getAttribute("aria-describedby") || "")
    .split(/\s+/)
    .filter((id) => id && id !== errorId);
  if (isInvalid) ids.push(errorId);
  if (ids.length) {
    el.setAttribute("aria-describedby", ids.join(" "));
  } else {
    el.removeAttribute("aria-describedby");
  }
}

function setBusy(busy) {
  saveBtn.disabled = busy;
  loginNowBtn.disabled = busy;
  logoutBtn.disabled = busy;
  clearBtn.disabled = busy;
}

async function loadState() {
  const resp = await chrome.runtime.sendMessage({ type: "GET_STATE" });
  if (!resp?.ok) {
    renderStatus({ status: "error", statusDetail: resp?.error || "Could not load settings." });
    return;
  }
  const { settings, state } = resp;
  portalUrlInput.value = settings.portalBaseUrl || "http://192.168.176.1:8090";
  usernameInput.value = settings.username || "";
  passwordInput.value = settings.password || "";
  autoLoginCheckbox.checked = Boolean(settings.autoLoginEnabled);
  keepaliveCheckbox.checked = Boolean(settings.keepaliveEnabled);
  autoCloseCheckbox.checked = Boolean(settings.autoCloseTab);
  renderStatus(state);
}

togglePasswordBtn.addEventListener("click", () => {
  const reveal = passwordInput.type === "password";
  passwordInput.type = reveal ? "text" : "password";
  togglePasswordBtn.setAttribute("aria-pressed", String(reveal));
  togglePasswordBtn.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
  togglePasswordBtn.textContent = reveal ? "Hide" : "Show";
});

for (const input of [portalUrlInput, usernameInput, passwordInput]) {
  input.setAttribute("aria-invalid", "false");
  input.addEventListener("blur", () => {
    if (!input.validity.valid) {
      input.classList.add("user-invalid-fallback");
    } else {
      input.classList.remove("user-invalid-fallback");
    }
    syncFieldAria(input);
  });
  input.addEventListener("input", () => {
    if (input.validity.valid) {
      input.classList.remove("user-invalid-fallback");
    }
    syncFieldAria(input);
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!form.checkValidity()) {
    for (const input of [portalUrlInput, usernameInput, passwordInput]) {
      if (!input.validity.valid) {
        input.classList.add("user-invalid-fallback");
      }
      syncFieldAria(input);
    }
    const firstInvalid = form.querySelector(":invalid");
    if (firstInvalid) firstInvalid.focus();
    return;
  }

  let originPattern;
  try {
    originPattern = getOriginPattern(portalUrlInput.value);
  } catch {
    portalUrlInput.classList.add("user-invalid-fallback");
    syncFieldAria(portalUrlInput);
    portalUrlInput.focus();
    return;
  }

  // Request custom host permission before any await so the user gesture stays valid.
  if (!STATIC_PORTAL_ORIGINS.has(originPattern)) {
    const granted = await chrome.permissions.request({ origins: [originPattern] });
    if (!granted) {
      renderStatus({
        status: "error",
        statusDetail: `Permission required for ${originPattern} to auto-login.`
      });
      return;
    }
  }

  setBusy(true);
  renderStatus({ status: "checking", statusDetail: "Saving and signing in..." });
  try {
    const resp = await chrome.runtime.sendMessage({
      type: "SAVE_SETTINGS",
      payload: {
        portalBaseUrl: portalUrlInput.value,
        username: usernameInput.value,
        password: passwordInput.value,
        autoLoginEnabled: autoLoginCheckbox.checked,
        keepaliveEnabled: keepaliveCheckbox.checked,
        autoCloseTab: autoCloseCheckbox.checked
      }
    });
    if (resp?.ok) {
      renderStatus(resp.state);
    } else {
      renderStatus({ status: "error", statusDetail: resp?.error || "Save failed." });
    }
  } finally {
    setBusy(false);
  }
});

loginNowBtn.addEventListener("click", async () => {
  setBusy(true);
  renderStatus({ status: "checking", statusDetail: "Attempting login..." });
  try {
    const resp = await chrome.runtime.sendMessage({ type: "LOGIN_NOW" });
    if (resp?.ok) renderStatus(resp.state);
  } finally {
    setBusy(false);
  }
});

logoutBtn.addEventListener("click", async () => {
  setBusy(true);
  try {
    const resp = await chrome.runtime.sendMessage({ type: "LOGOUT_NOW" });
    if (resp?.ok) renderStatus(resp.state);
  } finally {
    setBusy(false);
  }
});

clearBtn.addEventListener("click", async () => {
  setBusy(true);
  try {
    const resp = await chrome.runtime.sendMessage({ type: "CLEAR_DATA" });
    if (resp?.ok) {
      usernameInput.value = "";
      passwordInput.value = "";
      renderStatus(resp.state);
    }
  } finally {
    setBusy(false);
  }
});

chrome.storage.onChanged.addListener((changes, areaName) => {
  if (areaName !== "local") return;
  if (changes.status || changes.statusDetail) {
    void loadState();
  }
});

document.addEventListener("DOMContentLoaded", () => {
  void loadState();
});
