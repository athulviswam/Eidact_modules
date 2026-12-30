"""The data behind each designed screen: Today, Network, Products, Orders,
Results, What-if, Forecast review, Suppliers, Promotions, Data health, Rules,
and the store manager's day. Every number comes from the client's own data;
where a screen needs history Pitot doesn't have yet, it says so.
"""
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel

from . import auth, insights, workflow
from .db import analytics, rows
from .pg import one, q, tx

router = APIRouter(prefix="/api")


def user_dep(req: HttpRequest):
    from .api import current_user, user_any
    return current_user(user_any(req))


def _need(u, perm):
    if not u.has(perm):
        raise HTTPException(403, "Your role can't see this")


def _analyst(u):
    if u.role == "store_manager":
        raise HTTPException(403, "Store managers see their store's page instead")
    _need(u, "view_network")


def _cfg(u):
    with tx() as c:
        return workflow.tenant_settings(c, u.tenant_id)


def _f(v, d=1):
    if v is None:
        return None
    try:
        if isinstance(v, float) and np.isnan(v):
            return None
    except Exception:
        pass
    return round(float(v), d)


def _plays(u, kinds=None, statuses=None):
    with tx() as c:
        d = one(c, "SELECT max(as_of) AS d FROM play WHERE tenant_id = %s", [u.tenant_id])["d"]
        sql = "SELECT * FROM play WHERE tenant_id = %s AND as_of = %s"
        args = [u.tenant_id, d]
        if kinds:
            sql += " AND kind = ANY(%s)"
            args.append(list(kinds))
        if statuses:
            sql += " AND status = ANY(%s)"
            args.append(list(statuses))
        return d, q(c, sql + " ORDER BY rank", args)


def _bucket(ratio):
    """Stock against what the store needs until its next order lands
    (delivery time + order cycle): short, tight, about right, extra, lots extra."""
    if ratio is None or np.isnan(ratio):
        return 2
    return 0 if ratio < 0.45 else 1 if ratio < 0.6 else 2 if ratio <= 1.2 else 3 if ratio <= 2 else 4


# --- Today ------------------------------------------------------------------------
def _filter_options(pos):
    """What the Today filters can pick from: departments with their categories,
    products, and regions with their stores."""
    prod = pos[["sku_code", "product_name", "category", "department"]].drop_duplicates("sku_code").sort_values("product_name")
    st = pos[["store_code", "store_name", "region"]].drop_duplicates("store_code").sort_values("store_code")
    deps = prod.groupby("department")["category"].apply(lambda c: sorted(set(c))).to_dict()
    return dict(departments=[dict(name=k, categories=v) for k, v in sorted(deps.items())],
                products=[dict(sku=r.sku_code, name=r.product_name, category=r.category, department=r.department) for r in prod.itertuples()],
                regions=[dict(name=r, stores=[dict(code=x.store_code, name=x.store_name) for x in g.itertuples()])
                         for r, g in st.groupby("region")])


def _scoped(pos, department=None, category=None, sku=None, region=None, store=None):
    sel = pd.Series(True, index=pos.index)
    for col, v in (("department", department), ("category", category), ("sku_code", sku), ("region", region), ("store_code", store)):
        if v:
            sel &= pos[col] == v
    return pos[sel]


def _play_scope(tenant_id, plays, skus, stores, region_of):
    """For each play, how many of its lines (and how much of what it protects)
    fall inside the chosen products and stores."""
    ids = [p["play_id"] for p in plays]
    if not ids:
        return {}
    with tx() as c:
        lines = q(c, """SELECT play_id, sku_code, from_store, to_store, value, protects FROM play_line
                        WHERE tenant_id = %s AND play_id = ANY(%s) AND NOT excluded""", [tenant_id, ids])
    out = {i: dict(lines=0, lines_in=0, protects_in=0.0, value_in=0.0) for i in ids}
    for ln in lines:
        o = out[ln["play_id"]]
        o["lines"] += 1
        if ln["sku_code"] in skus and (ln["to_store"] in stores or ln["from_store"] in stores):
            o["lines_in"] += 1
            o["protects_in"] += float(ln["protects"] or 0)
            o["value_in"] += float(ln["value"] or 0)
    for p in plays:                                   # questions have no lines: a product in a region
        if p["kind"] == "question":
            hit = p["sku_code"] in skus and any(region_of.get(st) == p["region"] for st in stores)
            out[p["play_id"]] = dict(lines=0, lines_in=int(hit), protects_in=0.0, value_in=0.0)
    return out


