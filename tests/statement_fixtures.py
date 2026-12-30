"""Independent nonzero, reconciling native-word/PDF fixtures; no supplied source text."""


class Pages:
    def __init__(self):self.pages=[]
    def page(self):self.pages.append({'number':len(self.pages)+1,'words':[]});return self
    def text(self,x,y,text,right=None):
        try:
            import pymupdf
            width=lambda t:pymupdf.get_text_length(t,fontsize=8)
        except ImportError:width=lambda t:len(t)*4
        if right is not None:x=right-width(text)
        for i,token in enumerate(text.split()):
            end=x+width(token);self.pages[-1]['words'].append([x,y,end,y+8,token,0,int(y),i]);x=end+width(' ')
        return self


def bank(format):
    rbc=format=='rbc-chequing';p=Pages().page()
    p.text(45,40,'From December 15 2025 to January 14 2026' if rbc else 'For Dec 1 to Dec 31 2025')
    for y,label,value in [(80,'Your opening balance on December 15 2025' if rbc else 'Opening balance on Dec 1 2025','100.00'),
                          (100,'Total withdrawals from your account' if rbc else 'Withdrawals','35.00'),
                          (120,'Total deposits into your account' if rbc else 'Deposits','200.00'),
                          (140,'Your closing balance on January 14 2026' if rbc else 'Closing balance on Dec 31 2025','265.00')]:
        p.text(45 if rbc else 52,y,label).text(0,y,value,right=365)
    def header(dx,sx,wx,cx,bx,y):
        for x,label in [(dx,'Date'),(sx,'Description'),(wx,'Withdrawals'),(cx,'Deposits'),(bx,'Balance')]:p.text(x,y,label)
    if rbc:dx,sx,wx,cx,bx=45,90,319,424,554
    else:dx,sx,wx,cx,bx=53,105,295,403,516
    header(dx,sx,wx,cx,bx,200)
    p.text(dx,220,'15 Dec' if rbc else 'Dec 1').text(sx,220,'Opening balance').text(0,220,'100.00',right=bx+35)
    p.text(dx,240,'20 Dec' if rbc else 'Dec 5').text(sx,240,'E-TRANSFER SYNTHETIC LANDLORD').text(0,240,'30.00',right=wx+65).text(0,240,'70.00',right=bx+35)
    if rbc:
        p.text(dx,270,'31 Dec').text(sx,270,'Payroll Deposit')
        p.text(sx,282,'SYNTHETIC EMPLOYER').text(0,282,'200.00',right=cx+55).text(0,282,'270.00',right=bx+35)
        p.page();dx,sx,wx,cx,bx=17,62,291,396,527;header(dx,sx,wx,cx,bx,100)
        p.text(sx,120,'Monthly fee').text(0,120,'5.00',right=wx+65).text(0,120,'265.00',right=bx+35)
    else:
        p.text(sx,260,'Monthly fee').text(0,260,'5.00',right=wx+65).text(0,260,'65.00',right=bx+35)
        p.text(dx,285,'Dec 20').text(sx,285,'Payroll Deposit SYNTHETIC EMPLOYER').text(0,285,'200.00',right=cx+55).text(0,285,'265.00',right=bx+35)
    p.text(sx,320 if not rbc else 150,'Closing balance').text(0,320 if not rbc else 150,'265.00',right=bx+35)
    return p.pages


