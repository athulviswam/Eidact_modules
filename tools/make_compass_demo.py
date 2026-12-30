"""Make Compass's demo files in demo/inbox. Synthetic, fixed by a seed.

    catalogue.xlsx      every product Compass can range: the 40 Pitot products plus more,
                        with need-state, brand, pack size, price tier and own brand
    range.xlsx          what each store carries now, and how many facings
    space.xlsx          shelf facings each store has for each category
    weekly_sales.xlsx   26 weeks of sales, store x product
    range_changes.xlsx  range changes made 12 weeks ago, so Compass can check them

The story planted in the data: every store carries much the same range (it was
set for the average store), but the stores' shoppers differ. Family stores sell
value packs and baby care; young-professional stores sell protein, coffee and
skincare; premium stores sell premium lines; the two Goa stores sell sunscreen
and drinks. So each store has slow lines that a similar store's shoppers would
buy instead, lines it doesn't carry that sell well in stores like it, and some
over-full shelves.

    python tools/make_compass_demo.py
"""
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

INBOX = Path(__file__).resolve().parents[1] / "demo" / "inbox"
rng = np.random.default_rng(31)
LAST_WEEK = date(2026, 12, 6)                  # a Sunday: the last full week before the demo's data date
WEEKS = [LAST_WEEK - timedelta(weeks=k) for k in range(25, -1, -1)]
CHANGE_WEEK = 14                               # range changes made at the start of week 14 of 26

pitot = pd.read_excel(INBOX / "products.xlsx")
stores = pd.read_excel(INBOX / "stores.xlsx")

PROFILE = {  # who shops at each store (hidden: Compass works the groups out from what sells)
    **{s: "family" for s in ["S02", "S04", "S05", "S07", "S09", "S10", "S12", "S16"]},
    **{s: "young" for s in ["S01", "S03", "S13", "S14", "S15", "S17", "S18"]},
    **{s: "premium" for s in ["S06", "S08", "S11"]},
    **{s: "holiday" for s in ["S19", "S20"]},
}
SIZE = {s: 1.0 + 0.5 * rng.random() for s in stores["store_code"]}
SIZE.update({"S08": 0.8, "S06": 1.25, "S20": 0.75, "S01": 1.35})

# need-state -> category, base weekly units in an average store, and how each profile buys it
NS = {
    "Diapers":            ("Baby care", 9, dict(family=1.7, young=0.6, premium=0.9, holiday=0.5)),
    "Baby wipes":         ("Baby care", 10, dict(family=1.5, young=0.7, premium=1.0, holiday=0.7)),
    "Baby skincare":      ("Baby care", 6, dict(family=1.4, young=0.6, premium=1.2, holiday=0.5)),
    "Baby food":          ("Baby care", 5, dict(family=1.6, young=0.5, premium=1.0, holiday=0.4)),
    "Sun care":           ("Personal care", 6, dict(family=0.6, young=1.0, premium=1.3, holiday=3.2)),
    "Face care":          ("Personal care", 8, dict(family=0.7, young=1.5, premium=1.5, holiday=0.9)),
    "Hair care":          ("Personal care", 9, dict(family=1.1, young=1.0, premium=1.1, holiday=0.8)),
    "Oral care":          ("Personal care", 14, dict(family=1.3, young=0.9, premium=0.9, holiday=0.8)),
    "Body care":          ("Personal care", 7, dict(family=1.0, young=1.0, premium=1.2, holiday=1.4)),
    "Deodorants":         ("Personal care", 7, dict(family=0.8, young=1.4, premium=1.0, holiday=1.0)),
    "Hand hygiene":       ("Home & hygiene", 10, dict(family=1.3, young=0.8, premium=0.9, holiday=0.8)),
    "Floor and surface":  ("Home & hygiene", 6, dict(family=1.5, young=0.6, premium=0.8, holiday=0.5)),
    "Dishwash":           ("Home & hygiene", 6, dict(family=1.4, young=0.7, premium=0.8, holiday=0.5)),
    "Tissues":            ("Home & hygiene", 8, dict(family=1.0, young=1.0, premium=1.1, holiday=1.3)),
    "Juices":             ("Beverages", 12, dict(family=1.2, young=0.8, premium=1.0, holiday=1.6)),
    "Hydration":          ("Beverages", 11, dict(family=0.7, young=1.3, premium=1.0, holiday=2.2)),
    "Tea and coffee":     ("Beverages", 7, dict(family=0.8, young=1.6, premium=1.3, holiday=0.6)),
    "Chips and nachos":   ("Snacks", 22, dict(family=1.1, young=0.9, premium=0.7, holiday=1.8)),
    "Biscuits":           ("Snacks", 14, dict(family=1.5, young=0.8, premium=0.8, holiday=0.9)),
    "Healthy snacks":     ("Snacks", 8, dict(family=0.6, young=1.6, premium=1.4, holiday=0.8)),
    "Protein and bars":   ("Snacks", 7, dict(family=0.4, young=2.0, premium=1.2, holiday=0.6)),
    "Breakfast":          ("Snacks", 6, dict(family=1.0, young=1.4, premium=1.4, holiday=0.5)),
    "Chocolate":          ("Snacks", 9, dict(family=0.9, young=1.0, premium=1.5, holiday=1.1)),
}
TIER = {  # how each profile buys value, mainstream and premium lines
    "family": dict(value=1.45, mainstream=1.0, premium=0.45),
    "young": dict(value=0.8, mainstream=1.0, premium=1.15),
    "premium": dict(value=0.45, mainstream=0.9, premium=1.8),
    "holiday": dict(value=0.9, mainstream=1.0, premium=1.0),
}
DEPT = {"Baby care": "Mother & baby", "Personal care": "Personal care & beauty", "Home & hygiene": "Home",
        "Beverages": "Food & drink", "Snacks": "Food & drink"}