@router.get("/today")
def today(department: str | None = None, category: str | None = None, sku: str | None = None,
          region: str | None = None, store: str | None = None, u=Depends(user_dep)):
    _analyst(u)
    from .api import clean
    pos_all = insights.positions(u.tenant_slug)
    picked = dict(department=department, category=category, sku=sku, region=region, store=store)
    active = any(picked.values())
    pos = _scoped(pos_all, **picked) if active else pos_all
    skus, stores = set(pos["sku_code"]), set(pos["store_code"])
    region_of = dict(zip(pos_all["store_code"], pos_all["region"]))
    sh = insights.shelves(u.tenant_slug)
    if active:
        sh = sh[sh["sku_code"].isin(skus) & sh["store_code"].isin(stores)]
    d, ps = _plays(u)
    with tx() as c:
        mine = q(c, """SELECT play_id, title, value, escalated_name, updated_at FROM play
                       WHERE tenant_id = %s AND status = 'escalated' ORDER BY updated_at""", [u.tenant_id])
        week = one(c, """SELECT count(*) FILTER (WHERE status = 'approved') AS approved,
                                coalesce(sum(protects) FILTER (WHERE status = 'approved'), 0) AS protected,
                                coalesce(sum(coalesce(approved_value, value)) FILTER (WHERE status = 'approved' AND kind IN ('move', 'clear')), 0) AS freed,
                                count(*) FILTER (WHERE status = 'rejected') AS rejected
                         FROM play WHERE tenant_id = %s AND decided_at > now() - interval '7 days'""", [u.tenant_id])
        tasks_open = one(c, "SELECT count(*) AS n, count(DISTINCT store_code) AS stores FROM task WHERE tenant_id = %s AND status = 'open'",
                         [u.tenant_id])
    routine = [p for p in ps if p["kind"] == "routine"]
    lines_routine = routine_stores = 0
    routine_value = sum(p["value"] for p in routine)
    if routine:
        with tx() as c:
            rl = q(c, """SELECT to_store, sku_code, value FROM play_line
                         WHERE tenant_id = %s AND play_id = ANY(%s)""", [u.tenant_id, [p["play_id"] for p in routine]])
        if active:
            rl = [r for r in rl if r["sku_code"] in skus and r["to_store"] in stores]
            routine_value = sum(float(r["value"] or 0) for r in rl)
        lines_routine, routine_stores = len(rl), len({r["to_store"] for r in rl})
    work = [p for p in ps if p["kind"] != "routine"]
    scope = _play_scope(u.tenant_id, work, skus, stores, region_of) if active else {}
    shown = [p for p in work if not active or scope[p["play_id"]]["lines_in"] > 0]
    summ = workflow.line_summary(u.tenant_id, [p["play_id"] for p in shown], d)
    if active:
        dl, ws = insights.daily_for(u.tenant_slug, stores, skus), insights.weekly_shelves_for(u.tenant_slug, stores, skus)
    else:
        dl, ws = insights.daily(u.tenant_slug), insights.weekly_shelves(u.tenant_slug)
    cfg = _cfg(u)
    return dict(
        as_of=clean(d), stores=int(pos_all["store_code"].nunique()),
        filters=_filter_options(pos_all), picked={k: v for k, v in picked.items() if v},
        scope=dict(products=len(skus), stores=len(stores), plays_all=len(work)),
        plays=[{k: clean(v) for k, v in p.items() if k not in ("tenant_id", "play_key")} | {"actions": workflow.allowed_actions(u, p, cfg)}
               | {"summary": summ.get(p["play_id"]), "scope": scope.get(p["play_id"])} for p in shown],
        network=dict(sales_at_risk=float(pos["sales_at_risk"].sum()), excess=float(pos["excess_value"].sum()),
                     shelves=_f(sh["stocked"].mean(), 4) if len(sh) else None, stock_value=float(pos["stock_value"].sum()),
                     running_out=int(pos["runs_out_before_delivery"].sum())),
        routine=dict(plays=len(routine), lines=lines_routine, stores=routine_stores, value=routine_value,
                     max_line=cfg["auto_order"]["max_line_value"]),
        waiting=[{k: clean(v) for k, v in m.items()} for m in mine],
        tasks=dict(open=tasks_open["n"], stores=tasks_open["stores"]),
        week={k: float(v) for k, v in week.items()},
        trend=dict(shelves_weekly=[dict(week=str(r.week)[:10], stocked=float(r.stocked)) for r in ws.itertuples()],
                   daily=[dict(date=str(r.date)[:10], sales=float(r.sales), stocked=float(r.stocked)) for r in dl.itertuples()]),
        risk_by_region=[dict(region=k, at_risk=float(v)) for k, v in pos.groupby("region")["sales_at_risk"].sum().sort_values(ascending=False).items()])


# --- Network -----------------------------------------------------------------------
def _by_store(pos, sh, review):
    pos = pos.assign(need=(pos["lead_days"] + review) * pos["forecast_daily"])
    st = pos.groupby(["region", "cluster", "store_code", "store_name"]).agg(
        on_hand=("on_hand", "sum"), daily=("forecast_daily", "sum"), at_risk=("sales_at_risk", "sum"),
        excess=("excess_value", "sum"), running=("runs_out_before_delivery", "sum"), lines=("sku_code", "count"),
        need=("need", "sum")).reset_index()
    st["ratio"] = st["on_hand"] / st["need"].replace(0, np.nan)
    st["bucket"] = st["ratio"].map(_bucket)
    st["short"] = st["bucket"] == 0
    st["weeks"] = st["on_hand"] / st["daily"].replace(0, np.nan) / 7
    return st.merge(sh.groupby("store_code")["stocked"].mean().rename("shelves"), on="store_code", how="left")


def _tiles(pos, sh, review):
    """The four Network numbers for one slice of the products."""
    st = _by_store(pos, sh, review)
    return dict(at_risk=float(pos["sales_at_risk"].sum()), excess=float(pos["excess_value"].sum()),
                shelves=_f(sh["stocked"].mean(), 4), lines_short=int(pos["runs_out_before_delivery"].sum()),
                products=int(pos["sku_code"].nunique()), stores=int(len(st)),
                buckets=[int((st["bucket"] == k).sum()) for k in range(5)])


