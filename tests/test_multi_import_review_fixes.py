"""Independent review failures, exercised through immutable snapshots and native PDFs."""
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from finance.ledger.database import LedgerDB
from finance.statements.batch import plan_batch, apply_batch
import finance.statements.batch as batch
from finance.statements import parse_pdf, ParseError
from finance.statements.shakepay import funding_basis
from finance.sorting.transactions import import_csv
from statement_fixtures import Pages,credit,wallet,wallet_usd,card,pdf,shake_row

ROOT=Path(__file__).resolve().parents[1]
CSV_A=b'Date,Date Processed,Description,Amount\n03 Jan 2030,03 Jan 2030,SYNTHETIC GOODS,1.00\n'
CSV_B=CSV_A.replace(b'1.00',b'9.00')


def interest_and_summary_fee():
    pages=credit('cibc-visa-credit',summary_only=True)[:1]
    p=Pages().page().text(37,40,'Your payments')
    def header(y):
        for x,label in ((37,'Date'),(79,'Date'),(122.4,'Description'),(504.45,'Amount($)')):p.text(x,y,label)
    def row(y,day,description,value):
        p.text(37,y,day).text(79,y,day).text(122.85,y,description).text(0,y,value,right=542)
    header(70);row(87.5,'Dec 20','PAYMENT THANK YOU','20.00')
    p.text(122.4,99.5,'Total payments').text(0,99.5,'20.00',right=542)
    p.text(37,112.1,'Your interest');header(126);row(146.6,'Jan 5','Purchases','5.00')
    p.text(122.4,158.5,'Total interest this period').text(0,158.5,'5.00',right=542)
    p.text(37,171.1,'Your new charges and credits');header(178.92)
    row(206.8,'Jan 2','SYNTHETIC STORE','13.00');row(236.8,'Jan 2','SYNTHETIC STORE','13.00')
    p.text(122.4,300,'Total account balance').text(0,300,'116.00',right=542)
    p.pages[0]['number']=2;return pages+p.pages


