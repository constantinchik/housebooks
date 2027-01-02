"""Deterministic plan/apply of explicitly supplied statements; no classification calls."""
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re

from finance.ledger.pg import DatabaseError
from finance.ledger.workflows import propose_links
from finance.ledger.sources import register_source
from finance.ledger.storage import canonical, digest
from finance.sorting.merchants import match_rule, merchant_key, validate_rules
from finance.sorting.categories import plausible
from finance.sorting.transactions import REQUIRED, EXCLUDED_KINDS, merchant_categories
from . import ParseError
from .csv import parse_amex
from .wealthsimple import FORMAT as WEALTHSIMPLE, parse_wealthsimple
from .pdf import parse_pdf, VERSION, FORMATS
from .rows import FORMAT as ROWS, parse_rows
from .model import quantity
from .shakepay import FUNDED, RECEIVED, funding_basis


def description_key(text):return ' '.join(text.casefold().split())


def document_key(document):
    return digest({k:v for k,v in document.items() if k!='path'} | {'path':str(Path(document['path']).absolute())})


def parse_document(db,document,*,content=None):
    account=db.account(document['account']); path=Path(document['path'])
    currency=account['currency']  # a statement's amounts are never converted
    if document.get('currency',currency)!=currency:raise ParseError(f'This statement is in {document["currency"]}, but the account is in {currency}. Choose the right account')
    if document['format'] in (WEALTHSIMPLE,*FORMATS) and currency!='CAD':raise ParseError(f'This statement is in CAD, but the account is in {currency}. Choose the right account')
    if document['format'] not in ('amex-csv',WEALTHSIMPLE,ROWS,*FORMATS):raise ParseError('Unsupported statement format')
    content=path.read_bytes() if content is None else content
    if not isinstance(content,bytes):raise ParseError('Source snapshot must be immutable bytes')
    sha=hashlib.sha256(content).hexdigest()
    if document['format']=='amex-csv':
        result=parse_amex(content,account['namespace'],document.get('date_format','%d %b %Y'),document.get('start'),document.get('end'),currency)
    elif document['format']==WEALTHSIMPLE:
        result=parse_wealthsimple(content,document.get('start'),document.get('end'))
    elif document['format']==ROWS: result=parse_rows({**document,'currency':currency},account['institution'],sha)
    else: result=parse_pdf(content,document['format'])
    if not document.get('institution_confirmed') and account['institution'].casefold()!=result.institution.casefold():raise ParseError('Format/institution mismatch with registered account')
    period=document.get('period',result.end[:7])
    if not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])',period):raise ParseError('Explicit archive period must be YYYY-MM')
    return result,sha,period


def policy(config,row,account,format,*,paired_funding=False):
    typ=row.source_type.casefold();desc=description_key(row.description)
    if typ=='payment': kind='card_settlement'
    elif typ=='own transfer': kind='internal_transfer'
    elif typ=='asset trade': kind='asset_acquisition'
    elif format.startswith('shakepay'):
        if funding_basis(row,format):
            if funding_basis(row,format)=='bottom_clipped_provider_caption' and not paired_funding:
                raise ParseError('Clipped wallet funding requires an explicitly reconciled card pair')
            kind='internal_transfer'
        elif typ in ('round up','buy bitcoin','buy ethereum'):kind='asset_acquisition'
        elif 'card purchase' in typ or typ==RECEIVED:kind='spending'  # money from a person often pays back a shared cost; the person is asked
        elif typ=='interac e-transfer':kind='income' if row.credit else 'spending'
        else:raise ParseError('Unknown Shakepay financial movement; explicit supported grammar required')
    elif row.credit and typ=='deposit':kind='spending' if re.search(r'\brefund\b',desc) else 'income'
    elif re.search(r'(?:visa|mastercard|amex).*\b(?:payment|pymt)\b',desc):kind='card_settlement'
    else:kind='spending'
    category=None;reason=None
    for rule in config.get('movement_rules',[]):
        if not isinstance(rule.get('reason'),str) or not rule['reason'].strip():raise ParseError('Runtime movement rule requires a reason')
        if rule.get('account') not in (None,account):continue
        if bool(rule.get('description'))==bool(rule.get('pattern')):raise ParseError('Movement rule needs exact description or fullmatch pattern')
        match=description_key(rule['description'])==desc if rule.get('description') else re.fullmatch(rule['pattern'],row.description,re.I)
        if not match:continue
        kind=rule['kind'];category=rule.get('category');reason=rule['reason']
        if kind not in ('spending','card_settlement',*EXCLUDED_KINDS):raise ParseError('Invalid runtime movement kind')
        if category is not None and not plausible(category):raise ParseError('Invalid runtime budget category')
        break
    # Known rules refine only non-structural movements (never card payments, funding or asset trades).
    # Explicit --rules (one document for every account) or each account owner's rules from the ledger.
    known=config.get('known_rules') or (config.get('known_rules_by_account') or {}).get(account)
    read_as=format==ROWS and typ in ('own transfer','asset trade')  # only an AI's reading of the row: the person's rules come first
    if reason is None and (kind in ('spending','income') or read_as) and known:
        rule=match_rule(validate_rules(known),row.description,account)
        if rule:kind=rule['kind'];category=rule['category'];reason=rule['reason']
    if kind=='spending' and category is None:
        known=merchant_categories(config.get('merchant_overrides'));key=merchant_key(row.description)
        if key in known:category=known[key]['category'];reason=known[key]['reason']
    if kind!='spending':category=None
    return kind,category,reason


