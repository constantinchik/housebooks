"""Statement rows someone already read for us: a CSV whose columns a person matched, or an AI reading of a PDF.

The document carries the rows; the original file stays the archived source. Every row is bound (new, or the
transaction it repeats) by finance/statements/uploads.py and confirmed by a person before import. Printed or running balances,
when there are any, must reconcile exactly like a native statement's.
"""
from collections import Counter
from datetime import date
import re

from finance.ledger.storage import digest
from .model import Balance, Flow, ParseError, Statement, units

FORMAT = 'reviewed-rows'
PAYMENT = re.compile(r'\bpayment\b.*\b(?:received|thank you)\b|\bpaiement\b|^payment\b|\bthank you\b.*\bpayment\b', re.I)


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
    result, seen = Statement(FORMAT, institution, kind, start, end), Counter()
    for number, row in enumerate(document.get('rows') or [], start=1):
        text = ' '.join(str(row.get('description') or '').split())
        day = str(row.get('date'))
        try:
            date.fromisoformat(day)
        except ValueError:
            raise ParseError(f'Row {number} has no valid date') from None
        if not text or len(text) > 300:
            raise ParseError(f'Row {number} needs a description')
        if not start <= day <= end:
            raise ParseError(f'Row {number} ({day}) is outside {start} to {end}')
        amount = units(row.get('amount'))
        fact = digest([day, text, amount])
        seen[fact] += 1
        source_type = ('payment' if amount < 0 and PAYMENT.search(text) else 'charge' if amount >= 0 else 'credit') if kind == 'credit' \
            else 'deposit' if amount < 0 else 'withdrawal'
        result.flows.append(Flow(day, day, text, max(amount, 0), max(-amount, 0), source_type,
                                 {'row': {k: row.get(k) for k in ('date', 'description', 'amount')},
                                  'provenance': {'source_sha256': sha, 'row': int(row.get('row') or number), 'occurrence': seen[fact], 'row_hash': fact}}))
    if not result.flows:
        raise ParseError('There are no transactions in this file')
    if document.get('opening') is not None and document.get('closing') is not None:
        result.balances.append(Balance('CAD', units(document['opening']), sum(f.debit for f in result.flows), sum(f.credit for f in result.flows),
                                       units(document['closing']), {'basis': document.get('basis') or 'balances in the file'}))
        return result.check()
    result.controls = {'rows': len(result.flows), 'control_basis': 'rows a person confirmed; the file has no balance to check against'}
    return result
