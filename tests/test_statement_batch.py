"""Synthetic schema1 upgrade, batch custody, exact asset and overlap acceptance."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from finance.ledger import pg
from finance.ledger.database import LedgerDB, restore_backup
from finance.statements.batch import plan_batch, apply_batch
from finance.sorting.transactions import import_csv, aggregate
from finance.ledger.workbook import export
from finance.ledger.storage import read_json
from statement_fixtures import pdf,bank,credit,wallet,card
from test_database import reviewed_ledger

ROOT=Path(__file__).resolve().parents[1]


class StatementBatch(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-');self.root=Path(self.tmp.name)
        self.db=LedgerDB(self.root/'private'/'ledger.sqlite3')
        for account,institution in [('cibc','CIBC'),('rbc','RBC'),('walmart','Walmart'),('card','Shakepay'),('wallet','Shakepay'),('amex','Amex')]:
            self.db.add_account(account,institution,'synthetic-'+account)
    def tearDown(self):self.db.close();self.tmp.cleanup()

    def document(self,format,account,pages,pair=None,name=None):
        path=self.root/(name or format+'.pdf');pdf(path,pages)
        result={'path':str(path),'format':format,'account':account}
        if pair:result['pair']=pair
        return result

    def test_paired_sources_cad_spend_not_funding_btc_reward_not_opening(self):
        docs=[self.document('shakepay-wallet','wallet',wallet(),'synthetic-pair'),self.document('shakepay-card','card',card(),'synthetic-pair')]
        config={'shakepay_card_control':'paired_funding','merchant_overrides':{'SYNTHETIC STORE':'Shopping'}}
        before=self.db.fingerprint()
        plan=plan_batch(self.db,docs,config)
        self.assertEqual(plan['counts'],{'validated':2});self.assertEqual(self.db.fingerprint(),before)
        with patch('finance.services.jev.JevClient.evaluate',side_effect=AssertionError('No model calls')):
            outcome=apply_batch(self.db,plan,config)
        self.assertTrue(outcome['complete'],outcome)
        self.assertEqual(self.db.status()['counts']['transactions'],8)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],4)
        rewards=self.db.connection.execute("SELECT SUM(quantity_units) FROM asset_events WHERE kind='reward'").fetchone()[0]
        self.assertEqual(rewards,2)
        self.assertEqual(self.db.connection.execute('SELECT SUM(quantity_units) FROM asset_events').fetchone()[0],6)
        self.assertEqual(self.db.connection.execute("SELECT closing_units FROM asset_balances WHERE symbol='BTC'").fetchone()[0],1000006)
        monthly=self.db.monthly()
        self.assertEqual(monthly,aggregate(self.db.ledger()['transactions']))
        self.assertEqual(monthly[0]['categories']['Shopping'],'8.00')
        self.assertEqual(monthly[0]['excluded_kinds']['internal_transfer'],'0.00')
        self.assertEqual(monthly[0]['excluded_kinds']['asset_acquisition'],'6.00')
        before=deepcopy(self.db.rows('transactions'))
        again=apply_batch(self.db,plan,config)
        self.assertEqual(again['counts'],{'already-applied':2})
        self.assertEqual(self.db.rows('transactions'),before)
        ledger=self.db.ledger();self.assertEqual(len(ledger['asset_events']),4)
        numbers=ROOT/'.venv-numbers/bin/python'
        exported=export(ledger,self.root/'export',preserve_ids=True,numbers_python=numbers if numbers.exists() else None)
        from openpyxl import load_workbook
        book=load_workbook(exported['xlsx'])
        self.assertEqual(book.sheetnames[-1],'Crypto Activity')
        self.assertEqual(book['Crypto Activity']['D2'].value,'BTC')
        self.assertEqual(book['Crypto Activity']['E2'].value,'0.00000002')
        if numbers.exists():
            script="""from numbers_parser import Document
