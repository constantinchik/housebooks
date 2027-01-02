"""What happens when someone says an imported statement is wrong (docs/statements.md, "Correcting an import").

The person writes what is wrong, and the AI turns it into changes. How rows are sorted and named changes at once, as the
person's own decision, with Undo. Rows that come or go change money, so those wait for the person to apply them. The AI
sees this statement's rows only, and every answer is checked against them: it can't touch anything else.

`detail.fix` of the upload: state (queued, asks, proposed, done, undone, failed), said (the person's words, oldest first),
reply, question and options, changes (with what was there before, for Undo), remove and add (rows, not applied until asked).
"""
from collections import defaultdict
from datetime import date
import json

from finance.household import admin
from finance.networth import wealth
from finance.services import ai
from finance.sorting import names
from finance.sorting.merchants import merchant_key
from finance.sorting.overrides import override
from finance.ledger.storage import canonical, digest
from . import reader, uploads
from .batch import policy
from .model import Flow, quantity
from .rows import FORMAT as ROWS, parse_rows

MAX_TEXT = 1000
MAX_ROWS = 1500
REMOVED = 'not_real'
WAITING = ('asks', 'proposed')
DAYS_APART = 5  # the same purchase by its own date and by its posting date


def _schema(choices):
    text, flag, listed = {'type': 'string'}, {'type': 'boolean'}, lambda item: {'type': 'array', 'items': item}
    return reader._object(reply=text, question=text, options=listed(text), reread=flag, remove=listed(reader._object(id=text, why=text)),
                          changes=listed(reader._object(ids=listed(text), choice={'type': 'string', 'enum': ['', *choices]}, name=text, always=flag)))


def _fix(row):
    return json.loads(row['detail_json']).get('fix') or {}


def _store(db, upload_id, fix, job=None):
    import secrets
    detail = json.loads(uploads._row(db, upload_id)['detail_json'])
    db.connection.execute('UPDATE statement_uploads SET detail_json=?, job=?, job_id=?, job_tries=CASE WHEN ? THEN 0 ELSE job_tries END, job_after=NULL, updated_at=? WHERE id=?',
                          (canonical({**detail, 'fix': fix}), job, secrets.token_hex(8) if job else None, bool(job), wealth._now(), upload_id))
    return uploads.public(uploads._row(db, upload_id))


def _imported(db, upload_id):
    row = uploads._row(db, upload_id)
    if row['status'] != 'imported':
        raise uploads.UploadError('This statement is not imported yet')
    if row['job']:
        raise uploads.UploadError('This is still being worked on')
    return row


# --- what the person does ---------------------------------------------------------------

def ask_for(db, upload_id, text, *, actor='web'):
    """Say what is wrong, or answer the question about it."""
    row, text = _imported(db, upload_id), str(text or '').strip()[:MAX_TEXT]
    if not text:
        raise uploads.UploadError('Write what is wrong first')
    if not ai.configured() or not admin.allowed(db, row['person_id'], 'ai_parsing'):
        raise uploads.UploadError('AI is not switched on for this person')
    before = _fix(row)
    if before.get('state') == 'proposed':
        raise uploads.UploadError('Apply or discard the suggested rows first')
    said = [*before['said'], f'(Asked: {before["question"]}) {text}'][-6:] if before.get('state') == 'asks' else [text]
    wealth._event(db, row['person_id'], 'upload', str(upload_id), 'correct', {'said': text}, actor)
    return _store(db, upload_id, {'state': 'queued', 'said': said, 'at': wealth._now()}, 'queued')


def decide(db, upload_id, apply, *, actor='web'):
    """Apply or discard the rows a correction wants to add and remove."""
    row = _imported(db, upload_id)
    fix = _fix(row)
    if fix.get('state') != 'proposed':
        raise uploads.UploadError('There is nothing to apply')
    if not apply:
        kept = {k: v for k, v in fix.items() if k not in ('remove', 'add')}
        return _store(db, upload_id, {**kept, 'state': 'done', 'reply': 'Left as it was: no rows were added or removed.'})
    reason = _reason(fix)
    with db.atomic():
        here = {r['id'] for r in _rows(db, row)}
        gone = [r for r in fix.get('remove', []) if r['id'] in here or r.get('similar')]
        before = [_state(db, r['id']) for r in gone]
        override(db, [r['id'] for r in gone], kind=REMOVED, reason=reason)
        added = _insert(db, row, fix.get('add', []), reason)
        wealth._event(db, row['person_id'], 'upload', str(upload_id), 'correct_rows', {'removed': [r['id'] for r in gone], 'added': added}, actor)
        changes = [*fix.get('changes', []), *({'ids': [b['id']], 'before': [b], 'removed': True} for b in before), *({'ids': [i], 'added': True} for i in added)]
        return _store(db, upload_id, {**fix, 'state': 'done', 'changes': changes, 'applied': True})


