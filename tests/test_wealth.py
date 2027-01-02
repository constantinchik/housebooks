"""Net Worth (schema 5): room rules, writers, API routes and the quote job. Synthetic data only."""
from datetime import date
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from finance.server import api
from finance.household import owners
from finance.ledger import pg
from finance.networth import quotes, room, wealth
from finance.ledger.database import LedgerDB
from finance.networth.wealth import WealthError


def flow(day, amount, kind='contribution', payer='self', **extra):
    return {'date': day, 'amount_minor': amount, 'kind': kind, 'payer': payer, **extra}


class TfsaRoomTests(unittest.TestCase):
    base = {'tax_year': 2030, 'as_of': '2030-01-01', 'amount_minor': 20000_00}

    def test_contribution_reduces_room_and_jan1_adds_limit(self):
        r = room.tfsa({**self.base, 'tax_year': 2026, 'as_of': '2026-01-01'}, [flow('2026-03-01', 5000_00)], date(2026, 6, 1))
        self.assertEqual(r['remaining_minor'], 15000_00)
        self.assertEqual(r['next']['room_minor'], 15000_00 + 7500_00)  # 2027 limit
        self.assertIsNone(r['deadline'])

    def test_withdrawal_restored_next_jan1_not_before(self):
        base = {'tax_year': 2026, 'as_of': '2026-01-01', 'amount_minor': 10000_00}
        flows = [flow('2026-02-01', 10000_00), flow('2026-05-01', 4000_00, 'withdrawal')]
        same_year = room.tfsa(base, flows, date(2026, 12, 31))
        self.assertEqual(same_year['remaining_minor'], 0)
        next_year = room.tfsa(base, flows, date(2027, 1, 1))
        self.assertEqual(next_year['remaining_minor'], 0 + 7500_00 + 4000_00)

    def test_over_limit_warns(self):
        base = {'tax_year': 2026, 'as_of': '2026-01-01', 'amount_minor': 1000_00}
        r = room.tfsa(base, [flow('2026-02-01', 1500_00)], date(2026, 3, 1))
        self.assertEqual(r['remaining_minor'], -500_00)
        self.assertTrue(any('1%' in w for w in r['warnings']))

    def test_unknown_future_limit_is_reported_not_guessed(self):
        base = {'tax_year': 2027, 'as_of': '2027-01-01', 'amount_minor': 0}
        r = room.tfsa(base, [], date(2029, 2, 1))
        self.assertTrue(any('2028' in w for w in r['warnings']))


class FhsaRoomTests(unittest.TestCase):
    def test_opened_without_contributions_carries_8000(self):
        base = {'tax_year': 2024, 'as_of': '2024-01-01', 'amount_minor': 8000_00}
        r = room.fhsa(base, [], date(2025, 6, 1), first_year=2024)
        self.assertEqual(r['room_minor'], 16000_00)
        self.assertEqual(r['lifetime']['participation_ends'], '2039-12-31')

    def test_carryforward_capped_at_8000(self):
        base = {'tax_year': 2026, 'as_of': '2026-01-01', 'amount_minor': 16000_00}
        r = room.fhsa(base, [], date(2027, 2, 1))
        self.assertEqual(r['room_minor'], 16000_00)  # 8000 new + max 8000 carried, not 24000

    def test_contribution_same_year_and_deadline(self):
        base = {'tax_year': 2026, 'as_of': '2026-01-01', 'amount_minor': 16000_00}
        r = room.fhsa(base, [flow('2026-12-11', 16000_00)], date(2026, 12, 12))
        self.assertEqual(r['remaining_minor'], 0)
        self.assertEqual(r['deadline'], '2026-12-31')
        self.assertEqual(r['next']['room_minor'], 8000_00)

    def test_lifetime_limit(self):
        base = {'tax_year': 2030, 'as_of': '2030-01-01', 'amount_minor': 16000_00}
        flows = [flow('2026-02-01', 8000_00), flow('2027-02-01', 8000_00), flow('2028-02-01', 8000_00), flow('2029-02-01', 8000_00)]
        r = room.fhsa(base, flows, date(2030, 2, 1))
        self.assertEqual(r['room_minor'], 8000_00)  # only 8000 of the 40000 lifetime left


