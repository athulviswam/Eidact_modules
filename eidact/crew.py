"""Crew, the second application on the Eidact layer: store staffing.

For the week after the data date it works out, store by store:

    need       customers expected each hour, from the stores' bills, and the
               people that takes: a pharmacist whenever the store is open, plus
               one person for every N customers an hour at the counter
    draft      a roster that keeps every rule: contract hours, the weekly
               limit, days off, leave, rest between shifts, weekends shared
    decisions  what's left: pharmacist gaps, short hours, part-time hours to
               trim, leave to approve. Each comes with the ways to do it and
               the one Crew would pick, for a person to approve.

Run through eidact.build, which saves the decisions to Postgres. The same
functions answer the What-if screen with changed rules.
"""
import math
from datetime import date, timedelta

import pandas as pd

DAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
COUNTER = ("store assistant", "cashier")


def hname(h: int) -> str:
    h = int(h) % 24
    return f"{(h - 1) % 12 + 1} {'am' if h < 12 else 'pm'}"


def span(a: int, b: int) -> str:
    return f"{hname(a)}–{hname(b)}".replace(" am–", "–").replace(" pm–", "–") if (a < 12) == (b < 12) else f"{hname(a)}–{hname(b)}"


def dlabel(d: date) -> str:
    return f"{DAY[d.weekday()]} {d.day}"


def has_crew(con) -> bool:
    t = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'raw'").fetchall()}
    return {"bills", "staff"} <= t


def week_after(as_of: date) -> date:
    return as_of + timedelta(days=7 - as_of.weekday())


# --- inputs ----------------------------------------------------------------------
def load(con, cfg) -> dict:
    cr = cfg["crew"]
    stores = con.execute("SELECT * FROM core.store ORDER BY store_code").df()
    for col, dflt in (("opens", cr["open_hour"]), ("closes", cr["close_hour"])):
        if col not in stores.columns:
            stores[col] = dflt
        stores[col] = pd.to_numeric(stores[col], errors="coerce").fillna(dflt).astype(int)
    staff = con.execute("SELECT * FROM raw.staff").df()
    staff["role"] = staff["role"].str.strip().str.lower()
    staff["home_store"] = staff["home_store"].str.upper()
    staff["part_time"] = staff["part_time"].fillna("no").str.strip().str.lower().isin(["yes", "y", "true", "1"])
    staff["usual_hours"] = pd.to_numeric(staff["usual_hours"], errors="coerce")
    staff["usual_hours"] = staff["usual_hours"].fillna(staff["contract_hours"])
    staff["days_off"] = staff["days_off"].fillna("").map(lambda s: {x.strip()[:3].title() for x in str(s).split(",") if x.strip()})
    staff["skills"] = staff["skills"].fillna("")
    staff["weekends_last4"] = pd.to_numeric(staff["weekends_last4"], errors="coerce").fillna(2).astype(int)
    staff = staff[staff["home_store"].isin(set(stores["store_code"]))]
    try:
        leave = con.execute("SELECT * FROM raw.leave").df()
        leave["status"] = leave["status"].str.strip().str.lower()
    except Exception:
        leave = pd.DataFrame(columns=["staff_id", "start_date", "end_date", "status", "reason"])
    bills = con.execute("SELECT date, upper(store_code) AS store_code, hour, bills FROM raw.bills").df()
    bills["date"] = pd.to_datetime(bills["date"]).dt.date
    return dict(stores=stores, staff=staff, leave=leave, bills=bills)


def customers(bills: pd.DataFrame, week_start: date, cfg, change: float = 0.0) -> pd.DataFrame:
    """Customers expected each hour next week: the same weekday and hour over the
    last 4 weeks, the last 2 weighted more, so a rising weekend shows up."""
    cr = cfg["crew"]
    end = max(bills["date"])
    b = bills[bills["date"] > end - timedelta(days=28)].copy()
    b["dow"] = [d.weekday() for d in b["date"]]
    b["recent"] = [d > end - timedelta(days=14) for d in b["date"]]
    g = b.groupby(["store_code", "dow", "hour", "recent"])["bills"].mean().unstack("recent")
    rec = g.get(True, g.get(False)).fillna(g.get(False))
    old = g.get(False, rec).fillna(rec)
    w = cr["recent_weight"]
    out = (w * rec + (1 - w) * old).rename("customers").reset_index()
    out["customers"] = out["customers"] * (1 + change)
    out["date"] = [week_start + timedelta(days=int(d)) for d in out["dow"]]
    out["weekend_lift"] = 0.0
    return out


def need(cust: pd.DataFrame, stores: pd.DataFrame, cfg, per_person: float | None = None) -> pd.DataFrame:
    cr = cfg["crew"]
    cpp = per_person or cr["customers_per_person"]
    hours = stores.set_index("store_code")[["opens", "closes"]]
    rows = []
    for s, o in hours.iterrows():
        cs = cust[cust["store_code"] == s].set_index(["dow", "hour"])["customers"]
        for d in range(7):
            for h in range(int(o.opens), int(o.closes)):
                c = float(cs.get((d, h), 0.0))
                rx = 1 if cr["pharmacist_always"] else 0
                total = max(cr["min_people_open"], rx + math.ceil(c / cpp - 1e-9))
                rows.append((s, d, h, round(c, 1), total, rx))
    return pd.DataFrame(rows, columns=["store_code", "dow", "hour", "customers", "need", "rx_need"])


