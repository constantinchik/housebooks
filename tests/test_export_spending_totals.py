"""Export totals checked against SQL/pure accounting, independent of writer readback."""
import csv
from decimal import Decimal
from fnmatch import fnmatchcase
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from finance.ledger.database import LedgerDB
from finance.ledger.workbook import export, tables
from finance.sorting.categories import STARTING
from finance.sorting.transactions import aggregate, EXCLUDED_KINDS

ROOT=Path(__file__).resolve().parents[1]
CATEGORIES=STARTING.names
N=len(CATEGORIES)  # Monthly rows: N categories, Uncategorized (N+1), Total (N+2)


def evaluate_excel(book,coordinate):
    """Interpret SUMIFS criteria over actual exported cells; no app or engine required."""
    formula=book['Monthly'][coordinate].value
    if formula.startswith('=SUM('):
        return sum((evaluate_excel(book,c.coordinate) for row in book['Monthly'][formula[5:-1]] for c in row),Decimal(0))
    assert formula.startswith('=SUMIFS('),formula
    args=next(csv.reader([formula[8:-1]]))
    def column(reference):
        match=re.fullmatch(r'Transactions!([A-Z]+):\1',reference);assert match,reference
        from openpyxl.utils import column_index_from_string
        return column_index_from_string(match[1])-1
    amount=column(args[0]);conditions=[(column(ref),criterion) for ref,criterion in zip(args[1::2],args[2::2])]
    total=Decimal(0)
    for row in book['Transactions'].iter_rows(min_row=2,values_only=True):
        matches=[]
        for index,criterion in conditions:
            value='' if row[index] is None else str(row[index])
            matches.append(value!=criterion[2:] if criterion.startswith('<>') else fnmatchcase(value,criterion))
        if all(matches):total+=Decimal(str(row[amount]))
    return total


class ExportSpendingTotals(unittest.TestCase):
    def setUp(self):
        self.db=LedgerDB();self.db.add_account('synthetic','Amex','synthetic')
        values=[('10.25','spending','Shopping'),('-1.20','spending','Shopping'),
                ('4.56','spending',None),('-.78','spending',None),
                ('-500.00','income','Shopping'),('100.00','internal_transfer',None),
                ('25.00','asset_acquisition','Shopping'),('-30.00','asset_disposal',None),
                ('-1000.00','card_settlement','Shopping')]
        for index,(amount,kind,category) in enumerate(values):self.add(index,amount,kind,category)
        self.add(9,'7.89','spending',None,currency='USD');self.add(10,'-.89','spending',None,currency='USD')
        self.add(11,'2.22','spending','Food & Drink',date='2030-11-03')
        self.add(12,'-1.11','spending',None,date='2030-12-03')
        self.ledger=self.db.ledger();self.sql=self.db.monthly()
        self.assertEqual(self.sql,aggregate(self.db.ledger()['transactions']))
        self.assertEqual([(r['month'],r['currency'],r['unclassified'],r['spending']) for r in self.sql],
                         [('2030-10','CAD','3.78','12.83'),('2030-10','USD','7.00','7.00'),
                          ('2030-11','CAD','0.00','2.22'),('2030-12','CAD','-1.11','-1.11')])
    def tearDown(self):self.db.close()
    def add(self,index,amount,kind,category,date='2030-10-03',currency='CAD'):
        self.db.insert('transactions',{'id':'original-'+str(index),'date':date,'amount':amount,'currency':currency,
            'description':'SYNTHETIC '+str(index),'kind':kind,'accepted_category':category,
            # Deliberately misleading statuses prove that inclusion is semantic, not status based.
            'status':'classified' if category is None else 'needs_review','raw':{'synthetic':index},'provenance':[]},account='synthetic')

    def test_cached_rows_and_type_match_authoritative_spending(self):
        data=tables(self.ledger,monthly_summaries=self.sql)
        self.assertEqual(data['Transactions'][0][4:7],['Amount','Currency','Category'])
        self.assertEqual(data['Transactions'][0][11:],['Account','Type'])
        self.assertEqual([r[0] for r in data['Transactions'][1:]],[r['id'] for r in self.ledger['transactions']])
        self.assertEqual([r[12] for r in data['Transactions'][1:]],[r['kind'] for r in self.ledger['transactions']])
        blocks=[data['Monthly'][i:i+N+3] for i,row in enumerate(data['Monthly']) if row[0].startswith('Month:')]
        for block,summary in zip(blocks,self.sql):
            self.assertEqual([r[1] for r in block[1:]],list(CATEGORIES)+['Uncategorized','Total'])
            expected=[summary['categories'][c] for c in CATEGORIES]+[summary['unclassified'],summary['spending']]
            for row,value in zip(block[1:],expected):self.assertEqual(Decimal(str(row[2]['cached'])),Decimal(value))
            for row in block[1:-1]:
                self.assertNotIn('Status',row[2]['numbers_formula'])
                for kind in ('card_settlement',*EXCLUDED_KINDS):
                    self.assertIn(f'Transactions::Type,"<>{kind}"',row[2]['numbers_formula'])
            self.assertIn('Transactions::Category,""',block[N+1][2]['numbers_formula'])

    def test_xlsx_criteria_evaluate_to_sql_even_with_excluded_categories_edited(self):
        from openpyxl import load_workbook
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            result=export(self.ledger,tmp,preserve_ids=True);book=load_workbook(result['xlsx'])
            self.assertEqual(book['Transactions']['L1'].value,'Account');self.assertEqual(book['Transactions']['M1'].value,'Type')
            for row in book['Transactions'].iter_rows(min_row=2):
                row[7].value='arbitrary mutable status'
                if row[12].value in ('card_settlement',*EXCLUDED_KINDS):row[6].value='Shopping'
            for offset,summary in enumerate(self.sql):
                start=offset*(N+4)+2
                expected=[summary['categories'][c] for c in CATEGORIES]+[summary['unclassified'],summary['spending']]
                for i,value in enumerate(expected):self.assertEqual(evaluate_excel(book,f'C{start+i}'),Decimal(value))
                self.assertEqual(book['Monthly'][f'C{start+N+1}'].value,f'=SUM(C{start}:C{start+N})')

    def test_actual_numbers_snapshot_matches_sql_not_only_tables(self):
        numbers=ROOT/'.venv-numbers/bin/python'
        if not numbers.exists():self.skipTest('Optional Numbers environment absent')
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            expected=Path(tmp)/'sql-expected.json';expected.write_text(json.dumps(self.sql))
            result=export(self.ledger,tmp,preserve_ids=True,numbers_python=numbers)
            self.assertEqual(len(list(Path(tmp).glob('*.numbers'))),1)
            script='''import sys,json
from decimal import Decimal
from numbers_parser import Document
book=Document(sys.argv[1]);expected=json.load(open(sys.argv[2]))
def cents(value):
    assert isinstance(value,(int,float))
    exact=Decimal(str(value));rounded=exact.quantize(Decimal('.01'))
    assert abs(exact-rounded)<=Decimal('.000000001')
    return rounded
assert len(book.sheets)==5
transactions=book.sheets['Transactions'].tables['Transactions']
assert transactions.cell(0,11).value=='Account' and transactions.cell(0,12).value=='Type'
assert transactions.cell(1,0).value=='T0001'
monthly=book.sheets['Monthly'].tables
assert len(monthly)==len(expected)
for table,summary in zip(monthly,expected):
    assert table.name=='Month '+summary['month']+' '+summary['currency']
    assert table.cell(U,1).value=='Uncategorized' and table.cell(T,1).value=='Total'
    assert cents(table.cell(U,2).value)==Decimal(summary['unclassified']), (table.name,'Uncategorized',table.cell(U,2).value,summary['unclassified'])
    assert cents(table.cell(T,2).value)==Decimal(summary['spending']), (table.name,'Total',table.cell(T,2).value,summary['spending'])
    assert sum((cents(table.cell(r,2).value) for r in range(1,T)),Decimal(0))==Decimal(summary['spending']), (table.name,'Sum',[(r,table.cell(r,2).value) for r in range(1,T)])
    assert table.cell(T,2).formula is None
'''
            script=f'U={N+1}\nT={N+2}\n'+script
            checked=subprocess.run([str(numbers),'-c',script,result['numbers'],str(expected)],capture_output=True,text=True)
            self.assertEqual(checked.returncode,0,checked.stderr)


