"use strict";

const SESSION_TOKEN_KEY = "aegis_token";
const LOCAL_KEYS = ["apiBase", "orgId", "orgName", "userName"];

const state = {
  apiBase: "http://localhost:8000",
  token: null,
  orgId: null,
  orgName: null,
  userName: null,
  tabId: null,
  suggestions: [],
};

const connectView = document.getElementById("connect-view");
const mainView = document.getElementById("main-view");
const connectForm = document.getElementById("connect-form");
const apiBaseInput = document.getElementById("api-base");
const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const organizationSelect = document.getElementById("organization");
const organizationLabel = document.getElementById("organization-label");
const connectButton = document.getElementById("connect");
const connectStatus = document.getElementById("connect-status");
const statusLine = document.getElementById("status");
const resultBox = document.getElementById("result");
const fieldsBox = document.getElementById("fields");
const fieldCount = document.getElementById("field-count");
const fillButton = document.getElementById("fill");
const toggleAllButton = document.getElementById("toggle-all");
const signOutButton = document.getElementById("sign-out");
const sessionLabel = document.getElementById("session-label");
const conversationInput = document.getElementById("conversation-id");

function setStatus(target, message, kind) {
  target.textContent = message || "";
  target.className = `status${kind ? ` ${kind}` : ""}`;
}

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function normaliseApiBase(value) {
  const trimmed = String(value || "").trim().replace(/\/+$/, "");
  const url = new URL(trimmed);
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error("API base must be an http(s) URL.");
  }
  return url.origin + (url.pathname === "/" ? "" : url.pathname.replace(/\/+$/, ""));
}

async function requestHostPermission(apiBase) {
  // Called directly from the submit gesture: request() also resolves true when
  // the origin was already granted, so a separate contains() check is not
  // needed (and would consume the user gesture).
  const origin = new URL(apiBase).origin;
  return chrome.permissions.request({ origins: [`${origin}/*`] });
}

async function getToken() {
  if (state.token) return state.token;
  const stored = await chrome.storage.session.get(SESSION_TOKEN_KEY);
  state.token = stored[SESSION_TOKEN_KEY] || null;
  return state.token;
}

async function clearSession() {
  state.token = null;
  state.orgId = null;
  state.orgName = null;
  state.userName = null;
  await chrome.storage.session.remove(SESSION_TOKEN_KEY);
  await chrome.storage.local.remove(["orgId", "orgName", "userName"]);
}

async function apiFetch(path, options = {}) {
  const token = await getToken();
  if (!token) throw new Error("Not signed in.");
  const response = await fetch(`${state.apiBase}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
      Authorization: `Bearer ${token}`,
    },
  });
  if (response.status === 401) {
    await clearSession();
    showConnectView();
    throw new Error("Session expired. Sign in again.");
  }
  let payload = null;
  const text = await response.text();
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }
  if (!response.ok) {
    const message = payload?.error?.message || `Request failed (${response.status}).`;
    throw new Error(message);
  }
  return payload;
}

function showConnectView() {
  mainView.hidden = true;
  connectView.hidden = false;
  signOutButton.hidden = true;
  setStatus(connectStatus, "", "");
}

function showMainView() {
  connectView.hidden = true;
  mainView.hidden = false;
  signOutButton.hidden = false;
  sessionLabel.textContent = [state.userName, state.orgName].filter(Boolean).join(" · ");
}

async function connect(event) {
  event.preventDefault();
  connectButton.disabled = true;
  setStatus(connectStatus, "Signing in...", "");

  try {
    const apiBase = normaliseApiBase(apiBaseInput.value);
    const granted = await requestHostPermission(apiBase);
    if (!granted) throw new Error("Permission to reach the API was denied.");

    const response = await fetch(`${apiBase}/api/v1/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: emailInput.value.trim(),
        password: passwordInput.value,
      }),
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(payload?.error?.message || "Sign in failed.");
    }

    const organizations = payload.organizations || [];
    if (organizations.length === 0) {
      throw new Error("This account has no organization membership.");
    }

    state.apiBase = apiBase;
    state.token = payload.access_token;
    state.userName = payload.user?.full_name || payload.user?.email || null;
    state.orgId = organizations[0].id;
    state.orgName = organizations[0].name;

    organizationSelect.replaceChildren();
    for (const organization of organizations) {
      const option = document.createElement("option");
      option.value = organization.id;
      option.textContent = organization.name;
      organizationSelect.append(option);
    }
    organizationSelect.value = state.orgId;
    const multiple = organizations.length > 1;
    organizationSelect.hidden = !multiple;
    organizationLabel.hidden = !multiple;

    await chrome.storage.session.set({ [SESSION_TOKEN_KEY]: state.token });
    await chrome.storage.local.set({
      apiBase: state.apiBase,
      orgId: state.orgId,
      orgName: state.orgName,
      userName: state.userName,
    });

    passwordInput.value = "";
    setStatus(connectStatus, "", "");
    showMainView();
  } catch (error) {
    setStatus(connectStatus, error.message || "Sign in failed.", "error");
  } finally {
    connectButton.disabled = false;
  }
}

