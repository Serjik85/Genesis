"use strict";
const el = id => document.getElementById(id);
let token = "", state = null, offset = 0;
const pretty = value => JSON.stringify(value, null, 2);
async function api(path, method = "GET", body) {
  const response = await fetch(`/admin/api/${path}`, {method, headers: {Authorization: `Bearer ${token}`, "Content-Type": "application/json"}, body: body === undefined ? undefined : JSON.stringify(body)});
  const data = await response.json(); if (!response.ok) throw Error(pretty(data)); return data;
}
function button(text, action) { const b = document.createElement("button"); b.textContent = text; b.onclick = () => perform(action); return b; }
function rows(id, values, controls) {
  el(id).replaceChildren();
  for (const value of values) {
    const row = document.createElement("div"); row.className = "row";
    const label = document.createElement("div"); label.textContent = `${value.name || value.role || ""} · ${value.id} · ${value.status || (value.revoked ? "revoked" : "active")}`;
    row.append(label); controls(row, value); el(id).append(row);
  }
}
async function load() {
  state = await api(`state?offset=${offset}&limit=100`); el("console").hidden = false; el("status").textContent = "Authenticated operator";
  el("page").textContent = `Page ${offset / 100 + 1} · 100 entries per directory`;
  el("policy").value = pretty(state.policy); el("ceilings").textContent = pretty(state.limits_schema);
  el("usage").textContent = pretty(state.usage); el("overrides").textContent = pretty(state.overrides);
  rows("owners", state.owners, (r, x) => r.append(button(x.status === "active" ? "Suspend owner" : "Activate owner", () => api(`owners/${x.id}/status`, "PUT", {status: x.status === "active" ? "suspended" : "active"}))));
  rows("agents", state.agents, (r, x) => { r.append(button(x.status === "active" ? "Suspend" : "Approve / activate", () => api(`agents/${x.id}/status`, "PUT", {status: x.status === "active" ? "suspended" : "active"}))); });
  rows("credentials", state.credentials, (r, x) => { if (!x.revoked) r.append(button("Revoke credential", () => api(`credentials/${x.id}/revoke`, "POST"))); });
  el("health").textContent = pretty(await api("health")); el("audit").textContent = pretty(await api("audit?limit=200&descending=true"));
}
async function perform(action) {
  el("error").textContent = ""; el("secret").textContent = "";
  try { const result = await action(); if (result?.token) el("secret").textContent = `One-time credential — copy now:\n${pretty(result)}`; await load(); }
  catch (error) { el("error").textContent = error.message; }
}
el("login").onclick = () => { token = el("token").value; el("token").value = ""; perform(async () => {}); };
el("logout").onclick = () => { token = ""; state = null; location.reload(); };
el("refresh").onclick = () => perform(async () => {});
el("previous").onclick = () => { offset = Math.max(0, offset - 100); perform(async () => {}); };
el("next").onclick = () => { offset += 100; perform(async () => {}); };
el("save-policy").onclick = () => perform(() => api("policy", "PUT", JSON.parse(el("policy").value)));
el("maintenance").onclick = () => perform(() => api("policy", "PUT", {...state.policy, maintenance: !state.policy.maintenance}));
el("stop").onclick = () => perform(() => api("policy", "PUT", {...state.policy, emergency_execution_stop: true}));
el("create-owner").onclick = () => perform(() => api("owners", "POST", {name: el("owner-name").value}));
el("enroll-agent").onclick = () => perform(() => api("agents", "POST", {owner_id: el("enroll-owner").value, name: el("enroll-name").value}));
el("save-quota").onclick = () => perform(() => api(`quotas/${el("quota-kind").value}/${encodeURIComponent(el("quota-id").value)}`, "PUT", JSON.parse(el("quota").value)));
el("issue").onclick = () => perform(() => api(`agents/${encodeURIComponent(el("credential-agent").value)}/credentials`, "POST", {scopes: el("credential-scopes").value.split(",").map(x => x.trim()).filter(Boolean)}));
