"""Pitot, the first application on the Eidact layer.

Reads the core model, works out each store x product's position, and turns
the gaps into plays: one decision that covers many stores.

    position  forecast, buffer stock, days of stock, sales at risk, extra stock
    plays     move stock between stores first, then order, then discount
    tasks     shelf checks for stock that should be selling but isn't

The forecast here is deliberately simple (a weighted recent average of
stockout-corrected sales). The LightGBM forecast from the earlier Pitot repo
replaces `forecast()` without changing anything else.

Run through eidact.build, which saves the plays to Postgres.
"""
import json
import math
from datetime import datetime, timedelta
from statistics import NormalDist

import pandas as pd

from .db import load_yaml

APP_DDL = """
CREATE SCHEMA IF NOT EXISTS app;
CREATE OR REPLACE TABLE app.position (store_code TEXT, sku_code TEXT, as_of DATE, on_hand DOUBLE, on_order DOUBLE,
  stock_estimated BOOLEAN, forecast_daily DOUBLE, sigma_daily DOUBLE, sales_class TEXT, service_target DOUBLE,
  lead_days DOUBLE, safety_stock DOUBLE, order_up_to DOUBLE, need_units DOUBLE, days_of_stock DOUBLE,
  runs_out_before_delivery BOOLEAN, units_at_risk DOUBLE, sales_at_risk DOUBLE, excess_units DOUBLE,
  excess_value DOUBLE, stock_value DOUBLE, never_sells BOOLEAN, price DOUBLE, unit_cost DOUBLE);
"""
# Plays, lines and tasks go to Postgres (eidact/plays.py), where decisions live.


def _z(p: float) -> float:
    return NormalDist().inv_cdf(p)


def forecast(daily: pd.DataFrame, as_of, cfg) -> pd.DataFrame:
    """Daily forecast per store x product from stockout-corrected sales."""
    w = cfg["planning"]
    long = daily[daily["date"] > as_of - timedelta(days=w["forecast_days"])]
    short = daily[daily["date"] > as_of - timedelta(days=w["recent_days"])]
    g_long = long.groupby(["store_code", "sku_code"])["corrected_units"].agg(["mean", "std"])
    g_short = short.groupby(["store_code", "sku_code"])["corrected_units"].mean()
    out = g_long.rename(columns={"mean": "long", "std": "sigma_daily"})
    out["short"] = g_short
    rw = w["recent_weight"]
    out["forecast_daily"] = (rw * out["short"] + (1 - rw) * out["long"]).clip(lower=0.05)
    out["sigma_daily"] = out["sigma_daily"].fillna(0).clip(lower=0.3)
    return out.reset_index()[["store_code", "sku_code", "forecast_daily", "sigma_daily", "short", "long"]]


