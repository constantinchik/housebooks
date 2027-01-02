"""People, accounts and everything entered for Net Worth.

No network except `quotes-refresh` (public tickers only). Every write is audited in wealth_events.
"""
import argparse
import csv
from decimal import Decimal
import json
from pathlib import Path

from finance.ledger import currencies
from finance.ledger.database import LedgerDB, default_db
from finance.networth import quotes, wealth


def cents(text):
    return int((Decimal(str(text)) * 100).to_integral_value())


def units(text):
    return int((Decimal(str(text)) * 100_000_000).to_integral_value())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default=None, help='Ledger database URL (default: FINANCE_DATABASE_URL)')
    sub = parser.add_subparsers(dest='command', required=True)

    p = sub.add_parser('person-set'); p.add_argument('person'); p.add_argument('--name'); p.add_argument('--sub')
    sub.add_parser('people', help='Everyone in the ledger, whether their sign-in is linked, and who can see whom')
    p = sub.add_parser('person-add', help='A new person (family member), optionally linked to their Authentik user id')
    p.add_argument('name'); p.add_argument('--sub', help='Authentik user UUID (provider subject)')
    p = sub.add_parser('grant', help='Let VIEWER see (or with --level edit, change) SUBJECT\'s data')
    p.add_argument('viewer'); p.add_argument('subject'); p.add_argument('--level', choices=['view', 'edit'], default='view')
    p = sub.add_parser('revoke', help='Stop VIEWER seeing SUBJECT\'s data'); p.add_argument('viewer'); p.add_argument('subject')
    p = sub.add_parser('account-add'); p.add_argument('account'); p.add_argument('--institution', required=True)
    p.add_argument('--name', required=True); p.add_argument('--plan', required=True); p.add_argument('--person', default='P0001')
    p.add_argument('--currency', choices=currencies.MONEY, help="Default: the household's main currency"); p.add_argument('--opened-on'); p.add_argument('--first-fhsa-year', type=int); p.add_argument('--employer')
    p.add_argument('--match-cap', help='Yearly employer match cap')
    p = sub.add_parser('plan-set'); p.add_argument('account'); p.add_argument('--plan', required=True)
    p = sub.add_parser('room-add'); p.add_argument('plan'); p.add_argument('--year', type=int, required=True)
    p.add_argument('--as-of', required=True); p.add_argument('--amount', required=True); p.add_argument('--person', default='P0001')
    p.add_argument('--source', default='cra_my_account'); p.add_argument('--note')
    p = sub.add_parser('flows-import', help='CSV: account,date,amount,kind,payer,origin,confirmed,note,from_account')
    p.add_argument('csv', type=Path); p.add_argument('--person', default='P0001')
    p = sub.add_parser('flow-add', help='One contribution/withdrawal (pending until a statement confirms it)')
    p.add_argument('account'); p.add_argument('--date', required=True); p.add_argument('--amount', required=True)
    p.add_argument('--kind', default='contribution'); p.add_argument('--payer', default='self'); p.add_argument('--from-account')
    p.add_argument('--tax-year', type=int); p.add_argument('--note'); p.add_argument('--confirmed', action='store_true'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('flow-remove'); p.add_argument('id'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('values-import', help='CSV: account,as_of,value,symbol,units,unit_price,origin')
    p.add_argument('csv', type=Path)
    p = sub.add_parser('manual-set'); p.add_argument('key'); p.add_argument('json'); p.add_argument('--as-of', required=True)
    p.add_argument('--person', default='P0001')
    p = sub.add_parser('opening-set'); p.add_argument('account'); p.add_argument('symbol'); p.add_argument('--as-of', required=True)
    p.add_argument('--units', required=True); p.add_argument('--cost', required=True); p.add_argument('--evidence', required=True)
    p.add_argument('--person', default='P0001')
    p = sub.add_parser('action-add'); p.add_argument('title'); p.add_argument('--date'); p.add_argument('--label')
    p.add_argument('--done', action='store_true'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('action-set', help='Edit a next action: --state open|done|removed, --title, --date, --label')
    p.add_argument('id'); p.add_argument('--title'); p.add_argument('--date'); p.add_argument('--label'); p.add_argument('--state')
    p.add_argument('--person', default='P0001')
    p = sub.add_parser('settings-set', help='Per-person settings; an empty value clears one')
    p.add_argument('--timezone'); p.add_argument('--employer'); p.add_argument('--plan-name'); p.add_argument('--equity-target', type=float, help='Percent, e.g. 25')
    p.add_argument('--person', default='P0001')
    p = sub.add_parser('holding-name', help='What an account holds, as shown in Holdings (e.g. the fund name)')
    p.add_argument('account'); p.add_argument('name'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('credit-limit', help="A card's credit limit from a date on (--remove deletes that date's entry)")
    p.add_argument('account'); p.add_argument('limit', nargs='?'); p.add_argument('--from', dest='effective_from', required=True)
    p.add_argument('--remove', action='store_true'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('statement-waive', help='Settle a month with no statement: --reason no_activity|unavailable|other (--remove un-settles)')
    p.add_argument('account'); p.add_argument('period'); p.add_argument('--reason'); p.add_argument('--note')
    p.add_argument('--remove', action='store_true'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('statement-snooze', help='A statement that is not out yet: its month is not overdue before --until (--remove ends it)')
    p.add_argument('account'); p.add_argument('period'); p.add_argument('--until')
    p.add_argument('--remove', action='store_true'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('balance-set', help='Dated balance of a cash account without statements')
    p.add_argument('account'); p.add_argument('amount'); p.add_argument('--as-of', required=True)
    p.add_argument('--currency', choices=currencies.MONEY); p.add_argument('--note'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('cash-set', help='Cash on hand (its own account per currency, created on first use)')
    p.add_argument('currency', choices=currencies.MONEY); p.add_argument('amount'); p.add_argument('--as-of', required=True)
    p.add_argument('--person', default='P0001')
    p = sub.add_parser('holding-set', help='Create (no --id) or change a manually entered holding')
    p.add_argument('--id'); p.add_argument('--name'); p.add_argument('--issuer'); p.add_argument('--held-at')
    p.add_argument('--currency', choices=currencies.MONEY); p.add_argument('--liquid', choices=['yes', 'no'])
    p.add_argument('--vested'); p.add_argument('--unvested'); p.add_argument('--tax-at-vest', type=float, help='percent')
    p.add_argument('--as-of'); p.add_argument('--next-event'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('holding-archive'); p.add_argument('id'); p.add_argument('--restore', action='store_true'); p.add_argument('--person', default='P0001')
    p = sub.add_parser('show', help='Everything entered for a person: plans, room baselines, flows, values, actions, quotes')
    p.add_argument('--person', default='P0001')
    p = sub.add_parser('prices-from-shakepay', help='Daily BTC closes (last spot of each day) from a Shakepay crypto export')
    p.add_argument('csv', type=Path)
    sub.add_parser('quotes-refresh', help='Fetch public prices now (tickers only)')
    p = sub.add_parser('room'); p.add_argument('--person', default='P0001'); p.add_argument('--today')
    args = parser.parse_args()

    path = args.db or default_db()
    if args.command == 'quotes-refresh':
        print(json.dumps(quotes.run_once(path)))
        return
    with LedgerDB(path, create=False) as db:
        result = run(db, args)
    print(json.dumps(result, default=str))


def run(db, args):
    c = args.command
    if c == 'people':
        return {'people': [dict(r) for r in db.connection.execute('SELECT id, display_name, authentik_sub IS NOT NULL AS linked FROM people ORDER BY id')],
                'grants': [dict(r) for r in db.connection.execute('SELECT viewer_id, subject_id, level FROM access_grants ORDER BY viewer_id, subject_id')]}
    if c == 'person-add':
        return {'person': wealth.add_person(db, args.name, authentik_sub=args.sub)}
    if c == 'grant':
        wealth.grant(db, args.viewer, args.subject, args.level)
        return {'viewer': args.viewer, 'subject': args.subject, 'level': args.level}
    if c == 'revoke':
        wealth.revoke(db, args.viewer, args.subject)
        return {'viewer': args.viewer, 'subject': args.subject, 'revoked': True}
    if c == 'person-set':
        wealth.set_person(db, args.person, display_name=args.name, authentik_sub=args.sub)
        return {'person': args.person}
    if c == 'account-add':
        return {'account': wealth.add_account(db, args.account, args.institution, args.name, args.plan, person_id=args.person, currency=args.currency,
                                              opened_on=args.opened_on, first_fhsa_year=args.first_fhsa_year, employer=args.employer,
                                              match_cap_minor=cents(args.match_cap) if args.match_cap else None)}
    if c == 'plan-set':
        wealth.set_plan(db, args.account, args.plan)
        return {'account': args.account, 'plan': args.plan}
    if c == 'room-add':
        return {'id': wealth.add_room_baseline(db, args.person, args.plan, args.year, args.as_of, cents(args.amount),
                                               source=args.source, note=args.note, actor='cli')}
    if c == 'flows-import':
        ids = []
        with args.csv.open(newline='') as handle:
            for row in csv.DictReader(handle):
                ids.append(wealth.add_flow(db, args.person, row['account'], row['date'], cents(row['amount']), kind=row['kind'],
                                           payer=row['payer'], origin=row['origin'], confirmed=row.get('confirmed') == '1',
                                           note=row.get('note') or None, from_account_id=row.get('from_account') or None,
                                           evidence={'file': args.csv.name}, actor='cli'))
        return {'flows': ids}
    if c == 'flow-add':
        return {'id': wealth.add_flow(db, args.person, args.account, args.date, cents(args.amount), kind=args.kind, payer=args.payer,
                                      from_account_id=args.from_account, tax_year=args.tax_year, confirmed=args.confirmed,
                                      note=args.note, actor='cli')}
    if c == 'flow-remove':
        wealth.remove_flow(db, args.person, args.id, actor='cli')
        return {'removed': args.id}
    if c == 'action-set':
        return {'id': args.id, 'changed': wealth.update_action(db, args.person, args.id, title=args.title, due_date=args.date,
                                                                due_label=args.label, state=args.state, actor='cli')}
    if c == 'settings-set':
        values = {'timezone': args.timezone, 'employer_name': args.employer, 'equity_plan_name': args.plan_name,
                  'equity_target_bp': None if args.equity_target is None else round(args.equity_target * 100)}
        return {'changed': wealth.set_settings(db, args.person, {k: v for k, v in values.items() if v is not None}, actor='cli')}
    if c == 'holding-name':
        wealth.set_holding_name(db, args.person, args.account, args.name, actor='cli')
        return {'account': args.account, 'holding_name': args.name}
    if c == 'credit-limit':
        if not args.remove and args.limit is None:
            raise SystemExit('credit-limit needs a limit, or --remove')
        return wealth.set_credit_limit(db, args.person, args.account, None if args.remove else cents(args.limit), args.effective_from, remove=args.remove, actor='cli')
    if c == 'statement-waive':
        return wealth.set_statement_waiver(db, args.person, args.account, args.period, args.reason, args.note, remove=args.remove, actor='cli')
    if c == 'statement-snooze':
        return wealth.set_statement_snooze(db, args.person, args.account, args.period, args.until, remove=args.remove, actor='cli')
    if c == 'balance-set':
        return wealth.set_balance(db, args.person, args.account, args.as_of, cents(args.amount), currency=args.currency, note=args.note, actor='cli')
    if c == 'cash-set':
        return wealth.set_cash_on_hand(db, args.person, args.currency, args.as_of, cents(args.amount), actor='cli')
    if c == 'holding-set':
        fields = {'name': args.name, 'issuer': args.issuer, 'held_at': args.held_at, 'currency': args.currency,
                  'liquid': None if args.liquid is None else args.liquid == 'yes',
                  'vested_minor': cents(args.vested) if args.vested else None, 'unvested_gross_minor': cents(args.unvested) if args.unvested else None,
                  'tax_rate_bp': None if args.tax_at_vest is None else round(args.tax_at_vest * 100), 'as_of': args.as_of, 'next_event': args.next_event}
        return {'id': wealth.set_holding(db, args.person, args.id, actor='cli', **{k: v for k, v in fields.items() if v is not None})}
    if c == 'holding-archive':
        wealth.archive_holding(db, args.person, args.id, not args.restore, actor='cli')
        return {'id': args.id, 'archived': not args.restore}
    if c == 'show':
        q = lambda sql, *p: [dict(r) for r in db.connection.execute(sql, p)]
        person = args.person
        return {
            'person': q('SELECT id, display_name, authentik_sub IS NOT NULL AS linked FROM people WHERE id=?', person),
            'plans': q('SELECT p.*, a.name FROM account_plans p JOIN accounts a ON a.id=p.account_id JOIN account_owners o ON o.account_id=p.account_id WHERE o.person_id=? ORDER BY p.plan', person),
            'room_baselines': q('SELECT plan, tax_year, as_of, amount_minor, source, note FROM room_baselines WHERE person_id=? ORDER BY plan, as_of', person),
            'flows': q('SELECT f.id, f.account_id, f.date, f.amount_minor, f.kind, f.payer, f.from_account_id, f.confirmed, f.note FROM account_flows f '
                       'JOIN account_owners o ON o.account_id=f.account_id WHERE o.person_id=? AND f.removed=0 ORDER BY f.date, f.id', person),
            'values': q('SELECT key, value_json, as_of FROM manual_values WHERE person_id=?', person),
            'holdings': q('SELECT id, name, issuer, held_at, currency, liquid, vested_minor, unvested_gross_minor, tax_rate_bp, as_of, next_event, archived FROM holdings WHERE person_id=? ORDER BY id', person),
            'balances': q('SELECT b.account_id, b.as_of, b.currency, b.amount_minor, b.note FROM account_balances b JOIN account_owners o ON o.account_id=b.account_id WHERE o.person_id=? ORDER BY b.account_id, b.as_of', person),
            'credit_limits': q('SELECT l.account_id, l.effective_from, l.limit_minor FROM credit_limits l JOIN account_owners o ON o.account_id=l.account_id WHERE o.person_id=? ORDER BY l.account_id, l.effective_from', person),
            'statement_snoozes': q('SELECT s.account_id, s.period, s.until FROM statement_snoozes s JOIN account_owners o ON o.account_id=s.account_id WHERE o.person_id=? ORDER BY s.account_id, s.period', person),
            'statement_waivers': q('SELECT w.account_id, w.period, w.reason, w.note FROM statement_waivers w JOIN account_owners o ON o.account_id=w.account_id WHERE o.person_id=? ORDER BY w.account_id, w.period', person),
            'actions': q("SELECT id, due_date, due_label, title, state FROM actions WHERE person_id=? AND state<>'removed' ORDER BY COALESCE(due_date,'9999'), id", person),
            'settings': wealth.settings_for(db, person),
            'quotes': q('SELECT symbol, price_micros, currency, fetched_at, source FROM quotes'),
        }
    if c == 'values-import':
        n = 0
        with args.csv.open(newline='') as handle:
            for row in csv.DictReader(handle):
                wealth.add_value_snapshot(db, row['account'], row['as_of'], cents(row['value']), symbol=row.get('symbol') or '',
                                          units_text=row.get('units') or None, unit_price_text=row.get('unit_price') or None,
                                          origin=row.get('origin') or args.csv.name)
                n += 1
        return {'snapshots': n}
    if c == 'manual-set':
        value = {k: (cents(v) if k.endswith('_minor') and isinstance(v, (str, float)) else v) for k, v in json.loads(args.json).items()}
        wealth.set_manual(db, args.person, args.key, value, args.as_of, actor='cli')
        return {'key': args.key}
    if c == 'opening-set':
        wealth.set_asset_opening(db, args.person, args.account, args.symbol, args.as_of, units(args.units), cents(args.cost),
                                 evidence=json.loads(args.evidence))
        return {'account': args.account, 'symbol': args.symbol}
    if c == 'action-add':
        return {'id': wealth.create_action(db, args.person, args.title, due_date=args.date, due_label=args.label,
                                           state='done' if args.done else 'open', actor='cli')}
    if c == 'prices-from-shakepay':
        last = {}
        with args.csv.open(newline='', encoding='utf-8-sig') as handle:
            for row in csv.DictReader(handle):
                if row.get('Asset Credited') == 'BTC' and row.get('Spot Rate'):
                    last[row['Date'][:10]] = row['Spot Rate']
        with db.atomic():
            for day, spot in last.items():
                wealth.record_price(db, 'BTC-CAD', day, quotes.micros(spot), 'CAD', 'shakepay-export', replace=False)
        return {'days': len(last)}
    if c == 'room':
        from datetime import date
        return wealth.room_summary(db, args.person, date.fromisoformat(args.today) if args.today else None)
    raise SystemExit(f'unknown command {c}')
