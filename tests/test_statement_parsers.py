"""Nonzero independent statements with reconciliation and actual native PDF extraction."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from finance.statements import parse_pages, parse_pdf, ParseError
from finance.statements.model import units
from statement_fixtures import bank,credit,wallet,card,pdf

ROOT=Path(__file__).resolve().parents[1]


class NativeStatements(unittest.TestCase):
    def test_chequing_columns_continuations_and_year_rollover(self):
        for format in ('cibc-chequing','rbc-chequing'):
            with self.subTest(format=format):
                parsed=parse_pages(bank(format),format)
                self.assertEqual(sum(r.debit for r in parsed.flows),3500)
                self.assertEqual(sum(r.credit for r in parsed.flows),20000)
                self.assertEqual(len(parsed.flows),3)
                self.assertTrue(all(r.date.startswith('2025-12') for r in parsed.flows))
                fee=next(r for r in parsed.flows if 'fee' in r.description.lower())
                self.assertEqual(fee.evidence['date_basis'],'last_stated_transaction_date')
                self.assertIn('SYNTHETIC EMPLOYER',next(r for r in parsed.flows if r.credit).description)

    def test_rbc_undated_wrapped_description_belongs_to_the_following_amount(self):
        from statement_fixtures import Pages
        p=Pages().page().text(45,40,'From December 15 2025 to January 14 2026')
        for y,label,value in [(80,'Your opening balance on December 15 2025','100.00'),(100,'Total withdrawals from your account','35.00'),
                              (120,'Total deposits into your account','200.00'),(140,'Your closing balance on January 14 2026','265.00')]:
            p.text(45,y,label).text(0,y,value,right=365)
        for x,label in [(45,'Date'),(90,'Description'),(319,'Withdrawals'),(424,'Deposits'),(554,'Balance')]:p.text(x,200,label)
        p.text(45,220,'15 Dec').text(90,220,'Opening balance').text(0,220,'100.00',right=589)
        p.text(45,240,'20 Dec').text(90,240,'Monthly fee').text(0,240,'5.00',right=384).text(0,240,'95.00',right=589)
        p.text(90,254,'e-Transfer sent Synthetic Landlord')          # undated payee line, no amount
        p.text(98,264,'ABC12X').text(0,264,'30.00',right=384).text(0,264,'65.00',right=589)
        p.text(45,284,'31 Dec').text(90,284,'Payroll Deposit SYNTHETIC EMPLOYER').text(0,284,'200.00',right=479).text(0,284,'265.00',right=589)
        p.text(90,304,'Closing balance').text(0,304,'265.00',right=589)
        flows=parse_pages(p.pages,'rbc-chequing').flows
        self.assertEqual([r.description for r in flows],['Monthly fee','e-Transfer sent Synthetic Landlord ABC12X','Payroll Deposit SYNTHETIC EMPLOYER'])
        self.assertEqual([r.debit for r in flows],[500,3000,0])
        self.assertEqual(flows[1].date,'2025-12-20')
        self.assertEqual(flows[1].evidence['date_basis'],'last_stated_transaction_date')

    def test_credit_formats_keep_duplicate_purchases_ignore_sidebar(self):
        for format in ('cibc-visa-credit','rbc-mastercard','walmart-mastercard'):
            with self.subTest(format=format):
                parsed=parse_pages(credit(format),format)
                self.assertEqual(len(parsed.flows),4)
                self.assertEqual(sum(r.signed for r in parsed.flows),1100)
                self.assertEqual(len([r for r in parsed.flows if r.description=='SYNTHETIC STORE']),2)
                self.assertEqual(parsed.flows[0].date,'2025-12-20')
                self.assertEqual(parsed.flows[1].date,'2026-01-02')
                self.assertTrue(all(r.debit!=99900 for r in parsed.flows))

    def test_cibc_only_unlisted_explicit_summary_component_uses_close_date(self):
        parsed=parse_pages(credit('cibc-visa-credit',summary_only=True),'cibc-visa-credit')
        self.assertEqual(len(parsed.flows),5)
        row=parsed.flows[-1]
        self.assertEqual(row.debit,500);self.assertEqual(row.date,'2026-01-14')
        self.assertEqual(row.evidence['date_basis'],'statement_close_summary_only')
        self.assertEqual(len([r for r in parsed.flows if 'fee' in r.description.lower()]),1)

    def test_nonzero_wallet_exact_rewards_trade_snapshots_and_card(self):
        parsed=parse_pages(wallet(),'shakepay-wallet')
        self.assertEqual(len(parsed.assets),4)
        self.assertEqual(sum(r.quantity_units for r in parsed.assets),6)
        self.assertEqual(sum(r.quantity_units for r in parsed.assets if r.kind=='reward'),2)
        self.assertEqual(parsed.balances[1].opening,1000000)
        self.assertEqual(parsed.balances[1].closing,1000006)
        self.assertEqual(len(parsed.flows),4)
        paired=parse_pages(card(),'shakepay-card')
        self.assertTrue(paired.requires_pair);self.assertEqual(len(paired.flows),4)
        from finance.statements.batch import funding_pairs
        self.assertEqual(funding_pairs(paired,parsed)['purchase_rows'],2)

    def test_controls_bad_money_unknown_row_and_precision_reject(self):
        bad=bank('cibc-chequing')
        next(w for w in bad[0]['words'] if w[4]=='265.00')[4]='264.00'
        with self.assertRaises(ParseError):parse_pages(bad,'cibc-chequing')
        bad=credit('rbc-mastercard')
        next(w for w in bad[0]['words'] if w[4]=='Jan')[4]='WRONG'
        with self.assertRaises(ParseError):parse_pages(bad,'rbc-mastercard')
        with self.assertRaises(ParseError):units('0.000000001',8)
        self.assertEqual(units('0.00000001',8),1)

    def test_actual_synthetic_pdf_readback_all_supported_formats(self):
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            for format,pages in [(f,bank(f)) for f in ('cibc-chequing','rbc-chequing')]+[(f,credit(f)) for f in ('cibc-visa-credit','rbc-mastercard','walmart-mastercard')]+[('shakepay-wallet',wallet()),('shakepay-card',card())]:
                with self.subTest(format=format):
                    path=Path(tmp)/(format+'.pdf');pdf(path,pages)
                    self.assertEqual(parse_pdf(path,format).logical(),parse_pages(pages,format).logical())

    def test_observed_credit_gutters_and_blank_native_trailing_page(self):
        import pymupdf
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            for format in ('cibc-visa-credit','rbc-mastercard','walmart-mastercard'):
                pages=credit(format)
                for page in pages:
                    for w in page['words']:
                        if page['number']==1 and w[1]<230:
                            if format=='cibc-visa-credit' and 70<=w[0]<300:
                                w[0]+=2.7;w[2]+=2.7
                            if format=='walmart-mastercard' and 240<=w[0]<370:
                                w[0]+=1.6;w[2]+=1.6
                        if format=='rbc-mastercard' and 300<w[1]<450:
                            if 128<=w[0]<300:w[0]-=.4;w[2]-=.4
                            elif 94<=w[0]<125:w[0]-=3.7;w[2]-=3.7
                            elif 54<=w[0]<94:w[0]-=.3;w[2]-=.3
                        if format=='cibc-visa-credit' and page['number']==3 and 80<w[1]<230 and 116<=w[0]<480:
                            w[0]+=2.8;w[2]+=2.8
                path=Path(tmp)/(format+'.pdf');pdf(path,pages)
                with pymupdf.open(path) as doc:
                    doc.new_page();content=doc.tobytes()
                parsed=parse_pdf(content,format)
                self.assertEqual(sum(r.signed for r in parsed.flows),1100)
                self.assertEqual(parsed.flows[0].source_type,'payment')
                with pymupdf.open(stream=content,filetype='pdf') as doc:
                    pix=pymupdf.Pixmap(pymupdf.csRGB,(0,0,20,20),False);pix.clear_with(128)
                    doc[-1].insert_image(pymupdf.Rect(20,20,100,100),stream=pix.tobytes('png'))
                    scanned=doc.tobytes()
                with self.assertRaisesRegex(ParseError,'Non-native nonblank'):parse_pdf(scanned,format)

    def test_observed_chequing_gutters_and_balance_forward_snapshot(self):
        from statement_fixtures import Pages
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            pages=bank('rbc-chequing')
            for page in pages:
                for w in page['words']:
                    boundary=90 if page['number']==1 else 62
                    if w[4] in ('Opening','Closing') and abs(w[0]-boundary)<1:w[0]-=.2;w[2]-=.2
                page['words'].append([0,220,5,228,'9',0,0,0]) # margin watermark outside date gutter
            path=Path(tmp)/'rbc.pdf';pdf(path,pages)
            self.assertEqual(len(parse_pdf(path,'rbc-chequing').flows),3)
            pages=bank('cibc-chequing')
            carried=[w for w in pages[0]['words'] if w[1]>=285]
            pages[0]['words']=[w for w in pages[0]['words'] if w[1]<285]
            p=Pages().page()
            for x,label in [(53,'Date'),(105,'Description'),(295,'Withdrawals'),(403,'Deposits'),(516,'Balance')]:p.text(x,100,label)
            p.text(53,134.4,'Dec 20').text(104.8,134.4,'Balance forward').text(0,134.4,'65.00',right=551)
            for w in carried:w[1]-=120;w[3]-=120
            p.pages[0]['words']+=carried;p.pages[0]['number']=2;pages+=p.pages
            path=Path(tmp)/'cibc.pdf';pdf(path,pages)
            parsed=parse_pdf(path,'cibc-chequing');self.assertEqual(len(parsed.flows),3)
            self.assertEqual(sum(r.signed for r in parsed.flows),-16500)
            bad=deepcopy(pages)
            next(w for w in bad[1]['words'] if w[4]=='65.00')[4]='64.00'
            pdf(Path(tmp)/'bad.pdf',bad)
            with self.assertRaisesRegex(ParseError,'snapshot'):parse_pdf(Path(tmp)/'bad.pdf','cibc-chequing')
            bad=deepcopy(pages)
            next(w for w in bad[1]['words'] if w[4]=='Balance')[4]='Mystery'
            with self.assertRaises(ParseError):parse_pages(bad,'cibc-chequing')

    def test_missing_printed_shakepay_time_exact_controls_and_multiplicity(self):
        from finance.statements.batch import funding_pairs
        pages=wallet()
        for page in pages:
            page['words']=[w for w in page['words'] if not (w[0]==30 and w[4]=='12:00:00')]
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            path=Path(tmp)/'wallet.pdf';pdf(path,pages)
            parsed=parse_pdf(path,'shakepay-wallet')
        self.assertTrue(all(r.timestamp is None and r.evidence['time_basis']=='not_printed' for r in parsed.flows+parsed.assets))
        paired=parse_pages(card(),'shakepay-card')
        self.assertEqual(funding_pairs(paired,parsed)['missing_time_rows'],2)
        # Equal same-day amounts retain multiplicity; these are custody checks, not deduplication.
        parsed.flows.append(deepcopy(parsed.flows[0]))
        paired.flows.extend([deepcopy(paired.flows[0]),deepcopy(paired.flows[2])])
        self.assertEqual(funding_pairs(paired,parsed)['purchase_rows'],3)
        parsed.flows.pop()
        with self.assertRaises(ParseError):funding_pairs(paired,parsed)
        complete=parse_pages(card(),'shakepay-card');normal=parse_pages(wallet(),'shakepay-wallet')
        normal.flows[0].timestamp='2030-01-03T11:00:00'
        with self.assertRaises(ParseError):funding_pairs(complete,normal)
        pages=wallet();next(w for w in pages[0]['words'] if w[1]==210 and w[4]=='0.01000006')[4]='0.01000007'
        with self.assertRaises(ParseError):parse_pages(pages,'shakepay-wallet')

    def test_eth_one_native_unit_separate_from_btc_and_source_valuation(self):
        from statement_fixtures import Pages,shake_header,shake_row
        pages=wallet()
        # Nonzero ETH movement, with all four native summary controls explicit.
        eth=[w for w in pages[0]['words'] if w[1]==240 and w[0]>200]
        eth[-2][4]='0.00000001';eth[-1][4]='0.00000001'
        next(w for w in pages[0]['words'] if w[1]==120 and abs(w[2]-205)<.1)[4]='0.00000001'
        pages[-1]['words']=[w for w in pages[-1]['words'] if w[1]<410]
        p=Pages().page().text(30,50,'Ethereum transactions');shake_header(p,80,'ETH')
        shake_row(p,120,'Starting balance','ETH',None,'0.00000000',symbol='ETH',snapshot=True)
        shake_row(p,160,'Transfer','Received ETH',None,'+0.00000001',symbol='ETH')
        shake_row(p,210,'Closing balance','ETH',None,'0.00000001',symbol='ETH',snapshot=True)
        p.pages[0]['number']=len(pages)+1;pages+=p.pages
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            path=Path(tmp)/'wallet.pdf';pdf(path,pages);result=parse_pdf(path,'shakepay-wallet')
        event=next(e for e in result.assets if e.symbol=='ETH')
        self.assertEqual((event.quantity_units,event.kind),(1,'transfer'))
        self.assertEqual(sum(e.quantity_units for e in result.assets if e.symbol=='BTC'),6)
        self.assertEqual(sum(e.quantity_units for e in result.assets if e.kind=='reward'),2)

    def test_usd_zero_controls_and_market_quote_never_become_assets(self):
        from statement_fixtures import wallet_usd,Pages,shake_row
        pages=wallet_usd()
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            path=Path(tmp)/'usd.pdf';pdf(path,pages);result=parse_pdf(path,'shakepay-wallet')
        usd=result.controls['zero_activity_currencies'][0]
        self.assertEqual((usd['label'],usd['currency'],usd['opening'],usd['closing']),('US Dollar','USD','0.00','0.00'))
        self.assertTrue(any('No account activity' in ' '.join(w[4] for w in e['tokens']) for e in usd['sections']))
        self.assertEqual(len(result.assets),4);self.assertEqual(len(result.flows),4)
        self.assertEqual({b.symbol for b in result.balances},{'CAD','BTC','ETH'})
        bad=deepcopy(pages)
        next(w for w in bad[0]['words'] if w[1]==195 and w[4]=='0.00')[4]='1.00'
        with self.assertRaisesRegex(ParseError,'nonzero USD'):parse_pages(bad,'shakepay-wallet')
        bad=deepcopy(pages);bad[2]['words']=[w for w in bad[2]['words'] if w[1]!=120]
        p=Pages().page();shake_row(p,120,'Transfer','Received USD',None,'+1.00',balance='1.00')
        bad[2]['words']+=p.pages[0]['words']
        with self.assertRaisesRegex(ParseError,'nonzero USD'):parse_pages(bad,'shakepay-wallet')
        # Zero printed rows are also controls, without producing an event.
        for w in bad[2]['words']:
            if w[4] in ('+1.00','1.00'):w[4]='0.00'
        self.assertEqual(len(parse_pages(bad,'shakepay-wallet').assets),4)

    def test_asset_timezone_cell_with_same_line_valuation_units(self):
        from statement_fixtures import Pages
        pages=wallet()
        p=Pages().page().text(450,90,'CAD').text(520,90,'CAD').text(450,450,'CAD').text(520,450,'CAD')
        pages[-1]['words']+=p.pages[0]['words']
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            path=Path(tmp)/'timezone.pdf';pdf(path,pages);result=parse_pdf(path,'shakepay-wallet')
        self.assertTrue(all(e.evidence['timezone_label']=='EST' for e in result.assets))
        self.assertEqual(sum(e.quantity_units for e in result.assets if e.kind=='reward'),2)
        for w in pages[-1]['words']:
            if w[4]=='(EST)':w[4]='(UNKNOWN)'
        with self.assertRaisesRegex(ParseError,'timezone'):parse_pages(pages,'shakepay-wallet')

    def test_shakepay_et_and_asset_quote_crossing_amount_gutter(self):
        pages=wallet()
        card_pages=card()
        for page in pages+card_pages:
            for word in page['words']:
                if word[4]=='(EST)':word[4]='(ET)'
        # Synthetic purchase description: x0 is in prose, but x1 crosses
        # the parser's amount gutter. The actual native amount is in Credit.
        row=pages[-1]['words']
        row.extend([[208,210,216,219,'@'],[254,210,315,219,'CA$100,000.00']])
        wallet_doc=parse_pages(pages,'shakepay-wallet')
        card_doc=parse_pages(card_pages,'shakepay-card')
        event=next(e for e in wallet_doc.assets if e.description=='Bought @ CA$100,000.00')
        self.assertEqual(event.quantity_units,2)
        self.assertFalse(event.evidence['source_cells']['debit'])
        self.assertEqual(event.evidence['timezone_label'],'ET')
        self.assertTrue(all(f.evidence['timezone_label']=='ET' for f in card_doc.flows))

        # An actual second native quantity still fails closed.
        row.append([320,210,350,219,'-0.00000001'])
        with self.assertRaisesRegex(ParseError,'exactly one debit or credit'):
            parse_pages(pages,'shakepay-wallet')

    def test_shakepay_cash_received_from_a_person(self):
        from finance.statements.batch import policy
        from statement_fixtures import Pages,shake_row
        def received(debit,credit,balance):
            pages=wallet()
            for w in pages[0]['words']:  # the received cash raises the month's credits and closing balance
                if w[1]==180 and w[4]=='2.00':w[4]='7.00'
                elif w[4]=='86.00':w[4]='91.00'
            cad=pages[1]
            cad['words']=[w for w in cad['words'] if w[1]<360]
            p=Pages().page()
            shake_row(p,360,'Receive cash via Shakepay','@friend',debit,credit,balance=balance)
            shake_row(p,410,'Closing balance','',None,None,balance='91.00',snapshot=True)
            cad['words']+=p.pages[0]['words']
            return pages
        row=parse_pages(received(None,'+5.00','91.00'),'shakepay-wallet').flows[-1]
        self.assertEqual((row.source_type,row.description,row.signed),('Receive cash via Shakepay','@friend',-500))
        self.assertEqual(policy({},row,'wallet','shakepay-wallet')[0],'spending')
        with self.assertRaises(ParseError):parse_pages(received('-5.00',None,'81.00'),'shakepay-wallet')

    def test_cibc_new_header_resets_old_row_and_interest_subtotal_is_control(self):
        from statement_fixtures import Pages
        # Nonzero explicit interest, with only its summary dated at close when no dated row exists.
        pages=credit('cibc-visa-credit',summary_only=True)
        for w in pages[-1]['words']:
            if w[1]>=130:w[1]+=76.8;w[3]+=76.8
        p=Pages().page()
        for x,label in [(37,'Date'),(79,'Date'),(122.4,'Description'),(504.45,'Amount($)')]:p.text(x,178.92,label)
        p.text(122.85,194,'New table detail')
        pages[-1]['words']+=p.pages[0]['words']
        # First payment is at y100; the fresh header plus interstitial line used to deactivate the table.
        p=Pages().page().text(122.4,288.5,'Total interest this period').text(0,288.5,'5.00',right=542)
        pages[-1]['words']+=p.pages[0]['words']
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            path=Path(tmp)/'interest.pdf';pdf(path,pages);result=parse_pdf(path,'cibc-visa-credit')
            self.assertEqual(len(result.flows),5)
            self.assertEqual(sum(r.debit for r in result.flows),3600)
            self.assertEqual(len(result.controls['interest_subtotals']),1)
            self.assertEqual(len([r for r in result.flows if 'interest' in r.description.lower()]),1)
            # Replace the summary-only case with a genuine dated interest row: never add a second one.
            p=Pages().page().text(37,278.5,'Jan 5').text(79,278.5,'Jan 5').text(122.85,278.5,'INTEREST CHARGE').text(0,278.5,'5.00',right=542)
            for w in pages[-1]['words']:
                if w[1]==288.5:w[1]=298;w[3]=306
            pages[-1]['words']+=p.pages[0]['words']
            path=Path(tmp)/'dated.pdf';pdf(path,pages);dated=parse_pdf(path,'cibc-visa-credit')
            self.assertEqual(len(dated.flows),5)
            self.assertFalse(any(r.source_type=='summary_interest' for r in dated.flows))
        bad=deepcopy(pages)
        next(w for w in bad[-1]['words'] if w[1]==298 and w[4]=='5.00')[4]='4.00'
        with self.assertRaisesRegex(ParseError,'Interest subtotal'):parse_pages(bad,'cibc-visa-credit')

    def test_walmart_cash_summary_excludes_separate_percent_rate(self):
        from statement_fixtures import Pages
        pages=credit('walmart-mastercard')
        # Add a genuine cash advance and independently update all affected controls.
        for w in pages[0]['words']:
            if w[1]==115 and w[4]=='0.00':w[4]='7.00'
            elif w[4]=='31.00':w[4]='38.00'
            elif w[4]=='111.00':w[4]='118.00'
        p=Pages().page().text(83,425,'Jan 6').text(121,425,'Jan 6').text(160,425,'CASH ADVANCE').text(0,425,'7.00',right=422)
        p.text(241.6,234.9,'Cash Advances').text(393.2,234.9,'22.99').text(415.6,234.9,'%')
        pages[0]['words']+=p.pages[0]['words']
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            path=Path(tmp)/'walmart.pdf';pdf(path,pages);result=parse_pdf(path,'walmart-mastercard')
        self.assertEqual(result.controls['components']['cash'],700)
        self.assertEqual(sum(r.debit for r in result.flows),3800)
        self.assertEqual(len(result.flows),5)
        # A second conflicting monetary control still fails.
        p=Pages().page().text(241.6,250,'Cash advances / balance transfers').text(0,250,'8.00',right=424)
        pages[0]['words']+=p.pages[0]['words']
        with self.assertRaisesRegex(ParseError,'conflicting summary'):parse_pages(pages,'walmart-mastercard')

    def test_cibc_interest_section_between_payments_and_new_charges(self):
        from statement_fixtures import Pages
        pages=credit('cibc-visa-credit',summary_only=True)[:1]
        p=Pages().page().text(37,40,'Your payments')
        def header(y):
            for x,label in [(37,'Date'),(79,'Date'),(122.4,'Description'),(504.45,'Amount($)')]:p.text(x,y,label)
        def row(y,day,description,value):
            p.text(37,y,day).text(79,y,day).text(122.85,y,description).text(0,y,value,right=542)
        header(70);row(87.5,'Dec 20','PAYMENT THANK YOU','20.00')
        p.text(122.4,99.5,'Total payments').text(0,99.5,'20.00',right=542)
        p.text(37,112.1,'Your interest');header(126)
        # Interest table may label the interest basis, without the word "interest" in the row.
        row(146.6,'Jan 5','Purchases','5.00')
        p.text(122.4,158.5,'Total interest this period').text(0,158.5,'5.00',right=542)
        p.text(37,171.1,'Your new charges and credits');header(178.92)
        row(206.8,'Jan 2','SYNTHETIC STORE','13.00')
        row(236.8,'Jan 2','SYNTHETIC STORE','13.00')
        row(266.8,'Jan 4','SERVICE FEE','5.00')
        p.text(122.4,300,'Total account balance').text(0,300,'116.00',right=542)
        p.pages[0]['number']=2;pages+=p.pages
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            path=Path(tmp)/'interest-section.pdf';pdf(path,pages);result=parse_pdf(path,'cibc-visa-credit')
        self.assertEqual(len(result.flows),5)
        interest=result.flows[1]
        self.assertEqual((interest.source_type,interest.debit,interest.credit,interest.date),('charge',500,0,'2026-01-05'))
        self.assertEqual((sum(r.debit for r in result.flows),sum(r.credit for r in result.flows)),(3600,2000))
        self.assertEqual(len(result.controls['interest_subtotals']),1)
        self.assertFalse(any(r.source_type=='summary_interest' for r in result.flows))
        bad=deepcopy(pages)
        next(w for w in bad[1]['words'] if w[1]==158.5 and w[4]=='5.00')[4]='4.00'
        with self.assertRaisesRegex(ParseError,'Interest subtotal'):parse_pages(bad,'cibc-visa-credit')
        bad=deepcopy(pages)
        next(w for w in bad[1]['words'] if w[1]==87.5 and w[4]=='20.00')[4]='21.00'
        with self.assertRaisesRegex(ParseError,'payment/refund components'):parse_pages(bad,'cibc-visa-credit')

    def test_clipped_provider_funding_requires_exact_wallet_bottom_evidence(self):
        from statement_fixtures import wallet_clipped_funding
        from finance.statements.shakepay import funding_basis
        from finance.statements.batch import funding_pairs, policy
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as tmp:
            path=Path(tmp)/'clipped.pdf';pdf(path,wallet_clipped_funding())
            result=parse_pdf(path,'shakepay-wallet')
        row=result.flows[0]
        self.assertEqual(row.description,'Transfer from Shakepay Inc. to Shakepay Financial')
        self.assertIsNone(row.timestamp);self.assertEqual(row.evidence['time_basis'],'not_printed')
        self.assertIn('bottom-row',row.evidence['truncation_basis'])
        self.assertEqual(funding_basis(row,result.format),'bottom_clipped_provider_caption')
        self.assertIsNone(funding_basis(row,'shakepay-card'))
        with self.assertRaisesRegex(ParseError,'reconciled card pair'):policy({},row,'wallet',result.format)
        self.assertEqual(policy({},row,'wallet',result.format,paired_funding=True)[0],'internal_transfer')
        paired=parse_pages(card(),'shakepay-card')
        self.assertEqual(funding_pairs(paired,result)['clipped_wallet_rows'],1)
        # Identical same-day amounts still need matching multiplicity on both sides.
        result.flows.append(deepcopy(row))
        with self.assertRaisesRegex(ParseError,'multiplicity'):funding_pairs(paired,result)
        paired.flows.extend([deepcopy(paired.flows[0]),deepcopy(paired.flows[2])])
        self.assertEqual(funding_pairs(paired,result)['clipped_wallet_rows'],2)
        for kwargs in ({'y':500},{'caption':'Transfer from Shakepay Inc. to Another Financial'},{'time':'12:00:00'}):
            with self.subTest(kwargs=kwargs):
                unsupported=parse_pages(wallet_clipped_funding(**kwargs),'shakepay-wallet').flows[0]
                self.assertIsNone(funding_basis(unsupported,'shakepay-wallet'))
                self.assertNotIn('truncation_basis',unsupported.evidence)
                with self.assertRaises(ParseError):policy({},unsupported,'wallet','shakepay-wallet',paired_funding=True)
