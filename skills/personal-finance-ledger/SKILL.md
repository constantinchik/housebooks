---
name: personal-finance-ledger
description: Use when reading or changing the owner's private finance ledger on the home server (transactions, categories, groups, statements and exports, net worth, contribution room, contributions, hand-entered values, next actions, prices).
---

# Personal finance ledger

The ledger is private: LAN/VPN web app plus CLI on the home server only. No MCP or public route; never send ledger data to outside services.

## Rules
- A receipt is evidence of a purchase, not a second expense. Match it to the ledger before recording spending. If the match is uncertain, flag it for review instead of creating a duplicate. Preserve manual overrides and source provenance during reconciliation.
- Run everything from this repository as `scripts/finance AREA …` (areas: ledger, networth, import, uploads, workbook, api; the examples below leave out `scripts/finance`). It executes inside the `finance-api` container, the only writer, against the `finance-db` Postgres ledger. Never connect to the database directly.
- Writes are audited. Pass a real reason, and `--actor <your name>` where offered. Never edit SQL directly.
- Dry run first: commands that change many rows default to a plan; add `--apply` only after you've checked the plan.
- Amounts: CLI `--amount` takes dollars ("1234.56"); JSON routes take integer cents (`amount_minor`).
- People: P0001 is the owner; family members are P0002… (`networth people`). Everything is per person (`--person` / `person_id`); never mix people's data. Adding someone or granting access between people is the owner's decision (docs/deployment.md, "Add a family member").
- Money decisions (what to buy, how much to contribute) are the owner's. Present numbers; don't act on accounts outside the ledger.

## Read
| Need | Command |
|---|---|
| Ledger health, counts | `scripts/finance ledger status` |
| Monthly spending | `scripts/finance ledger monthly` |
| Contribution room (TFSA/FHSA/RRSP, match) | `scripts/finance networth room` |
| Everything entered for net worth | `scripts/finance networth show` |
| Any web read/write route | `scripts/finance api --list` |

The Net Worth totals themselves (live prices × confirmed quantities) are computed by the web page. For a figure, combine `show`, `room` and the quotes in `show`.

