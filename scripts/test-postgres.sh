# Sourced by test scripts: ensure the throwaway test Postgres runs and export its URL.
# A linked worktree gets its own container on a free port, so worktrees can test at the same time;
# scripts/worktree.sh removes it. With --name-only, only set FINANCE_TEST_PG_NAME.
# Test-only settings (fsync/synchronous_commit/full_page_writes off) trade durability for speed.
if [[ -z "${FINANCE_TEST_PG_NAME:-}" ]]; then
  FINANCE_TEST_PG_NAME=finance-test-pg
  if [[ "$(git rev-parse --absolute-git-dir 2>/dev/null)" == */.git/worktrees/* ]]; then
    FINANCE_TEST_PG_NAME="finance-test-pg-$(basename "$(git rev-parse --absolute-git-dir)" | tr -c 'a-zA-Z0-9_.\n' -)"
  else
    FINANCE_TEST_PG_PORT="${FINANCE_TEST_PG_PORT:-55432}"
  fi
fi
if [[ "${1:-}" != --name-only ]]; then
  if [[ "$(docker inspect -f '{{.State.Running}}' "$FINANCE_TEST_PG_NAME" 2>/dev/null)" != "true" ]]; then
    docker rm -f "$FINANCE_TEST_PG_NAME" >/dev/null 2>&1 || true
    docker run -d --name "$FINANCE_TEST_PG_NAME" -p "127.0.0.1:${FINANCE_TEST_PG_PORT:-}:5432" \
      -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test \
      --tmpfs /var/lib/postgresql/data:rw,size=2g \
      postgres:17.6-alpine -c fsync=off -c synchronous_commit=off -c full_page_writes=off -c max_connections=300 -c wal_level=minimal -c max_wal_senders=0 >/dev/null
  fi
  FINANCE_TEST_PG_PORT="$(docker port "$FINANCE_TEST_PG_NAME" 5432/tcp | sed -n '1s/.*://p')"
  export FINANCE_TEST_DATABASE_URL="postgresql://test:test@127.0.0.1:${FINANCE_TEST_PG_PORT}/postgres"
fi
