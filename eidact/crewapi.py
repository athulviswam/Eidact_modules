"""The data behind Crew's screens: Today, Coverage, a store's roster, a
decision, People, What-if, and the store manager's team. Rosters are read as
the build drafted them, with approved decisions applied on top."""
from datetime import timedelta

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel

from . import crew, crewflow, insights
from .pg import q, tx
from .workflow import NotAllowed, tenant_settings

router = APIRouter(prefix="/api/crew")
PARTS = [("AM", 0, 13), ("PM", 13, 17), ("Eve", 17, 24)]


def user_dep(req: HttpRequest):
    from .api import current_user, user_any
    return current_user(user_any(req))


def _cfg(u):
    with tx() as c:
        return tenant_settings(c, u.tenant_id)


def _planner(u):
    if u.role == "store_manager":
        raise HTTPException(403, "Store managers see their own team instead")
    if not u.has("view_network"):
        raise HTTPException(403, "Your role can't see rosters")


def base(slug: str) -> dict:
    """The build's roster tables, cached until the next build."""
    def make():
        try:
            meta = insights._df(slug, "SELECT * FROM app.crew_meta").iloc[0]
        except Exception:
            return None
        stores = insights._df(slug, "SELECT * FROM core.store ORDER BY store_code")
        need = insights._df(slug, "SELECT * FROM app.crew_need")
        shifts = insights._df(slug, "SELECT * FROM app.crew_shift")
        staff = insights._df(slug, "SELECT * FROM app.crew_staff")
        staff["home_store"] = staff["home_store"].str.upper()
        staff["role"] = staff["role"].str.strip().str.lower()
        staff["part_time"] = staff["part_time"].fillna("no").str.lower().isin(["yes", "y", "true", "1"])
        try:
            leave = insights._df(slug, "SELECT * FROM raw.leave")
        except Exception:
            leave = pd.DataFrame(columns=["staff_id", "start_date", "end_date", "status", "reason"])
        for col, d in (("opens", 8), ("closes", 23)):
            if col not in stores.columns:
                stores[col] = d
            stores[col] = pd.to_numeric(stores[col], errors="coerce").fillna(d).astype(int)
        return dict(week_start=pd.Timestamp(meta["week_start"]).date(), as_of=pd.Timestamp(meta["as_of"]).date(), stores=stores,
                    need=need, shifts=shifts.rename(columns={"store_code": "store", "start_h": "start", "end_h": "end"}).to_dict("records"),
                    staff=staff, leave=leave)
    b = insights._cached(slug, "crew_base", make)
    if b is None:
        raise HTTPException(409, "Crew isn't set up yet: upload staff.xlsx and bills.xlsx, then run a build")
    return b


def roster(u, b, which=("approved",)):
    ds = crewflow.decisions(u.tenant_id, b["week_start"])
    return crewflow.apply(b["shifts"], ds, which), ds


def cover(b, shifts, stores=None) -> pd.DataFrame:
    """Need against people on the floor, every store x day x hour."""
    nd = b["need"] if stores is None else b["need"][b["need"]["store_code"].isin(stores)]
    roles = dict(zip(b["staff"]["staff_id"], b["staff"]["role"]))
    rows = []
    for s in shifts:
        if stores is not None and s["store"] not in stores:
            continue
        rx = (s.get("role") or roles.get(s["staff_id"])) == "pharmacist"
        for h in range(int(s["start"]), int(s["end"])):
            rows.append((s["store"], int(s["day"]), h, 1, int(rx)))
    on = pd.DataFrame(rows, columns=["store_code", "dow", "hour", "on", "rx"]).groupby(["store_code", "dow", "hour"]).sum().reset_index() \
        if rows else pd.DataFrame(columns=["store_code", "dow", "hour", "on", "rx"])
    cv = nd.merge(on, on=["store_code", "dow", "hour"], how="left").fillna({"on": 0, "rx": 0})
    cv["on"], cv["rx"] = cv["on"].astype(int), cv["rx"].astype(int)
    cv["short"] = (cv["need"] - cv["on"]).clip(lower=0)
    cv["over"] = (cv["on"] - cv["need"]).clip(lower=0)
    return cv