@router.get("/network")
def network(category: str | None = None, region: str | None = None, u=Depends(user_dep)):
    """The whole network. The category only picks which of the tile sets the
    page opens on; the regions, clusters and fixes always cover every category."""
    _analyst(u)
    pos = insights.positions(u.tenant_slug)
    sh = insights.shelves(u.tenant_slug)
    review = _cfg(u)["planning"]["review_days"]
    cats = sorted(pos["category"].unique().tolist())
    tiles = {"": _tiles(pos, sh, review)}
    for cat in cats:
        pc = pos[pos["category"] == cat]
        tiles[cat] = _tiles(pc, sh[sh["sku_code"].isin(set(pc["sku_code"]))], review)
    st = _by_store(pos, sh, review)
    regions = []
    for name, g in st.groupby("region"):
        high = int((g["bucket"] >= 3).sum())
        running = int((g["bucket"] <= 1).sum())
        note = (f"{running} of {len(g)} running low" if running and running >= high else
                f"{high} with extra stock" if high else "About right")
        regions.append(dict(name=name, stores=int(len(g)), at_risk=float(g["at_risk"].sum()), excess=float(g["excess"].sum()),
                            shelves=_f(g["shelves"].mean(), 4), weeks=_f(g["on_hand"].sum() / max(g["daily"].sum(), 1e-9) / 7),
                            note=note, squares=[dict(store=r.store_name, code=r.store_code, weeks=_f(r.weeks),
                                                     bucket=int(r.bucket), at_risk=float(r.at_risk))
                                                for r in g.sort_values("ratio").itertuples()]))
    regions.sort(key=lambda r: -r["at_risk"])
    short = max(regions, key=lambda r: r["at_risk"]) if regions else None
    extra = max(regions, key=lambda r: r["excess"]) if regions else None
    pick = region or (short["name"] if short else None)
    g = st[st["region"] == pick]
    clusters = []
    for cl, h in g.groupby("cluster"):
        clusters.append(dict(cluster=cl, stores=int(len(h)), shelves=_f(h["shelves"].mean(), 4),
                             running=int((h["bucket"] <= 1).sum()),
                             weeks=_f(h["on_hand"].sum() / max(h["daily"].sum(), 1e-9) / 7), at_risk=float(h["at_risk"].sum())))
    clusters.sort(key=lambda r: -r["at_risk"])
    _, ps = _plays(u, kinds=("move", "order", "clear"))
    move_value = sum(p["protects"] for p in ps if p["kind"] == "move" and p["status"] in ("proposed", "escalated", "approved"))
    headline = None
    if short and extra and short["name"] != extra["name"] and extra["excess"] > 0:
        headline = f"{short['name']} is running short while {extra['name']} sits on extra stock"
    elif short:
        headline = f"{short['name']} has the most sales at risk"
    from .api import clean
    return dict(categories=cats, category=category if category in cats else None, tiles=tiles,
                headline=headline, move_value=move_value, regions=regions, region=pick, clusters=clusters,
                totals=dict(stores=int(len(st)), at_risk=float(st["at_risk"].sum()), shelves=_f(st["shelves"].mean(), 4)),
                fixes=[{k: clean(v) for k, v in p.items() if k in ("play_id", "kind", "title", "why", "protects", "value", "status", "stores")}
                       for p in sorted(ps, key=lambda p: ({"move": 0, "order": 1, "clear": 2}[p["kind"]], p["status"] != "proposed", -p["protects"]))[:5]])


# --- Products ------------------------------------------------------------------------
def _last_week_vs_plan(slug, cfg, by):
    bt = insights.backtest(slug, 1, cfg)
    bt = bt.merge(insights.positions(slug)[["store_code", "sku_code", "region"]], on=["store_code", "sku_code"])
    g = bt.groupby(by).agg(actual=("actual", "sum"), sold=("sold", "sum"), plan=("pitot", "sum")).reset_index()
    g["vs_plan"] = g["actual"] / g["plan"].replace(0, np.nan) - 1
    return g


@router.get("/products")
def products(category: str | None = None, u=Depends(user_dep)):
    _analyst(u)
    cfg = _cfg(u)
    pos = insights.positions(u.tenant_slug)
    sh = insights.shelves(u.tenant_slug)
    vp = _last_week_vs_plan(u.tenant_slug, cfg, ["sku_code"]).set_index("sku_code")
    _, asks = _plays(u, kinds=("question",), statuses=("proposed",))
    ask = {p["sku_code"]: p["play_id"] for p in asks}
    out = []
    for sku, g in pos.groupby("sku_code"):
        r = g.iloc[0]
        if category and r["category"] != category:
            continue
        s = sh[sh["sku_code"] == sku]
        weeks = g["on_hand"].sum() / max(g["forecast_daily"].sum(), 1e-9) / 7
        out.append(dict(sku=sku, name=r["product_name"], category=r["category"], supplier=r["supplier_name"], price=float(r["price"]),
                        stores=int(len(g)), sold_7d=float(s["units"].sum()), sales_7d=float(s["sales"].sum()),
                        vs_plan=_f(vp["vs_plan"].get(sku), 3), shelves=_f(s["stocked"].mean(), 4), weeks=_f(weeks),
                        running_out=int(g["runs_out_before_delivery"].sum()), at_risk=float(g["sales_at_risk"].sum()),
                        question=ask.get(sku)))
    out.sort(key=lambda r: (-(r["question"] is not None), -r["at_risk"]))
    return dict(categories=sorted(pos["category"].unique().tolist()), products=out)


