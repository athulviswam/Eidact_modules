"""Step 1: load and check.

Reads every Excel file named in contracts/files.yml, checks it, and writes
it untouched-but-typed into the `raw` schema. Rows that fail a check go to
meta.quarantine with the reason; every problem is written to meta.issues,
which the Data health screen reads.

Run through eidact.build.
"""
import json
import re
from datetime import datetime

import pandas as pd

from pathlib import Path

from .db import DEMO_INBOX, load_yaml

SCI = re.compile(r"^\d+(\.\d+)?E\+\d+$", re.I)   # 8.90123E+12: a code Excel turned into a number


def _norm_cols(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = [re.sub(r"\W+", "_", str(c).strip().lower()).strip("_") for c in df.columns]
    return df


def _text(s: pd.Series) -> pd.Series:
    out = s.astype("string").str.strip()
    return out.mask(out.isin(["", "nan", "None", "<NA>"]))


def check_file(name: str, spec: dict, load_id: str, stores_known: set | None = None, inbox: Path = DEMO_INBOX):
    """Return (clean dataframe, issues, quarantined rows) for one file."""
    issues, quarantine = [], []
    path = inbox / spec["file"]

    def issue(severity, check, message, n=0, action=""):
        issues.append(dict(load_id=load_id, severity=severity, file=spec["file"], check_name=check,
                           message=message, rows_affected=int(n), what_we_did=action))

    if not path.exists():
        if spec.get("optional"):
            issue("info", "file_not_used", f"{spec['file']} wasn't uploaded, so the screens that need it stay off", 0, "")
        else:
            issue("error", "file_missing", f"{spec['file']} was not in the inbox", 0, "Kept yesterday's data for this table")
        return None, issues, quarantine

    df = _norm_cols(pd.read_excel(path, dtype=object))
    rows_read = len(df)
    cols = spec["columns"]
    missing = [c for c in cols if c not in df.columns and cols[c].get("required")]
    if missing:
        issue("error", "columns_missing", f"Missing columns: {', '.join(missing)}", rows_read, "File not loaded")
        return None, issues, quarantine
    for c in cols:                                           # optional columns may be left out of the file
        if c not in df.columns:
            df[c] = None

    df = df[list(cols)].copy()
    df["_row"] = range(2, rows_read + 2)                     # the Excel row number, for people to find it
    bad = pd.Series("", index=df.index)                      # reason a row is quarantined, "" = fine

    for col, rule in cols.items():
        raw = df[col]
        blank = raw.isna() | (raw.astype("string").str.strip() == "")
        t = rule.get("type", "text")
        if t == "text":
            df[col] = _text(raw)
            if col.endswith("_code"):
                sci = df[col].fillna("").str.match(SCI)
                if sci.any():
                    bad[sci & (bad == "")] = f"{col} looks like a number Excel shortened ({df[col][sci].iloc[0]})"
                    issue("warning", "code_mangled", f"{int(sci.sum())} rows have a {col} that Excel turned into a number, "
                          f"like {df[col][sci].iloc[0]}", sci.sum(), "Held aside until the code is fixed")
        elif t in ("int", "number"):
            num = pd.to_numeric(raw, errors="coerce")
            wrong = num.isna() & ~blank
            if wrong.any():
                bad[wrong & (bad == "")] = f"{col} is not a number"
                issue("warning", "not_a_number", f"{int(wrong.sum())} rows have text in {col}", wrong.sum(), "Held aside")
            df[col] = num.round().astype("Int64") if t == "int" else num
            if "min" in rule:
                low = df[col] < rule["min"]
                low = low.fillna(False)
                if low.any():
                    if rule.get("below_min") == "set_zero":
                        df.loc[low, col] = 0
                        issue("warning", "below_minimum", f"{int(low.sum())} rows with negative {col}",
                              low.sum(), "Treated as zero. Usually a sale scanned before the delivery was booked in")
                    else:
                        bad[low & (bad == "")] = f"{col} below {rule['min']}"
                        issue("warning", "below_minimum", f"{int(low.sum())} rows with {col} below {rule['min']}",
                              low.sum(), "Held aside")
        elif t == "date":
            d = pd.to_datetime(raw, errors="coerce")
            wrong = d.isna() & ~blank
            if wrong.any():
                bad[wrong & (bad == "")] = f"{col} is not a date"
                issue("warning", "not_a_date", f"{int(wrong.sum())} rows have a bad date in {col}", wrong.sum(), "Held aside")
            df[col] = d.dt.date
        if rule.get("required"):
            miss = blank & (bad == "")
            if miss.any():
                bad[miss] = f"{col} is blank"
                issue("warning", "required_blank", f"{int(miss.sum())} rows have no {col}", miss.sum(), "Held aside")

    held = bad != ""
    for idx in df.index[held]:
        quarantine.append(dict(load_id=load_id, file=spec["file"], excel_row=int(df.at[idx, "_row"]),
                               reason=bad[idx], data=json.dumps({c: str(df.at[idx, c]) for c in cols})))
    df = df[~held]

    key = spec.get("key")
    if key:
        dup = df.duplicated(subset=key, keep="first")
        if dup.any():
            issue("warning", "duplicate_rows", f"{int(dup.sum())} rows repeat an earlier row", dup.sum(), "Kept the first one")
            df = df[~dup]

    if spec.get("every_store_on_latest_date") and stores_known:
        latest = df["date"].max()
        present = set(df.loc[df["date"] == latest, "store_code"])
        gone = sorted(stores_known - present)
        if gone:
            issue("warning", "stores_missing_today", f"{len(gone)} store(s) sent no rows for {latest}: {', '.join(gone)}",
                  len(gone), "Used the previous day's stock minus that day's sales; their orders are marked 'check'")

    df = df.drop(columns="_row")
    issue("info", "loaded", f"{len(df):,} of {rows_read:,} rows loaded", len(df), "")
    return df, issues, quarantine


def run(con, inbox: Path = DEMO_INBOX) -> dict:
    contracts = load_yaml("contracts/files.yml")
    load_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    for s in ("raw", "meta"):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {s}")
    con.execute("""CREATE TABLE IF NOT EXISTS meta.issues (load_id TEXT, severity TEXT, file TEXT, check_name TEXT,
                   message TEXT, rows_affected INT, what_we_did TEXT)""")
    con.execute("CREATE TABLE IF NOT EXISTS meta.quarantine (load_id TEXT, file TEXT, excel_row INT, reason TEXT, data TEXT)")
    con.execute("""CREATE TABLE IF NOT EXISTS meta.loads (load_id TEXT, file TEXT, rows_loaded INT,
                   file_modified TIMESTAMP, loaded_at TIMESTAMP)""")

    all_issues, all_q, stores_known = [], [], None
    for name, spec in contracts.items():
        df, issues, q = check_file(name, spec, load_id, stores_known, inbox)
        all_issues += issues
        all_q += q
        if df is None:
            continue
        if name == "stores":
            stores_known = set(df["store_code"])
        con.register("df_in", df)
        con.execute(f"CREATE OR REPLACE TABLE raw.{name} AS SELECT * FROM df_in")
        con.unregister("df_in")
        path = inbox / spec["file"]
        con.execute("INSERT INTO meta.loads VALUES (?, ?, ?, ?, ?)",
                    [load_id, spec["file"], len(df), datetime.fromtimestamp(path.stat().st_mtime), datetime.now()])
        print(f"  {name:12s} {len(df):>8,} rows")

    if all_issues:
        con.register("iss", pd.DataFrame(all_issues))
        con.execute("INSERT INTO meta.issues SELECT * FROM iss")
        con.unregister("iss")
    if all_q:
        con.register("q", pd.DataFrame(all_q))
        con.execute("INSERT INTO meta.quarantine SELECT * FROM q")
        con.unregister("q")
    problems = [i for i in all_issues if i["severity"] != "info"]
    for i in problems:
        print(f"  ! {i['file']}: {i['message']}")
    return {"load_id": load_id, "problems": len(problems)}


