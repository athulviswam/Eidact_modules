"""Settings that come from the environment, so the same code runs on a laptop
and on a server. Every production setting defaults to the safe value when
EIDACT_ENV=production, so a deploy that forgets a variable fails closed.
"""
import os
import sys
from pathlib import Path

# Inside the packaged Mac app, the bundled files sit in PyInstaller's folder.
ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]


def _flag(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


ENV = os.getenv("EIDACT_ENV", "local").strip().lower()
IS_PROD = ENV == "production"

# Postgres holds accounts, plays, decisions, tasks, jobs and the audit log.
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://eidact:eidact@localhost:5432/eidact")

# Each client's files and analytics database live under DATA_DIR/tenants/<slug>/.
DATA_DIR = Path(os.getenv("EIDACT_DATA", str(ROOT / "data")))

SECURE_COOKIES = _flag("EIDACT_SECURE_COOKIES", IS_PROD)   # cookie only over HTTPS
SEED_DEMO = _flag("EIDACT_SEED_DEMO", not IS_PROD)         # demo client with known passwords
SHOW_DEMO_LOGINS = _flag("EIDACT_SHOW_DEMO_LOGINS", not IS_PROD)
API_DOCS = _flag("EIDACT_API_DOCS", not IS_PROD)

SESSION_DAYS = int(os.getenv("EIDACT_SESSION_DAYS", "7"))
MAX_UPLOAD_MB = int(os.getenv("EIDACT_MAX_UPLOAD_MB", "50"))

# The worker queues a rebuild for every client at this local time each day.
NIGHTLY_AT = os.getenv("EIDACT_NIGHTLY_AT", "02:30")
TIMEZONE = os.getenv("EIDACT_TIMEZONE", "Asia/Kolkata")
