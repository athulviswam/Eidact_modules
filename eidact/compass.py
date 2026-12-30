"""Compass: which products each store should carry, and how much shelf to give them.

The problem it takes over: ranges are set from chain-average rankings and applied to
every store alike, the long tail is worked through by eye, shelf fit is checked late,
and nobody measures a change afterwards. Compass works it out store by store:

1. Sales rate. Each line's sales, units and margin a week over the last 13 weeks it
   was on the shelf, and per facing.
2. Store groups. Stores are grouped by what their shoppers buy (each store's mix of
   need-states), not by where they are. A line is judged against stores like its own.
3. Demand transfer. If a line goes, some of its shoppers buy a similar line instead
   (same need-state; closer if same brand, pack size or price tier); the rest are lost.
   A line with no close substitute keeps its shoppers only while it stays.
4. Range gaps. Lines a store doesn't carry that sell well in stores like it, net of
   the sales they'd take from what the store already has.
5. Shelf fit. Each category's facings against its shelf. Over-full shelves are fixed
   first, then the best swaps: free a facing where it earns least, give it where it
   earns most, as long as the margin gain is worth it.
6. Range plans. Changes are grouped by category and store group, so a category
   manager reviews one plan instead of hundreds of lines.
7. Did it work? Past changes are measured against stores like them that didn't change.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import pandas as pd

YES = {"yes", "y", "true", "1"}


def has_compass(sql) -> bool:
    try:
        return all(len(sql(f"SELECT 1 FROM raw.{t} LIMIT 1")) for t in ("catalogue", "store_range", "space", "weekly_sales"))
    except Exception:
        return False


def load(sql, cfg) -> dict:
    """Everything Compass needs, from the loaded files. sql: a function from SQL to a DataFrame."""
    cat = sql("SELECT * FROM raw.catalogue")
    cat["sku_code"] = cat["sku_code"].str.strip().str.upper()
    for c, d in (("pack_size", "regular"), ("price_tier", "mainstream"), ("own_brand", "no"), ("must_carry", "no"), ("department", None)):
        if c not in cat.columns:
            cat[c] = d
        cat[c] = cat[c].fillna(d) if d else cat[c].fillna(cat["category"])
    cat["own_brand"] = cat["own_brand"].astype(str).str.lower().isin(YES)
    cat["must_carry"] = cat["must_carry"].astype(str).str.lower().isin(YES)
    cat["launch_date"] = pd.to_datetime(cat.get("launch_date"), errors="coerce").dt.date
    cat["margin_pct"] = ((cat["price"] - cat["unit_cost"]) / cat["price"].where(cat["price"] > 0)).fillna(0).clip(-1, 1)
    cat = cat.set_index("sku_code")
    rng = sql("SELECT upper(store_code) AS store_code, upper(sku_code) AS sku_code, facings, listed_since FROM raw.store_range")
    rng["listed_since"] = pd.to_datetime(rng["listed_since"], errors="coerce").dt.date
    rng = rng[rng["sku_code"].isin(cat.index)]
    space = sql("SELECT upper(store_code) AS store_code, category, facings FROM raw.space")
    sales = sql("SELECT week_ending, upper(store_code) AS store_code, upper(sku_code) AS sku_code, units, sales_value FROM raw.weekly_sales")
    sales["week_ending"] = pd.to_datetime(sales["week_ending"]).dt.date
    sales = sales[sales["sku_code"].isin(cat.index)]
    try:
        changes = sql("SELECT change_date, upper(store_code) AS store_code, upper(sku_code) AS sku_code, lower(change) AS change, reason FROM raw.range_changes")
        changes["change_date"] = pd.to_datetime(changes["change_date"]).dt.date
    except Exception:
        changes = pd.DataFrame(columns=["change_date", "store_code", "sku_code", "change", "reason"])
    stores = sql("SELECT store_code, store_name, region, cluster FROM core.store ORDER BY store_code")
    stores = stores[stores["store_code"].isin(set(rng["store_code"]))]
    return dict(cat=cat, rng=rng, space=space, sales=sales, changes=changes, stores=stores, as_of=max(sales["week_ending"]))


# --- 1. sales rate ---------------------------------------------------------------------
def rates(d: dict, cfg) -> pd.DataFrame:
    """Each listed line: sales, units and margin a week over the last weeks it was on the shelf."""
    cc = cfg["compass"]
    weeks = sorted(d["sales"]["week_ending"].unique())[-cc["recent_weeks"]:]
    s = d["sales"][d["sales"]["week_ending"].isin(weeks)]
    g = s.groupby(["store_code", "sku_code"]).agg(sales=("sales_value", "sum"), units=("units", "sum"), weeks=("week_ending", "nunique")).reset_index()
    r = d["rng"].merge(g, on=["store_code", "sku_code"], how="left")
    r[["sales", "units", "weeks"]] = r[["sales", "units", "weeks"]].fillna(0)
    w = r["weeks"].clip(lower=1)
    r["sales_w"], r["units_w"] = r["sales"] / w, r["units"] / w
    cat = d["cat"]
    r["category"] = r["sku_code"].map(cat["category"])
    r["need_state"] = r["sku_code"].map(cat["need_state"])
    r["margin_w"] = r["sales_w"] * r["sku_code"].map(cat["margin_pct"])
    return r.drop(columns=["sales", "units"])


# --- 2. store groups ---------------------------------------------------------------------
def store_groups(perf: pd.DataFrame, d: dict, cfg) -> tuple[dict, list]:
    """Group stores by their need-state mix (k-means, fixed start), and name each group
    by the need-states its stores buy most compared with the chain."""
    k = int(cfg["compass"]["store_groups"])
    mix = perf.pivot_table(index="store_code", columns="need_state", values="sales_w", aggfunc="sum", fill_value=0)
    share = mix.div(mix.sum(axis=1), axis=0)
    chain = share.mean()
    idx = share / chain.where(chain > 0, 1)
    X = np.log(idx.clip(lower=0.2).values)
    k = max(1, min(k, len(X)))
    rs = np.random.default_rng(7)
    cent = [X[0]]
    for _ in range(1, k):                                  # k-means++ start, fixed seed
        dist = np.min([((X - c) ** 2).sum(1) for c in cent], axis=0)
        cent.append(X[int(np.argmax(dist * (1 + 0.01 * rs.random(len(X)))))])
    cent = np.array(cent)
    for _ in range(50):
        lab = np.argmin(((X[:, None, :] - cent[None]) ** 2).sum(2), axis=1)
        new = np.array([X[lab == j].mean(0) if (lab == j).any() else cent[j] for j in range(k)])
        if np.allclose(new, cent):
            break
        cent = new
    groups = []
    for j in range(k):
        members = list(share.index[lab == j])
        if not members:
            continue
        gi = idx.loc[members].mean().sort_values(ascending=False)
        top = [n for n in gi.index[:2]]
        groups.append(dict(members=members, top=[(n, float(gi[n])) for n in gi.index[:5]], low=[(n, float(gi[n])) for n in gi.index[-3:]],
                           name=f"Strong in {top[0].lower().replace(' and ', ' & ')} and {top[1].lower().replace(' and ', ' & ')}"))
    groups.sort(key=lambda g: (-len(g["members"]), g["members"][0]))
    of = {}
    for i, g in enumerate(groups):
        g["id"] = chr(65 + i)
        for s in g["members"]:
            of[s] = g["id"]
    return of, groups


# --- the model -------------------------------------------------------------------------
class Model:
    """Everything needed to judge one store's range in one category, and to evaluate
    any range a person tries in the builder."""

    def __init__(self, d: dict, cfg: dict):
        self.d, self.cfg, self.cc = d, cfg, cfg["compass"]
        cat = self.cat = d["cat"]
        self.A = {s: r._asdict() for s, r in zip(cat.index, cat.itertuples(index=False))}   # attributes by sku
        self.perf = rates(d, cfg)
        self.group_of, self.groups = store_groups(self.perf, d, cfg)
        self.gname = {g["id"]: g["name"] for g in self.groups}
        self.as_of = d["as_of"]
        p, e = self.perf, self.cc["space_effect"]
        p["group"] = p["store_code"].map(self.group_of)
        p["per_space"] = p["sales_w"] / (p["facings"].clip(lower=1) ** e)
        # store scale per category: how big the store is for this category, against its group
        cs = p.groupby(["store_code", "category"])["sales_w"].sum().rename("cat_sales").reset_index()
        cs["group"] = cs["store_code"].map(self.group_of)
        cs["scale"] = cs["cat_sales"] / cs.groupby(["group", "category"])["cat_sales"].transform("mean")
        self.scale = {(r.store_code, r.category): float(r.scale) for r in cs.itertuples()}
        p["norm"] = p["per_space"] / [self.scale.get((a, b), 1.0) for a, b in zip(p["store_code"], p["category"])]
        ok = p[p["weeks"] >= 4]
        self.group_rate = ok.groupby(["group", "sku_code"])["norm"].median().to_dict()
        self.group_count = ok.groupby(["group", "sku_code"]).size().to_dict()
        self.chain_rate = ok.groupby("sku_code")["norm"].median().to_dict()
        p["index"] = [n / self.group_rate[(g, k)] if self.group_rate.get((g, k)) else 1.0 for n, g, k in zip(p["norm"], p["group"], p["sku_code"])]
        self.listed = {(st, c): dict(zip(g["sku_code"], g["facings"].astype(int))) for (st, c), g in p.groupby(["store_code", "category"])}
        self.R = {(r.store_code, r.sku_code): r._asdict() for r in p.itertuples(index=False)}
        self.capacity = {(r.store_code, r.category): int(r.facings) for r in d["space"].itertuples()}
        self.cutoff = self.as_of - timedelta(weeks=self.cc["new_line_weeks"])
        self._sim, self._ns = {}, {}
        self.no_drop = {}                                   # (group, sku) -> why: a past drop that hurt
        self.in_cat = defaultdict(list)
        for k, a in self.A.items():
            self.in_cat[a["category"]].append(k)

    def sim(self, a: str, b: str) -> float:
        """How well one line stands in for another of the same need-state: 0.35 to 1."""
        k = (a, b)
        if k not in self._sim:
            A, B = self.A[a], self.A[b]
            self._sim[k] = 0.35 + 0.25 * (A["brand"] == B["brand"]) + 0.15 * (A["pack_size"] == B["pack_size"]) + 0.25 * (A["price_tier"] == B["price_tier"])
        return self._sim[k]

    def transfer(self, sku: str, others) -> float:
        ns = self.A[sku]["need_state"]
        S = sum(self.sim(sku, o) for o in others if o != sku and self.A[o]["need_state"] == ns)
        return self.cc["transfer_max"] * (1 - math.exp(-self.cc["transfer_speed"] * S))

    def expected(self, store: str, sku: str, facings: int) -> float:
        """Sales a week a line not carried would make here: what it makes in stores like
        this one, scaled to this store, and counted at a discount until it's proven."""
        g = self.group_of.get(store)
        r = self.group_rate.get((g, sku)) or 0.7 * (self.chain_rate.get(sku) or 0)
        return self.cc.get("add_confidence", 0.8) * r * self.scale.get((store, self.A[sku]["category"]), 1.0) * facings ** self.cc["space_effect"]

    def base(self, store: str, sku: str, facings: int) -> float:
        r = self.R.get((store, sku))
        if r and r["weeks"] >= 2:
            return r["per_space"] * facings ** self.cc["space_effect"]
        return self.expected(store, sku, facings)

    def _eval_ns(self, store: str, now: tuple, new: tuple) -> dict:
        """One need-state: sales a week of each line in the new range."""
        key = (store, now, new)
        if key in self._ns:
            return self._ns[key]
        nowd, newd, e = dict(now), dict(new), self.cc["space_effect"]
        sales = {s: self.base(store, s, nowd[s]) * (f / nowd[s]) ** e for s, f in newd.items() if s in nowd}
        gain = {}
        lost = 0.0
        for s, f0 in nowd.items():                     # dropped: some shoppers switch
            if s in newd:
                continue
            v = self.base(store, s, f0)
            subs = list(newd)
            t = self.transfer(s, subs)
            w = {o: self.sim(s, o) * (sales.get(o) or self.expected(store, o, newd[o])) for o in subs}
            tot = sum(w.values())
            for o in subs:
                gain[o] = gain.get(o, 0) + (v * t * w[o] / tot if tot else 0)
            lost += v * (1 - t) if tot else v
        for s, f in newd.items():                      # added: part of its sales come from lines already there
            if s in nowd:
                continue
            g = self.expected(store, s, f)
            subs = [o for o in newd if o != s and o in nowd]
            c = 0.6 * self.transfer(s, subs)
            w = {o: self.sim(s, o) * sales[o] for o in subs}
            tot = sum(w.values())
            for o in subs:
                sales[o] -= g * c * w[o] / tot if tot else 0
            sales[s] = g
        for o, v in gain.items():
            sales[o] = sales.get(o, 0) + v
        out = dict(sales=sales, lost=lost)
        self._ns[key] = out
        return out

    def evaluate(self, store: str, category: str, new: dict) -> dict:
        """Sales and margin a week of a range (sku -> facings) for one store and
        category, against what it carries now."""
        now = self.listed.get((store, category), {})
        A = self.A
        bns_now, bns_new = defaultdict(list), defaultdict(list)
        for s, f in now.items():
            bns_now[A[s]["need_state"]].append((s, int(f)))
        for s, f in new.items():
            bns_new[A[s]["need_state"]].append((s, int(f)))
        lines, lost = {}, 0.0
        for ns in set(bns_now) | set(bns_new):
            r = self._eval_ns(store, tuple(sorted(bns_now[ns])), tuple(sorted(bns_new[ns])))
            lost += r["lost"]
            for s, v in r["sales"].items():
                lines[s] = dict(sales=v, margin=v * A[s]["margin_pct"])
        before = sum(self.base(store, s, f) for s, f in now.items())
        before_m = sum(self.base(store, s, f) * A[s]["margin_pct"] for s, f in now.items())
        after, after_m = sum(x["sales"] for x in lines.values()), sum(x["margin"] for x in lines.values())
        return dict(lines=lines, sales=after, margin=after_m, sales_before=before, margin_before=before_m,
                    d_sales=after - before, d_margin=after_m - before_m, used=int(sum(new.values())),
                    capacity=self.capacity.get((store, category), int(sum(now.values()))), lost=lost)

    # --- what can change --------------------------------------------------------------
    def learn(self, res: list[dict]):
        """What past changes taught: a line whose drop hurt sales in stores like these
        is hard to replace there, so Compass won't suggest dropping it again."""
        name_to_sku = {a["product_name"]: k for k, a in self.A.items()}
        for r in res:
            if r["verdict"] != "hurt":
                continue
            for nm in r["dropped"]:
                for g in {self.group_of.get(s) for s in r["stores"]}:
                    self.no_drop[(g, name_to_sku[nm])] = f"Dropping it hurt sales in stores like this ({r['change_date']:%d %b})"
        return self

    def protected(self, store: str, sku: str) -> str | None:
        a = self.A[sku]
        if a["must_carry"]:
            return "Must carry in every store"
        if (self.group_of.get(store), sku) in self.no_drop:
            return self.no_drop[(self.group_of.get(store), sku)]
        ld = a["launch_date"]
        if isinstance(ld, date) and ld > self.cutoff:
            return f"Launched {ld:%d %b}: too new to judge"
        r = self.R.get((store, sku))
        if r and isinstance(r["listed_since"], date) and r["listed_since"] > self.cutoff:
            return f"On this shelf since {r['listed_since']:%d %b}: too new to judge"
        return None

    def gaps(self, store: str, category: str) -> list[str]:
        """Lines this store doesn't carry that stores like it do."""
        g = self.group_of.get(store)
        now = self.listed.get((store, category), {})
        return [s for s in self.in_cat[category] if s not in now and self.group_count.get((g, s), 0) >= self.cc["min_group_stores"]]

    # --- 5. the optimiser -------------------------------------------------------------
    def optimise(self, store: str, category: str) -> list[dict]:
        cc, A = self.cc, self.A
        orig = self.listed.get((store, category), {})
        cur = dict(orig)
        cap = self.capacity.get((store, category), sum(cur.values()))
        moves, n = [], dict(drop=0, add=0)
        touched = set()          # each product changes once per shelf in a review, so changes stay independent
        idx = lambda s: (self.R.get((store, s)) or {}).get("index", 1.0)
        gaps = self.gaps(store, category)

        def score(r):
            return self.evaluate(store, category, r)["margin"]

        def frees(r, full=False):
            out = []
            for s, f in r.items():
                if s not in orig or s in touched or self.protected(store, s):
                    continue
                slow = idx(s) < (1.0 if full else cc.get("drop_below_index", 0.85))
                keep = sum(1 for o in r if A[o]["need_state"] == A[s]["need_state"]) > cc["keep_per_need_state"]
                if slow and keep and n["drop"] < cc["max_drops"]:
                    out.append(("drop", s, f))
                if f >= 2 and (full or idx(s) < 1.0):
                    out.append(("less", s, 1))
            return out

        def uses(r):
            out = [("more", s, 1) for s, f in r.items() if f < 6 and idx(s) >= 1.0 and s in orig and s not in touched]
            if n["add"] < cc["max_adds"]:
                out += [("add", s, cc["add_facings"]) for s in gaps if s not in r and s not in touched]
            return out

        def apply(r, m):
            r = dict(r)
            kind, s, k = m
            if kind == "drop":
                r.pop(s)
            elif kind == "less":
                r[s] -= 1
            elif kind == "more":
                r[s] += 1
            else:
                r[s] = k
            return r

        base = score(cur)
        full_ops, b0 = [], base
        while sum(cur.values()) > cap:                       # over-full shelf first: free what earns least
            F = frees(cur, full=True)
            if not F and any(t == "less" for t, _, _ in full_ops):
                break
            if not F:
                break
            vals = [(score(apply(cur, m)) - base) / m[2] for m in F]
            m = F[int(np.argmax(vals))]
            cur = apply(cur, m)
            full_ops.append(m)
            n["drop"] += m[0] == "drop"
            base = score(cur)
        touched |= {s for _, s, _ in full_ops}
        if full_ops:                                         # one line: the whole fix for the shelf
            merged = {}
            for kind, s, k in full_ops:
                if kind == "drop":
                    merged[s] = ("drop", s, orig[s])
                elif s in merged:
                    merged[s] = ("less", s, merged[s][2] + 1)
                else:
                    merged[s] = ("less", s, 1)
            moves.append(dict(ops=list(merged.values()), d=base - b0, why="over_full", cap=cap, used=sum(orig.values())))
        for _ in range(6):                                   # then the best swaps, while they're worth it
            slack = cap - sum(cur.values())
            U = sorted(uses(cur), key=lambda m: -(score(apply(cur, m)) - base) / m[2])[:5]
            F = sorted(frees(cur), key=lambda m: -(score(apply(cur, m)) - base) / m[2])[:5]
            best, bm = cc["min_gain_week"], None
            for u in U:
                if u[2] <= slack:
                    v = score(apply(cur, u)) - base
                    if v > best:
                        best, bm = v, [u]
                for f in F:
                    if f[1] == u[1] or u[2] > slack + f[2]:
                        continue
                    v = score(apply(apply(cur, f), u)) - base
                    if v > best:
                        best, bm = v, [f, u]
            for f in F:
                if f[0] == "drop":
                    v = score(apply(cur, f)) - base
                    if v > best:
                        best, bm = v, [f]
            if not bm:
                break
            nxt = cur
            for m in bm:
                nxt = apply(nxt, m)
                n["drop"] += m[0] == "drop"
                n["add"] += m[0] == "add"
            touched |= {m[1] for m in bm}
            moves.append(dict(ops=bm, d=score(nxt) - base, why="swap"))
            cur, base = nxt, score(nxt)
        return [self.describe(store, category, m) for m in moves]

    def describe(self, store: str, category: str, m: dict) -> dict:
        A, now = self.A, self.listed.get((store, category), {})
        ops, parts, stake = [], [], 0.0
        for kind, s, k in m["ops"]:
            nm, f0 = A[s]["product_name"], int(now.get(s, 0))
            if kind == "drop":
                r = self.R[(store, s)]
                t = self.transfer(s, [o for o in now if o != s])
                stake += r["sales_w"] * 52
                parts.append(f"{nm} sells {r['index']:.1f}× what it does in stores like this; about {t:.0%} of its shoppers would switch to a similar line")
                ops.append(dict(op="drop", sku=s, name=nm, facings_from=f0, facings_to=0, sales_w=r["sales_w"], index=r["index"], transfer=t))
            elif kind == "add":
                ex = self.expected(store, s, k)
                c = self.group_count.get((self.group_of[store], s), 0)
                parts.append(f"{nm} would sell about ₹{ex:,.0f} a week, going by the {c} stores like this that carry it")
                ops.append(dict(op="add", sku=s, name=nm, facings_from=0, facings_to=int(k), sales_w=ex, stores_like=c))
            else:
                r = self.R.get((store, s)) or {}
                if kind == "more":
                    parts.append(f"{nm} sells {r.get('index', 1):.1f}× what it does in stores like this: one more facing")
                else:
                    parts.append(f"{nm} can give up {'a facing' if k == 1 else f'{k} facings'}")
                ops.append(dict(op=kind, sku=s, name=nm, facings_from=f0, facings_to=f0 + (1 if kind == "more" else -k)))
        text = "; ".join(parts) + "."
        if m["why"] == "over_full":
            text = f"The shelf holds {m['cap']} facings and the range takes {m['used']}. Taking the space from what earns least: " + text
        return dict(store=store, category=category, ops=ops, d_margin_w=float(m["d"]), why=m["why"], text=text,
                    sales_at_stake=float(stake))


