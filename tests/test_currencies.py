"""Accounts in any currency, totals in the household's main one, and the setup guide. Invented data; no network."""
from unittest.mock import patch

from finance.household import settings
from finance.household.account_settings import AccountSettingsError
from finance.household.owners import AccessError
from finance.ledger.database import LedgerDB, MIGRATIONS
from finance.ledger import database
from finance.networth import quotes, wealth
from finance.networth.wealth import WealthError
from test_household import CSV, Household
from test_pipeline import FakeAi, Pipeline, reading


class Settings(Household):
    def setUp(self):
        super().setUp()
        self.addCleanup(settings._chosen.clear)

    def save(self, subject='sub-alex', **fields):
        return self.call(subject, '/household/settings', fields=fields)

    def test_the_admin_chooses_and_canadian_accounts_follow_until_chosen(self):
        saved = self.save(currency='EUR', currencies=['USD', 'GBP', 'USD'])
        self.assertEqual((saved['currency'], saved['currencies'], saved['canadian_accounts']), ('EUR', 'GBP,USD', 'off'))
        self.assertEqual(self.save(canadian_accounts=True)['canadian_accounts'], 'on')
        self.assertEqual(self.save(currencies=[])['currencies'], '')
        for bad in ({'currency': 'JPY'}, {'currency': 'eur'}, {'currencies': 'USD'}, {'currencies': ['BTC']}, {'canadian_accounts': 'yes'}):
            with self.assertRaises(ValueError):
                self.save(**bad)
        with self.assertRaises(AccessError):
            self.save('sub-sam', currency='USD')

    def test_new_accounts_and_values_are_in_the_main_currency_and_old_ones_stay(self):
        old = self.account('Old')
        self.save(currency='EUR')
        new, other = self.account('New'), self.call('sub-sam', '/accounts/create', name='Dollars', institution='Bank', plan='CASH', currency='USD')['id']
        with self.db() as db:
            self.assertEqual([db.account(a)['currency'] for a in (old, new, other)], ['CAD', 'EUR', 'USD'])
            wealth.set_manual(db, self.sam, 'emergency_target', {'amount_minor': 100}, '2030-01-01')
            self.assertIn('"currency":"EUR"', db.connection.execute('SELECT value_json FROM manual_values').fetchone()[0])
            self.assertEqual(wealth.set_balance(db, self.sam, old, '2030-01-01', 500)['currency'], 'CAD')
            wealth.set_holding(db, self.sam, name='Shares', as_of='2030-01-01')
            self.assertEqual(db.connection.execute('SELECT currency FROM holdings').fetchone()[0], 'EUR')
            self.assertEqual(quotes.wanted(db)['others'], ['CAD', 'EUR', 'USD'])

    def test_an_account_changes_currency_only_while_it_is_empty(self):
        account = self.account('Loan', plan='LOAN')
        change = lambda currency: self.call('sub-sam', '/accounts/settings', account_id=account, currency=currency)['changed']
        self.assertEqual((change('EUR'), change('EUR')), (['currency'], []))
        with self.db() as db:
            with self.assertRaises(WealthError):
                wealth.set_balance(db, self.sam, account, '2030-01-01', 500, currency='CAD')
            wealth.set_balance(db, self.sam, account, '2030-01-01', 500)
        with self.assertRaises(AccountSettingsError):
            change('CAD')

    def test_the_guide_is_shown_once_and_again_when_the_admin_says(self):
        self.call('sub-sam', '/wealth/settings', person_id=self.sam, settings={'setup_guide': 'done'})
        self.assertEqual(self.count('person_settings', "key='setup_guide'"), 1)
        with self.assertRaises(AccessError):
            self.call('sub-sam', '/household/guide-again')
        self.assertEqual(self.call('sub-alex', '/household/guide-again'), {'people': 1})
        self.assertEqual(self.count('person_settings', "key='setup_guide'"), 0)

    def test_people_with_accounts_before_the_upgrade_do_not_get_the_guide(self):
        with patch.object(database, 'MIGRATIONS', [m for m in MIGRATIONS if m[0] < 37]):
            url = database.pg.resolve(self.root / 'old', create=True, empty=True)
            with LedgerDB(url) as db:
                db.connection.execute("INSERT INTO accounts VALUES('cash-on-hand-usd-p0001','cash','Cash','cash-on-hand-usd-p0001')")
                db.connection.execute("INSERT INTO account_owners(account_id,person_id,share_bp) VALUES('cash-on-hand-usd-p0001','P0001',10000)")
                wealth.add_person(db, 'New')
        with LedgerDB(url) as db:
            self.assertEqual([tuple(r) for r in db.connection.execute("SELECT person_id,value FROM person_settings WHERE key='setup_guide'")], [('P0001', 'done')])
            self.assertEqual(db.account('cash-on-hand-usd-p0001')['currency'], 'USD')


