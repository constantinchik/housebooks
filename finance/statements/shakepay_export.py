"""Shakepay full-history CSV exports -> ledger rows the statements don't cover.

Shakepay's app exports two files: cash_transactions_summary.csv (card purchases, buys, e-Transfers,
sends/receives, CAD rewards) and crypto_transactions_summary.csv (coin buys and rewards).
Rows dated inside an imported statement period are skipped: the statement is authoritative.
Every other row is added exactly as a statement row would be (same accounts, descriptions,
signs and kinds), linked to the archived export as its source (kind 'Exports'). A later
statement for those dates attaches to these rows instead of adding duplicates
(see statement_batch.export_match).

Card purchase, three legs (mirrors the paired card/wallet statements):
  card   +X  spending            merchant
  card   -X  internal_transfer   Transfer from Shakepay Inc. to Shakepay Financial Inc. for Card purchase
  wallet +X  internal_transfer   (same description)
"""
import csv
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import io
from pathlib import Path

from finance.ledger.sources import register_source
from finance.ledger.storage import canonical

CARD_TRANSFER = 'Transfer from Shakepay Inc. to Shakepay Financial Inc. for Card purchase'
SOURCE_KIND = 'Exports'


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _rows(content):
    return list(csv.DictReader(io.StringIO(content.decode('utf-8-sig'))))


def _dec(text):
    return Decimal(text) if text not in (None, '') else Decimal(0)


def coverage(db, account):
    return [(r[0], r[1]) for r in db.connection.execute(
        'SELECT period_start, period_end FROM statement_documents WHERE account_id=? ORDER BY period_start', (account,))]


def _covered(periods, day):
    return any(start <= day <= end for start, end in periods)


def plan(db, cash_content, crypto_content, *, card='shakepay-card-cad', wallet='shakepay-wallet'):
    """Pure plan: the legs and coin events to add, and what is skipped (no writes)."""
    covered = {card: coverage(db, card), wallet: coverage(db, wallet)}
    legs, skipped, unknown = [], Counter(), Counter()
    seen = Counter()

    def leg(row_no, n, account, day, stamp, description, amount, kind, status, raw):
        if _covered(covered[account], day):
            skipped[account] += 1
            return
        identity = [account, stamp, description, str(amount), kind]
        seen[canonical(identity)] += 1
        legs.append({'row': row_no, 'leg': n, 'account': account, 'date': day, 'timestamp': stamp, 'description': description,
                     'amount': amount, 'kind': kind, 'status': status, 'raw': raw,
                     'origin': f'shakepay-export:{digest(identity)[:32]}:{seen[canonical(identity)]}'})

    for i, r in enumerate(_rows(cash_content), start=2):
        stamp = r['Date'].replace(' ', 'T')
        day = stamp[:10]
        debit, credit = _dec(r['Debit']), _dec(r['Credit'])
        kind = r['Type']
        if kind == 'Card purchase':
            amount = debit - credit
            leg(i, 1, card, day, stamp, r['Description'], amount, 'spending', 'needs_review', r)
            leg(i, 2, card, day, stamp, CARD_TRANSFER, -amount, 'internal_transfer', 'excluded_internal_transfer', r)
            leg(i, 3, wallet, day, stamp, CARD_TRANSFER, amount, 'internal_transfer', 'excluded_internal_transfer', r)
        elif kind == 'Buy':
            leg(i, 1, wallet, day, stamp, r['Description'], debit - credit, 'asset_acquisition', 'excluded_asset_acquisition', r)
        elif kind == 'Interac e-Transfer':
            leg(i, 1, wallet, day, stamp, r['Description'], debit - credit, 'internal_transfer', 'excluded_internal_transfer', r)
        elif kind in ('Send', 'Receive'):
            leg(i, 1, wallet, day, stamp, r['Description'], debit - credit, 'spending', 'needs_review', r)
        elif kind == 'Reward':
            leg(i, 1, wallet, day, stamp, r['Description'], debit - credit, 'income', 'excluded_income', r)
        else:
            unknown[kind] += 1

    events, seen_events = [], Counter()
    for i, r in enumerate(_rows(crypto_content), start=2):
        stamp = r['Date'].replace(' ', 'T')
        day = stamp[:10]
        symbol = r['Asset Credited'] or r['Asset Debited']
        if symbol not in ('BTC', 'ETH'):
            unknown[f'asset {symbol}'] += 1
            continue
        if _covered(covered[wallet], day):
            skipped['wallet assets'] += 1
            continue
        quantity = _dec(r['Amount Credited']) - _dec(r['Amount Debited'])
        units = int((quantity * 100_000_000).to_integral_value())
        kind = 'trade' if r['Type'] == 'Buy' else 'reward'
        identity = [wallet, symbol, stamp, units, kind]
        seen_events[canonical(identity)] += 1
        events.append({'row': i, 'account': wallet, 'symbol': symbol, 'date': day, 'timestamp': stamp, 'kind': kind,
                       'units': units, 'quantity_text': f'{quantity:+f}'.rstrip('0').rstrip('.'), 'raw': r,
                       'origin': f'shakepay-export:{digest(identity)[:32]}:{seen_events[canonical(identity)]}'})
    return {'legs': legs, 'events': events, 'skipped_covered': dict(skipped), 'unknown_types': dict(unknown)}


