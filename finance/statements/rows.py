"""Statement rows someone already read for us: a CSV whose columns a person matched, or an AI reading of a PDF.

The document carries the rows; the original file stays the archived source. Every row is bound (new, or the
transaction it repeats) by finance/statements/uploads.py and confirmed by a person before import. Printed or running balances,
when there are any, must reconcile exactly like a native statement's.
"""
from collections import Counter
from datetime import date, timedelta
import re

from finance.ledger.storage import digest
from .model import Asset, Balance, Flow, ParseError, Statement, units

FORMAT = 'reviewed-rows'
COINS = ('BTC', 'ETH')
# What a reading says a row is, and the type it gets when the statement's own wording doesn't decide (batch.policy).
MOVEMENTS = {'purchase': None, 'refund': 'refund', 'card_payment': 'payment', 'own_transfer': 'own transfer', 'trade': 'asset trade', 'income': None, 'person': None, 'other': None}
PAYMENT = re.compile(r'\bpayment\b.*\b(?:received|thank you)\b|\bpaiement\b|^payment\b|\bthank you\b.*\bpayment\b', re.I)


def _moment(day, time):
    return f'{day}T{time}' if re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d', str(time or '')) else None


def _coin(result, coin):
    """One coin's rows, in units of 1e-8; its printed balances are required and must add up."""
    symbol, rows = coin.get('symbol'), []
    if symbol not in COINS:
        raise ParseError(f'{str(symbol)[:12]} is not a coin the ledger keeps')
    for number, row in enumerate(coin.get('rows') or [], start=1):
        day = str(row.get('date'))
        if not re.fullmatch(r'\d{4}-\d\d-\d\d', day) or not result.start <= day <= result.end:
            raise ParseError(f'{symbol} row {number} ({day}) is outside {result.start} to {result.end}')
        if row.get('movement') not in ('trade', 'reward', 'transfer'):
            raise ParseError(f'{symbol} row {number} needs to be a trade, reward or transfer')
        rows.append(Asset(day, _moment(day, row.get('time')), symbol, row['movement'], units(row.get('quantity'), 8), str(row['quantity']),
                          ' '.join(str(row.get('description') or symbol).split())[:300], {'row': dict(row)}))
    result.assets += rows
    result.balances.append(Balance(symbol, units(coin['opening'], 8), sum(-r.quantity_units for r in rows if r.quantity_units < 0), sum(r.quantity_units for r in rows if r.quantity_units > 0),
                                   units(coin['closing'], 8), {'basis': 'balances in the file'}))


def parse_rows(document, institution, sha):
    """rows: [{date, description, amount}] with amount as text, positive when money leaves (or is charged)."""
    kind = document.get('account_kind')
    if kind not in ('bank', 'credit'):
        raise ParseError('Rows need an account kind')
    start, end = document.get('start'), document.get('end')
    try:
        if date.fromisoformat(start) > date.fromisoformat(end):
            raise ValueError
    except (TypeError, ValueError):
        raise ParseError('Rows need a valid statement period') from None
    earliest = (date.fromisoformat(start) - timedelta(days=31)).isoformat()
    result, seen = Statement(FORMAT, institution, kind, start, end, currency=document.get('currency') or 'CAD'), Counter()
    for number, row in enumerate(document.get('rows') or [], start=1):
        text = ' '.join(str(row.get('description') or '').split())
        day = str(row.get('date'))
        try:
            date.fromisoformat(day)
        except ValueError:
            raise ParseError(f'Row {number} has no valid date') from None
        if not text or len(text) > 300:
            raise ParseError(f'Row {number} needs a description')
        # A card's purchase can be from before the period and posted in it.
        if not (earliest if kind == 'credit' else start) <= day <= end:
            raise ParseError(f'Row {number} ({day}) is outside {start} to {end}')
        amount = units(row.get('amount'))
        fact = digest([day, text, amount])
        seen[fact] += 1
        source_type = ('payment' if amount < 0 and PAYMENT.search(text) else 'charge' if amount >= 0 else 'credit') if kind == 'credit' \
            else 'deposit' if amount < 0 else 'withdrawal'
        source_type = MOVEMENTS.get(row.get('movement')) or source_type
        result.flows.append(Flow(day, day, text, max(amount, 0), max(-amount, 0), source_type,
                                 {'row': {k: row.get(k) for k in ('date', 'description', 'amount')},
                                  'provenance': {'source_sha256': sha, 'row': int(row.get('row') or number), 'occurrence': seen[fact], 'row_hash': fact}}, timestamp=_moment(day, row.get('time'))))
    for coin in document.get('coins') or []:
        _coin(result, coin)
    if not result.flows and not result.assets and document.get('opening') is None:  # a month without activity still proves its balance
        raise ParseError('There are no transactions in this file')
    if document.get('opening') is not None and document.get('closing') is not None:
        result.balances.append(Balance(result.currency, units(document['opening']), sum(f.debit for f in result.flows), sum(f.credit for f in result.flows),
                                       units(document['closing']), {'basis': document.get('basis') or 'balances in the file'}))
        return result.check()
    if result.balances:
        result.check()
    result.controls = {'rows': len(result.flows), 'control_basis': 'rows a person confirmed; the file has no balance to check against'}
    return result
