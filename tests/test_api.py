import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from finance.server.api import health
from finance.ledger.database import LedgerDB, default_db


class DefaultDbTest(unittest.TestCase):
    def test_database_url_comes_from_the_environment_with_the_password_file(self):
        with tempfile.TemporaryDirectory() as directory:
            secret = Path(directory) / 'password'
            secret.write_text('s3cret\n')
            env = {'FINANCE_DATABASE_URL': 'postgresql://finance_api@finance-db/finance', 'FINANCE_DATABASE_PASSWORD_FILE': str(secret)}
            with mock.patch.dict(os.environ, env):
                self.assertIn('password=s3cret', default_db())
                self.assertIn('dbname=finance', default_db())

    def test_unset_environment_has_no_default(self):
        with mock.patch.dict(os.environ, {'FINANCE_DATABASE_URL': ' ', 'FINANCE_DATABASE_PASSWORD_FILE': ''}):
            self.assertIsNone(default_db())


class HealthTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(os.path.realpath(self.directory.name)) / 'ledger.sqlite3'

    def tearDown(self):
        self.directory.cleanup()

    def test_missing_ledger_is_unhealthy(self):
        self.assertEqual(health(self.path), (503, {'status': 'error', 'reason': 'ledger missing'}))

    def test_current_ledger_is_healthy_and_untouched(self):
        with LedgerDB(self.path) as db:
            before = db.fingerprint()
            self.assertEqual(health(self.path), (200, {'status': 'ok', 'schema': 34}))
            self.assertEqual(db.fingerprint(), before)

    def test_wrong_schema_or_garbage_is_unhealthy(self):
        with LedgerDB(self.path) as db:
            db.connection.execute("INSERT INTO schema_migrations VALUES(99,'x')")
        self.assertEqual(health(self.path), (503, {'status': 'error', 'reason': 'unsupported schema 99'}))
        with self.assertRaisesRegex(ValueError, 'newer than this tool'):
            LedgerDB(self.path, create=False)


if __name__ == '__main__':
    unittest.main()
