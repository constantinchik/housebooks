---
name: docker-tidy
description: "Use when building images, starting test containers or deploying in this repo, to avoid leaving Docker leftovers."
---
# Keep Docker tidy

- Each revision builds three images (about 1.9 GB listed). Test with `scripts/test.sh` and the local dev server; do not deploy just to look at a change. Finish it, then `scripts/ship.sh` deploys once (finance-dev, "Ship").
- `scripts/deploy.sh` keeps the newest 3 builds of each image and any in use. Do not build `local/finance-*` images another way.
- `scripts/ship.sh` also trims Docker's build cache to 10 GB (`FINANCE_BUILD_CACHE`), oldest first. The cache is shared, so another project's next build may be slower; nothing is lost.
- Tests reuse one container per checkout: `finance-test-pg`, or `finance-test-pg-<worktree>` in a worktree, which `ship.sh` and `worktree.sh clean` remove. Start any other one-off container with `--rm`, and remove it before you finish.

Clean up only what this repo created. Never remove volumes or run `docker system prune`, `docker image prune -a` or `docker volume prune`: other services share this Docker. For machine-wide cleanup use the `machine-cleanup` skill.
