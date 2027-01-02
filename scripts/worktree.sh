#!/usr/bin/env bash
# Prepare or remove a linked git worktree, so several changes can be made at once without sharing a folder.
# Usage: scripts/worktree.sh setup   copy .venv and node_modules from the main checkout, start from dev
#        scripts/worktree.sh slim    remove its test databases and the web build
#        scripts/worktree.sh clean   slim, then remove the worktree and branch once all of it is in dev
set -euo pipefail
cd "$(dirname "$0")/.."
HERE="$(pwd -P)"
MAIN="$(git worktree list --porcelain | sed -n '1s/^worktree //p')"
[[ "$(git rev-parse --absolute-git-dir)" != "$(cd "$(git rev-parse --git-common-dir)" && pwd -P)" ]] \
  || { printf 'This is the main checkout, not a worktree\n' >&2; exit 1; }

# Copy-on-write where the disk supports it (APFS, Btrfs, XFS): the copy takes space only for what changes.
clone() {
  if [[ -e "$2" || ! -d "$1" ]]; then return 0; fi
  if [[ "$(uname)" == Darwin ]]; then cp -cR "$1" "$2" 2>/dev/null || { rm -rf -- "$2"; cp -R "$1" "$2"; }
  else cp -a --reflink=auto "$1" "$2"; fi
}

setup() {
  local venv
  clone "$MAIN/web/node_modules" web/node_modules
  for venv in .venv .venv-numbers; do
    [[ ! -e "$venv" ]] || continue
    clone "$MAIN/$venv" "$venv"
    [[ -d "$venv" ]] || continue
    # Commands and the editable install name their folder: without this, pip here would change the main checkout.
    { grep -rIlF "$MAIN" "$venv"/bin "$venv"/pyvenv.cfg "$venv"/lib/python*/site-packages/__editable__* \
        "$venv"/lib/python*/site-packages/*.dist-info/direct_url.json 2>/dev/null || true; } |
      while IFS= read -r file; do
        [[ -L "$file" ]] || FROM="$MAIN" TO="$HERE" perl -pi -e 's/\Q$ENV{FROM}\E/$ENV{TO}/g' "$file"
      done
  done
  if git show-ref --verify --quiet refs/heads/dev && [[ -z "$(git status --porcelain)" ]]; then git rebase --quiet dev; fi
  printf 'Ready: %s\n' "$HERE"
}

slim() {
  local name
  name="$(FINANCE_TEST_PG_NAME='' bash -c 'source scripts/test-postgres.sh --name-only; printf %s "$FINANCE_TEST_PG_NAME"')"
  docker rm -f "$name" "$name-web" >/dev/null 2>&1 || true
  rm -rf -- web/.next
}

clean() {
  local branch
  slim
  branch="$(git symbolic-ref --quiet --short HEAD || true)"
  if [[ -n "$(git status --porcelain)" ]]; then
    printf 'Kept %s: uncommitted changes\n' "$HERE" >&2; git status --short >&2; exit 1
  fi
  if ! git merge-base --is-ancestor HEAD dev; then
    printf 'Kept %s: not in dev yet\n' "$HERE" >&2; git log --oneline dev..HEAD >&2; exit 1
  fi
  cd "$MAIN"
  git worktree remove "$HERE"
  case "$branch" in ''|dev|main) ;; *) git branch --quiet -D "$branch" ;; esac  # -D: the check above is the real one
  printf 'Removed %s\n' "$HERE"
}

case "${1:-}" in
  setup|slim|clean) "$1"; exit ;;
  *) sed -n '2,5s/^# //p' "$0" >&2; exit 2 ;;
esac
