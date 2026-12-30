"""Asking the AI about one transaction again: a name, what kind of spending it is, and why (Slice 12).

The person asks on the transaction's page, and spending nobody could sort is asked about by itself, once per merchant.
The AI gets what the ledger knows around it (dates, trips, receipts, what else was bought that day), never people's
names or account numbers. The answer is kept with its reasons. It replaces only what was automatic.
What a person, one of their rules or a hand check decided stays, and the answer is offered as a suggestion instead.
One background thread asks, so the ledger lock is never held meanwhile, and a restart picks up what was waiting.
"""
from collections import Counter, defaultdict
from datetime import date
import json
import re
import threading
import time

from finance.household import admin, owners
from finance.services import ai
from . import autoname
from finance.networth import wealth
from .categories import STARTING
from .categorize import PERSONAL, apply_categories
from .merchants import match_rule, merchant_key, public_rule, validate_rules
from .overrides import OverrideError, _row, preview_rule, protected_ids, save_rule
from finance.ledger.storage import canonical

WHY = 300
NEARBY = 10
TOGETHER = 6  # merchants in one question
MESSAGES = {'off': 'AI was switched off', 'not_connected': 'ChatGPT is not connected. The admin can connect it under Admin → Connections', 'limit': 'The ChatGPT plan reached its limit. Try again later'}
FIELDS = {'name': 'string', 'name_sure': 'boolean', 'name_why': 'string', 'choice': 'string', 'choice_sure': 'boolean', 'choice_why': 'string'}
wake = threading.Event()


def _auto(db, person, key):
    return db.connection.execute('SELECT name,source FROM merchant_auto_names WHERE person_id=? AND merchant_key=?', (person, key)).fetchone()


def _decided(db, person):
    """What the checks below need, loaded once for many rows."""
    from .rules import DbRules
    return protected_ids(db), validate_rules(DbRules(db, person).document())


def _held(db, row, person, decided=None):
    """Who decided the name and the type, when the AI must not replace them: you, rule, checked or import. None: automatic."""
    protected, rules = decided or _decided(db, person)
    key = merchant_key(row['description'])
    auto = _auto(db, person, key)
    named = db.connection.execute('SELECT 1 FROM transaction_names WHERE transaction_id=?', (row['id'],)).fetchone() \
        or db.connection.execute('SELECT 1 FROM merchant_names WHERE person_id=? AND merchant_key=?', (person, key)).fetchone()
    name = 'you' if named else 'checked' if auto and auto['source'] == 'checked' else None
    kind = 'you' if row['id'] in protected else 'rule' if match_rule(rules, row['description'], row['account_id']) else 'import' if row['kind'] != 'spending' else None
    return {'name': name, 'type': kind}


def request(db, identifier):
    """Queue a question about one transaction. Asking twice while it waits is the same question."""
    row = _row(db, identifier)
    person = owners.transaction_owner(db, identifier)
    if not ai.configured() or not admin.allowed(db, person, 'ai_parsing'):
        raise OverrideError('AI is not switched on for this person')
    if not row['description'].strip():
        raise OverrideError('This transaction has no statement text to ask about')
    if autoname.local_name(row['description']) or PERSONAL.search(row['description']):
        raise OverrideError("This one is named on the server: people's names are never sent to the AI")
    db.connection.execute("INSERT INTO transaction_reviews(transaction_id,state,requested_at,held_json) VALUES(?,'queued',?,?) ON CONFLICT(transaction_id) DO UPDATE SET "
                          "state='queued', requested_at=excluded.requested_at, held_json=excluded.held_json, error=NULL WHERE transaction_reviews.state<>'queued'",
                          (identifier, wealth._now(), canonical(_held(db, row, person))))
    wake.set()
    return {'id': identifier, 'state': 'queued'}


# --- the question -----------------------------------------------------------------------

RAW_SKIP = re.compile(r'balance|account|member|reference|evidence|hash|initiated|^(?:leg|type|description|amount|date|debit|credit)$', re.I)


def _sendable(text):
    """Statement text that may go to the AI: never a person's name, and long numbers masked."""
    text = ' '.join((text or '').split())
    return None if not text or autoname.local_name(text) or PERSONAL.search(text) else ai.mask(text)


