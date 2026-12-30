// Compass: which products each store carries, and how much shelf they get.
// Range reviews, a plan, Range map, Stores, Store groups, Range builder, Did it work?, Range rules.
"use strict";

Object.assign(I, {
  compass: '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
  shelf: '<path d="M3 5h18M3 12h18M3 19h18"/><path d="M6 5v4M10 5v4M15 12v4M18 12v4M7 12v4"/>',
  groups: '<circle cx="8" cy="9" r="3"/><circle cx="16" cy="9" r="3"/><path d="M3 19c.8-3 2.8-4.5 5-4.5s4.2 1.5 5 4.5M11 19c.8-3 2.8-4.5 5-4.5s4.2 1.5 5 4.5"/>',
  build: '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><path d="M16.5 13v7M13 16.5h7"/>',
  check2: '<circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/>',
});
const COMPASS_MARK = (s = 18, ink = "#fff") => `<svg width="${s}" height="${s}" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="6.6" fill="none" stroke="${ink}" stroke-width="1.6"/><path d="M11.9 6.1 10.1 10.1 6.1 11.9 7.9 7.9z" fill="#F2A93B"/><circle cx="9" cy="9" r="1" fill="${ink}"/></svg>`;
const CAT_ICON = { "Baby care": "store", "Personal care": "eido", "Home & hygiene": "today", Beverages: "products", Snacks: "products" };
const CMP = { f: null, kind: "all", detailed: false, store: null, cat: null, mapcat: null, mapgroup: "" };
const cmpKey = () => `compass.filters.${ME.email}`;
const cmpLoadF = () => { try { return JSON.parse(localStorage.getItem(cmpKey()) || "{}"); } catch { return {}; } };
const cmpSaveF = (f) => { try { localStorage.setItem(cmpKey(), JSON.stringify(f)); } catch { } };
const OPC = { drop: ["Drop", "red"], add: ["Add", "green"], more: ["More room", "blue"], less: ["Less room", ""] };
const PST = { proposed: "Waiting for you", escalated: "With a manager", approved: "Approved", rejected: "Turned down", expired: "Replaced by a newer review" };
const qcat = (q) => q && q.startsWith("category=") ? q.slice(9) : null;   // the router has decoded it already; "&" stays in the name
const yr = (v) => `${money(v)} a year`;
const sgn = (v) => (v >= 0 ? "+" : "−") + money(Math.abs(v));
function cmpErr(active, x) {
  shell(active, `<div class="card pad"><h2>Compass can't show this yet</h2><p class="muted" style="margin-top:6px;line-height:21px">${esc(x.message)}</p>
    ${can("upload_data") ? `<a class="btn" style="margin-top:12px" href="#/data">Go to Files and builds</a>` : ""}</div>`);
}
const opChips = (ops) => ops.map(o => `<span class="mchip ${OPC[o.op][1]}">${OPC[o.op][0]}: ${esc(o.name)}${o.op === "add" ? ` · ${o.facings_to} facings` : o.op === "more" || o.op === "less" ? ` · ${o.facings_from}→${o.facings_to}` : ""}</span>`).join("");

// filter bar: category, store group, region > store
function cmpFilterBar(fo, F, keys = ["category", "group", "region", "store"]) {
  const stores = fo.regions.filter(r => !F.region || r.name === F.region).flatMap(r => r.stores);
  const opts = { category: ["Category", "All categories", fo.categories.map(c => [c, c])],
    group: ["Store group", "All store groups", fo.groups.map(g => [g.id, `${g.name} (${g.n})`])],
    region: ["Region", "All regions", fo.regions.map(r => [r.name, r.name])],
    store: ["Store", `All stores (${stores.length})`, stores.map(x => [x.code, `${x.code} · ${x.name}`])] };
  const sel = (id) => { const [label, all, os] = opts[id]; return `<label class="fsel ${F[id] ? "on" : ""}"><span>${label}</span><select id="mf-${id}"><option value="">${all}</option>${os.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(F[id] || "") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`; };
  const active = keys.some(k => F[k]);
  return `<div class="fbar" style="grid-template-columns:auto repeat(2,minmax(0,1fr)) auto repeat(${keys.length - 2},minmax(0,1fr)) auto">
    <span class="flead">${icon("filter", 15)}Filter</span>${keys.slice(0, 2).map(sel).join("")}<span class="fdiv"></span>${keys.slice(2).map(sel).join("")}
    <span class="fend">${active ? `<button class="btn sm" id="mf-clear">Clear</button>` : `<span class="muted small" style="padding-bottom:4px">Everything</span>`}</span></div>`;
}
function wireCmpFilters(fo, F, again, save = true) {
  const regOf = Object.fromEntries(fo.regions.flatMap(r => r.stores.map(x => [x.code, r.name])));
  ["category", "group", "region", "store"].forEach(k => {
    const el = $(`#mf-${k}`); if (!el) return;
    el.onchange = (e) => {
      F[k] = e.target.value;
      if (k === "store" && F.store) F.region = regOf[F.store];
      if (k === "region" && F.store && regOf[F.store] !== F.region) F.store = "";
      Object.keys(F).forEach(x => { if (!F[x]) delete F[x]; });
      if (save) cmpSaveF(F);
      again();
    };
  });
  const c = $("#mf-clear"); if (c) c.onclick = () => { Object.keys(F).forEach(k => delete F[k]); if (save) cmpSaveF(F); again(); };
}

