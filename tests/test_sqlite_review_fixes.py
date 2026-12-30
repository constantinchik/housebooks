"""Project-local replays of independent SQLite review repros, synthetic data only."""
from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest

from finance.ledger.database import LedgerDB
from finance.ledger.workflows import propose_links, statement_rows
from finance.ledger.workbook import export, tables
from finance.mail.linking import link_records
from finance.ledger.sources import register_source, migrate_file
from test_database import reviewed_ledger, assert_legacy_preserved

ROOT=Path(__file__).resolve().parents[1]


def tx(identifier):
    return dict(id=identifier,date='2026-10-10',processed_date='2026-10-11',description='SHOP REF123',
                amount='12.34',currency='CAD',kind='spending',raw={},provenance=[],status='needs_review')


def rec(identifier='receipt'):
    return dict(id=identifier,date='2026-10-10',amount='12.34',currency='CAD',merchant='SHOP',reference='REF123',
                kind='paid_receipt',status='parsed',source={})


@contextmanager
def umask022():
    old=os.umask(0o022)
    try: yield
    finally: os.umask(old)


class IncrementalLinks(unittest.TestCase):
    def setUp(self):
        self.db=LedgerDB();self.db.add_account('a','Bank','a')
        self.db.insert('transactions',tx('first'),account='a');self.db.insert('records',rec())
        propose_links(self.db)
        self.first=self.db.rows('links')[0]['id']
    def tearDown(self):self.db.close()

    def assert_matches_pure(self):
        expected={(r['transaction_id'],r['record_id']):(r['status'],r['evidence'])
                  for r in link_records(self.db.rows('transactions'),self.db.rows('records'))}
        actual={(r['transaction_id'],r['record_id']):(r['status'],r['evidence']) for r in self.db.rows('links')}
        self.assertEqual(actual,expected)

    def test_competing_transactions_reconcile_all_unreviewed_matches(self):
        self.assertEqual(self.db.rows('links')[0]['status'],'matched_reference')
        self.db.insert('transactions',tx('second'),account='a');propose_links(self.db)
        self.assert_matches_pure()
        self.assertEqual([r['status'] for r in self.db.rows('links')],['review_ambiguous']*2)
        self.assertEqual(self.db.rows('links')[0]['id'],self.first)
        before=self.db.fingerprint()
        self.assertEqual(propose_links(self.db),0)
        self.assertEqual(self.db.fingerprint(),before)

    def test_competing_receipts_reconcile_status_and_evidence_in_both_orders(self):
        self.db.insert('records',rec('second-receipt'));propose_links(self.db)
        self.assert_matches_pure()
        self.assertEqual([r['status'] for r in self.db.rows('links')],['review_ambiguous']*2)
        self.assertEqual(self.db.rows('links')[0]['id'],self.first)
        # Arrival order never leaves one automatic unique match.
        with LedgerDB() as reverse:
            reverse.add_account('a','Bank','a')
            reverse.insert('records',rec('second-receipt'))
            reverse.insert('transactions',tx('first'),account='a');propose_links(reverse)
            reverse.insert('records',rec());propose_links(reverse)
            self.assertEqual([r['status'] for r in reverse.rows('links')],['review_ambiguous']*2)

    def test_changed_evidence_disappearing_and_returning_candidate_keep_id(self):
        self.db.correct('transactions','T0001','amount','13.00','Synthetic amount correction')
        propose_links(self.db)
        link=self.db.rows('links')[0]
        self.assertEqual(link['id'],self.first);self.assertEqual(link['status'],'review')
        self.assertFalse(link['evidence']['same_amount'])
        self.db.correct('transactions','T0001','description','UNRELATED','Synthetic description correction')
        propose_links(self.db)
        link=self.db.rows('links')[0]
        self.assertEqual(link['id'],self.first)
        self.assertEqual(link['status'],'review_no_longer_candidate')
        self.assertFalse(link['evidence']['candidate'])
        self.db.correct('transactions','T0001','amount','12.34','Synthetic amount restored')
        self.db.correct('transactions','T0001','description','SHOP REF123','Synthetic description restored')
        propose_links(self.db);self.assert_matches_pure()
        self.assertEqual(self.db.rows('links')[0]['id'],self.first)

    def test_human_status_and_evidence_are_protected(self):
        self.db.correct('links',self.first,'status','human_accepted','Human review')
        self.db.correct('links',self.first,'evidence',{'human':'reviewed'},'Human evidence')
        before=deepcopy(self.db.rows('links')[0])
        self.db.insert('transactions',tx('second'),account='a');propose_links(self.db)
        self.assertEqual(self.db.rows('links')[0],before)
        self.db.correct('transactions','T0001','description','UNRELATED','No longer an automatic candidate')
        propose_links(self.db)
        self.assertEqual(self.db.rows('links')[0],before)

    def test_migrated_links_are_protected_even_when_pure_result_changes(self):
        ledger=self.db.ledger()
        with LedgerDB() as migrated:
            migrated.migrate(ledger,account='a')
            before=deepcopy(migrated.rows('links')[0])
            migrated.insert('records',rec('competing'))
            propose_links(migrated)
            self.assertEqual(migrated.rows('links')[0],before)
            self.assertEqual(migrated.rows('links')[1]['status'],'review_ambiguous')


