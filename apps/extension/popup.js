(function () {
  "use strict";

  var MAX_EXCERPT_CHARS = 4000;
  var EXCLUDED_HOST_KEYWORDS = [
    "bank", "netbanking", "upi", "paytm", "phonepe", "gpay", "razorpay",
    "paypal", "hdfc", "icici", "sbi", "axis", "kotak", "bitwarden",
    "1password", "lastpass", "dashlane", "auth", "login", "signin", "otp"
  ];
  var ALLOWED_SCHEMES = { "http:": true, "https:": true };

  function isLoopbackApiUrl(raw) {
    try {
      var u = new URL(raw);
      return u.protocol === "http:" && u.hostname === "127.0.0.1" && !u.username && !u.password;
    } catch (_err) {
      return false;
    }
  }

  function classifyTabUrl(rawUrl) {
    if (typeof rawUrl !== "string" || !rawUrl) {
      return { ok: false, reason: "Missing tab URL." };
    }
    var parsed;
    try {
      parsed = new URL(rawUrl);
    } catch (_err) {
      return { ok: false, reason: "Malformed tab URL." };
    }
    if (!ALLOWED_SCHEMES[parsed.protocol]) {
      return { ok: false, reason: "Restricted browser scheme (" + parsed.protocol + ")." };
    }
    if (parsed.username || parsed.password) {
      return { ok: false, reason: "URL contains embedded credentials." };
    }
    var host = parsed.hostname.toLowerCase();
    for (var i = 0; i < EXCLUDED_HOST_KEYWORDS.length; i++) {
      if (host.indexOf(EXCLUDED_HOST_KEYWORDS[i]) !== -1) {
        return { ok: false, reason: "Excluded sensitive host category: " + EXCLUDED_HOST_KEYWORDS[i] };
      }
    }
    return { ok: true, origin: parsed.origin, url: parsed.origin + parsed.pathname };
  }

  function sanitizeExcerpt(raw) {
    if (typeof raw !== "string") {
      return "";
    }
    return raw.replace(/\s+/g, " ").trim().slice(0, MAX_EXCERPT_CHARS);
  }

  if (typeof globalThis !== "undefined" && globalThis.__MIKASA_EXT_TEST_EXPORT__) {
    globalThis.__MIKASA_EXT_TEST_EXPORT__ = {
      isLoopbackApiUrl: isLoopbackApiUrl,
      classifyTabUrl: classifyTabUrl,
      sanitizeExcerpt: sanitizeExcerpt,
      MAX_EXCERPT_CHARS: MAX_EXCERPT_CHARS
    };
    return;
  }

  function el(id) {
    return document.getElementById(id);
  }

  async function readActiveTab() {
    var feedback = el("feedback");
    feedback.textContent = "";
    el("src-status").textContent = "Checking active tab...";

    if (typeof chrome === "undefined" || !chrome.tabs || !chrome.scripting) {
      el("src-status").textContent = "Unavailable (not running inside extension popup)";
      feedback.textContent = "Extension APIs unavailable.";
      return;
    }

    var tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    var tab = tabs && tabs[0];
    if (!tab || typeof tab.id !== "number") {
      el("src-status").textContent = "No active tab";
      return;
    }

    var check = classifyTabUrl(tab.url || "");
    if (!check.ok) {
      el("src-origin").textContent = "EXCLUDED";
      el("src-url").textContent = "—";
      el("src-title").textContent = "—";
      el("excerpt").value = "";
      el("src-status").textContent = "Blocked";
      feedback.textContent = check.reason;
      return;
    }

    el("src-origin").textContent = check.origin;
    el("src-url").textContent = check.url;
    el("src-title").textContent = typeof tab.title === "string" ? tab.title.slice(0, 200) : "";

    try {
      var results = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: function () {
          return document.body ? document.body.innerText.slice(0, 8000) : "";
        }
      });
      var raw = results && results[0] ? results[0].result : "";
      el("excerpt").value = sanitizeExcerpt(raw);
      el("src-status").textContent = "Preview ready (local only; untrusted data)";
    } catch (_err) {
      el("excerpt").value = "";
      el("src-status").textContent = "Read denied by browser";
      feedback.textContent = "Browser prevented reading this page.";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    var btn = el("btn-read");
    if (btn) {
      btn.addEventListener("click", function () {
        readActiveTab().catch(function () {
          el("feedback").textContent = "Failed to inspect active tab.";
        });
      });
    }
  });
})();
