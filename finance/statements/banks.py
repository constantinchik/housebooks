"""Native bank tables: explicit columns, dates, continuation grammar and controls."""
import re
from .geometry import lines, numbers, period, row_date, summary_value
from .model import ParseError, Statement, Flow, Balance


BANKS={
 'cibc-chequing':('CIBC',53,105), 'rbc-chequing':('RBC',45,90),
}
CREDIT={
 'cibc-visa-credit':('CIBC',37,79,116,480,550,70,390),
 'rbc-mastercard':('RBC',59,99,125,300,361,390,600),
 'walmart-mastercard':('Walmart',83,121,157,370,430,240,430),
}


def parse_chequing(pages,format):
    start,end=period(pages);institution,date_x,desc_x=BANKS[format]
    result=Statement(format,institution,'chequing',start,end)
    left=50 if format.startswith('cibc') else 42
    opening,oe=summary_value(pages,[r'^(?:Your )?Opening balance on'],left,380)
    closing,ce=summary_value(pages,[r'^(?:Your )?Closing balance on'],left,380)
    debit,de=summary_value(pages,[r'^(?:Total )?Withdrawals(?: from)?'],left,380)
    credit,cre=summary_value(pages,[r'^(?:Total )?Deposits(?: into)?'],left,380)
    result.balances=[Balance('CAD',opening,abs(debit),abs(credit),closing,{'opening':oe,'closing':ce,'debit':de,'credit':cre})]
    active=False;last_date=None;pending=None;last=None;page=None;running=opening
    for line in lines(pages):
        if line.page!=page:active=False;page=line.page
        headers={w[4].lower():w[0] for w in line.words}
        if all(k in headers for k in ('date','description','withdrawals','deposits','balance')):
            date_x=headers['date']-2;desc_x=headers['description']-4;amount_x=headers['withdrawals']-5
            split_deposit=headers['deposits']-8;split_balance=headers['balance']-8
            active=True;continue
        text=line.crop(desc_x,600).text
        if re.match(r'^(?:Opening|Closing) balance|^Balance forward(?:\s|$)',text,re.I):
            if active:
                candidates=numbers([w for w in line.words if w[2]>=split_balance])
                if len(candidates)!=1:raise ParseError('Bank balance snapshot is missing its value')
                forward=text.lower().startswith('balance forward')
                if forward and pending:raise ParseError('Incomplete transaction before balance forward')
                if forward and any(numbers([w for w in line.words if amount_x<=w[2]<split_balance])):
                    raise ParseError('Balance forward must contain only a balance cell')
                expected=running if forward else opening if text.lower().startswith('opening') else closing
                if candidates[0][1]!=expected:raise ParseError('Detail balance snapshot disagrees with summary')
                if text.lower().startswith('closing'):
                    if pending:raise ParseError('Incomplete transaction before closing balance')
                    active=False
            continue
        date_text=line.crop(date_x,desc_x).text
        dated=row_date(date_text,start,end) if date_text else None
        money_words=[w for w in line.words if w[2]>=amount_x and w[0]<600] if active else []
        monetary=numbers(money_words)
        if not active:
            if dated and numbers(line.crop(desc_x,600).words):raise ParseError('Dated bank money row outside a recognized table')
            continue
        description=line.crop(desc_x,amount_x).text
        if monetary:
            if date_text and not dated:raise ParseError('Unrecognized date in bank transaction row')
            if pending:
                if dated:raise ParseError('Prior dated bank row has no monetary cells')
                description=' '.join(pending['description']+[description]).strip()
                dated=pending['date'];evidence=pending['evidence']+[line.evidence()];pending=None
            else:evidence=[line.evidence()]
            if not description or not (dated or last_date):raise ParseError('Undated/unnamed bank movement cannot inherit a transaction date')
            if dated:last_date=dated
            cells={'debit':[],'credit':[],'balance':[]}
            for word,value,raw in monetary:
                column='debit' if word[2]<split_deposit else 'credit' if word[2]<split_balance else 'balance'
                cells[column].append(value)
            if any(len(v)>1 for v in cells.values()) or not (cells['debit'] or cells['credit']):
                raise ParseError('Unsupported bank monetary cells')
            debit=abs(cells['debit'][0]) if cells['debit'] else 0
            credit=abs(cells['credit'][0]) if cells['credit'] else 0
            if cells['debit'] and cells['credit']:raise ParseError('Both debit and credit populated in one bank row')
            running+=credit-debit
            balance=cells['balance'][0] if cells['balance'] else None
            if balance is not None and balance!=running:raise ParseError('Bank running balance mismatch')
            last=Flow(last_date,last_date,description,debit,credit,'withdrawal' if cells['debit'] else 'deposit',
                      {'rows':evidence,'date_basis':'explicit' if dated else 'last_stated_transaction_date'},balance=balance)
            result.flows.append(last)
        elif dated:
            if pending:raise ParseError('Incomplete bank transaction row')
            pending={'date':dated,'description':[description],'evidence':[line.evidence()]}
        elif pending and description:
            pending['description'].append(description);pending['evidence'].append(line.evidence())
        elif format=='rbc-chequing' and description:
            # RBC wraps a description upward: the amount sits on the row's last line, so an
            # undated description-only line opens the next movement rather than continuing the last.
            pending={'date':None,'description':[description],'evidence':[line.evidence()]}
        elif last and description and line.page==last.evidence['rows'][-1]['page'] and line.y-last.evidence['rows'][-1]['y']<22:
            last.description+=' '+description;last.evidence['rows'].append(line.evidence())
    if pending:raise ParseError('Incomplete final bank transaction')
    return result.check()


