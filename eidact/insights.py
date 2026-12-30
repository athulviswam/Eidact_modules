"""Numbers for the analyst screens, worked out from a client's analytics
database: positions with store and product details, forecast accuracy,
what-if recalculations. Heavier pieces are cached until the next build
swaps in a new database.
"""
import math
import os
import threading
from datetime import timedelta
from statistics import NormalDist

import numpy as np
import pandas as pd

from .db import analytics, analytics_path
from .pitot import build_position

_cache: dict = {}
_lock = threading.Lock()
_N = NormalDist()


def _cached(slug: str, key: str, make):
    ino = os.stat(analytics_path(slug)).st_ino
    k = (slug, key)
    with _lock:
        hit = _cache.get(k)
        if hit and hit[0] == ino:
            return hit[1]
    val = make()
    with _lock:
        _cache[k] = (ino, val)
    return val


def _df(slug, sql, params=None) -> pd.DataFrame:
    cur = analytics(slug)
    try:
        return cur.execute(sql, params or []).df()
    finally:
        cur.close()


# --- positions --------------------------------------------------------------------
def positions(slug: str) -> pd.DataFrame:
    """app.position plus store, product and supplier names."""
    def make():
        has_dep = len(_df(slug, """SELECT 1 FROM information_schema.columns WHERE table_schema = 'core'
                                   AND table_name = 'product' AND column_name = 'department'""")) > 0
        dep = "pr.department" if has_dep else "pr.category AS department"     # databases built before departments
        return _df(slug, f"""
        SELECT p.*, s.store_name, s.region, s.cluster, pr.product_name, pr.category, {dep}, pr.supplier_code,
               sp.supplier_name, sp.promised_lead_days, sp.min_order_value
        FROM app.position p JOIN core.store s USING (store_code) JOIN core.product pr USING (sku_code)
        JOIN core.supplier sp ON sp.supplier_code = pr.supplier_code""")
    return _cached(slug, "positions", make)


def as_of(slug: str):
    return pd.Timestamp(positions(slug)["as_of"].iloc[0]).date()


def shelves(slug: str, days: int = 7) -> pd.DataFrame:
    """Share of store x product lines with stock, per store x product, last N days."""
    return _cached(slug, f"shelves{days}", lambda: _df(slug, f"""
        SELECT store_code, sku_code, avg(CASE WHEN on_hand > 0 THEN 1.0 ELSE 0.0 END) AS stocked,
               sum(units) AS units, sum(net_sales) AS sales
        FROM core.stock_daily WHERE date > (SELECT max(date) FROM core.stock_daily) - INTERVAL {days} DAY
        GROUP BY ALL"""))


def daily(slug: str, days: int = 28) -> pd.DataFrame:
    """Network totals per day: net sales, units, share of lines with stock."""
    return _cached(slug, f"daily{days}", lambda: _df(slug, f"""
        SELECT date, sum(net_sales) AS sales, sum(units) AS units,
               avg(CASE WHEN on_hand > 0 THEN 1.0 ELSE 0.0 END) AS stocked
        FROM core.stock_daily WHERE date > (SELECT max(date) FROM core.stock_daily) - INTERVAL {days} DAY
        GROUP BY 1 ORDER BY 1"""))


def daily_for(slug: str, stores: list, skus: list, days: int = 28) -> pd.DataFrame:
    """Like daily(), for some stores and products only."""
    return _df(slug, f"""
        SELECT date, sum(net_sales) AS sales, sum(units) AS units,
               avg(CASE WHEN on_hand > 0 THEN 1.0 ELSE 0.0 END) AS stocked
        FROM core.stock_daily WHERE date > (SELECT max(date) FROM core.stock_daily) - INTERVAL {int(days)} DAY
          AND list_contains(?, store_code) AND list_contains(?, sku_code)
        GROUP BY 1 ORDER BY 1""", [list(stores), list(skus)])


