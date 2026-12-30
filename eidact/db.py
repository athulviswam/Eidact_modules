"""Where each client's files and analytics database live, and DuckDB access.

Postgres (eidact/pg.py) holds everything people decide. DuckDB holds the
analytics a build produces: one file per client, rebuilt from their files,
read-only to the web app. A build writes a new file and swaps it in, so the
app never reads a half-built database.
"""
import os
import threading
from pathlib import Path

import duckdb
import yaml

from .settings import DATA_DIR, ROOT

DEMO_INBOX = ROOT / "demo" / "inbox"

_lock = threading.Lock()
_open: dict[str, tuple[int, duckdb.DuckDBPyConnection]] = {}


class NoData(LookupError):
    """The client has no analytics yet: no files uploaded, or no build has run."""


def tenant_dir(slug: str) -> Path:
    if not slug.replace("-", "").isalnum():
        raise ValueError("bad tenant slug")
    return DATA_DIR / "tenants" / slug


def inbox(slug: str) -> Path:
    return tenant_dir(slug) / "inbox"


def analytics_path(slug: str) -> Path:
    return tenant_dir(slug) / "analytics.duckdb"


def connect(path: Path) -> duckdb.DuckDBPyConnection:
    """A writable connection, for builds and tests."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(path))


def analytics(slug: str):
    """A read-only cursor on the client's current analytics database.

    The base connection is cached and reopened when a build swaps in a new
    file (the file's inode changes). Each request gets its own cursor, which
    is what makes sharing one DuckDB database across threads safe."""
    path = analytics_path(slug)
    try:
        ino = os.stat(path).st_ino
    except FileNotFoundError:
        raise NoData("No data yet. Upload the client's files and run a build.")
    with _lock:
        cached = _open.get(slug)
        if not cached or cached[0] != ino:
            cached = (ino, duckdb.connect(str(path), read_only=True))
            _open[slug] = cached
        return cached[1].cursor()


def load_yaml(rel: str) -> dict:
    with open(ROOT / rel, encoding="utf-8") as f:
        return yaml.safe_load(f)


def rows(con, sql: str, params=None) -> list[dict]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]
