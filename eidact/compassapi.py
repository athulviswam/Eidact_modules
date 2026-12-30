"""The data behind Compass's screens: Range reviews, a plan, the Range map, a store's
shelves, Store groups, the Range builder, Did it work?, Range rules and the store
manager's list of shelf changes."""
from collections import defaultdict
from datetime import date
from statistics import median

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel

from . import compass, compassflow, insights
from .pg import q, tx
from .workflow import NotAllowed, tenant_settings

router = APIRouter(prefix="/api/compass")


def user_dep(req: HttpRequest):
    from .api import current_user, user_any
    return current_user(user_any(req))


def _cfg(u):
    with tx() as c:
        return tenant_settings(c, u.tenant_id)


def _planner(u):
    if u.role == "store_manager":
        raise HTTPException(403, "Store managers see their own shelf changes instead")
    if not u.has("view_network"):
        raise HTTPException(403, "Your role can't see ranges")


def model(u) -> compass.Model:
    cfg = _cfg(u)

    def make():
        sql = lambda s: insights._df(u.tenant_slug, s)
        if not compass.has_compass(sql):
            return None
        m = compass.Model(compass.load(sql, cfg), cfg)
        return m.learn(compass.results(m))
    m = insights._cached(u.tenant_slug, "compass_model", make)
    if m is None:
        raise HTTPException(409, "Compass isn't set up yet: upload catalogue.xlsx, range.xlsx, space.xlsx and weekly_sales.xlsx, then run a build")
    return m


def results(u, m):
    return insights._cached(u.tenant_slug, "compass_results", lambda: compass.results(m))


def _f(v):
    return round(float(v), 2)


def pview(u, p: dict, cfg: dict, m: compass.Model, done=frozenset()) -> dict:
    a = compassflow.allowed(u, p, cfg)
    out = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in p.items() if k not in ("lines",)}
    out["actions"] = a
    out["n_lines"] = len(p["lines"])
    out["approved_gain"] = sum(l["d_margin_year"] for l in p["lines"] if l["line_id"] in set(p["approved_lines"] or []))
    out["done"] = sum((p["plan_id"], l) in done for l in (p["approved_lines"] or []))
    return out


def _filters(m: compass.Model):
    st = m.d["stores"]
    regions = [dict(name=r, stores=[dict(code=x.store_code, name=x.store_name) for x in g.itertuples()]) for r, g in st.groupby("region", sort=False)]
    return dict(categories=sorted(m.cat["category"].unique()), groups=[dict(id=g["id"], name=g["name"], n=len(g["members"])) for g in m.groups],
                regions=regions)


def _over_full(m):
    out = []
    for (s, c), cur in m.listed.items():
        cap = m.capacity.get((s, c))
        if cap is not None and sum(cur.values()) > cap:
            out.append(dict(store=s, category=c, used=int(sum(cur.values())), capacity=cap))
    return out


# --- Range reviews ---------------------------------------------------------------------
@router.get("/today")
def today(category: str | None = None, group: str | None = None, region: str | None = None, store: str | None = None, u=Depends(user_dep)):
    _planner(u)
    cfg, m = _cfg(u), model(u)
    ps = compassflow.plans(u.tenant_id, m.as_of)
    st = m.d["stores"].set_index("store_code")
    in_region = set(st.index[st["region"] == region]) if region else None

    def keep(p):
        return ((not category or p["category"] == category) and (not group or p["group_id"] == group)
                and (not store or store in p["stores"]) and (not in_region or in_region & set(p["stores"])))
    ps = [p for p in ps if keep(p)]
    done = compassflow.done(u.tenant_id)
    views = [pview(u, p, cfg, m, done) for p in ps]
    open_ = [p for p in ps if p["status"] in compassflow.OPEN]
    res = results(u, m)
    full = [x for x in _over_full(m) if (not store or x["store"] == store) and (not category or x["category"] == category)
            and (not in_region or x["store"] in in_region) and (not group or m.group_of.get(x["store"]) == group)]
    by_cat = defaultdict(float)
    for p in open_:
        by_cat[p["category"]] += p["gain_year"]
    appr = [p for p in ps if p["status"] == "approved"]
    tiles = dict(gain=sum(p["gain_year"] for p in open_), sales=sum(p["sales_year"] for p in open_),
                 drops=sum(sum(o["op"] == "drop" for l in p["lines"] for o in l["ops"]) for p in open_),
                 adds=sum(sum(o["op"] == "add" for l in p["lines"] for o in l["ops"]) for p in open_),
                 stores=len({s for p in open_ for s in p["stores"]}), over_full=len(full), over_full_stores=len({x["store"] for x in full}),
                 checked=len(res), worked=sum(r["verdict"] == "worked" for r in res), hurt=sum(r["verdict"] == "hurt" for r in res),
                 lines=sum(len(m.listed.get(k, {})) for k in m.listed), skus=len(m.cat))
    return dict(as_of=m.as_of.isoformat(), plans=views, tiles=tiles, filters=_filters(m), limit=compassflow.limit(u, cfg),
                picked={k: v for k, v in dict(category=category, group=group, region=region, store=store).items() if v},
                by_category=sorted([dict(category=k, gain=v) for k, v in by_cat.items()], key=lambda x: -x["gain"]),
                approved=dict(n=len(appr), gain=sum(pview(u, p, cfg, m)["approved_gain"] for p in appr)),
                results=[dict(reason=r["reason"], verdict=r["verdict"], lift=r["lift"], stores=r["stores"]) for r in res[:3]])


