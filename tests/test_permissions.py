"""Who can do what. These rules must never break. No database needed."""
import pytest

from eidact import workflow
from eidact.auth import User
from eidact.db import load_yaml

CFG = load_yaml("config/settings.yml")


def person(uid, role, store=None):
    r = CFG["roles"][role]
    return User(id=uid, email=f"{role}@x.com", name=role, role=role, role_label=r["label"],
                approve_limit=float(r["approve_limit"]), can=set(r["can"]), store=store, tenant_id=1)


PLANNER, MANAGER, STORE, VIEWER, ADMIN = person(1, "planner"), person(2, "manager"), person(3, "store_manager", "S01"), \
    person(4, "viewer"), person(5, "admin")


def play(value, status="proposed", kind="order", escalated_by=None):
    return dict(play_id="P-1", title="Test", kind=kind, value=value, status=status, escalated_by=escalated_by)


def ok(user, p, action="approve"):
    return workflow.allowed_actions(user, p, CFG)[action]["ok"]


def test_planner_approves_within_limit():
    assert ok(PLANNER, play(400_000))


def test_planner_cannot_approve_over_limit_but_can_send_up():
    a = workflow.allowed_actions(PLANNER, play(600_000), CFG)
    assert not a["approve"]["ok"] and "limit" in a["approve"]["why"]
    assert a["escalate"]["ok"]


def test_manager_approves_what_planner_sent_up():
    assert ok(MANAGER, play(600_000, "escalated", escalated_by=1))


def test_manager_cannot_approve_over_own_limit():
    assert not ok(MANAGER, play(3_000_000, "escalated", escalated_by=1))


def test_whoever_sent_it_up_cannot_approve_it():
    big = User(9, "x@x.com", "X", "planner", "Planner", 10_000_000, {"approve", "escalate", "reject"}, tenant_id=1)
    assert not ok(big, play(600_000, "escalated", escalated_by=9))


@pytest.mark.parametrize("user", [VIEWER, STORE, ADMIN])
def test_viewers_store_managers_and_admins_change_no_plays(user):
    assert not any(v["ok"] for v in workflow.allowed_actions(user, play(1_000), CFG).values())


def test_decided_and_expired_plays_are_closed():
    for s in ("approved", "rejected", "auto_approved", "expired"):
        assert not ok(MANAGER, play(1_000, s))


def test_questions_are_answered_not_approved():
    a = workflow.allowed_actions(PLANNER, play(0, kind="question"), CFG)
    assert a["answer"]["ok"] and "approve" not in a
    assert not ok(VIEWER, play(0, kind="question"), "answer")


def test_routine_orders_need_no_person():
    assert not ok(MANAGER, play(10_000, "auto_approved", kind="routine"))


def test_only_admins_manage_people():
    assert ADMIN.has("manage_users") and not MANAGER.has("manage_users") and not PLANNER.has("manage_users")


def test_production_defaults_are_the_safe_ones(monkeypatch):
    """A deploy that forgets a variable must fail closed, not open."""
    import importlib
    from eidact import settings
    monkeypatch.setenv("EIDACT_ENV", "production")
    for k in ("EIDACT_SECURE_COOKIES", "EIDACT_SEED_DEMO", "EIDACT_SHOW_DEMO_LOGINS", "EIDACT_API_DOCS"):
        monkeypatch.delenv(k, raising=False)
    prod = importlib.reload(settings)
    try:
        assert prod.IS_PROD and prod.SECURE_COOKIES
        assert not prod.SEED_DEMO and not prod.SHOW_DEMO_LOGINS and not prod.API_DOCS
    finally:
        monkeypatch.setenv("EIDACT_ENV", "local")
        importlib.reload(settings)