import sys
book=Document(sys.argv[1])
assert len(book.sheets)==6
assert book.sheets['Crypto Activity'].tables['Crypto Activity'].cell(1,4).value=='0.00000002'
assert book.sheets['Crypto Activity'].tables['Crypto Activity'].cell(1,3).value=='BTC'
"""
            subprocess.run([str(numbers),'-c',script,exported['numbers']],check=True,capture_output=True)

    def test_wealthsimple_cash_csv_chains_its_running_balance_in_posting_order(self):
        self.db.add_account('ws','Wealthsimple','synthetic-ws')
        path=self.root/'ws.csv'
        # Posting order differs from the dates: the balance column is the truth.
        path.write_text('"date","transaction","description","amount","balance","currency"\n'
                        '"2030-11-22","REFER","Synthetic bonus","30.0","30.0","CAD"\n'
                        '"2030-11-21","EFT","Deposit","170.0","200.0","CAD"\n')
        doc={'path':str(path),'format':'wealthsimple-csv','account':'ws','start':'2030-11-01','end':'2030-11-30'}
        config={'movement_rules':[{'account':'ws','description':'Deposit','kind':'internal_transfer','reason':'Synthetic own-account top-up'}]}
        plan=plan_batch(self.db,[doc],config);self.assertEqual(plan['counts'],{'validated':1},plan)
        self.assertTrue(apply_batch(self.db,plan,config)['complete'])
        rows={r['description']:r for r in self.db.rows('transactions')}
        self.assertEqual((rows['Deposit']['kind'],rows['Deposit']['amount']),('internal_transfer','-170.00'))
        self.assertEqual(rows['Synthetic bonus']['kind'],'income')
        controls=json.loads(self.db.connection.execute('SELECT controls_json FROM statement_documents').fetchone()[0])
        self.assertEqual([(b['opening'],b['closing']) for b in controls['balances']],[(0,20000)])
        again=plan_batch(self.db,[doc],config);self.assertTrue(apply_batch(self.db,again,config)['complete'])
        self.assertEqual(len(self.db.rows('transactions')),2)
        broken=self.root/'broken.csv'
        broken.write_text(path.read_text().replace('"200.0"','"201.0"'))
        bad=plan_batch(self.db,[{**doc,'path':str(broken)}],config)
        self.assertEqual(bad['counts'],{'rejected':1})
        self.assertIn('running balance',json.dumps(bad))
        with self.assertRaises(Exception):
            plan_batch(self.db,[{**doc,'start':None}],config)['counts']['validated']

    def test_no_blanket_etransfer_exclusion_private_rule_and_income(self):
        doc=self.document('cibc-chequing','cibc',bank('cibc-chequing'))
        config={'movement_rules':[{'account':'cibc','description':'E-TRANSFER SYNTHETIC LANDLORD',
                                   'kind':'spending','category':'Housing & Utilities','reason':'Synthetic reviewed rent'}]}
        plan=plan_batch(self.db,[doc],config);self.assertEqual(plan['counts'],{'validated':1},plan)
        self.assertTrue(apply_batch(self.db,plan,config)['complete'])
        rows=self.db.rows('transactions');self.assertEqual(rows[0]['kind'],'spending')
        self.assertEqual(rows[0]['accepted_category'],'C0001')
        self.assertEqual(rows[2]['kind'],'income')
        self.assertEqual(self.db.monthly(),aggregate(self.db.ledger()['transactions']))
        self.assertEqual(self.db.monthly()[0]['spending'],'35.00')
        self.assertEqual(self.db.monthly()[0]['excluded_total'],'-200.00')

    def test_duplicate_purchases_and_reexport_provenance_without_more_spend(self):
        doc=self.document('rbc-mastercard','rbc',credit('rbc-mastercard'))
        plan=plan_batch(self.db,[doc]);self.assertEqual(plan['counts'],{'validated':1},plan)
        self.assertTrue(apply_batch(self.db,plan)['complete'])
        before=deepcopy(self.db.rows('transactions'))
        self.assertEqual(len([r for r in before if r['amount']=='13.00']),2)
        self.db.correct('transactions',before[1]['id'],'accepted_category','Shopping','Reviewed synthetic correction')
        changed=credit('rbc-mastercard');changed[0]['words'].append([400,700,450,708,'SYNTHETIC',0,0,0])
        doc2=self.document('rbc-mastercard','rbc',changed,name='reexport.pdf')
        plan=plan_batch(self.db,[doc2]);self.assertEqual(plan['counts'],{'validated':1},plan)
        self.assertTrue(apply_batch(self.db,plan)['complete'])
        self.assertEqual(self.db.status()['counts']['transactions'],4)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM statement_rows').fetchone()[0],8)
        self.assertEqual(self.db.rows('transactions')[1]['accepted_category'],'C0003')
        self.assertEqual(self.db.rows('transactions')[1]['raw'],before[1]['raw'])

    def test_bad_source_rejection_per_document_atomicity_stale_plan_and_unknown_format(self):
        valid=self.document('walmart-mastercard','walmart',credit('walmart-mastercard'))
        bad_pages=bank('rbc-chequing');next(w for w in bad_pages[0]['words'] if w[4]=='265.00')[4]='999.00'
        bad=self.document('rbc-chequing','rbc',bad_pages)
        unknown={'path':str(self.root/'not-read'),'format':'unsupported','account':'rbc'}
        plan=plan_batch(self.db,[valid,bad,unknown]);self.assertEqual(plan['counts'],{'validated':1,'rejected':2})
        outcome=apply_batch(self.db,plan);self.assertFalse(outcome['complete']);self.assertEqual(self.db.status()['counts']['transactions'],4)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM statement_dispositions').fetchone()[0],3)
        fresh=self.document('cibc-chequing','cibc',bank('cibc-chequing'))
        plan=plan_batch(self.db,[fresh]);Path(fresh['path']).write_bytes(b'changed')
        outcome=apply_batch(self.db,plan);self.assertEqual(outcome['counts'],{'rejected':1})
        self.assertEqual(self.db.status()['counts']['transactions'],4)

    def test_db_failure_rolls_back_entire_source_but_records_rejection(self):
        doc=self.document('rbc-mastercard','rbc',credit('rbc-mastercard'))
        plan=plan_batch(self.db,[doc]);original=self.db.insert;calls=[]
        def fail_second(*args,**kwargs):
            calls.append(1)
            if len(calls)==2:raise ValueError('Synthetic database failure')
            return original(*args,**kwargs)
        with patch.object(self.db,'insert',side_effect=fail_second):outcome=apply_batch(self.db,plan)
        self.assertFalse(outcome['complete']);self.assertEqual(self.db.status()['counts']['transactions'],0)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM statement_documents').fetchone()[0],0)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM statement_rows').fetchone()[0],0)
        self.assertEqual(self.db.status()['counts']['sources'],1)
        self.assertEqual(self.db.connection.execute('SELECT disposition FROM statement_dispositions').fetchone()[0],'rejected')
        self.assertTrue(apply_batch(self.db,plan)['complete'])

    def test_card_without_approved_pair_and_mismatched_funding_reject(self):
        docs=[self.document('shakepay-card','card',card(),'pair'),self.document('shakepay-wallet','wallet',wallet(),'pair')]
        self.assertIn('approval',plan_batch(self.db,docs)['documents'][0]['reason'])
        broken=card();next(w for w in broken[0]['words'] if w[4]=='+10.00')[4]='+11.00'
        docs[0]=self.document('shakepay-card','card',broken,'pair',name='bad-card.pdf')
        plan=plan_batch(self.db,docs,{'shakepay_card_control':'paired_funding'})
        self.assertEqual(plan['documents'][0]['disposition'],'rejected')

    def test_14_amex_1050_identities_attach_91_and_preserve_reviewed_raw(self):
        documents=[];legacy_rows=[]
        from datetime import date
        from calendar import monthrange
        for file_index in range(14):
            year=2025+file_index//12;month=file_index%12+1
            path=self.root/f'amex-{file_index}.csv'
            with path.open('w',newline='') as handle:
                writer=csv.writer(handle);writer.writerow(['Date','Date Processed','Description','Amount','Extra'])
                for j in range(75):
                    day=date(year,month,j%28+1).strftime('%d %b %Y')
                    writer.writerow([day,day,f'SYNTHETIC MERCHANT {file_index*75+j}','1.23','EXAMPLE extra source detail'])
            parsed=import_csv(path,namespace='synthetic-amex',date_format='%d %b %Y')
            legacy_rows.extend(parsed[:min(75,max(0,91-len(legacy_rows)))])
            documents.append({'path':str(path),'format':'amex-csv','account':'amex','period':f'{year}-{month:02d}',
                              'start':f'{year}-{month:02d}-01','end':f'{year}-{month:02d}-{monthrange(year,month)[1]:02d}'})
        for row in legacy_rows:
            row['raw'].pop('Extra');row.update(status='needs_review')
            self.db.insert('transactions',row,account='amex',reviewed=True)
        self.db.correct('transactions','T0001','accepted_category','Shopping','Existing reviewed category')
        before=deepcopy(self.db.rows('transactions'))
        plan=plan_batch(self.db,documents)
        self.assertEqual(plan['counts'],{'validated':14},plan)
        self.assertEqual(plan['totals'],{'new_transactions':959,'existing_transactions':91})
        outcome=apply_batch(self.db,plan);self.assertTrue(outcome['complete'],outcome)
        self.assertEqual(self.db.status()['counts']['transactions'],1050)
        self.assertEqual(self.db.rows('transactions')[:91],before)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM statement_rows').fetchone()[0],1050)
        raw=json.loads(self.db.connection.execute("SELECT raw_json FROM statement_rows WHERE transaction_id='T0001'").fetchone()[0])
        self.assertEqual(raw['evidence']['csv_raw']['Extra'],'EXAMPLE extra source detail')
        self.assertEqual(apply_batch(self.db,plan)['counts'],{'already-applied':14})
        self.assertEqual(self.db.status()['foreign_key_check'],[])

    def test_backup_restores_every_table_exactly(self):
        self.db.migrate(reviewed_ledger(),account='amex')
        before=deepcopy(self.db.ledger());snapshot=self.db.backup(self.root/'Backups')
        restore_backup(snapshot,self.root/'restored')
        with LedgerDB(self.root/'restored',create=False) as saved:
            self.assertEqual(saved.status()['schema_version'],36);self.assertEqual(saved.ledger(),before)
            self.assertEqual(saved.fingerprint(),self.db.fingerprint())

    def test_existing_amex_attachment_and_richer_same_filename_custody(self):
        from finance.ledger.sources import register_source
        from finance.ledger.workflows import attach_statement
        path=self.root/'monthly.csv'
        path.write_text('Date,Date Processed,Description,Amount\n03 Jan 2030,03 Jan 2030,SYNTHETIC GOODS,1.23\n03 Jan 2030,03 Jan 2030,SYNTHETIC GOODS,1.23\n')
        for row in import_csv(path,namespace='synthetic-amex',date_format='%d %b %Y'):
            self.db.insert('transactions',row,account='amex',reviewed=True)
        source=register_source(self.db,path,account='amex',period='2030-01')
        archived=Path(source['archive_path']).read_bytes()
        self.assertEqual(attach_statement(self.db,source['id'],account='amex',date_format='%d %b %Y'),2)
        doc={'path':str(path),'format':'amex-csv','account':'amex'}
        outcome=apply_batch(self.db,plan_batch(self.db,[doc]));self.assertTrue(outcome['complete'],outcome)
        self.assertEqual(self.db.status()['counts']['transactions'],2)
        path.write_text('Date,Date Processed,Description,Amount,Extra\n03 Jan 2030,03 Jan 2030,SYNTHETIC GOODS,1.23,extra\n03 Jan 2030,03 Jan 2030,SYNTHETIC GOODS,1.23,extra\n')
        with self.assertRaisesRegex(ValueError,'Changed source'):register_source(self.db,path,account='amex',period='2030-01')
        plan=plan_batch(self.db,[doc]);self.assertEqual(plan['totals']['existing_transactions'],2)
        self.assertTrue(apply_batch(self.db,plan)['complete'])
        self.assertEqual(Path(source['archive_path']).read_bytes(),archived)
        sources=self.db.connection.execute('SELECT filename FROM sources ORDER BY id').fetchall()
        self.assertEqual(len(sources),2);self.assertIn('--',sources[1][0])
        self.assertEqual(self.db.status()['counts']['transactions'],2)
        self.assertNotIn('Extra',self.db.rows('transactions')[0]['raw'])
        self.assertEqual(apply_batch(self.db,plan)['counts'],{'already-applied':1})

    def test_cli_plan_no_writes_apply_retry_and_no_report_clobber(self):
        doc=self.document('cibc-chequing','cibc',bank('cibc-chequing'))
        manifest=self.root/'manifest.json';manifest.write_text(json.dumps({'documents':[doc]}))
        plan=self.root/'plan.json';report=self.root/'apply.json';path=Path(self.db.path)
        before=self.db.fingerprint()
        command=[sys.executable, '-m', 'finance', 'import','--db',str(path)]
        result=subprocess.run(command+['--plan',str(manifest),'--output',str(plan)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(self.db.fingerprint(),before)
        self.assertEqual(self.db.status()['counts']['transactions'],0)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM statement_dispositions').fetchone()[0],0)
        result=subprocess.run(command+['--apply',str(plan),'--output',str(report)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr);self.assertTrue(read_json(report)['complete'])
        before_bytes=report.read_bytes()
        result=subprocess.run(command+['--apply',str(plan),'--output',str(report)],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0);self.assertIn('already exists',result.stderr)
        self.assertEqual(report.read_bytes(),before_bytes)
        result=subprocess.run(command+['--apply',str(plan),'--output',str(self.root/'retry.json')],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(read_json(self.root/'retry.json')['counts'],{'already-applied':1})

    def test_zero_activity_opening_assets_are_snapshots_not_rewards(self):
        from statement_fixtures import Pages,shake_header
        pages=wallet()[:1]
        for w in pages[0]['words']:
            if w[1]==100 and w[4]=='86.00':w[4]='100.00'
            elif w[1]==90 and abs(w[2]-205)<.1:w[4]='0.01000000'
            elif w[1]==90 and abs(w[2]-431)<.1:w[4]='1000.00'
        for w in pages[0]['words']:
            if w[1]==180 and w[4] in ('16.00','2.00'):w[4]='0.00'
            elif w[1]==180 and w[4]=='86.00':w[4]='100.00'
            elif w[1]==210 and w[4] in ('0.00000001','0.00000007'):w[4]='0.00000000'
            elif w[1]==210 and w[4]=='0.01000006':w[4]='0.01000000'
        for i,(label,symbol) in enumerate([('Cash account','CAD'),('Bitcoin','BTC'),('Ethereum','ETH')],2):
            p=Pages().page().text(30,50,label+' transactions');shake_header(p,80,symbol);p.text(30,120,'No account activity')
            p.pages[0]['number']=i;pages+=p.pages
        doc=self.document('shakepay-wallet','wallet',pages)
        plan=plan_batch(self.db,[doc]);self.assertEqual(plan['counts'],{'zero-activity':1},plan)
        result=apply_batch(self.db,plan);self.assertEqual(result['counts'],{'zero-activity':1})
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],0)
        self.assertEqual(self.db.connection.execute("SELECT opening_units FROM asset_balances WHERE symbol='BTC'").fetchone()[0],1000000)
        self.assertNotIn('asset_events',self.db.ledger())
        from finance.ledger.workbook import tables
        self.assertEqual(len(tables(self.db.ledger())),5)
        self.assertEqual(apply_batch(self.db,plan)['counts'],{'already-applied':1})

    def test_all_79_synthetic_source_dispositions_and_account_separation(self):
        docs=[]
        formats=[('cibc-chequing','CIBC',10),('cibc-visa-credit','CIBC',10),('rbc-chequing','RBC',11),
                 ('rbc-mastercard','RBC',11),('walmart-mastercard','Walmart',3),
                 ('shakepay-card','Shakepay',10),('shakepay-wallet','Shakepay',10)]
        for format,institution,count in formats:
            for i in range(count):
                account=f'{format}-{i}';self.db.add_account(account,institution,account)
                pages=bank(format) if 'chequing' in format else card() if format=='shakepay-card' else wallet() if format=='shakepay-wallet' else credit(format)
                docs.append(self.document(format,account,pages,pair=f'pair-{i}' if institution=='Shakepay' else None,name=account+'.pdf'))
        for i in range(14):
            account=f'amex-{i}';self.db.add_account(account,'Amex',account)
            path=self.root/(account+'.csv');path.write_text('Date,Date Processed,Description,Amount\n03 Jan 2030,03 Jan 2030,SYNTHETIC GOODS,1.23\n')
            docs.append({'path':str(path),'account':account,'format':'amex-csv'})
        config={'shakepay_card_control':'paired_funding'}
        plan=plan_batch(self.db,docs,config);self.assertEqual(plan['document_count'],79)
        self.assertEqual(plan['counts'],{'validated':79},plan)
        outcome=apply_batch(self.db,plan,config);self.assertEqual(outcome['counts'],{'applied':79},outcome)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM statement_dispositions').fetchone()[0],79)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM statement_pairs').fetchone()[0],10)
        self.assertEqual(self.db.status()['foreign_key_check'],[])
        self.assertEqual(self.db.monthly(),aggregate(self.db.ledger()['transactions']))

    def test_provenance_guards_and_backup_keep_native_assets(self):
        docs=[self.document('shakepay-wallet','wallet',wallet(),'pair'),self.document('shakepay-card','card',card(),'pair')]
        config={'shakepay_card_control':'paired_funding'}
        self.assertTrue(apply_batch(self.db,plan_batch(self.db,docs,config),config)['complete'])
        row=self.db.connection.execute('SELECT * FROM statement_rows WHERE asset_event_id IS NOT NULL LIMIT 1').fetchone()
        with self.assertRaises(pg.IntegrityError),self.db.atomic():
            self.db.connection.execute('INSERT INTO statement_rows VALUES(?,?,?,?,?,?,?)',
                (row['source_id'],'invalid-account','card',None,row['asset_event_id'],row['fact_hash'],row['raw_json']))
        with self.assertRaises(pg.IntegrityError),self.db.atomic():
            self.db.connection.execute('INSERT INTO statement_rows VALUES(?,?,?,?,?,?,?)',
                (row['source_id'],'invalid-fk','wallet',None,'A9999',row['fact_hash'],row['raw_json']))
        with self.assertRaises(pg.IntegrityError),self.db.atomic():
            self.db.connection.execute("UPDATE asset_events SET quantity_units=99")
        snapshot=self.db.backup(self.root/'Backups')
        restore_backup(snapshot,self.root/'restored')
        with LedgerDB(self.root/'restored',create=False,upgrade=False) as saved:
            self.assertEqual(saved.ledger(),self.db.ledger())
            self.assertEqual(saved.connection.execute('SELECT COUNT(*) FROM statement_pairs').fetchone()[0],1)
            self.assertEqual(saved.status()['foreign_key_check'],[])

    def test_usd_zero_controls_persist_without_usd_transactions_or_tokens(self):
        from statement_fixtures import wallet_usd
        doc=self.document('shakepay-wallet','wallet',wallet_usd())
        plan=plan_batch(self.db,[doc]);self.assertEqual(plan['counts'],{'validated':1},plan)
        self.assertTrue(apply_batch(self.db,plan)['complete'])
        controls=json.loads(self.db.connection.execute('SELECT controls_json FROM statement_documents').fetchone()[0])
        self.assertEqual(controls['zero_activity_currencies'][0]['currency'],'USD')
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],4)
        self.assertEqual(self.db.connection.execute("SELECT COUNT(*) FROM transactions WHERE currency='USD'").fetchone()[0],0)
        self.assertEqual(self.db.connection.execute("SELECT COUNT(*) FROM asset_balances WHERE symbol NOT IN ('BTC','ETH')").fetchone()[0],0)
        self.assertEqual(apply_batch(self.db,plan)['counts'],{'already-applied':1})

    def test_old_parser_plan_requires_fresh_plan_before_apply(self):
        doc=self.document('cibc-chequing','cibc',bank('cibc-chequing'))
        with patch('finance.statements.batch.VERSION','native-statements-v1'):
            old=plan_batch(self.db,[doc])
        result=apply_batch(self.db,old)
        self.assertEqual(result['counts'],{'rejected':1})
        self.assertIn('Source/parser plan changed',result['documents'][0]['reason'])
        self.assertEqual(self.db.status()['counts']['transactions'],0)

    def test_clipped_wallet_funding_accepts_only_reconciled_explicit_pair(self):
        from statement_fixtures import wallet_clipped_funding
        wallet_doc=self.document('shakepay-wallet','wallet',wallet_clipped_funding(),'pair')
        card_doc=self.document('shakepay-card','card',card(),'pair')
        config={'shakepay_card_control':'paired_funding'}
        for docs,rules in (([wallet_doc],config),([wallet_doc,dict(card_doc,pair='wrong')],config),([wallet_doc,card_doc],{})):
            plan=plan_batch(self.db,docs,rules)
            self.assertTrue(all(e['disposition']=='rejected' for e in plan['documents']),plan)
            self.assertFalse(apply_batch(self.db,plan,rules)['complete'])
            self.assertEqual(self.db.status()['counts']['transactions'],0)
        bad_card=card();next(w for w in bad_card[0]['words'] if w[4]=='+10.00')[4]='+11.00'
        bad_doc=self.document('shakepay-card','card',bad_card,'pair',name='wrong-amount.pdf')
        plan=plan_batch(self.db,[wallet_doc,bad_doc],config)
        self.assertEqual(plan['counts'],{'rejected':2})
        # Card-first manifests still apply the independently controlled wallet before the card.
        plan=plan_batch(self.db,[card_doc,wallet_doc],config)
        self.assertEqual(plan['counts'],{'validated':2},plan)
        self.assertEqual(plan['documents'][1]['clipped_funding_pair']['control']['clipped_wallet_rows'],1)
        outcome=apply_batch(self.db,plan,config);self.assertTrue(outcome['complete'],outcome)
        rows=self.db.rows('transactions')
        clipped=next(r for r in rows if r['description']=='Transfer from Shakepay Inc. to Shakepay Financial')
        self.assertEqual(clipped['kind'],'internal_transfer')
        raw=json.loads(self.db.connection.execute('SELECT raw_json FROM statement_rows WHERE transaction_id=?',(clipped['id'],)).fetchone()[0])
        self.assertIsNone(raw['timestamp']);self.assertIn('truncation_basis',raw['evidence'])
        self.assertEqual(raw['description'],clipped['description'])
        controls=json.loads(self.db.connection.execute("SELECT controls_json FROM statement_documents WHERE account_id='wallet'").fetchone()[0])
        self.assertEqual(controls['clipped_funding_pair']['card_document_key'],plan['documents'][0]['key'])
        self.assertEqual(self.db.monthly()[0]['excluded_kinds']['internal_transfer'],'0.00')
        before=deepcopy(self.db.ledger())
        self.assertEqual(apply_batch(self.db,plan,config)['counts'],{'already-applied':2})
        self.assertEqual(self.db.ledger(),before)

    def test_similar_wallet_transfer_remains_unsupported_even_with_pair(self):
        from statement_fixtures import wallet_clipped_funding
        wallet_doc=self.document('shakepay-wallet','wallet',wallet_clipped_funding(caption='Transfer from Shakepay Inc. to Another Financial'),'pair')
        card_doc=self.document('shakepay-card','card',card(),'pair')
        plan=plan_batch(self.db,[wallet_doc,card_doc],{'shakepay_card_control':'paired_funding'})
        self.assertEqual(plan['counts'],{'rejected':2})
        self.assertIn('Unknown Shakepay financial movement',plan['documents'][0]['reason'])
