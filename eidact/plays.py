"""Save a build's plays and store tasks to Postgres without losing decisions.

Each play has a key: the data date, its kind and what it's about (a product,
a supplier, a region). When a build runs again:

  same day, play still open      its numbers and lines are refreshed, same id
  same day, play already decided left exactly as it was decided
  same day, play no longer needed removed, if nobody had touched it
  an earlier day's open plays    marked expired: newer data replaced them

Store tasks follow the same rules. Approvals, rejections, answers and done
tasks are never deleted by a build.
"""
import math

from .pg import one, q, tx

PREFIX = {"move": "MOVE", "order": "ORDER", "clear": "CLEAR", "question": "ASK", "routine": "AUTO"}


def _none(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    try:
        import pandas as pd
        if v is pd.NA or v is pd.NaT:
            return None
    except Exception:
        pass
    if hasattr(v, "item"):
        return v.item()
    return v


def play_key(as_of, p: dict) -> str:
    return "|".join(str(_none(x) or "") for x in (as_of, p["kind"], p.get("sku_code"), p.get("supplier_code"), p.get("region")))


def sync(tenant_id: int, result: dict) -> dict:
    as_of = result["as_of"]
    plays, lines, tasks = result["plays"], result["lines"], result["tasks"]
    stats = dict(new=0, refreshed=0, kept_decided=0, removed=0, expired=0, tasks_new=0)
    by_play = {pid: g for pid, g in lines.groupby("play_id")} if not lines.empty else {}

    with tx() as c:
        c.execute("SELECT pg_advisory_xact_lock(724100 + %s)", [tenant_id])
        existing = {r["play_key"]: r for r in q(c, "SELECT play_key, play_id, status FROM play WHERE tenant_id = %s AND as_of = %s",
                                                [tenant_id, as_of])}
        seq = {}
        for r in existing.values():
            pre, tail = r["play_id"].split("-", 1)
            seq[pre] = max(seq.get(pre, 0), int(tail.split("-")[-1]))
        seen = set()
        for p in plays.to_dict("records"):
            key = play_key(as_of, p)
            seen.add(key)
            old = existing.get(key)
            if old and old["status"] not in ("proposed", "auto_approved"):
                stats["kept_decided"] += 1
                continue
            vals = dict(kind=p["kind"], title=p["title"], why=p["why"], value=float(p["value"] or 0),
                        protects=float(p["protects"] or 0), protects_label=p["protects_label"], status=p["status"],
                        needs_role=p["needs_role"], sku_code=_none(p.get("sku_code")), supplier_code=_none(p.get("supplier_code")),
                        region=_none(p.get("region")), stores=_none(p.get("stores")), rank=int(p["rank"]))
            auto = p["status"] == "auto_approved"
            if old:
                play_id = old["play_id"]
                c.execute(f"""UPDATE play SET {', '.join(f'{k} = %s' for k in vals)}, updated_at = now(),
                              decided_name = %s, decided_at = CASE WHEN %s THEN coalesce(decided_at, now()) END
                              WHERE tenant_id = %s AND play_id = %s""",
                          [*vals.values(), "Pitot (auto-order rule)" if auto else None, auto, tenant_id, play_id])
                c.execute("DELETE FROM play_line WHERE tenant_id = %s AND play_id = %s", [tenant_id, play_id])
                stats["refreshed"] += 1
            else:
                pre = PREFIX[p["kind"]]
                seq[pre] = seq.get(pre, 0) + 1
                play_id = f"{pre}-{as_of:%y%m%d}-{seq[pre]:02d}"
                c.execute(f"""INSERT INTO play (tenant_id, play_id, play_key, as_of, {', '.join(vals)}, decided_name, decided_at)
                              VALUES (%s, %s, %s, %s, {', '.join('%s' for _ in vals)}, %s, CASE WHEN %s THEN now() END)""",
                          [tenant_id, play_id, key, as_of, *vals.values(), "Pitot (auto-order rule)" if auto else None, auto])
                stats["new"] += 1
            g = by_play.get(p["play_id"])
            if g is not None:
                cols = ["line_no", "action", "from_store", "from_name", "from_region", "to_store", "to_name", "to_region",
                        "sku_code", "product_name", "qty", "value", "protects", "days_before", "days_after", "arrives"]
                with c.cursor() as cur:
                    cur.executemany(f"""INSERT INTO play_line (tenant_id, play_id, {', '.join(cols)})
                                        VALUES (%s, %s, {', '.join('%s' for _ in cols)})""",
                                    [[tenant_id, play_id, *[_none(r.get(k)) for k in cols]] for r in g.to_dict("records")])

        # Same day, no longer needed, never touched: remove.
        for key, r in existing.items():
            if key not in seen and r["status"] in ("proposed", "auto_approved"):
                c.execute("DELETE FROM play WHERE tenant_id = %s AND play_id = %s", [tenant_id, r["play_id"]])
                stats["removed"] += 1

        # Earlier days' undecided plays: expired.
        old_open = q(c, """UPDATE play SET status = 'expired', updated_at = now()
                           WHERE tenant_id = %s AND as_of < %s AND status IN ('proposed', 'escalated') RETURNING play_id""",
                     [tenant_id, as_of])
        stats["expired"] = len(old_open)
        if old_open:
            c.execute("""INSERT INTO audit_log (tenant_id, user_name, role, action, detail)
                         VALUES (%s, 'Pitot', 'system', 'expired', %s)""",
                      [tenant_id, f"{len(old_open)} undecided plays replaced by data of {as_of}"])

        # Store tasks from the build: shelf checks and missing files.
        n = one(c, """SELECT coalesce(max(substring(task_id from 3)::int), 0) AS n FROM task
                      WHERE tenant_id = %s AND task_id ~ '^T-[0-9]+$'""", [tenant_id])["n"]
        for t in tasks.to_dict("records") if not tasks.empty else []:
            key = f"{as_of}|{t['kind']}|{t['store_code']}|{_none(t.get('sku_code')) or ''}"
            n += 1
            r = c.execute("""INSERT INTO task (tenant_id, task_id, task_key, as_of, store_code, store_name, kind, title, detail)
                             VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, task_key) DO NOTHING""",
                          [tenant_id, f"T-{n:04d}", key, as_of, t["store_code"], _none(t.get("store_name")), t["kind"],
                           t["title"], t["detail"]])
            if r.rowcount:
                stats["tasks_new"] += 1
            else:
                n -= 1
        c.execute("""UPDATE task SET status = 'expired' WHERE tenant_id = %s AND status = 'open' AND play_id IS NULL
                     AND as_of < %s""", [tenant_id, as_of])
    return stats