def credit(format,summary_only=False):
    from finance.statements.banks import CREDIT
    institution,first,second,desc,amount,right,sl,sr=CREDIT[format]
    if format=='rbc-mastercard':desc=128 # printed label starts beyond the parsing gutter
    p=Pages().page().text(50,30,'STATEMENT FROM DEC 15 2025 TO JAN 14 2026')
    opening='100.00';closing='116.00' if summary_only else '111.00'
    charges='36.00' if summary_only else '31.00'
    labels=[('Previous balance' if format!='rbc-mastercard' else 'Previous Account Balance',opening),
            ('Total credits' if format=='cibc-visa-credit' else 'Payment & credits','20.00'),
            ('Purchases' if format=='cibc-visa-credit' else 'Purchases & debits','26.00'),
            ('Cash advances / balance transfers' if format=='walmart-mastercard' else 'Cash advances','0.00'),('Interest','5.00' if summary_only else '0.00'),('Fees','5.00'),
            ('Total balance' if format=='cibc-visa-credit' else 'Total Account Balance' if format=='rbc-mastercard' else 'Total new balance',closing)]
    if format in ('cibc-visa-credit','walmart-mastercard'):labels.append(('Total charges' if format=='cibc-visa-credit' else 'Total New Charges',charges))
    if format=='cibc-visa-credit':labels += [('Payments','20.00'),('Other credits','0.00')]
    for i,(label,value) in enumerate(labels):p.text(sl,70+i*15,label).text(0,70+i*15,value,right=sr-6)
    if format=='cibc-visa-credit':
        p.page().text(50,40,'Legal information only').text(430,100,'Unrelated sidebar 999.00')
        p.page()
    y=300 if len(p.pages)==1 else 80
    p.text(first,y,'Date').text(second,y,'Date').text(desc if format!='rbc-mastercard' else 178,y,'Activity Description').text(amount,y,'Amount')
    # Right-hand rewards never become transactions.
    p.text(right+15,y+20,'Rewards 999.00')
    for i,(d,posted,description,value) in enumerate([
        ('Dec 20','Dec 21','PAYMENT THANK YOU','-20.00'),
        ('Jan 2','Jan 3','SYNTHETIC STORE','13.00'),
        ('Jan 2','Jan 3','SYNTHETIC STORE','13.00'),
        ('Jan 4','Jan 4','SERVICE FEE','5.00')]):
        yy=y+20+i*30
        if format=='walmart-mastercard':p.text(60,yy,str(i+1))
        p.text(first,yy,d).text(second,yy,posted).text(desc,yy,description).text(0,yy,value,right=right-8)
        if format=='rbc-mastercard':p.text(desc,yy+10,f'999999999999{i:04d}')
    p.text(desc,y+150,'Total account balance').text(0,y+150,closing,right=right-8)
    return p.pages


def wallet():
    p=Pages().page().text(390,30,'2030-01-01 to 2030-01-31')
    # Explicit reported valuations are not rewards.
    p.text(50,70,'Balance summary')
    for x,label in ((149,'Quantity'),(229,'Market price'),(338,'Market value'),(451,'Original cost')):p.text(x,80,label)
    for y,label,values in ((90,'Bitcoin',('0.01000006','100000.00','1000.01','800.00')),
                            (100,'Cash account',('86.00','1.00','86.00','86.00')),
                            (120,'Ethereum',('0.00000000','2000.00','0.00','0.00'))):
        p.text(50,y,label)
        for end,value in zip((205,317,431,545),values):p.text(0,y,value,right=end)
    for x,text in [(215,'Starting balance'),(352,'Debit'),(432,'Credit'),(469,'Closing balance')]:p.text(x,150,text)
    for y,label,vals in [(180,'Cash account',['100.00','16.00','2.00','86.00']),
                         (210,'Bitcoin',['0.01000000','0.00000001','0.00000007','0.01000006']),
                         (240,'Ethereum',['0.00000000','0','0','0.00000000'])]:
        p.text(50,y,label)
        for end,value in zip((293,377,461,545),vals):p.text(0,y,value,right=end)
    p.page().text(30,50,'Cash account transactions')
    shake_header(p,80,'CAD')
    shake_row(p,120,'Starting balance','',None,None,balance='100.00',snapshot=True)
    shake_row(p,160,'Transfer','Transfer from Shakepay Inc. to Shakepay Financial Inc. for Card purchase','-10.00',None,balance='90.00')
    shake_row(p,210,'Transfer','Transfer from Shakepay Inc. to Shakepay Financial Inc. for (Refunded) Card purchase',None,'+2.00',balance='92.00')
    shake_row(p,260,'Round up','Bought 0.00000002 BTC @ CA$100000.00','-1.00',None,balance='91.00')
    shake_row(p,310,'Buy Bitcoin','Bought 0.00000003 BTC @ CA$100000.00','-5.00',None,balance='86.00')
    shake_row(p,360,'Closing balance','',None,None,balance='86.00',snapshot=True)
    p.page().text(30,50,'Bitcoin transactions');shake_header(p,80,'BTC')
    shake_row(p,120,'Starting balance','BTC',None,'0.01000000',symbol='BTC',snapshot=True)
    shake_row(p,160,'Shakepay reward','Bitcoin cashback',None,'+0.00000002',symbol='BTC')
    shake_row(p,210,'Round up','Bought',None,'+0.00000002',symbol='BTC')
    shake_row(p,260,'Buy Bitcoin','Bought',None,'+0.00000003',symbol='BTC')
    shake_row(p,310,'Transfer','Sent BTC','-0.00000001',None,symbol='BTC')
    shake_row(p,360,'Closing balance','BTC',None,'0.01000006',symbol='BTC',snapshot=True)
    p.text(30,410,'Ethereum transactions');shake_header(p,440,'ETH');p.text(30,480,'No account activity')
    return p.pages