def mirrored_rows(left,right):
    """Compare multisets, using exact printed times before date-only evidence.

    Missing times permit aggregate custody checks, never an inferred row pairing.
    Two conflicting printed times cannot match each other.
    """
    keys={(r.date,r.signed) for r in left}|{(r.date,-r.signed) for r in right}
    for day,amount in keys:
        a=Counter((r.timestamp,r.evidence.get('timezone_label')) for r in left if (r.date,r.signed)==(day,amount))
        b=Counter((r.timestamp,r.evidence.get('timezone_label')) for r in right if (r.date,-r.signed)==(day,amount))
        if a.total()!=b.total():return False
        for key in a.keys() & b.keys():
            common=min(a[key],b[key]);a[key]-=common;b[key]-=common
        missing_a=sum(n for (time,zone),n in a.items() if time is None)
        missing_b=sum(n for (time,zone),n in b.items() if time is None)
        known_a=a.total()-missing_a;known_b=b.total()-missing_b
        if known_a>missing_b or known_b>missing_a:return False
    return True


def funding_pairs(card,wallet):
    """Documented cross-source invariant, never an invented card opening balance."""
    def funding(result):
        return [r for r in result.flows if funding_basis(r,result.format)]
    card_funding=funding(card);wallet_funding=funding(wallet)
    if not mirrored_rows(card_funding,wallet_funding):
        raise ParseError('Paired card/wallet funding rows do not reconcile including multiplicity')
    spend=[r for r in card.flows if 'card purchase' in r.source_type.casefold()]
    if not mirrored_rows(spend,card_funding):
        raise ParseError('Card purchase/refund rows do not reconcile with card funding')
    if len(card.flows)!=len(card_funding)+len(spend):
        raise ParseError('Card has movements not covered by paired funding control')
    return {'basis':'date/signed amount/multiplicity mirrored funding; exact time where both printed',
            'funding_rows':len(card_funding),'purchase_rows':len(spend),
            'clipped_wallet_rows':sum(funding_basis(r,wallet.format)=='bottom_clipped_provider_caption' for r in wallet_funding),
            'missing_time_rows':sum(r.timestamp is None for r in card_funding+wallet_funding+spend),
            'no_card_balance_inferred':True}


def origin(result,row,index):
    return row.origin or 'statement_'+digest([result.format,result.logical_hash,'fiat',index])[:32]


def asset_origin(result,event,index):
    return 'asset_'+digest([result.logical_hash,index,event.fact()])


def immutable_required_match(stored,row):
    raw=row.evidence.get('csv_raw')
    return raw is not None and all(stored.get('raw',{}).get(k)==raw[k] for k in REQUIRED)


