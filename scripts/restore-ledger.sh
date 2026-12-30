#!/usr/bin/env bash
# Restore a ledger backup into finance-db.
#
#   scripts/restore-ledger.sh BACKUP.zip             test it: load a copy, check it, delete the copy
#   scripts/restore-ledger.sh BACKUP.zip --replace   the same, then make it the live ledger
#
# The copy is loaded and upgraded beside the live ledger, so a bad backup changes nothing. --replace stops
# the app only for the swap and keeps the previous ledger as its own database (finance_before_...), so it can
# be undone. BACKUP.zip must be inside FINANCE_PRIVATE_DIR (finance-api sees nothing else).
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
COMPOSE="$REPO_DIR/scripts/finance-compose.sh"
ENV_FILE="${FINANCE_ENV_FILE:-$REPO_DIR/deploy/finance.env}"
usage() { printf 'Usage: %s BACKUP.zip [--replace]\n' "$0" >&2; exit 2; }

REPLACE=false
[[ "$#" -eq 1 ]] || { [[ "$#" -eq 2 && "$2" == --replace ]] && REPLACE=true; } || usage
[[ -f "$1" ]] || { printf 'No such backup: %s\n' "$1" >&2; exit 1; }
BACKUP="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
PRIVATE_DIR=$(sed -n 's/^FINANCE_PRIVATE_DIR=//p' "$ENV_FILE" | tail -1)
[[ -n "$PRIVATE_DIR" && "$BACKUP" == "$(cd "$PRIVATE_DIR" && pwd -P)"/* ]] || { printf 'Put the backup inside FINANCE_PRIVATE_DIR first.\n' >&2; exit 1; }

STAMP=$(date -u +%Y%m%dt%H%M%S)
COPY="finance_restore_$STAMP"
PREVIOUS="finance_before_$STAMP"
sql() { "$COMPOSE" exec -T finance-db psql -v ON_ERROR_STOP=1 -qAt -U finance_owner "$@"; }
ledger() { "$COMPOSE" run --rm --no-deps -T finance-api python -m finance ledger --db "postgresql://finance_api@finance-db:5432/$COPY" "$@"; }

STOPPED=false
finish() {
  local status=$?
  trap - EXIT
  # After a swap the copy has become `finance`, so this finds nothing.
  sql -d postgres -c "DROP DATABASE IF EXISTS $COPY WITH (FORCE)" 2>/dev/null || true
  if [[ "$STOPPED" == true ]]; then
    printf 'Stopped before finishing; starting the app again.\n' >&2
    "$COMPOSE" up -d --no-build --pull never >&2 || true
  fi
  exit "$status"
}

"$COMPOSE" up -d --no-build --pull never --wait --wait-timeout 120 finance-db
trap finish EXIT

# The same rights as the first database gets in deploy/postgres-init.sql.
sql -d postgres -c "CREATE DATABASE $COPY OWNER finance_api TEMPLATE template0"
sql -d "$COPY" <<SQL
REVOKE ALL ON DATABASE $COPY FROM PUBLIC;
GRANT CONNECT ON DATABASE $COPY TO finance_api, finance_web;
ALTER SCHEMA public OWNER TO finance_api;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO finance_web;
ALTER DEFAULT PRIVILEGES FOR ROLE finance_api IN SCHEMA public GRANT SELECT ON TABLES TO finance_web;
SQL

printf 'Loading %s\n' "$(basename "$BACKUP")"
ledger restore "$BACKUP" >/dev/null   # checks every checksum and row count
ledger upgrade-schema >/dev/null      # a backup from an older version must still upgrade
BROKEN=$(sql -d "$COPY" -c "SELECT count(*) FROM pg_constraint WHERE connamespace='public'::regnamespace AND NOT convalidated")
[[ "$BROKEN" == 0 ]] || { printf 'The restored ledger has %s broken constraints.\n' "$BROKEN" >&2; exit 1; }
# The web app's role must be able to read it (row security then decides what).
sql -d "$COPY" -c 'SET ROLE finance_web' -c 'SELECT count(*) FROM transactions' -c 'SELECT count(*) FROM people' >/dev/null
printf 'Backup is good: schema %s, %s accounts, %s transactions, latest %s\n' \
  $(sql -d "$COPY" -F ' ' -c "SELECT (SELECT max(version) FROM schema_migrations), (SELECT count(*) FROM accounts), count(*), COALESCE(max(date), '-') FROM transactions")

if [[ "$REPLACE" == false ]]; then
  printf 'Nothing was changed. Add --replace to make it the live ledger.\n'
  exit 0
fi

STOPPED=true
"$COMPOSE" stop finance-web finance-api
# One transaction: either both names change or neither does.
sql -d postgres <<SQL
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('finance', '$COPY') \g /dev/null
BEGIN;
ALTER DATABASE finance RENAME TO $PREVIOUS;
ALTER DATABASE $COPY RENAME TO finance;
COMMIT;
SQL
STOPPED=false
printf 'Swapped. Starting the app.\n'
"$COMPOSE" up -d --no-build --pull never --wait --wait-timeout 120

cat <<EOF
Done. The previous ledger is kept as database $PREVIOUS.
Check the app, then remove it:
  scripts/finance-compose.sh exec finance-db psql -U finance_owner -d postgres -c 'DROP DATABASE $PREVIOUS'
To undo instead, stop finance-web and finance-api, then rename the two databases back.
EOF