def _raw(value, found=None):
    """What else the bank printed for the row, such as the time or a city; never balances or account and card holders."""
    found = {} if found is None else found
    for k, v in value.items() if isinstance(value, dict) else ():
        if isinstance(v, dict) and k != 'evidence':
            _raw(v, found)
        elif isinstance(v, (str, int, float)) and str(v).strip() and (not RAW_SKIP.search(k) or k == 'Date' and ':' in str(v)):
            found[k] = ai.mask(str(v))[:160]
    return dict(list(found.items())[:12])


def _without_fees(rows):
    """A card's foreign currency fee is a second, tiny charge from the same shop on the same day; it says nothing about the purchase."""
    return [r for r in rows if not any(o['date'] == r['date'] and 0.02 <= r['amount_minor'] / o['amount_minor'] <= 0.04 for o in rows if o['amount_minor'])] or rows


def _facts(db, rows, person):
    """Everything the ledger knows that helps to recognise these transactions of one merchant (newest first)."""
    from .rules import accounts_of
    c, ids = db.connection, sorted({r['id'] for r in rows})
    marks, key, accounts = ','.join('?' * len(ids)), merchant_key(rows[0]['description']), accounts_of(db, person)
    everything = c.execute("SELECT id,account_id,date,description,kind,accepted_category,amount_minor,currency FROM transactions WHERE account_id IN "
                           f"({','.join('?' * len(accounts)) or 'NULL'}) ORDER BY date DESC,position DESC,id DESC", accounts).fetchall()
    same = [t for t in everything if merchant_key(t['description']) == key]
    asked = _without_fees([t for t in same if t['id'] in ids])
    latest = asked[0]
    others = Counter(db.categories.name(t['accepted_category']) if t['kind'] == 'spending' else t['kind'] for t in same if t['id'] not in ids and (t['kind'] != 'spending' or t['accepted_category']))
    # What else was bought around then shows the place and the occasion.
    days, around, seen = {date.fromisoformat(t['date']) for t in asked[:3]}, [], {key}
    for t in everything:
        gap = min(abs((date.fromisoformat(t['date']) - day).days) for day in days)
        text = _sendable(t['description']) if gap <= 1 and t['kind'] == 'spending' else None
        if text and merchant_key(t['description']) not in seen:
            seen.add(merchant_key(t['description']))
            around.append((gap, {'date': t['date'], 'text': text, **({'sorted_as': db.categories.name(t['accepted_category'])} if t['accepted_category'] else {})}))
    trips = [{'name': g['name'], 'from': g['start_date'], 'to': g['end_date']} for g in c.execute(
        f"SELECT DISTINCT g.id,g.name,g.start_date,g.end_date FROM groups g LEFT JOIN group_transactions x ON x.group_id=g.id AND x.transaction_id IN ({marks}) "
        "WHERE g.person_id=? AND (x.transaction_id IS NOT NULL OR (g.start_date<=? AND COALESCE(g.end_date,g.start_date)>=?)) ORDER BY g.id LIMIT 4", (*ids, person, latest['date'], latest['date']))]
    receipts = [{'shop': r['merchant'], 'items': [i[0][:80] for i in c.execute('SELECT name FROM items WHERE record_id=? ORDER BY position LIMIT 8', (r['id'],))]} for r in c.execute(
        f"SELECT DISTINCT r.id,r.merchant FROM links l JOIN records r ON r.id=l.record_id WHERE l.transaction_id IN ({marks}) AND l.status IN ('confirmed','matched_reference') ORDER BY r.id LIMIT 3", ids)]
    account = c.execute('SELECT a.institution,p.plan FROM accounts a LEFT JOIN account_plans p ON p.account_id=a.id WHERE a.id=?', (latest['account_id'],)).fetchone()
    texts = list(dict.fromkeys(' '.join(t['description'].split()) for t in [latest, *same]))
    statement = c.execute('SELECT raw_json FROM statement_rows WHERE transaction_id=? ORDER BY source_id LIMIT 1', (latest['id'],)).fetchone()
    raw = c.execute('SELECT raw_json FROM transactions WHERE id=?', (latest['id'],)).fetchone()
    visits = _without_fees([*asked, *(t for t in same if t['id'] not in ids)])
    facts = {'text': ai.mask(texts[0]), 'also': [ai.mask(t) for t in texts[1:3]],
             'visits': [{'date': t['date'], 'amount': f"{abs(t['amount_minor']) / 100:.2f} {t['currency']}", 'direction': 'money out' if t['amount_minor'] >= 0 else 'money in'} for t in visits[:5]],
             'count': len(visits), 'printed': {**_raw(json.loads(statement[0]) if statement else {}), **_raw(json.loads(raw[0] or '{}'))},
             'account': ' '.join(x for x in (account['institution'], (account['plan'] or '').lower().replace('_', ' ')) if x),
             'others': dict(others.most_common(4)), 'nearby': [n for _, n in sorted(around, key=lambda a: a[0])[:NEARBY]], 'trips': trips, 'receipts': receipts}
    return {k: v for k, v in facts.items() if v}


