"""Compass: store groups, demand transfer, the optimiser's rules, range plans,
part approval within limits, measuring past changes, and the screens' API."""
import pytest
from fastapi.testclient import TestClient

from eidact import compass, insights
from eidact.tenants import DEMO_PASSWORD


@pytest.fixture(scope="module")
def client(demo):
    from eidact.api import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def m(demo):
    from eidact.db import load_yaml
    cfg = load_yaml("config/settings.yml")
    mm = compass.Model(compass.load(lambda q: insights._df(demo["slug"], q), cfg), cfg)
    return mm.learn(compass.results(mm))


def signed_in(client, email):
    c = TestClient(client.app)
    assert c.post("/api/login", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200
    return c


def test_stores_are_grouped_by_what_their_shoppers_buy(m):
    groups = {frozenset(g["members"]) for g in m.groups}
    assert len(groups) == 4 and sum(len(g) for g in groups) == 20
    # the two Goa stores sell sun care and drinks; they end up together, apart from Mumbai's family stores
    assert m.group_of["S19"] == m.group_of["S20"] != m.group_of["S04"]
    assert all(g["name"].startswith("Strong in") for g in m.groups)


def test_a_line_with_close_substitutes_keeps_more_of_its_shoppers(m):
    s = "S04"
    ns = [k for k in m.listed[(s, "Baby care")] if m.A[k]["need_state"] == "Diapers"]
    one = m.transfer(ns[0], ns[:1])          # nothing else on the shelf
    many = m.transfer(ns[0], ns)
    assert one == 0 and 0 < many <= m.cc["transfer_max"]


def test_plans_keep_the_rules(m):
    ps = compass.plans(m)
    assert 3 <= len(ps) <= 30
    for p in ps:
        assert p["gain_year"] >= m.cc["min_plan_gain_year"]
        for l in p["lines"]:
            for o in l["ops"]:
                if o["op"] == "drop":
                    assert not m.protected(l["store"], o["sku"]), (o["name"], m.protected(l["store"], o["sku"]))
                    if l["why"] != "over_full":
                        assert o["index"] < m.cc["drop_below_index"]
    # every store's range fits its shelf once the plan is applied
    for p in ps:
        for s in p["stores"]:
            new = dict(m.listed[(s, p["category"])])
            for l in p["lines"]:
                if l["store"] != s:
                    continue
                for o in l["ops"]:
                    if o["op"] == "drop":
                        new.pop(o["sku"])
                    else:
                        new[o["sku"]] = o["facings_to"]
            assert sum(new.values()) <= m.capacity[(s, p["category"])]
            nss = {m.A[k]["need_state"] for k in m.listed[(s, p["category"])]}
            assert nss <= {m.A[k]["need_state"] for k in new}, "every need-state keeps a line"


def test_past_changes_are_measured_and_a_hurt_one_is_learned(m):
    res = {r["reason"]: r for r in compass.results(m)}
    assert res["Swapped for a cheaper, smaller sunscreen"]["verdict"] == "hurt"
    assert res["Added the 6-pack for gym-goers"]["verdict"] == "worked"
    sun = next(k for k, a in m.A.items() if a["product_name"] == "Sunscreen SPF 50 50g")
    assert "hurt" in (m.protected("S06", sun) or "")


def test_part_approval_within_the_limit(client):
    rhea, vikram = signed_in(client, "rhea@demo.eidact.com"), signed_in(client, "vikram@demo.eidact.com")
    t = rhea.get("/api/compass/today").json()
    over = next(p for p in t["plans"] if p["status"] == "proposed" and not p["actions"]["approve"]["ok"])
    assert rhea.post(f"/api/compass/plans/{over['plan_id']}/approve", json={}).status_code == 403
    d = rhea.get(f"/api/compass/plans/{over['plan_id']}").json()
    no_drops = [l["line_id"] for l in d["lines"] if not any(o["op"] == "drop" for o in l["ops"])]
    assert no_drops, "an over-limit plan has changes that drop nothing"
    r = rhea.post(f"/api/compass/plans/{over['plan_id']}/approve", json={"lines": no_drops})
    assert r.status_code == 200 and r.json()["status"] == "approved" and len(r.json()["approved_lines"]) == len(no_drops)
    other = next(p for p in t["plans"] if p["status"] == "proposed" and not p["actions"]["approve"]["ok"] and p["plan_id"] != over["plan_id"])
    assert rhea.post(f"/api/compass/plans/{other['plan_id']}/escalate", json={"text": ""}).status_code in (400, 403)
    assert rhea.post(f"/api/compass/plans/{other['plan_id']}/escalate", json={"text": "Big baby-care reset"}).json()["status"] == "escalated"
    assert vikram.post(f"/api/compass/plans/{other['plan_id']}/approve", json={}).json()["status"] == "approved"
    log = rhea.get(f"/api/compass/plans/{other['plan_id']}").json()["history"]
    assert [h["action"] for h in log][-2:] == ["compass_escalate", "compass_approve"]


def test_store_manager_gets_the_shelf_changes(client):
    rhea, pooja = signed_in(client, "rhea@demo.eidact.com"), signed_in(client, "pooja@demo.eidact.com")
    for p in rhea.get("/api/compass/today?store=S01").json()["plans"]:
        if p["status"] == "proposed":
            rhea.post(f"/api/compass/plans/{p['plan_id']}/approve", json={"lines": [l["line_id"] for l in rhea.get(f"/api/compass/plans/{p['plan_id']}").json()["lines"]
                                                                                if l["store"] == "S01" and not l["sales_at_stake"]] or None})
    assert pooja.get("/api/compass/today").status_code == 403
    s = pooja.get("/api/compass/mystore").json()
    assert s["store"] == "S01"
    if s["todo"]:
        t = s["todo"][0]
        assert pooja.post(f"/api/compass/mystore/{t['plan_id']}/{t['line_id']}/done").status_code == 200
        assert pooja.get("/api/compass/mystore").json()["todo"][0]["done"]


def test_screens_api(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    mp = rhea.get("/api/compass/map?category=Snacks").json()
    assert mp["items"] and {i["role"] for i in mp["items"] if i["listed"]} <= {"core", "strong", "niche", "tail"}
    st = rhea.get("/api/compass/stores/S04?category=Baby care").json()
    assert st["category"] == "Baby care" and st["shelf"] and len(st["categories"]) == 5
    b = rhea.get("/api/compass/builder?store=S04&category=Baby care").json()
    ev = rhea.post("/api/compass/builder/evaluate", json={"store": "S04", "category": "Baby care", "range": b["suggestion"]}).json()
    assert abs(ev["d_margin_year"] - b["suggested"]["d_margin_year"]) < 1
    same = rhea.post("/api/compass/builder/evaluate", json={"store": "S04", "category": "Baby care",
                                                            "range": {i["sku"]: i["facings"] for i in b["items"] if i["listed"]}}).json()
    assert abs(same["d_margin_year"]) < 1
    assert len(rhea.get("/api/compass/groups").json()["groups"]) == 4
    assert rhea.get("/api/compass/rules").json()["compass"]["approve_limits"]["planner"] > 0
    for path in ("/", "/crew", "/compass"):
        assert "/static/js/compass.js" in client.get(path).text