def summarize(result):
    by_year = Counter((leg['date'][:4], leg['kind']) for leg in result['legs'])
    return {'legs': len(result['legs']), 'coin_events': len(result['events']),
            'by_year_kind': {f'{y} {k}': n for (y, k), n in sorted(by_year.items())},
            'skipped_covered': result['skipped_covered'], 'unknown_types': result['unknown_types'],
            'needs_review': sorted({leg['description'] for leg in result['legs'] if leg['status'] == 'needs_review' and leg['account'] == 'shakepay-wallet'})}


def import_shakepay_export(db, cash_path, crypto_path, *, apply=False, archive_root=None, card='shakepay-card-cad', wallet='shakepay-wallet'):
    cash_path, crypto_path = Path(cash_path), Path(crypto_path)
    cash, crypto = cash_path.read_bytes(), crypto_path.read_bytes()
    result = plan(db, cash, crypto, card=card, wallet=wallet)
    summary = summarize(result)
    if not apply:
        return {'applied': False, **summary}
    last = max([leg['date'] for leg in result['legs']] + [e['date'] for e in result['events']] or ['2000-01-01'])
    added = existing = events_added = 0
    with db.atomic():
        # A source belongs to one account, so the cash export is registered for both Shakepay accounts.
        sources = {account: register_source(db, cash_path, account=account, period=last[:7], kind=SOURCE_KIND, content=cash,
                                            version_collisions=True, root=archive_root) for account in (card, wallet)}
        sources['crypto'] = register_source(db, crypto_path, account=wallet, period=last[:7], kind=SOURCE_KIND, content=crypto,
                                            version_collisions=True, root=archive_root)
        for leg in result['legs']:
            public = db.lookup('transactions', leg['origin'], leg['account'])
            if public:
                existing += 1
                continue
            row_hash = digest([leg['raw'], leg['leg']])
            value = {'id': leg['origin'], 'date': leg['date'], 'processed_date': leg['date'], 'description': leg['description'],
                     'amount': f"{leg['amount']:.2f}", 'currency': 'CAD', 'kind': leg['kind'], 'accepted_category': None,
                     'status': leg['status'], 'namespace': db.account(leg['account'])['namespace'],
                     'raw': {'export_row': leg['raw'], 'leg': leg['leg']},
                     'provenance': [{'source_sha256': sources[leg['account']]['sha256'], 'row': leg['row'], 'row_hash': row_hash, 'occurrence': 1}]}
            public = db.insert('transactions', value, account=leg['account'])
            db.connection.execute('INSERT INTO transaction_sources VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING',
                                  (public, sources[leg['account']]['id'], leg['row'] * 10 + leg['leg'], row_hash, 1))
            added += 1
        for event in result['events']:
            if db.connection.execute('SELECT 1 FROM asset_events WHERE account_id=? AND symbol=? AND origin=?',
                                     (event['account'], event['symbol'], event['origin'])).fetchone():
                continue
            n = db.connection.execute('SELECT COALESCE(MAX(CAST(substr(id,2) AS INTEGER)),0)+1 FROM asset_events').fetchone()[0]
            db.connection.execute('INSERT INTO asset_events VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                                  (f'A{n:04d}', event['account'], event['symbol'], event['date'], event['timestamp'], event['kind'],
                                   event['units'], 8, event['quantity_text'], event['origin'],
                                   canonical({'export_row': event['raw'], 'source_sha256': sources['crypto']['sha256'], 'row': event['row']})))
            events_added += 1
        db.connection.execute('INSERT INTO imports(identity,sha256,kind,account_id,source_id,metadata_json) VALUES(?,?,?,?,?,?)',
                              (f"shakepay-export:{sources[wallet]['sha256'][:16]}:{sources['crypto']['sha256'][:16]}:{datetime.now(timezone.utc).isoformat()}",
                               sources[wallet]['sha256'], 'shakepay_export', wallet, sources[wallet]['id'],
                               canonical({'crypto_source_id': sources['crypto']['id'], 'added': added, 'events': events_added})))
        db.monthly()
        from finance.mail.purchase_import import add_reconciled_travel_members
        add_reconciled_travel_members(db)
    return {'applied': True, 'added': added, 'already_present': existing, 'coin_events_added': events_added,
            'sources': {k: v['id'] for k, v in sources.items()}, **summary}
