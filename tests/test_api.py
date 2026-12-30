"""The web API: sign-in, client separation, first-password change, uploads."""
import pytest
from fastapi.testclient import TestClient

from eidact import auth, tenants
from eidact.tenants import DEMO_PASSWORD


@pytest.fixture(scope="module")
def client(demo):
    from eidact.api import app
    with TestClient(app) as c:
        yield c


def signed_in(client, email, password=DEMO_PASSWORD):
    c = TestClient(client.app)
    r = c.post("/api/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def test_sign_in_and_roles(client):
    assert client.get("/api/plays").status_code == 401
    rhea = signed_in(client, "rhea@demo.eidact.com")
    me = rhea.get("/api/me").json()
    assert me["company"] == "Demo Retail Co." and me["has_data"] and me["approve_limit"] == 500000
    assert len(rhea.get("/api/plays").json()) > 0
    pooja = signed_in(client, "pooja@demo.eidact.com")
    assert pooja.get("/api/plays").status_code == 403
    assert all(t["store_code"] == "S01" for t in pooja.get("/api/tasks").json())


def test_session_cookie_is_httponly(client):
    r = TestClient(client.app).post("/api/login", json={"email": "meera@demo.eidact.com", "password": DEMO_PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_security_headers(client):
    h = client.get("/").headers
    assert h["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in h["content-security-policy"]


def test_clients_never_see_each_other(client, demo):
    other = tenants.create_tenant("other-co", "Other Co")
    _, pw = auth.create_user(other["id"], "boss@other.com", "Boss", "manager", password="other-pass-12345")
    boss = signed_in(client, "boss@other.com", pw)
    rhea = signed_in(client, "rhea@demo.eidact.com")
    demo_play = rhea.get("/api/plays").json()[0]["play_id"]
    assert boss.get(f"/api/plays/{demo_play}").status_code == 404
    assert boss.post(f"/api/plays/{demo_play}/approve", json={"text": ""}).status_code == 404
    assert boss.get("/api/plays").json() == []
    assert boss.get("/api/summary").status_code == 409        # no data of its own yet
    assert all(p["email"].endswith("@other.com") for p in boss.get("/api/team").json()["people"])
    assert boss.get("/api/audit").json() == [] or all("demo" not in str(x) for x in boss.get("/api/audit").json())


def test_new_people_must_choose_a_password(client):
    admin = signed_in(client, "admin@demo.eidact.com")
    r = admin.post("/api/team", json={"email": "New.Planner@Demo.Eidact.com", "name": "New Planner", "role": "planner"})
    assert r.status_code == 200, r.text
    temp = r.json()["temporary_password"]
    new = signed_in(client, "new.planner@demo.eidact.com", temp)
    assert new.get("/api/plays").status_code == 403
    assert new.post("/api/password", json={"current": temp, "new": "short"}).status_code == 400
    assert new.post("/api/password", json={"current": temp, "new": "a-much-better-password"}).status_code == 200
    assert new.get("/api/plays").status_code == 200
    planner = signed_in(client, "rhea@demo.eidact.com")
    assert planner.post("/api/team", json={"email": "x@demo.eidact.com", "name": "X", "role": "admin"}).status_code == 403


def test_uploads_are_checked(client):
    vikram = signed_in(client, "vikram@demo.eidact.com")
    assert vikram.post("/api/data/upload", files={"file": ("notes.xlsx", b"PK...", "application/octet-stream")}).status_code == 400
    assert vikram.post("/api/data/upload", files={"file": ("sales.xlsx", b"hello", "application/octet-stream")}).status_code == 400
    rhea = signed_in(client, "rhea@demo.eidact.com")
    assert rhea.get("/api/data").status_code == 403
    assert vikram.post("/api/data/build").json()["status"] in ("queued", "running")


def test_repeated_wrong_passwords_are_slowed(client):
    c = TestClient(client.app)
    codes = [c.post("/api/login", json={"email": "imran@demo.eidact.com", "password": "wrong"}).status_code for _ in range(9)]
    assert codes[:8] == [401] * 8 and codes[8] == 429
    assert c.post("/api/login", json={"email": "imran@demo.eidact.com", "password": DEMO_PASSWORD}).status_code == 429


SCREENS = ["/api/today", "/api/network", "/api/network?category=Baby care", "/api/products", "/api/products/BC001", "/api/orders",
           "/api/results", "/api/whatif/options", "/api/forecast-review", "/api/forecast-review?weeks=8", "/api/suppliers",
           "/api/promotions", "/api/data-health/summary", "/api/rules/summary", "/api/today?region=Mumbai", "/api/whatif/item",
           "/api/whatif/item?sku=BC001"]


def test_every_screen_loads_for_a_planner(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    for path in SCREENS:
        assert rhea.get(path).status_code == 200, path
    r = rhea.post("/api/whatif", json={"target": 0.985, "classes": "A"}).json()
    assert r["new"]["shelves"] > r["now"]["shelves"] and r["new"]["stock"] > r["now"]["stock"]


def test_the_queue_gets_what_planners_scan_for(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    assert "built_at" in rhea.get("/api/me").json()
    plays = rhea.get("/api/today").json()["plays"]
    orders = [p for p in plays if p["kind"] in ("order", "move")]
    assert orders and all(p["summary"]["lines"] > 0 and p["summary"]["stores"] > 0 and p["summary"]["regions"] for p in orders)
    assert all(p["summary"] is None for p in plays if p["kind"] == "question")
    assert any(p["summary"]["empty_now"] > 0 for p in orders) and all(p["summary"]["lands"] for p in orders)


def test_today_narrows_to_a_department_region_product_or_store(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    full = rhea.get("/api/today").json()
    f = full["filters"]
    deps = {d["name"]: d["categories"] for d in f["departments"]}
    assert deps["Mother & baby"] == ["Baby care"] and deps["Food & drink"] == ["Beverages", "Snacks"]
    assert sum(len(r["stores"]) for r in f["regions"]) == 20 and len(f["products"]) == 40
    t = rhea.get("/api/today", params={"department": "Mother & baby", "region": "Mumbai"}).json()
    assert t["picked"] == {"department": "Mother & baby", "region": "Mumbai"} and t["scope"]["stores"] == 8
    assert 0 < len(t["plays"]) < len(full["plays"]) and t["scope"]["plays_all"] == len(full["plays"])
    assert all(p["scope"]["lines_in"] > 0 for p in t["plays"])
    assert 0 < t["network"]["sales_at_risk"] < full["network"]["sales_at_risk"]
    assert {r["region"] for r in t["risk_by_region"]} == {"Mumbai"}
    one = rhea.get("/api/today", params={"sku": "BC001", "store": "S01"}).json()
    assert one["scope"] == {"products": 1, "stores": 1, "plays_all": len(full["plays"])}
    assert all(p["scope"]["lines_in"] >= 1 for p in one["plays"])
    none = rhea.get("/api/today", params={"category": "No such category"}).json()
    assert none["plays"] == [] and none["network"]["sales_at_risk"] == 0


def test_network_category_changes_only_the_tiles(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    a, b = rhea.get("/api/network").json(), rhea.get("/api/network", params={"category": "Baby care"}).json()
    assert a["regions"] == b["regions"] and a["clusters"] == b["clusters"] and b["category"] == "Baby care"
    tiles = a["tiles"]
    assert set(tiles) == {""} | set(a["categories"])
    assert abs(sum(tiles[c]["at_risk"] for c in a["categories"]) - tiles[""]["at_risk"]) < 1
    assert all(sum(t["buckets"]) == 20 for t in tiles.values())


def test_one_product_what_if_matches_how_pitot_planned(client):
    from statistics import NormalDist
    rhea = signed_in(client, "rhea@demo.eidact.com")
    d = rhea.get("/api/whatif/item", params={"sku": "BC001"}).json()
    p, pl = d["product"], d["planning"]
    assert p["name"] == "Baby wipes 72s" and p["department"] == "Mother & baby" and len(d["stores"]) == 20
    z = NormalDist().inv_cdf(p["service_target"])
    for st in d["stores"]:
        assert abs(st["forecast"] - max(pl["recent_weight"] * st["recent"] + (1 - pl["recent_weight"]) * st["long"], 0.05)) < 0.01
        assert abs(st["safety"] - z * st["sigma"] * (p["lead_days"] + pl["review_days"]) ** 0.5) < 0.05
    assert len(d["weekday"]) == 7 and abs(sum(d["weekday"]) / 7 - 1) < 0.01
    assert len({h["date"] for h in d["history"]}) == 56
    assert rhea.get("/api/whatif/item", params={"sku": "NOPE"}).status_code == 404


def test_charts_get_their_data(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    t = rhea.get("/api/today").json()
    assert len(t["trend"]["shelves_weekly"]) >= 4 and len(t["trend"]["daily"]) >= 14
    assert t["risk_by_region"] and t["risk_by_region"][0]["at_risk"] >= t["risk_by_region"][-1]["at_risk"]
    pts = rhea.post("/api/whatif/curve", json={"classes": "A"}).json()["points"]
    stock = [p["stock"] for p in pts]
    assert len(pts) == 10 and stock == sorted(stock)          # a higher shelf target always holds more stock
    assert rhea.get("/api/results").json()["target"] == 0.98


def test_store_managers_get_only_their_page(client):
    pooja = signed_in(client, "pooja@demo.eidact.com")
    for path in SCREENS:
        assert pooja.get(path).status_code == 403, path
    s = pooja.get("/api/store/today").json()
    assert s["store"] == "S01" and all(t["store_code"] == "S01" for t in s["tasks"])
    assert pooja.post("/api/store/customer-asked", json={"text": "Baby wipes 72s"}).status_code == 200


def test_promotions_plan_an_order(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    r = rhea.post("/api/promotions", json={"name": "Diapers 2+1", "sku_code": "BC002", "region": "Mumbai", "starts_on": "2026-12-20",
                                           "ends_on": "2026-12-30", "offer": "2+1", "expected_lift": 2.0})
    assert r.status_code == 200, r.text
    p = next(x for x in rhea.get("/api/promotions").json()["promotions"] if x["id"] == r.json()["id"])
    assert p["expected_units"] > 0 and p["order_units"] >= 0 and p["stores"] > 0
    meera = signed_in(client, "meera@demo.eidact.com")
    assert meera.post("/api/promotions", json={"name": "x", "sku_code": "BC002", "starts_on": "2026-12-20", "ends_on": "2026-12-21"}).status_code == 403


def test_approving_part_of_a_play(client):
    rhea = signed_in(client, "rhea@demo.eidact.com")
    big = next(p for p in rhea.get("/api/plays").json() if p["status"] == "proposed" and p["value"] > 500000 and p["kind"] == "order")
    lines = rhea.get(f"/api/plays/{big['play_id']}").json()["lines"]
    assert rhea.post(f"/api/plays/{big['play_id']}/approve", json={"text": ""}).status_code == 403      # whole play: over her limit
    keep, total = [], 0
    for l in sorted(lines, key=lambda l: l["value"]):
        if total + l["value"] > 450000:
            break
        keep.append(l["line_no"]); total += l["value"]
    drop = [l["line_no"] for l in lines if l["line_no"] not in keep]
    r = rhea.post(f"/api/plays/{big['play_id']}/approve", json={"text": "", "exclude": drop})
    assert r.status_code == 200, r.text
    assert abs(r.json()["approved_value"] - total) < 1
    detail = rhea.get(f"/api/plays/{big['play_id']}").json()
    assert sorted(l["line_no"] for l in detail["lines"] if l["excluded"]) == sorted(drop)
    csv = rhea.get("/api/export/approved.csv").text
    assert big["play_id"] in csv and csv.count(big["play_id"]) == len(keep)


def test_a_products_file_without_departments_still_loads(tmp_path):
    import pandas as pd
    from eidact import ingest
    from eidact.db import load_yaml
    spec = load_yaml("contracts/files.yml")["products"]
    pd.DataFrame([dict(sku_code="X1", product_name="Thing", category="Snacks", supplier_code="SUP01", unit_cost=1, price=2)]) \
        .to_excel(tmp_path / "products.xlsx", index=False)
    df, issues, _ = ingest.check_file("products", spec, "t", inbox=tmp_path)
    assert df is not None and "department" in df.columns and df["department"].isna().all()
    assert not [i for i in issues if i["severity"] == "error"]
