"""What happens to a statement after upload (docs/statements.md).

  read        a built-in parser when one fits exactly, otherwise the AI, whatever the bank (finance/statements/reader.py);
              when it gets stuck the person is asked, and the answer goes into the next try
  account     whose statement it is (finance/statements/identify.py); asked when unsure
  check       the rows must add up to the statement's balances
  categorize  the person's rules, merchants seen before, Jev, then the AI for what's left
  questions   what nobody could place; the person's answer can become a rule, so it is asked once

Jev and the AI run only while the admin has AI parsing on for that person. Without it the same questions are
asked, just without a guess. Work happens in one background thread; the ledger lock is never held while waiting
for an outside service, and an answer for a file that changed meanwhile is thrown away.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import threading

from finance.household import admin
from finance.services import ai, vault
from . import corrections, identify, uploads
from finance.networth import wealth
from finance.sorting.categorize import PERSONAL
from finance.sorting.categories import STARTING
from .reader import Unread, read_statement
from finance.ledger.storage import canonical, prompt

CONFIDENT = 0.85
MERCHANTS_PER_CALL = 60
MAX_TRIES = 3
PERSONAL_OPTIONS = ['C0001', 'C0012', 'internal_transfer']  # what e-transfers usually are (housing, a partner); no AI involved
STEPS = ('read', 'account', 'check', 'categorize', 'questions')
KIND_TEXT = {'internal_transfer': "Moving money between the person's own accounts; not spending", 'income': 'Money earned or received',
             'card_settlement': 'Paying off a credit card; not spending'}


# --- steps the person sees --------------------------------------------------------------

def _step(db, upload_id, key, state, detail=''):
    """state: running, waiting, done, failed or skipped. Later steps are dropped, since they start over."""
    row = db.connection.execute('SELECT steps_json FROM statement_uploads WHERE id=?', (upload_id,)).fetchone()
    steps = [s for s in json.loads(row[0]) if STEPS.index(s['key']) < STEPS.index(key)]
    steps.append({'key': key, 'state': state, 'detail': detail, 'at': wealth._now()})
    db.connection.execute('UPDATE statement_uploads SET steps_json=? WHERE id=?', (canonical(steps), upload_id))


def _plural(n, word):
    return f'{n} {word}{"" if n == 1 else "s"}'


# --- deciding what has to be done -------------------------------------------------------

def advance(db, upload_id):
    """After a file was read: queue what AI must do, or finish without it. Returns the upload as shown."""
    row = uploads._row(db, upload_id)
    allowed = admin.allowed(db, row['person_id'], 'ai_parsing') and ai.configured()
    detail = json.loads(row['detail_json'])
    db.connection.execute('UPDATE statement_uploads SET job=NULL, job_id=NULL, job_tries=0, job_after=NULL WHERE id=?', (upload_id,))
    if row['status'] == 'unreadable':
        if allowed and row['media'] == 'pdf' and detail.get('ai_can'):
            _step(db, upload_id, 'read', 'running', 'The AI is reading it')
            _queue(db, upload_id)
        else:
            _step(db, upload_id, 'read', 'failed', row['reason'])
    elif row['status'] == 'needs_columns':
        _step(db, upload_id, 'read', 'waiting', 'Needs you to match the columns')
    elif row['status'] == 'needs_account':
        _step(db, upload_id, 'read', 'done', _found_text(detail.get('found') or {}))
        _step(db, upload_id, 'account', 'waiting', 'Which account is it for?')
    elif row['status'] == 'problem':
        _step(db, upload_id, 'check', 'failed', row['reason'])
    elif row['status'] == 'ready':
        for other in uploads.waiting_for_pair(db, row) if detail.get('proposal') else ():
            uploads.read(db, other)
            advance(db, other)
        partner = detail.get('with_upload')  # what the other Shakepay statement was waiting for is here now
        if partner and uploads._row(db, partner)['status'] == 'problem' and uploads.read(db, partner)['status'] == 'ready':
            advance(db, partner)
        _read_done(db, upload_id)
        waiting = _unplaced(db, upload_id)
        if waiting and allowed:
            _step(db, upload_id, 'categorize', 'running', f'{_plural(len(waiting), "merchant")} to look up')
            _queue(db, upload_id)
        else:
            _finish(db, upload_id, waiting, {})
    return uploads.public(uploads._row(db, upload_id))


def _found_text(found):
    return ' '.join(p for p in (found.get('bank'), (found.get('name') or '').lower() or None, f'ending {found["endings"][0]}' if found.get('endings') else None) if p) or 'It doesn’t say whose it is'


def account_known(db, person, upload_id):
    """After someone said whose a statement is: go on with it, and with others the answer also settles."""
    result = advance(db, upload_id)
    for other in uploads.without_account(db, person):
        if uploads.read(db, other)['status'] != 'needs_account':
            advance(db, other)
    return result


def _queue(db, upload_id):
    db.connection.execute("UPDATE statement_uploads SET job='queued', job_id=? WHERE id=?", (secrets.token_hex(8), upload_id))


def _read_done(db, upload_id):
    row = uploads._row(db, upload_id)
    detail = json.loads(row['detail_json'])
    count = detail['new'] + detail['existing']
    _step(db, upload_id, 'read', 'done', f'{_plural(count, "transaction")}{", read by AI" if detail.get("ai") else ""}')
    if detail.get('matched'):
        _step(db, upload_id, 'account', 'done', detail['matched'][0].upper() + detail['matched'][1:])
    if detail.get('closing_minor') is None:
        _step(db, upload_id, 'check', 'skipped', 'No balance in the file; two readings agree' if detail.get('ai') else 'No balance in the file to check against')
    else:
        _step(db, upload_id, 'check', 'done', f'Adds up to ${detail["closing_minor"] / 100:,.2f}')


def _unplaced(db, upload_id):
    """New spending nobody has placed, one entry per merchant: largest amount first as the example."""
    groups = defaultdict(list)
    for r in uploads.current_rows(db, upload_id):
        if r['new'] and r['kind'] == 'spending' and not r['category']:
            groups[r['key']].append(r)
    result = []
    for key, rows in groups.items():
        example = max(rows, key=lambda r: abs(r['amount_minor']))
        result.append({'key': key, 'description': example['description'], 'date': example['date'], 'count': len(rows), 'total_minor': sum(r['amount_minor'] for r in rows),
                       'personal': bool(PERSONAL.search(example['description']))})
    return result


def _finish(db, upload_id, unplaced, asked):
    """Write the questions that remain and the summary of who decided what. asked: {key: {question, options}} from the AI."""
    for m in unplaced:
        extra = asked.get(m['key'], {})
        question = extra.get('question') or (f'What was {m["description"]} for?' if m['personal'] else f'What kind of spending is {m["description"]}?')
        new = db.connection.execute('SELECT COALESCE(MAX(id),0)+1 FROM upload_questions').fetchone()[0]
        db.connection.execute("INSERT INTO upload_questions(id,upload_id,merchant_key,question,detail_json,created_at) VALUES(?,?,?,?,?,?) "
                              "ON CONFLICT(upload_id,merchant_key) DO UPDATE SET question=excluded.question, detail_json=excluded.detail_json",
                              (new, upload_id, m['key'], question[:300], canonical({**{k: m[k] for k in ('description', 'date', 'count', 'total_minor', 'personal')},
                                                                                   'options': extra.get('options') or ([o for o in PERSONAL_OPTIONS if o in uploads.KIND_CHOICES or o in db.categories] if m['personal'] else [])}), wealth._now()))
    keys = [m['key'] for m in unplaced]
    db.connection.execute(f"DELETE FROM upload_questions WHERE upload_id=? AND status='open' AND merchant_key NOT IN ({','.join('?' * len(keys)) or 'NULL'})"
                          if keys else "DELETE FROM upload_questions WHERE upload_id=? AND status='open'", (upload_id, *keys))
    uploads.read(db, upload_id)
    counts = defaultdict(int)
    for r in uploads.current_rows(db, upload_id):
        if r['new'] and r['by']:
            counts[r['by']] += 1
    parts = [f'{counts[k]} {text}' for k, text in (('rule', 'by your rules'), ('seen', 'like before'), ('jev', 'by Jev'), ('ai', 'by AI'), ('you', 'by you')) if counts[k]]
    _step(db, upload_id, 'categorize', 'done', ', '.join(parts) or 'Nothing to sort')
    if keys:
        _step(db, upload_id, 'questions', 'waiting', f'{_plural(len(keys), "question")} for you')
    db.connection.execute('UPDATE statement_uploads SET job=NULL, job_id=NULL, job_after=NULL WHERE id=?', (upload_id,))


# --- answers ----------------------------------------------------------------------------

def answer(db, person, question_id, value, *, remember=False, skip=False, actor='web'):
    """Before import the answer shows in the review; after it, it goes straight onto the imported rows."""
    from finance.sorting.merchants import merchant_key
    from finance.sorting.overrides import new_rule, override
    from finance.sorting.rules import DbRules, save_rule_at
    row = db.connection.execute('SELECT * FROM upload_questions WHERE id=?', (question_id,)).fetchone() if isinstance(question_id, int) else None
    if not row:
        raise uploads.UploadError('This question is gone')
    upload = uploads.owned(db, person, row['upload_id'])
    if row['status'] == 'answered' and upload['status'] == 'imported':
        raise uploads.UploadError('This was already answered; change it on the transaction')
    detail = json.loads(row['detail_json'])
    with db.atomic():
        if skip:
            db.connection.execute("UPDATE upload_questions SET status='skipped', answered_at=? WHERE id=?", (wealth._now(), question_id))
        else:
            kind, category = uploads.choice(db, value)
            db.connection.execute("UPDATE upload_questions SET status='answered', answer=?, remembered=?, answered_at=? WHERE id=?",
                                  (category or kind, int(bool(remember)), wealth._now(), question_id))
            if remember:
                rules = DbRules(db, upload['person_id'])
                save_rule_at(db, upload['person_id'], None, new_rule(detail['description'], kind, category, 'Answered on a statement upload'), rules.sha(), actor=actor)
            if upload['status'] == 'imported':
                ids = [t['id'] for t in uploads.open_transactions(db, upload['account_id'], json.loads(upload['detail_json']).get('source_ids', []))
                       if merchant_key(t['description']) == row['merchant_key']]
                if ids:
                    override(db, ids, kind=kind, category=category, reason=f'Answered on statement upload (web: {actor})')
        left = questions_left(db, upload['id'])
        if upload['status'] == 'ready':
            uploads.read(db, upload['id'])
    return {'id': upload['id'], 'left': left}


def questions_left(db, upload_id):
    """The questions step after one was answered."""
    left = db.connection.execute("SELECT COUNT(*) FROM upload_questions WHERE upload_id=? AND status='open'", (upload_id,)).fetchone()[0]
    _step(db, upload_id, 'questions', 'waiting' if left else 'done', f'{_plural(left, "question")} for you' if left else 'All answered')
    return left


def tell(db, upload_id, text):
    """What the person said about a statement the AI got stuck on: kept with the file, and it is read again."""
    row, note = uploads._row(db, upload_id), ' '.join(str(text or '').split())[:300]
    if not note:
        raise uploads.UploadError('Write an answer first')
    detail = json.loads(row['detail_json'])
    if row['status'] != 'unreadable' or row['job'] or not detail.get('ai_can'):
        raise uploads.UploadError('This upload is not waiting for an answer')
    asked = (detail.pop('ask', None) or {}).get('question')
    detail['notes'] = [*detail.get('notes', []), f'{asked} {note}' if asked else note][-5:]
    db.connection.execute('UPDATE statement_uploads SET detail_json=? WHERE id=?', (canonical(detail), upload_id))
    return advance(db, upload_id)


def stop_waiting(db, upload_id):
    """Go on without the AI: what it hasn't placed becomes a plain question."""
    row = uploads._row(db, upload_id)
    if row['job'] and row['status'] == 'imported':
        corrections.give_up(db, upload_id, 'Stopped. Nothing was changed.')
    elif row['job'] and row['status'] == 'ready':
        _finish(db, upload_id, _unplaced(db, upload_id), {})
    elif row['job']:
        db.connection.execute('UPDATE statement_uploads SET job=NULL, job_id=NULL WHERE id=?', (upload_id,))
        _step(db, upload_id, 'read', 'failed', row['reason'])
    return uploads.public(uploads._row(db, upload_id))


