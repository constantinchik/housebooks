"""Synthetic workbook and private override seams; never accesses profile data."""
from copy import deepcopy
from pathlib import Path
import tempfile
import json
import subprocess
import unittest

from finance.ledger.workbook import tables, xlsx_export, check_integrity
from finance.ledger.identifiers import readable_ids, original_ids
from finance.sorting.categories import STARTING
from finance.sorting.transactions import import_csv
from seed import sorted_rows

CATEGORIES = STARTING.names

ROOT = Path(__file__).resolve().parents[1]


class WorkbookRefinements(unittest.TestCase):
    def ledger(self):
        rows = import_csv(ROOT/'fixtures/statement.csv', namespace='synthetic')
        for row in rows:
            row['status']='needs_review'
        return {'transactions': rows, 'records': [
            {'id':'rec-z','date':'2026-10-02','kind':'paid_receipt'},
            {'id':'rec-a','date':'2026-10-01','kind':'paid_receipt','superseded_by':'rec-z'},
            {'id':'noise','date':'2026-10-01','kind':'Prior items review'}],
            'items':[{'id':'item-z','record_id':'noise','record_ids':['noise','rec-a'],
                      'name':'Synthetic item','description':'Synthetic full description','quantity':1,'category':'Shopping'}],
            'links':[{'id':'link-z','transaction_id':rows[0]['id'],'record_id':'rec-a','status':'review','evidence':[]}],
            'review_queue':['noise','rec-a']}

    def test_short_ids_sort_remap_restore_and_are_idempotent(self):
        original=self.ledger()
        before=deepcopy(original)
        result=readable_ids(original)
        self.assertEqual(original,before)
        self.assertEqual([r['id'] for r in result['records']],['R0001','R0002'])
        self.assertEqual(result['records'][0]['superseded_by'],'R0002')
        self.assertEqual(result['items'][0]['id'],'I0001')
        self.assertEqual(result['items'][0]['record_id'],'R0001')
        self.assertEqual(result['items'][0]['record_ids'],['R0001'])
        self.assertEqual(result['links'][0]['id'],'L0001')
        self.assertEqual(result['links'][0]['record_id'],'R0001')
        self.assertTrue(result['links'][0]['transaction_id'].startswith('T'))
        self.assertEqual(result['review_queue'],['R0001'])
        check_integrity(result)
        self.assertEqual(readable_ids(result),result)
        restored=original_ids(result)
        self.assertEqual(restored['records'][0]['id'],'rec-a')
        ordered=sorted(original['transactions'],key=lambda r:(r['date'],r['id']))
        self.assertEqual(result['id_map']['transactions'],{r['id']:f'T{i:04d}' for i,r in enumerate(ordered,1)})

    def test_existing_id_map_does_not_skip_new_original_id_rows(self):
        original=self.ledger()
        short=readable_ids(original)
        new=deepcopy(original['transactions'][0])
        new.update(id='synthetic-new-original',date='2026-09-01')
        short['transactions'].append(new)
        result=readable_ids(short)
        self.assertEqual(result['id_map']['transactions']['synthetic-new-original'],'T0001')
        self.assertEqual(result['transactions'][0]['id'],'T0001')
        self.assertEqual(len(result['transactions']),len(original['transactions'])+1)
        self.assertEqual(readable_ids(result),result)

    def test_monthly_formulas_use_only_transactions_and_currency(self):
        ledger=self.ledger()
        ledger['records']=[];ledger['items']=[];ledger['links']=[]
        ledger['transactions']=[r for r in ledger['transactions'] if r['date'].startswith('2026-10')]
        ledger['transactions'][0]['accepted_category']='Shopping'
        foreign=deepcopy(ledger['transactions'][0])
        foreign.update(id='foreign',currency='USD')
        ledger['transactions'].append(foreign)
        data=tables(ledger)
        captions=[row for row in data['Monthly'] if row[0].startswith('Month:')]
        self.assertEqual(len(captions),2)
        self.assertEqual([r[1] for r in data['Monthly'][1:len(CATEGORIES)+1]],list(CATEGORIES))
        formula=data['Monthly'][1][2]
        for native,excel,kind in (('Transactions::Type','Transactions!M:M',kind) for kind in
                                  ('card_settlement','income','internal_transfer','asset_acquisition','asset_disposal')):
            self.assertIn(f'{native},"<>{kind}"',formula['numbers_formula'])
            self.assertIn(f'{excel},"<>{kind}"',formula['formula'])
        self.assertIn('Transactions::Category,"Housing & Utilities",Transactions::Currency,"CAD"',formula['numbers_formula'])
        self.assertIn('Transactions!G:G,"Housing & Utilities",Transactions!F:F,"CAD"',formula['formula'])
        self.assertEqual(data['Monthly'][len(CATEGORIES)+1][1],'Uncategorized')
        self.assertEqual(data['Monthly'][len(CATEGORIES)+2][2]['formula'],f'SUM(C2:C{len(CATEGORIES)+2})')
        n=len(CATEGORIES)  # second block: blank, caption, then categories from XLSX row n+6
        self.assertEqual(data['Monthly'][2*n+6][2]['formula'],f'SUM(C{n+6}:C{2*n+6})')
        self.assertNotIn('Source Total',str(data['Monthly']))
        self.assertIsInstance(data['Transactions'][1][4],float)
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as temporary:
            path=Path(temporary)/'formulas.xlsx'
            xlsx_export(data,path)
            from openpyxl import load_workbook
            book=load_workbook(path)
            self.assertEqual(book['Monthly']['C2'].value,'='+formula['formula'])
            self.assertEqual(book['Monthly']['C2'].data_type,'f')
            self.assertEqual(book['Monthly'][f'C{2*n+7}'].value,f'=SUM(C{n+6}:C{2*n+6})')

    def test_item_category_validation(self):
        ledger=readable_ids(self.ledger())
        ledger['items'][0]['category']='Invalid'
        with self.assertRaisesRegex(ValueError,'item category'):
            check_integrity(ledger)

    def test_native_monthly_tables_are_stacked_and_snapshot_values_read_back(self):
        from finance.ledger.workbook import export
        numbers=ROOT/'.venv-numbers/bin/python'
        if not numbers.exists():
            self.skipTest('optional numbers-parser environment absent')
        rows=sorted_rows(import_csv(ROOT/'fixtures/statement.csv',namespace='synthetic'))
        rows['transactions'][0]['accepted_category']='Shopping'
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as temporary:
            result=export(rows,temporary,numbers_python=numbers)
            script = f"U={len(CATEGORIES)+1}\nT={len(CATEGORIES)+2}\n" + """import sys
from numbers_parser import Document
book=Document(sys.argv[1])
tables=book.sheets['Monthly'].tables
assert len(tables)==2
assert [t.name for t in tables]==['Month 2026-10 CAD','Month 2026-11 CAD']
assert tables[0].cell(0,2).value=='Amount'
assert tables[0].cell(1,2).value==0
assert abs(tables[0].cell(3,2).value-12.34)<1e-9
assert abs(tables[0].cell(U,2).value-12.34)<1e-9
assert abs(tables[0].cell(T,2).value-24.68)<1e-9
assert tables[1].cell(1,2).value==0
assert abs(tables[1].cell(U,2).value-9.99)<1e-9
assert abs(tables[1].cell(T,2).value-9.99)<1e-9
assert tables[0].cell(1,2).formula is None
"""
            subprocess.run([str(numbers),'-c',script,result['numbers']],check=True,capture_output=True,text=True)
            self.assertFalse(result['numbers_formulas'])
            self.assertTrue(Path(result['ledger']).is_file())
            saved=json.loads(Path(result['ledger']).read_text())
            self.assertIn('id_map',saved)

    def test_inventory_types_and_legacy_shopping_export(self):
        ledger=readable_ids(self.ledger())
        for category in ('Clothing','Technology','Home','Other','','Shopping'):
            ledger['items'][0]['category']=category
            check_integrity(ledger)
        for category in ('Food & Drink','Digital','Subscription'):
            ledger['items'][0]['category']=category
            with self.assertRaisesRegex(ValueError,'item category'):
                check_integrity(ledger)

    def test_private_durable_mapping_uses_inventory_vocabulary(self):
        from finance.mail.receipts import parse_message
        message={'id':'synthetic-inventory','sender':'orders@amazon.ca','subject':'Ordered: Synthetic listing',
                 'received_at':'2026-10-20T15:00:00Z',
                 'text':'Date: 2026-10-20\nOrder # 123-1234567-1234567\n1 x Synthetic listing — CAD $10.00\nTotal: CAD $10.00'}
        for category in ('Clothing','Technology','Home','Other',''):
            config={'durable_items':{'Synthetic listing':{'durable':True,'name':'Synthetic item','category':category}}}
            records=parse_message(message,config)
            self.assertEqual(records[0]['items'][0]['category'],category)
        config['durable_items']['Synthetic listing']['category']='Shopping'
        with self.assertRaisesRegex(ValueError,'item category'):
            parse_message(message,config)