async function scanPage() {
  const button = document.getElementById("scan");
  button.disabled = true;
  resultBox.hidden = true;
  setStatus(statusLine, "Scanning the active tab...", "");

  try {
    if (!state.orgId) throw new Error("No organization selected.");
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.id) throw new Error("No active tab.");
    if (!/^https?:/i.test(tab.url || "")) {
      throw new Error("Open a regular web page first (chrome:// pages cannot be filled).");
    }

    const injection = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: collectFormFields,
    });
    const scanned = injection?.[0]?.result;
    if (!scanned || !scanned.fields?.length) {
      throw new Error("No fillable fields were found on this page.");
    }

    state.tabId = tab.id;
    setStatus(
      statusLine,
      `Found ${scanned.fields.length} field(s) on ${scanned.domain}. Asking AegisSupport...`,
      ""
    );

    const conversationId = conversationInput.value.trim();
    const payload = await apiFetch(
      `/api/v1/organizations/${state.orgId}/autofill/suggest`,
      {
        method: "POST",
        body: JSON.stringify({
          domain: scanned.domain,
          page_url: scanned.pageUrl,
          fields: scanned.fields,
          ...(conversationId ? { conversation_id: conversationId } : {}),
        }),
      }
    );

    renderSuggestions(payload, scanned.domain);
  } catch (error) {
    setStatus(statusLine, error.message || "Scan failed.", "error");
  } finally {
    button.disabled = false;
  }
}

function renderSuggestions(payload, domain) {
  state.suggestions = payload.suggestions || [];
  fieldsBox.replaceChildren();
  resultBox.hidden = false;

  if (state.suggestions.length === 0) {
    fillButton.disabled = true;
    fieldCount.textContent = `0 suggestions · ${domain}`;
    const empty = make(
      "p",
      "hint",
      payload.unmapped?.length
        ? "No safe field matched. Create a form profile for this domain to map fields explicitly."
        : "This page has no fields AegisSupport can fill safely."
    );
    fieldsBox.append(empty);
    setStatus(statusLine, "", "");
    return;
  }

  for (const suggestion of state.suggestions) {
    const row = make("div", "field");
    const head = make("div", "field-head");

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = true;
    checkbox.setAttribute("aria-label", `Fill ${suggestion.key}`);

    const keyLabel = make("span", "field-key", suggestion.key);
    const source = make(
      "span",
      "field-source",
      `${suggestion.source} · ${Math.round(suggestion.confidence * 100)}%`
    );
    head.append(checkbox, keyLabel, source);

    const valueInput = document.createElement("input");
    valueInput.type = "text";
    valueInput.value = suggestion.value;
    valueInput.dataset.key = suggestion.key;

    checkbox.addEventListener("change", () => {
      valueInput.disabled = !checkbox.checked;
      row.classList.toggle("off", !checkbox.checked);
    });

    row.append(head, valueInput);
    fieldsBox.append(row);
  }

  const unmapped = payload.unmapped?.length || 0;
  fieldCount.textContent = `${state.suggestions.length} suggestion(s) · ${domain}${
    unmapped ? ` · ${unmapped} unmapped` : ""
  }`;
  fillButton.disabled = false;
  setStatus(statusLine, "", "");
}

