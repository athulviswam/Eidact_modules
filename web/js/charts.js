// Pitot charts: plain SVG and HTML, no library. Every chart has a hover layer:
// any element with data-tip shows a tooltip ("Title|line|line").
"use strict";

const CH = {
  ink: "#0B2545", comp: "#8A94A6", acc: "#D98A0B", grid: "#EDF0F4", axis: "#CBD2DC", text: "#5B6577",
  short: "#D64545", tight: "#F3A58F", right: "#E3E7EC", extra: "#9DC8F7", lots: "#2370CD", good: "#13853A",
};
const BUCKET_COLORS = [CH.short, CH.tight, CH.right, CH.extra, CH.lots];
let _cid = 0;
const tipAttr = (lines) => `data-tip="${esc([].concat(lines).filter(x => x != null && x !== "").join("|"))}"`;

// ---------- the tooltip ----------
(() => {
  const tip = document.createElement("div"); tip.id = "tip"; tip.setAttribute("role", "tooltip"); document.body.appendChild(tip);
  let cur = null;
  document.addEventListener("mouseover", (e) => {
    const t = e.target.closest && e.target.closest("[data-tip]");
    if (t === cur) return;
    cur = t;
    if (!t) { tip.classList.remove("on"); return; }
    const [h, ...rest] = t.dataset.tip.split("|");
    tip.innerHTML = `<b>${esc(h)}</b>${rest.map(r => `<div>${esc(r)}</div>`).join("")}`;
    tip.classList.add("on");
  });
  document.addEventListener("mousemove", (e) => {
    if (!cur) return;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + 14, y = e.clientY - h - 12;
    if (x + w > innerWidth - 8) x = e.clientX - w - 14;
    if (y < 8) y = e.clientY + 18;
    tip.style.transform = `translate(${x}px,${y}px)`;
  });
  document.addEventListener("scroll", () => { cur = null; tip.classList.remove("on"); }, true);
})();

// ---------- scales ----------
function niceStep(span, n) {
  const raw = span / Math.max(n, 1), mag = 10 ** Math.floor(Math.log10(raw || 1)), f = raw / mag;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * mag;
}
function niceScale(lo, hi, n = 4, fixLo = false, fixHi = false) {
  if (lo === hi) { lo -= Math.abs(lo) * 0.1 || 1; hi += Math.abs(hi) * 0.1 || 1; }
  const step = niceStep(hi - lo, n);
  const a = fixLo ? lo : Math.floor(lo / step) * step, b = fixHi ? hi : Math.ceil(hi / step) * step;
  const ticks = []; for (let v = a; v <= b + step * 1e-6; v += step) ticks.push(+v.toFixed(10));
  return { lo: a, hi: b, ticks };
}
const xLabelIdx = (n, max = 8) => {
  if (n <= max) return [...Array(n).keys()];
  const step = Math.ceil((n - 1) / (max - 1)), out = [];
  for (let i = 0; i < n; i += step) out.push(i);
  if (out[out.length - 1] !== n - 1) { if (n - 1 - out[out.length - 1] < step * 0.6) out[out.length - 1] = n - 1; else out.push(n - 1); }
  return out;
};
const f1 = (v) => (+v).toFixed(1);