def build_position(con, cfg) -> pd.DataFrame:
    as_of = con.execute("SELECT max(date) FROM core.stock_daily").fetchone()[0]
    daily = con.execute("SELECT store_code, sku_code, date, units, corrected_units FROM core.stock_daily").df()
    daily["date"] = pd.to_datetime(daily["date"]).dt.date
    f = forecast(daily, as_of, cfg)

    latest = con.execute("""SELECT store_code, sku_code, on_hand, stock_estimated FROM core.stock_daily
                            WHERE date = (SELECT max(date) FROM core.stock_daily)""").df()
    quiet = con.execute("""
        SELECT store_code, sku_code,
               sum(CASE WHEN date > max_d - 9 THEN units ELSE 0 END) AS last9,
               avg(CASE WHEN date <= max_d - 9 AND date > max_d - 37 THEN units END) AS before
        FROM core.stock_daily, (SELECT max(date) AS max_d FROM core.stock_daily)
        GROUP BY ALL""").df()
    prod = con.execute("""SELECT p.sku_code, p.price, p.unit_cost, p.case_size, p.supplier_code,
                                 coalesce(ceil(s.real_lead_days), s.promised_lead_days) AS lead_days
                          FROM core.product p JOIN core.supplier s USING (supplier_code)""").df()
    on_order = con.execute(f"""SELECT store_code, sku_code, sum(qty) AS on_order FROM core.open_order
                               WHERE expected_date > DATE '{as_of}' GROUP BY ALL""").df()
    value = con.execute("""SELECT sku_code, sum(net_sales) AS v FROM core.sales_daily GROUP BY 1 ORDER BY 2 DESC""").df()
    value["cum"] = value["v"].cumsum() / value["v"].sum()
    value["sales_class"] = value["cum"].map(lambda c: "A" if c <= 0.80 else ("B" if c <= 0.95 else "C"))

    p = (latest.merge(f, on=["store_code", "sku_code"], how="left")
               .merge(quiet, on=["store_code", "sku_code"], how="left")
               .merge(prod, on="sku_code", how="left")
               .merge(on_order, on=["store_code", "sku_code"], how="left")
               .merge(value[["sku_code", "sales_class"]], on="sku_code", how="left"))
    pl = cfg["planning"]
    p["on_order"] = p["on_order"].fillna(0)
    p["on_hand"] = p["on_hand"].clip(lower=0).astype(float)
    p["sales_class"] = p["sales_class"].fillna("C")
    p["service_target"] = p["sales_class"].map(pl["service_target"])
    p["never_sells"] = (p["on_hand"] > 0) & (p["last9"] == 0) & (p["before"] > 0.5)
    p.loc[p["never_sells"], "forecast_daily"] = p.loc[p["never_sells"], "long"]
    cover = p["lead_days"] + pl["review_days"]
    p["safety_stock"] = p["service_target"].map(_z) * p["sigma_daily"] * cover.pow(0.5)
    p["order_up_to"] = p["forecast_daily"] * cover + p["safety_stock"]
    p["need_units"] = (p["order_up_to"] - p["on_hand"] - p["on_order"]).clip(lower=0)
    p["days_of_stock"] = p["on_hand"] / p["forecast_daily"]
    p["runs_out_before_delivery"] = (p["on_hand"] + p["on_order"]) < p["forecast_daily"] * p["lead_days"]
    p["units_at_risk"] = (p["forecast_daily"] * p["lead_days"] - p["on_hand"] - p["on_order"]).clip(lower=0)
    p["sales_at_risk"] = p["units_at_risk"] * p["price"]
    p["excess_units"] = (p["on_hand"] - p["forecast_daily"] * pl["max_cover_days"]).clip(lower=0)
    p["excess_value"] = p["excess_units"] * p["unit_cost"]
    p["stock_value"] = p["on_hand"] * p["unit_cost"]
    p["as_of"] = as_of
    cols = ["store_code", "sku_code", "as_of", "on_hand", "on_order", "stock_estimated", "forecast_daily",
            "sigma_daily", "sales_class", "service_target", "lead_days", "safety_stock", "order_up_to",
            "need_units", "days_of_stock", "runs_out_before_delivery", "units_at_risk", "sales_at_risk",
            "excess_units", "excess_value", "stock_value", "never_sells", "price", "unit_cost"]
    return p[cols + ["case_size", "supplier_code"]]


