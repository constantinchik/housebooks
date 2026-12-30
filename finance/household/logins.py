"""Signing in with a name and password, for installs without Authentik (FINANCE_AUTH=password; docs/household.md).

Nobody can sign up. A person gets in with a one-time code: the setup code that finance-api prints while nobody has a
password yet, an invite from the admin, or a new code for someone who forgot their password. The code lets them choose
the password themselves, so the admin never knows it.

The web app keeps a session's random token in a cookie and asks the database whose it is on every request
(finance_session), so signing out or pausing someone counts at once.

Hashing a password takes a moment on purpose. It runs outside `lock` (the ledger's write lock), and few at a time.
"""
from contextlib import nullcontext
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
import unicodedata

from finance.networth import wealth
from finance.networth.wealth import WealthError
from . import settings
from .admin import require_admin
from .owners import LOGIN, OWNER, AccessError, acting_person

SESSION_DAYS = 30
INVITE_DAYS = 7
RESET_DAYS = 1
MIN_PASSWORD = 10
MAX_PASSWORD = 200
USERNAME = re.compile(r'[\w][\w.@+-]{1,59}')
ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'  # no I, L, O or U: easy to read from a log and type
CODE_LENGTH = 20  # 100 random bits
BAD_CODE = "This code doesn't work. It may have been used, replaced or run out; ask for a new one."

# scrypt: 32 MB and about a tenth of a second per guess.
_N, _R, _P = 2 ** 15, 8, 3
_hashing = threading.BoundedSemaphore(2)


def enabled():
    return os.environ.get('FINANCE_AUTH', '').strip() == 'password'


# --- passwords -----------------------------------------------------------------------

def _scrypt(password, salt, n, r, p):
    if not _hashing.acquire(timeout=10):
        raise WealthError('Too many people are signing in right now; try again in a moment')
    try:
        return hashlib.scrypt(unicodedata.normalize('NFKC', password).encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)
    finally:
        _hashing.release()


def hash_password(password):
    salt = os.urandom(16)
    return f'scrypt${_N}${_R}${_P}${salt.hex()}${_scrypt(password, salt, _N, _R, _P).hex()}'


def matches(password, stored):
    _, n, r, p, salt, digest = stored.split('$')
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p)).hex(), digest)


# Compared with when nobody has the name, so the answer takes as long as for a wrong password.
_NOBODY = f'scrypt${_N}${_R}${_P}${"00" * 16}${"00" * 32}'


def _new_password(value, username):
    if not isinstance(value, str) or len(value) < MIN_PASSWORD:
        raise WealthError(f'Use at least {MIN_PASSWORD} characters for the password')
    if len(value) > MAX_PASSWORD:
        raise WealthError(f'Use at most {MAX_PASSWORD} characters for the password')
    if value.casefold().strip() == username or len(set(value)) < 4:
        raise WealthError('This password is too easy to guess')
    return value


def clean_username(value):
    name = unicodedata.normalize('NFKC', value).strip().casefold() if isinstance(value, str) else ''
    if not USERNAME.fullmatch(name):
        raise WealthError('A sign-in name has 2 to 60 letters, digits or . _ - + @, without spaces')
    return name


# --- waiting after wrong guesses -----------------------------------------------------

class Throttle:
    """After 5 wrong tries for one name each further try has to wait, 30 seconds at first and up to 15 minutes.
    A try counts before it is checked, so many at once don't get around it. Kept in memory: a restart forgets it."""
    FREE, FIRST, LONGEST, KEEP, MOST = 5, 30, 900, 86400, 10000

    def __init__(self, clock=time.monotonic):
        self.clock, self.tries, self.lock = clock, {}, threading.Lock()

    def start(self, key):
        with self.lock:
            now = self.clock()
            count, until, _ = self.tries.pop(key, (0, 0, 0))
            waiting = until - now
            if waiting <= 0:
                count += 1
                until = now + min(self.LONGEST, self.FIRST * 2 ** min(count - self.FREE, 10)) if count >= self.FREE else 0
            self.tries[key] = (count, until, now)
            for old in [k for k, v in self.tries.items() if v[2] < now - self.KEEP][:100]:
                del self.tries[old]
            while len(self.tries) > self.MOST:
                del self.tries[next(iter(self.tries))]
        if waiting > 0:
            wait = f'{round(waiting) or 1} seconds' if waiting < 90 else f'{round(waiting / 60)} minutes'
            raise WealthError(f'Too many wrong tries. Wait {wait}, then try again.')

    def clear(self, key):
        with self.lock:
            self.tries.pop(key, None)


throttle = Throttle()


# --- sessions ------------------------------------------------------------------------

