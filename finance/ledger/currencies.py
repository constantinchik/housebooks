"""Money the ledger can keep: currencies with exactly two decimals, as amounts are whole hundredths (docs/net-worth.md, "Currencies").

The web has the same list (web/src/lib/finance/currencies.ts; a test compares them). Every account has one currency.
The household's main currency (finance/household/settings.py) is what totals are converted to.
"""
MONEY = ('AED', 'AUD', 'BRL', 'CAD', 'CHF', 'CNY', 'CZK', 'DKK', 'EUR', 'GBP', 'GEL', 'HKD', 'HUF', 'ILS', 'INR', 'KZT', 'MAD', 'MDL', 'MXN',
         'MYR', 'NOK', 'NZD', 'PEN', 'PHP', 'PLN', 'RON', 'RSD', 'SAR', 'SEK', 'SGD', 'THB', 'TRY', 'TWD', 'UAH', 'USD', 'ZAR')
COINS = ('BTC', 'ETH')  # counted in units of 1e-8
DEFAULT = 'CAD'  # what an install had before the admin could choose


def household(connection):
    """The household's main currency, asked from the ledger, so it is right in every process."""
    row = connection.execute("SELECT value FROM household_settings WHERE key='currency'").fetchone()
    return row[0] if row else DEFAULT


def viewed(connection):
    """The currencies totals are shown in: the household's main one, and what people chose for themselves."""
    return sorted({household(connection), *(r[0] for r in connection.execute("SELECT DISTINCT value FROM person_settings WHERE key='currency'"))})


def in_use(connection):
    """Every currency something is kept in, and those the admin chose: each needs a rate to the ones totals are shown in."""
    chosen = connection.execute("SELECT value FROM household_settings WHERE key='currencies'").fetchone()
    found = {r[0] for r in connection.execute('SELECT currency FROM accounts UNION SELECT currency FROM account_balances UNION SELECT currency FROM holdings '
                                              'UNION SELECT currency FROM transactions')}
    return sorted((found | set(chosen[0].split(',') if chosen else ())) & set(MONEY))