def ask_about(asked, *, ask, categories=STARTING):
    """Answers for a list of facts, in order; None where there is no usable one."""
    from finance.statements.pipeline import meanings
    known = meanings(categories)
    one = {'type': 'object', 'additionalProperties': False, 'required': ['id', *FIELDS],
           'properties': {'id': {'type': 'integer'}, **{k: {'type': v, **({'enum': list(known)} if k == 'choice' else {})} for k, v in FIELDS.items()}}}
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['answers'], 'properties': {'answers': {'type': 'array', 'items': one}}}
    lines = '\n'.join(json.dumps({'id': i, **facts}, ensure_ascii=False) for i, facts in enumerate(asked))
    found = ask(ai.instructions('transaction_review') + '\n'.join(f'- {k}: {v}' for k, v in known.items())
                + '\n\nNaming (name; name_sure is what these rules call "sure"):\n' + ai.instructions('statement_names') + ai.fence('MERCHANTS', lines), schema)
    answers = {a['id']: a for a in found['answers'] if a['choice'] in known}
    return [answers.get(i) for i in range(len(asked))]


def _why(text):
    return ' '.join(str(text).split())[:WHY]


def finish(db, ids, answer, *, rename=True):
    """Put the answer on these transactions of one merchant where the value was automatic, and keep it with its reasons either way.
    rename: False keeps a name the merchant already has; only a person asking makes that one again."""
    from finance.statements.uploads import choice
    rows = [_row(db, i) for i in ids]
    person, key, text = owners.transaction_owner(db, ids[0]), merchant_key(rows[0]['description']), ' '.join(rows[0]['description'].split())
    kind, category = choice(db, answer['choice'])
    after, changes = {'kind': kind, 'category': category}, []
    with db.atomic():
        decided, now = _decided(db, person), wealth._now()  # again: the person may have changed something meanwhile
        name, auto = autoname.clean(answer['name'], [text], bool(answer['name_sure'])), _auto(db, person, key)
        name = autoname.spelled(db, person, key, name) if name else None
        name_why = _why(answer['name_why'])
        if not rename and auto and auto['name']:
            name, name_why = auto['name'], name_why if name == auto['name'] else ''
        held = {r['id']: _held(db, r, person, decided) for r in rows}
        if name and name != (auto['name'] if auto else None) and any(not h['name'] for h in held.values()):
            autoname.replace(db, person, key, name, bool(answer['name_sure']), text)
        for row in rows:
            by, before = held[row['id']], {'kind': row['kind'], 'category': row['accepted_category'] or None}
            own = by['name'] and (db.connection.execute('SELECT name FROM transaction_names WHERE transaction_id=?', (row['id'],)).fetchone()
                                  or db.connection.execute('SELECT name FROM merchant_names WHERE person_id=? AND merchant_key=?', (person, key)).fetchone())
            shown = own['name'] if own else auto['name'] if auto else None
            named = 'none' if not name else 'same' if name == shown else 'suggested' if by['name'] else 'changed'
            sorted_ = 'same' if before == after else 'suggested' if by['type'] or not answer['choice_sure'] else 'changed'
            if sorted_ == 'changed':
                changes.append({'id': row['id'], 'from': before, 'to': after, 'source': 'ai', 'reason': _why(answer['choice_why']) or 'Asked again'})
            result = {'name': {'value': name, 'before': shown, 'outcome': named, 'held': by['name'], 'why': name_why},
                      'type': {**after, 'before': before, 'outcome': sorted_, 'held': by['type'], 'sure': bool(answer['choice_sure']), 'why': _why(answer['choice_why'])}}
            db.connection.execute("INSERT INTO transaction_reviews(transaction_id,state,requested_at,finished_at,result_json) VALUES(?,'done',?,?,?) ON CONFLICT(transaction_id) DO UPDATE SET "
                                  "state='done', finished_at=excluded.finished_at, result_json=excluded.result_json, error=NULL", (row['id'], now, now, canonical(result)))
        if changes:
            apply_categories(db, {'changes': changes})
            _close_questions(db, person, key, category or kind)