def label(ops: list[dict], why: str = "") -> str:
    if why == "over_full":
        bits = [f"drop {o['name']}" if o["op"] == "drop" else f"{o['facings_from'] - o['facings_to']} facing{'s' * (o['facings_from'] - o['facings_to'] != 1)} less for {o['name']}" for o in ops]
        return "Over-full shelf: " + (", ".join(bits[:-1]) + " and " + bits[-1] if len(bits) > 1 else bits[0])
    d = [o["name"] for o in ops if o["op"] == "drop"]
    a = [o["name"] for o in ops if o["op"] == "add"]
    mo = [o["name"] for o in ops if o["op"] == "more"]
    le = [o["name"] for o in ops if o["op"] == "less"]
    if d and a:
        return f"Swap {d[0]} for {a[0]}"
    if d:
        return f"Drop {d[0]}" + (f", more room for {mo[0]}" if mo else "")
    if a:
        return f"Add {a[0]}" + (f", one facing less for {le[0]}" if le else "")
    if mo and le:
        return f"One facing from {le[0]} to {mo[0]}"
    if le:
        return f"One facing less for {le[0]}"
    return f"One more facing for {mo[0]}"


# --- 6. range plans --------------------------------------------------------------------
def plans(m: Model) -> list[dict]:
    lines = []
    for (store, category) in sorted(m.listed):
        for i, ch in enumerate(m.optimise(store, category)):
            ch["line_id"] = f"{store}-{category[:3].upper()}-{i + 1}"
            ch["label"] = label(ch["ops"], ch["why"])
            ch["group"] = m.group_of[store]
            lines.append(ch)
    out = []
    by = defaultdict(list)
    for l in lines:
        by[(l["category"], l["group"])].append(l)
    stores = m.d["stores"].set_index("store_code")
    for (category, g), ls in by.items():
        gain = sum(l["d_margin_w"] for l in ls) * 52
        if gain < m.cc["min_plan_gain_year"]:
            continue
        n_drop = sum(o["op"] == "drop" for l in ls for o in l["ops"])
        n_add = sum(o["op"] == "add" for l in ls for o in l["ops"])
        n_more = sum(o["op"] == "more" for l in ls for o in l["ops"])
        full = sorted({l["store"] for l in ls if l["why"] == "over_full"})
        bits = [f"drop {n_drop} slow line{'s' * (n_drop != 1)}" if n_drop else "", f"add {n_add}" if n_add else "",
                f"more room for {n_more}" if n_more else ""]
        bits = [b for b in bits if b]
        n_st = len({l["store"] for l in ls})
        title = f"{category} at the {n_st} store{'s' * (n_st != 1)} {m.gname[g].lower()}: " + (", ".join(bits) or "rebalance the shelf")
        rows = []
        for l in ls:
            rows.append(dict(l, store_name=stores.loc[l["store"], "store_name"], region=stores.loc[l["store"], "region"],
                             d_margin_year=l["d_margin_w"] * 52, d_sales_year=0.0))
        for r in rows:  # sales effect of the line on its own
            now = m.listed[(r["store"], category)]
            new = dict(now)
            for o in r["ops"]:
                if o["op"] == "drop":
                    new.pop(o["sku"], None)
                else:
                    new[o["sku"]] = o["facings_to"]
            r["d_sales_year"] = m.evaluate(r["store"], category, new)["d_sales"] * 52
        sig = defaultdict(list)
        for r in rows:
            sig[r["label"]].append(r["store"])
        why = (f"These {len({r['store'] for r in rows})} stores' shoppers buy {category.lower()} differently from the chain average the range was set for. "
               + "; ".join(f"{k} at {len(v)} store{'s' * (len(v) != 1)}" for k, v in sorted(sig.items(), key=lambda x: -len(x[1]))[:3]) + ".")
        if full:
            why += f" Shelves at {', '.join(full)} hold fewer facings than the range needs, so those are fixed first."
        out.append(dict(category=category, group=g, group_name=m.gname[g], title=title, why=why, lines=rows,
                        gain_year=gain, sales_year=sum(r["d_sales_year"] for r in rows),
                        sales_at_stake=sum(r["sales_at_stake"] for r in rows), drops=n_drop, adds=n_add, more=n_more,
                        stores=sorted({r["store"] for r in rows}), over_full=full))
    out.sort(key=lambda p: -p["gain_year"])
    return out