def dview(u, d, cfg):
    out = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in d.items() if k not in ("tenant_id", "decision_key")}
    out["actions"] = crewflow.allowed(u, d, cfg)
    return out


def _scope(b, region=None, store=None):
    st = b["stores"]
    if region:
        st = st[st["region"] == region]
    if store:
        st = st[st["store_code"] == store]
    return list(st["store_code"])


def _filters(b):
    st = b["stores"]
    return dict(regions=[dict(name=r, stores=[dict(code=x.store_code, name=x.store_name) for x in g.itertuples()]) for r, g in st.groupby("region")],
                roles=["pharmacist", "store assistant", "cashier"], days=[crew.dlabel(b["week_start"] + timedelta(days=d)) for d in range(7)])


# --- Today --------------------------------------------------------------------------------
@router.get("/today")
def today(region: str | None = None, store: str | None = None, day: int | None = None, u=Depends(user_dep)):
    _planner(u)
    cfg, b = _cfg(u), base(u.tenant_slug)
    scope = _scope(b, region, store)
    shifts, ds = roster(u, b)
    cv = cover(b, shifts, scope)
    cv0 = cover(b, b["shifts"], scope)
    if day is not None:
        cv, cv0 = cv[cv["dow"] == day], cv0[cv0["dow"] == day]
    mine = [d for d in ds if (d["store_code"] in scope or (d["store_code"] is None and not (region or store)))
            and (day is None or day in [crew.DAY.index(x) for x in (d["days"] or "").split(", ") if x])]
    open_ = [d for d in mine if d["status"] == "proposed"]
    closes = sum(max(d["options"][d["chosen"]]["fills"], 0) for d in open_ + [d for d in mine if d["status"] == "escalated"])
    pay = sum(max(d["options"][d["chosen"]]["cost"], 0) for d in open_ + [d for d in mine if d["status"] == "escalated"])
    open_h = len(cv)
    region_of = dict(zip(b["stores"]["store_code"], b["stores"]["region"]))
    by_region = cv.assign(region=cv["store_code"].map(region_of)).groupby("region")["short"].sum().sort_values(ascending=False)
    store_short = cv.groupby("store_code")["short"].sum()
    pay_week = 0.0
    hours_of = {}
    for s in shifts:
        hours_of[s["staff_id"]] = hours_of.get(s["staff_id"], 0) + s["end"] - s["start"]
    st = b["staff"]
    for r in st[st["home_store"].isin(scope)].itertuples():
        pay_week += (hours_of.get(r.staff_id, 0) if r.part_time else max(r.contract_hours, hours_of.get(r.staff_id, 0))) * r.hourly_rate
    return dict(
        week_start=b["week_start"].isoformat(), as_of=b["as_of"].isoformat(), days=_filters(b)["days"], filters=_filters(b),
        picked={k: v for k, v in dict(region=region, store=store, day=day).items() if v is not None},
        decisions=[dview(u, d, cfg) for d in mine],
        tiles=dict(short=int(cv["short"].sum()), short_draft=int(cv0["short"].sum()), over=int(cv["over"].sum()),
                   short_stores=int((store_short > 0).sum()), stores=len(scope), closes=float(closes), pay=float(pay),
                   rx_cover=float((cv["rx"] > 0).sum() / open_h) if open_h else 1.0, rx_gaps=int((cv["rx"] == 0).sum()),
                   rx_gap_stores=int(cv[cv["rx"] == 0]["store_code"].nunique()), pay_week=pay_week,
                   people=int(st["home_store"].isin(scope).sum()), shifts=sum(1 for s in shifts if s["store"] in scope),
                   need_hours=int(cv["need"].sum()), on_hours=int(cv["on"].sum())),
        by_region=[dict(region=k, short=int(v)) for k, v in by_region.items()],
        limit=crewflow.limit(u, cfg),
        approved=dict(n=sum(1 for d in mine if d["status"] == "approved"), hours=float(sum(max(d["hours"], 0) for d in mine if d["status"] == "approved")),
                      pay=float(sum(max(d["cost"], 0) for d in mine if d["status"] == "approved"))))


