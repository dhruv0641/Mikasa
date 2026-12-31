"use strict";

(function () {
  var UUID_RE = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;
  var SHA256_RE = /^[0-9a-f]{64}$/;
  var ASCII_DIGITS_RE = /^[0-9]{1,20}$/;
  var STALE_AFTER_MS = 30000;
  var REQUEST_TIMEOUT_MS = 8000;
  var MAX_DISPLAY_EVENTS = 200;

  var EVENT_KINDS = Object.freeze({
    "task.accepted": true,
    "task.waiting": true,
    "effect.dispatched": true,
    "effect.unknown": true,
    "task.verified": true,
    "task.failed": true,
    "task.cancelled": true,
    "task.expired": true
  });

  var EVENT_CODES = Object.freeze({
    ok: true,
    policy: true,
    unavailable: true,
    approval: true,
    uncertain: true,
    expired: true,
    cancelled: true,
    unverified: true,
    budget: true
  });

  var EVENT_REQUIRED_KEYS = Object.freeze([
    "v", "id", "task", "seq", "origin", "kind", "time_ms", "code", "policy_version"
  ]);

  function isUuid(value) {
    return typeof value === "string" && UUID_RE.test(value);
  }

  function isSha256(value) {
    return typeof value === "string" && SHA256_RE.test(value);
  }

  function parseNonNegInt(raw) {
    if (typeof raw !== "string" || !ASCII_DIGITS_RE.test(raw)) {
      return null;
    }
    var n = Number(raw);
    if (!Number.isSafeInteger(n) || n < 0) {
      return null;
    }
    return n;
  }

  function parsePosInt(raw) {
    var n = parseNonNegInt(raw);
    return n !== null && n >= 1 ? n : null;
  }

  function validateApiBase(raw, pageOrigin) {
    if (typeof raw !== "string") {
      return { ok: false, url: "", reason: "API base URL must be a string." };
    }
    var trimmed = raw.trim();
    if (!trimmed) {
      return { ok: false, url: "", reason: "API base URL is required." };
    }
    var parsed;
    try {
      parsed = new URL(trimmed);
    } catch (_err) {
      return { ok: false, url: "", reason: "Invalid URL format." };
    }
    if (parsed.username || parsed.password) {
      return { ok: false, url: "", reason: "Credentials in API URL are rejected." };
    }
    if (parsed.search || parsed.hash) {
      return { ok: false, url: "", reason: "Query strings and fragments are rejected in API base URL." };
    }
    if (parsed.pathname !== "/" && parsed.pathname !== "") {
      return { ok: false, url: "", reason: "API base URL must be an origin without a path suffix." };
    }
    var isLoopbackHttp = parsed.protocol === "http:" && parsed.hostname === "127.0.0.1";
    var isSameOrigin =
      typeof pageOrigin === "string" &&
      pageOrigin !== "null" &&
      (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      parsed.origin === pageOrigin;
    if (!isLoopbackHttp && !isSameOrigin) {
      return {
        ok: false,
        url: "",
        reason: "Rejected non-loopback URL. Use same-origin or http://127.0.0.1[:port]."
      };
    }
    return { ok: true, url: parsed.origin, reason: "" };
  }

  function parseSseBuffer(buffer) {
    var normalized = String(buffer || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    var events = [];
    var idx;
    while ((idx = normalized.indexOf("\n\n")) !== -1) {
      var rawBlock = normalized.slice(0, idx);
      normalized = normalized.slice(idx + 2);
      if (!rawBlock.trim()) {
        continue;
      }
      var lines = rawBlock.split("\n");
      var eventType = "message";
      var id = null;
      var dataLines = [];
      for (var i = 0; i < lines.length; i += 1) {
        var line = lines[i];
        if (line.charAt(0) === ":") {
          continue;
        }
        var colon = line.indexOf(":");
        var field = colon === -1 ? line : line.slice(0, colon);
        var value = colon === -1 ? "" : line.slice(colon + 1);
        if (value.charAt(0) === " ") {
          value = value.slice(1);
        }
        if (field === "event") {
          eventType = value;
        } else if (field === "id") {
          id = value;
        } else if (field === "data") {
          dataLines.push(value);
        }
      }
      if (dataLines.length > 0) {
        events.push({ event: eventType, id: id, data: dataLines.join("\n") });
      }
    }
    return { events: events, rest: normalized };
  }

  function validateEventEnvelope(obj) {
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
      return false;
    }
    var keys = Object.keys(obj);
    if (keys.length !== EVENT_REQUIRED_KEYS.length) {
      return false;
    }
    for (var i = 0; i < EVENT_REQUIRED_KEYS.length; i += 1) {
      if (!Object.prototype.hasOwnProperty.call(obj, EVENT_REQUIRED_KEYS[i])) {
        return false;
      }
    }
    return (
      obj.v === 1 &&
      isUuid(obj.id) &&
      isUuid(obj.task) &&
      Number.isInteger(obj.seq) && obj.seq >= 1 &&
      isUuid(obj.origin) &&
      typeof obj.kind === "string" && Object.prototype.hasOwnProperty.call(EVENT_KINDS, obj.kind) &&
      Number.isInteger(obj.time_ms) && obj.time_ms >= 0 &&
      typeof obj.code === "string" && Object.prototype.hasOwnProperty.call(EVENT_CODES, obj.code) &&
      Number.isInteger(obj.policy_version) && obj.policy_version >= 1
    );
  }

  function validateSnapshotNotice(obj) {
    return Boolean(
      obj &&
      typeof obj === "object" &&
      !Array.isArray(obj) &&
      obj.v === 1 &&
      Number.isInteger(obj.after) && obj.after >= 0 &&
      Number.isInteger(obj.latest_cursor) && obj.latest_cursor >= -1
    );
  }

  function safeExtractError(status, payload) {
    if (payload && typeof payload === "object" && !Array.isArray(payload)) {
      var code = typeof payload.code === "string" ? payload.code : "http_" + status;
      var msg = typeof payload.message === "string" ? payload.message : "Request failed";
      var pv = Number.isInteger(payload.policy_version) ? " (policy v" + payload.policy_version + ")" : "";
      return "HTTP " + status + " [" + code + "]: " + msg + pv;
    }
    return "HTTP " + status + ": request failed";
  }

  function generateUuid() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
    return "";
  }

  // Expose pure helpers for headless verification without affecting browser globals unnecessarily.
  if (typeof globalThis !== "undefined" && globalThis.__MIKASA_TEST_EXPORT__) {
    globalThis.__MIKASA_TEST_EXPORT__ = {
      isUuid: isUuid,
      isSha256: isSha256,
      parseNonNegInt: parseNonNegInt,
      parsePosInt: parsePosInt,
      validateApiBase: validateApiBase,
      parseSseBuffer: parseSseBuffer,
      validateEventEnvelope: validateEventEnvelope,
      validateSnapshotNotice: validateSnapshotNotice,
      safeExtractError: safeExtractError
    };
  }

  if (typeof document === "undefined") {
    return;
  }

  // In-memory session state only; never persisted to localStorage, sessionStorage, or cookies.
  var state = {
    apiBase: "",
    apiBaseValid: false,
    deviceId: "",
    token: "",
    stopped: null,
    lastHealthAtMs: null,
    lastHealthOk: false,
    pollTimer: null,
    staleTimer: null,
    streamController: null,
    events: [],
    lastStopTriggerEl: null
  };

  function el(id) {
    return document.getElementById(id);
  }

  function setBadge(node, text, kind) {
    node.textContent = text;
    node.className = "badge badge-" + kind;
  }

  function setFeedback(node, text, kind) {
    node.textContent = text;
    node.className = kind ? "feedback-line feedback-" + kind : "feedback-line";
  }

  function hasAuth() {
    return Boolean(state.deviceId && state.token);
  }

  function authHeaders(extra) {
    var headers = {};
    if (extra) {
      var keys = Object.keys(extra);
      for (var i = 0; i < keys.length; i += 1) {
        headers[keys[i]] = extra[keys[i]];
      }
    }
    if (hasAuth()) {
      headers["X-Mikasa-Device-Id"] = state.deviceId;
      headers.Authorization = "Bearer " + state.token;
    }
    return headers;
  }

  function updateWriteControls() {
    var disabled = !state.apiBaseValid || !hasAuth() || state.stopped === true;
    var buttons = document.querySelectorAll('[data-write="true"]');
    for (var i = 0; i < buttons.length; i += 1) {
      buttons[i].disabled = disabled;
    }
    setBadge(
      el("session-badge"),
      hasAuth() ? "AUTHENTICATED (MEMORY)" : "UNAUTHENTICATED",
      hasAuth() ? "ok" : "unmeasured"
    );
  }

  function updateFreshnessDisplay() {
    var headerFresh = el("header-freshness");
    var fieldFresh = el("health-freshness-value");
    if (state.lastHealthAtMs === null) {
      headerFresh.textContent = "No observation";
      fieldFresh.textContent = "NO DATA";
      return;
    }
    var ageMs = Math.max(0, Date.now() - state.lastHealthAtMs);
    var ageSec = Math.floor(ageMs / 1000);
    if (ageMs >= STALE_AFTER_MS) {
      headerFresh.textContent = "STALE (" + ageSec + "s ago)";
      fieldFresh.textContent = "STALE (" + ageSec + "s ago)";
      if (state.lastHealthOk) {
        setBadge(el("header-health-badge"), "STALE", "warn");
        setBadge(el("health-state-badge"), "STALE", "warn");
      }
    } else {
      headerFresh.textContent = "Observed " + ageSec + "s ago";
      fieldFresh.textContent = "FRESH (" + ageSec + "s ago)";
    }
  }

  async function apiFetch(path, options) {
    var check = validateApiBase(state.apiBase, window.location.origin);
    if (!check.ok) {
      throw new Error(check.reason);
    }
    var controller = new AbortController();
    var timeoutId = window.setTimeout(function () {
      controller.abort();
    }, REQUEST_TIMEOUT_MS);
    try {
      var reqOpts = options || {};
      return await fetch(check.url + path, {
        method: reqOpts.method || "GET",
        headers: reqOpts.headers || {},
        body: reqOpts.body,
        signal: controller.signal,
        cache: "no-store",
        redirect: "error",
        credentials: "omit",
        referrerPolicy: "no-referrer"
      });
    } finally {
      window.clearTimeout(timeoutId);
    }
  }

  async function readJsonSafe(resp) {
    var ct = resp.headers.get("content-type") || "";
    if (ct.indexOf("application/json") === -1) {
      return null;
    }
    try {
      return await resp.json();
    } catch (_err) {
      return null;
    }
  }

  async function refreshHealth() {
    if (!state.apiBaseValid) {
      setBadge(el("header-health-badge"), "INVALID URL", "err");
      setBadge(el("health-state-badge"), "INVALID URL", "err");
      setFeedback(el("health-feedback"), "Set a valid loopback API base URL first.", "error");
      return;
    }
    try {
      var resp = await apiFetch("/v1/health", {
        method: "GET",
        headers: hasAuth() ? authHeaders() : {}
      });
      var data = await readJsonSafe(resp);
      state.lastHealthAtMs = Date.now();

      if (resp.status === 403) {
        state.lastHealthOk = false;
        setBadge(el("header-health-badge"), "DENIED", "err");
        setBadge(el("health-state-badge"), "DENIED", "err");
        el("health-mode-value").textContent = "AUTH REJECTED";
        setFeedback(el("health-feedback"), safeExtractError(resp.status, data), "error");
        updateFreshnessDisplay();
        return;
      }

      if (!resp.ok || !data || typeof data !== "object") {
        state.lastHealthOk = false;
        state.stopped = null;
        setBadge(el("header-health-badge"), resp.status === 503 ? "DEGRADED" : "OFFLINE", "err");
        setBadge(el("health-state-badge"), resp.status === 503 ? "DEGRADED" : "OFFLINE", "err");
        el("health-db-value").textContent = data && data.db_ok === false ? "ERROR" : "UNKNOWN";
        setFeedback(el("health-feedback"), safeExtractError(resp.status, data), "error");
        updateFreshnessDisplay();
        updateWriteControls();
        return;
      }

      var hasAggregate = typeof data.stopped === "boolean";
      state.lastHealthOk = true;
      if (hasAggregate) {
        state.stopped = data.stopped;
        el("health-stopped-value").textContent = data.stopped ? "STOPPED" : "RUNNING";
        el("health-policy-value").textContent = Number.isInteger(data.policy_version) ? String(data.policy_version) : "UNMEASURED";
        el("health-queue-value").textContent = Number.isInteger(data.queue_depth) ? String(data.queue_depth) : "UNMEASURED";
        el("health-unknown-value").textContent = Number.isInteger(data.unknown_count) ? String(data.unknown_count) : "UNMEASURED";
        el("health-cursor-value").textContent = Number.isInteger(data.latest_cursor) ? String(data.latest_cursor) : "UNMEASURED";
        el("health-db-value").textContent = "OK";
        el("health-mode-value").textContent = "AUTHENTICATED";

        if (data.stopped) {
          setBadge(el("header-health-badge"), "STOPPED", "stopped");
          setBadge(el("health-state-badge"), "STOPPED", "stopped");
          setFeedback(el("health-feedback"), "Control plane reports STOPPED. Write actions are disabled.", "warn");
        } else if (data.unknown_count > 0) {
          setBadge(el("header-health-badge"), "UNKNOWN EFFECTS", "warn");
          setBadge(el("health-state-badge"), "UNKNOWN EFFECTS", "warn");
          setFeedback(el("health-feedback"), "Health OK, but unknown effects require reconciliation.", "warn");
        } else {
          setBadge(el("header-health-badge"), "OK", "ok");
          setBadge(el("health-state-badge"), "OK", "ok");
          setFeedback(el("health-feedback"), "Authenticated control-plane snapshot updated.", "ok");
        }
      } else {
        state.stopped = null;
        el("health-stopped-value").textContent = "UNMEASURED";
        el("health-policy-value").textContent = "UNMEASURED";
        el("health-queue-value").textContent = "UNMEASURED";
        el("health-unknown-value").textContent = "UNMEASURED";
        el("health-cursor-value").textContent = "UNMEASURED";
        el("health-db-value").textContent = data.db_ok === true ? "OK" : "UNMEASURED";
        el("health-mode-value").textContent = "READINESS ONLY";
        setBadge(el("header-health-badge"), "READY (UNAUTH)", "warn");
        setBadge(el("health-state-badge"), "READY (UNAUTH)", "warn");
        setFeedback(
          el("health-feedback"),
          "Unauthenticated probe returned readiness only. Provide session credentials for full state.",
          ""
        );
      }
      updateFreshnessDisplay();
      updateWriteControls();
    } catch (err) {
      state.lastHealthOk = false;
      setBadge(el("header-health-badge"), "OFFLINE", "err");
      setBadge(el("health-state-badge"), "OFFLINE", "err");
      var msg = err && err.name === "AbortError" ? "Health request timed out." : "Health request failed (node offline or unreachable).";
      setFeedback(el("health-feedback"), msg, "error");
      updateFreshnessDisplay();
    }
  }

  function openStopConfirm(triggerEl) {
    state.lastStopTriggerEl = triggerEl || el("header-stop-btn");
    var bar = el("stop-confirm-bar");
    bar.hidden = false;
    el("header-stop-btn").setAttribute("aria-expanded", "true");
    el("stop-confirm-btn").focus();
  }

  function closeStopConfirm() {
    var bar = el("stop-confirm-bar");
    bar.hidden = true;
    el("header-stop-btn").setAttribute("aria-expanded", "false");
    if (state.lastStopTriggerEl && typeof state.lastStopTriggerEl.focus === "function") {
      state.lastStopTriggerEl.focus();
    }
  }

  async function executeEmergencyStop() {
    closeStopConfirm();
    setBadge(el("stop-badge"), "PENDING ACK", "warn");
    el("stop-ack-value").textContent = "SENDING (NO ACK YET)";
    setFeedback(el("stop-feedback"), "Stop requested locally. Waiting for node acknowledgement.", "warn");

    if (!state.apiBaseValid || !hasAuth()) {
      setBadge(el("stop-badge"), "UNACKNOWLEDGED", "err");
      el("stop-ack-value").textContent = "NOT SENT (AUTH OR URL MISSING)";
      setFeedback(
        el("stop-feedback"),
        "Cannot send POST /v1/stop without valid loopback URL and in-memory session credentials. Stop locally on the device.",
        "error"
      );
      return;
    }

    try {
      var resp = await apiFetch("/v1/stop", {
        method: "POST",
        headers: authHeaders()
      });
      var data = await readJsonSafe(resp);
      if (resp.status === 202 && data && data.stopped === true) {
        state.stopped = true;
        setBadge(el("stop-badge"), "STOPPED", "stopped");
        setBadge(el("header-health-badge"), "STOPPED", "stopped");
        setBadge(el("health-state-badge"), "STOPPED", "stopped");
        el("stop-ack-value").textContent = "ACKNOWLEDGED (HTTP 202)";
        el("stop-time-value").textContent = Number.isInteger(data.stopped_ms) ? String(data.stopped_ms) : "UNMEASURED";
        var peers = Array.isArray(data.unacked_peers) ? data.unacked_peers : [];
        el("stop-peers-value").textContent = peers.length === 0 ? "NONE REPORTED" : peers.join(", ");
        setFeedback(
          el("stop-feedback"),
          peers.length === 0
            ? "Emergency stop committed by control plane. Manual authenticated restart required."
            : "Emergency stop committed locally, but some peers did not acknowledge.",
          peers.length === 0 ? "ok" : "warn"
        );
        updateWriteControls();
        return;
      }

      setBadge(el("stop-badge"), "UNACKNOWLEDGED", "err");
      el("stop-ack-value").textContent = "REJECTED OR INVALID RESPONSE (HTTP " + resp.status + ")";
      setFeedback(
        el("stop-feedback"),
        "Stop NOT acknowledged! " + safeExtractError(resp.status, data) + " Trigger local offline stop.",
        "error"
      );
    } catch (err) {
      setBadge(el("stop-badge"), "UNACKNOWLEDGED", "err");
      el("stop-ack-value").textContent = err && err.name === "AbortError" ? "TIMEOUT (NO ACK)" : "NETWORK ERROR (NO ACK)";
      setFeedback(
        el("stop-feedback"),
        "Stop acknowledgement LOST. Do NOT assume remote node is halted. Trigger local offline stop.",
        "error"
      );
    }
  }

  function renderTaskResult(summary) {
    var box = el("task-result");
    box.textContent = "";
    if (!summary) {
      box.hidden = true;
      return;
    }
    var keys = Object.keys(summary);
    for (var i = 0; i < keys.length; i += 1) {
      var line = document.createElement("p");
      line.className = "preview-line";
      var label = document.createElement("strong");
      label.textContent = keys[i] + ": ";
      var val = document.createElement("span");
      val.className = "mono";
      val.textContent = String(summary[keys[i]]);
      line.appendChild(label);
      line.appendChild(val);
      box.appendChild(line);
    }
    box.hidden = false;
  }

  async function submitTask(event) {
    event.preventDefault();
    if (!hasAuth()) {
      setBadge(el("tasks-badge"), "DENIED", "err");
      setFeedback(el("task-feedback"), "Session credentials required to submit tasks.", "error");
      return;
    }
    var idemKey = el("task-idem-input").value.trim();
    var target = el("task-target-input").value.trim();
    var op = el("task-op-select").value;
    var argsRef = el("task-args-input").value.trim();
    var deadlineMs = parsePosInt(el("task-deadline-input").value.trim());

    if (!isUuid(idemKey) || !isUuid(target) || !isUuid(argsRef) || deadlineMs === null) {
      setBadge(el("tasks-badge"), "INVALID", "warn");
      setFeedback(el("task-feedback"), "Idempotency-Key, target, and args_ref must be UUIDs; deadline_ms must be a positive integer.", "warn");
      return;
    }

    setBadge(el("tasks-badge"), "PENDING", "warn");
    try {
      var resp = await apiFetch("/v1/tasks", {
        method: "POST",
        headers: authHeaders({
          "Content-Type": "application/json",
          "Idempotency-Key": idemKey
        }),
        body: JSON.stringify({
          target: target,
          op: op,
          args_ref: argsRef,
          deadline_ms: deadlineMs
        })
      });
      var data = await readJsonSafe(resp);
      if (resp.status === 202 && data && isUuid(data.id)) {
        el("task-id-input").value = data.id;
        setBadge(el("tasks-badge"), "ACCEPTED", "ok");
        renderTaskResult({ id: data.id, state: data.state, policy_version: data.policy_version });
        setFeedback(el("task-feedback"), "Task durably admitted (HTTP 202).", "ok");
        return;
      }
      renderTaskResult(null);
      setBadge(el("tasks-badge"), resp.status === 409 ? "CONFLICT" : "DENIED", resp.status === 409 ? "warn" : "err");
      setFeedback(el("task-feedback"), safeExtractError(resp.status, data), "error");
    } catch (_err) {
      setBadge(el("tasks-badge"), "UNKNOWN", "warn");
      setFeedback(el("task-feedback"), "Task submission failed or timed out. Effect state is UNKNOWN; do not blindly change key and retry.", "error");
    }
  }

  async function lookupTask(event) {
    event.preventDefault();
    var taskId = el("task-id-input").value.trim();
    if (!hasAuth() || !isUuid(taskId)) {
      setFeedback(el("task-feedback"), "Provide session credentials and a valid task UUID.", "warn");
      return;
    }
    try {
      var resp = await apiFetch("/v1/tasks/" + encodeURIComponent(taskId), {
        method: "GET",
        headers: authHeaders()
      });
      var data = await readJsonSafe(resp);
      if (resp.status === 200 && data) {
        setBadge(el("tasks-badge"), String(data.state).toUpperCase(), data.state === "unknown" ? "warn" : "ok");
        renderTaskResult({ id: data.id, state: data.state, policy_version: data.policy_version });
        setFeedback(el("task-feedback"), "Task state loaded.", "ok");
        return;
      }
      renderTaskResult(null);
      setBadge(el("tasks-badge"), "ERROR", "err");
      setFeedback(el("task-feedback"), safeExtractError(resp.status, data), "error");
    } catch (_err) {
      setBadge(el("tasks-badge"), "OFFLINE", "err");
      setFeedback(el("task-feedback"), "Task lookup failed.", "error");
    }
  }

  async function cancelTask() {
    var taskId = el("task-id-input").value.trim();
    if (!hasAuth() || !isUuid(taskId)) {
      setFeedback(el("task-feedback"), "Provide session credentials and a valid task UUID.", "warn");
      return;
    }
    try {
      var resp = await apiFetch("/v1/tasks/" + encodeURIComponent(taskId), {
        method: "DELETE",
        headers: authHeaders()
      });
      var data = await readJsonSafe(resp);
      if (resp.status === 202 && data) {
        setBadge(el("tasks-badge"), String(data.state).toUpperCase(), "warn");
        renderTaskResult({ id: data.id, state: data.state, policy_version: data.policy_version });
        setFeedback(el("task-feedback"), "Cancellation accepted (HTTP 202).", "ok");
        return;
      }
      setBadge(el("tasks-badge"), resp.status === 409 ? "DISPATCHED" : "DENIED", "err");
      setFeedback(el("task-feedback"), safeExtractError(resp.status, data), "error");
    } catch (_err) {
      setBadge(el("tasks-badge"), "UNKNOWN", "warn");
      setFeedback(el("task-feedback"), "Cancel request failed or timed out. Reconcile task state before assuming cancellation.", "error");
    }
  }

  function updateApprovalPreview() {
    var idVal = el("approval-id-input").value.trim();
    var digestVal = el("approval-digest-input").value.trim();
    var assertVal = el("approval-assertion-input").value.trim();
    var expiryRaw = el("approval-expiry-input").value.trim();

    el("preview-approval-id").textContent = idVal || "—";
    el("preview-digest").textContent = digestVal || "—";
    el("preview-assertion").textContent = assertVal || "—";

    if (!expiryRaw) {
      el("preview-expiry").textContent = "SERVER-ENFORCED (not provided)";
      return;
    }
    var expiryMs = parsePosInt(expiryRaw);
    if (expiryMs === null) {
      el("preview-expiry").textContent = "INVALID TIMESTAMP";
      return;
    }
    var deltaSec = Math.floor((expiryMs - Date.now()) / 1000);
    el("preview-expiry").textContent =
      deltaSec <= 0 ? "EXPIRED (" + Math.abs(deltaSec) + "s ago)" : "EXPIRES IN " + deltaSec + "s (client clock)";
  }

  async function decideApproval(decision) {
    if (!hasAuth()) {
      setBadge(el("approvals-badge"), "DENIED", "err");
      setFeedback(el("approval-feedback"), "Session credentials required to decide approvals.", "error");
      return;
    }
    var approvalId = el("approval-id-input").value.trim();
    var digest = el("approval-digest-input").value.trim();
    var assertionRef = el("approval-assertion-input").value.trim();

    if (!isUuid(approvalId) || !isSha256(digest) || !isUuid(assertionRef)) {
      setBadge(el("approvals-badge"), "INVALID", "warn");
      setFeedback(
        el("approval-feedback"),
        "Approval ID and assertion_ref must be UUIDs; digest must be 64 lowercase hex characters.",
        "warn"
      );
      return;
    }

    setBadge(el("approvals-badge"), "PENDING", "warn");
    try {
      var resp = await apiFetch("/v1/approvals/" + encodeURIComponent(approvalId), {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          decision: decision,
          digest: digest,
          assertion_ref: assertionRef
        })
      });
      if (resp.status === 204) {
        setBadge(el("approvals-badge"), decision === "approve" ? "APPROVED" : "DENIED RECORDED", decision === "approve" ? "ok" : "warn");
        setFeedback(el("approval-feedback"), "Decision '" + decision + "' accepted once (HTTP 204).", "ok");
        return;
      }
      var data = await readJsonSafe(resp);
      setBadge(el("approvals-badge"), resp.status === 409 ? "CONFLICT / EXPIRED" : "REJECTED", "err");
      setFeedback(el("approval-feedback"), safeExtractError(resp.status, data), "error");
    } catch (_err) {
      setBadge(el("approvals-badge"), "UNKNOWN", "warn");
      setFeedback(el("approval-feedback"), "Approval request failed or timed out. Check state before retrying.", "error");
    }
  }

  function appendEventRow(cursor, ev) {
    var tbody = el("events-tbody");
    var emptyRow = el("events-empty-row");
    if (emptyRow) {
      emptyRow.remove();
    }
    var tr = document.createElement("tr");
    var cells = [
      cursor !== null ? String(cursor) : "—",
      ev.kind,
      ev.code,
      ev.task,
      String(ev.seq),
      String(ev.policy_version),
      String(ev.time_ms)
    ];
    for (var i = 0; i < cells.length; i += 1) {
      var td = document.createElement("td");
      td.className = "mono";
      td.textContent = cells[i];
      tr.appendChild(td);
    }
    tbody.insertBefore(tr, tbody.firstChild);
    state.events.unshift({ cursor: cursor, ev: ev });
    while (tbody.children.length > MAX_DISPLAY_EVENTS) {
      tbody.removeChild(tbody.lastChild);
      state.events.pop();
    }
  }

  function clearEventsTable() {
    state.events = [];
    var tbody = el("events-tbody");
    tbody.textContent = "";
    var row = document.createElement("tr");
    row.id = "events-empty-row";
    var td = document.createElement("td");
    td.colSpan = 7;
    td.className = "muted-cell";
    td.textContent = "No events received.";
    row.appendChild(td);
    tbody.appendChild(row);
    el("snapshot-gap-banner").hidden = true;
  }

  async function fetchEventsStream(event) {
    event.preventDefault();
    if (!state.apiBaseValid || !hasAuth()) {
      setBadge(el("events-badge"), "DENIED", "err");
      setFeedback(el("events-feedback"), "Valid loopback URL and session credentials required.", "error");
      return;
    }
    var afterVal = parseNonNegInt(el("events-after-input").value.trim());
    var maxVal = parsePosInt(el("events-max-input").value.trim());
    if (afterVal === null || maxVal === null || maxVal > 1000) {
      setFeedback(el("events-feedback"), "after must be >= 0 and max_events must be in 1..1000.", "warn");
      return;
    }

    if (state.streamController) {
      state.streamController.abort();
    }
    var controller = new AbortController();
    state.streamController = controller;
    el("events-disconnect-btn").disabled = false;
    el("snapshot-gap-banner").hidden = true;
    setBadge(el("events-badge"), "CONNECTING", "warn");
    setFeedback(el("events-feedback"), "Reading SSE stream...", "");

    var check = validateApiBase(state.apiBase, window.location.origin);
    var url = check.url + "/v1/events?after=" + encodeURIComponent(String(afterVal)) + "&max_events=" + encodeURIComponent(String(maxVal));
    var receivedCount = 0;
    var rejectedCount = 0;
    var gapSeen = false;

    try {
      var resp = await fetch(url, {
        method: "GET",
        headers: authHeaders({ Accept: "text/event-stream" }),
        signal: controller.signal,
        cache: "no-store",
        redirect: "error",
        credentials: "omit",
        referrerPolicy: "no-referrer"
      });
      if (!resp.ok) {
        var errData = await readJsonSafe(resp);
        setBadge(el("events-badge"), "DENIED", "err");
        setFeedback(el("events-feedback"), safeExtractError(resp.status, errData), "error");
        return;
      }
      if (!resp.body || typeof resp.body.getReader !== "function") {
        setBadge(el("events-badge"), "UNSUPPORTED", "err");
        setFeedback(el("events-feedback"), "Streaming response body not supported by browser.", "error");
        return;
      }

      setBadge(el("events-badge"), "STREAMING", "ok");
      var reader = resp.body.getReader();
      var decoder = new TextDecoder("utf-8");
      var buffer = "";
      var MAX_SSE_BUFFER_CHARS = 262144;

      while (true) {
        var chunk = await reader.read();
        if (chunk.done) {
          break;
        }
        buffer += decoder.decode(chunk.value, { stream: true });
        if (buffer.length > MAX_SSE_BUFFER_CHARS) {
          controller.abort();
          setBadge(el("events-badge"), "OVERFLOW", "err");
          setFeedback(el("events-feedback"), "SSE buffer exceeded 256 KiB limit; stream aborted.", "error");
          return;
        }
        var parsed = parseSseBuffer(buffer);
        buffer = parsed.rest;
        for (var i = 0; i < parsed.events.length; i += 1) {
          var frame = parsed.events[i];
          var jsonObj = null;
          try {
            jsonObj = JSON.parse(frame.data);
          } catch (_parseErr) {
            rejectedCount += 1;
            continue;
          }
          if (frame.event === "mikasa.snapshot_required") {
            if (validateSnapshotNotice(jsonObj)) {
              gapSeen = true;
              el("snapshot-gap-text").textContent =
                "Requested after=" + jsonObj.after + " exceeds latest_cursor=" + jsonObj.latest_cursor + ". Refresh health snapshot.";
              el("snapshot-gap-banner").hidden = false;
              setBadge(el("events-badge"), "SNAPSHOT REQUIRED", "warn");
            } else {
              rejectedCount += 1;
            }
          } else if (frame.event === "mikasa.event") {
            var cursor = frame.id !== null ? parseNonNegInt(frame.id) : null;
            if (validateEventEnvelope(jsonObj) && cursor !== null) {
              appendEventRow(cursor, jsonObj);
              el("events-after-input").value = String(cursor);
              receivedCount += 1;
            } else {
              rejectedCount += 1;
            }
          } else {
            rejectedCount += 1;
          }
        }
      }

      if (!gapSeen) {
        setBadge(el("events-badge"), "COMPLETE", "ok");
      }
      setFeedback(
        el("events-feedback"),
        "Stream finished: " + receivedCount + " valid event(s)" + (rejectedCount > 0 ? ", " + rejectedCount + " invalid frame(s) rejected." : "."),
        gapSeen || rejectedCount > 0 ? "warn" : "ok"
      );
    } catch (err) {
      if (err && err.name === "AbortError") {
        setBadge(el("events-badge"), "ABORTED", "warn");
        setFeedback(el("events-feedback"), "Event stream aborted by user.", "");
      } else {
        setBadge(el("events-badge"), "OFFLINE", "err");
        setFeedback(el("events-feedback"), "Event stream disconnected due to network error.", "error");
      }
    } finally {
      if (state.streamController === controller) {
        state.streamController = null;
      }
      el("events-disconnect-btn").disabled = true;
    }
  }

  function applySession(event) {
    if (event) {
      event.preventDefault();
    }
    var rawUrl = el("api-base-input").value;
    var check = validateApiBase(rawUrl, window.location.origin);
    if (!check.ok) {
      state.apiBase = "";
      state.apiBaseValid = false;
      setFeedback(el("session-status"), check.reason, "error");
      updateWriteControls();
      return;
    }
    state.apiBase = check.url;
    state.apiBaseValid = true;
    state.deviceId = el("device-id-input").value.trim();
    state.token = el("token-input").value.trim();
    el("api-base-input").value = check.url;
    updateWriteControls();
    setFeedback(
      el("session-status"),
      hasAuth()
        ? "Session applied in memory for " + check.url + ". Refreshing health..."
        : "Loopback URL set to " + check.url + " without session token (readiness-only).",
      "ok"
    );
    refreshHealth();
  }

  function clearSession() {
    if (state.streamController) {
      state.streamController.abort();
    }
    setPolling(false);
    el("health-poll-toggle").checked = false;
    state.deviceId = "";
    state.token = "";
    state.stopped = null;
    state.lastHealthAtMs = null;
    state.lastHealthOk = false;
    el("device-id-input").value = "";
    el("token-input").value = "";
    el("task-target-input").value = "";
    el("task-id-input").value = "";
    el("approval-id-input").value = "";
    el("approval-digest-input").value = "";
    el("approval-assertion-input").value = "";
    updateApprovalPreview();
    el("health-stopped-value").textContent = "UNMEASURED";
    el("health-policy-value").textContent = "UNMEASURED";
    el("health-queue-value").textContent = "UNMEASURED";
    el("health-unknown-value").textContent = "UNMEASURED";
    el("health-cursor-value").textContent = "UNMEASURED";
    el("health-db-value").textContent = "UNMEASURED";
    el("health-mode-value").textContent = "NONE";
    clearEventsTable();
    renderTaskResult(null);
    setBadge(el("header-health-badge"), "UNCHECKED", "unmeasured");
    setBadge(el("health-state-badge"), "UNCHECKED", "unmeasured");
    updateFreshnessDisplay();
    updateWriteControls();
    setFeedback(el("session-status"), "In-memory session credentials cleared.", "");
  }

  function setPolling(enabled) {
    if (state.pollTimer !== null) {
      window.clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    if (enabled) {
      state.pollTimer = window.setInterval(function () {
        if (state.apiBaseValid) {
          refreshHealth();
        }
      }, 15000);
    }
  }

  function init() {
    var defaultBase = "http://127.0.0.1:8000";
    if (window.location.origin && window.location.origin !== "null") {
      var originCheck = validateApiBase(window.location.origin, window.location.origin);
      if (originCheck.ok) {
        defaultBase = originCheck.url;
      }
    }
    el("api-base-input").value = defaultBase;
    state.apiBase = defaultBase;
    state.apiBaseValid = true;

    el("task-idem-input").value = generateUuid();
    el("task-args-input").value = generateUuid();
    el("task-deadline-input").value = String(Date.now() + 3600000);

    el("session-form").addEventListener("submit", applySession);
    el("session-clear-btn").addEventListener("click", clearSession);
    el("health-refresh-btn").addEventListener("click", refreshHealth);
    el("health-poll-toggle").addEventListener("change", function (ev) {
      setPolling(ev.target.checked);
    });

    el("header-stop-btn").addEventListener("click", function () {
      openStopConfirm(el("header-stop-btn"));
    });
    el("panel-stop-btn").addEventListener("click", function () {
      openStopConfirm(el("panel-stop-btn"));
    });
    el("stop-confirm-btn").addEventListener("click", executeEmergencyStop);
    el("stop-cancel-btn").addEventListener("click", closeStopConfirm);

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !el("stop-confirm-bar").hidden) {
        closeStopConfirm();
      }
    });

    el("task-idem-gen-btn").addEventListener("click", function () {
      el("task-idem-input").value = generateUuid();
    });
    el("task-args-gen-btn").addEventListener("click", function () {
      el("task-args-input").value = generateUuid();
    });
    el("task-create-form").addEventListener("submit", submitTask);
    el("task-lookup-form").addEventListener("submit", lookupTask);
    el("task-cancel-btn").addEventListener("click", cancelTask);

    var approvalInputs = [
      "approval-id-input",
      "approval-digest-input",
      "approval-assertion-input",
      "approval-expiry-input"
    ];
    for (var i = 0; i < approvalInputs.length; i += 1) {
      el(approvalInputs[i]).addEventListener("input", updateApprovalPreview);
    }
    el("approval-approve-btn").addEventListener("click", function () {
      decideApproval("approve");
    });
    el("approval-deny-btn").addEventListener("click", function () {
      decideApproval("deny");
    });

    el("events-form").addEventListener("submit", fetchEventsStream);
    el("events-disconnect-btn").addEventListener("click", function () {
      if (state.streamController) {
        state.streamController.abort();
      }
    });
    el("events-clear-btn").addEventListener("click", clearEventsTable);
    el("snapshot-refresh-btn").addEventListener("click", refreshHealth);

    state.staleTimer = window.setInterval(updateFreshnessDisplay, 5000);
    updateWriteControls();
    updateApprovalPreview();
  }

  init();
})();
