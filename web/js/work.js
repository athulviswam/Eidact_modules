// Sign-in, Today, Approvals, a play in full, routine reorders.
"use strict";

const home = () => ME.role === "store_manager" ? "store" : ME.role === "admin" ? "data" : APP === "crew" ? "crew" : APP === "compass" ? "compass" : ME.role === "manager" ? "approvals" : "today";

// ---------- sign in ----------
const NET_ART = (() => {
  const pts = [[90, 120], [220, 70], [330, 160], [180, 230], [420, 90], [470, 250], [300, 300], [120, 330], [400, 380], [240, 430], [480, 470], [90, 470], [350, 520]];
  const links = [[0, 1], [1, 2], [0, 3], [2, 3], [2, 4], [4, 5], [2, 5], [3, 6], [5, 6], [3, 7], [6, 8], [7, 9], [6, 9], [8, 10], [9, 11], [9, 12], [8, 12], [5, 8]];
  let s = `<svg class="net" viewBox="0 0 560 560" aria-hidden="true">`;
  links.forEach(([a, b]) => { s += `<line x1="${pts[a][0]}" y1="${pts[a][1]}" x2="${pts[b][0]}" y2="${pts[b][1]}" stroke="#2C4A73" stroke-width="1.5"/>`; });
  pts.forEach(([x, y], i) => { const hot = i === 2 || i === 6; s += `<circle cx="${x}" cy="${y}" r="${hot ? 9 : 5}" fill="${hot ? "#F2A93B" : "#1E3A66"}" stroke="${hot ? "#F2A93B" : "#4A6282"}" stroke-width="1.5"/>${hot ? `<circle cx="${x}" cy="${y}" r="18" fill="none" stroke="#F2A93B" stroke-opacity=".35" stroke-width="1.5"/>` : ""}`; });
  return s + "</svg>";
})();

const PITCH = {
  pitot: { sub: "Pitot · demand and supply planning", h: "Every store's stock, one clear list of what to do today.",
    p: "Pitot reads your sales, stock and supplier files every night, finds where shelves will run empty or money is stuck, and turns it into a few decisions you can approve in minutes.",
    pts: [["Move first", "then order, then discount"], ["Within your limits", "bigger calls go up"], ["Every decision logged", "who, what, when"]] },
  crew: { sub: "Crew · store staffing", h: "Every store's people, matched to its customers, hour by hour.",
    p: "Crew reads your bills, staff list and leave every night, drafts next week's rosters inside every contract and rest rule, and lists the few gaps that need you.",
    pts: [["A pharmacist", "every open hour"], ["Within your limits", "bigger calls go up"], ["Every decision logged", "who, what, when"]] },
  compass: { sub: "Compass · range and shelf space", h: "Every store's range, set for its own shoppers.",
    p: "Compass reads your sales, range and shelf space, groups stores by what their shoppers buy, and turns the long tail into a few range plans per category. Then it checks whether each change worked.",
    pts: [["Stores like it", "not the chain average"], ["Shoppers who switch", "counted before a line goes"], ["Every change checked", "against stores that didn't"]] },
};
function authLayout(inner) {
  const P = PITCH[APP];
  return `<div class="auth">
    <section class="art">
      <div class="logo"><div class="mark">${APP === "compass" ? COMPASS_MARK(20, "#0B2545") : APP === "crew" ? CREW_MARK(20).replaceAll("#fff", "#0B2545") : MARK(20, "#F2A93B", "#0B2545")}</div><div><b>Eidact</b><span>${P.sub}</span></div></div>
      ${NET_ART}
      <div class="pitch"><div class="k">ONE TRUTH, AND SOMETHING DONE ABOUT IT</div>
        <h2>${P.h}</h2>
        <p>${P.p}</p>
        <div class="points">${P.pts.map(([b, s]) => `<div><b>${b}</b>${s}</div>`).join("")}</div>
      </div>
    </section>
    <section class="form"><div class="box">${inner}</div></section></div>`;
}

async function loginView(err = "") {
  let cfg = { demo_logins: [] };
  try { cfg = await api("/api/config"); } catch { }
  const demo = cfg.demo_logins || [];
  $app.innerHTML = authLayout(`
    <nav class="apptabs" aria-label="Eidact apps"><a href="/" class="${APP === "pitot" ? "on" : ""}" ${APP === "pitot" ? 'aria-current="page"' : ""}><b>Pitot</b><span>Stock and ordering</span></a><a href="/crew" class="${APP === "crew" ? "on" : ""}" ${APP === "crew" ? 'aria-current="page"' : ""}><b>Crew</b><span>Store staffing</span></a><a href="/compass" class="${APP === "compass" ? "on" : ""}" ${APP === "compass" ? 'aria-current="page"' : ""}><b>Compass</b><span>Range and shelf</span></a></nav>
    <div><div class="kicker">Welcome back</div><h1>Sign in to ${APP_NAME}</h1></div>
    <form id="lf" style="display:flex;flex-direction:column;gap:14px">
      <label class="f">Work email<input type="email" id="u" autocomplete="username" required placeholder="you@company.com"></label>
      <label class="f">Password<input type="password" id="p" autocomplete="current-password" required></label>
      ${err ? `<div class="err" role="alert">${esc(err)}</div>` : ""}
      <button class="btn primary block" type="submit" style="min-height:46px">Sign in</button>
    </form>
    ${demo.length ? `<div><div class="kicker" style="margin-bottom:6px">Demo accounts · password ${esc(cfg.demo_password)}</div>
      <div class="demo">${demo.map(d => `<button type="button" data-u="${esc(d.email)}"><b>${esc(d.name)}</b><div class="muted small">${esc(d.role)}</div></button>`).join("")}</div></div>` : ""}
    <div class="foot">Forgot your password? Ask your admin to set a new one. Signing in from a shared computer? Sign out when you're done.</div>`);
  on(".demo button", "click", (e) => { $("#u").value = e.currentTarget.dataset.u; $("#p").value = cfg.demo_password; $("#p").focus(); });
  $("#lf").onsubmit = async (e) => {
    e.preventDefault();
    const b = $("#lf button"); b.disabled = true; b.textContent = "Signing in…";
    try { await post("/api/login", { email: $("#u").value, password: $("#p").value }); ME = await api("/api/me"); location.hash = "#/" + home(); render(); }
    catch (x) { loginView(x.message); }
  };
  $("#u").focus();
}

function passwordView(err = "") {
  $app.innerHTML = authLayout(`
    <div><div class="kicker">Welcome, ${esc(ME.name)}</div><h1>Choose your password</h1>
      <p class="muted" style="margin-top:8px">You signed in with a temporary password. Choose your own to continue: at least 10 characters.</p></div>
    <form id="pf" style="display:flex;flex-direction:column;gap:14px">
      <label class="f">Temporary password<input type="password" id="c" autocomplete="current-password" required></label>
      <label class="f">New password<input type="password" id="n" autocomplete="new-password" minlength="10" required></label>
      <label class="f">New password again<input type="password" id="n2" autocomplete="new-password" minlength="10" required></label>
      ${err ? `<div class="err" role="alert">${esc(err)}</div>` : ""}
      <button class="btn primary block" type="submit" style="min-height:46px">Save and continue</button>
      <button class="btn ghost" type="button" id="out">Sign out</button>
    </form>`);
  $("#out").onclick = async () => { await post("/api/logout"); ME = null; render(); };
  $("#pf").onsubmit = async (e) => {
    e.preventDefault();
    if ($("#n").value !== $("#n2").value) return passwordView("The two new passwords don't match");
    try { await post("/api/password", { current: $("#c").value, new: $("#n").value }); ME = await api("/api/me"); toast("Password saved"); location.hash = "#/" + home(); render(); }
    catch (x) { passwordView(x.message); }
  };
}

