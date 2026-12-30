#!/usr/bin/env bash
# Python tests against a throwaway Postgres: tmpfs data, fsync off, started once and reused.
# Usage: scripts/test.sh [unittest args, e.g. -k wealth]
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR"
source scripts/test-postgres.sh
PYTHONPATH="$REPO_DIR" .venv/bin/python tests/pgsetup.py
PYTHONPATH="$REPO_DIR" exec .venv/bin/python tests/run.py "$@"
