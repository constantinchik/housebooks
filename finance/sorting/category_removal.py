"""Removing a category, moving everything to another one, and undoing either (Admin -> Categories).

Transactions are never deleted: they lose the category or get the other one. Rules for a removed category are deleted,
or follow it. What was there is kept with the removal, so restoring brings it back, except what changed since.
"""
import json

from . import categories as category_list
from finance.household.admin import require_admin
from .overrides import automatic_value, is_overridden, protected_ids
from .rules import DbRules, account_owners
from finance.ledger.storage import canonical, digest
from finance.networth.wealth import WealthError, _event, _now


def _affected(db, identifier):
    """(rows, {person: [(position, rule)]}) that refer to the category."""
    rows = db.connection.execute('SELECT id,account_id,kind,currency,amount_minor FROM transactions WHERE accepted_category=? ORDER BY id', (identifier,)).fetchall()
    rules = {}
    for (person,) in db.connection.execute('SELECT person_id FROM rule_sets ORDER BY person_id').fetchall():
        found = [(i, rule) for i, rule in enumerate(DbRules(db, person).document().get('rules', [])) if rule.get('category') == identifier]
        if found:
            rules[person] = found
    return rows, rules


def _seen(rows, rules):
    return digest([[r['id'] for r in rows], {person: [rule for _, rule in found] for person, found in rules.items()}])


def _questions(db, identifier):
    """Open upload questions that offer it, and waiting uploads whose suggestions or answers use it."""
    asked = [q for q in db.connection.execute("SELECT id,upload_id,status,answer,detail_json FROM upload_questions WHERE status IN ('open','answered')").fetchall()
             if (identifier in json.loads(q['detail_json']).get('options', []) if q['status'] == 'open' else q['answer'] == identifier)]
    uploads = [u for u in db.connection.execute("SELECT id,detail_json FROM statement_uploads WHERE status='ready'").fetchall()
               if any(s['choice'] == identifier for s in (json.loads(u['detail_json']).get('suggestions') or {}).values())]
    return asked, uploads


def _active(db, identifier):
    if identifier not in db.categories:
        raise WealthError('This category is gone. Reload the page')
    return identifier


def preview(db, admin, identifier):
    """What removing it would touch. Of other people only how much, never what."""
    require_admin(db, admin)
    rows, rules = _affected(db, _active(db, identifier))
    owner, protected = account_owners(db, {r['account_id'] for r in rows}), protected_ids(db)
    rows_, mine = [r for r in rows if r['kind'] == 'spending'], [r for r in rows if r['kind'] == 'spending' and owner[r['account_id']] == admin]
    totals = {}
    for r in mine:
        totals[r['currency']] = totals.get(r['currency'], 0) + r['amount_minor']
    asked, uploads = _questions(db, identifier)
    suggested = db.connection.execute("SELECT COUNT(*) FROM transaction_reviews WHERE state='done' AND result_json::jsonb->'type'->>'outcome'='suggested' "
                                      "AND result_json::jsonb->'type'->>'category'=?", (identifier,)).fetchone()[0]
    return {'transactions': len(mine), 'by_hand': sum(r['id'] in protected for r in mine), 'totals': totals, 'rules': [rule for _, rule in rules.get(admin, [])],
            'waiting': sum(q['status'] == 'open' for q in asked) + suggested + len(uploads),
            'others': {'transactions': len(rows_) - len(mine), 'rules': sum(len(found) for person, found in rules.items() if person != admin)}, 'seen': _seen(rows, rules)}


def _write(db, ids, field_from, field_to, reason, origin):
    now = _now()
    db.connection.executemany('UPDATE transactions SET accepted_category=?, status=CASE WHEN kind<>\'spending\' THEN status WHEN ?::text IS NULL THEN \'needs_review\' ELSE \'classified\' END WHERE id=?',
                              [(field_to, field_to, i) for i in ids])
    db.connection.executemany('INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,?,?,?,?,?,?)',
                              [(i, 'accepted_category', canonical(field_from), canonical(field_to), reason, origin, now) for i in ids])


