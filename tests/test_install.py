"""The first start of a ready-made install: folders, passwords, an empty ledger, and restoring a backup."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from finance.ledger import pg
from finance.ledger.database import LedgerDB
from finance.server import api, setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(os.path.realpath(self.directory.name))
        self.data, self.database = self.root / 'data', self.root / 'database'

    def prepare(self):
        return setup.prepare(self.data, self.database, os.getuid(), os.getgid(), setup.ROLES)

    def secrets(self):
        return {str(p.relative_to(self.data)): p.read_text() for p in (self.data / 'secrets').rglob('*') if p.is_file()}

    def test_makes_everything_once(self):
        self.assertEqual(self.prepare(), list(setup.SECRETS))
        first = self.secrets()
        self.assertEqual({p.stat().st_mode & 0o777 for p in self.data.rglob('*') if p.is_file()}, {0o600})
        self.assertEqual({p.stat().st_mode & 0o777 for p in self.data.rglob('*') if p.is_dir()}, {0o700})
        self.assertTrue((self.data / 'files' / 'Backups').is_dir())
        self.assertEqual(self.prepare(), [])
        self.assertEqual(self.secrets(), first)

    def test_each_part_gets_only_its_own_secrets(self):
        self.prepare()
        names = {part: {p.name for p in (self.data / 'secrets' / part).iterdir()} for part in ('web', 'ai', 'api')}
        self.assertEqual(names['web'], {'finance_db_web_password', 'finance_api_token'})
        self.assertEqual(names['ai'], {'finance_ai_token'})
        self.assertNotIn('finance_db_owner_password', names['api'])

    def test_never_replaces_the_passwords_of_an_existing_ledger(self):
        self.prepare()
        (self.database / 'pgdata').mkdir(parents=True)
        (self.database / 'pgdata' / 'PG_VERSION').write_text('17')
        token = self.data / 'secrets' / 'web' / 'finance_api_token'
        value = token.read_text()
        token.unlink()
        self.assertEqual(self.prepare(), [])  # the other copy still has it
        self.assertEqual(token.read_text(), value)
        (self.data / 'secrets' / 'api' / 'finance_secrets_key').unlink()
        with self.assertRaisesRegex(setup.SetupError, 'finance_secrets_key is missing'):
            self.prepare()

    def test_a_folder_that_docker_only_keeps_in_memory_is_refused(self):
        root = 'overlay / overlay rw 0 0\n'
        for line in ('/run/host_mark/Users /data fakeowner rw 0 0', '/dev/sda1 /data ext4 rw 0 0'):
            setup.check_kept(root + line)
        for line in ('tmpfs /data tmpfs rw 0 0', ''):
            with self.assertRaisesRegex(setup.SetupError, "in memory only"):
                setup.check_kept(root + line)

    def test_different_copies_are_refused(self):
        self.prepare()
        (self.data / 'secrets' / 'db' / 'finance_db_api_password').write_text('something else')
        with self.assertRaisesRegex(setup.SetupError, 'different copies'):
            self.prepare()


class FirstLedgerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.url = pg.resolve(Path(os.path.realpath(self.directory.name)) / 'ledger', create=True, empty=True)

    def test_an_empty_database_gets_a_ledger_only_when_asked(self):
        self.assertIsNone(api.prepare_ledger(self.url))
        self.assertEqual(api.health(self.url)[0], 503)
        with patch.dict(os.environ, {'FINANCE_CREATE_LEDGER': 'on'}):
            self.assertIsNone(api.prepare_ledger(self.url))
            self.assertEqual(api.health(self.url)[0], 200)
            self.assertIsNone(api.prepare_ledger(self.url))
        with LedgerDB(self.url, create=False) as db:
            self.assertEqual(db.connection.execute('SELECT COUNT(*) FROM people').fetchone()[0], 1)

    def test_a_database_with_something_else_in_it_is_left_alone(self):
        connection = pg.connect(self.url)
        connection.execute('CREATE TABLE other(id TEXT)')
        connection.close()
        with patch.dict(os.environ, {'FINANCE_CREATE_LEDGER': 'on'}):
            self.assertIsNone(api.prepare_ledger(self.url))
        self.assertEqual(api.health(self.url)[0], 503)


if __name__ == '__main__':
    unittest.main()
