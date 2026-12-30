# Imports, corrections and exports

Commands below run as `scripts/finance AREA …`; the container already knows the database, so give `--db` without a value where a script asks for it. Files must be inside the private folder.

## How transactions are sorted
`ledger categorize` (dry run; `--apply` writes, and refuses if rows changed since the plan) decides every row without a human decision, in this order:

1. **Rules.** `merchant` (by merchant key) or `pattern` (regex on the description, case ignored), optional `account`, a `kind` (default `spending`), a `category`, a `reason`. First match wins, so rules for one account (card payments, own transfers) go first.
2. **Same merchant.** The key drops store numbers, codes and places. A row inherits the category when all sorted rows of that merchant agree.
3. **Refunds** follow their purchase: same account, exact opposite amount, within 45 days.
4. **Jev**, only with `--live` and the owner's approval, once per merchant. E-transfers to people are never sent.

The rest stays `needs_review`; `--report FILE` writes the whole plan. A payback can be a rule that puts the incoming transfer in the category it offsets.

`ledger repair-descriptions` rereads archived statements after a parser fix and changes descriptions only.

## Statement batches
`import --plan manifest.json --config config.json --output plan.json`, check every document's controls and counts, then `--apply plan.json --config config.json --output report.json` (always a new report name). Formats: `docs/statements.md`. An overlap that isn't exact stops for a person; don't force it. Importing a file again changes nothing.

`source-register` only archives a file, and `attach-statement` ties one to transactions already in the ledger; it adds none.

## Corrections and receipts
```sh
scripts/finance ledger correct transactions T0001 accepted_category --value-json '"Food & Drink"' --reason '…'
scripts/finance ledger correct records R0001 purpose --value-json '"…"' --reason '…'
scripts/finance ledger correct links L0001 status --value-json '"confirmed"' --reason '…'   # or rejected
scripts/finance ledger link      # propose matches again after correcting facts
```
- One receipt may confirm several split charges. `link` reports new rows only: 0 can still mean statuses were refreshed. Human decisions stay.
- Item categories are Clothing, Technology, Home, Other or blank, apart from budget categories.

## Backup and export
- `ledger backup` makes a checked zip. Never copy database files. Restoring: `docs/deployment.md`.
- `ledger export-json --output FILE` and `workbook --db --output-dir DIR [--numbers-python /opt/numbers/bin/python --numbers-path FILE]` are snapshots: edits in them are never read back. `--numbers-path` replaces that file, so pass the old one as `--existing` to keep a copy.
