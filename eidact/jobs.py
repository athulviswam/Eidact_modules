"""The job queue, in Postgres. The web app adds jobs; the worker runs them."""
from .pg import one, q, tx


def enqueue(tenant_id: int, reason: str, user=None) -> dict:
    """Queue a build, unless one is already waiting or running for this client."""
    with tx() as c:
        c.execute("SELECT pg_advisory_xact_lock(724200 + %s)", [tenant_id])
        busy = one(c, "SELECT * FROM job WHERE tenant_id = %s AND status IN ('queued', 'running') ORDER BY id LIMIT 1", [tenant_id])
        if busy:
            return busy
        return one(c, """INSERT INTO job (tenant_id, reason, requested_by, requested_name)
                         VALUES (%s, %s, %s, %s) RETURNING *""",
                   [tenant_id, reason, user.id if user else None, user.name if user else "Schedule"])


def claim() -> dict | None:
    with tx() as c:
        return one(c, """UPDATE job SET status = 'running', started_at = now()
                         WHERE id = (SELECT id FROM job WHERE status = 'queued' ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1)
                         RETURNING job.*, (SELECT slug FROM tenant WHERE tenant.id = job.tenant_id) AS slug""")


def finish(job_id: int, ok: bool, log: str):
    with tx() as c:
        c.execute("UPDATE job SET status = %s, finished_at = now(), log = %s WHERE id = %s",
                  ["done" if ok else "failed", log[-20000:], job_id])


def recent(tenant_id: int, n: int = 10) -> list[dict]:
    with tx() as c:
        return q(c, """SELECT id, kind, status, reason, requested_name, created_at, started_at, finished_at, log
                       FROM job WHERE tenant_id = %s ORDER BY id DESC LIMIT %s""", [tenant_id, n])