# --- a plan ----------------------------------------------------------------------------
def shelf(m: compass.Model, store: str, category: str, lines=()) -> list[dict]:
    """A store's shelf for one category: each line's facings now and after the plan's changes."""
    now = m.listed.get((store, category), {})
    after = dict(now)
    changed = {}
    for l in lines:
        for o in l["ops"]:
            if o["op"] == "drop":
                after.pop(o["sku"], None)
            else:
                after[o["sku"]] = o["facings_to"]
            changed[o["sku"]] = o["op"]
    ev = m.evaluate(store, category, after)
    out = []
    for s in sorted(set(now) | set(after), key=lambda x: (m.A[x]["need_state"], -(m.R.get((store, x)) or {}).get("sales_w", 0))):
        r = m.R.get((store, s)) or {}
        out.append(dict(sku=s, name=m.A[s]["product_name"], need_state=m.A[s]["need_state"], brand=m.A[s]["brand"],
                        own_brand=bool(m.A[s]["own_brand"]), before=int(now.get(s, 0)), after=int(after.get(s, 0)),
                        sales_w=_f(r.get("sales_w", 0)), after_w=_f(ev["lines"].get(s, {}).get("sales", 0)), index=_f(r.get("index", 1)),
                        change=changed.get(s), protected=m.protected(store, s)))
    return out


@router.get("/plans/{pid}")
def plan(pid: str, u=Depends(user_dep)):
    _planner(u)
    cfg, m = _cfg(u), model(u)
    with tx() as c:
        try:
            p = compassflow.get(c, u.tenant_id, pid)
        except KeyError:
            raise HTTPException(404, "No such range plan")
        hist = q(c, "SELECT logged_at, user_name, role, action, detail FROM audit_log WHERE tenant_id = %s AND play_id = %s ORDER BY logged_at",
                 [u.tenant_id, pid])
    out = pview(u, p, cfg, m)
    out["history"] = [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in h.items()} for h in hist]
    out["lines"] = p["lines"]
    # changes grouped: the same change at several stores is one row
    rows = defaultdict(lambda: dict(line_ids=[], stores=[], d_margin_year=0.0, d_sales_year=0.0, sales_at_stake=0.0))
    for l in p["lines"]:
        r = rows[l["label"]]
        r["label"], r["why"], r["ops"], r["kind"] = l["label"], l["why"], l["ops"], l["why"]
        r["line_ids"].append(l["line_id"])
        r["stores"].append(dict(code=l["store"], name=l["store_name"], line_id=l["line_id"], text=l["text"], d_margin_year=l["d_margin_year"]))
        r["d_margin_year"] += l["d_margin_year"]
        r["d_sales_year"] += l["d_sales_year"]
        r["sales_at_stake"] += l["sales_at_stake"]
    out["rows"] = sorted(rows.values(), key=lambda r: (r["why"] != "over_full", -r["d_margin_year"]))
    by_store = defaultdict(list)
    for l in p["lines"]:
        by_store[l["store"]].append(l)
    st = m.d["stores"].set_index("store_code")
    out["shelves"] = [dict(store=s, name=st.loc[s, "store_name"], capacity=m.capacity.get((s, p["category"])),
                           used=int(sum(m.listed.get((s, p["category"]), {}).values())), items=shelf(m, s, p["category"], ls))
                      for s, ls in sorted(by_store.items())]
    g = next(x for x in m.groups if x["id"] == p["group_id"])
    out["group"] = dict(id=g["id"], name=g["name"], members=g["members"], top=g["top"][:3])
    return out