def _sha(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _open_session(db, person):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.connection.execute('DELETE FROM login_sessions WHERE expires_at<=?', (now,))
    db.connection.execute('INSERT INTO login_sessions(token_sha256,person_id,created_at,expires_at) VALUES(?,?,?,?)',
                          (_sha(token), person, wealth._now(), now + SESSION_DAYS * 86400))
    return {'token': token, 'max_age': SESSION_DAYS * 86400}


def sign_in(db, lock, username, password):
    wrong = WealthError("That name and password don't match")
    if not isinstance(password, str) or not 0 < len(password) <= MAX_PASSWORD:
        raise wrong
    try:
        name = clean_username(username)
    except WealthError:
        raise wrong from None
    throttle.start(name)
    row = db.connection.execute('SELECT l.person_id, l.password_hash, p.active FROM logins l JOIN people p ON p.id=l.person_id WHERE l.username=?', (name,)).fetchone()
    if not matches(password, row['password_hash'] if row else _NOBODY) or not row:
        raise wrong
    throttle.clear(name)
    if not row['active']:
        raise WealthError("Your access is paused. Your data is kept; ask your household's admin to turn it back on.")
    with lock, db.atomic():
        # The password may have been changed while this one was being checked.
        if not db.connection.execute('SELECT 1 FROM logins WHERE person_id=? AND password_hash=?', (row['person_id'], row['password_hash'])).fetchone():
            raise wrong
        return _open_session(db, row['person_id'])


def sign_out(db, lock, token):
    with lock:
        db.connection.execute('DELETE FROM login_sessions WHERE token_sha256=?', (_sha(token if isinstance(token, str) else ''),))
    return {'signed_out': True}


def sign_out_others(db, lock, person, token):
    """End every other session of the person; `token` is the one to keep."""
    with lock:
        ended = db.connection.execute('DELETE FROM login_sessions WHERE person_id=? AND token_sha256<>?',
                                      (person, _sha(token if isinstance(token, str) else ''))).rowcount
    return {'ended': ended}


def change_password(db, lock, person, current, new, token):
    row = db.connection.execute('SELECT username, password_hash FROM logins WHERE person_id=?', (person,)).fetchone()
    if not row:
        raise WealthError("You don't sign in with a password")
    _new_password(new, row['username'])
    key = f'change {person}'  # not the sign-in name's own count: that one anybody can use up
    throttle.start(key)
    if not isinstance(current, str) or len(current) > MAX_PASSWORD or not matches(current, row['password_hash']):
        raise WealthError("The current password isn't right")
    throttle.clear(key)
    hashed = hash_password(new)
    with lock, db.atomic():
        if not db.connection.execute('UPDATE logins SET password_hash=?, changed_at=? WHERE person_id=? AND password_hash=?',
                                     (hashed, wealth._now(), person, row['password_hash'])).rowcount:
            raise WealthError('The password was changed somewhere else meanwhile')
        db.connection.execute('DELETE FROM login_links WHERE person_id=?', (person,))
        db.connection.execute('DELETE FROM login_sessions WHERE person_id=? AND token_sha256<>?', (person, _sha(token if isinstance(token, str) else '')))
        wealth._event(db, person, 'login', person, 'password', {}, 'web')
    return {'changed': True}


# --- one-time codes ------------------------------------------------------------------

def clean_code(value):
    """As typed: any case, with or without dashes, O for 0 and I or L for 1."""
    text = value.upper() if isinstance(value, str) and len(value) <= 100 else ''
    return re.sub(r'[^0-9A-Z]', '', text).translate(str.maketrans('OIL', '011'))


def _make_code(db, days, *, person=None, name=None, by=None):
    code = ''.join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    expires = int(time.time()) + days * 86400
    db.connection.execute('INSERT INTO login_links(code_sha256,person_id,display_name,created_by,created_at,expires_at) VALUES(?,?,?,?,?,?)',
                          (_sha(code), person, name, by, wealth._now(), expires))
    return {'code': '-'.join(code[i:i + 5] for i in range(0, CODE_LENGTH, 5)), 'days': days}


def setup_code(db):
    """A fresh code for the first person while nobody has a password; None afterwards."""
    with db.atomic():
        if db.connection.execute('SELECT 1 FROM logins').fetchone():
            return None
        return new_code(db, OWNER, days=INVITE_DAYS)['code']


def new_code(db, person, *, by=None, days=RESET_DAYS):
    """A code with which someone who exists chooses a password. It replaces the person's earlier codes; their
    password and sessions stay as they are until it is used."""
    with db.atomic():
        wealth._person(db, person)
        if not db.connection.execute('SELECT 1 FROM people WHERE id=? AND active=1', (person,)).fetchone():
            raise WealthError('Resume this person first')
        db.connection.execute('DELETE FROM login_links WHERE person_id=?', (person,))
        wealth._event(db, person, 'login', person, 'code', {'by': by}, 'web' if by else 'cli')
        return _make_code(db, days, person=person, by=by)


def invite(db, lock, admin, name):
    with lock, db.atomic():
        require_admin(db, admin)
        return _make_code(db, INVITE_DAYS, name=wealth._text(name, 'Their name', 60, False), by=admin)


def cancel(db, lock, admin, link):
    with lock, db.atomic():
        require_admin(db, admin)
        if not isinstance(link, str) or not db.connection.execute('DELETE FROM login_links WHERE code_sha256=?', (link,)).rowcount:
            raise WealthError('This invite was already used or cancelled')
    return {'cancelled': True}


def _find(db, code):
    row = db.connection.execute(
        'SELECT k.code_sha256, k.person_id, k.created_by, COALESCE(p.display_name, k.display_name) AS name, l.username FROM login_links k '
        'LEFT JOIN people p ON p.id=k.person_id LEFT JOIN logins l ON l.person_id=k.person_id '
        'WHERE k.code_sha256=? AND k.expires_at>? AND COALESCE(p.active, 1)=1', (_sha(clean_code(code)), int(time.time()))).fetchone()
    if not row:
        raise WealthError(BAD_CODE)
    return row


def look_up(db, code):
    """What the page behind a code asks for."""
    row = _find(db, code)
    first = not db.connection.execute('SELECT 1 FROM logins').fetchone()
    return {'name': row['name'], 'username': row['username'], 'first': first}


def accept(db, lock, code, *, name=None, username=None, password=None, timezone=None):
    """Use a code: choose a password (and at first a name), and be signed in. Earlier sessions of the person end."""
    row = _find(db, code)
    login = row['username'] or clean_username(username)
    _new_password(password, login)
    shown = None if row['username'] else wealth._text(name or row['name'], 'Your name', 60, False)
    hashed = hash_password(password)
    with lock, db.atomic():
        row = _find(db, code)  # it may have been used meanwhile
        person, now = row['person_id'], wealth._now()
        if not db.connection.execute('SELECT 1 FROM logins').fetchone():
            settings.first_zone(db, timezone)
        if db.connection.execute('SELECT 1 FROM logins WHERE username=? AND person_id IS DISTINCT FROM ?', (login, person)).fetchone():
            raise WealthError('Someone already signs in with this name; choose another')
        if person is None:
            person = wealth.add_person(db, shown, actor='web')
        elif shown:
            wealth.set_person(db, person, display_name=shown, actor='web')
        db.connection.execute('INSERT INTO logins(person_id,username,password_hash,created_at,changed_at) VALUES(?,?,?,?,?) '
                              'ON CONFLICT(person_id) DO UPDATE SET password_hash=excluded.password_hash, changed_at=excluded.changed_at',
                              (person, login, hashed, now, now))
        db.connection.execute('DELETE FROM login_sessions WHERE person_id=?', (person,))
        db.connection.execute('DELETE FROM login_links WHERE code_sha256=? OR person_id=?', (row['code_sha256'], person))
        wealth._event(db, person, 'login', person, 'accept', {'by': row['created_by']}, 'web')
        session = _open_session(db, person)
    settings.load(db)
    throttle.clear(login)
    return session


# --- the web app's routes ------------------------------------------------------------

def handle(db, route, body, lock=None):
    """POST /login/*. The first four need no signed-in person: they are how someone becomes one."""
    lock = lock or nullcontext()
    if not enabled():
        raise AccessError('Signing in with a password is off')
    if route == '/login/sign-in':
        return sign_in(db, lock, body.get('username'), body.get('password'))
    if route == '/login/sign-out':
        return sign_out(db, lock, body.get('token'))
    if route == '/login/look-up':
        return look_up(db, body.get('code'))
    if route == '/login/accept':
        return accept(db, lock, body.get('code'), name=body.get('name'), username=body.get('username'), password=body.get('password'), timezone=body.get('timezone'))
    if not str(body.get('subject') or '').startswith(LOGIN):
        raise AccessError('Unknown sign-in')
    person = acting_person(db, body)
    if route == '/login/password':
        return change_password(db, lock, person, body.get('current'), body.get('new'), body.get('token'))
    if route == '/login/sign-out-others':
        return sign_out_others(db, lock, person, body.get('token'))
    if route == '/login/invite':
        return invite(db, lock, person, body.get('name'))
    if route == '/login/code':
        with lock:
            require_admin(db, person)
            return new_code(db, body.get('person_id'), by=person)
    if route == '/login/cancel':
        return cancel(db, lock, person, body.get('link'))
    raise WealthError(f'Unknown route {route}')