def weekly_shelves_for(slug: str, stores: list, skus: list, weeks: int = 12) -> pd.DataFrame:
    """Like weekly_shelves(), for some stores and products only."""
    w = _df(slug, """
        SELECT date_trunc('week', date) AS week, avg(CASE WHEN on_hand > 0 THEN 1.0 ELSE 0.0 END) AS stocked,
               sum(net_sales) AS sales, count(DISTINCT date) AS days
        FROM core.stock_daily WHERE list_contains(?, store_code) AND list_contains(?, sku_code)
        GROUP BY 1 ORDER BY 1""", [list(stores), list(skus)])
    return w[w["days"] >= 7].tail(weeks)


def weekly_shelves(slug: str, weeks: int = 12) -> pd.DataFrame:
    """Share of lines with stock, per full week."""
    def get():
        w = _df(slug, """
            SELECT date_trunc('week', date) AS week, avg(CASE WHEN on_hand > 0 THEN 1.0 ELSE 0.0 END) AS stocked,
                   sum(net_sales) AS sales, count(DISTINCT date) AS days
            FROM core.stock_daily GROUP BY 1 ORDER BY 1""")
        return w[w["days"] >= 7]
    return _cached(slug, "weekly_shelves", get).tail(weeks)


# --- one product, store by store ---------------------------------------------------
def item(slug: str, sku: str, days: int = 56) -> dict:
    """Everything the single-product what-if needs: today's position in each
    store, daily history, and stock already on order with its arrival date."""
    pos = positions(slug)
    p = pos[pos["sku_code"] == sku]
    if p.empty:
        raise ValueError("Pitot has no stock or sales for that product")
    d = as_of(slug)
    hist = _df(slug, f"""
        SELECT date, store_code, units, corrected_units, on_hand, in_stock FROM core.stock_daily
        WHERE sku_code = ? AND date > DATE '{d}' - INTERVAL {int(days)} DAY ORDER BY date""", [sku])
    oo = _df(slug, f"""
        SELECT store_code, sum(qty) AS qty, min(expected_date) AS expected FROM core.open_order
        WHERE sku_code = ? AND expected_date > DATE '{d}' GROUP BY 1""", [sku])
    prod = _df(slug, """SELECT p.case_size, p.shelf_life_days, s.promised_lead_days, s.real_lead_days
                        FROM core.product p JOIN core.supplier s USING (supplier_code) WHERE p.sku_code = ?""", [sku]).iloc[0]
    return dict(as_of=d, pos=p, hist=hist, open=oo, prod=prod)


# --- forecast accuracy --------------------------------------------------------------
def backtest(slug: str, weeks: int = 8, cfg: dict | None = None) -> pd.DataFrame:
    """For each of the last N weeks: what Pitot's method would have forecast for
    every store x product the day before the week started, what a plain 28-day
    average would have said, and what actually sold (demand, corrected for
    empty shelves)."""
    def make():
        pl = (cfg or {}).get("planning", {"forecast_days": 28, "recent_days": 14, "recent_weight": 0.6})
        d = _df(slug, "SELECT store_code, sku_code, date, units, corrected_units, in_stock FROM core.stock_daily")
        d["date"] = pd.to_datetime(d["date"])
        end = d["date"].max()
        out = []
        for w in range(weeks, 0, -1):
            start = end - pd.Timedelta(days=7 * w - 1)
            stop = start + pd.Timedelta(days=6)
            hist = d[d["date"] < start]
            long = hist[hist["date"] >= start - pd.Timedelta(days=pl["forecast_days"])]
            short = hist[hist["date"] >= start - pd.Timedelta(days=pl["recent_days"])]
            gl = long.groupby(["store_code", "sku_code"])["corrected_units"].mean()
            gs = short.groupby(["store_code", "sku_code"])["corrected_units"].mean()
            wk = d[(d["date"] >= start) & (d["date"] <= stop)].groupby(["store_code", "sku_code"]).agg(
                actual=("corrected_units", "sum"), sold=("units", "sum"), empty_days=("in_stock", lambda s: int((~s).sum())))
            f = pd.DataFrame({"long": gl, "short": gs}).join(wk, how="inner")
            rw = pl["recent_weight"]
            f["pitot"] = (rw * f["short"].fillna(f["long"]) + (1 - rw) * f["long"]).clip(lower=0.05) * 7
            f["naive"] = f["long"] * 7
            f["week"] = start.date()
            out.append(f.reset_index())
        return pd.concat(out, ignore_index=True)
    return _cached(slug, f"backtest{weeks}", make)


