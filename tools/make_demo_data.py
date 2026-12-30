"""Make a synthetic client extract as Excel files in inbox/.

The data is made up, but shaped like a real retail extract: 20 stores,
40 FMCG products, 6 suppliers and 91 days of daily sales and stock.
A few problems are planted on purpose so the data checks have
something to find (a broken barcode, blank store codes, negative stock,
one store's stock missing today, and stock that never sells).

Run:  python tools/make_demo_data.py
"""
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / "inbox"
END = date(2026, 12, 11)          # last day of data ("yesterday")
DAYS = 91
rng = np.random.default_rng(7)

STORES = [
    ("S01", "Andheri West 4", "Mumbai", "Andheri - Jogeshwari"),
    ("S02", "Jogeshwari East", "Mumbai", "Andheri - Jogeshwari"),
    ("S03", "Goregaon East", "Mumbai", "Andheri - Jogeshwari"),
    ("S04", "Borivali West 1", "Mumbai", "Borivali - Dahisar"),
    ("S05", "Malad West", "Mumbai", "Borivali - Dahisar"),
    ("S06", "Bandra West", "Mumbai", "Bandra - Santacruz"),
    ("S07", "Ghatkopar", "Mumbai", "Ghatkopar - Mulund"),
    ("S08", "Colaba", "Mumbai", "South Mumbai"),
    ("S09", "Thane West", "Thane & Navi Mumbai", "Thane"),
    ("S10", "Kharghar", "Thane & Navi Mumbai", "Navi Mumbai"),
    ("S11", "Vashi 2", "Thane & Navi Mumbai", "Navi Mumbai"),
    ("S12", "Panvel 1", "Thane & Navi Mumbai", "Navi Mumbai"),
    ("S13", "Kothrud 2", "Pune", "Pune West"),
    ("S14", "Baner", "Pune", "Pune West"),
    ("S15", "Aundh", "Pune", "Pune West"),
    ("S16", "Wakad", "Pune", "Pune West"),
    ("S17", "Hinjewadi", "Pune", "Pune West"),
    ("S18", "Viman Nagar", "Pune", "Pune East"),
    ("S19", "Panaji", "Goa", "North Goa"),
    ("S20", "Calangute", "Goa", "North Goa"),
]

SUPPLIERS = [
    ("SUP01", "Hygiene Plus", 4, 15000),
    ("SUP02", "BabySoft India", 5, 20000),
    ("SUP03", "SunGuard Care", 6, 15000),
    ("SUP04", "Kaveri Foods", 5, 10000),
    ("SUP05", "Coastal Naturals", 5, 10000),
    ("SUP06", "NutriGo", 7, 10000),
]