class RrspRoomTests(unittest.TestCase):
    base = {'tax_year': 2026, 'as_of': '2026-12-10', 'amount_minor': 40000_00}

    def test_only_contributions_after_first_60_days_reduce_cra_room(self):
        flows = [flow('2026-02-15', 1000_00), flow('2026-04-10', 300_00, payer='member', account_label='Group'),
                 flow('2026-12-11', 30000_00, account_label='Self-directed')]
        r = room.rrsp(self.base, flows, date(2026, 12, 12))
        self.assertEqual(r['used_minor'], 30300_00)
        self.assertEqual(r['remaining_minor'], 40000_00 - 30300_00)
        self.assertEqual(r['deadline'], '2027-03-01')

    def test_first_60_days_of_next_year_default_to_previous_year(self):
        flows = [flow('2027-02-20', 1000_00), flow('2027-03-02', 500_00), flow('2027-02-21', 700_00, tax_year=2027)]
        r = room.rrsp(self.base, flows, date(2027, 2, 22))
        self.assertEqual(r['used_minor'], 1000_00)

    def test_buffer_warning_and_beyond(self):
        within = room.rrsp({**self.base, 'amount_minor': 1000_00}, [flow('2026-06-01', 2500_00)], date(2026, 7, 1))
        self.assertIn('buffer', within['warnings'][0])
        beyond = room.rrsp({**self.base, 'amount_minor': 1000_00}, [flow('2026-06-01', 3500_00)], date(2026, 7, 1))
        self.assertIn('1% a month', beyond['warnings'][0])

    def test_deadline_moves_off_weekend(self):
        self.assertEqual(room.rrsp_deadline(2027).isoformat(), '2028-02-29')  # leap year, a Tuesday
        self.assertEqual(room.rrsp_deadline(2030).isoformat(), '2031-03-03')  # Mar 1, 2031 is a Saturday


