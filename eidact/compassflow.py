"""Compass range plans in Postgres: saving a build's plans without losing what people
decided, who may do what, and approving part of a plan.

A plan moves like a Pitot play:
    proposed ──approve (all lines or some)──▶ approved
        │   ──reject───▶ rejected
        └──escalate──▶ escalated ──approve/reject by someone with a big enough limit
The limit is on sales at stake: a year's sales of the lines a plan drops. Adding
lines and moving facings risk little, so a plan that only adds is inside any limit.
A newer build's plans replace the last build's undecided ones.
"""
import json

from .auth import User
from .pg import Jsonb, one, q, tx
from .workflow import NotAllowed, audit, money, tenant_settings

OPEN = ("proposed", "escalated")
PREFIX = "CMP"


def key(as_of, p: dict) -> str:
    return f"{as_of}|{p['category']}|{p['group']}"


def sync(tenant_id: int, res: dict) -> dict:
    as_of, ps = res["as_of"], res["plans"]
    stats = dict(new=0, refreshed=0, kept_decided=0, removed=0, expired=0)
    with tx() as c:
        c.execute("SELECT pg_advisory_xact_lock(724400 + %s)", [tenant_id])
        existing = {r["plan_key"]: r for r in q(c, "SELECT plan_key, plan_id, status FROM compass_plan WHERE tenant_id = %s AND as_of = %s", [tenant_id, as_of])}
        n = max([int(r["plan_id"].split("-")[-1]) for r in existing.values()] or [0])
        seen = set()
        for rank, p in enumerate(ps, 1):
            k = key(as_of, p)
            seen.add(k)
            old = existing.get(k)
            if old and old["status"] != "proposed":
                stats["kept_decided"] += 1
                continue
            vals = dict(category=p["category"], group_id=p["group"], group_name=p["group_name"], title=p["title"], why=p["why"],
                        gain_year=float(p["gain_year"]), sales_year=float(p["sales_year"]), sales_at_stake=float(p["sales_at_stake"]),
                        stores=Jsonb(p["stores"]), lines=Jsonb(json.loads(json.dumps(p["lines"], default=float))), rank=rank)
            if old:
                c.execute(f"UPDATE compass_plan SET {', '.join(f'{x} = %s' for x in vals)}, updated_at = now() WHERE tenant_id = %s AND plan_id = %s",
                          [*vals.values(), tenant_id, old["plan_id"]])
                stats["refreshed"] += 1
            else:
                n += 1
                c.execute(f"""INSERT INTO compass_plan (tenant_id, plan_id, plan_key, as_of, {', '.join(vals)})
                              VALUES (%s, %s, %s, %s, {', '.join('%s' for _ in vals)})""",
                          [tenant_id, f"{PREFIX}-{as_of:%y%m%d}-{n:02d}", k, as_of, *vals.values()])
                stats["new"] += 1
        for k, r in existing.items():
            if k not in seen and r["status"] == "proposed":
                c.execute("DELETE FROM compass_plan WHERE tenant_id = %s AND plan_id = %s", [tenant_id, r["plan_id"]])
                stats["removed"] += 1
        stats["expired"] = len(q(c, """UPDATE compass_plan SET status = 'expired', updated_at = now()
                                       WHERE tenant_id = %s AND as_of < %s AND status IN ('proposed', 'escalated') RETURNING plan_id""",
                                 [tenant_id, as_of]))
    return stats