def on_leave(leave: pd.DataFrame, week_start: date, approved_only=True) -> dict:
    """staff_id -> set of day indexes (0 = Monday) they're on leave next week."""
    out: dict = {}
    for r in leave.itertuples():
        if approved_only and r.status != "approved":
            continue
        a, b = pd.Timestamp(r.start_date).date(), pd.Timestamp(r.end_date).date()
        for d in range(7):
            if a <= week_start + timedelta(days=d) <= b:
                out.setdefault(r.staff_id, set()).add(d)
    return out


# --- the draft roster ------------------------------------------------------------------
class Book:
    """Who works when, and the rules for adding a shift."""

    def __init__(self, staff: pd.DataFrame, leave_days: dict, cfg):
        self.cr = cfg["crew"]
        self.p = {r.staff_id: r for r in staff.itertuples()}
        self.leave = leave_days
        self.shifts: dict = {sid: {} for sid in self.p}     # staff_id -> {day: (store, start, end)}

    def hours(self, sid) -> float:
        return sum(e - s for _, s, e in self.shifts[sid].values())

    def weekends(self, sid) -> int:
        return sum(1 for d in self.shifts[sid] if d >= 5)

    def can(self, sid, d, a, b, cap=None) -> bool:
        p, cr = self.p[sid], self.cr
        if d in self.shifts[sid] or d in self.leave.get(sid, ()) or DAY[d] in p.days_off:
            return False
        if len(self.shifts[sid]) >= cr["max_days_week"]:
            return False
        cap = p.contract_hours if cap is None else cap
        if self.hours(sid) + (b - a) > min(cap, cr["max_hours_week"]) + 1e-9:
            return False
        prev, nxt = self.shifts[sid].get(d - 1), self.shifts[sid].get(d + 1)
        if prev and (24 - prev[2]) + a < cr["min_rest_hours"]:
            return False
        if nxt and (24 - b) + nxt[1] < cr["min_rest_hours"]:
            return False
        return True

    def add(self, sid, store, d, a, b):
        self.shifts[sid][d] = (store, a, b)


def _floor(book: Book, store: str, o, c) -> dict:
    """People on the floor and pharmacists on duty, each day and hour, at a store."""
    floor = {(d, h): 0 for d in range(7) for h in range(o, c)}
    rx = dict(floor)
    for sid, days in book.shifts.items():
        p = book.p[sid]
        for d, (st, a, b) in days.items():
            if st != store:
                continue
            for h in range(a, b):
                if (d, h) in floor:
                    floor[(d, h)] += 1
                    if p.role == "pharmacist":
                        rx[(d, h)] += 1
    return dict(floor=floor, rx=rx)