def undo(db, upload_id, *, actor='web'):
    """Put back everything the last correction changed."""
    row = _imported(db, upload_id)
    fix = _fix(row)
    if fix.get('state') != 'done' or not fix.get('changes'):
        raise uploads.UploadError('There is nothing to undo')
    reason = 'Undid a correction of this statement'
    with db.atomic():
        for change in reversed(fix['changes']):
            if change.get('added'):
                override(db, change['ids'], kind=REMOVED, reason=reason)
                continue
            for was in change['before']:
                if (was['kind'], was['category']) != (_state(db, was['id'])['kind'], _state(db, was['id'])['category']):
                    override(db, [was['id']], kind=was['kind'], category=was['category'], reason=reason)
                if 'name' in change:
                    names.rename_transactions(db, [was['id']], was['name'], reason=reason)
            if change.get('rule'):
                from finance.sorting.rules import DbRules
                rules = DbRules(db, row['person_id'])
                document = rules.document()
                document['rules'] = [r for i, r in enumerate(document['rules']) if i != next((n for n, x in enumerate(document['rules']) if x == change['rule']), None)]
                rules.write(document, actor=actor, action='remove')
        wealth._event(db, row['person_id'], 'upload', str(upload_id), 'correct_undo', {}, actor)
        return _store(db, upload_id, {'state': 'undone', 'said': fix['said'], 'reply': 'Undone: everything is as it was before.', 'at': wealth._now()})


# --- the ledger's side ------------------------------------------------------------------

def _reason(fix):
    return f'Correction of the statement: {" / ".join(fix["said"])}'[:400]


def _sources(db, row):
    ids = json.loads(row['detail_json']).get('source_ids') or []
    return [r[0] for r in db.connection.execute(f"SELECT id FROM sources WHERE account_id=? AND id IN ({','.join('?' * len(ids)) or 'NULL'}) ORDER BY id", (row['account_id'], *ids))]


def _rows(db, row):
    """This statement's transactions that count, in order."""
    ids = _sources(db, row)
    return [dict(r) for r in db.connection.execute(
        "SELECT t.id,t.date,t.description,t.amount_minor,t.kind,t.accepted_category AS category, n.name FROM transactions t LEFT JOIN transaction_names n ON n.transaction_id=t.id "
        f"WHERE t.account_id=? AND t.kind<>? AND t.id IN (SELECT transaction_id FROM transaction_sources WHERE source_id IN ({','.join('?' * len(ids)) or 'NULL'})) ORDER BY t.date,t.position,t.id",
        (row['account_id'], REMOVED, *ids))]


def _similar(db, row, rows):
    """Transactions of the same account, day and amount from other files: what someone means by "twice"."""
    mine, days = {r['id'] for r in rows}, {(r['date'], r['amount_minor']) for r in rows}
    if not rows:
        return []
    return [dict(r) for r in db.connection.execute('SELECT id,date,description,amount_minor FROM transactions WHERE account_id=? AND kind<>? AND date BETWEEN ? AND ? ORDER BY date,id',
                                                   (row['account_id'], REMOVED, rows[0]['date'], rows[-1]['date'])) if r['id'] not in mine and (r['date'], r['amount_minor']) in days]


def _state(db, identifier):
    r = db.connection.execute('SELECT t.kind,t.accepted_category,n.name FROM transactions t LEFT JOIN transaction_names n ON n.transaction_id=t.id WHERE t.id=?', (identifier,)).fetchone()
    return {'id': identifier, 'kind': r[0], 'category': r[1] or None, 'name': r[2]}


def _shown(r, **more):
    return {**{k: r[k] for k in ('id', 'date', 'description', 'amount_minor') if k in r}, **more}