def export_match(db,account,row,claimed):
    """A row imported earlier from a full-history export (kind 'Exports', no statement yet) with the
    same date, description and amount: the statement confirms it instead of duplicating it."""
    from decimal import Decimal
    minor=int(Decimal(quantity(row.signed))*100)
    clipped=funding_basis(row,'shakepay-wallet')=='bottom_clipped_provider_caption'  # the page cut its text off; the export has all of it
    for (identifier,description) in db.connection.execute(
            """SELECT t.id,t.description FROM transactions t WHERE t.account_id=? AND t.date=? AND t.amount_minor=?
               AND EXISTS (SELECT 1 FROM transaction_sources ts JOIN sources s ON s.id=ts.source_id WHERE ts.transaction_id=t.id AND s.kind='Exports')
               AND NOT EXISTS (SELECT 1 FROM statement_rows r WHERE r.transaction_id=t.id) ORDER BY t.id""",(account,row.date,minor)):
        if identifier not in claimed and (description_key(description)==description_key(row.description) or clipped and description_key(description) in FUNDED):
            claimed.add(identifier);return identifier
    return None


def export_asset_match(db,account,event,claimed):
    for (identifier,) in db.connection.execute(
            """SELECT e.id FROM asset_events e WHERE e.account_id=? AND e.symbol=? AND e.kind=? AND e.quantity_units=?
               AND replace(e.timestamp,' ','T')=replace(?,' ','T') AND e.origin LIKE 'shakepay-export:%'
               AND NOT EXISTS (SELECT 1 FROM statement_rows r WHERE r.asset_event_id=e.id) ORDER BY e.id""",
            (account,event.symbol,event.kind,event.quantity_units,event.timestamp or '')):
        if identifier not in claimed:
            claimed.add(identifier);return identifier
    return None


def same_asset(db,account,event,claimed):
    """A coin movement that is here already, from any file: each can be claimed once, so equal ones on a day stay as many as printed."""
    for (identifier,) in db.connection.execute('SELECT id FROM asset_events WHERE account_id=? AND symbol=? AND date=? AND quantity_units=? ORDER BY timestamp IS DISTINCT FROM ?, id',
                                               (account,event.symbol,event.date,event.quantity_units,event.timestamp)):
        if identifier not in claimed:
            claimed.add(identifier);return identifier
    return None


def resolve_fiat(db,document,result,row,index,existing_rows=None,claimed=None):
    existing_rows=db.rows('transactions') if existing_rows is None else existing_rows
    account=document['account']; original=origin(result,row,index)
    binding=document.get('bindings',{}).get(str(index))
    if binding:
        if not document.get('binding_reason'):raise ParseError('Explicit overlap bindings require a review reason')
        if binding=='new':return original,None
        target=db.connection.execute('SELECT account_id FROM transactions WHERE id=?',(binding,)).fetchone()
        if not target or target[0]!=account:raise ParseError('Explicit row binding/account mismatch')
        if not document.get('binding_reason'):raise ParseError('Explicit overlap bindings require a review reason')
        return original,binding
    existing=db.lookup('transactions',original,account)
    if existing:
        if result.format=='amex-csv':
            stored=next(r for r in existing_rows if r['id']==existing)
            if not immutable_required_match(stored,row):raise ParseError('Amex alias contradicts immutable required fields')
        return original,existing
    # Exact required fields plus occurrence can attach older original aliases; extra columns are irrelevant.
    if result.format=='amex-csv':
        occurrence=row.evidence['provenance']['occurrence']
        matches=[r for r in existing_rows if r['account_id']==account and immutable_required_match(r,row)
                 and any(p.get('occurrence')==occurrence for p in r.get('provenance',[]))]
        if len(matches)>1:raise ParseError('Ambiguous Amex required-field occurrence')
        if matches:return original,matches[0]['id']
    if result.format!='amex-csv' and db.connection.execute('SELECT 1 FROM statement_documents WHERE account_id=? AND format=? AND period_start=? AND period_end=? AND logical_hash!=?',
            (account,result.format,result.start,result.end,result.logical_hash)).fetchone():
        raise ParseError('Different native statement for an existing period; explicit reviewed row bindings required')
    matched=export_match(db,account,row,claimed if claimed is not None else set())
    if matched:return original,matched
    # This is an ambiguity alarm, never identity/deduplication by amount/date/merchant.
    if db.connection.execute('SELECT 1 FROM statement_rows WHERE account_id=? AND fact_hash=?',(account,digest(row.fact()))).fetchone():
        raise ParseError('Unsupported partial source overlap; supply explicit reviewed row bindings')
    for stored in existing_rows:
        if stored['account_id']!=account:continue
        if (stored['date'],stored.get('processed_date'),description_key(stored['description']),stored['amount'])==(row.date,row.posted,description_key(row.description),quantity(row.signed)):
            raise ParseError('Unsupported partial overlap; supply explicit reviewed row bindings')
    return original,None