## Change
- **Category/type of transactions** (same as the web): `scripts/finance api /transactions/override '{"id":"T0123","scope":"transaction|merchant|merchant_rule","category":"Food & Drink","reason":"…"}'`. Undo: `/transactions/clear`.
- **Categories** (schema 30): one list for the household, kept in the ledger. Commands take a category's name or its id (`C0002`) and print names; stored rows and JSON routes answer with ids. Admins edit it in the web (Admin → Categories) or with `api /categories/save '{"id":"C0002","name":"Eating"}'` (no `id` adds one: `name`, `meaning`, `icon`, `color` 1-13) and `/categories/move`. Removing (`/categories/removal` previews, then `/categories/remove`) unsorts or moves its transactions and rules for everyone, so only when the owner asks; `/categories/restore` undoes it.
- **Groups:** `api /groups/create|update|archive|add|remove`. `ledger groups` lists the open ones with dates. **Photo of the place** (schema 28; shown on the Groups page, also set in the web Edit dialog): `ledger group-photo G0001 --image <file under the private folder> --root "$FINANCE_PRIVATE_DIR" --source-url <page>` (192x128, up to 100 KB). Trips made from bookings get one by themselves from `PlacePhotos/` in the private folder (`index.json` maps a place to its pictures; format in `finance/mail/place_photos.py`); add a picture there for a new destination, or it shows its emoji. Destinations are ledger data: don't look up a single trip's place on an outside service.
- **Things** (Inventory, schema 32): archive one that was sold or broke with `api /inventory/archive '{"id":"I0001","reason":"sold","ended_on":"2030-01-31","sold_minor":5000}'` (`broken` counts as 0); `/inventory/restore` undoes it. The item's page spreads its price, less the sale, over the days it was owned.
- **New statements:** `docs/statements.md`, "Batches from the command line": plan, then apply, then `ledger categorize` (dry run; uses the person's rules in the ledger on their own accounts, `--person P0001` by default). Ask the owner about unknown merchants and save each answer as a rule (web: transaction Edit → merchant rule; Settings → Rules lists and removes them). Rules live in the ledger per person (schema 16): `ledger rules-export` prints them, `rules-import <file>` replaces them; the old known-transactions.json is no longer read or written. Never call Jev (`--live`) without the owner's approval.
- **Uploaded statements:** the app reads, sorts and asks about them by itself (`finance/statements/pipeline.py`, ChatGPT under Admin → Connections). Don't do that work for it. `scripts/finance uploads waiting` lists PDFs still unread for people with AI parsing on; only if the owner asks, read one by hand and submit it with `uploads propose <id> <file>` (format in `--help`; refused unless it adds up; never adjust a row to fit). The person always confirms in the app. Statements imported with `import` don't show on the Uploads page until `uploads backfill` (dry run, then `--apply`) adds an upload for each file that has none; it never changes transactions.
- **Shakepay full-history exports:** `scripts/finance ledger import-shakepay-export --cash <cash_transactions_summary.csv> --crypto <crypto_transactions_summary.csv> --archive-root ~/Projects/personal-finance` (dry run, then `--apply`). Rows that a statement already covers are skipped. The rest show as "Export · no statement" until a statement confirms them; the statement then attaches to those rows instead of duplicating them.
- **CRA room** (after each tax assessment): `networth room-add TFSA|FHSA|RRSP --year 2027 --as-of 2027-01-01 --amount 7500 --note "CRA My Account"`. RRSP figures from CRA exclude contributions after the first 60 days of the year; the room calculator subtracts later ones itself.
- **Contributions/withdrawals** (pending until a statement): `networth flow-add <tfsa-account> --date 2027-03-15 --amount 1400 --from-account <chequing-account>`. Remove with `flow-remove F0042`. Group RRSP paydays: `flows-import <csv>`, with payer `member` or `employer` per row.
- **Cash on hand** (schema 13: an account per person and currency, with dated balances): `networth cash-set CAD|USD 250.00 --as-of YYYY-MM-DD`. Any other cash account without statements: `networth balance-set <account> 1234.56 --as-of YYYY-MM-DD [--currency USD]`. The latest balance counts on Net Worth; earlier ones are history. In the web app cash on hand is an account like any other (Settings → Accounts → Add account → Cash on hand; balance via Update balance on its page); Settings → Net Worth no longer edits it.
- **Hand-entered values:** `networth manual-set emergency_target '{"amount_minor":"500"}' --as-of YYYY-MM-DD`.
- **Private holdings** (schema 15: any number per person, e.g. employer RSUs or private shares; vested value counts in Net Worth, USD converts at the live rate): `networth holding-set --name "…" [--issuer …] [--held-at …] [--currency CAD|USD] [--liquid yes|no] --vested 1200 --unvested 800 --tax-at-vest 50 --as-of YYYY-MM-DD [--next-event "tender ~Mar"]`; change one with `--id H0001` and only the fields to change; `holding-archive H0001` (`--restore` undoes). The web edits them in Settings → Private holdings.
- **Next actions:** `networth action-add "Title" --date YYYY-MM-DD [--label "~Feb–Mar"] [--done]`. Edit with `action-set A0012 --state done|open|removed`. Items stay open past their date until marked done.
- **Personal settings** (per person, stored in the ledger, never in code): `networth settings-set --timezone America/Vancouver --employer "…" --plan-name "…" --equity-target 25`; an empty value clears one. What an account holds: `networth holding-name <account> "Fund name"`. Never put personal names, employers, funds or places into the repo.
- **Credit limits** (dated, audited; drive the utilization chart on /statements and the Accounts page): `networth credit-limit <account> 2500 --from 2030-01-01`; `--remove --from <date>` deletes that entry. Each limit applies from its date on; earlier months use the first one. Cards whose statements print no balance (CSV downloads) get a running-total balance when their statements cover the whole history.
- **Account numbers** (last four digits, shown on Accounts): kept from uploads; `scripts/finance ledger learn-account-numbers` reads them off all imported PDFs, with the month each was last seen; the newest shows and replaced ones appear on hover (dry run, then `--apply`).
- **Settled statement months** (a month expected to have a statement but without one stops counting as missing; audited): `networth statement-waive <account> 2026-11 --reason no_activity|unavailable|other [--note "…"]`; `--remove` un-settles. Refused when that month already has a statement. Ask the owner before settling: only they know whether a statement existed.
- **Transaction names** (schema 11): the statement text is never edited. The web Edit dialog (or `POST /transactions/rename` with `scope` transaction|merchant|merchant_rule) names one row, every row of its merchant, or the merchant itself so future imports show the name too; an empty name removes it. A row's own name wins over its merchant's; every rename is logged in `name_events`.
- **Automatic names** (schema 26): the app names new merchants itself; a person's own name always wins. `ledger auto-names` lists them (`sure: false` = only tidied). Correct with `auto-names --set '{"MERCHANT KEY":"Name"}' --reason "…"` (`-` reads the JSON from stdin; null shows the statement text; corrections are never overwritten). After changing `prompts/statement_names.md`, `auto-names --redo [KEY…]` has the AI make them again.
- **Ask the AI about one transaction** (schema 27): `api /transactions/review '{"id":"T0123"}'` queues it; the answer, with reasons, shows on the transaction's page. Automatic values change, decided ones only get a suggestion.
- **Brand logos** (schema 29, whole household, admin only; web: Admin → Brands): `api /brands/save '{"id":"corner-cafe","name":"Corner Cafe","match":["corner cafe"],"color":"#aa0011"}'` changes a built-in brand or adds one (`match`: starts with; `"\"metro\""` whole name; `*esso` anywhere; null = default; `hidden` true turns it off; `data_base64` a logo up to 100 KB). `/brands/reset` undoes.
- **Account settings** (schema 17; name, type, logo/card images, colour, order, sign-in link, statement schedule, archived): edited in Settings → Accounts (also adds accounts, owned by whoever adds them). The old `accounts.json` is no longer read (`ledger accounts-import-config <file>` loaded it once).
- **Account plans** (new account from the CLI): `networth account-add <id> --institution … --name … --plan TFSA|FHSA|RRSP|GROUP_RRSP|NONREG|CASH|CASH_ON_HAND|CRYPTO|CARD|PREPAID_CARD`. `CARD` is a credit card (limits, utilization); `PREPAID_CARD` has neither (schema 19); the web edit form switches a card between the two. `CASH` is a bank account (statements expected); `CASH_ON_HAND` is physical cash (hand-entered balances only, never statements; schema 18).
- **Prices:** the quote job refreshes every 5 minutes; `networth quotes-refresh` forces it (public tickers only).

## Done when
- The command printed JSON without an error, and `ledger status` still shows `integrity_check: ok`.
- The change shows on the web page (`/net-worth`, `/transactions`, `/statements`) or in `networth show`.

Reference: [references/data-operations.md](references/data-operations.md) (sorting order, statement batches, corrections, receipt links, backup, Numbers export: read it before any of these), `docs/net-worth.md` (rules), `docs/deployment.md` (containers, backups).