@router.get("/products/{sku}")
def product(sku: str, u=Depends(user_dep)):
    _analyst(u)
    cfg = _cfg(u)
    pos = insights.positions(u.tenant_slug)
    g = pos[pos["sku_code"] == sku]
    if g.empty:
        raise HTTPException(404, "No such product")
    r = g.iloc[0]
    sh = insights.shelves(u.tenant_slug)
    s = sh[sh["sku_code"] == sku]
    vp_r = _last_week_vs_plan(u.tenant_slug, cfg, ["sku_code", "region"])
    vp_r = vp_r[vp_r["sku_code"] == sku].set_index("region")
    _, asks = _plays(u, kinds=("question",))
    ask = next((p for p in asks if p["sku_code"] == sku), None)
    focus = ask["region"] if ask else None
    weekly = insights._df(u.tenant_slug, """
        SELECT date_trunc('week', d.date) AS week, s.region, sum(d.units) AS units, sum(d.corrected_units) AS demand,
               count(DISTINCT d.date) AS days
        FROM core.stock_daily d JOIN core.store s USING (store_code) WHERE d.sku_code = ? GROUP BY ALL ORDER BY 1""", [sku])
    wk = weekly if not focus else weekly[weekly["region"] == focus]
    wk = wk.groupby("week").agg(units=("units", "sum"), demand=("demand", "sum"), days=("days", "max")).reset_index()
    wk = wk[wk["days"] >= 7].tail(10)
    gg = g if not focus else g[g["region"] == focus]
    f_week = float(gg["forecast_daily"].sum() * 7)
    band = float((gg["sigma_daily"].pow(2).sum() * 7) ** 0.5 * 1.28)
    regions = []
    for reg, h in g.groupby("region"):
        weeks = h["on_hand"].sum() / max(h["forecast_daily"].sum(), 1e-9) / 7
        running = int(h["runs_out_before_delivery"].sum())
        status = (f"{running} stores running out" if running else
                  "Extra stock, can send elsewhere" if weeks > 6 else "About right")
        regions.append(dict(region=reg, stores=int(len(h)), sold=float(s[s["store_code"].isin(h["store_code"])]["units"].sum()),
                            vs_plan=_f(vp_r["vs_plan"].get(reg), 3) if reg in vp_r.index else None, weeks=_f(weeks),
                            status=status, running=running))
    regions.sort(key=lambda x: -x["running"])
    vp_all = _last_week_vs_plan(u.tenant_slug, cfg, ["sku_code"]).set_index("sku_code")["vs_plan"].get(sku)
    from .api import clean
    return dict(sku=sku, name=r["product_name"], category=r["category"], price=float(r["price"]), supplier=r["supplier_name"],
                lead_days=_f(r["lead_days"], 0), stores=int(len(g)), sold_7d=float(s["units"].sum()), vs_plan=_f(vp_all, 3),
                shelves=_f(s["stocked"].mean(), 4), focus=focus,
                question=({k: clean(v) for k, v in ask.items() if k not in ("tenant_id", "play_key")}
                          | {"actions": workflow.allowed_actions(u, ask, cfg)}) if ask else None,
                weekly=[dict(week=str(x.week)[:10], units=float(x.units), demand=float(x.demand)) for x in wk.itertuples()],
                forecast_week=f_week, band=band, regions=regions)


# --- Orders ------------------------------------------------------------------------
@router.get("/orders")
def orders(u=Depends(user_dep)):
    _analyst(u)
    cfg = _cfg(u)
    from .api import clean
    sup = insights._df(u.tenant_slug, "SELECT * FROM core.supplier").set_index("supplier_code")
    d, ps = _plays(u, kinds=("order", "routine"))
    with tx() as c:
        lines = q(c, """SELECT play_id, count(DISTINCT sku_code) AS products, count(DISTINCT to_store) AS stores,
                               max(arrives) AS arrives, sum(value) FILTER (WHERE NOT excluded) AS value
                        FROM play_line WHERE tenant_id = %s AND play_id = ANY(%s) GROUP BY play_id""",
                  [u.tenant_id, [p["play_id"] for p in ps]])
        month = one(c, """SELECT coalesce(sum(coalesce(approved_value, value)), 0) AS v FROM play
                          WHERE tenant_id = %s AND kind IN ('order', 'routine') AND status IN ('approved', 'auto_approved')
                          AND date_trunc('month', as_of) = date_trunc('month', %s::date)""", [u.tenant_id, d])["v"]
    L = {x["play_id"]: x for x in lines}
    groups = {"ready": [], "approval": [], "planner": []}
    for p in ps:
        s = sup.loc[p["supplier_code"]] if p["supplier_code"] in sup.index else None
        ln = L.get(p["play_id"], {})
        value = float(ln.get("value") or p["value"])
        item = dict(play_id=p["play_id"], kind=p["kind"], status=p["status"], supplier=s["supplier_name"] if s is not None else p["supplier_code"],
                    supplier_code=p["supplier_code"], value=value, products=ln.get("products"), stores=ln.get("stores"),
                    arrives=ln.get("arrives"), title=p["title"],
                    meets_minimum=bool(s is not None and value >= float(s["min_order_value"])),
                    minimum=float(s["min_order_value"]) if s is not None else None,
                    on_time=_f(s["on_time_rate"], 3) if s is not None else None,
                    escalated_name=p["escalated_name"], updated_at=clean(p["updated_at"]),
                    needs_role=p["needs_role"])
        if p["status"] in ("approved", "auto_approved"):
            groups["ready"].append(item)
        elif p["status"] == "escalated" or (p["status"] == "proposed" and p["needs_role"] == "manager"):
            groups["approval"].append(item)
        elif p["status"] == "proposed":
            groups["planner"].append(item)
    oo = insights._df(u.tenant_slug, """
        SELECT o.supplier_code, s.supplier_name, count(DISTINCT o.po_number) AS orders, sum(o.qty * p.unit_cost) AS value,
               min(o.expected_date) AS first, max(o.expected_date) AS last, s.on_time_rate, s.real_lead_days, s.promised_lead_days
        FROM core.open_order o JOIN core.supplier s USING (supplier_code) JOIN core.product p USING (sku_code)
        GROUP BY ALL ORDER BY s.on_time_rate""")
    budget = float(cfg["finance"].get("monthly_buying_budget") or 0)
    on_way = [dict(supplier=r.supplier_name, orders=int(r.orders), value=float(r.value), first=str(r.first), last=str(r.last),
                   on_time=_f(r.on_time_rate, 3), late_risk=bool((r.on_time_rate or 1) < cfg["auto_order"]["min_supplier_on_time"]),
                   extra_days=_f((r.real_lead_days or r.promised_lead_days) - r.promised_lead_days))
              for r in oo.itertuples()]
    ready_value = sum(x["value"] for x in groups["ready"])
    return dict(as_of=clean(d), budget=budget, sent_month=float(month) - ready_value, this_page=ready_value,
                left=budget - float(month) if budget else None, can_export=u.has("approve"), **groups, on_the_way=on_way)


