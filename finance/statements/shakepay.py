"""Shakepay native card and wallet tables. Quantities and balances never mix units."""
import re
from .geometry import lines, numbers, period, row_date
from .model import ParseError, Statement, Flow, Asset, Balance, units
from .ownership import validate_ownership

FUNDING='transfer from shakepay inc. to shakepay financial inc. for'
CLIPPED_FUNDING='transfer from shakepay inc. to shakepay financial'
FUNDED=(FUNDING+' card purchase',FUNDING+' (refunded) card purchase')
RECEIVED='receive cash via shakepay'  # from another person; the description is their @name


def funding_basis(row,format):
    """Recognize provider funding evidence without completing clipped text."""
    if format not in ('shakepay-card','shakepay-wallet') or row.source_type.casefold()!='transfer':return None
    caption=' '.join(row.description.casefold().split())
    if caption in FUNDED:return 'full_provider_caption'
    rows=row.evidence.get('rows',[])
    if (format=='shakepay-wallet' and row.evidence.get('symbol')=='CAD'
            and caption==CLIPPED_FUNDING and row.timestamp is None and len(rows)==1
            and 738<=rows[0]['y']<=742):
        return 'bottom_clipped_provider_caption'
    return None


def wallet_ownership(pages):
    """Reported holdings are distinct from unit quotes and monthly movements."""
    active=False;header=False;holdings={};totals=[]
    for line in lines(pages):
        if line.page!=1:break
        text=line.text.lower()
        if text.startswith('balance summary'):active=True;continue
        if all(k in text for k in ('starting','balance','debit','credit','closing')):break
        if not active:continue
        if all(k in text for k in ('quantity','market price','market value','original cost')):
            header=True;continue
        values=numbers([w for w in line.words if 140<=w[0]<555],8)
        if not values:continue
        if not header:raise ParseError('Unknown wallet ownership summary header')
        if text.startswith('total balance'):
            if len(values)!=2 or not (325<=values[0][0][0]<440 and 440<=values[1][0][0]<555):
                raise ParseError('Unknown wallet ownership total shape')
            value=[units(raw,2) for w,n,raw in values]
            if totals and totals[0]['values']!=value:raise ParseError('Conflicting wallet ownership totals')
            totals.append({'values':value,'raw_values':[w[4] for w,n,raw in values],'row':line.evidence()});continue
        label=line.crop(40,140).text.casefold()
        symbol={'cash account':'CAD','us dollar':'USD','bitcoin':'BTC','ethereum':'ETH'}.get(label)
        cells=[numbers(line.crop(a,b).words,8) for a,b in ((140,215),(215,325),(325,440),(440,555))]
        if symbol is None or len(values)!=4 or any(len(cell)!=1 for cell in cells):
            raise ParseError('Unknown wallet ownership summary shape')
        precision=2 if symbol in ('CAD','USD') else 8
        raw=[cell[0][2] for cell in cells]
        fact={'quantity_units':units(raw[0],precision),'precision':precision,'market_price_units_8dp':units(raw[1],8),
              'market_value_minor':units(raw[2],2),'original_cost_minor':units(raw[3],2)}
        if symbol=='USD' and any(fact[k] for k in ('quantity_units','market_value_minor','original_cost_minor')):
            raise ParseError('Unsupported nonzero USD ownership/valuation/cost')
        if symbol in holdings:
            raise ParseError('Duplicate wallet ownership component coverage')
        else:holdings[symbol]={'values':fact,'rows':[line.evidence()]}
    if not active or not header:raise ParseError('Wallet ownership summary required')
    return {'holdings':holdings,'totals':totals}