def _close_questions(db, person, key, value):
    """A question asked at upload is answered once nothing from that merchant in the file is unsorted any more."""
    from finance.statements import pipeline, uploads
    for q in db.connection.execute("SELECT q.id,q.upload_id,u.account_id,u.detail_json FROM upload_questions q JOIN statement_uploads u ON u.id=q.upload_id "
                                   "WHERE q.status='open' AND u.status='imported' AND u.person_id=? AND q.merchant_key=?", (person, key)).fetchall():
        if any(merchant_key(t['description']) == key for t in uploads.open_transactions(db, q['account_id'], json.loads(q['detail_json']).get('source_ids', []))):
            continue
        db.connection.execute("UPDATE upload_questions SET status='answered', answer=?, answered_at=? WHERE id=?", (value, wealth._now(), q['id']))
        pipeline.questions_left(db, q['upload_id'])


# --- one click to a rule ----------------------------------------------------------------

def _rule(db, rules, identifier, ids, kind, category):
    preview = preview_rule(rules, db, identifier, kind=kind, category=category)
    category = db.categories.resolve(category)
    conflicts = preview['conflicts']
    first = conflicts[0]['rule'] if conflicts else None
    exists = bool(first) and first.get('kind', 'spending') == kind and first.get('category') == category
    mode = 'exists' if exists else 'append' if not conflicts else 'replace' if conflicts[0]['replaceable'] and sum(c['replaceable'] for c in conflicts) == 1 else 'first'
    safe = protected_ids(db)
    changes = sum((r['kind'], r['accepted_category'] or None) != (kind, category) for r in (_row(db, i) for i in ids if i not in safe))
    return {'mode': mode, 'index': conflicts[0]['index'] if conflicts else None, 'current': first, 'changes': 0 if exists else changes, 'count': len(ids), 'sha256': preview['sha256']}


def _own(db, identifier, ids):
    """The merchant's rows a rule of this transaction's owner decides: their own accounts only."""
    from .rules import accounts_of
    accounts = set(accounts_of(db, owners.transaction_owner(db, identifier)))
    return [i for i in ids if _row(db, i)['account_id'] in accounts]


def plan_rule(db, rules, identifier, ids, *, kind, category):
    """What one click would do: add a rule, replace the merchant's own one, or go before a broader one."""
    return _rule(db, rules, identifier, _own(db, identifier, ids), kind, category)


def make_rule(db, rules, identifier, ids, *, kind, category, reason, expected_sha):
    """Save the rule and sort the merchant's rows with it. What people set by hand stays."""
    from .rules import apply_rules
    ids = _own(db, identifier, ids)
    with db.atomic():
        plan = _rule(db, rules, identifier, ids, kind, category)
        if plan['mode'] == 'exists':
            return {**plan, 'changed': 0}
        saved = save_rule(rules, db, identifier, kind=kind, category=category, reason=reason, mode=plan['mode'], expected_sha=expected_sha)
        changed = apply_rules(db, owners.transaction_owner(db, identifier), apply=True, only=set(ids))['changes']
    return {'mode': plan['mode'], 'index': saved['index'], 'changed': changed}


def rules_for(db, rules, identifier):
    """Every rule that matches a transaction, in order: the first one decides, unless a person did."""
    row = _row(db, identifier)
    found = [{'index': i, 'rule': public_rule(rule)} for i, rule in enumerate(validate_rules(rules.document())) if match_rule([rule], row['description'], row['account_id'])]
    return {'rules': found, 'by_hand': identifier in protected_ids(db)}


# --- the worker -------------------------------------------------------------------------

def _answer(open_db, lock, person, asked, *, ask, categories, rename=True):
    """Ask about [(ids of one merchant, facts)] and file what comes back. Returns the ids without a usable answer."""
    answers = ask_about([facts for _, facts in asked], ask=ask, categories=categories)
    left = []
    with lock, open_db() as db:
        if not admin.allowed(db, person, 'ai_parsing'):
            raise ai.AiError('off')
        for (ids, _), answer in zip(asked, answers):
            try:
                if not answer:
                    raise ValueError('no answer')
                finish(db, ids, answer, rename=rename)
            except Exception as problem:
                print(f'[finance-api] transaction review: {problem.__class__.__name__}', flush=True)
                left += ids
    return left