# --- Coverage -----------------------------------------------------------------------------
@router.get("/coverage")
def coverage(view: str = "approved", region: str | None = None, u=Depends(user_dep)):
    _planner(u)
    b = base(u.tenant_slug)
    which = {"draft": (), "approved": ("approved",), "all": ("approved", "proposed", "escalated")}.get(view, ("approved",))
    shifts, ds = roster(u, b, which)
    scope = _scope(b, region)
    cv = cover(b, shifts, scope)
    cells = []
    for (s, d), g in cv.groupby(["store_code", "dow"]):
        for name, a, z in PARTS:
            p = g[(g["hour"] >= a) & (g["hour"] < z)]
            if p.empty:
                continue
            cells.append(dict(store=s, day=int(d), part=name, short=int(p["short"].sum()), over=int(p["over"].sum()),
                              rx_gap=int((p["rx"] == 0).sum()), need=int(p["need"].sum()), on=int(p["on"].sum()),
                              peak=float(p["customers"].max())))
    st = b["stores"][b["stores"]["store_code"].isin(scope)]
    tot = cv.groupby("store_code")[["short", "over", "need", "on"]].sum()
    rxg = cv[cv["rx"] == 0].groupby("store_code").size()
    return dict(week_start=b["week_start"].isoformat(), view=view, days=_filters(b)["days"], parts=[p[0] for p in PARTS],
                stores=[dict(code=r.store_code, name=r.store_name, region=r.region, short=int(tot.loc[r.store_code, "short"]),
                             over=int(tot.loc[r.store_code, "over"]), rx_gap=int(rxg.get(r.store_code, 0))) for r in st.itertuples()],
                cells=cells, filters=_filters(b),
                tiles=dict(need=int(cv["need"].sum()), on=int(cv["on"].sum()), short=int(cv["short"].sum()), over=int(cv["over"].sum()),
                           rx_gap=int((cv["rx"] == 0).sum()), short_stores=int((tot["short"] > 0).sum()), shifts=sum(1 for s in shifts if s["store"] in scope),
                           people=int(b["staff"]["home_store"].isin(scope).sum())),
                open=[dict(decision_id=d["decision_id"], store=d["store_code"], title=d["title"], status=d["status"], kind=d["kind"],
                           hours=d["hours"], cost=d["cost"]) for d in ds if d["status"] in ("proposed", "escalated")])


# --- one store's roster -------------------------------------------------------------------
def _person_rows(b, shifts, store):
    st = b["staff"]
    ids = set(st[st["home_store"] == store]["staff_id"]) | {s["staff_id"] for s in shifts if s["store"] == store}
    out = []
    for sid in ids:
        mine = [s for s in shifts if s["staff_id"] == sid]
        r = st[st["staff_id"] == sid]
        info = r.iloc[0].to_dict() if len(r) else dict(name=next((s.get("name") for s in mine), "Agency"), role=next((s.get("role") for s in mine), ""),
                                                       contract_hours=0, part_time=False, home_store=None, skills="", hourly_rate=0)
        week = {}
        for s in mine:
            week[int(s["day"])] = dict(store=s["store"], start=int(s["start"]), end=int(s["end"]), changed_by=s.get("changed_by"))
        out.append(dict(staff_id=sid, name=info["name"], role=info["role"], home_store=info.get("home_store"), contract=float(info["contract_hours"] or 0),
                        part_time=bool(info.get("part_time")), skills=str(info.get("skills") or ""), week=week,
                        hours=float(sum(v["end"] - v["start"] for v in week.values())), agency=str(sid).startswith("AGENCY")))
    order = {"pharmacist": 0, "store assistant": 1, "cashier": 2}
    return sorted(out, key=lambda p: (p["home_store"] != store, p["agency"], order.get(p["role"], 3), p["staff_id"]))