async function fillSelected() {
  if (!state.tabId) {
    setStatus(statusLine, "Scan the page first.", "warn");
    return;
  }

  const values = [];
  for (const row of fieldsBox.querySelectorAll(".field")) {
    const checkbox = row.querySelector('input[type="checkbox"]');
    const input = row.querySelector('input[type="text"]');
    if (!checkbox?.checked || !input) continue;
    if (!input.value) continue;
    values.push({ key: input.dataset.key, value: input.value });
  }

  if (values.length === 0) {
    setStatus(statusLine, "Select at least one field with a value.", "warn");
    return;
  }

  fillButton.disabled = true;
  try {
    const injection = await chrome.scripting.executeScript({
      target: { tabId: state.tabId },
      func: fillFormFields,
      args: [values],
    });
    const result = injection?.[0]?.result || { filled: 0, missing: [] };
    const kind = result.missing?.length ? "warn" : "ok";
    const suffix = result.missing?.length
      ? ` ${result.missing.length} field(s) no longer matched; rescan.`
      : "";
    setStatus(statusLine, `Filled ${result.filled} field(s).${suffix}`, kind);
  } catch (error) {
    setStatus(statusLine, error.message || "Fill failed.", "error");
  } finally {
    fillButton.disabled = false;
  }
}

function toggleAll() {
  const boxes = [...fieldsBox.querySelectorAll('input[type="checkbox"]')];
  if (boxes.length === 0) return;
  const next = !boxes.every((box) => box.checked);
  for (const box of boxes) {
    if (box.checked !== next) box.click();
  }
}

async function init() {
  const local = await chrome.storage.local.get(LOCAL_KEYS);
  if (local.apiBase) {
    state.apiBase = local.apiBase;
    apiBaseInput.value = local.apiBase;
  }
  if (local.orgId) {
    state.orgId = local.orgId;
    state.orgName = local.orgName || null;
    state.userName = local.userName || null;
  }
  const token = await getToken();
  if (token && state.orgId) {
    showMainView();
  } else {
    showConnectView();
  }
}

connectForm.addEventListener("submit", connect);
document.getElementById("scan").addEventListener("click", scanPage);
fillButton.addEventListener("click", fillSelected);
toggleAllButton.addEventListener("click", toggleAll);
signOutButton.addEventListener("click", async () => {
  await clearSession();
  showConnectView();
});
organizationSelect.addEventListener("change", () => {
  state.orgId = organizationSelect.value;
  const option = organizationSelect.selectedOptions[0];
  state.orgName = option ? option.textContent : null;
  chrome.storage.local.set({ orgId: state.orgId, orgName: state.orgName });
  sessionLabel.textContent = [state.userName, state.orgName].filter(Boolean).join(" · ");
});

init().catch((error) => setStatus(connectStatus, error.message, "error"));

// ---------------------------------------------------------------------------
// Injected page functions. Chrome serialises these, so they must not reference
// anything from this file's scope.
// ---------------------------------------------------------------------------