def run_next(open_db, lock, *, ask=ai.ask):
    """Answer the oldest question a person asked. Returns whether there was one."""
    with lock, open_db() as db:
        job = db.connection.execute("SELECT transaction_id,requested_at FROM transaction_reviews WHERE state='queued' ORDER BY requested_at LIMIT 1").fetchone()
        if not job:
            return False
        identifier, asked, categories = job['transaction_id'], job['requested_at'], db.categories
        person = owners.transaction_owner(db, identifier)
        facts = _facts(db, [_row(db, identifier)], person) if admin.allowed(db, person, 'ai_parsing') else None
    try:
        if not facts:
            raise ai.AiError('off')
        error = 'The answer could not be used. Try again' if _answer(open_db, lock, person, [([identifier], facts)], ask=ask, categories=categories) else None
    except Exception as problem:  # the person sees it and can ask again
        print(f'[finance-api] transaction review: {getattr(problem, "code", problem.__class__.__name__)}', flush=True)
        error = MESSAGES.get(getattr(problem, 'code', ''), 'The AI had a problem. Try again')
    if error:
        with lock, open_db() as db:
            db.connection.execute("UPDATE transaction_reviews SET state='failed', finished_at=?, error=? WHERE transaction_id=? AND requested_at=?", (wealth._now(), error, identifier, asked))
    return True


def unsorted(db):
    """{person: [[rows of one merchant, newest first]]} for spending without a category nobody asked the AI about yet."""
    waiting, protected = defaultdict(lambda: defaultdict(list)), None
    for r in db.connection.execute("SELECT t.id,t.description,t.account_id,t.kind,t.accepted_category FROM transactions t WHERE t.kind='spending' AND t.accepted_category IS NULL "
                                   "AND NOT EXISTS (SELECT 1 FROM transaction_reviews v WHERE v.transaction_id=t.id) "
                                   "AND NOT EXISTS (SELECT 1 FROM category_removal_rows h JOIN category_removals c ON c.id=h.removal_id WHERE h.transaction_id=t.id AND h.released=0 AND c.restored_at IS NULL AND c.moved_to IS NULL) ORDER BY t.date DESC,t.position DESC,t.id DESC").fetchall():
        protected = protected_ids(db) if protected is None else protected
        if r['id'] not in protected and _sendable(r['description']):
            waiting[owners.transaction_owner(db, r['id'])][merchant_key(r['description'])].append(dict(r))
    return {person: list(groups.values()) for person, groups in waiting.items()}


def run_unsorted(open_db, lock, *, ask=ai.ask):
    """Ask about the next few merchants nobody could sort, once each, so their pages already show an answer. Returns whether there were any."""
    with lock, open_db() as db:
        person, groups = next(((p, g[:TOGETHER]) for p, g in sorted(unsorted(db).items()) if ai.configured() and admin.allowed(db, p, 'ai_parsing')), (None, None))
        if not groups:
            return False
        asked, categories = [([r['id'] for r in rows], _facts(db, rows, person)) for rows in groups], db.categories
    left = _answer(open_db, lock, person, asked, ask=ask, categories=categories, rename=False)
    if left:  # not again by itself; the person can still ask
        with lock, open_db() as db:
            for identifier in left:
                db.connection.execute("INSERT INTO transaction_reviews(transaction_id,state,requested_at,finished_at,error) VALUES(?,'failed',?,?,'The AI had no usable answer') ON CONFLICT(transaction_id) DO NOTHING",
                                      (identifier, wealth._now(), wealth._now()))
    return True


def start_worker(path, lock):
    """One thread: what people asked first, then checks for a new category, then what is still unsorted."""
    from . import category_check
    from finance.ledger.database import LedgerDB

    def open_db():
        return LedgerDB(path, create=False, upgrade=False)

    def loop():
        later, failures = 0, 0
        while True:
            wake.clear()
            try:
                while run_next(open_db, lock) or category_check.run_next(open_db, lock) or time.monotonic() >= later and run_unsorted(open_db, lock):
                    failures = 0
            except Exception as error:
                failures += 1
                later = time.monotonic() + (1800 if getattr(error, 'code', '') == 'limit' else min(3600, 60 * 2 ** failures))
                print(f'[finance-api] unsorted transactions: {getattr(error, "code", error.__class__.__name__)}; trying again later', flush=True)
            wake.wait(60)

    thread = threading.Thread(target=loop, name='transaction-reviews', daemon=True)
    thread.start()
    return thread
