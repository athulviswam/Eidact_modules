// Pitot on Eidact: shared pieces. Plain JavaScript, no build step.
"use strict";
const $app = document.getElementById("app");
let ME = null;
// Two apps on one server: /crew opens Crew, / opens Pitot. Each stays on its own.
const APP = /^\/crew\/?$/.test(location.pathname) ? "crew" : /^\/compass\/?$/.test(location.pathname) ? "compass" : "pitot";
const APP_NAME = { pitot: "Pitot", crew: "Crew", compass: "Compass" }[APP];
document.title = `${APP_NAME} on Eidact`;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (v) => v == null || isNaN(v) ? "–" : Math.abs(v) >= 1e7 ? `₹${(v / 1e7).toFixed(2).replace(/\.?0+$/, "")}Cr` : Math.abs(v) >= 1e5 ? `₹${(v / 1e5).toFixed(1).replace(/\.0$/, "")}L` : `₹${Math.round(v).toLocaleString("en-IN")}`;
const smoney = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + money(Math.abs(v));
const pct = (v, d = 1) => v == null || isNaN(v) ? "–" : `${(v * 100).toFixed(d)}%`;
const spct = (v, d = 0) => v == null || isNaN(v) ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v * 100).toFixed(d)}%`;
const num = (v, d = 0) => v == null || isNaN(v) ? "–" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: d });
const when = (s) => s ? new Date(s).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "";
const day = (s) => s ? new Date(String(s).slice(0, 10) + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "";
const longDay = (s) => s ? new Date(String(s).slice(0, 10) + "T00:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" }) : "";
const initials = (n) => String(n || "").split(/\s+/).map(w => w[0]).filter(Boolean).slice(0, 2).join("").toUpperCase();
const plural = (n, one, many) => `${num(n)} ${n === 1 ? one : (many || one + "s")}`;
const KIND = { move: "Move stock", order: "Restock", clear: "Clear stock", question: "Quick question", routine: "Routine reorder" };
const STATUS = { proposed: "Waiting for you", escalated: "With a manager", approved: "Approved", auto_approved: "Sent automatically", rejected: "Rejected", answered: "Answered", expired: "Replaced by newer data" };

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: opts.body instanceof FormData ? {} : { "Content-Type": "application/json" }, credentials: "same-origin", ...opts });
  if (r.status === 401 && !["/api/login", "/api/me", "/api/password"].includes(path)) { ME = null; render(); throw new Error("Please sign in"); }
  const isJson = (r.headers.get("content-type") || "").includes("json");
  const body = isJson ? await r.json() : await r.text();
  if (!r.ok) { const e = new Error((body && body.detail) || "Something went wrong"); e.status = r.status; e.body = body; throw e; }
  return body;
}
const post = (path, data) => api(path, { method: "POST", body: JSON.stringify(data || {}) });
function toast(msg) {
  document.querySelectorAll(".toast").forEach(t => t.remove());
  const t = document.createElement("div"); t.className = "toast"; t.setAttribute("role", "status"); t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 3200);
}
const can = (p) => ME && ME.can.includes(p);
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const on = (sel, ev, fn, root = document) => $$(sel, root).forEach(el => el.addEventListener(ev, fn));

// ---------- icons (from the design) ----------
const I = {
  eido: '<path d="M12 3l1.8 4.8L18.5 9.5 13.8 11.3 12 16l-1.8-4.7L5.5 9.5l4.7-1.7z"/><path d="M18 15l.8 2.2 2.2.8-2.2.8L18 21l-.8-2.2-2.2-.8 2.2-.8z"/>',
  today: '<path d="M4 11l8-7 8 7v9H4z"/>',
  approvals: '<path d="M5 12l5 5 9-10"/>',
  network: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="8" r="2.5"/><circle cx="10" cy="18" r="2.5"/><path d="M8 7l8 1M7.5 8l2 8M16.5 10l-5 6"/>',
  products: '<path d="M4 7l8-4 8 4v10l-8 4-8-4z"/><path d="M4 7l8 4 8-4M12 11v10"/>',
  orders: '<path d="M3 7h11v9H3zM14 10h4l3 3v3h-7"/><circle cx="7" cy="18" r="1.6"/><circle cx="17" cy="18" r="1.6"/>',
  results: '<path d="M4 19V5M4 19h16M8 15l4-4 3 3 5-6"/>',
  whatif: '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>',
  rules: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  forecast: '<path d="M3 17l5-5 4 3 8-8"/><path d="M14 7h6v6"/>',
  suppliers: '<path d="M3 21V9l6-4v4l6-4v4l6-4v16z"/>',
  promotions: '<path d="M20 12l-8 8-9-9V3h8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  health: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  tasks: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12l3 3 5-6"/>',
  team: '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M16 4.5a3.2 3.2 0 0 1 0 6.3M21 20c0-2.8-1.7-5.1-4.2-5.8"/>',
  data: '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 17v3h16v-3"/>',
  activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  out: '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
  warn: '<path d="M12 7v6"/><path d="M12 17h.01"/>',
  next: '<path d="M9 6l6 6-6 6"/>', back: '<path d="M15 6l-6 6 6 6"/>',
  filter: '<path d="M4 5h16l-6 7.5V19l-4 1.5v-8z"/>',
  check: '<path d="M5 12l5 5 9-10"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>', back: '<path d="M15 5l-7 7 7 7"/>',
  store: '<path d="M4 10l1.5-6h13L20 10M4 10v10h16V10M4 10h16M9 20v-6h6v6"/>',
};
const icon = (k, size = 18, color = "currentColor", sw = 2) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${I[k] || ""}</svg>`;
const CREW_MARK = (s = 18) => `<svg width="${s}" height="${s}" viewBox="0 0 18 18" aria-hidden="true"><circle cx="6.2" cy="6" r="2.4" fill="#F2A93B"/><circle cx="11.8" cy="6" r="2.4" fill="#fff"/><path d="M2.2 14.2c.6-2.4 2.2-3.6 4-3.6s3.4 1.2 4 3.6" fill="none" stroke="#F2A93B" stroke-width="1.8" stroke-linecap="round"/><path d="M7.8 14.2c.6-2.4 2.2-3.6 4-3.6s3.4 1.2 4 3.6" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/></svg>`;
const MARK = (size = 16, ring = "#F2A93B", dot = "#fff") => `<svg width="${size}" height="${size}" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5" fill="none" stroke="${ring}" stroke-width="2"/><circle cx="8" cy="8" r="1.6" fill="${dot}"/></svg>`;