def draft(data: dict, nd: pd.DataFrame, week_start: date, cfg) -> Book:
    cr = cfg["crew"]
    stores, staff = data["stores"], data["staff"]
    book = Book(staff, on_leave(data["leave"], week_start), cfg)
    L, P = cr["shift_hours"], cr["part_shift_hours"]
    for s in stores.itertuples():
        o, c = int(s.opens), int(s.closes)
        mine = staff[staff["home_store"] == s.store_code]
        need_map = {(r.dow, r.hour): r.need for r in nd[nd["store_code"] == s.store_code].itertuples()}
        # 1. a pharmacist every open hour: an early and a late shift each day. There are
        #    only 14 slots a week, so search for the fullest set (rest rules make greedy fail).
        rxs = list(mine[mine["role"] == "pharmacist"].itertuples())
        slots = [(o, min(o + L, c))] + ([(max(c - L, o), c)] if c - o > L else [])
        todo = [(d, a, b) for d in range(7) for a, b in slots]
        best = {"n": -1, "pick": []}
        tries = [0]

        def search(i, picked, filled):
            tries[0] += 1
            if filled + (len(todo) - i) <= best["n"] or tries[0] > 60000:
                return
            if i == len(todo):
                best["n"], best["pick"] = filled, list(picked)
                return
            d, a, b = todo[i]
            cands = [r for r in rxs if book.can(r.staff_id, d, a, b, r.usual_hours if r.part_time else None)]
            cands.sort(key=lambda r: (any(v[1] != a for v in book.shifts[r.staff_id].values()), len(book.shifts[r.staff_id])))
            for r in cands:
                book.add(r.staff_id, s.store_code, d, a, b)
                picked.append((r.staff_id, d, a, b))
                search(i + 1, picked, filled + 1)
                picked.pop()
                del book.shifts[r.staff_id][d]
                if best["n"] == len(todo):
                    return
            search(i + 1, picked, filled)
        search(0, [], 0)
        for sid, d, a, b in best["pick"]:
            book.add(sid, s.store_code, d, a, b)
        # 2. counter staff, each up to their contract (part-timers to their usual hours), where the gap is biggest
        ctr = mine[mine["role"].isin(COUNTER)]
        left = {r.staff_id: int((r.usual_hours if r.part_time else r.contract_hours) // (P if r.part_time else L)) for r in ctr.itertuples()}
        while any(v > 0 for v in left.values()):
            fl = _floor(book, s.store_code, o, c)["floor"]
            deficit = {k: need_map.get(k, 0) - v for k, v in fl.items()}
            best = None
            for r in ctr.itertuples():
                if left[r.staff_id] <= 0:
                    continue
                ln = P if r.part_time else L
                cap = r.usual_hours if r.part_time else None
                for d in range(7):
                    for a in range(o, c - ln + 1):
                        b = a + ln
                        if not book.can(r.staff_id, d, a, b, cap):
                            continue
                        gain = sum(1 for h in range(a, b) if deficit[(d, h)] > 0)
                        press = sum(deficit[(d, h)] for h in range(a, b))
                        fair = (r.weekends_last4 + book.weekends(r.staff_id)) * 0.3 if d >= 5 else 0
                        score = (gain, press - fair, -d)
                        if best is None or score > best[0]:
                            best = (score, r.staff_id, d, a, b)
            if best is None:
                break
            _, sid, d, a, b = best
            book.add(sid, s.store_code, d, a, b)
            left[sid] -= 1
    return book


def coverage(book: Book, nd: pd.DataFrame, stores: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for s in stores.itertuples():
        f = _floor(book, s.store_code, int(s.opens), int(s.closes))
        for r in nd[nd["store_code"] == s.store_code].itertuples():
            k = (r.dow, r.hour)
            on = f["floor"].get(k, 0)
            rows.append((s.store_code, r.dow, r.hour, r.customers, r.need, on, f["rx"].get(k, 0)))
    cv = pd.DataFrame(rows, columns=["store_code", "dow", "hour", "customers", "need", "on_floor", "rx_on"])
    cv["short"] = (cv["need"] - cv["on_floor"]).clip(lower=0)
    cv["over"] = (cv["on_floor"] - cv["need"]).clip(lower=0)
    return cv


# --- decisions --------------------------------------------------------------------------
def _blocks(hours: list[tuple[int, int]], gap: int = 1) -> list[list[tuple[int, int]]]:
    """Group (hour, amount) runs, allowing a gap of one hour."""
    out, cur = [], []
    for h, v in sorted(hours):
        if cur and h - cur[-1][0] > gap + 1:
            out.append(cur)
            cur = []
        cur.append((h, v))
    if cur:
        out.append(cur)
    return out


def decide(data: dict, nd: pd.DataFrame, book: Book, week_start: date, cfg, store_info: pd.DataFrame) -> list[dict]:
    cr = cfg["crew"]
    staff = data["staff"].set_index("staff_id")
    info = store_info.set_index("store_code")
    L, P, OT = cr["shift_hours"], cr["part_shift_hours"], cr["overtime_multiplier"]
    out = []

    def person(sid):
        r = staff.loc[sid]
        return dict(staff_id=sid, name=r["name"], role=r["role"], home_store=r["home_store"])

    def extra_pay(sid, add_h):
        """Pay on top of what the person already gets for these hours."""
        r = staff.loc[sid]
        have = book.hours(sid)
        if r["part_time"]:
            return add_h * r["hourly_rate"]
        within = max(0.0, min(add_h, r["contract_hours"] - have))
        return (add_h - within) * r["hourly_rate"] * OT

    def nearby(store, same_role=None):
        reg = info.loc[store, "region"]
        cl = info.loc[store, "cluster"]
        cands = staff[(staff["home_store"] != store) & staff["home_store"].map(lambda x: info.loc[x, "region"] == reg)]
        if same_role:
            cands = cands[cands["role"].isin(same_role)]
        return sorted(cands.index, key=lambda sid: (info.loc[staff.loc[sid, "home_store"], "cluster"] != cl, sid))

    cv = coverage(book, nd, store_info)
    # 1. pharmacist gaps
    for (store, d), g in cv[(cv["rx_on"] == 0)].groupby(["store_code", "dow"]):
        hrs = sorted(g["hour"])
        a, b = hrs[0], hrs[-1] + 1
        n = b - a
        day = week_start + timedelta(days=int(d))
        opts = []
        for sid in nearby(store, ("pharmacist",)):
            if book.can(sid, d, a, b, cr["max_hours_week"]):
                pay = extra_pay(sid, n) + cr["lend_travel_cost"]
                p = person(sid)
                opts.append(dict(kind="lend", label=f"{p['name']} from {p['home_store']} {info.loc[p['home_store'], 'store_name']}",
                                 fills=n, cost=round(pay), who=p, notes=[f"{p['name']} is free on {DAY[d]}, at {book.hours(sid):.0f} of {staff.loc[sid, 'contract_hours']:.0f} h"],
                                 ops=[dict(op="add", **p, store=store, day=int(d), start=a, end=b, pay=round(pay))]))
                break
        for sid in staff[(staff["home_store"] == store) & (staff["role"] == "pharmacist")].index:
            if book.can(sid, d, a, b, cr["max_hours_week"]):
                pay = extra_pay(sid, n)
                p = person(sid)
                opts.append(dict(kind="overtime", label=f"{p['name']} works it as overtime", fills=n, cost=round(pay), who=p,
                                 notes=[f"Takes {p['name']} to {book.hours(sid) + n:.0f} of {cr['max_hours_week']} h"],
                                 ops=[dict(op="add", **p, store=store, day=int(d), start=a, end=b, pay=round(pay))]))
                break
        opts.append(dict(kind="agency", label="An agency pharmacist", fills=n, cost=round(n * cr["agency_pharmacist_rate_per_hour"]),
                         who=None, notes=["Booked through your staffing agency"],
                         ops=[dict(op="add", staff_id=None, name="Agency pharmacist", role="pharmacist", home_store=None, store=store,
                                   day=int(d), start=a, end=b, pay=round(n * cr["agency_pharmacist_rate_per_hour"]))]))
        opts.sort(key=lambda o: o["cost"])
        pick = opts[0]
        _book_ops(book, pick)
        out.append(dict(kind="cover", rx=True, store=store, days=[int(d)], window=(a, b), gap=n, hours=n, cost=pick["cost"], options=opts,
                        title=f"Cover the pharmacist gap at {store} {info.loc[store, 'store_name']}, {dlabel(day)} {span(a, b)}",
                        why=f"No pharmacist is on the roster from {hname(a)} to {hname(b)} on {dlabel(day)}. The store can't sell "
                            f"medicines without one. {pick['label']} is the cheapest way to cover it."))

    # 2. short hours at the counter, biggest first
    cv = coverage(book, nd, store_info)
    blocks = []
    for (store, d), g in cv[cv["short"] > 0].groupby(["store_code", "dow"]):
        for bl in _blocks([(int(r.hour), int(r.short)) for r in g.itertuples()]):
            deficit = sum(v for _, v in bl)
            if deficit >= cr["min_gap_hours"]:
                blocks.append((deficit, store, int(d), bl[0][0], bl[-1][0] + 1))
    blocks.sort(reverse=True)
    for deficit, store, d, a, b in blocks:
        o, c = int(info.loc[store, "opens"]), int(info.loc[store, "closes"])
        cvs = coverage(book, nd[nd["store_code"] == store], store_info[store_info["store_code"] == store])
        short = {int(r.hour): int(r.short) for r in cvs[cvs["dow"] == d].itertuples()}
        deficit = sum(short.get(h, 0) for h in range(a, b))
        if deficit < cr["min_gap_hours"]:
            continue
        day = week_start + timedelta(days=d)

        def best_window(ln):
            best = None
            for s0 in range(max(o, a - ln + 2), min(b, c - ln) + 1):
                cov = sum(1 for h in range(s0, s0 + ln) if short.get(h, 0) > 0)
                if best is None or cov > best[0]:
                    best = (cov, s0, s0 + ln)
            return best

        opts = []
        # a part-timer at the store with hours to spare
        for sid in staff[(staff["home_store"] == store) & staff["part_time"] & staff["role"].isin(COUNTER)].index:
            w = best_window(min(P, max(3, b - a)))
            if w and w[0] and book.can(sid, d, w[1], w[2]):
                p = person(sid)
                pay = extra_pay(sid, w[2] - w[1])
                opts.append(dict(kind="shift", label=f"{p['name']} works {span(w[1], w[2])}", fills=w[0], cost=round(pay), who=p,
                                 notes=[f"Inside {p['name']}'s part-time contract: {book.hours(sid) + w[2] - w[1]:.0f} of {staff.loc[sid, 'contract_hours']:.0f} h"],
                                 ops=[dict(op="add", **p, store=store, day=d, start=w[1], end=w[2], pay=round(pay))]))
                break
        # someone already on stays later, as overtime
        for sid, days in book.shifts.items():
            sh = days.get(d)
            if not sh or sh[0] != store or book.p[sid].role not in COUNTER or not (a <= sh[2] < b):
                continue
            ext = min(3, b - sh[2], c - sh[2])
            if ext <= 0 or book.hours(sid) + ext > cr["max_hours_week"] or (sh[2] - sh[1]) + ext > 11:
                continue
            nxt = days.get(d + 1)
            if nxt and (24 - sh[2] - ext) + nxt[1] < cr["min_rest_hours"]:
                continue
            cov = sum(1 for h in range(sh[2], sh[2] + ext) if short.get(h, 0) > 0)
            if not cov:
                continue
            p = person(sid)
            pay = extra_pay(sid, ext)
            opts.append(dict(kind="overtime", label=f"{p['name']} stays {ext} hours later", fills=cov, cost=round(pay), who=p,
                             notes=[f"Takes {p['name']} to {book.hours(sid) + ext:.0f} of {cr['max_hours_week']} h"],
                             ops=[dict(op="extend", **p, store=store, day=d, start=sh[1], end=sh[2] + ext, was_end=sh[2], pay=round(pay))]))
            break
        # lend someone from a nearby store where they'd be standing around
        for sid in nearby(store, COUNTER):
            sh = book.shifts[sid].get(d)
            if not sh:
                continue
            home = sh[0]
            fh = _floor(book, home, int(info.loc[home, "opens"]), int(info.loc[home, "closes"]))["floor"]
            nh = {(r.dow, r.hour): r.need for r in nd[(nd["store_code"] == home) & (nd["dow"] == d)].itertuples()}
            if not all(fh.get((d, h), 0) - nh.get((d, h), 0) >= 1 for h in range(sh[1], sh[2])):
                continue
            ln = sh[2] - sh[1]
            w = best_window(ln)
            if not w or w[0] < 2:
                continue
            p = person(sid)
            pay = cr["lend_travel_cost"]
            opts.append(dict(kind="lend", label=f"Lend {p['name']} from {home} {info.loc[home, 'store_name']}", fills=w[0], cost=pay, who=p,
                             notes=[f"{home} has one more person than it needs that day", f"Works {span(w[1], w[2])} instead of {span(sh[1], sh[2])}"],
                             ops=[dict(op="move", **p, store=store, day=d, start=w[1], end=w[2], from_store=home, from_start=sh[1], from_end=sh[2], pay=pay)]))
            break
        rate = cr["agency_rate_per_hour"]
        agency_ops, left = [], dict(short)
        for k in range(max(short.values() or [0])):
            hrs = [h for h in range(a, b) if left.get(h, 0) > k]
            if hrs:
                agency_ops.append(dict(op="add", staff_id=None, name="Agency staff", role="store assistant", home_store=None, store=store,
                                       day=d, start=hrs[0], end=hrs[-1] + 1, pay=round((hrs[-1] + 1 - hrs[0]) * rate)))
        opts.append(dict(kind="agency", label=f"{len(agency_ops)} agency staff, {span(a, b)}", fills=deficit,
                         cost=sum(x["pay"] for x in agency_ops), who=None, notes=["Booked through your staffing agency"], ops=agency_ops))
        opts = [x for x in opts if x["kind"] == "agency" or x["fills"] >= cr["min_fix_hours"]]
        for x in opts:
            x["value"] = x["fills"] * rate - x["cost"]
        opts.sort(key=lambda x: (-x["value"], x["cost"]))
        pick = opts[0]
        _book_ops(book, pick)
        k = pick["kind"]
        verb = {"shift": "Add a shift", "overtime": "Extra hours", "lend": "Lend staff", "agency": "Book agency staff"}[k]
        title = {"shift": f"Add a {span(*_win(pick))} shift at {store} {info.loc[store, 'store_name']}, {dlabel(day)}",
                 "overtime": f"{pick['label']} at {store} {info.loc[store, 'store_name']}, {dlabel(day)}",
                 "lend": f"{pick['label']} to {store} {info.loc[store, 'store_name']}, {dlabel(day)} {span(*_win(pick))}",
                 "agency": f"Book {pick['label'].split(',')[0]} for {store} {info.loc[store, 'store_name']}, {dlabel(day)} {span(a, b)}"}[k]
        peak = int(cvs[(cvs["dow"] == d) & (cvs["hour"] >= a) & (cvs["hour"] < b)]["customers"].max())
        out.append(dict(kind=k, rx=False, store=store, days=[d], window=(a, b), gap=deficit, hours=pick["fills"], cost=pick["cost"],
                        options=opts, title=title, verb=verb,
                        why=f"{dlabel(day)} from {hname(a)} to {hname(b)} is {deficit} person-hours short: up to {peak} customers an hour "
                            f"are expected. {pick['label']} fills {pick['fills']} of them"
                            + (f" for {_rs(pick['cost'])} extra pay." if pick["cost"] > 0 else " at no extra pay.")))

    # 3. part-time hours where the store has more people than it needs
    cv = coverage(book, nd, store_info)
    over = {(r.store_code, r.dow, r.hour): r.over for r in cv.itertuples()}
    trims = {}
    for sid, days in book.shifts.items():
        r = staff.loc[sid]
        if not r["part_time"] or r["role"] not in COUNTER:
            continue
        for d, (st, a, b) in days.items():
            if all(over.get((st, d, h), 0) >= 1 for h in range(a, b)):
                trims.setdefault(st, []).append((sid, d, a, b))
    for st, items in trims.items():
        save = sum((b - a) * staff.loc[sid, "hourly_rate"] for sid, d, a, b in items)
        hrs = sum(b - a for _, _, a, b in items)
        ops = [dict(op="remove", **person(sid), store=st, day=d, start=a, end=b, pay=-round((b - a) * staff.loc[sid, "hourly_rate"]))
               for sid, d, a, b in items]
        names = ", ".join(sorted({staff.loc[sid, "name"] for sid, *_ in items}))
        opt = dict(kind="trim", label=f"Drop {len(items)} part-time shift{'s' if len(items) > 1 else ''}", fills=-hrs, cost=-round(save),
                   who=None, notes=[f"Every hour of them has more people than needed", names], ops=ops)
        for sid, d, a, b in items:
            del book.shifts[sid][d]
        out.append(dict(kind="trim", rx=False, store=st, days=sorted({d for _, d, _, _ in items}), window=None, gap=0, hours=-hrs,
                        cost=-round(save), options=[opt],
                        title=f"Drop {len(items)} part-time shift{'s' if len(items) > 1 else ''} at {st} {info.loc[st, 'store_name']} that {'aren\'t' if len(items) > 1 else 'isn\'t'} needed",
                        why=f"{names}: {hrs} hours where the store already has more people than its customers need. Saves {_rs(save)}."))

    # 4. leave asked for
    req = data["leave"][data["leave"]["status"] == "requested"]
    for r in req.itertuples():
        if r.staff_id not in book.p:
            continue
        days = sorted(on_leave(pd.DataFrame([r._asdict()]), week_start, approved_only=False).get(r.staff_id, set()))
        if not days:
            continue
        p = person(r.staff_id)
        st = p["home_store"]
        sh = {d: book.shifts[r.staff_id].get(d) for d in days if book.shifts[r.staff_id].get(d)}
        before = coverage(book, nd[nd["store_code"] == st], store_info[store_info["store_code"] == st])
        removed = {d: book.shifts[r.staff_id].pop(d) for d in list(sh)}
        after = coverage(book, nd[nd["store_code"] == st], store_info[store_info["store_code"] == st])
        extra = int(after["short"].sum() - before["short"].sum())
        for d, v in removed.items():
            book.shifts[r.staff_id][d] = v
        rng = dlabel(week_start + timedelta(days=days[0])) + (f"–{dlabel(week_start + timedelta(days=days[-1]))}" if len(days) > 1 else "")
        ops = [dict(op="remove", **p, store=v[0], day=d, start=v[1], end=v[2], pay=0) for d, v in removed.items()]
        opt = dict(kind="leave", label="Approve the leave", fills=-extra, cost=0, who=p,
                   notes=["No gap created" if extra <= 0 else f"Leaves {extra} person-hours short"], ops=ops)
        out.append(dict(kind="leave", rx=False, store=st, days=days, window=None, gap=0, hours=0, cost=0, options=[opt],
                        title=f"{p['name']} at {st} {info.loc[st, 'store_name']} asked for leave, {rng}",
                        why=(f"Crew checked the roster without {p['name']}: no hours go short." if extra <= 0 else
                             f"Without {p['name']} the store is {extra} person-hours short on those days.")
                            + (f" Reason given: {r.reason}." if isinstance(r.reason, str) and r.reason else "")))
    return _merge_trims(_merge_store(_merge_agency(_merge_days(out, week_start, info), info), info, cfg))


def _merge_trims(ds: list[dict]) -> list[dict]:
    """Part-time shifts nobody needs, across all stores: one decision."""
    t = [d for d in ds if d["kind"] == "trim"]
    if len(t) < 2:
        return ds
    ops = [o for d in t for o in d["options"][0]["ops"]]
    hrs, save = sum(-d["hours"] for d in t), sum(-d["cost"] for d in t)
    stores = sorted({d["store"] for d in t})
    opt = dict(kind="trim", label=f"Drop {len(ops)} part-time shifts", fills=-hrs, cost=-save, who=None,
               notes=["Every hour of them has more people than the store's customers need"], ops=ops,
               parts=[dict(title=d["title"], label=d["options"][0]["label"], days=d["days"], fills=d["hours"], cost=d["cost"]) for d in t])
    merged = dict(kind="trim", rx=False, store=None, days=sorted({x for d in t for x in d["days"]}), window=None, gap=0, hours=-hrs,
                  cost=-save, options=[opt], title=f"Drop {len(ops)} part-time shifts that aren't needed, at {len(stores)} stores",
                  why=f"{hrs} hours where the stores already have more people than their customers need, mostly quiet weekday "
                      f"mornings. Part-timers are paid by the hour, so this saves {_rs(save)}. Stores: {', '.join(stores)}.")
    return [d for d in ds if d["kind"] != "trim"] + [merged]


def _merge_store(ds: list[dict], info, cfg) -> list[dict]:
    """A store with several small fixes gets one plan for the week: Crew's picks
    together, against booking agency staff for the same hours."""
    out, by = [], {}
    for d in ds:
        (by.setdefault(d["store"], []) if d["kind"] in ("shift", "overtime", "lend", "agency") else out).append(d)
    rate = cfg["crew"]["agency_rate_per_hour"]
    for st, g in by.items():
        if len(g) < 2:
            out.extend(g)
            continue
        picks = [d["options"][0] for d in g]
        days = sorted({x for d in g for x in d["days"]})
        gap, fills, cost = sum(d["gap"] for d in g), sum(p["fills"] for p in picks), sum(p["cost"] for p in picks)
        kinds = {"shift": 0, "overtime": 0, "lend": 0, "agency": 0}
        for d in g:
            kinds[d["kind"]] += 1
        names = {"shift": ("extra shift", "extra shifts"), "overtime": ("late finish", "late finishes"), "lend": ("lend", "lends"),
                 "agency": ("agency booking", "agency bookings")}
        parts = [f"{n} {names[k][n > 1]}" for k, n in kinds.items() if n]
        joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
        plan = dict(kind="plan", label=f"Crew's plan: {joined}", fills=fills, cost=cost, who=None,
                    notes=[f"{d['options'][0]['label']}, {DAY[d['days'][0]]}" + (f" and {DAY[d['days'][1]]}" if len(d['days']) > 1 else "") for d in g],
                    ops=[o for p in picks for o in p["ops"]], parts=[dict(title=d["title"], label=d["options"][0]["label"], days=d["days"],
                                                                       fills=d["options"][0]["fills"], cost=d["options"][0]["cost"]) for d in g])
        ag_ops = [o for d in g for x in d["options"][:] if x["kind"] == "agency" for o in x["ops"]]
        agency = dict(kind="agency", label="Agency staff for all of it", fills=gap, cost=sum(o["pay"] for o in ag_ops), who=None,
                      notes=["Booked through your staffing agency"], ops=ag_ops)
        lab = ", ".join(DAY[x] for x in days)
        alts = [plan] + ([agency] if kinds["agency"] < len(g) else [])
        out.append(dict(kind="plan", rx=False, store=st, days=days, window=None, gap=gap, hours=fills, cost=cost, options=alts,
                        title=f"Fill {gap} short hours at {st} {info.loc[st, 'store_name']}: {joined}",
                        why=f"{st} runs short on {lab}, {gap} person-hours in all. Crew's plan fills {fills} of them with people the store "
                            f"already has or a nearby store can spare, for {_rs(cost)} extra pay. Agency staff for the same hours would cost "
                            f"{_rs(agency['cost'])}."))
    return out


def _merge_agency(ds: list[dict], info) -> list[dict]:
    """A store that needs agency staff on several days gets one booking."""
    out, by = [], {}
    for d in ds:
        if d["kind"] == "agency":
            by.setdefault(d["store"], []).append(d)
        else:
            out.append(d)
    for st, g in by.items():
        if len(g) == 1:
            out.append(g[0])
            continue
        ops = [o for d in g for o in d["options"][0]["ops"]]
        days = sorted({x for d in g for x in d["days"]})
        gap, cost = sum(d["gap"] for d in g), sum(d["options"][0]["cost"] for d in g)
        lab = ", ".join(DAY[x] for x in days)
        opt = dict(kind="agency", label=f"{len(ops)} agency shifts this week", fills=gap, cost=cost, who=None,
                   notes=["Booked through your staffing agency", lab], ops=ops)
        out.append(dict(kind="agency", rx=False, store=st, days=days, window=None, gap=gap, hours=gap, cost=cost, options=[opt],
                        title=f"Book agency staff for {st} {info.loc[st, 'store_name']}: {len(ops)} shifts this week",
                        why=f"{st} is short on {lab}: {gap} person-hours in all, more than its own people, part-timers or "
                            f"nearby stores can cover. The store has fewer people than its customers need; a hire may be cheaper."))
    return out


def _win(opt):
    o = opt["ops"][0]
    return o["start"], o["end"]


def _rs(v) -> str:
    return f"₹{abs(v):,.0f}"


def _book_ops(book: Book, opt: dict):
    """Count a proposed option's shifts as taken, so two decisions never use the same hours."""
    for o in opt["ops"]:
        sid = o.get("staff_id")
        if not sid:
            continue
        if o["op"] == "add":
            book.add(sid, o["store"], o["day"], o["start"], o["end"])
        elif o["op"] == "extend":
            book.shifts[sid][o["day"]] = (o["store"], o["start"], o["end"])
        elif o["op"] == "move":
            book.shifts[sid][o["day"]] = (o["store"], o["start"], o["end"])


def _merge_days(ds: list[dict], week_start, info) -> list[dict]:
    """The same fix on Saturday and Sunday (same person, same hours) becomes one decision."""
    out, used = [], set()
    for i, a in enumerate(ds):
        if i in used:
            continue
        if a["kind"] in ("shift", "overtime", "lend") and a["options"][0]["who"]:
            for j in range(i + 1, len(ds)):
                b = ds[j]
                if j in used or b["kind"] != a["kind"] or b["store"] != a["store"] or not b["options"][0]["who"]:
                    continue
                if b["options"][0]["who"]["staff_id"] == a["options"][0]["who"]["staff_id"] and _win(b["options"][0]) == _win(a["options"][0]):
                    used.add(j)
                    m = dict(a)
                    m["days"] = sorted(a["days"] + b["days"])
                    m["gap"], m["hours"], m["cost"] = a["gap"] + b["gap"], a["hours"] + b["hours"], a["cost"] + b["cost"]
                    m["options"] = [dict(o, fills=o["fills"] + p["fills"], cost=o["cost"] + p["cost"], ops=o["ops"] + p["ops"],
                                         label=o["label"]) for o, p in zip(a["options"], b["options"]) if o["kind"] == p["kind"]] or [a["options"][0]]
                    lab = " and ".join(DAY[d] for d in m["days"])
                    s, e = _win(m["options"][0])
                    m["title"] = {"shift": f"Add a {span(s, e)} shift at {a['store']} {info.loc[a['store'], 'store_name']}, {lab}",
                                  "overtime": f"{a['options'][0]['label']} at {a['store']} {info.loc[a['store'], 'store_name']}, {lab}",
                                  "lend": f"{a['options'][0]['label']} to {a['store']} {info.loc[a['store'], 'store_name']}, {lab}"}[a["kind"]]
                    m["why"] = (f"{lab} evenings run {m['gap']} person-hours short. {a['options'][0]['label'].split(' works')[0]} "
                                f"fills {m['hours']} of them" + (f" for {_rs(m['cost'])} extra pay." if m["cost"] > 0 else " at no extra pay."))
                    a = m
                    break
        out.append(a)
    return out


# --- run it -----------------------------------------------------------------------------
def plan(data: dict, cfg, as_of: date, per_person=None, change=0.0, extra_part_timers: dict | None = None) -> dict:
    """Need, draft and decisions for the week after as_of. The What-if screen
    calls it with changed rules."""
    wk = week_after(as_of)
    data = dict(data)
    if extra_part_timers:
        st = data["staff"]
        add = []
        for store, n in extra_part_timers.items():
            for k in range(n):
                add.append(dict(staff_id=f"NEW-{store}-{k + 1}", name=f"New part-timer {k + 1}", role="store assistant", home_store=store,
                                contract_hours=24, usual_hours=24, part_time=True, hourly_rate=cfg["crew"].get("new_part_time_rate", 240),
                                skills="billing", days_off=set(), weekends_last4=0))
        data["staff"] = pd.concat([st, pd.DataFrame(add)], ignore_index=True)
    cust = customers(data["bills"], wk, cfg, change)
    nd = need(cust, data["stores"], cfg, per_person)
    book = draft(data, nd, wk, cfg)
    cv0 = coverage(book, nd, data["stores"])
    shifts = [dict(staff_id=sid, store=st, day=d, start=a, end=b) for sid, days in book.shifts.items() for d, (st, a, b) in days.items()]
    decisions = decide(data, nd, book, wk, cfg, data["stores"])
    return dict(week_start=wk, need=nd, coverage=cv0, shifts=pd.DataFrame(shifts), decisions=decisions)


SHIFT_DDL = """
CREATE SCHEMA IF NOT EXISTS app;
CREATE OR REPLACE TABLE app.crew_need (store_code TEXT, dow INT, hour INT, customers DOUBLE, need INT, rx_need INT);
CREATE OR REPLACE TABLE app.crew_shift (shift_id TEXT, staff_id TEXT, store_code TEXT, day INT, start_h INT, end_h INT);
CREATE OR REPLACE TABLE app.crew_staff AS SELECT * FROM raw.staff;
CREATE OR REPLACE TABLE app.crew_meta (week_start DATE, as_of DATE);
"""


def run(con, cfg: dict) -> dict | None:
    if not has_crew(con):
        print("  Crew: no staff or bills file, skipped")
        return None
    as_of = con.execute("SELECT max(date) FROM core.stock_daily").fetchone()[0]
    data = load(con, cfg)
    res = plan(data, cfg, as_of)
    con.execute(SHIFT_DDL)
    con.register("nd", res["need"])
    con.execute("INSERT INTO app.crew_need SELECT store_code, dow, hour, customers, need, rx_need FROM nd")
    con.unregister("nd")
    sh = res["shifts"].copy()
    sh = sh.sort_values(["store", "day", "start", "staff_id"])
    sh["shift_id"] = [f"{r.store}-{r.day}-{r.staff_id}" for r in sh.itertuples()]
    con.register("sh", sh[["shift_id", "staff_id", "store", "day", "start", "end"]])
    con.execute("INSERT INTO app.crew_shift SELECT * FROM sh")
    con.unregister("sh")
    con.execute("INSERT INTO app.crew_meta VALUES (?, ?)", [res["week_start"], as_of])
    short = int(res["coverage"]["short"].sum())
    print(f"  Crew: week of {res['week_start']}, {len(sh)} shifts, {short} person-hours short, {len(res['decisions'])} decisions")
    return dict(week_start=res["week_start"], decisions=res["decisions"])