class Statements(Pipeline):
    def money(self, account):
        with self.db() as db:
            return {r[0] for r in db.connection.execute('SELECT currency FROM transactions WHERE account_id=?', (account,))}

    def test_ai_reads_a_statement_in_its_own_currency(self):
        self.allow()
        found = self.call('sub-sam', '/uploads/add', filename='jan.pdf', data_base64=self.encoded(self.page()))
        self.work(FakeAi(reading(currency='EUR')))  # the Canadian account at the same bank doesn't fit
        with self.db() as db:
            import json
            row = db.connection.execute('SELECT status, detail_json FROM statement_uploads WHERE id=?', (found['id'],)).fetchone()
        suggested = json.loads(row['detail_json'])['suggested']
        self.assertEqual((row['status'], suggested['currency']), ('needs_account', 'EUR'))
        with self.assertRaises(ValueError):
            if self.call('sub-sam', '/uploads/account', id=found['id'], account_id=self.credit_union)['status'] == 'problem':
                raise ValueError('refused')
        done = self.call('sub-sam', '/uploads/account', id=found['id'], new=suggested)
        self.assertEqual(done['status'], 'ready')
        self.assertEqual((done['opening_minor'], done['closing_minor']), (10000, 5000))
        self.work(FakeAi())
        self.call('sub-sam', '/uploads/import', id=found['id'])
        self.assertEqual(self.money(done['account_id']), {'EUR'})
        with self.db() as db:
            self.assertEqual(db.connection.execute('SELECT COUNT(*) FROM asset_balances').fetchone()[0], 0)  # money, not a coin

    def encoded(self, content):
        import base64
        return base64.b64encode(content).decode()

    def test_a_csv_is_counted_in_the_accounts_currency(self):
        account = self.call('sub-sam', '/accounts/create', name='Giro', institution='Synthetic Bank', plan='CASH', currency='EUR')['id']
        found = self.upload(account, 'jan.csv', CSV.encode() if isinstance(CSV, str) else CSV)
        self.assertEqual(found['status'], 'needs_columns')
        ready = self.call('sub-sam', '/uploads/columns', id=found['id'], columns=found['guess'])
        self.assertEqual(ready['status'], 'ready')
        self.work(FakeAi())
        self.call('sub-sam', '/uploads/import', id=found['id'])
        self.assertEqual(self.money(account), {'EUR'})