def _and(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _round_case(q, case):
    return int(math.ceil(q / case) * case) if q > 0 else 0


def build_plays(con, pos: pd.DataFrame, cfg):
    pl, ao = cfg["planning"], cfg["auto_order"]
    stores = con.execute("SELECT store_code, store_name, region FROM core.store").df().set_index("store_code")
    prods = con.execute("SELECT sku_code, product_name, category FROM core.product").df().set_index("sku_code")
    sups = con.execute("SELECT * FROM core.supplier").df().set_index("supplier_code")
    as_of = pos["as_of"].iloc[0]
    now = datetime.now()
    plays, lines, tasks = [], [], []
    need = pos.set_index(["store_code", "sku_code"])["need_units"].to_dict()
    at_risk = pos.set_index(["store_code", "sku_code"])["units_at_risk"].to_dict()

    def pid(prefix):
        return f"{prefix}-{len(plays) + 1:03d}"

    # 1. Move stock between stores before ordering more.
    for sku, g in pos.groupby("sku_code"):
        short = g[(g["runs_out_before_delivery"]) & (g["need_units"] > 0)].sort_values("sales_at_risk", ascending=False)
        donors = g[(g["excess_units"] >= pl["min_transfer_units"]) & (~g["never_sells"]) & (~g["stock_estimated"])]
        if short.empty or donors.empty:
            continue
        avail = donors.set_index("store_code")["excess_units"].to_dict()
        moves = []
        for _, r in short.iterrows():
            want = math.ceil(min(r["need_units"], r["order_up_to"]))
            for d in sorted(avail, key=avail.get, reverse=True):
                if want < pl["min_transfer_units"]:
                    break
                q = int(min(avail[d], want))
                if q < pl["min_transfer_units"]:
                    continue
                avail[d] -= q
                want -= q
                need[(r["store_code"], sku)] = max(0, need[(r["store_code"], sku)] - q)
                saved = min(q, at_risk[(r["store_code"], sku)])
                at_risk[(r["store_code"], sku)] -= saved
                moves.append(dict(from_store=d, to_store=r["store_code"], qty=q, saved=saved, r=r))
        if not moves:
            continue
        price, cost = g["price"].iloc[0], g["unit_cost"].iloc[0]
        play_id = pid("MOVE")
        to_regions = sorted({stores.at[m["to_store"], "region"] for m in moves})
        from_regions = sorted({stores.at[m["from_store"], "region"] for m in moves})
        name = prods.at[sku, "product_name"]
        protects = sum(m["saved"] for m in moves) * price
        weeks = g.set_index("store_code").loc[list({m["from_store"] for m in moves}), "days_of_stock"].mean() / 7
        lead = g["lead_days"].iloc[0]
        why = (f"{len({m['to_store'] for m in moves})} stores in {', '.join(to_regions)} will run out before the next "
               f"supplier delivery ({lead:.0f} days away). {len({m['from_store'] for m in moves})} stores in "
               f"{', '.join(from_regions)} hold about {weeks:.0f} weeks of the same product. Moving it covers the gap "
               f"without a new order.")
        for i, m in enumerate(moves, 1):
            r = m["r"]
            lines.append(dict(play_id=play_id, line_no=i, action="move", from_store=m["from_store"], to_store=m["to_store"],
                              sku_code=sku, qty=m["qty"], value=m["qty"] * cost, protects=m["saved"] * price,
                              days_before=r["days_of_stock"], days_after=(r["on_hand"] + m["qty"]) / r["forecast_daily"],
                              arrives=(as_of + timedelta(days=pl["transfer_days"])).strftime("%a %d %b")))
        plays.append(dict(play_id=play_id, kind="move", title=f"Move {name} from {_and(from_regions)} to {_and(to_regions)}",
                          why=why, value=sum(m["qty"] for m in moves) * cost, protects=protects, protects_label="sales protected",
                          sku_code=sku, supplier_code=None, region=", ".join(to_regions), stores=len({m['to_store'] for m in moves})))

    # 2. Order the rest from suppliers. Routine lines go out on their own; the rest become a play.
    remaining = pos.copy()
    remaining["need_units"] = [need[(s, k)] for s, k in zip(remaining["store_code"], remaining["sku_code"])]
    remaining["units_at_risk"] = [at_risk[(s, k)] for s, k in zip(remaining["store_code"], remaining["sku_code"])]
    remaining = remaining[remaining["need_units"] > 0].copy()
    remaining["qty"] = [_round_case(q, c) for q, c in zip(remaining["need_units"], remaining["case_size"])]
    remaining["line_value"] = remaining["qty"] * remaining["unit_cost"]
    auto_lines = []
    for sup, g in remaining.groupby("supplier_code"):
        s = sups.loc[sup]
        reliable = (s["on_time_rate"] or 0) >= ao["min_supplier_on_time"]
        routine = g[(g["line_value"] <= ao["max_line_value"]) & reliable & (~g["runs_out_before_delivery"]) & (~g["stock_estimated"])] \
            if ao["enabled"] else g.iloc[0:0]
        review = g.drop(routine.index)
        auto_lines.append(routine.assign(supplier_name=s["supplier_name"]))
        if review.empty:
            continue
        play_id = pid("ORDER")
        urgent = int(review["runs_out_before_delivery"].sum())
        gap = (review["forecast_daily"] * (review["lead_days"] + pl["review_days"]) - review["on_hand"] - review["on_order"]).clip(lower=0)
        review = review.assign(gap=gap)
        protects = gap.clip(upper=review["qty"]) * review["price"]
        reasons = []
        if urgent:
            reasons.append(f"{urgent} store × product lines run out before a new order can land")
        if not reliable:
            reasons.append(f"{s['supplier_name']} delivered on time only {s['on_time_rate']:.0%} of the time recently "
                           f"(real delivery time {s['real_lead_days']:.1f} days against {s['promised_lead_days']} promised)")
        if (review["line_value"] > ao["max_line_value"]).any():
            reasons.append("some lines are above the ₹50,000 routine limit")
        if review["stock_estimated"].any():
            reasons.append("one store's stock was estimated because its file was missing")
        why = "This order needs a person because " + "; ".join(reasons) + "."
        for i, (_, r) in enumerate(review.sort_values("sales_at_risk", ascending=False).iterrows(), 1):
            lines.append(dict(play_id=play_id, line_no=i, action="order", from_store=None, to_store=r["store_code"],
                              sku_code=r["sku_code"], qty=r["qty"], value=r["line_value"],
                              protects=min(r["qty"], r["gap"]) * r["price"],
                              days_before=r["days_of_stock"], days_after=(r["on_hand"] + r["qty"]) / r["forecast_daily"],
                              arrives=(as_of + timedelta(days=float(r["lead_days"]))).strftime("%a %d %b")))
        plays.append(dict(play_id=play_id, kind="order", title=f"Order from {s['supplier_name']}: {review['sku_code'].nunique()} products for {review['store_code'].nunique()} stores",
                          why=why, value=float(review["line_value"].sum()), protects=float(protects.sum()), protects_label="sales protected",
                          sku_code=None, supplier_code=sup, region=None, stores=int(review["store_code"].nunique())))

    # 3. Extra stock with nowhere to go: suggest a discount.
    for sku, g in pos.groupby("sku_code"):
        heavy = g[(g["excess_value"] > 3000) & (~g["never_sells"])]
        if heavy.empty or (g["runs_out_before_delivery"] & (g["need_units"] > 0)).any():
            continue
        name = prods.at[sku, "product_name"]
        price = g["price"].iloc[0]
        markdown = float((heavy["excess_units"] * 0.5 * price * 0.15).sum())
        freed = float((heavy["excess_units"] * 0.5 * g["unit_cost"].iloc[0]).sum())
        play_id = pid("CLEAR")
        regions = sorted({stores.at[x, "region"] for x in heavy["store_code"]})
        weeks = heavy["days_of_stock"].mean() / 7
        for i, (_, r) in enumerate(heavy.iterrows(), 1):
            lines.append(dict(play_id=play_id, line_no=i, action="discount", from_store=r["store_code"], to_store=None,
                              sku_code=sku, qty=round(r["excess_units"]), value=r["excess_units"] * 0.5 * price * 0.15,
                              protects=r["excess_units"] * 0.5 * r["unit_cost"], days_before=r["days_of_stock"],
                              days_after=(r["on_hand"] - r["excess_units"] * 0.5) / r["forecast_daily"], arrives="2 weeks"))
        plays.append(dict(play_id=play_id, kind="clear", title=f"Clear extra {name} in {len(heavy)} {_and(regions)} stores",
                          why=f"These stores hold about {weeks:.0f} weeks of {name}, and no store is short of it. "
                              f"15% off for two weeks should clear about half and free the cash.",
                          value=markdown, protects=freed, protects_label="cash freed", sku_code=sku, supplier_code=None,
                          region=", ".join(regions), stores=len(heavy)))

    # 4. Spikes: ask the planner whether they will last.
    rec = con.execute(f"""
        SELECT s.region, d.sku_code,
               avg(CASE WHEN d.date > DATE '{as_of}' - 14 THEN d.corrected_units END) AS recent,
               avg(CASE WHEN d.date <= DATE '{as_of}' - 14 AND d.date > DATE '{as_of}' - 56 THEN d.corrected_units END) AS usual
        FROM core.stock_daily d JOIN core.store s USING (store_code) GROUP BY ALL""").df()
    rec["ratio"] = rec["recent"] / rec["usual"]
    rec = rec[(rec["ratio"] >= pl["spike_ratio"]) & (rec["usual"] >= 1.5)]
    for _, r in rec.sort_values("ratio", ascending=False).head(3).iterrows():
        name = prods.at[r["sku_code"], "product_name"]
        n = int((stores["region"] == r["region"]).sum())
        plays.append(dict(play_id=pid("ASK"), kind="question",
                          title=f"{name} is selling {r['ratio'] - 1:.0%} above usual in {r['region']}. One-off, or the new normal?",
                          why=f"For the last two weeks, {r['region']} stores sold {r['recent']:.1f} a day per store against "
                              f"{r['usual']:.1f} before. Your answer sets next week's orders for {n} stores.",
                          value=0.0, protects=0.0, protects_label="1 tap to answer", sku_code=r["sku_code"], supplier_code=None,
                          region=r["region"], stores=n))

    # Routine lines: one play per supplier, already approved by the auto-order rule.
    auto = pd.concat(auto_lines) if auto_lines else pd.DataFrame()
    if not auto.empty:
        for sup, g in auto.groupby("supplier_code"):
            play_id = pid("AUTO")
            for i, (_, r) in enumerate(g.iterrows(), 1):
                lines.append(dict(play_id=play_id, line_no=i, action="order", from_store=None, to_store=r["store_code"],
                                  sku_code=r["sku_code"], qty=r["qty"], value=r["line_value"], protects=0.0,
                                  days_before=r["days_of_stock"], days_after=(r["on_hand"] + r["qty"]) / r["forecast_daily"],
                                  arrives=(as_of + timedelta(days=float(r["lead_days"]))).strftime("%a %d %b")))
            plays.append(dict(play_id=play_id, kind="routine", title=f"Routine reorder from {g['supplier_name'].iloc[0]}: {len(g)} lines",
                              why="Every line is under ₹50,000, for normal demand, from a supplier that delivers on time.",
                              value=float(g["line_value"].sum()), protects=0.0, protects_label="routine", sku_code=None,
                              supplier_code=sup, region=None, stores=int(g["store_code"].nunique()), status="auto_approved"))

    # Shelf checks for stock that should be selling but isn't.
    for _, r in pos[pos["never_sells"]].iterrows():
        tasks.append(dict(task_id=f"T-{len(tasks) + 1:03d}", store_code=r["store_code"], sku_code=r["sku_code"], kind="shelf_check",
                          title=f"Is {prods.at[r['sku_code'], 'product_name']} on the shelf?",
                          detail=f"Pitot thinks there are {r['on_hand']:.0f} in the store, but none has sold for 9 days.",
                          play_id=None, status="open", answer=None, done_by=None, done_at=None, created_at=now))
    for sc in pos.loc[pos["stock_estimated"], "store_code"].unique():
        tasks.append(dict(task_id=f"T-{len(tasks) + 1:03d}", store_code=sc, sku_code=None, kind="send_file", title="Send today's stock file",
                          detail="Your stock file didn't arrive, so Pitot estimated today's stock. Please resend it.",
                          play_id=None, status="open", answer=None, done_by=None, done_at=None, created_at=now))

    play_df = pd.DataFrame(plays)
    lim = cfg["roles"]["planner"]["approve_limit"]
    play_df["status"] = play_df.get("status", pd.Series(dtype=object)).fillna("proposed")
    play_df["needs_role"] = ["manager" if v > lim else "planner" for v in play_df["value"]]
    play_df.loc[play_df["kind"] == "routine", "needs_role"] = "auto"
    for c in ("escalated_by", "note", "answer"):
        play_df[c] = None
    auto = play_df["status"] == "auto_approved"
    play_df["decided_by"] = ["pitot" if a else None for a in auto]
    play_df["decided_at"] = pd.Series([now if a else pd.NaT for a in auto], dtype="datetime64[us]")
    play_df["created_at"] = now
    order = {"move": 0, "order": 0, "clear": 1, "question": 2, "routine": 3}
    play_df["sort"] = play_df["kind"].map(order)
    play_df = play_df.sort_values(["sort", "protects"], ascending=[True, False]).reset_index(drop=True)
    play_df["rank"] = range(1, len(play_df) + 1)
    return play_df, pd.DataFrame(lines), pd.DataFrame(tasks)


def run(con, cfg: dict | None = None):
    """Work out positions (kept in DuckDB for the semantic layer) and return
    the plays, their lines and store tasks, with store and product names
    filled in, ready for plays.sync()."""
    cfg = cfg or load_yaml("config/settings.yml")
    con.execute(APP_DDL)
    pos = build_position(con, cfg)
    plays, lines, tasks = build_plays(con, pos, cfg)
    target = [r[0] for r in con.execute("DESCRIBE app.position").fetchall()]
    con.register("tmp", pos[target])
    con.execute("INSERT INTO app.position SELECT * FROM tmp")
    con.unregister("tmp")

    stores = con.execute("SELECT store_code, store_name, region FROM core.store").df().set_index("store_code")
    names = con.execute("SELECT sku_code, product_name FROM core.product").df().set_index("sku_code")["product_name"]
    if not lines.empty:
        for side in ("from", "to"):
            codes = lines[f"{side}_store"]
            lines[f"{side}_name"] = codes.map(stores["store_name"])
            lines[f"{side}_region"] = codes.map(stores["region"])
        lines["product_name"] = lines["sku_code"].map(names)
    if not tasks.empty:
        tasks["store_name"] = tasks["store_code"].map(stores["store_name"])
    as_of = pos["as_of"].iloc[0]
    s = plays.groupby("kind").size().to_dict()
    print(f"  {len(pos)} positions, plays: {s}, {len(tasks)} store tasks")
    return dict(as_of=as_of, plays=plays, lines=lines, tasks=tasks)