def switched_on(db, person):
    """AI was just turned on for someone: pick up the files that were waiting for it."""
    for (upload_id,) in db.connection.execute("SELECT id FROM statement_uploads WHERE person_id=? AND status='unreadable' AND job IS NULL ORDER BY id", (person,)).fetchall():
        advance(db, upload_id)


# --- the AI's two jobs ------------------------------------------------------------------

def meanings(categories):
    """{choice: what it means} for the AI: every budget category by name, then the types that aren't spending."""
    return {**categories.meanings(), **KIND_TEXT}


def place(merchants, *, currency='CAD', categories=STARTING, jev=None, ask=ai.ask):
    """({key: {choice, by}}, {key: {question, options}}) for merchants no rule knows. People's names never leave here."""
    placed, asked = {}, {}
    open_ = [m for m in merchants if not m['personal']]
    if jev and open_:
        from finance.services.jev import JevError, evaluate_many
        try:
            found = evaluate_many({m['key']: {'merchant': ai.mask(m['key']), 'description': ai.mask(' '.join(m['description'].split())), 'amount': f'{m["total_minor"] / 100:.2f}',
                                              'currency': currency} for m in open_}, categories.questions(prompt('transaction_category')), client=jev, workers=4)
            for key, evaluation in found.items():
                sure = categories.from_jev(evaluation.answers.get('category'), CONFIDENT)
                if sure:
                    placed[key] = {'choice': sure, 'by': 'jev'}
        except JevError as error:
            print(f'[finance-api] jev skipped: {error}', flush=True)  # the AI takes all of them instead
    open_ = [m for m in open_ if m['key'] not in placed]
    known = meanings(categories)
    choices = list(known)
    stored = lambda name: name if name in KIND_TEXT else categories.resolve(name)
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['merchants'], 'properties': {'merchants': {'type': 'array', 'items': {
        'type': 'object', 'additionalProperties': False, 'required': ['id', 'answer', 'choice', 'options', 'question'],
        'properties': {'id': {'type': 'integer'}, 'answer': {'type': 'string', 'enum': ['decide', 'ask']}, 'choice': {'type': 'string', 'enum': choices},
                       'options': {'type': 'array', 'items': {'type': 'string', 'enum': choices}}, 'question': {'type': 'string'}}}}}}
    for start in range(0, len(open_), MERCHANTS_PER_CALL):
        batch = open_[start:start + MERCHANTS_PER_CALL]
        listed = '\n'.join(json.dumps({'id': i, 'description': ai.mask(' '.join(m['description'].split())), 'times': m['count'], 'total': f'{m["total_minor"] / 100:.2f}', 'date': m['date']},
                                      ensure_ascii=False) for i, m in enumerate(batch))
        answers = ask(ai.instructions('statement_categories') + '\n'.join(f'- {k}: {v}' for k, v in known.items()) + '\n' + ai.fence('MERCHANTS', listed), schema)
        for a in answers['merchants']:
            if not 0 <= a['id'] < len(batch) or a['choice'] not in choices:
                continue
            key = batch[a['id']]['key']
            if a['answer'] == 'decide':
                placed[key] = {'choice': stored(a['choice']), 'by': 'ai'}
            else:
                options = list(dict.fromkeys([a['choice'], *(o for o in a['options'] if o in choices)]))[:4]
                options = [stored(o) for o in options]
                asked[key] = {'question': ' '.join(a['question'].split()), 'options': options}
    return placed, asked