function noData() {
  const msg = ME.building ? "The first build is running. This page refreshes by itself; it takes about a minute."
    : can("upload_data") ? "Upload the Excel files, then run a build. Pitot writes the first plays as soon as it finishes." : "Your admin hasn't loaded the data yet. Check back soon.";
  shell("today", `<div><div class="kicker">Getting started</div><h1>Setting up ${esc(ME.company)}</h1><p class="lead">${msg}</p></div>
    ${can("upload_data") ? `<div><a class="btn primary" href="#/data">Go to files and builds</a></div>` : ""}`);
  if (ME.building) setTimeout(async () => { ME = await api("/api/me"); render(); }, 5000);
}

// ---------- shared play pieces ----------
function decide(p, action, text = "", exclude = []) {
  return post(`/api/plays/${encodeURIComponent(p.play_id)}/${action}`, { text, exclude });
}
const KIND_ICON = { order: "orders", move: "network", clear: "promotions", question: "eido", routine: "orders" };
function playCard(p, i, opts = {}) {
  const a = p.actions || {}, ap = a.approve || {}, open = ["proposed", "escalated"].includes(p.status);
  const v = p.protects || p.value, share = opts.max ? Math.max(v / opts.max, 0.03) : 0;
  const value = p.kind === "question" ? `<b>1 tap</b><span>to answer</span>`
    : `<b>${money(v)}</b><span>${p.protects ? esc(p.protects_label || "sales protected") : "order value"}</span>${opts.max ? `<span class="imp" ${tipAttr([`${money(v)} of ${money(opts.total)}`, `${pct(v / opts.total, 0)} of what today's list protects`])}><i style="width:${share * 100}%"></i></span>` : ""}`;
  let acts = "";
  if (!open) acts = `<span class="chip s-${p.status}">${esc(STATUS[p.status] || p.status)}</span><a class="btn sm" href="#/play/${p.play_id}">Open</a>`;
  else if (p.kind === "question") acts = `<a class="btn primary" href="#/products/${p.sku_code}">Answer</a>`;
  else {
    if (ap.ok) acts += `<button class="btn primary" data-approve="${p.play_id}">Approve</button>`;
    else if (a.escalate && a.escalate.ok && ap.limit) acts += `<a class="btn dark" href="#/play/${p.play_id}">Send to manager</a>`;
    acts += `<a class="btn" href="#/play/${p.play_id}">${ap.ok ? "Details" : "Review"}</a>`;
  }
  const safe = open && ap.ok && p.kind !== "question";
  return `<div class="play ${i === 0 && opts.first ? "first" : ""} ${open ? "" : "done"}" id="card-${p.play_id}">
    <span class="kic k-${p.kind}" aria-hidden="true">${icon(KIND_ICON[p.kind] || "orders", 19)}</span>
    <div class="txt"><div class="tags"><span class="chip k-${p.kind}">${esc(KIND[p.kind] || p.kind)}</span>
      ${i === 0 && opts.first ? `<span class="small b" style="color:var(--navy)">Start here · biggest impact</span>` : ""}
      ${safe ? `<span class="small muted">Inside your limit, safe to approve</span>` : ""}
      ${p.status === "escalated" ? `<span class="chip s-escalated">With a manager${p.escalated_name ? ` · sent by ${esc(p.escalated_name)}` : ""}</span>` : ""}</div>
      <div class="t">${esc(p.title)}</div><div class="w">${esc(p.why || "")}</div></div>
    <div class="num">${value}</div><div class="acts">${acts}</div>
    ${open && !ap.ok && ap.why && p.kind !== "question" ? `<div class="why">${esc(ap.why)}</div>` : ""}</div>`;
}
function wireApprove(after) {
  on("[data-approve]", "click", async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { await decide({ play_id: b.dataset.approve }, "approve"); toast("Approved and logged"); after(); }
    catch (x) { toast(x.message); b.disabled = false; }
  });
}