# sku, name, category, supplier, unit cost, price, case size, shelf life (days), popularity
PRODUCTS = [
    ("BC001", "Baby wipes 72s", "Baby care", "SUP02", 118, 169, 24, 720, 4.0),
    ("BC002", "Diapers M 54s", "Baby care", "SUP02", 640, 899, 4, 1080, 1.6),
    ("BC003", "Diapers L 46s", "Baby care", "SUP02", 660, 929, 4, 1080, 1.3),
    ("BC004", "Baby lotion 200ml", "Baby care", "SUP02", 155, 225, 12, 540, 1.1),
    ("BC005", "Baby shampoo 200ml", "Baby care", "SUP02", 160, 230, 12, 540, 0.9),
    ("BC006", "Baby powder 100g", "Baby care", "SUP02", 72, 105, 24, 720, 0.8),
    ("BC007", "Rash cream 50g", "Baby care", "SUP02", 140, 199, 12, 540, 0.7),
    ("PC001", "Sunscreen SPF 50 50g", "Personal care", "SUP03", 290, 425, 12, 540, 1.8),
    ("PC002", "Sunscreen SPF 30 100ml", "Personal care", "SUP03", 250, 365, 12, 540, 1.0),
    ("PC003", "Face wash 100ml", "Personal care", "SUP03", 120, 175, 24, 540, 2.2),
    ("PC004", "Body lotion 400ml", "Personal care", "SUP01", 210, 299, 12, 720, 1.2),
    ("PC005", "Shampoo 340ml", "Personal care", "SUP01", 230, 329, 12, 720, 1.9),
    ("PC006", "Toothpaste 150g", "Personal care", "SUP01", 72, 105, 36, 720, 3.2),
    ("PC007", "Toothbrush soft", "Personal care", "SUP01", 28, 45, 48, 1440, 2.4),
    ("PC008", "Deodorant spray 150ml", "Personal care", "SUP01", 160, 239, 24, 1080, 1.7),
    ("HH001", "Handwash refill 750ml", "Home & hygiene", "SUP01", 99, 149, 12, 720, 2.6),
    ("HH002", "Handwash pump 250ml", "Home & hygiene", "SUP01", 68, 99, 24, 720, 1.8),
    ("HH003", "Hand sanitiser 500ml", "Home & hygiene", "SUP01", 140, 199, 12, 720, 0.9),
    ("HH004", "Floor cleaner 1L", "Home & hygiene", "SUP01", 135, 195, 12, 720, 1.1),
    ("HH005", "Dishwash gel 500ml", "Home & hygiene", "SUP01", 82, 119, 24, 720, 1.5),
    ("HH006", "Tissue box 100s", "Home & hygiene", "SUP01", 55, 85, 36, 1440, 1.4),
    ("BV001", "Coconut water 200ml", "Beverages", "SUP05", 30, 45, 24, 180, 4.5),
    ("BV002", "Orange juice 1L", "Beverages", "SUP05", 85, 125, 12, 150, 1.6),
    ("BV003", "Mixed fruit juice 200ml", "Beverages", "SUP05", 18, 30, 30, 150, 3.0),
    ("BV004", "Electrolyte drink 500ml", "Beverages", "SUP05", 38, 60, 24, 270, 1.9),
    ("BV005", "Green tea 25s", "Beverages", "SUP05", 110, 160, 24, 540, 1.0),
    ("BV006", "Instant coffee 50g", "Beverages", "SUP05", 125, 185, 24, 540, 1.3),
    ("SN001", "Chips 52g salted", "Snacks", "SUP04", 14, 20, 60, 120, 5.0),
    ("SN002", "Chips 52g masala", "Snacks", "SUP04", 14, 20, 60, 120, 4.6),
    ("SN003", "Nachos 150g", "Snacks", "SUP04", 60, 90, 24, 180, 1.4),
    ("SN004", "Roasted makhana 80g", "Snacks", "SUP04", 95, 140, 24, 180, 1.1),
    ("SN005", "Peanut chikki 100g", "Snacks", "SUP04", 25, 40, 48, 180, 1.8),
    ("SN006", "Digestive biscuits 250g", "Snacks", "SUP04", 42, 65, 36, 270, 2.5),
    ("SN007", "Multigrain cookies 150g", "Snacks", "SUP04", 48, 75, 36, 270, 1.2),
    ("SN008", "Protein bar 40g", "Snacks", "SUP06", 55, 90, 36, 120, 2.0),
    ("SN009", "Granola 400g", "Snacks", "SUP06", 260, 375, 12, 270, 0.7),
    ("SN010", "Oats 1kg", "Snacks", "SUP06", 150, 215, 12, 365, 1.2),
    ("SN011", "Muesli 500g", "Snacks", "SUP06", 240, 345, 12, 270, 0.6),
    ("SN012", "Trail mix 150g", "Snacks", "SUP06", 130, 190, 24, 180, 0.8),
    ("SN013", "Dark chocolate 80g", "Snacks", "SUP06", 85, 125, 48, 270, 1.6),
]

dates = [END - timedelta(days=DAYS - 1 - i) for i in range(DAYS)]
store_size = {s[0]: rng.uniform(1.2, 3.2) for s in STORES}
region = {s[0]: s[2] for s in STORES}
supplier_of = {p[0]: p[3] for p in PRODUCTS}
real_lead = {"SUP01": 4, "SUP02": 5, "SUP03": 7, "SUP04": 8, "SUP05": 5, "SUP06": 7}

sales_rows, stock_rows = [], []
for s in STORES:
    sc = s[0]
    for p in PRODUCTS:
        sku, pop = p[0], p[8]
        base = pop * store_size[sc] * rng.uniform(0.7, 1.3)
        # how many days of stock each weekly top-up aims for
        target_days = rng.choice([9, 11, 13, 15])
        if rng.random() < 0.10:
            target_days = 6                       # chronically under-stocked
        if sku == "BC001" and region[sc] == "Pune":
            target_days = 60                      # far too much baby wipes in Pune
        if sku == "BC004" and region[sc] == "Pune":
            target_days = 95                      # baby lotion piling up in Pune
        if sku == "SN008" and sc in ("S06", "S08", "S14"):
            target_days = 70                      # protein bars that won't sell in time
        avg_planned = base
        on_hand = int(avg_planned * target_days)
        for i, d in enumerate(dates):
            lam = base * (1.25 if d.weekday() >= 5 else 1.0)
            recent = i >= DAYS - 14
            if recent and sku == "BC001" and region[sc] == "Mumbai":
                lam *= 1.6                        # wipes demand jump in Mumbai
            if recent and sku in ("BV001", "PC001", "PC002") and region[sc] == "Goa":
                lam *= 1.45                       # Goa tourist season
            phantom = sc in ("S01", "S12") and sku in ("HH003", "PC002", "SN009") and i >= DAYS - 10
            demand = 0 if phantom else rng.poisson(lam)
            sold = min(demand, max(on_hand, 0))
            on_hand -= sold
            # weekly top-up on Mondays; Kaveri Foods arrives 3 days late in the last 6 weeks
            topup_day = 0
            if supplier_of[sku] == "SUP04" and i >= DAYS - 42:
                topup_day = 3
            if d.weekday() == topup_day:
                on_hand = max(on_hand, int(avg_planned * target_days))
            if sold > 0:
                sales_rows.append((d, sc, sku, int(sold), round(sold * p[5] * rng.uniform(0.92, 1.0), 2)))
            stock_rows.append((d, sc, sku, int(on_hand)))

