// For analysts: What-if, Ordering rules, Forecast review, Suppliers, Promotions, Data health, Eido.
"use strict";

// ---------- What-if ----------
async function whatif() {
  loading("whatif");
  const o = await api("/api/whatif/options");
  const A = o.classes.find(c => c.cls === "A") || { target: 0.98 };
  const S = { category: "", region: "", classes: "A", target: 0.985, supplier: "", extra: 0, adjust: true, demand: 0 };
  const quick = {
    top: () => Object.assign(S, { classes: "A", target: 0.985, supplier: "", extra: 0, demand: 0 }),
    slow: () => Object.assign(S, { classes: "all", target: null, supplier: (o.suppliers.find(s => /kaveri/i.test(s.name)) || o.suppliers[0]).code, extra: 3, adjust: true, demand: 0 }),
    spike: () => Object.assign(S, { classes: "all", target: null, supplier: "", extra: 0, demand: 0.3 }),
    cash: () => Object.assign(S, { classes: "C", target: 0.90, supplier: "", extra: 0, demand: 0 }),
  };
  const base = () => (S.classes === "all" ? null : (o.classes.find(c => c.cls === S.classes) || {}).target);
  const body = () => ({ target: S.target, classes: S.classes, category: S.category || null, region: S.region || null, supplier: S.supplier || null,
    extra_lead_days: +S.extra, adjust_buffer: S.adjust, demand_change: +S.demand });
  const row = (label, now, nw, fmt, better) => {
    const d = nw - now, good = better === "up" ? d > 0 : d < 0;
    return `<tr><td>${label}</td><td class="r">${fmt(now)}</td><td class="r b">${fmt(nw)}</td><td class="r b ${Math.abs(d) < 1e-6 ? "muted" : good ? "good" : "short"}">${Math.abs(d) < 1e-6 ? "no change" : (d > 0 ? "+" : "−") + fmt(Math.abs(d)).replace(/^[+−]/, "")}</td></tr>`;
  };
  async function run() {
    const box = $("#res"); box.style.opacity = .5;
    let r, cv = null;
    try { [r, cv] = await Promise.all([post("/api/whatif", body()), post("/api/whatif/curve", body()).catch(() => null)]); }
    catch (x) { box.innerHTML = `<div class="card pad err">${esc(x.message)}</div>`; box.style.opacity = 1; return; }
    const verdict = r.net_week > 100 ? ["WORTH DOING", "var(--ok)"] : r.net_week < -100 ? ["COSTS MORE THAN IT SAVES", "var(--short)"] : ["ABOUT EVEN", "var(--muted)"];
    box.style.opacity = 1;
    box.innerHTML = `<div class="card pad" style="display:flex;flex-direction:column;gap:10px">
        <div class="small b" style="color:${verdict[1]};letter-spacing:.05em">${verdict[0]}</div>
        <div style="font-size:20px;font-weight:700;line-height:27px">${r.net_week >= 0 ? `About ${money(r.net_week)} a week better off` : `About ${money(-r.net_week)} a week worse off`}</div>
        <p class="muted">${plural(r.scope.products, "product")} in ${plural(r.scope.stores, "store")} (${num(r.scope.lines)} store × product lines). ${r.sales_protected_week >= 0 ? `Fewer empty shelves protect ${money(r.sales_protected_week)} of sales a week` : `${money(-r.sales_protected_week)} more sales a week are lost to empty shelves`}, and stock held changes by ${smoney(r.new.stock - r.now.stock)}.</p></div>
      <div class="card scroll"><table class="tbl"><thead><tr><th></th><th class="r">Today's rules</th><th class="r">With your change</th><th class="r">Difference</th></tr></thead><tbody>
        ${row("Chance the shelf has stock when the next delivery lands", r.now.shelves, r.new.shelves, (v) => pct(v), "up")}
        ${row("Sales lost to empty shelves, a week", r.now.lost_week, r.new.lost_week, money, "down")}
        ${row("Average stock held", r.now.stock, r.new.stock, money, "down")}
        ${row("Of which buffer stock", r.now.buffer, r.new.buffer, money, "down")}
        ${row("Days of stock", r.now.days, r.new.days, (v) => `${num(v, 1)} days`, "down")}</tbody></table></div>
      ${cv ? (() => { const P = cv.points, cur = S.target ?? base(), ci = cur != null ? P.reduce((bi, p, i) => Math.abs(p.target - cur) < Math.abs(P[bi].target - cur) ? i : bi, 0) : null;
        const best = P.reduce((bi, p, i) => p.net_week > P[bi].net_week ? i : bi, 0);
        return `<div class="card pad"><div class="hd2"><h2>The trade-off</h2><span class="kicker">same products and stores, every shelf target</span></div>
          <p class="sub2">Each step up in the shelf target costs more stock than the last. Hover a point for what it means in sales and stock.</p>
          ${lineChart({ labels: P.map(p => pct(p.target, 1).replace(".0%", "%")), tipLabels: P.map(p => `Shelf target ${pct(p.target, 1)}|Shelf has stock at delivery: ${pct(p.shelves, 1)}|Lost to empty shelves: ${money(p.lost_week)} a week|Net against today: ${smoney(p.net_week)} a week`),
            series: [{ name: "Stock held", values: P.map(p => p.stock), color: "#0B2545", area: true, width: 2.5 }],
            yfmt: money, tipfmt: money, height: 230, xTicks: 10, marker: ci != null ? { i: ci, label: "Your change" } : null,
            callout: best !== ci ? { i: best, text: `Best net: ${pct(P[best].target, 1)}` } : null, aria: "Stock held at each shelf target" })}
          <div class="trio">${[P[0], P[ci ?? 6], P[P.length - 1]].map(p => `<div><b>At ${pct(p.target, 1)}${p === P[ci] ? " · your change" : ""}</b>${money(p.stock)} of stock held<br>${money(p.lost_week)} a week lost to empty shelves</div>`).join("")}</div></div>`; })() : ""}
      <div class="card pad"><h2 style="margin-bottom:10px">Is it worth it? Each week:</h2>
        <div class="stat"><span>Margin on sales protected (${pct(r.margin_rate, 0)} of ${money(Math.max(r.sales_protected_week, 0))})</span><b class="good">${smoney(r.margin_week)}</b></div>
        <div class="stat" style="margin-top:8px"><span>Cost of holding the extra stock (${pct(r.holding_rate, 0)} a year)</span><b class="short">${smoney(-r.holding_week)}</b></div>
        <div class="stat" style="margin-top:8px;border-top:1px solid var(--line);padding-top:8px"><span><b>Net, a week</b></span><b>${smoney(r.net_week)}</b></div>
        <p class="small muted" style="margin-top:12px">Pitot recalculates today's position for every store and product with your change, using the same buffer-stock formulas it plans with. Margin and holding cost come from the finance settings. It's an estimate on today's network, not a replay of past weeks.</p></div>`;
  }
  const draw = () => {
    const t = S.target ?? base() ?? A.target;
    shell("whatif", `
      <div class="spread"><div style="flex:1 1 520px"><div class="kicker">For analysts${demoTag()}</div><h1>What-if: try a change before you make it</h1>
        <p class="lead">Move the settings on the left. Pitot recalculates every store and product with your change and compares it with today's rules.</p></div>
        <div class="row" style="gap:8px"><div class="seg" role="group" aria-label="What-if mode"><button class="on">Many products: change a rule</button><button data-mode="one">One product</button></div><button class="btn" id="reset">Start over</button></div></div>
      <div class="row"><span class="kicker">Quick starts:</span><button class="btn sm" data-q="top">Raise top sellers to 98.5%</button><button class="btn sm" data-q="slow">A supplier gets 3 days slower</button><button class="btn sm" data-q="spike">A festive spike, +30%</button><button class="btn sm" data-q="cash">Free up cash: long tail to 90%</button></div>
      <div class="cols" style="align-items:flex-start">
        <aside class="aside" style="flex:1 1 320px;max-width:380px">
          <div class="card pad" style="display:flex;flex-direction:column;gap:14px">
            <div class="small b muted" style="letter-spacing:.05em">1 · WHICH PRODUCTS AND STORES</div>
            <label class="f">Category<select id="cat"><option value="">All categories</option>${o.categories.map(c => `<option ${c === S.category ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
            <label class="f">Products<select id="cls"><option value="all" ${S.classes === "all" ? "selected" : ""}>All products (${o.products})</option>${o.classes.map(c => `<option value="${c.cls}" ${S.classes === c.cls ? "selected" : ""}>${{ A: "Top sellers", B: "Middle", C: "Long tail" }[c.cls]} (${c.products})</option>`).join("")}</select></label>
            <label class="f">Stores<select id="reg"><option value="">All ${o.stores} stores</option>${o.regions.map(r => `<option ${r === S.region ? "selected" : ""}>${esc(r)}</option>`).join("")}</select></label>
            <div class="small b muted" style="letter-spacing:.05em;margin-top:6px">2 · CHANGE A RULE</div>
            <label class="f"><span class="row">Shelf target<b style="margin-left:auto;color:var(--navy)">${S.target == null ? "today's" : pct(S.target)}</b></span>
              <input type="range" id="tgt" min="0.90" max="0.995" step="0.005" value="${t}"><span class="small muted">today: ${S.classes === "all" ? o.classes.map(c => `${c.cls} ${pct(c.target, 0)}`).join(", ") : pct(base())}</span></label>
            <div class="small b muted" style="letter-spacing:.05em;margin-top:6px">3 · CHANGE THE WORLD</div>
            <label class="f">Supplier delivery time<select id="sup"><option value="">All suppliers</option>${o.suppliers.map(s => `<option value="${s.code}" ${s.code === S.supplier ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select></label>
            <label class="f"><span class="row">Days slower<b style="margin-left:auto;color:var(--navy)">${S.extra ? `+${S.extra} days` : "no change"}</b></span><input type="range" id="ext" min="0" max="7" step="1" value="${S.extra}"></label>
            <label class="check"><input type="checkbox" id="adj" ${S.adjust ? "checked" : ""}> Let Pitot adjust the buffer for it</label>
            <label class="f"><span class="row">Demand<b style="margin-left:auto;color:var(--navy)">${S.demand ? spct(S.demand) : "no change"}</b></span><input type="range" id="dem" min="-0.3" max="0.6" step="0.05" value="${S.demand}"></label>
          </div></aside>
        <section class="main" id="res"><div class="card pad muted">Working it out…</div></section></div>`);
    on("[data-q]", "click", (e) => { quick[e.currentTarget.dataset.q](); draw(); });
    $("[data-mode=one]").onclick = () => { location.hash = "#/whatif/one"; };
    $("#reset").onclick = () => { Object.assign(S, { category: "", region: "", classes: "all", target: null, supplier: "", extra: 0, adjust: true, demand: 0 }); draw(); };
    $("#cat").onchange = (e) => { S.category = e.target.value; draw(); };
    $("#cls").onchange = (e) => { S.classes = e.target.value; S.target = null; draw(); };
    $("#reg").onchange = (e) => { S.region = e.target.value; draw(); };
    $("#tgt").onchange = (e) => { S.target = +e.target.value; draw(); };
    $("#sup").onchange = (e) => { S.supplier = e.target.value; draw(); };
    $("#ext").onchange = (e) => { S.extra = +e.target.value; draw(); };
    $("#adj").onchange = (e) => { S.adjust = e.target.checked; draw(); };
    $("#dem").onchange = (e) => { S.demand = +e.target.value; draw(); };
    run();
  };
  draw();
}

// ---------- Ordering rules ----------
async function rules() {
  loading("rules");
  const r = await api("/api/rules/summary");
  const CL = { A: ["Top sellers", "about 80% of sales value"], B: ["Middle", "the next 15%"], C: ["Long tail", "the last 5%"] };
  const ao = r.auto_order, pl = r.planning;
  shell("rules", `
    <div class="spread"><div style="flex:1 1 520px"><div class="kicker">For analysts${demoTag()}</div><h1>Ordering rules</h1>
      <p class="lead">These rules turn forecasts into orders. They belong to ${esc(ME.company)} alone. For now Eidact changes them on request; test any change in What-if first.</p></div>
      <a class="btn primary" href="#/whatif">Test a change in What-if</a></div>
    <div class="card pad"><h2>Shelf targets</h2><p class="muted" style="margin:4px 0 14px">How often each kind of product should be on the shelf. Higher means fewer empty shelves but more stock held. Pitot sorts products by how much they sell, every build.</p>
      <div class="tiles">${r.classes.map(c => `<div class="tile"><div class="l">${CL[c.cls][0]} · ${CL[c.cls][1]}</div><div class="v">${pct(c.target)}</div><div class="s">${plural(c.products, "product")}</div></div>`).join("")}</div></div>
    <div class="card scroll"><div class="cardhead"><h2>Category settings</h2><span class="kicker">How Pitot builds each order</span></div>
      <table class="tbl"><thead><tr><th>Category</th><th class="r">Products</th><th>Buffer stock based on</th><th class="r">Order every</th><th>Delivery time used</th><th class="r">Too much stock above</th></tr></thead><tbody>
      ${r.categories.map(c => `<tr><td><b>${esc(c.category)}</b></td><td class="r">${c.products}</td><td>How much sales swing, last ${pl.forecast_days} days</td><td class="r">${pl.review_days} days</td><td>Real delivery time, avg ${num(c.lead, 1)} days</td><td class="r">${pl.max_cover_days} days</td></tr>`).join("")}</tbody></table></div>
    <div class="cols"><div class="main"><div class="card pad"><h2>When Pitot orders on its own</h2><p class="muted" style="margin:4px 0 12px">A routine reorder skips the planner only if every rule below holds.</p>
      ${[[ao.enabled, "Auto-ordering is switched on"], [true, `Each line is ${money(ao.max_line_value)} or less`], [true, `The supplier was on time at least ${pct(ao.min_supplier_on_time, 0)} of the time`], [ao.skip_if_runs_out_before_delivery, "The store won't run out before the delivery lands"], [true, "The store's stock file arrived today"]]
        .map(([onn, t]) => `<div class="row" style="padding:9px 0;border-bottom:1px solid var(--line2)"><span class="tick ${onn ? "" : "no"}">${icon(onn ? "check" : "x", 16, "currentColor", 3)}</span><span>${esc(t)}</span></div>`).join("")}</div></div>
      <aside class="aside"><div class="card pad"><h2 style="margin-bottom:10px">Approval limits</h2>
        ${Object.values(r.roles).filter(x => x.approve_limit).map(x => `<div class="stat" style="margin-bottom:8px"><span>${esc(x.label)}</span><b>up to ${money(x.approve_limit)}</b></div>`).join("")}
        <p class="small muted" style="margin-top:6px">${r.approval_rules.note_required_to_escalate ? "Sending a play up needs a note. " : ""}${r.approval_rules.reason_required_to_reject ? "Rejecting needs a reason. " : ""}${r.approval_rules.escalator_cannot_approve ? "Whoever sends a play up can't also approve it." : ""}</p></div>
        <div class="card pad"><h2 style="margin-bottom:8px">Money settings</h2>
          <div class="stat"><span>Gross margin</span><b>${pct(r.finance.gross_margin, 0)}</b></div><div class="stat"><span>Cost of holding stock, a year</span><b>${pct(r.finance.holding_cost_per_year, 0)}</b></div>
          ${r.finance.monthly_buying_budget ? `<div class="stat"><span>Buying budget, a month</span><b>${money(r.finance.monthly_buying_budget)}</b></div>` : ""}</div></aside></div>
    <div class="card pad"><h2 style="margin-bottom:8px">Change history</h2>${r.history.length ? r.history.map(h => `<div class="row small" style="padding:6px 0"><span class="muted">${when(h.logged_at)}</span><b>${esc(h.user_name)}</b><span>${esc(h.action.replace(/_/g, " "))}</span><span class="muted">${esc(h.detail || "")}</span></div>`).join("") : `<p class="muted">No rule changes yet.</p>`}</div>`);
}

// ---------- Forecast review ----------
async function forecastReview(weeks = 4) {
  loading("forecast");
  const f = await api(`/api/forecast-review?weeks=${weeks}`);
  const better = f.better;
  const allMiss = f.categories.flatMap(c => [c.miss, c.naive]);
  const DLO = Math.floor(Math.min(...allMiss) * 20) / 20, DHI = Math.ceil(Math.max(...allMiss) * 20) / 20 + (Math.ceil(Math.max(...allMiss) * 20) / 20 === Math.floor(Math.min(...allMiss) * 20) / 20 ? 0.05 : 0);
  shell("forecast", `
    <div class="spread"><div style="flex:1 1 520px"><div class="kicker">For analysts · last ${f.weeks} weeks${demoTag()}</div><h1>Forecast review: how close were we?</h1>
      <p class="lead">Every week Pitot compares what it forecast with real demand (sales, plus an estimate of what empty shelves lost), and with a simple "same as the last 4 weeks" guess.</p></div>
      <div class="seg"><button data-w="4" class="${f.weeks === 4 ? "on" : ""}">4 weeks</button><button data-w="8" class="${f.weeks === 8 ? "on" : ""}">8 weeks</button></div></div>
    <div class="tiles">${tile({ l: "Average miss", icon: "forecast", v: `±${(f.miss * 100).toFixed(1)}%`, spark: f.series.map(x => x.pitot), s: "per store and product, each week" })}
      ${tile({ l: "Leaning", icon: "rules", v: spct(f.bias, 1), s: f.bias > 0 ? "slightly more stock than needed" : "slightly less stock than needed" })}
      ${tile({ l: "vs a simple average", icon: "results", iconBg: better >= 0 ? "#E9F6EE" : "#FDECEC", iconInk: better >= 0 ? "#13853A" : "#B42318", v: better >= 0 ? `${(better * 100).toFixed(0)}% closer` : `${(-better * 100).toFixed(0)}% further`, cls: better >= 0 ? "good" : "short", s: 'than "same as the last 4 weeks"' })}
      ${tile({ l: "Lines off by 30%+", icon: "warn", iconBg: "#FFF4DC", iconInk: "#8A5A00", v: num(f.lines_off), s: `of ${num(f.lines)} store × product lines` })}</div>
    <div class="cols"><div class="main"><div class="card pad"><h2>Weekly miss, last 8 weeks</h2><p class="muted small" style="margin:4px 0 12px">Lower is better. Pitot's method against a simple 4-week average.</p>
      ${lineChart({ labels: f.series.map(s => day(s.week)), tipLabels: f.series.map(s => `Week of ${day(s.week)}`), series: [{ name: "Simple average", values: f.series.map(s => s.naive), color: "#8A94A6", dash: "6 5" }, { name: "Pitot", values: f.series.map(s => s.pitot), color: "#0B2545", area: true, width: 2.5 }],
        yfmt: (v) => `${(v * 100).toFixed(0)}%`, tipfmt: (v) => `±${(v * 100).toFixed(1)}%`, yMin: 0, ticks: 4, height: 250, aria: "Weekly forecast miss" })}
      ${legendRow([["#0B2545", "Pitot's method", "line"], ["#8A94A6", "Simple 4-week average", true]])}</div></div>
      <aside class="aside"><div class="card pad"><h2 style="margin-bottom:10px">What Pitot suggests</h2>
        ${better < 0.02 ? `<p style="line-height:21px;margin-bottom:10px"><b>Plug in the stronger forecast.</b> On this data Pitot's simple method is no better than a plain average. The LightGBM model from the earlier Pitot build replaces it without changing anything else.</p>` : `<p style="line-height:21px;margin-bottom:10px"><b>Keep the current method.</b> It beats a plain average by ${(better * 100).toFixed(0)}%.</p>`}
        <p style="line-height:21px;margin-bottom:10px"><b>Answer the spike questions.</b> Spikes are where forecasts miss most; your answer sets next week's level.</p>
        <p style="line-height:21px"><b>Check ${num(f.lines_off)} lines</b> that missed by more than 30%.</p></div></aside></div>
    <div class="card scroll"><div class="cardhead"><h2>By category</h2><span class="kicker">Last ${f.weeks} weeks</span></div>
      <table class="tbl"><thead><tr><th>Category</th><th class="r">Pitot's miss</th><th class="r">Simple average's miss</th><th style="min-width:220px">Side by side <span class="muted" style="font-weight:500">(${(DLO * 100).toFixed(0)}% to ${(DHI * 100).toFixed(0)}%)</span></th><th class="r">Leaning</th><th>Verdict</th></tr></thead><tbody>
      ${f.categories.map(c => { const X = (v) => Math.min(Math.max((v - DLO) / (DHI - DLO), 0), 1) * 100, lo = Math.min(c.miss, c.naive), hi = Math.max(c.miss, c.naive);
        return `<tr><td><b>${esc(c.category)}</b></td><td class="r b">±${(c.miss * 100).toFixed(1)}%</td><td class="r">±${(c.naive * 100).toFixed(1)}%</td>
        <td><div class="dumb" ${tipAttr([c.category, `Pitot ±${(c.miss * 100).toFixed(1)}%`, `Simple average ±${(c.naive * 100).toFixed(1)}%`])}><span class="ln" style="left:${X(lo)}%;width:${X(hi) - X(lo)}%"></span><span class="b" style="left:${X(c.naive)}%;background:#8A94A6"></span><span class="a" style="left:${X(c.miss)}%;background:#0B2545"></span></div></td>
        <td class="r">${spct(c.bias, 1)}</td><td class="${c.verdict.startsWith("Better") ? "good" : c.verdict.startsWith("Worse") ? "short" : "muted"}">${esc(c.verdict)}</td></tr>`; }).join("")}</tbody></table>
      <div class="pad-s">${legendRow([["#0B2545", "Pitot"], ["#8A94A6", "Simple average"]])}</div></div>
    <div class="card scroll"><div class="cardhead"><h2>Biggest misses last week</h2><span class="kicker">With Pitot's best guess at why</span></div>
      <table class="tbl"><thead><tr><th>Product · region</th><th class="r">Forecast</th><th class="r">Sold</th><th class="r">Real demand</th><th>Likely reason</th><th></th></tr></thead><tbody>
      ${f.worst.map(w => `<tr><td><b>${esc(w.product)}</b><div class="sub">${esc(w.region)} · ${plural(w.stores, "store")}</div></td><td class="r">${num(w.forecast)}</td><td class="r">${num(w.sold)}</td><td class="r b">${num(w.demand)}</td><td class="muted">${esc(w.why)}</td><td><a class="btn sm" href="#/products/${w.sku}">Open</a></td></tr>`).join("")}</tbody></table></div>`);
  on("[data-w]", "click", (e) => forecastReview(+e.currentTarget.dataset.w));
}

// ---------- Suppliers ----------
async function suppliers(pick) {
  loading("suppliers");
  const { suppliers: ss } = await api("/api/suppliers");
  const sel = ss.find(s => s.code === pick) || ss[0];
  const statusChip = (s) => `<span class="chip ${s === "Reliable" ? "s-approved" : s === "OK" ? "s-proposed" : "s-rejected"}">${esc(s)}</span>`;
  const attention = ss.filter(s => !["Reliable", "OK"].includes(s.status)).length;
  shell("suppliers", `
    <div><div class="kicker">For analysts${demoTag()}</div><h1>Suppliers: who delivers what they promise</h1>
      <p class="lead">Pitot plans buffer stock with each supplier's real delivery record, not their promise. ${attention ? `${plural(attention, "supplier needs", "suppliers need")} attention.` : "Every supplier is on track."}</p></div>
    <div class="card scroll"><table class="tbl"><thead><tr><th>Supplier</th><th class="r">On time</th><th class="r">In full</th><th>Delivery time, promised → real</th><th class="r">Sales at risk</th><th>Status</th></tr></thead><tbody>
      ${ss.map(s => `<tr class="click ${s.code === sel.code ? "sel" : ""}" data-sup="${s.code}"><td><b>${esc(s.name)}</b><div class="sub">${esc(s.categories.join(", "))} · ${plural(s.orders, "delivery", "deliveries")}</div></td>
        <td class="r nowrap ${s.on_time < 0.8 ? "short b" : ""}">${pct(s.on_time, 0)}<span class="ib" style="width:60px"><i style="left:0;width:${s.on_time * 100}%;background:${s.on_time < 0.8 ? "#D64545" : "#13853A"}"></i></span></td><td class="r ${s.in_full < 0.85 ? "short b" : ""}">${pct(s.in_full, 0)}</td>
        <td>${num(s.promised)} → <b class="${s.real > s.promised + 1 ? "short" : ""}">${num(s.real, 1)} days</b></td><td class="r">${money(s.at_risk)}</td><td>${statusChip(s.status)}</td></tr>`).join("")}</tbody></table></div>
    <div class="cols"><div class="main"><div class="card pad"><div class="row"><h2>${esc(sel.name)}</h2>${statusChip(sel.status)}</div>
      <p style="margin:8px 0 14px;line-height:21px;color:var(--soft)">Promises ${num(sel.promised)} days and took <b>${num(sel.real, 1)} days</b> on average over ${plural(sel.orders, "delivery", "deliveries")}${sel.recent != null && sel.before != null ? `, ${num(sel.recent, 1)} in the last 4 weeks against ${num(sel.before, 1)} before` : ""}. ${plural(sel.late, "delivery was", "deliveries were")} late and ${plural(sel.short, "came", "came")} short.</p>
      <div class="hd2"><h3>Days to deliver, every delivery</h3><span class="kicker">${plural(sel.orders, "delivery", "deliveries")}</span></div>
      ${columns({ values: sel.hist, labels: sel.hist.map((_, i) => i === 10 ? "11+ days" : `${i + 1}`), color: (v, i) => i + 1 > sel.promised ? "#D64545" : "#0B2545", height: 210, valueLabels: "all",
        ref: { at: sel.promised, label: `Promised: ${num(sel.promised)} days` }, yAxis: false,
        tip: (i) => [`${i === 10 ? "11 days or more" : plural(i + 1, "day")}`, plural(sel.hist[i], "delivery", "deliveries"), i + 1 > sel.promised ? "Slower than promised" : "On time"], aria: "Delivery times" })}
      ${legendRow([["#0B2545", "On time or early"], ["#D64545", "Slower than promised"]])}</div></div>
      <aside class="aside"><div class="card pad"><h2 style="margin-bottom:8px">Already done</h2><p style="line-height:21px;color:var(--soft)">Pitot plans with <b>${num(sel.planning_days)} days</b> for ${esc(sel.name)}${sel.planning_days > sel.promised ? `, not the ${num(sel.promised)} they promise` : ""}. ${sel.on_time < 0.8 ? "Its routine reorders always go to a planner, because it's on time less than 80% of the time." : "Its routine reorders can go out on their own."}</p></div>
        <div class="card pad"><h2 style="margin-bottom:8px">What you could do next</h2><div style="display:flex;flex-direction:column;gap:8px">
          <a class="btn" href="#/whatif">Test ${esc(sel.name)} getting slower in What-if</a>
          <button class="btn" id="dl">Download a scorecard to share</button></div></div></aside></div>`);
  on("[data-sup]", "click", (e) => suppliers(e.currentTarget.dataset.sup));
  $("#dl").onclick = () => {
    const lines = [["Supplier", "Deliveries", "On time", "In full", "Promised days", "Real days", "Late", "Short"], [sel.name, sel.orders, pct(sel.on_time, 0), pct(sel.in_full, 0), sel.promised, sel.real, sel.late, sel.short]];
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([lines.map(l => l.join(",")).join("\n")], { type: "text/csv" })); a.download = `${sel.name} scorecard.csv`; a.click();
  };
}

// ---------- Promotions ----------
async function promotions(pick) {
  loading("promotions");
  const d = await api("/api/promotions");
  const asOf = String(d.as_of).slice(0, 10);
  const ps = d.promotions.filter(p => p.ends_on >= asOf), past = d.promotions.filter(p => p.ends_on < asOf);
  const sel = ps.find(p => p.id === pick) || ps[0];
  const start = new Date(String(d.as_of).slice(0, 10) + "T00:00:00"); start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
  const weeks = [...Array(6)].map((_, i) => { const x = new Date(start); x.setDate(x.getDate() + i * 7); return x; });
  const span = 42 * 864e5, pos = (s) => Math.max(0, Math.min(1, (new Date(s + "T00:00:00") - start) / span));
  const cats = [...new Set(ps.map(p => p.category))];
  shell("promotions", `
    <div class="spread"><div style="flex:1 1 520px"><div class="kicker">For analysts · next 6 weeks${demoTag()}</div><h1>Promotions: get the stock right for every offer</h1>
      <p class="lead">Log each offer with the lift you expect. Pitot works out the order it needs and when it must be placed so stock lands in time. Real lifts are recorded after each offer, so estimates get better.</p></div>
      ${d.can_edit ? `<button class="btn primary" id="new">+ Plan a new offer</button>` : ""}</div>
    <div id="form" hidden></div>
    ${ps.length ? `<div class="tl"><div class="weeks"><div></div>${weeks.map(w => `<div>${w.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}</div>`).join("")}</div>
      ${cats.map(c => `<div class="lane"><div class="cat">${esc(c)}</div><div class="track">${ps.filter(p => p.category === c).map(p => {
        const l = pos(p.starts_on), r = pos(p.ends_on) + 1 / 42; return `<button class="bar ${p.late ? "late" : "ready"} ${sel && p.id === sel.id ? "on" : ""}" data-p="${p.id}" style="left:${l * 100}%;width:${Math.max((r - l) * 100, 8)}%"><b>${esc(p.name)}</b>${p.stores} stores · ${p.late ? "order is late" : "on track"}</button>`; }).join("")}</div></div>`).join("")}</div>` : `<div class="card pad"><h2>No offers planned yet</h2><p class="muted" style="margin-top:6px">Plan the next one and Pitot works out the order it needs.</p></div>`}
    ${sel ? `<div class="cols"><div class="main"><div class="card pad"><div class="row"><h2>${esc(sel.name)}, ${day(sel.starts_on)} – ${day(sel.ends_on)}</h2>${sel.late ? `<span class="chip s-rejected">Order is late</span>` : `<span class="chip s-approved">On track</span>`}</div>
      <p class="muted" style="margin:4px 0 14px">${esc(sel.product)} · ${sel.region ? esc(sel.region) : "every region"} · ${plural(sel.stores, "store")} · ${esc(sel.supplier)}${sel.offer ? ` · ${esc(sel.offer)}` : ""}</p>
      <div class="tiles"><div class="tile"><div class="l">Expected sales</div><div class="v">${num(sel.expected_lift, 1)}× normal</div><div class="s">${num(sel.expected_units)} units over ${sel.days} days</div></div>
        <div class="tile"><div class="l">Order needed</div><div class="v">${money(sel.order_value)}</div><div class="s">${num(sel.order_units)} units · place by ${day(sel.order_by)}</div></div>
        <div class="tile"><div class="l">Stock today</div><div class="v">${num(sel.have_units)}</div><div class="s">on hand and on order</div></div></div>
      <p class="small muted" style="margin-top:12px">Normal sales are ${num(sel.normal_week)} units a week in these stores. The order covers normal sales until the offer starts, plus the expected lift during it. Delivery takes ${num(sel.lead_days)} days.</p></div></div>
      <aside class="aside"><div class="card pad"><h2 style="margin-bottom:10px">Before it starts</h2>
        ${[[!sel.late, sel.late ? `Order should have gone by ${day(sel.order_by)}: order today` : `Order by ${day(sel.order_by)}`], [sel.order_value < 500000, sel.order_value < 500000 ? "Within a planner's limit" : "Needs a manager's OK, as it's over ₹5L"], [true, `Logged by ${sel.created_name || "a planner"}`]].map(([ok, t]) => `<div style="display:flex;gap:8px;align-items:flex-start;padding:7px 0"><span class="tick ${ok ? "" : "no"}" style="margin-top:2px">${icon(ok ? "check" : "x", 16, "currentColor", 3)}</span><span>${esc(t)}</span></div>`).join("")}
        ${d.can_edit ? `<button class="btn sm" id="cancel" style="margin-top:10px">Cancel this offer</button>` : ""}</div></aside></div>` : ""}
    <div class="card pad"><div class="hd2"><h2>How past offers did</h2><span class="kicker">real sales against the estimate</span></div>
      ${past.some(p => p.real_lift) ? `<p class="sub2">Bars show the real lift. The black tick is what was expected. Pitot uses the gap to adjust the next estimate for the same product.</p>
        ${hbars(past.filter(p => p.real_lift).map(p => ({ l: p.name, sub: `${p.product} · ${day(p.starts_on)}`, v: p.real_lift, ref: p.expected_lift, c: p.real_lift >= p.expected_lift ? "#13853A" : "#D98A0B",
          tip: [p.name, `Real: ${num(p.real_lift, 2)}× normal`, `Expected: ${num(p.expected_lift, 2)}× normal`, p.real_lift >= p.expected_lift ? "Sold more than expected" : "Sold less than expected"] })), (v) => `${num(v, 2)}×`, { max: 2.2, refName: "Expected" })}
        ${legendRow([["#13853A", "Beat the estimate"], ["#D98A0B", "Below the estimate"], ["#0F172A", "Expected lift"]])}`
      : `<p class="muted" style="margin-top:6px">No finished offers recorded yet. After each offer, Pitot compares the real lift with the estimate here.</p>`}</div>`);
  on("[data-p]", "click", (e) => promotions(+e.currentTarget.dataset.p));
  const c = $("#cancel"); if (c) c.onclick = async () => { try { await post(`/api/promotions/${sel.id}/cancel`); toast("Offer cancelled"); promotions(); } catch (x) { toast(x.message); } };
  const n = $("#new");
  if (n) n.onclick = () => {
    const f = $("#form"); f.hidden = false;
    const s0 = new Date(String(d.as_of).slice(0, 10) + "T00:00:00"); s0.setDate(s0.getDate() + 7); const e0 = new Date(s0); e0.setDate(e0.getDate() + 13);
    const iso = (x) => x.toISOString().slice(0, 10);
    f.innerHTML = `<div class="card pad"><h2 style="margin-bottom:12px">Plan a new offer</h2><form id="pf" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;align-items:end">
      <label class="f">Name<input type="text" id="pn" placeholder="Diapers 2+1" required maxlength="120"></label>
      <label class="f">Product<select id="ps">${d.products.map(p => `<option value="${p.sku}">${esc(p.category)} · ${esc(p.name)}</option>`).join("")}</select></label>
      <label class="f">Where<select id="pr"><option value="">Every region</option>${d.regions.map(r => `<option>${esc(r)}</option>`).join("")}</select></label>
      <label class="f">Offer<input type="text" id="po" placeholder="2+1, 15% off" maxlength="60"></label>
      <label class="f">Starts<input type="date" id="p1" value="${iso(s0)}" required></label><label class="f">Ends<input type="date" id="p2" value="${iso(e0)}" required></label>
      <label class="f">Expected sales, × normal<input type="number" id="pl" value="1.5" min="0.5" max="6" step="0.1" required></label>
      <div class="row"><button class="btn primary" type="submit">Save offer</button><button class="btn" type="button" id="pc">Cancel</button></div></form><div class="err" id="perr" style="margin-top:8px"></div></div>`;
    $("#pc").onclick = () => { f.hidden = true; };
    $("#pf").onsubmit = async (e) => {
      e.preventDefault();
      try { const r = await post("/api/promotions", { name: $("#pn").value, sku_code: $("#ps").value, region: $("#pr").value || null, offer: $("#po").value, starts_on: $("#p1").value, ends_on: $("#p2").value, expected_lift: +$("#pl").value });
        toast("Offer saved"); promotions(r.id); } catch (x) { $("#perr").textContent = x.message; }
    };
  };
}

// ---------- Data health ----------
async function health() {
  loading("health");
  const [h, raw] = await Promise.all([api("/api/data-health/summary"), api("/api/data-health")]);
  const verdict = h.score >= 90 ? ["YES", "ok"] : h.score >= 70 ? ["MOSTLY YES", "warn"] : ["CHECK FIRST", "bad"];
  const FILES = { "sales.xlsx": "Sales", "stock.xlsx": "Stock", "open_orders.xlsx": "Orders", "products.xlsx": "Products", "stores.xlsx": "Stores", "suppliers.xlsx": "Suppliers", "deliveries.xlsx": "Deliveries", "bills.xlsx": "Bills (Crew)", "staff.xlsx": "Staff (Crew)", "leave.xlsx": "Leave (Crew)" };
  shell("health", `
    <div><div class="kicker">For analysts · checked ${when(h.files[0] && h.files[0].loaded_at)}${demoTag()}</div><h1>Data health: can we trust today's numbers?</h1></div>
    <div class="banner ${verdict[1]}"><div style="flex:1"><div class="small b" style="letter-spacing:.05em">${verdict[0]}</div>
      <div style="font-size:16px;font-weight:600;margin-top:4px;line-height:23px">All ${h.files.length} files arrived. Pitot found ${plural(h.issues.length, "problem")} and worked around each one for today.${h.held ? ` ${plural(h.held, "row is", "rows are")} held aside until someone fixes them in the source file.` : ""}</div></div>
      <div style="display:flex;align-items:center;gap:12px">${ring(h.score / 100, { size: 84, stroke: 9, color: h.score >= 90 ? "#13853A" : h.score >= 70 ? "#D98A0B" : "#D64545", track: "rgba(255,255,255,.7)", label: h.score, sub: "of 100", fs: 24 })}<div class="small muted" style="max-width:90px">Data score, today</div></div></div>
    <div class="card pad"><div class="hd2"><h2>Files in today's build</h2><span class="kicker">${h.files.length} of ${h.files.length} arrived</span></div>
      <div class="files">${h.files.map(f => { const probs = h.issues.filter(i => i.file === f.file).length;
        return `<div class="file"><span class="fi ${probs ? "warn" : ""}">${icon(probs ? "warn" : "check", 14, "currentColor", 3)}</span><div><b>${esc(FILES[f.file] || f.file)}</b><div class="small muted">${num(f.rows_loaded)} rows · ${when(f.loaded_at)}</div>
          ${f.file === "stock.xlsx" ? `<div class="small ${h.stock_today < h.stores ? "short b" : "muted"}">${h.stock_today} of ${h.stores} stores sent today</div>` : probs ? `<div class="small" style="color:var(--amberink);font-weight:600">${plural(probs, "problem")} worked around</div>` : `<div class="small good b">Clean</div>`}</div></div>`; }).join("")}</div></div>
    <div class="card scroll"><div class="cardhead"><h2>Problems found today</h2><span class="kicker">Most serious first. Each one says what Pitot did so today's plan still works.</span></div>
      <table class="tbl"><thead><tr><th>Problem</th><th>File</th><th class="r">Rows</th><th>What Pitot did</th></tr></thead><tbody>
      ${h.issues.map(i => `<tr><td><span class="chip ${i.severity === "error" ? "s-rejected" : "s-escalated"}">${i.severity === "error" ? "Needs you" : "Worked around"}</span><div style="margin-top:6px"><b>${esc(i.message)}</b></div></td><td>${esc(FILES[i.file] || i.file)}</td><td class="r">${num(i.rows_affected)}</td><td class="muted">${esc(i.what_we_did || "")}</td></tr>`).join("") || `<tr><td colspan="4">No problems today.</td></tr>`}</tbody></table></div>
    ${raw.quarantine.length ? `<div class="card scroll"><div class="cardhead"><h2>Rows held aside</h2><span class="kicker">${h.held} rows, with their row number in the Excel file</span></div>
      <table class="tbl"><thead><tr><th>File</th><th class="r">Excel row</th><th>Why</th></tr></thead><tbody>${raw.quarantine.slice(0, 6).map(q => `<tr><td>${esc(q.file)}</td><td class="r">${q.excel_row}</td><td>${esc(q.reason)}</td></tr>`).join("")}</tbody></table></div>` : ""}
    <div class="card pad"><div class="hd2"><h2>Builds, last 30 days</h2><span class="kicker">${plural(h.builds.reduce((a, b) => a + b.ok, 0), "build")} done · ${h.builds.reduce((a, b) => a + b.failed, 0)} failed</span></div>
      <p class="sub2">One square a day. Navy days had a good build; red days had a failed one; grey days had none.</p>
      ${(() => { const by = Object.fromEntries(h.builds.map(b => [String(b.day).slice(0, 10), b])); const end = new Date(); end.setHours(0, 0, 0, 0);
        const ds = [...Array(30)].map((_, i) => { const x = new Date(end); x.setDate(x.getDate() - 29 + i); return x; });
        const key = (x) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
        return `<div class="days30">${ds.map(x => { const b = by[key(x)]; return `<i class="${b ? (b.failed ? "bad" : "ok") : ""}" ${tipAttr([x.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" }), b ? `${plural(b.ok, "build")} done${b.failed ? `, ${b.failed} failed` : ""}` : "No build"])}></i>`; }).join("")}</div>
          <div class="days30x"><span>${ds[0].toLocaleDateString("en-IN", { day: "numeric", month: "short" })}</span><span>Today</span></div>`; })()}
      ${can("upload_data") ? `<a class="btn sm" href="#/data" style="margin-top:12px">Files and builds</a>` : ""}</div>`);
}

// ---------- Eido ----------
const EIDO_Q = [
  { k: "short", q: "Where will we run short before the next deliveries?", words: ["short", "run out", "running out", "risk", "empty", "stockout"] },
  { k: "regions", q: "Compare the regions over the last 4 weeks", words: ["compare", "region", "mumbai", "pune", "goa", "thane"] },
  { k: "suppliers", q: "Which suppliers are late or short on deliveries?", words: ["supplier", "late", "delivery", "deliveries", "vendor"] },
  { k: "hidden", q: "How much demand did empty shelves hide last month?", words: ["hidden", "lost", "demand", "empty shelves", "missed"] },
  { k: "extra", q: "Where is money stuck in extra stock?", words: ["extra", "excess", "cash", "stuck", "overstock", "slow"] },
  { k: "days", q: 'What does "days of stock" mean?', words: ["mean", "definition", "what is", "what does", "days of stock"] },
];
async function eidoAnswer(k) {
  const Q = (m, by, extra = {}) => post("/api/query", { metrics: m, by, ...extra });
  if (k === "short") {
    const r = await Q(["sales_at_risk", "lines_running_out"], ["region", "store"], { limit: 200 });
    const byReg = {}; r.rows.forEach(x => { byReg[x.region] = (byReg[x.region] || 0) + x.sales_at_risk; });
    const top = [...r.rows].sort((a, b) => b.sales_at_risk - a.sales_at_risk).slice(0, 5);
    const total = Object.values(byReg).reduce((a, b) => a + b, 0);
    return { how: r, html: `<p><b>${money(total)} of sales</b> are at risk before the next supplier deliveries land. Biggest by region:</p>${hbars(Object.entries(byReg).sort((a, b) => b[1] - a[1]).map(([l, v]) => ({ l, v, c: "#D64545" })), money)}
      <p class="small muted">Stores with the most at risk: ${top.map(t => `${esc(t.store)} (${money(t.sales_at_risk)})`).join(", ")}.</p><div class="row"><a class="btn sm primary" href="#/today">See the plays that fix it</a><a class="btn sm" href="#/network">Open the network map</a></div>` };
  }
  if (k === "regions") {
    const [s, p] = await Promise.all([Q(["net_sales", "shelves_stocked"], ["region"], { last_days: 28 }), Q(["days_of_stock", "excess_stock_value"], ["region"])]);
    const P = Object.fromEntries(p.rows.map(x => [x.region, x]));
    return { how: s, html: `<p>Last 4 weeks, by region:</p><div class="scroll"><table class="tbl"><thead><tr><th>Region</th><th class="r">Net sales</th><th class="r">Shelves stocked</th><th class="r">Days of stock</th><th class="r">Extra stock</th></tr></thead><tbody>
      ${s.rows.sort((a, b) => b.net_sales - a.net_sales).map(x => `<tr><td><b>${esc(x.region)}</b></td><td class="r">${money(x.net_sales)}</td><td class="r">${pct(x.shelves_stocked)}</td><td class="r">${num((P[x.region] || {}).days_of_stock, 1)}</td><td class="r">${money((P[x.region] || {}).excess_stock_value)}</td></tr>`).join("")}</tbody></table></div>` };
  }
  if (k === "suppliers") {
    const r = await Q(["supplier_on_time", "supplier_in_full", "delivery_days"], ["supplier"]);
    const bad = r.rows.filter(x => x.supplier_on_time < 0.8 || x.supplier_in_full < 0.85);
    return { how: r, html: `<p>${bad.length ? `${plural(bad.length, "supplier")} had problems:` : "No supplier is below 80% on time or 85% in full."}</p>
      ${hbars(r.rows.sort((a, b) => a.supplier_on_time - b.supplier_on_time).map(x => ({ l: x.supplier, v: x.supplier_on_time, c: x.supplier_on_time < 0.8 ? "#D64545" : "#0B2545" })), (v) => `${pct(v, 0)} on time`)}
      <p class="small muted">Pitot already plans with each supplier's real delivery time.</p><a class="btn sm" href="#/suppliers">Open supplier scorecards</a>` };
  }
  if (k === "hidden") {
    const r = await Q(["hidden_demand_units", "units_sold", "stockout_days"], ["category"], { last_days: 28 });
    const tot = r.rows.reduce((a, x) => a + x.hidden_demand_units, 0), sold = r.rows.reduce((a, x) => a + x.units_sold, 0);
    return { how: r, html: `<p>Over the last 4 weeks, empty shelves hid about <b>${num(tot)} units</b> of demand, ${pct(tot / Math.max(sold, 1))} on top of the ${num(sold)} units sold. Pitot adds these back before it forecasts, so it doesn't learn to order less of what ran out.</p>
      ${hbars(r.rows.sort((a, b) => b.hidden_demand_units - a.hidden_demand_units).map(x => ({ l: x.category, v: x.hidden_demand_units, c: "#9DC8F7" })), (v) => `${num(v)} units`)}` };
  }
  if (k === "extra") {
    const r = await Q(["excess_stock_value"], ["region", "product"], { limit: 200 });
    const top = [...r.rows].filter(x => x.excess_stock_value > 0).sort((a, b) => b.excess_stock_value - a.excess_stock_value).slice(0, 8);
    return { how: r, html: `<p><b>${money(r.rows.reduce((a, x) => a + x.excess_stock_value, 0))}</b> sits in stock above ${"45"} days of sales. The biggest piles:</p>${hbars(top.map(x => ({ l: `${x.product} · ${x.region}`, v: x.excess_stock_value, c: "#2370CD" })), money)}
      <a class="btn sm" href="#/network">See where it can move</a>` };
  }
  const m = await api("/api/metrics");
  const d = m.metrics.days_of_stock, s = m.metrics.shelves_stocked;
  return { how: null, html: `<p><b>${esc(d.label)}:</b> ${esc(d.description)}</p><p><b>${esc(s.label)}:</b> ${esc(s.description)}</p><p class="small muted">Every number in Pitot comes from one of ${Object.keys(m.metrics).length} definitions like these, written once and used on every screen.</p>` };
}
async function eido() {
  loading("eido");
  const convo = [];
  const how = (r) => r ? `<div class="card pad" style="display:flex;flex-direction:column;gap:10px"><div class="small b muted" style="letter-spacing:.05em">HOW I GOT THIS</div>
      ${Object.entries(r.metrics).map(([k, v]) => `<div><b>${esc(v.label)}</b><div class="small muted">${esc(v.description)}</div></div>`).join("")}
      <div class="small b muted" style="letter-spacing:.05em;margin-top:6px">DATA USED</div>${(r.freshness || []).map(f => `<div class="row small"><span>${esc(f.file)}</span><span class="muted" style="margin-left:auto">${when(f.loaded_at)}</span></div>`).join("")}
      <details><summary class="small b" style="cursor:pointer">The query that ran</summary><pre style="margin-top:8px">${esc(r.sql)}</pre></details>
      ${r.scoped_to ? `<p class="small muted">Limited to your store.</p>` : ""}</div>`
    : `<div class="card pad muted">Ask a question and Eido shows exactly which numbers and files it used.</div>`;
  const draw = (last) => {
    shell("eido", `<div class="eido"><div class="conv">
      <div><div class="row"><div class="mark" style="width:34px;height:34px">${icon("eido", 18, "#F2A93B")}</div><h1 style="margin:0">Eido</h1></div>
        <p class="lead" style="margin-top:8px">Ask about your sales, stock, orders and suppliers. Every number shows where it came from. This preview answers the questions below from your live data; typing anything else picks the closest one it knows.</p></div>
      ${convo.map(c => `<div class="bubble-q">${esc(c.q)}</div><div class="bubble-a">${c.html}</div>`).join("")}
      <form class="askbar" id="ask">${icon("search", 18, "#5B6577")}<input id="askq" placeholder="Ask Eido…" aria-label="Ask Eido"><button class="btn sm primary" type="submit">Ask</button></form>
      <div class="suggest">${EIDO_Q.map(e => `<button data-k="${e.k}">${esc(e.q)}</button>`).join("")}</div>
    </div><aside class="how">${how(last)}<p class="small muted" style="margin-top:12px">Answers you can check: Eido answers only from ${esc(ME.company)}'s own data and the definitions in the semantic layer. Writing your own questions in plain English comes when the language model is connected.</p></aside></div>`);
    on("[data-k]", "click", (e) => ask(EIDO_Q.find(x => x.k === e.currentTarget.dataset.k)));
    $("#ask").onsubmit = (e) => { e.preventDefault(); const t = $("#askq").value.trim(); if (!t) return; const lc = t.toLowerCase();
      const best = EIDO_Q.map(x => ({ x, s: x.words.filter(w => lc.includes(w)).length })).sort((a, b) => b.s - a.s)[0];
      if (!best.s) { convo.push({ q: t, html: `<p>I can't answer that one yet. Here's what I can answer from your data today:</p><div class="suggest">${EIDO_Q.map(e => `<button data-k="${e.k}">${esc(e.q)}</button>`).join("")}</div>` }); draw(last); return; }
      ask(best.x, t); };
  };
  async function ask(item, typed) {
    convo.push({ q: typed || item.q, html: `<p class="muted">Looking…</p>` }); draw();
    try { const a = await eidoAnswer(item.k); convo[convo.length - 1].html = (typed && typed !== item.q ? `<p class="small muted">Closest question I can answer: "${esc(item.q)}"</p>` : "") + a.html; draw(a.how); }
    catch (x) { convo[convo.length - 1].html = `<p class="err">${esc(x.message)}</p>`; draw(); }
  }
  const pre = sessionStorage.getItem("eidoQ"); sessionStorage.removeItem("eidoQ");
  draw();
  if (pre) { $("#askq").value = pre; $("#ask").requestSubmit(); } else ask(EIDO_Q[0]);
}

// ---------- What-if for one product, at one store or many ----------
// The page redoes Pitot's sums in the browser: forecast = baseline x trend (+ event),
// buffer = z(shelf target) x spread x sqrt(delivery + order cycle), order = up-to level - stock - on order.
const invNorm = (p) => { // Acklam's approximation
  const a = [-39.6968302866538, 220.946098424521, -275.928510446969, 138.357751867269, -30.6647980661472, 2.50662827745924],
    b = [-54.4760987982241, 161.585836858041, -155.698979859887, 66.8013118877197, -13.2806815528857],
    c = [-0.00778489400243029, -0.322396458041136, -2.40075827716184, -2.54973253934373, 4.37466414146497, 2.93816398269878],
    d = [0.00778469570904146, 0.32246712907004, 2.445134137143, 3.75440866190742], pl = 0.02425;
  if (p < pl) { const q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
  if (p > 1 - pl) { const q = Math.sqrt(-2 * Math.log(1 - p)); return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
  const q = p - 0.5, r = q * q; return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
};
const WI = { sku: null, store: null, base: null, growth: null, ev: 0, evDays: 14, target: null, lead: null, review: null, wk: false };
const H = 28; // days ahead
function itemModel(D, rows, A) {
  const P = D.product, start = new Date(D.as_of + "T00:00:00");
  const z = invNorm(A.target), cover = A.lead + A.review, L = Math.max(1, Math.round(A.lead)), R = Math.max(1, Math.round(A.review));
  const out = { f: 0, ss: 0, upto: 0, need: 0, qty: 0, cost: 0, lostBefore: 0, lost: 0, path: Array(H).fill(0), demand: Array(H).fill(0), stores: [],
    outBefore: 0, onHand: 0, onOrder: 0, after: 0, orders: 0, spend: 0, avgStock: 0 };
  for (const st of rows) {
    const m = A.mult, f = st.forecast * m, sig = st.sigma * (1 + Math.max(m - 1, 0) * 0.5);
    const ss = Math.max(0, z * sig * Math.sqrt(cover));
    // expected demand for each day ahead (event, and the weekly pattern if it's on)
    const dem = (d) => f * (d <= A.evDays ? 1 + A.ev : 1) * (A.wk ? D.weekday[(new Date(start.getTime() + d * 864e5).getDay() + 6) % 7] : 1);
    const upTo = (d) => { let x = ss; for (let k = 1; k <= Math.ceil(cover); k++) x += dem(d + k); return x; };
    const caseUp = (q) => q > 0 ? Math.ceil(q / P.case_size) * P.case_size : 0;
    const upto = upTo(0), need = Math.max(0, upto - st.on_hand - st.on_order), qty = caseUp(need);
    const arrive = {}; const add = (d, q) => { if (q > 0) arrive[d] = (arrive[d] || 0) + q; };
    if (st.on_order) add(Math.max(st.arrives_in ?? L, 1), st.on_order);
    add(L, qty);
    let s = st.on_hand, lost = 0, lostB = 0, runout = null, after = null, n = qty ? 1 : 0, spend = qty * P.unit_cost, held = 0;
    for (let d = 1; d <= H; d++) {
      s += arrive[d] || 0; if (d === L) after = s;
      if (d % R === 0) { // the next order, placed by the same rule
        const pipe = Object.entries(arrive).filter(([k]) => +k > d).reduce((a, [, q]) => a + q, 0);
        const q = caseUp(upTo(d) - s - pipe); if (q) { add(d + L, q); if (d + L <= H) { n++; spend += q * P.unit_cost; } }
      }
      const x = dem(d), sold = Math.min(s, x); s -= sold; lost += x - sold; if (d < L) lostB += x - sold;
      if (s <= 1e-6 && runout == null && x > 0) runout = d;
      out.path[d - 1] += s; out.demand[d - 1] += x; held += s;
    }
    out.f += f; out.ss += ss; out.upto += upto; out.need += need; out.qty += qty; out.cost += qty * P.unit_cost;
    out.lostBefore += lostB * P.price; out.lost += lost * P.price; out.onHand += st.on_hand; out.onOrder += st.on_order; out.after += after || 0;
    out.orders += n; out.spend += spend; out.avgStock += held / H * P.unit_cost;
    if (runout != null && runout < L) out.outBefore++;
    out.stores.push({ st, f, ss, qty, runout, lostB: lostB * P.price, lost: lost * P.price });
  }
  out.cover = out.f ? out.after / out.f : null;
  out.hold = out.avgStock * D.planning.holding / 52;
  return out;
}
async function whatifItem(sku) {
  loading("whatif");
  if (sku && sku !== WI.sku) Object.assign(WI, { sku, store: null, base: null, growth: null, ev: 0, target: null, lead: null, review: null });
  const D = await api(`/api/whatif/item${WI.sku ? `?sku=${encodeURIComponent(WI.sku)}` : ""}`);
  WI.sku = D.sku;
  const P = D.product, PL = D.planning;
  if (WI.store == null) WI.store = D.stores[0] ? D.stores[0].code : "";
  const regions = [...new Set(D.stores.map(s => s.region))].sort();
  const rowsFor = (k) => !k ? D.stores : k.startsWith("r:") ? D.stores.filter(s => s.region === k.slice(2)) : D.stores.filter(s => s.code === k);
  const rows = rowsFor(WI.store);
  const one = rows.length === 1 ? rows[0] : null;
  const B0 = rows.reduce((a, s) => a + (s.long || 0), 0), F0 = rows.reduce((a, s) => a + s.forecast, 0);
  const g0 = B0 ? F0 / B0 - 1 : 0, R0 = rows.reduce((a, s) => a + (s.recent || 0), 0);
  const where = one ? `${one.code} ${one.name}` : WI.store ? `all ${WI.store.slice(2)} stores` : `all ${D.stores.length} stores`;
  const assume = () => {
    const base = WI.base ?? B0, growth = WI.growth ?? g0;
    return { base, growth, mult: B0 ? (base / B0) * (1 + growth) / (1 + g0) : 1, ev: WI.ev, evDays: WI.evDays,
      target: WI.target ?? P.service_target, lead: WI.lead ?? P.lead_days, review: WI.review ?? PL.review_days, wk: WI.wk };
  };
  const pitotA = { base: B0, growth: g0, mult: 1, ev: 0, evDays: 14, target: P.service_target, lead: P.lead_days, review: PL.review_days, wk: false };
  const u1 = (v) => num(v, v < 10 ? 1 : 0);
  const dateAt = (d) => { const t = new Date(new Date(D.as_of + "T00:00:00").getTime() + d * 864e5); return t.toLocaleDateString("en-IN", { day: "numeric", month: "short" }); };
  const dayName = (d) => new Date(new Date(D.as_of + "T00:00:00").getTime() + d * 864e5).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
  const hist = {}; D.history.filter(h => rows.some(r => r.code === h.store)).forEach(h => { const x = hist[h.date] || (hist[h.date] = { units: 0, demand: 0, empty: 0 }); x.units += h.units; x.demand += h.demand || 0; if (!h.in_stock) x.empty++; });
  const hd = Object.keys(hist).sort();
  const WD = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], peak = D.weekday.indexOf(Math.max(...D.weekday));

  const results = () => {
    const A = assume(), me = itemModel(D, rows, A), pt = itemModel(D, rows, pitotA);
    const changed = JSON.stringify(A) !== JSON.stringify(pitotA);
    $$("[data-out]").forEach(el => { const k = el.dataset.out; el.textContent = k === "base" ? `${u1(A.base)} a day` : k === "growth" ? spct(A.growth) : k === "ev" ? (A.ev ? `${spct(A.ev)} for ${A.evDays} days` : "none") : k === "target" ? pct(A.target, 1) : k === "lead" ? plural(A.lead, "day") : k === "review" ? `every ${plural(A.review, "day")}` : ""; });
    $$("[data-was]").forEach(el => { const k = el.dataset.was, d = { base: Math.abs(A.base - B0) > 1e-6, growth: Math.abs(A.growth - g0) > 1e-6, target: A.target !== P.service_target, lead: A.lead !== P.lead_days, review: A.review !== PL.review_days, ev: A.ev !== 0 }[k];
      el.hidden = !d; });
    const box = (l, v, s, cls = "") => `<div class="fbx ${cls}"><span>${l}</span><b>${v}</b><small>${s}</small></div>`;
    const labels = [...hd.map(day), ...Array.from({ length: H }, (_, i) => dateAt(i + 1))];
    const nH = hd.length, nul = (n) => Array(n).fill(null);
    const row = (label, a, b, fmt, better) => { const d = b - a, eq = Math.abs(d) < 1e-6, good = better === "up" ? d > 0 : d < 0;
      return `<tr><td>${label}</td><td class="r">${fmt(a)}</td><td class="r b">${fmt(b)}</td><td class="r b ${eq ? "muted" : better ? (good ? "good" : "short") : ""}">${eq ? "same" : (d > 0 ? "+" : "−") + fmt(Math.abs(d))}</td></tr>`; };
    const oo = rows.some(r => r.on_order > 0);
    const runText = (m) => one ? (m.stores[0].runout != null ? `Empty ${dayName(m.stores[0].runout)}` : "Doesn't run out") : `${m.outBefore} of ${rows.length} stores`;
    $("#wres").innerHTML = `
      <div class="card pad"><div class="hd2"><h2>How the forecast is built</h2><span class="kicker">${esc(where)}, units a day</span></div>
        <div class="fchain">
          ${box("Baseline", u1(A.base), `${PL.forecast_days}-day average, empty-shelf days filled in`, A.base !== B0 ? "chg" : "")}<i>×</i>
          ${box("Trend", spct(A.growth), `recent ${PL.recent_days} days ran ${u1(R0)} a day; Pitot weights them ${pct(PL.recent_weight, 0)}`, A.growth !== g0 ? "chg" : "")}<i>${A.ev ? "+" : "="}</i>
          ${A.ev ? `${box("Event", spct(A.ev), `for the next ${A.evDays} days`, "chg")}<i>=</i>` : ""}
          ${box("Forecast", u1(me.f * (A.ev ? 1 + A.ev : 1)), changed ? `Pitot: ${u1(pt.f)} a day` : "what Pitot plans with today", "res")}</div>
        <div class="wkrow"><div class="wkbars" ${tipAttr(["Sales by day of the week", ...WD.map((w, i) => `${w}: ${pct(D.weekday[i], 0)} of an average day`)])}>${D.weekday.map((v, i) => `<span><i style="height:${Math.round(v / Math.max(...D.weekday) * 30)}px" class="${i === peak ? "pk" : ""}"></i>${WD[i].slice(0, 2)}</span>`).join("")}</div>
          <p class="small muted">${WD[peak]}s sell ${spct(D.weekday[peak] - 1)} against an average day. Pitot's forecast is flat across the week; ${A.wk ? "<b>you've turned the weekly pattern on</b>, so the stock line below follows it." : "turn on the weekly pattern on the left to see what it changes."}</p></div></div>
      <div class="card pad"><div class="hd2"><h2>Demand: the last ${Math.round(nH / 7)} weeks and the next 4</h2><span class="kicker">units a day</span></div>
        ${lineChart({ labels, height: 250, xTicks: 8, endLabels: true, yMin: 0,
          series: [{ name: "Sold", values: [...hd.map(d => hist[d].units), ...nul(H)], color: "#AEB6C2", width: 1.5 },
            { name: "Demand", values: [...hd.map(d => hist[d].demand), ...nul(H)], color: "#0B2545", width: 2 },
            { name: "Pitot", values: [...nul(nH - 1), hist[hd[nH - 1]].demand, ...pt.demand], color: "#8A94A6", dash: "5 4", width: 2 },
            ...(changed ? [{ name: "Yours", values: [...nul(nH - 1), hist[hd[nH - 1]].demand, ...me.demand], color: "#D98A0B", width: 2.5 }] : [])],
          marker: { i: nH - 1, label: "Today" }, yfmt: (v) => num(v), tipfmt: (v) => num(v, 1), aria: "Units sold and forecast" })}
        <p class="small muted" style="margin-top:6px">Demand is what would have sold with stock on the shelf: on days the shelf was empty, Pitot fills in the average of nearby days.</p></div>
      <div class="card pad"><div class="hd2"><h2>Stock on the shelf, next 4 weeks</h2><span class="kicker">order today, then every ${plural(Math.round(A.review), "day")}</span></div>
        ${lineChart({ labels: Array.from({ length: H }, (_, i) => dateAt(i + 1)), height: 230, xTicks: 7, yMin: 0,
          series: [{ name: "Pitot's order", values: pt.path, color: "#8A94A6", dash: "5 4", width: 2 }, ...(changed ? [{ name: "Your order", values: me.path, color: "#0B2545", width: 2.5, area: true }] : [{ name: "Stock", values: pt.path, color: "#0B2545", width: 2.5, area: true, endLabel: false }])],
          target: { v: me.ss, label: `Buffer stock, ${num(me.ss)} units` }, marker: { i: Math.max(Math.round(A.lead) - 1, 0), label: "Today's order lands" },
          yfmt: (v) => num(v), tipfmt: (v) => `${num(v)} units`, aria: "Projected stock" })}</div>
      <div class="card scroll"><table class="tbl"><thead><tr><th></th><th class="r">Pitot today</th><th class="r">Your assumptions</th><th class="r">Difference</th></tr></thead><tbody>
        ${row("Forecast, units a day", pt.f, me.f, u1)}
        ${row("Buffer stock, units", pt.ss, me.ss, (v) => num(v))}
        ${row("Stock to hold up to (order-up-to level)", pt.upto, me.upto, (v) => num(v))}
        ${row(`Order today, units (cases of ${P.case_size})`, pt.qty, me.qty, (v) => num(v))}
        ${row("Order today, at cost", pt.cost, me.cost, money)}
        ${row("Sales lost before today's order lands", pt.lostBefore, me.lostBefore, money, "down")}
        ${row("Days of stock once it lands", pt.cover || 0, me.cover || 0, (v) => num(v, 1))}
        ${row("Sales lost over the next 4 weeks", pt.lost, me.lost, money, "down")}
        ${row("Orders landing in the next 4 weeks, at cost", pt.spend, me.spend, money)}
        ${row("Average stock held, at cost", pt.avgStock, me.avgStock, money, "down")}
        ${row("Cost of holding that stock, a week", pt.hold, me.hold, money, "down")}
        <tr><td>${one ? "Shelf goes empty" : "Stores that run out before the order lands"}</td><td class="r">${runText(pt)}</td><td class="r b">${runText(me)}</td><td></td></tr></tbody></table></div>
      ${one ? "" : `<div class="card scroll"><div class="cardhead"><h2>Store by store</h2><span class="kicker">with your assumptions; sales lost before today's order lands</span></div>
        <table class="tbl"><thead><tr><th>Store</th><th class="r">On hand</th>${oo ? `<th class="r">On order</th>` : ""}<th class="r">Forecast a day</th><th class="r">Pitot's order</th><th class="r">Your order</th><th>Runs out</th><th class="r">Sales lost</th></tr></thead><tbody>
        ${me.stores.map((x, i) => `<tr><td class="nowrap"><b>${esc(x.st.code)}</b> <span class="muted">${esc(x.st.name)}</span></td><td class="r">${num(x.st.on_hand)}</td>${oo ? `<td class="r">${x.st.on_order ? num(x.st.on_order) : "–"}</td>` : ""}<td class="r">${u1(x.f)}</td><td class="r">${num(pt.stores[i].qty)}</td><td class="r b">${num(x.qty)}</td>
          <td class="nowrap ${x.runout != null && x.runout < A.lead ? "short b" : "muted"}">${x.runout != null ? dateAt(x.runout) : "–"}</td><td class="r ${x.lostB ? "short" : "muted"}">${x.lostB ? money(x.lostB) : "–"}</td></tr>`).join("")}</tbody></table></div>`}
      <p class="small muted">${changed ? "Your assumptions aren't saved and don't change any plays. To change what Pitot does, edit the play or the ordering rules." : "These are the numbers Pitot planned with this morning. Change an assumption on the left to see what moves."}</p>`;
  };

  const sl = (id, label, outKey, min, max, step, val, help) => `<label class="f"><span class="row">${label}<b style="margin-left:auto;color:var(--navy)" data-out="${outKey}"></b></span>
    <input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${val}"><span class="small muted">${help} <a href="#" data-reset="${outKey}" data-was="${outKey}" hidden>Back to Pitot's</a></span></label>`;
  const A0 = assume();
  shell("whatif", `
    <div class="spread"><div style="flex:1 1 520px"><div class="kicker">For analysts${demoTag()}</div><h1>What-if for one product</h1>
      <p class="lead">See how Pitot arrives at the forecast and the order for <b>${esc(P.name)}</b> at ${esc(where)}, then change any assumption to see what it does to the order and the shelf.</p></div>
      <div class="seg" role="group" aria-label="What-if mode"><button data-mode="rules">Many products: change a rule</button><button class="on">One product</button></div></div>
    <div class="cols" style="align-items:flex-start">
      <aside class="aside" style="flex:1 1 320px;max-width:380px">
        <div class="card pad" style="display:flex;flex-direction:column;gap:14px">
          <div class="small b muted" style="letter-spacing:.05em">1 · WHAT TO LOOK AT</div>
          <label class="f">Product<select id="wsku">${[...new Set(D.products.map(p => p.category))].map(c => `<optgroup label="${esc(c)}">${D.products.filter(p => p.category === c).map(p => `<option value="${esc(p.sku)}" ${p.sku === D.sku ? "selected" : ""}>${esc(p.name)}${p.at_risk > 0 ? ` · ${money(p.at_risk)} at risk` : ""}</option>`).join("")}</optgroup>`).join("")}</select></label>
          <label class="f">Store<select id="wstore"><option value="" ${!WI.store ? "selected" : ""}>All ${D.stores.length} stores</option>${regions.map(r => `<optgroup label="${esc(r)}"><option value="r:${esc(r)}" ${WI.store === "r:" + r ? "selected" : ""}>All ${esc(r)} stores</option>${D.stores.filter(s => s.region === r).sort((a, b) => a.code.localeCompare(b.code)).map(s => `<option value="${s.code}" ${s.code === WI.store ? "selected" : ""}>${s.code} · ${esc(s.name)}${s.at_risk > 0 ? " · at risk" : ""}</option>`).join("")}</optgroup>`).join("")}</select></label>
          <div class="small b muted" style="letter-spacing:.05em;margin-top:6px">2 · DEMAND</div>
          <label class="f"><span class="row">Baseline demand<b style="margin-left:auto;color:var(--navy)" data-out="base"></b></span>
            <span class="row" style="gap:8px"><input type="number" id="wbase" min="0" step="0.1" value="${(+A0.base).toFixed(1)}" style="width:110px"><span class="small muted">units a day across ${plural(rows.length, "store")}</span></span>
            <span class="small muted">Pitot: ${u1(B0)} a day. <a href="#" data-reset="base" data-was="base" hidden>Back to Pitot's</a></span></label>
          ${sl("wgrowth", "Trend on top of the baseline", "growth", -0.5, 1, 0.01, A0.growth, `Pitot: ${spct(g0)}, from the last ${PL.recent_days} days.`)}
          ${sl("wev", "An event or promotion", "ev", 0, 1.5, 0.05, A0.ev, "Extra demand for a few days, then back to normal.")}
          <label class="f">For how long<select id="wevd">${[3, 7, 14, 21, 28].map(d => `<option value="${d}" ${d === WI.evDays ? "selected" : ""}>${d} days</option>`).join("")}</select></label>
          <label class="check"><input type="checkbox" id="wwk" ${WI.wk ? "checked" : ""}> Follow the weekly pattern (${WD[peak]}s are busiest)</label>
          <div class="small b muted" style="letter-spacing:.05em;margin-top:6px">3 · SUPPLY AND RULES</div>
          ${sl("wtarget", "Shelf target", "target", 0.9, 0.995, 0.005, A0.target, `Pitot: ${pct(P.service_target, 0)} for ${{ A: "top sellers", B: "middle products", C: "the long tail" }[P.sales_class] || "this product"}.`)}
          ${sl("wlead", `Delivery time from ${esc(P.supplier)}`, "lead", 1, 21, 1, A0.lead, `Pitot: ${plural(P.lead_days, "day")}, how long it really takes (promised ${P.promised_lead_days}).`)}
          ${sl("wrev", "Order cycle", "review", 1, 14, 1, A0.review, `Pitot: every ${plural(PL.review_days, "day")}.`)}
          <button class="btn" id="wreset">Back to Pitot's numbers</button>
        </div></aside>
      <section class="main" style="display:flex;flex-direction:column;gap:14px">
        <div class="card pad"><div class="row" style="gap:10px;flex-wrap:wrap"><h2 style="margin-right:auto">${esc(P.name)} <span class="muted" style="font-weight:500">at ${esc(where)}</span></h2><a class="btn sm" href="#/products/${esc(P.sku)}">Open the product</a></div>
          <div class="facts6">
            <div><span>Price, cost</span><b>${money(P.price)}, ${money(P.unit_cost)}</b><small>${pct(1 - P.unit_cost / P.price, 0)} margin</small></div>
            <div><span>Supplier</span><b>${esc(P.supplier)}</b><small>cases of ${P.case_size}</small></div>
            <div><span>Delivery time</span><b>${plural(P.lead_days, "day")}</b><small>promised ${P.promised_lead_days}</small></div>
            <div><span>Shelf target</span><b>${pct(P.service_target, 0)}</b><small>${{ A: "top seller", B: "middle", C: "long tail" }[P.sales_class] || ""}</small></div>
            <div><span>On hand</span><b>${num(rows.reduce((a, s) => a + s.on_hand, 0))}</b><small>${one && one.estimated ? "estimated today" : "units this morning"}</small></div>
            <div><span>On order</span><b>${num(rows.reduce((a, s) => a + s.on_order, 0))}</b><small>${one && one.arrives_in != null ? `lands ${dateAt(one.arrives_in)}` : "units"}</small></div></div></div>
        <div id="wres" style="display:flex;flex-direction:column;gap:14px"></div></section></div>`);
  results();
  const live = (id, k, conv = (v) => +v) => { const el = $(id); el.oninput = () => { WI[k] = conv(el.value); results(); }; };
  live("#wgrowth", "growth"); live("#wev", "ev"); live("#wtarget", "target"); live("#wlead", "lead"); live("#wrev", "review");
  $("#wbase").oninput = (e) => { const v = parseFloat(e.target.value); if (!isNaN(v) && v >= 0) { WI.base = v; results(); } };
  $("#wevd").onchange = (e) => { WI.evDays = +e.target.value; results(); };
  $("#wwk").onchange = (e) => { WI.wk = e.target.checked; results(); };
  $("#wsku").onchange = (e) => { location.hash = `#/whatif/${encodeURIComponent(e.target.value)}`; };
  $("#wstore").onchange = (e) => { WI.store = e.target.value; WI.base = null; WI.growth = null; whatifItem(); };
  $("#wreset").onclick = () => { Object.assign(WI, { base: null, growth: null, ev: 0, evDays: 14, target: null, lead: null, review: null, wk: false }); whatifItem(); };
  on("[data-reset]", "click", (e) => { e.preventDefault(); const k = e.currentTarget.dataset.reset; if (k === "ev") WI.ev = 0; else WI[k] = null; whatifItem(); });
  $("[data-mode=rules]").onclick = () => { location.hash = "#/whatif"; };
}
