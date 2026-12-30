// Crew: store staffing. Today, Coverage, a store's roster, a decision, People, What-if, Staffing rules.
"use strict";

const hn = (h) => `${((h + 11) % 12) + 1} ${h < 12 ? "am" : "pm"}`;
const hspan = (a, b) => (a < 12) === (b < 12) ? `${((a + 11) % 12) + 1}–${hn(b)}` : `${hn(a)}–${hn(b)}`;
const hshort = (a, b) => `${((a + 11) % 12) + 1}–${((b + 11) % 12) + 1}`;
const CK = { cover: ["Pharmacist gap", "shield"], plan: ["Fill short hours", "today"], shift: ["Add a shift", "clock"], overtime: ["Extra hours", "clock"],
  lend: ["Lend staff", "swap"], agency: ["Agency staff", "team"], trim: ["Trim hours", "orders"], leave: ["Leave", "team"], question: ["Quick question", "eido"] };
const CST = { proposed: "Waiting for you", escalated: "With a manager", approved: "Approved", rejected: "Turned down", expired: "Replaced by a newer roster" };
Object.assign(I, {
  shield: '<path d="M12 3l8 3v6c0 4.5-3.4 8.2-8 9-4.6-.8-8-4.5-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  swap: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
});
const CREW = { f: null, detailed: false, view: "approved", day: 5, store: null };
const crewKey = () => `crew.filters.${ME.email}`;
const crewLoadF = () => { try { return JSON.parse(localStorage.getItem(crewKey()) || "{}"); } catch { return {}; } };
const crewSaveF = (f) => { try { localStorage.setItem(crewKey(), JSON.stringify(f)); } catch { } };
function crewErr(active, x) {
  shell(active, `<div class="card pad"><h2>Crew can't show this yet</h2><p class="muted" style="margin-top:6px;line-height:21px">${esc(x.message)}</p>
    ${can("upload_data") ? `<a class="btn" style="margin-top:12px" href="#/data">Go to Files and builds</a>` : ""}</div>`);
}
const optCost = (d) => d.options && d.options.length ? d.options[d.chosen].cost : d.cost;
const optFills = (d) => d.options && d.options.length ? d.options[d.chosen].fills : d.hours;

// filter bar: region > store, and a day
function crewFilterBar(fo, F, days, withDay = true, withRole = false) {
  const stores = fo.regions.filter(r => !F.region || r.name === F.region).flatMap(r => r.stores);
  const sel = (id, label, all, opts) => `<label class="fsel ${F[id] != null && F[id] !== "" ? "on" : ""}"><span>${label}</span><select id="cf-${id}"><option value="">${all}</option>${opts.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(F[id] ?? "") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  const active = Object.keys(F).some(k => F[k] !== "" && F[k] != null);
  return `<div class="fbar" style="grid-template-columns:auto repeat(2,minmax(0,1fr)) auto repeat(${withDay && withRole ? 2 : 1},minmax(0,1fr)) auto">
    <span class="flead">${icon("filter", 15)}Filter</span>
    ${sel("region", "Region", "All regions", fo.regions.map(r => [r.name, r.name]))}
    ${sel("store", "Store", `All stores (${stores.length})`, stores.map(x => [x.code, `${x.code} · ${x.name}`]))}<span class="fdiv"></span>
    ${withRole ? sel("role", "Role", "All roles", fo.roles.map(r => [r, r[0].toUpperCase() + r.slice(1)])) : ""}
    ${withDay ? sel("day", "Day", "All 7 days", days.map((d, i) => [i, d])) : ""}
    <span class="fend">${active ? `<button class="btn sm" id="cf-clear">Clear</button>` : `<span class="muted small" style="padding-bottom:4px">Everything</span>`}</span></div>`;
}
function wireCrewFilters(fo, again) {
  const F = CREW.f, regOf = Object.fromEntries(fo.regions.flatMap(r => r.stores.map(x => [x.code, r.name])));
  ["region", "store", "day", "role"].forEach(k => {
    const el = $(`#cf-${k}`); if (!el) return;
    el.onchange = (e) => {
      const v = e.target.value; F[k] = k === "day" ? (v === "" ? "" : +v) : v;
      if (k === "store" && v) F.region = regOf[v];
      if (k === "region" && F.store && regOf[F.store] !== v) F.store = "";
      Object.keys(F).forEach(x => { if (F[x] === "" || F[x] == null) delete F[x]; });
      crewSaveF(F); again();
    };
  });
  const c = $("#cf-clear"); if (c) c.onclick = () => { CREW.f = {}; crewSaveF({}); again(); };
}

