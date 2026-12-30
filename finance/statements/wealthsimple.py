"""Wealthsimple cash-account monthly statement CSVs ("monthly-statement-transactions").

Columns: date, transaction (a code such as EFT or REFER), description, amount (signed, money in
positive), balance (running), currency. The running balance is the control: the rows must chain
from an opening balance to the closing balance, in file order or reversed (the file lists rows in
posting order, which can differ from their dates). The statement period comes from the manifest,
since the file does not print it.
"""
import csv
import io

from .model import Balance, Flow, ParseError, Statement, units

FORMAT = 'wealthsimple-csv'
COLUMNS = ['date', 'transaction', 'description', 'amount', 'balance', 'currency']


def _chain(rows):
    """Opening balance if each row's balance is the previous plus its amount, else None."""
    opening = rows[0]['balance'] - rows[0]['amount']
    running = opening
    for row in rows:
        running += row['amount']
        if running != row['balance']:
            return None
    return opening


def parse_wealthsimple(content, period_start=None, period_end=None):
    if not period_start or not period_end or period_start > period_end:
        raise ParseError('Wealthsimple statement CSVs need explicit start and end dates')
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ParseError('Wealthsimple CSV must be UTF-8') from None
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != COLUMNS:
        raise ParseError('Unexpected Wealthsimple CSV columns')
    rows = []
    for raw in reader:
        if raw['currency'] != 'CAD':
            raise ParseError('Only CAD Wealthsimple statements are supported')
        if not (period_start <= raw['date'] <= period_end):
            raise ParseError('Wealthsimple row outside the statement period')
        rows.append({'raw': dict(raw), 'amount': units(raw['amount']), 'balance': units(raw['balance'])})
    result = Statement(FORMAT, 'Wealthsimple', 'bank', period_start, period_end)
    if not rows:
        raise ParseError('Empty Wealthsimple statement; settle the month instead')
    ordered = rows if _chain(rows) is not None else rows[::-1] if _chain(rows[::-1]) is not None else None
    if ordered is None:
        raise ParseError('Wealthsimple running balance does not chain in either row order')
    opening = _chain(ordered)
    for row in ordered:
        raw = row['raw']
        amount = row['amount']
        result.flows.append(Flow(raw['date'], raw['date'], raw['description'], max(-amount, 0), max(amount, 0),
                                 # Money in is a deposit (income unless a rule says otherwise); the code stays in the evidence.
                                 'deposit' if amount > 0 else raw['transaction'].lower(),
                                 {'csv_raw': raw, 'code': raw['transaction']}, balance=row['balance']))
    debit = sum(f.debit for f in result.flows)
    credit = sum(f.credit for f in result.flows)
    result.balances.append(Balance('CAD', opening, debit, credit, ordered[-1]['balance'],
                                   {'basis': 'running balance column', 'rows': len(ordered)}))
    return result.check()