class PrivatePaths(unittest.TestCase):
    def test_all_new_scoped_ancestors_are_0700_under_normal_umask(self):
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp,umask022():
            root=Path(tmp);root.chmod(0o755)
            dbpath=root/'new'/'nested'/'private'/'ledger.sqlite3'
            source=root/'input.csv';source.write_bytes(b'synthetic only')
            with LedgerDB(dbpath) as db:
                db.add_account('a','Bank','a')
                archived=Path(register_source(db,source,account='a',period='2026-10')['archive_path'])
                backup=db.backup(dbpath.parent/'nested-backups'/'snapshots')
                legacy=root/'legacy.json';legacy.write_text(json.dumps(reviewed_ledger()))
                # Empty DB, separate account namespace for the reviewed fixture.
                with LedgerDB(root/'migration'/'deep'/'ledger.sqlite3') as other:
                    other.add_account('a','Bank','synthetic')
                    result=migrate_file(other,legacy,account='a')
                    self.assertEqual(stat.S_IMODE(Path(result['legacy_backup']).parent.stat().st_mode),0o700)
                for leaf in (archived.parent,backup.parent,root/'migration'/'deep'/'Backups'):
                    current=leaf
                    while current!=root:
                        self.assertEqual(stat.S_IMODE(current.stat().st_mode),0o700,str(current))
                        current=current.parent
                self.assertEqual(stat.S_IMODE(root.stat().st_mode),0o755)

    def test_parent_symlink_escape_rejected_without_writing_outside(self):
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            root=Path(tmp);private=root/'private';outside=root/'outside'
            private.mkdir();outside.mkdir();(private/'Sources').symlink_to(outside,target_is_directory=True)
            source=root/'input.csv';source.write_bytes(b'synthetic only')
            with LedgerDB(private/'ledger.sqlite3') as db:
                db.add_account('a','Bank','a')
                with self.assertRaisesRegex(ValueError,'Symlink'):
                    register_source(db,source,account='a',period='2026-10')
                self.assertEqual(db.status()['counts']['sources'],0)
            self.assertEqual(list(outside.iterdir()),[])

    def test_existing_registered_archive_and_direct_statement_read_reject_repointed_parent(self):
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            root=Path(tmp);source=root/'input.csv';source.write_bytes(b'synthetic only')
            with LedgerDB(root/'private'/'ledger.sqlite3') as db:
                db.add_account('a','Bank','a')
                registered=register_source(db,source,account='a',period='2026-10')
                sources=Path(db.path).parent/'Sources';moved=root/'moved';sources.rename(moved)
                sources.symlink_to(moved,target_is_directory=True)
                with self.assertRaisesRegex(ValueError,'Symlink'):
                    register_source(db,source,account='a',period='2026-10')
                with self.assertRaisesRegex(ValueError,'Symlink'):
                    statement_rows(db,registered['id'],'a')

    def test_registered_path_outside_current_root_and_backup_db_symlinks_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            root=Path(tmp);source=root/'input.csv';source.write_bytes(b'synthetic only')
            with LedgerDB(root/'private'/'ledger.sqlite3') as db:
                db.add_account('a','Bank','a')
                register_source(db,source,account='a',period='2026-10',root=root/'explicit-archive')
                with self.assertRaisesRegex(ValueError,'outside'):
                    register_source(db,source,account='a',period='2026-10')
                outside=root/'outside';outside.mkdir()
                (Path(db.path).parent/'Backups').symlink_to(outside,target_is_directory=True)
                with self.assertRaisesRegex(ValueError,'Symlink'):db.backup(Path(db.path).parent/'Backups')
                self.assertEqual(list(outside.iterdir()),[])


