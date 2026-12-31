"""SQLite acceptance on synthetic data only; never touches runtime defaults."""
from copy import deepcopy
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from finance.ledger import pg
from finance.ledger.database import LedgerDB, cents, restore_backup
from finance.ledger.workflows import attach_statement
from finance.ledger.identifiers import readable_ids
from finance.ledger.sources import register_source, migrate_file
from finance.ledger.storage import read_json
from finance.sorting.transactions import aggregate, import_csv
from seed import add_statement, fixture_answers, sorted_rows

ROOT=Path(__file__).resolve().parents[1]


def reviewed_ledger():
    ledger=sorted_rows(import_csv(ROOT/'fixtures/statement.csv',namespace='synthetic'),
                       fixture_answers(ROOT/'fixtures/category_responses.json'))
    ledger['records']=[{'id':'original-record','date':'2026-10-31','amount':'12.34','currency':'CAD',
                       'merchant':'Synthetic Shop','reference':'synthetic-ref','kind':'paid_receipt','status':'parsed',
                       'purpose':'Reviewed purpose','source':{'message_id':'synthetic-message','body_sha256':'a'*64,'url':'https://mail.google.com/synthetic'},
                       'items':[{'id':'original-item','name':'Synthetic item','description':'Full synthetic description','quantity':1,'category':'Technology'}],
                       'notes':['Human correction retained'],'manual_override':{'reason':'Synthetic reviewed correction'}}]
    ledger['items']=[dict(ledger['records'][0]['items'][0],record_id='original-record',record_ids=['original-record'],review_note='Keep me')]
    ledger['links']=[{'id':'original-link','transaction_id':ledger['transactions'][0]['id'],'record_id':'original-record','status':'reviewed','evidence':{'human':True}}]
    ledger['review_queue']=['original-record']
    ledger['source_review_queue']=[{'message_id':'synthetic-review','reason':'Unsupported layout'}]
    ledger['scope_notes']=['Synthetic migration only']; ledger['custom']={'nested':[None,7,'é']}
    ledger['transactions'][0]['manual_override']={'category':'Food & Drink','reason':'Reviewed meal'}
    ledger['transactions'][0]['extra_field']={'keep':'exact'}
    result=readable_ids(ledger)
    result['review_queue'] += [{'message_id':'synthetic-source-review','reason':'Preserve unknown layout'},'synthetic-unparsed-source']
    result['monthly'][0]['review_note']='Month-level extra'
    return result


def assert_legacy_preserved(test, actual, legacy):
    """Only additive DB account metadata differs; every original field stays exact."""
    comparable=deepcopy(actual)
    for key in ('accounts','scoped_aliases'):
        if key not in legacy: comparable.pop(key,None)
    original={row['id']:row for row in legacy['transactions']}
    for row in comparable['transactions']:
        if 'account_id' not in original[row['id']]: row.pop('account_id')
    test.assertEqual(comparable,legacy)


