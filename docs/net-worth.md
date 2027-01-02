# Net Worth

## Rules
- **What you hold comes from confirmed data only:** statements, exports and values entered by hand. A deposit seen after the last statement shows as pending.
- **Prices are live, quantities are not.** finance-api fetches exchange rates, BTC, ETH and (with Canadian accounts on) XEQT every 5 minutes, sending only the symbols. An old price is marked stale; a missing one shows units and no value.
- Fund units use the price printed on the latest statement. Private holdings use the value entered by hand and count only what is vested.
- Cards and loans are subtracted. Joint accounts count by share.
- History uses month-ends. A value carried over from an earlier month is marked.
- Money moved into investments is an internal transfer, never spending.
- Every entry is audited in `wealth_events`.
- The order is the same everywhere: cash, registered, private holdings, crypto.

## Currencies
- **Every account has one currency**, chosen when it is added and fixed once an amount is in it. Its statements, balances and limits are in it; a statement in another one is refused. Cash on hand is an account per currency.
- **The household's main currency** (Admin → Household) is what totals are counted in and what leads on Spending. Changing it converts, and never rewrites, what is there.
- **Each person can see totals in a currency of their own** (Settings → Your account), on Spending and Net Worth. It changes nothing for others and nothing in the ledger. Lists of transactions, accounts, statements and groups show each amount in its own currency.
- **Spending converts each transaction at the rate of its day** and shows the original beside it. One from before the first known rate keeps its own currency and total. `ledger monthly` stays per currency, and equals the web for what was not converted.
- Rates are kept as quotes named `USD-EUR`, always through the US dollar: Yahoo Finance, else the Bank of Canada or the European Central Bank. A month-end uses that day's rate. finance-api asks for ten years once after it starts, then for the last one.
- **No rate, no guess:** the amount shows in its own currency, is left out of totals, and the page says so.
- The list is in `finance/ledger/currencies.py` and `web/src/lib/finance/currencies.ts`: two decimals only.

## Contribution room
Shown with Canadian accounts on (Admin → Household; on by itself when the main currency is CAD), or while someone has such an account. Always in Canadian dollars.

Pure functions in `finance/networth/room.py`; each returns its steps, and the page shows them. The starting point is the figure from CRA, entered once a year. Yearly limits are in `finance/networth/registered_limits.py` with their sources; a missing year is unknown, never guessed.

- **TFSA:** a withdrawal gives room back on January 1 of the next year.
- **FHSA:** $8,000 a year, up to $8,000 carried over, $40,000 for life, shared by all of a person's FHSAs, for 15 years.
- **RRSP:** contributions in the first 60 days of a year can count for the year before. Group plan contributions, the employer's too, use the same room. CRA's figure already leaves out what was reported by then.

## Next actions
Open or done, set by the person. A passed date stays open until it is marked done.
