#!/usr/bin/env bash
# Ship this worktree's branch: rebase on main, check, merge it through a pull request and deploy. One at a time; the rest wait.
# For the owner's server, where the main checkout stays on main and holds deploy/finance.env.
# Usage: scripts/ship.sh review [FILE]   rebase, then print everything that would be published; read all of it.
#                                        FILE is the pull request: title on the first line, description below
#        scripts/ship.sh                 ship what was reviewed (may wait and build for minutes: run it in the background)
set -euo pipefail
cd "$(dirname "$0")/.."
HERE="$(pwd -P)"
MAIN="$(git worktree list --porcelain | sed -n '1s/^worktree //p')"
GIT_DIR_HERE="$(git rev-parse --absolute-git-dir)"
COMMON="$(cd "$(git rev-parse --git-common-dir)" && pwd -P)"
REVIEWED="$GIT_DIR_HERE/ship-reviewed"
CHECKED="$GIT_DIR_HERE/ship-checked"
PR_TEXT="$GIT_DIR_HERE/ship-pull-request"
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
  [[ "$branch" != main ]] || die "work on a branch of its own, not $branch"
  [[ -z "$(git status --porcelain)" ]] || die 'commit or remove what is uncommitted here first'
  [[ "$(git -C "$MAIN" symbolic-ref --quiet --short HEAD)" == main ]] || die "the main checkout $MAIN is not on main"
  git fetch --quiet origin
  git merge-base --is-ancestor main origin/main || die "main has commits that are not on GitHub: move them to a branch"
  git rebase --quiet origin/main || die 'the rebase on main has conflicts: fix them, git rebase --continue, then review again'
  local overlap
  overlap="$({ git diff --name-only main HEAD | sort -u; git -C "$MAIN" status --porcelain --no-renames | cut -c4- | sort -u; } | sort | uniq -d)"
  [[ -z "$overlap" ]] || die "uncommitted edits in $MAIN touch the same files, and main can't move over them: $(printf '%s' "$overlap" | tr '\n' ' ')"
}

review() {
  local commit
  if [[ -n "${1:-}" ]]; then
    [[ -n "$(head -n 1 "$1")" ]] || die "the first line of $1 must be the pull request's title"
    cp "$1" "$PR_TEXT"
  fi
  prepare
  : > "$REVIEWED"
  for commit in $(unpushed); do
    git show --diff-merges=remerge --format=fuller --no-color "$commit"
    fingerprint "$commit" >> "$REVIEWED"
  done
  printf '\n== Branch name, also public: %s\n== Pull request:\n' "$(git symbolic-ref --short HEAD)"
  cat "$PR_TEXT" 2>/dev/null || printf '(none yet: scripts/ship.sh review FILE)\n'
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

# Push the branch and merge it into main through a pull request, the only way GitHub lets main change.
publish() {
  local head="$1" branch number try
  branch="$(git symbolic-ref --short HEAD)"
  git fetch --quiet origin
  git merge-base --is-ancestor origin/main "$head" || die 'main moved during the checks: run scripts/ship.sh again'
  step 'Pull request'
  git push --quiet --force-with-lease origin "$head:refs/heads/$branch"
  number="$(gh pr list --head "$branch" --base main --state open --json number --jq '.[0].number // empty')"
  if [[ -n "$number" ]]; then
    tail -n +2 "$PR_TEXT" | gh pr edit "$number" --title "$(head -n 1 "$PR_TEXT")" --body-file - >/dev/null
  else
    number="$(tail -n +2 "$PR_TEXT" | gh pr create --base main --head "$branch" --title "$(head -n 1 "$PR_TEXT")" --body-file -)"
    number="${number##*/}"
  fi
  # GitHub needs a moment to work out whether a new pull request can be merged.
  for try in 1 2 3 4 5; do
    if gh pr merge "$number" --merge --match-head-commit "$head"; then break; fi
    [[ "$try" != 5 ]] || die "pull request $number is open but could not be merged; nothing was deployed"
    sleep 4
  done
  rm -f -- "$PR_TEXT"
  git push --quiet origin --delete "$branch" || true
  git fetch --quiet origin
  step "Merged $(gh pr view "$number" --json url --jq .url)"
}

# The merge has the files that were just built: give those images its name instead of building them again.
rename_images() {
  local image
  git diff --quiet "$1" "$2" || return 0
  for image in api ai web; do
    docker tag "local/finance-$image:$1" "local/finance-$image:$2"
    docker image rm "local/finance-$image:$1" >/dev/null
  done
}

ship() {
  local head merged running deploy=true new=true
  printf '%s (pid %s, since %s)\n' "$HERE" "$$" "$(date '+%H:%M')" > "$HOLDER"
  trap 'rm -f -- "$HOLDER"' EXIT
  prepare
  require_reviewed
  head="$(git rev-parse HEAD)"
  # Nothing new here: still deploys what is on main, such as a contributor's change or after a deploy that failed.
  [[ "$head" != "$(git rev-parse origin/main)" ]] || new=false
  [[ "$new" == false || -s "$PR_TEXT" ]] || die 'no pull request text: run scripts/ship.sh review FILE'
  running="$(docker inspect -f '{{.Config.Image}}' finance-web 2>/dev/null | sed 's/.*://' || true)"
  if [[ -n "$running" ]] && git diff --quiet "$running" "$head" -- "${SHIPPED_PATHS[@]}" 2>/dev/null; then deploy=false; fi
  checks
  if [[ "$deploy" == true ]]; then
    step 'Build'  # before the merge, so a build that fails publishes nothing
    FINANCE_ENV_FILE="$MAIN/deploy/finance.env" scripts/deploy.sh --build-only
  fi
  [[ "$new" == false ]] || publish "$head"
  merged="$(git rev-parse origin/main)"
  git -C "$MAIN" merge --quiet --ff-only "$merged" || die "merged, not deployed: $MAIN has edits in the same files. Fix that and rerun"
  if [[ "$deploy" == true ]]; then
    step 'Deploy'
    [[ "$(git -C "$MAIN" rev-parse HEAD)" == "$merged" ]] || die 'merged, but main moved before the deploy: run scripts/ship.sh again'
    [[ "$merged" == "$head" ]] || rename_images "$head" "$merged"
    "$MAIN/scripts/deploy.sh"
    # Every build adds to Docker's cache, which has no limit of its own.
    docker builder prune -af --max-used-space "${FINANCE_BUILD_CACHE:-10GB}" | tail -n 1 || true
  else
    step 'Nothing to deploy: the running version has the same app files'
  fi
  scripts/worktree.sh slim
  step "Shipped $(git log -1 --format='%h %s' "$merged")"
}

main() {
  case "${1:-}" in
    review) review "${2:-}" ;;
    '')
      if [[ "${SHIP_LOCKED:-}" != 1 ]]; then
        [[ ! -s "$HOLDER" ]] || printf 'Waiting for %s\n' "$(cat "$HOLDER")"
        # The system drops this lock when the process ends, however it ends.
        export SHIP_LOCKED=1
        if command -v flock >/dev/null; then exec flock "$COMMON/ship.lock" "$HERE/scripts/ship.sh"
        else exec lockf -k "$COMMON/ship.lock" "$HERE/scripts/ship.sh"; fi
      fi
      ship ;;
    *) sed -n '2,7s/^# //p' "$0" >&2; exit 2 ;;
  esac
}
main "$@"; exit