@router.get("/roster/{store}")
def store_roster(store: str, day: int = 5, u=Depends(user_dep)):
    _planner(u)
    cfg, b = _cfg(u), base(u.tenant_slug)
    store = store.upper()
    if store not in set(b["stores"]["store_code"]):
        raise HTTPException(404, "No such store")
    shifts, ds = roster(u, b)
    with_open, _ = roster(u, b, ("approved", "proposed", "escalated"))
    cv, cv2 = cover(b, shifts, [store]), cover(b, with_open, [store])
    srow = b["stores"][b["stores"]["store_code"] == store].iloc[0]
    days = []
    for d in range(7):
        g = cv[cv["dow"] == d]
        days.append(dict(day=d, label=crew.dlabel(b["week_start"] + timedelta(days=d)), need=int(g["need"].sum()), on=int(g["on"].sum()),
                         short=int(g["short"].sum()), over=int(g["over"].sum()), customers=float(g["customers"].sum())))
    g, g2 = cv[cv["dow"] == day].sort_values("hour"), cv2[cv2["dow"] == day].sort_values("hour")
    people = _person_rows(b, shifts, store)
    proposed = [s for s in with_open if s.get("changed_by") and s["store"] == store and s not in shifts]
    st = b["staff"]
    leave = b["leave"]
    lv = []
    for r in leave.merge(st[["staff_id", "name", "home_store"]], on="staff_id").itertuples():
        if r.home_store == store:
            lv.append(dict(name=r.name, start=str(r.start_date)[:10], end=str(r.end_date)[:10], status=r.status, reason=r.reason))
    maxh = cfg["crew"]["max_hours_week"]
    rules = [dict(ok=bool((cv["rx"] > 0).all()), text="A pharmacist on duty every hour the store is open",
                  sub="" if (cv["rx"] > 0).all() else f"{int((cv['rx'] == 0).sum())} hours without one"),
             dict(ok=all(p["hours"] <= maxh for p in people if not p["agency"]), text=f"Nobody over {maxh} hours a week",
                  sub=", ".join(f"{p['name']} is at {p['hours']:.0f}" for p in people if p["hours"] >= maxh) or ""),
             dict(ok=True, text=f"{cfg['crew']['min_rest_hours']} hours' rest between shifts", sub=""),
             dict(ok=all(sum(1 for d in p["week"] if d >= 5) < 2 or p["part_time"] for p in people), text="Weekends shared fairly",
                  sub=", ".join(p["name"] for p in people if sum(1 for d in p["week"] if d >= 5) == 2 and not p["part_time"]) + " work both weekend days" if any(sum(1 for d in p["week"] if d >= 5) == 2 and not p["part_time"] for p in people) else "")]
    return dict(store=dict(code=store, name=srow["store_name"], region=srow["region"], opens=int(srow["opens"]), closes=int(srow["closes"])),
                week_start=b["week_start"].isoformat(), day=day, days=days,
                hours=[dict(hour=int(r.hour), customers=float(r.customers), need=int(r.need), on=int(r.on), rx=int(r.rx),
                            after=int(g2[g2["hour"] == r.hour]["on"].iloc[0])) for r in g.itertuples()],
                people=people, proposed=proposed, leave=lv, rules=rules,
                totals=dict(need=int(cv["need"].sum()), on=int(cv["on"].sum()), short=int(cv["short"].sum()), over=int(cv["over"].sum())),
                decisions=[dview(u, d, cfg) for d in ds if d["store_code"] == store])