def wallet_summary(pages):
    active=False;result={};unknown=[];usd=None
    for line in lines(pages):
        if line.page!=1:break
        text=line.text.lower()
        if all(k in text for k in ('starting','balance','debit','credit','closing')):
            active=True;continue
        if not active:continue
        if text.startswith('shakepay inc.'):break
        symbol='CAD' if text.startswith('cash account') else 'BTC' if text.startswith('bitcoin') else 'ETH' if text.startswith('ethereum') else 'USD' if text.startswith('us dollar') else None
        values=numbers([w for w in line.words if w[0]>200],8)
        if (values or symbol) and len(values)!=4:raise ParseError('Unknown wallet movement summary shape')
        if len(values)==4:
            if symbol is None:
                if any(v for w,v,raw in values):raise ParseError('Nonzero unidentified wallet summary section')
                unknown.append(line.evidence());continue
            # CAD summary tokens have the same positions but two-decimal native scale.
            if symbol in ('CAD','USD'):values=numbers([w for w in line.words if w[0]>200],2)
            if len(values)!=4:raise ParseError('Invalid wallet summary precision')
            opening,debit,credit,closing=[v for w,v,raw in values]
            if symbol=='USD':
                if any((opening,debit,credit,closing)):raise ParseError('Unsupported nonzero USD wallet summary')
                if usd is not None:
                    usd['summary_rows'].append(line.evidence());continue
                usd={'label':'US Dollar','currency':'USD','opening':'0.00','debit':'0.00','credit':'0.00','closing':'0.00',
                     'summary':line.evidence(),'summary_rows':[line.evidence()],'sections':[]}
                continue
            if symbol in result:
                prior=result[symbol]
                if prior.evidence['source_units']!=[opening,debit,credit,closing]:
                    raise ParseError('Conflicting wallet movement summaries')
                prior.evidence['rows'].append(line.evidence())
            else:result[symbol]=Balance(symbol,opening,abs(debit),abs(credit),closing,
                                       {'source_units':[opening,debit,credit,closing],'rows':[line.evidence()]})
    if set(result)!= {'CAD','BTC','ETH'}:raise ParseError('Wallet CAD/BTC/ETH movement summaries required')
    return result,unknown,usd


