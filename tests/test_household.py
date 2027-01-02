"""Several people running their own finances (Slices 6-8): joining, the admin's switches, sharing, uploaded
statements, rule editing and Gmail connections. Synthetic data only; no network."""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from finance.household import account_settings, admin, groups
from finance.server import api
from finance.mail import google_mail
from finance.sorting import names
from finance.ledger import pg
from finance.statements import uploads
from finance.services import vault
from finance.networth import wealth
from finance.ledger.database import LedgerDB, backup_tables, restore_backup
from finance.household.owners import AccessError
from finance.sorting.rules import DbRules
from finance.ledger.storage import write_json
from statement_fixtures import bank, card, pdf, wallet

READER = 'rls_reader'
CSV = 'Transaction Date,Details,Money Out,Money In,Balance\n2030-01-05,SYN CAFE,10.00,,90.00\n2030-01-05,SYN CAFE,10.00,,80.00\n2030-02-03,PAYROLL,,500.00,580.00\n'


class Household(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.directory.name))
        self.path = self.root / 'ledger'
        (self.root / 'key').write_text('k' * 48)
        environment = patch.dict(os.environ, {'FINANCE_PRIVATE_DIR': str(self.root / 'private'), 'FINANCE_SECRETS_KEY_FILE': str(self.root / 'key')})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop('TYPESAFE_API_KEY', None)
        with LedgerDB(self.path) as db:
            wealth.set_person(db, 'P0001', display_name='Alex', authentik_sub='sub-alex')
            self.sam = wealth.add_person(db, 'Sam', authentik_sub='sub-sam')

    def tearDown(self):
        self.directory.cleanup()

    def call(self, subject, route, **body):
        return api.handle(route, {**body, 'subject': subject, 'actor': 'tester'}, self.path)[1]

    def db(self):
        return LedgerDB(self.path, create=False)

    def account(self, name='Everyday', institution='CIBC', plan='CASH', subject='sub-sam'):
        return self.call(subject, '/accounts/create', name=name, institution=institution, plan=plan)['id']

    def upload(self, account, filename, content, subject='sub-sam'):
        return self.call(subject, '/uploads/add', account_id=account, filename=filename, data_base64=base64.b64encode(content).decode())

    def pdf(self, pages):
        path = self.root / 'x.pdf'
        pdf(path, pages)
        return path.read_bytes()

    def count(self, table, where='true'):
        with self.db() as db:
            return db.connection.execute(f'SELECT COUNT(*) FROM {table} WHERE {where}').fetchone()[0]


