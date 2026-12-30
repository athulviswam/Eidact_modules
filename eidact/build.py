"""Run a client's pipeline: load and check, clean and match, core model,
Pitot, then save the plays to Postgres.

The build works on a copy of the client's analytics database and swaps it in
only when every step has passed, so the app keeps serving yesterday's numbers
if anything fails, and a file that didn't arrive keeps its last good table.

    python -m eidact.build <tenant-slug>     run one client's build now
"""
import os
import shutil
import sys
import time

from . import compass, compassflow, crew, crewflow, ingest, pitot, plays, transform
from .db import analytics_path, connect, inbox
from .pg import one, tx


def build_tenant(slug: str) -> dict:
    with tx() as c:
        t = one(c, "SELECT id, settings FROM tenant WHERE slug = %s", [slug])
    if not t:
        raise SystemExit(f"No client called {slug}")
    src = inbox(slug)
    if slug == "demo":                 # the demo gets any demo file added since it was set up (Crew's, say)
        from .db import DEMO_INBOX
        src.mkdir(parents=True, exist_ok=True)
        for f in DEMO_INBOX.glob("*.xlsx"):
            if not (src / f.name).exists():
                shutil.copyfile(f, src / f.name)
    if not src.exists() or not any(src.glob("*.xlsx")):
        raise RuntimeError("No files uploaded yet. Upload the client's Excel files first.")
    started = time.time()
    live = analytics_path(slug)
    work = live.with_name("analytics.building.duckdb")
    work.unlink(missing_ok=True)
    if live.exists():
        shutil.copyfile(live, work)
    con = connect(work)
    try:
        print("1. Load and check")
        loaded = ingest.run(con, src)
        print("2-3. Clean, match and build the core model")
        transform.run(con)
        print("4. Pitot: positions and plays")
        result = pitot.run(con, t["settings"])
        print("5. Crew: next week's rosters")
        with tx() as c:
            from .workflow import tenant_settings
            cfg = tenant_settings(c, t["id"])
        crew_res = crew.run(con, cfg)
        store_info = crew.load(con, cfg)["stores"] if crew_res else None
        print("6. Compass: range plans")
        compass_res = compass.run(con, cfg)
        con.execute("CHECKPOINT")
    finally:
        con.close()
    os.replace(work, live)          # atomic: the app sees the old file or the new one, never half
    print("7. Saving plays, tasks, roster decisions and range plans")
    stats = plays.sync(t["id"], result)
    print(f"  {stats}")
    if crew_res:
        print(f"  Crew: {crewflow.sync(t['id'], crew_res, store_info)}")
    if compass_res:
        print(f"  Compass: {compassflow.sync(t['id'], compass_res)}")
    if slug == "demo":
        from .tenants import seed_demo_promotions
        seed_demo_promotions(slug, t["id"], result["as_of"])
    print(f"Done in {time.time() - started:.0f}s")
    return {"as_of": str(result["as_of"]), "problems": loaded["problems"], **stats}


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    from .pg import migrate
    migrate()
    build_tenant(sys.argv[1])


if __name__ == "__main__":
    main()
