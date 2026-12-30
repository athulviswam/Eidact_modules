// What every screen shares: the top bar (how fresh the data is, quick find, help),
// the quick-find palette (⌘K), the help panel, and plain-language meanings of terms.
"use strict";

const GLOSSARY = {
  play: ["Play", "One decision Pitot has prepared: an order, a move between stores, a discount, or a question. You approve, change, send up or reject it."],
  shelves: ["Shelves stocked", "Share of store × product lines that had stock at the end of the day. 98% means 2 in every 100 shelves were empty."],
  at_risk: ["Sales at risk", "Sales the stores will likely miss because a shelf runs empty before the next delivery can land."],
  protects: ["Protects", "Sales this play keeps on the shelf that would otherwise be lost, over the time until the next order."],
  excess: ["Extra stock", "Stock beyond 45 days of sales: cash that's tied up and could be moved or cleared."],
  routine: ["Routine reorder", "Small, normal reorders from reliable suppliers. Pitot sends these by itself, within the rules your team set."],
  limit: ["Approval limit", "The most one person can approve in a single play. Bigger plays go to someone with a higher limit, with a note."],
  days: ["Days of stock", "How long the stock on the shelf lasts at the expected rate of sale."],
  empty_now: ["Shelves empty now", "Store × product lines in this play with less than a day of stock left."],
  score: ["Data score", "100 minus points for each file problem and each store that didn't send its stock today. Above 90 is healthy."],
};
const helpDot = (k) => GLOSSARY[k] ? `<span class="hdot" tabindex="0" ${tipAttr(GLOSSARY[k])} aria-label="${esc(GLOSSARY[k][1])}">i</span>` : "";

// ---------- top bar ----------
let FRESH = null, _freshP = null;
function loadFresh() {
  if (FRESH || _freshP || !ME || !can("view_data_health")) return _freshP;
  _freshP = api("/api/data-health/summary").then(d => { FRESH = d; paintFresh(); }).catch(() => {});
  return _freshP;
}
function freshText() {
  const built = ME.built_at ? new Date(ME.built_at) : null, today = new Date();
  const b = !built ? "not built yet" : built.toDateString() === today.toDateString()
    ? `built ${built.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })} today` : `built ${when(ME.built_at)}`;
  const parts = [`Data of ${new Date(String(ME.as_of).slice(0, 10) + "T00:00:00").toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}`, b];
  let state = "ok";
  if (FRESH && APP !== "pitot") { /* Crew reads bills, staff and leave; stock files don't matter here */ }
  else if (FRESH) {
    if (FRESH.stock_today < FRESH.stores) { parts.push(`${FRESH.stock_today} of ${FRESH.stores} stores sent stock`); state = "warn"; }
    else parts.push(`all ${FRESH.stores} stores sent stock`);
    if (FRESH.need_you) { parts.push(plural(FRESH.need_you, "file problem")); state = "warn"; }
  }
  if (ME.building) { parts.push("rebuilding now"); state = "busy"; }
  return { text: parts.join(" · "), state };
}
function paintFresh() {
  const el = document.getElementById("fresh"); if (!el) return;
  const f = freshText();
  el.className = `fresh ${f.state}`;
  el.innerHTML = `<i></i><span>${esc(f.text)}</span>${FRESH && APP === "pitot" ? `<b>${FRESH.score}/100</b>` : ""}`;
  el.setAttribute("data-tip", ["How fresh is this?", f.text, FRESH && APP === "pitot" ? `Data score ${FRESH.score} of 100` : "", APP === "pitot" && can("view_data_health") ? "Click for data health" : ""].filter(Boolean).join("|"));
}
function topbar() {
  const mac = /Mac|iPhone|iPad/.test(navigator.platform);
  if (APP !== "pitot") return `<header class="topbar"><a id="fresh" class="fresh" href="${can("upload_data") ? "#/data" : "javascript:void 0"}"><i></i><span>${esc(freshText().text)}</span></a></header>`;
  return `<header class="topbar">
    <a id="fresh" class="fresh" href="${can("view_data_health") ? "#/health" : "javascript:void 0"}"><i></i><span>${esc(freshText().text)}</span></a>
    <button class="find" id="findbtn" type="button">${icon("search", 16)}<span>Find a product, store or play, or ask Eido</span><kbd>${mac ? "⌘" : "Ctrl"} K</kbd></button>
    <button class="iconbtn" id="helpbtn" type="button" aria-label="Help: how Pitot works" ${tipAttr(["Help", "How Pitot works, what the terms mean, shortcuts"])}>?</button>
  </header>`;
}
function wireTopbar() {
  paintFresh(); loadFresh();
  const f = document.getElementById("findbtn"); if (f) f.onclick = openFind;
  const h = document.getElementById("helpbtn"); if (h) h.onclick = openHelp;
}

