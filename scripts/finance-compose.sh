#!/usr/bin/env bash
# `docker compose` for the finance project with pinned project, files and image revision.
# Usage: scripts/finance-compose.sh COMMAND [ARGS...]   e.g. ps, logs -f finance-web
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${FINANCE_ENV_FILE:-$REPO_DIR/deploy/finance.env}"
HASH_FILE="$REPO_DIR/deploy/.last_build_hash"
# A worktree has no settings of its own: use the main checkout, which is what runs.
if [[ ! -f "$ENV_FILE" && -z "${FINANCE_COMPOSE_MAIN:-}" ]]; then
  MAIN="$(git -C "$REPO_DIR" worktree list --porcelain 2>/dev/null | sed -n '1s/^worktree //p')"
  if [[ -n "$MAIN" && "$MAIN" != "$REPO_DIR" ]]; then FINANCE_COMPOSE_MAIN=1 exec "$MAIN/scripts/finance-compose.sh" "$@"; fi
fi
[[ -f "$ENV_FILE" ]] || { printf 'Missing %s (copy deploy/finance.env.example)\n' "$ENV_FILE" >&2; exit 1; }
if [[ -z "${FINANCE_BUILD_HASH:-}" && -f "$HASH_FILE" ]]; then
  FINANCE_BUILD_HASH=$(<"$HASH_FILE")
fi
[[ "${FINANCE_BUILD_HASH:-}" =~ ^[0-9a-f]{40}$ ]] || { printf 'No built revision; run scripts/deploy.sh\n' >&2; exit 1; }
export FINANCE_BUILD_HASH
# On Linux the containers must run as the owner of the secret files and the private folder (compose.yml, x-user).
if [[ "$(uname)" == Linux ]]; then
  export FINANCE_UID="${FINANCE_UID:-$(id -u)}" FINANCE_GID="${FINANCE_GID:-$(id -g)}"
fi
unset COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_PROFILES COMPOSE_ENV_FILES
exec docker compose --project-name finance --project-directory "$REPO_DIR/deploy" \
  --env-file "$ENV_FILE" -f "$REPO_DIR/deploy/compose.yml" "$@"