SUP = {"Baby care": "SUP02", "Personal care": "SUP03", "Home & hygiene": "SUP01", "Beverages": "SUP05", "Snacks": "SUP04"}
OWN = "Daily Care"                       # the chain's own brand (fictional)

# the 40 Pitot products, placed in their need-states
PITOT_NS = {"BC001": "Baby wipes", "BC002": "Diapers", "BC003": "Diapers", "BC004": "Baby skincare", "BC005": "Baby skincare",
            "BC006": "Baby skincare", "BC007": "Baby skincare", "PC001": "Sun care", "PC002": "Sun care", "PC003": "Face care",
            "PC004": "Body care", "PC005": "Hair care", "PC006": "Oral care", "PC007": "Oral care", "PC008": "Deodorants",
            "HH001": "Hand hygiene", "HH002": "Hand hygiene", "HH003": "Hand hygiene", "HH004": "Floor and surface",
            "HH005": "Dishwash", "HH006": "Tissues", "BV001": "Hydration", "BV002": "Juices", "BV003": "Juices",
            "BV004": "Hydration", "BV005": "Tea and coffee", "BV006": "Tea and coffee", "SN001": "Chips and nachos",
            "SN002": "Chips and nachos", "SN003": "Chips and nachos", "SN004": "Healthy snacks", "SN005": "Healthy snacks",
            "SN006": "Biscuits", "SN007": "Biscuits", "SN008": "Protein and bars", "SN009": "Breakfast", "SN010": "Breakfast",
            "SN011": "Breakfast", "SN012": "Healthy snacks", "SN013": "Chocolate"}
PITOT_BRAND = {"BC": "LittleOne", "PC": "Glowell", "HH": "Sparkle", "BV": "TropiCo", "SN": "Munchy"}

