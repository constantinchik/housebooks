---
name: finance-dev
description: Use when changing or testing this repo's code (finance/, web/, ai/, scripts/, prompts/, the schema), or when committing, pushing or opening a pull request here, to set it up, keep the ledger's guarantees, run the right checks and publish nothing personal.
---
# Change the finance code

## Start (the owner's agents)
Change code in your own worktree, never in the main checkout: it stays on `main` and is what gets deployed. `git rev-parse --git-dir` ending in `.git/worktrees/…` means you are in one. Otherwise, before the first edit, move with `t3_worktree_handoff` (`baseRef: origin/main`, and a `continuationPrompt`), or run `git worktree add -b <branch> <folder> origin/main` and then `scripts/worktree.sh setup` there. Questions and ledger work need no worktree.

- `setup` copies `.venv` and `web/node_modules` from the main checkout; on macOS the copy takes almost no space. If your change touches dependencies, run the installs below in your worktree.
- Each worktree has its own test database. `scripts/demo.sh <port>` needs a port nobody uses.
- `scripts/finance` reaches the same live ledger from any worktree.
- Don't ask other agents who edits what. Overlaps show up in the rebase when you ship.

When the thread is settled, `scripts/worktree.sh clean` removes the worktree if all of it is in `main`, and otherwise keeps it and says why.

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
- **Schema:** add a numbered migration at the end of `MIGRATIONS` in `finance/ledger/schema.py`; never edit one that has shipped. If another branch took your number first, take the next one. finance-api backs up, then upgrades at start. A new table with a person's data needs a row-level security policy and a case in `tests/test_isolation.py`.
- **Money is exact:** signed integer minor units, never floats. Unsupported currency or precision is refused.
- **No currency is assumed:** an amount is in its account's currency, and totals are converted to the household's main one (`currencies.household(db.connection)`, in the web `homeCurrency()`). Without a rate it is left out and said so, never guessed. Only Canadian things (contribution room, the built-in PDF layouts) may say CAD.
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
Add `npm run build` for UI changes, and follow `finance-ui`. Each suite starts by dropping every test database, so never run both on one server at once. To run them together, give one its own (remove that container afterwards): `FINANCE_TEST_PG_NAME=finance-test-pg-web npm test`. Worktrees never share one. Before shipping, run the parts you touched: `ship.sh` runs everything.

GitHub runs the same checks on every pull request and on `main` (`.github/workflows/checks.yml`).

## Ship
The repository is public: a pushed commit can be read by anyone, and stays readable after a later commit or a force-push removes it. `main` is the only lasting branch: it changes through pull requests, and the owner's server runs it. Releases are version tags.

**Contributors** (anyone but the owner, and their agents): work on a branch in your own fork, started from `main`, and open the pull request into `main`, as in [CONTRIBUTING.md](../../../CONTRIBUTING.md). Steps 2 and 3 hold for your branch too.

**The owner and the owner's agents:**

1. Commit on your worktree's branch. Write the pull request in a file outside the repo: title on the first line, then what changed and how it was checked.
2. **Read everything that would be published:** `scripts/ship.sh review <file>` rebases on `main` and prints each unpushed commit, not only the end result, then the branch name and the pull request.
   Look for names, employers, places, trips, purchases, real amounts and dates, account ids, emails, private hosts and paths, secrets; also in commit messages, author lines, file names. Open every new or changed picture and binary file. The branch name stays in the merge commit: if it says too much, `git branch -m` a neutral one.
3. A finding is fixed in the commit that added it, by rewriting the unpushed commits; a later commit that removes it still publishes it. If you are unsure about something, don't push: ask the person you work for. If it was already pushed, tell them at once.
4. `scripts/ship.sh`, in the background: it waits its turn, rebases, runs all checks, builds, opens the pull request, merges it and deploys. Nobody has to say "merge" first. It stops before the push if a commit differs from what you reviewed (someone shipped first and you resolved a conflict, or you changed something): review again, then rerun it. Rerunning is always safe.
5. Add screenshots you already have to the merged pull request (`gh pr edit <number> --attach`), of invented data only.

A contributor's pull request is merged when the owner decides; review it for personal data as well. Use a merge commit. To deploy it, run `scripts/ship.sh` from a worktree with no commits of its own.