def _sort(db, row, rows, found, reason, actor):
    """Apply what the answer says about how rows are sorted and named. Returns what changed, with the values before."""
    from finance.sorting.overrides import new_rule
    from finance.sorting.rules import DbRules, save_rule_at
    from finance.sorting.transaction_review import _close_questions
    known, done = {r['id']: r for r in rows}, []
    for change in found['changes']:
        ids = [i for i in dict.fromkeys(change['ids']) if i in known]
        name = ' '.join(change['name'].split())[:80]
        picked = uploads._still(db, change['choice']) if change['choice'] else None
        if not ids or not picked and not name:
            continue
        before = [_state(db, i) for i in ids]
        entry = {'ids': ids, 'before': before, 'shown': known[ids[0]]['description'], 'count': len(ids)}
        if picked:
            kind, category = picked
            moved = override(db, ids, kind=kind, category=category, reason=reason)
            entry.update(kind=kind, category=category)
            if change['always']:
                rule = new_rule(known[ids[0]]['description'], kind, category, reason)
                rules = DbRules(db, row['person_id'])
                if rule not in rules.document().get('rules', []):
                    save_rule_at(db, row['person_id'], None, rule, rules.sha(), actor=actor)
                    entry['rule'] = DbRules(db, row['person_id']).document()['rules'][0]
            for key in {merchant_key(known[i]['description']) for i in ids}:
                _close_questions(db, row['person_id'], key, category or kind)
        else:
            moved = []
        if name:
            entry['name'] = name
            moved = [*moved, *names.rename_transactions(db, ids, name, reason=reason)]
        if moved or entry.get('rule'):
            done.append(entry)
    return done


def _difference(rows, flows):
    """(rows the new reading doesn't have, rows it has and the ledger doesn't). Equal amounts a few days apart are one purchase."""
    left, extra = defaultdict(list), []
    for r in rows:
        left[r['amount_minor']].append(r)
    waiting = []
    for flow in flows:
        match = next((r for r in left[flow.signed] if r['date'] == flow.date), None)
        if match:
            left[flow.signed].remove(match)
        else:
            waiting.append(flow)
    for flow in waiting:
        near = sorted((abs((date.fromisoformat(r['date']) - date.fromisoformat(flow.date)).days), n) for n, r in enumerate(left[flow.signed]))
        if near and near[0][0] <= DAYS_APART:
            left[flow.signed].pop(near[0][1])
        else:
            extra.append(flow)
    return [r for group in left.values() for r in group], extra


def _insert(db, row, wanted, reason):
    """Add rows the first reading missed, tied to the same file like the rest of it."""
    from finance.sorting.rules import documents_for_accounts
    if not wanted:
        return []
    source = db.connection.execute('SELECT id,sha256 FROM sources WHERE id=?', (_sources(db, row)[-1],)).fetchone()
    config = {**uploads.CONFIG, 'known_rules_by_account': documents_for_accounts(db, [row['account_id']])}
    number = max(100_000, db.connection.execute('SELECT COALESCE(MAX(row_number),0) FROM transaction_sources WHERE source_id=?', (source['id'],)).fetchone()[0])
    has_document = db.connection.execute('SELECT 1 FROM statement_documents WHERE source_id=?', (source['id'],)).fetchone()
    added = []
    for raw in wanted:
        flow, number = Flow(**raw), number + 1
        kind, category, _ = policy(config, flow, row['account_id'], ROWS)
        fact = digest(flow.fact())
        provenance = {'source_sha256': source['sha256'], 'row': number, 'row_hash': fact, 'occurrence': 1}
        status = ('classified' if category else 'needs_review') if kind == 'spending' else f'excluded_{kind}'
        public = db.insert('transactions', {
            'id': 'correction_' + digest([source['sha256'], number, fact])[:32], 'date': flow.date, 'processed_date': flow.posted, 'description': flow.description, 'amount': quantity(flow.signed),
            'currency': db.account(row['account_id'])['currency'], 'kind': kind, 'accepted_category': category, 'status': status, 'namespace': db.account(row['account_id'])['namespace'],
            'raw': {'source_type': flow.source_type, 'description': flow.description, 'debit': quantity(flow.debit), 'credit': quantity(flow.credit), 'rows': flow.evidence, 'correction': reason},
            'provenance': [provenance]}, account=row['account_id'])
        db.connection.execute('INSERT INTO transaction_sources VALUES(?,?,?,?,?)', (public, source['id'], number, fact, 1))
        if has_document:
            db.connection.execute('INSERT INTO statement_rows VALUES(?,?,?,?,?,?,?)', (source['id'], f'correction:{number}', row['account_id'], public, None, fact, canonical(raw)))
        added.append(public)
    db.monthly()
    return added