# --- the worker -------------------------------------------------------------------------

def _claim(db, now=None):
    now = (now or datetime.now(timezone.utc)).isoformat()
    row = db.connection.execute("SELECT u.* FROM statement_uploads u WHERE u.job='queued' AND (u.job_after IS NULL OR u.job_after<=?) ORDER BY u.id LIMIT 1", (now,)).fetchone()
    if not row:
        return None
    if not admin.allowed(db, row['person_id'], 'ai_parsing'):  # switched off since
        stop_waiting(db, row['id'])
        return None
    db.connection.execute("UPDATE statement_uploads SET job='running', job_tries=job_tries+1 WHERE id=?", (row['id'],))
    if row['status'] == 'imported':
        return dict(row)
    _step(db, row['id'], 'read' if row['status'] == 'unreadable' else 'categorize', 'running',
          'The AI is reading it' if row['status'] == 'unreadable' else 'Looking up merchants')
    return dict(row)


def _still(db, job):
    row = db.connection.execute("SELECT 1 FROM statement_uploads WHERE id=? AND job_id=? AND job='running'", (job['id'], job['job_id'])).fetchone()
    return bool(row) and admin.allowed(db, job['person_id'], 'ai_parsing')


def _later(db, job, error):
    """Put a job back: until ChatGPT is connected, until its limit resets, or for another try; then give up politely."""
    step = 'read' if job['status'] == 'unreadable' else 'categorize'
    waits = {'not_connected': (1, 'Waiting for the admin to connect ChatGPT'), 'limit': (30, 'The ChatGPT plan reached its limit; trying again soon')}
    if error.code in waits or job['job_tries'] + 1 < MAX_TRIES:
        minutes, text = waits.get(error.code, (1, 'The AI had a problem; trying again'))
        after = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
        db.connection.execute("UPDATE statement_uploads SET job='queued', job_after=?, job_tries=job_tries-? WHERE id=?", (after, int(error.code in waits), job['id']))
        if job['status'] != 'imported':
            _step(db, job['id'], step, 'waiting', text)
    elif job['status'] == 'imported':
        corrections.give_up(db, job['id'], 'The AI had a problem, and nothing was changed. Try again.')
    else:
        stop_waiting(db, job['id'])