sales = pd.DataFrame(sales_rows, columns=["date", "store_code", "sku_code", "units", "net_sales"])
stock = pd.DataFrame(stock_rows, columns=["date", "store_code", "sku_code", "closing_stock"])

# --- planted problems -------------------------------------------------------
broken = sales.sample(30, random_state=1).copy()
broken["sku_code"] = "8.90123E+12"                       # barcode mangled by Excel
blank = sales.sample(5, random_state=2).copy()
blank["store_code"] = None                               # rows with no store
sales = pd.concat([sales, broken, blank], ignore_index=True)
last = stock["date"] == END
neg_idx = stock[last].sample(6, random_state=3).index
stock.loc[neg_idx, "closing_stock"] = -2                 # negative stock
stock = stock[~(last & (stock["store_code"] == "S11"))]  # Vashi 2 sent no stock today

# --- deliveries over the last 13 weeks, for the supplier scorecard ---------
deliv = []
po = 1000
for sup, name, promised, _ in SUPPLIERS:
    for w in range(13):
        for k in range(rng.integers(3, 6)):
            po += 1
            od = END - timedelta(days=91 - w * 7 - int(rng.integers(0, 3)))
            late = real_lead[sup] - promised
            actual = promised + max(0, int(rng.normal(late, 1.0)))
            qty = int(rng.integers(40, 400))
            short = rng.uniform(0.75, 0.95) if (sup == "SUP03" and qty > 250) else rng.uniform(0.97, 1.0)
            if od + timedelta(days=actual) <= END:
                deliv.append((f"PO{po}", sup, od, od + timedelta(days=promised), od + timedelta(days=actual), qty, int(qty * short)))
deliveries = pd.DataFrame(deliv, columns=["po_number", "supplier_code", "order_date", "promised_date",
                                          "received_date", "qty_ordered", "qty_received"])

# --- open orders (placed, not yet received) --------------------------------
open_rows = []
for i in range(60):
    s = STORES[int(rng.integers(0, len(STORES)))][0]
    p = PRODUCTS[int(rng.integers(0, len(PRODUCTS)))]
    if p[0] == "BC001" and region[s] == "Mumbai":
        continue                                         # nothing on order for the wipes gap
    od = END - timedelta(days=int(rng.integers(0, 3)))
    open_rows.append((f"PO{2000 + i}", p[3], s, p[0], int(p[6] * rng.integers(1, 4)), od,
                      od + timedelta(days=dict((x[0], x[2]) for x in SUPPLIERS)[p[3]])))
orders = pd.DataFrame(open_rows, columns=["po_number", "supplier_code", "store_code", "sku_code",
                                          "qty", "order_date", "expected_date"])

stores = pd.DataFrame([(a, b, c, d, "Maharashtra" if c != "Goa" else "Goa") for a, b, c, d in STORES],
                      columns=["store_code", "store_name", "region", "cluster", "state"])
products = pd.DataFrame([p[:8] for p in PRODUCTS],
                        columns=["sku_code", "product_name", "category", "supplier_code", "unit_cost",
                                 "price", "case_size", "shelf_life_days"])
DEPARTMENTS = {"Baby care": "Mother & baby", "Personal care": "Personal care & beauty", "Home & hygiene": "Home",
               "Snacks": "Food & drink", "Beverages": "Food & drink"}
products.insert(3, "department", products["category"].map(DEPARTMENTS))
products["barcode"] = [f"890{1000000000 + i * 7919}" for i in range(len(products))]
suppliers = pd.DataFrame(SUPPLIERS, columns=["supplier_code", "supplier_name", "promised_lead_days",
                                             "min_order_value"])

INBOX.mkdir(exist_ok=True)
for name, df in [("stores", stores), ("products", products), ("suppliers", suppliers),
                 ("sales", sales), ("stock", stock), ("deliveries", deliveries), ("open_orders", orders)]:
    df.to_excel(INBOX / f"{name}.xlsx", index=False)
    print(f"{name:12s} {len(df):>7,} rows -> inbox/{name}.xlsx")