class ReviewCorrections(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-');self.root=Path(self.tmp.name)
        self.db=LedgerDB(self.root/'private'/'ledger.sqlite3')
        for account,institution in (('amex','Amex'),('wallet','Shakepay'),('card','Shakepay'),('cibc','CIBC')):
            self.db.add_account(account,institution,'synthetic-'+account)
    def tearDown(self):self.db.close();self.tmp.cleanup()
    def document(self,pages,format='shakepay-wallet',account='wallet',name='source.pdf'):
        path=self.root/name;pdf(path,pages)
        return {'path':str(path),'format':format,'account':account}
    def rejected(self,doc):
        plan=plan_batch(self.db,[doc]);self.assertEqual(plan['counts'],{'rejected':1},plan)
        self.assertEqual(apply_batch(self.db,plan)['counts'],{'rejected':1})
        self.assertEqual(self.db.status()['counts']['transactions'],0)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],0)
        self.assertEqual(self.db.status()['counts']['sources'],0)

    def test_csv_snapshot_read_once_hash_parse_archive_same_buffer(self):
        path=self.root/'amex.csv';path.write_bytes(CSV_A)
        doc={'path':str(path),'format':'amex-csv','account':'amex'};plan=plan_batch(self.db,[doc])
        original=Path.read_bytes;reads=[]
        def scheduled_read(target):
            data=original(target)
            if target==path:
                reads.append(1);self.assertEqual(len(reads),1,'Input pathname reopened after snapshot')
                path.write_bytes(CSV_B)
            return data
        with patch.object(Path,'read_bytes',scheduled_read):outcome=apply_batch(self.db,plan)
        self.assertTrue(outcome['complete'],outcome);self.assertEqual(len(reads),1)
        source=self.db.connection.execute('SELECT * FROM sources').fetchone()
        row=self.db.rows('transactions')[0]
        self.assertEqual(path.read_bytes(),CSV_B)
        self.assertEqual(Path(source['archive_path']).read_bytes(),CSV_A)
        self.assertEqual(row['amount'],'1.00')
        self.assertEqual(row['provenance'][0]['source_sha256'],source['sha256'])
        self.assertEqual(source['sha256'],hashlib.sha256(CSV_A).hexdigest())
        self.assertEqual(import_csv(CSV_A,namespace='synthetic-amex',date_format='%d %b %Y')[0]['amount'],'1.00')

    def test_pdf_snapshot_read_once_even_when_path_changes_before_archiving(self):
        doc=self.document(wallet());path=Path(doc['path']);content=path.read_bytes();plan=plan_batch(self.db,[doc])
        original=Path.read_bytes;reads=[]
        def scheduled_read(target):
            data=original(target)
            if target==path:
                reads.append(1);self.assertEqual(len(reads),1)
                path.write_bytes(b'not the reviewed PDF')
            return data
        with patch.object(Path,'read_bytes',scheduled_read):outcome=apply_batch(self.db,plan)
        self.assertTrue(outcome['complete'],outcome)
        source=self.db.connection.execute('SELECT * FROM sources').fetchone()
        self.assertEqual(Path(source['archive_path']).read_bytes(),content)
        self.assertEqual(source['sha256'],hashlib.sha256(content).hexdigest())
        self.assertEqual(self.db.status()['counts']['transactions'],4)

    def test_reviewed_sha_period_logical_fields_are_checked_before_custody(self):
        path=self.root/'amex.csv';path.write_bytes(CSV_A)
        doc={'path':str(path),'format':'amex-csv','account':'amex'};plan=plan_batch(self.db,[doc])
        for key,bad in (('source_sha256','changed'),('period','2030-02'),('logical_hash','changed')):
            with self.subTest(key=key):
                changed=deepcopy(plan);changed['documents'][0][key]=bad
                outcome=apply_batch(self.db,changed)
                self.assertEqual(outcome['counts'],{'rejected':1},outcome)
                self.assertIn('differs from reviewed entry',outcome['documents'][0]['reason'])
        self.assertEqual(self.db.status()['counts']['sources'],0)
        self.assertEqual(self.db.status()['counts']['transactions'],0)

    def test_original_aba_scheduler_never_mixes_parser_and_custody(self):
        path=self.root/'amex.csv';path.write_bytes(CSV_A)
        doc={'path':str(path),'format':'amex-csv','account':'amex'};plan=plan_batch(self.db,[doc])
        real_parse=batch.parse_document;calls=[]
        def scheduled_parse(*args,**kwargs):
            calls.append(1)
            if len(calls)==2:
                path.write_bytes(CSV_B);parsed=real_parse(*args,**kwargs);path.write_bytes(CSV_A);return parsed
            return real_parse(*args,**kwargs)
        with patch.object(batch,'parse_document',side_effect=scheduled_parse):outcome=apply_batch(self.db,plan)
        self.assertTrue(outcome['complete'],outcome)
        self.assertEqual(len(calls),1) # Applying reuses the freshly parsed snapshot, not another pathname parse.
        self.assertEqual(self.db.rows('transactions')[0]['amount'],'1.00')

    def test_repeated_movement_controls_conflict_or_retain_all_evidence(self):
        for symbol,y in (('CAD',180),('BTC',210),('ETH',240)):
            with self.subTest(symbol=symbol):
                pages=wallet();copies=[deepcopy(w) for w in pages[0]['words'] if w[1]==y]
                for w in copies:w[1]-=8;w[3]-=8
                pages[0]['words']+=copies
                doc=self.document(pages,name=symbol+'.pdf');parsed=parse_pdf(doc['path'],'shakepay-wallet')
                self.assertEqual(len(next(b for b in parsed.balances if b.symbol==symbol).evidence['rows']),2)
                # Mutate the earlier genuine control; do not let the later valid row win.
                amount=next(w for w in copies if w[0]>200)
                amount[4]='999.00' if symbol=='CAD' else '0.02000000'
                doc=self.document(pages,name=symbol+'-bad.pdf')
                with self.assertRaisesRegex(ParseError,'Conflicting wallet movement'):parse_pdf(doc['path'],'shakepay-wallet')
                self.rejected(doc)
        doc=self.document(wallet(),name='valid.pdf')
        self.assertTrue(apply_batch(self.db,plan_batch(self.db,[doc]))['complete'])

    def test_repeated_starting_and_closing_snapshots_all_symbols(self):
        for symbol,index,balance in (('CAD',1,'100.00'),('BTC',2,'0.01000000'),('ETH',2,'0.00000000')):
            for which in ('Starting balance','Closing balance'):
                with self.subTest(symbol=symbol,which=which):
                    pages=wallet()
                    if symbol=='ETH':
                        pages[2]['words']=[w for w in pages[2]['words'] if w[1]!=480]
                        p=Pages().page();shake_row(p,480,'Starting balance','ETH',None,'0.00000000',symbol='ETH',snapshot=True)
                        shake_row(p,520,'Closing balance','ETH',None,'0.00000000',symbol='ETH',snapshot=True)
                        pages[2]['words']+=p.pages[0]['words']
                    value=balance if which=='Starting balance' else '86.00' if symbol=='CAD' else '0.01000006' if symbol=='BTC' else '0.00000000'
                    y=(110 if which=='Starting balance' else 380) if symbol!='ETH' else (470 if which=='Starting balance' else 540)
                    p=Pages().page()
                    shake_row(p,y,which,'' if symbol=='CAD' else symbol,None,None if symbol=='CAD' else value,
                              symbol=symbol,balance=value if symbol=='CAD' else None,snapshot=True)
                    pages[index]['words']+=p.pages[0]['words']
                    doc=self.document(pages,name='snapshots.pdf');parsed=parse_pdf(doc['path'],'shakepay-wallet')
                    control=next(s for s in parsed.controls['balance_snapshots'] if s['symbol']==symbol and s['kind']==which.lower())
                    self.assertEqual(len(control['rows']),2)
                    amount=next(w for w in p.pages[0]['words'] if w[4]==value)
                    amount[4]='999.00' if symbol=='CAD' else '0.02000000'
                    doc=self.document(pages,name='snapshots-bad.pdf')
                    with self.assertRaisesRegex(ParseError,'Conflicting wallet balance'):parse_pdf(doc['path'],'shakepay-wallet')
                    self.rejected(doc)

    def test_usd_ownership_quote_and_unknown_shapes_fail_closed(self):
        for end in (205,431,545):
            with self.subTest(column_end=end):
                pages=wallet_usd()
                cell=next(w for w in pages[0]['words'] if w[1]==110 and abs(w[2]-end)<.1)
                cell[4]='1.00'
                doc=self.document(pages,name='usd-owned.pdf')
                with self.assertRaisesRegex(ParseError,'nonzero USD ownership'):parse_pdf(doc['path'],'shakepay-wallet')
                self.rejected(doc)
        pages=wallet_usd();p=Pages().page().text(225,195,'1.00');pages[0]['words']+=p.pages[0]['words']
        doc=self.document(pages,name='movement-shape.pdf')
        with self.assertRaisesRegex(ParseError,'movement summary shape'):parse_pdf(doc['path'],'shakepay-wallet')
        self.rejected(doc)
        pages=wallet_usd();p=Pages().page().text(225,110,'1.00');pages[0]['words']+=p.pages[0]['words']
        doc=self.document(pages,name='ownership-shape.pdf')
        with self.assertRaisesRegex(ParseError,'ownership summary shape'):parse_pdf(doc['path'],'shakepay-wallet')
        self.rejected(doc)
        doc=self.document(wallet_usd(),name='valid-usd.pdf');parsed=parse_pdf(doc['path'],'shakepay-wallet')
        owned=parsed.controls['zero_activity_currencies'][0]['ownership']['values']
        self.assertEqual(owned['quantity_units'],0);self.assertEqual(owned['market_price_units_8dp'],135000000)
        self.assertTrue(apply_batch(self.db,plan_batch(self.db,[doc]))['complete'])
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM asset_events').fetchone()[0],4)

    def test_explicit_interest_component_plus_summary_only_fees(self):
        for label in ('Purchases','INTEREST'):
            with self.subTest(label=label):
                pages=interest_and_summary_fee()
                next(w for w in pages[1]['words'] if w[1]==146.6 and w[4]=='Purchases')[4]=label
                doc=self.document(pages,'cibc-visa-credit','cibc',label+'.pdf');parsed=parse_pdf(doc['path'],'cibc-visa-credit')
                self.assertEqual(len(parsed.flows),5)
                interest=next(r for r in parsed.flows if r.evidence.get('component')=='interest')
                self.assertEqual(interest.evidence['component_basis'],'explicit_section')
                self.assertEqual((interest.date,interest.debit),('2026-01-05',500))
                self.assertEqual([r.source_type for r in parsed.flows if r.source_type.startswith('summary_')],['summary_fees'])
                self.assertEqual(sum(r.debit for r in parsed.flows),3600)
                self.assertEqual(sum(r.credit for r in parsed.flows),2000)
        self.assertTrue(apply_batch(self.db,plan_batch(self.db,[doc]))['complete'])
        pages=interest_and_summary_fee()
        next(w for w in pages[1]['words'] if w[1]==146.6 and w[4]=='5.00')[4]='4.00'
        doc=self.document(pages,'cibc-visa-credit','cibc','bad-interest.pdf')
        with self.assertRaisesRegex(ParseError,'Listed interest'):parse_pdf(doc['path'],'cibc-visa-credit')
        self.assertEqual(plan_batch(self.db,[doc])['counts'],{'rejected':1})

    def test_complete_funding_purposes_only_not_prefixes(self):
        for suffix in ('forged external transfer','for External gift','for Card purchase plus gift'):
            with self.subTest(suffix=suffix):
                pages=wallet();pages[1]['words']=[w for w in pages[1]['words'] if w[1] not in (160,170)]
                p=Pages().page();caption='Transfer from Shakepay Inc. to Shakepay Financial Inc. '+suffix
                shake_row(p,160,'Transfer',caption,'-10.00',None,balance='90.00');pages[1]['words']+=p.pages[0]['words']
                doc=self.document(pages,name='unknown-purpose.pdf')
                parsed=parse_pdf(doc['path'],'shakepay-wallet')
                self.assertIsNone(funding_basis(parsed.flows[0],'shakepay-wallet'))
                self.rejected(doc)
                card_doc=self.document(card(),'shakepay-card','card','card.pdf')
                paired=[dict(doc,pair='pair'),dict(card_doc,pair='pair')]
                self.assertEqual(plan_batch(self.db,paired,{'shakepay_card_control':'paired_funding'})['counts'],{'rejected':2})
        doc=self.document(wallet(),name='valid-funding.pdf')
        self.assertTrue(apply_batch(self.db,plan_batch(self.db,[doc]))['complete'])
        self.assertEqual(self.db.rows('transactions')[0]['kind'],'internal_transfer')
