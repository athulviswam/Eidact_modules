"""Postgres: the system of record for people and decisions.

    with tx() as c:                 one transaction, committed on success
        q(c, "SELECT ...", [..])    list of dicts
        one(c, "SELECT ...", [..])  first row or None

Migrations are the numbered .sql files in migrations/. Each runs once, in
order, inside a transaction, under an advisory lock so the app and the worker
starting together don't both apply them.
"""
import atexit
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .settings import DATABASE_URL, ROOT

_pool: ConnectionPool | None = None
_url = DATABASE_URL

__all__ = ["tx", "q", "one", "Jsonb", "migrate", "use_database", "close"]


def use_database(url: str):
    """Point at another database (tests). Closes the current pool."""
    global _pool, _url
    if _pool:
        _pool.close()
    _pool, _url = None, url


def close():
    global _pool
    if _pool:
        _pool.close()
        _pool = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(_url, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=True)
        atexit.register(close)
    return _pool


@contextmanager
def tx():
    with pool().connection() as c:
        with c.transaction():
            yield c


def q(c, sql: str, params=None) -> list[dict]:
    cur = c.execute(sql, params or [])
    return cur.fetchall() if cur.description else []


def one(c, sql: str, params=None) -> dict | None:
    r = q(c, sql, params)
    return r[0] if r else None


def migrate() -> list[str]:
    applied = []
    with tx() as c:
        c.execute("SELECT pg_advisory_xact_lock(724001)")
        c.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT now())")
        done = {r["version"] for r in q(c, "SELECT version FROM schema_migrations")}
        for f in sorted((ROOT / "migrations").glob("*.sql")):
            if f.stem in done:
                continue
            c.execute(f.read_text(encoding="utf-8"))
            c.execute("INSERT INTO schema_migrations (version) VALUES (%s)", [f.stem])
            applied.append(f.stem)
    return applied
