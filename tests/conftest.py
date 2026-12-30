"""Tests need a Postgres database they may wipe. Point at one with:

    EIDACT_TEST_DATABASE_URL=postgresql://eidact:eidact@localhost:5432/eidact_test

`docker compose up -d db` gives you one (see README). The demo client is
built once per test run from the files in demo/inbox.
"""
import os
import sys
import tempfile
from pathlib import Path

import pytest

URL = os.getenv("EIDACT_TEST_DATABASE_URL")
os.environ["EIDACT_DATA"] = tempfile.mkdtemp(prefix="eidact-test-")
os.environ["EIDACT_ENV"] = "local"
if URL:
    os.environ["DATABASE_URL"] = URL
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def pytest_collection_modifyitems(config, items):
    if URL:
        return
    skip = pytest.mark.skip(reason="set EIDACT_TEST_DATABASE_URL to a Postgres database the tests may wipe")
    for item in items:
        if "db" in item.fixturenames or "demo" in item.fixturenames or "client" in item.fixturenames:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def db():
    import psycopg
    from eidact import pg
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")
    pg.use_database(URL)
    pg.migrate()
    yield pg
    pg.close()


@pytest.fixture(scope="session")
def demo(db):
    """The demo client, built. Returns its tenant row."""
    from eidact import tenants
    from eidact.build import build_tenant
    t = tenants.ensure_demo()
    build_tenant("demo")
    return t


@pytest.fixture(scope="session")
def ddb(demo):
    from eidact.db import analytics
    cur = analytics("demo")
    yield cur
    cur.close()