# --- a decision -----------------------------------------------------------------------------
@router.get("/decisions/{did}")
def decision(did: str, u=Depends(user_dep)):
    _planner(u)
    cfg, b = _cfg(u), base(u.tenant_slug)
    with tx() as c:
        try:
            d = crewflow.get(c, u.tenant_id, did)
        except KeyError:
            raise HTTPException(404, "No such decision")
        hist = q(c, "SELECT logged_at, user_name, role, action, detail FROM audit_log WHERE tenant_id = %s AND play_id = %s ORDER BY logged_at",
                 [u.tenant_id, did])
    out = dview(u, d, cfg)
    out["history"] = [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in h.items()} for h in hist]
    out["week_start"] = b["week_start"].isoformat()
    # hour by hour for the store and days it touches: needed, on the roster now, with each option
    if d["store_code"]:
        shifts, ds = roster(u, b)
        days = [crew.DAY.index(x) for x in (d["days"] or "").split(", ") if x]
        now = cover(b, shifts, [d["store_code"]])
        tables = []
        for i, opt in enumerate(d["options"]):
            test = crewflow.apply(shifts, [dict(d, status="approved", chosen=i)], ("approved",)) if d["status"] != "approved" else shifts
            tables.append(cover(b, test, [d["store_code"]]))
        grid = []
        for day in days:
            g = now[now["dow"] == day].sort_values("hour")
            hrs = [int(h) for h in g["hour"]]
            lo = [h for h in hrs if g[g["hour"] == h]["short"].iloc[0] > 0] or hrs
            a, z = max(min(lo) - 1, min(hrs)), min(max(lo) + 2, max(hrs) + 1)
            gg = g[(g["hour"] >= a) & (g["hour"] < z)]
            grid.append(dict(day=day, label=crew.dlabel(b["week_start"] + timedelta(days=day)), hours=[int(h) for h in gg["hour"]],
                             need=[int(x) for x in gg["need"]], now=[int(x) for x in gg["on"]],
                             options=[[int(t[(t["dow"] == day) & (t["hour"] == h)]["on"].iloc[0]) for h in gg["hour"]] for t in tables],
                             customers=[float(x) for x in gg["customers"]]))
        out["grid"] = grid
        srow = b["stores"][b["stores"]["store_code"] == d["store_code"]].iloc[0]
        out["store"] = dict(code=d["store_code"], name=srow["store_name"], region=srow["region"])
    return out


class Act(BaseModel):
    text: str = ""
    option: int | None = None


@router.post("/decisions/{did}/{action}")
def decision_act(did: str, action: str, body: Act, req: HttpRequest, u=Depends(user_dep)):
    from .api import client_ip
    if action not in ("approve", "reject", "escalate"):
        raise HTTPException(404, "Unknown action")
    try:
        d = crewflow.act(u, did, action, body.text, body.option, client_ip(req))
    except KeyError:
        raise HTTPException(404, "No such decision")
    except NotAllowed as e:
        raise HTTPException(403, str(e))
    return dview(u, d, _cfg(u))


