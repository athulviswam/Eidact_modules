"""Make Crew's demo files in demo/inbox: bills.xlsx (customers each hour, the
last 8 weeks), staff.xlsx (148-ish people across the 20 demo stores) and
leave.xlsx. Synthetic, and fixed by a seed so every run gives the same files.

    python tools/make_crew_demo.py
"""
import math
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

INBOX = Path(__file__).resolve().parents[1] / "demo" / "inbox"
rng = np.random.default_rng(26)

sales = pd.read_excel(INBOX / "sales.xlsx")
sales["date"] = pd.to_datetime(sales["date"]).dt.date
stores = pd.read_excel(INBOX / "stores.xlsx")
END = max(sales["date"])
START = END - timedelta(days=55)

# customers an hour: weekday and weekend shapes, 8 am to 11 pm
WEEKDAY = [3, 5, 6, 7, 8, 8, 8, 8, 8, 8, 9, 9, 8, 6, 3]
WEEKEND = [3, 5, 6, 7, 8, 8, 8, 8, 9, 9, 10, 10, 9, 6, 3]
DOW = [0.95, 0.93, 0.95, 0.97, 1.05, 1.22, 1.15]
# stores whose weekends have been getting busier over the last two weeks
RISING = {"S01": 0.32, "S08": 0.30, "S05": 0.22, "S03": 0.15, "S18": 0.12}
units = sales.groupby("store_code")["units"].sum() / sales["date"].nunique()

rows = []
for s in stores["store_code"]:
    base = 150 + 2.3 * units.get(s, 150)
    d = START
    while d <= END:
        wd = d.weekday()
        shape = WEEKEND if wd >= 4 and wd != 4 or wd >= 5 else WEEKDAY
        shape = WEEKEND if wd >= 5 else WEEKDAY
        day = base * DOW[wd] * (1 + rng.normal(0, 0.05))
        if s in RISING and wd >= 4 and d > END - timedelta(days=14):
            day *= 1 + RISING[s] * (1.0 if wd >= 5 else 0.4)
        tot = sum(shape)
        for i, w in enumerate(shape):
            b = max(0, int(round(day * w / tot * (1 + rng.normal(0, 0.08)))))
            rows.append((d, s, 8 + i, b))
        d += timedelta(days=1)
bills = pd.DataFrame(rows, columns=["date", "store_code", "hour", "bills"])

# people: 2 pharmacists and a relief pharmacist, then counter staff sized to the
# store's customers. Some stores are thin on purpose, one has more than it needs.
FIRST = ["Kavita", "Arjun", "Lata", "Meena", "Rahul", "Sana", "Farah", "Pooja", "Imran", "Ritu", "Deepak", "Shalini", "Mohan", "Tara",
         "Anil", "Shweta", "Deepa", "Neha", "Vikas", "Asif", "Priya", "Rohan", "Sneha", "Karan", "Nisha", "Sameer", "Divya", "Manoj",
         "Ayesha", "Gaurav", "Swati", "Nitin", "Rekha", "Yusuf", "Anjali", "Sachin", "Komal", "Harish", "Bhavna", "Tejas", "Zoya",
         "Prakash", "Leena", "Omkar", "Ruchi", "Siddharth", "Juhi", "Varun", "Pallavi", "Akash", "Mansi", "Hitesh", "Kriti", "Ramesh"]
INIT = "ABCDGJKLMNPRSTV"
S01 = [("Kavita R.", "pharmacist", 48, 300, "keys", ""), ("Arjun S.", "pharmacist", 48, 300, "keys", ""),
       ("Lata V.", "pharmacist", 24, 320, "", "Mon,Tue,Thu,Sat"), ("Meena P.", "store assistant", 40, 180, "billing,receiving", ""),
       ("Rahul D.", "store assistant", 40, 180, "billing,receiving", ""), ("Sana K.", "cashier", 40, 170, "billing", ""),
       ("Farah A.", "store assistant", 40, 180, "billing,beauty", ""), ("Pooja M.", "cashier", 40, 170, "billing", "")]
THIN = {"S08": 0.62, "S05": 0.72, "S07": 0.85, "S12": 0.85}
FULL = {"S14": 1.18, "S13": 1.05, "S20": 1.02}
CPP = 35

