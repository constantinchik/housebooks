# Sourced by test scripts: ensure the throwaway test Postgres runs and export its URL.
# Test-only settings (fsync/synchronous_commit/full_page_writes off) trade durability for speed.
FINANCE_TEST_PG_PORT="${FINANCE_TEST_PG_PORT:-55432}"
FINANCE_TEST_PG_NAME="${FINANCE_TEST_PG_NAME:-finance-test-pg}"
if [[ "$(docker inspect -f '{{.State.Running}}' "$FINANCE_TEST_PG_NAME" 2>/dev/null)" != "true" ]]; then
  docker rm -f "$FINANCE_TEST_PG_NAME" >/dev/null 2>&1 || true
  docker run -d --name "$FINANCE_TEST_PG_NAME" -p "127.0.0.1:${FINANCE_TEST_PG_PORT}:5432" \
    -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test \
    --tmpfs /var/lib/postgresql/data:rw,size=2g \
    postgres:17.6-alpine -c fsync=off -c synchronous_commit=off -c full_page_writes=off -c max_connections=300 -c wal_level=minimal -c max_wal_senders=0 >/dev/null
fi
export FINANCE_TEST_DATABASE_URL="postgresql://test:test@127.0.0.1:${FINANCE_TEST_PG_PORT}/postgres"
