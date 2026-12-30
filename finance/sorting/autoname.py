"""Short readable names for merchants, made once per merchant and kept (docs/household.md).

People, handles, crypto trades and Shakepay's own transfers are named here by fixed rules, so people's names never
leave this server. Everything else goes to the small AI model, for people with AI parsing on. A name a person gave
always wins (finance/sorting/names.py), and the statement text is never edited. Without a name, the statement text shows.

Sources: rule (fixed rules below), ai, checked (corrected by hand; never made again).
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import re
import time
import unicodedata

from finance.household import admin
from finance.services import ai
from .merchants import merchant_key

BATCH = 40
MAX = 40
ETRANSFER = re.compile(r'^(?:interac\s+)?e-?transfer\b', re.I)
HANDLE = re.compile(r'^(?:@\S+|\S+@\S+\.\w+)$')
TRADE = re.compile(r'^(bought|sold)\s+[\d.,]+\s+([A-Z]{2,6})\s+@', re.I)
SHAKEPAY = re.compile(r'^transfer from shakepay\b', re.I)
COINS = {'BTC': 'Bitcoin', 'ETH': 'Ethereum'}
GENERIC = set('a account accounts and at between bill card cash credit for from in insurance of on payment purchase restaurant street the ticket tickets to transfer transit trip fare'.split())
KINDS = {'spending': 'purchase or fee', 'income': 'money received', 'internal_transfer': "moving money between the person's own accounts", 'card_settlement': 'paying a credit card'}
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['merchants'], 'properties': {'merchants': {'type': 'array', 'items': {
    'type': 'object', 'additionalProperties': False, 'required': ['id', 'name', 'sure'],
    'properties': {'id': {'type': 'integer'}, 'name': {'type': 'string'}, 'sure': {'type': 'boolean'}}}}}}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _title(text):
    """Capitals for a name printed in one case; mixed case is kept as written."""
    if text != text.upper() and text != text.lower():
        return text
    return re.sub(r"[^\W\d_]+(?:['’][^\W\d_]+)?", lambda m: m.group()[0].upper() + m.group()[1:].lower(), text)


def local_name(text):
    """A name by fixed rules, or None when the AI should make it. These never leave the server."""
    text = ' '.join(text.split())
    if ETRANSFER.match(text):
        rest = ETRANSFER.sub('', text).strip(' -')
        sent = re.match(r'sent\s+', rest, re.I)
        rest = re.sub(r'^(?:sent|received|from|to|autodeposit)\b[\s:\-]*', '', rest, flags=re.I)
        rest = re.sub(r'^\d{6,}\s*', '', rest)
        rest = re.sub(r'\s+(?:[0-9a-f]{16,}|\d{6,})$', '', rest, flags=re.I)
        if sent and sent.group().startswith('sent'):  # RBC ("e-Transfer sent Pat …") ends these with a six-character reference
            rest = re.sub(r'\s+[A-Z0-9]{6}$', '', rest)
        return _title(rest)[:MAX].strip() or 'e-Transfer'
    if HANDLE.match(text):
        return text[:MAX]
    trade = TRADE.match(text)
    if trade:
        coin = trade[2].upper()
        return f'{COINS.get(coin, coin)} {"purchase" if trade[1].lower() == "bought" else "sale"}'
    if SHAKEPAY.match(text):
        return 'Shakepay card refund transfer' if 'refunded' in text.lower() else 'Shakepay card transfer' if 'card purchase' in text.lower() else 'Shakepay transfer'
    return None


# --- checking what the AI answered ------------------------------------------------------

def _fold(text):
    plain = unicodedata.normalize('NFKD', text.casefold().replace('ł', 'l').replace('ø', 'o'))
    return ''.join(c for c in plain if c.isalnum())


def _skeleton(text):
    return re.sub('[aeiouy]', '', _fold(text))


def grounded(name, texts, sure=True):
    """The name can be seen in the statement text (AMZN counts for Amazon), so an answer that slipped to another line,
    or was made up, is refused. One word is enough for a business the AI knows; when unsure, every word
    has to be there, except plain ones like "payment"."""
    seen, bones = _fold(' '.join(texts)), _skeleton(' '.join(texts))
    words = [w for w in re.split(r'[\s\-/]+', name) if _fold(w)]
    own = [w for w in words if w.casefold() not in GENERIC]
    sure, words = sure or not own, own or words
    found = [(plain in seen if len(plain) < 4 else plain[:4] in seen) or len(bare) >= 3 and bare[:3] in bones
             for plain, bare in ((_fold(w), _skeleton(w)) for w in words)]
    return any(found) if sure else bool(found) and all(found)


def clean(name, texts, sure=True):
    """The AI's name made fit to show, or None when it can't be used."""
    name = ' '.join(str(name).split()).strip(' "“”*')
    if ' ' in name and name == name.upper() and re.search(r'[^\W\d_]{5}', name):
        name = _title(name)
    if not name or len(name) > MAX or not re.search(r'\w', name) or re.search(r'https?:|[<>{}\x00-\x1f]', name) or not grounded(name, texts, sure):
        return None
    return name


def propose(merchants, *, ask):
    """{key: (name or None, sure)} for [{key, texts, kind}]. What can't be used is asked once more, then left as None."""
    result, open_ = {}, list(merchants)
    for _ in range(2):
        if not open_:
            break
        lines = [{'id': i, 'text': ai.mask(m['texts'][0]), **({'also': [ai.mask(t) for t in m['texts'][1:]]} if m['texts'][1:] else {}),
                  'type': KINDS.get(m['kind'], 'other')} for i, m in enumerate(open_)]
        answer = ask(ai.instructions('statement_names') + ai.fence('MERCHANTS', '\n'.join(json.dumps(line, ensure_ascii=False) for line in lines)), SCHEMA)
        for a in answer['merchants']:
            if 0 <= a['id'] < len(open_):
                m = open_[a['id']]
                name = clean(a['name'], m['texts'], bool(a['sure']))
                if name:
                    result[m['key']] = (name, bool(a['sure']))
        open_ = [m for m in open_ if m['key'] not in result]
    return {**result, **{m['key']: (None, False) for m in open_}}