// ---------- quick find ----------
let FIND_CACHE = null;
async function findItems() {
  if (FIND_CACHE) return FIND_CACHE;
  const { main, analyst, admin } = navFor();
  const items = [...main, ...analyst, ...admin].map(([k, label, ic]) => ({ type: "Screen", label, sub: "", href: `#/${k}`, ic }));
  const [prods, plays, net] = await Promise.all([
    can("explore") ? api("/api/products").catch(() => null) : null,
    api("/api/plays?view=today").catch(() => []),
    can("view_network") ? api("/api/network").catch(() => null) : null,
  ]);
  ((net && net.regions) || []).forEach(r => (r.squares || []).forEach(q => items.push({ type: "Store", label: q.store, sub: `${r.name}${q.at_risk ? ` · ${money(q.at_risk)} at risk` : ""}`, href: "#/network", ic: "store" })));
  (plays || []).forEach(p => items.push({ type: KIND[p.kind] || "Play", label: p.title, sub: `${STATUS[p.status] || p.status}${p.value ? ` · ${money(p.value)}` : ""}`, href: `#/play/${p.play_id}`, ic: KIND_ICON[p.kind] || "orders" }));
  ((prods && prods.products) || []).forEach(p => items.push({ type: "Product", label: p.name || p.product_name, sub: [p.sku, p.category, p.supplier].filter(Boolean).join(" · "), href: `#/products/${p.sku}`, ic: "products" }));
  return (FIND_CACHE = items);
}
function openFind() {
  if (document.getElementById("palette")) return;
  const wrap = document.createElement("div");
  wrap.id = "palette"; wrap.className = "overlay";
  wrap.innerHTML = `<div class="palette" role="dialog" aria-label="Quick find"><div class="pin">${icon("search", 18, "#5B6577")}<input id="pq" placeholder="Type a product, store, supplier or screen" autocomplete="off"><kbd>esc</kbd></div><div class="plist" id="plist"><div class="pempty">Loading…</div></div>
    <div class="pfoot"><span><kbd>↑</kbd><kbd>↓</kbd> to move</span><span><kbd>↵</kbd> to open</span><span>Questions go to Eido</span></div></div>`;
  document.body.appendChild(wrap);
  const input = wrap.querySelector("#pq"), list = wrap.querySelector("#plist");
  let sel = 0, shown = [];
  const close = () => { wrap.remove(); document.removeEventListener("keydown", keys, true); };
  const go = (it) => { close(); if (it.eido) { sessionStorage.setItem("eidoQ", it.q); location.hash = "#/eido"; if (location.hash === "#/eido") render(); } else location.hash = it.href; };
  const paint = async () => {
    const all = await findItems(), q = input.value.trim().toLowerCase();
    const words = q.split(/\s+/).filter(Boolean);
    shown = (words.length ? all.filter(it => words.every(w => `${it.label} ${it.sub} ${it.type}`.toLowerCase().includes(w))) : all.filter(it => it.type === "Screen" || /Restock|Move|question/i.test(it.type))).slice(0, 9);
    if (q && can("explore")) shown.push({ eido: true, q: input.value.trim(), type: "Ask Eido", label: `“${input.value.trim()}”`, sub: "Eido answers from your data and shows how it got there", ic: "eido" });
    sel = Math.min(sel, Math.max(shown.length - 1, 0));
    list.innerHTML = shown.length ? shown.map((it, i) => `<button class="pitem ${i === sel ? "on" : ""}" data-i="${i}"><span class="pic">${icon(it.ic, 16)}</span><span class="pl"><b>${esc(it.label)}</b>${it.sub ? `<small>${esc(it.sub)}</small>` : ""}</span><span class="pt">${esc(it.type)}</span></button>`).join("")
      : `<div class="pempty">Nothing matches. Try a product name, a store, or a supplier.</div>`;
    list.querySelectorAll(".pitem").forEach(b => b.onclick = () => go(shown[+b.dataset.i]));
  };
  const keys = (e) => {
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); sel = (sel + (e.key === "ArrowDown" ? 1 : -1) + shown.length) % Math.max(shown.length, 1); paint(); }
    else if (e.key === "Enter" && shown[sel]) { e.preventDefault(); go(shown[sel]); }
  };
  document.addEventListener("keydown", keys, true);
  wrap.addEventListener("mousedown", (e) => { if (e.target === wrap) close(); });
  input.addEventListener("input", () => { sel = 0; paint(); });
  input.focus(); paint();
}

