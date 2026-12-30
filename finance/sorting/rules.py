"""Each person's categorization rules, stored in the ledger (schema 16).

The document has the same shape as the old private known-transactions JSON file
({"about": ..., "rules": [...]}) and is validated by merchants.validate_rules on every write.
A rule applies to the transactions of the person who owns it (the account's main owner).
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from .merchants import validate_rules
from finance.ledger.storage import canonical

EMPTY = {'about': 'Categorization rules: first match wins.', 'rules': []}


def _text(document):
    return json.dumps(document, ensure_ascii=False, indent=2, sort_keys=False) + '\n'


class DbRules:
    """One person's rules document, usable wherever the rules file was (overrides.preview_rule/save_rule)."""

    def __init__(self, db, person_id):
        self.db, self.person_id = db, person_id

    def _stored(self):
        row = self.db.connection.execute('SELECT document_json FROM rule_sets WHERE person_id=?', (self.person_id,)).fetchone()
        return row[0] if row else None

    def document(self):
        stored = self._stored()
        return json.loads(stored) if stored else json.loads(json.dumps(EMPTY))

    def sha(self):
        return hashlib.sha256((self._stored() or '').encode()).hexdigest()

    def write(self, document, *, actor='web', action='set'):
        document = self.db.categories.rules(document)
        validate_rules(document)  # never store an invalid document
        text = _text(document)
        now = datetime.now(timezone.utc).isoformat()
        with self.db.atomic():
            self.db.connection.execute(
                'INSERT INTO rule_sets(person_id,document_json,updated_at) VALUES(?,?,?) '
                'ON CONFLICT(person_id) DO UPDATE SET document_json=excluded.document_json, updated_at=excluded.updated_at',
                (self.person_id, text, now))
            self.db.connection.execute(
                'INSERT INTO wealth_events(person_id,entity,entity_id,action,payload_json,created_at) VALUES(?,?,?,?,?,?)',
                (self.person_id, 'rules', self.person_id, action, canonical({'rules': len(document.get('rules', [])), 'actor': actor}), now))


def import_file(db, person_id, path, *, actor='cli'):
    """Replace a person's rules with a known-transactions JSON file (validated first)."""
    document = json.loads(Path(path).expanduser().read_text(encoding='utf-8'))
    DbRules(db, person_id).write(document, actor=actor, action='import')
    return {'person_id': person_id, 'rules': len(document.get('rules', []))}


def remove_rule(db, person_id, index, expected_sha, *, actor='web'):
    """Remove one rule by position; refuses if the rules changed since they were shown."""
    store = DbRules(db, person_id)
    if store.sha() != expected_sha:
        raise ValueError('The rules changed since you opened them; reload and try again')
    document = store.document()
    rules = document.get('rules', [])
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(rules):
        raise ValueError('Unknown rule')
    removed = rules.pop(index)
    store.write(document, actor=actor, action='remove')
    return {'removed': removed, 'sha256': store.sha()}


def account_owners(db, accounts):
    """The main owner of each account (largest share, then lowest person id)."""
    result = {}
    for account in accounts:
        row = db.connection.execute('SELECT person_id FROM account_owners WHERE account_id=? ORDER BY share_bp DESC, person_id LIMIT 1',
                                    (account,)).fetchone()
        result[account] = row[0] if row else 'P0001'
    return result


def documents_for_accounts(db, accounts):
    """{account: its owner's rules document}, for statement imports (JSON, so plans hash it)."""
    owners = account_owners(db, sorted(set(accounts)))
    documents = {person: DbRules(db, person).document() for person in set(owners.values())}
    return {account: documents[person] for account, person in owners.items()}


def accounts_of(db, person_id):
    """Accounts whose main owner is this person (whose rules categorize them)."""
    accounts = [r[0] for r in db.connection.execute('SELECT DISTINCT account_id FROM account_owners ORDER BY account_id')]
    return [a for a, owner in account_owners(db, accounts).items() if owner == person_id]


# --- editing in Settings ----------------------------------------------------------------