class ExportLegacyKinds(unittest.TestCase):
    def check_legacy(self,null_kind):
        from copy import deepcopy
        rows=[{'id':f'T{i+1:04d}','date':'2030-01-01','description':'SYNTHETIC','amount':amount,
               'currency':'CAD','raw':{},'provenance':[],'accepted_category':category}
              for i,(amount,category) in enumerate((('1.00',None),('2.00','Shopping'),('-.25',None)))]
        if null_kind:
            for row in rows:row['kind']=None
        original=deepcopy(rows)
        # SQL canonical rows require a kind; legacy absent/null has spending semantics.
        normalized=[dict(row,kind='spending') for row in rows]
        with LedgerDB() as db:
            db.add_account('synthetic','Amex','synthetic')
            for row in normalized:db.insert('transactions',row,account='synthetic')
            expected=db.monthly()
        self.assertEqual(expected,aggregate(normalized))
        self.assertEqual((expected[0]['unclassified'],expected[0]['spending']),('0.75','2.75'))
        ledger={'transactions':rows}
        data=tables(ledger)
        self.assertEqual([r[12] for r in data['Transactions'][1:]],['spending']*3)
        self.assertEqual(data['Monthly'][N+1][2]['cached'],0.75)
        self.assertEqual(data['Monthly'][N+2][2]['cached'],2.75)
        self.assertEqual(rows,original) # Fallback is export-local; never mutate legacy evidence.
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            numbers=ROOT/'.venv-numbers/bin/python'
            result=export(dict(ledger,monthly=expected),tmp,preserve_ids=True,
                          numbers_python=numbers if numbers.exists() else None)
            from openpyxl import load_workbook
            book=load_workbook(result['xlsx'])
            self.assertEqual(evaluate_excel(book,f'C{N+2}'),Decimal(expected[0]['unclassified']))
            self.assertEqual(evaluate_excel(book,f'C{N+3}'),Decimal(expected[0]['spending']))
            if numbers.exists():
                script='''import sys
from numbers_parser import Document
book=Document(sys.argv[1])
transactions=book.sheets['Transactions'].tables['Transactions']
assert all(transactions.cell(r,12).value=='spending' for r in (1,2,3))
monthly=book.sheets['Monthly'].tables[0]
assert monthly.cell(U,2).value==.75 and monthly.cell(T,2).value==2.75
'''
                script=f'U={N+1}\nT={N+2}\n'+script
                checked=subprocess.run([str(numbers),'-c',script,result['numbers']],capture_output=True,text=True)
                self.assertEqual(checked.returncode,0,checked.stderr)
        self.assertEqual(rows,original)

    def test_missing_kind_exports_as_spending(self):
        self.check_legacy(False)

    def test_null_kind_exports_as_spending(self):
        self.check_legacy(True)
