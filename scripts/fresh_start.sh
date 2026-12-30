#!/usr/bin/env bash
# Start Pitot from scratch on a Mac: a new database, new Python setup, fresh demo.
# Run it from VS Code (Terminal › Run Task › "Pitot: fresh start") or with
#   bash scripts/fresh_start.sh
set -euo pipefail
cd "$(dirname "$0")/.."

b() { printf "\n\033[1m%s\033[0m\n" "$*"; }
fail() { printf "\n\033[31m%s\033[0m\n" "$*"; exit 1; }

cat <<'TXT'

This starts Pitot from scratch. It will:
  1. stop any Pitot that is running (app, worker and link)
  2. check Homebrew has Python 3.12, Postgres 16 and cloudflared
  3. DELETE Pitot's database and make a new one
     (every account, play, approval and upload in it goes; your code doesn't)
  4. delete Pitot's data folder and the Python setup (.venv), and make them again
  5. load the demo client, with the demo accounts, and build it once
TXT
read -r -p $'\nType yes to go ahead: ' ok
[ "$ok" = "yes" ] || fail "Stopped. Nothing was changed."

b "1/5  Stopping any running Pitot"
pkill -f "eidact.api:app" 2>/dev/null && echo "  stopped the app" || echo "  the app wasn't running"
pkill -f "eidact.worker" 2>/dev/null && echo "  stopped the worker" || echo "  the worker wasn't running"
pkill -f "cloudflared tunnel --url http://localhost:8000" 2>/dev/null && echo "  stopped the link" || echo "  no link was running"
sleep 1

b "2/5  Checking Homebrew"
command -v brew >/dev/null || fail "Homebrew isn't installed. Get it from https://brew.sh, then run this again."
for f in python@3.12 postgresql@16 cloudflared; do
  if brew list --versions "$f" >/dev/null 2>&1; then echo "  $f: installed"; else echo "  installing $f…"; brew install "$f"; fi
done
brew services start postgresql@16 >/dev/null 2>&1 || true
PG="$(brew --prefix postgresql@16)/bin"
for i in $(seq 1 20); do "$PG/pg_isready" -q -h localhost -p 5432 && break; sleep 1; done
"$PG/pg_isready" -q -h localhost -p 5432 || fail "Postgres didn't start. Try: brew services restart postgresql@16"
echo "  Postgres is running"

b "3/5  Making a new database"
"$PG/psql" -q -d postgres -v ON_ERROR_STOP=1 <<'SQL'
DROP DATABASE IF EXISTS eidact WITH (FORCE);
DROP DATABASE IF EXISTS eidact_test WITH (FORCE);
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'eidact') THEN CREATE ROLE eidact LOGIN PASSWORD 'eidact'; END IF;
END $$;
ALTER ROLE eidact WITH LOGIN PASSWORD 'eidact';
CREATE DATABASE eidact OWNER eidact;
CREATE DATABASE eidact_test OWNER eidact;
SQL
echo "  databases eidact (the app) and eidact_test (the tests) are ready"

b "4/5  Setting up Python (about 2 minutes)"
rm -rf data .venv
PY="$(brew --prefix python@3.12)/bin/python3.12"
"$PY" -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r requirements-dev.txt
echo "  done"

b "5/5  Loading the demo client"
EIDACT_ENV=local .venv/bin/python - <<'PY'
from eidact.pg import migrate
from eidact import tenants, worker
migrate()
tenants.ensure_demo()
while worker.run_one():
    pass
PY

b "All set."
cat <<'TXT'
Next, in VS Code: Terminal › Run Task › "Pitot: start"
Then open http://localhost:8000 and sign in with any demo account
(rhea@demo.eidact.com is a planner, vikram@demo.eidact.com a manager).
Every demo password is demo-pass-1234.
TXT
