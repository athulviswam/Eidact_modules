"""Clients (tenants): creating one, and the demo client for local use."""
import shutil

from . import auth, jobs
from .db import DEMO_INBOX, inbox, load_yaml
from .pg import Jsonb, one, tx

DEMO_SLUG = "demo"
DEMO_PASSWORD = "demo-pass-1234"
DEMO_USERS = [  # email, name, role, store
    ("rhea@demo.eidact.com", "Rhea M.", "planner", None),
    ("arjun@demo.eidact.com", "Arjun K.", "planner", None),
    ("vikram@demo.eidact.com", "Vikram N.", "manager", None),
    ("pooja@demo.eidact.com", "Pooja S.", "store_manager", "S01"),
    ("imran@demo.eidact.com", "Imran T.", "store_manager", "S13"),
    ("meera@demo.eidact.com", "Meera R.", "viewer", None),
    ("admin@demo.eidact.com", "Demo admin", "admin", None),
]


def create_tenant(slug: str, name: str) -> dict:
    slug = slug.strip().lower()
    with tx() as c:
        if one(c, "SELECT 1 FROM tenant WHERE slug = %s", [slug]):
            raise ValueError(f"A client called {slug} already exists")
        t = one(c, "INSERT INTO tenant (slug, name, settings) VALUES (%s, %s, %s) RETURNING *",
                [slug, name.strip(), Jsonb(load_yaml("config/settings.yml"))])
    inbox(slug).mkdir(parents=True, exist_ok=True)
    return t


def copy_demo_files(slug: str, tenant_id: int, by: str = "Demo files"):
    dest = inbox(slug)
    dest.mkdir(parents=True, exist_ok=True)
    with tx() as c:
        for f in sorted(DEMO_INBOX.glob("*.xlsx")):
            shutil.copyfile(f, dest / f.name)
            c.execute("INSERT INTO upload (tenant_id, file, bytes, uploaded_name) VALUES (%s, %s, %s, %s)",
                      [tenant_id, f.name, f.stat().st_size, by])


def ensure_demo() -> dict | None:
    """Local only: a demo client with known passwords and the demo files."""
    with tx() as c:
        t = one(c, "SELECT * FROM tenant WHERE slug = %s", [DEMO_SLUG])
    if t:
        return t
    t = create_tenant(DEMO_SLUG, "Demo Retail Co.")
    for email, name, role, store in DEMO_USERS:
        auth.create_user(t["id"], email, name, role, store, password=DEMO_PASSWORD)
    copy_demo_files(DEMO_SLUG, t["id"])
    jobs.enqueue(t["id"], "first load")
    return t


DEMO_PROMOS = [  # name, product name, region, starts (days from the data date), days, offer, expected lift, real lift
    ("Diapers 2+1", "Diapers M 54s", "Mumbai", 9, 14, "Buy 2, get 1 free", 1.8, None),
    ("Sunscreen summer week", "Sunscreen SPF 50 50g", "Goa", 4, 7, "15% off", 1.5, None),
    ("Snack-time bundle", "Chips 52g masala", None, 20, 10, "Combo with coconut water", 1.4, None),
    ("Baby care fortnight", "Baby wipes 72s", "Pune", -24, 14, "20% off", 1.5, 1.72),
    ("Hair care days", "Shampoo 340ml", None, -38, 7, "Second at half price", 1.6, 1.31),
]


def seed_demo_promotions(slug: str, tenant_id: int, as_of) -> int:
    """Demo clients only: a few offers so the Promotions screen has something to show.
    Runs once; a demo client that already has offers is left alone."""
    from datetime import timedelta
    import pandas as pd
    from . import insights
    as_of = pd.Timestamp(as_of).date()
    with tx() as c:
        if one(c, "SELECT count(*) AS n FROM promotion WHERE tenant_id = %s", [tenant_id])["n"]:
            return 0
    prods = insights._df(slug, "SELECT sku_code, product_name FROM core.product")
    by_name = dict(zip(prods["product_name"], prods["sku_code"]))
    n = 0
    with tx() as c:
        for name, product, region, start, days, offer, lift, real in DEMO_PROMOS:
            sku = by_name.get(product)
            if not sku:
                continue
            s0 = as_of + timedelta(days=start)
            one(c, """INSERT INTO promotion (tenant_id, name, sku_code, region, starts_on, ends_on, offer, expected_lift, real_lift,
                                             status, created_name) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                [tenant_id, name, sku, region, s0, s0 + timedelta(days=days - 1), offer, lift, real,
                 "done" if real else "planned", "Rhea M."])
            n += 1
    return n
