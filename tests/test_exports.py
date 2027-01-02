"""Shakepay full-history export import (synthetic rows only)."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from finance.ledger.database import LedgerDB
from finance.statements.shakepay_export import CARD_TRANSFER, import_shakepay_export
from finance.statements.batch import export_asset_match, export_match
from finance.statements.model import Asset, Flow

CASH = '''"Date","Account","Initiated by","Type","Description","Debit","Credit","Spot Rate","Buy / Sell Rate","Balance"
"2030-01-05 10:00:00","Spending","","Interac e-Transfer","synthetic@example.com",,100,,,100
"2030-01-05 10:05:00","Spending","","Buy","Bought 0.001 BTC @ CA$50,000.00",50,,,50000,50
"2030-01-06 12:00:00","Spending","","Card purchase","SYNTHETIC CAFE",4.5,,,,45.5
"2030-01-06 12:00:00","Spending","","Card purchase","SYNTHETIC CAFE",4.5,,,,41
"2030-01-07 09:00:00","Spending","","Send","@friend",10,,,,31
"2030-02-10 09:00:00","Spending","","Card purchase","COVERED BY STATEMENT",3,,,,28
'''
CRYPTO = '''"Date","Account","Initiated by","Amount Debited","Asset Debited","Amount Credited","Asset Credited","Market Value","Market Value Currency","Book Cost","Book Cost Currency","Type","Spot Rate","Buy / Sell Rate","Description"
"2030-01-05 10:05:00","Spending","",,,0.001,"BTC",49,"CAD",49.5,"CAD","Buy",49000,50000,"Bought @ CA$50,000.00"
"2030-01-06 08:00:00","Spending","",,,5e-7,"BTC",0.03,"CAD",0.03,"CAD","Reward",60000,,"ShakingSats"
'''


class ExportImportTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.directory.name))
        self.db = LedgerDB(self.root / 'ledger.sqlite3')
        self.db.add_account('shakepay-card-cad', 'Shakepay', 'shakepay-card-cad', 'Card')
        self.db.add_account('shakepay-wallet', 'Shakepay', 'shakepay-wallet', 'Wallet')
        # A statement already covers February for both accounts.
        for sid, account in ((1, 'shakepay-card-cad'), (2, 'shakepay-wallet')):
            self.db.connection.execute("INSERT INTO sources(id,account_id,kind,period,filename,sha256,archive_path,metadata_json) VALUES(?,?,?,?,?,?,?,?)",
                                       (sid, account, 'Statements', '2030-02', f'{sid}.pdf', f'{sid:064d}', f'/x/{sid}', '{}'))
            self.db.connection.execute("INSERT INTO statement_documents VALUES(?,?,?,?,?,?,?,?)", (sid, account, 'x', '2030-02-01', '2030-02-28', f'h{sid}', json.dumps({'balances': []}), 't'))
        self.cash = self.root / 'cash.csv'; self.cash.write_text(CASH)
        self.crypto = self.root / 'crypto.csv'; self.crypto.write_text(CRYPTO)

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def rows(self, account):
        return [tuple(r) for r in self.db.connection.execute(
            'SELECT description, amount_text, kind FROM transactions WHERE account_id=? ORDER BY date, position', (account,))]

    def test_dry_run_writes_nothing_and_skips_covered_periods(self):
        result = import_shakepay_export(self.db, self.cash, self.crypto, archive_root=self.root)
        self.assertFalse(result['applied'])
        self.assertEqual(result['skipped_covered'], {'shakepay-card-cad': 2, 'shakepay-wallet': 1})
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM transactions').fetchone()[0], 0)

    def test_apply_mirrors_statement_legs_and_is_idempotent(self):
        first = import_shakepay_export(self.db, self.cash, self.crypto, apply=True, archive_root=self.root)
        self.assertEqual(first['added'], 3 + 3 + 3)  # e-transfer, buy, send + two card purchases x 3 legs
        self.assertEqual(first['coin_events_added'], 2)
        self.assertEqual(self.rows('shakepay-card-cad'), [('SYNTHETIC CAFE', '4.50', 'spending'), (CARD_TRANSFER, '-4.50', 'internal_transfer'),
                                                         ('SYNTHETIC CAFE', '4.50', 'spending'), (CARD_TRANSFER, '-4.50', 'internal_transfer')])
        wallet = self.rows('shakepay-wallet')
        self.assertIn(('synthetic@example.com', '-100.00', 'internal_transfer'), wallet)
        self.assertIn(('Bought 0.001 BTC @ CA$50,000.00', '50.00', 'asset_acquisition'), wallet)
        self.assertIn(('@friend', '10.00', 'spending'), wallet)
        again = import_shakepay_export(self.db, self.cash, self.crypto, apply=True, archive_root=self.root)
        self.assertEqual((again['added'], again['coin_events_added']), (0, 0))
        kinds = {r[0] for r in self.db.connection.execute('SELECT kind FROM sources')}
        self.assertIn('Exports', kinds)

    def test_a_later_statement_confirms_export_rows_instead_of_duplicating(self):
        import_shakepay_export(self.db, self.cash, self.crypto, apply=True, archive_root=self.root)
        claimed = set()
        purchase = Flow('2030-01-06', '2030-01-06', 'SYNTHETIC CAFE', 450, 0, 'card', {})
        first, second = export_match(self.db, 'shakepay-card-cad', purchase, claimed), export_match(self.db, 'shakepay-card-cad', purchase, claimed)
        self.assertTrue(first and second and first != second)  # two identical purchases bind to two rows
        self.assertIsNone(export_match(self.db, 'shakepay-card-cad', purchase, claimed))
        self.assertIsNone(export_match(self.db, 'shakepay-card-cad', Flow('2030-01-06', '2030-01-06', 'OTHER', 450, 0, 'card', {}), set()))
        def transfer(y):
            evidence = {'symbol': 'CAD', 'rows': [{'y': y}]}
            return Flow('2030-01-06', '2030-01-06', 'Transfer from Shakepay Inc. to Shakepay Financial', 450, 0, 'Transfer', evidence)
        self.assertIsNotNone(export_match(self.db, 'shakepay-wallet', transfer(740), set()))  # its text is cut off at the page's end
        self.assertIsNone(export_match(self.db, 'shakepay-wallet', transfer(500), set()))
        coin = Asset('2030-01-05', '2030-01-05T10:05:00', 'BTC', 'trade', 100000, '+0.001', 'Bought', {})
        self.assertIsNotNone(export_asset_match(self.db, 'shakepay-wallet', coin, set()))


if __name__ == '__main__':
    unittest.main()