class AccountInterchange(unittest.TestCase):
    def test_same_original_across_accounts_survives_interchange_and_roundtrip(self):
        with LedgerDB() as db:
            db.add_account('a','Bank','a');db.add_account('b','Bank','b')
            db.insert('transactions',tx('same-original'),account='a')
            db.insert('transactions',tx('same-original'),account='b')
            ledger=db.ledger()
            self.assertEqual([r['account_id'] for r in ledger['transactions']],['a','b'])
            self.assertEqual([r['id'] for r in ledger['accounts']],['a','b'])
            aliases=[r for r in ledger['scoped_aliases'] if r['entity']=='transactions']
            self.assertEqual(aliases,[{'entity':'transactions','scope':'a','original_id':'same-original','public_id':'T0001'},
                                      {'entity':'transactions','scope':'b','original_id':'same-original','public_id':'T0002'}])
            self.assertNotIn('same-original',ledger['id_map']['transactions'])
            with LedgerDB() as restored:
                restored.migrate(ledger,account='a')
                self.assertEqual(restored.ledger(),ledger)
                self.assertEqual(restored.lookup('transactions','same-original','b'),'T0002')
            data=tables(ledger)
            self.assertEqual(data['Transactions'][0][11:13],['Account','Type'])
            self.assertEqual([r[11] for r in data['Transactions'][1:]],['a','b'])
            self.assertEqual(data['Transactions'][0][4:7],['Amount','Currency','Category'])

    def test_legacy_migration_adds_metadata_without_changing_any_legacy_extra(self):
        legacy=reviewed_ledger()
        with LedgerDB() as db:
            db.add_account('a','Bank','synthetic')
            db.migrate(legacy,account='a')
            assert_legacy_preserved(self,db.ledger(),legacy)
            enriched=db.ledger();enriched['accounts'][0]['extra']={'preserve':['exact']}
            enriched['scoped_aliases'][0]['note']={'keep':True}
            with LedgerDB() as restored:
                restored.migrate(enriched,account='a')
                self.assertEqual(restored.ledger(),enriched)

    def test_invalid_scoped_alias_rolls_back_combined_interchange(self):
        with LedgerDB() as source:
            source.add_account('a','Bank','a');source.insert('transactions',tx('original'),account='a')
            ledger=source.ledger()
        ledger['scoped_aliases'][0]['scope']='wrong-account'
        with LedgerDB() as target:
            with self.assertRaisesRegex(ValueError,'Alias/account mismatch'):
                target.migrate(ledger,account='a')
            self.assertEqual(target.status()['counts']['transactions'],0)
            self.assertEqual(target.status()['counts']['accounts'],0)
            malformed=deepcopy(ledger);malformed['accounts']={'unknown':'legacy collision'}
            with self.assertRaisesRegex(ValueError,'reserved interchange metadata'):
                target.migrate(malformed,account='a')
            duplicate=deepcopy(ledger);duplicate['accounts']*=2
            with self.assertRaisesRegex(ValueError,'Duplicate reserved'):
                target.migrate(duplicate,account='a')

    def test_db_manifest_guidance_and_actual_workbook_account_column(self):
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp,LedgerDB() as db:
            db.add_account('a','Bank','a');db.insert('transactions',tx('same-original'),account='a')
            result=export(db.ledger(),tmp,preserve_ids=True)
            manifest=next(Path(tmp).glob('*-manifest.json'))
            guidance=json.loads(manifest.read_text())['numbers_formula_limitation']
            self.assertIn('finance ledger correct',guidance);self.assertIn('finance workbook --db',guidance)
            self.assertNotIn('recompute ledger JSON',guidance)
            from openpyxl import load_workbook
            book=load_workbook(result['xlsx'])
            self.assertEqual(book['Transactions']['L1'].value,'Account')
            self.assertEqual(book['Transactions']['L2'].value,'a')
            legacy=export(db.ledger(),tmp)
            self.assertIn('Legacy JSON compatibility',legacy['numbers_formula_limitation'])
