"""Checking past transactions for one category (docs/categories.md, step 4).

A person picks which categories to look through. The AI answers one narrow question per merchant: does it belong in the
new category, or stay? Nothing changes until the person accepts, for the whole merchant (its rule follows) or for chosen
transactions. People's names in e-transfers are never sent; those merchants are listed for the person to pick from.
"""
from collections import defaultdict
import json

from finance.household import admin
from finance.services import ai
from finance.networth import wealth
from .merchants import merchant_key
from .overrides import override, protected_ids, save_rule
from .rules import DbRules, accounts_of, apply_rules
from finance.ledger.storage import canonical
from finance.networth.wealth import WealthError

UNSORTED = 'uncategorized'
TOGETHER = 40  # merchants in one question


def _groups(db, person, sources):
    """{merchant: rows, newest first} of the person's own spending in these categories."""
    groups = defaultdict(list)
    for r in db.connection.execute("SELECT id,date,description,amount_minor,currency,accepted_category FROM transactions WHERE kind='spending' AND account_id=ANY(?) "
                                   "AND COALESCE(accepted_category,?)=ANY(?) ORDER BY date DESC,position DESC,id DESC", (accounts_of(db, person), UNSORTED, list(sources))):
        groups[merchant_key(r['description'])].append(r)
    return groups


def _open(db, person):
    row = db.connection.execute("SELECT * FROM category_checks WHERE person_id=? AND state<>'closed' ORDER BY id DESC LIMIT 1", (person,)).fetchone()
    if not row:
        raise WealthError('This check is over. Start it again')
    return row


def options(db, person):
    """How many transactions and merchants each category has for this person, to choose from."""
    found = {}
    for source in (*(c.id for c in db.categories.active), UNSORTED):
        groups = _groups(db, person, [source])
        found[source] = {'merchants': len(groups), 'transactions': sum(map(len, groups.values()))}
    return {'counts': found, 'ai': ai.configured() and admin.allowed(db, person, 'ai_parsing')}


def start(db, person, category, sources):
    from . import transaction_review
    if category not in db.categories:
        raise WealthError('Choose the category to check for')
    if not isinstance(sources, list) or not sources or any(s != UNSORTED and s not in db.categories or s == category for s in sources):
        raise WealthError('Choose the categories to look through')
    groups = _groups(db, person, sources)
    if not groups:
        raise WealthError('There are no transactions in those categories')
    asks = ai.configured() and admin.allowed(db, person, 'ai_parsing')
    with db.atomic():
        c = db.connection
        c.execute("UPDATE category_checks SET state='closed' WHERE person_id=?", (person,))
        check = c.execute('SELECT COALESCE(MAX(id),0)+1 FROM category_checks').fetchone()[0]
        c.execute('INSERT INTO category_checks VALUES(?,?,?,?,?,NULL,?)', (check, person, category, canonical(sources), 'queued' if asks else 'ready', wealth._now()))
        c.executemany('INSERT INTO category_check_items(check_id,merchant_key,state) VALUES(?,?,?)', [
            (check, key, 'waiting' if asks and transaction_review._sendable(rows[0]['description']) else 'unasked') for key, rows in groups.items()])
    transaction_review.wake.set()
    return {'id': check}


def read(db, person):
    """The open check with what it found, as the ledger stands now; None without one."""
    row = db.connection.execute("SELECT * FROM category_checks WHERE person_id=? AND state<>'closed' ORDER BY id DESC LIMIT 1", (person,)).fetchone()
    if not row:
        return {'check': None}
    items = db.connection.execute('SELECT * FROM category_check_items WHERE check_id=? ORDER BY merchant_key', (row['id'],)).fetchall()
    waiting = sum(i['state'] == 'waiting' for i in items)
    result = {'id': row['id'], 'category': row['category_id'], 'from': json.loads(row['from_json']), 'state': row['state'], 'error': row['error'],
              'merchants': len(items), 'waiting': waiting, 'moved': sum(i['state'] == 'moved' for i in items), 'items': []}
    if row['state'] == 'queued':
        return {'check': result}
    groups, protected = _groups(db, person, result['from']), protected_ids(db)
    for i in items:
        rows = groups.get(i['merchant_key'])
        if rows and i['state'] in ('move', 'stay', 'unasked', 'waiting'):
            result['items'].append({'key': i['merchant_key'], 'state': 'unasked' if i['state'] == 'waiting' else i['state'], 'sure': bool(i['sure']), 'why': i['why'], 'rows': [
                {'id': r['id'], 'date': r['date'], 'description': r['description'], 'amount_minor': r['amount_minor'], 'currency': r['currency'], 'category': r['accepted_category'],
                 'by_hand': r['id'] in protected} for r in rows]})
    result['items'].sort(key=lambda i: (-len(i['rows']), i['key']))
    return {'check': result}


def _decided(db, check, keys, state):
    db.connection.execute('UPDATE category_check_items SET state=? WHERE check_id=? AND merchant_key=ANY(?)', (state, check['id'], list(keys)))


