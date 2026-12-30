"""Crew: staffing need, the draft roster's rules, decisions, approvals and the screens' API."""
from collections import defaultdict

import pytest
from fastapi.testclient import TestClient

from eidact import crew, crewflow
from eidact.tenants import DEMO_PASSWORD


@pytest.fixture(scope="module")
def client(demo):
    from eidact.api import app
    with TestClient(app) as c:
        yield c


def signed_in(client, email):
    c = TestClient(client.app)
    assert c.post("/api/login", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200
    return c


CFG = {"crew": dict(customers_per_person=35, min_people_open=2, pharmacist_always=True)}


def test_need_is_a_pharmacist_plus_one_per_35_customers():
    import pandas as pd
    cust = pd.DataFrame(dict(store_code="S01", dow=0, hour=[8, 9, 10, 11], customers=[0, 35, 36, 140]))
    stores = pd.DataFrame(dict(store_code=["S01"], opens=[8], closes=[12]))
    n = crew.need(cust, stores, CFG)
    assert len(n) == 7 * 4
    assert list(n[n.dow == 0].sort_values("hour")["need"]) == [2, 2, 3, 5]   # floor, Rx + 1, rounds up, Rx + 4


def test_span_and_labels():
    assert crew.hname(8) == "8 am" and crew.hname(12) == "12 pm" and crew.hname(23) == "11 pm"
    assert crew.span(8, 16) == "8 am–4 pm" and crew.span(15, 23) == "3–11 pm"


def test_demo_roster_keeps_every_rule(demo):
    from eidact.insights import _df
    shifts = _df(demo["slug"], "SELECT staff_id, day, start_h, end_h FROM app.crew_shift").itertuples(index=False)
    shifts = [tuple(int(v) if i else v for i, v in enumerate(r)) for r in shifts]
    by = defaultdict(list)
    for sid, d, a, b in shifts:
        by[sid].append((d, a, b))
    assert len(shifts) > 500
    for sid, ss in by.items():
        hours = sum(b - a for _, a, b in ss)
        assert hours <= 48, sid
        days = sorted(d for d, _, _ in ss)
        assert len(days) == len(set(days)) and len(days) <= 6, sid
        ss.sort()
        for (d1, a1, b1), (d2, a2, b2) in zip(ss, ss[1:]):
            assert (d2 - d1) * 24 + a2 - b1 >= 11, f"{sid} rests under 11 h"


def test_demo_has_the_three_pharmacist_gaps_and_merged_decisions(demo):
    from eidact import pg
    with pg.tx() as c:
        rows = pg.q(c, "SELECT kind, store_code, rx, status FROM crew_decision WHERE tenant_id=%s AND status <> 'expired'", (demo["id"],))
    covers = sorted(r["store_code"] for r in rows if r["kind"] == "cover")
    assert covers == ["S07", "S12", "S19"]
    assert sum(r["kind"] == "leave" for r in rows) == 3
    assert sum(r["kind"] == "trim" for r in rows) == 1
    assert 10 <= len(rows) <= 40, "decisions are merged into a list a planner can work through"


def test_planner_limit_and_send_up(client):
    rhea, vikram = signed_in(client, "rhea@demo.eidact.com"), signed_in(client, "vikram@demo.eidact.com")
    ds = rhea.get("/api/crew/today").json()["decisions"]
    over = next(d for d in ds if d["status"] == "proposed" and not d["actions"]["approve"]["ok"])
    assert rhea.post(f"/api/crew/decisions/{over['decision_id']}/approve", json={}).status_code == 403
    assert rhea.post(f"/api/crew/decisions/{over['decision_id']}/escalate", json={"text": ""}).status_code in (400, 403)
    r = rhea.post(f"/api/crew/decisions/{over['decision_id']}/escalate", json={"text": "Weekends are up"})
    assert r.status_code == 200 and r.json()["status"] == "escalated"
    r = vikram.post(f"/api/crew/decisions/{over['decision_id']}/approve", json={})
    assert r.status_code == 200 and r.json()["status"] == "approved"


def test_approving_changes_the_roster_and_coverage(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    before = rhea.get("/api/crew/coverage?view=approved").json()["tiles"]["short"]
    ds = rhea.get("/api/crew/today").json()["decisions"]
    d = next(x for x in ds if x["kind"] == "cover" and x["status"] == "proposed" and x["actions"]["approve"]["ok"])
    assert rhea.post(f"/api/crew/decisions/{d['decision_id']}/approve", json={}).status_code == 200
    after = rhea.get("/api/crew/coverage?view=approved").json()["tiles"]
    assert after["short"] < before
    roster = rhea.get(f"/api/crew/roster/{d['store_code']}").json()
    assert any(w.get("changed_by") for p in roster["people"] for w in p["week"].values() if w)
    log = rhea.get(f"/api/crew/decisions/{d['decision_id']}").json()["history"]
    assert any(h["action"] == "crew_approve" for h in log)


def test_store_manager_sees_only_their_team(client):
    pooja = signed_in(client, "pooja@demo.eidact.com")
    assert pooja.get("/api/crew/today").status_code == 403
    s = pooja.get("/api/crew/store").json()
    assert s["store"] == "S01" and len(s["days"]) == 7


def test_screens_api(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    t = rhea.get("/api/crew/today?region=Goa").json()
    assert all(d["region"] in ("Goa", None) for d in t["decisions"])
    p = rhea.get("/api/crew/people?store=S01").json()
    assert p["people"] and all(x["store"] == "S01" for x in p["people"])
    assert rhea.get("/api/crew/rules").json()["crew"]["customers_per_person"] == 35
    w = rhea.post("/api/crew/whatif", json={"region": "Goa", "customers_per_person": 30}).json()
    assert w["new"]["need"] > w["now"]["need"]


def test_each_app_has_its_own_address(client):
    for path in ("/", "/crew"):
        r = client.get(path)
        assert r.status_code == 200 and "/static/js/crew.js" in r.text and r.headers["cache-control"] == "no-cache"
