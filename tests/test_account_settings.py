"""Account settings in the ledger (schema 17): create, edit, images, import of the old file. Synthetic data only."""
import base64
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from finance.server import api
from finance.household import owners
from finance.ledger import sources
from finance.networth import wealth
from finance.household.account_settings import AccountSettingsError, create_account, import_config, save_image, set_card_kind, set_settings
from finance.ledger.database import LedgerDB

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32


class AccountSettingsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.directory.name))
        self.path = self.root / 'ledger'
        with LedgerDB(self.path) as db:
            wealth.set_person(db, 'P0001', authentik_sub='sub-alex')
            self.sam = wealth.add_person(db, 'Sam', authentik_sub='sub-sam')
            db.add_account('alex-card', 'SynBank', 'alex-card', 'Alex Card')

    def tearDown(self):
        self.directory.cleanup()

    def test_a_new_account_belongs_to_its_creator_with_a_readable_unique_id(self):
        with LedgerDB(self.path, create=False) as db:
            first = create_account(db, self.sam, 'Everyday Chequing', 'Syn Bank', 'CASH', account_type='chequing')
            second = create_account(db, self.sam, 'Everyday Chequing', 'Syn Bank', 'CASH')
            self.assertEqual((first, second), ('syn-bank-everyday-chequing', 'syn-bank-everyday-chequing-2'))
            self.assertEqual(db.connection.execute('SELECT person_id, share_bp FROM account_owners WHERE account_id=?', (first,)).fetchall(), [(self.sam, 10000)])
            self.assertEqual(db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (first,)).fetchone()[0], 'CASH')
            self.assertEqual(tuple(db.connection.execute('SELECT display_name, type FROM account_settings WHERE account_id=?', (first,)).fetchone()),
                             ('Everyday Chequing', 'chequing'))
            for bad in (('', 'Bank', 'CASH'), ('Name', 'Bank', 'GOLD')):
                with self.assertRaises(AccountSettingsError):
                    create_account(db, self.sam, *bad)

    def test_settings_validate_and_clear(self):
        with LedgerDB(self.path, create=False) as db:
            set_settings(db, 'P0001', 'alex-card', {'display_name': ' My  card ', 'color': '#005daa', 'statement_every': 3, 'online_banking': 'https://bank.example'})
            set_settings(db, 'P0001', 'alex-card', {'color': '', 'archived': True})
            row = db.connection.execute('SELECT display_name, color, statement_every, archived FROM account_settings WHERE account_id=?', ('alex-card',)).fetchone()
            self.assertEqual(tuple(row), ('My card', None, 3, 1))
            for bad in ({'color': 'red'}, {'statement_every': 5}, {'online_banking': 'http://x'}, {'type': 'gold'}, {'statements_from': '2030-13'}, {'nope': 1}):
                with self.assertRaises(AccountSettingsError):
                    set_settings(db, 'P0001', 'alex-card', bad)

    def test_cash_on_hand_takes_balances_but_has_no_statements(self):
        status, created = api.handle('/accounts/create', {'name': 'Travel cash', 'plan': 'CASH_ON_HAND', 'subject': 'sub-sam'}, self.path)
        self.assertEqual(status, 200)
        account = created['id']
        with LedgerDB(self.path, create=False) as db:
            balance = wealth.set_balance(db, self.sam, account, '2030-01-31', 5000, currency='USD')
            self.assertEqual(balance['amount_minor'], 5000)
            with self.assertRaisesRegex(AccountSettingsError, 'no statement schedule'):
                set_settings(db, self.sam, account, {'statements_from': '2030-01'})
            with self.assertRaisesRegex(wealth.WealthError, 'no statement months'):
                wealth.set_statement_waiver(db, self.sam, account, '2030-01', 'no_activity')
            with self.assertRaisesRegex(ValueError, 'no statements'):
                sources.register_source(db, 'synthetic.csv', account=account, period='2030-01', content=b'synthetic')

    def test_cards_switch_between_credit_and_prepaid_and_only_credit_has_a_limit(self):
        status, created = api.handle('/accounts/create', {'name': 'Synthetic Prepaid', 'institution': 'SyntheticPay', 'plan': 'PREPAID_CARD', 'type': 'credit_card', 'subject': 'sub-sam'}, self.path)
        self.assertEqual(status, 200)
        account = created['id']
        with LedgerDB(self.path, create=False) as db:
            row = db.connection.execute('SELECT type FROM account_settings WHERE account_id=?', (account,)).fetchone()
            self.assertIsNone(row and row[0])
            with self.assertRaisesRegex(wealth.WealthError, 'Only a credit card'):
                wealth.set_credit_limit(db, self.sam, account, 100000, '2030-01-01')
        status, saved = api.handle('/accounts/settings', {'account_id': account, 'plan': 'CARD', 'subject': 'sub-sam'}, self.path)
        self.assertEqual((status, saved['changed']), (200, ['plan']))
        with LedgerDB(self.path, create=False) as db:
            wealth.set_credit_limit(db, self.sam, account, 100000, '2030-01-01')
            with self.assertRaisesRegex(AccountSettingsError, 'credit card or a prepaid card'):
                set_card_kind(db, self.sam, account, 'CASH')
            chequing = create_account(db, self.sam, 'Synthetic Chequing', 'Syn Bank', 'CASH')
            with self.assertRaisesRegex(AccountSettingsError, 'Only a card'):
                set_card_kind(db, self.sam, chequing, 'PREPAID_CARD')

    def test_images_are_stored_by_content_and_must_be_real_images(self):
        with LedgerDB(self.path, create=False) as db:
            relative = save_image(db, 'P0001', 'alex-card', 'card', PNG, self.root)
            self.assertTrue(relative.startswith('AccountImages/') and relative.endswith('.png'))
            self.assertEqual((self.root / relative).read_bytes(), PNG)
            self.assertEqual(db.connection.execute("SELECT card_art FROM account_settings WHERE account_id='alex-card'").fetchone()[0], relative)
            with self.assertRaises(AccountSettingsError):
                save_image(db, 'P0001', 'alex-card', 'logo', b'<svg onload=alert(1)>', self.root)

    def test_the_old_accounts_file_imports_once_per_existing_account(self):
        config = self.root / 'accounts.json'
        config.write_text(json.dumps({'accounts': {
            'alex-card': {'displayName': 'Synthetic Visa', 'type': 'credit_card', 'logo': 'account-images/logo.svg', 'order': 2, 'statementsFrom': '2030-01'},
            'gone': {'displayName': 'Not in the ledger'},
            'bad-path': {'logo': '../outside.png'}}}))
        with LedgerDB(self.path, create=False) as db:
            result = import_config(db, config)
            self.assertEqual(result, {'imported': ['alex-card'], 'skipped': ['gone', 'bad-path']})
            row = db.connection.execute("SELECT display_name, type, logo, sort_order, statements_from FROM account_settings WHERE account_id='alex-card'").fetchone()
            self.assertEqual(tuple(row), ('Synthetic Visa', 'credit_card', 'account-images/logo.svg', 2, '2030-01'))

    def test_the_api_lets_people_change_only_their_own_accounts(self):
        with mock.patch.dict(os.environ, {'FINANCE_PRIVATE_DIR': str(self.root)}):
            status, created = api.handle('/accounts/create', {'name': 'Cash', 'institution': 'Wallet', 'plan': 'CASH', 'subject': 'sub-sam'}, self.path)
            self.assertEqual(status, 200)
            api.handle('/accounts/settings', {'account_id': created['id'], 'color': '#123456', 'subject': 'sub-sam'}, self.path)
            api.handle('/accounts/image', {'account_id': created['id'], 'kind': 'logo', 'data_base64': base64.b64encode(PNG).decode(), 'subject': 'sub-sam'}, self.path)
            with self.assertRaises(owners.AccessError):
                api.handle('/accounts/settings', {'account_id': 'alex-card', 'display_name': 'x', 'subject': 'sub-sam'}, self.path)
            with self.assertRaises(owners.AccessError):
                api.handle('/accounts/image-remove', {'account_id': 'alex-card', 'kind': 'logo', 'subject': 'sub-sam'}, self.path)


if __name__ == '__main__':
    unittest.main()
