# Statements

## After an upload
`finance/statements/pipeline.py`, one background worker:

1. **Read:** any bank's PDF can be read by the AI (`reader.py`), from the text or from page pictures of a scan. It costs one to four questions to the ChatGPT plan per statement. Files a built-in parser understands completely skip it, which is faster and free; a parser that stumbles on a new layout gives way to the AI by itself. Long account and card numbers are masked in the text first. Reading a file again drops the AI's version once a built-in parser can read the file completely.
2. **Find the account** (`identify.py`), strongest first: the last four digits, a balance that runs on from the neighbouring statement, the account's usual columns, the only account of that kind at that bank. Anything contradictory asks.
3. **Check:** the rows must add up to the printed balances, for money and for every coin. What is wrong goes back to the AI with the exact gap and, where running balances are printed, the row it starts at, up to four readings in all; nothing is adjusted to fit. A statement that prints no balance has to read the same twice, and the page says to compare it with the file. If it still doesn't add up, or only the person can know, the page asks, and the answer goes into the next reading (`/uploads/tell`).
4. **Sort:** rules, merchants seen before, Jev, then the AI. The rest becomes questions, one per merchant.
5. **The person confirms.** Only then is anything imported.

Without AI the same questions are asked, without guesses.

## Correcting an import
**Correct** on a recent upload asks what is wrong, in the person's own words (`corrections.py`). The AI gets that with the statement's transactions, and the file again when rows may be wrong.

- **How rows are sorted and named** changes at once, as the person's own decision, also as a rule when they say "always". The page lists every change, with Undo.
- **Rows that are missing, wrong or there twice** are shown first, and change only when the person applies them. An original row is never deleted: a removed one gets the type "Removed, not real", which counts nowhere. A wrong amount is one row removed and one added.
- **An unclear remark** is answered with a question in the same place.
- It can only touch rows of that statement, and rows of the same account, day and amount from another file when they are there twice. It can't move an import to another account, or change balances or coin movements.

## What an import guarantees
- The original file is archived under `Sources/` with its SHA-256 and never overwritten. Raw rows, controls and provenance are immutable.
- A document goes in whole or not at all.
- Importing it again changes nothing. A re-exported file attaches to the rows it matches; an overlap that isn't exact stops for a person.
- Corrected values are never reset.
- Spending + settlements + other excluded kinds = the statement's signed total.

## Built-in parsers
`finance/statements/`: `banks.py`, `shakepay.py`, `wealthsimple.py`, `csv.py` (Amex), and `rows.py` for any other CSV once its columns are known. PDFs are read by word position, never OCR.

- Unknown layouts, unidentified money, conflicting printed controls and non-blank scanned pages are refused.
- Outgoing e-transfers default to spending that needs review; incoming money defaults to income.
- Interest and fees that appear only in a summary are added when whole printed parts explain the gap exactly. No balancing entries.
- A **Shakepay card** statement prints no balance. It is accepted only with its wallet statement for the same period, matched by date, amount, count and printed time.
- In a **Shakepay wallet** statement, cash received from a person ("Receive cash via Shakepay") comes in as spending to review, not income: it often pays back a shared cost, so the person is asked.
- Crypto quantities are integers of 1e-8. Market values printed with rounding may differ by at most the rounding of their parts, and that is recorded as a warning.
- Shakepay's full-history export (`shakepay_export.py`) fills periods without a statement; a later statement attaches to those rows.
- Changing what a parser reads needs a new `VERSION` in `pdf.py`, which makes older plans invalid.

A new bank needs no code: the AI reads it. A parser is only worth adding for a bank many people use; it needs a layout in `tests/statement_fixtures.py` with invented values, and an entry in `pdf.py`.

## Batches from the command line
`finance import --plan manifest.json --output plan.json`, read the plan, then `--apply plan.json --output report.json`. Reports never overwrite a file.

```json
{"documents": [
  {"path": "/private/card.csv", "account": "amex-main", "format": "amex-csv", "date_format": "%d %b %Y", "period": "2030-01"},
  {"path": "/private/wallet.pdf", "account": "shakepay-wallet", "format": "shakepay-wallet", "pair": "2030-01"},
  {"path": "/private/spend.pdf", "account": "shakepay-card", "format": "shakepay-card", "pair": "2030-01"}
]}
```

Formats: `amex-csv`, `wealthsimple-csv`, `cibc-chequing`, `cibc-visa-credit`, `rbc-chequing`, `rbc-mastercard`, `walmart-mastercard`, `shakepay-card`, `shakepay-wallet`. CSVs without a printed period take `start` and `end`.

`--config` may hold `movement_rules` (exact description or a full-match `pattern`, with `kind`, `category`, `reason`), `merchant_overrides`, and `"shakepay_card_control": "paired_funding"`, which Shakepay cards require. Rules in the ledger apply by themselves.
