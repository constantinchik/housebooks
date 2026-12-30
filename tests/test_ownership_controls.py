"""Exact native ownership and bounded, qualified printed display comparisons."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from finance.ledger.database import LedgerDB
from finance.statements.batch import plan_batch, apply_batch
from finance.statements import parse_pdf, ParseError
from statement_fixtures import Pages,wallet,wallet_usd,pdf,shake_row

ROOT=Path(__file__).resolve().parents[1]


def printed(cents):
    return f'{cents//100}.{cents%100:02d}'


def ownership_fixture(market_residual=0,cost_residual=0,usd=False):
    """Three nonzero owned components, independently reconciling native ETH."""
    pages=wallet_usd() if usd else wallet()
    for w in pages[0]['words']:
        if w[1]==120:
            if abs(w[2]-205)<.1:w[4]='1.00000000'
            elif abs(w[2]-431)<.1:w[4]='2000.00'
            elif abs(w[2]-545)<.1:w[4]='1500.00'
        elif w[1]==240 and (abs(w[2]-461)<.1 or abs(w[2]-545)<.1):w[4]='1.00000000'
    pages[-1]['words']=[w for w in pages[-1]['words'] if w[1]!=480]
    p=Pages().page()
    shake_row(p,480,'Starting balance','ETH',None,'0.00000000',symbol='ETH',snapshot=True)
    shake_row(p,520,'Transfer','Received ETH',None,'+1.00000000',symbol='ETH')
    shake_row(p,560,'Closing balance','ETH',None,'1.00000000',symbol='ETH',snapshot=True)
    pages[-1]['words']+=p.pages[0]['words']
    p=Pages().page().text(50,130,'Total balance')
    p.text(0,130,printed(308601+market_residual),right=431).text(0,130,printed(238600+cost_residual),right=545)
    pages[0]['words']+=p.pages[0]['words']
    return pages


class OwnershipControls(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-');self.root=Path(self.tmp.name)
        self.db=LedgerDB(self.root/'private'/'ledger.sqlite3');self.db.add_account('wallet','Shakepay','synthetic-wallet')
    def tearDown(self):self.db.close();self.tmp.cleanup()
    def document(self,pages,name='wallet.pdf'):
        path=self.root/name;pdf(path,pages)
        return {'path':str(path),'format':'shakepay-wallet','account':'wallet'}
    def parse(self,pages,name='wallet.pdf'):
        doc=self.document(pages,name);return doc,parse_pdf(doc['path'],'shakepay-wallet')
    def assert_rejected(self,pages,pattern):
        doc=self.document(pages)
        with self.assertRaisesRegex(ParseError,pattern):parse_pdf(doc['path'],'shakepay-wallet')
        plan=plan_batch(self.db,[doc]);self.assertEqual(plan['counts'],{'rejected':1},plan)
        result=apply_batch(self.db,plan);self.assertFalse(result['complete'])
        self.assertEqual(self.db.status()['counts']['transactions'],0)
        self.assertEqual(self.db.status()['counts']['sources'],0)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],0)
        return plan

    def test_matching_native_and_exact_printed_totals(self):
        doc,parsed=self.parse(ownership_fixture())
        reconciliation=parsed.controls['ownership_summary']['reconciliation']
        self.assertTrue(all(c['classification']=='exact' for c in reconciliation['native_quantities']))
        market,cost=reconciliation['display_totals']
        self.assertEqual(market['printed_component_sum_minor'],308601)
        self.assertEqual(cost['printed_component_sum_minor'],238600)
        self.assertEqual((market['classification'],cost['classification']),('exact','exact'))
        self.assertEqual(parsed.controls['warnings'],[])
        self.assertTrue(apply_batch(self.db,plan_batch(self.db,[doc]))['complete'])
        self.assertEqual(len(self.db.rows('transactions')),4)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],5)

    def test_signed_one_and_two_cent_market_boundaries_warn_not_exact(self):
        original_logical=None
        for residual in (-2,-1,1,2):
            with self.subTest(residual=residual):
                doc,parsed=self.parse(ownership_fixture(residual),str(residual)+'.pdf')
                original=Path(doc['path']).read_bytes()
                control=parsed.controls['ownership_summary']['reconciliation']['display_totals'][0]
                self.assertEqual(control['classification'],'display_rounding_consistent')
                self.assertEqual(control['signed_residual_minor'],residual)
                self.assertEqual(control['printed_component_sum_minor'],308601)
                self.assertEqual(control['raw_printed_total'],printed(308601+residual))
                self.assertEqual(control['source_precision_dp'],2)
                self.assertEqual(control['potentially_rounded_components'],['BTC','CAD','ETH'])
                self.assertEqual((control['potentially_rounded_component_count'],control['bound_minor']),(3,2))
                self.assertEqual(control['component_count'],3)
                self.assertIn('nearest-cent',control['assumption'])
                self.assertIn('WARN',control['warning']);self.assertIn('actual rounding method',control['warning'])
                self.assertIn('not exact reconciliation',control['warning'])
                plan=plan_batch(self.db,[doc]);self.assertEqual(plan['counts'],{'validated':1},plan)
                self.assertTrue(plan['documents'][0]['warnings'])
                result=apply_batch(self.db,plan);self.assertTrue(result['complete'],result)
                self.assertTrue(result['documents'][0]['warnings'])
                self.assertEqual(Path(doc['path']).read_bytes(),original)
                self.assertEqual(self.db.status()['counts']['transactions'],4)
                self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],5)
                if original_logical is None:original_logical=parsed.logical()
                self.assertEqual(parsed.logical(),original_logical) # No residual becomes a movement.
                raw=self.db.connection.execute('SELECT controls_json FROM statement_documents ORDER BY source_id DESC LIMIT 1').fetchone()[0]
                self.assertEqual(json.loads(raw)['ownership_summary']['reconciliation']['display_totals'][0],control)
                before=deepcopy(self.db.ledger())
                retry=apply_batch(self.db,plan);self.assertEqual(retry['counts'],{'already-applied':1})
                self.assertTrue(retry['documents'][0]['warnings']);self.assertEqual(self.db.ledger(),before)

    def test_three_cent_market_and_one_cent_cost_mismatches_reject(self):
        for market,cost in ((3,0),(-3,0),(0,1),(0,-1)):
            with self.subTest(market=market,cost=cost):
                plan=self.assert_rejected(ownership_fixture(market,cost),'total disagrees')
                control=plan['documents'][0]['control_failure']
                self.assertEqual(control['classification'],'rejected')
                self.assertEqual(control['signed_residual_minor'],market or cost)
                self.assertEqual(control['bound_minor'],2 if market else 0)
                self.assertEqual(len(control['display_totals']),2)
                audit=json.loads(self.db.connection.execute('SELECT details_json FROM statement_dispositions ORDER BY id DESC LIMIT 1').fetchone()[0])
                self.assertEqual(audit,control)

    def test_original_fabricated_999_totals_and_eth_holding_reject(self):
        pages=wallet();p=Pages().page().text(50,130,'Total balance')
        p.text(0,130,'999.00',right=431).text(0,130,'999.00',right=545);pages[0]['words']+=p.pages[0]['words']
        self.assert_rejected(pages,'total disagrees')
        pages=wallet();next(w for w in pages[0]['words'] if w[1]==120 and abs(w[2]-205)<.1)[4]='1.00000000'
        self.assert_rejected(pages,'Owned ETH quantity')

    def test_smallest_native_quantity_disagreements_reject(self):
        for symbol,y,value in (('CAD',100,'86.01'),('BTC',90,'0.01000007'),('ETH',120,'1.00000001')):
            with self.subTest(symbol=symbol):
                pages=ownership_fixture();next(w for w in pages[0]['words'] if w[1]==y and abs(w[2]-205)<.1)[4]=value
                plan=self.assert_rejected(pages,'Owned '+symbol+' quantity')
                control=plan['documents'][0]['control_failure']
                self.assertEqual(control['owned_units']-control['native_closing_units'],1)

    def test_missing_duplicate_unknown_coverage_cannot_inflate_bound(self):
        for symbol,y in (('CAD',100),('BTC',90),('ETH',120)):
            with self.subTest(missing=symbol):
                pages=ownership_fixture();pages[0]['words']=[w for w in pages[0]['words'] if w[1]!=y]
                self.assert_rejected(pages,'component coverage')
            with self.subTest(duplicate=symbol):
                pages=ownership_fixture();copies=[deepcopy(w) for w in pages[0]['words'] if w[1]==y]
                for w in copies:w[1]+=4;w[3]+=4
                pages[0]['words']+=copies
                self.assert_rejected(pages,'Duplicate wallet ownership')
        pages=ownership_fixture();next(w for w in pages[0]['words'] if w[1]==120 and w[4]=='Ethereum')[4]='UNKNOWN'
        self.assert_rejected(pages,'ownership summary shape')

    def test_zero_usd_and_unit_quote_add_no_rounding_capacity(self):
        doc,parsed=self.parse(ownership_fixture(2,usd=True))
        summary=parsed.controls['ownership_summary'];usd=summary['holdings']['USD']['values']
        self.assertEqual((usd['quantity_units'],usd['market_value_minor'],usd['original_cost_minor']),(0,0,0))
        self.assertEqual(usd['market_price_units_8dp'],135000000)
        control=summary['reconciliation']['display_totals'][0]
        self.assertEqual((control['component_count'],control['potentially_rounded_component_count']),(4,3))
        self.assertNotIn('USD',control['potentially_rounded_components'])
        self.assertTrue(apply_batch(self.db,plan_batch(self.db,[doc]))['complete'])
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],5)
        self.assertEqual(self.db.connection.execute("SELECT COUNT(*) FROM asset_events WHERE symbol='USD'").fetchone()[0],0)
        # Three cents cannot acquire capacity merely by adding an established zero USD row.
        bad=ownership_fixture(3,usd=True);bad_doc=self.document(bad,'bad-usd-bound.pdf')
        self.assertEqual(plan_batch(self.db,[bad_doc])['counts'],{'rejected':1})

    def test_zero_custody_excluded_but_displayed_zero_with_custody_counts(self):
        pages=wallet();p=Pages().page().text(50,130,'Total balance')
        p.text(0,130,'1086.03',right=431).text(0,130,'886.00',right=545);pages[0]['words']+=p.pages[0]['words']
        plan=self.assert_rejected(pages,'total disagrees')
        self.assertEqual(plan['documents'][0]['control_failure']['potentially_rounded_components'],['BTC','CAD'])
        pages=ownership_fixture(2)
        next(w for w in pages[0]['words'] if w[1]==120 and abs(w[2]-431)<.1)[4]='0.00'
        next(w for w in pages[0]['words'] if w[1]==130 and abs(w[2]-431)<.1)[4]='1086.03'
        doc,parsed=self.parse(pages,'displayed-zero.pdf')
        control=parsed.controls['ownership_summary']['reconciliation']['display_totals'][0]
        self.assertEqual(control['potentially_rounded_component_count'],3)
        self.assertEqual(control['classification'],'display_rounding_consistent')

    def test_nearest_cent_two_cent_endpoint_is_only_an_assumption(self):
        from decimal import ROUND_HALF_EVEN
        amounts=[Decimal(v) for v in ('100.005','200.005','300.005')]
        printed_sum=sum(v.quantize(Decimal('.01'),rounding=ROUND_HALF_EVEN) for v in amounts)
        printed_total=sum(amounts).quantize(Decimal('.01'),rounding=ROUND_HALF_EVEN)
        self.assertEqual(printed_total-printed_sum,Decimal('.02'))
        _,parsed=self.parse(ownership_fixture(2))
        control=parsed.controls['ownership_summary']['reconciliation']['display_totals'][0]
        self.assertIn('unspecified tie handling',control['assumption'])
        self.assertNotEqual(control['classification'],'exact')