def parse_shakepay(pages,format):
    start,end=period(pages);wallet=format=='shakepay-wallet'
    result=Statement(format,'Shakepay','wallet' if wallet else 'card',start,end)
    ownership=wallet_ownership(pages) if wallet else None
    summaries,unknown,usd=wallet_summary(pages) if wallet else ({},[],None)
    result.controls={'unidentified_zero_sections':unknown} if unknown else {}
    if wallet:
        result.controls['warnings']=validate_ownership(ownership,summaries,start,end)
        result.controls['ownership_summary']=ownership
        if ('USD' in ownership['holdings'])!=(usd is not None):raise ParseError('USD ownership and movement controls must both be explicit')
        if usd is not None:usd['ownership']=ownership['holdings']['USD']
    if usd is not None:result.controls['zero_activity_currencies']=[usd]
    result.balances=list(summaries.values())
    result.requires_pair=not wallet
    active=False;symbol=None if wallet else 'CAD';last=None;page=None;running=summaries['CAD'].opening if wallet else None
    seen_sections=set();snapshots={};headers=0;unknown_section=False;timezone=None;closed_symbol=None
    for line in lines(pages):
        text=line.text; lower=text.lower()
        if line.page!=page:active=False;page=line.page
        if wallet and re.match(r'^(Cash account|US Dollar|Bitcoin|Ethereum) transactions',text,re.I):
            symbol='CAD' if lower.startswith('cash') else 'USD' if lower.startswith('us dollar') else 'BTC' if lower.startswith('bitcoin') else 'ETH'
            if symbol=='USD':
                if usd is None:raise ParseError('USD section requires explicit zero movement summary')
                usd['sections'].append(line.evidence())
            seen_sections.add(symbol);unknown_section=False;active=False;last=None;continue
        if not wallet and re.match(r'^(Card transactions|Payroll deposits|Bill payments|Pre-authorized debits)$',text,re.I):
            symbol='CAD';active=False;last=None;continue
        words={w[4].lower():w for w in line.words}
        if all(k in words for k in ('date/time','transaction','description','debit','credit')):
            headers+=1;active=True;timezone=None;closed_symbol=None
            desc_x=words['description'][0]
            if wallet and symbol is None:unknown_section=True
            if wallet and symbol in ('CAD','USD'):
                debit_max=words['credit'][0]-8;credit_max=words.get('balance',[504])[0]-8
                amount_min=words['debit'][0]-25
            elif wallet:
                debit_max=(words['debit'][2]+words['credit'][2])/2
                debit_x=words['debit'][0]
                credit_max=words.get('market',[447])[0]-3;amount_min=debit_x-28
            else:
                debit_max=words['credit'][0]-8;credit_max=600;amount_min=words['debit'][0]-30
            continue
        if (not active and closed_symbol and re.fullmatch(r'\d{4}-\d{2}-\d{2}',line.crop(28,85).text)
                and line.crop(85,desc_x).text.lower()=='closing balance'):
            symbol=closed_symbol;active=True
        if not active:
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}',line.crop(28,85).text) and numbers([w for w in line.words if w[2]>300],8):
                raise ParseError('Dated Shakepay money row outside a recognized table')
            continue
        timezone_text=line.crop(28,85).text
        if re.fullmatch(r'\((?:EST|EDT|ET)\)',timezone_text):timezone=timezone_text[1:-1];continue
        if re.match(r'^No account activity',text,re.I):
            if symbol=='USD':usd['sections'].append(line.evidence())
            active=False;last=None;continue
        date_text=line.crop(28,85).text
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date_text):
            dated=row_date(date_text,start,end,posted=True)
            source_type=line.crop(85,desc_x).text
            description=line.crop(desc_x,amount_min).text
            evidence={'rows':[line.evidence()],'date_basis':'explicit','symbol':symbol,'timezone_label':timezone}
            if source_type.lower() in ('starting balance','closing balance'):
                precision=2 if symbol in ('CAD','USD') else 8
                values=numbers([w for w in line.words if amount_min<=w[2]<=(600 if symbol in ('CAD','USD') and wallet else credit_max)],precision)
                if len(values)!=1:raise ParseError('Missing wallet section balance snapshot')
                if symbol=='USD':
                    if values[0][1]:raise ParseError('Unsupported nonzero USD balance snapshot')
                    usd['sections'].append(line.evidence())
                else:
                    key=(symbol,source_type.lower());value=values[0][1]
                    if key in snapshots:
                        if snapshots[key]['value']!=value:raise ParseError('Conflicting wallet balance snapshots')
                        snapshots[key]['rows'].append(line.evidence())
                    else:snapshots[key]={'value':value,'rows':[line.evidence()]}
                last=None
                if source_type.lower()=='closing balance':
                    closed_symbol=symbol;active=False;symbol=None;unknown_section=True
                continue
            precision=2 if symbol in ('CAD','USD') else 8
            amount_words=[w for w in line.words if amount_min<=w[2]<=(600 if symbol in ('CAD','USD') and wallet else credit_max)]
            # A quoted CAD unit price can extend into the amount detection gutter
            # in the native BTC/ETH table. Keep it as prose, not an asset debit.
            if wallet and symbol in ('BTC','ETH') and source_type.casefold() in ('round up','buy bitcoin','buy ethereum'):
                prose=line.crop(desc_x,amount_min).words
                prefix=line.crop(desc_x,debit_x).words[:3]
                if (len(prefix)==3 and [w[4].casefold() for w in prefix[:2]]==['bought','@']
                        and amount_words and amount_words[0]==prefix[2]
                        and re.fullmatch(r'CA\$(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}',prefix[2][4])
                        and prefix[2][2]<debit_x):
                    quote=amount_words.pop(0)
                    if quote not in prose:description+=' '+quote[4]
            candidates=numbers(amount_words,precision)
            cells={'debit':[],'credit':[],'balance':[]}
            for word,value,raw in candidates:
                col='debit' if word[2]<=debit_max else 'credit' if word[2]<=credit_max else 'balance'
                cells[col].append((value,raw))
            if unknown_section or symbol is None:raise ParseError('Movement in an unidentified wallet section')
            if any(len(v)>1 for v in cells.values()) or bool(cells['debit'])==bool(cells['credit']):
                raise ParseError('Shakepay row requires exactly one debit or credit')
            col='debit' if cells['debit'] else 'credit';value,raw=cells[col][0]
            if (col=='debit' and value>0) or (col=='credit' and value<0):
                raise ParseError('Shakepay sign conflicts with column direction')
            debit=abs(value) if col=='debit' else 0;credit=abs(value) if col=='credit' else 0
            evidence['source_cells']={k:[v[1] for v in vs] for k,vs in cells.items()}
            if symbol=='USD':
                if any(v for vs in cells.values() for v,raw in vs):raise ParseError('Unsupported nonzero USD movement')
                usd['sections'].append(evidence);last=None;continue
            if symbol=='CAD':
                balance=cells['balance'][0][0] if cells['balance'] else None
                if wallet:
                    running+=credit-debit
                    if balance is None or balance!=running:raise ParseError('Wallet running CAD balance mismatch')
                last=Flow(dated,dated,description,debit,credit,source_type,evidence,balance=balance)
                result.flows.append(last)
            else:
                kind='reward' if source_type.lower()=='shakepay reward' else 'trade' if source_type.lower() in ('round up','buy bitcoin','buy ethereum') else 'transfer' if source_type.lower()=='transfer' else None
                if kind is None:raise ParseError('Unknown native asset transaction type')
                evidence['reported_source_valuation_only']=[w for w in line.words if w[0]>=credit_max]
                last=Asset(dated,None,symbol,kind,credit-debit,raw,description,evidence)
                result.assets.append(last)
        elif last:
            if line.page!=last.evidence['rows'][-1]['page'] or line.y-last.evidence['rows'][-1]['y']>22:
                last=None;active=False;continue
            # Time and multiline type/description are retained before type validation below.
            time=re.fullmatch(r'\d{2}:\d{2}:\d{2}',date_text)
            if time:
                if any(int(v)>limit for v,limit in zip(date_text.split(':'),(23,59,59))):raise ParseError('Invalid transaction time')
                last.timestamp=last.date+'T'+date_text
            continuation=line.crop(85,desc_x).text
            if isinstance(last,Flow) and continuation:last.source_type+=' '+continuation
            more=line.crop(desc_x,amount_min).text
            if more:last.description+=' '+more
            if time or continuation or more:last.evidence['rows'].append(line.evidence())
            # A monetary cell on a non-date row is never silently treated as prose.
            if numbers([w for w in line.words if amount_min<=w[2]<credit_max],2 if symbol=='CAD' else 8):
                raise ParseError('Undated Shakepay monetary row')
        elif numbers([w for w in line.words if amount_min<=w[2]<credit_max],2 if symbol=='CAD' else 8):
            raise ParseError('Unrecognized Shakepay monetary row')
    if not headers:raise ParseError('Shakepay transaction tables not found')
    for flow in result.flows:
        if not flow.evidence.get('timezone_label'):raise ParseError('Shakepay timezone header missing')
        flow.evidence['time_basis']='printed' if flow.timestamp else 'not_printed'
        if funding_basis(flow,format)=='bottom_clipped_provider_caption':
            flow.evidence['truncation_basis']='Exact provider caption at observed bottom-row gutter (y738..742), with no printed time; requires reconciled card pair'
        typ=flow.source_type.lower()
        if wallet and typ not in ('transfer','round up','buy bitcoin','interac e-transfer','buy ethereum',RECEIVED):
            raise ParseError('Unknown wallet CAD transaction type')
        if typ==RECEIVED and not flow.credit:raise ParseError('Received Shakepay cash must be a credit')
        if not wallet and typ not in ('transfer','card purchase','(refunded) card purchase'):
            raise ParseError('Unsupported active card section/type; additional controls required')
    for event in result.assets:
        if not event.evidence.get('timezone_label'):raise ParseError('Asset timezone header missing')
        event.evidence['time_basis']='printed' if event.timestamp else 'not_printed'
    for (asset,which),snapshot in snapshots.items():
        expected=summaries[asset].opening if which=='starting balance' else summaries[asset].closing
        if snapshot['value']!=expected:raise ParseError('Wallet snapshot disagrees with movement summary')
    if wallet:
        result.controls['balance_snapshots']=[{'symbol':asset,'kind':which,**snapshot} for (asset,which),snapshot in snapshots.items()]
        if not {'CAD','BTC','ETH'}<=seen_sections:raise ParseError('Missing wallet transaction section')
        for asset in ('CAD','BTC'):
            if (asset,'starting balance') not in snapshots or (asset,'closing balance') not in snapshots:
                if any(r.symbol==asset for r in result.assets) or (asset=='CAD' and result.flows):
                    raise ParseError('Active wallet section lacks opening/closing snapshots')
    else:
        result.controls={'required_control':'paired_wallet_funding','no_card_balance_invented':True}
    return result.check()