def remove(db, admin, identifier, seen, *, move_to=None, actor='web'):
    """seen: from the preview, so nothing is changed that the admin wasn't told about."""
    require_admin(db, admin)
    with db.atomic():
        category = next((c for c in db.categories.active if c.id == identifier), None) or _active(db, identifier)
        if move_to is not None and (move_to not in db.categories or move_to == identifier):
            raise WealthError('Choose the category to move everything to')
        if len(db.categories.active) == 1:
            raise WealthError('Keep at least one category')
        rows, rules = _affected(db, identifier)
        if _seen(rows, rules) != seen:
            raise WealthError('Something changed since you opened this. Close it and look again')
        c, ids = db.connection, [r['id'] for r in rows]
        removal = c.execute('SELECT COALESCE(MAX(id),0)+1 FROM category_removals').fetchone()[0]
        c.execute('INSERT INTO category_removals VALUES(?,?,?,?,?,NULL)', (removal, identifier, move_to, canonical(rules), _now()))
        kept = [(removal, i, int(is_overridden(db, i, 'accepted_category'))) for i in ids]
        c.executemany('INSERT INTO category_removal_rows(removal_id,transaction_id,by_hand,released,automatic_json) VALUES(?,?,?,?,?)',
                      [(*k, int(bool(move_to)), canonical(automatic_value(db, k[1], 'accepted_category')) if k[2] else None) for k in kept])
        for person, found in rules.items():
            store = DbRules(db, person)
            document, gone = store.document(), {i for i, _ in found}
            document['rules'] = [{**rule, 'category': move_to} if i in gone else rule for i, rule in enumerate(document['rules']) if move_to or i not in gone]
            store.write(document, actor=actor, action='category')
        target = move_to and db.categories.name(move_to)
        _write(db, ids, identifier, move_to, f'{category.name} was moved to {target}' if move_to else f'{category.name} was removed', 'category_moved' if move_to else 'category_removed')
        c.execute('UPDATE categories SET removed_at=?, moved_to=?, updated_at=? WHERE id=?', (_now(), move_to, _now(), identifier))
        c.execute("UPDATE category_checks SET state='closed' WHERE category_id=?", (identifier,))
        again = _uploads(db, identifier, move_to)
        _event(db, admin, 'category', identifier, 'remove', {'moved_to': move_to, 'transactions': len(ids), 'rules': sum(map(len, rules.values()))}, actor)
        db.forget_categories()
        db.monthly()  # reject aggregation overflow before commit
    _read_again(db, again)
    return {'id': identifier, 'transactions': len(ids)}


def _uploads(db, identifier, move_to):
    """Take it out of questions still waiting. Returns the uploads to look at again; a moved one is followed by itself."""
    asked, uploads = _questions(db, identifier)
    again = {u['id'] for u in uploads}
    for q in asked:
        detail = json.loads(q['detail_json'])
        if q['status'] == 'open':
            detail['options'] = list(dict.fromkeys(move_to if o == identifier else o for o in detail['options'] if move_to or o != identifier))
            db.connection.execute('UPDATE upload_questions SET detail_json=? WHERE id=?', (canonical(detail), q['id']))
        elif not move_to and db.connection.execute("SELECT 1 FROM statement_uploads WHERE id=? AND status='ready'", (q['upload_id'],)).fetchone():
            db.connection.execute("UPDATE upload_questions SET status='open', answer=NULL, answered_at=NULL WHERE id=?", (q['id'],))
            again.add(q['upload_id'])
    return again


def _read_again(db, uploads_):
    from finance.statements import pipeline, uploads
    for upload in sorted(uploads_):
        try:
            if not uploads._row(db, upload)['job'] and uploads.read(db, upload)['status'] == 'ready':
                pipeline.advance(db, upload)
        except Exception as error:  # the removal stands; the person can read the file again
            print(f'[finance-api] upload after a removed category: {error.__class__.__name__}', flush=True)


