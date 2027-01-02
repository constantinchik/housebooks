"""Thin deterministic DB workflows around the existing CSV/parser/classifier functions."""
import hashlib
import json

from finance.mail.linking import link_records
from .sources import registered_source_path
from .storage import canonical, digest
from finance.sorting.transactions import REQUIRED, import_csv


def source_row(db,source_id,account):
    row=db.connection.execute('SELECT * FROM sources WHERE id=?',(source_id,)).fetchone()
    if not row or row['account_id']!=account: raise ValueError('Source/account mismatch')
    return dict(row)


def statement_rows(db,source_id,account,*,date_format='%m/%d/%Y',currency=None):
    source=source_row(db,source_id,account)
    if source['kind']!='Statements': raise ValueError('Not a statement source')
    if hashlib.sha256(registered_source_path(db,source).read_bytes()).hexdigest()!=source['sha256']:
        raise ValueError('Archived statement bytes changed')
    rows=import_csv(registered_source_path(db,source),namespace=db.account(account)['namespace'],date_format=date_format,currency=currency or db.account(account)['currency'])
    if any(p['source_sha256']!=source['sha256'] for row in rows for p in row['provenance']):
        raise ValueError('Archived statement bytes changed')
    return source,rows


def attach_statement(db,source_id,*,account,date_format='%m/%d/%Y',currency=None):
    """Bind already-imported reviewed rows to their original CSV; never insert transactions."""
    source,rows=statement_rows(db,source_id,account,date_format=date_format,currency=currency)
    existing=[r for r in db.rows('transactions') if db.connection.execute('SELECT account_id FROM transactions WHERE id=?',(r['id'],)).fetchone()[0]==account]
    by_id={r['id']:r for r in existing}
    matches=[]; used=set()
    for row in rows:
        public=db.lookup('transactions',row['id'],account)
        fingerprint=digest({key:row['raw'][key] for key in REQUIRED})
        occurrence=row['provenance'][0]['occurrence']
        if public:
            candidates=[by_id[public]]
        else:
            candidates=[r for r in existing if all(r.get('raw',{}).get(k)==row['raw'][k] for k in REQUIRED)
                        and any(p.get('occurrence')==occurrence for p in r.get('provenance',[]))]
        # Compare immutable raw rows; current reviewed date/merchant/amount may intentionally differ.
        candidates=[r for r in candidates if all(r['raw'].get(k)==row['raw'][k] for k in REQUIRED)]
        if len(candidates)!=1 or candidates[0]['id'] in used:
            raise ValueError('Statement attachment is incomplete or ambiguous; no rows were attached')
        identifier=candidates[0]['id']; used.add(identifier)
        matches.append((identifier,row))
    with db.atomic():
        for identifier,row in matches:
            p=row['provenance'][0]
            old=db.connection.execute('SELECT transaction_id,row_hash,occurrence FROM transaction_sources WHERE source_id=? AND row_number=?',(source_id,p['row'])).fetchone()
            if old and tuple(old)!=(identifier,p['row_hash'],p['occurrence']):
                raise ValueError('Conflicting statement provenance')
            db.connection.execute('INSERT INTO transaction_sources VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING',(identifier,source_id,p['row'],p['row_hash'],p['occurrence']))
            db.alias('transactions',row['id'],identifier,account)
        receipt(db,'attach:'+str(source_id),source,account,'statement_attachment',{'rows':len(matches)})
    return len(matches)


def receipt(db,identity,source,account,kind,metadata):
    old=db.connection.execute('SELECT sha256 FROM imports WHERE identity=?',(identity,)).fetchone()
    if old and old[0]!=source['sha256']: raise ValueError('Changed imported payload')
    db.connection.execute('INSERT INTO imports(identity,sha256,kind,account_id,source_id,metadata_json) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING',
                          (identity,source['sha256'],kind,account,source['id'],canonical(metadata)))


def _links_within_each_person(db):
    """A receipt matches only charges on its owner's accounts (joint ones included): a link shows the receipt
    to everyone who can see the charge, so matching across people would leak it."""
    from finance.household.owners import OWNER, record_owners
    owner_of=record_owners(db)
    records={}
    for record in db.rows('records'):
        records.setdefault(owner_of.get(record['id'],OWNER),[]).append(record)
    accounts={}
    for account,person in db.connection.execute('SELECT account_id,person_id FROM account_owners'):
        accounts.setdefault(person,set()).add(account)
    transactions=db.rows('transactions')
    return [link for person,own in sorted(records.items())
            for link in link_records([t for t in transactions if t['account_id'] in accounts.get(person,())],own)]


def propose_links(db, *, trip_counts=None):
    """Reconcile automatic relationships to the full linker result; retain public IDs."""
    inserted=0
    with db.atomic():
        expected={(r['transaction_id'],r['record_id']):r for r in _links_within_each_person(db)}
        existing=db.rows('links')
        seen=set()
        reviewed={r[0] for r in db.connection.execute('SELECT id FROM links WHERE reviewed=1')}
        for link in existing:
            pair=(link['transaction_id'],link['record_id']); seen.add(pair)
            current=expected.get(pair)
            if link['id'] in reviewed:
                continue
            if current is None:
                current={'status':'review_no_longer_candidate',
                         'evidence':{'candidate':False,'reason':'No current deterministic candidate'}}
            if link.get('status')==current['status'] and link.get('evidence')==current['evidence']:
                continue
            present=json.loads(db.connection.execute('SELECT present_json FROM links WHERE id=?',(link['id'],)).fetchone()[0])
            present=list(dict.fromkeys(present+['status','evidence']))
            db.connection.execute('UPDATE links SET status=?,evidence_json=?,present_json=? WHERE id=? AND reviewed=0',
                                 (current['status'],canonical(current['evidence']),canonical(present),link['id']))
        for pair,link in expected.items():
            if pair in seen: continue
            db.insert('links',link); inserted+=1
        from finance.mail.purchase_import import add_reconciled_travel_members
        added = add_reconciled_travel_members(db)
        if trip_counts is not None:
            trip_counts["trip_transactions_added"] = added
    return inserted
