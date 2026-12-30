"""The whole pipeline on the demo files, then the approval flow on top."""
from datetime import timedelta

import pytest

from eidact import plays as play_sync
from eidact import semantic, workflow
from eidact.auth import get_user
from eidact.build import build_tenant
from eidact.db import rows
from eidact.pg import one, q, tx


def test_data_checks_find_the_planted_problems(ddb):
    found = {r["check_name"] for r in rows(ddb, "SELECT check_name FROM meta.issues")}
    assert {"code_mangled", "required_blank", "below_minimum", "stores_missing_today"} <= found


def test_order_maths(ddb):
    bad = ddb.execute("""SELECT count(*) FROM app.position
        WHERE need_units < 0 OR abs(order_up_to - (forecast_daily * (lead_days + 7) + safety_stock)) > 1e-6""").fetchone()[0]
    assert bad == 0


def test_moves_never_take_more_than_the_extra(demo, ddb):
    extra = {(r["store_code"], r["sku_code"]): r["excess_units"] for r in rows(ddb, "SELECT store_code, sku_code, excess_units FROM app.position")}
    with tx() as c:
        moved = q(c, """SELECT from_store, sku_code, sum(qty) AS moved FROM play_line
                        WHERE tenant_id = %s AND action = 'move' GROUP BY 1, 2""", [demo["id"]])
    assert moved and all(m["moved"] <= extra[(m["from_store"], m["sku_code"])] + 1e-6 for m in moved)


def test_big_plays_need_a_manager(demo):
    with tx() as c:
        n = one(c, """SELECT count(*) AS n FROM play WHERE tenant_id = %s AND value > 500000
                      AND needs_role <> 'manager' AND kind <> 'routine'""", [demo["id"]])["n"]
    assert n == 0


def test_semantic_layer_scopes_store_managers(ddb):
    pooja = get_user("pooja@demo.eidact.com")
    r = semantic.query(ddb, semantic.Request(metrics=["net_sales"], by=["store"]), pooja.scope())
    assert {x["store"] for x in r["rows"]} == {"Andheri West 4"}
    with pytest.raises(semantic.QueryError):
        semantic.query(ddb, semantic.Request(metrics=["supplier_on_time"]), pooja.scope())


def test_semantic_layer_refuses_unknown_names(ddb):
    with pytest.raises(semantic.QueryError):
        semantic.query(ddb, semantic.Request(metrics=["net_sales; DROP TABLE x"]))


def test_full_approval_flow(demo):
    rhea, vikram, pooja = (get_user(f"{n}@demo.eidact.com") for n in ("rhea", "vikram", "pooja"))
    with tx() as c:
        big = one(c, "SELECT play_id FROM play WHERE tenant_id = %s AND needs_role = 'manager' AND status = 'proposed' LIMIT 1", [demo["id"]])["play_id"]
        move = one(c, "SELECT play_id FROM play WHERE tenant_id = %s AND kind = 'move' ORDER BY rank LIMIT 1", [demo["id"]])["play_id"]
    with pytest.raises(workflow.NotAllowed):
        workflow.act(rhea, big, "approve")
    with pytest.raises(workflow.NotAllowed):
        workflow.act(rhea, big, "escalate", "")           # a note is required
    workflow.act(rhea, big, "escalate", "Over my limit")
    with pytest.raises(workflow.NotAllowed):
        workflow.act(rhea, big, "approve")                # over her limit, and she sent it up
    with pytest.raises(workflow.NotAllowed):
        workflow.act(vikram, big, "reject", "")           # a reason is required
    assert workflow.act(vikram, big, "approve")["status"] == "approved"

    workflow.act(rhea, move, "approve")
    with tx() as c:
        ts = q(c, "SELECT * FROM task WHERE tenant_id = %s AND play_id = %s", [demo["id"], move])
    assert {t["kind"] for t in ts} == {"send", "receive"}
    mine = next((t for t in ts if t["store_code"] == pooja.store), None)
    other = next(t for t in ts if t["store_code"] != pooja.store)
    with pytest.raises(workflow.NotAllowed):
        workflow.complete_task(pooja, other["task_id"], "Done")
    if mine:
        assert workflow.complete_task(pooja, mine["task_id"], "Received")["status"] == "done"
    with tx() as c:
        log = [r["action"] for r in q(c, "SELECT action FROM audit_log WHERE tenant_id = %s AND play_id IN (%s, %s)", [demo["id"], big, move])]
    assert log.count("approve") == 2 and "refused_approve" in log and "refused_escalate" in log


def test_rebuild_keeps_decisions_and_ids(demo):
    with tx() as c:
        before = {r["play_id"]: r["status"] for r in q(c, "SELECT play_id, status FROM play WHERE tenant_id = %s", [demo["id"]])}
    assert "approved" in before.values()
    stats = build_tenant("demo")
    with tx() as c:
        after = {r["play_id"]: r["status"] for r in q(c, "SELECT play_id, status FROM play WHERE tenant_id = %s", [demo["id"]])}
    assert after == before                        # same ids, decisions untouched
    assert stats["kept_decided"] >= 2 and stats["new"] == 0


def test_newer_data_expires_yesterdays_open_plays(demo):
    with tx() as c:
        d = one(c, "SELECT max(as_of) AS d FROM play WHERE tenant_id = %s", [demo["id"]])["d"]
        c.execute("""INSERT INTO play (tenant_id, play_id, play_key, as_of, kind, title, status)
                     VALUES (%s, 'ORDER-OLD-01', 'old', %s, 'order', 'Yesterday', 'proposed')""", [demo["id"], d - timedelta(days=1)])
    import pandas as pd
    play_sync.sync(demo["id"], dict(as_of=d, plays=pd.DataFrame(columns=["kind", "play_id"]), lines=pd.DataFrame(), tasks=pd.DataFrame()))
    with tx() as c:
        s = one(c, "SELECT status FROM play WHERE tenant_id = %s AND play_id = 'ORDER-OLD-01'", [demo["id"]])["status"]
        decided = one(c, "SELECT count(*) AS n FROM play WHERE tenant_id = %s AND status = 'approved'", [demo["id"]])["n"]
    assert s == "expired" and decided >= 2
    build_tenant("demo")                          # put today's plays back for the API tests