# --- 7. did it work? ---------------------------------------------------------------------
def results(m: Model, weeks_before: int = 8) -> list[dict]:
    """Past range changes against stores like them that didn't change: sales of the
    need-state the change was in, before and after."""
    ch = m.d["changes"]
    if ch.empty:
        return []
    s = m.d["sales"].copy()
    s["need_state"] = s["sku_code"].map(m.cat["need_state"])
    out = []
    for (when, reason), g in ch.groupby(["change_date", "reason"], dropna=False):
        stores = sorted(set(g["store_code"]))
        ns = sorted(set(g["sku_code"].map(m.cat["need_state"])))
        grp = {m.group_of.get(x) for x in stores}
        changed_any = set(ch[ch["sku_code"].map(m.cat["need_state"]).isin(ns)]["store_code"])
        comp = [x for x, gg in m.group_of.items() if gg in grp and x not in changed_any]
        if not comp:
            comp = [x for x in m.group_of if x not in changed_any]
        ss = s[s["need_state"].isin(ns) & s["store_code"].isin(stores + comp)]
        launched = {k for k, a in m.A.items() if isinstance(a["launch_date"], date) and a["launch_date"] > when}
        ss = ss[~ss["sku_code"].isin(launched)]            # like for like: lines launched since are left out on both sides
        series = ss.assign(side=np.where(ss["store_code"].isin(stores), "changed", "comparison")).groupby(["week_ending", "side"])["sales_value"].sum().unstack(fill_value=0)
        series["changed"] /= len(stores)
        series["comparison"] /= len(comp)
        before = series[series.index < when].tail(weeks_before)
        after = series[series.index >= when + timedelta(days=6)]
        if before.empty or after.empty:
            continue
        rc = after["changed"].mean() / before["changed"].mean()
        rp = after["comparison"].mean() / before["comparison"].mean()
        lift = rc / rp - 1
        base_c, base_p = before["changed"].mean(), before["comparison"].mean()
        yr = (after["changed"].mean() - before["changed"].mean() * rp) * 52 * len(stores)
        out.append(dict(change_date=when, reason=reason or "", stores=stores, need_states=ns, comparison=comp,
                        dropped=[m.cat.loc[x, "product_name"] for x in sorted(set(g[g["change"] == "dropped"]["sku_code"]))],
                        added=[m.cat.loc[x, "product_name"] for x in sorted(set(g[g["change"] == "added"]["sku_code"]))],
                        lift=float(lift), sales_year=float(yr), weeks_after=len(after),
                        verdict="worked" if lift > 0.03 else "hurt" if lift < -0.03 else "no clear effect",
                        series=[dict(week=str(w), changed=float(r.changed / base_c * 100), comparison=float(r.comparison / base_p * 100))
                                for w, r in series.iterrows()]))
    out.sort(key=lambda r: r["change_date"], reverse=True)
    return out


def run(con, cfg: dict) -> dict | None:
    sql = lambda q: con.execute(q).df()
    if not has_compass(sql):
        print("  Compass: no catalogue, range, space or weekly sales file, skipped")
        return None
    m = Model(load(sql, cfg), cfg)
    m.learn(results(m))
    ps = plans(m)
    con.execute("CREATE SCHEMA IF NOT EXISTS app")
    con.execute("CREATE OR REPLACE TABLE app.compass_meta (as_of DATE)")
    con.execute("INSERT INTO app.compass_meta VALUES (?)", [m.as_of])
    print(f"  Compass: {len(m.groups)} store groups, {len(ps)} range plans, ₹{sum(p['gain_year'] for p in ps):,.0f} margin a year")
    return dict(as_of=m.as_of, plans=ps, stores=m.d["stores"])