class PeopleTests(Household):
    def test_new_people_start_with_every_switch_off_and_the_owner_is_admin(self):
        with self.db() as db:
            self.assertEqual([tuple(r) for r in db.connection.execute('SELECT id,is_admin,active,ai_parsing,gmail_import FROM people ORDER BY id')],
                             [('P0001', 1, 1, 1, 1), (self.sam, 0, 1, 0, 0)])

    def test_asking_to_join_waits_for_the_admin(self):
        with self.assertRaises(AccessError):
            self.call('sub-kim', '/accounts/create', name='x', institution='y', plan='CASH')
        self.call('sub-kim', '/people/join', name='Kim')
        with self.assertRaises(AccessError):
            self.call('sub-sam', '/people/answer', request='sub-kim', approve=True)
        kim = self.call('sub-alex', '/people/answer', request='sub-kim', approve=True)['person_id']
        self.assertEqual(self.count('people', f"id='{kim}' AND username='tester' AND ai_parsing=0 AND gmail_import=0 AND is_admin=0"), 1)
        self.assertEqual(self.count('join_requests'), 0)
        self.account(subject='sub-kim')
        with self.assertRaises(ValueError):
            self.call('sub-kim', '/people/join', name='Kim')

    def test_a_dismissed_request_stays_dismissed(self):
        self.call('sub-kim', '/people/join', name='Kim')
        self.call('sub-alex', '/people/answer', request='sub-kim', approve=False)
        self.call('sub-kim', '/people/join', name='Kim again')
        self.assertEqual(self.count('join_requests', "state='dismissed'"), 1)

    def test_only_admins_change_people_and_never_lock_themselves_out(self):
        with self.assertRaises(AccessError):
            self.call('sub-sam', '/people/update', person_id=self.sam, fields={'ai_parsing': True})
        for fields in ({'is_admin': False}, {'active': False}):
            with self.assertRaises(ValueError):
                self.call('sub-alex', '/people/update', person_id='P0001', fields=fields)
        self.call('sub-alex', '/people/update', person_id=self.sam, fields={'gmail_import': True, 'active': False})
        with self.assertRaises(AccessError):  # paused
            self.account()
        with self.db() as db:
            self.assertFalse(admin.allowed(db, self.sam, 'gmail_import'))

    def test_sharing_is_the_owners_choice_not_the_admins(self):
        self.call('sub-sam', '/people/share', viewer_id='P0001', level='view')
        self.assertEqual(self.count('access_grants', f"viewer_id='P0001' AND subject_id='{self.sam}' AND level='view'"), 1)
        self.call('sub-alex', '/people/share', viewer_id=self.sam, level='edit')  # Alex shares Alex's data; there is no way to name a third party
        self.call('sub-sam', '/people/share', viewer_id='P0001', level=None)
        self.assertEqual(self.count('access_grants', "viewer_id='P0001'"), 0)

    def test_the_web_role_sees_no_secrets_and_only_admins_see_requests(self):
        self.call('sub-kim', '/people/join', name='Kim')
        with self.db() as db:
            vault.put(db, 'typesafe-key', 'secret-value')
            db.connection.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}')
            self.assertNotIn('secret-value', db.connection.execute('SELECT ciphertext FROM secrets').fetchone()[0])

        def read(subject, sql):
            connection = pg.connect(pg.resolve(self.path, create=False))
            try:
                connection.execute('BEGIN')
                connection.execute(f'SET LOCAL ROLE {READER}')
                connection.execute("SELECT set_config('finance.subject', ?, true)", (subject,))
                return [tuple(r) for r in connection.execute(sql)]
            finally:
                connection.rollback()
                connection.close()
        self.assertEqual(read('sub-alex', 'SELECT * FROM secrets'), [])
        self.assertEqual(read('sub-alex', 'SELECT display_name FROM join_requests'), [('Kim',)])
        self.assertEqual(read('sub-sam', 'SELECT display_name FROM join_requests'), [])
        self.assertEqual(len(read('sub-alex', 'SELECT * FROM finance_admin_people()')), 2)
        self.assertEqual(read('sub-sam', 'SELECT * FROM finance_admin_people()'), [])
        self.assertEqual(read('sub-sam', 'SELECT display_name FROM finance_directory()'), [('Alex',), ('Sam',)])
        self.assertEqual(read('sub-kim', 'SELECT * FROM finance_directory()'), [])


