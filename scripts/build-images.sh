#!/usr/bin/env bash
# Build the ready-made images from the committed HEAD, for this computer's processor.
# Usage: scripts/build-images.sh VERSION [REGISTRY]    tags REGISTRY/housebooks-{api,ai,web}:VERSION; never pushes
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${1:?Usage: $0 VERSION [REGISTRY]}"
REGISTRY="${2:-ghcr.io/constantinchik}"
SOURCE_URL="https://github.com/constantinchik/housebooks"
REVISION=$(git -C "$REPO_DIR" rev-parse HEAD)
SOURCE=$(mktemp -d "${TMPDIR:-/tmp}/housebooks-images.XXXXXXXX")
trap 'rm -rf -- "$SOURCE"' EXIT
(umask 022; git -C "$REPO_DIR" archive --format=tar "$REVISION" | tar -x -C "$SOURCE")

build() {  # NAME LICENSES ARGS...
  local name="$1" licenses="$2"; shift 2
  docker build --pull -t "$REGISTRY/housebooks-$name:$VERSION" \
    --label org.opencontainers.image.title="Housebooks $name" \
    --label org.opencontainers.image.version="$VERSION" \
    --label org.opencontainers.image.revision="$REVISION" \
    --label org.opencontainers.image.source="$SOURCE_URL" \
    --label org.opencontainers.image.licenses="$licenses" "$@"
}
build api "MIT AND AGPL-3.0-only" -f "$SOURCE/deploy/api.Dockerfile" "$SOURCE"
build ai "MIT AND Apache-2.0" -f "$SOURCE/deploy/ai.Dockerfile" "$SOURCE"
build web MIT --build-arg HOUSEBOOKS_VERSION="$VERSION" "$SOURCE/web"
