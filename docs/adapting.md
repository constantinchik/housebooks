# Adapting it to your country

Housebooks grew in one Canadian household. The core (ledger, categories, receipts, sharing) doesn't depend on the country; these parts do. Change them for yourself, or send the change back so others get it too: open an issue first for anything big.

| To change | Look at | Good to know |
|---|---|---|
| **A bank's PDF statements** | nothing | AI reads them. To improve how, change `prompts/statement_read.md` or `finance/statements/reader.py`, never for one bank only. A [built-in reader](statements.md#built-in-parsers) is only for reading a common bank without AI. |
| **CSV files** | nothing | Say once which column is which. |
| **Currency** | `'CAD'` in `finance/statements/`, the allowed currencies in `finance/ledger/schema.py` and `finance/networth/wealth.py`, `web/src/lib/finance/money.ts` | The biggest change, and the one most needed outside Canada. AI refuses statements in another currency (`reader.py`); a CSV is counted as Canadian dollars whatever it says, so it shows a wrong sign beside right numbers. Amounts are whole cents, so currencies without cents need care. |
| **Registered accounts and their limits** | `finance/networth/registered_limits.py`, `room.py`, the plan names in `finance/ledger/schema.py` | Pure functions with tests in `tests/test_wealth.py`. In a country without them, ignore the room card and use ordinary accounts. |
| **Live prices** | `KRAKEN` and `YAHOO` in `finance/networth/quotes.py` | One line per symbol, plus the holding that uses it in `finance/networth/wealth.py`. |
| **Shops and their logos** | Admin → Brands, no code needed | |
| **Categories** | Admin → Categories, no code needed | |
| **Another mail service** | `finance/mail/` | Only Gmail is built. |
| **Language** | texts in `web/src/` and in the errors of `finance/` | There is no translation layer yet. |

The rules every change keeps are in [AGENTS.md](../AGENTS.md) and the skills it lists, for people as much as for coding agents. Run the checks from the [README](../README.md#develop) before you send it.
