#!/usr/bin/env bash
# Install the ready-made images the way a new user does, in a temporary folder, and check that they work: first start,
# setup code, sign-in, restart, backup and restore. Removes everything it made.
# Usage: scripts/test-install.sh VERSION [REGISTRY]    the images must be here already (scripts/build-images.sh)
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
export HOUSEBOOKS_VERSION="${1:?Usage: $0 VERSION [REGISTRY]}" HOUSEBOOKS_REGISTRY="${2:-ghcr.io/constantinchik}"
PORT="${HOUSEBOOKS_TEST_PORT:-4399}"
FOLDER=$(mktemp -d "$HOME/housebooks-test.XXXXXXXX")  # not a temporary folder: Docker often keeps those in memory only, which setup refuses
cp "$REPO_DIR/install/compose.yaml" "$FOLDER/"
{ printf 'HOUSEBOOKS_PORT=%s\n' "$PORT"; [[ "$(uname)" != Linux ]] || printf 'HOUSEBOOKS_UID=%s\nHOUSEBOOKS_GID=%s\n' "$(id -u)" "$(id -g)"; } > "$FOLDER/.env"
cd "$FOLDER"
compose() { docker compose -p housebooks-test "$@"; }
finish() {
  local status=$?
  trap - EXIT
  [[ "$status" == 0 ]] || compose logs --no-color --tail 40 >&2 || true
  compose --profile restore down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf -- "$FOLDER"
  exit "$status"
}
trap finish EXIT
ok() { printf 'ok  %s\n' "$1"; }
fail() { printf 'FAILED  %s\n' "$1" >&2; exit 1; }
status() { curl -s -o /dev/null -w '%{http_code}' -H 'Accept: text/html' "http://localhost:$PORT$1"; }
api() {  # ROUTE JSON: a call as finance-web makes it
  compose exec -T finance-web node -e '
    const [route, body] = process.argv.slice(1)
    const token = require("fs").readFileSync("/run/secrets/finance_api_token", "utf8").trim()
    fetch("http://finance-api:8000" + route, { method: "POST", headers: { Authorization: "Bearer " + token }, body }).then(async (r) => { console.log(await r.text()); process.exit(r.ok ? 0 : 1) })' "$1" "$2"
}
sql() { compose exec -T finance-db psql -U finance_owner -d finance -qAtc "$1"; }

compose up -d --pull missing --wait --wait-timeout 180 > up.log 2>&1 || { tail -5 up.log >&2; compose ps -a >&2; fail "first start"; }
ok "first start with nothing but compose.yaml"
[[ "$(status /)" == 307 && "$(status /join)" == 200 && "$(status /api/quotes)" == 307 ]] || fail "the app doesn't ask to sign in"
curl -s "http://localhost:$PORT/join" | grep -q "docker compose logs finance-api" || fail "the setup page doesn't say how to see the code"
CODE=$(compose logs --no-color finance-api | sed -n 's/.*setup code.*: \([0-9A-Z-]*\)$/\1/p' | tail -1)
[[ -n "$CODE" ]] || fail "no setup code in the log"
TOKEN=$(api /login/accept "{\"code\":\"$CODE\",\"name\":\"Alex\",\"username\":\"alex\",\"password\":\"a long test phrase\"}" | sed -n 's/.*"token": "\([^"]*\)".*/\1/p')
page() { curl -s -H "Cookie: housebooks=$TOKEN" "http://localhost:$PORT$1"; }
page /settings/account | grep -q "Signing in" || fail "signing in with the setup code"
ok "setup code makes the first sign-in"
page /settings/account | grep -q "Housebooks $HOUSEBOOKS_VERSION" || fail "Settings doesn't show the version"
[[ -z "$(find data ! -user "$(id -u)" 2>/dev/null | head -1)" ]] || fail "files that belong to someone else in data"
[[ -z "$(find data/secrets data/files/* \( -perm -g=r -o -perm -g=w -o -perm -o=r -o -perm -o=w \))" ]] || fail "others can read data"
ok "data belongs to whoever installed it, and only they can read it"

BACKUP=$(compose exec -T finance-api python -m finance ledger backup | sed -n 's/.*\(ledger-[^"]*\.zip\).*/\1/p' | head -1)
[[ -f "data/files/Backups/$BACKUP" ]] || fail "backup ($BACKUP; $(ls data/files/Backups))"
sql "UPDATE people SET display_name='Changed' WHERE id='P0001'"
compose run --rm -T restore "$BACKUP" 2>/dev/null | grep -q "Nothing was changed" || fail "testing a backup"
[[ "$(sql 'SELECT display_name FROM people')" == Changed ]] || fail "testing a backup changed the ledger"
compose run --rm -T restore "$BACKUP" --replace 2>/dev/null | grep -q "^Done" || fail "restoring a backup"
[[ "$(sql 'SELECT display_name FROM people')" == Alex ]] || fail "the restored ledger isn't live"
[[ "$(status /sign-in)" == 200 ]] || fail "the app doesn't work after a restore"
api /login/sign-in '{"username":"alex","password":"a long test phrase"}' >/dev/null || fail "signing in after a restore"
ok "backup, test and restore, with the app running"

BEFORE=$(cat data/secrets/*/* | cksum)
compose down >/dev/null 2>&1
compose up -d --pull missing --wait --wait-timeout 180 >/dev/null 2>&1 || fail "second start"
[[ "$(cat data/secrets/*/* | cksum)" == "$BEFORE" && "$(sql 'SELECT display_name FROM people')" == Alex ]] || fail "a restart changed something"
api /login/sign-in '{"username":"alex","password":"a long test phrase"}' >/dev/null || fail "signing in after a restart"
ok "stopped and started again, nothing lost"

mv data/secrets data/away
if compose run --rm -T setup > setup.log 2>&1; then fail "setup made new passwords for an existing ledger"; fi
grep -q "Put data/secrets back" setup.log || fail "lost passwords aren't explained"
ok "lost passwords are explained, not replaced"