class DatabaseMemory(unittest.TestCase):
    def setUp(self):
        self.db=LedgerDB(); self.db.add_account('amex','Synthetic','synthetic')
    def tearDown(self): self.db.close()

    def test_lossless_reviewed_roundtrip_repeated_migration_and_sql_monthly(self):
        ledger=reviewed_ledger()
        with patch('finance.mail.receipts.parse_message',side_effect=AssertionError('No reparsing')):
            self.assertTrue(self.db.migrate(ledger,account='amex'))
            assert_legacy_preserved(self,self.db.ledger(),ledger)
            before=self.db.fingerprint()
            self.assertFalse(self.db.migrate(ledger,account='amex'))
            self.assertEqual(self.db.fingerprint(),before)
        sql=self.db.monthly(); expected=aggregate(ledger['transactions'])
        sql[0].pop('review_note')
        self.assertEqual(sql,expected)
        self.assertEqual(self.db.status()['integrity_check'],['ok'])
        self.assertEqual(self.db.status()['foreign_key_check'],[])
        self.assertEqual(self.db.status()['counts']['corrections'],2)

    def test_changed_migration_and_invalid_rows_roll_back_every_entity(self):
        for mutate in (
            lambda x:x['transactions'][0].update(amount='0.001'),
            lambda x:x['links'][0].update(record_id='R9999'),
            lambda x:x['items'][0].update(record_id='R9999'),
            lambda x:x['records'][0].update(superseded_by='R9999'),
            lambda x:x['transactions'][0].update(accepted_category='Invented'),
            lambda x:x['monthly'][0].update(spending='999.99'),
            lambda x:x.update(monthly=[]),
            lambda x:x.update(invalid_extra=float('nan')),
        ):
            ledger=reviewed_ledger(); mutate(ledger)
            with self.assertRaises((ValueError,pg.IntegrityError)):
                self.db.migrate(ledger,account='amex')
            self.assertEqual(self.db.status()['counts']['transactions'],0)
            self.assertEqual(self.db.connection.execute('SELECT count(*) FROM entity_ids').fetchone()[0],0)
        ledger=reviewed_ledger(); self.db.migrate(ledger,account='amex')
        changed=deepcopy(ledger); changed['records'][0]['purpose']='Changed'
        with self.assertRaisesRegex(ValueError,'Changed migration'):
            self.db.migrate(changed,account='amex')
        assert_legacy_preserved(self,self.db.ledger(),ledger)

    def test_exact_cents_currency_and_settlement_sql(self):
        rows=import_csv(ROOT/'fixtures/statement.csv',namespace='synthetic')[:1]
        rows[0].update(id='one',date='2026-10-20',amount='0.10',accepted_category='Shopping',status='classified')
        entries=[rows[0],dict(rows[0],id='two',amount='0.20'),dict(rows[0],id='three',amount='-0.01'),
                 dict(rows[0],id='four',currency='USD',amount='1.23'),
                 dict(rows[0],id='five',amount='-100.00',kind='card_settlement'),
                 dict(rows[0],id='six',amount='0.07',accepted_category=None)]
        with self.db.atomic():
            for row in entries:self.db.insert('transactions',row,account='amex')
        self.assertEqual(self.db.monthly(),aggregate(entries))
        self.assertEqual(self.db.monthly()[0]['categories']['Shopping'],'0.29')
        self.assertEqual(self.db.monthly()[0]['spending'],'0.36')
        from finance.ledger.workbook import tables
        workbook=tables(self.db.ledger(),monthly_summaries=self.db.monthly())
        self.assertEqual(workbook['Transactions'][5][6],'')
        self.assertEqual(self.db.connection.execute('SELECT amount_minor FROM transactions WHERE id=\'T0001\'').fetchone()[0],10)
        self.db.connection.execute("UPDATE transactions SET amount_minor=11 WHERE id='T0001'")
        self.assertEqual(self.db.rows('transactions')[0]['amount'],'0.11')
        self.assertEqual(self.db.monthly(),aggregate(self.db.ledger()['transactions']))
        with self.assertRaises(ValueError): cents(0.1)
        with self.assertRaises(ValueError): cents('0.001')
        with self.assertRaises(ValueError): cents('100000000000000000000')

    def test_correction_precedence_raw_immutability_and_fk_rollback(self):
        ledger=reviewed_ledger(); self.db.migrate(ledger,account='amex')
        identifier=ledger['transactions'][0]['id']
        self.db.correct('transactions',identifier,'accepted_category','Shopping','Human reviewed')
        self.db.correct('records','R0001','purpose','Corrected purpose','Human reviewed')
        self.db.migrate(ledger,account='amex')
        current=self.db.ledger()
        row=next(r for r in current['transactions'] if r['id']==identifier)
        self.assertEqual(row['accepted_category'],'Shopping')
        self.assertEqual(current['records'][0]['purpose'],'Corrected purpose')
        before=self.db.status()['counts']['corrections']
        with self.assertRaises(pg.IntegrityError):
            self.db.correct('items','I0001','record_id','R9999','Invalid link')
        self.assertEqual(self.db.status()['counts']['corrections'],before)
        with self.assertRaisesRegex(ValueError,'immutable'):
            self.db.correct('transactions',identifier,'raw',{},'Not permitted')
        with self.assertRaises(pg.IntegrityError):
            self.db.connection.execute("UPDATE transactions SET raw_json='{}' WHERE id=?",(identifier,))

    def test_failed_direct_insert_does_not_consume_or_leave_an_identity(self):
        row=import_csv(ROOT/'fixtures/statement.csv',namespace='synthetic')[0]
        with self.assertRaises(ValueError):self.db.insert('transactions',row,account='missing')
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM entity_ids').fetchone()[0],0)
        self.assertEqual(self.db.insert('transactions',row,account='amex'),'T0001')



