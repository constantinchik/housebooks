---
name: docker-tidy
description: "Use when building images, starting test containers or deploying in this repo, to avoid leaving Docker leftovers."
---
# Keep Docker tidy

- Each revision builds three images (about 1.9 GB listed). Test with `scripts/test.sh` and the local dev server; do not deploy each small commit just to look at it. Batch commits, then run `scripts/deploy.sh` once.
- `scripts/deploy.sh` keeps the newest 3 builds of each image and any in use. Do not build `local/finance-*` images another way.
- Tests share one container, `finance-test-pg` (`scripts/test-postgres.sh`). Reuse it. Start any other one-off container with `--rm`, and remove it before you finish.

Clean up only what this repo created. Never remove volumes or run `docker system prune`, `docker image prune -a` or `docker volume prune`: other services share this Docker. For machine-wide cleanup use the `machine-cleanup` skill.
