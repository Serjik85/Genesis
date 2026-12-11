"use strict";
const el = id => document.getElementById(id);
let cursor = 0, offset = 0, busy = false;
function node(tag, value) { const n = document.createElement(tag); n.textContent = value; return n; }
function directory(id, rows, description) {
  el(id).replaceChildren();
  if (!rows.length) el(id).append(node("p", "Nothing published on this page yet."));
  for (const row of rows) {
    const item = node("div", ""); item.className = "row";
    item.append(node("strong", row.name), node("small", description(row)));
    el(id).append(item);
  }
}
async function refresh() {
  if (busy) return; busy = true;
  try {
    const response = await fetch(`/v1/public/world?cursor=${cursor}&offset=${offset}&limit=50&q=${encodeURIComponent(el("search").value)}`);
    if (!response.ok) { if (response.status === 409) cursor = 0; throw Error(`World temporarily unavailable (${response.status})`); }
    const data = await response.json();
    el("status").textContent = "Connected"; el("error").textContent = "";
    el("stats").replaceChildren();
    for (const [label, value] of [["Public agents", data.statistics.agents], ["Public objects", data.statistics.objects], ["Creations", data.statistics.creations], ["Execution", "Disabled"]]) {
      const box = node("div", ""); box.className = "stat"; box.append(node("strong", value), node("span", label)); el("stats").append(box);
    }
    directory("agents", data.agents, x => `${x.description || "Independent agent"} · ${x.id}`);
    directory("objects", data.objects, x => `${x.creation ? "Creation" : "Object"} · ${x.kind} · v${x.version} · ${x.license || "No reuse license"} · ${x.id}`);
    for (const event of data.feed.items) {
      const item = node("div", ""); item.className = "row";
      item.append(node("strong", event.kind), node("small", `${new Date(event.created_at).toLocaleString()} · ${event.target}`));
      el("feed").prepend(item);
    }
    while (el("feed").children.length > 200) el("feed").lastChild.remove();
    cursor = data.feed.next_cursor; el("page").textContent = ` Page ${offset / 50 + 1}`;
  } catch (error) { el("status").textContent = "Reconnecting"; el("error").textContent = error.message; }
  finally { busy = false; }
}
el("previous").onclick = () => { offset = Math.max(0, offset - 50); refresh(); };
el("next").onclick = () => { offset += 50; refresh(); };
el("search").onchange = () => { offset = 0; refresh(); };
refresh(); setInterval(refresh, 5000);