class UploadTests(Household):
    def test_a_supported_pdf_is_previewed_then_imported_once(self):
        account = self.account()
        content = self.pdf(bank('cibc-chequing'))
        found = self.upload(account, '../../dec statement.pdf', content)
        self.assertEqual((found['status'], found['format'], found['new'], found['closing_minor']), ('ready', 'CIBC bank account', 3, 26500))
        self.assertEqual(self.count('transactions'), 0)
        with self.assertRaises(AccessError):
            self.call('sub-alex', '/uploads/import', id=found['id'])
        done = self.call('sub-sam', '/uploads/import', id=found['id'])
        self.assertEqual((done['status'], done['added']), ('imported', 3))
        self.assertEqual(self.count('statement_documents'), 1)
        self.assertEqual(self.count('statement_uploads', "path LIKE '%..%'"), 0)
        with self.assertRaisesRegex(ValueError, 'already imported'):
            self.upload(account, 'again.pdf', content)

    def test_a_statement_for_another_bank_is_refused(self):
        pages = bank('cibc-chequing')
        pages[0]['words'].append([50, 10, 80, 18, 'CIBC', 0, 0, 0])
        found = self.upload(self.account(institution='RBC Royal Bank'), 'a.pdf', self.pdf(pages))
        self.assertEqual(found['status'], 'problem')
        self.assertIn('right account', found['reason'])
        found = self.upload(self.account(institution='RBC Royal Bank'), 'b.pdf', self.pdf(bank('rbc-chequing')))
        self.assertEqual(found['status'], 'ready', found)

    def test_nobody_uploads_to_someone_elses_account(self):
        with self.assertRaises(AccessError):
            self.upload(self.account(), 'a.csv', CSV.encode(), subject='sub-alex')

    def test_shakepay_card_and_wallet_import_together(self):
        card_account, wallet_account = self.account('Card', 'Shakepay', 'PREPAID_CARD'), self.account('Wallet', 'Shakepay', 'CRYPTO')
        alone = self.upload(card_account, 'card.pdf', self.pdf(card()))
        self.assertEqual(alone['status'], 'problem')
        self.assertIn('same month', alone['reason'])
        both = self.upload(wallet_account, 'wallet.pdf', self.pdf(wallet()))
        self.assertEqual((both['status'], both['with_upload']), ('ready', alone['id']))
        self.call('sub-sam', '/uploads/import', id=both['id'])
        self.assertEqual(self.count('statement_uploads', "status='imported'"), 2)
        self.assertEqual(self.count('statement_documents'), 2)

    def test_statements_imported_before_uploads_get_one_upload_each(self):
        account, card_account, wallet_account = self.account(), self.account('Card', 'Shakepay', 'PREPAID_CARD'), self.account('Wallet', 'Shakepay', 'CRYPTO')
        content = self.pdf(bank('cibc-chequing'))
        self.call('sub-sam', '/uploads/import', id=self.upload(account, 'dec.pdf', content)['id'])
        self.upload(card_account, 'card.pdf', self.pdf(card()))
        self.call('sub-sam', '/uploads/import', id=self.upload(wallet_account, 'wallet.pdf', self.pdf(wallet()))['id'])
        tables = ('transactions', 'sources', 'statement_documents', 'statement_rows', 'transaction_sources')
        before = [self.count(t) for t in tables]
        with self.db() as db:
            self.assertEqual((uploads.backfill(db)['already'], uploads.backfill(db)['added']), (3, []))
            db.connection.execute('DELETE FROM upload_questions'); db.connection.execute('DELETE FROM statement_uploads')
            dry = uploads.backfill(db)
            self.assertEqual((len(dry['added']), dry['left_out']), (3, []))
            self.assertEqual(db.connection.execute('SELECT COUNT(*) FROM statement_uploads').fetchone()[0], 0)
            self.assertEqual(len(uploads.backfill(db, apply=True)['added']), 3)
            again = uploads.backfill(db, apply=True)
            self.assertEqual((again['added'], again['already']), ([], 3))
            row = db.connection.execute("SELECT * FROM statement_uploads WHERE account_id=?", (account,)).fetchone()
            self.assertEqual((row['status'], row['person_id'], json.loads(row['detail_json'])['added']), ('imported', self.sam, 3))
            self.assertEqual(Path(row['path']).read_bytes(), content)
        self.assertEqual([self.count(t) for t in tables], before)
        with self.assertRaisesRegex(ValueError, 'already imported'):
            self.upload(account, 'again.pdf', content)

    def test_a_file_that_reads_differently_from_the_ledger_is_left_out(self):
        self.call('sub-sam', '/uploads/import', id=self.upload(self.account(), 'dec.pdf', self.pdf(bank('cibc-chequing')))['id'])
        with self.db() as db:
            db.connection.execute('DELETE FROM upload_questions'); db.connection.execute('DELETE FROM statement_uploads')
            with patch.object(uploads, '_shown', return_value=(uploads.Counter({'other': 1}), None, None)):
                result = uploads.backfill(db, apply=True)
            with patch.object(uploads, '_shown', side_effect=uploads.ParseError('new layout')):  # known by its bytes, so still added
                self.assertEqual([a['not_read_again'] for a in uploads.backfill(db)['added']], ['new layout'])
            # The first importer kept no statement: its rows are found through their transactions, but not without a readable file.
            db.connection.execute('TRUNCATE statement_documents CASCADE')
            with patch.object(uploads, '_shown', return_value=(uploads._kept(db, [1])[0], '2030-01-01', '2030-01-31')):
                old = uploads.backfill(db)['added'][0]
            self.assertEqual((old['start'], old['end'], old['added']), ('2030-01-01', '2030-01-31', 3))
            with patch.object(uploads, '_shown', side_effect=uploads.ParseError('new layout')):
                self.assertEqual(uploads.backfill(db)['added'], [])
            self.assertEqual(result['added'], [])
            self.assertIn('1 rows not in the ledger, 3 no longer read', result['left_out'][0]['reason'])
            self.assertEqual(db.connection.execute('SELECT COUNT(*) FROM statement_uploads').fetchone()[0], 0)

    def test_csv_columns_are_asked_once_and_each_month_becomes_a_statement(self):
        account = self.account(institution='Syn Credit Union')
        asked = self.upload(account, 'jan.csv', CSV.encode())
        self.assertEqual(asked['status'], 'needs_columns')
        self.assertEqual({k: asked['guess'][k] for k in ('date', 'description', 'out', 'in', 'balance', 'date_format')},
                         {'date': 0, 'description': 1, 'out': 2, 'in': 3, 'balance': 4, 'date_format': 'YYYY-MM-DD'})
        found = self.call('sub-sam', '/uploads/columns', id=asked['id'], columns=asked['guess'])
        self.assertEqual((found['status'], found['new'], found['opening_minor'], found['closing_minor']), ('ready', 3, 10000, 58000))
        self.call('sub-sam', '/uploads/import', id=found['id'])
        with self.db() as db:
            self.assertEqual([tuple(r) for r in db.connection.execute('SELECT period_start, period_end FROM statement_documents ORDER BY 1')],
                             [('2030-01-01', '2030-01-31'), ('2030-02-01', '2030-02-28')])
            self.assertEqual([tuple(r) for r in db.connection.execute('SELECT kind, SUM(amount_minor) FROM transactions GROUP BY 1 ORDER BY 1')],
                             [('income', -50000), ('spending', 2000)])
        # An overlapping download: remembered columns, known rows skipped, only the new one added.
        more = self.upload(account, 'feb.csv', (CSV + '2030-02-09,SYN BOOKS,20.00,,560.00\n').encode())
        self.assertEqual((more['status'], more['new'], more['existing'], more['lookalikes']), ('ready', 1, 3, 0))
        self.assertEqual(self.call('sub-sam', '/uploads/import', id=more['id'])['added'], 1)
        self.assertEqual(self.count('transactions'), 4)

    def test_same_day_and_amount_under_another_name_is_skipped_unless_asked(self):
        account = self.account(institution='Syn Credit Union')
        first = self.upload(account, 'a.csv', CSV.encode())
        self.call('sub-sam', '/uploads/columns', id=first['id'], columns=first['guess'])
        self.call('sub-sam', '/uploads/import', id=first['id'])
        renamed = self.upload(account, 'b.csv', CSV.replace('PAYROLL', 'DIRECT DEPOSIT').encode())
        self.assertEqual((renamed['new'], renamed['lookalikes']), (0, 1))
        self.assertEqual(self.call('sub-sam', '/uploads/import', id=renamed['id'], skip_lookalikes=False)['added'], 1)

    def test_csv_amount_signs_and_card_payments(self):
        account = self.account('Visa', 'Syn Credit Union', 'CARD')
        found = self.upload(account, 'v.csv', b'Date,Description,Amount\n01/15/2030,SYN SHOP,-25.50\n01/20/2030,PAYMENT THANK YOU,100.00\n01/22/2030,SYN SHOP REFUND,5.50\n')
        found = self.call('sub-sam', '/uploads/columns', id=found['id'], columns=found['guess'])
        self.assertEqual([(r['amount_minor'], r['kind']) for r in found['rows']], [(2550, 'spending'), (-10000, 'card_settlement'), (-550, 'spending')])
        flipped = self.call('sub-sam', '/uploads/columns', id=found['id'], columns={**{'date': 0, 'description': 1, 'amount': 2}, 'date_format': 'MM/DD/YYYY', 'has_header': True, 'positive': 'out'})
        self.assertEqual(flipped['rows'][0]['amount_minor'], -2550)
        with self.assertRaisesRegex(ValueError, 'not a'):
            self.call('sub-sam', '/uploads/columns', id=found['id'], columns={'date': 0, 'description': 1, 'amount': 2, 'date_format': 'DD/MM/YYYY', 'has_header': True})

    def test_ai_reads_only_for_people_switched_on_and_must_add_up(self):
        account = self.account(institution='Syn Credit Union')
        page = [{'number': 1, 'words': [[50, 50, 90, 58, 'Hello', 0, 0, 0]]}]
        found = self.upload(account, 'odd.pdf', self.pdf(page))
        self.assertEqual(found['status'], 'unreadable')
        rows = {'start': '2030-01-01', 'end': '2030-01-31', 'opening': '100.00', 'closing': '70.00',
                'rows': [{'date': '2030-01-03', 'description': 'SYN CAFE', 'amount': '10.00'}, {'date': '2030-01-04', 'description': 'SYN SHOP', 'amount': '20.00'}]}
        with self.db() as db:
            self.assertEqual(uploads.waiting_for_ai(db), [])
            with self.assertRaises(AccessError):
                uploads.propose(db, found['id'], rows)
        self.call('sub-alex', '/people/update', person_id=self.sam, fields={'ai_parsing': True})
        with self.db() as db:
            self.assertEqual([(u['id'], u['account_id'], u['person_id']) for u in uploads.waiting_for_ai(db)], [(found['id'], account, self.sam)])
            with self.assertRaisesRegex(ValueError, 'add up'):
                uploads.propose(db, found['id'], {**rows, 'closing': '71.00'})
            self.assertEqual(len(uploads.waiting_for_ai(db)), 1)
            self.assertEqual(uploads.propose(db, found['id'], rows)['status'], 'ready')
        self.assertEqual(self.count('transactions'), 0)  # still waits for Sam
        self.assertEqual(self.call('sub-sam', '/uploads/import', id=found['id'])['added'], 2)

    def test_dismissed_uploads_come_back_and_bad_files_are_refused(self):
        account = self.account(institution='Syn Credit Union')
        found = self.upload(account, 'a.csv', CSV.encode())
        self.assertEqual(self.call('sub-sam', '/uploads/dismiss', id=found['id'])['status'], 'dismissed')
        self.assertEqual(self.call('sub-sam', '/uploads/dismiss', id=found['id'], restore=True)['status'], 'needs_columns')
        for name, content in (('a.exe', b'MZ\x00\x01'), ('empty.csv', b''), ('photo.png', b'\x89PNG')):
            with self.assertRaises(ValueError):
                self.upload(account, name, content)
        self.assertEqual(self.upload(account, 'broken.pdf', b'%PDF-1.7 nonsense')['status'], 'unreadable')