def run_next(open_db, lock, *, ask=ai.ask, jev=None):
    """Do one queued job. Returns whether there was one."""
    with lock, open_db() as db:
        job = _claim(db)
        if not job:
            return False
        if job['status'] == 'imported':
            pass
        elif job['status'] == 'unreadable':
            content, account, before = uploads._content(job), job['account_id'], json.loads(job['detail_json'])
            plan, institution, currency = (uploads.plan_of(db, account), db.account(account)['institution'], db.account(account)['currency']) if account else (None, None, None)
        else:
            merchants, categories = _unplaced(db, job['id']), db.categories
            currency = db.account(job['account_id'])['currency']
            key = vault.get(db, 'typesafe-key') if os.environ.get('FINANCE_SECRETS_KEY_FILE') else os.environ.get('TYPESAFE_API_KEY')
    try:
        if job['status'] == 'imported':
            corrections.work(open_db, lock, job, _still, ask=ask)
            return True
        if job['status'] == 'unreadable':
            asked = {}
            try:
                (proposal, about), problem = read_statement(content, plan, institution, notes=before.get('notes', ()), known=bool(account), currency=currency, ask=ask), None
                about['endings'] = list(dict.fromkeys([*((before.get('found') or {}).get('endings') or []), *about['endings']]))[:4]
            except Unread as error:
                proposal, problem, asked = None, str(error), {'ask': {'question': error.question, 'options': error.options}} if error.question else {}
            except ValueError as error:
                proposal, problem = None, str(error)
            with lock, open_db() as db:
                if not _still(db, job):
                    return True
                if proposal:
                    try:
                        uploads.propose(db, job['id'], proposal, about)
                    except ValueError as error:
                        problem = str(error)
                if problem:
                    uploads._save(db, job['id'], 'unreadable', reason=problem, detail={**{k: v for k, v in before.items() if k in ('found', 'matched', 'notes')}, 'ai_can': True, **asked})
                    db.connection.execute('UPDATE statement_uploads SET job=NULL, job_id=NULL WHERE id=?', (job['id'],))
                    _step(db, job['id'], 'read', 'failed', problem)
                else:
                    advance(db, job['id'])
            return True
        if jev is None and key:
            from finance.services.jev import JevClient
            jev = JevClient(Path(os.environ.get('FINANCE_PRIVATE_DIR') or '/tmp') / 'Uploads' / 'jev-cache', api_key=key)
        placed, asked = place(merchants, currency=currency, categories=categories, jev=jev, ask=ask)
        with lock, open_db() as db:
            if _still(db, job):
                row = uploads._row(db, job['id'])
                detail = json.loads(row['detail_json'])
                detail['suggestions'] = {**detail.get('suggestions', {}), **placed}
                db.connection.execute('UPDATE statement_uploads SET detail_json=? WHERE id=?', (canonical(detail), job['id']))
                _finish(db, job['id'], _unplaced(db, job['id']), asked)
    except ai.AiError as error:
        with lock, open_db() as db:
            if _still(db, job):
                _later(db, job, error)
    except Exception as error:  # one bad file never stops the others; details stay out of the page
        print(f'[finance-api] statement job {job["id"]} failed: {error.__class__.__name__}', flush=True)
        with lock, open_db() as db:
            if _still(db, job):
                _later(db, job, ai.AiError('failed'))
    return True


def start_worker(path, lock, interval=2):
    """One thread for statements first, then names for merchants that have none (finance/sorting/autoname.py)."""
    from finance.sorting.autoname import Namer
    from finance.ledger.database import LedgerDB
    namer = Namer()

    def open_db():
        return LedgerDB(path, create=False, upgrade=False)

    def loop():
        import time
        restarted = False
        while True:
            busy = False
            try:
                if not restarted:  # a restart in the middle of a job starts it again
                    with lock, open_db() as db:
                        db.connection.execute("UPDATE statement_uploads SET job='queued' WHERE job='running'")
                    restarted = True
                busy = ai.configured() and run_next(open_db, lock)
                busy = busy or namer.run(open_db, lock)
            except Exception as error:
                print(f'[finance-api] statement worker: {error.__class__.__name__}', flush=True)
            if not busy:
                time.sleep(interval)

    thread = threading.Thread(target=loop, name='statements', daemon=True)
    thread.start()
    return thread