class Act(BaseModel):
    text: str = ""
    lines: list[str] | None = None


@router.post("/plans/{pid}/{action}")
def plan_act(pid: str, action: str, body: Act, req: HttpRequest, u=Depends(user_dep)):
    from .api import client_ip
    if action == "check":
        return plan_check(pid, body, u)
    if action not in ("approve", "reject", "escalate"):
        raise HTTPException(404, "Unknown action")
    try:
        p = compassflow.act(u, pid, action, body.text, body.lines, client_ip(req))
    except KeyError:
        raise HTTPException(404, "No such range plan")
    except NotAllowed as e:
        raise HTTPException(403, str(e))
    return pview(u, p, _cfg(u), model(u))


def plan_check(pid: str, body: Act, u=Depends(user_dep)):
    """Whether you could approve these lines yourself: their sales at stake against your limit."""
    _planner(u)
    with tx() as c:
        try:
            p = compassflow.get(c, u.tenant_id, pid)
        except KeyError:
            raise HTTPException(404, "No such range plan")
    a = compassflow.allowed(u, p, _cfg(u), body.lines)
    return dict(approve=a["approve"], stake=a["stake"], limit=a["limit"])


# --- Range map -------------------------------------------------------------------------
ROLES = {"core": "Core: sells and hard to replace", "strong": "Sells, but shoppers would switch",
         "niche": "Slow, but its shoppers have nothing else", "tail": "Slow and replaceable: review"}


@router.get("/map")
def range_map(category: str | None = None, group: str | None = None, u=Depends(user_dep)):
    _planner(u)
    m = model(u)
    category = category or sorted(m.cat["category"].unique())[0]
    p = m.perf[m.perf["category"] == category]
    if group:
        p = p[p["group"] == group]
    stores = sorted(m.group_of) if not group else [s for s, g in m.group_of.items() if g == group]
    items = []
    for sku in m.in_cat[category]:
        a = m.A[sku]
        rs = p[p["sku_code"] == sku]
        per = [r.margin_w / max(r.facings, 1) for r in rs.itertuples()]
        tr = [m.transfer(sku, [o for o in m.listed[(r.store_code, category)] if o != sku]) for r in rs.itertuples()]
        by_g = {}
        for g in m.groups:
            x = m.perf[(m.perf["sku_code"] == sku) & (m.perf["group"] == g["id"])]
            n_in = len(g["members"])
            by_g[g["id"]] = dict(listed=len(x), of=n_in, index=_f(x["norm"].median() / (m.chain_rate.get(sku) or 1)) if len(x) else None)
        items.append(dict(sku=sku, name=a["product_name"], need_state=a["need_state"], brand=a["brand"], tier=a["price_tier"],
                          own_brand=bool(a["own_brand"]), must=bool(a["must_carry"]), listed=len(rs), of=len(stores),
                          sales_year=_f(rs["sales_w"].sum() * 52), margin_facing=_f(median(per)) if per else 0.0,
                          stay=_f(1 - median(tr)) if tr else None, by_group=by_g,
                          new="too new" in (m.protected(rs["store_code"].iloc[0], sku) or "") if len(rs) else False))
    carried = [i for i in items if i["listed"]]
    mf = median([i["margin_facing"] for i in carried]) if carried else 0
    for i in items:
        if not i["listed"]:
            i["role"] = None
            continue
        hi, uniq = i["margin_facing"] >= mf, (i["stay"] or 0) >= 0.4
        i["role"] = "core" if hi and uniq else "strong" if hi else "niche" if uniq else "tail"
    items.sort(key=lambda i: (i["need_state"], -i["sales_year"]))
    return dict(category=category, group=group, items=items, roles=ROLES, median_margin_facing=_f(mf), filters=_filters(m),
                groups=[dict(id=g["id"], name=g["name"], n=len(g["members"])) for g in m.groups])