# --- People -------------------------------------------------------------------------------
@router.get("/people")
def people(region: str | None = None, store: str | None = None, role: str | None = None, u=Depends(user_dep)):
    _planner(u)
    cfg, b = _cfg(u), base(u.tenant_slug)
    scope = set(_scope(b, region, store))
    shifts, _ = roster(u, b)
    st = b["staff"]
    st = st[st["home_store"].isin(scope)]
    if role:
        st = st[st["role"] == role]
    hours, weekend, days = {}, {}, {}
    for s in shifts:
        h = s["end"] - s["start"]
        hours[s["staff_id"]] = hours.get(s["staff_id"], 0) + h
        days[s["staff_id"]] = days.get(s["staff_id"], 0) + 1
        if s["day"] >= 5:
            weekend[s["staff_id"]] = weekend.get(s["staff_id"], 0) + 1
    lv = {}
    for r in b["leave"].itertuples():
        lv.setdefault(r.staff_id, []).append(dict(start=str(r.start_date)[:10], end=str(r.end_date)[:10], status=r.status))
    maxh = cfg["crew"]["max_hours_week"]
    out = []
    for r in st.itertuples():
        h = hours.get(r.staff_id, 0)
        ot = max(0, h - r.contract_hours) if not r.part_time else 0
        flags = []
        if h >= maxh:
            flags.append(["amber", f"At {maxh} h next week"])
        if r.weekends_last4 is not None and r.weekends_last4 >= 4:
            flags.append(["red", f"{int(r.weekends_last4)} weekends in a row"])
        if r.part_time and h < r.contract_hours:
            flags.append(["blue", f"{r.contract_hours - h:.0f} h free in contract"])
        for x in lv.get(r.staff_id, []):
            flags.append(["purple", f"Leave {x['start'][5:]}" + ("" if x["start"] == x["end"] else f" to {x['end'][5:]}") + (" asked" if x["status"] == "requested" else "")])
        out.append(dict(staff_id=r.staff_id, name=r.name, role=r.role, store=r.home_store, contract=float(r.contract_hours), hours=float(h),
                        part_time=bool(r.part_time), rate=float(r.hourly_rate), skills=[x.strip() for x in str(r.skills or "").split(",") if x.strip() and x != "nan"],
                        overtime=float(ot), weekends=int(weekend.get(r.staff_id, 0)), weekends_last4=int(r.weekends_last4 or 0),
                        days=int(days.get(r.staff_id, 0)), flags=flags))
    rank = {"red": 0, "amber": 1, "purple": 2, "blue": 3}
    out.sort(key=lambda p: (min([rank.get(f[0], 4) for f in p["flags"]] or [5]), p["store"], p["name"]))
    wk = [0] * 5
    for p in out:
        wk[min(p["weekends_last4"], 4)] += 1
    return dict(week_start=b["week_start"].isoformat(), filters=_filters(b), picked={k: v for k, v in dict(region=region, store=store, role=role).items() if v},
                people=out, weekends=wk, max_hours=maxh,
                tiles=dict(n=len(out), rx=sum(1 for p in out if p["role"] == "pharmacist"), hours=sum(p["hours"] for p in out),
                           contract=sum(p["contract"] for p in out), overtime=sum(p["overtime"] for p in out),
                           at_limit=sum(1 for p in out if p["hours"] >= maxh), free_part=sum(max(p["contract"] - p["hours"], 0) for p in out if p["part_time"])))


# --- What-if ----------------------------------------------------------------------------------
class WhatIf(BaseModel):
    region: str | None = None
    store: str | None = None
    customers_per_person: float | None = None
    change: float = 0.0
    part_timers: int = 0


_data_cache: dict = {}


def _plan_data(slug, cfg):
    import duckdb
    from .db import analytics_path
    import os
    ino = os.stat(analytics_path(slug)).st_ino
    hit = _data_cache.get(slug)
    if hit and hit[0] == ino:
        return hit[1]
    con = duckdb.connect(str(analytics_path(slug)), read_only=True)
    try:
        data = crew.load(con, cfg)
        as_of = con.execute("SELECT max(date) FROM core.stock_daily").fetchone()[0]
    finally:
        con.close()
    _data_cache[slug] = (ino, (data, as_of))
    return data, as_of


