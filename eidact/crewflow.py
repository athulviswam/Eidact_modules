"""Crew decisions in Postgres: saving a build's decisions without losing what
people decided, who may do what, and the roster with decisions applied.

A decision moves like a Pitot play:
    proposed ──approve──▶ approved          (with the option the person picked)
        │   ──reject───▶ rejected
        └──escalate──▶ escalated ──approve/reject by someone with a big enough limit
    questions: proposed ──answer──▶ answered
A newer week's build marks the last week's undecided decisions expired.
"""
import json

from .auth import User
from .pg import Jsonb, one, q, tx
from .workflow import NotAllowed, audit, money, tenant_settings

OPEN = ("proposed", "escalated")
PREFIX = "CRW"


def key(week_start, d: dict) -> str:
    w = d.get("window") or ("", "")
    return "|".join(str(x) for x in (week_start, d["kind"], d["store"], ",".join(map(str, d["days"])), w[0], w[1], d.get("rx")))


def sync(tenant_id: int, res: dict, store_info) -> dict:
    """Save a build's decisions. Same week: open ones are refreshed, decided ones
    kept as decided, ones no longer needed removed. Earlier weeks: expired."""
    wk, ds = res["week_start"], res["decisions"]
    info = store_info.set_index("store_code")
    from .crew import DAY
    stats = dict(new=0, refreshed=0, kept_decided=0, removed=0, expired=0)
    order = {"cover": 0, "shift": 1, "lend": 1, "overtime": 1, "agency": 2, "trim": 3, "leave": 4}
    order["plan"] = 1
    ds = sorted(ds, key=lambda d: (order.get(d["kind"], 5), -abs(d["hours"]), d["store"] or ""))
    with tx() as c:
        c.execute("SELECT pg_advisory_xact_lock(724300 + %s)", [tenant_id])
        existing = {r["decision_key"]: r for r in q(c, "SELECT decision_key, decision_id, status FROM crew_decision WHERE tenant_id = %s AND week_start = %s",
                                                    [tenant_id, wk])}
        n = max([int(r["decision_id"].split("-")[-1]) for r in existing.values()] or [0])
        seen = set()
        for rank, d in enumerate(ds, 1):
            k = key(wk, d)
            seen.add(k)
            old = existing.get(k)
            if old and old["status"] != "proposed":
                stats["kept_decided"] += 1
                continue
            st = d["store"]
            vals = dict(kind=d["kind"], title=d["title"], why=d["why"], store_code=st, store_name=info.loc[st, "store_name"] if st else "Several stores",
                        region=info.loc[st, "region"] if st else None, days=", ".join(f"{DAY[x]}" for x in d["days"]), hours=float(d["hours"]),
                        gap_hours=float(d["gap"]), cost=float(d["cost"]), options=Jsonb(json.loads(json.dumps(d["options"], default=str))),
                        chosen=0, rx=bool(d.get("rx")), rank=rank)
            if old:
                c.execute(f"UPDATE crew_decision SET {', '.join(f'{x} = %s' for x in vals)}, updated_at = now() WHERE tenant_id = %s AND decision_id = %s",
                          [*vals.values(), tenant_id, old["decision_id"]])
                stats["refreshed"] += 1
            else:
                n += 1
                c.execute(f"""INSERT INTO crew_decision (tenant_id, decision_id, decision_key, week_start, {', '.join(vals)})
                              VALUES (%s, %s, %s, %s, {', '.join('%s' for _ in vals)})""",
                          [tenant_id, f"{PREFIX}-{wk:%y%m%d}-{n:02d}", k, wk, *vals.values()])
                stats["new"] += 1
        for k, r in existing.items():
            if k not in seen and r["status"] == "proposed":
                c.execute("DELETE FROM crew_decision WHERE tenant_id = %s AND decision_id = %s", [tenant_id, r["decision_id"]])
                stats["removed"] += 1
        stats["expired"] = len(q(c, """UPDATE crew_decision SET status = 'expired', updated_at = now()
                                       WHERE tenant_id = %s AND week_start < %s AND status IN ('proposed', 'escalated') RETURNING decision_id""",
                                 [tenant_id, wk]))
    return stats


def limit(user: User, cfg: dict) -> float:
    return float(cfg["crew"]["approve_limits"].get(user.role, 0) or 0)


