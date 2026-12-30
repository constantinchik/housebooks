"""People, what the admin lets them use, and who shares with whom (docs/household.md).

The admin decides who may sign in and which features they get. Seeing someone's finances is that person's own
decision: only they add or remove access to their data.
"""
from finance.networth import wealth
from .owners import LOGIN, AccessError
from finance.networth.wealth import WealthError

SWITCHES = ('ai_parsing', 'gmail_import')


def require_admin(db, person):
    if not db.connection.execute('SELECT 1 FROM people WHERE id=? AND is_admin=1 AND active=1', (person,)).fetchone():
        raise AccessError('Only an admin can do this')


def allowed(db, person, switch):
    """Whether a person may use a switched feature right now (jobs check this too, not only the pages)."""
    if switch not in SWITCHES:
        raise WealthError('Unknown feature')
    return bool(db.connection.execute(f'SELECT 1 FROM people WHERE id=? AND active=1 AND {switch}=1', (person,)).fetchone())


def ask_to_join(db, subject, username, name):
    """Someone Authentik let in, without a person yet. Asking again after a dismissal doesn't reopen it."""
    if not isinstance(subject, str) or not 1 <= len(subject) <= 128 or subject.startswith(LOGIN):
        raise AccessError('Unknown sign-in')
    if db.connection.execute('SELECT 1 FROM people WHERE authentik_sub=?', (subject,)).fetchone():
        raise WealthError('This sign-in already belongs to someone; ask the admin if it was paused')
    name = wealth._text(name, 'Your name', 60, False)
    username = username if isinstance(username, str) and 0 < len(username) <= 150 else None
    with db.atomic():
        db.connection.execute('INSERT INTO join_requests(subject,username,display_name,created_at) VALUES(?,?,?,?) '
                              'ON CONFLICT(subject) DO UPDATE SET display_name=excluded.display_name, username=excluded.username',
                              (subject, username, name, wealth._now()))
    return {'asked': True}


def answer_request(db, admin, subject, approve, *, name=None, actor='web'):
    require_admin(db, admin)
    with db.atomic():
        row = db.connection.execute('SELECT username, display_name FROM join_requests WHERE subject=?', (subject,)).fetchone()
        if not row:
            raise WealthError('This request was already answered')
        if not approve:
            db.connection.execute("UPDATE join_requests SET state='dismissed' WHERE subject=?", (subject,))
            return {'dismissed': True}
        person = wealth.add_person(db, name or row['display_name'], authentik_sub=subject, actor=actor)
        db.connection.execute('UPDATE people SET username=? WHERE id=?', (row['username'], person))
        db.connection.execute('DELETE FROM join_requests WHERE subject=?', (subject,))
        return {'person_id': person}


def update_person(db, admin, person, fields, *, actor='web'):
    require_admin(db, admin)
    unknown = set(fields) - {*SWITCHES, 'is_admin', 'active', 'display_name'}
    if unknown or not fields:
        raise WealthError('Nothing to change')
    with db.atomic():
        wealth._person(db, person)
        if person == admin and (fields.get('is_admin') is False or fields.get('active') is False):
            raise WealthError("You can't pause yourself or stop being an admin; another admin has to do it")
        if 'display_name' in fields:
            wealth.set_person(db, person, display_name=fields['display_name'], actor=actor)
        flags = {k: v for k, v in fields.items() if k != 'display_name'}
        if any(not isinstance(v, bool) for v in flags.values()):
            raise WealthError('Switches are on or off')
        for key, value in flags.items():
            db.connection.execute(f'UPDATE people SET {key}=? WHERE id=?', (int(value), person))
        if fields.get('active') is False:  # resuming later doesn't bring old sign-ins or links back
            db.connection.execute('DELETE FROM login_sessions WHERE person_id=?', (person,))
            db.connection.execute('DELETE FROM login_links WHERE person_id=?', (person,))
        wealth._event(db, person, 'person', person, 'admin', {**flags, 'by': admin}, actor)
    return {'person_id': person, 'changed': sorted(fields)}


def share(db, person, viewer, level, *, actor='web'):
    """Let `viewer` see (or edit) `person`'s finances; level None stops it."""
    if viewer == person:
        raise WealthError('You already see your own finances')
    if level is None:
        wealth.revoke(db, viewer, person, actor=actor)
    else:
        if not db.connection.execute('SELECT 1 FROM people WHERE id=? AND active=1', (viewer,)).fetchone():
            raise WealthError('Unknown person')
        wealth.grant(db, viewer, person, level, actor=actor)
    return {'viewer_id': viewer, 'level': level}