// ---------- line chart ----------
// series: [{name, values, color, dash, area, width}] · band: [{lo,hi}] · target: {v,label} · marker: {i,label}
// shade: {from,to,label} (x index range, e.g. "shelves empty") · callout: {i, s (series index), text}
function lineChart(o) {
  const W = o.width || 720, H = o.height || 240, T = 18, B = 30, L = 50;
  const named = o.series.filter(s => s.name && s.endLabel !== false);
  const R = named.length && o.endLabels !== false ? 112 : 18;
  const n = o.labels.length, yfmt = o.yfmt || ((v) => num(v)), tfmt = o.tipfmt || yfmt;
  const vals = o.series.flatMap(s => s.values.filter(v => v != null))
    .concat(o.band ? o.band.flatMap(b => [b.lo, b.hi]).filter(v => v != null) : [])
    .concat(o.target ? [o.target.v] : []);
  let lo = o.yMin ?? Math.min(...vals), hi = o.yMax ?? Math.max(...vals);
  if (o.yMin == null) lo -= (hi - lo) * 0.12;
  const sc = niceScale(lo, hi, o.ticks || 4, o.yMin != null, o.yMax != null);
  const x = (i) => L + (n <= 1 ? (W - L - R) / 2 : i * (W - L - R) / (n - 1));
  const y = (v) => T + (H - T - B) * (1 - (v - sc.lo) / (sc.hi - sc.lo));
  const id = `c${++_cid}`;
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(o.aria || "Chart")}"><defs>`;
  o.series.forEach((se, k) => { if (se.area) s += `<linearGradient id="${id}g${k}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${se.color}" stop-opacity=".20"/><stop offset="1" stop-color="${se.color}" stop-opacity="0"/></linearGradient>`; });
  s += `</defs>`;
  if (o.shade) {
    const a = x(o.shade.from), b = x(o.shade.to);
    s += `<rect x="${f1(a)}" y="${T}" width="${f1(Math.max(b - a, 2))}" height="${H - T - B}" fill="${o.shade.color || "#FDECEC"}"/>`;
    if (o.shade.label) s += `<text x="${f1((a + b) / 2)}" y="${H - B - 10}" text-anchor="middle" class="ann" style="fill:${o.shade.ink || "#B42318"}">${esc(o.shade.label)}</text>`;
  }
  sc.ticks.forEach((t, k) => {
    s += `<line x1="${L}" x2="${W - R}" y1="${f1(y(t))}" y2="${f1(y(t))}" stroke="${k === 0 ? CH.axis : CH.grid}"/>`;
    s += `<text x="${L - 10}" y="${f1(y(t) + 4)}" text-anchor="end">${esc(yfmt(t))}</text>`;
  });
  xLabelIdx(n, o.xTicks || 8).forEach(i => {
    const anchor = n > 1 && i === 0 ? "start" : n > 1 && i === n - 1 ? "end" : "middle";
    s += `<text x="${f1(x(i) + (anchor === "start" ? -4 : anchor === "end" ? 4 : 0))}" y="${H - 9}" text-anchor="${anchor}">${esc(o.labels[i])}</text>`;
  });
  if (o.band) {
    const up = o.band.map((b, i) => b.hi == null ? null : `${f1(x(i))},${f1(y(b.hi))}`).filter(Boolean);
    const dn = o.band.map((b, i) => b.lo == null ? null : `${f1(x(i))},${f1(y(b.lo))}`).filter(Boolean).reverse();
    if (up.length) s += `<path d="M${up.join("L")}L${dn.join("L")}Z" fill="${o.bandColor || CH.acc}" opacity=".14"/>`;
  }
  if (o.target) {
    const ty = f1(y(o.target.v));
    s += `<line x1="${L}" x2="${W - R}" y1="${ty}" y2="${ty}" stroke="${CH.good}" stroke-width="1.5" stroke-dasharray="2 4" stroke-linecap="round"/>`;
    s += `<text x="${L + 6}" y="${ty - 6}" class="ann" style="fill:${CH.good}">${esc(o.target.label || "Target " + yfmt(o.target.v))}</text>`;
  }
  if (o.marker) {
    const mx = f1(x(o.marker.i));
    s += `<line x1="${mx}" x2="${mx}" y1="${T}" y2="${H - B}" stroke="${CH.axis}" stroke-dasharray="3 3"/>`;
    if (o.marker.label) s += `<text x="${+mx + 6}" y="${T + 11}" class="ann">${esc(o.marker.label)}</text>`;
  }
  const segs = (vals) => { const out = []; let cur = []; vals.forEach((v, i) => { if (v == null) { if (cur.length) out.push(cur); cur = []; } else cur.push([x(i), y(v)]); }); if (cur.length) out.push(cur); return out; };
  o.series.forEach((se, k) => {
    segs(se.values).forEach(sg => {
      const d = sg.map(p => `${f1(p[0])},${f1(p[1])}`).join("L");
      if (se.area && sg.length > 1) s += `<path d="M${f1(sg[0][0])},${f1(y(sc.lo))}L${d}L${f1(sg[sg.length - 1][0])},${f1(y(sc.lo))}Z" fill="url(#${id}g${k})"/>`;
      s += `<path d="M${d}" fill="none" stroke="${se.color}" stroke-width="${se.width || 2}" ${se.dash ? `stroke-dasharray="${se.dash}"` : ""} stroke-linejoin="round" stroke-linecap="round"/>`;
    });
  });
  // last-point dots and direct labels
  const ends = [];
  o.series.forEach(se => {
    let i = se.values.length - 1; while (i >= 0 && se.values[i] == null) i--;
    if (i < 0) return;
    if (!se.dash) s += `<circle cx="${f1(x(i))}" cy="${f1(y(se.values[i]))}" r="4" fill="${se.color}" stroke="#fff" stroke-width="2"/>`;
    if (se.name && se.endLabel !== false && R > 20) ends.push({ y: y(se.values[i]), x: x(i), se, v: se.values[i] });
  });
  ends.sort((a, b) => a.y - b.y);
  for (let k = 1; k < ends.length; k++) if (ends[k].y - ends[k - 1].y < 30) ends[k].y = ends[k - 1].y + 30;
  ends.forEach(e => {
    const ex = W - R + 10;
    s += `<text x="${ex}" y="${f1(e.y - 2)}" class="endv">${esc(tfmt(e.v))}</text><text x="${ex}" y="${f1(e.y + 12)}" class="endn">${esc(e.se.name)}</text>`;
  });
  if (o.callout) {
    const se = o.series[o.callout.s || 0], v = se.values[o.callout.i];
    if (v != null) {
      const cx = x(o.callout.i), cy = y(v), right = cx > (L + W - R) / 2;
      s += `<circle cx="${f1(cx)}" cy="${f1(cy)}" r="5" fill="none" stroke="${se.color}" stroke-width="1.5"/>`;
      s += `<text x="${f1(right ? cx - 11 : cx + 11)}" y="${f1(cy + 4)}" text-anchor="${right ? "end" : "start"}" class="ann">${esc(o.callout.text)}</text>`;
    }
  }
  // hover columns: crosshair and every series' value
  const colW = n > 1 ? (W - L - R) / (n - 1) : W - L - R;
  for (let i = 0; i < n; i++) {
    const lines = o.series.filter(se => se.name && se.values[i] != null).map(se => `${se.name}: ${tfmt(se.values[i])}`);
    if (o.band && o.band[i] && o.band[i].hi != null) lines.push(`Likely range: ${tfmt(o.band[i].lo)} – ${tfmt(o.band[i].hi)}`);
    if (!lines.length) continue;
    s += `<g class="hx"><line class="guide" x1="${f1(x(i))}" x2="${f1(x(i))}" y1="${T}" y2="${H - B}"/>`;
    o.series.forEach(se => { if (se.values[i] != null) s += `<circle class="hd" cx="${f1(x(i))}" cy="${f1(y(se.values[i]))}" r="4.5" fill="${se.color}" stroke="#fff" stroke-width="2"/>`; });
    s += `<rect x="${f1(x(i) - colW / 2)}" y="${T}" width="${f1(colW)}" height="${H - T - B}" fill="transparent" ${tipAttr([o.tipLabels ? o.tipLabels[i] : o.labels[i], ...lines])}/></g>`;
  }
  return s + "</svg>";
}