// ---------- Range reviews ----------
function cmpRow(p, o) {
  const a = p.actions || {}, ap = a.approve || {}, open = ["proposed", "escalated"].includes(p.status);
  const chips = [`<span class="mchip">${esc(p.group_name)}</span>`, `<span class="mchip">${plural(p.stores.length, "store")}</span>`];
  if (p.sales_at_stake > 0) chips.push(`<span class="mchip ${p.status === "proposed" && !ap.ok ? "amber" : ""}">Drops lines selling ${money(p.sales_at_stake)} a year${p.status === "proposed" && !ap.ok && ap.limit != null ? ` · over your ${money(ap.limit)} limit` : ""}</span>`);
  else chips.push(`<span class="mchip green">Adds and moves only: nothing dropped</span>`);
  if (p.status === "escalated") chips.push(`<span class="mchip amber">With a manager${p.escalated_name ? ` · sent by ${esc(p.escalated_name)}` : ""}</span>`);
  if (p.status === "approved") chips.push(`<span class="mchip green">Approved${p.decided_name ? ` · ${esc(p.decided_name)}` : ""}${p.approved_lines.length < p.n_lines ? ` · ${p.approved_lines.length} of ${p.n_lines} changes` : ""}</span>`);
  if (p.status === "rejected") chips.push(`<span class="mchip red">Turned down${p.decided_name ? ` · ${esc(p.decided_name)}` : ""}</span>`);
  const acts = open && ap.ok ? `<button class="btn primary sm" data-approve="${p.plan_id}">Approve all</button><a class="btn sm" href="#/compass-plan/${p.plan_id}">Review</a>`
    : p.status === "proposed" ? `<a class="btn dark sm" href="#/compass-plan/${p.plan_id}">Review and send up</a>` : `<a class="btn sm" href="#/compass-plan/${p.plan_id}">Open</a>`;
  const v = p.status === "approved" ? p.approved_gain : p.gain_year;
  return `<div class="qrow ${open ? "" : "done"}" tabindex="0" data-id="${p.plan_id}">
    <span class="kic k-m">${icon(CAT_ICON[p.category] || "shelf", 17)}</span>
    <div><div class="t"><a href="#/compass-plan/${p.plan_id}">${esc(p.title)}</a></div><div class="meta"><span class="chip k-m">${esc(p.category)}</span>${chips.join("")}</div>
      ${o.detailed ? `<div class="w">${esc(p.why)}</div>` : ""}</div>
    <div class="v"><b class="good">+${money(v)}</b><span>margin a year · ${plural(p.n_lines, "change")}</span><span class="imp"><i style="width:${Math.max(v / o.max, 0.04) * 100}%;background:#13853A"></i></span></div>
    <div class="acts">${acts}</div></div>`;
}
async function compassToday() {
  loading("compass");
  if (!CMP.f) CMP.f = cmpLoadF();
  const F = CMP.f, qs = new URLSearchParams(F);
  let t; try { t = await api(`/api/compass/today?${qs}`); } catch (x) { return cmpErr("compass", x); }
  const ps = t.plans, mine = ps.filter(p => p.status === "proposed"), T = t.tiles;
  if (!Object.keys(t.picked).length) COUNTS.compass = mine.length || null;
  const yours = mine.filter(p => p.actions.approve.ok), up = mine.filter(p => !p.actions.approve.ok);
  const withMgr = ps.filter(p => p.status === "escalated"), closed = ps.filter(p => !["proposed", "escalated"].includes(p.status));
  const done = ps.length - mine.length, max = Math.max(...ps.map(p => p.gain_year), 1);
  const hour = new Date().getHours(), hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const where = [F.category, F.group ? (t.filters.groups.find(g => g.id === F.group) || {}).name : null, F.store || F.region].filter(Boolean).join(", ");
  const mins = Math.max(5, Math.round(mine.length * 4 / 5) * 5);
  const sec = (cls, title, help, list, right, extra = "") => list.length ? `<section class="qsec ${cls}"><div class="qhead"><h2>${esc(title)}</h2><span class="n">${list.length}</span><span class="s">${help}</span><div class="r">${right}</div></div>${extra}${list.map(p => cmpRow(p, { max, detailed: CMP.detailed })).join("")}</section>` : "";
  const resChip = (r) => `<span class="mchip ${r.verdict === "worked" ? "green" : r.verdict === "hurt" ? "red" : ""}">${r.verdict === "worked" ? "Worked" : r.verdict === "hurt" ? "Hurt" : "No clear effect"} · ${spct(r.lift)}</span>`;
  shell("compass", `
    <div class="spread" style="align-items:center"><div style="flex:1 1 520px"><div class="kicker">Range review · sales to ${day(t.as_of)}${demoTag()}</div>
      <h1>${hello}, ${esc(ME.name.split(" ")[0])}. ${mine.length ? `${plural(mine.length, "range plan")} would add ${money(T.gain)} of margin a year${where ? ` in ${esc(where)}` : ""}.` : "No range plans need you right now."}</h1>
      <p class="lead">Compass checked ${num(T.lines)} product listings at every store against stores whose shoppers buy alike, not the chain average. Each plan is one category in one group of stores: approve it all, or open it and tick the changes you agree with. About ${plural(mins, "minute")}.</p></div>
      <div class="card pad-s progcard">${ring(ps.length ? done / ps.length : 1, { size: 60, stroke: 7, color: "#F2A93B", label: `${done}/${ps.length}`, fs: 14 })}<div><b>${done ? `${done} of ${ps.length} decided` : "Not started yet"}</b><div class="muted small">${mine.length ? `about ${mins} min left` : "all clear"}</div></div></div></div>
    ${cmpFilterBar(t.filters, F)}
    <div class="tiles">
      ${tile({ l: "Margin to gain", icon: "results", iconBg: "#E9F6EE", iconInk: "#13853A", v: money(T.gain), cls: "good", s: `a year, and ${money(T.sales)} of sales, if every plan is approved` })}
      ${tile({ l: "Lines to change", icon: "shelf", v: `${num(T.drops)} out · ${num(T.adds)} in`, s: `across ${plural(T.stores, "store")}; most lines stay as they are` })}
      ${tile({ l: "Shelves over-full", icon: "warn", iconBg: "#FFF4DC", iconInk: "#8A5A00", v: num(T.over_full), s: T.over_full ? `store × category shelves at ${plural(T.over_full_stores, "store")} hold fewer facings than the range needs` : "every range fits its shelf" })}
      ${tile({ l: "Past changes checked", icon: "check2", v: `${T.worked} of ${T.checked} worked`, s: T.hurt ? `${plural(T.hurt, "change")} hurt sales: see what Compass learned` : "against stores like them that didn't change", delta: T.hurt ? { text: `${T.hurt} hurt`, good: false } : null })}
    </div>
    <div class="cols"><div class="main">
      <div class="qtools"><div class="seg" role="group"><button data-mv="0" class="${CMP.detailed ? "" : "on"}">Compact</button><button data-mv="1" class="${CMP.detailed ? "on" : ""}">With reasons</button></div>
        <span class="hint">Approving all of a plan drops, adds and moves every line in it. Open a plan to approve part of it.</span></div>
      <div id="mq" style="display:flex;flex-direction:column;gap:14px"></div></div>
      <aside class="aside">
        <div class="card pad"><div class="hd2"><h2>Where the margin is</h2></div><p class="sub2">Margin a year in open plans, by category</p>
          ${t.by_category.length ? hbars(t.by_category.map(c => ({ l: c.category, v: c.gain, c: "#13853A", href: `#/compass-map/${encodeURIComponent(c.category)}` })), money) : `<p class="muted small">Nothing open.</p>`}
          <a href="#/compass-map" class="btn block" style="margin-top:14px">See the range map</a></div>
        ${t.results.length ? `<a class="card pad" href="#/compass-results" style="display:block;text-decoration:none;color:inherit"><div class="hd2"><h2>Did it work?</h2></div><p class="sub2">Past changes, measured against stores like them</p>
          ${t.results.map(r => `<div class="rule"><span class="${r.verdict === "hurt" ? "no" : "ok"}">${r.verdict === "hurt" ? "!" : icon("check", 13)}</span><div><b style="font-weight:600">${esc(r.reason)}</b><div style="margin-top:4px">${resChip(r)}<span class="small muted"> ${esc(r.stores.join(", "))}</span></div></div></div>`).join("")}</a>` : ""}
        <a class="dark-card" href="#/compass-groups"><div class="k">STORES GROUPED BY THEIR SHOPPERS</div><div class="t">Compass compares each store with ${t.filters.groups.length} groups of stores that sell alike, not with the chain average</div><div class="s">See the store groups →</div></a>
        ${t.approved.n ? `<div class="card pad"><div class="kicker">APPROVED SO FAR</div><div style="font-size:18px;font-weight:700;margin-top:4px">${plural(t.approved.n, "plan")}, ${money(t.approved.gain)} a year</div><p class="muted small" style="margin-top:4px">Store managers see the shelf changes on their phones.</p></div>` : ""}
      </aside></div>`);
  const draw = () => {
    const Y = yours, U = up;
    $("#mq").innerHTML = `
      ${sec("mine", "Yours to approve", `inside your ${money(t.limit)} limit for lines dropped · ${money(Y.reduce((s, p) => s + p.gain_year, 0))} a year`, Y, Y.length > 1 ? `<button class="btn primary sm" id="mallok">Approve all ${Y.length}</button>` : "",
        `<div class="qconfirm" id="mokbox" hidden><span>Approve <b>${plural(Y.length, "plan")}</b> in full: ${money(Y.reduce((s, p) => s + p.gain_year, 0))} of margin a year. Each is logged with your name, and store managers see the shelf changes.</span><button class="btn primary sm" id="mokgo">Yes, approve all ${Y.length}</button><button class="btn sm" id="mokno">Cancel</button></div>`)}
      ${sec("up", "Over your limit: a manager decides", "they drop lines selling more than you can approve; open one to untick drops, or send it up with a note", U, "")}
      ${sec("", "With a manager", "sent up; you'll see the decision here", withMgr, "")}
      ${closed.length ? `<details class="qsec"><summary class="qhead"><span class="chev">${icon("next", 14)}</span><h2>Done</h2><span class="n">${closed.length}</span><span class="s">approved or turned down</span></summary>${closed.map(p => cmpRow(p, { max, detailed: CMP.detailed })).join("")}</details>` : ""}
      ${ps.length ? "" : `<div class="card pad muted">${where ? `No range plans for ${esc(where)}.` : "No range plans in this review."}</div>`}`;
    on("[data-approve]", "click", async (e) => {
      const b = e.currentTarget; b.disabled = true;
      try { await post(`/api/compass/plans/${b.dataset.approve}/approve`, {}); toast("Approved. Store managers see the shelf changes."); compassToday(); } catch (x) { toast(x.message); b.disabled = false; }
    });
    const ok = $("#mallok"); if (ok) ok.onclick = () => { $("#mokbox").hidden = false; };
    const no = $("#mokno"); if (no) no.onclick = () => { $("#mokbox").hidden = true; };
    const go = $("#mokgo"); if (go) go.onclick = async () => { go.disabled = true; let n = 0; for (const p of Y) { try { await post(`/api/compass/plans/${p.plan_id}/approve`, {}); n++; } catch (x) { toast(`${p.plan_id}: ${x.message}`); } } toast(`Approved ${plural(n, "plan")}`); compassToday(); };
  };
  draw();
  $$("[data-mv]").forEach(b => b.onclick = () => { CMP.detailed = b.dataset.mv === "1"; $$("[data-mv]").forEach(x => x.classList.toggle("on", x === b)); draw(); });
  wireCmpFilters(t.filters, F, compassToday);
}

// ---------- the shelf: one block per facing ----------
function shelfView(sh, mode = "after") {
  const byNs = {};
  sh.items.forEach(i => (byNs[i.need_state] = byNs[i.need_state] || []).push(i));
  const maxw = Math.max(...sh.items.map(i => Math.max(i.sales_w, i.after_w)), 1);
  const used = sh.items.reduce((s, i) => s + (mode === "after" ? i.after : i.before), 0);
  const cap = sh.capacity;
  return `<div class="shelfhd"><span class="small b">${mode === "after" ? "After the changes" : "Today"}</span>
      <span class="cap ${used > cap ? "over" : ""}"><i style="width:${Math.min(used / Math.max(cap, 1), 1) * 100}%"></i></span>
      <span class="small ${used > cap ? "short b" : "muted"}">${used} of ${cap} facings${used > cap ? " · over-full" : ""}</span></div>
    <div class="shelf">${Object.entries(byNs).map(([ns, items]) => `<div class="ns"><div class="nsl">${esc(ns)}</div><div class="nsi">${items.map(i => {
      const n = mode === "after" ? i.after : i.before, st = i.change === "drop" ? "drop" : i.change === "add" ? "add" : i.change === "more" ? "more" : i.change === "less" ? "less" : "";
      const blocks = mode === "after" && i.change === "drop" ? `<b class="fc gone" style="width:${Math.max(i.before, 1) * 16 - 3}px"></b>`
        : Array.from({ length: Math.max(n, 0) }, (_, k) => `<b class="fc ${st && (st !== "more" || k >= i.before) ? st : ""} ${i.own_brand ? "own" : ""}"></b>`).join("");
      return `<div class="it ${st}" ${tipAttr([i.name, `${i.brand}${i.own_brand ? " · own brand" : ""}`, `Facings: ${i.before}${i.after !== i.before ? ` → ${i.after}` : ""}`, `Sells ${money(i.sales_w)} a week now${i.change && i.change !== "drop" ? `, about ${money(i.after_w)} after` : ""}`, i.sales_w ? `${num(i.index, 1)}× what it sells in stores like this` : "", i.protected || ""])}>
        <div class="fcs">${blocks}</div><div class="nm">${esc(i.name)}</div><div class="sw"><i style="width:${(mode === "after" ? i.after_w : i.sales_w) / maxw * 100}%"></i></div></div>`; }).join("")}</div></div>`).join("")}</div>`;
}
const shelfLegend = () => legendRow([["#0B2545", "Stays"], ["#C9D3E3", "Own brand"], ["#D64545", "Comes off"], ["#13853A", "Goes on"], ["#2370CD", "Extra facing"]]);

// ---------- a plan ----------
async function compassPlan(id) {
  loading("compass");
  let p; try { p = await api(`/api/compass/plans/${encodeURIComponent(id)}`); } catch (x) { return cmpErr("compass", x); }
  const a = p.actions, lim = a.limit, open = ["proposed", "escalated"].includes(p.status);
  const picked = new Set(p.status === "approved" ? p.approved_lines : p.lines.map(l => l.line_id));
  let shelfStore = p.shelves[0] && p.shelves[0].store, shelfMode = "after";
  const lineById = Object.fromEntries(p.lines.map(l => [l.line_id, l]));
  const sums = () => { const ls = [...picked].map(i => lineById[i]); return { n: ls.length, gain: ls.reduce((s, l) => s + l.d_margin_year, 0), sales: ls.reduce((s, l) => s + l.d_sales_year, 0), stake: ls.reduce((s, l) => s + l.sales_at_stake, 0) }; };
  const row = (r, i) => {
    const all = r.line_ids.every(x => picked.has(x)), some = r.line_ids.some(x => picked.has(x));
    return `<div class="prow ${r.kind === "over_full" ? "full" : ""}" data-row="${i}">
      ${open ? `<label class="tick"><input type="checkbox" data-r="${i}" ${all ? "checked" : ""} ${!all && some ? "data-some" : ""} aria-label="${esc(r.label)}"></label>` : `<span class="tick">${picked.has(r.line_ids[0]) ? icon("check", 15, "#13853A", 3) : ""}</span>`}
      <div><div class="t">${esc(r.label)}</div><div class="meta">${opChips(r.ops)}</div>
        <div class="stc">${r.stores.map(s => `<button class="st ${picked.has(s.line_id) ? "on" : ""}" data-line="${s.line_id}" ${open ? "" : "disabled"} ${tipAttr([`${s.code} ${s.name}`, `${sgn(s.d_margin_year)} margin a year`, s.text])}>${s.code}</button>`).join("")}</div>
        <details class="w"><summary>Why</summary>${r.stores.slice(0, 3).map(s => `<p><b>${s.code}</b> ${esc(s.text)}</p>`).join("")}${r.stores.length > 3 ? `<p class="muted">…and ${r.stores.length - 3} more stores like these.</p>` : ""}</details></div>
      <div class="v"><b class="${r.d_margin_year >= 0 ? "good" : "short"}">${sgn(r.d_margin_year)}</b><span>margin a year</span>${r.sales_at_stake ? `<span class="small muted">drops ${money(r.sales_at_stake)} of sales</span>` : ""}</div></div>`;
  };
  shell("compass", `
    <div class="row small"><a href="#/compass">Range reviews</a><span class="muted">›</span><span class="muted">${esc(p.category)}</span><span class="muted" style="margin-left:auto">${esc(p.plan_id)}</span></div>
    <div><div class="row" style="gap:8px"><span class="chip k-m">${esc(p.category)}</span><span class="chip s-${p.status}">${esc(PST[p.status] || p.status)}</span><a class="mchip" href="#/compass-groups">${esc(p.group_name)}</a></div>
      <h1>${esc(p.title)}</h1><p class="lead">${esc(p.why)}</p></div>
    <div class="glance" id="glance"></div>
    <div class="cols"><div class="main">
      <div class="card"><div class="cardhead"><h2>The changes</h2><span class="kicker">${open ? "tick the ones you agree with; click a store code to leave one store out" : ""}</span></div>
        ${open ? `<div class="pbar2"><button class="btn sm" id="pall">Tick all</button><button class="btn sm" id="pnone">Untick all</button><button class="btn sm" id="pnodrop">Only adds and facings</button></div>` : ""}
        <div id="prows">${p.rows.map(row).join("")}</div></div>
      <div class="card pad"><div class="hd2"><h2>The shelf, store by store</h2><div class="seg" role="group"><button data-sm="before">Today</button><button data-sm="after" class="on">After</button></div></div>
        <div class="row" style="flex-wrap:wrap;gap:6px;margin:10px 0">${p.shelves.map(s => `<button class="btn sm ${s.store === shelfStore ? "dark" : ""}" data-ss="${s.store}">${s.store} ${esc(s.name)}</button>`).join("")}</div>
        <div id="shelf"></div><div style="margin-top:10px">${shelfLegend()}</div>
        <p class="small muted" style="margin-top:6px">Each block is one facing. The bar under each product is its sales a week. Hover for the numbers.</p></div>
    </div>
    <aside class="aside">
      <div class="card pad" style="display:flex;flex-direction:column;gap:12px"><h2>Your decision</h2>
        ${open ? `<div id="psum" class="small" style="line-height:19px"></div><button class="btn primary" id="pok" style="min-height:48px"></button><p class="small muted" id="pwhy" style="line-height:18px"></p>
          ${(a.escalate || {}).ok ? `<textarea id="pnote" placeholder="One line for the manager, if you send it up"></textarea><button class="btn dark" id="pup">Send the whole plan to a manager</button>` : ""}
          ${(a.reject || {}).ok ? `<button class="btn" id="pno">Turn it down</button>` : ""}`
          : `<p class="muted">${esc(PST[p.status] || p.status)}${p.decided_name ? ` by ${esc(p.decided_name)}` : ""}${p.decided_at ? `, ${when(p.decided_at)}` : ""}.${p.note ? ` “${esc(p.note)}”` : ""}</p>`}
        <div style="border-top:1px solid var(--line);padding-top:12px"><div class="small b" style="margin-bottom:6px">When it's approved</div>
          <div class="small muted" style="line-height:19px">Each store manager gets the shelf changes on their phone: what to take off once it sells through, what's arriving, what gets more room. Compass measures the change against stores like them, 6 and 12 weeks on.</div></div></div>
      <div class="card pad"><h2 style="margin-bottom:4px">${esc(p.group.name)}</h2><p class="sub2">${plural(p.group.members.length, "store")} whose shoppers buy alike</p>
        ${hbars(p.group.top.map(([n, v]) => ({ l: n, v, c: "#0B2545" })), (v) => `${num(v, 1)}× chain`)}
        <div class="small muted" style="margin-top:8px">${esc(p.group.members.join(", "))}</div></div>
      <div class="card pad"><h2 style="margin-bottom:6px">Activity</h2>
        <div class="small" style="display:flex;gap:10px;padding:6px 0"><span class="muted" style="width:70px">${day(p.created_at)}</span><div>Compass worked it out from sales to ${day(p.as_of)}</div></div>
        ${(p.history || []).map(h => `<div class="small" style="display:flex;gap:10px;padding:6px 0"><span class="muted" style="width:70px">${when(h.logged_at)}</span><div><b>${esc(h.user_name)}</b> ${esc(h.action.replace("compass_", "").replace("refused_", "tried to "))}${h.detail ? `: ${esc(h.detail)}` : ""}</div></div>`).join("")}</div>
    </aside></div>`);
  const drawShelf = () => { const s = p.shelves.find(x => x.store === shelfStore); if (!s) return;
    const sel = p.lines.filter(l => l.store === shelfStore);
    // the shelf reflects what's ticked: untick a change and it drops out of the after view
    const items = s.items.map(i => { const ln = sel.find(l => l.ops.some(o => o.sku === i.sku));
      return ln && !picked.has(ln.line_id) ? { ...i, after: i.before, change: null, after_w: i.sales_w } : i; });
    $("#shelf").innerHTML = shelfView({ ...s, items: items.filter(i => i.before || i.after) }, shelfMode); };
  const sync = () => {
    const S = sums(), over = S.stake > lim;
    $("#glance").innerHTML = `<div><span>Margin a year</span><b class="good">${sgn(S.gain)}</b><small>${S.n === p.lines.length ? "if all of it is approved" : `${S.n} of ${p.lines.length} changes ticked`}</small></div>
      <div><span>Sales a year</span><b>${sgn(S.sales)}</b><small>after shoppers switch lines</small></div>
      <div><span>Lines dropped sell</span><b>${money(S.stake)}</b><small>a year today, before anyone switches</small></div>
      <div><span>Your limit</span><b class="${over ? "short" : "good"}">${over ? "Over" : "Inside"}</b><small>${money(lim)} of sales from lines dropped</small></div>
      <div><span>Stores</span><b>${p.stores.length}</b><small>${esc(p.group_name)}</small></div>`;
    $$("[data-r]").forEach(cb => { const r = p.rows[+cb.dataset.r]; const n = r.line_ids.filter(x => picked.has(x)).length; cb.checked = n === r.line_ids.length; cb.indeterminate = n > 0 && n < r.line_ids.length; });
    $$("[data-line]").forEach(b => b.classList.toggle("on", picked.has(b.dataset.line)));
    const b = $("#pok"); if (b) {
      const ok = (a.approve.ok || (a.approve.limit != null && !over)) && S.n > 0 && can("approve");
      b.disabled = !ok;
      b.textContent = S.n === p.lines.length ? `Approve the whole plan: ${sgn(S.gain)} a year` : `Approve ${S.n} of ${p.lines.length} changes: ${sgn(S.gain)} a year`;
      $("#pwhy").textContent = !S.n ? "Tick at least one change." : over ? `The lines it drops sell ${money(S.stake)} a year, over your ${money(lim)} limit. Untick some drops to approve the rest yourself, or send it to a manager.` : ok ? "Inside your limit, so you can approve it yourself. It's logged with your name." : (a.approve.why || "");
      $("#psum").innerHTML = `<b>${S.n} of ${p.lines.length}</b> changes ticked.`;
    }
    drawShelf();
  };
  sync();
  if (open) {
    on("[data-r]", "change", (e) => { const r = p.rows[+e.currentTarget.dataset.r]; r.line_ids.forEach(x => e.currentTarget.checked ? picked.add(x) : picked.delete(x)); sync(); });
    on("[data-line]", "click", (e) => { const x = e.currentTarget.dataset.line; picked.has(x) ? picked.delete(x) : picked.add(x); sync(); });
    $("#pall").onclick = () => { p.lines.forEach(l => picked.add(l.line_id)); sync(); };
    $("#pnone").onclick = () => { picked.clear(); sync(); };
    $("#pnodrop").onclick = () => { picked.clear(); p.lines.forEach(l => { if (!l.ops.some(o => o.op === "drop")) picked.add(l.line_id); }); sync(); };
  }
  on("[data-ss]", "click", (e) => { shelfStore = e.currentTarget.dataset.ss; $$("[data-ss]").forEach(b => b.classList.toggle("dark", b === e.currentTarget)); drawShelf(); });
  on("[data-sm]", "click", (e) => { shelfMode = e.currentTarget.dataset.sm; $$("[data-sm]").forEach(b => b.classList.toggle("on", b === e.currentTarget)); drawShelf(); });
  const ok = $("#pok"); if (ok) ok.onclick = async () => { ok.disabled = true; const all = picked.size === p.lines.length;
    try { await post(`/api/compass/plans/${p.plan_id}/approve`, { lines: all ? null : [...picked] }); toast("Approved. Store managers see the shelf changes."); compassPlan(id); } catch (x) { toast(x.message); ok.disabled = false; } };
  const up = $("#pup"); if (up) up.onclick = async () => { try { await post(`/api/compass/plans/${p.plan_id}/escalate`, { text: $("#pnote").value }); toast("Sent to a manager"); compassPlan(id); } catch (x) { toast(x.message); } };
  const no = $("#pno"); if (no) no.onclick = async () => { const why = prompt("Why are you turning it down? The category manager sees this."); if (why == null) return; try { await post(`/api/compass/plans/${p.plan_id}/reject`, { text: why }); toast("Turned down"); compassPlan(id); } catch (x) { toast(x.message); } };
}

// ---------- Range map ----------
const ROLEC = { core: "#0B2545", strong: "#2370CD", niche: "#D98A0B", tail: "#D64545" };
function quadChart(items, mf) {
  const W = 760, H = 380, L = 56, R = 16, T = 18, B = 44, pts = items.filter(i => i.role);
  const xmax = 1, ys = niceScale(0, Math.max(...pts.map(i => i.margin_facing), mf * 2, 1) * 1.05, 4, true), ymax = ys.hi, smax = Math.max(...pts.map(i => i.sales_year), 1);
  const x = (v) => L + (W - L - R) * v / xmax, y = (v) => T + (H - T - B) * (1 - v / ymax);
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Each product by margin per facing and how many of its shoppers would leave if it went">`;
  const qx = x(0.4), qy = y(mf);
  s += `<rect x="${L}" y="${T}" width="${qx - L}" height="${qy - T}" fill="#F2F6FB"/><rect x="${qx}" y="${T}" width="${W - R - qx}" height="${qy - T}" fill="#EEF3FA"/>
    <rect x="${L}" y="${qy}" width="${qx - L}" height="${H - B - qy}" fill="#FDF1F0"/><rect x="${qx}" y="${qy}" width="${W - R - qx}" height="${H - B - qy}" fill="#FEF7EA"/>`;
  [["Sells, but shoppers would switch", L + 8, T + 16, "#2370CD"], ["Core: sells and hard to replace", W - R - 8, T + 16, "#0B2545", "end"], ["Slow and replaceable: review", L + 8, H - B - 8, "#B42318"], ["Slow, but its shoppers have nothing else", W - R - 8, H - B - 8, "#8A5A00", "end"]]
    .forEach(([t, xx, yy, c, an]) => { s += `<text x="${xx}" y="${yy}" text-anchor="${an || "start"}" style="fill:${c};font-weight:700;font-size:12px">${t}</text>`; });
  for (let v = 0; v <= 1.001; v += 0.2) s += `<line x1="${x(v)}" x2="${x(v)}" y1="${H - B}" y2="${H - B + 4}" stroke="#CBD2DC"/><text x="${x(v)}" y="${H - B + 17}" text-anchor="middle">${Math.round(v * 100)}%</text>`;
  for (const v of ys.ticks) s += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="${v ? "#EDF0F4" : "#CBD2DC"}"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${money(v)}</text>`;
  s += `<text x="${(L + W - R) / 2}" y="${H - 6}" text-anchor="middle" style="font-weight:600">Shoppers who'd be lost if it went (they'd buy nothing else in the need-state)</text>`;
  pts.forEach(i => { const r = 4 + 12 * Math.sqrt(i.sales_year / smax);
    s += `<circle cx="${x(i.stay)}" cy="${y(i.margin_facing)}" r="${r}" fill="${ROLEC[i.role]}" fill-opacity=".72" stroke="#fff" stroke-width="1.5" data-sku="${i.sku}" style="cursor:pointer" ${tipAttr([i.name, i.need_state + (i.own_brand ? " · own brand" : ""), `${money(i.margin_facing)} margin a facing a week`, `${pct(i.stay, 0)} of its shoppers would be lost`, `Carried in ${i.listed} of ${i.of} stores · ${money(i.sales_year)} a year`])}/>`; });
  return s + "</svg>";
}
async function compassMap(arg) {
  loading("compass-map");
  if (arg) CMP.mapcat = decodeURIComponent(arg);
  let r; try { r = await api(`/api/compass/map?${new URLSearchParams({ ...(CMP.mapcat ? { category: CMP.mapcat } : {}), ...(CMP.mapgroup ? { group: CMP.mapgroup } : {}) })}`); } catch (x) { return cmpErr("compass-map", x); }
  CMP.mapcat = r.category;
  const items = r.items, carried = items.filter(i => i.listed), cnt = (k) => carried.filter(i => i.role === k).length;
  const cell = (g) => g.listed ? `<span class="gc" style="background:${g.index == null ? "#F1F3F6" : g.index >= 1.2 ? "#0B2545" : g.index >= 0.85 ? "#5E7FA8" : "#F3A58F"};color:${g.index != null && g.index >= 0.85 ? "#fff" : "#3A4456"}" ${tipAttr([`Carried in ${g.listed} of ${g.of}`, g.index != null ? `Sells ${num(g.index, 1)}× its chain average there` : ""])}>${g.listed}/${g.of}</span>` : `<span class="gc none" ${tipAttr(["Not carried in these stores"])}>–</span>`;
  shell("compass-map", `
    <div class="spread" style="align-items:flex-end"><div style="flex:1 1 560px"><div class="kicker">Range map${demoTag()}</div>
      <h1>${esc(r.category)}: which lines earn their shelf space, and which shoppers would miss</h1>
      <p class="lead">Up is more margin from each facing. Right is how many of a line's shoppers would buy nothing else if it went. Bottom-left lines are the ones to review: slow, and easy to replace.</p></div></div>
    <div class="row" style="gap:10px;flex-wrap:wrap"><div class="seg" role="group">${r.filters.categories.map(c => `<button data-mc="${esc(c)}" class="${c === r.category ? "on" : ""}">${esc(c)}</button>`).join("")}</div>
      <select class="pill" id="mgrp"><option value="">All 20 stores</option>${r.groups.map(g => `<option value="${g.id}" ${g.id === CMP.mapgroup ? "selected" : ""}>${esc(g.name)} (${g.n})</option>`).join("")}</select></div>
    <div class="tiles">
      ${tile({ l: "Core", icon: "check2", v: num(cnt("core")), s: "sell well and their shoppers would leave without them" })}
      ${tile({ l: "Sells, but replaceable", icon: "products", iconBg: "#E8F1FD", iconInk: "#1B64BE", v: num(cnt("strong")), s: "keep while they earn; similar lines would catch their shoppers" })}
      ${tile({ l: "Slow, but unique", icon: "groups", iconBg: "#FFF4DC", iconInk: "#8A5A00", v: num(cnt("niche")), s: "keep where their shoppers are" })}
      ${tile({ l: "To review", icon: "warn", iconBg: "#FDECEC", iconInk: "#B42318", v: num(cnt("tail")), cls: "short", s: "slow and replaceable" })}
    </div>
    <div class="card pad"><div class="hd2"><h2>Every line in ${esc(r.category.toLowerCase())}</h2><span class="kicker">bubble size: sales a year</span></div>${quadChart(items, r.median_margin_facing)}</div>
    <div class="card scroll"><div class="cardhead"><h2>Where each line is carried, and how it sells there</h2><span class="kicker">by store group: carried in / stores, coloured by sales against its chain average</span></div>
      <table class="tbl"><thead><tr><th>Product</th><th class="r">Sales a year</th><th class="r">Margin a facing</th><th class="r">Shoppers lost if it went</th><th>Role</th>${r.groups.map(g => `<th class="c" title="${esc(g.name)}">Group ${g.id}<div class="gh">${esc(g.name.replace("Strong in ", ""))}</div></th>`).join("")}</tr></thead><tbody>
      ${items.map(i => `<tr data-row="${i.sku}"><td class="nowrap"><b>${esc(i.name)}</b><div class="small muted">${esc(i.need_state)} · ${esc(i.brand)}${i.own_brand ? " · own brand" : ""}${i.must ? " · must carry" : ""}${i.new ? " · new" : ""}</div></td>
        <td class="r">${i.listed ? money(i.sales_year) : `<span class="muted">not carried</span>`}</td><td class="r">${i.listed ? money(i.margin_facing) : ""}</td><td class="r">${i.stay != null ? pct(i.stay, 0) : ""}</td>
        <td>${i.role ? `<span class="rolec" style="--c:${ROLEC[i.role]}">${esc({ core: "Core", strong: "Replaceable", niche: "Unique", tail: "Review" }[i.role])}</span>` : ""}</td>
        ${r.groups.map(g => `<td class="c">${cell(i.by_group[g.id])}</td>`).join("")}</tr>`).join("")}</tbody></table>
      <p class="small muted" style="padding:10px 18px 14px">A dark cell: the line sells well above its chain average in those stores. Peach: well below. A line that's dark in one group and peach in another is a line set for the average store.</p></div>`);
  on("[data-mc]", "click", (e) => { CMP.mapcat = e.currentTarget.dataset.mc; location.hash = `#/compass-map/${encodeURIComponent(CMP.mapcat)}`; });
  $("#mgrp").onchange = (e) => { CMP.mapgroup = e.target.value; compassMap(); };
  on("[data-sku]", "click", (e) => { const tr = $(`[data-row="${e.currentTarget.dataset.sku}"]`); if (tr) { tr.scrollIntoView({ behavior: "smooth", block: "center" }); tr.classList.add("flash"); setTimeout(() => tr.classList.remove("flash"), 1600); } });
}

// ---------- Stores ----------
async function compassStores(arg) {
  loading("compass-stores");
  const [code0, q0] = String(arg || "").split("?");
  const code = (code0 || CMP.store || "S01").toUpperCase(); CMP.store = code;
  const c0 = qcat(q0); if (c0) CMP.cat = c0;
  let r; try { r = await api(`/api/compass/stores/${code}${CMP.cat ? `?category=${encodeURIComponent(CMP.cat)}` : ""}`); } catch (x) { return cmpErr("compass-stores", x); }
  CMP.cat = r.category;
  const cur = r.categories.find(c => c.category === r.category);
  const sh = { capacity: r.capacity, items: r.shelf };
  const used = (c) => `<span class="cap ${c.used > c.capacity ? "over" : ""}"><i style="width:${Math.min(c.used / Math.max(c.capacity, 1), 1) * 100}%"></i></span>`;
  const review = r.shelf.filter(i => i.before && i.index < 0.85 && !i.protected).sort((a, b) => a.index - b.index);
  shell("compass-stores", `
    <div class="row small"><a href="#/compass-groups">Store groups</a><span class="muted">›</span><span class="muted">${esc(r.group.name)}</span><span class="muted">›</span><b>${r.store.code} ${esc(r.store.name)}</b>
      <select class="pill" id="mstore" style="margin-left:auto">${r.filters.regions.map(g => `<optgroup label="${esc(g.name)}">${g.stores.map(x => `<option value="${x.code}" ${x.code === r.store.code ? "selected" : ""}>${x.code} · ${esc(x.name)}</option>`).join("")}</optgroup>`).join("")}</select></div>
    <div><h1>${r.store.code} ${esc(r.store.name)}: its range, its shelves, and what its shoppers would buy</h1>
      <p class="lead">${esc(r.store.region)}, ${esc(r.store.cluster)}. Compared with the ${r.group.n} stores ${esc(r.group.name.toLowerCase())}: shoppers there buy ${r.group.top.slice(0, 2).map(([n, v]) => `${num(v, 1)}× the chain's share of ${n.toLowerCase()}`).join(" and ")}.</p></div>
    <div class="catcards">${r.categories.map(c => `<button class="catc ${c.category === r.category ? "on" : ""}" data-cat="${esc(c.category)}">
      <div class="row"><b>${esc(c.category)}</b>${c.changes ? `<span class="mchip amber" style="margin-left:auto">${plural(c.changes, "change")}</span>` : ""}</div>
      <div class="small muted">${plural(c.lines, "line")} · ${money(c.sales_year)} a year</div>${used(c)}
      <div class="small ${c.used > c.capacity ? "short b" : "muted"}">${c.used} of ${c.capacity} facings${c.used > c.capacity ? " · over-full" : ""}</div>
      <div class="small">${c.review ? `<span class="short">${c.review} slow here</span>` : `<span class="muted">none slow</span>`} · ${c.gaps ? `<span class="good">${c.gaps} gaps</span>` : `<span class="muted">no gaps</span>`}</div></button>`).join("")}</div>
    <div class="cols"><div class="main">
      <div class="card pad"><div class="hd2"><h2>${esc(r.category)} shelf${r.plan_lines.length ? ", with the changes Compass suggests" : ""}</h2>
        <div class="seg" role="group"><button data-sm="before">Today</button><button data-sm="after" class="on">After</button></div></div>
        <div id="shelf" style="margin-top:10px"></div><div style="margin-top:10px">${shelfLegend()}</div></div>
      <div class="card scroll"><div class="cardhead"><h2>Every ${esc(r.category.toLowerCase())} line here</h2><span class="kicker">sales against stores like this one</span></div>
        <table class="tbl"><thead><tr><th>Product</th><th>Need-state</th><th class="r">Facings</th><th class="r">Sales a week</th><th class="r">Against stores like this</th><th></th></tr></thead><tbody>
        ${r.shelf.filter(i => i.before).sort((a, b) => a.index - b.index).map(i => `<tr><td class="nowrap"><b>${esc(i.name)}</b><div class="small muted">${esc(i.brand)}${i.own_brand ? " · own brand" : ""}</div></td><td class="small">${esc(i.need_state)}</td><td class="r">${i.before}</td><td class="r">${money(i.sales_w)}</td>
          <td class="r"><span class="idx" style="--w:${Math.min(i.index / 2, 1) * 100}%;--c:${i.index < 0.85 ? "#D64545" : i.index >= 1.2 ? "#13853A" : "#8A94A6"}"><i></i>${num(i.index, 2)}×</span></td>
          <td class="small">${i.protected ? `<span class="muted">${esc(i.protected)}</span>` : i.change ? `<span class="mchip ${OPC[i.change][1]}">${OPC[i.change][0]}</span>` : ""}</td></tr>`).join("")}</tbody></table></div></div>
    <aside class="aside">
      <div class="card"><div class="pad" style="padding-bottom:6px"><h2>Sells in stores like this, not here</h2><p class="muted small">Gaps in ${esc(r.category.toLowerCase())}: what each would sell a week here, going by stores like this</p></div>
        ${r.gaps.map(g => `<div class="fix"><div class="top"><b style="margin-left:0">${esc(g.name)}</b><b class="good">${money(g.expected_w)}</b></div><div class="w">${esc(g.need_state)} · carried in ${g.stores_like} stores like this</div></div>`).join("") || `<div class="pad muted small">No gaps: it carries what stores like it sell.</div>`}
        <div class="pad" style="padding-top:8px"><a class="btn block" href="#/compass-builder/${r.store.code}?category=${encodeURIComponent(r.category)}">Try a range in the builder</a></div></div>
      <div class="card"><div class="pad" style="padding-bottom:6px"><h2>Changes for this shelf</h2></div>
        ${r.plan_lines.map(l => `<div class="fix"><div class="top"><span class="chip s-${l.plan_status}">${esc(PST[l.plan_status])}</span><b class="${l.d_margin_year >= 0 ? "good" : "short"}">${sgn(l.d_margin_year)}</b></div><div class="t">${esc(l.label)}</div><div><a class="btn sm" href="#/compass-plan/${l.plan_id}">Open the plan</a></div></div>`).join("") || `<div class="pad muted small">No changes suggested.</div>`}</div>
      ${review.length ? `<div class="card pad"><h2 style="margin-bottom:6px">Slow here</h2>${review.slice(0, 5).map(i => `<div class="rule"><span class="no">!</span><div>${esc(i.name)}<div class="small muted">sells ${num(i.index, 1)}× what it does in stores like this</div></div></div>`).join("")}</div>` : ""}
    </aside></div>`);
  let mode = "after";
  const draw = () => { $("#shelf").innerHTML = shelfView({ ...sh, items: sh.items.filter(i => i.before || i.after) }, mode); };
  draw();
  on("[data-sm]", "click", (e) => { mode = e.currentTarget.dataset.sm; $$("[data-sm]").forEach(b => b.classList.toggle("on", b === e.currentTarget)); draw(); });
  on("[data-cat]", "click", (e) => { CMP.cat = e.currentTarget.dataset.cat; compassStores(code); });
  $("#mstore").onchange = (e) => { location.hash = `#/compass-stores/${e.target.value}`; };
}

// ---------- Store groups ----------
async function compassGroups() {
  loading("compass-groups");
  let r; try { r = await api("/api/compass/groups"); } catch (x) { return cmpErr("compass-groups", x); }
  shell("compass-groups", `
    <div><div class="kicker">Store groups${demoTag()}</div><h1>${r.n_stores} stores in ${r.groups.length} groups, by what their shoppers buy</h1>
      <p class="lead">Most ranges are set from chain-average rankings, then applied to every store alike. Compass groups stores by their mix of need-states instead, whatever their region, and judges every line against stores like its own.</p></div>
    <div class="grid2">${r.groups.map(g => `<div class="card pad" style="display:flex;flex-direction:column;gap:12px">
      <div><div class="kicker">GROUP ${g.id} · ${plural(g.stores.length, "store")} · ${esc(g.regions.join(", "))}</div><h2 style="margin-top:4px;font-size:19px">${esc(g.name)}</h2></div>
      <div><div class="small b" style="margin-bottom:6px">Shoppers here buy more of</div>${hbars(g.top.map(([n, v]) => ({ l: n, v, c: "#0B2545" })), (v) => `${num(v, 1)}× chain`, { max: Math.max(...r.groups.flatMap(x => x.top.map(t => t[1]))) })}</div>
      <div class="small muted">Less of: ${g.low.map(([n, v]) => `${esc(n.toLowerCase())} (${num(v, 1)}×)`).join(", ")}</div>
      <div class="row" style="flex-wrap:wrap;gap:6px">${g.stores.map(s => `<a class="mchip" href="#/compass-stores/${s.code}" ${tipAttr([`${s.code} ${s.name}`, `${s.region}, ${s.cluster}`, `${money(s.sales_year)} a year in these categories`])}>${s.code} ${esc(s.name)}</a>`).join("")}</div></div>`).join("")}</div>
    <p class="small muted">The groups are worked out again with every build, from the last 13 weeks of sales. A store moves group if its shoppers change.</p>`);
}

// ---------- Range builder ----------
async function compassBuilder(arg) {
  loading("compass-builder");
  const [st0, q0] = String(arg || "").split("?");
  const store = (st0 || CMP.store || "S04").toUpperCase(); CMP.store = store;
  const c0 = qcat(q0); if (c0) CMP.cat = c0;
  const category = CMP.cat || "Baby care";
  let b; try { b = await api(`/api/compass/builder?store=${store}&category=${encodeURIComponent(category)}`); } catch (x) { return cmpErr("compass-builder", x); }
  const R = {}; b.items.forEach(i => { if (i.listed) R[i.sku] = i.facings; });
  const byNs = {}; b.items.forEach(i => (byNs[i.need_state] = byNs[i.need_state] || []).push(i));
  shell("compass-builder", `
    <div class="spread"><div style="flex:1 1 520px"><div class="kicker">For analysts${demoTag()}</div><h1>Range builder: try a range before you change it</h1>
      <p class="lead">Take lines off, add lines that sell in stores like this one, change facings. Compass works out the sales and margin as you go, including shoppers switching to what's left and new lines taking sales from old ones.</p></div></div>
    <div class="row" style="gap:10px;flex-wrap:wrap"><select class="pill" id="bstore">${b.filters.regions.map(g => `<optgroup label="${esc(g.name)}">${g.stores.map(x => `<option value="${x.code}" ${x.code === store ? "selected" : ""}>${x.code} · ${esc(x.name)}</option>`).join("")}</optgroup>`).join("")}</select>
      <div class="seg" role="group">${b.filters.categories.map(c => `<button data-bc="${esc(c)}" class="${c === category ? "on" : ""}">${esc(c)}</button>`).join("")}</div>
      <span class="small muted">${esc(b.store.group)}</span></div>
    <div class="cols" style="align-items:flex-start"><div class="main"><div class="card">
      ${Object.entries(byNs).map(([ns, items]) => `<div class="bns"><div class="bnh">${esc(ns)}</div>${items.map(i => `<div class="brow" data-sku="${i.sku}">
        <label class="sw2"><input type="checkbox" data-on="${i.sku}" ${i.listed ? "checked" : ""} ${i.protected ? "disabled" : ""} aria-label="${esc(i.name)} on the shelf"><span></span></label>
        <div><b>${esc(i.name)}</b><div class="small muted">${esc(i.brand)}${i.own_brand ? " · own brand" : ""} · ${esc(i.tier)} · ${money(i.price)}${i.protected ? ` · ${esc(i.protected)}` : ""}</div></div>
        <div class="small">${i.listed ? `${money(i.sales_w)} a week<div class="${i.index < 0.85 ? "short" : i.index >= 1.2 ? "good" : "muted"}">${num(i.index, 1)}× stores like this</div>` : i.gap ? `<span class="good">Would sell about ${money(i.expected_w)} a week</span><div class="muted">carried in ${i.stores_like} stores like this</div>` : `<span class="muted">Not carried in stores like this</span>`}</div>
        <div class="stepper"><button data-dn="${i.sku}" aria-label="One facing less">−</button><span data-f="${i.sku}">${i.facings || 0}</span><button data-up="${i.sku}" aria-label="One facing more">+</button></div>
        <div class="small r" data-out="${i.sku}"></div></div>`).join("")}</div>`).join("")}</div></div>
      <aside class="aside" style="position:sticky;top:76px"><div class="card pad" style="display:flex;flex-direction:column;gap:12px" id="bres"></div>
        <div class="card pad" style="display:flex;flex-direction:column;gap:8px"><button class="btn" id="bnow">Start from today's range</button><button class="btn primary" id="bsug">Use Compass's suggestion</button>
          <p class="small muted" style="line-height:18px">Compass's suggestion is the range in this review's plan for ${store} ${esc(category.toLowerCase())}. Nothing changes in the store from here: this is for trying ideas.</p></div></aside></div>`);
  let timer = null, seq = 0;
  const paint = (ev) => {
    const d = ev.d_margin_year, over = ev.used > ev.capacity;
    $("#bres").innerHTML = `<div class="kicker">${store} ${esc(category)} · a year</div>
      <div><div class="small muted">Margin</div><div style="font-size:28px;font-weight:700;letter-spacing:-.02em">${money(ev.margin_year)}</div><div class="${d > 0 ? "good" : d < 0 ? "short" : "muted"} b">${Math.abs(d) < 1 ? "same as today" : `${sgn(d)} against today`}</div></div>
      <div class="row" style="gap:18px"><div><div class="small muted">Sales</div><b>${money(ev.sales_year)}</b><div class="small ${ev.d_sales_year >= 0 ? "good" : "short"}">${sgn(ev.d_sales_year)}</div></div>
        <div><div class="small muted">Lines</div><b>${ev.lines}</b></div><div><div class="small muted">Shoppers lost</div><b class="${ev.lost_year > 0 ? "short" : ""}">${money(ev.lost_year)}</b><div class="small muted">of sales</div></div></div>
      <div><div class="row small"><span>Shelf</span><b style="margin-left:auto" class="${over ? "short" : ""}">${ev.used} of ${ev.capacity} facings</b></div><span class="cap ${over ? "over" : ""}" style="display:block;margin-top:6px"><i style="width:${Math.min(ev.used / Math.max(ev.capacity, 1), 1) * 100}%"></i></span>
        ${over ? `<div class="small short" style="margin-top:6px">${ev.used - ev.capacity} facings more than the shelf holds</div>` : ""}</div>
      <div class="small muted">Today: ${money(b.now.margin_year)} margin. Compass's suggestion: ${sgn(b.suggested.d_margin_year)}.</div>`;
    b.items.forEach(i => { const el = $(`[data-out="${i.sku}"]`); if (el) { const v = ev.per_line[i.sku]; el.innerHTML = v ? `${money(v / 52)}<div class="muted">a week</div>` : ""; } });
  };
  const run = () => { clearTimeout(timer); timer = setTimeout(async () => { const k = ++seq;
    try { const ev = await post("/api/compass/builder/evaluate", { store, category, range: R }); if (k === seq) paint(ev); } catch (x) { toast(x.message); } }, 180); };
  const show = () => { b.items.forEach(i => { const f = R[i.sku] || 0; const cb = $(`[data-on="${i.sku}"]`), fe = $(`[data-f="${i.sku}"]`), row = $(`.brow[data-sku="${i.sku}"]`);
    cb.checked = f > 0; fe.textContent = f; row.classList.toggle("off", !f); row.classList.toggle("chg", f !== (i.facings || 0)); }); run(); };
  on("[data-on]", "change", (e) => { const s = e.currentTarget.dataset.on; if (e.currentTarget.checked) R[s] = R[s] || (b.items.find(i => i.sku === s).facings || 2); else delete R[s]; show(); });
  on("[data-up]", "click", (e) => { const s = e.currentTarget.dataset.up; R[s] = Math.min((R[s] || 0) + 1, 8); show(); });
  on("[data-dn]", "click", (e) => { const s = e.currentTarget.dataset.dn, i = b.items.find(x => x.sku === s); const v = (R[s] || 0) - 1; if (v <= 0) { if (!i.protected) delete R[s]; } else R[s] = v; show(); });
  $("#bnow").onclick = () => { Object.keys(R).forEach(k => delete R[k]); b.items.forEach(i => { if (i.listed) R[i.sku] = i.facings; }); show(); };
  $("#bsug").onclick = () => { Object.keys(R).forEach(k => delete R[k]); Object.assign(R, b.suggestion); show(); };
  $("#bstore").onchange = (e) => { location.hash = `#/compass-builder/${e.target.value}?category=${encodeURIComponent(category)}`; };
  on("[data-bc]", "click", (e) => { CMP.cat = e.currentTarget.dataset.bc; location.hash = `#/compass-builder/${store}?category=${encodeURIComponent(CMP.cat)}`; });
  show();
}

// ---------- Did it work? ----------
async function compassResults() {
  loading("compass-results");
  let r; try { r = await api("/api/compass/results"); } catch (x) { return cmpErr("compass-results", x); }
  const V = { worked: ["Worked", "green", "#13853A"], hurt: ["Hurt sales", "red", "#D64545"], "no clear effect": ["No clear effect", "", "#8A94A6"] };
  shell("compass-results", `
    <div><div class="kicker">Did it work?${demoTag()}</div><h1>Every range change, measured against stores like it that didn't change</h1>
      <p class="lead">A change is judged on the whole need-state it touched, so a line that only took sales from its neighbours doesn't count as a win. Compass compares the stores that changed with stores in the same group that didn't, over the same weeks.</p></div>
    ${r.results.map(x => `<div class="card pad res"><div class="spread"><div style="flex:1 1 380px">
        <div class="row" style="gap:8px"><span class="mchip ${V[x.verdict][1]}">${V[x.verdict][0]}</span><span class="small muted">${day(x.change_date)} · ${plural(x.weeks_after, "week")} since · ${esc(x.need_states.join(", "))}</span></div>
        <h2 style="margin-top:8px;font-size:19px">${esc(x.reason)}</h2>
        <div class="small" style="margin-top:6px;line-height:20px">${x.dropped.length ? `<span class="mchip red">Dropped: ${esc(x.dropped.join(", "))}</span> ` : ""}${x.added.length ? `<span class="mchip green">Added: ${esc(x.added.join(", "))}</span>` : ""}</div>
        <div class="small muted" style="margin-top:8px">At ${esc(x.store_names.join(", "))}. Compared with ${plural(x.comparison.length, "store")} ${esc(x.group_names.join(", ").toLowerCase())} that didn't change.</div></div>
      <div class="resnum"><b style="color:${V[x.verdict][2]}">${spct(x.lift, 1)}</b><span>${esc(x.need_states.join(", ").toLowerCase())} sales against comparison stores</span><b style="font-size:18px;color:${V[x.verdict][2]}">${sgn(x.sales_year)}</b><span>of sales a year at these stores</span></div></div>
      ${lineChart({ labels: x.series.map(s => day(s.week)), series: [{ name: "Stores that changed", values: x.series.map(s => s.changed), color: V[x.verdict][2], width: 2.5 }, { name: "Stores like them", values: x.series.map(s => s.comparison), color: "#8A94A6", width: 2 }],
        yfmt: (v) => num(v), tipfmt: (v) => `${num(v)} (before = 100)`, height: 260, width: 1080, endLabels: false, xTicks: 7, marker: { i: x.series.findIndex(s => s.week >= x.change_date), label: "The change" }, aria: "Need-state sales, changed stores against comparison" })}
      ${legendRow([[V[x.verdict][2], "Stores that changed", "line"], ["#8A94A6", "Stores like them that didn't", "line"]])}<span class="small muted"> Sales of the need-state each week; the 8 weeks before the change = 100.</span>
      ${x.verdict === "hurt" ? `<div class="err small" style="margin-top:8px">Its shoppers didn't switch to the replacement. Compass now counts this line as hard to replace in stores like these, and won't suggest dropping it there.</div>` : ""}</div>`).join("") || `<div class="card pad muted">No range changes on file yet. Approved plans are measured here 6 and 12 weeks on.</div>`}`);
}

// ---------- Range rules ----------
async function compassRules() {
  loading("compass-rules");
  let r; try { r = await api("/api/compass/rules"); } catch (x) { return cmpErr("compass-rules", x); }
  const c = r.compass, line = (t, v, s) => `<tr><td>${t}${s ? `<div class="small muted">${s}</div>` : ""}</td><td class="r b nowrap">${v}</td></tr>`;
  shell("compass-rules", `<div><div class="kicker">For analysts · read only for now</div><h1>Range rules</h1>
      <p class="lead">The rules every range plan keeps. Ask your admin to change them; the next build uses the new values.</p></div>
    <div class="cols"><div class="main"><div class="card scroll"><table class="tbl"><tbody>
      ${line("Sales rate from", `the last ${c.recent_weeks} weeks`, "each line's sales a week, while it was on the shelf")}
      ${line("Store groups", c.store_groups, "stores grouped by what their shoppers buy")}
      ${line("Drop a line only if it sells under", `${c.drop_below_index}× stores like this`, "and not if it's a must-carry or new")}
      ${line("Leave new lines alone for", `${c.new_line_weeks} weeks`, "after launch, or after a store first stocks it")}
      ${line("Every need-state keeps at least", plural(c.keep_per_need_state, "line"))}
      ${line("A line counts as a gap if carried in", `${c.min_group_stores}+ stores like this`)}
      ${line("A new line gets", `${c.add_facings} facings`, `and is counted at ${pct(c.add_confidence, 0)} of what it sells in stores like this until proven`)}
      ${line("Most changes per store and category", `${c.max_drops} out, ${c.max_adds} in`)}
      ${line("A change must add at least", `${money(c.min_gain_week)} margin a week`)}
      ${line("Shoppers who switch when a line goes", `up to ${pct(c.transfer_max, 0)}`, "more when close substitutes stay: same brand, pack size or price tier")}
      ${line("Lines dropped a planner can approve", `${money(c.approve_limits.planner || 0)} of sales a year`)}
      ${line("Lines dropped a manager can approve", `${money(c.approve_limits.manager || 0)} of sales a year`)}</tbody></table></div></div>
    <aside class="aside"><div class="card pad"><h2 style="margin-bottom:6px">Must carry, every store</h2>${r.must.map(m => `<div class="rule"><span class="ok">${icon("check", 13)}</span><div>${esc(m)}</div></div>`).join("")}</div>
      <div class="card pad"><h2 style="margin-bottom:6px">New, left alone</h2>${r.new.map(m => `<div class="rule"><span class="ok">${icon("check", 13)}</span><div>${esc(m.name)}<div class="small muted">launched ${day(m.launched)}</div></div></div>`).join("") || `<p class="muted small">None.</p>`}</div></aside></div>`);
}

// ---------- the store manager's shelf changes ----------
async function compassStore() {
  shell("store", `<div class="phone"><div class="kicker">Loading…</div></div>`);
  const s = await api("/api/compass/mystore");
  const left = s.todo.filter(t => !t.done);
  const say = (o) => o.op === "drop" ? ["TAKE OFF THE SHELF", `${o.name}`, "Sell what's on the shelf, then take the label down. Don't reorder."]
    : o.op === "add" ? ["NEW ON THE SHELF", `${o.name}: ${o.facings_to} facings`, "It arrives with your next delivery. Put it next to similar lines."]
    : o.op === "more" ? ["MORE ROOM", `${o.name}: ${o.facings_from} → ${o.facings_to} facings`, "It sells more than it has room for here."]
    : ["LESS ROOM", `${o.name}: ${o.facings_from} → ${o.facings_to} facings`, "Give the space to the line above."];
  shell("store", `<div class="phone">
    <div class="row"><div class="mark">${COMPASS_MARK()}</div><b style="color:var(--navy)">Compass</b><span class="muted small" style="margin-left:auto">${esc(ME.name)}</span><button class="btn sm" id="logout">Sign out</button></div>
    <div class="phonehead"><div class="k">${esc(s.name)} · ${esc(s.group)}</div>
      <div class="t">${left.length ? `${plural(left.length, "shelf change")} to make` : s.todo.length ? "All shelf changes done. Thank you!" : "No shelf changes for now"}</div>
      <div class="k" style="margin-top:6px">${s.coming ? `${plural(s.coming, "more change")} being reviewed by your category team` : "Nothing else being reviewed"}</div></div>
    ${s.todo.map(t => `<div class="task ${t.done ? "done" : ""}"><div class="k">${esc(t.category.toUpperCase())}</div>
      ${t.ops.map(o => { const [k, h, d] = say(o); return `<div style="padding:4px 0"><div class="k" style="color:${o.op === "drop" ? "#B42318" : o.op === "add" ? "#13853A" : "#1B64BE"}">${k}</div><div class="t">${esc(h)}</div><div class="muted small" style="line-height:19px">${d}</div></div>`; }).join("")}
      ${t.done ? `<div class="row small"><span class="tick">${icon("check", 14, "currentColor", 3)}Done</span></div>` : `<div class="opts"><button class="btn primary" data-done="${t.plan_id}|${t.line_id}">Done</button></div>`}</div>`).join("")}
  </div>`);
  wireOut();
  on("[data-done]", "click", async (e) => { const [p, l] = e.currentTarget.dataset.done.split("|"); e.currentTarget.disabled = true;
    try { await post(`/api/compass/mystore/${p}/${l}/done`, {}); toast("Thanks. Your category team sees it's done."); compassStore(); } catch (x) { toast(x.message); } });
}