def inr(v: float) -> str:
    """Rupees with Indian grouping: ₹1,52,549."""
    n = str(int(round(v)))
    head, tail = n[:-3], n[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    return "₹" + (head + "," if head else "") + tail


def limit(user: User, cfg: dict) -> float:
    return float(cfg["compass"]["approve_limits"].get(user.role, 0) or 0)


def stake(p: dict, line_ids=None) -> float:
    ls = p["lines"] if line_ids is None else [l for l in p["lines"] if l["line_id"] in set(line_ids)]
    return float(sum(l.get("sales_at_stake", 0) for l in ls))


def allowed(user: User, p: dict, cfg: dict, line_ids=None) -> dict:
    out, lim, status = {}, limit(user, cfg), p["status"]
    st = stake(p, line_ids)

    def say(a, ok, why=""):
        out[a] = {"ok": ok, "why": why}
    if status == "expired":
        for a in ("approve", "escalate", "reject"):
            say(a, False, "A newer review replaced this plan")
        out["limit"] = lim
        return out
    if not user.has("approve"):
        say("approve", False, "Your role can see range plans but not approve them")
    elif status not in OPEN:
        say("approve", False, f"Already {status}")
    elif line_ids is not None and not line_ids:
        say("approve", False, "Tick at least one change to approve")
    elif st > lim:
        say("approve", False, f"It drops lines selling {inr(st)} a year, over your {inr(lim)} limit. Send it to a manager, or untick some drops.")
        out["approve"]["limit"] = lim
    elif status == "escalated" and cfg["approval_rules"].get("escalator_cannot_approve") and p.get("escalated_by") == user.id:
        say("approve", False, "You sent this up, so someone else has to approve it")
    else:
        say("approve", True)
    if not user.has("escalate"):
        say("escalate", False, "Your role doesn't send plans up")
    elif status != "proposed":
        say("escalate", False, "Already with a manager" if status == "escalated" else f"Already {status}")
    else:
        say("escalate", True, "Required: it's over your limit" if st > lim else "")
    if not user.has("reject"):
        say("reject", False, "Your role can't turn plans down")
    elif status not in OPEN:
        say("reject", False, f"Already {status}")
    else:
        say("reject", True)
    out["limit"], out["stake"] = lim, st
    return out


def get(c, tenant_id: int, pid: str, lock=False) -> dict:
    p = one(c, "SELECT * FROM compass_plan WHERE tenant_id = %s AND plan_id = %s" + (" FOR UPDATE" if lock else ""), [tenant_id, pid])
    if not p:
        raise KeyError(pid)
    return p


def act(user: User, pid: str, action: str, text: str = "", lines=None, ip: str | None = None) -> dict:
    text = (text or "").strip()[:2000]
    with tx() as c:
        cfg = tenant_settings(c, user.tenant_id)
        p = get(c, user.tenant_id, pid, lock=True)
        ids = {l["line_id"] for l in p["lines"]}
        if lines is not None:
            lines = [x for x in lines if x in ids]
        a = allowed(user, p, cfg, lines if action == "approve" else None).get(action)
        refused = None
        if not a or not a["ok"]:
            refused = a["why"] if a else f"'{action}' isn't possible here"
        elif action == "reject" and cfg["approval_rules"]["reason_required_to_reject"] and not text:
            refused = "Say why you're turning it down, so the category manager knows what to change"
        elif action == "escalate" and cfg["approval_rules"]["note_required_to_escalate"] and not text:
            refused = "Add a short note for the manager"
        play = dict(play_id=pid, title=p["title"], value=p["gain_year"])
        if refused:
            audit(c, user, f"refused_{action}", play, refused, ip)
            raise NotAllowed(refused)
        k = [user.tenant_id, pid]
        if action == "approve":
            chosen = sorted(lines if lines is not None else ids)
            gain = sum(l["d_margin_year"] for l in p["lines"] if l["line_id"] in set(chosen))
            c.execute("""UPDATE compass_plan SET status='approved', approved_lines=%s, decided_by=%s, decided_name=%s, decided_at=now(),
                         note=coalesce(%s, note), updated_at=now() WHERE tenant_id=%s AND plan_id=%s""",
                      [Jsonb(chosen), user.id, user.name, text or None, *k])
            part = "" if len(chosen) == len(ids) else f"{len(chosen)} of {len(ids)} changes, "
            text = (text + " " if text else "") + f"({part}{money(gain)} margin a year)"
        elif action == "reject":
            c.execute("""UPDATE compass_plan SET status='rejected', decided_by=%s, decided_name=%s, decided_at=now(), note=%s, updated_at=now()
                         WHERE tenant_id=%s AND plan_id=%s""", [user.id, user.name, text, *k])
        elif action == "escalate":
            c.execute("""UPDATE compass_plan SET status='escalated', escalated_by=%s, escalated_name=%s, note=%s, updated_at=now()
                         WHERE tenant_id=%s AND plan_id=%s""", [user.id, user.name, text, *k])
        else:
            raise NotAllowed("Unknown action")
        audit(c, user, f"compass_{action}", play, text, ip)
        return get(c, user.tenant_id, pid)


def plans(tenant_id: int, as_of) -> list[dict]:
    with tx() as c:
        return q(c, "SELECT * FROM compass_plan WHERE tenant_id = %s AND as_of = %s ORDER BY rank", [tenant_id, as_of])


def done(tenant_id: int) -> set:
    with tx() as c:
        return {(r["plan_id"], r["line_id"]) for r in q(c, "SELECT plan_id, line_id FROM compass_done WHERE tenant_id = %s", [tenant_id])}


def mark_done(user: User, pid: str, line_id: str, ip=None):
    with tx() as c:
        p = get(c, user.tenant_id, pid)
        line = next((l for l in p["lines"] if l["line_id"] == line_id), None)
        if not line or p["status"] != "approved" or line_id not in (p["approved_lines"] or []):
            raise NotAllowed("That change isn't approved for your store")
        if user.store and line["store"] != user.store:
            raise NotAllowed("That change is for another store")
        c.execute("""INSERT INTO compass_done (tenant_id, plan_id, line_id, done_by, done_name) VALUES (%s, %s, %s, %s, %s)
                     ON CONFLICT DO NOTHING""", [user.tenant_id, pid, line_id, user.id, user.name])
        audit(c, user, "compass_shelf_done", dict(play_id=pid, title=line["label"], value=0), line["store"], ip)
