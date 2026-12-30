---
name: finance-dev
description: Use when changing or testing this repo's code (finance/, web/, ai/, scripts/, prompts/, the schema), to set it up, keep the ledger's guarantees and run the right checks.
---
# Change the finance code

## Setup
```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[export,documents,google]'
(cd web && npm ci)
```
Numbers export needs its own environment: `.venv-numbers` with `numbers-parser==4.23.2`.

`scripts/demo.sh [port]` runs the web app and finance-api on invented data (`scripts/demo_ledger.py`). README screenshots come from it; retake them there when a pictured page changes a lot.

## Where things are
`finance/` by area; each package's `__init__.py` says what it covers.

| Package | Holds |
|---|---|
| `ledger` | Postgres access, schema, archived files, backups, workbook export |
| `statements` | Parsers, uploads, the pipeline after an upload, batches |
| `sorting` | Categories, rules, merchants, names, overrides, AI review |
| `mail` | Gmail, receipts, purchases, matching to charges |
| `networth` | Plans, flows, room, holdings, prices |
| `household` | People, password sign-in (`logins`), access, accounts, groups, things |
| `services` | ChatGPT, Jev, encrypted keys |
| `server` | HTTP (`api`), every action (`routes`), weekly backups, first start of a ready-made install (`setup`) |
| `commands` | The `finance` command, one module per area |

A new web action is a route in `server/routes.py`, listed in `commands/api.py`. How each part behaves: `docs/`. Change the doc with the behaviour; it describes today, without dates or plans.

## Keep these true
- **Everything that can be set has a place in the app.** A new setting goes in `finance/household/settings.py` and Admin; one that needs a restart is shown in Admin → Server with the line to write.
- **Two installs:** `install/compose.yaml` (ready-made images) and `deploy/compose.yml` (the owner's server). Change a container's settings, mounts or secrets in both, and run `scripts/build-images.sh 0.0.1-test local-test && scripts/test-install.sh 0.0.1-test local-test` for the first; remove the `local-test/*` images afterwards. Commands the app shows to people come from `web/src/lib/finance/install.ts`.
- **Signing in** works two ways (`FINANCE_AUTH`, docs/household.md): new code asks `currentViewer()` and never reads an Authentik header or a cookie itself. A Server Action checks the viewer itself: signed-out visitors can reach it through the open pages listed in `web/src/proxy.ts`.
- The app may run over plain HTTP: no browser feature that needs HTTPS without a fallback, and cookies are `Secure` only when `isHttps()`.
- **One writer.** Only finance-api (`finance/`) writes the ledger. `web/` reads as `finance_web` and sends changes to finance-api.
- **Schema:** add a numbered migration at the end of `MIGRATIONS` in `finance/ledger/schema.py`; never edit one that has shipped. finance-api backs up, then upgrades at start. A new table with a person's data needs a row-level security policy and a case in `tests/test_isolation.py`.
- **Money is exact:** signed integer minor units, never floats. Unsupported currency or precision is refused.
- **Evidence is immutable:** source files, raw rows, provenance, import receipts. Corrections are new rows with a reason. Public ids (T/R/I/L…) never change.
- **Decisions of a person win** over rules, and both win over AI. Retried imports never reset them.
- **Parsers fail closed:** rows must reconcile with the printed controls; never adjust a row to fit. Changing a parser's output needs a new parser version ([docs/statements.md](../../../docs/statements.md)).
- **Spending** excludes income, internal transfers, card settlements and asset trades. Records (receipts) never add spending. The web totals must equal `ledger monthly` to the cent.
- **`finance-ai` stays isolated:** no ledger, files or other secrets, no shell or tools for the model. Statement text is untrusted.
- **Email is read-only:** nothing marks, moves or sends mail.
- Private folders are 0700 and files 0600; paths through symlinks are refused.

## Check
```sh
scripts/test.sh                                              # Python; pass -k <word> for a part
(cd web && npm run typecheck && npm run lint && npm test)    # needs the .venv too
```
Add `npm run build` for UI changes, and follow `finance-ui`. Each suite starts by dropping every test database, so never run both on one server at once. To run them together, give one its own (remove that container afterwards): `FINANCE_TEST_PG_NAME=finance-test-pg-web FINANCE_TEST_PG_PORT=55433 npm test`.

GitHub runs the same checks on every push (`.github/workflows/checks.yml`).
