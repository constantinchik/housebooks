#!/usr/bin/env bash
# Ship this worktree's commits: rebase on dev, check, push dev and deploy. One worktree at a time; the rest wait.
# For the owner's server, where the main checkout stays on dev and holds deploy/finance.env.
# Usage: scripts/ship.sh review   rebase, then print everything a push would publish; read all of it
#        scripts/ship.sh          ship what was reviewed (may wait and build for minutes: run it in the background)
set -euo pipefail
cd "$(dirname "$0")/.."
HERE="$(pwd -P)"
MAIN="$(git worktree list --porcelain | sed -n '1s/^worktree //p')"
GIT_DIR_HERE="$(git rev-parse --absolute-git-dir)"
COMMON="$(cd "$(git rev-parse --git-common-dir)" && pwd -P)"
REVIEWED="$GIT_DIR_HERE/ship-reviewed"
CHECKED="$GIT_DIR_HERE/ship-checked"
HOLDER="$COMMON/ship.holder"
SHIPPED_PATHS=(web finance ai deploy pyproject.toml prompts)

die() { printf 'STOPPED: %s\n' "$*" >&2; exit 1; }
step() { printf '== %s\n' "$*"; }

# What a commit publishes, without the parts a clean rebase changes (hashes, line numbers, dates).
fingerprint() {
  git show --diff-merges=remerge --binary -U0 --no-color --no-ext-diff --format='%an <%ae>%n%cn <%ce>%n%B' "$1" |
    { grep -avE '^(index |@@ )' || true; } | git hash-object --stdin
}
unpushed() { git rev-list --reverse HEAD --not --remotes; }

prepare() {
  local branch
  [[ "$HERE" != "$MAIN" ]] || die 'run this from a worktree, not the main checkout'
  branch="$(git symbolic-ref --quiet --short HEAD)" || die 'no branch is checked out here'
  [[ "$branch" != dev && "$branch" != main ]] || die "work on a branch of its own, not $branch"
  [[ -z "$(git status --porcelain)" ]] || die 'commit or remove what is uncommitted here first'
  [[ "$(git -C "$MAIN" symbolic-ref --quiet --short HEAD)" == dev ]] || die "the main checkout $MAIN is not on dev"
  git fetch --quiet origin
  if ! git merge-base --is-ancestor origin/dev dev; then
    git -C "$MAIN" merge --quiet --ff-only origin/dev || die "dev and origin/dev differ: merge them in $MAIN"
  fi
  git rebase --quiet dev || die 'the rebase on dev has conflicts: fix them, git rebase --continue, then review again'
  local overlap
  overlap="$({ git diff --name-only dev HEAD | sort -u; git -C "$MAIN" status --porcelain --no-renames | cut -c4- | sort -u; } | sort | uniq -d)"
  [[ -z "$overlap" ]] || die "uncommitted edits in $MAIN touch the same files, and dev can't move over them: $(printf '%s' "$overlap" | tr '\n' ' ')"
}

review() {
  local commit
  prepare
  : > "$REVIEWED"
  for commit in $(unpushed); do
    git show --diff-merges=remerge --format=fuller --no-color "$commit"
    fingerprint "$commit" >> "$REVIEWED"
  done
  printf '\n== %s commit(s). Read all of it for personal data, and open new pictures and binary files. Then: scripts/ship.sh\n' \
    "$(wc -l < "$REVIEWED" | tr -d ' ')"
}

require_reviewed() {
  local commit
  for commit in $(unpushed); do
    grep -qxF "$(fingerprint "$commit")" "$REVIEWED" 2>/dev/null \
      || die "not reviewed as it is now: $(git log -1 --format='%h %s' "$commit"). Run scripts/ship.sh review"
  done
}

python_checks() { scripts/test.sh; }
web_checks() {
  local name
  source scripts/test-postgres.sh --name-only
  name="$FINANCE_TEST_PG_NAME-web"
  cd web
  npm run --silent typecheck && npm run --silent lint && FINANCE_TEST_PG_NAME="$name" FINANCE_TEST_PG_PORT='' npm run --silent test
}

checks() {
  local tree logs python web failed=''
  tree="$(git rev-parse 'HEAD^{tree}')"
  if [[ "$(cat "$CHECKED" 2>/dev/null)" == "$tree" ]]; then step 'Checks already passed for these files'; return; fi
  step 'Checks'
  logs="$(mktemp -d "${TMPDIR:-/tmp}/finance-ship.XXXXXXXX")"
  (python_checks) > "$logs/python" 2>&1 & python=$!
  (web_checks) > "$logs/web" 2>&1 & web=$!
  wait "$python" || failed="$failed python"
  wait "$web" || failed="$failed web"
  for name in $failed; do printf -- '-- %s\n' "$name"; tail -n 80 "$logs/$name"; done
  [[ -z "$failed" ]] || die "checks failed:$failed (full output in $logs)"
  rm -rf -- "$logs"
  [[ -z "$(git status --porcelain)" ]] || die 'the checks changed files here'
  printf '%s\n' "$tree" > "$CHECKED"
}

ship() {
  local head running deploy=true
  printf '%s (pid %s, since %s)\n' "$HERE" "$$" "$(date '+%H:%M')" > "$HOLDER"
  trap 'rm -f -- "$HOLDER"' EXIT
  prepare
  require_reviewed
  head="$(git rev-parse HEAD)"
  running="$(docker inspect -f '{{.Config.Image}}' finance-web 2>/dev/null | sed 's/.*://' || true)"
  if [[ -n "$running" ]] && git diff --quiet "$running" "$head" -- "${SHIPPED_PATHS[@]}" 2>/dev/null; then deploy=false; fi
  checks
  if [[ "$deploy" == true ]]; then
    step 'Build'  # before the push, so a build that fails publishes nothing
    FINANCE_ENV_FILE="$MAIN/deploy/finance.env" scripts/deploy.sh --build-only
  fi
  step 'Push'
  git -C "$MAIN" merge --quiet --ff-only "$head" || die "dev could not move to $head: it has new commits, or $MAIN has edits in the same files"
  git -C "$MAIN" push --quiet origin "$head:refs/heads/dev"
  if [[ "$deploy" == true ]]; then
    step 'Deploy'
    [[ "$(git -C "$MAIN" rev-parse HEAD)" == "$head" ]] || die 'pushed, but dev moved before the deploy: run scripts/ship.sh again'
    "$MAIN/scripts/deploy.sh"
    # Every build adds to Docker's cache, which has no limit of its own.
    docker builder prune -af --max-used-space "${FINANCE_BUILD_CACHE:-10GB}" | tail -n 1 || true
  else
    step 'Nothing to deploy: the running version has the same app files'
  fi
  scripts/worktree.sh slim
  step "Shipped $(git log -1 --format='%h %s' "$head")"
}

main() {
  case "${1:-}" in
    review) review ;;
    '')
      if [[ "${SHIP_LOCKED:-}" != 1 ]]; then
        [[ ! -s "$HOLDER" ]] || printf 'Waiting for %s\n' "$(cat "$HOLDER")"
        # The system drops this lock when the process ends, however it ends.
        export SHIP_LOCKED=1
        if command -v flock >/dev/null; then exec flock "$COMMON/ship.lock" "$HERE/scripts/ship.sh"
        else exec lockf -k "$COMMON/ship.lock" "$HERE/scripts/ship.sh"; fi
      fi
      ship ;;
    *) sed -n '2,5s/^# //p' "$0" >&2; exit 2 ;;
  esac
}
main "$@"; exit
