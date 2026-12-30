"""Who may change what (docs/household.md).

Reads are limited by the database itself (row-level security on the web role). Writes go
through finance-api, which owns the tables and so is not limited by those policies: every write
route checks here that the acting person may edit the rows it touches.

The acting person comes from the request: the web sends the signed-in `subject` (Authentik's user id, or
`login:<person id>` for a password sign-in; `auth_off` in local development); CLI and agent callers may send `actor_person`. A request
with none of these acts as the owner (P0001), as before multi-user.
"""
OWNER = 'P0001'
LOGIN = 'login:'  # the subject of a password sign-in (schema 33)


class AccessError(ValueError):
    """The acting person may not change these rows (HTTP 403)."""


def acting_person(db, body):
    if body.get('auth_off') is True:
        return db.connection.execute('SELECT MIN(id) FROM people').fetchone()[0]
    subject = body.get('subject')
    if subject is not None:
        if not isinstance(subject, str) or not subject:
            raise AccessError('Unknown sign-in')
        if subject.startswith(LOGIN):
            row = db.connection.execute('SELECT p.id FROM people p JOIN logins l ON l.person_id=p.id WHERE p.id=? AND p.active=1',
                                        (subject.removeprefix(LOGIN),)).fetchone()
        else:
            row = db.connection.execute('SELECT id FROM people WHERE authentik_sub=? AND active=1', (subject,)).fetchone()
        if not row:
            raise AccessError("Your sign-in isn't linked to a person in the ledger")
        return row[0]
    person = body.get('actor_person')
    if person is not None:
        if not isinstance(person, str) or not db.connection.execute('SELECT 1 FROM people WHERE id=?', (person,)).fetchone():
            raise AccessError('Unknown person')
        return person
    return OWNER


def editable_people(db, person):
    """The person, plus everyone who granted them edit access."""
    rows = db.connection.execute("SELECT subject_id FROM access_grants WHERE viewer_id=? AND level='edit'", (person,))
    return {person, *(r[0] for r in rows)}


def editable_accounts(db, person):
    people = sorted(editable_people(db, person))
    marks = ','.join('?' * len(people))
    return {r[0] for r in db.connection.execute(f'SELECT DISTINCT account_id FROM account_owners WHERE person_id IN ({marks})', people)}


def require_person(db, person, subject_person):
    if subject_person not in editable_people(db, person):
        raise AccessError("You can't edit this person's data")


def require_visible(db, person, subject_person):
    """Reads through finance-api: the person themselves, or anyone who granted them view or edit access."""
    if person != subject_person and not db.connection.execute(
            'SELECT 1 FROM access_grants WHERE viewer_id=? AND subject_id=?', (person, subject_person)).fetchone():
        raise AccessError("You can't see this person's data")


def main_owner(db, account_id):
    """The account's main owner (largest share, then lowest id)."""
    row = db.connection.execute('SELECT person_id FROM account_owners WHERE account_id=? ORDER BY share_bp DESC, person_id LIMIT 1',
                                (account_id,)).fetchone()
    return row[0] if row else OWNER


def record_owners(db):
    """{record: person} for receipts with a source: the main owner of the account the first one was filed under.
    A record missing here (entered before sources were kept) belongs to the ledger's owner."""
    return dict(db.connection.execute(
        'SELECT DISTINCT ON (rs.record_id) rs.record_id, o.person_id FROM record_sources rs JOIN sources s ON s.id=rs.source_id '
        'JOIN account_owners o ON o.account_id=s.account_id ORDER BY rs.record_id, rs.source_id, o.share_bp DESC, o.person_id').fetchall())


def require_transactions(db, person, ids):
    """Every id must be a transaction in an account the person may edit."""
    ids = list(ids or [])
    if not ids:
        return
    allowed = editable_accounts(db, person)
    marks = ','.join('?' * len(ids))
    rows = dict(db.connection.execute(f'SELECT id, account_id FROM transactions WHERE id IN ({marks})', ids).fetchall())
    if any(rows.get(i) not in allowed for i in ids if i in rows):
        raise AccessError("You can't edit these transactions")


def editable_transactions(db, person, ids):
    """Only the ids the person may edit (merchant-wide changes never reach other people's rows)."""
    allowed = editable_accounts(db, person)
    ids = list(ids)
    if not ids:
        return []
    marks = ','.join('?' * len(ids))
    owned = {r[0] for r in db.connection.execute(f'SELECT id FROM transactions WHERE id IN ({marks}) AND account_id IN ({",".join("?" * len(allowed)) or "NULL"})',
                                                 [*ids, *sorted(allowed)])}
    return [i for i in ids if i in owned]


def require_groups(db, person, group_ids):
    allowed = editable_people(db, person)
    for group_id in group_ids:
        row = db.connection.execute('SELECT person_id FROM groups WHERE id=?', (group_id,)).fetchone()
        if row and row[0] not in allowed:
            raise AccessError("You can't edit this group")


def transaction_owner(db, transaction_id):
    """The main owner of a transaction's account (largest share, then lowest id)."""
    row = db.connection.execute(
        'SELECT o.person_id FROM transactions t JOIN account_owners o ON o.account_id=t.account_id '
        'WHERE t.id=? ORDER BY o.share_bp DESC, o.person_id LIMIT 1', (transaction_id,)).fetchone()
    return row[0] if row else OWNER


def require_record(db, person, record_id):
    """Purchase evidence is editable when one of its linked charges or its source account is."""
    allowed = editable_accounts(db, person)
    accounts = {r[0] for r in db.connection.execute(
        'SELECT t.account_id FROM links l JOIN transactions t ON t.id=l.transaction_id WHERE l.record_id=? '
        'UNION SELECT s.account_id FROM record_sources rs JOIN sources s ON s.id=rs.source_id WHERE rs.record_id=?',
        (record_id, record_id))}
    if not accounts:  # no source and no charge: the ledger owner's (see record_owners)
        require_person(db, person, OWNER)
    elif not accounts & allowed:
        raise AccessError("You can't edit this purchase")