def wape(f, a):
    s = a.sum()
    return float(np.abs(f - a).sum() / s) if s else None


# --- what-if ------------------------------------------------------------------------
def _loss(z):
    """Expected shortfall per unit of spread: L(z) = pdf(z) - z (1 - cdf(z))."""
    return _N.pdf(z) - z * (1 - _N.cdf(z))


def whatif(slug: str, cfg: dict, target: float | None = None, classes: str = "all", category: str | None = None,
           region: str | None = None, supplier: str | None = None, extra_lead_days: float = 0,
           adjust_buffer: bool = True, demand_change: float = 0.0) -> dict:
    """Recalculate today's position for every store x product with a change,
    using the standard buffer-stock formulas Pitot plans with, and compare
    with the current rules. It's a recalculation of today's network, not a
    replay of past days."""
    pl, fin = cfg["planning"], cfg["finance"]
    base = positions(slug)
    p = base.copy()
    sel = pd.Series(True, index=p.index)
    if category:
        sel &= p["category"] == category
    if region:
        sel &= p["region"] == region
    if classes in ("A", "B", "C"):
        sel &= p["sales_class"] == classes
    p = p[sel].copy()
    if p.empty:
        raise ValueError("No products match that choice")

    def measure(df, target_override, lead_extra, adjust, demand):
        f = df["forecast_daily"] * (1 + demand)
        sig = df["sigma_daily"] * (1 + max(demand, 0) * 0.5)
        lead_extra_s = pd.Series(0.0, index=df.index)
        if lead_extra:
            m = (df["supplier_code"] == supplier) if supplier else pd.Series(True, index=df.index)
            lead_extra_s[m] = lead_extra
        cover_plan = df["lead_days"] + pl["review_days"] + (lead_extra_s if adjust else 0)
        cover_real = df["lead_days"] + pl["review_days"] + lead_extra_s
        st = df["service_target"] if target_override is None else pd.Series(target_override, index=df.index)
        z_plan = st.map(_N.inv_cdf)
        ss = z_plan * sig * cover_plan.pow(0.5)
        # Buffer not adjusted for slower delivery: the extra days eat into it.
        effective = ss - (0 if adjust else f * lead_extra_s)
        z_eff = (effective / (sig * cover_real.pow(0.5))).clip(-3, 4)
        short_units_cycle = sig * cover_real.pow(0.5) * z_eff.map(_loss)
        per_week = 7 / pl["review_days"]
        lost_week = float((short_units_cycle * per_week * df["price"]).sum())
        order_up_to = f * cover_plan + ss
        avg_stock = (ss.clip(lower=0) + f * pl["review_days"] / 2)
        stock_value = float((avg_stock * df["unit_cost"]).sum())
        weights = f * df["price"]
        fill = float((z_eff.map(_N.cdf) * weights).sum() / weights.sum())
        days = float(avg_stock.sum() / f.sum())
        return dict(shelves=fill, lost_week=lost_week, stock=stock_value, days=days,
                    buffer=float((ss.clip(lower=0) * df["unit_cost"]).sum()),
                    order_up_to=float((order_up_to * df["unit_cost"]).sum()))

    now = measure(p, None, 0, True, 0.0)
    new = measure(p, target, extra_lead_days, adjust_buffer, demand_change)
    margin, hold = fin["gross_margin"], fin["holding_cost_per_year"]
    sales_protected = now["lost_week"] - new["lost_week"]
    gain = sales_protected * margin
    cost = (new["stock"] - now["stock"]) * hold / 52
    return dict(scope=dict(lines=int(len(p)), products=int(p["sku_code"].nunique()), stores=int(p["store_code"].nunique())),
                now=now, new=new, sales_protected_week=sales_protected, margin_week=gain, holding_week=cost,
                net_week=gain - cost, margin_rate=margin, holding_rate=hold)