# --- Stores ----------------------------------------------------------------------------
@router.get("/stores/{code}")
def store_view(code: str, category: str | None = None, u=Depends(user_dep)):
    _planner(u)
    cfg, m = _cfg(u), model(u)
    code = code.upper()
    st = m.d["stores"].set_index("store_code")
    if code not in st.index:
        raise HTTPException(404, "No such store")
    ps = [p for p in compassflow.plans(u.tenant_id, m.as_of) if code in p["stores"]]
    cats = []
    for c in sorted(m.cat["category"].unique()):
        cur = m.listed.get((code, c), {})
        rs = [m.R[(code, s)] for s in cur]
        review = [s for s in cur if (m.R[(code, s)]["index"] < cfg["compass"]["drop_below_index"]) and not m.protected(code, s)]
        cats.append(dict(category=c, used=int(sum(cur.values())), capacity=m.capacity.get((code, c)), lines=len(cur),
                         sales_year=_f(sum(r["sales_w"] for r in rs) * 52), margin_year=_f(sum(r["margin_w"] for r in rs) * 52),
                         review=len(review), gaps=len(m.gaps(code, c)),
                         changes=sum(1 for p in ps if p["category"] == c for l in p["lines"] if l["store"] == code)))
    category = category or max(cats, key=lambda x: (x["changes"], x["review"]))["category"]
    lines = [dict(l, plan_id=p["plan_id"], plan_status=p["status"]) for p in ps if p["category"] == category for l in p["lines"] if l["store"] == code]
    gaps = sorted([dict(sku=s, name=m.A[s]["product_name"], need_state=m.A[s]["need_state"], expected_w=_f(m.expected(code, s, cfg["compass"]["add_facings"])),
                        stores_like=m.group_count.get((m.group_of[code], s), 0)) for s in m.gaps(code, category)], key=lambda x: -x["expected_w"])
    g = next(x for x in m.groups if x["id"] == m.group_of[code])
    return dict(store=dict(code=code, name=st.loc[code, "store_name"], region=st.loc[code, "region"], cluster=st.loc[code, "cluster"]),
                group=dict(id=g["id"], name=g["name"], top=g["top"][:3], n=len(g["members"])), categories=cats, category=category,
                shelf=shelf(m, code, category, [l for l in lines if l["plan_status"] != "rejected"]), plan_lines=lines, gaps=gaps[:8],
                capacity=m.capacity.get((code, category)), filters=_filters(m))


@router.get("/groups")
def groups(u=Depends(user_dep)):
    _planner(u)
    m = model(u)
    st = m.d["stores"].set_index("store_code")
    sales = m.perf.groupby("store_code")["sales_w"].sum()
    return dict(groups=[dict(id=g["id"], name=g["name"], top=g["top"], low=g["low"],
                             stores=[dict(code=s, name=st.loc[s, "store_name"], region=st.loc[s, "region"], cluster=st.loc[s, "cluster"],
                                          sales_year=_f(sales.get(s, 0) * 52)) for s in g["members"]],
                             regions=sorted({st.loc[s, "region"] for s in g["members"]})) for g in m.groups],
                n_stores=len(m.group_of))


# --- Range builder ---------------------------------------------------------------------
@router.get("/builder")
def builder(store: str, category: str, u=Depends(user_dep)):
    _planner(u)
    cfg, m = _cfg(u), model(u)
    store = store.upper()
    now = m.listed.get((store, category))
    if now is None:
        raise HTTPException(404, "That store doesn't carry this category")
    suggestion = dict(now)
    for ch in m.optimise(store, category):
        for o in ch["ops"]:
            if o["op"] == "drop":
                suggestion.pop(o["sku"], None)
            else:
                suggestion[o["sku"]] = o["facings_to"]
    items = []
    gaps = set(m.gaps(store, category))
    for s in m.in_cat[category]:
        r = m.R.get((store, s)) or {}
        if s not in now and s not in gaps and not m.group_count.get((m.group_of[store], s)) and not m.chain_rate.get(s):
            continue
        items.append(dict(sku=s, name=m.A[s]["product_name"], need_state=m.A[s]["need_state"], brand=m.A[s]["brand"], tier=m.A[s]["price_tier"],
                          own_brand=bool(m.A[s]["own_brand"]), price=_f(m.A[s]["price"]), margin_pct=_f(m.A[s]["margin_pct"]),
                          listed=s in now, facings=int(now.get(s, 0)), sales_w=_f(r.get("sales_w", 0)), index=_f(r.get("index", 1)) if r else None,
                          expected_w=_f(m.expected(store, s, cfg["compass"]["add_facings"])) if s not in now else None,
                          gap=s in gaps, stores_like=m.group_count.get((m.group_of[store], s), 0), protected=m.protected(store, s) if s in now else None,
                          suggested=int(suggestion.get(s, 0))))
    items.sort(key=lambda i: (i["need_state"], not i["listed"], -(i["sales_w"] or i["expected_w"] or 0)))
    st = m.d["stores"].set_index("store_code")
    return dict(store=dict(code=store, name=st.loc[store, "store_name"], group=m.gname[m.group_of[store]]), category=category, items=items,
                capacity=m.capacity.get((store, category)), now=evaluate_view(m, store, category, now),
                suggested=evaluate_view(m, store, category, suggestion), suggestion=suggestion, filters=_filters(m))