// ---------- Today: a work queue, grouped by what the planner does ----------
const metaChips = (p) => {
  const m = p.summary, out = [];
  if (m && m.empty_now) out.push(`<span class="mchip red" ${tipAttr(GLOSSARY.empty_now)}><i></i>${plural(m.empty_now, "shelf", "shelves")} empty now</span>`);
  if (m && m.lands) out.push(`<span class="mchip" ${tipAttr([p.kind === "move" ? "When the stock arrives" : "When the order lands", m.lands])}>${p.kind === "move" ? "Arrives" : "Lands"} ${esc(m.lands)}</span>`);
  if (m && m.stores) out.push(`<span class="mchip" ${tipAttr(["Where", m.regions.join(", ")])}>${plural(m.stores, "store")}${m.regions.length > 1 ? ` · ${m.regions.length} regions` : m.regions.length ? ` · ${esc(m.regions[0])}` : ""}</span>`);
  const sc = p.scope;
  if (sc && sc.lines && sc.lines_in < sc.lines) out.push(`<span class="mchip blue" ${tipAttr(["Inside your filter", `${sc.lines_in} of ${sc.lines} lines`, sc.protects_in ? `protecting ${money(sc.protects_in)} of sales` : ""])}>${sc.lines_in} of ${sc.lines} lines in your filter</span>`);
  const ap = (p.actions || {}).approve || {};
  if (p.status === "proposed" && !ap.ok && ap.limit && p.kind !== "question") out.push(`<span class="mchip amber">${money(p.value)} · over your ${money(ap.limit)} limit</span>`);
  if (p.status === "escalated") out.push(`<span class="mchip amber">With a manager${p.escalated_name ? ` · sent by ${esc(p.escalated_name)}` : ""}</span>`);
  if (["approved", "auto_approved", "answered"].includes(p.status)) out.push(`<span class="mchip green">${esc(STATUS[p.status])}${p.decided_name ? ` · ${esc(p.decided_name)}` : ""}</span>`);
  if (p.status === "rejected") out.push(`<span class="mchip red">Rejected${p.decided_name ? ` · ${esc(p.decided_name)}` : ""}</span>`);
  return out.join("");
};
function qrow(p, o) {
  const ap = (p.actions || {}).approve || {}, open = ["proposed", "escalated"].includes(p.status);
  const v = p.protects || p.value;
  let acts = "";
  if (p.kind === "question" && open) acts = `<a class="btn primary sm" href="#/products/${p.sku_code}" data-open>Answer</a>`;
  else if (open && ap.ok) acts = `<button class="btn primary sm" data-approve="${p.play_id}">Approve</button><a class="btn sm" href="#/play/${p.play_id}" data-open>Details</a>`;
  else if (open && p.status === "proposed") acts = `<a class="btn dark sm" href="#/play/${p.play_id}" data-open>Review and send up</a>`;
  else acts = `<a class="btn sm" href="#/play/${p.play_id}" data-open>Open</a>`;
  const val = p.kind === "question" ? `<b>1 tap</b><span>about 2 minutes</span>`
    : `<b>${money(v)}</b><span>${p.protects ? "sales protected" : "order value"}</span><span class="imp"><i style="width:${Math.max(v / o.max, 0.03) * 100}%"></i></span>`;
  return `<div class="qrow ${open ? "" : "done"}" tabindex="0" id="card-${p.play_id}" data-id="${p.play_id}">
    <span class="kic k-${p.kind}" aria-hidden="true">${icon(KIND_ICON[p.kind] || "orders", 17)}</span>
    <div><div class="t"><a href="#/${p.kind === "question" ? `products/${p.sku_code}` : `play/${p.play_id}`}">${esc(p.title)}</a></div>
      <div class="meta"><span class="chip k-${p.kind}">${esc(KIND[p.kind] || p.kind)}</span>${metaChips(p)}</div>
      ${o.detailed && p.why ? `<div class="w">${esc(p.why)}</div>` : ""}</div>
    <div class="v">${val}</div><div class="acts">${acts}</div></div>`;
}
// Filters for Today: department > category > product, region > store. Picking a
// narrower one fills in the broader one; changing a broader one clears what no longer fits.
function filterBar(fo, F, active, scope) {
  const deps = fo.departments, catsOf = (d) => d ? (deps.find(x => x.name === d) || { categories: [] }).categories : deps.flatMap(x => x.categories);
  const cats = [...new Set(catsOf(F.department))].sort();
  const prods = fo.products.filter(p => (!F.department || p.department === F.department) && (!F.category || p.category === F.category));
  const stores = fo.regions.filter(r => !F.region || r.name === F.region).flatMap(r => r.stores);
  const sel = (id, label, all, opts) => `<label class="fsel ${F[id] ? "on" : ""}"><span>${label}</span><select id="f-${id}" aria-label="${label}"><option value="">${all}</option>${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === F[id] ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  return `<div class="fbar" role="group" aria-label="Filter today's work">
    <span class="flead">${icon("filter", 15)}Filter</span>
    ${sel("department", "Department", "All departments", deps.map(d => [d.name, d.name]))}
    ${sel("category", "Category", "All categories", cats.map(c => [c, c]))}
    ${sel("sku", "Product", `All products (${prods.length})`, prods.map(p => [p.sku, p.name]))}
    <span class="fdiv"></span>
    ${sel("region", "Region", "All regions", fo.regions.map(r => [r.name, r.name]))}
    ${sel("store", "Store", `All stores (${stores.length})`, stores.map(x => [x.code, `${x.code} · ${x.name}`]))}
    <span class="fend">${active ? `<button class="btn sm" id="fclear">Clear</button>` : `<span class="muted small" style="padding-bottom:4px">Everything</span>`}</span></div>`;
}
function wireFilters(fo) {
  const F = QSTATE.f, catDep = Object.fromEntries(fo.departments.flatMap(d => d.categories.map(c => [c, d.name])));
  const prod = Object.fromEntries(fo.products.map(p => [p.sku, p]));
  const regOf = Object.fromEntries(fo.regions.flatMap(r => r.stores.map(x => [x.code, r.name])));
  const set = (k, v) => {
    F[k] = v || "";
    if (k === "sku" && v) { F.category = prod[v].category; F.department = prod[v].department; }
    if (k === "category") { if (v) F.department = catDep[v]; if (F.sku && prod[F.sku].category !== v) F.sku = ""; }
    if (k === "department") { if (F.category && catDep[F.category] !== v) F.category = ""; if (F.sku && v && prod[F.sku].department !== v) F.sku = ""; }
    if (k === "store" && v) F.region = regOf[v];
    if (k === "region" && F.store && regOf[F.store] !== v) F.store = "";
    FKEYS.forEach(x => { if (!F[x]) delete F[x]; });
    saveF(F); today();
  };
  FKEYS.forEach(k => { const el = $(`#f-${k}`); if (el) el.onchange = (e) => set(k, e.target.value); });
  const c = $("#fclear"); if (c) c.onclick = () => { QSTATE.f = {}; saveF({}); today(); };
}