class SettingsTests(Household):
    def test_rules_can_be_added_edited_moved_tested_and_applied(self):
        account = self.account(institution='Syn Credit Union')
        found = self.upload(account, 'a.csv', CSV.encode())
        self.call('sub-sam', '/uploads/columns', id=found['id'], columns=found['guess'])
        self.assertEqual(self.call('sub-sam', '/uploads/import', id=found['id'])['uncategorized'], 2)

        def sha():
            with self.db() as db:
                return DbRules(db, self.sam).sha()
        cafe = {'merchant': 'SYN CAFE', 'category': 'Food & Drink'}
        self.assertEqual(self.call('sub-sam', '/rules/test', rule=cafe)['count'], 2)
        self.call('sub-sam', '/rules/save', rule=cafe, sha256=sha())
        with self.assertRaisesRegex(ValueError, 'reload'):
            self.call('sub-sam', '/rules/save', rule=cafe, sha256='0' * 64)
        self.call('sub-sam', '/rules/save', rule={'pattern': 'payroll', 'kind': 'income'}, sha256=sha())
        self.call('sub-sam', '/rules/move', index=1, to=0, sha256=sha())
        with self.db() as db:
            self.assertEqual([r.get('merchant') or r['pattern'] for r in DbRules(db, self.sam).document()['rules']], ['SYN CAFE', 'payroll'])
        for bad in ({'pattern': '(', 'category': 'Fun'}, {'merchant': 'X', 'category': 'Nope'}, {**cafe, 'account': 'someone-elses'}):
            with self.assertRaises(ValueError):
                self.call('sub-sam', '/rules/save', rule=bad, sha256=sha())
        self.assertEqual(self.call('sub-sam', '/rules/apply')['changes'], 2)
        self.assertEqual(self.count('transactions', "accepted_category='C0002'"), 0)  # a count first, nothing written
        self.call('sub-sam', '/rules/apply', apply=True)
        self.assertEqual(self.count('transactions', "accepted_category='C0002'"), 2)
        with self.assertRaises(AccessError):
            self.call('sub-alex', '/rules/save', person_id=self.sam, rule=cafe, sha256=sha())

    def test_every_kind_of_account_takes_a_hand_entered_balance(self):
        def balance(plan, amount, currency='CAD'):
            return self.call('sub-sam', '/wealth/balance', person_id=self.sam, account_id=self.account(plan, 'Syn', plan), as_of='2030-01-31', amount_minor=amount, currency=currency)
        for plan in ('CASH', 'CARD', 'LOAN'):
            balance(plan, 12345)
        balance('CRYPTO', 150000000, 'BTC')
        balance('TFSA', 700000)
        self.assertEqual(self.count('account_balances'), 4)
        self.assertEqual(self.count('value_snapshots', 'value_minor=700000'), 1)
        for plan, amount, currency in (('CASH', 1, 'BTC'), ('LOAN', 1, 'USD'), ('TFSA', -5, 'CAD')):
            with self.assertRaises(ValueError):
                balance(plan, amount, currency)

    def test_each_migration_has_the_next_number(self):
        # Two branches can each add the same number; the one merged later takes the next.
        from finance.ledger.schema import BASELINE_VERSION, MIGRATIONS
        self.assertEqual([v for v, _ in MIGRATIONS], list(range(BASELINE_VERSION + 1, BASELINE_VERSION + 1 + len(MIGRATIONS))))

    def test_starting_on_an_older_ledger_backs_it_up_and_upgrades_it(self):
        from finance.ledger.schema import BASELINE_VERSION, LATEST_VERSION, MIGRATIONS, SCHEMA_ONLY, _SEED
        old = pg.resolve(self.root / 'old', create=True, empty=True)
        connection = pg.connect(old)
        connection.execute(SCHEMA_ONLY)
        connection.execute(_SEED)
        for version, sql in MIGRATIONS[:-1]:
            connection.execute(sql)
        connection.execute('DELETE FROM schema_migrations')
        for version in (BASELINE_VERSION, *(v for v, _ in MIGRATIONS[:-1])):
            connection.execute('INSERT INTO schema_migrations VALUES(?,?)', (version, 'x'))
        connection.close()
        with patch.dict(os.environ, {'FINANCE_BACKUP_DIR': str(self.root / 'backups')}):
            result = api.prepare_ledger(old)
        self.assertEqual((result['from'], result['to']), (MIGRATIONS[-2][0], LATEST_VERSION))
        restore_backup(result['backup'], self.root / 'from-old')

    def test_backups_hold_every_table(self):
        with self.db() as db:
            tables = {r[0] for r in db.connection.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")} - {'schema_migrations'}
            self.assertEqual(tables - set(backup_tables()), set())
            wealth.set_holding(db, self.sam, name='Syn shares', vested_minor=100, as_of='2030-01-01')
            DbRules(db, self.sam).write({'rules': [{'merchant': 'SYN', 'category': 'Fun', 'reason': 'x'}]})
            account = account_settings.create_account(db, self.sam, 'Kept', 'Syn', 'CASH')
            row = db.insert('transactions', {'id': 's', 'date': '2030-01-01', 'description': 'SYN', 'amount': '1.00', 'currency': 'CAD', 'kind': 'spending',
                                             'accepted_category': None, 'status': 'needs_review', 'raw': {}, 'provenance': []}, account=account)
            groups.create(db, name='Trip', transaction_ids=[row], person_id=self.sam)  # refers to people, a newer table
            names.rename_merchant(db, row, 'Syn shop', reason='t', person=self.sam)
            backup = db.backup(self.root / 'backups')
            before = db.fingerprint()
        restore_backup(backup, self.root / 'restored')
        with LedgerDB(self.root / 'restored', create=False) as db:
            self.assertEqual(db.fingerprint(), before)
            self.assertEqual(db.connection.execute('SELECT display_name FROM account_settings WHERE account_id=?', (account,)).fetchone()[0], 'Kept')


class GoogleTests(Household):
    RETURN = 'https://finance.example.test/settings/connections/google'

    def connect(self):
        self.call('sub-alex', '/services/save', google_client_id='x.apps.googleusercontent.com', google_client_secret='shh', screening_key='jev')
        self.call('sub-alex', '/people/update', person_id=self.sam, fields={'gmail_import': True})
        query = parse_qs(urlsplit(self.call('sub-sam', '/google/start', redirect_uri=self.RETURN)['url']).query)
        self.assertEqual((query['scope'], query['access_type'], query['code_challenge_method']), ([google_mail.SCOPE], ['offline'], ['S256']))

        def google(url, data=None, headers=None):
            return {'emailAddress': 'sam@example.test'} if 'profile' in url else {'access_token': 'a', 'refresh_token': 'refresh-me', 'scope': google_mail.SCOPE}
        with self.db() as db:
            with self.assertRaises(ValueError):
                google_mail.finish(db, 'P0001', 'code', query['state'][0], call=google)  # another person's attempt
            google_mail.finish(db, self.sam, 'code', query['state'][0], call=google)
            with self.assertRaises(ValueError):
                google_mail.finish(db, self.sam, 'code', query['state'][0], call=google)  # one use

    def run_mail(self, collect=None, connect=lambda *_: 'credentials'):
        google_mail.run_person(self.db, threading.Lock(), self.sam, self.root / 'private', connect=connect, collect=collect, now=datetime(2030, 3, 10, 12, tzinfo=timezone.utc))
        with self.db() as db:
            row = db.connection.execute('SELECT * FROM google_connections WHERE person_id=?', (self.sam,)).fetchone()
            return row['status'], json.loads(row['last_result_json'])

    def test_it_is_off_until_the_admin_allows_it(self):
        with self.assertRaisesRegex(ValueError, 'ask the admin'):
            self.call('sub-sam', '/google/start', redirect_uri=self.RETURN)
        with self.assertRaises(AccessError):
            self.call('sub-sam', '/services/save', screening_key='x')

    def test_only_our_own_return_address(self):
        self.connect()
        for bad in ('https://evil.test/x', 'http://finance.example.test/settings/connections/google', None):
            with self.assertRaises(ValueError):
                self.call('sub-sam', '/google/start', redirect_uri=bad)

    def test_a_daily_read_files_receipts_under_the_persons_own_account(self):
        self.connect()
        self.assertIn('Add an account', self.run_mail()[1]['error'])
        account, seen = self.account(), []

        def collect(credentials, space, start, end, *, jev=None):
            seen.append((start, end))
            batch = space / f'{int(start.timestamp())}-{int(end.timestamp())}' / 'messages.json'
            write_json(batch, {'schema_version': 1, 'messages': [
                {'id': f'm{len(seen)}', 'sender': 'shop@example.test', 'from': 'shop@example.test', 'subject': 'Your order', 'received_at': start.isoformat(),
                 'internal_ms': int(start.timestamp() * 1000), 'text': 'Synthetic order', 'html': '', 'attachments_review': [], 'labels': []}]})
            return batch, {'titles': 5, 'bodies': 1}
        status, result = self.run_mail(collect)
        self.assertNotIn('error', result)
        self.assertEqual((status, result['checked']), ('connected', 5 * len(seen)))
        self.assertTrue(all(a[1] == b[0] for a, b in zip(seen, seen[1:])))
        self.assertEqual(self.count('sources', f"kind='Evidence' AND account_id<>'{account}'"), 0)
        self.assertGreater(self.count('sources', f"kind='Evidence' AND account_id='{account}'"), 0)
        self.assertTrue((self.root / 'private/Imports/PurchaseMail' / self.sam / 'cursor.json').exists())
        with self.db() as db:
            self.assertEqual(google_mail.due(db, datetime.now(timezone.utc)), [])  # read today already

    def test_expired_access_asks_to_reconnect_and_the_switch_stops_the_job(self):
        self.connect()
        self.account()

        def expired(*_):
            raise google_mail.GoogleError('expired')
        self.assertEqual(self.run_mail(connect=expired)[0], 'expired')
        with self.db() as db:
            db.connection.execute("UPDATE google_connections SET status='connected', run_requested=1")
            self.assertEqual(google_mail.due(db), [self.sam])
        self.call('sub-alex', '/people/update', person_id=self.sam, fields={'gmail_import': False})
        with self.db() as db:
            self.assertEqual(google_mail.due(db), [])

    def test_removing_the_google_client_pauses_mail_until_it_is_back(self):
        self.connect()
        with self.assertRaises(AccessError):
            self.call('sub-sam', '/services/google-disconnect')
        self.assertIsNone(self.call('sub-alex', '/services/google-disconnect')['google_client_id'])
        with self.db() as db:
            self.assertFalse(vault.has(db, 'google-client'))
            self.assertEqual(google_mail.due(db), [])
        with self.assertRaisesRegex(ValueError, 'client secret'):
            self.call('sub-alex', '/services/save', google_client_id='x.apps.googleusercontent.com')
        self.call('sub-alex', '/services/save', google_client_id='x.apps.googleusercontent.com', google_client_secret='shh')
        with self.db() as db:
            self.assertEqual(google_mail.due(db), [self.sam])

    def test_removing_the_jev_key_pauses_mail_and_keeps_google(self):
        self.connect()
        with self.assertRaises(AccessError):
            self.call('sub-sam', '/services/jev-disconnect')
        left = self.call('sub-alex', '/services/jev-disconnect')
        self.assertEqual((left['screening_key'], bool(left['google_client_id'])), (False, True))
        with self.db() as db:
            self.assertEqual(google_mail.due(db), [])
        self.call('sub-alex', '/services/save', screening_key='jev-2')
        with self.db() as db:
            self.assertEqual(google_mail.due(db), [self.sam])

    def test_disconnecting_forgets_and_revokes_the_token(self):
        self.connect()
        calls = []
        with self.db() as db:
            self.assertTrue(google_mail.disconnect(db, self.sam, call=lambda url, data=None: calls.append((url, data)))['revoked'])
            self.assertFalse(vault.has(db, f'google-token:{self.sam}'))
        self.assertEqual(calls, [(google_mail.REVOKE, {'token': 'refresh-me'})])


if __name__ == '__main__':
    unittest.main()