class MatchTests(unittest.TestCase):
    def test_cap_reached_date(self):
        flows = [flow(f'2026-0{m}-10', 2000_00, payer='employer') for m in range(4, 8)] + [flow('2026-05-10', 999_00, payer='member')]
        r = room.match_progress(flows, 5000_00, 2026)
        self.assertEqual(r['received_minor'], 8000_00)
        self.assertEqual(r['reached'], '2026-06-10')


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(os.path.realpath(self.directory.name)) / 'ledger.sqlite3'
        with LedgerDB(self.path, upgrade=False) as db:  # account exists before the schema 5 upgrade
            db.add_account('bank-cad', 'SyntheticBank', 'bank-cad', 'Synthetic Chequing')
        self.db = LedgerDB(self.path, create=False)

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def test_new_accounts_belong_to_p0001(self):
        c = self.db.connection
        self.assertEqual(self.db.schema_version(), 38)
        self.assertEqual(tuple(c.execute("SELECT person_id, share_bp FROM account_owners WHERE account_id='bank-cad'").fetchone()), ('P0001', 10000))
        self.db.add_account('later-cad', 'SyntheticBank', 'later-cad', 'Added after schema 5')
        self.assertEqual(c.execute("SELECT person_id FROM account_owners WHERE account_id='later-cad'").fetchone()[0], 'P0001')

    def test_room_summary_end_to_end(self):
        wealth.add_account(self.db, 'syn-fhsa', 'SyntheticBroker', 'Synthetic FHSA', 'FHSA', first_fhsa_year=2024)
        wealth.add_account(self.db, 'syn-grrsp', 'SyntheticInsurer', 'Synthetic Group RRSP', 'GROUP_RRSP', employer='Employer', match_cap_minor=5000_00)
        wealth.add_room_baseline(self.db, 'P0001', 'FHSA', 2026, '2026-01-01', 16000_00)
        wealth.add_room_baseline(self.db, 'P0001', 'RRSP', 2026, '2026-12-10', 40000_00)
        wealth.add_flow(self.db, 'P0001', 'syn-fhsa', '2026-12-11', 16000_00, from_account_id='bank-cad')
        wealth.add_flow(self.db, 'P0001', 'syn-grrsp', '2026-04-10', 150_00, payer='member', confirmed=True, origin='pay:2026-04-10:m')
        wealth.add_flow(self.db, 'P0001', 'syn-grrsp', '2026-04-10', 150_00, payer='employer', confirmed=True, origin='pay:2026-04-10:e')
        summary = wealth.room_summary(self.db, 'P0001', date(2026, 12, 12))
        self.assertEqual(summary['plans']['FHSA']['remaining_minor'], 0)
        self.assertEqual(summary['plans']['RRSP']['used_minor'], 300_00)
        self.assertEqual(summary['plans']['FHSA']['by_account'][0]['pending_minor'], 16000_00)
        self.assertTrue(summary['plans']['TFSA']['missing_baseline'])
        self.assertEqual(summary['matches'][0]['received_minor'], 150_00)

    def test_flow_requires_ownership_and_is_idempotent_by_origin(self):
        wealth.add_account(self.db, 'syn-tfsa', 'SyntheticBroker', 'Synthetic TFSA', 'TFSA')
        other = wealth.add_person(self.db, 'Other')
        with self.assertRaises(WealthError):
            wealth.add_flow(self.db, other, 'syn-tfsa', '2026-01-02', 100)
        first = wealth.add_flow(self.db, 'P0001', 'syn-tfsa', '2026-01-02', 100, origin='x')
        self.assertEqual(wealth.add_flow(self.db, 'P0001', 'syn-tfsa', '2026-01-02', 100, origin='x'), first)

    def test_actions_two_states_and_audit(self):
        action = wealth.create_action(self.db, 'P0001', 'Add beneficiary', due_date='2026-12-11')
        wealth.update_action(self.db, 'P0001', action, state='done')
        wealth.update_action(self.db, 'P0001', action, state='open')
        row = self.db.connection.execute('SELECT state, done_at FROM actions WHERE id=?', (action,)).fetchone()
        self.assertEqual(tuple(row), ('open', None))
        self.assertEqual(self.db.connection.execute("SELECT COUNT(*) FROM wealth_events WHERE entity='action'").fetchone()[0], 3)
        with self.assertRaises(pg.DatabaseError):
            self.db.connection.execute('DELETE FROM wealth_events')

    def test_manual_values_validated(self):
        wealth.set_manual(self.db, 'P0001', 'emergency_target', {'amount_minor': 500_00}, '2026-12-11')
        with self.assertRaises(WealthError):
            wealth.set_manual(self.db, 'P0001', 'emergency_target', {'amount_minor': '500'}, '2026-12-11')
        with self.assertRaises(WealthError):  # cash on hand is an account since schema 13
            wealth.set_manual(self.db, 'P0001', 'cash_on_hand_usd', {'amount_minor': 500_00}, '2026-12-11')
        with self.assertRaises(WealthError):  # a holding since schema 15
            wealth.set_manual(self.db, 'P0001', 'employer_equity', {'vested_minor': 1, 'unvested_gross_minor': 1, 'tax_rate_bp': 100}, '2026-12-11')

    def test_holdings_are_a_per_person_list_with_validation_and_audit(self):
        first = wealth.set_holding(self.db, 'P0001', name='Synthetic Co', issuer='Synthetic Co', held_at='Equity plan', vested_minor=1000_00,
                                   unvested_gross_minor=500_00, tax_rate_bp=5000, as_of='2030-01-01', next_event='~Mar')
        second = wealth.set_holding(self.db, 'P0001', name='Other Startup', currency='USD', liquid=False, vested_minor=10_00, as_of='2030-01-02')
        self.assertEqual((first, second), ('H0001', 'H0002'))
        wealth.set_holding(self.db, 'P0001', first, vested_minor=1200_00, as_of='2030-02-01')
        row = self.db.connection.execute('SELECT vested_minor, unvested_gross_minor, as_of, name FROM holdings WHERE id=?', (first,)).fetchone()
        self.assertEqual(tuple(row), (1200_00, 500_00, '2030-02-01', 'Synthetic Co'))
        wealth.archive_holding(self.db, 'P0001', second)
        self.assertEqual(self.db.connection.execute('SELECT archived FROM holdings WHERE id=?', (second,)).fetchone()[0], 1)
        other = wealth.add_person(self.db, 'Other')
        with self.assertRaises(WealthError):
            wealth.set_holding(self.db, other, first, vested_minor=1)  # not theirs
        for bad in ({'tax_rate_bp': 20000}, {'currency': 'JPY'}, {'name': ''}, {'vested_minor': -1}, {'liquid': 'yes'}, {'colour': 'x'}):
            with self.assertRaises(WealthError):
                wealth.set_holding(self.db, 'P0001', **{'name': 'X', 'as_of': '2030-01-01', **bad})
        self.assertEqual(self.db.connection.execute("SELECT COUNT(*) FROM wealth_events WHERE entity='holding'").fetchone()[0], 4)

    def test_cash_on_hand_is_a_per_person_account_with_dated_balances(self):
        first = wealth.set_cash_on_hand(self.db, 'P0001', 'CAD', '2026-12-01', 300_00)
        wealth.set_cash_on_hand(self.db, 'P0001', 'CAD', '2026-12-13', 250_00)
        wealth.set_cash_on_hand(self.db, 'P0001', 'CAD', '2026-12-13', 260_00)  # same day replaces
        c = self.db.connection
        account = first['account_id']
        self.assertEqual(c.execute('SELECT plan FROM account_plans WHERE account_id=?', (account,)).fetchone()[0], 'CASH_ON_HAND')
        self.assertEqual([tuple(r) for r in c.execute('SELECT as_of, amount_minor FROM account_balances WHERE account_id=? ORDER BY as_of', (account,))],
                         [('2026-12-01', 300_00), ('2026-12-13', 260_00)])
        other = wealth.add_person(self.db, 'Other')
        theirs = wealth.set_cash_on_hand(self.db, other, 'CAD', '2026-12-13', 5_00)['account_id']
        self.assertNotEqual(theirs, account)
        with self.assertRaises(WealthError):
            wealth.set_balance(self.db, other, account, '2026-12-13', 1)
        with self.assertRaises(WealthError):
            wealth.set_cash_on_hand(self.db, 'P0001', 'JPY', '2026-12-13', 1)
        wealth.add_account(self.db, 'syn-tfsa', 'SyntheticBroker', 'Synthetic TFSA', 'TFSA')
        wealth.set_balance(self.db, 'P0001', 'syn-tfsa', '2026-12-13', 1)  # kept as a value snapshot, like a statement's
        self.assertEqual(c.execute("SELECT value_minor FROM value_snapshots WHERE account_id='syn-tfsa'").fetchone()[0], 1)
        wealth.set_balance(self.db, 'P0001', 'bank-cad', '2026-12-13', -40_00) if c.execute(
            "SELECT plan FROM account_plans WHERE account_id='bank-cad'").fetchone() == ('CASH',) else None
        self.assertEqual(c.execute("SELECT COUNT(*) FROM wealth_events WHERE entity='account_balance'").fetchone()[0], 4)

    def test_room_baselines_are_append_only(self):
        wealth.add_room_baseline(self.db, 'P0001', 'TFSA', 2026, '2026-01-01', 20000_00)
        with self.assertRaises(pg.DatabaseError):
            self.db.connection.execute('UPDATE room_baselines SET amount_minor=0')

    def test_api_routes(self):
        self.db.close()
        status, body = api.handle('/wealth/manual', {'person_id': 'P0001', 'key': 'emergency_target',
                                                     'value': {'amount_minor': 9000_00}, 'as_of': '2026-12-11', 'actor': 't'}, self.path)
        self.assertEqual(status, 200)
        status, body = api.handle('/wealth/person', {'person_id': 'P0001', 'display_name': 'Synthetic Owner', 'actor': 't'}, self.path)
        self.assertEqual(status, 200)
        status, body = api.handle('/wealth/action-create', {'person_id': 'P0001', 'title': 'Buy XEQT', 'actor': 't'}, self.path)
        self.assertEqual(body['id'], 'A0001')
        status, body = api.handle('/wealth/room', {'person_id': 'P0001'}, self.path)
        self.assertIn('plans', body)
        status, body = api.handle('/wealth/cash-on-hand', {'person_id': 'P0001', 'currency': 'USD', 'as_of': '2026-12-11',
                                                           'amount_minor': 500_00, 'actor': 't'}, self.path)
        self.assertEqual((status, body['currency'], body['amount_minor']), (200, 'USD', 500_00))
        status, body = api.handle('/wealth/balance', {'person_id': 'P0001', 'account_id': body['account_id'], 'currency': 'USD',
                                                      'as_of': '2026-12-12', 'amount_minor': 6900_00, 'actor': 't'}, self.path)
        self.assertEqual(status, 200)
        with self.assertRaises(owners.AccessError):  # the acting person (owner) can't edit an unknown person
            api.handle('/wealth/manual', {'person_id': 'P9999', 'key': 'emergency_target', 'value': {'amount_minor': 1}, 'as_of': '2026-12-11'}, self.path)
        self.db = LedgerDB(self.path, create=False)


