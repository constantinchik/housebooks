"""Fill an empty ledger with a year of invented finances, ending today. Run by scripts/demo.sh."""
from datetime import date, timedelta
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finance.household import groups
from finance.networth import wealth  # noqa: E402
from finance.ledger.database import LedgerDB  # noqa: E402

TODAY = date.today()
CHEQUING, VISA, AMEX, TFSA = 'chequing', 'visa', 'amex', 'tfsa'
# day of month, account, description, amount, category
MONTHLY = [
    (1, CHEQUING, 'Maple Court Apartments', 1850, 'Housing & Utilities'),
    (6, CHEQUING, 'City Hydro', 74.2, 'Housing & Utilities'),
    (3, VISA, 'Telus', 55, 'Housing & Utilities'),
    (5, AMEX, 'Spotify', 11.99, 'Subscription'),
    (9, AMEX, 'Netflix', 18.99, 'Subscription'),
    (12, AMEX, 'GitHub', 5.4, 'Digital'),
    (2, VISA, 'Presto', 128, 'Transportation'),
    (15, CHEQUING, 'Food Bank Donation', 25, 'Giving'),
]
# account, description, lowest and highest amount, times a month, category
VISITS = [
    (VISA, 'Metro', 38, 112, 5, 'Food & Drink'), (VISA, 'Costco', 90, 210, 1, 'Food & Drink'),
    (AMEX, 'Tim Hortons', 3, 12, 6, 'Food & Drink'), (AMEX, 'Corner Ramen', 19, 46, 2, 'Food & Drink'),
    (AMEX, 'DoorDash', 24, 58, 2, 'Food & Drink'), (VISA, 'Uber', 11, 34, 2, 'Transportation'),
    (AMEX, 'Amazon', 14, 130, 2, 'Shopping'), (VISA, 'Uniqlo', 30, 95, 1, 'Shopping'),
    (AMEX, 'Cineplex', 16, 42, 1, 'Fun'), (AMEX, 'Steam', 9, 40, 1, 'Fun'),
    (VISA, 'Shoppers Drug Mart', 8, 47, 2, 'Personal Care'),
]
TRIP = [(0, AMEX, 'Air Canada', 612.4), (2, AMEX, 'Airbnb', 540), (2, VISA, 'Trainline', 38.5),
        (3, AMEX, 'Museum Tickets', 44), (4, VISA, 'Harbour Bistro', 86.3), (5, VISA, 'Uber', 23.1)]


def month_start(back):
    index = TODAY.year * 12 + TODAY.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def statement(db, number, account, start, end, opening, closing):
    db.connection.execute('INSERT INTO sources(id,account_id,kind,period,filename,sha256,archive_path,metadata_json) VALUES(?,?,?,?,?,?,?,?)',
                          (number, account, 'Statements', f'{end:%Y-%m}', f'{account}-{end}.pdf', f'{number:064d}', f'/demo/{number}.pdf', '{}'))
    balances = {'balances': [{'symbol': 'CAD', 'opening': opening, 'closing': closing}]}
    db.connection.execute('INSERT INTO statement_documents VALUES(?,?,?,?,?,?,?,?)',
                          (number, account, 'demo', str(start), str(end), f'demo-{number}', json.dumps(balances), 'demo'))