def plan_batch(db,manifest,config=None,*,_prepared=None):
    config=config or {};documents=manifest.get('documents',[]) if isinstance(manifest,dict) else manifest
    if not isinstance(documents,list):raise ParseError('Manifest requires a documents list')
    entries=[];parsed=[];seen=set();existing_rows=db.rows('transactions')
    for index,doc in enumerate(documents):
        doc=doc if isinstance(doc,dict) else {'path':'<invalid>','invalid_entry':doc}
        entry={'document':doc,'key':digest([index,doc]),'disposition':'rejected','reason':'','source_sha256':None}
        result=None
        try:
            entry['key']=document_key(doc)
            if entry['key'] in seen:raise ParseError('Duplicate manifest document binding')
            seen.add(entry['key'])
            if doc.get('format') not in ('amex-csv',WEALTHSIMPLE,ROWS,*FORMATS):raise ParseError('Unsupported statement format')
            content=Path(doc['path']).read_bytes()
            entry['source_sha256']=hashlib.sha256(content).hexdigest()
            result,sha,period=parse_document(db,doc,content=content)
            if _prepared is not None:_prepared[entry['key']]=(result,sha,period,content)
            entry.update(source_sha256=sha,period=period,result=asdict(result),logical_hash=result.logical_hash)
            if result.controls.get('warnings'):entry['warnings']=result.controls['warnings']
            changed_native=result.format not in ('amex-csv',ROWS) and db.connection.execute('SELECT 1 FROM statement_documents WHERE account_id=? AND format=? AND period_start=? AND period_end=? AND logical_hash!=?',
                (doc['account'],result.format,result.start,result.end,result.logical_hash)).fetchone()
            if changed_native and (result.assets or not result.flows):
                raise ParseError('Changed native asset/empty statement period requires explicit reconciliation; no automatic merge')
            for i,event in enumerate(result.assets if result.format!=ROWS else ()):  # a reading's coin rows find theirs when applied
                prior_asset=db.connection.execute('SELECT 1 FROM asset_events WHERE account_id=? AND symbol=? AND origin=?',
                    (doc['account'],event.symbol,asset_origin(result,event,i))).fetchone()
                if not prior_asset and db.connection.execute('SELECT 1 FROM statement_rows WHERE account_id=? AND asset_event_id IS NOT NULL AND fact_hash=?',
                    (doc['account'],digest(event.fact()))).fetchone():
                    raise ParseError('Unsupported partial native asset overlap; reconcile source coverage explicitly')
            entry['clipped_funding_rows']=[i for i,row in enumerate(result.flows) if funding_basis(row,result.format)=='bottom_clipped_provider_caption']
            resolved=[];claimed=set()
            for i,row in enumerate(result.flows):
                if i not in entry['clipped_funding_rows']:policy(config,row,doc['account'],result.format)
                resolved.append(resolve_fiat(db,doc,result,row,i,existing_rows,claimed))
            entry['new_origins']=[original for original,public in resolved if public is None]
            entry['transaction_counts']={'new':sum(public is None for original,public in resolved),'existing':sum(public is not None for original,public in resolved)}
            prior=db.connection.execute('SELECT source_id FROM statement_documents WHERE account_id=? AND format=? AND logical_hash=?',
                                        (doc['account'],result.format,entry['logical_hash'])).fetchone()
            entry['disposition']='validated' if result.flows or result.assets else 'zero-activity'
            if prior:
                source=db.connection.execute('SELECT sha256 FROM sources WHERE id=?',(prior[0],)).fetchone()
                if source and source[0]==sha:entry['disposition']='already-applied'
        except (ValueError,KeyError,TypeError,OSError,RuntimeError,DatabaseError) as exc:
            entry['reason']=str(exc)
            if hasattr(exc,'control_failure'):entry['control_failure']=exc.control_failure
        entries.append(entry);parsed.append(result)
    for i,(entry,result) in enumerate(zip(entries,parsed)):
        if result is None or entry['reason'] or not result.requires_pair:continue
        try:
            if config.get('shakepay_card_control')!='paired_funding':
                raise ParseError('Card has no independent summary: explicit paired_funding control approval required')
            candidates=[(j,r) for j,r in enumerate(parsed) if r is not None and r.format=='shakepay-wallet'
                        and (r.start,r.end)==(result.start,result.end) and not entries[j]['reason']
                        and entries[j]['document'].get('pair')==entry['document'].get('pair') and entry['document'].get('pair')]
            if len(candidates)!=1:raise ParseError('Exactly one reconciled paired wallet is required')
            j,wallet=candidates[0];entry['paired_control']=funding_pairs(result,wallet)
            entry['paired_document_key']=entries[j]['key']
        except (ValueError,KeyError,TypeError) as exc:entry.update(disposition='rejected',reason=str(exc))
    planned_origins={};planned_facts={}
    for entry,result in zip(entries,parsed):
        if entry['reason'] or result is None:
            entry['disposition']='rejected';continue
        account=entry['document']['account']
        originals=[origin(result,row,i) for i,row in enumerate(result.flows)]
        facts=[digest(row.fact()) for row in result.flows]
        originals += [asset_origin(result,event,i) for i,event in enumerate(result.assets)]
        facts += [digest(event.fact()) for event in result.assets]
        conflict=any((account,fact) in planned_facts and (account,original) not in planned_origins
                     for original,fact in zip(originals,facts))
        if conflict:
            entry.update(disposition='rejected',reason='Unsupported overlap between planned documents; review before apply');continue
        # Identical purchases inside one document retain index/occurrence multiplicity.
        for original,fact in zip(originals,facts):
            if (account,original) in planned_origins and original in entry['new_origins']:
                entry['transaction_counts']['new']-=1
                entry['transaction_counts']['planned']=entry['transaction_counts'].get('planned',0)+1
            planned_origins[account,original]=True;planned_facts[account,fact]=original
    for entry,result in zip(entries,parsed):
        if entry['reason'] or not entry.get('clipped_funding_rows'):continue
        cards=[e for e in entries if e.get('paired_document_key')==entry['key'] and not e['reason']]
        if len(cards)!=1:
            entry.update(disposition='rejected',reason='Clipped wallet funding requires exactly one explicitly reconciled card pair')
            continue
        try:
            for i in entry['clipped_funding_rows']:
                policy(config,result.flows[i],entry['document']['account'],result.format,paired_funding=True)
            entry['clipped_funding_pair']={'card_document_key':cards[0]['key'],'control':cards[0]['paired_control']}
        except (ValueError,KeyError,TypeError) as exc:entry.update(disposition='rejected',reason=str(exc))
    by_key={e['key']:e for e in entries}
    for entry in entries:
        dependency=by_key.get(entry.get('paired_document_key'))
        if dependency and dependency['reason']:entry['reason']='Paired wallet is not validated'
        if entry['reason']:entry['disposition']='rejected'
    # The validation token binds immutable source bytes, parser/config and explicit bindings,
    # but not mutable DB state/next public IDs, allowing safe retries after partial success.
    token=digest({'parser':VERSION,'documents':[(e['key'],e['source_sha256'],e.get('logical_hash')) for e in entries],'config':config})
    return {'schema_version':1,'parser':VERSION,'plan_hash':token,'config_hash':digest(config),'documents':entries,
            'document_count':len(entries),'totals':{'new_transactions':sum(e.get('transaction_counts',{}).get('new',0) for e in entries if e['disposition']!='rejected'),
            'existing_transactions':sum(e.get('transaction_counts',{}).get('existing',0) for e in entries if e['disposition']!='rejected')},
            'counts':dict(Counter(e['disposition'] for e in entries))}