# more products per need-state: (name, brand, pack size, price tier, price, cost share)
MORE = {
    "Diapers": [("Diapers S 62s", "Cuddle", "regular", "mainstream", 849), ("Diapers XL 40s", "LittleOne", "regular", "mainstream", 949),
                ("Diaper pants M 76s", "Cuddle", "large", "mainstream", 1199), ("Diaper pants L 30s", "Daily Care", "regular", "value", 499),
                ("Organic diapers M 44s", "Pure Baby", "regular", "premium", 1299)],
    "Baby wipes": [("Baby wipes 3 x 72s", "LittleOne", "large", "value", 449), ("Water wipes 60s", "Pure Baby", "regular", "premium", 299),
                   ("Baby wipes 80s", "Daily Care", "regular", "value", 129)],
    "Baby skincare": [("Baby massage oil 200ml", "Cuddle", "regular", "mainstream", 245), ("Baby cream 100g", "Pure Baby", "regular", "premium", 349),
                      ("Baby soap 3 x 75g", "Daily Care", "large", "value", 135)],
    "Baby food": [("Rice cereal 300g", "Nurture", "regular", "mainstream", 285), ("Fruit puree pouch 4s", "Pure Baby", "small", "premium", 399),
                  ("Wheat apple cereal 300g", "Nurture", "regular", "mainstream", 295), ("Multigrain cereal 500g", "Daily Care", "large", "value", 325),
                  ("Teething rusks 100g", "Nurture", "small", "mainstream", 145)],
    "Sun care": [("Sunscreen gel SPF 50 50ml", "SunShield", "small", "premium", 545), ("Sunscreen kids SPF 50 100ml", "SunShield", "regular", "premium", 599),
                 ("Sunscreen SPF 40 travel 30ml", "Glowell", "small", "mainstream", 199), ("Aloe after-sun gel 200ml", "Daily Care", "regular", "value", 175),
                 ("Tinted sunscreen SPF 50 40ml", "Lumea", "small", "premium", 799)],
    "Face care": [("Vitamin C serum 30ml", "Lumea", "small", "premium", 699), ("Niacinamide serum 30ml", "Lumea", "small", "premium", 599),
                  ("Moisturiser 100ml", "Glowell", "regular", "mainstream", 299), ("Face wash neem 150ml", "Daily Care", "regular", "value", 149),
                  ("Micellar water 200ml", "Lumea", "regular", "premium", 449), ("Face scrub 100g", "Glowell", "regular", "mainstream", 199),
                  ("Sheet mask 3s", "Lumea", "small", "premium", 299)],
    "Hair care": [("Anti-dandruff shampoo 340ml", "Hairva", "regular", "mainstream", 359), ("Conditioner 180ml", "Hairva", "regular", "mainstream", 249),
                  ("Shampoo 650ml", "Glowell", "large", "value", 499), ("Hair oil coconut 300ml", "Daily Care", "regular", "value", 145),
                  ("Argan hair serum 50ml", "Lumea", "small", "premium", 449), ("Onion shampoo 250ml", "Hairva", "regular", "premium", 399)],
    "Oral care": [("Toothpaste 2 x 150g", "Brite", "large", "value", 189), ("Sensitive toothpaste 70g", "Brite", "small", "premium", 165),
                  ("Mouthwash 250ml", "Brite", "regular", "mainstream", 145), ("Toothbrush 3s", "Daily Care", "large", "value", 99),
                  ("Kids toothpaste 80g", "Brite", "small", "mainstream", 85), ("Electric toothbrush heads 2s", "Brite", "small", "premium", 549)],
    "Body care": [("Body wash 250ml", "Fresha", "regular", "mainstream", 249), ("Soap 4 x 100g", "Daily Care", "large", "value", 159),
                  ("Body butter 200ml", "Lumea", "regular", "premium", 549), ("Prickly heat powder 150g", "Fresha", "regular", "value", 115)],
    "Deodorants": [("Roll-on 50ml", "Fresha", "small", "mainstream", 199), ("Body spray 150ml", "Fresha", "regular", "value", 179),
                   ("Perfume spray 120ml", "Lumea", "regular", "premium", 449), ("Deo stick 40g", "Glowell", "small", "premium", 329)],
    "Hand hygiene": [("Handwash 3 x 185ml", "Sparkle", "large", "value", 199), ("Sanitiser 50ml", "Daily Care", "small", "value", 45),
                     ("Foaming handwash 250ml", "CleanPro", "regular", "premium", 225)],
    "Floor and surface": [("Floor cleaner 2L", "Sparkle", "large", "value", 349), ("Bathroom cleaner 500ml", "CleanPro", "regular", "mainstream", 145),
                          ("Disinfectant spray 225ml", "CleanPro", "regular", "premium", 269), ("Floor cleaner 1L", "Daily Care", "regular", "value", 149)],
    "Dishwash": [("Dishwash bar 3 x 200g", "Sparkle", "large", "value", 99), ("Dishwash gel 1L", "Daily Care", "large", "value", 189),
                 ("Scrub pads 3s", "CleanPro", "small", "mainstream", 79)],
    "Tissues": [("Pocket tissues 10s", "Daily Care", "small", "value", 60), ("Kitchen towels 2 rolls", "Sparkle", "regular", "mainstream", 159),
                ("Wet wipes 30s", "Fresha", "small", "mainstream", 99)],
    "Juices": [("Apple juice 1L", "TropiCo", "regular", "mainstream", 135), ("Guava juice 200ml", "Daily Care", "small", "value", 25),
               ("Cold-pressed orange 250ml", "PressCo", "small", "premium", 120), ("Mango drink 600ml", "TropiCo", "regular", "value", 40),
               ("Pomegranate juice 1L", "PressCo", "regular", "premium", 199)],
    "Hydration": [("Packaged water 1L", "Daily Care", "regular", "value", 20), ("Coconut water 1L", "TropiCo", "large", "mainstream", 145),
                  ("Sports drink 500ml", "FitFuel", "regular", "mainstream", 50), ("Sparkling water 300ml", "PressCo", "small", "premium", 65),
                  ("ORS drink 200ml", "Daily Care", "small", "value", 35)],
    "Tea and coffee": [("Cold coffee 200ml", "Brewbean", "small", "mainstream", 60), ("Filter coffee 200g", "Brewbean", "regular", "mainstream", 225),
                       ("Masala tea 250g", "Daily Care", "regular", "value", 145), ("Coffee beans 250g", "Brewbean", "regular", "premium", 549),
                       ("Herbal tea 20s", "Leafly", "small", "premium", 249)],
    "Chips and nachos": [("Chips 90g cream onion", "Crunchies", "regular", "mainstream", 40), ("Banana chips 150g", "Daily Care", "regular", "value", 60),
                         ("Baked chips 60g", "FitFuel", "small", "premium", 65), ("Party pack chips 200g", "Crunchies", "large", "value", 99),
                         ("Kettle chips 125g", "Crunchies", "regular", "premium", 149)],
    "Biscuits": [("Cream biscuits 120g", "Munchy", "small", "value", 30), ("Marie biscuits 500g", "Daily Care", "large", "value", 70),
                 ("Butter cookies 300g", "Munchy", "regular", "mainstream", 120), ("Oat cookies 150g", "FitFuel", "small", "premium", 99),
                 ("Glucose biscuits 4 x 100g", "Daily Care", "large", "value", 50)],
    "Healthy snacks": [("Mixed seeds 200g", "FitFuel", "regular", "premium", 249), ("Ragi chips 60g", "FitFuel", "small", "mainstream", 50),
                       ("Almonds 200g", "Daily Care", "regular", "mainstream", 299), ("Quinoa puffs 50g", "FitFuel", "small", "premium", 75)],
    "Protein and bars": [("Protein bar 6 pack", "FitFuel", "large", "premium", 499), ("Peanut butter 340g", "FitFuel", "regular", "mainstream", 199),
                         ("Whey protein 500g", "FitFuel", "regular", "premium", 1499), ("Energy bar 35g", "Munchy", "small", "value", 30),
                         ("High-protein muesli 400g", "FitFuel", "regular", "premium", 399), ("Protein shake 200ml", "FitFuel", "small", "premium", 120)],
    "Breakfast": [("Corn flakes 475g", "OatHouse", "regular", "mainstream", 199), ("Instant oats 500g", "Daily Care", "regular", "value", 115),
                  ("Chocos 375g", "OatHouse", "regular", "mainstream", 225), ("Overnight oats 400g", "OatHouse", "regular", "premium", 299)],
    "Chocolate": [("Milk chocolate 50g", "Munchy", "small", "value", 50), ("Chocolate 4-pack", "Munchy", "large", "mainstream", 160),
                  ("Sea salt dark 100g", "Cocoa & Co", "regular", "premium", 249), ("Sugar-free chocolate 50g", "Cocoa & Co", "small", "premium", 125)],
}