def main(url):
    pick, count, documents = random.Random(7), 0, 0
    with LedgerDB(url) as db, db.atomic():
        def add(day, account, description, amount, category, kind='spending'):
            nonlocal count
            if day > TODAY:
                return None
            count += 1
            return db.insert('transactions', {
                'id': f'demo-{count}', 'date': str(day), 'description': description, 'amount': f'{amount:.2f}', 'currency': 'CAD', 'kind': kind,
                'accepted_category': category, 'status': 'classified', 'raw': {'demo': count}, 'provenance': []}, account=account)

        wealth.set_person(db, 'P0001', display_name='Alex')
        wealth.set_settings(db, 'P0001', {'setup_guide': 'done'})  # the demo starts on a year of spending; Admin → Household opens the guide
        for account, bank, name, plan in ((CHEQUING, 'RBC', 'Everyday Chequing', 'CASH'), (VISA, 'CIBC', 'Everyday Visa', 'CARD'),
                                          (AMEX, 'Amex', 'Travel Card', 'CARD'), (TFSA, 'Wealthsimple', 'TFSA', 'TFSA')):
            wealth.add_account(db, account, bank, name, plan)
        wealth.set_credit_limit(db, 'P0001', VISA, 600000, str(month_start(12)))
        wealth.set_credit_limit(db, 'P0001', AMEX, 800000, str(month_start(12)))
        cash, units = 420000, 180
        closed = {CHEQUING: cash, VISA: 0, AMEX: 0}  # each statement opens where the last one closed
        trip_start = month_start(2) + timedelta(days=11)
        for back in range(12, -1, -1):
            first = month_start(back)
            last = month_start(back - 1) - timedelta(days=1)
            spent = {CHEQUING: 0, VISA: 0, AMEX: 0}
            rows = [(first + timedelta(days=day - 1), account, name, amount, category) for day, account, name, amount, category in MONTHLY]
            for account, name, low, high, times, category in VISITS:
                rows += [(first + timedelta(days=pick.randrange((last - first).days + 1)), account, name, round(pick.uniform(low, high), 2), category)
                         for _ in range(max(1, times + pick.choice((-1, 0, 0, 1))))]
            for day, account, name, amount, category in sorted(rows):
                add(day, account, name, amount, category)
                spent[account] += round(amount * 100)
            for day in (15, (last - first).days + 1):
                add(first + timedelta(days=day - 1), CHEQUING, 'Northwind Payroll', -2650, None, 'income')
            if back == 2:
                trip = [add(trip_start + timedelta(days=offset), account, name, amount, 'Travel') for offset, account, name, amount in TRIP]
                groups.create(db, name='Weekend in Halifax', emoji='⛵', start_date=str(trip_start), end_date=str(trip_start + timedelta(days=5)),
                              transaction_ids=[t for t in trip if t])
            for account in (VISA, AMEX):
                add(first + timedelta(days=20), CHEQUING, 'Card Payment', spent[account] / 100, None, 'card_settlement')
            add(first + timedelta(days=16), CHEQUING, 'Transfer to TFSA', 500, None, 'internal_transfer')
            cash += 530000 - sum(spent.values()) - 50000
            units += 12
            if last < TODAY:
                for account, closing in ((CHEQUING, cash), (VISA, spent[VISA]), (AMEX, spent[AMEX])):
                    documents += 1
                    statement(db, documents, account, first, last, closed[account], closing)
                    closed[account] = closing
                price = 3400 + (12 - back) * 45 + pick.randrange(-60, 60)
                wealth.add_value_snapshot(db, TFSA, str(last), units * price, symbol='XEQT.TO', units_text=str(units), unit_price_text=f'{price / 100:.2f}')
                wealth.record_price(db, 'XEQT.TO', str(last), price * 10_000, 'CAD', 'demo')
            if first + timedelta(days=16) <= TODAY:
                wealth.add_flow(db, 'P0001', TFSA, str(first + timedelta(days=16)), 50000, from_account_id=CHEQUING)
        wealth.record_quote(db, 'XEQT.TO', 39_600000, 'CAD', 'demo')
        wealth.record_quote(db, 'USD-CAD', 1_380000, 'CAD', 'demo')
        wealth.add_room_baseline(db, 'P0001', 'TFSA', TODAY.year, f'{TODAY.year}-01-01', 2400000, source='manual')
        wealth.set_cash_on_hand(db, 'P0001', 'CAD', str(TODAY), 12000)
        wealth.set_manual(db, 'P0001', 'emergency_target', {'amount_minor': 1000000}, str(TODAY))
        wealth.create_action(db, 'P0001', 'Move bonus to TFSA', due_date=str(TODAY + timedelta(days=12)))
    print(f'Demo ledger ready: {count} transactions')


if __name__ == '__main__':
    main(sys.argv[1])