// ---------- sidebar ----------
let COUNTS = {};
function navFor(active) {
  const main = [], analyst = [], admin = [];
  if (ME.role === "store_manager") return { main, analyst, admin };
  if (APP === "compass") {
    main.push(["compass", "Range reviews", "today", COUNTS.compass], ["compass-map", "Range map", "network"], ["compass-stores", "Stores", "store"], ["compass-groups", "Store groups", "team"],
      ["compass-results", "Did it work?", "results"]);
    analyst.push(["compass-builder", "Range builder", "whatif"], ["compass-rules", "Range rules", "rules"]);
    if (can("view_team")) admin.push(["team", can("manage_users") ? "Team and access" : "Team and limits", "team"]);
    if (can("upload_data")) admin.push(["data", "Files and builds", "data"]);
    admin.push(["activity", can("view_all_audit") ? "Activity log" : "My activity", "activity"]);
    return { main, analyst, admin };
  }
  if (APP === "crew") {
    main.push(["crew", "Today", "today", COUNTS.crew], ["crew-coverage", "Coverage", "network"], ["crew-roster", "Rosters", "orders"], ["crew-people", "People", "team"]);
    analyst.push(["crew-whatif", "What-if", "whatif"], ["crew-rules", "Staffing rules", "rules"]);
    if (can("view_team")) admin.push(["team", can("manage_users") ? "Team and access" : "Team and limits", "team"]);
    if (can("upload_data")) admin.push(["data", "Files and builds", "data"]);
    admin.push(["activity", can("view_all_audit") ? "Activity log" : "My activity", "activity"]);
    return { main, analyst, admin };
  }
  if (can("view_network")) main.push(["eido", "Ask Eido", "eido"]);
  if (ME.role === "manager") main.push(["approvals", "Approvals", "approvals", COUNTS.approvals]);
  if (can("view_network")) {
    main.push(["today", "Today", "today", ME.role === "planner" ? COUNTS.today : null]);
    main.push(["network", "Network", "network"], ["products", "Products", "products"], ["orders", "Orders", "orders"], ["results", "Results", "results"]);
    analyst.push(["whatif", "What-if", "whatif"], ["rules", "Ordering rules", "rules"], ["forecast", "Forecast review", "forecast"],
      ["suppliers", "Suppliers", "suppliers"], ["promotions", "Promotions", "promotions"]);
  }
  if (can("view_data_health")) analyst.push(["health", "Data health", "health"]);
  if (can("view_network")) admin.push(["tasks", "Store tasks", "tasks"]);
  if (can("view_team")) admin.push(["team", can("manage_users") ? "Team and access" : "Team and limits", "team"]);
  if (can("upload_data")) admin.push(["data", "Files and builds", "data"]);
  admin.push(["activity", can("view_all_audit") ? "Activity log" : "My activity", "activity"]);
  return { main, analyst, admin };
}

function shell(active, body) {
  if (ME.role === "store_manager") { $app.innerHTML = `<main style="padding:20px 16px 48px">${body}</main>`; wireOut(); return; }
  const { main, analyst, admin } = navFor(active);
  const crewApp = APP === "crew";
  const link = ([k, label, ic, count]) => `<a href="#/${k}" class="${k === active ? "on" : ""} ${k === "eido" ? "eido" : ""}">${icon(ic)}${esc(label)}${count ? `<span class="count">${count}</span>` : ""}</a>`;
  $app.innerHTML = `<div class="shell">
    <aside class="side">
      <div class="brand"><div class="mark">${APP === "compass" ? COMPASS_MARK() : crewApp ? CREW_MARK() : MARK()}</div><div><div class="name">${APP_NAME}</div><div class="sub">on Eidact · ${esc(ME.company)}</div></div></div>
      <nav class="nav" aria-label="Main">${main.map(link).join("")}
        ${analyst.length ? `<div class="navhead">FOR ANALYSTS</div>${analyst.map(link).join("")}` : ""}
        ${admin.length ? `<div class="navhead">TEAM AND DATA</div>${admin.map(link).join("")}` : ""}
      </nav>
      <div class="me"><div class="avatar">${esc(initials(ME.name))}</div><div><div class="n">${esc(ME.name)}</div><div class="r">${esc(ME.role_label)}${APP === "pitot" && ME.approve_limit ? ` · up to ${money(ME.approve_limit)}` : ""}</div></div>
        <button id="logout" title="Sign out" aria-label="Sign out">${icon("out")}</button></div>
    </aside>
    <main>${topbar()}<div class="page">${body}</div></main></div>`;
  wireOut(); wireTopbar();
  window.scrollTo(0, 0);
}
function wireOut() {
  const b = document.getElementById("logout");
  if (b) b.onclick = async () => { await post("/api/logout"); ME = null; location.hash = ""; render(); };
}
function loading(active) { shell(active, `<div class="kicker" style="padding:40px 0">Loading…</div>`); }
const demoTag = () => ME.tenant === "demo" ? " · demo data" : "";

// Charts live in charts.js.