rows = []
for p in pitot.itertuples():
    ns = PITOT_NS[p.sku_code]
    tier = "premium" if p.price >= 300 and NS[ns][0] != "Baby care" else "mainstream"
    rows.append(dict(sku_code=p.sku_code, product_name=p.product_name, category=p.category, department=p.department,
                     need_state=ns, brand=PITOT_BRAND[p.sku_code[:2]], pack_size="regular", price_tier=tier, own_brand="no",
                     supplier_code=p.supplier_code, price=float(p.price), unit_cost=float(p.unit_cost)))
pre = {"Baby care": "BC", "Personal care": "PC", "Home & hygiene": "HH", "Beverages": "BV", "Snacks": "SN"}
count = {k: 1 + max(int(c[2:]) for c in pitot["sku_code"] if c.startswith(k)) for k in pre.values()}
for ns, items in MORE.items():
    cat = NS[ns][0]
    for name, brand, size, tier, price in items:
        code = f"{pre[cat]}{count[pre[cat]]:03d}"; count[pre[cat]] += 1
        own = brand == OWN
        cost = round(price * (0.58 if own else {"value": 0.74, "mainstream": 0.70, "premium": 0.64}[tier]), 2)
        rows.append(dict(sku_code=code, product_name=name, category=cat, department=DEPT[cat], need_state=ns, brand=brand,
                         pack_size=size, price_tier=tier, own_brand="yes" if own else "no",
                         supplier_code="SUP07" if own else SUP[cat], price=float(price), unit_cost=cost))