def allowed(user: User, d: dict, cfg: dict, option: int | None = None) -> dict:
    out = {}
    lim = limit(user, cfg)
    status = d["status"]
    opt = d["options"][option if option is not None else d["chosen"]] if d["options"] else {}
    cost = max(0.0, float(opt.get("cost", d["cost"]) or 0))

    def say(a, ok, why=""):
        out[a] = {"ok": ok, "why": why}
    if status == "expired":
        for a in ("approve", "escalate", "reject"):
            say(a, False, "A newer roster replaced this decision")
        return out
    if not user.has("approve"):
        say("approve", False, "Your role can view rosters but not approve changes")
    elif status not in OPEN:
        say("approve", False, f"Already {status}")
    elif cost > lim:
        say("approve", False, f"{money(cost)} of extra pay is over your {money(lim)} limit. Send it to a manager.")
        out["approve"]["limit"] = lim
    elif status == "escalated" and cfg["approval_rules"].get("escalator_cannot_approve") and d.get("escalated_by") == user.id:
        say("approve", False, "You sent this up, so someone else has to approve it")
    else:
        say("approve", True)
    if not user.has("escalate"):
        say("escalate", False, "Your role doesn't send changes up")
    elif status != "proposed":
        say("escalate", False, "Already with a manager" if status == "escalated" else f"Already {status}")
    else:
        say("escalate", True, "Required: it's over your limit" if cost > lim else "")
    if not user.has("reject"):
        say("reject", False, "Your role can't turn changes down")
    elif status not in OPEN:
        say("reject", False, f"Already {status}")
    else:
        say("reject", True)
    out["limit"] = lim
    return out


def get(c, tenant_id: int, did: str, lock=False) -> dict:
    d = one(c, "SELECT * FROM crew_decision WHERE tenant_id = %s AND decision_id = %s" + (" FOR UPDATE" if lock else ""), [tenant_id, did])
    if not d:
        raise KeyError(did)
    return d


def act(user: User, did: str, action: str, text: str = "", option: int | None = None, ip: str | None = None) -> dict:
    text = (text or "").strip()[:2000]
    refused = None
    with tx() as c:
        cfg = tenant_settings(c, user.tenant_id)
        d = get(c, user.tenant_id, did, lock=True)
        if option is not None and not (0 <= option < len(d["options"])):
            refused = "No such option"
        a = None if refused else allowed(user, d, cfg, option if action == "approve" else None).get(action)
        if refused:
            pass
        elif not a or not a["ok"]:
            refused = a["why"] if a else f"'{action}' isn't possible here"
        elif action == "reject" and cfg["approval_rules"]["reason_required_to_reject"] and not text:
            refused = "Say why you're turning it down, so the planner knows what to change"
        elif action == "escalate" and cfg["approval_rules"]["note_required_to_escalate"] and not text:
            refused = "Add a short note for the manager"
        play = dict(play_id=did, title=d["title"], value=d["cost"])
        if refused:
            audit(c, user, f"refused_{action}", play, refused, ip)
            raise NotAllowed(refused)
        k = [user.tenant_id, did]
        if action == "approve":
            ch = d["chosen"] if option is None else option
            opt = d["options"][ch]
            c.execute("""UPDATE crew_decision SET status='approved', chosen=%s, cost=%s, hours=%s, decided_by=%s, decided_name=%s,
                         decided_at=now(), note=coalesce(%s, note), updated_at=now() WHERE tenant_id=%s AND decision_id=%s""",
                      [ch, float(opt["cost"]), float(opt["fills"]), user.id, user.name, text or None, *k])
            text = (text + " " if text else "") + f"({opt['label']}, {money(max(opt['cost'], 0))})"
        elif action == "reject":
            c.execute("""UPDATE crew_decision SET status='rejected', decided_by=%s, decided_name=%s, decided_at=now(), note=%s, updated_at=now()
                         WHERE tenant_id=%s AND decision_id=%s""", [user.id, user.name, text, *k])
        elif action == "escalate":
            c.execute("""UPDATE crew_decision SET status='escalated', escalated_by=%s, escalated_name=%s, note=%s, updated_at=now()
                         WHERE tenant_id=%s AND decision_id=%s""", [user.id, user.name, text, *k])
        else:
            raise NotAllowed("Unknown action")
        audit(c, user, f"crew_{action}", play, text, ip)
        return get(c, user.tenant_id, did)


def decisions(tenant_id: int, week_start) -> list[dict]:
    with tx() as c:
        return q(c, "SELECT * FROM crew_decision WHERE tenant_id = %s AND week_start = %s ORDER BY rank", [tenant_id, week_start])


def apply(shifts: list[dict], ds: list[dict], which=("approved",)) -> list[dict]:
    """The roster with decisions applied: draft shifts plus each decision's
    chosen option. which = the statuses to apply."""
    out = [dict(s) for s in shifts]
    for d in ds:
        if d["status"] not in which or not d["options"]:
            continue
        opt = d["options"][d["chosen"]]
        for o in opt["ops"]:
            sid, day = o.get("staff_id"), o["day"]
            if o["op"] in ("remove", "move"):
                src = o.get("from_store", o["store"])
                out = [s for s in out if not (s["staff_id"] == sid and s["day"] == day and s["store"] == src)]
            if o["op"] == "extend":
                for s in out:
                    if s["staff_id"] == sid and s["day"] == day:
                        s["end"] = o["end"]
                        s["changed_by"] = d["decision_id"]
            if o["op"] in ("add", "move"):
                out.append(dict(staff_id=sid or f"AGENCY-{d['decision_id']}-{len(out)}", store=o["store"], day=day, start=o["start"],
                                end=o["end"], name=o.get("name"), role=o.get("role"), changed_by=d["decision_id"], agency=not sid))
    return out