# --- what still needs a name ------------------------------------------------------------

def _texts(counts):
    """The most common wording, then up to two that differ in more than numbers."""
    shown, seen = [], set()
    for text, _ in sorted(counts.items(), key=lambda c: (-c[1], c[0])):
        words = re.sub(r'\S*\d\S*', '', text).casefold().split()
        if tuple(words) not in seen and len(shown) < 3:
            seen.add(tuple(words))
            shown.append(text)
    return shown


def merchants(db, *, missing=True):
    """{person: [{key, texts, kind, count}]}, busiest first, from the ledger and from uploads waiting for the person."""
    from finance.household.owners import OWNER
    owners = {}
    for r in db.connection.execute('SELECT account_id,person_id FROM account_owners ORDER BY account_id, share_bp DESC, person_id'):
        owners.setdefault(r['account_id'], r['person_id'])
    found = defaultdict(lambda: (Counter(), Counter()))

    def add(person, raw, kind, n):
        text = ' '.join(raw.split())
        if text:
            texts, kinds = found[person, merchant_key(raw)]
            texts[text] += n
            kinds[kind] += n
    for r in db.connection.execute('SELECT account_id,description,kind,COUNT(*) AS n FROM transactions GROUP BY account_id,description,kind'):
        add(owners.get(r['account_id'], OWNER), r['description'], r['kind'], r['n'])
    for r in db.connection.execute("SELECT account_id,detail_json FROM statement_uploads WHERE status='ready'"):
        for row in json.loads(r['detail_json']).get('rows') or []:
            add(owners.get(r['account_id'], OWNER), row['description'], row['kind'], 1)
    have = {(r['person_id'], r['merchant_key']) for r in db.connection.execute('SELECT person_id,merchant_key FROM merchant_auto_names')} if missing else set()
    result = defaultdict(list)
    for (person, key), (texts, kinds) in found.items():
        if (person, key) not in have:
            result[person].append({'key': key, 'texts': _texts(texts), 'kind': kinds.most_common(1)[0][0], 'count': sum(texts.values())})
    return {person: sorted(rows, key=lambda m: (-m['count'], m['key'])) for person, rows in result.items()}


def _spellings(db, person, but=None):
    """{folded name: its first spelling}, so one brand is written one way. but: a merchant whose own name doesn't count."""
    spelling = {}
    for r in db.connection.execute("SELECT merchant_key,name FROM merchant_auto_names WHERE person_id=? AND name IS NOT NULL ORDER BY source='checked' DESC, sure DESC, updated_at, merchant_key", (person,)):
        if r['merchant_key'] != but:
            spelling.setdefault(_fold(r['name']), r['name'])
    return spelling


def spelled(db, person, key, name):
    return _spellings(db, person, but=key).get(_fold(name) or name, name)


def replace(db, person, key, name, sure, text):
    """The person asked for this merchant's automatic name to be made again."""
    db.connection.execute("INSERT INTO merchant_auto_names(person_id,merchant_key,name,source,sure,statement_text,updated_at) VALUES(?,?,?,'ai',?,?,?) ON CONFLICT(person_id,merchant_key) "
                          "DO UPDATE SET name=excluded.name, source='ai', sure=excluded.sure, updated_at=excluded.updated_at", (person, key, name, int(sure), text, _now()))