def old_account(db, account, plan, institution='SyntheticBank'):
    """An account as an older schema kept it; the functions of today write today's columns."""
    db.connection.execute('INSERT INTO accounts VALUES(?,?,?,?)', (account, institution, account, account))
    db.connection.execute("INSERT INTO account_owners(account_id,person_id,share_bp) VALUES(?,'P0001',10000)", (account,))
    db.connection.execute('INSERT INTO account_plans(account_id,plan) VALUES(?,?)', (account, plan))


class HoldingsMigrationTests(unittest.TestCase):
    def test_schema_15_turns_the_employer_equity_value_into_the_first_holding(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(os.path.realpath(directory)) / 'ledger'
            pg.test_database(path, create=True, empty=True)  # an empty database, not the (current) template
            with LedgerDB(path, upgrade=False) as db:  # baseline (schema 13)
                c = db.connection
                c.execute("INSERT INTO person_settings VALUES('P0001','employer_name','Synthetic Co','x'),('P0001','equity_plan_name','Synthetic plan','x')")
                c.execute('INSERT INTO manual_values VALUES(?,?,?,?,?)', ('P0001', 'employer_equity',
                          '{"next_tender":"~Mar","tax_rate_bp":5100,"unvested_gross_minor":50000,"vested_minor":120000}', '2030-01-05', '2030-01-05T00:00:00'))
                self.assertTrue(db.upgrade_schema())
                row = c.execute('SELECT id, person_id, name, issuer, held_at, vested_minor, unvested_gross_minor, tax_rate_bp, as_of, next_event FROM holdings').fetchone()
                self.assertEqual(tuple(row), ('H0001', 'P0001', 'Synthetic Co', 'Synthetic Co', 'Synthetic plan', 120000, 50000, 5100, '2030-01-05', '~Mar'))
                self.assertEqual(c.execute("SELECT COUNT(*) FROM manual_values WHERE key='employer_equity'").fetchone()[0], 0)
                self.assertFalse(db.upgrade_schema())

    def test_upgrade_preserves_legacy_cash_balances_and_bank_plans(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(os.path.realpath(directory)) / 'ledger'
            pg.test_database(path, create=True, empty=True)
            with LedgerDB(path, upgrade=False) as db:
                legacy = wealth.cash_account_id('P0001', 'CAD')
                old_account(db, legacy, 'CASH', 'cash')
                old_account(db, 'checking', 'CASH')
                db.connection.execute("INSERT INTO account_balances(account_id,as_of,currency,amount_minor,created_at) VALUES(?,'2030-01-01','CAD',1200,'x')", (legacy,))
                self.assertTrue(db.upgrade_schema())
                plans = dict(db.connection.execute('SELECT account_id, plan FROM account_plans').fetchall())
                self.assertEqual(plans, {legacy: 'CASH_ON_HAND', 'checking': 'CASH'})
                self.assertEqual(db.connection.execute('SELECT amount_minor FROM account_balances WHERE account_id=?', (legacy,)).fetchone()[0], 1200)

    def test_upgrade_moves_cards_shown_as_prepaid_to_their_own_kind(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(os.path.realpath(directory)) / 'ledger'
            pg.test_database(path, create=True, empty=True)
            with LedgerDB(path, upgrade=False) as db:
                c = db.connection
                old_account(db, 'synthetic-prepaid', 'CARD')
                old_account(db, 'synthetic-credit', 'CARD')
                from finance.ledger import database
                with mock.patch.object(database, 'MIGRATIONS', [m for m in database.MIGRATIONS if m[0] < 19]):
                    self.assertTrue(db.upgrade_schema())
                c.execute("INSERT INTO account_settings(account_id,type,updated_at) VALUES('synthetic-prepaid','prepaid_card','x'),('synthetic-credit','credit_card','x')")
                self.assertTrue(db.upgrade_schema())
                self.assertEqual(dict(c.execute('SELECT account_id, plan FROM account_plans').fetchall()),
                                 {'synthetic-prepaid': 'PREPAID_CARD', 'synthetic-credit': 'CARD'})
                self.assertEqual([r[0] for r in c.execute('SELECT type FROM account_settings ORDER BY account_id')], [None, None])


class QuoteTests(unittest.TestCase):
    def fake_get(self, url):
        self.urls.append(url)
        if 'kraken' in url and 'Ticker' in url:
            return {'error': [], 'result': {'XXBTZCAD': {'c': ['68513.07', '0.1']}}}
        if 'kraken' in url:
            return {'error': [], 'result': {'XXBTZCAD': [[1765324800, '0', '0', '0', '67000.5', '0', '0', 0]], 'last': 1}}
        if 'yahoo' in url:
            if 'CAD%3DX' in url:
                raise OSError('blocked')
            return {'chart': {'result': [{'meta': {'regularMarketPrice': 36.2, 'currency': 'CAD'}, 'timestamp': [1765324800],
                                          'indicators': {'quote': [{'close': [36.1]}]}}]}}
        if 'bankofcanada' in url:
            return {'observations': [{'d': '2026-12-10', 'FXUSDCAD': {'v': '1.3800'}}]}
        raise AssertionError(url)

    def test_fetch_store_and_fallback_with_tickers_only(self):
        self.urls = []
        results = quotes.fetch_all(self.fake_get)
        self.assertEqual(results['USD-CAD']['source'], 'bank-of-canada')
        self.assertEqual(results['BTC-CAD']['price_micros'], 68513070000)
        for url in self.urls:
            self.assertRegex(url, r'^https://(api\.kraken\.com|query1\.finance\.yahoo\.com|www\.bankofcanada\.ca)/')
            self.assertNotRegex(url.lower(), r'p0001|account|person|amount')
        with LedgerDB(':memory:') as db:
            stored = quotes.store(db, results)
            self.assertEqual(sorted(stored), ['BTC-CAD', 'ETH-CAD', 'USD-CAD', 'XEQT.TO'])
            self.assertEqual(db.connection.execute("SELECT close_micros FROM prices WHERE symbol='XEQT.TO'").fetchone()[0], 36100000)


if __name__ == '__main__':
    unittest.main()


class CliTests(unittest.TestCase):
    def test_flow_and_action_commands_and_show(self):
        import argparse
        from finance.commands import networth
        with tempfile.TemporaryDirectory() as directory, LedgerDB(Path(os.path.realpath(directory)) / 'l.sqlite3') as db:
            wealth.add_account(db, 'syn-tfsa', 'SyntheticBroker', 'Synthetic TFSA', 'TFSA')
            ns = lambda **kw: argparse.Namespace(person='P0001', **kw)
            flow = networth.run(db, ns(command='flow-add', account='syn-tfsa', date='2030-01-02', amount='12.34', kind='contribution', payer='self',
                                        from_account=None, tax_year=None, note=None, confirmed=False))['id']
            action = networth.run(db, ns(command='action-add', title='Do it', date='2030-01-03', label=None, done=False))['id']
            networth.run(db, ns(command='action-set', id=action, title=None, date=None, label=None, state='done'))
            shown = networth.run(db, ns(command='show'))
            self.assertEqual(shown['flows'][0]['amount_minor'], 1234)
            self.assertEqual(shown['actions'][0]['state'], 'done')
            networth.run(db, ns(command='flow-remove', id=flow))
            self.assertEqual(networth.run(db, ns(command='show'))['flows'], [])


class SettingsTests(unittest.TestCase):
    def test_settings_validate_set_and_clear(self):
        with tempfile.TemporaryDirectory() as directory, LedgerDB(Path(os.path.realpath(directory)) / 'l.sqlite3') as db:
            wealth.set_settings(db, 'P0001', {'timezone': 'America/Vancouver', 'employer_name': 'Example Co', 'equity_target_bp': 3000})
            self.assertEqual(wealth.settings_for(db, 'P0001'), {'timezone': 'America/Vancouver', 'employer_name': 'Example Co', 'equity_target_bp': '3000'})
            for bad in ({'timezone': 'Mars/Olympus'}, {'equity_target_bp': 20000}, {'nickname': 'x'}):
                with self.assertRaises(WealthError):
                    wealth.set_settings(db, 'P0001', bad)
            wealth.set_settings(db, 'P0001', {'employer_name': ''})
            self.assertNotIn('employer_name', wealth.settings_for(db, 'P0001'))

    def test_credit_limits_are_dated_owned_and_audited(self):
        with tempfile.TemporaryDirectory() as directory, LedgerDB(Path(os.path.realpath(directory)) / 'l.sqlite3') as db:
            wealth.add_account(db, 'syn-card', 'SyntheticBank', 'Synthetic Visa', 'CARD')
            wealth.set_credit_limit(db, 'P0001', 'syn-card', 2000_00, '2030-01-01')
            wealth.set_credit_limit(db, 'P0001', 'syn-card', 3000_00, '2030-06-01')
            wealth.set_credit_limit(db, 'P0001', 'syn-card', 3500_00, '2030-06-01')
            rows = db.connection.execute('SELECT effective_from, limit_minor FROM credit_limits ORDER BY effective_from').fetchall()
            self.assertEqual([tuple(r) for r in rows], [('2030-01-01', 2000_00), ('2030-06-01', 3500_00)])
            for bad in ((0, '2030-01-01'), (100, 'soon'), ('100', '2030-01-01')):
                with self.assertRaises(WealthError):
                    wealth.set_credit_limit(db, 'P0001', 'syn-card', *bad)
            other = wealth.add_person(db, 'Other')
            with self.assertRaises(WealthError):
                wealth.set_credit_limit(db, other, 'syn-card', 100, '2030-01-01')
            wealth.set_credit_limit(db, 'P0001', 'syn-card', None, '2030-01-01', remove=True)
            with self.assertRaises(WealthError):
                wealth.set_credit_limit(db, 'P0001', 'syn-card', None, '2030-01-01', remove=True)
            events = db.connection.execute("SELECT action FROM wealth_events WHERE entity='credit_limit' ORDER BY id").fetchall()
            self.assertEqual([r[0] for r in events], ['set', 'set', 'set', 'remove'])

    def test_statement_waivers_settle_months_without_statements(self):
        with tempfile.TemporaryDirectory() as directory, LedgerDB(Path(os.path.realpath(directory)) / 'l.sqlite3') as db:
            wealth.add_account(db, 'syn-card', 'SyntheticBank', 'Synthetic Visa', 'CARD')
            wealth.set_statement_waiver(db, 'P0001', 'syn-card', '2030-11', 'no_activity')
            wealth.set_statement_waiver(db, 'P0001', 'syn-card', '2030-11', 'other', 'Closed for a month')
            self.assertEqual(tuple(db.connection.execute('SELECT period, reason, note FROM statement_waivers').fetchone()), ('2030-11', 'other', 'Closed for a month'))
            for bad in (('2030-13', 'no_activity', None), ('2030-11', 'lost', None), ('2030-10', 'other', '')):
                with self.assertRaises(WealthError):
                    wealth.set_statement_waiver(db, 'P0001', 'syn-card', *bad)
            with self.assertRaises(WealthError):
                wealth.set_statement_waiver(db, wealth.add_person(db, 'Other'), 'syn-card', '2030-11', 'no_activity')
            wealth.set_statement_waiver(db, 'P0001', 'syn-card', '2030-11', remove=True)
            self.assertIsNone(db.connection.execute('SELECT 1 FROM statement_waivers').fetchone())

    def test_statement_snoozes_hold_a_month_until_a_day(self):
        with tempfile.TemporaryDirectory() as directory, LedgerDB(Path(os.path.realpath(directory)) / 'l.sqlite3') as db:
            wealth.add_account(db, 'syn-card', 'SyntheticBank', 'Synthetic Visa', 'CARD')
            rows = lambda: [tuple(r) for r in db.connection.execute('SELECT period, until FROM statement_snoozes')]
            wealth.set_statement_snooze(db, 'P0001', 'syn-card', '2030-11', '2030-12-03')
            wealth.set_statement_snooze(db, 'P0001', 'syn-card', '2030-11', '2030-12-09')
            self.assertEqual(rows(), [('2030-11', '2030-12-09')])
            for bad in (('2030-13', '2030-12-09'), ('2030-11', None), ('2030-11', '2030-02-30'), ('2030-11', '2030-10-31')):
                with self.assertRaises(WealthError):
                    wealth.set_statement_snooze(db, 'P0001', 'syn-card', *bad)
            with self.assertRaises(WealthError):
                wealth.set_statement_snooze(db, wealth.add_person(db, 'Other'), 'syn-card', '2030-11', '2030-12-09')
            wealth.set_statement_snooze(db, 'P0001', 'syn-card', '2030-11', remove=True)
            with self.assertRaises(WealthError):
                wealth.set_statement_snooze(db, 'P0001', 'syn-card', '2030-11', remove=True)
            # Settling a month ends its snooze, and a settled month can't be snoozed.
            wealth.set_statement_snooze(db, 'P0001', 'syn-card', '2030-11', '2030-12-09')
            wealth.set_statement_waiver(db, 'P0001', 'syn-card', '2030-11', 'no_activity')
            self.assertEqual(rows(), [])
            with self.assertRaises(WealthError):
                wealth.set_statement_snooze(db, 'P0001', 'syn-card', '2030-11', '2030-12-09')

    def test_holding_name_needs_owned_plan_and_room_takes_today(self):
        with tempfile.TemporaryDirectory() as directory, LedgerDB(Path(os.path.realpath(directory)) / 'l.sqlite3') as db:
            wealth.add_account(db, 'syn-fund', 'SyntheticInsurer', 'Synthetic Group RRSP', 'GROUP_RRSP')
            wealth.set_holding_name(db, 'P0001', 'syn-fund', 'Synthetic Target Fund')
            self.assertEqual(db.connection.execute("SELECT holding_name FROM account_plans WHERE account_id='syn-fund'").fetchone()[0], 'Synthetic Target Fund')
            other = wealth.add_person(db, 'Other')
            with self.assertRaises(WealthError):
                wealth.set_holding_name(db, other, 'syn-fund', 'x')
            self.assertEqual(wealth.room_summary(db, 'P0001', wealth.parse_day('2030-01-02'))['today'], '2030-01-02')