// ---------- vertical bars ----------
// values · labels · color (string or (v,i)=>color) · ref: {at (fractional index), label} · tip: (i)=>[lines]
function columns(o) {
  const W = o.width || 720, H = o.height || 200, T = 22, B = 28, L = o.yAxis === false ? 8 : 44, R = 8;
  const n = o.values.length, max = Math.max(...o.values, 1e-9);
  const sc = niceScale(0, max, 3, true);
  const yfmt = o.yfmt || ((v) => num(v));
  const bw = (W - L - R) / n, gap = Math.min(Math.max(bw * 0.22, 2), 14);
  const y = (v) => T + (H - T - B) * (1 - v / sc.hi);
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(o.aria || "Bar chart")}">`;
  if (o.yAxis !== false) sc.ticks.forEach((t, k) => { s += `<line x1="${L}" x2="${W - R}" y1="${f1(y(t))}" y2="${f1(y(t))}" stroke="${k === 0 ? CH.axis : CH.grid}"/><text x="${L - 8}" y="${f1(y(t) + 4)}" text-anchor="end">${esc(yfmt(t))}</text>`; });
  else s += `<line x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}" stroke="${CH.axis}"/>`;
  const top = o.values.indexOf(max);
  o.values.forEach((v, i) => {
    const x0 = L + i * bw + gap / 2, w = bw - gap, y0 = y(v), h = H - B - y0;
    const c = typeof o.color === "function" ? o.color(v, i) : (o.color || CH.ink);
    const r = Math.min(4, w / 2, h);
    if (v > 0) s += `<path d="M${f1(x0)},${f1(H - B)}V${f1(y0 + r)}Q${f1(x0)},${f1(y0)} ${f1(x0 + r)},${f1(y0)}H${f1(x0 + w - r)}Q${f1(x0 + w)},${f1(y0)} ${f1(x0 + w)},${f1(y0 + r)}V${f1(H - B)}Z" fill="${c}"/>`;
    else s += `<rect x="${f1(x0)}" y="${H - B - 2}" width="${f1(w)}" height="2" rx="1" fill="${CH.right}"/>`;
    if ((o.valueLabels === "all" && v > 0) || (o.valueLabels === "max" && i === top)) s += `<text x="${f1(x0 + w / 2)}" y="${f1(y0 - 6)}" text-anchor="middle" class="endv" style="font-size:11px">${esc(yfmt(v))}</text>`;
    if (o.labels && (n <= 16 || i % Math.ceil(n / 12) === 0)) s += `<text x="${f1(x0 + w / 2)}" y="${H - 9}" text-anchor="middle">${esc(o.labels[i])}</text>`;
    s += `<rect x="${f1(L + i * bw)}" y="${T}" width="${f1(bw)}" height="${H - T - B}" fill="transparent" ${tipAttr(o.tip ? o.tip(i) : [o.labels ? o.labels[i] : "", yfmt(v)])}/>`;
  });
  if (o.ref) {
    const rx = f1(L + o.ref.at * bw);
    s += `<line x1="${rx}" x2="${rx}" y1="${T - 6}" y2="${H - B}" stroke="${CH.ink}" stroke-width="1.5" stroke-dasharray="3 3"/><text x="${+rx + 6}" y="${T + 4}" class="ann" style="fill:${CH.ink}">${esc(o.ref.label)}</text>`;
  }
  return s + "</svg>";
}