cat_df = pd.DataFrame(rows)
# launch dates: most lines are old; a few launched in the last 10 weeks (Compass protects them)
cat_df["launch_date"] = [date(2024, 1, 1) + timedelta(days=int(rng.integers(0, 600))) for _ in range(len(cat_df))]
NEW = ["Sparkling water 300ml", "Kettle chips 125g", "Overnight oats 400g", "Sheet mask 3s"]
cat_df.loc[cat_df["product_name"].isin(NEW), "launch_date"] = [LAST_WEEK - timedelta(weeks=int(w)) for w in (6, 8, 5, 9)]
MUST = ["Diapers M 54s", "Baby wipes 72s", "Toothpaste 150g", "Handwash refill 750ml", "Packaged water 1L", "Shampoo 340ml"]
cat_df["must_carry"] = np.where(cat_df["product_name"].isin(MUST), "yes", "no")

# how well each product sells for its need-state, before any store effect (some lines are just weak)
appeal = {r.sku_code: float(rng.lognormal(0, 0.45)) for r in cat_df.itertuples()}
for weak in ["Multigrain cookies 150g", "Mouthwash 250ml", "Chocos 375g", "Deo stick 40g", "Scrub pads 3s", "Quinoa puffs 50g",
             "Baby powder 100g", "Bathroom cleaner 500ml", "Herbal tea 20s", "Cream biscuits 120g", "Conditioner 180ml"]:
    appeal[cat_df.loc[cat_df.product_name == weak, "sku_code"].iloc[0]] = 0.35
by_ns = cat_df.groupby("need_state")["sku_code"].apply(list).to_dict()
info = cat_df.set_index("sku_code")

# the range each store carries: a chain-wide core set for the average store, plus some local picks
store_codes = list(stores["store_code"])
core = set()
for ns, skus in by_ns.items():
    ranked = sorted(skus, key=lambda s: -appeal[s] * (1.4 if info.loc[s, "price_tier"] == "mainstream" else 1))
    core |= set(ranked[: max(2, round(len(skus) * 0.6))])