// ---------- Today ----------
function crewRow(d, o) {
  const a = d.actions || {}, ap = a.approve || {}, open = ["proposed", "escalated"].includes(d.status);
  const k = CK[d.kind] || [d.kind, "today"], cost = optCost(d), fills = optFills(d);
  const chips = [];
  if (d.rx) chips.push(`<span class="mchip red"><i></i>No pharmacist for ${plural(d.gap_hours, "hour")}</span>`);
  else if (d.gap_hours > 0) chips.push(`<span class="mchip red"><i></i>${num(d.gap_hours)} h short</span>`);
  if (d.days) chips.push(`<span class="mchip">${esc(d.days.replaceAll(", ", " · "))}</span>`);
  if (d.store_code) chips.push(`<span class="mchip">${esc(d.region || "")}</span>`);
  if (d.status === "proposed" && !ap.ok && ap.limit != null && cost > 0) chips.push(`<span class="mchip amber">${money(cost)} · over your ${money(ap.limit)} limit</span>`);
  if (d.status === "escalated") chips.push(`<span class="mchip amber">With a manager${d.escalated_name ? ` · sent by ${esc(d.escalated_name)}` : ""}</span>`);
  if (d.status === "approved") chips.push(`<span class="mchip green">Approved${d.decided_name ? ` · ${esc(d.decided_name)}` : ""}</span>`);
  if (d.status === "rejected") chips.push(`<span class="mchip red">Turned down${d.decided_name ? ` · ${esc(d.decided_name)}` : ""}</span>`);
  let acts;
  if (open && ap.ok) acts = `<button class="btn primary sm" data-approve="${d.decision_id}">Approve</button><a class="btn sm" href="#/crew-decision/${d.decision_id}" data-open>Details</a>`;
  else if (d.status === "proposed") acts = `<a class="btn dark sm" href="#/crew-decision/${d.decision_id}" data-open>Review and send up</a>`;
  else acts = `<a class="btn sm" href="#/crew-decision/${d.decision_id}" data-open>Open</a>`;
  const hv = d.kind === "leave" ? `<b>${d.options[0].notes[0] === "No gap created" ? "No gap" : `${num(-fills)} h`}</b><span>${d.options[0].notes[0] === "No gap created" ? "if approved" : "short if approved"}</span>`
    : fills < 0 ? `<b>${num(fills)} h</b><span>saves ${money(-cost)}</span>`
    : `<b>${num(fills)} h</b><span>${cost > 0 ? `${money(cost)} extra pay` : "covered · no extra pay"}</span><span class="imp"><i style="width:${Math.max(Math.min(fills / o.max, 1), 0.04) * 100}%"></i></span>`;
  return `<div class="qrow ${open ? "" : "done"}" tabindex="0" data-id="${d.decision_id}">
    <span class="kic k-c${d.kind}">${icon(k[1], 17)}</span>
    <div><div class="t"><a href="#/crew-decision/${d.decision_id}">${esc(d.title)}</a></div><div class="meta"><span class="chip k-c${d.kind}">${esc(k[0])}</span>${chips.join("")}</div>
      ${o.detailed && d.why ? `<div class="w">${esc(d.why)}</div>` : ""}</div>
    <div class="v">${hv}</div><div class="acts">${acts}</div></div>`;
}
async function crewDecide(id, action, text = "", option = null) {
  return post(`/api/crew/decisions/${id}/${action}`, { text, option });
}
async function crewToday() {
  loading("crew");
  if (!CREW.f) CREW.f = crewLoadF();
  const F = CREW.f, qs = new URLSearchParams();
  ["region", "store", "day"].forEach(k => { if (F[k] !== undefined && F[k] !== "") qs.set(k, F[k]); });
  let t; try { t = await api(`/api/crew/today?${qs}`); } catch (x) { return crewErr("crew", x); }
  const ds = t.decisions, mine = ds.filter(d => d.status === "proposed"), T = t.tiles;
  if (!Object.keys(t.picked).length) COUNTS.crew = mine.length || null;
  const yours = mine.filter(d => (d.actions.approve || {}).ok), up = mine.filter(d => !(d.actions.approve || {}).ok);
  const withMgr = ds.filter(d => d.status === "escalated"), closed = ds.filter(d => !["proposed", "escalated"].includes(d.status));
  const yc = yours.reduce((s, d) => s + Math.max(optCost(d), 0), 0), yh = yours.reduce((s, d) => s + Math.max(optFills(d), 0), 0);
  const max = Math.max(...ds.map(d => Math.abs(optFills(d))), 1), o = { max, detailed: CREW.detailed };
  const done = ds.length - mine.length;
  const hour = new Date().getHours(), hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const where = [F.store || F.region, F.day !== undefined ? t.days[F.day] : null].filter(Boolean).join(", ");
  const mins = Math.max(5, Math.round(mine.length * 1.5 / 5) * 5);
  const sec = (cls, title, help, list, right, extra = "") => list.length ? `<section class="qsec ${cls}"><div class="qhead"><h2>${esc(title)}</h2><span class="n">${list.length}</span><span class="s">${help}</span><div class="r">${right}</div></div>${extra}${list.map(d => crewRow(d, o)).join("")}</section>` : "";
  shell("crew", `
    <div class="spread" style="align-items:center"><div style="flex:1 1 520px"><div class="kicker">Rosters for next week, ${day(t.week_start)} to ${day(new Date(new Date(t.week_start).getTime() + 6 * 864e5).toISOString())}${demoTag()}</div>
      <h1>${hello}, ${esc(ME.name.split(" ")[0])}. ${mine.length ? `${plural(mine.length, "roster decision needs", "roster decisions need")} you${where ? ` in ${esc(where)}` : ""}.` : "Nothing needs you right now."}</h1>
      <p class="lead">${mine.length ? `About ${plural(mins, "minute")}. Together they close <b>${num(T.closes)} of the ${num(T.short)} person-hours</b> your stores are short, for ${money(T.pay)} of extra pay. ` : ""}Crew drafted ${num(T.shifts)} shifts for ${num(T.people)} people overnight, inside everyone's contract and rest rules.</p></div>
      <div class="card pad-s progcard">${ring(ds.length ? done / ds.length : 1, { size: 60, stroke: 7, color: "#F2A93B", label: `${done}/${ds.length}`, fs: 14 })}<div><b>${done ? `${done} of ${ds.length} done` : "Not started yet"}</b><div class="muted small">${mine.length ? `about ${mins} min left` : "all clear"}</div></div></div></div>
    ${crewFilterBar(t.filters, F, t.days)}
    <div class="tiles">
      ${tile({ l: "Short next week", icon: "clock", iconBg: "#FDECEC", iconInk: "#B42318", v: `${num(T.short)} h`, cls: "short", s: `person-hours at ${plural(T.short_stores, "store")}, after what's approved` })}
      ${tile({ l: "Today's list closes", icon: "approvals", v: `${num(T.closes)} h`, s: `for ${money(T.pay)} of extra pay, if all are approved` })}
      ${tile({ l: "Pharmacist on duty", icon: "shield", v: pct(T.rx_cover), s: T.rx_gaps ? `of open hours · ${plural(T.rx_gaps, "hour")} without one at ${plural(T.rx_gap_stores, "store")}` : "of open hours · no gaps", delta: T.rx_gaps ? { text: `${T.rx_gap_stores} gaps`, good: false } : null })}
      ${tile({ l: "Hours over what's needed", icon: "products", iconBg: "#E8F1FD", iconInk: "#1B64BE", v: `${num(T.over)} h`, cls: "extra", s: "mostly quiet weekday afternoons" })}
    </div>
    <div class="cols"><div class="main">
      <div class="qtools"><div class="seg" role="group">${[["all", "All"], ["gap", "Gaps"], ["leave", "Leave"], ["trim", "Trims"]].map(([k, l]) => `<button data-ck="${k}" class="${(CREW.kind || "all") === k ? "on" : ""}">${l}<em>${mine.filter(d => k === "all" || (k === "gap" ? !["leave", "trim"].includes(d.kind) : d.kind === k)).length}</em></button>`).join("")}</div>
        <div class="seg" role="group"><button data-cv="0" class="${CREW.detailed ? "" : "on"}">Compact</button><button data-cv="1" class="${CREW.detailed ? "on" : ""}">With reasons</button></div>
        <span class="hint"><kbd>J</kbd><kbd>K</kbd> move <kbd>A</kbd> approve <kbd>↵</kbd> open</span></div>
      <div id="cq" style="display:flex;flex-direction:column;gap:14px"></div></div>
      <aside class="aside">
        <div class="card pad"><div class="hd2"><h2>Where the gaps are</h2></div><p class="sub2">Person-hours short next week, by region</p>
          ${hbars(t.by_region.map(r => ({ l: r.region, v: r.short, c: "#D64545", href: "#/crew-coverage" })), (v) => `${num(v)} h`)}
          <a href="#/crew-coverage" class="btn block" style="margin-top:14px">See the coverage map</a></div>
        <div class="card pad"><div class="row" style="gap:14px;align-items:center">${ring(T.need_hours ? Math.min(T.on_hours / T.need_hours, 1) : 1, { size: 48, stroke: 6, color: "#13853A", label: "✓", fs: 17 })}
          <div><h2>Drafted for you overnight</h2><div class="muted small">${num(T.shifts)} shifts · ${num(T.on_hours)} h · ${plural(t.filters.regions.flatMap(r => r.stores).length, "store")}</div></div></div>
          <p class="muted small" style="line-height:19px;margin-top:10px">A pharmacist every open hour where there's one to roster, everyone inside their contract, ${ME.role === "planner" ? "rest and day-off rules kept." : "rest rules kept."}</p>
          <div class="row" style="margin-top:8px;font-size:13px;font-weight:600;gap:16px"><a href="#/crew-roster">See rosters</a><a href="#/crew-rules">The rules</a></div></div>
        ${t.approved.n ? `<a class="dark-card" href="#/crew-coverage"><div class="k">THIS WEEK SO FAR</div><div class="t">${plural(t.approved.n, "change")} approved, closing ${num(t.approved.hours)} person-hours for ${money(t.approved.pay)}</div><div class="s">See the coverage →</div></a>` : ""}
      </aside></div>`);
  const draw = () => {
    const pass = (d) => { const k = CREW.kind || "all"; return k === "all" || (k === "gap" ? !["leave", "trim"].includes(d.kind) : d.kind === k); };
    const Y = yours.filter(pass), U = up.filter(pass);
    $("#cq").innerHTML = `
      ${sec("mine", "Yours to approve", `inside your ${money(t.limit)} limit · closes ${num(Y.reduce((s, d) => s + Math.max(optFills(d), 0), 0))} h for ${money(Y.reduce((s, d) => s + Math.max(optCost(d), 0), 0))}`, Y, Y.length > 1 ? `<button class="btn primary sm" id="callok">Approve all ${Y.length}</button>` : "",
        `<div class="qconfirm" id="cokbox" hidden><span>Approve <b>${plural(Y.length, "change")}</b>: ${money(Y.reduce((s, d) => s + Math.max(optCost(d), 0), 0))} of extra pay. Each is logged with your name.</span><button class="btn primary sm" id="cokgo">Yes, approve all ${Y.length}</button><button class="btn sm" id="cokno">Cancel</button></div>`)}
      ${sec("up", "Over your limit: send to a manager", "a manager decides these; add one line on why", U, U.length > 1 ? `<button class="btn dark sm" id="callup">Send all ${U.length} with one note</button>` : "",
        `<div class="qconfirm" id="cupbox" hidden><span>Send <b>${plural(U.length, "change")}</b> to a manager. Your note goes with each one.</span><textarea id="cupnote" placeholder="e.g. Weekend customers are up again; agency is the only option at S08"></textarea><button class="btn dark sm" id="cupgo">Send to a manager</button><button class="btn sm" id="cupno">Cancel</button></div>`)}
      ${sec("", "With a manager", "sent up; you'll see the decision here", withMgr.filter(pass), "")}
      ${closed.length ? `<details class="qsec"><summary class="qhead"><span class="chev">${icon("next", 14)}</span><h2>Done</h2><span class="n">${closed.length}</span><span class="s">approved or turned down</span></summary>${closed.map(d => crewRow(d, o)).join("")}</details>` : ""}
      ${ds.length ? "" : `<div class="card pad muted">${where ? `No roster decisions for ${esc(where)}.` : "No roster decisions this week."}</div>`}`;
    on("[data-approve]", "click", async (e) => {
      const b = e.currentTarget; b.disabled = true;
      try { await crewDecide(b.dataset.approve, "approve"); toast("Approved. The store sees the new roster."); crewToday(); } catch (x) { toast(x.message); b.disabled = false; }
    });
    const ok = $("#callok"); if (ok) ok.onclick = () => { $("#cokbox").hidden = false; };
    const no = $("#cokno"); if (no) no.onclick = () => { $("#cokbox").hidden = true; };
    const go = $("#cokgo"); if (go) go.onclick = async () => { go.disabled = true; let n = 0; for (const d of Y) { try { await crewDecide(d.decision_id, "approve"); n++; } catch (x) { toast(`${d.decision_id}: ${x.message}`); } } toast(`Approved ${plural(n, "change")}`); crewToday(); };
    const au = $("#callup"); if (au) au.onclick = () => { $("#cupbox").hidden = false; $("#cupnote").focus(); };
    const un = $("#cupno"); if (un) un.onclick = () => { $("#cupbox").hidden = true; };
    const ug = $("#cupgo"); if (ug) ug.onclick = async () => { const note = $("#cupnote").value.trim(); if (!note) { toast("Add a short note for the manager"); return; } ug.disabled = true; let n = 0;
      for (const d of U) { try { await crewDecide(d.decision_id, "escalate", note); n++; } catch (x) { toast(`${d.decision_id}: ${x.message}`); } } toast(`Sent ${plural(n, "change")} to a manager`); crewToday(); };
  };
  draw();
  $$("[data-ck]").forEach(b => b.onclick = () => { CREW.kind = b.dataset.ck; $$("[data-ck]").forEach(x => x.classList.toggle("on", x === b)); draw(); });
  $$("[data-cv]").forEach(b => b.onclick = () => { CREW.detailed = b.dataset.cv === "1"; $$("[data-cv]").forEach(x => x.classList.toggle("on", x === b)); draw(); });
  wireCrewFilters(t.filters, crewToday);
}

// ---------- Coverage ----------
const cbucket = (c) => c.short >= 4 ? 0 : c.short > 0 ? 1 : c.over >= 4 ? 4 : c.over >= 2 ? 3 : 2;
async function crewCoverage(region) {
  loading("crew-coverage");
  let c; try { c = await api(`/api/crew/coverage?view=${CREW.view}${region ? `&region=${encodeURIComponent(region)}` : ""}`); } catch (x) { return crewErr("crew-coverage", x); }
  const T = c.tiles, by = {};
  c.cells.forEach(x => { by[`${x.store}|${x.day}|${x.part}`] = x; });
  const regions = [...new Set(c.stores.map(s => s.region))];
  const pick = CREW.cell && by[CREW.cell] ? by[CREW.cell] : null;
  const head = `<tr><th style="width:150px"></th>${c.days.map(d => `<th class="dh" colspan="3">${d.split(" ")[0]} <span class="muted" style="font-weight:500">${d.split(" ")[1]}</span></th>`).join("")}<th style="width:58px"></th></tr>
    <tr><th></th>${c.days.map(() => c.parts.map(p => `<th>${p}</th>`).join("")).join("")}<th style="text-align:right">Short</th></tr>`;
  const body = regions.map(r => `<tr class="rg"><td colspan="23">${esc(r)}</td></tr>` + c.stores.filter(s => s.region === r).map(s => `<tr><td class="nm"><a href="#/crew-roster/${s.code}" style="color:inherit;text-decoration:none">${s.code} <span>${esc(s.name)}</span></a></td>
    ${c.days.map((_, d) => c.parts.map(p => { const x = by[`${s.code}|${d}|${p}`]; if (!x) return `<td></td>`; const k = `${s.code}|${d}|${p}`;
      return `<td class="b${cbucket(x)} ${x.rx_gap ? "rx" : ""} ${CREW.cell === k ? "on" : ""}" data-cell="${k}" style="cursor:pointer" ${tipAttr([`${s.code} ${s.name} · ${c.days[d]} ${p}`, x.short ? `${x.short} person-hours short` : x.over ? `${x.over} over what's needed` : "About right", x.rx_gap ? `${x.rx_gap} h with no pharmacist` : "", `Busiest hour: ${num(x.peak)} customers`])}>${x.rx_gap ? "Rx" : x.short ? `−${x.short}` : x.over >= 2 ? `+${x.over}` : ""}</td>`; }).join("")).join("")}
    <td style="text-align:right;font-weight:700;color:${s.short ? "var(--short)" : "var(--muted)"}">${s.short ? `${num(s.short)} h` : "–"}</td></tr>`).join("")).join("");
  const big = [...c.stores].sort((a, b) => b.short - a.short).slice(0, 5);
  const fixes = pick ? c.open.filter(o => o.store === pick.store) : [];
  shell("crew-coverage", `
    <div class="spread" style="align-items:flex-end"><div style="flex:1 1 560px"><div class="kicker">Next week · ${plural(c.stores.length, "store")}${demoTag()}</div>
      <h1>Where next week's rosters are short, and where there are hours to spare</h1>
      <p class="lead">Each square is a store for part of a day: the people on the roster against what its expected customers need. Click one for the detail.</p></div>
      <div class="seg" role="group">${[["draft", "Draft as Crew made it"], ["approved", "With approved changes"], ["all", "With every suggested change"]].map(([k, l]) => `<button data-view="${k}" class="${CREW.view === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
    <div class="tiles">
      ${tile({ l: "Hours needed", icon: "clock", v: `${num(T.need)} h`, s: "person-hours, from expected customers" })}
      ${tile({ l: "On the roster", icon: "orders", v: `${num(T.on)} h`, s: `${num(T.people)} people, ${num(T.shifts)} shifts` })}
      ${tile({ l: "Short", icon: "warn", iconBg: "#FDECEC", iconInk: "#B42318", v: `${num(T.short)} h`, cls: "short", s: `at ${plural(T.short_stores, "store")}${T.rx_gap ? ` · ${T.rx_gap} h with no pharmacist` : ""}` })}
      ${tile({ l: "Over what's needed", icon: "products", iconBg: "#E8F1FD", iconInk: "#1B64BE", v: `${num(T.over)} h`, cls: "extra", s: "where the roster has more people than customers need" })}
    </div>
    <div class="row"><span class="kicker">Region</span><select class="pill" id="creg"><option value="">All regions</option>${c.filters.regions.map(r => `<option ${r.name === region ? "selected" : ""}>${esc(r.name)}</option>`).join("")}</select></div>
    <div class="cols"><div class="main"><div class="card pad"><div class="hd2"><h2>Every store, every part of the week</h2><span class="kicker">person-hours short or over</span></div>
      <div style="margin:8px 0 6px">${legendRow([["#D64545", "Short by 4 h or more"], ["#F3A58F", "Short by less"], ["#E3E7EC", "About right"], ["#9DC8F7", "2–3 h over"], ["#2370CD", "4 h or more over"]])}<span class="small" style="display:inline-flex;align-items:center;gap:6px;margin-left:4px"><i style="width:12px;height:12px;border-radius:3px;box-shadow:inset 0 0 0 2px #6D28D9;display:inline-block"></i>No pharmacist on duty</span></div>
      <div style="overflow-x:auto"><table class="heat">${head}${body}</table></div>
      <p class="small muted" style="margin-top:10px">AM until 1 pm · PM 1–5 pm · Eve 5 pm to closing. Person-hours: two people short for three hours is −6.</p></div></div>
      <aside class="aside">${pick ? (() => { const s = c.stores.find(x => x.code === pick.store);
        return `<div class="card pad" style="display:flex;flex-direction:column;gap:12px"><div><div class="kicker">${esc(pick.store)} ${esc(s.name)} · ${c.days[pick.day]}, ${pick.part}</div>
          <h2 style="margin-top:4px">${pick.short ? `${pick.short} person-hours short` : pick.over ? `${pick.over} more than needed` : "About right"}</h2></div>
          <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px"><div class="stat2"><b>${num(pick.need)}</b><span>person-hours needed</span></div><div class="stat2"><b class="${pick.short ? "short" : ""}">${num(pick.on)}</b><span>on the roster</span></div><div class="stat2"><b>${num(pick.peak)}</b><span>customers, busiest hour</span></div></div>
          ${pick.rx_gap ? `<div class="err small">${plural(pick.rx_gap, "hour")} with no pharmacist on duty</div>` : ""}
          ${fixes.map(f => `<div class="fix" style="padding:12px;border:1px solid var(--line);border-radius:10px"><div class="top"><span class="chip k-c${f.kind}">${esc((CK[f.kind] || [f.kind])[0])}</span><b>${num(f.hours)} h</b></div><div class="t">${esc(f.title)}</div><div class="w">${f.cost > 0 ? `${money(f.cost)} extra pay` : f.cost < 0 ? `saves ${money(-f.cost)}` : "No extra pay"} · ${esc(CST[f.status])}</div><div><a class="btn sm" href="#/crew-decision/${f.decision_id}">Open</a></div></div>`).join("")}
          <a class="btn" href="#/crew-roster/${pick.store}?day=${pick.day}">Open the store's roster</a></div>`; })() : ""}
        <div class="card"><div class="pad" style="padding-bottom:6px"><h2>Biggest gaps</h2><p class="muted small">Person-hours short next week</p></div>
          ${big.map(s => `<div class="fix"><div class="top"><b style="margin-left:0">${s.code} ${esc(s.name)}</b><b class="short">${num(s.short)} h</b></div><div class="w">${s.rx_gap ? `incl. ${s.rx_gap} h with no pharmacist · ` : ""}${num(s.over)} h over elsewhere in the week</div><div><a class="btn sm" href="#/crew-roster/${s.code}">Open the roster</a></div></div>`).join("")}</div></aside></div>`);
  on("[data-view]", "click", (e) => { CREW.view = e.currentTarget.dataset.view; crewCoverage(region); });
  on("[data-cell]", "click", (e) => { CREW.cell = e.currentTarget.dataset.cell; crewCoverage(region); });
  $("#creg").onchange = (e) => crewCoverage(e.target.value || null);
}

// ---------- one store's roster ----------
function dayChart(hours, opens) {
  const W = 820, H = 210, L = 34, R = 10, T = 16, B = 26, n = hours.length, max = Math.max(4, ...hours.map(h => Math.max(h.need, h.on, h.after))) + 1;
  const x = (i) => L + i * (W - L - R) / n, y = (v) => T + (H - T - B) * (1 - v / max), bw = (W - L - R) / n;
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="People needed and on the roster, each hour">`;
  for (let v = 0; v <= max; v += max > 8 ? 2 : 1) s += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="${v ? "#EDF0F4" : "#CBD2DC"}"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
  hours.forEach((h, i) => {
    s += `<rect x="${x(i) + 3}" y="${y(h.need)}" width="${bw - 6}" height="${y(0) - y(h.need)}" rx="4" fill="#E3E7EC"/>`;
    if (h.on < h.need) s += `<rect x="${x(i) + 3}" y="${y(h.need)}" width="${bw - 6}" height="${y(h.on) - y(h.need)}" rx="4" fill="#F6C9C0"/><text x="${x(i) + bw / 2}" y="${y(h.need) - 5}" text-anchor="middle" style="fill:#B42318;font-weight:700">−${h.need - h.on}</text>`;
    if (!h.rx) s += `<text x="${x(i) + bw / 2}" y="${y(0) - 6}" text-anchor="middle" style="fill:#6D28D9;font-weight:700">Rx</text>`;
    if (i % 2 === 0 || i === n - 1) s += `<text x="${x(i) + bw / 2}" y="${H - 8}" text-anchor="middle">${hn(h.hour).replace(" ", "")}</text>`;
    s += `<rect x="${x(i)}" y="${T}" width="${bw}" height="${H - T - B}" fill="transparent" ${tipAttr([hn(h.hour), `Needed: ${h.need}`, `On the roster: ${h.on}`, h.after !== h.on ? `With suggested changes: ${h.after}` : "", `Customers expected: ${num(h.customers)}`, h.rx ? "" : "No pharmacist on duty"])}/>`;
  });
  const step = (k) => hours.map((h, i) => `${i ? "L" : "M"}${x(i)},${y(h[k])}L${x(i + 1)},${y(h[k])}`).join("");
  if (hours.some(h => h.after !== h.on)) s += `<path d="${step("after")}" fill="none" stroke="#D98A0B" stroke-width="2.2" stroke-dasharray="5 4"/>`;
  return s + `<path d="${step("on")}" fill="none" stroke="#0B2545" stroke-width="2.5"/></svg>`;
}
async function crewRoster(arg) {
  loading("crew-roster");
  const [st, q0] = String(arg || "").split("?");
  const store = (st || CREW.store || "S01").toUpperCase(); CREW.store = store;
  const dq = new URLSearchParams(q0 || "").get("day"); if (dq !== null) CREW.day = +dq;
  let r; try { r = await api(`/api/crew/roster/${store}?day=${CREW.day}`); } catch (x) { return crewErr("crew-roster", x); }
  const S = r.store, o = S.opens, cl = S.closes, NH = cl - o;
  let fo = null; try { fo = (await api("/api/crew/coverage?view=approved")).filters; } catch { }
  const dayPeople = r.people.filter(p => p.week[r.day]);
  const prop = r.proposed.filter(s => s.day === r.day);
  const pos = (a, b) => `left:${(a - o) / NH * 100}%;width:${(b - a) / NH * 100}%`;
  const rolec = (p) => p.agency ? "new" : p.role === "pharmacist" ? "ph" : p.role === "cashier" ? "ca" : "as";
  const gantt = `<div class="gantt"><div></div><div class="axis" style="position:relative;height:16px">${Array.from({ length: Math.ceil(NH / 2) }, (_, k) => `<span style="position:absolute;left:${k * 2 / NH * 100}%;transform:translateX(${k ? "-50%" : "0"})">${hn(o + k * 2).replace(" ", "")}</span>`).join("")}</div>
    ${dayPeople.map(p => { const w = p.week[r.day], away = w.store !== S.code; return `<div class="who">${esc(p.name)}<small>${esc(p.role)}${p.home_store && p.home_store !== S.code ? ` · from ${p.home_store}` : ""}${away ? ` · at ${w.store}` : ""}</small></div>
      <div class="lane"><div class="bar ${away ? "brk" : rolec(p)}" style="${pos(w.start, w.end)}${away ? ";border:1.5px dashed #9AA4B2;color:var(--muted)" : ""}">${hshort(w.start, w.end)}${w.changed_by ? " · approved change" : ""}</div></div>`; }).join("")}
    ${prop.map(s => `<div class="who">${esc(s.name || "New shift")}<small>suggested · ${esc(s.role || "")}</small></div><div class="lane"><div class="bar new" style="${pos(s.start, s.end)}">Suggested: ${hshort(s.start, s.end)}</div></div>`).join("")}
    ${dayPeople.length + prop.length ? "" : `<div></div><div class="muted">Nobody rostered.</div>`}</div>`;
  const covd = (d) => d.need ? Math.round(d.on / d.need * 100) : 100;
  const maxh = Math.max(48, ...r.people.map(p => p.contract));
  shell("crew-roster", `
    <div class="row small"><a href="#/crew-coverage">Coverage</a><span class="muted">›</span><span class="muted">${esc(S.region)}</span><span class="muted">›</span><b>${S.code} ${esc(S.name)}</b>
      ${fo ? `<select class="pill" id="cstore" style="margin-left:auto">${fo.regions.map(g => `<optgroup label="${esc(g.name)}">${g.stores.map(x => `<option value="${x.code}" ${x.code === S.code ? "selected" : ""}>${x.code} · ${esc(x.name)}</option>`).join("")}</optgroup>`).join("")}</select>` : ""}</div>
    <div class="spread" style="align-items:flex-end"><div style="flex:1 1 560px"><h1>${S.code} ${esc(S.name)}: ${r.totals.short ? `${num(r.totals.short)} person-hours short next week` : "every hour covered next week"}</h1>
      <p class="lead">${plural(r.people.filter(p => p.home_store === S.code).length, "person", "people")}, ${num(r.totals.on)} hours on the roster against ${num(r.totals.need)} needed. Open ${hn(o)} to ${hn(cl)}. Pick a day to see it hour by hour.</p></div></div>
    <div class="wk7">${r.days.map(d => `<button data-day="${d.day}" class="${d.day === r.day ? "on" : ""}">${d.label}<em class="${d.day === r.day ? "" : d.short ? "short" : d.over > 4 ? "extra" : ""}">${covd(d)}% covered</em></button>`).join("")}</div>
    <div class="cols"><div class="main">
      <div class="card pad"><div class="hd2"><h2>${r.days[r.day].label}: people needed and on the roster, hour by hour</h2><span class="kicker">${r.days[r.day].short ? `${r.days[r.day].short} person-hours short` : "covered"}</span></div>
        <div style="margin:8px 0 4px">${legendRow([["#E3E7EC", "People needed for the customers expected"], ["#F6C9C0", "Short"], ["#0B2545", "On the roster", "line"], ["#D98A0B", "With suggested changes", true]])}</div>
        ${dayChart(r.hours, o)}
        <p class="small muted" style="margin-top:4px">Needed = a pharmacist whenever the store is open, plus one person for every ${ME.crew_per || 35} customers an hour, from the last 4 weeks of bills. ${num(r.days[r.day].customers)} customers expected.</p></div>
      <div class="card pad"><div class="hd2"><h2>Who's on, ${r.days[r.day].label}</h2><span class="kicker">approved roster, with suggestions dashed</span></div><div style="margin-top:12px">${gantt}</div></div>
      <div class="card scroll"><div class="cardhead"><h2>The whole week</h2><span class="kicker">hours against each person's contract</span></div>
        <table class="tbl"><thead><tr><th>Person</th>${r.days.map(d => `<th class="r">${d.label}</th>`).join("")}<th>Hours</th></tr></thead><tbody>
        ${r.people.map(p => `<tr><td class="nowrap"><b>${esc(p.name)}</b> ${p.role === "pharmacist" ? `<span class="skill ph">Rx</span>` : ""}<div class="small muted">${esc(p.role)}${p.part_time ? ", part-time" : ""}${p.home_store && p.home_store !== S.code ? ` · from ${p.home_store}` : ""}</div></td>
          ${r.days.map(d => { const w = p.week[d.day]; return `<td class="r nowrap ${w ? "" : "muted"}" style="${w && w.changed_by ? "color:#8A5A00;font-weight:700" : ""}">${w ? (w.store !== S.code ? `at ${w.store}` : hshort(w.start, w.end)) : "off"}</td>`; }).join("")}
          <td class="nowrap"><div class="pbar"><span class="tr" style="flex:0 0 48px"><i style="width:${Math.min(p.hours / maxh, 1) * 100}%;background:${p.hours >= 48 ? "#F2A93B" : "#0B2545"}"></i>${p.contract ? `<s style="left:${p.contract / maxh * 100}%"></s>` : ""}</span><b class="small nowrap">${num(p.hours)}${p.contract ? `/${num(p.contract)}` : ""}</b></div></td></tr>`).join("")}</tbody></table>
        <p class="small muted" style="padding:10px 18px 14px">Amber: an approved change. Rx: registered pharmacist.</p></div>
    </div>
    <aside class="aside">
      <div class="card pad"><h2 style="margin-bottom:8px">Rules this roster keeps</h2>
        ${r.rules.map(x => `<div class="rule"><span class="${x.ok ? "ok" : "no"}">${x.ok ? icon("check", 13) : "!"}</span><div>${esc(x.text)}${x.sub ? `<div class="small muted">${esc(x.sub)}</div>` : ""}</div></div>`).join("")}</div>
      <div class="card"><div class="pad" style="padding-bottom:6px"><h2>Changes for this store</h2><p class="muted small">Cheapest first: people the store has, then a nearby store, then agency</p></div>
        ${r.decisions.map(d => `<div class="fix"><div class="top"><span class="chip k-c${d.kind}">${esc((CK[d.kind] || [d.kind])[0])}</span><b>${num(optFills(d))} h</b></div><div class="t">${esc(d.title)}</div>
          <div class="w">${optCost(d) > 0 ? `${money(optCost(d))} extra pay` : optCost(d) < 0 ? `saves ${money(-optCost(d))}` : "No extra pay"} · ${esc(CST[d.status])}</div>
          <div class="row" style="gap:8px">${d.status === "proposed" && (d.actions.approve || {}).ok ? `<button class="btn primary sm" data-approve="${d.decision_id}">Approve</button>` : ""}<a class="btn sm" href="#/crew-decision/${d.decision_id}">Open</a></div></div>`).join("") || `<div class="pad muted">No changes suggested.</div>`}</div>
      ${r.leave.length ? `<div class="card pad"><h2 style="margin-bottom:6px">Leave on file</h2>${r.leave.map(l => `<div class="rule"><span class="${l.status === "approved" ? "ok" : "no"}">${l.status === "approved" ? icon("check", 13) : "?"}</span><div><b>${esc(l.name)}</b>, ${day(l.start)}${l.end !== l.start ? `–${day(l.end)}` : ""}<div class="small muted">${l.status === "approved" ? "Approved" : "Asked for, waiting"}${l.reason ? ` · ${esc(l.reason)}` : ""}</div></div></div>`).join("")}</div>` : ""}
    </aside></div>`);
  on("[data-day]", "click", (e) => { CREW.day = +e.currentTarget.dataset.day; crewRoster(S.code); });
  const cs = $("#cstore"); if (cs) cs.onchange = (e) => { location.hash = `#/crew-roster/${e.target.value}`; };
  on("[data-approve]", "click", async (e) => { const b = e.currentTarget; b.disabled = true; try { await crewDecide(b.dataset.approve, "approve"); toast("Approved"); crewRoster(S.code); } catch (x) { toast(x.message); b.disabled = false; } });
}

// ---------- a decision ----------
async function crewDecision(id) {
  loading("crew");
  let d; try { d = await api(`/api/crew/decisions/${encodeURIComponent(id)}`); } catch (x) { return crewErr("crew", x); }
  const a = d.actions, lim = a.limit, open = ["proposed", "escalated"].includes(d.status), k = CK[d.kind] || [d.kind, "today"];
  let pick = d.chosen;
  const cost = (i) => d.options[i].cost, okFor = (i) => a.approve && (a.approve.ok || (a.approve.limit != null && cost(i) <= a.approve.limit && open && can("approve")));
  const optCard = (o, i) => `<div class="opt ${i === pick ? "pick" : ""}" data-opt="${i}" style="cursor:${open ? "pointer" : "default"}">${i === d.chosen ? `<span class="tag">${d.status === "approved" ? "Approved" : "Crew's pick"}</span>` : ""}
    <div class="ot">${esc(o.label)}</div><div class="kv"><span>Fills</span><b>${o.fills < 0 ? `${num(-o.fills)} h trimmed` : `${num(o.fills)} of ${num(d.gap_hours || o.fills)} h`}</b><span>${o.cost < 0 ? "Saves" : "Extra pay"}</span><b>${money(Math.abs(o.cost))}</b>
      <span>Your limit</span><b class="${o.cost > lim ? "short" : "good"}">${o.cost > lim ? "Over" : "Inside"}</b></div>
    <div>${(o.parts || []).map(p => `<div class="rule" style="padding:6px 0"><span class="ok">${icon("check", 12)}</span><div class="small"><b>${esc(p.label)}</b><div class="muted">${esc(p.title.replace(/^.*?, /, ""))} · ${p.cost > 0 ? money(p.cost) : "no extra pay"}</div></div></div>`).join("")
      || (o.notes || []).map(n => `<div class="rule" style="padding:6px 0"><span class="ok">${icon("check", 12)}</span><div class="small">${esc(n)}</div></div>`).join("")}</div></div>`;
  const grid = (d.grid || []).map(g => `<div style="margin-top:10px"><div class="small b" style="margin-bottom:4px">${esc(g.label)}</div><table class="hg"><thead><tr><th style="width:150px"></th>${g.hours.map(h => `<th>${hn(h).replace(" ", "")}</th>`).join("")}</tr></thead><tbody>
    <tr><td class="l">Needed</td>${g.need.map(v => `<td>${v}</td>`).join("")}</tr>
    <tr><td class="l">On the roster now</td>${g.now.map((v, i) => `<td class="${v < g.need[i] ? "s" : ""}">${v}</td>`).join("")}</tr>
    <tr><td class="l" id="optname-${g.day}">With this option</td>${g.options[pick].map((v, i) => `<td class="${v < g.need[i] ? "s" : v > g.need[i] ? "x" : "f"}" data-g="${g.day}-${i}">${v}</td>`).join("")}</tr></tbody></table></div>`).join("");
  shell("crew", `
    <div class="row small"><a href="#/crew">Today</a><span class="muted">›</span><span class="muted">${esc(k[0])}</span><span class="muted" style="margin-left:auto">${esc(d.decision_id)}</span></div>
    <div><div class="row" style="gap:8px"><span class="chip k-c${d.kind}">${esc(k[0])}</span><span class="chip s-${d.status}">${esc(CST[d.status] || d.status)}</span></div>
      <h1>${esc(d.title)}</h1><p class="lead">${esc(d.why || "")}</p></div>
    <div class="glance"><div><span>${d.kind === "trim" ? "Hours trimmed" : "Short before"}</span><b class="${d.kind === "trim" ? "" : "short"}">${d.kind === "trim" ? num(-d.hours) : num(d.gap_hours)} h</b><small>${esc(d.days || "")}</small></div>
      <div><span>Crew's pick fills</span><b>${num(Math.abs(d.options[d.chosen].fills))} h</b><small>${esc(d.options[d.chosen].label)}</small></div>
      <div><span>${cost(d.chosen) < 0 ? "Saves" : "Extra pay"}</span><b>${money(Math.abs(cost(d.chosen)))}</b><small>${d.options.length > 1 ? `${d.options.length} options compared` : "one way to do it"}</small></div>
      <div><span>Your limit</span><b class="${cost(d.chosen) > lim ? "short" : "good"}">${cost(d.chosen) > lim ? "Over" : "Inside"}</b><small>${money(Math.max(cost(d.chosen), 0))} of ${money(lim)}</small></div>
      <div><span>Store</span><b>${esc(d.store_code || "Several")}</b><small>${esc(d.store_name || "")}</small></div></div>
    <div class="cols"><div class="main">
      <div class="card pad"><div class="hd2"><h2>${d.options.length > 1 ? `${d.options.length === 2 ? "Two" : d.options.length === 3 ? "Three" : d.options.length} ways to do it` : "What it changes"}</h2><span class="kicker">${open ? "click one to see what it does" : ""}</span></div>
        <div class="opts" style="grid-template-columns:repeat(${Math.min(d.options.length, 3)},1fr)">${d.options.map(optCard).join("")}</div></div>
      ${grid ? `<div class="card pad"><div class="hd2"><h2>People needed and on the roster</h2><span class="kicker">people at the store, each hour</span></div>${grid}
        <div style="margin-top:10px">${legendRow([["#F6C9C0", "Short"], ["#E9F6EE", "Covered"], ["#D9E8FA", "More than needed"]])}</div></div>` : ""}
    </div>
    <aside class="aside">
      <div class="card pad" style="display:flex;flex-direction:column;gap:12px"><h2>Your decision</h2>
        ${open ? `<button class="btn primary" id="dok" style="min-height:48px"></button><p class="small muted" id="dwhy" style="line-height:18px"></p>
          ${(a.escalate || {}).ok ? `<textarea id="dnote" placeholder="One line for the manager, if you send it up"></textarea><button class="btn dark" id="dup">Send to a manager</button>` : ""}
          ${(a.reject || {}).ok ? `<button class="btn" id="dno">Turn it down</button>` : ""}`
          : `<p class="muted">${esc(CST[d.status] || d.status)}${d.decided_name ? ` by ${esc(d.decided_name)}` : ""}${d.decided_at ? `, ${when(d.decided_at)}` : ""}.${d.note ? ` “${esc(d.note)}”` : ""}</p>`}
        <div style="border-top:1px solid var(--line);padding-top:12px"><div class="small b" style="margin-bottom:6px">When it's approved</div>
          <div class="small muted" style="line-height:19px">The store manager sees the new roster on their phone, the people affected are told their shifts, and the hours go into next week's payroll export.</div></div></div>
      <div class="card pad"><h2 style="margin-bottom:6px">Activity</h2>
        <div class="small" style="display:flex;gap:10px;padding:6px 0"><span class="muted" style="width:70px">${day(d.created_at)}</span><div>Crew drafted it from next week's roster</div></div>
        ${(d.history || []).map(h => `<div class="small" style="display:flex;gap:10px;padding:6px 0"><span class="muted" style="width:70px">${when(h.logged_at)}</span><div><b>${esc(h.user_name)}</b> ${esc(h.action.replace("crew_", "").replace("refused_", "tried to "))}${h.detail ? `: ${esc(h.detail)}` : ""}</div></div>`).join("")}</div>
    </aside></div>`);
  const sync = () => {
    $$("[data-opt]").forEach(el => el.classList.toggle("pick", +el.dataset.opt === pick));
    (d.grid || []).forEach(g => g.options[pick].forEach((v, i) => { const c = $(`[data-g="${g.day}-${i}"]`); if (c) { c.textContent = v; c.className = v < g.need[i] ? "s" : v > g.need[i] ? "x" : "f"; } }));
    const b = $("#dok"); if (!b) return;
    const ok = okFor(pick);
    b.textContent = cost(pick) < 0 ? `Approve, saving ${money(-cost(pick))}` : cost(pick) > 0 ? `Approve ${money(cost(pick))}` : "Approve";
    b.disabled = !ok;
    $("#dwhy").textContent = ok ? `Inside your ${money(lim)} limit, so you can approve it yourself. It's logged with your name.` : (a.approve && a.approve.why && cost(pick) > lim ? `${money(cost(pick))} is over your ${money(lim)} limit. Send it to a manager.` : (a.approve || {}).why || "");
  };
  sync();
  if (open) on("[data-opt]", "click", (e) => { pick = +e.currentTarget.dataset.opt; sync(); });
  const ok = $("#dok"); if (ok) ok.onclick = async () => { ok.disabled = true; try { await crewDecide(d.decision_id, "approve", "", pick); toast("Approved. The store sees the new roster."); crewDecision(id); } catch (x) { toast(x.message); ok.disabled = false; } };
  const upb = $("#dup"); if (upb) upb.onclick = async () => { try { await crewDecide(d.decision_id, "escalate", $("#dnote").value); toast("Sent to a manager"); crewDecision(id); } catch (x) { toast(x.message); } };
  const no = $("#dno"); if (no) no.onclick = async () => { const why = prompt("Why are you turning it down? The planner sees this."); if (why == null) return; try { await crewDecide(d.decision_id, "reject", why); toast("Turned down"); crewDecision(id); } catch (x) { toast(x.message); } };
}

// ---------- People ----------
async function crewPeople() {
  loading("crew-people");
  if (!CREW.pf) CREW.pf = {};
  const F = CREW.pf, qs = new URLSearchParams();
  ["region", "store", "role"].forEach(k => { if (F[k]) qs.set(k, F[k]); });
  let p; try { p = await api(`/api/crew/people?${qs}`); } catch (x) { return crewErr("crew-people", x); }
  const T = p.tiles, chipc = { amber: "amber", red: "red", blue: "blue", purple: "" };
  const saved = CREW.f; CREW.f = F;
  shell("crew-people", `
    <div class="spread" style="align-items:flex-end"><div style="flex:1 1 560px"><div class="kicker">Next week${demoTag()}</div>
      <h1>${num(T.n)} people: hours, skills, and who's carrying the weekends</h1>
      <p class="lead">Crew plans with each person's contract, skills, days off and leave, and shares weekend shifts out fairly.</p></div></div>
    ${crewFilterBar(p.filters, F, [], false, true)}
    <div class="tiles">
      ${tile({ l: "People", icon: "team", v: num(T.n), s: `${T.rx} pharmacists · ${T.n - T.rx} store assistants and cashiers` })}
      ${tile({ l: "Next week's hours", icon: "clock", v: `${num(T.hours)} h`, s: `of ${num(T.contract)} contracted · ${pct(T.contract ? T.hours / T.contract : 0, 0)}` })}
      ${tile({ l: "Overtime next week", icon: "results", v: `${num(T.overtime)} h`, s: `${plural(T.at_limit, "person", "people")} at the ${p.max_hours}-hour limit` })}
      ${tile({ l: "Part-time hours free", icon: "approvals", v: `${num(T.free_part)} h`, s: "inside part-time contracts, to cover gaps" })}
    </div>
    <div class="cols"><div class="main"><div class="card scroll"><div class="cardhead"><h2>People</h2><span class="kicker">by store</span></div>
      <table class="tbl"><thead><tr><th>Person</th><th>Skills</th><th>Next week</th><th class="r">Overtime</th><th class="r">Weekend days</th><th class="r">Weekends, last 4</th></tr></thead><tbody>
      ${(CREW.pall ? p.people : p.people.slice(0, 40)).map(x => `<tr><td class="nowrap"><b>${esc(x.name)}</b><div class="small muted">${esc(x.role)}${x.part_time ? ", part-time" : ""} · ${x.store}</div>${x.flags.map(f => `<span class="mchip ${chipc[f[0]]}" style="margin:4px 4px 0 0;${f[0] === "purple" ? "background:#F3EEFF;color:#6D28D9" : ""}">${esc(f[1])}</span>`).join("")}</td>
        <td class="nowrap">${x.role === "pharmacist" ? `<span class="skill ph">Rx</span>` : ""}${x.skills.map(s => `<span class="skill">${esc(s)}</span>`).join("")}</td>
        <td class="nowrap"><div class="pbar"><span class="tr" style="flex:0 0 64px"><i style="width:${Math.min(x.hours / 48, 1) * 100}%;background:${x.hours >= p.max_hours ? "#F2A93B" : "#0B2545"}"></i><s style="left:${Math.min(x.contract / 48, 1) * 100}%"></s></span><span class="small"><b>${num(x.hours)}</b> of ${num(x.contract)} h</span></div></td>
        <td class="r">${x.overtime ? `${num(x.overtime)} h` : `<span class="muted">–</span>`}</td><td class="r">${x.weekends}</td><td class="r ${x.weekends_last4 >= 4 ? "short b" : ""}">${x.weekends_last4} of 4</td></tr>`).join("")}</tbody></table>
      ${p.people.length > 40 && !CREW.pall ? `<div class="pad" style="text-align:center"><button class="btn" id="pall">Show all ${p.people.length} people</button><div class="small muted" style="margin-top:6px">People with a flag come first. Pick a store to see just its team.</div></div>` : ""}</div></div>
      <aside class="aside"><div class="card pad"><div class="hd2"><h2>Weekends worked, last 4</h2></div><p class="sub2">How many of the last 4 weekends each person worked</p>
        ${columns({ values: p.weekends, labels: ["0", "1", "2", "3", "4"], color: (v, i) => i === 4 ? "#D64545" : "#0B2545", height: 160, width: 320, valueLabels: "all", tip: (i) => [`${i} of 4 weekends`, plural(p.weekends[i], "person", "people")] })}
        <p class="small muted" style="margin-top:6px">Crew gives weekend shifts to people who've had fewer, when everything else is equal.</p></div></aside></div>`);
  CREW.f = saved;
  ["region", "store", "role"].forEach(k => { const el = $(`#cf-${k}`); if (el) el.onchange = (e) => { F[k] = e.target.value; if (!F[k]) delete F[k]; crewPeople(); }; });
  const c = $("#cf-clear"); if (c) c.onclick = () => { CREW.pf = {}; crewPeople(); };
  const pa = $("#pall"); if (pa) pa.onclick = () => { CREW.pall = true; crewPeople(); };
}

// ---------- What-if ----------
async function crewWhatif() {
  loading("crew-whatif");
  let fo; try { fo = (await api("/api/crew/coverage?view=approved")).filters; } catch (x) { return crewErr("crew-whatif", x); }
  const S = CREW.wi || (CREW.wi = { region: fo.regions.find(r => r.name === "Mumbai") ? "Mumbai" : "", per: 35, change: 0, part: 0 });
  const draw = () => {
    shell("crew-whatif", `
      <div class="spread"><div style="flex:1 1 520px"><div class="kicker">For analysts${demoTag()}</div><h1>What-if: try a staffing change before you make it</h1>
        <p class="lead">Change a service rule or the outlook on the left. Crew works out the people every store needs, hour by hour, drafts the roster again and compares it with today's.</p></div>
        <button class="btn" id="wreset">Start over</button></div>
      <div class="row"><span class="kicker">Quick starts:</span><button class="btn sm" data-wq="fast">Faster service at busy hours</button><button class="btn sm" data-wq="fest">Festive weeks, +20% customers</button><button class="btn sm" data-wq="hire">Add 4 part-timers</button></div>
      <div class="cols" style="align-items:flex-start">
        <aside class="aside" style="flex:1 1 320px;max-width:380px"><div class="card pad" style="display:flex;flex-direction:column;gap:14px">
          <div class="small b muted" style="letter-spacing:.05em">1 · WHICH STORES</div>
          <label class="f">Region<select id="wreg"><option value="">All regions</option>${fo.regions.map(r => `<option ${r.name === S.region ? "selected" : ""}>${esc(r.name)}</option>`).join("")}</select></label>
          <div class="small b muted" style="letter-spacing:.05em;margin-top:6px">2 · CHANGE A SERVICE RULE</div>
          <label class="f"><span class="row">Customers an hour per person<b style="margin-left:auto;color:var(--navy)">${S.per}</b></span><input type="range" id="wper" min="20" max="50" step="1" value="${S.per}"><span class="small muted">today: 35. Fewer means shorter queues and more hours.</span></label>
          <div class="small b muted" style="letter-spacing:.05em;margin-top:6px">3 · CHANGE THE OUTLOOK</div>
          <label class="f"><span class="row">Customers<b style="margin-left:auto;color:var(--navy)">${S.change ? spct(S.change) : "no change"}</b></span><input type="range" id="wchg" min="-0.2" max="0.4" step="0.05" value="${S.change}"><span class="small muted">against the last 4 weeks of bills</span></label>
          <label class="f"><span class="row">Part-timers you could add<b style="margin-left:auto;color:var(--navy)">${S.part ? `${S.part}, 24 h each` : "none"}</b></span><input type="range" id="wpart" min="0" max="10" step="1" value="${S.part}"><span class="small muted">spread across the stores</span></label>
        </div></aside>
        <section class="main" id="wres"><div class="card pad muted">Crew is drafting the roster again… about 5 seconds.</div></section></div>`);
    on("[data-wq]", "click", (e) => { Object.assign(S, { fast: { per: 30, change: 0, part: 0 }, fest: { per: 35, change: 0.2, part: 0 }, hire: { per: 35, change: 0, part: 4 } }[e.currentTarget.dataset.wq]); draw(); });
    $("#wreset").onclick = () => { Object.assign(S, { per: 35, change: 0, part: 0 }); draw(); };
    $("#wreg").onchange = (e) => { S.region = e.target.value; draw(); };
    $("#wper").onchange = (e) => { S.per = +e.target.value; draw(); };
    $("#wchg").onchange = (e) => { S.change = +e.target.value; draw(); };
    $("#wpart").onchange = (e) => { S.part = +e.target.value; draw(); };
    run();
  };
  async function run() {
    let r; try { r = await post("/api/crew/whatif", { region: S.region || null, customers_per_person: S.per, change: S.change, part_timers: S.part }); }
    catch (x) { $("#wres").innerHTML = `<div class="card pad err">${esc(x.message)}</div>`; return; }
    const N = r.now, W = r.new, dS = W.short - N.short, dN = W.need - N.need;
    const row = (l, a, b, f, better) => { const d = b - a, eq = Math.abs(d) < 1e-6, good = better === "up" ? d > 0 : d < 0;
      return `<tr><td>${l}</td><td class="r">${f(a)}</td><td class="r b">${f(b)}</td><td class="r b ${eq ? "muted" : better ? (good ? "good" : "short") : ""}">${eq ? "same" : (d > 0 ? "+" : "−") + f(Math.abs(d))}</td></tr>`; };
    const P = r.curve, ci = P.findIndex(p => p.per >= r.per);
    $("#wres").innerHTML = `<div class="card pad" style="display:flex;flex-direction:column;gap:8px">
        <div style="font-size:20px;font-weight:700;line-height:27px">${dN === 0 && dS === 0 ? "No change from today's rules" : `${dN >= 0 ? `${num(dN)} more` : `${num(-dN)} fewer`} person-hours needed a week, and ${dS > 0 ? `${num(dS)} more` : dS < 0 ? `${num(-dS)} fewer` : "the same"} short after Crew re-drafts the roster`}</div>
        <p class="muted">${plural(r.scope.stores, "store")}, ${plural(r.scope.people, "person", "people")}. Serving ${r.per} customers an hour per person${S.change ? `, with ${spct(S.change)} customers` : ""}${S.part ? ` and ${S.part} more part-timers` : ""}. Fixing what's left the cheapest way would cost about ${money(W.fix_pay)} of extra pay.</p></div>
      <div class="card scroll"><table class="tbl"><thead><tr><th></th><th class="r">Today's rules</th><th class="r">With your change</th><th class="r">Difference</th></tr></thead><tbody>
        ${row("Person-hours needed a week", N.need, W.need, (v) => `${num(v)} h`)}
        ${row("Short after Crew drafts the roster", N.short, W.short, (v) => `${num(v)} h`, "down")}
        ${row("Over what's needed", N.over, W.over, (v) => `${num(v)} h`, "down")}
        ${row("People that takes, at 44 hours each", N.people, W.people, (v) => num(v, 1))}
        ${row("Extra pay to fix what's short", N.fix_pay, W.fix_pay, money, "down")}
        ${row("Customers per person at the busiest hours", N.busiest, W.busiest, (v) => num(v, 1), "down")}
        ${row("Decisions for a planner", N.decisions, W.decisions, (v) => num(v), "down")}</tbody></table></div>
      <div class="card pad"><div class="hd2"><h2>The trade-off</h2><span class="kicker">same stores and customers, every service rule</span></div>
        <p class="sub2">Each step to faster service needs more hours than the last.</p>
        ${lineChart({ labels: P.map(p => String(p.per)), tipLabels: P.map(p => `${p.per} customers an hour per person|${num(p.need)} person-hours a week`), series: [{ name: "Hours needed", values: P.map(p => p.need), color: "#0B2545", area: true, width: 2.5 }],
          yfmt: (v) => num(v), tipfmt: (v) => `${num(v)} h`, height: 220, xTicks: 7, marker: ci >= 0 ? { i: ci, label: "Your change" } : null, aria: "Hours needed at each service rule" })}
        <div class="small muted" style="margin-top:4px;text-align:center">Customers an hour per person</div></div>
      ${r.moves.length ? `<div class="card pad"><div class="hd2"><h2>Where the hours change</h2><span class="kicker">a week</span></div><div style="height:8px"></div>
        ${hbars(r.moves.slice(0, 8).map(m => ({ l: `${m.store} ${m.name}`, v: Math.abs(m.hours), c: m.hours > 0 ? "#0B2545" : "#2370CD" })), (v) => `${num(v)} h`)}</div>` : ""}
      <p class="small muted">An estimate for planning: Crew drafts the roster with your change using the same rules it plans with every night. Nothing changes until you change the staffing rules.</p>`;
  }
  draw();
}

// ---------- Staffing rules ----------
async function crewRules() {
  loading("crew-rules");
  let r; try { r = await api("/api/crew/rules"); } catch (x) { return crewErr("crew-rules", x); }
  const c = r.crew, line = (t, v, s) => `<tr><td>${t}${s ? `<div class="small muted">${s}</div>` : ""}</td><td class="r b nowrap">${v}</td></tr>`;
  shell("crew-rules", `<div><div class="kicker">For analysts · read only for now</div><h1>Staffing rules</h1>
      <p class="lead">The rules Crew drafts every roster with. Ask your admin to change them; the next build uses the new values.</p></div>
    <div class="cols"><div class="main"><div class="card scroll"><table class="tbl"><tbody>
      ${line("Opening hours", `${hn(c.open_hour)} – ${hn(c.close_hour)}`, "unless stores.xlsx gives a store its own")}
      ${line("Customers an hour one person serves", c.customers_per_person, "the service level: fewer means shorter queues")}
      ${line("A pharmacist on duty", c.pharmacist_always ? "Every open hour" : "Not required")}
      ${line("Fewest people in a store while it's open", c.min_people_open)}
      ${line("Most hours a week per person", `${c.max_hours_week} h`)}
      ${line("Most working days a week", c.max_days_week)}
      ${line("Rest between shifts", `${c.min_rest_hours} h`)}
      ${line("A full-time shift / a part-time shift", `${c.shift_hours} h / ${c.part_shift_hours} h`)}
      ${line("Overtime pay", `${c.overtime_multiplier}× the hourly rate`)}
      ${line("Agency staff, an hour", `${money(c.agency_rate_per_hour)} · pharmacist ${money(c.agency_pharmacist_rate_per_hour)}`)}
      ${line("Lending someone to another store", `${money(c.lend_travel_cost)} travel a day`)}
      ${line("Smallest gap worth a decision", `${c.min_gap_hours} person-hours`, "smaller gaps are left to the store manager")}
      ${line("Extra pay a planner can approve", money(c.approve_limits.planner || 0))}
      ${line("Extra pay a manager can approve", money(c.approve_limits.manager || 0))}</tbody></table></div></div></div>`);
}

// ---------- the store manager's page in Crew ----------
async function crewStore() {
  shell("store", `<div class="phone"><div class="kicker">Loading…</div></div>`);
  const s = await api("/api/crew/store");
  const short = s.days.filter(d => d.short), ok = (d) => d.need ? Math.round(d.on / d.need * 100) : 100;
  const dn = (i) => s.days[i] ? s.days[i].label : "";
  shell("store", `<div class="phone">
    <div class="row"><div class="mark">${CREW_MARK()}</div><b style="color:var(--navy)">Crew</b><span class="muted small" style="margin-left:auto">${esc(ME.name)}</span><button class="btn sm" id="logout">Sign out</button></div>
    <div class="phonehead"><div class="k">${esc(ME.store_name || s.store)} · week of ${day(s.week_start)}</div>
      <div class="t">${short.length ? `Your team next week: ${plural(short.length, "day")} still short` : "Your team next week: every day covered"}</div>
      <div class="k" style="margin-top:6px">${plural(s.people.length, "person", "people")} on your roster</div></div>
    <div class="task"><div class="k">COVER BY DAY</div>
      <div style="display:grid;grid-template-columns:repeat(7,1fr);gap:4px;margin:4px 0">${s.days.map(d => `<span style="font-size:11px;font-weight:600;text-align:center;border-radius:7px;padding:6px 0;line-height:14px;background:${d.short ? "#FDECEC" : "#E9F6EE"};color:${d.short ? "#B42318" : "#13853A"}">${d.label.split(" ")[0]}<br>${d.short ? `−${num(d.short)} h` : "✓"}</span>`).join("")}</div>
      <div class="small muted">${short.length ? "Red: person-hours short at your busy times. Your planner is working on it." : "Enough people every hour your customers need them."}</div></div>
    <div class="task"><div class="k">CHANGES TO YOUR ROSTER</div>
      ${s.changes.length ? s.changes.map(c => `<div class="row small" style="align-items:flex-start;gap:10px"><span style="flex:1;line-height:19px">${esc(c.title)}</span><b class="${c.status === "approved" ? "good" : "muted"} nowrap">${c.status === "approved" ? "Approved" : c.status === "rejected" ? "Not going ahead" : "Suggested"}</b></div>`).join("") : `<div class="small muted">No changes. The roster stands as drafted.</div>`}</div>
    <div class="task"><div class="k">WHO'S ON</div>
      ${s.people.map(p => { const w = Object.entries(p.week).filter(([, x]) => x);
        return `<div style="padding:6px 0;border-bottom:1px solid var(--line2)"><div class="row small"><b>${esc(p.name)}</b>${p.role === "pharmacist" ? `<span class="skill ph">Rx</span>` : ""}<span class="muted" style="margin-left:auto">${num(p.hours)} h</span></div>
          <div class="small muted" style="line-height:18px">${w.map(([i, x]) => `${dn(+i).split(" ")[0]} ${x.store !== s.store ? `at ${x.store}` : hshort(x.start, x.end)}${x.changed_by ? "*" : ""}`).join(" · ") || "Off all week"}</div></div>`; }).join("")}
      <div class="small muted" style="margin-top:6px">* changed after the draft and approved</div></div>
    ${s.leave.length ? `<div class="task"><div class="k">LEAVE</div>${s.leave.map(l => `<div class="row small"><span>${esc(l.name)}, ${day(l.start)}${l.end !== l.start ? `–${day(l.end)}` : ""}</span><b class="${l.status === "approved" ? "good" : "muted"}" style="margin-left:auto">${l.status === "approved" ? "Approved" : "Asked for"}</b></div>`).join("")}</div>` : ""}
  </div>`);
  wireOut();
}
