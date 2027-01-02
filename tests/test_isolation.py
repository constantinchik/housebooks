"""Two people in one ledger (Slice 2): the database shows each viewer only their own rows (plus
what was granted), and finance-api refuses writes to someone else's. Synthetic data only."""
import os
from pathlib import Path
import tempfile
import unittest

from finance.server import api
from finance.household import groups, owners
from finance.sorting import names
from finance.ledger import pg
from finance.networth import wealth
from finance.ledger.database import LedgerDB
from finance.ledger.workflows import propose_links

READER = 'rls_reader'  # stands in for finance_web: not the table owner, so policies apply (tests/pgsetup.py creates it)


def ledger(path):
    with LedgerDB(path) as db:
        wealth.set_person(db, 'P0001', display_name='Alex', authentik_sub='sub-alex')
        sam = wealth.add_person(db, 'Sam', authentik_sub='sub-sam')
        wealth.add_account(db, 'alex-card', 'SynBank', 'Alex Card', 'CARD')
        wealth.add_account(db, 'sam-card', 'SynBank', 'Sam Card', 'CARD', person_id=sam)
        db.connection.execute("DELETE FROM account_owners WHERE account_id='sam-card' AND person_id='P0001'")
        for i, (account, description) in enumerate([('alex-card', 'SYNTHETIC CAFE'), ('alex-card', 'SYNTHETIC GROCER'),
                                                     ('sam-card', 'SYNTHETIC CAFE'), ('sam-card', 'SYNTHETIC PHARMACY')]):
            db.insert('transactions', {'id': f's{i}', 'date': f'2030-01-0{i + 1}', 'description': description, 'amount': '10.00',
                                       'currency': 'CAD', 'kind': 'spending', 'accepted_category': None, 'status': 'needs_review',
                                       'raw': {'i': i}, 'provenance': []}, account=account)
        groups.create(db, name='Trip', transaction_ids=['T0001'])
        groups.create(db, name='Trip', transaction_ids=['T0003'], person_id=sam)  # same name, another person
        names.rename_merchant(db, 'T0001', 'Alex cafe name', reason='t', person='P0001')
        names.rename_merchant(db, 'T0003', 'Sam cafe name', reason='t', person=sam)
        wealth.create_action(db, sam, 'Sam private action')
        return sam


class IsolationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(os.path.realpath(self.directory.name)) / 'ledger'
        self.sam = ledger(self.path)
        self.url = pg.resolve(self.path, create=False)
        admin = pg.connect(self.url)
        admin.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}')
        admin.close()

    def tearDown(self):
        self.directory.cleanup()

    def read(self, subject, sql, view=''):
        connection = pg.connect(self.url)
        try:
            connection.execute('BEGIN')
            connection.execute(f'SET LOCAL ROLE {READER}')
            connection.execute("SELECT set_config('finance.subject', ?, true)", (subject,))
            connection.execute("SELECT set_config('finance.view', ?, true)", (view,))
            return [tuple(r) for r in connection.execute(sql)]
        finally:
            connection.rollback()
            connection.close()

    def test_each_viewer_reads_only_their_own_rows(self):
        for subject, accounts, merchant_name, people in [('sub-alex', ['alex-card'], 'Alex cafe name', ['P0001']),
                                                         ('sub-sam', ['sam-card'], 'Sam cafe name', [self.sam])]:
            self.assertEqual([r[0] for r in self.read(subject, 'SELECT DISTINCT account_id FROM transactions ORDER BY 1')], accounts)
            self.assertEqual([r[0] for r in self.read(subject, 'SELECT id FROM accounts ORDER BY 1')], accounts)
            self.assertEqual([r[0] for r in self.read(subject, 'SELECT name FROM merchant_names')], [merchant_name])
            self.assertEqual([r[0] for r in self.read(subject, 'SELECT id FROM people ORDER BY 1')], people)
            self.assertEqual(len(self.read(subject, 'SELECT * FROM groups')), 1)
            self.assertEqual(len(self.read(subject, 'SELECT * FROM group_transactions')), 1)
            self.assertEqual(self.read(subject, 'SELECT COUNT(*) FROM monthly_transactions'), [(2,)])  # the view applies the viewer's policies
        self.assertEqual(self.read('sub-alex', 'SELECT title FROM actions'), [])
        self.assertEqual(self.read('stranger', 'SELECT COUNT(*) FROM transactions'), [(0,)])
        self.assertEqual(self.read('', 'SELECT COUNT(*) FROM people'), [(0,)])

    def test_statement_snoozes_are_private_to_the_account_owner(self):
        with LedgerDB(self.path, create=False) as db:
            wealth.set_statement_snooze(db, self.sam, 'sam-card', '2030-01', '2030-02-05')
        sql = 'SELECT account_id FROM statement_snoozes'
        self.assertEqual(self.read('sub-sam', sql), [('sam-card',)])
        self.assertEqual(self.read('sub-alex', sql), [])

    def test_a_grant_shows_the_other_person_and_nothing_else(self):
        with LedgerDB(self.path, create=False) as db:
            wealth.grant(db, 'P0001', self.sam, 'view')
        count = 'SELECT COUNT(*) FROM transactions'
        self.assertEqual(self.read('sub-alex', count), [(2,)])  # still only Alex's until Alex switches
        self.assertEqual(self.read('sub-alex', 'SELECT DISTINCT account_id FROM transactions', self.sam), [('sam-card',)])
        self.assertEqual(self.read('sub-alex', count, 'household'), [(4,)])
        self.assertEqual(self.read('sub-alex', 'SELECT COUNT(*) FROM people'), [(2,)])  # the switcher lists both
        self.assertEqual(self.read('sub-sam', 'SELECT DISTINCT account_id FROM transactions', 'P0001'), [('sam-card',)])  # no grant: own rows
        self.assertEqual(self.read('sub-sam', count, 'household'), [(2,)])
        self.assertEqual(self.read('stranger', count, 'household'), [(0,)])
        self.assertEqual(self.read('sub-sam', 'SELECT COUNT(*) FROM transactions'), [(2,)])  # grants are one-way

    def test_account_numbers_are_read_only_by_those_who_see_the_account(self):
        with LedgerDB(self.path, create=False) as db:
            db.connection.execute("INSERT INTO account_numbers(account_id,ending) VALUES('alex-card','1111'),('sam-card','2222')")
        sql = 'SELECT ending FROM account_numbers'
        self.assertEqual(self.read('sub-alex', sql), [('1111',)])
        self.assertEqual(self.read('sub-sam', sql), [('2222',)])
        self.assertEqual(self.read('stranger', sql), [])

    def test_the_api_refuses_writes_to_someone_elses_rows(self):
        status, _ = api.handle('/transactions/override', {'id': 'T0003', 'scope': 'transaction', 'category': 'Fun', 'reason': 'x', 'subject': 'sub-sam'}, self.path)
        self.assertEqual(status, 200)
        with self.assertRaises(owners.AccessError):
            api.handle('/transactions/override', {'id': 'T0001', 'scope': 'transaction', 'category': 'Fun', 'reason': 'x', 'subject': 'sub-sam'}, self.path)
        # A merchant-wide change by Alex reaches only Alex's rows of that merchant.
        status, result = api.handle('/transactions/override', {'id': 'T0001', 'scope': 'merchant', 'category': 'Food & Drink', 'reason': 'x', 'subject': 'sub-alex'}, self.path)
        self.assertEqual([c['id'] for c in result['changed']], ['T0001'])
        with self.assertRaises(owners.AccessError):
            api.handle('/groups/add', {'id': 'G0001', 'transactions': ['T0004'], 'subject': 'sub-sam'}, self.path)  # Alex's group
        with self.assertRaises(owners.AccessError):
            api.handle('/groups/add', {'id': 'G0002', 'transactions': ['T0001'], 'subject': 'sub-sam'}, self.path)  # Alex's row
        status, created = api.handle('/groups/create', {'name': 'Pharmacy', 'transactions': ['T0004'], 'subject': 'sub-sam'}, self.path)
        with LedgerDB(self.path, create=False) as db:
            self.assertEqual(db.connection.execute('SELECT person_id FROM groups WHERE id=?', (created['id'],)).fetchone()[0], self.sam)
        with self.assertRaises(owners.AccessError):
            api.handle('/wealth/action-create', {'person_id': 'P0001', 'title': 'x', 'subject': 'sub-sam'}, self.path)
        with self.assertRaises(owners.AccessError):
            api.handle('/transactions/rename', {'id': 'T0001', 'name': 'x', 'reason': 'x', 'subject': 'stranger'}, self.path)

    def test_an_edit_grant_allows_writes_and_names_stay_with_the_row_owner(self):
        with LedgerDB(self.path, create=False) as db:
            wealth.grant(db, self.sam, 'P0001', 'edit')
        status, result = api.handle('/transactions/rename', {'id': 'T0001', 'scope': 'merchant_rule', 'name': 'Shared cafe', 'reason': 'x', 'subject': 'sub-sam'}, self.path)
        self.assertEqual(status, 200)
        with LedgerDB(self.path, create=False) as db:
            rows = dict(db.connection.execute("SELECT person_id, name FROM merchant_names WHERE merchant_key='SYNTHETIC CAFE'").fetchall())
        self.assertEqual(rows, {'P0001': 'Shared cafe', self.sam: 'Sam cafe name'})

    def test_view_access_reads_contribution_room_and_no_access_does_not(self):
        room = lambda subject, person: api.handle('/wealth/room', {'person_id': person, 'subject': subject, 'today': '2030-01-05'}, self.path)
        with self.assertRaises(owners.AccessError):
            room('sub-alex', self.sam)
        with LedgerDB(self.path, create=False) as db:
            wealth.grant(db, 'P0001', self.sam, 'view')
        self.assertEqual(room('sub-alex', self.sam)[0], 200)
        with self.assertRaises(owners.AccessError):
            api.handle('/wealth/settings', {'person_id': self.sam, 'settings': {'timezone': 'UTC'}, 'subject': 'sub-alex'}, self.path)

    def test_a_receipt_never_reaches_someone_elses_charge(self):
        receipt = {'date': '2030-01-01', 'amount': '10.00', 'currency': 'CAD', 'merchant': 'Synthetic Cafe', 'reference': None,
                   'kind': 'paid_receipt', 'status': 'parsed', 'purpose': None, 'source': None}
        def linked(db):
            return {tuple(r) for r in db.connection.execute('SELECT record_id, transaction_id FROM links')}
        with LedgerDB(self.path, create=False) as db:
            alexs = db.insert('records', {'id': 'alex-receipt', **receipt})
            sams = db.insert('records', {'id': 'sam-receipt', **receipt, 'date': '2030-01-03'})
            db.connection.execute("INSERT INTO sources(id,account_id,kind,period,filename,archive_path,sha256,metadata_json) "
                                  "VALUES(1,'sam-card','Evidence','2030-01','m.json','m.json',?,'{}')", ('0' * 64,))
            db.connection.execute('INSERT INTO record_sources VALUES(?,1)', (sams,))
            # Matches only Sam's pharmacy charge (T0004), so it stays unlinked.
            pharmacy = db.insert('records', {'id': 'alex-pharmacy', **receipt, 'date': '2030-01-04', 'merchant': 'Pharmacy'})
            propose_links(db)
            self.assertEqual(linked(db), {(alexs, 'T0001'), (sams, 'T0003')})  # same merchant and amount, days apart
            with self.assertRaises(owners.AccessError):
                owners.require_record(db, self.sam, alexs)
            unfiled = db.insert('records', {'id': 'unfiled', **receipt, 'merchant': 'Elsewhere'})
            with self.assertRaises(owners.AccessError):
                owners.require_record(db, self.sam, unfiled)
            # A joint account is both people's, so Alex's receipt may match a charge on it.
            db.connection.execute("INSERT INTO account_owners(account_id,person_id,share_bp) VALUES('sam-card','P0001',5000)")
            propose_links(db)
            self.assertIn((pharmacy, 'T0004'), linked(db))
        self.assertEqual(self.read('sub-sam', 'SELECT id FROM records ORDER BY 1'), [(sams,), (pharmacy,)])

    def test_two_people_on_one_booking_each_get_a_trip(self):
        from finance.mail.purchase_import import put_trip
        travel = {'provider': 'Synthetic Air', 'reference': 'ABC123', 'destination': 'Toronto', 'start': '2030-02-01', 'end': '2030-02-05'}
        record = {'date': None, 'amount': None, 'currency': None, 'merchant': 'Synthetic Air', 'reference': 'ABC123', 'kind': 'travel_booking',
                  'status': 'parsed', 'purpose': None, 'source': None}
        with LedgerDB(self.path, create=False) as db:
            mine, theirs = (db.insert('records', {'id': i, **record}) for i in ('a', 'b'))
            self.assertEqual([put_trip(db, mine, travel), put_trip(db, theirs, travel, self.sam)], [1, 1])
            self.assertEqual(sorted(r[0] for r in db.connection.execute('SELECT g.person_id FROM travel_bookings b JOIN groups g ON g.id=b.group_id')),
                             ['P0001', self.sam])

    def test_each_persons_rules_categorize_only_their_own_accounts(self):
        from finance.sorting.categorize import plan_categories
        from finance.sorting.merchants import validate_rules
        from finance.sorting.rules import DbRules, accounts_of, documents_for_accounts
        with LedgerDB(self.path, create=False) as db:
            DbRules(db, 'P0001').write({'about': 'synthetic', 'rules': [{'merchant': 'SYNTHETIC CAFE', 'category': 'Food & Drink', 'reason': 'Alex cafe'}]})
            self.assertEqual(accounts_of(db, 'P0001'), ['alex-card'])
            plan = plan_categories(db, validate_rules(DbRules(db, 'P0001').document()), accounts=accounts_of(db, 'P0001'))
            self.assertEqual(sorted(c['id'] for c in plan['changes'] if c['source'] == 'rule'), ['T0001'])
            documents = documents_for_accounts(db, ['alex-card', 'sam-card'])
            self.assertEqual(len(documents['alex-card']['rules']), 1)
            self.assertEqual(documents['sam-card']['rules'], [])
            with self.assertRaises(ValueError):  # never stored invalid
                DbRules(db, self.sam).write({'rules': [{'category': 'Nope'}]})
            with self.assertRaises(owners.AccessError):
                api.handle('/rules/remove', {'person_id': 'P0001', 'index': 0, 'sha256': DbRules(db, 'P0001').sha(), 'subject': 'sub-sam'}, self.path)

    def test_onboarding_commands_link_a_person_and_grants_can_be_revoked(self):
        import subprocess, sys, json as _json
        repo = Path(__file__).resolve().parents[1]
        run = lambda *args: _json.loads(subprocess.run([sys.executable, '-m', 'finance', 'networth', '--db', str(self.path), *args],
                                                       cwd=repo, check=True, capture_output=True, text=True).stdout)
        added = run('person-add', 'Pat', '--sub', 'sub-pat')['person']
        self.assertEqual(added, 'P0003')
        with self.assertRaises(subprocess.CalledProcessError):
            run('person-add', 'Again', '--sub', 'sub-pat')  # one person per sign-in
        run('grant', 'P0003', 'P0001')
        self.assertEqual(self.read('sub-pat', 'SELECT COUNT(*) FROM transactions', 'P0001'), [(2,)])  # Alex's two rows, read-only
        people = run('people')
        self.assertEqual([p['id'] for p in people['people']], ['P0001', 'P0002', 'P0003'])
        self.assertIn({'viewer_id': 'P0003', 'subject_id': 'P0001', 'level': 'view'}, people['grants'])
        run('revoke', 'P0003', 'P0001')
        self.assertEqual(self.read('sub-pat', 'SELECT COUNT(*) FROM transactions', 'P0001'), [(0,)])


if __name__ == '__main__':
    unittest.main()