def parse_credit(pages,format):
    start,end=period(pages)
    institution,first,second,desc_x,amount_x,right,summary_left,summary_right=CREDIT[format]
    result=Statement(format,institution,'credit',start,end)
    if format=='cibc-visa-credit':
        labels={'opening':[r'^Previous balance'], 'closing':[r'^Total balance'], 'credit':[r'^Total credits'],
                'debit':[r'^Total charges'], 'payments':[r'^Payments'], 'other_credits':[r'^Other credits'], 'purchases':[r'^Purchases'], 'cash':[r'^Cash advances'], 'interest':[r'^Interest$|^Interest\s'], 'fees':[r'^Fees']}
    else:
        labels={'opening':[r'^Previous (?:Account )?Balance'], 'closing':[r'^Total (?:New |Account )?Balance'],
                'credit':[r'^Payments? & credits'], 'purchases':[r'^(?:New )?Purchases & debits'],
                'cash':[r'^Cash advances'], 'interest':[r'^Interest'], 'fees':[r'^Fees']}
    if format=='walmart-mastercard':
        labels['debit']=[r'^Total New Charges']
        labels['cash']=[r'^Cash advances / balance transfers(?:\s|$)']
    controls={key:summary_value(pages[:1],patterns,summary_left,summary_right) for key,patterns in labels.items()}
    expected_charges=abs(controls['debit'][0]) if 'debit' in controls else sum(abs(controls[k][0]) for k in ('purchases','cash','interest','fees'))
    if expected_charges!=sum(abs(controls[k][0]) for k in ('purchases','cash','interest','fees')):
        raise ParseError('Credit charge components disagree with total charges')
    active=False;page=None;last=None;payment_section=False;header_seen=False;interest_subtotals=[]
    section=None;section_evidence=None
    for line in lines(pages):
        if line.page!=page:active=False;page=line.page
        text=line.crop(first-8,right).text
        if re.match(r'^Your payments',text,re.I):
            payment_section=True;section='payments';section_evidence=line.evidence()
        if re.match(r'^Your interest(?:\s|$)',text,re.I):
            payment_section=False;section='interest';section_evidence=line.evidence()
        if re.match(r'^Your new charges',text,re.I):
            payment_section=False;section='charges';section_evidence=line.evidence()
        if any(w[4].lower().startswith('amount') for w in line.words if amount_x<=w[0]<right) and any('description' in w[4].lower() for w in line.words):
            active=True;header_seen=True;last=None;continue
        if format=='cibc-visa-credit' and re.match(r'^Total interest this period(?:\s|$)',text,re.I):
            subtotal=numbers([w for w in line.words if amount_x<=w[2]<=right])
            if len(subtotal)!=1 or subtotal[0][1]!=abs(controls['interest'][0]):
                raise ParseError('Interest subtotal disagrees with summary control')
            interest_subtotals.append(line.evidence());last=None
            continue
        if re.match(r'^(Total (?:for|payments|account)|New balance|Information about)',text,re.I):
            active=False;continue
        date_text=line.crop(first-5,second-5).text
        posted_text=line.crop(second-5,desc_x).text
        dated=row_date(date_text,start,end) if date_text else None
        amount=numbers([w for w in line.words if amount_x<=w[2]<=right and w[0]>=desc_x])
        if dated:
            if not active:raise ParseError('Credit transaction without recognized table header')
            posted=row_date(posted_text,start,end,posted=True)
            if posted is None or len(amount)!=1:raise ParseError('Credit row missing posted date or amount')
            description=line.crop(desc_x,amount_x).text
            if not description:raise ParseError('Credit row missing description')
            value=amount[0][1]
            payment=payment_section or bool(re.match(r'^(?:PAYMENT|PAIEMENT)(?:\s|$)',description,re.I))
            debit=max(0,value) if not payment else 0
            credit=abs(value) if payment or value<0 else 0
            last=Flow(dated,posted,description,debit,credit,'payment' if payment else 'credit' if value<0 else 'charge',
                      {'rows':[line.evidence()],'source_amount_text':amount[0][2],'date_basis':'explicit_transaction_and_posting'})
            if format=='cibc-visa-credit':
                if section=='interest':
                    if credit:raise ParseError('Credit movement in explicit interest charge section')
                    last.evidence.update(component='interest',component_basis='explicit_section',section=section_evidence)
                elif re.fullmatch(r'INTEREST(?: CHARGE)?',description,re.I):
                    last.evidence.update(component='interest',component_basis='explicit_row_label')
                elif re.fullmatch(r'(?:SERVICE|ANNUAL|MONTHLY|MEMBERSHIP|LATE PAYMENT|OVERLIMIT|CASH ADVANCE) FEES?',description,re.I):
                    last.evidence.update(component='fees',component_basis='explicit_row_label')
            result.flows.append(last)
        elif active:
            # Numeric reference-only continuation lines are evidence, never new purchases.
            if amount:raise ParseError('Unrecognized credit transaction-looking monetary row')
            if last and line.page==last.evidence['rows'][-1]['page'] and 0<line.y-last.evidence['rows'][-1]['y']<22:
                continuation=line.crop(desc_x,amount_x).text
                if continuation:
                    last.evidence['rows'].append(line.evidence())
                    if re.fullmatch(r'[\d\s-]+',continuation):last.reference=(last.reference+'|' if last.reference else '')+continuation
                    else:last.description+=' '+continuation
            elif last and line.y-last.evidence['rows'][-1]['y']>28:active=False
    if not header_seen:raise ParseError('Credit transaction table not found')
    row_debit=sum(r.debit for r in result.flows)
    if format=='cibc-visa-credit':
        for component in ('interest','fees'):
            listed=[r for r in result.flows if r.evidence.get('component')==component and r.debit]
            if listed and sum(r.debit for r in listed)!=abs(controls[component][0]):
                raise ParseError('Listed '+component+' disagrees with summary component')
    if row_debit!=expected_charges and format=='cibc-visa-credit':
        missing=[]
        for component in ('interest','fees'):
            value=abs(controls[component][0])
            if value and not any(r.evidence.get('component')==component and r.debit for r in result.flows):missing.append((component,value))
        if expected_charges-row_debit!=sum(v for k,v in missing) or not missing:
            raise ParseError('Unexplained credit charges; no balancing plug allowed')
        for component,value in missing:
            result.flows.append(Flow(end,end,'Statement summary: '+component,value,0,'summary_'+component,
                {'rows':[controls[component][1]],'date_basis':'statement_close_summary_only','component':component}))
    if format=='cibc-visa-credit':
        if sum(r.credit for r in result.flows if r.source_type=='payment')!=abs(controls['payments'][0]) or sum(r.credit for r in result.flows if r.source_type!='payment')!=abs(controls['other_credits'][0]):
            raise ParseError('Credit payment/refund components do not reconcile')
    result.balances=[Balance('CAD',controls['opening'][0],expected_charges,abs(controls['credit'][0]),controls['closing'][0],
                             {k:v[1] for k,v in controls.items()})]
    result.controls={'components':{k:v[0] for k,v in controls.items()}}
    if interest_subtotals:result.controls['interest_subtotals']=interest_subtotals
    return result.check()