def restore(db, admin, identifier, *, actor='web'):
    """Bring a removed category back with its transactions and rules, except those that changed since."""
    require_admin(db, admin)
    with db.atomic():
        c = db.connection
        category = c.execute('SELECT name FROM categories WHERE id=? AND removed_at IS NOT NULL', (identifier,)).fetchone()
        removal = c.execute('SELECT * FROM category_removals WHERE category_id=? AND restored_at IS NULL ORDER BY id DESC LIMIT 1', (identifier,)).fetchone()
        if not category or not removal:
            raise WealthError('This category is not removed')
        category_list._checked(db, identifier, {'name': category['name']})  # its name may be taken by now
        moved = removal['moved_to']
        rows = c.execute("SELECT h.transaction_id,h.by_hand,h.automatic_json FROM category_removal_rows h JOIN transactions t ON t.id=h.transaction_id WHERE h.removal_id=? "
                         "AND t.accepted_category IS NOT DISTINCT FROM ? AND (SELECT origin FROM corrections x WHERE x.public_id=t.id AND x.field IN ('accepted_category','kind','category_decision') "
                         "ORDER BY x.id DESC LIMIT 1)=? ORDER BY 1", (removal['id'], moved, 'category_moved' if moved else 'category_removed')).fetchall()
        c.execute('UPDATE categories SET removed_at=NULL, moved_to=NULL, updated_at=? WHERE id=?', (_now(), identifier))
        db.forget_categories()
        reason, by_hand = f"{category['name']} was restored", [r for r in rows if r['by_hand'] and not moved]
        _write(db, [r['transaction_id'] for r in rows if moved or not r['by_hand']], moved, identifier, reason, 'category_moved' if moved else 'category_restored')
        for r in by_hand:  # sorted by hand again; clearing it leads back to what was automatic then
            _write(db, [r['transaction_id']], json.loads(r['automatic_json']), identifier, reason, 'human')
        rules = 0
        for person, found in json.loads(removal['rules_json']).items():
            store = DbRules(db, person)
            document = store.document()
            now = document['rules']
            for position, rule in found:
                match = {k: v for k, v in rule.items() if k != 'category'}
                same = next((r for r in now if {k: v for k, v in r.items() if k != 'category'} == match), None)
                if moved and same and same.get('category') == moved:
                    same['category'] = identifier
                elif not moved and not any(r.get('merchant') == rule.get('merchant') and r.get('pattern') == rule.get('pattern') and r.get('account') == rule.get('account') for r in now):
                    now.insert(min(position, len(now)), rule)
                else:
                    continue
                rules += 1
            store.write(document, actor=actor, action='category')
        c.execute('UPDATE category_removals SET restored_at=? WHERE id=?', (_now(), removal['id']))
        c.execute('UPDATE category_removal_rows SET released=1 WHERE removal_id=?', (removal['id'],))
        _event(db, admin, 'category', identifier, 'restore', {'transactions': len(rows), 'rules': rules}, actor)
        db.monthly()
    return {'id': identifier, 'transactions': len(rows), 'rules': rules}


def sort_again(db, person):
    """The person wants the AI to sort what removals left without a category, on their own accounts."""
    from finance.household import admin
    from finance.services import ai
    from . import transaction_review
    from .rules import accounts_of
    if not ai.configured() or not admin.allowed(db, person, 'ai_parsing'):
        raise WealthError('AI is not switched on for you')
    with db.atomic():
        ids = [r[0] for r in db.connection.execute(
            'UPDATE category_removal_rows h SET released=1 FROM transactions t, category_removals c WHERE t.id=h.transaction_id AND c.id=h.removal_id AND c.restored_at IS NULL AND c.moved_to IS NULL '
            'AND h.released=0 AND t.accepted_category IS NULL AND t.account_id=ANY(?) RETURNING t.id', (accounts_of(db, person),)).fetchall()]
        # Asked about before, when the category was still there; without the old answer it is asked again.
        db.connection.execute("DELETE FROM transaction_reviews WHERE state<>'queued' AND transaction_id=ANY(?)", (ids,))
    transaction_review.wake.set()
    return {'count': len(ids)}
