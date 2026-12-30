# Housebooks web app

Private React dashboard over the Postgres ledger: monthly spending (newest first), a
per-month category breakdown, and the transactions behind each category. It reads the
database at `FINANCE_DATABASE_URL` (password from `FINANCE_DATABASE_PASSWORD_FILE`) as the
read-only `finance_web` role, one read-only snapshot per page; Python (`finance-api`) stays
the only writer. Totals use the same rules as
`finance ledger monthly` and are tested against it to the cent.

Production runs in Docker (`finance-web`); see [../docs/deployment.md](../docs/deployment.md).
Every request must come from someone signed in, with a password or through Authentik
(`src/proxy.ts`, `src/lib/finance/auth.ts`); configuration fails closed.

## Run

Requires Node 22 and a ledger database (`FINANCE_DATABASE_URL`).

```sh
cd web
npm ci
../scripts/demo.sh                                                  # with invented data, nothing else to set up
FINANCE_DATABASE_URL=postgresql://… npm run dev                     # http://127.0.0.1:4310, auth off (FINANCE_AUTH=off, dev only)
../scripts/deploy.sh            # production container from committed HEAD
```

## Check

```sh
npm run typecheck && npm run lint && npm test
FINANCE_LIVE_CHECK=1 FINANCE_DATABASE_URL=… npm test   # also compares a live ledger with `finance ledger monthly`
```

Tests run against the throwaway test Postgres that `../scripts/test-postgres.sh` starts (Docker,
tmpfs, reused between runs; `tests/global-setup.ts`). They build synthetic ledgers with the
repository's own `LedgerDB` (`tests/fixtures/make_ledger.py`) and call
`finance ledger monthly` for expected values, so the Python environment from the root README is
required.

## Notes

- Chart colours (`src/styles/finance.css`) were validated for both themes with the dataviz
  palette checker. The overview stacks the seven largest categories plus "Other"; a category
  keeps its colour everywhere.
- The newest month is marked partial when the ledger's latest transaction is before the month's
  end; it is excluded from the average and shows no month-over-month change.
- Pages are dynamic and sent with `Cache-Control: private, no-store` and `X-Robots-Tag: noindex`.
