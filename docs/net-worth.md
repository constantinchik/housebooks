# Net Worth

## Rules
- **What you hold comes from confirmed data only:** statements, exports and values entered by hand. A deposit seen after the last statement shows as pending.
- **Prices are live, quantities are not.** finance-api fetches BTC, ETH, XEQT and USD/CAD every 5 minutes, sending only the symbols. An old price is marked stale; a missing one shows units and no value.
- Fund units use the price printed on the latest statement. Private holdings use the value entered by hand and count only what is vested.
- Cards and loans are subtracted. Joint accounts count by share.
- History uses month-ends. A value carried over from an earlier month is marked.
- Money moved into investments is an internal transfer, never spending.
- Every entry is audited in `wealth_events`.
- The order is the same everywhere: cash, registered, private holdings, crypto.

## Contribution room
Pure functions in `finance/networth/room.py`; each returns its steps, and the page shows them. The starting point is the figure from CRA, entered once a year. Yearly limits are in `finance/networth/registered_limits.py` with their sources; a missing year is unknown, never guessed.

- **TFSA:** a withdrawal gives room back on January 1 of the next year.
- **FHSA:** $8,000 a year, up to $8,000 carried over, $40,000 for life, shared by all of a person's FHSAs, for 15 years.
- **RRSP:** contributions in the first 60 days of a year can count for the year before. Group plan contributions, the employer's too, use the same room. CRA's figure already leaves out what was reported by then.

## Next actions
Open or done, set by the person. A passed date stays open until it is marked done.