def evaluate_view(m, store, category, rng):
    ev = m.evaluate(store, category, rng)
    return dict(sales_year=_f(ev["sales"] * 52), margin_year=_f(ev["margin"] * 52), d_sales_year=_f(ev["d_sales"] * 52),
                d_margin_year=_f(ev["d_margin"] * 52), lost_year=_f(ev["lost"] * 52), used=ev["used"], capacity=ev["capacity"],
                lines=len(rng), per_line={k: _f(v["sales"] * 52) for k, v in ev["lines"].items()})


class Try(BaseModel):
    store: str
    category: str
    range: dict[str, int]


@router.post("/builder/evaluate")
def builder_eval(body: Try, u=Depends(user_dep)):
    _planner(u)
    m = model(u)
    rng = {k.upper(): int(v) for k, v in body.range.items() if int(v) > 0 and k.upper() in m.A}
    if (body.store.upper(), body.category) not in m.listed:
        raise HTTPException(404, "That store doesn't carry this category")
    return evaluate_view(m, body.store.upper(), body.category, rng)


# --- Did it work? ----------------------------------------------------------------------
@router.get("/results")
def did_it_work(u=Depends(user_dep)):
    _planner(u)
    m = model(u)
    st = m.d["stores"].set_index("store_code")
    rs = results(u, m)
    return dict(results=[dict(r, change_date=r["change_date"].isoformat(), store_names=[f"{s} {st.loc[s, 'store_name']}" for s in r["stores"]],
                              group_names=sorted({m.gname[m.group_of[s]] for s in r["stores"]})) for r in rs])


@router.get("/rules")
def rules(u=Depends(user_dep)):
    _planner(u)
    m = model(u)
    return dict(compass=_cfg(u)["compass"], must=[m.A[s]["product_name"] for s in m.cat.index if m.A[s]["must_carry"]],
                new=[dict(name=m.A[s]["product_name"], launched=m.A[s]["launch_date"].isoformat()) for s in m.cat.index
                     if isinstance(m.A[s]["launch_date"], date) and m.A[s]["launch_date"] > m.cutoff])


# --- the store manager's shelf changes ---------------------------------------------------
@router.get("/mystore")
def my_store(u=Depends(user_dep)):
    if u.role != "store_manager" or not u.store:
        raise HTTPException(403, "This page is for store managers")
    m = model(u)
    done = compassflow.done(u.tenant_id)
    todo, coming = [], []
    for p in compassflow.plans(u.tenant_id, m.as_of):
        for l in p["lines"]:
            if l["store"] != u.store:
                continue
            item = dict(plan_id=p["plan_id"], line_id=l["line_id"], category=p["category"], label=l["label"], ops=l["ops"], why=l["why"],
                        done=(p["plan_id"], l["line_id"]) in done)
            if p["status"] == "approved" and l["line_id"] in (p["approved_lines"] or []):
                todo.append(item)
            elif p["status"] in compassflow.OPEN:
                coming.append(item)
    st = m.d["stores"].set_index("store_code")
    return dict(store=u.store, name=st.loc[u.store, "store_name"] if u.store in st.index else u.store, todo=todo, coming=len(coming),
                group=m.gname.get(m.group_of.get(u.store), ""))


@router.post("/mystore/{pid}/{line_id}/done")
def my_store_done(pid: str, line_id: str, req: HttpRequest, u=Depends(user_dep)):
    from .api import client_ip
    if u.role != "store_manager":
        raise HTTPException(403, "This is for store managers")
    try:
        compassflow.mark_done(u, pid, line_id, client_ip(req))
    except KeyError:
        raise HTTPException(404, "No such change")
    except NotAllowed as e:
        raise HTTPException(403, str(e))
    return dict(ok=True)
