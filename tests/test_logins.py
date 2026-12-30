"""Signing in with a name and password: codes, sessions, waiting after wrong tries, and what the web role may see.
Synthetic data only."""
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from finance.household import admin, logins
from finance.household.owners import AccessError
from finance.ledger import pg
from finance.ledger.database import LedgerDB, restore_backup
from finance.networth import wealth
from finance.networth.wealth import WealthError
from finance.server import api

READER = 'rls_reader'
PASSWORD = 'a long enough phrase'


class Logins(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(os.path.realpath(self.directory.name))
        self.path = self.root / 'ledger'
        for patcher in (patch.dict(os.environ, {'FINANCE_AUTH': 'password'}), patch.object(logins, 'throttle', logins.Throttle()),
                        patch.object(logins, '_N', 16)):  # the real cost is checked once below
            patcher.start()
            self.addCleanup(patcher.stop)
        with LedgerDB(self.path) as db:
            self.setup = logins.setup_code(db)

    def call(self, route, **body):
        return api.handle('/login/' + route, body, self.path, threading.Lock())[1]

    def db(self):
        return LedgerDB(self.path, create=False)

    def first(self):
        return self.call('accept', code=self.setup, name='Alex', username='Alex', password=PASSWORD)['token']

    def member(self, name='Sam'):
        code = self.call('invite', subject='login:P0001', name=name)['code']
        return self.call('accept', code=code, username=name, password=PASSWORD)['token']

    def ask(self, sql, *params, subject=''):
        connection = pg.connect(pg.resolve(self.path, create=False))
        try:
            connection.execute('BEGIN')
            connection.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}')
            connection.execute(f'SET LOCAL ROLE {READER}')
            connection.execute("SELECT set_config('finance.subject', ?, true)", (subject,))
            return [tuple(r) for r in connection.execute(sql, params)]
        finally:
            connection.rollback()
            connection.close()

    def who(self, token):
        return self.ask('SELECT subject, username FROM finance_session(?)', logins._sha(token))

    def test_setup_code_makes_the_first_person_once(self):
        self.assertEqual(self.ask('SELECT finance_has_login()'), [(False,)])
        self.assertEqual(self.call('look-up', code=self.setup), {'name': 'Owner', 'username': None, 'first': True})
        token = self.first()
        self.assertEqual(self.who(token), [('login:P0001', 'alex')])
        self.assertEqual(self.ask('SELECT id, display_name FROM people', subject='login:P0001'), [('P0001', 'Alex')])
        self.assertEqual(self.ask('SELECT finance_is_admin(), finance_sign_in_state()', subject='login:P0001'), [(True, 'member')])
        with self.assertRaisesRegex(WealthError, "doesn't work"):
            self.call('accept', code=self.setup, username='eve', password=PASSWORD)
        with self.db() as db:
            self.assertIsNone(logins.setup_code(db))

    def test_a_new_setup_code_replaces_the_old_one_and_is_typed_freely(self):
        with self.db() as db:
            newer = logins.setup_code(db)
        with self.assertRaises(WealthError):
            self.call('look-up', code=self.setup)
        self.call('look-up', code=' ' + newer.lower().replace('-', ' ').replace('0', 'o').replace('1', 'l'))

    def test_codes_run_out(self):
        with self.db() as db:
            db.connection.execute('UPDATE login_links SET expires_at=1')
        with self.assertRaises(WealthError):
            self.first()

    def test_sign_in_and_out(self):
        self.first()
        token = self.call('sign-in', username=' ALEX ', password=PASSWORD)['token']
        self.assertEqual(self.who(token), [('login:P0001', 'alex')])
        self.call('sign-out', token=token)
        self.assertEqual(self.who(token), [])
        for name, password in [('alex', 'wrong password'), ('nobody', PASSWORD), ('x y', PASSWORD), (None, None), ('alex', 'x' * 5000)]:
            with self.assertRaisesRegex(WealthError, "don't match"):
                self.call('sign-in', username=name, password=password)

    def test_a_session_runs_out(self):
        token = self.first()
        with self.db() as db:
            db.connection.execute('UPDATE login_sessions SET expires_at=1')
        self.assertEqual(self.who(token), [])

    def test_nothing_readable_is_stored(self):
        token = self.first()
        with self.db() as db:
            stored = str([tuple(r) for t in ('logins', 'login_sessions', 'login_links', 'wealth_events') for r in db.connection.execute(f'SELECT * FROM {t}')])
        for secret in (token, PASSWORD, self.setup, logins.clean_code(self.setup)):
            self.assertNotIn(secret, stored)

    def test_web_role_reads_no_password_or_session_and_only_the_admin_sees_invites(self):
        self.first()
        self.member()
        self.call('invite', subject='login:P0001', name='Kim')
        for subject, invites in [('login:P0001', 1), ('login:P0002', 0), ('login:P0009', 0), ('', 0)]:
            self.assertEqual(self.ask('SELECT (SELECT COUNT(*) FROM logins), (SELECT COUNT(*) FROM login_sessions), (SELECT COUNT(*) FROM login_links)', subject=subject), [(0, 0, invites)])

    def test_invite_makes_a_separate_member(self):
        self.first()
        token = self.member()
        self.assertEqual(self.who(token), [('login:P0002', 'sam')])
        self.assertEqual(self.ask('SELECT id FROM people', subject='login:P0002'), [('P0002',)])
        for route, body in [('invite', {'name': 'Kim'}), ('code', {'person_id': 'P0001'}), ('cancel', {'link': 'x'})]:
            with self.assertRaisesRegex(AccessError, 'Only an admin'):
                self.call(route, subject='login:P0002', **body)

    def test_names_are_unique_even_when_two_invites_race(self):
        self.first()
        code = self.call('invite', subject='login:P0001', name='Eve')['code']
        with self.assertRaisesRegex(WealthError, 'already signs in'):
            self.call('accept', code=code, username='ALEX', password=PASSWORD)
        with self.db() as db:
            self.assertEqual(db.connection.execute('SELECT COUNT(*) FROM people').fetchone()[0], 1)
        self.call('accept', code=code, username='eve', password=PASSWORD)  # the code still works after the refusal

    def test_cancelled_invite(self):
        self.first()
        code = self.call('invite', subject='login:P0001', name='Kim')['code']
        link = self.ask('SELECT code_sha256 FROM login_links', subject='login:P0001')[0][0]
        self.call('cancel', subject='login:P0001', link=link)
        with self.assertRaises(WealthError):
            self.call('look-up', code=code)

    def test_forgotten_password(self):
        self.first()
        old = self.member()
        code = self.call('code', subject='login:P0001', person_id='P0002')['code']
        self.assertEqual(self.call('look-up', code=code), {'name': 'Sam', 'username': 'sam', 'first': False})
        self.assertTrue(self.who(old))  # nothing changes until it is used
        new = self.call('accept', code=code, username='other', name='Other', password='another long phrase')['token']
        self.assertEqual((self.who(old), self.who(new)), ([], [('login:P0002', 'sam')]))
        with self.assertRaises(WealthError):
            self.call('sign-in', username='sam', password=PASSWORD)

    def test_change_password_ends_the_other_sessions(self):
        here = self.first()
        there = self.call('sign-in', username='alex', password=PASSWORD)['token']
        change = {'subject': 'login:P0001', 'new': 'another long phrase', 'token': here}
        with self.assertRaisesRegex(WealthError, "isn't right"):
            self.call('password', current='wrong', **change)
        for weak in ('short', 'aaaaaaaaaaaa', 'x' * 500, None):
            with self.assertRaises(WealthError):
                self.call('password', **{**change, 'current': PASSWORD, 'new': weak})
        self.call('password', current=PASSWORD, **change)
        self.assertTrue(self.who(here))
        self.assertEqual(self.who(there), [])
        self.call('sign-in', username='alex', password='another long phrase')

    def test_sign_out_others(self):
        here = self.first()
        there = self.call('sign-in', username='alex', password=PASSWORD)['token']
        sam = self.member()
        self.assertEqual(self.call('sign-out-others', subject='login:P0001', token=here), {'ended': 1})
        self.assertTrue(self.who(here) and self.who(sam))
        self.assertEqual(self.who(there), [])

    def test_pausing_ends_access_and_resuming_does_not_bring_it_back(self):
        self.first()
        token = self.member()
        with self.db() as db:
            admin.update_person(db, 'P0001', 'P0002', {'active': False})
        self.assertEqual(self.who(token), [])
        self.assertEqual(self.ask('SELECT id FROM people', subject='login:P0002'), [])
        with self.assertRaisesRegex(WealthError, 'paused'):
            self.call('sign-in', username='sam', password=PASSWORD)
        with self.assertRaisesRegex(WealthError, 'Resume'):
            self.call('code', subject='login:P0001', person_id='P0002')
        with self.db() as db:
            admin.update_person(db, 'P0001', 'P0002', {'active': True})
        self.assertEqual(self.who(token), [])
        self.call('sign-in', username='sam', password=PASSWORD)

    def test_only_password_installs_have_these_routes(self):
        for mode in ('authentik', ''):
            with patch.dict(os.environ, {'FINANCE_AUTH': mode}), self.assertRaises(AccessError):
                self.first()

    def test_a_login_subject_needs_a_password_login(self):
        with self.db() as db:
            wealth.set_person(db, 'P0001', authentik_sub='sub-alex')
            with self.assertRaises(AccessError):  # an Authentik user can't take such a name either
                admin.ask_to_join(db, 'login:P0001', 'x', 'X')
        self.assertEqual(self.ask('SELECT id FROM people', subject='login:P0001'), [])
        with self.assertRaises(AccessError):
            api.handle('/people/share', {'subject': 'login:P0001'}, self.path)
        self.first()
        self.assertEqual(self.ask('SELECT id FROM people', subject='sub-alex'), [('P0001',)])  # both ways stay linked

    def test_wrong_tries_have_to_wait(self):
        now = [1000.0]
        throttle = logins.Throttle(lambda: now[0])
        for _ in range(5):
            throttle.start('alex')
        with self.assertRaisesRegex(WealthError, 'Wait 30 seconds'):
            throttle.start('alex')
        throttle.start('sam')
        now[0] += 31
        throttle.start('alex')
        with self.assertRaisesRegex(WealthError, 'Wait 60 seconds'):
            throttle.start('alex')
        for _ in range(20):
            now[0] += 901
            throttle.start('alex')
        with self.assertRaisesRegex(WealthError, 'Wait 15 minutes'):
            throttle.start('alex')
        throttle.clear('alex')
        throttle.start('alex')

    def test_the_right_password_waits_too_and_success_resets_the_count(self):
        self.first()
        for _ in range(4):
            with self.assertRaises(WealthError):
                self.call('sign-in', username='alex', password='wrong password')
        self.call('sign-in', username='alex', password=PASSWORD)
        for _ in range(5):
            with self.assertRaises(WealthError):
                self.call('sign-in', username='alex', password='wrong password')
        with self.assertRaisesRegex(WealthError, 'Too many'):
            self.call('sign-in', username='alex', password=PASSWORD)

    def test_a_restored_backup_signs_nobody_in(self):
        self.first()
        self.call('invite', subject='login:P0001', name='Kim')
        with self.db() as db:
            backup = db.backup(self.root / 'backups')
        restored = self.root / 'restored'
        restore_backup(backup, restored)
        with LedgerDB(restored, create=False) as db:
            counts = [db.connection.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('logins', 'login_sessions', 'login_links')]
        self.assertEqual(counts, [1, 0, 0])


class Hashing(unittest.TestCase):
    def test_real_cost(self):
        stored = logins.hash_password(PASSWORD)
        self.assertTrue(stored.startswith('scrypt$32768$8$3$'))
        self.assertTrue(logins.matches(PASSWORD, stored))
        self.assertFalse(logins.matches(PASSWORD + 'x', stored))
        self.assertNotEqual(stored, logins.hash_password(PASSWORD))


if __name__ == '__main__':
    unittest.main()