# --- the AI's side ----------------------------------------------------------------------

def _question(rows, similar, said, media, categories):
    from .pipeline import meanings
    known = meanings(categories)
    line = lambda r: json.dumps({'id': r['id'], 'date': r['date'], 'text': ai.mask(' '.join(r['description'].split())), 'amount': f'{abs(r["amount_minor"]) / 100:.2f}', 'direction': 'in' if r['amount_minor'] < 0 else 'out',
                                 **({'sorted_as': categories.name(r['category']) if r.get('category') else r['kind'] if r['kind'] != 'spending' else 'nothing yet'} if 'kind' in r else {}),
                                 **({'name': r['name']} if r.get('name') else {})}, ensure_ascii=False)
    return (ai.instructions('statement_correction') + '\n'.join(f'- {k}: {v}' for k, v in known.items()) + f'\n\nThe file is a {media.upper()}.\n'
            + ai.fence('PERSON', ai.mask('\n'.join(said))) + ai.fence('ROWS', '\n'.join(map(line, rows))) + (ai.fence('SIMILAR', '\n'.join(map(line, similar))) if similar else '')), _schema(known)


def work(open_db, lock, job, still, *, ask=None):
    """Do one queued correction. Raises AiError for the worker to try again later."""
    ask = ask or ai.ask
    with lock, open_db() as db:
        row = uploads._row(db, job['id'])
        fix, rows, categories = _fix(row), _rows(db, row), db.categories
        similar, plan, institution = _similar(db, row, rows), uploads.plan_of(db, row['account_id']), db.account(row['account_id'])['institution']
        currency = db.account(row['account_id'])['currency']
        content = uploads._content(row)
    base = {'said': fix['said'], 'at': wealth._now()}
    if len(rows) > MAX_ROWS:
        found = None
        result = {'state': 'failed', 'reply': 'This import has too many transactions to correct in one go. Change them on the Transactions page.'}
    else:
        prompt, schema = _question(rows, similar, fix['said'], row['media'], categories)
        found = ask(prompt, schema)
        reply = ' '.join(found['reply'].split())[:400]
        result = {'state': 'done', 'reply': reply}
        if found['question'].strip():
            result = {'state': 'asks', 'reply': '', 'question': found['question'].strip()[:300], 'options': [o[:80] for o in found['options'] if o.strip()][:4]}
            found = None
    remove, add = [], []
    if found:
        here = {r['id']: r for r in rows}
        others = {r['id']: r for r in similar}
        remove = [_shown(here.get(r['id']) or others[r['id']], why=' '.join(r['why'].split())[:120], **({'similar': True} if r['id'] in others else {})) for r in found['remove'] if r['id'] in here or r['id'] in others]
        if found['reread'] and row['media'] == 'pdf':
            try:
                proposal, _ = reader.read_statement(content, plan, institution, notes=fix['said'], known=True, currency=currency, ask=ask)
                statement = parse_rows({**proposal, 'account_kind': 'credit' if plan in wealth.OWED else 'bank', 'currency': currency}, institution, row['sha256'])
                missing, extra = _difference([r for r in rows if r['id'] not in {x['id'] for x in remove}], statement.flows)
                remove += [_shown(r, why='Not in the new reading of the file') for r in missing]
                add = [vars(f) for f in extra]
                if not remove and not add:
                    result['reply'] = 'I read the file again, and it has exactly the transactions that are here. If one is still wrong, say which one and what it should be.'
            except reader.Unread as error:
                result = {'state': 'asks', 'reply': '', 'question': error.question, 'options': error.options} if error.question else {'state': 'failed', 'reply': f'{error}.'}
    with lock, open_db() as db:
        if not still(db, job):
            return
        with db.atomic():
            if found:
                changes = _sort(db, row, rows, found, _reason(fix), 'ai')
                result['changes'] = changes
                if result['state'] == 'done' and (remove or add):
                    result = {**result, 'state': 'proposed', 'remove': remove, 'add': add}
                elif result['state'] == 'done' and not changes and not result['reply']:
                    result['reply'] = 'I found nothing to change. Say which transaction is wrong and what it should be.'
            _store(db, job['id'], {**base, **result})


def give_up(db, upload_id, message):
    _store(db, upload_id, {**_fix(uploads._row(db, upload_id)), 'state': 'failed', 'reply': message})