def audit(db,plan,entry,disposition,reason='',source_id=None,details=None):
    db.connection.execute('INSERT INTO statement_dispositions(plan_hash,document_key,path,source_sha256,source_id,account_id,disposition,reason,details_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
        (plan['plan_hash'],entry['key'],str(entry['document'].get('path','<missing>')),entry.get('source_sha256'),source_id,entry['document'].get('account'),disposition,reason,
         canonical(details or {}),datetime.now(timezone.utc).isoformat()))


def apply_document(db,plan,entry,result,config,paired_source=None,*,content,period):
    doc=entry['document'];account=doc['account']
    if result.requires_pair and paired_source is None:raise ParseError('Reconciled paired wallet must be applied before the card document')
    if (hashlib.sha256(content).hexdigest(),period,result.logical_hash)!=(entry['source_sha256'],entry['period'],entry['logical_hash']):
        raise ParseError('Apply snapshot differs from reviewed source/period/logical hash')
    # An explicit archive_root keeps originals in the private folder when the ledger lives elsewhere (a volume).
    source=register_source(db,doc['path'],account=account,period=entry['period'],version_collisions=True,content=content,root=doc.get('archive_root'))
    if source['sha256']!=entry['source_sha256']:raise ParseError('Source changed after planning')
    if db.connection.execute('SELECT 1 FROM statement_documents WHERE source_id=?',(source['id'],)).fetchone():
        return source['id'],'already-applied',{'transactions':0,'assets':0,**({'warnings':result.controls['warnings']} if result.controls.get('warnings') else {})}
    inserted=assets=0
    with db.atomic():
        db.connection.execute('INSERT INTO statement_documents VALUES(?,?,?,?,?,?,?,?)',
            (source['id'],account,result.format,result.start,result.end,entry['logical_hash'],canonical({'balances':[asdict(b) for b in result.balances],**result.controls,**entry.get('paired_control',{}),
                **({'clipped_funding_pair':entry['clipped_funding_pair']} if entry.get('clipped_funding_pair') else {})}),VERSION))
        existing_rows=db.rows('transactions')
        if result.requires_pair:
            db.connection.execute('INSERT INTO statement_pairs VALUES(?,?,?)',(source['id'],paired_source,canonical(entry['paired_control'])))
        claimed=set();resolved=[resolve_fiat(db,doc,result,row,i,existing_rows,claimed) for i,row in enumerate(result.flows)]
        for i,row in enumerate(result.flows):
            original,public=resolved[i]
            if public is None:
                kind,category,reason=policy(config,row,account,result.format,paired_funding=bool(entry.get('clipped_funding_pair')))
                raw=row.evidence.get('csv_raw',{'source_type':row.source_type,'description':row.description,'debit':quantity(row.debit),'credit':quantity(row.credit),'rows':row.evidence})
                evidence=row.evidence.get('provenance',{'source_sha256':source['sha256'],'row':i+1,'row_hash':digest(row.fact()),'occurrence':1})
                value={'id':original,'date':row.date,'processed_date':row.posted,'description':row.description,'amount':quantity(row.signed),'currency':result.currency,
                       'kind':kind,'accepted_category':category,'status':('classified' if category else 'needs_review') if kind=='spending' else 'excluded_'+kind,
                       'namespace':db.account(account)['namespace'],'raw':raw,'provenance':[evidence]}
                if reason:value['manual_override']={'category':category,'reason':reason,'kind':kind}
                public=db.insert('transactions',value,account=account);inserted+=1
                if reason:
                    db.connection.execute('INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,?,?,?,?,?,?)',
                        (public,'statement_policy','null',canonical({'kind':kind,'category':category}),reason,'runtime_rule',datetime.now(timezone.utc).isoformat()))
            else:db.alias('transactions',original,public,account)
            evidence=row.evidence.get('provenance',{})
            number=evidence.get('row',i+1);row_hash=evidence.get('row_hash',digest(row.fact()));occurrence=evidence.get('occurrence',1)
            prior=db.connection.execute('SELECT transaction_id,row_hash,occurrence FROM transaction_sources WHERE source_id=? AND row_number=?',(source['id'],number)).fetchone()
            if prior and tuple(prior)!=(public,row_hash,occurrence):raise ParseError('Conflicting immutable source-row provenance')
            db.connection.execute('INSERT INTO transaction_sources VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING',(public,source['id'],number,row_hash,occurrence))
            db.connection.execute('INSERT INTO statement_rows VALUES(?,?,?,?,?,?,?)',(source['id'],'fiat:'+str(i),account,public,None,digest(row.fact()),canonical(asdict(row))))
        claimed_assets=set()
        for i,event in enumerate(result.assets):
            original=asset_origin(result,event,i)
            found=db.connection.execute('SELECT id FROM asset_events WHERE account_id=? AND symbol=? AND origin=?',(account,event.symbol,original)).fetchone()
            exported=None if found else same_asset(db,account,event,claimed_assets) if result.format==ROWS else export_asset_match(db,account,event,claimed_assets)
            if found:public=found[0]
            elif exported:public=exported
            else:
                n=db.connection.execute('SELECT COALESCE(MAX(CAST(substr(id,2) AS INTEGER)),0)+1 FROM asset_events').fetchone()[0];public=f'A{n:04d}'
                db.connection.execute('INSERT INTO asset_events VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (public,account,event.symbol,event.date,event.timestamp,event.kind,event.quantity_units,8,event.quantity_text,original,canonical(asdict(event))))
                assets+=1;claimed_assets.add(public)
            db.connection.execute('INSERT INTO statement_rows VALUES(?,?,?,?,?,?,?)',(source['id'],'asset:'+str(i),account,None,public,digest(event.fact()),canonical(asdict(event))))
        for balance in result.balances:
            if balance.symbol!=result.currency:db.connection.execute('INSERT INTO asset_balances VALUES(?,?,?,?,?,?,?,?)',
                (source['id'],account,balance.symbol,balance.opening,balance.debit,balance.credit,balance.closing,canonical(balance.evidence)))
        db.monthly();propose_links(db)
        db.connection.execute('INSERT INTO imports(identity,sha256,kind,account_id,source_id,metadata_json) VALUES(?,?,?,?,?,?)',
            ('statement-v2:'+str(source['id']),source['sha256'],'statement_batch',account,source['id'],canonical({'plan_hash':plan['plan_hash'],'logical_hash':entry['logical_hash']})))
    return source['id'],'applied' if result.flows or result.assets else 'zero-activity',{'transactions':inserted,'assets':assets,**({'warnings':result.controls['warnings']} if result.controls.get('warnings') else {})}


def apply_batch(db,plan,config=None):
    config=config or {}
    if digest(config)!=plan['config_hash']:
        return reject_batch(db,plan,'Configuration changed; generate a new plan')
    prepared={}
    fresh=plan_batch(db,[e['document'] for e in plan['documents']],config,_prepared=prepared)
    if fresh['plan_hash']!=plan['plan_hash']:
        return reject_batch(db,fresh,'Source/parser plan changed; generate a new plan')
    outcomes=[];processed={};reviewed={e['key']:e for e in plan['documents']}
    ordered=sorted(fresh['documents'],key=lambda e:0 if e['document'].get('format')=='shakepay-wallet' else 2 if e['document'].get('format')=='shakepay-card' else 1)
    for entry in ordered:
        if entry['disposition']=='rejected':
            with db.atomic():audit(db,fresh,entry,'rejected',entry['reason'],details=entry.get('control_failure'))
            outcomes.append({'key':entry['key'],'disposition':'rejected','reason':entry['reason']});continue
        try:
            result,sha,period,content=prepared[entry['key']]
            expected=reviewed[entry['key']]
            if (sha,period,result.logical_hash)!=(expected['source_sha256'],expected['period'],expected['logical_hash']):
                raise ParseError('Apply snapshot SHA/period/logical hash differs from reviewed entry')
            # Card applies only after the wallet's native controls are in the validated plan.
            source_id,state,details=apply_document(db,fresh,entry,result,config,processed.get(entry.get('paired_document_key')),content=content,period=period)
            processed[entry['key']]=source_id
            with db.atomic():audit(db,fresh,entry,state,source_id=source_id,details=details)
            outcomes.append({'key':entry['key'],'source_id':source_id,'disposition':state,**details})
        except (ValueError,KeyError,TypeError,OSError,RuntimeError,DatabaseError) as exc:
            with db.atomic():audit(db,fresh,entry,'rejected',str(exc))
            outcomes.append({'key':entry['key'],'disposition':'rejected','reason':str(exc)})
    positions={entry['key']:i for i,entry in enumerate(fresh['documents'])}
    outcomes.sort(key=lambda entry:positions[entry['key']])
    return {'plan_hash':fresh['plan_hash'],'documents':outcomes,'counts':dict(Counter(e['disposition'] for e in outcomes)),
            'complete':all(e['disposition']!='rejected' for e in outcomes)}


def reject_batch(db,plan,reason):
    outcomes=[]
    with db.atomic():
        for entry in plan['documents']:
            audit(db,plan,entry,'rejected',reason)
            outcomes.append({'key':entry['key'],'disposition':'rejected','reason':reason})
    return {'plan_hash':plan['plan_hash'],'documents':outcomes,'complete':False,'counts':{'rejected':len(outcomes)}}