class DatabaseFiles(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-')
        self.root=Path(self.temporary.name)
        self.db=LedgerDB(self.root/'private'/'ledger.sqlite3')
        self.db.add_account('amex','Synthetic','synthetic')
    def tearDown(self): self.db.close(); self.temporary.cleanup()

    def csv(self,name='statement.csv',content=None):
        path=self.root/name
        path.write_bytes(content if content is not None else (ROOT/'fixtures/statement.csv').read_bytes())
        return path

    def test_source_registration_bytes_no_clobber_and_pending_overlap(self):
        path=self.csv(); source=register_source(self.db,path,account='amex',period='2026-10')
        archived=Path(source['archive_path'])
        self.assertEqual(archived.read_bytes(),path.read_bytes())
        self.assertEqual(archived.parts[-7:],('Sources','Statements','Synthetic','amex','2026','2026-10','statement.csv'))
        self.assertEqual(stat.S_IMODE(archived.stat().st_mode),0o600)
        self.assertEqual(register_source(self.db,path,account='amex',period='2026-10')['id'],source['id'])
        renamed=self.csv('renamed.csv')
        self.assertEqual(register_source(self.db,renamed,account='amex',period='2026-10')['id'],source['id'])
        self.assertEqual((archived.parent/'renamed.csv').read_bytes(),path.read_bytes())
        renamed.write_bytes(b'changed renamed original')
        with self.assertRaisesRegex(ValueError,'Changed source'):
            register_source(self.db,renamed,account='amex',period='2026-10')
        original=archived.read_bytes(); path.write_bytes(original+b'changed')
        with self.assertRaisesRegex(ValueError,'Changed source'):
            register_source(self.db,path,account='amex',period='2026-10')
        self.assertEqual(archived.read_bytes(),original)
        with self.assertRaises(pg.IntegrityError):
            self.db.connection.execute("UPDATE sources SET sha256='bad' WHERE id=?",(source['id'],))

    def test_duplicates_account_separation_and_backdated_ids(self):
        path=self.csv()
        self.assertEqual(add_statement(self.db,path,account='amex',period='2026-10'),6)
        before=self.db.rows('transactions')
        self.assertEqual(len([r for r in before if r['amount']=='12.34']),2)
        older=self.csv('older.csv',b'Date,Date Processed,Description,Amount\n09/01/2026,09/02/2026,SYNTHETIC EARLIER,0.10\n')
        add_statement(self.db,older,account='amex',period='2026-09')
        self.assertEqual(self.db.rows('transactions')[:6],before)
        self.assertEqual(self.db.rows('transactions')[-1]['id'],'T0007')
        self.db.add_account('bank','OtherBank','other-account')
        add_statement(self.db,path,account='bank',period='2026-10')
        self.assertEqual(self.db.status()['counts']['transactions'],13)

    def test_migration_archive_attach_existing_no_duplicate_and_corrections_survive(self):
        ledger=reviewed_ledger(); path=self.root/'reviewed.json'; path.write_text(json.dumps(ledger))
        result=migrate_file(self.db,path,account='amex')
        self.assertEqual(Path(result['legacy_backup']).read_bytes(),path.read_bytes())
        self.assertFalse(migrate_file(self.db,path,account='amex')['changed'])
        statement=self.csv(); source=register_source(self.db,statement,account='amex',period='2026-10')
        before=self.db.ledger()
        self.assertEqual(attach_statement(self.db,source['id'],account='amex'),6)
        self.assertEqual(attach_statement(self.db,source['id'],account='amex'),6)
        self.assertEqual(self.db.status()['counts']['transactions'],6)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM transaction_sources').fetchone()[0],6)
        identifier=ledger['transactions'][0]['id']
        self.db.correct('transactions',identifier,'amount','99.99','Reviewed amount')
        self.assertEqual(attach_statement(self.db,source['id'],account='amex'),6)
        self.assertEqual(next(r for r in self.db.rows('transactions') if r['id']==identifier)['amount'],'99.99')
        self.assertEqual(self.db.rows('records'),before['records'])

    def test_attachment_failure_rolls_back(self):
        ledger=reviewed_ledger(); self.db.migrate(ledger,account='amex')
        path=self.csv('extra.csv',(ROOT/'fixtures/statement.csv').read_bytes()+b'10/21/2026,10/22/2026,SYNTHETIC EXTRA,1.00\n')
        source=register_source(self.db,path,account='amex',period='2026-10')
        with self.assertRaisesRegex(ValueError,'incomplete or ambiguous'):
            attach_statement(self.db,source['id'],account='amex')
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM transaction_sources').fetchone()[0],0)
        self.assertEqual(self.db.status()['counts']['transactions'],6)

    def test_source_register_files_into_the_private_folder(self):
        private=self.root/'private'
        result=subprocess.run([sys.executable, '-m', 'finance', 'ledger','--db',self.db.path,'source-register',str(self.csv()),'--account','amex','--period','2026-10'],
                              cwd=ROOT,capture_output=True,text=True,env={**os.environ,'FINANCE_PRIVATE_DIR':str(private)})
        self.assertEqual(result.returncode,0,result.stderr)
        archived=Path(json.loads(result.stdout)['archive_path'])
        self.assertTrue(archived.is_relative_to(private/'Sources'/'Statements'))
        self.assertEqual(archived.read_bytes(),Path(self.csv()).read_bytes())

    def test_backup_api_consistency_private_and_unchanged_previous_backups(self):
        self.db.migrate(reviewed_ledger(),account='amex')
        backups=self.root/'Backups'
        first=self.db.backup(backups); original=first.read_bytes()
        self.db.correct('items','I0001','category','Home','Reviewed type')
        second=self.db.backup(backups)
        self.assertNotEqual(first,second); self.assertEqual(first.read_bytes(),original)
        restored=restore_backup(second,self.root/'restored')
        self.assertEqual(restored['schema_version'],35)
        with LedgerDB(self.root/'restored',create=False) as backup:
            self.assertEqual(backup.ledger(),self.db.ledger())
            self.assertEqual(backup.fingerprint(),self.db.fingerprint())
            self.assertEqual(backup.status()['foreign_key_check'],[])
        self.assertEqual(stat.S_IMODE(first.stat().st_mode),0o600)
        with self.assertRaisesRegex(ValueError,'empty database'):restore_backup(second,self.root/'restored')
        with self.db.atomic():
            with self.assertRaises(ValueError):self.db.backup(backups)

    def test_db_cli_export_numbers_persisted_ids_and_queries(self):
        ledger=reviewed_ledger()
        old=ledger['transactions'][0]['id']
        def replace(value):
            if isinstance(value,dict):return {k:replace(v) for k,v in value.items()}
            if isinstance(value,list):return [replace(v) for v in value]
            return 'T0099' if value==old else value
        ledger=replace(ledger)
        path=self.root/'reviewed.json'; path.write_text(json.dumps(ledger))
        dbpath=self.db.path
        def run(area,*args):
            return subprocess.run([sys.executable,'-m','finance',area,*map(str,args)],cwd=ROOT,check=True,capture_output=True,text=True)
        migrated=run('ledger','--db',dbpath,'migrate-json',path,'--account','amex')
        self.assertTrue(json.loads(migrated.stdout)['changed'])
        self.assertFalse(json.loads(run('ledger','--db',dbpath,'migrate-json',path,'--account','amex').stdout)['changed'])
        inter=self.root/'interchange.json'
        run('ledger','--db',dbpath,'export-json','--output',inter)
        assert_legacy_preserved(self,read_json(inter),ledger)
        monthly=json.loads(run('ledger','--db',dbpath,'monthly').stdout)
        self.assertEqual(monthly,ledger['monthly'])
        source=json.loads(run('ledger','--db',dbpath,'source-register',self.csv(),'--account','amex','--period','2026-10').stdout)
        run('ledger','--db',dbpath,'attach-statement','--source-id',source['id'],'--account','amex')
        self.assertEqual(self.db.status()['counts']['transactions'],6)
        args=['--db',dbpath,'--output-dir',self.root/'exports']
        numbers=ROOT/'.venv-numbers/bin/python'
        if numbers.exists():args += ['--numbers-python',numbers,'--numbers-path',self.root/'canonical'/'Finance.numbers','--sidecar-dir',self.root/'canonical'/'supporting']
        exported=json.loads(run('workbook',*args).stdout)
        sidecar=read_json(exported['ledger'])
        self.assertEqual(sidecar['transactions'][0]['id'],'T0099')
        self.assertEqual(sidecar['records'][0]['purpose'],'Reviewed purpose')
        from openpyxl import load_workbook
        book=load_workbook(exported['xlsx'])
        self.assertEqual(book['Transactions']['A2'].value,'T0099')
        self.assertEqual(book.sheetnames,['Transactions','Records','Items','Links','Monthly'])
        if numbers.exists():
            check="""import sys
from numbers_parser import Document
book=Document(sys.argv[1])
assert book.sheets['Transactions'].tables['Transactions'].cell(1,0).value=='T0099'
assert book.sheets['Transactions'].tables['Transactions'].cell(0,11).value=='Account'
assert book.sheets['Transactions'].tables['Transactions'].cell(1,11).value=='amex'
assert isinstance(book.sheets['Transactions'].tables['Transactions'].cell(1,4).value,(int,float))
assert len(book.sheets['Monthly'].tables)==2
assert book.sheets['Items'].tables['Items'].cell(1,5).value=='Technology'
assert book.sheets['Monthly'].tables[0].cell(1,2).formula is None
"""
            subprocess.run([str(numbers),'-c',check,exported['numbers']],check=True,capture_output=True,text=True)
        custody=json.loads(run('ledger','--db',dbpath,'sources').stdout)
        self.assertEqual(custody[0]['transaction_rows'],6)
        status=json.loads(run('ledger','--db',dbpath,'status').stdout)
        self.assertEqual(status['integrity_check'],['ok']); self.assertEqual(status['foreign_key_check'],[])
        backup=json.loads(run('ledger','--db',dbpath,'backup','--directory',self.root/'Backups').stdout)['backup']
        self.assertTrue(Path(backup).is_file())

    def test_migration_invalid_file_has_no_data_changes_or_lost_source(self):
        ledger=reviewed_ledger(); ledger['links'][0]['transaction_id']='T9999'
        path=self.root/'invalid.json'; path.write_text(json.dumps(ledger)); original=path.read_bytes()
        with self.assertRaises(pg.IntegrityError):migrate_file(self.db,path,account='amex')
        self.assertEqual(self.db.status()['counts']['transactions'],0)
        self.assertEqual(path.read_bytes(),original)
        self.assertEqual(self.db.status()['foreign_key_check'],[])

    def test_source_provenance_cannot_cross_accounts(self):
        path=self.csv()
        add_statement(self.db,path,account='amex',period='2026-10')
        self.db.add_account('bank','OtherBank','other')
        other=register_source(self.db,path,account='bank',period='2026-10')
        with self.assertRaisesRegex(pg.IntegrityError,'another account'):
            self.db.connection.execute('INSERT INTO transaction_sources VALUES(?,?,?,?,?)',('T0001',other['id'],2,'synthetic',1))
        self.assertEqual(self.db.connection.execute('SELECT count(*) FROM transaction_sources').fetchone()[0],6)

    def test_unrelated_database_is_rejected(self):
        path=self.root/'unrelated'
        other=pg.connect(pg.test_database(path,create=True))
        other.execute('DROP SCHEMA public CASCADE'); other.execute('CREATE SCHEMA public'); other.execute('CREATE TABLE unrelated(id INTEGER)')
        other.close()
        with self.assertRaisesRegex(ValueError,'unrelated'):LedgerDB(path)


class ReviewedControlShape(unittest.TestCase):
    def test_synthetic_91_58_10_18_lossless_shape(self):
        transactions=[]
        for i in range(91):
            transactions.append({'id':f'T{i+1:04d}','date':'2026-10-20' if i<85 else '2026-11-01',
                'processed_date':'2026-11-02','description':f'Synthetic merchant {i}','amount':'0.10','currency':'CAD',
                'kind':'spending','accepted_category':'Shopping' if i<89 else None,'status':'classified' if i<89 else 'needs_review',
                'namespace':'synthetic','raw':{'Date':'synthetic raw','Description':f'Synthetic merchant {i}','Amount':'0.10'},'provenance':[]})
        records=[{'id':f'R{i+1:04d}','date':None,'amount':None,'currency':None,'merchant':None,'reference':None,
                  'kind':'unsupported','status':'needs_review','source':{'message_id':f'synthetic-{i}'},'items':[],
                  'reviewed_extra':{'keep':i}} for i in range(58)]
        items=[{'id':f'I{i+1:04d}','name':f'Synthetic item {i}','description':'Synthetic description','quantity':1,
                'record_id':records[i]['id'],'record_ids':[records[i]['id']],
                'category':('Clothing','Technology','Home')[i%3]} for i in range(10)]
        links=[{'id':f'L{i+1:04d}','transaction_id':transactions[i]['id'],'record_id':records[i]['id'],
                'status':'reviewed','evidence':{'synthetic':True}} for i in range(18)]
        ledger={'schema_version':1,'transactions':transactions,'records':records,'items':items,'links':links,
                'monthly':aggregate(transactions),'review_queue':[r['id'] for r in records],
                'id_map':{e:{'original-'+r['id']:r['id'] for r in rows} for e,rows in
                          [('transactions',transactions),('records',records),('items',items),('links',links)]},
                'review_queue_present':'User extra retained','monthly:unusual-key':{'retained':True}}
        with LedgerDB() as db:
            db.add_account('amex','Synthetic','synthetic')
            db.migrate(ledger,account='amex')
            assert_legacy_preserved(self,db.ledger(),ledger)
            self.assertEqual([db.status()['counts'][e] for e in ('transactions','records','items','links')],[91,58,10,18])
            self.assertEqual(db.status()['foreign_key_check'],[])