// ---------- help panel ----------
const YOUR_DAY = {
  planner: ["Open Today. The list is grouped by what you do with each play.", "Approve the ones inside your limit, in one go if they look right.", "Send the big ones to a manager with a one-line note.", "Answer Pitot's quick questions; each takes a tap."],
  manager: ["Open Approvals. Plays over a planner's limit wait here with the planner's note.", "Tick the ones that look right and approve them together.", "Approve less, or send back with a reason the planner sees.", "Check Results weekly to see what your team's decisions achieved."],
  analyst: ["Use What-if to test a change before anyone commits to it.", "Check Forecast review before changing how Pitot forecasts.", "Suppliers shows who delivers late; Pitot adds buffer for them.", "Ask Eido for anything else; it shows how it got each answer."],
  viewer: ["Results shows what Pitot's decisions achieved.", "Network shows where stock is short or stuck today.", "You can look at everything; you can't change anything."],
  admin: ["Files and builds: upload the nightly files, or check they arrived.", "Team: add people, set their role and approval limit.", "Data health: problems Pitot found in the files, and what it did about each."],
};
function openHelp() {
  if (document.getElementById("helpdrawer")) return;
  const wrap = document.createElement("div");
  wrap.id = "helpdrawer"; wrap.className = "overlay right";
  const steps = YOUR_DAY[ME.role] || YOUR_DAY.planner;
  wrap.innerHTML = `<aside class="drawer" role="dialog" aria-label="Help">
    <div class="spread"><h2>How Pitot works</h2><button class="iconbtn" id="hclose" aria-label="Close">✕</button></div>
    <ol class="how"><li><b>Every night</b> Pitot reads your sales, stock, supplier and delivery files.</li><li><b>It finds</b> where shelves will run empty and where cash is stuck.</li><li><b>It prepares plays</b>: move first, then order, then discount. Small routine reorders go out by themselves.</li><li><b>People decide</b> the rest, within their limits. Every decision is logged.</li></ol>
    <h3>Your day as ${esc(ME.role_label.toLowerCase())}</h3><ol class="how small">${steps.map(s => `<li>${esc(s)}</li>`).join("")}</ol>
    <h3>What the words mean</h3><dl class="gloss">${Object.values(GLOSSARY).map(([t, d]) => `<dt>${esc(t)}</dt><dd>${esc(d)}</dd>`).join("")}</dl>
    <h3>Shortcuts</h3><div class="keys"><span><kbd>⌘</kbd><kbd>K</kbd> find anything</span><span><kbd>?</kbd> this help</span><span><kbd>J</kbd><kbd>K</kbd> move down and up the list</span><span><kbd>A</kbd> approve the selected play</span><span><kbd>↵</kbd> open it</span></div></aside>`;
  document.body.appendChild(wrap);
  const close = () => { wrap.remove(); document.removeEventListener("keydown", esck, true); };
  const esck = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", esck, true);
  wrap.addEventListener("mousedown", (e) => { if (e.target === wrap) close(); });
  wrap.querySelector("#hclose").onclick = close;
}

// global keys: ⌘K / Ctrl K anywhere, "?" outside text fields
document.addEventListener("keydown", (e) => {
  if (!ME || ME.role === "store_manager") return;
  const typing = /INPUT|TEXTAREA|SELECT/.test((e.target.tagName || "")) || e.target.isContentEditable;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openFind(); }
  else if (!typing && e.key === "?" && !document.querySelector(".overlay")) { e.preventDefault(); openHelp(); }
});