def _store(db, person, rows, source):
    """rows: [(key, name or None, sure, text)]. A name already there stays. A brand keeps the spelling it got first."""
    spelling = _spellings(db, person)
    with db.atomic():
        for key, name, sure, text in rows:
            if name and source == 'ai':
                name = spelling.setdefault(_fold(name) or name, name)
            db.connection.execute('INSERT INTO merchant_auto_names(person_id,merchant_key,name,source,sure,statement_text,updated_at) VALUES(?,?,?,?,?,?,?) '
                                  'ON CONFLICT(person_id,merchant_key) DO NOTHING', (person, key, name, source, int(sure), text, _now()))


def listed(db, person):
    counts = {m['key']: m['count'] for m in merchants(db, missing=False).get(person, [])}
    rows = db.connection.execute('SELECT merchant_key,name,source,sure,statement_text FROM merchant_auto_names WHERE person_id=?', (person,)).fetchall()
    return sorted(({'merchant': r['merchant_key'], 'text': r['statement_text'], 'name': r['name'], 'source': r['source'], 'sure': bool(r['sure']),
                    'count': counts.get(r['merchant_key'], 0)} for r in rows), key=lambda r: (-r['count'], r['merchant']))


def correct(db, person, fixes, *, reason):
    """Correct automatic names by hand ({merchant key: name, or null for the statement text}). They are never made again."""
    from .names import _clean, _log
    known = {r['merchant_key']: r['name'] for r in db.connection.execute('SELECT merchant_key,name FROM merchant_auto_names WHERE person_id=?', (person,))}
    unknown = [k for k in fixes if k not in known]
    if unknown:
        raise ValueError(f'No automatic name for: {", ".join(unknown[:5])}')
    changed = 0
    with db.atomic():
        for key, name in fixes.items():
            name = _clean(name)
            db.connection.execute("UPDATE merchant_auto_names SET name=?, source='checked', sure=1, updated_at=? WHERE person_id=? AND merchant_key=?", (name, _now(), person, key))
            if name != known[key]:
                _log(db, 'merchant', key, known[key], name, reason, _now(), person)
                changed += 1
    return changed


def redo(db, person, keys=None):
    """Forget the AI's names (all, or these merchants') so they are made again. Corrected ones stay."""
    where, args = "person_id=? AND source='ai'", [person]
    if keys is not None:
        where, args = f"{where} AND merchant_key IN ({','.join('?' * len(keys)) or 'NULL'})", [person, *keys]
    return db.connection.execute(f'DELETE FROM merchant_auto_names WHERE {where} RETURNING merchant_key', args).fetchall()


# --- the worker -------------------------------------------------------------------------

class Namer:
    """Names what is new, a batch at a time. Looks through the ledger only when something changed since the last look."""

    def __init__(self):
        self.done, self.after, self.failures = None, 0, 0

    @staticmethod
    def _state(db):
        return tuple(tuple(r) for sql in ('SELECT COUNT(*), MAX(id) FROM transactions', 'SELECT COUNT(*) FROM merchant_auto_names',
                                          "SELECT id, updated_at FROM statement_uploads WHERE status='ready' ORDER BY id", 'SELECT id, active, ai_parsing FROM people ORDER BY id',
                                          'SELECT account_id, person_id, share_bp FROM account_owners ORDER BY 1, 2') for r in db.connection.execute(sql))

    def run(self, open_db, lock, *, ask=ai.ask_small, now=time.monotonic):
        """Do one batch. Returns whether there may be more to do right away."""
        with lock, open_db() as db:
            state = self._state(db)
            if state == self.done:
                return False
            waiting = merchants(db)
            for person, rows in waiting.items():
                fixed = [(m['key'], local_name(m['texts'][0]), True, m['texts'][0]) for m in rows]
                if any(name for _, name, _, _ in fixed):
                    _store(db, person, [f for f in fixed if f[1]], 'rule')
            person, batch = next(((p, [m for m in rows if not local_name(m['texts'][0])][:BATCH]) for p, rows in sorted(waiting.items())
                                  if ai.configured() and admin.allowed(db, p, 'ai_parsing') and any(not local_name(m['texts'][0]) for m in rows)), (None, None))
            if not batch:
                self.done = self._state(db)
                return False
        if now() < self.after:
            return False
        try:
            named = propose(batch, ask=ask)
        except Exception as error:  # the statement text shows until a later try works
            self.failures += 1
            self.after = now() + (1800 if getattr(error, 'code', '') == 'limit' else min(3600, 60 * 2 ** (self.failures - 1)))
            print(f'[finance-api] names: {getattr(error, "code", error.__class__.__name__)}; trying again later', flush=True)
            return False
        self.failures = 0
        with lock, open_db() as db:
            if admin.allowed(db, person, 'ai_parsing'):  # switched off meanwhile: drop the answer
                _store(db, person, [(m['key'], *named[m['key']], m['texts'][0]) for m in batch], 'ai')
        return True
