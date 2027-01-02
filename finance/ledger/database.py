"""Authoritative ledger on Postgres (finance/ledger/pg.py, finance/ledger/schema.py). No ORM or private-file discovery."""
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import uuid
import zipfile

from . import currencies, pg
from .schema import BASELINE, BASELINE_VERSION, LATEST_VERSION, MIGRATIONS, SCHEMA_ONLY

from finance.household.inventory import item_category
from .storage import canonical, digest, private_directory
from finance.sorting import categories
from finance.sorting.transactions import money, EXCLUDED_KINDS

ENTITIES = {'transactions':'T', 'records':'R', 'items':'I', 'links':'L'}
# Only unknown fields go in extras. Known mutable facts remain ordinary SQL columns.
FIELDS = {
    'transactions': ('date','processed_date','description','amount','currency','kind','accepted_category','status','namespace','raw','provenance'),
    'records': ('date','amount','currency','merchant','reference','kind','status','purpose','source','items','superseded_by'),
    'items': ('name','description','quantity','category','record_id','record_ids'),
    'links': ('transaction_id','record_id','status','evidence'),
}
JSON_FIELDS = {'raw','source','evidence'}


def default_db():
    """FINANCE_DATABASE_URL (set in the finance-api container), or None when unconfigured."""
    return pg.default_url()


def cents(value):
    if isinstance(value,float): raise ValueError('Floating-point ledger money is not accepted')
    result = int(money(value) * 100)
    if not -(2**63) <= result < 2**63:
        raise ValueError('Money exceeds the signed 64-bit integer range')
    return result


def decimal_text(value):
    return format(Decimal(value) / 100, '.2f')