people, used, taken = [], 0, set()
for k, s in enumerate(stores["store_code"]):
    b = bills[(bills["store_code"] == s) & (bills["date"] > END - timedelta(days=28))]
    per = b.groupby([pd.to_datetime(b["date"]).dt.dayofweek, "hour"])["bills"].mean()
    counter_hours = sum(max(1, math.ceil(v / CPP)) for v in per.values)      # beside the pharmacist
    f = THIN.get(s, FULL.get(s, 0.98))
    n_full = max(2, round(counter_hours * f / 40))
    if s == "S01":
        team = list(S01)
    else:
        team = []
        for role, contract, rate in [("pharmacist", 48, 300), ("pharmacist", 48, 300), ("pharmacist", 24, 320)]:
            team.append((None, role, contract, rate, "keys" if contract == 48 else "", ""))
        for i in range(n_full):
            role = "cashier" if i % 3 == 2 else "store assistant"
            team.append((None, role, 40 if i % 4 else 42, 170 if role == "cashier" else 180,
                         "billing" + (",receiving" if i % 2 else "") + (",beauty" if i % 5 == 1 else ""), ""))
    # every store has one part-timer, paid by the hour
    team.append(("Imran T." if s == "S01" else None, "store assistant", 24, 240, "billing", ""))
    for j, (name, role, contract, rate, skills, off) in enumerate(team):
        while not name or name in taken:
            name = f"{FIRST[9 + (used * 7 + 3) % (len(FIRST) - 9)]} {INIT[(used * 5 + k) % len(INIT)]}."
            used += 1
        taken.add(name)
        part = contract < 40
        if role == "pharmacist" and contract == 24 and not off:
            off = ["Mon,Wed,Fri,Sun", "Tue,Thu,Sat,Sun", "Mon,Tue,Wed,Thu"][k % 3]
        people.append(dict(staff_id=f"{s}-{j + 1:02d}", name=name, role=role, home_store=s, contract_hours=contract,
                           usual_hours=(15 if role != "pharmacist" else 24) if part else None, part_time="yes" if part else "no",
                           hourly_rate=rate, skills=skills, days_off=off, weekends_last4=int(rng.integers(1, 4))))
staff = pd.DataFrame(people)
staff.loc[staff["name"] == "Farah A.", "weekends_last4"] = 4
# pharmacist gaps the demo should show: a relief pharmacist off on the day another is on leave
week = END + timedelta(days=7 - END.weekday())
staff.loc[staff["staff_id"] == "S07-03", "days_off"] = "Tue,Wed,Sat,Sun"
staff.loc[staff["staff_id"] == "S19-03", "days_off"] = "Mon,Sat,Sun"
staff.loc[staff["staff_id"] == "S12-03", "days_off"] = "Wed,Thu,Sun"

def first(store, role, n=0):
    return staff[(staff["home_store"] == store) & (staff["role"] == role)]["staff_id"].iloc[n]

leave = pd.DataFrame([
    (first("S07", "pharmacist"), week + timedelta(days=1), week + timedelta(days=1), "approved", "Family function"),
    (first("S19", "pharmacist"), week + timedelta(days=6), week + timedelta(days=6), "approved", "Exam"),
    (first("S12", "pharmacist", 1), week + timedelta(days=3), week + timedelta(days=3), "approved", "Medical appointment"),
    ("S01-08", week, week + timedelta(days=2), "approved", "Travelling home"),
    (first("S04", "store assistant"), week + timedelta(days=1), week + timedelta(days=2), "requested", "Wedding in the family"),
    (first("S09", "cashier"), week + timedelta(days=3), week + timedelta(days=3), "requested", "Personal"),
    (first("S16", "store assistant", 1), week, week, "requested", "Moving house"),
], columns=["staff_id", "start_date", "end_date", "status", "reason"])

bills.to_excel(INBOX / "bills.xlsx", index=False)
staff.to_excel(INBOX / "staff.xlsx", index=False)
leave.to_excel(INBOX / "leave.xlsx", index=False)
print(f"bills: {len(bills):,} rows · staff: {len(staff)} people · leave: {len(leave)} requests")
