#!/usr/bin/env bash
# Build both images from the committed HEAD (never the working tree) and (re)start the
# finance project. The ledger database must already hold the ledger: a fresh finance-db is
# filled once by `finance ledger init` (README, Run it yourself).
# Usage: scripts/deploy.sh [--build-only]
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BUILD_ONLY=false
[[ "$#" -eq 0 ]] || { [[ "$#" -eq 1 && "$1" == --build-only ]] && BUILD_ONLY=true; } || { printf 'Usage: %s [--build-only]\n' "$0" >&2; exit 2; }

# Every revision builds new images. Keep the newest 3 per image so a rollback stays possible.
# Without --force, Docker refuses to remove an image that a container still uses.
prune_old_images() {
  local repo ref
  for repo in "$@"; do
    docker image ls "$repo" --format '{{.Repository}}:{{.Tag}}' | while IFS= read -r ref; do
      printf '%s\t%s\n' "$(docker image inspect -f '{{.Metadata.LastTagTime}}' "$ref")" "$ref"
    done | sort -r | tail -n +4 | cut -f2 | while IFS= read -r ref; do
      docker image rm "$ref" >/dev/null 2>&1 || true
    done
  done
}

REVISION=$(git -C "$REPO_DIR" rev-parse HEAD)
[[ "$REVISION" =~ ^[0-9a-f]{40}$ ]] || { printf 'Invalid revision\n' >&2; exit 1; }
git -C "$REPO_DIR" diff --quiet HEAD -- web finance ai deploy pyproject.toml prompts \
  || printf 'Note: uncommitted changes are NOT deployed; building %s\n' "$REVISION" >&2

SOURCE=$(mktemp -d "${TMPDIR:-/tmp}/finance-release.XXXXXXXX")
trap 'rm -rf -- "$SOURCE"' EXIT
# The temporary directory is private. Inside it, the committed source must stay
# readable by the unprivileged users in both images, even from a private shell.
(umask 022; git -C "$REPO_DIR" archive --format=tar "$REVISION" | tar -x -C "$SOURCE")

export FINANCE_BUILD_HASH="$REVISION"
"$REPO_DIR/scripts/db-secrets.sh"
"$REPO_DIR/scripts/finance-compose.sh" config --quiet
for image in api ai web; do
  if ! docker image inspect "local/finance-$image:$REVISION" >/dev/null 2>&1; then
    printf 'Building finance-%s (%s)\n' "$image" "$REVISION"
    if [[ "$image" != web ]]; then
      docker build --pull -t "local/finance-$image:$REVISION" -f "$SOURCE/deploy/$image.Dockerfile" "$SOURCE"
    else
      docker build --pull -t "local/finance-web:$REVISION" "$SOURCE/web"
    fi
  fi
done
docker run --rm --entrypoint python "local/finance-api:$REVISION" -c 'import finance.server.api'
printf '%s\n' "$REVISION" > "$REPO_DIR/deploy/.last_build_hash"
prune_old_images local/finance-api local/finance-ai local/finance-web || true
[[ "$BUILD_ONLY" == false ]] || exit 0

# The folders finance-web may read must exist before they are mounted (private, like the rest).
PRIVATE_DIR=$(sed -n 's/^FINANCE_PRIVATE_DIR=//p' "${FINANCE_ENV_FILE:-$REPO_DIR/deploy/finance.env}" | tail -1)
[[ -d "$PRIVATE_DIR" ]] || { printf 'FINANCE_PRIVATE_DIR is not a folder\n' >&2; exit 1; }
(umask 077; mkdir -p "$PRIVATE_DIR"/{Sources,Uploads,AccountImages,account-images})

"$REPO_DIR/scripts/finance-compose.sh" up -d --no-build --pull never --wait --wait-timeout 120 finance-db
if ! "$REPO_DIR/scripts/finance-compose.sh" exec -T finance-db \
    psql -U finance_owner -d finance -tAc "SELECT 1 FROM pg_tables WHERE tablename='schema_migrations'" | grep -q 1; then
  printf 'finance-db has no ledger yet; create one first (README, Run it yourself)\n' >&2
  exit 1
fi
"$REPO_DIR/scripts/finance-compose.sh" up -d --no-build --pull never --wait --wait-timeout 120
"$REPO_DIR/scripts/finance-compose.sh" ps