class Rates(Household):
    PER_DOLLAR = {'EUR': (0.9, 0.8), 'PLN': (4.5, 4.0), 'CAD': (1.4, 1.3)}  # now, and at the first close

    def get(self, url):
        self.urls.append(url)
        if 'kraken' in url:
            return {'error': [], 'result': {'X': {'c': ['50000']}} if 'Ticker' in url else {'X': [[1765324800, 0, 0, 0, '40000', 0, 0, 0]], 'last': 1}}
        money = url.split('/chart/')[1][:3] if 'yahoo' in url else url[-3:]
        now, before = self.PER_DOLLAR[money]
        if 'yahoo' in url:
            if money in self.blocked:
                raise OSError('blocked')
            return {'chart': {'result': [{'meta': {'regularMarketPrice': now, 'currency': money}, 'timestamp': [1765324800, 1765411200], 'indicators': {'quote': [{'close': [before, None]}]}}]}}
        return {'rates': {'2025-12-09': {money: before}, '2025-12-12': {money: now}}}

    def test_everything_is_priced_in_the_main_currency(self):
        self.urls, self.blocked = [], ()
        found = quotes.fetch_all(self.get, homes=['PLN'], others=['EUR', 'PLN', 'USD'], funds=False)
        self.assertEqual(sorted(found), ['BTC-PLN', 'ETH-PLN', 'EUR-PLN', 'USD-PLN'])
        self.assertEqual({k: v['price_micros'] for k, v in found.items()}, {'EUR-PLN': 5_000000, 'USD-PLN': 4_500000, 'BTC-PLN': 225000_000000, 'ETH-PLN': 225000_000000})
        self.assertEqual(found['EUR-PLN']['closes'], [('2025-12-10', 5_000000)])
        self.assertEqual(found['BTC-PLN']['closes'], [('2025-12-10', 160000_000000)])
        self.assertTrue(all(v['currency'] == 'PLN' for v in found.values()))

    def test_the_central_bank_steps_in_and_one_failure_stays_alone(self):
        self.urls, self.blocked = [], ('EUR', 'XXX')
        found = quotes.fetch_all(self.get, homes=['EUR'], others=['CAD', 'USD'], funds=False)
        self.assertEqual((found['USD-EUR']['price_micros'], found['USD-EUR']['source']), (900000, 'ecb'))
        self.assertEqual(found['CAD-EUR']['price_micros'], round(0.9 / 1.4 * 1e6))
        self.PER_DOLLAR = {k: v for k, v in self.PER_DOLLAR.items() if k != 'CAD'}
        found = quotes.fetch_all(self.get, homes=['EUR'], others=['CAD', 'USD'], funds=False)
        self.assertEqual([k for k, v in found.items() if 'error' in v], ['CAD-EUR'])


    def test_people_who_look_in_other_currencies_get_their_rates_with_a_long_history_once(self):
        self.urls, self.blocked = [], ()
        self.addCleanup(quotes._long.clear)
        quotes._long.clear()
        self.call('sub-sam', '/wealth/settings', person_id=self.sam, settings={'currency': 'EUR'})
        with self.assertRaises(ValueError):
            self.call('sub-sam', '/wealth/settings', person_id=self.sam, settings={'currency': 'JPY'})
        with self.db() as db:
            self.assertEqual(wealth.settings_for(db, self.sam), {'currency': 'EUR'})
            wealth.add_account(db, 'bank', 'Bank', 'Bank', 'CASH')
            wealth.add_account(db, 'zloty', 'Bank', 'Konto', 'CASH', currency='PLN')
            wealth.set_manual(db, self.sam, 'emergency_target', {'amount_minor': 1, 'currency': 'EUR'}, '2030-01-01')
            self.assertIn('"currency":"EUR"', db.connection.execute('SELECT value_json FROM manual_values').fetchone()[0])
            asked = quotes.wanted(db)
            self.assertEqual((asked['homes'], asked['years']), (['CAD', 'EUR'], 10))
            found = quotes.fetch_all(self.get, **{**asked, 'funds': False})
            self.assertTrue({'PLN-CAD', 'PLN-EUR', 'CAD-EUR', 'BTC-CAD', 'BTC-EUR'} <= set(found))
            self.assertEqual(len(self.urls), len(set(self.urls)))  # nothing is asked twice
            self.assertTrue(all('range=10y' in u for u in self.urls if 'yahoo' in u))
            quotes._remember(asked, quotes.store(db, found))
            self.assertEqual(quotes.wanted(db)['years'], 1)


class EuropeanFiles(Pipeline):
    def test_semicolons_decimal_commas_and_dots_in_dates(self):
        from finance.statements import uploads
        self.assertEqual([uploads._amount(t) for t in ('1.234,56', '-12,5', '1,234.56', '12,50 €', '(3,00)', '1,234', '40')], [123456, -1250, 123456, 1250, -300, 123400, 4000])
        with self.assertRaises(ValueError):
            uploads._amount('1.234')  # a thousand or a little over one: refused, never guessed
        account = self.call('sub-sam', '/accounts/create', name='Giro', institution='Synthetic Bank', plan='CASH', currency='EUR')['id']
        found = self.upload(account, 'jan.csv', 'Date;Description;Amount;Balance\n03.01.2030;SYN CAFE, CENTRE;-12,50;1.087,50\n04.01.2030;SYN PAY;1.000,00;2.087,50\n'.encode())
        self.assertEqual((found['status'], found['guess']['date_format']), ('needs_columns', 'DD.MM.YYYY'))
        ready = self.call('sub-sam', '/uploads/columns', id=found['id'], columns=found['guess'])
        self.assertEqual((ready['status'], ready['opening_minor'], ready['closing_minor'], ready['new']), ('ready', 110000, 208750, 2))
