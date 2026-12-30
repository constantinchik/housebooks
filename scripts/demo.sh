#!/usr/bin/env bash
# Try the web app on a year of invented data: no accounts, sign-in or services.
# Runs the web app and finance-api on this machine only; each start makes a new demo ledger.
# Usage: scripts/demo.sh [PORT]   (default 4320; finance-api takes the next port)
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR"
[[ -x .venv/bin/python && -d web/node_modules ]] || { printf 'First: python3 -m venv .venv && .venv/bin/pip install -e . && (cd web && npm ci)\n' >&2; exit 1; }
source scripts/test-postgres.sh
export FINANCE_DATABASE_URL="${FINANCE_TEST_DATABASE_URL%/*}/finance_demo"
PYTHONPATH="$REPO_DIR" .venv/bin/python - "$FINANCE_TEST_DATABASE_URL" <<'PY'
import sys, time
import psycopg
for attempt in range(100):  # a new container needs a moment
    try:
        admin = psycopg.connect(sys.argv[1], autocommit=True)
        break
    except psycopg.OperationalError:
        if attempt == 99:
            raise
        time.sleep(0.2)
admin.execute('DROP DATABASE IF EXISTS finance_demo WITH (FORCE)')
admin.execute('CREATE DATABASE finance_demo')
PY
PYTHONPATH="$REPO_DIR" .venv/bin/python scripts/demo_ledger.py "$FINANCE_DATABASE_URL"

PORT="${1:-4320}"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/finance-demo.XXXXXXXX")
trap 'kill "${API:-}" 2>/dev/null || true; rm -rf -- "$WORK"' EXIT
export FINANCE_PRIVATE_DIR="$WORK" FINANCE_API_TOKEN_FILE="$WORK/token" FINANCE_API_URL="http://127.0.0.1:$((PORT + 1))"
.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))' > "$FINANCE_API_TOKEN_FILE"
FINANCE_API_HOST=127.0.0.1 FINANCE_API_PORT=$((PORT + 1)) .venv/bin/python -m finance.server.api &
API=$!
cd web
FINANCE_AUTH=off node_modules/.bin/next dev --hostname 127.0.0.1 --port "$PORT"
