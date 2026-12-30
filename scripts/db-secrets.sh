#!/usr/bin/env bash
# Create the ledger database passwords (random, mode 600) in FINANCE_DB_SECRETS_DIR when missing.
# Existing files are never changed: Postgres keeps the passwords it was initialized with.
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${FINANCE_ENV_FILE:-$REPO_DIR/deploy/finance.env}"
DIR=$(sed -n 's/^FINANCE_DB_SECRETS_DIR=//p' "$ENV_FILE" | tail -1)
[[ -n "$DIR" ]] || { printf 'Set FINANCE_DB_SECRETS_DIR in %s\n' "$ENV_FILE" >&2; exit 1; }
DIR="${DIR/#\~/$HOME}"
(umask 077; mkdir -p "$DIR")
chmod 700 "$DIR"
for name in owner api web; do
  file="$DIR/$name-password"
  if [[ ! -s "$file" ]]; then
    (umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > "$file")
    printf 'Created %s\n' "$file"
  fi
  chmod 600 "$file"
done
# Encrypts Google tokens and API keys kept in the ledger. Losing it means connecting again; never commit it.
# ai-token lets finance-api talk to finance-ai, api-token finance-web to finance-api (unless FINANCE_API_TOKEN_PATH names a file).
names=(secrets-key ai-token)
grep -q '^FINANCE_API_TOKEN_PATH=.' "$ENV_FILE" || names+=(api-token)
for name in "${names[@]}"; do
  key="$DIR/$name"
  if [[ ! -s "$key" ]]; then
    (umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > "$key")
    printf 'Created %s\n' "$key"
  fi
  chmod 600 "$key"
done