core |= set(pitot["sku_code"])                    # Pitot's 40 are everywhere
core |= {s for s in info.index if info.loc[s, "product_name"] in ["Multigrain cookies 150g", "Mouthwash 250ml", "Chocos 375g", "Deo stick 40g", "Scrub pads 3s", "Herbal tea 20s", "Conditioner 180ml", "Cream biscuits 120g"]}
local = {  # lines some stores added on their own
    "premium": [s for s in info.index if info.loc[s, "price_tier"] == "premium"],
    "young": [s for s in info.index if info.loc[s, "need_state"] in ("Protein and bars", "Face care", "Tea and coffee", "Healthy snacks")],
    "family": [s for s in info.index if info.loc[s, "price_tier"] == "value" or info.loc[s, "need_state"] in ("Baby food", "Diapers")],
    "holiday": [s for s in info.index if info.loc[s, "need_state"] in ("Sun care", "Hydration", "Chips and nachos")],
}
fac0 = {"Diapers": 3, "Baby wipes": 2, "Chips and nachos": 3, "Juices": 2, "Hydration": 2, "Oral care": 2, "Biscuits": 2}
range_rows = []
for s in store_codes:
    pr = PROFILE[s]
    listed = set(core)
    extra = [x for x in local[pr] if x not in listed]
    listed |= set(rng.choice(extra, size=min(len(extra), int(len(extra) * 0.35)), replace=False)) if extra else set()
    for x in rng.choice(sorted(listed - set(pitot["sku_code"])), size=6, replace=False):   # a few random gaps
        if info.loc[x, "must_carry"] == "no":
            listed.discard(x)
    for x in sorted(listed):
        if info.loc[x, "launch_date"] > LAST_WEEK - timedelta(weeks=10) and rng.random() < 0.5:
            continue
        f = fac0.get(info.loc[x, "need_state"], 1) + (1 if info.loc[x, "pack_size"] == "large" else 0)
        since = max(info.loc[x, "launch_date"], date(2025, 1, 1) + timedelta(days=int(rng.integers(0, 200))))
        range_rows.append(dict(store_code=s, sku_code=x, facings=int(f), listed_since=since))
range_df = pd.DataFrame(range_rows)

# past range changes, 12 weeks ago: one worked, one hurt, one added a range that sold
change_date = WEEKS[CHANGE_WEEK] - timedelta(days=6)
def sku(name): return info.index[info["product_name"] == name][0]
CHANGES = [  # (stores, dropped, added, reason, effect on the need-state's sales afterwards)
    (["S04", "S05", "S09"], "Multigrain cookies 150g", "Marie biscuits 500g", "Slow line swapped for own-brand value pack", 1.14),
    (["S06"], "Sunscreen SPF 50 50g", "Sunscreen SPF 40 travel 30ml", "Swapped for a cheaper, smaller sunscreen", 0.84),
    (["S13", "S14"], None, "Protein bar 6 pack", "Added the 6-pack for gym-goers", 1.16),
]
chg_rows = []
for ss, out, inn, why, eff in CHANGES:
    for s in ss:
        if out:
            chg_rows.append(dict(change_date=change_date, store_code=s, sku_code=sku(out), change="dropped", reason=why))
        chg_rows.append(dict(change_date=change_date, store_code=s, sku_code=sku(inn), change="added", reason=why))
chg_df = pd.DataFrame(chg_rows)
# the range file shows the range as it is now: after the changes
for r in chg_df.itertuples():
    if r.change == "dropped":
        range_df = range_df[~((range_df.store_code == r.store_code) & (range_df.sku_code == r.sku_code))]
    elif not ((range_df.store_code == r.store_code) & (range_df.sku_code == r.sku_code)).any():
        range_df = pd.concat([range_df, pd.DataFrame([dict(store_code=r.store_code, sku_code=r.sku_code, facings=2, listed_since=change_date)])])
range_df = range_df.sort_values(["store_code", "sku_code"]).reset_index(drop=True)

# shelf space: about what each store's range needs now, a few categories over-full
cap_rows = []
need = range_df.merge(info[["category"]], left_on="sku_code", right_index=True).groupby(["store_code", "category"])["facings"].sum()
for (s, c), f in need.items():
    squeeze = rng.choice([0.92, 1.0, 1.0, 1.04, 1.08])
    if (s, c) in {("S08", "Personal care"), ("S01", "Snacks"), ("S20", "Beverages"), ("S11", "Snacks")}:
        squeeze = 0.86
    cap_rows.append(dict(store_code=s, category=c, facings=int(round(f * squeeze))))
