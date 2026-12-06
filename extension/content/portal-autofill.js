(() => {
  const SESSION_ATTEMPT_KEY = "wifiAutoLoginAttemptedAt";
  const FATAL_PATTERNS = [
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
    "access denied"
  ];

  function showToast(text, tone = "info") {
    const existing = document.getElementById("wifi-autologin-toast-host");
    if (existing) existing.remove();

    const host = document.createElement("div");
    host.id = "wifi-autologin-toast-host";
    const shadow = host.attachShadow({ mode: "closed" });

    const bgMap = {
      success: "#166534",
      error: "#991B1B",
      info: "#1E3A8A"
    };

    const style = document.createElement("style");
    style.textContent = `
      .toast {
        position: fixed;
        right: 16px;
        bottom: 16px;
        z-index: 2147483647;
        max-width: 320px;
        padding: 10px 14px;
        border-radius: 8px;
        font-family: system-ui, -apple-system, sans-serif;
        font-size: 13px;
        line-height: 1.4;
        color: #ffffff;
        background: ${bgMap[tone] || bgMap.info};
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.25);
      }
    `;
    const box = document.createElement("div");
    box.className = "toast";
    box.setAttribute("role", "status");
    box.setAttribute("aria-live", "polite");
    box.textContent = text;

    shadow.append(style, box);
    document.body.append(host);
  }

  function findPortalElements() {
    const passwordInput = document.querySelector('input[type="password"]');
    const usernameInput =
      document.querySelector('input[name="username"], input#username') ||
      document.querySelector('input[type="text"]');
    const submitBtn =
      document.querySelector('input[type="submit"], button[type="submit"], #loginbutton, .loginbtn') ||
      document.querySelector('input[type="button"][value*="Login" i], button');
    return { usernameInput, passwordInput, submitBtn };
  }

  function getPageTextLower() {
    return (document.body?.innerText || "").toLowerCase();
  }

  function isAlreadySignedInPage() {
    const text = getPageTextLower();
    if (text.includes("you are signed in as") || text.includes("you have successfully logged in")) {
      return true;
    }
    const { passwordInput } = findPortalElements();
    const logoutBtn = document.querySelector('[value*="Logout" i], [value*="Sign out" i]');
    return !passwordInput && Boolean(logoutBtn);
  }

  function detectPageFatalError() {
    const text = getPageTextLower();
    return FATAL_PATTERNS.find((pattern) => text.includes(pattern)) || null;
  }

  function fillAndSubmitDom(username, password) {
    const { usernameInput, passwordInput, submitBtn } = findPortalElements();
    if (!usernameInput || !passwordInput) return false;

    usernameInput.value = username;
    usernameInput.dispatchEvent(new Event("input", { bubbles: true }));
    usernameInput.dispatchEvent(new Event("change", { bubbles: true }));

    passwordInput.value = password;
    passwordInput.dispatchEvent(new Event("input", { bubbles: true }));
    passwordInput.dispatchEvent(new Event("change", { bubbles: true }));

    if (submitBtn && typeof submitBtn.click === "function") {
      submitBtn.click();
      return true;
    }
    if (passwordInput.form) {
      passwordInput.form.submit();
      return true;
    }
    return false;
  }

  async function runPortalCheck() {
    if (isAlreadySignedInPage()) {
      showToast("Wi-Fi portal already signed in.", "success");
      await chrome.runtime.sendMessage({ type: "PORTAL_PAGE_STATUS", alreadySignedIn: true });
      return;
    }

    const fatalMatch = detectPageFatalError();
    if (fatalMatch) {
      showToast("Wi-Fi auto-login paused: check credentials in extension popup.", "error");
      await chrome.runtime.sendMessage({
        type: "PORTAL_PAGE_STATUS",
        fatalError: `Portal rejected login (${fatalMatch})`
      });
      return;
    }

    const { passwordInput } = findPortalElements();
    if (!passwordInput) return;

    const lastAttempt = Number(sessionStorage.getItem(SESSION_ATTEMPT_KEY) || "0");
    if (Date.now() - lastAttempt < 8000) {
      return;
    }
    sessionStorage.setItem(SESSION_ATTEMPT_KEY, String(Date.now()));

    showToast("Signing into Wi-Fi portal...", "info");
    const response = await chrome.runtime.sendMessage({ type: "CONTENT_REQUEST_LOGIN" });
    if (!response || !response.ok) {
      if (response?.reason === "missing_credentials") {
        showToast("Open the Wi-Fi Auto-Login extension icon to save credentials.", "info");
      } else if (response?.reason === "auth_paused") {
        showToast("Auto-login paused after auth error. Click Login Now in extension popup.", "error");
      }
      return;
    }

    if (response.state?.status === "authenticated") {
      showToast("Signed in to Wi-Fi!", "success");
      return;
    }

    if (response.state?.status === "paused_auth_error") {
      showToast(response.state.statusDetail || "Portal rejected login.", "error");
      return;
    }

    if (response.username && response.password) {
      fillAndSubmitDom(response.username, response.password);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      void runPortalCheck();
    });
  } else {
    void runPortalCheck();
  }
})();