def accept(db, person, keys, *, ids=None, actor='web'):
    """Move merchants to the category: all their automatic rows and the rule, or only the transactions in ids."""
    from .transaction_review import _own, _rule
    with db.atomic():
        check = _open(db, person)
        category, groups = check['category_id'], _groups(db, person, json.loads(check['from_json']))
        known = {r[0] for r in db.connection.execute('SELECT merchant_key FROM category_check_items WHERE check_id=?', (check['id'],))}
        if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k in groups and k in known for k in keys):
            raise WealthError('These transactions changed since. Reload the page')
        name = db.categories.name(category)
        if ids is not None:
            if len(keys) != 1 or not ids or not set(ids) <= {r['id'] for r in groups[keys[0]]}:
                raise WealthError('Choose some of its transactions')
            changed = len(override(db, ids, category=category, reason=f'Checked for {name} (web: {actor})'))
            _decided(db, check, keys, 'moved')
            return {'changed': changed}
        rules, touched = DbRules(db, person), set()
        merchants = defaultdict(list)
        for r in db.connection.execute('SELECT id,description FROM transactions WHERE account_id=ANY(?)', (accounts_of(db, person),)):
            merchants[merchant_key(r['description'])].append(r['id'])
        for key in keys:
            identifier = groups[key][0]['id']
            mine = _own(db, identifier, merchants[key])
            plan = _rule(db, rules, identifier, mine, 'spending', category)
            if plan['mode'] != 'exists':
                save_rule(rules, db, identifier, kind='spending', category=category, reason=f'Checked for {name}', mode=plan['mode'], expected_sha=plan['sha256'])
            touched.update(mine)
        changed = apply_rules(db, person, apply=True, only=touched)['changes']
        _decided(db, check, keys, 'moved')
    return {'changed': changed}


def keep(db, person, keys):
    with db.atomic():
        _decided(db, _open(db, person), [k for k in keys or [] if isinstance(k, str)], 'kept')
    return {}


def again(db, person):
    """After a problem: go on with the merchants that have no answer yet."""
    from . import transaction_review
    db.connection.execute("UPDATE category_checks SET state='queued', error=NULL WHERE id=? AND state='failed'", (_open(db, person)['id'],))
    transaction_review.wake.set()
    return {}


def close(db, person):
    db.connection.execute("UPDATE category_checks SET state='closed' WHERE person_id=?", (person,))
    return {}


# --- the question, asked by transaction_review's worker -----------------------------------

ONE = {'type': 'object', 'additionalProperties': False, 'required': ['id', 'belongs', 'sure', 'why'],
       'properties': {'id': {'type': 'integer'}, 'belongs': {'type': 'boolean'}, 'sure': {'type': 'boolean'}, 'why': {'type': 'string'}}}
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['answers'], 'properties': {'answers': {'type': 'array', 'items': ONE}}}


def _facts(categories, rows):
    texts = list(dict.fromkeys(ai.mask(' '.join(r['description'].split())) for r in rows))
    return {'text': texts[0], 'also': texts[1:3], 'count': len(rows), 'now': categories.name(rows[0]['accepted_category']) or 'none',
            'visits': [{'date': r['date'], 'amount': f"{abs(r['amount_minor']) / 100:.2f} {r['currency']}", 'direction': 'money out' if r['amount_minor'] >= 0 else 'money in'} for r in rows[:3]]}


def _question(categories, category, sources, facts):
    meaning = categories.meanings()
    name = categories.name(category)
    others = [categories.name(s) for s in sources if s != UNSORTED]
    lines = '\n'.join(json.dumps({'id': i, **f}, ensure_ascii=False) for i, f in enumerate(facts))
    return (ai.instructions('category_check') + f'\nThe category asked about:\n- {name}: {meaning[name]}\n\nWhere the merchants are now:\n'
            + '\n'.join(f'- {o}: {meaning[o]}' for o in others if o in meaning) + ai.fence('MERCHANTS', lines))


def run_next(open_db, lock, *, ask=ai.ask):
    """Ask about the next merchants of the oldest check. Returns whether there was one."""
    from .transaction_review import MESSAGES, _why
    with lock, open_db() as db:
        check = db.connection.execute("SELECT * FROM category_checks WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
        if not check:
            return False
        sources = json.loads(check['from_json'])
        groups = _groups(db, check['person_id'], sources)
        waiting = [r[0] for r in db.connection.execute("SELECT merchant_key FROM category_check_items WHERE check_id=? AND state='waiting' ORDER BY merchant_key", (check['id'],))]
        _decided(db, check, [k for k in waiting if k not in groups], 'kept')  # sorted differently since
        waiting = [k for k in waiting if k in groups][:TOGETHER]
        if not waiting:
            db.connection.execute("UPDATE category_checks SET state='ready' WHERE id=?", (check['id'],))
            return True
        allowed, categories = admin.allowed(db, check['person_id'], 'ai_parsing'), db.categories
        prompt = _question(categories, check['category_id'], sources, [_facts(categories, groups[k]) for k in waiting])
    try:
        if not allowed:
            raise ai.AiError('off')
        answers = {a['id']: a for a in ask(prompt, SCHEMA)['answers']}
        error = None
    except Exception as problem:  # the person sees it and can go on
        print(f'[finance-api] category check: {getattr(problem, "code", problem.__class__.__name__)}', flush=True)
        error = MESSAGES.get(getattr(problem, 'code', ''), 'The AI had a problem')
    with lock, open_db() as db:
        if not db.connection.execute("SELECT 1 FROM category_checks WHERE id=? AND state='queued'", (check['id'],)).fetchone():
            return True  # closed meanwhile
        if error:
            db.connection.execute("UPDATE category_checks SET state='failed', error=? WHERE id=?", (error, check['id']))
            return True
        with db.atomic():
            for i, key in enumerate(waiting):
                a = answers.get(i)
                db.connection.execute("UPDATE category_check_items SET state=?, sure=?, why=? WHERE check_id=? AND merchant_key=? AND state='waiting'",
                                      ('unasked' if not a else 'move' if a['belongs'] else 'stay', int(bool(a and a['sure'])), _why(a['why']) if a else None, check['id'], key))
    return True
