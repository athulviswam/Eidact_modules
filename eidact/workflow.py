"""Who can do what to a play, and the audit log.

Every rule about approving lives here, so the screens, the API and the
tests all agree. A play moves through:

    proposed ──approve──▶ approved
        │   ──reject───▶ rejected
        └──escalate──▶ escalated ──approve/reject (by someone with a high enough limit)──▶ ...
    questions:  proposed ──answer──▶ answered
    routine reorders arrive already auto_approved by the auto-order rule.
    a newer day's data marks yesterday's undecided plays expired.

Every query here is filtered by the signed-in person's tenant, and the play
row is locked while a decision is made, so two people can't decide it at once.
"""
from .auth import User
from .pg import one, q, tx

OPEN = ("proposed", "escalated")


class NotAllowed(PermissionError):
    pass


def money(v: float) -> str:
    if v >= 1e7:
        return f"₹{v / 1e7:.2f}Cr"
    if v >= 1e5:
        return f"₹{v / 1e5:.1f}L".replace(".0L", "L")
    return f"₹{v:,.0f}"


def _merge(default: dict, own: dict) -> dict:
    out = dict(default)
    for k, v in own.items():
        out[k] = _merge(default[k], v) if isinstance(v, dict) and isinstance(default.get(k), dict) else v
    return out


def tenant_settings(c, tenant_id: int) -> dict:
    """The client's own settings, with any setting added since they joined
    filled in from config/settings.yml."""
    from .db import load_yaml
    return _merge(load_yaml("config/settings.yml"), one(c, "SELECT settings FROM tenant WHERE id = %s", [tenant_id])["settings"])


def allowed_actions(user: User, play: dict, cfg: dict) -> dict:
    """For each action: {'ok': bool, 'why': text a person can read}."""
    rules = cfg["approval_rules"]
    status, value, kind = play["status"], float(play["value"] or 0), play["kind"]
    out = {}

    def say(action, ok, why=""):
        out[action] = {"ok": ok, "why": why}

    if status == "expired":
        for a in (("answer",) if kind == "question" else ("approve", "escalate", "reject")):
            say(a, False, "Newer data replaced this play. See today's plays instead.")
        return out
    if kind == "question":
        if not user.has("answer_questions"):
            say("answer", False, "Your role can't answer planning questions")
        elif status != "proposed":
            say("answer", False, "Already answered")
        else:
            say("answer", True)
        return out
    if kind == "routine":
        say("approve", False, "Sent automatically by the auto-order rule")
        return out

    if not user.has("approve"):
        say("approve", False, "Your role can view plays but not approve them")
    elif status not in OPEN:
        say("approve", False, f"Already {status.replace('_', ' ')}")
    elif value > user.approve_limit:
        say("approve", False, f"{money(value)} is over your {money(user.approve_limit)} limit. Send it to a manager.")
        out["approve"]["limit"] = user.approve_limit     # approving fewer lines may bring it within the limit
    elif status == "escalated" and rules.get("escalator_cannot_approve") and play.get("escalated_by") == user.id:
        say("approve", False, "You sent this for approval, so someone else has to approve it")
    else:
        say("approve", True)

    if not user.has("escalate"):
        say("escalate", False, "Your role doesn't send plays up for approval")
    elif status != "proposed":
        say("escalate", False, "Already with a manager" if status == "escalated" else f"Already {status}")
    else:
        say("escalate", True, "Required: it's over your limit" if value > user.approve_limit else "")

    if not user.has("reject"):
        say("reject", False, "Your role can't reject plays")
    elif status not in OPEN:
        say("reject", False, f"Already {status.replace('_', ' ')}")
    else:
        say("reject", True)
    return out