# --- Results -------------------------------------------------------------------------
@router.get("/results")
def results(u=Depends(user_dep)):
    _analyst(u)
    cfg = _cfg(u)
    from .api import clean
    shelves = insights.weekly_shelves(u.tenant_slug)
    bt = insights.backtest(u.tenant_slug, 4, cfg).merge(
        insights.positions(u.tenant_slug)[["store_code", "sku_code", "category"]], on=["store_code", "sku_code"])
    acc = []
    for cat, g in bt.groupby("category"):
        acc.append(dict(category=cat, miss=insights.wape(g["pitot"], g["actual"])))
    acc.sort(key=lambda x: x["miss"] or 9)
    with tx() as c:
        decided = q(c, """SELECT play_id, kind, title, status, decided_name, decided_at, protects, value, approved_value, as_of
                          FROM play WHERE tenant_id = %s AND status IN ('approved', 'rejected', 'answered', 'auto_approved')
                          ORDER BY decided_at DESC NULLS LAST LIMIT 40""", [u.tenant_id])
        totals = one(c, """SELECT count(*) FILTER (WHERE status = 'approved') AS approved,
                                  coalesce(sum(protects) FILTER (WHERE status = 'approved'), 0) AS protected,
                                  coalesce(sum(coalesce(approved_value, value)) FILTER (WHERE status = 'approved' AND kind IN ('move','clear')), 0) AS freed,
                                  count(*) FILTER (WHERE status = 'auto_approved') AS auto_plays,
                                  (SELECT count(*) FROM play_line l JOIN play p2 USING (tenant_id, play_id)
                                   WHERE l.tenant_id = %s AND p2.status = 'auto_approved') AS auto_lines
                           FROM play WHERE tenant_id = %s""", [u.tenant_id, u.tenant_id])
    first = shelves["stocked"].iloc[0] if len(shelves) else None
    last = shelves["stocked"].iloc[-1] if len(shelves) else None
    return dict(shelves_weekly=[dict(week=str(r.week)[:10], stocked=float(r.stocked), sales=float(r.sales)) for r in shelves.itertuples()],
                target=float(cfg["planning"]["service_target"]["A"]),
                shelves_now=_f(last, 4), shelves_first=_f(first, 4), accuracy=acc,
                totals={k: float(v) for k, v in totals.items()},
                decisions=[{k: clean(v) for k, v in d.items()} | {"check_on": clean((d["decided_at"] + timedelta(days=7)) if d["decided_at"] else None)}
                           for d in decided])


# --- What-if ---------------------------------------------------------------------------
class WhatIf(BaseModel):
    target: float | None = None
    classes: str = "all"
    category: str | None = None
    region: str | None = None
    supplier: str | None = None
    extra_lead_days: float = 0
    adjust_buffer: bool = True
    demand_change: float = 0