def card():
    p=Pages().page().text(390,30,'2030-01-01 to 2030-01-31').text(30,50,'Card transactions')
    shake_header(p,80,'card')
    shake_row(p,160,'Transfer','Transfer from Shakepay Inc. to Shakepay Financial Inc. for Card purchase',None,'+10.00',symbol='card')
    shake_row(p,210,'Transfer','Transfer from Shakepay Inc. to Shakepay Financial Inc. for (Refunded) Card purchase','-2.00',None,symbol='card')
    shake_row(p,260,'Card purchase','SYNTHETIC STORE','-10.00',None,symbol='card',time='13:00:00')
    shake_row(p,310,'(Refunded) Card purchase','SYNTHETIC STORE',None,'+2.00',symbol='card',time='13:00:00')
    # Set matching timestamps for purchase/funding pairs without collapsing events.
    for word in p.pages[0]['words']:
        if word[1] in (170,220,270,320) and word[0]==30:word[4]='12:00:00'
    return p.pages


def shake_header(p,y,symbol):
    desc=175 if symbol=='card' else 164 if symbol=='CAD' else 180
    debit=473 if symbol=='card' else 383 if symbol=='CAD' else 334
    credit=539 if symbol=='card' else 443 if symbol=='CAD' else 411
    for x,text in [(30,'Date/time'),(89,'Transaction'),(desc,'Description'),(debit,'Debit'),(credit,'Credit')]:p.text(x,y,text)
    if symbol=='CAD':p.text(504,y,'Balance')
    elif symbol!='card':p.text(447,y,'Market value').text(510,y,'Original cost')
    p.text(30,y+10,'(EST)')


def shake_row(p,y,typ,description,debit,credit,*,symbol='CAD',balance=None,snapshot=False,time='12:00:00'):
    desc=175 if symbol=='card' else 164 if symbol=='CAD' else 180
    p.text(30,y,'2030-01-01' if typ=='Starting balance' else '2030-01-31' if typ=='Closing balance' else '2030-01-03')
    # Wrap long type/description just as the supplied native formats do.
    types=typ.split();first_type=' '.join(types[:2]);rest=' '.join(types[2:])
    p.text(89,y,first_type)
    if rest:p.text(89,y+10,rest)
    words=description.split();a=' '.join(words[:7]);b=' '.join(words[7:])
    p.text(desc,y,a)
    if b:p.text(desc,y+10,b)
    if not snapshot:p.text(30,y+10,time)
    ends=(500,565) if symbol=='card' else (432,496) if symbol=='CAD' else (356,437)
    if debit is not None:p.text(0,y,debit,right=ends[0])
    if credit is not None:p.text(0,y,credit,right=ends[1] if symbol in ('card','CAD') else 417)
    if balance is not None:p.text(0,y,balance,right=565)
    if symbol in ('BTC','ETH') and (debit is not None or credit is not None):p.text(419,y,symbol).text(0,y,'999.00',right=501).text(0,y,'888.00',right=565)


def pdf(path,pages):
    import pymupdf
    document=pymupdf.open()
    for data in pages:
        page=document.new_page(width=612,height=842)
        for word in data['words']:page.insert_text((word[0],word[1]+8),word[4],fontsize=8)
    document.save(path);document.close()


def wallet_usd():
    """USD zero holdings/activity plus a nonzero market quote, never a token."""
    pages=wallet()
    p=Pages().page().text(50,110,'US Dollar')
    for end,value in zip((205,317,431,545),('0.00','1.35','0.00','0.00')):p.text(0,110,value,right=end)
    p.text(50,195,'US Dollar')
    for end in (293,377,461,545):p.text(0,195,'0.00',right=end)
    pages[0]['words']+=p.pages[0]['words']
    p=Pages().page().text(30,50,'US Dollar transactions');shake_header(p,80,'CAD')
    p.text(30,120,'No account activity')
    pages.insert(2,p.pages[0])
    for i,page in enumerate(pages,1):page['number']=i
    return pages


def wallet_clipped_funding(*,y=740.4,caption='Transfer from Shakepay Inc. to Shakepay Financial',time=''):
    """Reconciled CAD funding at the page bottom; its next caption/time is not printed."""
    pages=wallet();cad=pages[1]
    continuation=[w for w in cad['words'] if w[1]>=210]
    cad['words']=[w for w in cad['words'] if w[1]<160]
    p=Pages().page();shake_row(p,y,'Transfer',caption,'-10.00',None,balance='90.00',time=time)
    cad['words']+=p.pages[0]['words']
    p=Pages().page().text(30,50,'Cash account transactions');shake_header(p,80,'CAD')
    for w in continuation:w[1]-=90;w[3]-=90
    p.pages[0]['words']+=continuation;pages.insert(2,p.pages[0])
    for i,page in enumerate(pages,1):page['number']=i
    return pages