def audit(c, user: User | None, action: str, play: dict | None = None, detail: str = "", ip: str | None = None,
          tenant_id: int | None = None):
    c.execute("""INSERT INTO audit_log (tenant_id, user_id, user_name, role, action, play_id, play_title, value, detail, ip)
                 VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
              [user.tenant_id if user else tenant_id, user.id if user else None, user.name if user else "Pitot",
               user.role_label if user else "system", action, play["play_id"] if play else None,
               play["title"] if play else None,
               float(play["value"]) if play and play.get("value") is not None else None, detail, ip])


def get_play(c, tenant_id: int, play_id: str, lock: bool = False) -> dict:
    p = one(c, "SELECT * FROM play WHERE tenant_id = %s AND play_id = %s" + (" FOR UPDATE" if lock else ""),
            [tenant_id, play_id])
    if not p:
        raise KeyError(play_id)
    return p


def act(user: User, play_id: str, action: str, text: str = "", ip: str | None = None, exclude: list | None = None) -> dict:
    """Make a decision. Refused attempts are logged too, then raised.

    exclude: line numbers to leave out when approving (approve part of a play)."""
    text = (text or "").strip()[:2000]
    refused = None
    exclude = sorted({int(x) for x in (exclude or [])})
    with tx() as c:
        cfg = tenant_settings(c, user.tenant_id)
        play = get_play(c, user.tenant_id, play_id, lock=True)
        lines = q(c, "SELECT line_no, value FROM play_line WHERE tenant_id = %s AND play_id = %s", [user.tenant_id, play_id])
        kept_value = sum(l["value"] or 0 for l in lines if l["line_no"] not in exclude) if exclude else float(play["value"] or 0)
        judged = dict(play, value=kept_value) if action == "approve" else play
        allowed = allowed_actions(user, judged, cfg).get(action)
        if exclude and (action != "approve" or not set(exclude) <= {l["line_no"] for l in lines}):
            refused = "Leaving lines out only works when approving, and only for this play's lines"
        elif exclude and len(exclude) >= len(lines):
            refused = "That leaves no lines. Reject the play instead."
        elif not allowed or not allowed["ok"]:
            refused = allowed["why"] if allowed else f"'{action}' isn't possible on this play"
        elif action == "reject" and cfg["approval_rules"]["reason_required_to_reject"] and not text:
            refused = "Say why you're rejecting it, so the planner knows what to change"
        elif action == "escalate" and cfg["approval_rules"]["note_required_to_escalate"] and not text:
            refused = "Add a short note for the manager"
        if refused:
            audit(c, user, f"refused_{action}", play, refused, ip)
        else:
            key = [user.tenant_id, play_id]
            if action == "approve":
                c.execute("UPDATE play_line SET excluded = (line_no = ANY(%s)) WHERE tenant_id = %s AND play_id = %s",
                          [exclude, *key])
                c.execute("""UPDATE play SET status='approved', decided_by=%s, decided_name=%s, decided_at=now(),
                             note=coalesce(%s, note), approved_value=%s, updated_at=now() WHERE tenant_id=%s AND play_id=%s""",
                          [user.id, user.name, text or None, kept_value, *key])
                if exclude:
                    text = (text + " " if text else "") + f"(approved {len(lines) - len(exclude)} of {len(lines)} lines, {money(kept_value)})"
                if play["kind"] == "move":
                    _move_tasks(c, user.tenant_id, play)
            elif action == "reject":
                c.execute("""UPDATE play SET status='rejected', decided_by=%s, decided_name=%s, decided_at=now(), note=%s,
                             updated_at=now() WHERE tenant_id=%s AND play_id=%s""", [user.id, user.name, text, *key])
            elif action == "escalate":
                c.execute("""UPDATE play SET status='escalated', escalated_by=%s, escalated_name=%s, note=%s, updated_at=now()
                             WHERE tenant_id=%s AND play_id=%s""", [user.id, user.name, text, *key])
            elif action == "answer":
                c.execute("""UPDATE play SET status='answered', decided_by=%s, decided_name=%s, decided_at=now(), answer=%s,
                             updated_at=now() WHERE tenant_id=%s AND play_id=%s""", [user.id, user.name, text, *key])
            audit(c, user, action, play, text, ip)
            return get_play(c, user.tenant_id, play_id)
    raise NotAllowed(refused)


def next_task_id(c, tenant_id: int) -> int:
    r = one(c, """SELECT coalesce(max(substring(task_id from 3)::int), 0) AS n FROM task
                  WHERE tenant_id = %s AND task_id ~ '^T-[0-9]+$'""", [tenant_id])
    return r["n"] + 1


def _move_tasks(c, tenant_id: int, play: dict):
    lines = q(c, "SELECT * FROM play_line WHERE tenant_id = %s AND play_id = %s AND NOT excluded ORDER BY line_no",
              [tenant_id, play["play_id"]])
    n = next_task_id(c, tenant_id)
    for ln in lines:
        for store, store_name, kind, title, detail in [
            (ln["from_store"], ln["from_name"], "send", f"Send {ln['qty']:.0f} {ln['product_name']} to {ln['to_name']}",
             f"Pack them for the next van. They should arrive {ln['arrives']}."),
            (ln["to_store"], ln["to_name"], "receive", f"Receive {ln['qty']:.0f} {ln['product_name']} from {ln['from_name']}",
             f"Expected {ln['arrives']}. Confirm the count when it arrives."),
        ]:
            c.execute("""INSERT INTO task (tenant_id, task_id, task_key, as_of, store_code, store_name, kind, title, detail, play_id)
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, task_key) DO NOTHING""",
                      [tenant_id, f"T-{n:04d}", f"move|{play['play_id']}|{ln['line_no']}|{kind}", play["as_of"], store,
                       store_name, kind, title, detail, play["play_id"]])
            n += 1


def complete_task(user: User, task_id: str, answer: str, ip: str | None = None) -> dict:
    answer = (answer or "").strip()[:500]
    with tx() as c:
        t = one(c, "SELECT * FROM task WHERE tenant_id = %s AND task_id = %s FOR UPDATE", [user.tenant_id, task_id])
        if not t:
            raise KeyError(task_id)
        if not user.has("complete_tasks"):
            raise NotAllowed("Only store managers complete store tasks")
        if user.store != t["store_code"]:
            raise NotAllowed("This task belongs to another store")
        if t["status"] != "open":
            raise NotAllowed("Already done" if t["status"] == "done" else "This task was replaced by a newer one")
        if not answer:
            raise NotAllowed("Pick an answer")
        c.execute("""UPDATE task SET status='done', answer=%s, done_by=%s, done_name=%s, done_at=now()
                     WHERE tenant_id=%s AND task_id=%s""", [answer, user.id, user.name, user.tenant_id, task_id])
        c.execute("""INSERT INTO audit_log (tenant_id, user_id, user_name, role, action, play_id, play_title, detail, ip)
                     VALUES (%s, %s, %s, %s, 'task_done', %s, %s, %s, %s)""",
                  [user.tenant_id, user.id, user.name, user.role_label, t["play_id"], t["title"], answer, ip])
        return one(c, "SELECT * FROM task WHERE tenant_id = %s AND task_id = %s", [user.tenant_id, task_id])


def line_summary(tenant_id: int, play_ids: list[str], as_of=None) -> dict:
    """Per play, what a planner scans for: how many lines, how many shelves are
    already empty (under a day of stock), the earliest arrival, and the regions."""
    from datetime import datetime
    if not play_ids:
        return {}
    with tx() as c:
        rows = q(c, """SELECT play_id, count(*) AS lines,
                              count(*) FILTER (WHERE days_before < 1) AS empty_now,
                              count(DISTINCT coalesce(to_store, from_store)) AS stores,
                              array_agg(DISTINCT coalesce(to_region, from_region)) AS regions,
                              array_agg(DISTINCT arrives) AS arrives
                       FROM play_line WHERE tenant_id = %s AND play_id = ANY(%s) AND NOT excluded
                       GROUP BY play_id""", [tenant_id, list(play_ids)])
    year = getattr(as_of, "year", None) or datetime.now().year

    def when(a):
        try:
            return datetime.strptime(f"{a} {year}", "%a %d %b %Y")
        except (TypeError, ValueError):
            return None
    out = {}
    for r in rows:
        dates = sorted((d, a) for a in (r["arrives"] or []) if a and (d := when(a)))
        out[r["play_id"]] = dict(lines=r["lines"], empty_now=r["empty_now"], stores=r["stores"],
                                 regions=sorted(x for x in (r["regions"] or []) if x),
                                 lands=dates[0][1] if dates else None)
    return out
