# Adapting it to your country

Housebooks grew in one Canadian household. The core (ledger, categories, receipts, sharing) doesn't depend on the country; these parts do. Change them for yourself, or send the change back so others get it too: open an issue first for anything big.

| To change | Look at | Good to know |
|---|---|---|
| **A bank's PDF statements** | nothing | AI reads them. To improve how, change `prompts/statement_read.md` or `finance/statements/reader.py`, never for one bank only. A [built-in reader](statements.md#built-in-parsers) is only for reading a common bank without AI. |
| **CSV files** | nothing | Say once which column is which. Semicolons, decimal commas and 31.12.2030 are understood. |
| **Currency** | Admin → Household, no code needed | Any with two decimals ([list](../finance/ledger/currencies.py)). One without cents, like the yen, or with three decimals needs work: amounts are whole hundredths. |
| **Registered accounts and their limits** | `finance/networth/registered_limits.py`, `room.py`, the plan names in `finance/ledger/schema.py` | Pure functions with tests in `tests/test_wealth.py`. Elsewhere they are switched off under Admin → Household; another country’s accounts would sit beside them. |
| **Live prices** | `fetch_all` in `finance/networth/quotes.py` | Exchange rates, Bitcoin and Ether work for every currency. A fund or share needs a line there, plus the holding that uses it in `web/src/lib/finance/networth.ts`. |
| **Shops and their logos** | Admin → Brands, no code needed | |
| **Categories** | Admin → Categories, no code needed | |
| **Receipts from email** | `finance/mail/receipts.py`, `purchase_evidence.py` | Amounts are found behind a dollar sign; other signs mostly aren’t yet. |
| **Another mail service** | `finance/mail/` | Only Gmail is built. |
| **Language** | texts in `web/src/` and in the errors of `finance/` | There is no translation layer yet, and dates and numbers are written the English way. |

The rules every change keeps are in [AGENTS.md](../AGENTS.md) and the skills it lists, for people as much as for coding agents. Run the checks from the [README](../README.md#develop) before you send it.
