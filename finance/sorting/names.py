"""Names for transactions, kept apart from the imported statement text.

A transaction's own name wins over its merchant's; with neither, the statement text shows. An
empty name removes one. Every change is logged in name_events with its reason.
"""
from datetime import datetime, timezone

from .merchants import merchant_key
from .overrides import OverrideError, _row
from finance.household.owners import transaction_owner

MAX = 120


def _clean(name):
    if name is None:
        return None
    if not isinstance(name, str) or len(name.strip()) > MAX:
        raise OverrideError(f'A name is up to {MAX} characters')
    return " ".join(name.split()) or None


def _log(db, target, target_id, old, new, reason, now, person):
    db.connection.execute('INSERT INTO name_events(target,target_id,old_name,new_name,reason,created_at,person_id) VALUES(?,?,?,?,?,?,?)',
                          (target, target_id, old, new, reason, now, person))


def rename_transactions(db, ids, name, *, reason):
    """Set (or with an empty name, remove) the name of each transaction. Returns the ids changed."""
    clean = _clean(name)
    now = datetime.now(timezone.utc).isoformat()
    changed = []
    with db.atomic():
        for identifier in dict.fromkeys(ids):
            _row(db, identifier)
            old = db.connection.execute('SELECT name FROM transaction_names WHERE transaction_id=?', (identifier,)).fetchone()
            old = old[0] if old else None
            if old == clean:
                continue
            if clean is None:
                db.connection.execute('DELETE FROM transaction_names WHERE transaction_id=?', (identifier,))
            else:
                db.connection.execute('INSERT INTO transaction_names(transaction_id,name,updated_at) VALUES(?,?,?) '
                                      'ON CONFLICT(transaction_id) DO UPDATE SET name=excluded.name, updated_at=excluded.updated_at',
                                      (identifier, clean, now))
            _log(db, 'transaction', identifier, old, clean, reason, now, transaction_owner(db, identifier))
            changed.append(identifier)
    return changed


def rename_merchant(db, identifier, name, *, reason, person='P0001'):
    """Name the merchant of `identifier`: every row from it, now and imported later, shows the name
    unless the row has its own. Returns the merchant key."""
    clean = _clean(name)
    key = merchant_key(_row(db, identifier)['description'])
    now = datetime.now(timezone.utc).isoformat()
    with db.atomic():
        old = db.connection.execute('SELECT name FROM merchant_names WHERE person_id=? AND merchant_key=?', (person, key)).fetchone()
        old = old[0] if old else None
        if old != clean:
            if clean is None:
                db.connection.execute('DELETE FROM merchant_names WHERE person_id=? AND merchant_key=?', (person, key))
            else:
                db.connection.execute('INSERT INTO merchant_names(person_id,merchant_key,name,updated_at) VALUES(?,?,?,?) '
                                      'ON CONFLICT(person_id,merchant_key) DO UPDATE SET name=excluded.name, updated_at=excluded.updated_at',
                                      (person, key, clean, now))
            _log(db, 'merchant', key, old, clean, reason, now, person)
    return {'merchant_key': key, 'changed': old != clean}
