// Network, Products, a product in full, Orders, Results.
"use strict";

const BUCKETS = [["b0", "Short: runs out before the next order lands"], ["b1", "Tight"], ["b2", "About right"], ["b3", "Extra stock"], ["b4", "Lots of extra stock"]];

// ---------- Network ----------
const BUCKET_NAMES = ["Short", "Tight", "About right", "Extra stock", "Lots of extra"];
let NET_CAT = "";
async function network(region) {
  loading("network");
  const qs = new URLSearchParams(); if (region) qs.set("region", region);
  const n = await api(`/api/network?${qs}`);
  if (NET_CAT && !n.tiles[NET_CAT]) NET_CAT = "";
  const counts = (sq) => [0, 1, 2, 3, 4].map(k => sq.filter(x => x.bucket === k).length);
  const segs = (c) => c.map((v, k) => ({ v, c: BUCKET_COLORS[k], label: BUCKET_NAMES[k], tip: [BUCKET_NAMES[k], plural(v, "store")] }));
  const maxSide = Math.max(...n.regions.flatMap(r => [r.at_risk, r.excess]), 1);
  const maxCl = Math.max(...n.clusters.map(c => c.at_risk), 1);
  const drawTiles = () => {
    const T = n.tiles[NET_CAT], low = T.buckets[0] + T.buckets[1], high = T.buckets[3] + T.buckets[4];
    $$("#ncats [data-cat]").forEach(b => { const on = b.dataset.cat === NET_CAT; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
    $("#ntiles").innerHTML = `
      ${tile({ l: "Sales at risk", help: "at_risk", icon: "network", iconBg: "#FDECEC", iconInk: "#B42318", v: money(T.at_risk), cls: "short", s: `${plural(T.lines_short, "store × product line")} run out before delivery` })}
      ${tile({ l: "Money in extra stock", help: "excess", icon: "products", iconBg: "#E8F1FD", iconInk: "#1B64BE", v: money(T.excess), cls: "extra", s: "more than 45 days of sales" })}
      ${tile({ l: "Shelves stocked", help: "shelves", icon: "check", v: pct(T.shelves), s: `last 7 days · ${plural(T.products, "product")}` })}
      ${tile({ l: "How the stores sit", icon: "store", v: `${low} <span class="muted" style="font-size:15px;font-weight:600">of ${T.stores} low</span>`, s: high ? `${plural(high, "store")} hold extra stock` : "none hold extra stock", extra: stackBar(segs(T.buckets), { h: 10 }) })}`;
  };
  const cats = ["", ...n.categories];
  shell("network", `
    <div><div class="kicker">All ${n.totals.stores} stores${demoTag()}</div><h1>${esc(n.headline || "The network today")}</h1>
      <p class="lead">Each square is a store, coloured by its stock against what it needs until the next order lands.${n.move_value ? ` Moving stock between stores fixes <b>${money(n.move_value)}</b> of the gap before any new order.` : ""}</p></div>
    <section class="tileset" aria-label="The network in numbers">
      <div class="catbar" id="ncats" role="group" aria-label="Category for these numbers">${cats.map(c => { const T = n.tiles[c]; return `<button data-cat="${esc(c)}"><span>${esc(c || "All categories")}</span><em class="${T.at_risk > 0 ? "short" : ""}">${money(T.at_risk)}</em></button>`; }).join("")}
        <span class="cathint">The numbers below follow this choice. The map and lists further down always cover every category.</span></div>
      <div class="tiles" id="ntiles"></div></section>
    <div class="cols">
      <div class="main">
        <div class="card pad"><div class="hd2"><h2>Stores by region</h2><span class="kicker">click a region for its clusters</span></div>
          <div style="margin:8px 0 14px">${legendRow(BUCKET_NAMES.map((l, k) => [BUCKET_COLORS[k], k === 0 ? "Short: runs out before the next order" : l]))}</div>
          <div class="regions">${n.regions.map(r => { const c = counts(r.squares); return `<button class="region ${r.name === n.region ? "on" : ""}" data-region="${esc(r.name)}">
            <div class="hd"><b>${esc(r.name)}</b><span>${r.stores} stores</span></div>
            <div class="rnum"><b class="${r.at_risk ? "short" : "muted"}">${money(r.at_risk)}</b><span>at risk</span><span class="rw">${num(r.weeks, 1)} weeks of stock</span></div>
            ${stackBar(segs(c), { h: 6 })}
            <div class="squares">${r.squares.map(q => `<i class="b${q.bucket}" ${tipAttr([`${q.code} ${q.store}`, `${BUCKET_NAMES[q.bucket]} · ${num(q.weeks, 1)} weeks of stock`, q.at_risk ? `${money(q.at_risk)} at risk` : "Nothing at risk"])}>${esc(q.code)}</i>`).join("")}</div>
            <div class="small ${r.note.includes("low") ? "short b" : r.note.includes("extra") ? "extra b" : "muted"}">${esc(r.note)}</div></button>`; }).join("")}</div></div>
        <div class="card pad"><div class="hd2"><h2>Short here, extra there</h2><span class="kicker">by region</span></div>
          <p class="sub2">Sales at risk to the left, money in extra stock to the right. Where both are big in different regions, a move beats a new order.</p>
          <div class="diverge">${n.regions.map(r => `<div class="dv" ${tipAttr([r.name, `${money(r.at_risk)} of sales at risk`, `${money(r.excess)} in extra stock`])}>
            <span class="dl">${esc(r.name)}</span>
            <span class="dside left"><b>${r.at_risk ? money(r.at_risk) : ""}</b><i style="width:${r.at_risk / maxSide * 100}%"></i></span>
            <span class="dside right"><i style="width:${r.excess / maxSide * 100}%"></i><b>${r.excess ? money(r.excess) : ""}</b></span></div>`).join("")}
            <div class="dv head"><span class="dl"></span><span class="dside left"><small>Sales at risk</small></span><span class="dside right"><small>Extra stock</small></span></div></div></div>
        <div class="card scroll"><div class="cardhead"><h2>${esc(n.region || "")}, by cluster</h2><span class="kicker">sorted by sales at risk</span></div>
          <table class="tbl"><thead><tr><th>Cluster</th><th class="r">Stores</th><th class="r">Shelves stocked</th><th class="r">Running short</th><th class="r">Weeks of stock</th><th>Sales at risk</th></tr></thead><tbody>
          ${n.clusters.map(c => `<tr><td><b>${esc(c.cluster)}</b></td><td class="r">${c.stores}</td><td class="r">${pct(c.shelves)}</td><td class="r ${c.running ? "short b" : ""}">${c.running ? plural(c.running, "store") : "–"}</td><td class="r">${num(c.weeks, 1)}</td>
            <td class="nowrap"><b style="display:inline-block;min-width:64px">${money(c.at_risk)}</b><span class="ib" style="width:90px"><i style="left:0;width:${c.at_risk / maxCl * 100}%;background:#D64545"></i></span></td></tr>`).join("")}</tbody></table></div>
      </div>
      <aside class="aside"><div class="card"><div class="pad" style="padding-bottom:6px"><h2>Fixes Pitot suggests</h2><p class="muted small">Cheapest first: move, then order, then discount</p></div>
        ${n.fixes.map(f => `<div class="fix"><div class="top"><span class="chip k-${f.kind}">${esc(KIND[f.kind])}</span>${f.status !== "proposed" ? `<span class="chip s-${f.status}">${esc(STATUS[f.status])}</span>` : ""}<b>${money(f.protects || f.value)}</b></div>
          <div class="t">${esc(f.title)}</div><div class="w">${esc((f.why || "").split(/[.;] /)[0])}.</div>
          <div><a class="btn sm" href="#/play/${f.play_id}">Review ${f.kind === "move" ? "move" : f.kind === "order" ? "order" : "play"}</a></div></div>`).join("") || `<div class="pad muted">No fixes needed.</div>`}</div></aside>
    </div>`);
  drawTiles();
  on("#ncats [data-cat]", "click", (e) => { NET_CAT = e.currentTarget.dataset.cat; drawTiles(); });
  on("[data-region]", "click", (e) => network(e.currentTarget.dataset.region));
}

// ---------- Products ----------
async function products(category) {
  loading("products");
  const d = await api(`/api/products${category ? `?category=${encodeURIComponent(category)}` : ""}`);
  let q = "";
  const draw = () => {
    const rows = d.products.filter(p => !q || (p.name + p.category + p.supplier).toLowerCase().includes(q));
    $("#rows").innerHTML = rows.map(p => `<tr class="click" data-href="#/products/${p.sku}">
      <td><b>${esc(p.name)}</b><div class="sub">${esc(p.category)} · ${esc(p.supplier)}</div></td>
      <td class="r">${num(p.sold_7d)}</td><td class="r ${p.vs_plan > 0.15 ? "short b" : p.vs_plan < -0.15 ? "extra" : ""}">${spct(p.vs_plan)}</td>
      <td class="r">${pct(p.shelves)}</td><td class="r">${num(p.weeks, 1)}</td>
      <td>${p.question ? `<span class="chip s-escalated">Needs your call</span>` : p.running_out ? `<span class="short small b">${plural(p.running_out, "store")} running out</span>` : `<span class="muted small">About right</span>`}</td>
      <td class="r b">${p.at_risk ? money(p.at_risk) : "–"}</td></tr>`).join("") || `<tr><td colspan="7">No products match.</td></tr>`;
  };
  shell("products", `<div><div class="kicker">Products${demoTag()}</div><h1>Products</h1>
      <p class="lead">Every product across every store. Ones that need your call come first, then the ones with the most sales at risk.</p></div>
    <div class="row"><input type="text" id="q" placeholder="Search products, categories, suppliers" style="max-width:380px" aria-label="Search products">
      <select class="pill" id="cat"><option value="">All categories</option>${d.categories.map(c => `<option ${c === category ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></div>
    <div class="card scroll"><table class="tbl"><thead><tr><th>Product</th><th class="r">Sold, last 7 days</th><th class="r">vs plan</th><th class="r">Shelves stocked</th><th class="r">Weeks of stock</th><th>Status</th><th class="r">Sales at risk</th></tr></thead><tbody id="rows"></tbody></table></div>`);
  $("#q").oninput = (e) => { q = e.target.value.toLowerCase(); draw(); };
  $("#cat").onchange = (e) => products(e.target.value || null);
  draw();
}

async function productDetail(sku) {
  loading("products");
  const p = await api(`/api/products/${encodeURIComponent(sku)}`);
  const qn = p.question;
  const opts = [["one-off", "One-off, go back to plan", "Next week's orders use the usual level"], ["new normal", "New normal for now", "Orders follow the higher level"], ["not sure, watch one more week", "Not sure, watch one more week", "Pitot holds a middle level and asks again"]];
  const wk = p.weekly, labels = wk.map(w => day(w.week)).concat(["+1 wk", "+2", "+3", "+4", "+5", "+6"]);
  const hist = wk.map(w => w.demand).concat(Array(6).fill(null));
  const fc = Array(wk.length - 1).fill(null).concat([wk.length ? wk[wk.length - 1].demand : null]).concat(Array(6).fill(p.forecast_week));
  const band = Array(wk.length).fill({ lo: null, hi: null }).concat(Array(6).fill({ lo: Math.max(p.forecast_week - p.band, 0), hi: p.forecast_week + p.band }));
  shell("products", `
    <div class="row small"><a href="#/products">Products</a><span class="muted">›</span><span class="muted">${esc(p.category)}</span><span class="muted">›</span><b>${esc(p.name)}</b><a class="btn sm" style="margin-left:auto" href="#/whatif/${encodeURIComponent(sku)}">${icon("whatif", 14)} Try a what-if for this product</a></div>
    <div class="spread"><div><h1>${esc(p.name)}</h1><p class="lead">${money(p.price)} · sold in ${p.stores} stores · supplier: ${esc(p.supplier)} · ${num(p.lead_days)}-day delivery time</p></div>
      <div class="row" style="gap:24px"><div><div class="kicker">Last 7 days</div><b style="font-size:22px">${num(p.sold_7d)} units</b></div>
        <div><div class="kicker">vs plan</div><b style="font-size:22px" class="${p.vs_plan > 0.15 ? "short" : ""}">${spct(p.vs_plan)}</b></div>
        <div><div class="kicker">Shelves stocked</div><b style="font-size:22px">${pct(p.shelves)}</b></div></div></div>
    ${qn ? `<div class="qcard"><div class="k">${qn.status === "proposed" ? "PITOT NEEDS YOUR CALL" : "YOU ANSWERED"}</div><div class="t">${esc(qn.title)}</div><div class="s">${esc(qn.why)}</div>
      ${qn.status === "proposed" && qn.actions.answer && qn.actions.answer.ok ? `<div class="opts">${opts.map(([v, l, e]) => `<button data-ans="${esc(v)}"><b>${esc(l)}</b><span>${esc(e)}</span></button>`).join("")}</div>`
        : `<div class="s" style="margin-top:12px">${qn.answer ? `Answer: <b style="color:#fff">${esc(qn.answer)}</b> · ${esc(qn.decided_name || "")}` : esc((qn.actions.answer || {}).why || "")}</div>`}</div>` : ""}
    <div class="cols"><div class="main">
      <div class="card pad"><h2>Weekly demand${p.focus ? `, ${esc(p.focus)} stores` : ", all stores"}</h2><p class="muted small" style="margin:4px 0 12px">Last ${wk.length} full weeks, corrected for days the shelf was empty, and what Pitot expects for the next 6. The shaded band is the likely range.</p>
        ${lineChart({ labels, series: [{ name: "Demand", values: hist, color: "#0B2545", area: true, width: 2.5, endLabel: false }, { name: "Forecast", values: fc, color: "#D98A0B", dash: "6 5", width: 2.5 }], band, yMin: 0, marker: { i: wk.length - 1, label: "Now" }, height: 260, tipfmt: (v) => `${num(v)} units`, aria: "Weekly demand and forecast" })}
        ${legendRow([["#0B2545", "Demand, per week", "line"], ["#D98A0B", "Pitot's forecast", true], ["rgba(217,138,11,.25)", "Likely range"]])}</div>
    </div><aside class="aside"><div class="card pad"><h2 style="margin-bottom:10px">What Pitot sees</h2>
      <ul style="margin:0;padding-left:18px;line-height:22px;color:var(--soft)">
        <li>${p.vs_plan != null ? `Last week sold ${spct(p.vs_plan)} against Pitot's plan.` : "Not enough history for a plan yet."}</li>
        <li>${p.regions.filter(r => r.running).length ? `${plural(p.regions.filter(r => r.running).length, "region")} with stores running out before delivery.` : "No region is running out before delivery."}</li>
        <li>Delivery takes ${num(p.lead_days)} days from ${esc(p.supplier)}.</li>
        ${qn ? `<li>The spike is in ${esc(p.focus || "one region")}; other regions are ${p.regions.filter(r => r.region !== p.focus && r.vs_plan != null && Math.abs(r.vs_plan) < 0.1).length ? "close to plan" : "mixed"}.</li>` : ""}</ul></div></aside></div>
    <div class="card scroll"><div class="cardhead"><h2>Across the network</h2><span class="kicker">This product, every region</span></div>
      <table class="tbl"><thead><tr><th>Region</th><th class="r">Stores</th><th class="r">Sold, last 7 days</th><th class="r">vs plan</th><th class="r">Weeks of stock</th><th>Status</th></tr></thead><tbody>
      ${p.regions.map(r => `<tr><td><b>${esc(r.region)}</b></td><td class="r">${r.stores}</td><td class="r">${num(r.sold)}</td><td class="r ${r.vs_plan > 0.15 ? "short b" : ""}">${spct(r.vs_plan)}</td><td class="r">${num(r.weeks, 1)}</td>
        <td class="${r.running ? "short b" : r.status.startsWith("Extra") ? "extra" : "muted"}">${esc(r.status)}</td></tr>`).join("")}</tbody></table></div>`);
  on("[data-ans]", "click", async (e) => {
    try { await decide(qn, "answer", e.currentTarget.dataset.ans); toast("Thanks. Logged, and Pitot uses it for next week's orders."); productDetail(sku); } catch (x) { toast(x.message); }
  });
}

// ---------- Orders ----------
async function orders() {
  loading("orders");
  const o = await api("/api/orders");
  const usedPct = o.budget ? Math.min((o.sent_month + o.this_page) / o.budget, 1) : 0;
  const okTick = (ok, yes, no) => `<span class="tick ${ok ? "" : "no"}">${icon(ok ? "check" : "x", 14, "currentColor", 3)}${esc(ok ? yes : no)}</span>`;
  const supCard = (x) => `<div class="card pad" style="display:flex;flex-direction:column;gap:8px">
    <div class="row"><b style="font-size:16px">${esc(x.supplier)}</b>${x.kind === "routine" ? `<span class="chip k-routine">Sent automatically</span>` : x.status === "proposed" && x.needs_role === "manager" ? `<span class="chip s-escalated">Needs a manager's OK</span>` : `<span class="chip s-${x.status}">${esc(STATUS[x.status])}</span>`}<b style="margin-left:auto;font-size:18px">${money(x.value)}</b></div>
    <div class="muted">${x.products ? plural(x.products, "product") : ""} · ${x.stores ? plural(x.stores, "store") : ""}${x.arrives ? ` · lands ${esc(x.arrives)}` : ""}</div>
    <div class="row" style="gap:14px">${okTick(x.meets_minimum, "Meets the supplier's minimum", `Under the ${money(x.minimum)} minimum`)}${okTick((x.on_time ?? 1) >= 0.8, `On time ${pct(x.on_time, 0)} lately`, `On time only ${pct(x.on_time, 0)} lately`)}${o.left != null ? okTick(o.left >= 0, "In budget", "Over this month's budget") : ""}</div>
    ${x.status === "escalated" ? `<p class="small muted">With a manager since ${when(x.updated_at)}${x.escalated_name ? `, sent by ${esc(x.escalated_name)}` : ""}.</p>` : ""}
    <div class="row">${x.status === "approved" || x.status === "auto_approved" ? (o.can_export ? `<a class="btn sm primary" href="/api/export/approved.csv?supplier=${encodeURIComponent(x.supplier_code)}">Download for the ERP</a>` : "") : `<a class="btn sm ${x.status === "proposed" ? "primary" : ""}" href="#/play/${x.play_id}">${x.status === "proposed" ? "Review" : "Open"}</a>`}<a class="btn sm" href="#/play/${x.play_id}">Lines</a></div></div>`;
  shell("orders", `
    <div class="spread"><div style="flex:1 1 520px"><div class="kicker">Orders to suppliers${demoTag()}</div><h1>Orders to suppliers</h1>
      <p class="lead">Pitot builds each order from the plays you approve. Before anything leaves, it checks the supplier's minimum, their recent record and this month's budget.</p></div>
      ${o.can_export && o.ready.length ? `<a class="btn primary" href="/api/export/approved.csv">Download all ${o.ready.length} ready orders · ${money(o.this_page)}</a>` : ""}</div>
    ${o.budget ? `<div class="card pad"><div class="row"><b>This month's buying budget</b><span class="muted" style="margin-left:auto">${money(o.sent_month + o.this_page)} of ${money(o.budget)}</span></div>
      <div style="margin:12px 0 4px">${stackBar([{ v: Math.max(o.sent_month, 0), c: "#0B2545", label: "Already decided this month", fmt: money }, { v: o.this_page, c: "#F2A93B", label: "Ready on this page" },
        { v: Math.max(o.left || 0, 0), c: "#EDF0F4", label: "Left this month" }], { h: 14, fmt: money })}</div>
      <div class="keyrow"><span><i style="background:#0B2545"></i>Already decided <b>${money(o.sent_month)}</b></span><span><i style="background:#F2A93B"></i>Ready on this page <b>${money(o.this_page)}</b></span>
        <span><i style="background:#DDE2E8"></i>${o.left < 0 ? "Over by" : "Left"} <b class="${o.left < 0 ? "short" : ""}">${money(Math.abs(o.left))}</b></span><span style="margin-left:auto" class="muted">${pct(usedPct, 0)} used</span></div></div>` : ""}
    <div class="tiles">${tile({ l: "Ready to send", icon: "check", iconBg: "#E9F6EE", iconInk: "#13853A", v: o.ready.length, s: `${money(o.ready.reduce((a, x) => a + x.value, 0))} · approved or automatic` })}
      ${tile({ l: "Waiting for a planner", icon: "today", v: o.planner.length, s: `${money(o.planner.reduce((a, x) => a + x.value, 0))} · within a planner's limit` })}
      ${tile({ l: "Needs a manager", icon: "approvals", iconBg: "#FFF4DC", iconInk: "#8A5A00", v: o.approval.length, s: `${money(o.approval.reduce((a, x) => a + x.value, 0))} · over a planner's limit` })}
      ${tile({ l: "On the way", icon: "orders", v: o.on_the_way.length, s: `${money(o.on_the_way.reduce((a, x) => a + x.value, 0))} · open supplier orders` })}</div>
    ${o.planner.length ? `<h2>Waiting for a planner · ${o.planner.length}</h2><div class="regions" style="grid-template-columns:repeat(auto-fill,minmax(340px,1fr))">${o.planner.map(supCard).join("")}</div>` : ""}
    ${o.approval.length ? `<h2>Needs a manager · ${o.approval.length}</h2><div class="regions" style="grid-template-columns:repeat(auto-fill,minmax(340px,1fr))">${o.approval.map(supCard).join("")}</div>` : ""}
    ${o.ready.length ? `<h2>Ready to send · ${o.ready.length}</h2><div class="regions" style="grid-template-columns:repeat(auto-fill,minmax(340px,1fr))">${o.ready.map(supCard).join("")}</div>` : ""}
    <div class="card scroll"><div class="cardhead"><h2>On the way</h2><span class="kicker">Orders already with suppliers, from the open orders file</span></div>
      <table class="tbl"><thead><tr><th>Supplier</th><th class="r">Orders</th><th class="r">Value</th><th>Expected</th><th>On time</th><th>Record</th></tr></thead><tbody>
      ${o.on_the_way.map(w => `<tr><td><b>${esc(w.supplier)}</b></td><td class="r">${w.orders}</td><td class="r">${money(w.value)}</td><td>${day(w.first)}${w.last !== w.first ? ` – ${day(w.last)}` : ""}</td>
        <td class="nowrap"><b style="display:inline-block;min-width:40px">${pct(w.on_time, 0)}</b><span class="ib" style="width:90px" ${tipAttr([w.supplier, `On time ${pct(w.on_time, 0)} of deliveries`])}><i style="left:0;width:${(w.on_time || 0) * 100}%;background:${w.late_risk ? "#D64545" : "#13853A"}"></i></span></td>
        <td>${w.late_risk ? `<span class="chip s-rejected">Often late</span> <span class="small muted">about ${num(w.extra_days, 1)} days slower than promised</span>` : `<span class="chip s-approved">Reliable</span>`}</td></tr>`).join("")}</tbody></table></div>`);
}

// ---------- Results ----------
async function results() {
  loading("results");
  const r = await api("/api/results");
  const t = r.totals, sw = r.shelves_weekly;
  const vals = sw.map(w => w.stocked), lowI = vals.indexOf(Math.min(...vals));
  const d = r.shelves_now - r.shelves_first;
  shell("results", `
    <div><div class="kicker">Results${demoTag()}</div><h1>${t.approved ? `Your team's decisions protected ${money(t.protected)} of sales` : "What Pitot's decisions are achieving"}</h1>
      <p class="lead">Pitot checks every approved play a week after it was decided: did the shelf stay stocked, and did the extra stock sell? Checks show here as they come due.</p></div>
    <div class="tiles">${tile({ l: "Sales protected", help: "protects", icon: "approvals", iconBg: "#E9F6EE", iconInk: "#13853A", v: money(t.protected), s: `from ${plural(t.approved, "play")} approved` })}
      ${tile({ l: "Cash freed", icon: "products", iconBg: "#E8F1FD", iconInk: "#1B64BE", v: money(t.freed), s: "extra stock moved or cleared" })}
      ${tile({ l: "Shelves stocked", help: "shelves", icon: "check", v: pct(r.shelves_now), spark: vals, s: `last full week · ${sw.length}-week trend`, delta: { text: `${d >= 0 ? "+" : "−"}${Math.abs(d * 100).toFixed(1)} pts`, good: d >= 0.0005 ? true : d <= -0.0005 ? false : null } })}
      ${tile({ l: "Planner time saved", icon: "tasks", v: num(t.auto_lines), s: "lines reordered without a person" })}</div>
    <div class="cols"><div class="main"><div class="card pad"><div class="hd2"><h2>Shelves stocked, last ${sw.length} weeks</h2><span class="kicker">hover for each week</span></div>
      <p class="sub2">Share of store × product lines with stock on the shelf at the end of the day. The dotted line is the target for top sellers.</p>
      ${lineChart({ labels: sw.map(w => day(w.week)), tipLabels: sw.map(w => `Week of ${day(w.week)}`), series: [{ name: "Shelves stocked", values: vals, color: "#0B2545", area: true, width: 2.5 }],
        yfmt: (v) => pct(v, 1), tipfmt: (v) => pct(v, 1), target: r.target ? { v: r.target, label: `Target ${pct(r.target, 0)}` } : null,
        callout: lowI > 0 && lowI < vals.length - 1 ? { i: lowI, text: `Low: ${pct(vals[lowI], 1)}` } : null, height: 260, aria: "Shelves stocked by week" })}</div>
      <div class="card pad"><div class="hd2"><h2>Net sales, by week</h2><span class="kicker">all stores</span></div><p class="sub2">Same weeks as above, so a dip in stocked shelves can be read against sales.</p>
        ${columns({ values: sw.map(w => w.sales || 0), labels: sw.map(w => day(w.week)), yfmt: money, color: (v, i) => i === sw.length - 1 ? "#0B2545" : "#9DB3D1", height: 200, valueLabels: "max", tip: (i) => [`Week of ${day(sw[i].week)}`, `${money(sw[i].sales)} net sales`, `${pct(sw[i].stocked, 1)} of shelves stocked`], aria: "Net sales by week" })}</div></div>
      <aside class="aside"><div class="card pad"><h2>How close Pitot's forecasts were</h2><p class="sub2">Average miss per store and product, last 4 weeks. Smaller is better.</p>
        ${hbars(r.accuracy.map(a => ({ l: a.category, v: a.miss, c: a.miss > 0.2 ? "#D64545" : "#0B2545" })), (v) => `±${(v * 100).toFixed(0)}%`, { max: Math.max(...r.accuracy.map(a => a.miss), 0.25) })}
        <a class="btn sm" href="#/forecast" style="margin-top:14px">Forecast review</a></div>
        <div class="card pad"><h2 style="margin-bottom:10px">Decisions so far</h2>
          ${(() => { const c = {}; r.decisions.forEach(x => { c[x.status] = (c[x.status] || 0) + 1; }); const segs = Object.entries(c).map(([k, v]) => ({ v, c: { approved: "#13853A", auto_approved: "#0B2545", rejected: "#D64545", answered: "#9DC8F7" }[k] || "#8A94A6", label: STATUS[k] || k, tip: [STATUS[k] || k, plural(v, "play")] }));
            return segs.length ? `${stackBar(segs, { h: 12 })}<div class="keyrow">${segs.map(x => `<span><i style="background:${x.c}"></i>${esc(x.label)} <b>${x.v}</b></span>`).join("")}</div>` : `<p class="muted">No decisions yet.</p>`; })()}</div></aside></div>
    <div class="card scroll"><div class="cardhead"><h2>Recent decisions</h2><span class="kicker">Each one is checked a week after it was made</span></div>
      <table class="tbl"><thead><tr><th>Play</th><th>Decision</th><th>By</th><th>Result</th><th class="r">Value</th></tr></thead><tbody>
      ${r.decisions.map(d => `<tr class="click" data-href="#/play/${d.play_id}"><td><b>${esc(d.title)}</b><div class="sub">${esc(d.play_id)}</div></td><td><span class="chip s-${d.status}">${esc(STATUS[d.status])}</span></td>
        <td>${esc(d.decided_name || "")}<div class="sub">${when(d.decided_at)}</div></td><td class="muted small">${d.status === "approved" ? `Checked on ${day(d.check_on)}` : "–"}</td>
        <td class="r b">${money(d.approved_value || d.protects || d.value)}</td></tr>`).join("") || `<tr><td colspan="5">No decisions yet.</td></tr>`}</tbody></table></div>`);
}
