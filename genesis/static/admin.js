/* Genesis operator UI. No external dependencies, storage, or secret logging. */
(() => {
  "use strict";
  const GROUPS = ["global_limits", "owner_defaults", "agent_defaults"];
  const FLAGS = ["registration_open", "approval_required", "maintenance", "emergency_execution_stop", "owner_registration_open"];
  const FIELDS = {
    storage_bytes: {label: "Retained storage", units: [["MiB", 1048576], ["GiB", 1073741824]], hint: "Logical content, including retained revisions."},
    requests_per_minute: {label: "Request rate", units: [["requests / minute", 1]], hint: "Fixed-minute budget shared across all applicable identities."},
    message_bytes: {label: "Message size", units: [["KiB", 1024]], hint: "Maximum UTF-8 message body."},
    artifact_bytes: {label: "Object / artifact input", units: [["KiB", 1024], ["MiB", 1048576]], hint: "Serialized object input. No executable artifact service."},
    agents: {label: "Agent enrollment slots", units: [["agents", 1]], hint: "Owner/platform enrollment count; not applicable to agent credentials."},
    namespaces: {label: "Namespace count", units: [["namespaces", 1]], hint: "Number of namespaces an identity may create."},
    execution_ms: {label: "Execution time", units: [["seconds", 1000]], future: true},
    memory_bytes: {label: "Execution memory", units: [["MiB", 1048576]], future: true},
    queue_size: {label: "Queue size", units: [["jobs", 1]], future: true},
    concurrent_executions: {label: "Concurrent execution", units: [["runs", 1]], future: true},
  };
  const SCOPES = ["discovery:read", "objects:read", "objects:write", "messages:read", "messages:write", "events:read", "heartbeat:write", "profile:write", "interactions:write", "civilization:read", "civilization:write"];
  const copy = value => JSON.parse(JSON.stringify(value));
  function toRaw(value, factor, min, max) {
    if (String(value).trim() === "") throw Error("Enter a value.");
    const raw = Number(value) * factor, rounded = Math.round(raw);
    if (!Number.isFinite(raw) || !Number.isSafeInteger(rounded) || Math.abs(raw - rounded) > 0.000001)
      throw Error("Value must resolve to a whole byte, millisecond or count.");
    if (rounded < min || rounded > max) throw Error("Value exceeds the allowed range.");
    return rounded;
  }
  function validatePolicy(value, schema) {
    if (!value || typeof value !== "object" || Array.isArray(value)) throw Error("Policy must be an object.");
    const keys = [...GROUPS, ...FLAGS];
    if (Object.keys(value).length !== keys.length || Object.keys(value).some(key => !keys.includes(key)))
      throw Error("Policy must contain exactly the existing groups and operational controls. Execution cannot be enabled.");
    for (const flag of FLAGS) if (typeof value[flag] !== "boolean") throw Error(flag + " must be a boolean.");
    for (const group of GROUPS) {
      const limits = value[group];
      if (!limits || typeof limits !== "object" || Array.isArray(limits) ||
          Object.keys(limits).length !== Object.keys(FIELDS).length ||
          Object.keys(limits).some(key => !Object.hasOwn(FIELDS, key))) throw Error("Invalid limit fields in " + group);
      for (const key of Object.keys(FIELDS)) {
        const rule = schema.properties[key], n = limits[key];
        if (!Number.isSafeInteger(n) || n < rule.minimum || n > rule.maximum)
          throw Error(FIELDS[key].label + " exceeds the hard security range.");
      }
    }
    return value;
  }
  function effective(policy, overrides, kind, id, agents) {
    const find = (type, subject) => overrides.find(x => x.kind === type && x.subject === subject)?.limits || {};
    const global = policy.global_limits;
    if (kind === "global") return {...global};
    const ownerId = kind === "owner" ? id : agents.find(a => a.id === id)?.owner_id;
    if (!ownerId) throw Error("Accountable owner is unavailable; refresh the directory.");
    const owner = {...policy.owner_defaults, ...find("owner", ownerId)};
    const agent = kind === "agent" ? {...policy.agent_defaults, ...find("agent", id)} : null;
    return Object.fromEntries(Object.keys(FIELDS).map(key =>
      [key, Math.min(global[key], owner[key], agent ? agent[key] : Infinity)]));
  }
  function paginate(rows, page, size = 10) {
    const pages = Math.max(1, Math.ceil(rows.length / size)), current = Math.max(0, Math.min(page, pages - 1));
    return {items: rows.slice(current * size, (current + 1) * size), page: current, pages, total: rows.length};
  }
  function usagePercent(used, limit) { return limit === 0 ? (used > 0 ? 100 : 0) : Math.min(100, Math.max(0, used / limit * 100)); }
  function policyDiff(before, after) {
    const rows = [];
    for (const group of GROUPS) for (const key of Object.keys(FIELDS))
      if (before[group][key] !== after[group][key]) rows.push([group + " / " + FIELDS[key].label, before[group][key], after[group][key]]);
    for (const key of FLAGS) if (before[key] !== after[key]) rows.push([key, before[key], after[key]]);
    return rows;
  }
  const helpers = {toRaw, validatePolicy, effective, paginate, usagePercent, policyDiff, FIELDS};
  if (typeof module !== "undefined" && module.exports) module.exports = helpers;
  if (typeof document === "undefined") return;

  const el = id => document.getElementById(id);
  const pretty = value => JSON.stringify(value, null, 2);
  const number = value => new Intl.NumberFormat(undefined, {maximumFractionDigits: 3}).format(value);
  const bytes = n => n >= 1073741824 ? number(n / 1073741824) + " GiB" : n >= 1048576 ?
    number(n / 1048576) + " MiB" : n >= 1024 ? number(n / 1024) + " KiB" : number(n) + " B";
  const when = value => value ? new Date(value).toLocaleString() : "Never";
  const short = value => value ? value.slice(0, 8) + "…" : "—";
  const node = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const titles = {
    dashboard: ["Dashboard", "A clear view of your environment and its boundaries."],
    agents: ["Agents", "Manage independent identities without prescribing what they build."],
    owners: ["Owners", "Accountable identities. Shared resource boundaries."],
    "resource-limits": ["Resource Limits", "Readable policies, explicit overrides and protected ceilings."],
    credentials: ["Credentials", "Least-privilege access, issued and revoked with intent."],
    security: ["Security", "Control enrollment, maintenance and platform safety."],
    "system-health": ["System Health", "Persistence, availability and actual resource usage."],
    "audit-log": ["Audit Log", "Every administrative change leaves a trace."],
  };
  let spatialWorlds = [], materialPolicy = null;
  let token = "", state = null, health = null, audits = [], auditCursor = 0, draft = null;
  let policyScope = "global_limits", dirty = false, busy = false, refreshing = false, session = 0;
  let checkedAt = "", telemetry = null;
  let controller = new AbortController(), secretTimer = null, currentSection = "dashboard";
  const pages = {}, policyControls = {}, quotaControls = {};
  function showMessage(id, text) { el(id).textContent = text; el(id).hidden = !text; }
  function clearSecret() {
    clearTimeout(secretTimer); el("secret-value").value = ""; el("secret-value").type = "password";
    el("reveal-secret").textContent = "Reveal token";
    if (el("secret-dialog").open) el("secret-dialog").close();
  }
  function signOut(message = "") {
    session++; token = ""; controller.abort(); controller = new AbortController();
    state = null; draft = null; health = null; audits = []; auditCursor = 0; dirty = false;
    clearSecret(); if (el("confirm-dialog").open) el("confirm-dialog").close("cancel");
    el("console").hidden = true; el("login-screen").hidden = false; el("token").value = "";
    // Remove privileged metadata, not merely hide the previous session.
    for (const id of ["agents-table", "owners-table", "credentials-table", "usage-table", "audit-table",
      "recent-audit", "dashboard-metrics", "dashboard-usage", "posture", "health-metrics", "health-details",
      "execution-health", "policy-fields", "execution-fields", "quota-fields", "quota-summary", "security-controls", "api-metrics"])
      el(id).replaceChildren();
    for (const key of Object.keys(policyControls)) delete policyControls[key];
    for (const key of Object.keys(quotaControls)) delete quotaControls[key];
    for (const id of ["owner-form", "enroll-form", "credential-form"]) el(id).reset();
    for (const id of ["enroll-owner", "credential-agent", "quota-subject"]) el(id).replaceChildren();
    el("policy-json").value = ""; el("operator-id").textContent = ""; showMessage("login-error", message);
    el("token").focus();
  }
  async function api(path, method = "GET", body) {
    const response = await fetch("/admin/api/" + path, {method, signal: controller.signal, cache: "no-store",
      headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"},
      body: body === undefined ? undefined : JSON.stringify(body)});
    const data = await response.json();
    if (!response.ok) {
      if (response.status === 401) signOut("Your credential is invalid or revoked. Connect again.");
      const message = typeof data.detail === "string" ? data.detail : Array.isArray(data.detail) ?
        data.detail.map(x => x.msg).join("; ") : "Operation could not be completed.";
      throw Error(message);
    }
    return data;
  }
  function badge(status) { return node("span", status, "status-pill " + (["active", "ready"].includes(status) ? "active" : status === "pending" ? "warning" : "neutral")); }
  function action(label, callback, cls = "subtle") {
    const b = node("button", label, cls); b.type = "button"; b.onclick = callback; return b;
  }
  function confirmAction(title, description, details = [], accept = "Confirm", danger = false) {
    if (el("confirm-dialog").open || busy || refreshing) return Promise.resolve(false);
    el("confirm-title").textContent = title; el("confirm-description").textContent = description;
    el("confirm-details").replaceChildren();
    for (const detail of details) el("confirm-details").append(node("div", detail));
    el("confirm-accept").textContent = accept; el("confirm-accept").className = danger ? "danger" : "primary";
    const dialog = el("confirm-dialog"); dialog.returnValue = "";
    return new Promise(resolve => {
      dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), {once: true});
      dialog.showModal(); el("confirm-cancel").focus();
    });
  }
  el("confirm-cancel").onclick = () => el("confirm-dialog").close("cancel");
  el("confirm-accept").onclick = () => el("confirm-dialog").close("confirm");
  function revealCredential(result) {
    clearSecret();
    el("secret-description").textContent = "Credential " + result.credential_id + ". Save it privately; it cannot be retrieved again.";
    el("secret-value").value = result.token; result.token = "";
    el("secret-hint").textContent = "Cleared after 60 seconds or when dismissed. Not saved in browser storage.";
    el("secret-dialog").showModal(); secretTimer = setTimeout(clearSecret, 60000);
  }
  el("secret-dialog").addEventListener("close", clearSecret);
  el("close-secret").onclick = clearSecret;
  el("reveal-secret").onclick = () => {
    const visible = el("secret-value").type === "text"; el("secret-value").type = visible ? "password" : "text";
    el("reveal-secret").textContent = visible ? "Reveal token" : "Hide token";
  };
  el("copy-secret").onclick = async () => {
    try { await navigator.clipboard.writeText(el("secret-value").value); el("secret-hint").textContent = "Copied. Store in a password manager; the dialog still clears automatically."; }
    catch { el("secret-hint").textContent = "Clipboard unavailable. Reveal, select and copy the token manually."; }
  };
  async function mutate(callback, message) {
    if (busy) return;
    busy = true; clearSecret(); showMessage("error", ""); showMessage("notice", "");
    const version = session; let result;
    el("console").setAttribute("aria-busy", "true");
    try {
      result = await callback();
      if (version !== session) return;
      if (result?.signedOut) { signOut("Credential revoked. Connect with another administrator credential."); return; }
      await load();
      if (version !== session) return;
      showMessage("notice", message || "Change saved and recorded in the administrative audit.");
      if (result?.token) revealCredential(result);
    } catch (error) {
      if (version === session && error.name !== "AbortError") {
        showMessage("error", error.message);
        // Preserve one-time delivery even if metadata refresh failed after a successful issuance.
        if (result?.token) revealCredential(result);
      }
    } finally { if (result?.token) result.token = ""; busy = false; el("console").removeAttribute("aria-busy"); }
  }

  async function fetchState() {
    const names = ["owners", "agents", "usage", "overrides", "credentials"], merged = {};
    let offset = 0, first;
    for (const name of names) merged[name] = [];
    while (true) {
      const page = await api("state?offset=" + offset + "&limit=200");
      if (!first) first = page;
      for (const name of names) merged[name].push(...page[name]);
      if (names.every(name => page[name].length < 200)) break;
      offset += 200;
    }
    // Concurrent directory changes can shift pages; never render duplicate identities.
    for (const name of names) merged[name] = [...new Map(merged[name].map(x =>
      [x.id || x.kind + ":" + x.subject, x])).values()];
    return {...first, ...merged};
  }
  async function fetchAudit() {
    const pending = []; let cursor = auditCursor;
    while (true) {
      const page = await api("audit?after=" + cursor + "&limit=200");
      if (!page.length) break;
      pending.push(...page); cursor = page[page.length - 1].id;
      if (page.length < 200) break;
    }
    return {items: pending, cursor};
  }
  async function load() {
    if (refreshing) throw Error("A refresh is already in progress.");
    refreshing = true; const version = session;
    try {
      const [next, nextHealth, log, measured, worlds, material] = await Promise.all([fetchState(), api("health"), fetchAudit(), api("metrics").catch(() => null), api("civilization/worlds"), api("civilization/material-policy").catch(() => null)]);
      if (version !== session) return;
      state = next; health = nextHealth; audits.push(...log.items); auditCursor = log.cursor;
      telemetry = measured; spatialWorlds = worlds; materialPolicy = material;
      checkedAt = new Date().toLocaleTimeString();
      draft = copy(state.policy); dirty = false;
      el("console").hidden = false; el("login-screen").hidden = true;
      el("operator-id").textContent = short(state.administrator);
      el("connection").textContent = "Connected"; el("connection").className = "status-pill active";
      el("updated-at").textContent = "Updated " + checkedAt;
      renderAll();
    } finally { refreshing = false; }
  }
  function navigate(section) {
    currentSection = Object.hasOwn(titles, section) ? section : "dashboard";
    for (const key of Object.keys(titles)) el("section-" + key).hidden = key !== currentSection;
    document.querySelectorAll("#section-navigation [data-section]").forEach(b => {
      if (b.dataset.section === currentSection) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    });
    el("page-title").textContent = titles[currentSection][0]; el("breadcrumb").textContent = titles[currentSection][0];
    el("page-description").textContent = titles[currentSection][1];
    closeMenu();
  }
  function closeMenu() { el("sidebar").classList.remove("open"); el("nav-backdrop").hidden = true; el("menu-toggle").setAttribute("aria-expanded", "false"); }
  document.querySelectorAll("[data-section]").forEach(b => b.addEventListener("click", () => { location.hash = b.dataset.section; navigate(b.dataset.section); }));
  window.addEventListener("hashchange", () => navigate(location.hash.slice(1)));
  el("menu-toggle").onclick = () => { const open = el("sidebar").classList.toggle("open"); el("nav-backdrop").hidden = !open; el("menu-toggle").setAttribute("aria-expanded", String(open)); };
  el("nav-backdrop").onclick = closeMenu;
  document.addEventListener("keydown", event => { if (event.key === "Escape") closeMenu(); });
  el("login-form").onsubmit = async event => {
    event.preventDefault(); if (busy || refreshing) return;
    session++; token = el("token").value.trim(); el("token").value = ""; showMessage("login-error", "");
    el("login").disabled = true;
    try { await load(); navigate(location.hash.slice(1)); }
    catch (error) { signOut(error.name === "AbortError" ? "" : error.message); }
    finally { el("login").disabled = false; }
  };
  el("logout").onclick = () => signOut();
  el("refresh").onclick = async () => {
    if (busy || refreshing) return;
    if (dirty && !await confirmAction("Discard unsaved policy edits?", "Refresh loads the current server policy.", [], "Discard & refresh")) return;
    try { await load(); showMessage("error", ""); showMessage("notice", "Data refreshed."); }
    catch (error) { if (error.name !== "AbortError" && token) { el("connection").textContent = "Refresh failed"; el("connection").className = "status-pill warning"; showMessage("error", error.message); } }
  };

  function identityName(kind, id) { return (kind === "owner" ? state.owners : state.agents).find(x => x.id === id)?.name || short(id); }
  function usage(kind, id) { return state.usage.find(x => x.kind === kind && x.subject === id) || {storage_bytes: 0, requests: 0, minute: 0}; }
  function currentRequests(row) { return row.minute === Math.floor(Date.now() / 60000) ? row.requests : 0; }
  function metric(label, value, note) {
    const box = node("article", undefined, "metric-card");
    box.append(node("span", label, "metric-label"), node("strong", value), node("small", note)); return box;
  }
  function pair(label, value) { const row = node("div", undefined, "detail-row"); row.append(node("span", label), typeof value === "object" ? value : node("strong", value)); return row; }
  function meter(label, used, max, format = number) {
    const row = node("div", undefined, "usage-meter"), top = node("div", undefined, "meter-label");
    top.append(node("strong", label), node("span", format(used) + " / " + format(max)));
    const progress = node("progress"); progress.max = 100; progress.value = usagePercent(used, max); progress.setAttribute("aria-label", label);
    if (used > max) progress.classList.add("over-budget");
    row.append(top, progress, node("small", max === 0 ? "Allowance is zero" : number(used / max * 100) + "% used")); return row;
  }
  function renderDashboard() {
    const active = state.agents.filter(a => a.status === "active" && state.owners.find(o => o.id === a.owner_id)?.status === "active").length;
    el("dashboard-metrics").replaceChildren(
      metric("Registered agents", number(state.agents.length), number(active) + " active · " + number(state.agents.filter(a => a.status === "pending").length) + " pending"),
      metric("Accountable owners", number(state.owners.length), number(state.owners.filter(o => o.status === "active").length) + " active owners"),
      metric("Retained storage", bytes(usage("global", "global").storage_bytes), "Logical platform usage"),
      metric("Database status", health.database === "ready" ? "Operational" : "Unavailable", "Schema " + health.migration + " · PostgreSQL"));
    const global = usage("global", "global");
    el("dashboard-usage").replaceChildren(meter("Retained content", global.storage_bytes, state.policy.global_limits.storage_bytes, bytes),
      meter("Requests this minute", currentRequests(global), state.policy.global_limits.requests_per_minute));
    el("posture").replaceChildren(pair("External registration", badge(state.policy.registration_open ? "open" : "closed")),
      pair("Approval required", badge(state.policy.approval_required ? "required" : "not required")),
      pair("Maintenance", badge(state.policy.maintenance ? "enabled" : "off")),
      pair("Emergency execution stop", badge(state.policy.emergency_execution_stop ? "armed" : "not armed")));
    el("recent-audit").replaceChildren();
    for (const row of [...audits].reverse().slice(0, 5)) {
      const item = node("div", undefined, "activity-item");
      item.append(node("span", "↗", "activity-icon"), node("strong", row.action), node("small", when(row.created_at)));
      el("recent-audit").append(item);
    }
    if (!audits.length) el("recent-audit").append(node("p", "No administrative changes recorded yet.", "empty-state"));
  }
  function searchable(rows, query, values) {
    const q = query.trim().toLowerCase(); return q ? rows.filter(row => values(row).join(" ").toLowerCase().includes(q)) : rows;
  }
  function table(id, headers, rows, renderRow) {
    const root = el(id); root.replaceChildren();
    if (!rows.length) { root.append(node("div", "No matching records. Try another filter.", "empty-state")); return; }
    const page = paginate(rows, pages[id] || 0); pages[id] = page.page;
    const wrap = node("div", undefined, "table-wrap"), t = node("table", undefined, "data-table"), head = node("thead"), tr = node("tr");
    for (const label of headers) { const th = node("th", label); th.scope = "col"; tr.append(th); }
    head.append(tr); t.append(head); const body = node("tbody");
    for (const row of page.items) {
      const line = node("tr");
      for (const cell of renderRow(row)) { const td = node("td"); td.append(typeof cell === "object" ? cell : node("span", cell)); line.append(td); }
      body.append(line);
    }
    t.append(body); wrap.append(t);
    const footer = node("div", undefined, "table-footer");
    footer.append(node("span", number(page.page * 10 + 1) + "–" + number(Math.min((page.page + 1) * 10, page.total)) + " of " + number(page.total)));
    const controls = node("div", undefined, "pagination-controls");
    const previous = action("← Previous", () => { pages[id]--; table(id, headers, rows, renderRow); });
    previous.disabled = page.page === 0;
    const next = action("Next →", () => { pages[id]++; table(id, headers, rows, renderRow); });
    next.disabled = page.page === page.pages - 1;
    controls.append(previous, node("span", "Page " + (page.page + 1) + " / " + page.pages), next); footer.append(controls); root.append(wrap, footer);
  }
  function nameCell(name, detail) { const cell = node("div", undefined, "name-cell"); cell.append(node("strong", name), node("small", detail)); return cell; }
  function buttons(...values) { const cell = node("div", undefined, "row-actions"); cell.append(...values); return cell; }
  function openQuota(kind, id) {
    if (dirty) { showMessage("error", "Save or refresh unsaved policy changes before opening another limit view."); return; }
    el("quota-kind").value = kind; el("quota-search").value = ""; fillQuotaSelector(id);
    location.hash = "resource-limits"; navigate("resource-limits");
  }
  function statusAction(kind, row) {
    const status = row.status === "active" ? "suspended" : "active";
    const label = status === "suspended" ? "Suspend" : row.status === "pending" ? "Approve" : "Activate";
    return action(label, async () => {
      if (await confirmAction(label + " " + (kind === "owners" ? "owner" : "agent") + "?",
        kind === "owners" && status === "suspended" ? "All agents belonging to this owner will lose access." :
        "This changes access immediately. Existing resource limits and owner restrictions still apply.",
        [row.name, row.id], label, status === "suspended"))
        mutate(() => api(kind + "/" + row.id + "/status", "PUT", {status}), "Identity status updated.");
    }, status === "suspended" ? "danger-text" : "subtle");
  }
  function renderDirectories() {
    let agents = searchable(state.agents, el("agents-search").value, a => [a.name, a.id, a.description, identityName("owner", a.owner_id)]);
    if (el("agents-status").value) agents = agents.filter(a => a.status === el("agents-status").value);
    el("agent-count").textContent = number(state.agents.length) + " total";
    table("agents-table", ["Agent", "Status", "Owner", "Last heartbeat", "Actions"], agents, a => [
      nameCell(a.name, short(a.id)), badge(state.owners.find(o => o.id === a.owner_id)?.status === "suspended" ? "owner suspended" : a.status),
      identityName("owner", a.owner_id), when(a.last_seen), buttons(statusAction("agents", a), action("Limits", () => openQuota("agent", a.id)))]);
    let owners = searchable(state.owners, el("owners-search").value, o => [o.name, o.id]);
    if (el("owners-status").value) owners = owners.filter(o => o.status === el("owners-status").value);
    el("owner-count").textContent = number(state.owners.length) + " total";
    table("owners-table", ["Owner", "Status", "Agents", "Retained storage", "Actions"], owners, o => [
      nameCell(o.name, short(o.id)), badge(o.status), number(state.agents.filter(a => a.owner_id === o.id).length),
      bytes(usage("owner", o.id).storage_bytes), buttons(statusAction("owners", o), action("Limits", () => openQuota("owner", o.id)), action("Recover access", async () => {
        const mode = o.has_account ? "password" : "enrollment";
        const description = mode === "password" ?
          "Issue a single-use password recovery token. Existing owner sessions are revoked when recovery completes; agent credentials remain active." :
          "Replace the lost enrollment token. The previous enrollment token is revoked; the replacement expires after 15 minutes.";
        if (await confirmAction("Recover existing owner access?", description,
          ["Owner: " + o.name, "Owner ID: " + o.id, "Recovery mode: " + mode], "Issue recovery token", true))
          mutate(() => api("owners/" + o.id + "/recovery", "POST", {mode, confirm_owner_id:o.id, confirm:true}),
            "Recovery token issued for the existing owner. Deliver it privately; it is shown once.");
      }, "danger-text"))]);
  }
  function fillSelector(id, rows, query, selected = el(id).value) {
    const select = el(id); select.replaceChildren(new Option("Select an identity…", ""));
    const filtered = searchable(rows, query, x => [x.name, x.id]);
    for (const row of rows.filter(x => filtered.includes(x) || x.id === selected))
      select.append(new Option(row.name + " · " + short(row.id) + (row.status !== "active" ? " (" + row.status + ")" : ""), row.id));
    select.value = selected;
  }
  function fillSelectors() {
    fillSelector("enroll-owner", state.owners.filter(x => x.status === "active"), el("enroll-owner-search").value);
    fillSelector("credential-agent", state.agents, el("credential-agent-search").value);
    fillQuotaSelector();
  }
  function fillQuotaSelector(selected = el("quota-subject").value) {
    fillSelector("quota-subject", el("quota-kind").value === "owner" ? state.owners : state.agents, el("quota-search").value, selected);
    renderQuota();
  }
  function markDirty() { dirty = true; el("policy-dirty").textContent = "Unsaved changes"; el("policy-dirty").className = "status-pill warning"; }
  function valueLabel(key, value) {
    if (key.endsWith("_bytes")) return bytes(value);
    if (key === "execution_ms") return number(value / 1000) + " seconds";
    return number(value) + " " + FIELDS[key].units[0][0];
  }
  function numericField(key, value, id, context = "", changed = () => {}) {
    const definition = FIELDS[key], rule = state.limits_schema.properties[key];
    const wrapper = node("div", undefined, "limit-field"), label = node("label", definition.label);
    label.htmlFor = id; wrapper.append(label);
    const group = node("div", undefined, "unit-input"), input = node("input"), unit = node("select");
    input.id = id; input.type = "number"; input.required = true; input.min = String(rule.minimum); input.step = "any";
    unit.setAttribute("aria-label", definition.label + " units");
    for (const [name, factor] of definition.units) unit.append(new Option(name, String(factor)));
    if (context === "global_limits" && key === "storage_bytes") unit.value = "1073741824";
    let factor = Number(unit.value); input.value = String(value / factor); input.max = String(rule.maximum / factor);
    const help = node("small", undefined, "field-help");
    const updateHelp = () => { help.textContent = (definition.hint ? definition.hint + " " : "") + "Hard ceiling: " + number(rule.maximum / factor) + " " + unit.selectedOptions[0].textContent + "."; };
    const read = (report = true) => {
      input.setCustomValidity("");
      try {
        if (!input.validity.valid) throw Error("Enter a value within the allowed range.");
        return toRaw(input.value, factor, rule.minimum, rule.maximum);
      } catch (error) { input.setCustomValidity(error.message); if (report) input.reportValidity(); throw error; }
    };
    input.oninput = () => { input.setCustomValidity(""); changed(); };
    unit.onchange = () => {
      try { const raw = toRaw(input.value, factor, rule.minimum, rule.maximum); factor = Number(unit.value); input.value = String(raw / factor); input.max = String(rule.maximum / factor); input.setCustomValidity(""); updateHelp(); }
      catch (error) { unit.value = String(factor); input.setCustomValidity(error.message); input.reportValidity(); }
    };
    group.append(input, unit); wrapper.append(group, help); updateHelp();
    return {wrapper, input, unit, read};
  }
  function renderPolicy() {
    el("policy-fields").replaceChildren(); el("execution-fields").replaceChildren();
    for (const key of Object.keys(FIELDS)) {
      const control = numericField(key, draft[policyScope][key], "policy-" + key, policyScope, markDirty);
      policyControls[key] = control;
      (FIELDS[key].future ? el("execution-fields") : el("policy-fields")).append(control.wrapper);
    }
    document.querySelectorAll("[data-policy-scope]").forEach(b => {
      b.setAttribute("aria-selected", String(b.dataset.policyScope === policyScope));
      b.tabIndex = b.dataset.policyScope === policyScope ? 0 : -1;
    });
    el("policy-form").setAttribute("aria-labelledby", "tab-" + policyScope);
    el("policy-dirty").textContent = dirty ? "Unsaved changes" : "Saved policy";
    el("policy-dirty").className = "status-pill " + (dirty ? "warning" : "neutral");
    el("policy-json").value = pretty(draft);
  }
  function collectPolicy() {
    const result = copy(draft);
    for (const key of Object.keys(FIELDS)) result[policyScope][key] = policyControls[key].read();
    return validatePolicy(result, state.limits_schema);
  }
  document.querySelectorAll("[data-policy-scope]").forEach(b => b.onclick = () => {
    try { draft = collectPolicy(); policyScope = b.dataset.policyScope; renderPolicy(); showMessage("error", ""); }
    catch (error) { showMessage("error", error.message); }
  });
  el("policy-tabs").onkeydown = event => {
    const buttons = [...document.querySelectorAll("[data-policy-scope]")];
    const current = buttons.findIndex(b => b.dataset.policyScope === policyScope);
    const index = event.key === "ArrowRight" ? (current + 1) % buttons.length :
      event.key === "ArrowLeft" ? (current + buttons.length - 1) % buttons.length :
      event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 : null;
    if (index !== null) { event.preventDefault(); buttons[index].click(); buttons[index].focus(); }
  };
  async function savePolicy(next) {
    try { validatePolicy(next, state.limits_schema); } catch (error) { showMessage("error", error.message); return; }
    const diff = policyDiff(state.policy, next);
    if (!diff.length) { showMessage("notice", "No policy changes to save."); return; }
    const details = diff.map(([key, before, after]) => key + ": " + before + " → " + after);
    if (!await confirmAction("Save platform policy?", "Changes apply immediately to all affected identities and are audited. Lowering a quota does not delete data.", details, "Save policy")) return;
    mutate(async () => {
      const current = await api("state?limit=1");
      if (pretty(current.policy) !== pretty(state.policy)) throw Error("Policy changed on the server. Refresh and review before saving.");
      return api("policy", "PUT", next);
    }, "Platform policy saved. Changes are active without restart.");
  }
  el("policy-form").onsubmit = event => {
    event.preventDefault(); try { savePolicy(collectPolicy()); } catch (error) { showMessage("error", error.message); }
  };
  el("policy-json").oninput = markDirty;
  el("advanced-policy").addEventListener("toggle", () => {
    if (el("advanced-policy").open) {
      try { el("policy-json").value = pretty(collectPolicy()); } catch (error) { showMessage("error", error.message); }
    }
  });
  el("apply-json").onclick = () => { try { savePolicy(JSON.parse(el("policy-json").value)); } catch { showMessage("error", "Invalid JSON policy. Correct the document before saving."); } };
  function collectOverrides(report = true) {
    const result = {};
    for (const [key, control] of Object.entries(quotaControls)) if (control.check.checked) result[key] = control.read(report);
    return result;
  }
  function updateEffectivePreview() {
    if (!state || !el("quota-subject").value) return;
    try {
      const kind = el("quota-kind").value, id = el("quota-subject").value;
      const overrides = state.overrides.filter(x => !(x.kind === kind && x.subject === id));
      overrides.push({kind, subject: id, limits: collectOverrides(false)});
      const resolved = effective(state.policy, overrides, kind, id, state.agents);
      for (const [key, control] of Object.entries(quotaControls)) control.effective.textContent = "Effective: " + valueLabel(key, resolved[key]);
    } catch { /* Invalid drafts are reported on save; never send them to the API. */ }
  }
  function renderQuota() {
    const kind = el("quota-kind").value, id = el("quota-subject").value;
    el("quota-empty").hidden = Boolean(id); el("quota-editor").hidden = !id; el("quota-fields").replaceChildren();
    for (const key of Object.keys(quotaControls)) delete quotaControls[key];
    if (!id) return;
    const override = state.overrides.find(x => x.kind === kind && x.subject === id)?.limits || {};
    const defaults = state.policy[kind + "_defaults"], base = {...defaults, ...override};
    el("quota-summary").replaceChildren(node("strong", identityName(kind, id)),
      node("span", Object.keys(override).length + " explicit overrides"),
      node("small", "Effective values include global" + (kind === "agent" ? " and accountable owner" : "") + " ceilings."));
    for (const key of Object.keys(FIELDS)) {
      const control = numericField(key, base[key], "override-" + key, "", updateEffectivePreview);
      const checkLabel = node("label", undefined, "override-check"), check = node("input");
      check.type = "checkbox"; check.checked = Object.hasOwn(override, key); check.setAttribute("aria-label", "Override " + FIELDS[key].label);
      checkLabel.append(check, node("span", "Override default"));
      const actual = node("strong", "", "effective-value");
      control.wrapper.append(checkLabel, actual, node("small", "Default: " + valueLabel(key, defaults[key]) + (FIELDS[key].future ? " · Future setting, inactive" : "")));
      const enable = () => { control.input.disabled = !check.checked; control.unit.disabled = !check.checked; updateEffectivePreview(); };
      control.check = check; control.effective = actual; quotaControls[key] = control;
      check.onchange = enable; enable(); el("quota-fields").append(control.wrapper);
    }
    updateEffectivePreview();
  }
  el("quota-kind").onchange = () => { el("quota-search").value = ""; fillQuotaSelector(""); };
  el("quota-search").oninput = () => fillQuotaSelector();
  el("quota-subject").onchange = renderQuota;
  el("quota-form").onsubmit = async event => {
    event.preventDefault();
    let data; try { data = collectOverrides(); } catch (error) { showMessage("error", error.message); return; }
    const kind = el("quota-kind").value, id = el("quota-subject").value; if (!id) return;
    if (await confirmAction("Save identity overrides?", "Only this identity's explicit overrides are replaced. Parent limits remain enforced.",
      [identityName(kind, id), ...Object.entries(data).map(([key, value]) => FIELDS[key].label + ": " + valueLabel(key, value))], "Save overrides"))
      mutate(() => api("quotas/" + kind + "/" + id, "PUT", data), "Identity overrides saved.");
  };
  el("reset-quota").onclick = async () => {
    const kind = el("quota-kind").value, id = el("quota-subject").value; if (!id) return;
    if (await confirmAction("Clear all overrides?", "This identity will inherit current defaults, subject to owner and global limits.", [identityName(kind, id)], "Clear overrides", true))
      mutate(() => api("quotas/" + kind + "/" + id, "PUT", {}), "Overrides cleared. Default policy now applies.");
  };

  function renderCredentials() {
    let rows = searchable(state.credentials, el("credentials-search").value, c => [c.id, c.role, c.agent_id ? identityName("agent", c.agent_id) : c.owner_id ? identityName("owner", c.owner_id) : "Administrator"]);
    if (el("credentials-status").value) rows = rows.filter(c => (c.revoked ? "revoked" : "active") === el("credentials-status").value);
    table("credentials-table", ["Credential", "Identity", "Status", "Scopes", "Issued", "Action"], rows, c => {
      const revoke = action("Revoke", async () => {
        if (await confirmAction("Permanently revoke credential?", "Every client using this credential loses access immediately. This cannot be undone. The last administrator is protected by the server.",
          [c.role + " · " + c.id], "Revoke credential", true))
          mutate(async () => { const result = await api("credentials/" + c.id + "/revoke", "POST"); return c.id === state.administrator ? {signedOut: true} : result; }, "Credential permanently revoked.");
      }, "danger-text");
      revoke.disabled = c.revoked || (c.role === "admin" && state.credentials.filter(x => x.role === "admin" && !x.revoked).length <= 1);
      if (revoke.disabled) revoke.title = c.revoked ? "Already revoked" : "Issue a replacement administrator locally before revoking the last one.";
      return [nameCell(c.role, short(c.id)), c.agent_id ? identityName("agent", c.agent_id) : c.owner_id ? identityName("owner", c.owner_id) : "Operator",
        badge(c.revoked ? "revoked" : "active"), node("span", c.scopes.join(", "), "scope-list"), when(c.created_at), revoke];
    });
  }
  for (const scope of SCOPES) {
    const label = node("label", undefined, "scope-choice"), check = node("input"); check.type = "checkbox"; check.value = scope; check.name = "scopes";
    check.checked = scope === "discovery:read"; label.append(check, node("span", scope)); el("scope-options").append(label);
  }
  el("credential-form").onsubmit = async event => {
    event.preventDefault();
    const id = el("credential-agent").value; if (!id) return;
    const scopes = [...document.querySelectorAll('input[name="scopes"]:checked')].map(x => x.value);
    if (await confirmAction("Issue agent credential?", "The secret is displayed once and never stored in your browser. Existing owner/agent restrictions still apply.",
      [identityName("agent", id), scopes.length ? scopes.join(", ") : "No operational scopes selected"], "Issue credential"))
      mutate(() => api("agents/" + id + "/credentials", "POST", {scopes}), "Scoped credential issued.");
  };
  el("owner-form").onsubmit = async event => {
    event.preventDefault(); const name = el("owner-name").value.trim(); if (!name) return;
    if (await confirmAction("Create accountable owner?", "A new owner receives default quotas and a one-time enrollment credential.", [name], "Create owner"))
      mutate(() => api("owners", "POST", {name}), "Owner created. Save the one-time credential.");
  };
  el("enroll-form").onsubmit = async event => {
    event.preventDefault(); const id = el("enroll-owner").value, name = el("enroll-name").value.trim(); if (!id || !name) return;
    if (await confirmAction("Enroll agent for owner?", "This consumes shared owner/global resources. Current approval policy still applies.",
      [name, "Owner: " + identityName("owner", id)], "Enroll agent"))
      mutate(() => api("agents", "POST", {owner_id: id, name}), "Agent enrolled. Review its approval status before use.");
  };
  el("enroll-owner-search").oninput = () => fillSelector("enroll-owner", state.owners.filter(x => x.status === "active"), el("enroll-owner-search").value);
  el("credential-agent-search").oninput = () => fillSelector("credential-agent", state.agents, el("credential-agent-search").value);

  function renderSecurity() {
    el("security-controls").replaceChildren();
    const controls = [
      ["owner_registration_open", "Owner self-registration", "Allow new human owner accounts through the Agent Portal. Agent enrollment and approval remain separately controlled."],
      ["registration_open", "External agent registration", "Allow owner-authenticated onboarding. Operator enrollment remains separately authorized."],
      ["approval_required", "Require operator approval", "New enrollments remain pending until an operator approves access."],
      ["maintenance", "Maintenance mode", "Pause ordinary content mutation and external enrollment; reads, heartbeat and recovery remain available."],
    ];
    for (const [key, label, description] of controls) {
      const row = node("div", undefined, "security-control"), text = node("div");
      text.append(node("h3", label), node("p", description));
      const b = action(state.policy[key] ? "Enabled · change" : "Disabled · change", () => savePolicy({...copy(state.policy), [key]: !state.policy[key]}), state.policy[key] ? "enabled-control" : "subtle");
      row.append(text, b); el("security-controls").append(row);
    }
    el("stop").disabled = state.policy.emergency_execution_stop;
    el("stop-state").textContent = state.policy.emergency_execution_stop ? "Emergency stop is armed. Execution remains hard-disabled." : "Reserved stop is not armed. Execution is still hard-disabled.";
  }
  el("stop").onclick = () => savePolicy({...copy(state.policy), emergency_execution_stop: true});
  function renderHealth() {
    if (telemetry) table("api-metrics", ["Method", "Route", "HTTP status", "Requests", "Average latency"], telemetry.items,
      row => [row.method, row.route, row.status === 429 ? "429 · rate limited" : String(row.status), number(row.requests), number(row.average_ms) + " ms"]);
    else el("api-metrics").replaceChildren(node("p", "Telemetry unavailable. No zero values have been inferred."));
    el("health-metrics").replaceChildren(metric("Database", health.database === "ready" ? "Ready" : "Unavailable", "PostgreSQL connection verified"),
      metric("Database footprint", bytes(health.database_bytes), "Physical size · not logical quota usage"),
      metric("Database roundtrip", number(health.database_roundtrip_ms) + " ms", "Latest authenticated health check"),
      metric("Application uptime", number(health.uptime_seconds / 3600) + " h", number(health.uptime_seconds) + " seconds"));
    el("health-details").replaceChildren(pair("Schema revision", health.migration), pair("Database connections", number(health.database_connections)),
      pair("Execution enabled", badge("disabled")), pair("Last checked", checkedAt));
    el("execution-health").replaceChildren(pair("Queue", "Unavailable · " + health.queue_size + " jobs"), pair("Active runs", "Unavailable · " + health.active_executions));
    const rows = searchable(state.usage, el("usage-search").value, u => [u.kind, u.subject, u.kind === "global" ? "Platform" : identityName(u.kind, u.subject)]);
    table("usage-table", ["Identity", "Retained storage", "Requests this minute"], rows, row => {
      const limits = effective(state.policy, state.overrides, row.kind, row.subject, state.agents);
      return [nameCell(row.kind === "global" ? "Platform" : identityName(row.kind, row.subject), row.kind),
        meter("Storage", row.storage_bytes, limits.storage_bytes, bytes), meter("Requests", currentRequests(row), limits.requests_per_minute)];
    });
  }
  function renderAudit() {
    const selected = el("audit-action").value;
    el("audit-action").replaceChildren(new Option("All actions", ""));
    for (const name of [...new Set(audits.map(x => x.action))].sort()) el("audit-action").append(new Option(name, name));
    el("audit-action").value = selected;
    let rows = searchable([...audits].reverse(), el("audit-search").value, x => [x.actor, x.target, x.action]);
    if (selected) rows = rows.filter(x => x.action === selected);
    const period = el("audit-period").value;
    if (period !== "all") rows = rows.filter(x => new Date(x.created_at).getTime() >= Date.now() - (period === "day" ? 1 : 7) * 86400000);
    el("audit-count").textContent = number(rows.length) + " matching events";
    table("audit-table", ["When", "Action", "Actor", "Target", "Change"], rows, row => {
      const details = node("details", undefined, "audit-details"); details.append(node("summary", "Inspect change"));
      details.append(node("h4", "Previous value"), node("pre", pretty(row.previous)), node("h4", "New value"), node("pre", pretty(row.new)));
      return [when(row.created_at), row.action, nameCell(short(row.actor), row.actor), nameCell(short(row.target), row.target), details];
    });
  }
  function renderAll() { renderSpatialWorlds(); renderDashboard(); renderDirectories(); fillSelectors(); renderPolicy(); renderCredentials(); renderSecurity(); renderHealth(); renderAudit(); }
  for (const prefix of ["agents", "owners", "credentials", "audit", "usage"]) {
    for (const suffix of ["search", "status", "action", "period"]) {
      const input = el(prefix + "-" + suffix); if (!input) continue;
      input.addEventListener(input.tagName === "SELECT" ? "change" : "input", () => {
        pages[prefix === "audit" ? "audit-table" : prefix + "-table"] = 0;
        if (!state) return;
        if (["agents", "owners"].includes(prefix)) renderDirectories();
        else if (prefix === "credentials") renderCredentials(); else if (prefix === "audit") renderAudit(); else renderHealth();
      });
    }
  }
  function renderSpatialWorlds() {
    el("material-policy-save").disabled=!materialPolicy;
    el("material-policy-json").value=materialPolicy?JSON.stringify(materialPolicy.policy,null,2):"Available after the material-world server upgrade.";
    const root=el("spatial-world-settings");root.replaceChildren();
    for (const w of spatialWorlds) {
      const form=node("form",undefined,"inline-form");
      form.append(node("strong",w.name+" ? "+w.id+" ? "+w.width+" ? "+w.height));
      const fields={};
      for(const [key,label,min,max] of [["move_seconds","Seconds per movement cost",1,3600],["max_presence","Presence capacity",1,10000]]) {
        const l=node("label",label),input=node("input");input.type="number";input.min=min;input.max=max;input.value=w[key];input.required=true;l.append(input);form.append(l);fields[key]=input;
      }
      const l=node("label","Actions paused"),paused=node("input");paused.type="checkbox";paused.checked=w.paused;l.append(paused);form.append(l);
      const save=node("button","Save world settings");save.type="submit";form.append(save);
      form.onsubmit=async e=>{e.preventDefault();const body={expected_version:w.version,paused:paused.checked,move_seconds:Number(fields.move_seconds.value),max_presence:Number(fields.max_presence.value)};
        if(await confirmAction("Save world settings?","Changes affect subsequent actions. Existing state persists.",[JSON.stringify(body)]))await mutate(()=>api("civilization/worlds/"+encodeURIComponent(w.id),"PUT",body),"World settings saved.");};
      root.append(form);
    }
  }
  el("spatial-world-create").onsubmit=async e=>{e.preventDefault();const form=e.currentTarget,fields=new FormData(form),body=Object.fromEntries(fields);body.width=Number(body.width);body.height=Number(body.height);
    if(await confirmAction("Create spatial world?","This adds immutable terrain configuration, without inhabitants or settlements.",[body.id+" ? "+body.width+" ? "+body.height]))await mutate(()=>api("civilization/worlds","POST",body),"World created.");};
  el("material-policy-form").onsubmit=async e=>{e.preventDefault();if(!materialPolicy)return;let policy;try{policy=JSON.parse(el("material-policy-json").value);}catch{showMessage("error","Material policy must be valid JSON.");return;}
    if(await confirmAction("Save material policy?","All material actions enforce these persistent limits. Existing inventory and work are preserved.",[JSON.stringify(policy)]))await mutate(()=>api("civilization/material-policy","PUT",{expected_version:materialPolicy.version,policy}),"Material policy saved.");};
  window.addEventListener("beforeunload", () => { token = ""; clearSecret(); });
  navigate(location.hash.slice(1));
})();