function collectFormFields() {
  const SELECTOR =
    'input, textarea, select, [contenteditable="true"], [contenteditable=""]';
  const BLOCKED_TYPES = new Set([
    "password",
    "hidden",
    "file",
    "submit",
    "button",
    "reset",
    "image",
    "checkbox",
    "radio",
  ]);

  const clean = (value) =>
    String(value || "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 250);

  const labelFor = (element) => {
    if (element.labels && element.labels.length > 0) {
      return clean(element.labels[0].innerText);
    }
    const labelledBy = element.getAttribute("aria-labelledby");
    if (labelledBy) {
      const text = labelledBy
        .split(/\s+/)
        .map((id) => document.getElementById(id)?.innerText || "")
        .join(" ");
      if (clean(text)) return clean(text);
    }
    const aria = element.getAttribute("aria-label");
    if (clean(aria)) return clean(aria);
    const wrapper = element.closest("label");
    return wrapper ? clean(wrapper.innerText) : "";
  };

  const elements = [...document.querySelectorAll(SELECTOR)].filter((element) => {
    const tag = element.tagName.toLowerCase();
    const type = (element.getAttribute("type") || "").toLowerCase();
    if (tag === "input" && BLOCKED_TYPES.has(type)) return false;
    if (element.disabled || element.readOnly) return false;
    if (element.closest('[aria-hidden="true"]')) return false;
    const rect = element.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  });

  const seen = new Map();
  const fields = elements.map((element, index) => {
    const tag = element.tagName.toLowerCase();
    const autocomplete = (element.getAttribute("autocomplete") || "").toLowerCase();
    const label = labelFor(element);
    const candidates = [
      autocomplete && autocomplete !== "on" && autocomplete !== "off" ? autocomplete : "",
      element.getAttribute("name") || "",
      element.id || "",
      element.getAttribute("aria-label") || "",
      label,
      element.getAttribute("placeholder") || "",
    ];
    const base = candidates.map(clean).find(Boolean) || `field_${index}`;
    const count = (seen.get(base) || 0) + 1;
    seen.set(base, count);
    const key = count === 1 ? base : `${base}__${count}`;

    const fieldType =
      tag === "select" ? "select" : element.isContentEditable ? "textarea" : element.type || "text";

    return {
      key,
      name: element.getAttribute("name") || null,
      field_id: element.id || null,
      label: label || null,
      placeholder: element.getAttribute("placeholder") || null,
      field_type: fieldType,
      autocomplete: autocomplete || null,
      tag,
      options:
        tag === "select"
          ? [...element.options].slice(0, 50).map((option) => clean(option.value || option.textContent))
          : [],
      contenteditable: element.isContentEditable,
    };
  });

  return {
    pageUrl: `${location.origin}${location.pathname}`,
    domain: location.hostname,
    fields,
  };
}

function fillFormFields(values) {
  const SELECTOR =
    'input, textarea, select, [contenteditable="true"], [contenteditable=""]';
  const BLOCKED_TYPES = new Set([
    "password",
    "hidden",
    "file",
    "submit",
    "button",
    "reset",
    "image",
    "checkbox",
    "radio",
  ]);

  const clean = (value) =>
    String(value || "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 250);

  const labelFor = (element) => {
    if (element.labels && element.labels.length > 0) {
      return clean(element.labels[0].innerText);
    }
    const labelledBy = element.getAttribute("aria-labelledby");
    if (labelledBy) {
      const text = labelledBy
        .split(/\s+/)
        .map((id) => document.getElementById(id)?.innerText || "")
        .join(" ");
      if (clean(text)) return clean(text);
    }
    const aria = element.getAttribute("aria-label");
    if (clean(aria)) return clean(aria);
    const wrapper = element.closest("label");
    return wrapper ? clean(wrapper.innerText) : "";
  };

  const elements = [...document.querySelectorAll(SELECTOR)].filter((element) => {
    const tag = element.tagName.toLowerCase();
    const type = (element.getAttribute("type") || "").toLowerCase();
    if (tag === "input" && BLOCKED_TYPES.has(type)) return false;
    if (element.disabled || element.readOnly) return false;
    if (element.closest('[aria-hidden="true"]')) return false;
    const rect = element.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  });

  const byKey = new Map();
  for (const item of Array.isArray(values) ? values : []) {
    if (item && typeof item.key === "string") byKey.set(item.key, String(item.value ?? ""));
  }

  const seen = new Map();
  let filled = 0;
  const missing = [];

  elements.forEach((element, index) => {
    const tag = element.tagName.toLowerCase();
    const autocomplete = (element.getAttribute("autocomplete") || "").toLowerCase();
    const label = labelFor(element);
    const candidates = [
      autocomplete && autocomplete !== "on" && autocomplete !== "off" ? autocomplete : "",
      element.getAttribute("name") || "",
      element.id || "",
      element.getAttribute("aria-label") || "",
      label,
      element.getAttribute("placeholder") || "",
    ];
    const base = candidates.map(clean).find(Boolean) || `field_${index}`;
    const count = (seen.get(base) || 0) + 1;
    seen.set(base, count);
    const key = count === 1 ? base : `${base}__${count}`;

    if (!byKey.has(key)) return;
    const value = byKey.get(key);
    if (!value) return;

    if (tag === "select") {
      const option = [...element.options].find(
        (candidate) =>
          candidate.value.toLowerCase() === value.toLowerCase() ||
          clean(candidate.textContent).toLowerCase() === value.toLowerCase()
      );
      if (!option) {
        missing.push(key);
        return;
      }
      element.value = option.value;
      element.dispatchEvent(new Event("input", { bubbles: true }));
      element.dispatchEvent(new Event("change", { bubbles: true }));
      filled += 1;
      return;
    }

    if (element.isContentEditable) {
      element.focus();
      element.textContent = value;
      element.dispatchEvent(new Event("input", { bubbles: true }));
      element.blur();
      filled += 1;
      return;
    }

    const prototype =
      tag === "textarea" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
    const descriptor = Object.getOwnPropertyDescriptor(prototype, "value");
    if (descriptor && descriptor.set) {
      descriptor.set.call(element, value);
    } else {
      element.value = value;
    }
    element.dispatchEvent(new Event("input", { bubbles: true }));
    element.dispatchEvent(new Event("change", { bubbles: true }));
    element.dispatchEvent(new Event("blur", { bubbles: true }));
    filled += 1;
  });

  return { filled, missing };
}