space_df = pd.DataFrame(cap_rows)

# weekly sales, store x product, for every week the product was on the shelf
listed_at = {}
for r in range_df.itertuples():
    listed_at[(r.store_code, r.sku_code)] = (r.facings, r.listed_since)
for r in chg_df.itertuples():   # dropped lines were on the shelf until the change
    if r.change == "dropped":
        listed_at[(r.store_code, r.sku_code)] = (1 + (info.loc[r.sku_code, "pack_size"] == "large"), date(2025, 3, 1), r.change_date)
added_at = {(r.store_code, r.sku_code): r.change_date for r in chg_df.itertuples() if r.change == "added"}
eff_at = {}
for ss, out, inn, why, eff in CHANGES:
    for s in ss:
        eff_at[(s, info.loc[sku(inn), "need_state"])] = eff
# dearer lines sell fewer units: units fall with price against the need-state's typical price
ns_price = cat_df.groupby("need_state")["price"].median().to_dict()
pfac = {r.sku_code: (ns_price[r.need_state] / r.price) ** 0.75 for r in cat_df.itertuples()}
# a change moves sales between lines of the need-state: after it, the need-state sells
# what it sold before, times the change's effect, shared across the lines then on the shelf
def ns_rate(s, x, facings):
    pr, ns = PROFILE[s], info.loc[x, "need_state"]
    cat, base, aff = NS[ns]
    r = base * 3.2 / len(by_ns[ns]) * appeal[x] * pfac[x] * aff[pr] * TIER[pr][info.loc[x, "price_tier"]] * SIZE[s] * (0.85 + 0.15 * facings)
    return r * (1.3 if info.loc[x, "own_brand"] == "yes" and pr == "family" else 1)
post_scale = {}
for ss, out, inn, why, eff in CHANGES:
    ns = info.loc[sku(inn), "need_state"]
    for s in ss:
        before = [x for (st, x), v in listed_at.items() if st == s and info.loc[x, "need_state"] == ns and (s, x) not in added_at]
        after = [x for x in before if not (out and x == sku(out))] + [sku(inn)]
        val = lambda xs: sum(ns_rate(s, x, listed_at.get((s, x), (2,))[0]) * info.loc[x, "price"] for x in xs)
        post_scale[(s, ns)] = val(before) * eff / val(after)
season = {w: 1 + 0.06 * np.sin(2 * np.pi * (i + 3) / 26) for i, w in enumerate(WEEKS)}
sun_season = {w: 1 + 0.25 * np.sin(2 * np.pi * (i - 2) / 26) for i, w in enumerate(WEEKS)}
sales_rows = []
for (s, x), v in listed_at.items():
    facings, since = v[0], v[1]
    until = v[2] if len(v) > 2 else None
    ns = info.loc[x, "need_state"]
    rate = ns_rate(s, x, facings)
    for i, w in enumerate(WEEKS):
        start = w - timedelta(days=6)
        if since > w or (until and start >= until) or ((s, x) in added_at and start < added_at[(s, x)]):
            continue
        mu = rate * (sun_season[w] if ns in ("Sun care", "Hydration") else season[w])
        if i >= CHANGE_WEEK and (s, ns) in post_scale:
            mu *= post_scale[(s, ns)]
        u = int(rng.poisson(max(mu, 0.05)))
        price = info.loc[x, "price"] * (1 - rng.choice([0, 0, 0, 0.05, 0.1]))
        sales_rows.append(dict(week_ending=w, store_code=s, sku_code=x, units=u, sales_value=round(u * price, 2)))
sales_df = pd.DataFrame(sales_rows)

for name, df in [("catalogue", cat_df), ("range", range_df), ("space", space_df), ("weekly_sales", sales_df), ("range_changes", chg_df)]:
    df.to_excel(INBOX / f"{name}.xlsx", index=False)
    print(f"{name}.xlsx: {len(df):,} rows")