const FKEYS = ["department", "category", "sku", "region", "store"];
const loadF = () => { try { return JSON.parse(localStorage.getItem(`pitot.filters.${ME.email}`) || "{}"); } catch { return {}; } };
const saveF = (f) => { try { localStorage.setItem(`pitot.filters.${ME.email}`, JSON.stringify(f)); } catch { } };
const QSTATE = { kind: "all", f: null, detailed: (() => { try { return localStorage.getItem("pitot.detailed") === "1"; } catch { return false; } })() };
async function today() {
  loading("today");
  if (!QSTATE.f) QSTATE.f = loadF();
  const F = QSTATE.f, qs = new URLSearchParams();
  FKEYS.forEach(k => { if (F[k]) qs.set(k, F[k]); });
  const t = await api(`/api/today?${qs}`);
  const active = Object.keys(t.picked || {}).length > 0;
  const plays = t.plays;
  const mine = plays.filter(p => p.status === "proposed");
  if (!active) COUNTS.today = mine.length || null;
  const protects = mine.reduce((s, p) => s + (p.protects || 0), 0);
  const protectsIn = mine.reduce((s, p) => s + (active && p.scope ? p.scope.protects_in : (p.protects || 0)), 0);
  const fo = t.filters, prodName = Object.fromEntries(fo.products.map(x => [x.sku, x.name]));
  const storeName = Object.fromEntries(fo.regions.flatMap(r => r.stores.map(x => [x.code, `${x.code} ${x.name}`])));
  const where = [F.sku ? prodName[F.sku] : F.category || F.department, F.store ? storeName[F.store] : F.region].filter(Boolean).join(", ");
  const hour = new Date().getHours(), hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const first = ME.name.split(" ")[0];
  const n = t.network, wk = t.week, tr = t.trend || { shelves_weekly: [], daily: [] };
  const done = plays.length - mine.length;
  // safe plays can go in one batch; ones over the limit take a note; questions a tap
  const mins = Math.max(1, Math.round(mine.reduce((s, p) => s + (p.kind === "question" ? 2 : ((p.actions || {}).approve || {}).ok ? 1 : 3), 0) / 5) * 5);
  const sw = tr.shelves_weekly.map(w => w.stocked), shDelta = sw.length > 1 ? sw[sw.length - 1] - sw[0] : null;
  const sd = tr.daily.map(d => d.sales), sum = (a) => a.reduce((x, y) => x + y, 0);
  const last7 = sum(sd.slice(-7)), prev7 = sum(sd.slice(-14, -7)), sDelta = prev7 ? last7 / prev7 - 1 : null;
  const rr = t.risk_by_region || [];
  const gsKey = `pitot.gs.${ME.email}`;
  let showGs = true; try { showGs = !localStorage.getItem(gsKey); } catch { }
  const cnt = (k) => plays.filter(p => p.status === "proposed" && (k === "all" || p.kind === k)).length;

  const draw = () => {
    const pass = (p) => QSTATE.kind === "all" || p.kind === QSTATE.kind;
    const vis = plays.filter(pass), max = Math.max(...plays.map(p => p.protects || 0), 1), o = { max, detailed: QSTATE.detailed };
    const byV = (a, b) => (b.protects || 0) - (a.protects || 0);
    const yours = vis.filter(p => p.status === "proposed" && p.kind !== "question" && ((p.actions || {}).approve || {}).ok).sort(byV);
    const up = vis.filter(p => p.status === "proposed" && p.kind !== "question" && !((p.actions || {}).approve || {}).ok).sort(byV);
    const asks = vis.filter(p => p.status === "proposed" && p.kind === "question");
    const withMgr = vis.filter(p => p.status === "escalated").sort(byV);
    const closed = vis.filter(p => !["proposed", "escalated"].includes(p.status));
    const sec = (cls, title, help, list, right, extra = "") => list.length ? `<section class="qsec ${cls}" aria-label="${esc(title)}"><div class="qhead"><h2>${esc(title)}</h2><span class="n">${list.length}</span><span class="s">${help}</span><div class="r">${right}</div></div>${extra}${list.map(p => qrow(p, o)).join("")}</section>` : "";
    const yv = yours.reduce((s, p) => s + p.value, 0), yp = yours.reduce((s, p) => s + (p.protects || 0), 0);
    $("#queue").innerHTML = `
      ${sec("mine", "Yours to approve", `inside your ${money(ME.approve_limit)} limit · protect ${money(yp)} of sales`, yours, yours.length > 1 ? `<button class="btn primary sm" id="allok">Approve all ${yours.length}</button>` : "",
        `<div class="qconfirm" id="okbox" hidden><span>Approve <b>${plural(yours.length, "play")}</b>: ${money(yv)} of orders and moves, protecting ${money(yp)} of sales. Each is logged with your name.</span><button class="btn primary sm" id="okgo">Yes, approve all ${yours.length}</button><button class="btn sm" id="okno">Cancel</button></div>`)}
      ${sec("up", "Over your limit: send to a manager", "a manager decides these; add one line on why", up, up.length > 1 && up.every(p => ((p.actions || {}).escalate || {}).ok) ? `<button class="btn dark sm" id="allup">Send all ${up.length} with one note</button>` : "",
        `<div class="qconfirm" id="upbox" hidden><span>Send <b>${plural(up.length, "play")}</b> (${money(up.reduce((s, p) => s + p.value, 0))}) to a manager. Your note goes with each one.</span><textarea id="upnote" placeholder="e.g. Diwali stock for Mumbai stores; suppliers confirmed delivery dates"></textarea><button class="btn dark sm" id="upgo">Send to a manager</button><button class="btn sm" id="upno">Cancel</button></div>`)}
      ${sec("ask", "Quick questions", "Pitot needs a fact only you know; about 2 minutes each", asks, "")}
      ${sec("", "With a manager", "sent up; you'll see the decision here", withMgr, "")}
      ${closed.length ? `<details class="qsec"><summary class="qhead"><span class="chev">${icon("next", 14)}</span><h2>Done today</h2><span class="n">${closed.length}</span><span class="s">approved, answered or sent automatically</span></summary>${closed.map(p => qrow(p, o)).join("")}</details>` : ""}
      ${vis.length ? "" : `<div class="card pad muted">${active ? `No decisions today for ${esc(where)}. <a href="#/today" id="fclear2">Clear the filters</a> to see all ${t.scope.plays_all}.` : "Nothing matches these filters."}</div>`}`;
    const fc2 = $("#fclear2"); if (fc2) fc2.onclick = (e) => { e.preventDefault(); QSTATE.f = {}; saveF({}); today(); };
    $$(".seg [data-kind]").forEach(b => b.classList.toggle("on", b.dataset.kind === QSTATE.kind));
    $$(".seg [data-view]").forEach(b => b.classList.toggle("on", (b.dataset.view === "detailed") === QSTATE.detailed));
    wireApprove(today);
    const ok = $("#allok"); if (ok) ok.onclick = () => { $("#okbox").hidden = false; };
    const okno = $("#okno"); if (okno) okno.onclick = () => { $("#okbox").hidden = true; };
    const okgo = $("#okgo"); if (okgo) okgo.onclick = async () => {
      okgo.disabled = true; let n2 = 0;
      for (const p of yours) { try { await decide(p, "approve"); n2++; } catch (x) { toast(`${p.play_id}: ${x.message}`); } }
      toast(`Approved ${plural(n2, "play")} and logged them`); today();
    };
    const allup = $("#allup"); if (allup) allup.onclick = () => { $("#upbox").hidden = false; $("#upnote").focus(); };
    const upno = $("#upno"); if (upno) upno.onclick = () => { $("#upbox").hidden = true; };
    const upgo = $("#upgo"); if (upgo) upgo.onclick = async () => {
      const note = $("#upnote").value.trim(); if (!note) { toast("Add a short note for the manager"); $("#upnote").focus(); return; }
      upgo.disabled = true; let n2 = 0;
      for (const p of up) { try { await decide(p, "escalate", note); n2++; } catch (x) { toast(`${p.play_id}: ${x.message}`); } }
      toast(`Sent ${plural(n2, "play")} to a manager with your note`); today();
    };
  };

  shell("today", `
    ${showGs && ME.role === "planner" ? `<div class="gs" id="gs"><div style="flex:1"><h2>Your mornings with Pitot</h2>
      <ol><li><b>Approve the safe ones</b>Plays inside your limit sit at the top. If they look right, approve them all at once.</li>
        <li><b>Send the big ones up</b>Over your limit? Add one line for the manager. They decide from their phone.</li>
        <li><b>Answer quick questions</b>Pitot asks only for facts it can't see, like a promotion it wasn't told about.</li>
        <li><b>Find anything</b>Press ⌘K for any product, store or play, or to ask Eido a question.</li></ol></div>
      <button class="x" id="gsx">Got it</button></div>` : ""}
    <div class="spread" style="align-items:center">
      <div style="flex:1 1 520px"><div class="kicker">${longDay(t.as_of)}${demoTag()}</div>
        <h1>${hello}, ${esc(first)}. ${mine.length ? `${plural(mine.length, "decision needs", "decisions need")} you${active ? ` in ${esc(where)}` : ""}.` : active ? `Nothing needs you in ${esc(where)}.` : "Nothing needs you right now."}</h1>
        <p class="lead">${active ? `Showing ${plural(plays.length, "decision")} of the ${t.scope.plays_all} today that touch ${plural(t.scope.products, "product")} in ${plural(t.scope.stores, "store")}. ` : ""}${mine.length ? `About ${plural(mins, "minute")}.${protectsIn > 0 ? ` ${active ? "Their lines in your filter protect" : "Together they protect"} <b>${money(protectsIn)}</b> of sales.` : ""}` : "Everything is decided."} Pitot already sent ${plural(t.routine.lines, "routine reorder line")}${active ? " here" : ""} on its own.</p></div>
      <div class="card pad-s progcard">${ring(plays.length ? done / plays.length : 1, { size: 60, stroke: 7, color: "#F2A93B", label: `${done}/${plays.length}`, fs: 14 })}
        <div><b>${done ? `${done} of ${plays.length} done` : "Not started yet"}</b><div class="muted small">${mine.length ? `about ${mins} min left` : "all clear for today"}</div></div></div>
    </div>
    ${filterBar(fo, F, active, t.scope)}
    <div class="tiles">
      ${tile({ l: "Sales at risk", help: "at_risk", icon: "network", iconBg: "#FDECEC", iconInk: "#B42318", v: money(n.sales_at_risk), cls: "short", s: `${plural(n.running_out, "store × product line")} run out before delivery` })}
      ${tile({ l: "Today's list protects", help: "protects", icon: "approvals", v: money(protectsIn), s: `of sales${active ? " in your filter" : ""}, ${mine.length === 1 ? "if it's approved" : `if all ${mine.length} are approved`}` })}
      ${tile({ l: "Shelves stocked", help: "shelves", icon: "check", v: pct(n.shelves), spark: sw, s: `last 7 days · ${sw.length}-week trend`,
        delta: shDelta != null ? { text: `${shDelta >= 0 ? "+" : "−"}${Math.abs(shDelta * 100).toFixed(1)} pts`, good: shDelta >= 0.0005 ? true : shDelta <= -0.0005 ? false : null } : null })}
      ${tile({ l: "Net sales, 7 days", icon: "results", v: money(last7), spark: sd, sparkColor: "#2370CD", s: "vs the 7 days before", delta: sDelta != null ? { text: spct(sDelta, 1), good: sDelta >= 0 } : null })}
    </div>
    <div class="cols">
      <div class="main">
        <div class="qtools">
          <div class="seg" role="group" aria-label="Show">${[["all", "All"], ["order", "Restock"], ["move", "Move"], ["question", "Questions"]].map(([k, l]) => `<button data-kind="${k}">${l}<em>${cnt(k)}</em></button>`).join("")}</div>
          <div class="seg" role="group" aria-label="Detail"><button data-view="compact">Compact</button><button data-view="detailed">With reasons</button></div>
          <span class="hint"><kbd>J</kbd><kbd>K</kbd> move <kbd>A</kbd> approve <kbd>↵</kbd> open</span>
        </div>
        <div id="queue" style="display:flex;flex-direction:column;gap:14px"></div>
      </div>
      <aside class="aside">
        <div class="card pad"><div class="hd2"><h2>Where the risk is</h2></div><p class="sub2">Sales at risk before the next deliveries, by region</p>
          ${hbars(rr.map(r => ({ l: r.region, v: r.at_risk, c: "#D64545", href: `#/network` })), money)}
          <div class="row" style="margin-top:14px;gap:8px"><span class="muted small">Money in extra stock ${helpDot("excess")}</span><b class="extra" style="margin-left:auto">${money(n.excess)}</b></div>
          <a href="#/network" class="btn block" style="margin-top:14px">See it on the network map</a></div>
        <div class="card pad"><div class="row" style="gap:14px;align-items:center">${ring(1, { size: 48, stroke: 6, color: "#13853A", label: "✓", fs: 17 })}
          <div><h2>Done for you overnight ${helpDot("routine")}</h2><div class="muted small">${plural(t.routine.lines, "line")} · ${money(t.routine.value)} · ${t.routine.stores} stores</div></div></div>
          <p class="muted small" style="line-height:19px;margin-top:10px">Each under ${money(t.routine.max_line)}, for normal demand, from a reliable supplier.</p>
          <div class="row" style="margin-top:8px;font-size:13px;font-weight:600;gap:16px"><a href="#/routine">See them</a><a href="#/rules">The rules</a></div></div>
        ${t.tasks.open ? `<div class="card pad"><h2 style="margin-bottom:6px">In the stores</h2><p class="muted" style="line-height:20px"><b style="color:var(--ink)">${t.tasks.open} tasks</b> open in ${t.tasks.stores} stores: shelf checks, deliveries and transfers. <a href="#/tasks">See them</a></p></div>` : ""}
        <a class="dark-card" href="#/results"><div class="k">THIS WEEK</div>
          <div class="t">${wk.approved ? `Your team approved ${plural(wk.approved, "play")}, protecting ${money(wk.protected)} of sales` : "Results build up as your team approves plays"}</div>
          <div class="s">See what worked →</div></a>
      </aside></div>`);
  draw();
  $$(".seg [data-kind]").forEach(b => b.onclick = () => { QSTATE.kind = b.dataset.kind; draw(); });
  $$(".seg [data-view]").forEach(b => b.onclick = () => { QSTATE.detailed = b.dataset.view === "detailed"; try { localStorage.setItem("pitot.detailed", QSTATE.detailed ? "1" : "0"); } catch { } draw(); });
  wireFilters(fo);
  const gx = $("#gsx"); if (gx) gx.onclick = () => { try { localStorage.setItem(gsKey, "1"); } catch { } $("#gs").remove(); };
}

// J/K to move through a queue, A to approve, Enter to open (Today and Approvals)
document.addEventListener("keydown", (e) => {
  if (!ME || document.querySelector(".overlay") || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName || "") || e.metaKey || e.ctrlKey || e.altKey) return;
  const rows = $$(".qrow"); if (!rows.length) return;
  const cur = rows.indexOf(document.activeElement);
  if (e.key === "j" || e.key === "k") { e.preventDefault(); const nx = rows[Math.min(Math.max(cur + (e.key === "j" ? 1 : -1), 0), rows.length - 1)] || rows[0]; nx.focus(); nx.scrollIntoView({ block: "nearest" }); }
  else if (cur >= 0 && e.key === "a") { const b = rows[cur].querySelector("[data-approve]"); if (b) { e.preventDefault(); b.click(); } }
  else if (cur >= 0 && e.key === "Enter" && e.target === rows[cur]) { const l = rows[cur].querySelector("[data-open]"); if (l) { e.preventDefault(); l.click(); } }
});

// ---------- Approvals (head of supply) ----------
async function approvals() {
  loading("approvals");
  const [ps, all] = await Promise.all([api("/api/plays?view=approvals"), api("/api/plays?view=today")]);
  COUNTS.approvals = ps.length || null;
  const coming = all.filter(p => p.status === "proposed" && p.needs_role === "manager");
  const total = ps.reduce((s, p) => s + p.value, 0);
  const card = (p, i) => {
    const a = p.actions || {};
    return `<div class="approval" id="ap-${p.play_id}">
      <div class="row">${a.approve && a.approve.ok ? `<label class="pick"><input type="checkbox" data-pick="${p.play_id}" data-v="${p.value}"> Select</label>` : ""}<span class="chip k-${p.kind}">${esc(KIND[p.kind])}</span><span class="small muted">${esc(p.play_id)}</span><b style="margin-left:auto;font-size:22px">${money(p.value)}</b></div>
      <div style="font-size:17px;font-weight:700;line-height:24px">${esc(p.title)}</div>
      <div class="meta" style="display:flex;flex-wrap:wrap;gap:6px">${metaChips({ ...p, status: "proposed", actions: {} })}</div>
      ${ME.approve_limit ? `<div><div class="row small" style="margin-bottom:5px"><span class="muted">Against your ${money(ME.approve_limit)} limit</span><b style="margin-left:auto">${pct(p.value / ME.approve_limit, 0)}</b></div>
        <div class="progress" ${tipAttr([`${money(p.value)} of your ${money(ME.approve_limit)} limit per play`])}><i style="width:${Math.min(p.value / ME.approve_limit, 1) * 100}%;background:${p.value > ME.approve_limit ? "#D64545" : "#F2A93B"}"></i></div></div>` : ""}
      <div class="muted" style="line-height:20px">${esc(p.why || "")}</div>
      <div class="facts"><div><span>Protects</span><b>${money(p.protects)} of sales</b></div><div><span>Stores</span><b>${p.stores || "–"}</b></div>
        <div><span>${p.status === "escalated" ? "Sent up by" : "Status"}</span><b>${p.status === "escalated" ? esc(p.escalated_name || "a planner") : "Not sent up yet"}</b></div><div><span>Data as of</span><b>${day(p.as_of)}</b></div></div>
      ${p.note ? `<div class="quote">"${esc(p.note)}" · ${esc(p.escalated_name || "")}</div>` : ""}
      <div class="row">
        ${a.approve && a.approve.ok ? `<button class="btn primary" style="flex:1 1 160px;min-height:46px" data-ok="${p.play_id}">Approve ${money(p.value)}</button>` : `<span class="err">${esc((a.approve || {}).why || "")}</span>`}
        <a class="btn" style="flex:1 1 120px;min-height:46px" href="#/play/${p.play_id}">Approve less</a>
        <button class="btn" style="flex:1 1 120px;min-height:46px" data-no="${p.play_id}">Send back</button></div>
      <div class="rej" id="rej-${p.play_id}" hidden><label class="f">Why are you sending it back? The planner sees this.<textarea id="why-${p.play_id}"></textarea></label>
        <div class="row" style="margin-top:8px"><button class="btn dark" data-reject="${p.play_id}">Send back with this reason</button></div></div></div>`;
  };
  shell("approvals", `<div class="phone" style="max-width:640px">
    <div class="phonehead"><div class="k">${esc(ME.name)} · ${esc(ME.role_label)}</div>
      <div class="t">${ps.length ? `${plural(ps.length, "play needs", "plays need")} your OK` : coming.length ? `Nothing sent up yet · ${plural(coming.length, "big play")} on the way` : "Nothing waiting for you"}</div>
      <div class="k" style="margin-top:6px">${ps.length ? `${money(total)} in all · your limit is ${money(ME.approve_limit)} per play` : "Plays over a planner's limit come here, with their note."}</div></div>
    ${ps.length + coming.length ? (() => { const L = [...ps, ...coming], tot = L.reduce((a, p) => a + p.value, 0), SH = ["#0B2545", "#2370CD", "#9DC8F7", "#8A94A6", "#CBD2DC"];
      return `<div class="card pad"><div class="row"><b>${money(tot)}</b><span class="muted">across ${plural(L.length, "play")} waiting for a manager</span></div>
        <div style="margin-top:10px">${stackBar(L.map((p, k) => ({ v: p.value, c: SH[Math.min(k, 4)], tip: [p.title, money(p.value), p.status === "escalated" ? `Sent up by ${p.escalated_name || "a planner"}` : "Not sent up yet"] })), { h: 12 })}</div>
        <div class="keyrow">${L.slice(0, 4).map((p, k) => `<span><i style="background:${SH[Math.min(k, 4)]}"></i>${esc(p.title.split(":")[0].replace(/^Order from /, ""))} <b>${money(p.value)}</b></span>`).join("")}</div></div>`; })() : ""}
    ${ps.map(card).join("")}
    ${coming.length ? `<div style="margin-top:8px"><h2>Over a planner's limit, not sent up yet · ${coming.length}</h2><p class="muted" style="margin-top:4px">These need a manager's OK. You can decide them now, or wait for the planner's note.</p></div>${coming.map(card).join("")}` : ""}
    ${ps.length || coming.length ? "" : `<a class="btn" href="#/today">See today's plays</a>`}
    <div class="batchbar" id="batch" hidden><span><b id="bn"></b><div class="small" style="color:#C9D4E5" id="bv"></div></span><button class="btn sm" id="bclear" style="background:transparent;color:#fff;border-color:rgba(255,255,255,.3)">Clear</button><button class="btn primary" id="bgo" style="margin-left:0">Approve selected</button></div></div>`);
  const picked = () => $$("[data-pick]").filter(x => x.checked);
  const sync = () => { const P = picked(); $("#batch").hidden = !P.length; $$("[data-pick]").forEach(x => x.closest(".approval").classList.toggle("picked", x.checked));
    if (P.length) { $("#bn").textContent = `${plural(P.length, "play")} selected`; $("#bv").textContent = `${money(P.reduce((s2, x) => s2 + +x.dataset.v, 0))} in all · each logged with your name`; } };
  on("[data-pick]", "change", sync);
  if ($("#bclear")) $("#bclear").onclick = () => { $$("[data-pick]").forEach(x => { x.checked = false; }); sync(); };
  if ($("#bgo")) $("#bgo").onclick = async () => { const P = picked(); $("#bgo").disabled = true; let k = 0;
    for (const x of P) { try { await decide({ play_id: x.dataset.pick }, "approve"); k++; } catch (er) { toast(er.message); } }
    toast(`Approved ${plural(k, "play")}. The planners see it now.`); approvals(); };
  on("[data-ok]", "click", async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { await decide({ play_id: b.dataset.ok }, "approve"); toast("Approved. The planner sees it now."); approvals(); } catch (x) { toast(x.message); b.disabled = false; }
  });
  on("[data-no]", "click", (e) => { const r = $(`#rej-${e.currentTarget.dataset.no}`); r.hidden = !r.hidden; if (!r.hidden) r.querySelector("textarea").focus(); });
  on("[data-reject]", "click", async (e) => {
    const id = e.currentTarget.dataset.reject;
    try { await decide({ play_id: id }, "reject", $(`#why-${id}`).value); toast("Sent back with your reason"); approvals(); } catch (x) { toast(x.message); }
  });
}

// ---------- a play in full ----------
function parseArrives(s, asOf) {
  if (!s) return null;
  const d = new Date(`${s.replace(/^\w+\s/, "")} ${String(asOf).slice(0, 4)}`), base = new Date(String(asOf).slice(0, 10) + "T00:00:00");
  if (isNaN(d)) return null;
  let diff = Math.round((d - base) / 864e5); if (diff < -200) diff += 365;
  return Math.max(diff, 0);
}
function burndown(p, lines, keep) {
  const stores = {};
  lines.forEach(l => {
    const rate = l.days_after > l.days_before ? l.qty / (l.days_after - l.days_before) : null;
    if (!rate || l.days_before == null) return;
    const k = l.to_store || l.from_store; const s = stores[k] || (stores[k] = { oh: l.days_before * rate, rate, add: [] });
    s.add.push({ q: keep.has(l.line_no) ? l.qty : 0, at: parseArrives(l.arrives, p.as_of) ?? 2 });
  });
  const vals = Object.values(stores); if (!vals.length) return null;
  const H = Math.min(Math.max(8, Math.max(...vals.flatMap(s => s.add.map(a => a.at))) + 6), 16);
  const withIt = [], without = [], labels = [];
  for (let t = 0; t <= H; t++) {
    labels.push(t === 0 ? "Today" : `Day ${t}`);
    without.push(vals.reduce((s, v) => s + Math.max(v.oh - v.rate * t, 0), 0));
    withIt.push(vals.reduce((s, v) => s + Math.max(v.oh + v.add.filter(a => t >= a.at).reduce((x, a) => x + a.q, 0) - v.rate * t, 0), 0));
  }
  const emptyDays = (arr) => arr.filter(v => v < 1).length;
  const lands = Math.min(...vals.flatMap(s => s.add.filter(a => a.q > 0).map(a => a.at)), H + 1);
  // the first day the shelves go (nearly) empty without the play: under 5% of today's stock
  const floor = Math.max(without[0] * 0.05, 1), emptyFrom = without.findIndex(v => v <= floor);
  return { labels, withIt, without, stores: vals.length, H, emptyWith: emptyDays(withIt), emptyWithout: emptyDays(without), lands: lands <= H ? lands : null, emptyFrom };
}

// days of stock before → after, on a 0–21 day scale
const daysBar = (a, b) => { const m = 21, x = (v) => Math.min(Math.max(v, 0), m) / m * 100;
  return `<span class="ib" ${tipAttr([`${num(a, 1)} → ${num(b, 1)} days of stock`])}><i style="left:0;width:${x(a)}%;background:#D64545"></i><i style="left:${x(a)}%;width:${Math.max(x(b) - x(a), 0)}%;background:#0B2545"></i></span>`; };
async function playDetail(id) {
  loading("today");
  const p = await api(`/api/plays/${encodeURIComponent(id)}`);
  const a = p.actions || {}, open = ["proposed", "escalated"].includes(p.status);
  const lines = p.lines || [];
  const keep = new Set(lines.filter(l => !l.excluded).map(l => l.line_no));
  let showAll = lines.length <= 12;
  const draw = () => {
    const kept = lines.filter(l => keep.has(l.line_no));
    const value = kept.reduce((s, l) => s + (l.value || 0), 0), protects = kept.reduce((s, l) => s + (l.protects || 0), 0), units = kept.reduce((s, l) => s + (l.qty || 0), 0);
    const ap = a.approve || {};
    const within = ap.ok || (ap.limit && value <= ap.limit && value > 0);
    const partial = keep.size < lines.length;
    const bd = burndown(p, lines, keep);
    const isMove = p.kind === "move";
    const verb = isMove ? "moves" : p.kind === "order" ? "order lines" : "lines";
    const actsHtml = !open ? `<span class="chip s-${p.status}" style="align-self:flex-start">${esc(STATUS[p.status])}</span>
        ${p.decided_name ? `<p class="muted small">${esc(p.decided_name)} · ${when(p.decided_at)}</p>` : ""}${p.note ? `<div class="quote">"${esc(p.note)}"</div>` : ""}`
      : p.kind === "question" ? `<a class="btn primary block" href="#/products/${p.sku_code}">Answer on the product page</a>`
      : (!within && a.escalate && a.escalate.ok
      ? `<button class="btn primary block" id="up" style="min-height:46px">Send to a manager</button>
         <p class="small muted" style="line-height:18px">${money(value)} is over your ${money(ap.limit || ME.approve_limit)} limit, so a manager decides. Or untick lines until it's inside your limit, and approve those yourself.</p>`
      : `<button class="btn primary block" id="go" ${within && keep.size ? "" : "disabled"} style="min-height:46px">Approve ${partial ? `${keep.size} of ${lines.length} ${verb}` : plural(lines.length, verb.slice(0, -1), verb)}</button>
         ${!within && ap.why ? `<p class="small err">${esc(ap.why)}</p>` : ""}
         ${a.escalate && a.escalate.ok ? `<button class="btn dark block" id="up">Send to a manager</button>` : ""}`)
      + `
         ${a.reject && a.reject.ok ? `<button class="btn block" id="no">Reject</button>` : ""}
         <div id="txtbox" hidden><label class="f"><span id="txtlabel"></span><textarea id="txt"></textarea></label><button class="btn dark block" id="txtgo" style="margin-top:8px"></button></div>
         <a class="btn ghost" href="#/${ME.role === "manager" ? "approvals" : "today"}">Not now</a>
         <p class="small muted">Every action is logged with your name and the time.</p>`;
    const rows = (showAll ? lines : lines.slice(0, 12)).map(l => `<tr class="${keep.has(l.line_no) ? "" : "off"}" style="${keep.has(l.line_no) ? "" : "opacity:.45"}">
        ${open && p.kind !== "question" ? `<td><input type="checkbox" data-line="${l.line_no}" ${keep.has(l.line_no) ? "checked" : ""} aria-label="Include line ${l.line_no}" style="width:18px;height:18px;accent-color:var(--navy)"></td>` : ""}
        ${isMove ? `<td><b>${esc(l.from_name)}</b><div class="sub">${esc(l.from_region || "")}</div></td>` : ""}
        <td><b>${esc(l.to_name || l.from_name)}</b><div class="sub">${esc(l.to_region || l.from_region || "")}</div></td>
        <td>${esc(l.product_name)}</td><td class="r b">${num(l.qty)}</td>
        <td class="nowrap">${l.days_before != null ? `<span class="${l.days_before < 3 ? "short b" : ""}">${num(l.days_before, 1)}</span> → <b>${num(l.days_after, 1)} days</b>${daysBar(l.days_before, l.days_after)}` : "–"}</td>
        <td class="nowrap">${esc(l.arrives || "")}</td><td class="r">${money(l.protects || l.value)}</td></tr>`).join("");
    shell(ME.role === "manager" ? "approvals" : "today", `
      <div><a class="btn sm" href="#/${ME.role === "manager" ? "approvals" : "today"}">${icon("back", 16)} Back</a></div>
      <div class="cols">
        <div class="main">
          <div><div class="row"><span class="chip k-${p.kind}">${esc(KIND[p.kind])}</span><span class="small muted">${esc(p.play_id)} · data of ${day(p.as_of)}</span>
            ${p.status === "escalated" ? `<span class="chip s-escalated">Sent up by ${esc(p.escalated_name || "a planner")}</span>` : ""}</div>
            <h1 style="margin-top:10px">${esc(p.title)}</h1><p class="lead">${esc(p.why || "")}</p>
            ${lines.length ? (() => { const empty = kept.filter(l => l.days_before != null && l.days_before < 1).length, st = new Set(kept.map(l => l.to_store || l.from_store)).size, rg = new Set(kept.map(l => l.to_region || l.from_region).filter(Boolean)).size;
              const arr = kept.map(l => l.arrives).filter(Boolean).sort((x, y) => (parseArrives(x, p.as_of) ?? 99) - (parseArrives(y, p.as_of) ?? 99))[0];
              return `<div class="glance"><div class="${empty ? "red" : ""}">Shelves empty now ${helpDot("empty_now")}<b>${empty ? plural(empty, "line") : "None"}</b></div><div>${isMove ? "Arrives" : "Lands"}<b>${esc(arr || "–")}</b></div>
                <div>Covers<b>${plural(st, "store")}${rg > 1 ? ` · ${rg} regions` : ""}</b></div><div class="${ME.approve_limit && value > ME.approve_limit ? "amber" : ""}">Your limit ${helpDot("limit")}<b>${ME.approve_limit ? `${money(ME.approve_limit)}${value > ME.approve_limit ? ` · this is ${money(value)}` : " · inside it"}` : "Can't approve"}</b></div></div>`; })() : ""}
            ${p.note && p.status === "escalated" ? `<div class="quote" style="margin-top:12px">"${esc(p.note)}" · ${esc(p.escalated_name || "")}</div>` : ""}</div>
          ${bd ? `<div class="card pad"><h2>Why Pitot suggests this</h2><p class="muted small" style="margin:4px 0 12px">Units on the shelf across the ${bd.stores} stores this play covers, next ${bd.H} days</p>
            ${lineChart({ labels: bd.labels, series: [{ name: "If we do nothing", values: bd.without, color: "#D64545", dash: "6 5" }, { name: partial ? "With the ticked lines" : "With this play", values: bd.withIt, color: "#0B2545", area: true, width: 2.5 }],
              yMin: 0, height: 250, yfmt: (v) => num(v), tipfmt: (v) => `${num(v)} units`,
              shade: bd.emptyFrom > 0 ? { from: bd.emptyFrom, to: bd.H, label: "Shelves empty without it" } : null,
              marker: bd.lands != null ? { i: bd.lands, label: isMove ? "Stock arrives" : "Order lands" } : null, aria: "Units on the shelf, with and without this play" })}
            ${legendRow([["#0B2545", partial ? "With the ticked lines" : "With this play", "line"], ["#D64545", "If we do nothing", true], ["#FDECEC", "Shelves empty without it"]])}</div>` : ""}
          ${p.kind !== "question" && lines.length ? `<div class="card pad"><h2 style="margin-bottom:12px">Options Pitot compared</h2>
            <div style="display:flex;flex-direction:column;gap:10px">
              <div class="row" style="border:2px solid var(--navy);border-radius:10px;padding:12px 14px"><b>${isMove ? "Move the stock" : p.kind === "order" ? "Order now" : "Discount it"}</b><span class="chip" style="background:var(--navy);color:#fff">BEST</span>
                <span class="muted small" style="flex:1 1 260px">${isMove ? `About ${money(units * 5)} in van and handling. No new order, and the stores giving stock keep enough.` : p.kind === "order" ? `Lands ${esc(lines[0].arrives || "")}. Covers ${plural(new Set(lines.map(l => l.to_store)).size, "store")} until the next order.` : "Frees cash tied up in slow stock."}</span><b>${money(isMove ? units * 5 : value)}</b></div>
              <div class="row" style="border:1px solid var(--line);border-radius:10px;padding:12px 14px"><b>Do nothing</b><span class="muted small" style="flex:1 1 260px">${bd ? `${bd.emptyWithout ? `Shelves go empty for ${plural(bd.emptyWithout, "day")} in the next ${bd.H}.` : "Stock runs very low before the next delivery."}` : "The gap stays open."}</span><b class="short">−${money(p.protects)}</b></div>
            </div></div>` : ""}
          ${lines.length ? `<div class="card scroll"><div class="cardhead"><h2>${isMove ? "The moves" : "The lines"}</h2>
              <span class="kicker">${open && p.kind !== "question" ? "Untick any you don't want; the totals update." : ""}</span></div>
            <table class="tbl"><thead><tr>${open && p.kind !== "question" ? "<th></th>" : ""}${isMove ? "<th>From</th>" : ""}<th>${isMove ? "To" : "Store"}</th><th>Product</th><th class="r">Units</th><th>Days of stock at the store</th><th>Arrives</th><th class="r">Protects</th></tr></thead>
            <tbody>${rows}</tbody></table>
            ${!showAll ? `<div class="pad-s"><button class="btn sm" id="all">Show all ${lines.length}</button></div>` : ""}</div>` : ""}
          ${(p.history || []).length ? `<div class="card pad"><h2 style="margin-bottom:10px">History</h2>${p.history.map(h => `<div class="row" style="padding:8px 0;border-bottom:1px solid var(--line2);font-size:13px"><span class="muted" style="flex:0 0 130px">${when(h.logged_at)}</span><b>${esc(h.user_name)}</b><span class="muted">(${esc(h.role)})</span><span>${esc(h.action.replace(/_/g, " "))}</span>${h.detail ? `<span class="muted">"${esc(h.detail)}"</span>` : ""}</div>`).join("")}</div>` : ""}
        </div>
        <aside class="aside" style="position:sticky;top:20px">
          <div class="card pad" style="display:flex;flex-direction:column;gap:12px">
            <div class="kicker">${open ? "You're approving" : "Decision"}</div>
            ${p.kind !== "question" ? `<div style="font-size:15px;font-weight:600">${plural(keep.size, verb.slice(0, -1), verb)} · ${num(units)} units</div>
            <div><span class="muted">Protects </span><b style="font-size:24px">${money(protects)}</b><div class="muted small">of sales · ${isMove ? "stock value moved" : "order value"} ${money(value)}</div></div>` : ""}
            ${actsHtml}</div>
        </aside></div>`);
    on("[data-line]", "change", (e) => { const n = +e.target.dataset.line; e.target.checked ? keep.add(n) : keep.delete(n); draw(); });
    const all = $("#all"); if (all) all.onclick = () => { showAll = true; draw(); };
    const go = $("#go");
    if (go) go.onclick = async () => {
      go.disabled = true;
      try { await decide(p, "approve", "", lines.filter(l => !keep.has(l.line_no)).map(l => l.line_no)); toast(partial ? `Approved ${keep.size} of ${lines.length} lines` : "Approved and logged"); playDetail(id); }
      catch (x) { toast(x.message); go.disabled = false; }
    };
    const ask = (label, button, action) => { $("#txtbox").hidden = false; $("#txtlabel").textContent = label; $("#txtgo").textContent = button; $("#txt").focus();
      $("#txtgo").onclick = async () => { try { await decide(p, action, $("#txt").value); toast(action === "escalate" ? "Sent to a manager with your note" : "Rejected. The reason is logged."); playDetail(id); } catch (x) { toast(x.message); } }; };
    const up = $("#up"); if (up) up.onclick = () => ask("A short note for the manager", "Send with this note", "escalate");
    const no = $("#no"); if (no) no.onclick = () => ask("Why? The planner sees this.", "Reject with this reason", "reject");
  };
  draw();
}

// ---------- routine reorders ----------
async function routine() {
  loading("today");
  const ps = await api("/api/plays?view=routine");
  shell("today", `<div><a class="btn sm" href="#/today">${icon("back", 16)} Back</a></div>
    <div><div class="kicker">Done for you${demoTag()}</div><h1>Routine reorders Pitot sent on its own</h1>
      <p class="lead">Every line met the auto-order rule: small, normal demand, a reliable supplier, and the store won't run out before delivery. They're in the approved file for your ERP team.</p></div>
    <div class="card scroll"><table class="tbl"><thead><tr><th>Order</th><th>Supplier</th><th class="r">Stores</th><th class="r">Value</th><th></th></tr></thead><tbody>
      ${ps.map(p => `<tr class="click" data-href="#/play/${p.play_id}"><td><b>${esc(p.title)}</b><div class="sub">${esc(p.why || "")}</div></td><td>${esc(p.supplier_code || "")}</td><td class="r">${p.stores || ""}</td><td class="r b">${money(p.value)}</td><td><a class="btn sm" href="#/play/${p.play_id}">Lines</a></td></tr>`).join("") || `<tr><td colspan="5">Nothing went out automatically today.</td></tr>`}</tbody></table></div>`);
}
