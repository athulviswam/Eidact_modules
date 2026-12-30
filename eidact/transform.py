"""Steps 2 and 3: run the SQL files in sql/ in order (01_..., 02_...)."""
from .db import ROOT


def run(con):
    for f in sorted((ROOT / "sql").glob("*.sql")):
        con.execute(f.read_text(encoding="utf-8"))
        print(f"  ran {f.name}")
    n = con.execute("SELECT count(*), sum(NOT in_stock::INT) FROM core.stock_daily").fetchone()
    print(f"  core.stock_daily: {n[0]:,} store x product x day rows, {n[1]:,} out-of-stock days corrected")