// ---------- ranked horizontal bars (HTML) ----------
// rows: {l, v, c, sub, ref (comparison value), refLabel, tip, href} · fmt for values · opts: {max, refName}
function hbars(rows, fmt, opts = {}) {
  const max = opts.max || Math.max(...rows.flatMap(r => [Math.abs(r.v) || 0, Math.abs(r.ref) || 0]), 1e-9);
  return `<div class="hbars">${rows.map(r => `<div class="hbar" ${tipAttr(r.tip || [r.l, fmt(r.v), r.ref != null ? `${opts.refName || "Compared with"}: ${fmt(r.ref)}` : null])} ${r.href ? `data-href="${esc(r.href)}" style="cursor:pointer"` : ""}>
    <span class="l"><span>${esc(r.l)}</span>${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</span>
    <span class="bar"><i style="width:${Math.max(1.5, Math.abs(r.v) / max * 100)}%;${r.c ? `background:${r.c}` : ""}"></i>${r.ref != null ? `<em style="left:${Math.min(Math.abs(r.ref) / max * 100, 100)}%"></em>` : ""}</span>
    <span class="v">${esc(fmt(r.v))}</span></div>`).join("")}</div>`;
}

// ---------- sparkline ----------
function spark(values, o = {}) {
  const W = o.w || 120, H = o.h || 36, P = 4, v = values.filter(x => x != null);
  if (v.length < 2) return "";
  let lo = Math.min(...v), hi = Math.max(...v); if (lo === hi) { lo -= 1; hi += 1; }
  const x = (i) => P + i * (W - 2 * P) / (values.length - 1), y = (t) => P + (H - 2 * P) * (1 - (t - lo) / (hi - lo));
  const pts = values.map((t, i) => t == null ? null : [x(i), y(t)]).filter(Boolean);
  const d = pts.map(p => `${f1(p[0])},${f1(p[1])}`).join("L"), c = o.color || CH.ink, id = `s${++_cid}`;
  const last = pts[pts.length - 1];
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true" preserveAspectRatio="none">
    <defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity=".18"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></linearGradient></defs>
    <path d="M${f1(pts[0][0])},${H}L${d}L${f1(last[0])},${H}Z" fill="url(#${id})"/><path d="M${d}" fill="none" stroke="${c}" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>
    <circle cx="${f1(last[0])}" cy="${f1(last[1])}" r="2.6" fill="${c}"/></svg>`;
}

// ---------- 100% stacked bar ----------
// segs: [{v, c, label, tip}]
function stackBar(segs, o = {}) {
  const tot = segs.reduce((s, x) => s + (x.v || 0), 0) || 1;
  return `<div class="stack" style="height:${o.h || 12}px">${segs.filter(x => x.v > 0).map(x => `<i style="flex:${x.v / tot};background:${x.c}" ${tipAttr(x.tip || [x.label, o.fmt ? o.fmt(x.v) : num(x.v)])}></i>`).join("")}</div>`;
}

// ---------- ring gauge ----------
function ring(frac, o = {}) {
  const S = o.size || 72, sw = o.stroke || 8, r = (S - sw) / 2, C = 2 * Math.PI * r, f = Math.max(0, Math.min(1, frac || 0));
  return `<svg class="ring" width="${S}" height="${S}" viewBox="0 0 ${S} ${S}" role="img" aria-label="${esc(o.aria || pct(f, 0))}">
    <circle cx="${S / 2}" cy="${S / 2}" r="${r}" fill="none" stroke="${o.track || "#EDF0F4"}" stroke-width="${sw}"/>
    <circle cx="${S / 2}" cy="${S / 2}" r="${r}" fill="none" stroke="${o.color || CH.ink}" stroke-width="${sw}" stroke-linecap="round" stroke-dasharray="${f1(C * f)} ${f1(C)}" transform="rotate(-90 ${S / 2} ${S / 2})"/>
    ${o.label != null ? `<text x="50%" y="${o.sub ? "43%" : "50%"}" text-anchor="middle" dominant-baseline="central" class="ringv" style="font-size:${o.fs || S * 0.24}px">${esc(o.label)}</text>` : ""}
    ${o.sub ? `<text x="50%" y="70%" text-anchor="middle" class="rings">${esc(o.sub)}</text>` : ""}</svg>`;
}

// ---------- tiles ----------
// {l, v, s, cls, icon, spark (values), sparkColor, delta: {text, good}, extra (html)}
function tile(t) {
  return `<div class="tile">
    <div class="th">${t.icon ? `<span class="ti" style="${t.iconBg ? `background:${t.iconBg};color:${t.iconInk}` : ""}">${icon(t.icon, 15)}</span>` : ""}<span class="l">${esc(t.l)}${t.help ? helpDot(t.help) : ""}</span>
      ${t.delta ? `<span class="delta ${t.delta.good === true ? "up" : t.delta.good === false ? "down" : ""}">${esc(t.delta.text)}</span>` : ""}</div>
    <div class="tv"><div class="v ${t.cls || ""}">${t.v}</div>${t.spark ? `<div class="tsp">${spark(t.spark, { color: t.sparkColor })}</div>` : ""}</div>
    ${t.s ? `<div class="s">${t.s}</div>` : ""}${t.extra || ""}</div>`;
}

const legendRow = (items) => `<div class="legend">${items.map(([c, l, dash]) => `<span>${dash === "line" || dash === true
  ? `<svg width="18" height="8" aria-hidden="true"><line x1="1" x2="17" y1="4" y2="4" stroke="${c}" stroke-width="2" ${dash === true ? `stroke-dasharray="4 3"` : ""} stroke-linecap="round"/></svg>`
  : `<i style="background:${c}"></i>`}${esc(l)}</span>`).join("")}</div>`;