def _checked(rule):
    if not isinstance(rule, dict):
        raise ValueError('Unknown rule')
    clean = {k: ' '.join(v.split()) if isinstance(v, str) else v for k, v in rule.items() if v not in (None, '')}
    if 'pattern' in clean:
        import re
        clean['pattern'] = str(rule['pattern']).strip()
        if len(clean['pattern']) > 200:
            raise ValueError('That pattern is too long')
        try:
            re.compile(clean['pattern'])
        except re.error as error:
            raise ValueError(f'That pattern is not valid: {error}') from None
    clean.setdefault('reason', 'Added in Settings')
    validate_rules({'rules': [clean]})
    return clean


def _current(db, person_id, expected_sha):
    store = DbRules(db, person_id)
    if store.sha() != expected_sha:
        raise ValueError('The rules changed since you opened them; reload and try again')
    return store, store.document()


def save_rule_at(db, person_id, index, rule, expected_sha, *, actor='web'):
    """Add a rule at the top (index None; it wins over broader ones below) or replace one."""
    store, document = _current(db, person_id, expected_sha)
    rules, clean = document.setdefault('rules', []), _checked(rule)
    if clean.get('account') and clean['account'] not in accounts_of(db, person_id):
        raise ValueError('Choose one of your own accounts')
    if index is None:
        rules.insert(0, clean)
    elif isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(rules):
        raise ValueError('Unknown rule')
    else:
        rules[index] = clean
    store.write(document, actor=actor, action='add' if index is None else 'edit')
    return {'sha256': store.sha()}


def move_rule(db, person_id, index, to, expected_sha, *, actor='web'):
    store, document = _current(db, person_id, expected_sha)
    rules = document.get('rules', [])
    if any(isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(rules) for i in (index, to)):
        raise ValueError('Unknown rule')
    rules.insert(to, rules.pop(index))
    store.write(document, actor=actor, action='move')
    return {'sha256': store.sha()}


def test_rule(db, person_id, rule, index=None):
    """What a rule would match in the person's transactions, and how many an earlier rule already takes."""
    from .merchants import match_rule
    compiled = validate_rules({'rules': [_checked(rule)]})
    before = validate_rules({'rules': DbRules(db, person_id).document().get('rules', [])[:index or 0]})
    accounts = accounts_of(db, person_id)
    if not accounts:
        return {'count': 0, 'taken': 0, 'examples': []}
    found, taken = [], 0
    for row in db.connection.execute(f"SELECT account_id,date,description,amount_minor,currency FROM transactions WHERE account_id IN ({','.join('?' * len(accounts))}) "
                                     'ORDER BY date DESC, id DESC', accounts):
        if match_rule(compiled, row['description'], row['account_id']):
            found.append(row)
            taken += bool(match_rule(before, row['description'], row['account_id']))
    return {'count': len(found), 'taken': taken, 'examples': [
        {'date': r['date'], 'description': ' '.join(r['description'].split()), 'amount_minor': r['amount_minor'], 'currency': r['currency']} for r in found[:5]]}


def apply_rules(db, person_id, *, apply=False, only=None):
    """Re-categorize a person's own transactions with their rules (no AI). Choices they made by hand always stay.
    only: limit the changes to these transactions (a fresh import leaves older rows alone)."""
    from .categorize import apply_categories, plan_categories
    accounts = accounts_of(db, person_id)
    if not accounts:
        return {'changes': 0, 'uncategorized': 0, 'examples': []}
    plan = plan_categories(db, validate_rules(DbRules(db, person_id).document()), accounts=accounts)
    if only is not None:
        plan['changes'] = [c for c in plan['changes'] if c['id'] in only]
    result = {'changes': len(plan['changes']), 'uncategorized': sum(g['rows'] for g in plan['unknown']),
              'examples': [{'description': ' '.join(c['description'].split()), 'to': db.categories.name(c['to']['category']) or c['to']['kind']} for c in plan['changes'][:5]]}
    if apply:
        apply_categories(db, plan)
    return result