@router.post("/whatif")
def whatif(body: WhatIf, u=Depends(user_dep)):
    _analyst(u)
    if body.target is not None and not 0.80 <= body.target <= 0.999:
        raise HTTPException(400, "Choose a shelf target between 80% and 99.9%")
    if not -0.5 <= body.demand_change <= 1.5 or not 0 <= body.extra_lead_days <= 14:
        raise HTTPException(400, "That change is outside what Pitot can sensibly estimate")
    try:
        return insights.whatif(u.tenant_slug, _cfg(u), **body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/whatif/curve")
def whatif_curve(body: WhatIf, u=Depends(user_dep)):
    """The trade-off: stock held and shelves stocked at a range of shelf targets,
    with everything else in the user's change kept as it is."""
    _analyst(u)
    if not -0.5 <= body.demand_change <= 1.5 or not 0 <= body.extra_lead_days <= 14:
        raise HTTPException(400, "That change is outside what Pitot can sensibly estimate")
    out = []
    for t in (0.90, 0.92, 0.94, 0.95, 0.96, 0.97, 0.98, 0.985, 0.99, 0.995):
        try:
            r = insights.whatif(u.tenant_slug, _cfg(u), **(body.model_dump() | {"target": t}))
        except ValueError as e:
            raise HTTPException(400, str(e))
        out.append(dict(target=t, stock=r["new"]["stock"], shelves=r["new"]["shelves"], lost_week=r["new"]["lost_week"],
                        net_week=r["net_week"]))
    return dict(points=out)


@router.get("/whatif/options")
def whatif_options(u=Depends(user_dep)):
    _analyst(u)
    pos = insights.positions(u.tenant_slug)
    sup = pos[["supplier_code", "supplier_name"]].drop_duplicates().sort_values("supplier_name")
    cls = pos.groupby("sales_class").agg(products=("sku_code", "nunique"), target=("service_target", "first")).reset_index()
    return dict(categories=sorted(pos["category"].unique().tolist()), regions=sorted(pos["region"].unique().tolist()),
                suppliers=[dict(code=r.supplier_code, name=r.supplier_name) for r in sup.itertuples()],
                classes=[dict(cls=r.sales_class, products=int(r.products), target=float(r.target)) for r in cls.itertuples()],
                products=int(pos["sku_code"].nunique()), stores=int(pos["store_code"].nunique()))


@router.get("/whatif/item")
def whatif_item(sku: str | None = None, u=Depends(user_dep)):
    """One product, store by store: the numbers Pitot planned with today, so the
    page can redo the sums as the analyst changes an assumption."""
    _analyst(u)
    from .api import clean
    pos = insights.positions(u.tenant_slug)
    if not sku:
        sku = pos.groupby("sku_code")["sales_at_risk"].sum().idxmax()
    try:
        it = insights.item(u.tenant_slug, sku)
    except ValueError as e:
        raise HTTPException(404, str(e))
    cfg = _cfg(u)
    p, h, oo, pr, d = it["pos"], it["hist"], it["open"], it["prod"], it["as_of"]
    first = p.iloc[0]
    # long and recent averages, as the forecast works them out (stockout-corrected)
    h["date"] = pd.to_datetime(h["date"])
    end = h["date"].max()
    pl = cfg["planning"]
    lng = h[h["date"] > end - pd.Timedelta(days=pl["forecast_days"])].groupby("store_code")["corrected_units"].mean()
    rec = h[h["date"] > end - pd.Timedelta(days=pl["recent_days"])].groupby("store_code")["corrected_units"].mean()
    oo_by = {r.store_code: dict(qty=float(r.qty), day=int((pd.Timestamp(r.expected) - pd.Timestamp(d)).days)) for r in oo.itertuples()}
    stores = [dict(code=r.store_code, name=r.store_name, region=r.region, on_hand=float(r.on_hand), on_order=float(r.on_order),
                   arrives_in=(oo_by.get(r.store_code) or {}).get("day"), estimated=bool(r.stock_estimated),
                   forecast=_f(r.forecast_daily, 3), sigma=_f(r.sigma_daily, 3), long=_f(lng.get(r.store_code), 3),
                   recent=_f(rec.get(r.store_code), 3), safety=_f(r.safety_stock, 2), order_up_to=_f(r.order_up_to, 2),
                   need=_f(r.need_units, 2), at_risk=float(r.sales_at_risk))
              for r in p.sort_values("sales_at_risk", ascending=False).itertuples()]
    daily = h.groupby(["date", "store_code"]).agg(units=("units", "sum"), demand=("corrected_units", "sum"),
                                                   on_hand=("on_hand", "sum"), in_stock=("in_stock", "max")).reset_index()
    wd = h.assign(w=h["date"].dt.dayofweek).groupby("w")["corrected_units"].mean()
    wd = (wd / wd.mean()).reindex(range(7)).fillna(1.0)
    opts = pos[["sku_code", "product_name", "category"]].drop_duplicates("sku_code").sort_values(["category", "product_name"])
    risk = pos.groupby("sku_code")["sales_at_risk"].sum()
    return dict(
        sku=sku, as_of=clean(d),
        product=dict(sku=sku, name=first.product_name, category=first.category, department=first.department,
                     supplier=first.supplier_name, price=float(first.price), unit_cost=float(first.unit_cost),
                     case_size=int(pr.case_size or 1), lead_days=float(first.lead_days), promised_lead_days=float(pr.promised_lead_days),
                     sales_class=first.sales_class, service_target=float(first.service_target)),
        planning=dict(review_days=pl["review_days"], forecast_days=pl["forecast_days"], recent_days=pl["recent_days"],
                      recent_weight=pl["recent_weight"], margin=cfg["finance"]["gross_margin"], holding=cfg["finance"]["holding_cost_per_year"]),
        stores=stores, weekday=[_f(v, 3) for v in wd.tolist()],
        history=[dict(date=str(r.date)[:10], store=r.store_code, units=float(r.units), demand=_f(r.demand, 2),
                      on_hand=float(r.on_hand), in_stock=bool(r.in_stock)) for r in daily.itertuples()],
        products=[dict(sku=r.sku_code, name=r.product_name, category=r.category, at_risk=float(risk.get(r.sku_code, 0)))
                  for r in opts.itertuples()])


# --- Forecast review -------------------------------------------------------------------
@router.get("/forecast-review")
def forecast_review(weeks: int = 4, u=Depends(user_dep)):
    _analyst(u)
    weeks = 8 if weeks > 4 else 4
    cfg = _cfg(u)
    bt = insights.backtest(u.tenant_slug, 8, cfg).merge(
        insights.positions(u.tenant_slug)[["store_code", "sku_code", "category", "region", "product_name"]], on=["store_code", "sku_code"])
    recent = bt[bt["week"] >= sorted(bt["week"].unique())[-weeks]]
    miss = insights.wape(recent["pitot"], recent["actual"])
    naive = insights.wape(recent["naive"], recent["actual"])
    bias = float((recent["pitot"] - recent["actual"]).sum() / recent["actual"].sum())
    series = [dict(week=str(w), pitot=insights.wape(g["pitot"], g["actual"]), naive=insights.wape(g["naive"], g["actual"]))
              for w, g in bt.groupby("week")]
    cats = []
    for cat, g in recent.groupby("category"):
        m, n = insights.wape(g["pitot"], g["actual"]), insights.wape(g["naive"], g["actual"])
        b = float((g["pitot"] - g["actual"]).sum() / g["actual"].sum())
        cats.append(dict(category=cat, miss=m, naive=n, bias=b,
                         verdict="Better than a simple average" if m < n - 0.01 else "About the same as a simple average" if m <= n + 0.01 else "Worse: check this category"))
    last = bt[bt["week"] == bt["week"].max()].groupby(["product_name", "sku_code", "region"]).agg(
        forecast=("pitot", "sum"), sold=("sold", "sum"), demand=("actual", "sum"), empty=("empty_days", "sum"), stores=("store_code", "nunique")).reset_index()
    last["gap"] = (last["forecast"] - last["demand"]).abs()
    worst = []
    for r in last.sort_values("gap", ascending=False).head(6).itertuples():
        if r.empty >= 2 and r.sold < r.forecast:
            why = f"Shelves were empty {int(r.empty)} store-days, so sales look lower than real demand"
        elif r.demand > r.forecast:
            why = f"Selling {r.demand / max(r.forecast, 1) - 1:.0%} above the recent level; Pitot catches up within two weeks"
        else:
            why = f"Selling {1 - r.demand / max(r.forecast, 1):.0%} below the recent level"
        worst.append(dict(product=r.product_name, sku=r.sku_code, region=r.region, stores=int(r.stores), forecast=float(r.forecast),
                          sold=float(r.sold), demand=float(r.demand), why=why))
    big = recent.groupby(["sku_code", "store_code"]).agg(f=("pitot", "sum"), a=("actual", "sum"))
    off = int(((big["f"] - big["a"]).abs() > 0.3 * big["a"].clip(lower=1)).sum())
    return dict(weeks=weeks, miss=miss, naive=naive, better=(naive - miss) / naive if naive else None, bias=bias,
                series=series, categories=cats, worst=worst, lines_off=off, lines=int(len(big)))


# --- Suppliers ---------------------------------------------------------------------------
@router.get("/suppliers")
def suppliers(u=Depends(user_dep)):
    _analyst(u)
    pos = insights.positions(u.tenant_slug)
    d = insights._df(u.tenant_slug, """SELECT d.*, s.supplier_name FROM core.delivery d JOIN core.supplier s USING (supplier_code)
                                       WHERE d.received_date IS NOT NULL ORDER BY d.received_date""")
    sup = insights._df(u.tenant_slug, "SELECT * FROM core.supplier")
    d["received_date"] = pd.to_datetime(d["received_date"])
    cut = d["received_date"].max() - pd.Timedelta(days=28)
    out = []
    for r in sup.itertuples():
        g = d[d["supplier_code"] == r.supplier_code]
        recent, before = g[g["received_date"] > cut], g[g["received_date"] <= cut]
        cats = pos[pos["supplier_code"] == r.supplier_code]["category"].unique().tolist()
        rl_recent = _f(recent["lead_days"].mean()) if len(recent) else None
        rl_before = _f(before["lead_days"].mean()) if len(before) else None
        on_time = _f(g["on_time"].mean(), 3)
        in_full = _f(g["in_full"].mean(), 3)
        worse = rl_recent is not None and rl_before is not None and rl_recent > rl_before + 0.7
        status = ("Getting worse" if worse else "Short on deliveries" if (in_full or 1) < 0.85 else
                  "Often late" if (on_time or 1) < 0.8 else "Reliable" if (on_time or 0) >= 0.9 else "OK")
        hist = [int(((g["lead_days"].round() == k)).sum()) for k in range(1, 11)] + [int((g["lead_days"].round() >= 11).sum())]
        out.append(dict(code=r.supplier_code, name=r.supplier_name, categories=cats, orders=int(len(g)), on_time=on_time, in_full=in_full,
                        promised=_f(r.promised_lead_days, 0), real=_f(g["lead_days"].mean()), recent=rl_recent, before=rl_before,
                        late=int((~g["on_time"]).sum()), short=int((~g["in_full"]).sum()), status=status, hist=hist,
                        at_risk=float(pos[pos["supplier_code"] == r.supplier_code]["sales_at_risk"].sum()),
                        min_order=float(r.min_order_value), planning_days=_f(max(r.real_lead_days or 0, r.promised_lead_days), 0)))
    out.sort(key=lambda x: ({"Getting worse": 0, "Often late": 1, "Short on deliveries": 2, "OK": 3, "Reliable": 4}[x["status"]], -x["at_risk"]))
    return dict(suppliers=out)


# --- Promotions -----------------------------------------------------------------------------
class Promo(BaseModel):
    name: str
    sku_code: str
    region: str | None = None
    starts_on: date
    ends_on: date
    offer: str = ""
    expected_lift: float = 1.5


def _promo_view(slug, p, pos):
    g = pos[pos["sku_code"] == p["sku_code"]]
    if p["region"]:
        g = g[g["region"] == p["region"]]
    days = (p["ends_on"] - p["starts_on"]).days + 1
    daily = float(g["forecast_daily"].sum())
    need_units = daily * p["expected_lift"] * days
    have = float(g["on_hand"].sum() + g["on_order"].sum())
    to_start = max((p["starts_on"] - insights.as_of(slug)).days, 0)
    before = daily * to_start
    gap = max(need_units + before - have, 0)
    cost = float(g["unit_cost"].iloc[0]) if len(g) else 0
    price = float(g["price"].iloc[0]) if len(g) else 0
    lead = float(g["lead_days"].max()) if len(g) else 0
    order_by = p["starts_on"] - timedelta(days=int(round(lead)) + 1)
    return dict(stores=int(g["store_code"].nunique()), product=g["product_name"].iloc[0] if len(g) else p["sku_code"],
                category=g["category"].iloc[0] if len(g) else "", supplier=g["supplier_name"].iloc[0] if len(g) else "",
                days=days, normal_week=daily * 7, expected_units=need_units, expected_sales=need_units * price,
                have_units=have, order_units=gap, order_value=gap * cost, order_by=str(order_by),
                late=order_by < insights.as_of(slug), lead_days=lead)


@router.get("/promotions")
def promotions(u=Depends(user_dep)):
    _analyst(u)
    from .api import clean
    pos = insights.positions(u.tenant_slug)
    with tx() as c:
        ps = q(c, "SELECT * FROM promotion WHERE tenant_id = %s AND status <> 'cancelled' ORDER BY starts_on", [u.tenant_id])
    items = [{k: clean(v) for k, v in p.items() if k != "tenant_id"} | _promo_view(u.tenant_slug, p, pos) for p in ps]
    prods = pos[["sku_code", "product_name", "category"]].drop_duplicates().sort_values(["category", "product_name"])
    return dict(as_of=clean(insights.as_of(u.tenant_slug)), promotions=items, can_edit=u.has("approve"),
                products=[dict(sku=r.sku_code, name=r.product_name, category=r.category) for r in prods.itertuples()],
                regions=sorted(pos["region"].unique().tolist()))


@router.post("/promotions")
def add_promotion(body: Promo, req: HttpRequest, u=Depends(user_dep)):
    _analyst(u)
    _need(u, "approve")
    pos = insights.positions(u.tenant_slug)
    if body.sku_code not in set(pos["sku_code"]):
        raise HTTPException(400, "Pick a product from the list")
    if body.region and body.region not in set(pos["region"]):
        raise HTTPException(400, "Pick a region from the list")
    if body.ends_on < body.starts_on:
        raise HTTPException(400, "The offer ends before it starts")
    if not 0.5 <= body.expected_lift <= 6:
        raise HTTPException(400, "Expected sales should be between 0.5× and 6× normal")
    name = body.name.strip()[:120] or "Offer"
    from .api import client_ip
    with tx() as c:
        p = one(c, """INSERT INTO promotion (tenant_id, name, sku_code, region, starts_on, ends_on, offer, expected_lift, created_by, created_name)
                      VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                [u.tenant_id, name, body.sku_code, body.region or None, body.starts_on, body.ends_on, body.offer.strip()[:60],
                 body.expected_lift, u.id, u.name])
        workflow.audit(c, u, "promotion_added", detail=f"{name}, {body.starts_on} to {body.ends_on}", ip=client_ip(req))
    return {"id": p["id"]}


@router.post("/promotions/{pid}/cancel")
def cancel_promotion(pid: int, req: HttpRequest, u=Depends(user_dep)):
    _analyst(u)
    _need(u, "approve")
    from .api import client_ip
    with tx() as c:
        p = one(c, "UPDATE promotion SET status = 'cancelled' WHERE id = %s AND tenant_id = %s RETURNING name", [pid, u.tenant_id])
        if not p:
            raise HTTPException(404, "No such offer")
        workflow.audit(c, u, "promotion_cancelled", detail=p["name"], ip=client_ip(req))
    return {"ok": True}


# --- Data health ------------------------------------------------------------------------------
@router.get("/data-health/summary")
def data_health_summary(u=Depends(user_dep)):
    _need(u, "view_data_health")
    from .api import clean
    cur = analytics(u.tenant_slug)
    try:
        load = cur.execute("SELECT max(load_id) FROM meta.loads").fetchone()[0]
        files = rows(cur, "SELECT file, rows_loaded, loaded_at, file_modified FROM meta.loads WHERE load_id = ? ORDER BY file", [load])
        issues = rows(cur, """SELECT severity, file, check_name, message, rows_affected, what_we_did FROM meta.issues
                              WHERE load_id = ? AND severity <> 'info' ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END,
                              rows_affected DESC""", [load])
        stores = cur.execute("SELECT count(*) FROM core.store").fetchone()[0]
        stock_today = cur.execute("""SELECT count(DISTINCT store_code) FROM core.stock_daily
                                     WHERE date = (SELECT max(date) FROM core.stock_daily) AND NOT stock_estimated""").fetchone()[0]
        held = cur.execute("SELECT count(*) FROM meta.quarantine WHERE load_id = ?", [load]).fetchone()[0]
    finally:
        cur.close()
    with tx() as c:
        builds = q(c, """SELECT date_trunc('day', created_at) AS day, count(*) FILTER (WHERE status = 'done') AS ok,
                                count(*) FILTER (WHERE status = 'failed') AS failed
                         FROM job WHERE tenant_id = %s AND created_at > now() - interval '30 days' GROUP BY 1 ORDER BY 1""", [u.tenant_id])
    penalty = sum({"error": 8, "warning": 3}.get(i["severity"], 1) for i in issues) + (stores - stock_today) * 2
    score = max(0, 100 - penalty)
    need_you = sum(1 for i in issues if i["severity"] == "error") + (1 if held else 0)
    return dict(load=load, score=score, files=[{k: clean(v) for k, v in f.items()} for f in files],
                issues=[{k: clean(v) for k, v in i.items()} for i in issues], stores=stores, stock_today=stock_today,
                held=held, need_you=need_you, builds=[{k: clean(v) for k, v in b.items()} for b in builds])


# --- Rules -----------------------------------------------------------------------------------
@router.get("/rules/summary")
def rules_summary(u=Depends(user_dep)):
    _analyst(u)
    pos = insights.positions(u.tenant_slug)
    cfg = _cfg(u)
    cls = pos.groupby("sales_class").agg(products=("sku_code", "nunique")).reset_index()
    cats = pos.groupby("category").agg(products=("sku_code", "nunique"), lead=("lead_days", "mean")).reset_index()
    with tx() as c:
        history = q(c, """SELECT logged_at, user_name, action, detail FROM audit_log WHERE tenant_id = %s
                          AND action IN ('rules_changed', 'promotion_added', 'promotion_cancelled') ORDER BY logged_at DESC LIMIT 20""",
                    [u.tenant_id])
    from .api import clean
    return dict(planning=cfg["planning"], finance=cfg["finance"], auto_order=cfg["auto_order"], approval_rules=cfg["approval_rules"],
                roles={k: dict(label=v["label"], approve_limit=v["approve_limit"]) for k, v in cfg["roles"].items()},
                classes=[dict(cls=r.sales_class, products=int(r.products), target=cfg["planning"]["service_target"][r.sales_class])
                         for r in cls.itertuples()],
                categories=[dict(category=r.category, products=int(r.products), lead=_f(r.lead)) for r in cats.itertuples()],
                history=[{k: clean(v) for k, v in h.items()} for h in history])


# --- The store manager's day ---------------------------------------------------------------------
@router.get("/store/today")
def store_today(u=Depends(user_dep)):
    if u.role != "store_manager":
        raise HTTPException(403, "This page is for store managers")
    from .api import clean
    with tx() as c:
        ts = q(c, """SELECT * FROM task WHERE tenant_id = %s AND store_code = %s AND status <> 'expired'
                     ORDER BY (status = 'open') DESC, created_at DESC LIMIT 60""", [u.tenant_id, u.store])
    pos = insights.positions(u.tenant_slug)
    mine = pos[pos["store_code"] == u.store]
    sh = insights.shelves(u.tenant_slug)
    shm = sh[sh["store_code"] == u.store]
    low = mine[mine["runs_out_before_delivery"]].sort_values("sales_at_risk", ascending=False).head(5)
    return dict(store=u.store, store_name=mine["store_name"].iloc[0] if len(mine) else u.store,
                tasks=[{k: clean(v) for k, v in t.items() if k != "tenant_id"} for t in ts],
                shelves=_f(shm["stocked"].mean(), 4), running_low=[dict(product=r.product_name, days=_f(r.days_of_stock)) for r in low.itertuples()])


class Ask(BaseModel):
    text: str


@router.post("/store/customer-asked")
def customer_asked(body: Ask, req: HttpRequest, u=Depends(user_dep)):
    if u.role != "store_manager":
        raise HTTPException(403, "This is for store managers")
    text = body.text.strip()[:200]
    if not text:
        raise HTTPException(400, "Say what the customer asked for")
    from .api import client_ip
    with tx() as c:
        workflow.audit(c, u, "customer_asked", detail=f"{u.store}: {text}", ip=client_ip(req))
    return {"ok": True}