def valid_date(value, *, optional=False):
    if value is None and optional:
        return
    if not isinstance(value,str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError('Date must be ISO YYYY-MM-DD')


def safe_component(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*',value) or value in ('.','..'):
        raise ValueError('Archive/account names require safe letters, digits, dot, underscore or hyphen')
    return value


NOT_INITIALIZED = 'Database is not initialized'


class LedgerDB:
    """One connection to the ledger. `target` is a postgresql:// URL, None for FINANCE_DATABASE_URL,
    or (tests only, with FINANCE_TEST_DATABASE_URL) a path naming a throwaway database."""

    def __init__(self, target=None, *, create=True, upgrade=True):
        url = pg.resolve(target, create=create)
        self.path = str(target) if target is not None else 'default'
        self.url = url
        self.connection = pg.connect(url)
        self._categories = None
        version = self.schema_version()
        if version is None:
            if self.connection.execute("SELECT 1 FROM pg_tables WHERE schemaname='public' LIMIT 1").fetchone():
                self.close(); raise ValueError('Refusing to initialize an unrelated nonempty database')
            if not create:
                self.close(); raise ValueError(NOT_INITIALIZED)
            self.initialize()
        elif version > LATEST_VERSION:
            self.close(); raise ValueError('Database schema is newer than this tool')
        if upgrade:
            self.upgrade_schema()

    def schema_version(self):
        if not self.connection.execute("SELECT 1 FROM pg_tables WHERE schemaname='public' AND tablename='schema_migrations'").fetchone():
            return None
        return self.connection.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]

    def initialize(self, *, seed=True):
        """Create the baseline schema (version 13) in an empty database."""
        with self.atomic():
            self.connection.execute(BASELINE if seed else SCHEMA_ONLY)
            self.connection.execute('INSERT INTO schema_migrations VALUES(?,?)', (BASELINE_VERSION, datetime.now(timezone.utc).isoformat()))

    def upgrade_schema(self):
        """Apply numbered migrations after the baseline; returns True if anything changed."""
        changed = False
        for version, sql in MIGRATIONS:
            with self.atomic():
                self.connection.execute('LOCK TABLE schema_migrations IN EXCLUSIVE MODE')
                if self.connection.execute('SELECT 1 FROM schema_migrations WHERE version=?', (version,)).fetchone():
                    continue
                self.connection.execute(sql)
                self.connection.execute('INSERT INTO schema_migrations VALUES(?,?)', (version, datetime.now(timezone.utc).isoformat()))
                changed = True
        return changed

    def close(self):
        self.connection.close()

    @property
    def categories(self):
        if self._categories is None:
            self._categories = categories.load(self.connection)
        return self._categories

    def forget_categories(self):
        """The list was edited: read it again."""
        self._categories = None

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()

    @contextmanager
    def atomic(self):
        nested=self.connection.in_transaction
        name='s'+uuid.uuid4().hex
        self.connection.execute('SAVEPOINT '+name if nested else 'BEGIN')
        try:
            yield
            self.connection.execute('RELEASE '+name if nested else 'COMMIT')
        except BaseException:
            self.connection.execute('ROLLBACK TO '+name if nested else 'ROLLBACK')
            if nested:
                self.connection.execute('RELEASE '+name)
            raise

    def account(self, identifier):
        row=self.connection.execute('SELECT * FROM accounts WHERE id=?',(identifier,)).fetchone()
        if not row:
            raise ValueError('Unknown account: '+identifier)
        return dict(row)

    def add_account(self,identifier,institution,namespace,name=None,currency=None):
        safe_component(identifier); safe_component(institution)
        if not isinstance(namespace,str) or not namespace.strip():
            raise ValueError('Account namespace required')
        values=(identifier,institution,name or identifier,namespace)
        if currency is not None and currency not in currencies.MONEY:
            raise ValueError('Unsupported currency')
        with self.atomic():
            old=self.connection.execute('SELECT * FROM accounts WHERE id=?',(identifier,)).fetchone()
            if old and (tuple(old)[:4] != values or currency not in (None,old['currency'])):
                raise ValueError('Account already exists with different settings')
            self.connection.execute('INSERT INTO accounts(id,institution,name,namespace,currency) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING',
                                    (*values,currency or currencies.household(self.connection)))
            # A new account belongs to the first person until reassigned.
            self.connection.execute("INSERT INTO account_owners(account_id,person_id,share_bp) "
                                    "SELECT ?,'P0001',10000 WHERE NOT EXISTS (SELECT 1 FROM account_owners WHERE account_id=?) ON CONFLICT DO NOTHING",
                                    (identifier,identifier))
        return self.account(identifier)

    def lookup(self,entity,original,account=None):
        scope=account if entity=='transactions' else ''
        row=self.connection.execute('SELECT public_id FROM aliases WHERE entity=? AND scope=? AND original_id=?',
                                    (entity,scope,original)).fetchone()
        return row[0] if row else None

    def alias(self,entity,original,public,account=None):
        scope=account if entity=='transactions' else ''
        old=self.lookup(entity,original,account)
        if old and old!=public:
            raise ValueError('Conflicting original identity')
        self.connection.execute('INSERT INTO aliases VALUES(?,?,?,?) ON CONFLICT DO NOTHING',(entity,scope,original,public))

    def allocate(self,entity,original,account=None,public=None):
        old=self.lookup(entity,original,account)
        if old:
            if public and old!=public:
                raise ValueError('Conflicting public identity')
            return old
        prefix=ENTITIES[entity]
        if public is None:
            number=self.connection.execute('SELECT COALESCE(MAX(CAST(substr(id,2) AS INTEGER)),0)+1 FROM entity_ids WHERE entity=?',(entity,)).fetchone()[0]
            public=f'{prefix}{number:04d}'
        if not re.fullmatch(prefix+r'\d{4,}',public) or int(public[1:])<1:
            raise ValueError('Invalid persisted public ID')
        self.connection.execute('INSERT INTO entity_ids VALUES(?,?)',(public,entity))
        self.alias(entity,original,public,account)
        return public

    def validate(self,entity,row):
        if not isinstance(row,dict) or not isinstance(row.get('id'),str) or not row['id']:
            raise ValueError('Entity requires a nonempty ID')
        if entity in ('transactions','records'):
            valid_date(row.get('date'),optional=entity=='records')
            if row.get('processed_date') is not None:
                valid_date(row['processed_date'])
            if row.get('amount') is not None:
                cents(row['amount'])
            if row.get('currency') is not None and not re.fullmatch('[A-Z]{3}',row['currency']):
                raise ValueError('Currency must be a three-letter ISO code')
            if not isinstance(row.get('kind'),str) or not row['kind']:
                raise ValueError('Entity kind required')
        if entity=='transactions':
            if row.get('amount') is None or not row.get('currency') or not isinstance(row.get('description'),str) or not isinstance(row.get('raw'),dict):
                raise ValueError('Transactions require money, currency, description and raw row')
            if not isinstance(row.get('provenance',[]),list) or any(not isinstance(p,dict) for p in row.get('provenance',[])):
                raise ValueError('Provenance must be a list of evidence objects')
            self.categories.resolve(row.get('accepted_category'))
        if entity=='items':
            item_category(row.get('category',''),allow_legacy=True)
            if type(row.get('quantity')) is not int or row['quantity']<=0 or not isinstance(row.get('name'),str) or not row['name']:
                raise ValueError('Items require name and positive integer quantity')
        if entity in ('transactions','records') and row.get('amount') is not None and not isinstance(row['amount'],str):
            raise ValueError('Money must be an exact decimal string')
        canonical(row)  # JSON serialization must succeed before writing.

    def insert(self,entity,row,*,account=None,reviewed=False,public=None):
        with self.atomic():
            return self._insert(entity,row,account=account,reviewed=reviewed,public=public)

    def _insert(self,entity,row,*,account=None,reviewed=False,public=None):
        self.validate(entity,row)
        identifier=self.allocate(entity,row['id'],account,public)
        previous=self.connection.execute(f'SELECT input_hash FROM {entity} WHERE id=?',(identifier,)).fetchone()
        if previous:
            if previous[0]!=digest(row): raise ValueError('Changed entity input; use explicit corrections')
            return identifier
        data={'id':identifier,'position':self.connection.execute(f'SELECT COALESCE(MAX(position),-1)+1 FROM {entity}').fetchone()[0],
              'present_json':canonical(list(row)), 'extra_json':canonical({k:v for k,v in row.items() if k not in ('id',*FIELDS[entity])}),
              'input_hash':digest(row),'reviewed':int(reviewed)}
        if entity=='transactions':
            self.account(account); data['account_id']=account
        for field in FIELDS[entity]:
            if field in ('provenance','record_ids','items'):
                continue
            value=row.get(field)
            if field=='amount':
                data['amount_minor']=cents(value) if value is not None else None
                data['amount_text']=value
            elif field in JSON_FIELDS:
                data[field+'_json']=canonical(value) if value is not None else None
            else:
                data[field]=self.categories.resolve(value) if field=='accepted_category' else value
        if entity=='transactions':
            data['raw_json']=canonical(row['raw'])
        columns=list(data)
        self.connection.execute(f"INSERT INTO {entity} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",list(data.values()))
        if entity=='transactions':
            for ordinal,p in enumerate(row.get('provenance',[])):
                self.connection.execute('INSERT INTO transaction_provenance VALUES(?,?,?,?,?,?,?)',
                    (identifier,ordinal,p.get('source_sha256'),p.get('row'),p.get('occurrence'),p.get('row_hash'),canonical(p)))
        if entity=='records':
            for ordinal,item in enumerate(row.get('items',[])):
                self.connection.execute('INSERT INTO record_inventory VALUES(?,?,?)',(identifier,ordinal,canonical(item)))
        if entity=='items':
            for ordinal,record in enumerate(row.get('record_ids',[])):
                self.connection.execute('INSERT INTO item_records VALUES(?,?,?)',(identifier,ordinal,record))
        return identifier

    def rows(self,entity):
        if entity not in ENTITIES:
            raise ValueError('Unknown entity')
        result=[]
        # Child lists in one query each (not one query per row).
        children={'transactions':('provenance','SELECT transaction_id,payload_json FROM transaction_provenance ORDER BY transaction_id,ordinal',json.loads),
                  'records':('items','SELECT record_id,payload_json FROM record_inventory ORDER BY record_id,ordinal',json.loads),
                  'items':('record_ids','SELECT item_id,record_id FROM item_records ORDER BY item_id,ordinal',lambda v:v)}.get(entity)
        nested={}
        if children:
            for parent,value in self.connection.execute(children[1]):
                nested.setdefault(parent,[]).append(children[2](value))
        for stored in self.connection.execute(f'SELECT * FROM {entity} ORDER BY position,id'):
            row=json.loads(stored['extra_json']); present=json.loads(stored['present_json'])
            row['id']=stored['id']
            if entity=='transactions': row['account_id']=stored['account_id']
            for field in FIELDS[entity]:
                if field not in present:
                    continue
                if field=='amount':
                    minor=stored['amount_minor']; text=stored['amount_text']
                    value=None if minor is None else text if text is not None and cents(text)==minor else decimal_text(minor)
                elif field in JSON_FIELDS:
                    value=json.loads(stored[field+'_json']) if stored[field+'_json'] is not None else None
                elif children and field==children[0]:
                    value=nested.get(row['id'],[])
                else:
                    value=stored[field]
                row[field]=value
            result.append(row)
        return result

    def monthly(self):
        groups={}; names=self.categories.names
        for r in self.connection.execute('SELECT month,currency,kind,accepted_category,COUNT(*) AS n,SUM(amount_minor) AS total FROM monthly_transactions GROUP BY month,currency,kind,accepted_category ORDER BY month,currency'):
            entry=groups.setdefault((r['month'],r['currency']),{'month':r['month'],'currency':r['currency'],'row_count':0,
                'categories':dict.fromkeys(names,0),'unclassified':0,'settlement':0,'spending':0,'signed_source_total':0,'excluded_kinds':{}})
            entry['row_count']+=r['n']; entry['signed_source_total']+=r['total']
            if r['kind']=='card_settlement': entry['settlement']+=r['total']
            elif r['kind'] in EXCLUDED_KINDS:
                entry['excluded_kinds'][r['kind']]=entry['excluded_kinds'].get(r['kind'],0)+r['total']
            elif r['accepted_category'] in self.categories: entry['categories'][self.categories.name(r['accepted_category'])]+=r['total']
            else: entry['unclassified']+=r['total']
        result=[]
        for key,entry in groups.items():
            entry['spending']=sum(entry['categories'].values())+entry['unclassified']
            entry['categories']={k:decimal_text(v) for k,v in entry['categories'].items()}
            for field in ('unclassified','settlement','spending','signed_source_total'):
                entry[field]=decimal_text(entry[field])
            excluded=entry['excluded_kinds']
            if excluded:
                entry['excluded_total']=decimal_text(sum(excluded.values()))
                entry['excluded_kinds']={k:decimal_text(v) for k,v in sorted(excluded.items())}
            else: entry.pop('excluded_kinds')
            extras=self.connection.execute('SELECT extra_json FROM monthly_extras WHERE month=? AND currency=?',key).fetchone()
            if extras:
                entry.update(json.loads(extras[0]))
            result.append(entry)
        return result

    def ledger(self):
        with self.atomic():
            return self._ledger()

    def _ledger(self):
        result={r['key']:json.loads(r['value_json']) for r in self.connection.execute("SELECT * FROM ledger_meta")}
        result.update({entity:self.rows(entity) for entity in ENTITIES})
        for row in result['transactions']:  # names, so the file can be read without this ledger
            if row.get('accepted_category'): row['accepted_category']=self.categories.name(row['accepted_category'])
        result['monthly']=self.monthly()
        if self.schema_version()>=2:
            events=[dict(r) for r in self.connection.execute('SELECT * FROM asset_events ORDER BY id')]
            if events:result['asset_events']=events
            balances=[dict(r) for r in self.connection.execute('SELECT * FROM asset_balances ORDER BY source_id,symbol')]
            if balances:result['asset_balances']=balances
        # Account/scoped metadata is explicit; never select an arbitrary flattened alias.
        account_extras={r['id']:r for r in result.get('accounts',[])}
        result['accounts']=[dict(account_extras.get(r['id'],{}),**dict(r))
                            for r in self.connection.execute('SELECT * FROM accounts ORDER BY id')]
        alias_extras={(r['entity'],r['scope'],r['original_id']):r for r in result.get('scoped_aliases',[])}
        aliases=[dict(alias_extras.get((r['entity'],r['scope'],r['original_id']),{}),**dict(r))
                 for r in self.connection.execute('SELECT * FROM aliases ORDER BY entity,scope,original_id')]
        result['scoped_aliases']=aliases
        maps=result.setdefault('id_map',{})
        for entity in ENTITIES:
            flat=maps.setdefault(entity,{})
            grouped={}
            for row in aliases:
                if row['entity']==entity:
                    grouped.setdefault(row['original_id'],set()).add(row['public_id'])
            for original,publics in grouped.items():
                if len(publics)==1: flat[original]=next(iter(publics))
                else: flat.pop(original,None)
        if self.connection.execute("SELECT 1 FROM ledger_settings WHERE key='review_queue_present'").fetchone():
            result['review_queue']=[json.loads(r[0]) for r in self.connection.execute('SELECT payload_json FROM review_queue ORDER BY ordinal')]
        return result

    def migrate(self,ledger,*,account,migration_key='reviewed-ledger',sha256=None):
        """Insert reviewed structured JSON without parsing evidence; repeat payloads are no-ops."""
        if not isinstance(ledger,dict): raise ValueError('Reviewed ledger must be an object')
        json.dumps(ledger,allow_nan=False)
        for key,required in (('accounts',('id','institution','name','namespace')),
                             ('scoped_aliases',('entity','scope','original_id','public_id'))):
            entries=ledger.get(key,[])
            if not isinstance(entries,list) or any(not isinstance(r,dict) or
                    any(not isinstance(r.get(field),str) for field in required) for r in entries):
                raise ValueError('Invalid reserved interchange metadata: '+key)
            identities=[r['id'] if key=='accounts' else (r['entity'],r['scope'],r['original_id']) for r in entries]
            if len(set(identities))!=len(identities):
                raise ValueError('Duplicate reserved interchange metadata: '+key)
        sha256=sha256 or digest(ledger)
        identity='migration:'+migration_key
        with self.atomic():
            old=self.connection.execute('SELECT sha256,account_id FROM imports WHERE identity=?',(identity,)).fetchone()
            if old:
                if old[0]!=sha256 or old[1]!=account: raise ValueError('Changed migration payload; reviewed data was not overwritten')
                return False
            # Explicit account metadata supports one combined DB interchange, not merging
            # independently numbered JSON masters. Legacy rows use the supplied account.
            for metadata in ledger.get('accounts',[]):
                self.add_account(metadata['id'],metadata['institution'],metadata['namespace'],metadata['name'])
            self.account(account)
            scopes={}
            for row in ledger.get('transactions',[]):
                target=row.get('account_id',account); self.account(target)
                if row.get('namespace'): scopes.setdefault(target,set()).add(row['namespace'])
            if any(len(namespaces)>1 for namespaces in scopes.values()):
                raise ValueError('One-account JSON migration requires a single statement namespace per account')
            for entity in ENTITIES:
                rows=ledger.get(entity,[])
                if not isinstance(rows,list) or len({r['id'] for r in rows})!=len(rows):
                    raise ValueError('Entity collections require unique IDs')
                for row in rows:
                    target=row.get('account_id',account) if entity=='transactions' else None
                    self.insert(entity,row,account=target,reviewed=True,public=row['id'])
            def scope_for(entity,public):
                if entity not in ENTITIES: raise ValueError('Unknown alias entity')
                stored=self.connection.execute(f'SELECT * FROM {entity} WHERE id=?',(public,)).fetchone()
                if not stored: raise ValueError('Original-ID map references a missing entity')
                return stored['account_id'] if entity=='transactions' else ''
            for entity,mapping in ledger.get('id_map',{}).items():
                if entity not in ENTITIES: continue
                for original,public in mapping.items():
                    self.alias(entity,original,public,scope_for(entity,public))
            supplied=set()
            for alias in ledger.get('scoped_aliases',[]):
                entity=alias['entity']; public=alias['public_id']; scope=scope_for(entity,public)
                if alias['scope']!=scope: raise ValueError('Alias/account mismatch')
                self.alias(entity,alias['original_id'],public,scope)
                supplied.add((entity,scope,alias['original_id']))
            # Discard only synthetic public-as-original aliases introduced by adoption.
            for entity in ENTITIES:
                for row in ledger.get(entity,[]):
                    scope=scope_for(entity,row['id'])
                    if row['id'] not in ledger.get('id_map',{}).get(entity,{}) and (entity,scope,row['id']) not in supplied:
                        self.connection.execute('DELETE FROM aliases WHERE entity=? AND scope=? AND original_id=?',
                                                (entity,scope,row['id']))
            for ordinal,entry in enumerate(ledger.get('review_queue',[])):
                record=entry.get('record_id') if isinstance(entry,dict) else entry if isinstance(entry,str) and re.fullmatch(r'R\d{4,}',entry) else None
                self.connection.execute('INSERT INTO review_queue VALUES(?,?,?)',(ordinal,record,canonical(entry)))
            for key,value in ledger.items():
                if key not in (*ENTITIES,'monthly','review_queue'):
                    self.connection.execute('INSERT INTO ledger_meta VALUES(?,?)',(key,canonical(value)))
            if 'review_queue' in ledger:
                self.connection.execute("INSERT INTO ledger_settings VALUES('review_queue_present','true')")
            # Preserve nonstandard month-level extras without treating stored totals as authoritative.
            calculated={(r['month'],r['currency']):r for r in self.monthly()}
            if 'monthly' in ledger:
                supplied=ledger['monthly']
                if not isinstance(supplied,list) or len({(r['month'],r['currency']) for r in supplied})!=len(supplied) or {(r['month'],r['currency']) for r in supplied}!=set(calculated):
                    raise ValueError('Legacy monthly groups differ from SQL')
            for row in ledger.get('monthly',[]):
                control=calculated.get((row['month'],row['currency']))
                if control is None or any(key in row and row[key]!=value for key,value in control.items()):
                    raise ValueError('Legacy monthly controls differ from SQL; reconcile before migration')
                extra={k:v for k,v in row.items() if k not in control}
                if extra:
                    self.connection.execute('INSERT INTO monthly_extras VALUES(?,?,?)',(row['month'],row['currency'],canonical(extra)))
            for entity in ENTITIES:
                for row in ledger.get(entity,[]):
                    if row.get('manual_override') or row.get('record_override_ids'):
                        self.connection.execute('INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,?,?,?,?,?,?)',
                            (row['id'],'legacy_review','null',canonical(row.get('manual_override') or row['record_override_ids']),
                             'Preserved reviewed JSON enrichment','migration',datetime.now(timezone.utc).isoformat()))
            self.connection.execute('INSERT INTO imports(identity,sha256,kind,account_id,metadata_json) VALUES(?,?,?,?,?)',
                                    (identity,sha256,'migration',account,canonical({'counts':{e:len(ledger.get(e,[])) for e in ENTITIES}})))
        return True

    def correct(self,entity,identifier,field,value,reason):
        if entity not in ENTITIES or field not in FIELDS[entity] or field in ('raw','source','provenance','items','record_ids','namespace'):
            raise ValueError('Unsupported correction field; raw/source provenance is immutable')
        if not isinstance(reason,str) or not reason.strip(): raise ValueError('Correction reason required')
        with self.atomic():
            row=next((r for r in self.rows(entity) if r['id']==identifier),None)
            if row is None: raise ValueError('Unknown correction ID')
            if entity=='items' and field=='category': item_category(value)
            if entity=='transactions' and field=='accepted_category': value=self.categories.resolve(value)
            old=row.get(field); row[field]=value; self.validate(entity,row)
            if field=='amount':
                self.connection.execute(f'UPDATE {entity} SET amount_minor=?,amount_text=? WHERE id=?',(cents(value) if value is not None else None,value,identifier))
            else:
                column=field+'_json' if field in JSON_FIELDS else field
                self.connection.execute(f'UPDATE {entity} SET {column}=? WHERE id=?',(canonical(value) if field in JSON_FIELDS else value,identifier))
            present=json.loads(self.connection.execute(f'SELECT present_json FROM {entity} WHERE id=?',(identifier,)).fetchone()[0])
            if field not in present: present.append(field)
            self.connection.execute(f'UPDATE {entity} SET present_json=?,reviewed=1 WHERE id=?',(canonical(present),identifier))
            if entity=='transactions' and field=='accepted_category':
                self.connection.execute("UPDATE transactions SET status=? WHERE id=?",('classified' if value else 'needs_review',identifier))
            if entity=='transactions': self.monthly()
            self.connection.execute('INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,?,?,?,?,?,?)',
                (identifier,field,canonical(old),canonical(value),reason,'human',datetime.now(timezone.utc).isoformat()))

    def status(self):
        broken = [tuple(r) for r in self.connection.execute(
            "SELECT conrelid::regclass::text, conname FROM pg_constraint WHERE connamespace='public'::regnamespace AND NOT convalidated")]
        return {'schema_version':self.schema_version(),
                'counts':{e:self.connection.execute(f'SELECT COUNT(*) FROM {e}').fetchone()[0] for e in (*ENTITIES,'accounts','sources','imports','corrections')},
                # Postgres enforces constraints on every write; these stay for callers that check them.
                'integrity_check':['ok'],
                'foreign_key_check':broken}

    def fingerprint(self):
        """A digest of every table's rows: equal fingerprints mean nothing was written."""
        parts = []
        for table in self._tables():
            row = self.connection.execute(f"SELECT COUNT(*), md5(COALESCE(string_agg(t::text, '|' ORDER BY t::text), '')) FROM {table} t").fetchone()
            parts.append(f'{table}:{row[0]}:{row[1]}')
        return hashlib.sha256('\n'.join(parts).encode()).hexdigest()

    def backup(self,directory):
        """A logical backup: one zip with a manifest and every table as JSON lines (restore with restore_backup)."""
        if self.connection.in_transaction: raise ValueError('Backup must run outside a write transaction')
        if directory is None: raise ValueError('Backups need a directory (FINANCE_BACKUP_DIR)')
        root=private_directory(Path(directory))
        target=root/('ledger-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:8]+'.zip')
        # Under a temporary name until it is complete and checked: a killed backup never looks like a finished one.
        partial=target.with_name(target.name+PARTIAL)
        fd=os.open(partial,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
        try:
            with self.atomic():
                self.connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                version=self.schema_version()
                write_backup(partial, version, {t: self._table_rows(t) for t in self._tables()})
            _sync(partial)
            if verify_backup(partial)['schema_version'] != version:
                raise ValueError('Backup verification failed')
            os.rename(partial,target)
            _sync(root)
        except BaseException:
            partial.unlink(missing_ok=True); raise
        return target

    def _tables(self):
        """The ledger tables this schema version has: the backup before an upgrade runs on the older one."""
        have = {r[0] for r in self.connection.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")}
        return [t for t in backup_tables() if t in have]

    def _table_rows(self, table):
        cursor = self.connection.execute(f'SELECT * FROM {table} ORDER BY 1')
        return [c.name for c in cursor.description], cursor.fetchall()


PARTIAL = '.partial'


def _sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def backup_tables():
    """Every ledger table in creation (foreign-key) order."""
    return re.findall(r'CREATE TABLE (\w+)\(', ''.join([BASELINE, *(sql for _, sql in MIGRATIONS)]))


def baseline_tables():
    """The tables a SQLite ledger had at the move to Postgres (finance/cutover.py)."""
    return re.findall(r'CREATE TABLE (\w+)\(', BASELINE)


def write_backup(target, schema_version, tables):
    """tables: {name: (columns, rows)}. Values must be JSON-safe (int, str, None)."""
    manifest = {'format': 'finance-ledger-backup', 'version': 1, 'schema_version': schema_version, 'tables': {}}
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for table, (columns, rows) in tables.items():
            lines = '\n'.join(json.dumps(list(r), ensure_ascii=False, separators=(',', ':')) for r in rows)
            data = (json.dumps(columns) + '\n' + lines).encode()
            archive.writestr(f'{table}.jsonl', data)
            manifest['tables'][table] = {'rows': len(rows), 'sha256': hashlib.sha256(data).hexdigest()}
        archive.writestr('manifest.json', json.dumps(manifest, indent=2, sort_keys=True))
    return manifest


def verify_backup(path):
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        if manifest.get('format') != 'finance-ledger-backup':
            raise ValueError('Not a ledger backup')
        for table, info in manifest['tables'].items():
            if hashlib.sha256(archive.read(f'{table}.jsonl')).hexdigest() != info['sha256']:
                raise ValueError(f'Backup table {table} is damaged')
    return manifest


def _restore_order(connection):
    """Every table after the ones it refers to. Creation order isn't enough: a later migration can add a
    reference to an older table (groups.person_id), and those are checked as each table is loaded."""
    needs = {t: set() for t in backup_tables()}
    for table, other in connection.execute("SELECT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint "
                                           "WHERE contype='f' AND NOT condeferrable AND connamespace='public'::regnamespace"):
        if table != other and table in needs and other in needs:
            needs[table].add(other)
    ordered = []
    while needs:
        ready = [t for t in needs if not needs[t] - set(ordered)]
        if not ready:
            raise ValueError(f'Tables refer to each other in a circle: {", ".join(sorted(needs))}')
        ordered.extend(ready)
        for table in ready:
            del needs[table]
    return ordered


def restore_backup(path, target=None, *, actor='restore'):
    """Load a backup into an empty database, then check every table's row count."""
    manifest = verify_backup(path)
    if manifest['schema_version'] != BASELINE_VERSION and manifest['schema_version'] not in dict(MIGRATIONS):
        raise ValueError('Backup schema version is unknown to this tool')
    url = pg.resolve(target, create=True, empty=True)
    connection = pg.connect(url)
    try:
        if connection.execute("SELECT 1 FROM pg_tables WHERE schemaname='public' LIMIT 1").fetchone():
            raise ValueError('Restore needs an empty database')
        connection.execute('BEGIN')
        connection.execute(SCHEMA_ONLY)
        for version, sql in MIGRATIONS:
            if version <= manifest['schema_version']:
                connection.execute(sql)
        # Migrations start some tables with rows (categories); the backup brings its own.
        connection.execute(f"TRUNCATE {','.join(manifest['tables'])}")
        connection.execute('SET CONSTRAINTS ALL DEFERRED')
        with zipfile.ZipFile(path) as archive:
            for table in [t for t in _restore_order(connection) if t in manifest['tables']]:
                lines = archive.read(f'{table}.jsonl').decode().split('\n')
                columns = json.loads(lines[0])
                rows = [json.loads(line) for line in lines[1:] if line]
                if rows:
                    with connection.raw.cursor().copy(f'COPY {table} ({",".join(columns)}) FROM STDIN') as copy:
                        for row in rows:
                            copy.write_row(row)
        for table, info in manifest['tables'].items():
            have = connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            if have != info['rows']:
                raise ValueError(f'{table}: restored {have} rows, backup has {info["rows"]}')
        # Someone signed out since the backup must not be signed in again, and a used link must not work again.
        for table in ('login_sessions', 'login_links'):
            if table in manifest['tables']:
                connection.execute(f'DELETE FROM {table}')
        connection.execute('COMMIT')
    except BaseException:
        connection.rollback(); raise
    finally:
        connection.close()
    return {'schema_version': manifest['schema_version'], 'tables': {t: i['rows'] for t, i in manifest['tables'].items()}}