@router.post("/whatif")
def whatif(body: WhatIf, u=Depends(user_dep)):
    _planner(u)
    cfg = _cfg(u)
    if body.customers_per_person is not None and not 10 <= body.customers_per_person <= 80:
        raise HTTPException(400, "Choose between 10 and 80 customers an hour per person")
    if not -0.5 <= body.change <= 1.0 or not 0 <= body.part_timers <= 20:
        raise HTTPException(400, "That change is outside what Crew can sensibly estimate")
    data, as_of = _plan_data(u.tenant_slug, cfg)
    b = base(u.tenant_slug)
    scope = _scope(b, body.region, body.store)
    sub = dict(data, stores=data["stores"][data["stores"]["store_code"].isin(scope)],
               staff=data["staff"][data["staff"]["home_store"].isin(scope)])
    cpp = body.customers_per_person or cfg["crew"]["customers_per_person"]

    def measure(per, change, extra):
        per_store = {}
        if extra:
            ranked = sorted(scope)
            for k in range(extra):
                per_store[ranked[k % len(ranked)]] = per_store.get(ranked[k % len(ranked)], 0) + 1
        res = crew.plan(sub, cfg, as_of, per_person=per, change=change, extra_part_timers=per_store)
        cv = res["coverage"]
        picks = [d["options"][0] for d in res["decisions"]]
        peak = cv.assign(counter=(cv["on_floor"] - cv["rx_on"]).clip(lower=1))
        peak = peak.assign(load=peak["customers"] / peak["counter"])
        by_store = cv.groupby("store_code")["need"].sum()
        return dict(need=int(cv["need"].sum()), short=int(cv["short"].sum()), over=int(cv["over"].sum()),
                    fix_pay=float(sum(max(p["cost"], 0) for p in picks)), fix_hours=float(sum(max(p["fills"], 0) for p in picks)),
                    agency=float(sum(p["cost"] for p in picks if p["kind"] == "agency")),
                    people=round(cv["need"].sum() / 44, 1), decisions=len(res["decisions"]),
                    busiest=round(float(peak["load"].quantile(0.95)), 1), by_store=by_store.to_dict())
    now = measure(cfg["crew"]["customers_per_person"], 0.0, 0)
    new = measure(cpp, body.change, body.part_timers)
    # the trade-off: hours needed at each service level (need only, quick)
    cust = crew.customers(sub["bills"], crew.week_after(as_of), cfg, body.change)
    curve = []
    for p in (20, 25, 30, 35, 40, 45, 50):
        nd = crew.need(cust, sub["stores"], cfg, p)
        curve.append(dict(per=p, need=int(nd["need"].sum())))
    names = dict(zip(b["stores"]["store_code"], b["stores"]["store_name"]))
    moves = sorted(((s, new["by_store"].get(s, 0) - now["by_store"].get(s, 0)) for s in scope), key=lambda x: -x[1])
    for m in (now, new):
        m.pop("by_store")
    return dict(scope=dict(stores=len(scope), people=int(len(sub["staff"]))), now=now, new=new, curve=curve,
                per=cpp, base_per=cfg["crew"]["customers_per_person"],
                moves=[dict(store=s, name=names.get(s, s), hours=int(h)) for s, h in moves if h])


@router.get("/rules")
def rules(u=Depends(user_dep)):
    _planner(u)
    return dict(crew=_cfg(u)["crew"])


# --- the store manager's team ------------------------------------------------------------------
@router.get("/store")
def my_store(u=Depends(user_dep)):
    if u.role != "store_manager" or not u.store:
        raise HTTPException(403, "This page is for store managers")
    cfg, b = _cfg(u), base(u.tenant_slug)
    shifts, ds = roster(u, b)
    cv = cover(b, shifts, [u.store])
    days = []
    for d in range(7):
        g = cv[cv["dow"] == d]
        days.append(dict(label=crew.dlabel(b["week_start"] + timedelta(days=d)), need=int(g["need"].sum()), on=int(g["on"].sum()),
                         short=int(g["short"].sum())))
    people = _person_rows(b, shifts, u.store)
    return dict(store=u.store, week_start=b["week_start"].isoformat(), days=days, people=people,
                changes=[dict(title=d["title"], status=d["status"], decided_name=d["decided_name"]) for d in ds if d["store_code"] == u.store and d["status"] in ("approved", "proposed", "escalated")],
                leave=[dict(name=r.name, start=str(r.start_date)[:10], end=str(r.end_date)[:10], status=r.status)
                       for r in b["leave"].merge(b["staff"][["staff_id", "name", "home_store"]], on="staff_id").itertuples() if r.home_store == u.store])
