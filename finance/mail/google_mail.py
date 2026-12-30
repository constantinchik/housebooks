"""Gmail per person: connect with Google in Settings, then a daily read of purchase and travel emails (Slice 8).

Read-only access. Tokens are encrypted (finance/services/vault.py). A person's mail runs only while the admin has Gmail import
on for them, in their own workspace, time zone and accounts.
"""
import base64
from datetime import datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets as random_secrets
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from finance.household import admin
from finance.services import ai, jev, vault
from finance.household.zone import default_zone
from finance.networth import wealth
from finance.ledger.storage import canonical, private_directory, read_json, write_json

SCOPE = 'https://www.googleapis.com/auth/gmail.readonly'
CONSENT = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN = 'https://oauth2.googleapis.com/token'
REVOKE = 'https://oauth2.googleapis.com/revoke'
RUN_HOUR = 6
FIRST_DAYS = 30


class GoogleError(ValueError):
    code = None  # Google's own word for it, or the HTTP status


def http(url, data=None, headers=None):
    request = Request(url, data=urlencode(data).encode() if data is not None else None, headers=headers or {})
    try:
        with urlopen(request, timeout=20) as response:  # noqa: S310 - fixed Google hosts
            body = response.read(1_000_000)
            return json.loads(body) if body else {}
    except HTTPError as error:
        try:
            code = json.loads(error.read(65536)).get('error')
        except (ValueError, AttributeError):
            code = None
        refused = GoogleError(f'Google refused the request ({code if isinstance(code, str) else error.code})')
        refused.code = code if isinstance(code, str) else error.code
        raise refused from None
    except (URLError, TimeoutError):
        raise GoogleError("Google can't be reached; try again") from None


# --- setup by the admin ----------------------------------------------------------------

def _has_screening_key(db):
    return vault.has(db, 'typesafe-key') or bool(os.environ.get('TYPESAFE_API_KEY'))


def services(db):
    client = vault.get(db, 'google-client') if os.environ.get('FINANCE_SECRETS_KEY_FILE') else None
    return {'google_client_id': client['id'] if client else None,
            'screening_key': _has_screening_key(db)}


def check_client(client_id, client_secret, redirect_uri, *, call=http):
    """Whether Google knows the client: it is asked to exchange a made-up code, and says what it minds first."""
    try:
        call(TOKEN, {'client_id': client_id, 'client_secret': client_secret, 'code': 'check', 'grant_type': 'authorization_code', 'redirect_uri': redirect_uri})
    except GoogleError as error:
        if error.code in ('invalid_client', 'unauthorized_client', 'deleted_client'):
            raise GoogleError("Google doesn't know this client ID and secret. Copy both again, or upload the JSON file.") from None
        if error.code == 'redirect_uri_mismatch':
            raise GoogleError("The redirect URI isn't in your Google client yet. Add it there exactly as shown.") from None
        if error.code != 'invalid_grant':  # that one means: right client, wrong code
            raise


def check_service(db, body):
    """Try a service before its key is saved, or a saved one. Raises with what to do about it."""
    service = body.get('service')
    if service == 'google':
        saved = vault.get(db, 'google-client') or {}
        given = str(body.get('google_client_id') or '').strip()
        client = (given, str(body.get('google_client_secret') or '').strip()) if given else (saved.get('id'), saved.get('secret'))
        if not all(client):
            raise GoogleError('Enter the client ID and the client secret')
        check_client(*client, str(body.get('redirect_uri') or ''))
    elif service == 'jev':
        key = str(body.get('screening_key') or '').strip() or (vault.get(db, 'typesafe-key') if vault.has(db, 'typesafe-key') else os.environ.get('TYPESAFE_API_KEY'))
        if not key:
            raise GoogleError('Enter the key')
        jev.check_key(key)
    elif service == 'chatgpt':
        try:
            ai.check()
        except ai.AiError as error:
            raise ValueError(str(error)) from None
    else:
        raise GoogleError('Unknown service')
    return {'works': True}


def save_services(db, body, *, actor='web'):
    changed = []
    with db.atomic():
        client_id, client_secret, key = (str(body.get(k) or '').strip() for k in ('google_client_id', 'google_client_secret', 'screening_key'))
        if client_id or client_secret:
            if not client_id.endswith('.apps.googleusercontent.com'):
                raise GoogleError('The client ID ends in .apps.googleusercontent.com')
            old = vault.get(db, 'google-client')
            if not client_secret and not (old and old['id'] == client_id):
                raise GoogleError('Enter the client secret too')
            if client_secret:
                vault.put(db, 'google-client', {'id': client_id, 'secret': client_secret})
                changed.append('google')
        if key:
            vault.put(db, 'typesafe-key', key)
            changed.append('screening')
        wealth._event(db, None, 'services', 'services', 'set', {'changed': changed}, actor)
    return {**services(db), 'changed': changed}


def forget_client(db, *, actor='web'):
    """Remove the household's Google client. People's own connections stay and wait: the same client brings them back."""
    with db.atomic():
        vault.drop(db, 'google-client')
        wealth._event(db, None, 'services', 'services', 'set', {'changed': ['google'], 'removed': True}, actor)
    return services(db)


def forget_screening_key(db, *, actor='web'):
    """Remove Jev's key. Mail waits for a new one; statements go to the AI without Jev."""
    with db.atomic():
        vault.drop(db, 'typesafe-key')
        wealth._event(db, None, 'services', 'services', 'set', {'changed': ['screening'], 'removed': True}, actor)
    return services(db)


def ready(db):
    return vault.has(db, 'google-client') and _has_screening_key(db)


# --- connecting ------------------------------------------------------------------------

def _require(db, person):
    if not admin.allowed(db, person, 'gmail_import'):
        raise GoogleError('Gmail import is off for you; ask the admin to switch it on')
    client = vault.get(db, 'google-client')
    if not client:
        raise GoogleError('The admin has to set up Google first (Admin → Connections)')
    return client


def start(db, person, redirect_uri):
    client = _require(db, person)
    parts = urlsplit(redirect_uri if isinstance(redirect_uri, str) else '')
    if not parts.path == '/settings/connections/google' or not (parts.scheme == 'https' or parts.hostname in ('localhost', '127.0.0.1')):
        raise GoogleError('Unexpected return address')
    state, verifier = random_secrets.token_urlsafe(32), random_secrets.token_urlsafe(64)
    vault.put(db, f'google-state:{person}', {'state': state, 'verifier': verifier, 'redirect': redirect_uri,
                                            'expires': (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()})
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return {'url': CONSENT + '?' + urlencode({'client_id': client['id'], 'redirect_uri': redirect_uri, 'response_type': 'code', 'scope': SCOPE,
                                              'access_type': 'offline', 'prompt': 'consent select_account', 'state': state,
                                              'code_challenge': challenge, 'code_challenge_method': 'S256'})}


def finish(db, person, code, state, *, actor='web', call=http):
    client, pending = _require(db, person), vault.get(db, f'google-state:{person}')
    vault.drop(db, f'google-state:{person}')  # one use, whatever happens
    if not pending or not isinstance(state, str) or not random_secrets.compare_digest(state.encode(), pending['state'].encode()) \
            or pending['expires'] < datetime.now(timezone.utc).isoformat():
        raise GoogleError('That connection attempt expired; try again')
    if not isinstance(code, str) or not code:
        raise GoogleError('Google did not confirm access')
    token = call(TOKEN, {'client_id': client['id'], 'client_secret': client['secret'], 'code': code, 'code_verifier': pending['verifier'],
                         'grant_type': 'authorization_code', 'redirect_uri': pending['redirect']})
    if SCOPE not in str(token.get('scope', '')).split():
        raise GoogleError('Gmail access was not allowed on Google’s page; tick the Gmail box and try again')
    if not token.get('refresh_token'):
        raise GoogleError('Google gave only one-time access; try connecting again')
    try:
        email = call('https://gmail.googleapis.com/gmail/v1/users/me/profile', headers={'Authorization': f"Bearer {token['access_token']}"}).get('emailAddress')
    except GoogleError as error:
        if error.code == 403:
            raise GoogleError("The Gmail API isn't switched on in the household's Google project (Admin → Connections)") from None
        raise
    with db.atomic():
        vault.put(db, f'google-token:{person}', token['refresh_token'])
        db.connection.execute(
            "INSERT INTO google_connections(person_id,email,status,run_requested,connected_at) VALUES(?,?,'connected',1,?) "
            "ON CONFLICT(person_id) DO UPDATE SET email=excluded.email, status='connected', run_requested=1, connected_at=excluded.connected_at",
            (person, str(email or 'Google account'), wealth._now()))
        wealth._event(db, person, 'google', person, 'connect', {}, actor)
    return {'email': email}


def disconnect(db, person, *, actor='web', call=http):
    token = None
    try:
        token = vault.get(db, f'google-token:{person}')
    except vault.VaultError:
        pass  # unreadable now; still remove it
    with db.atomic():
        vault.drop(db, f'google-token:{person}')
        db.connection.execute('DELETE FROM google_connections WHERE person_id=?', (person,))
        wealth._event(db, person, 'google', person, 'disconnect', {}, actor)
    revoked = False
    if token:
        try:
            call(REVOKE, {'token': token})
            revoked = True
        except GoogleError:
            pass
    return {'disconnected': True, 'revoked': revoked}


def request_run(db, person):
    _require(db, person)
    if not db.connection.execute("UPDATE google_connections SET run_requested=1 WHERE person_id=? AND status='connected'", (person,)).rowcount:
        raise GoogleError('Connect Google first')
    return {'requested': True}


# --- the daily job ---------------------------------------------------------------------

def _zone(db, person):
    try:
        own = wealth.settings_for(db, person).get('timezone')
        return ZoneInfo(own) if own else default_zone()
    except (ValueError, KeyError):
        return ZoneInfo('UTC')


def due(db, now=None):
    """People to read now: asked for it, or it is past 6:00 their time and today's read hasn't happened."""
    if not ready(db):
        return []  # waits until the admin sets up Google and Jev again
    now = now or datetime.now(timezone.utc)
    people = []
    for row in db.connection.execute("SELECT g.* FROM google_connections g JOIN people p ON p.id=g.person_id "
                                     "WHERE g.status='connected' AND p.active=1 AND p.gmail_import=1 ORDER BY g.person_id"):
        local = now.astimezone(_zone(db, row['person_id']))
        last = datetime.fromisoformat(row['last_run_at']).astimezone(local.tzinfo) if row['last_run_at'] else None
        if row['run_requested'] or (local.hour >= RUN_HOUR and (last is None or last.date() < local.date())):
            people.append(row['person_id'])
    return people


def evidence_account(db, person):
    """Where a person's receipts are filed: where earlier ones are, else a card, else any account that is theirs."""
    row = db.connection.execute(
        "SELECT o.account_id FROM account_owners o JOIN account_plans p ON p.account_id=o.account_id "
        "WHERE o.person_id=? AND NOT EXISTS (SELECT 1 FROM account_owners x WHERE x.account_id=o.account_id AND "
        "(x.share_bp>o.share_bp OR (x.share_bp=o.share_bp AND x.person_id<o.person_id))) "
        "ORDER BY (SELECT COUNT(*) FROM sources s WHERE s.account_id=o.account_id AND s.kind='Evidence') DESC, "
        "CASE p.plan WHEN 'CARD' THEN 0 WHEN 'CASH' THEN 1 ELSE 2 END, o.account_id LIMIT 1", (person,)).fetchone()
    return row[0] if row else None


def workspace(root, person):
    """P0001 continues the older host job's folder and cursor."""
    base = Path(root) / 'Imports' / 'PurchaseMail'
    return private_directory(base if person == 'P0001' else base / person)


def _finish_run(open_db, lock, person, result, status='connected'):
    with lock, open_db() as db:
        db.connection.execute('UPDATE google_connections SET status=?, run_requested=0, last_run_at=?, last_result_json=? WHERE person_id=?',
                              (status, wealth._now(), canonical(result), person))


def run_person(open_db, lock, person, root, *, connect=None, collect=None, now=None):
    """Read one person's new mail. The ledger lock is held only while writing, never while waiting for Google."""
    from .collect import collect_retrying, windows
    from .purchase_import import import_messages
    collect = collect or collect_retrying
    totals = {'checked': 0, 'read': 0, 'items': 0, 'trips': 0, 'review': 0}
    try:
        with lock, open_db() as db:
            client, token, zone, account = vault.get(db, 'google-client'), vault.get(db, f'google-token:{person}'), _zone(db, person), evidence_account(db, person)
            key = vault.get(db, 'typesafe-key') or os.environ.get('TYPESAFE_API_KEY')
        if not account:
            return _finish_run(open_db, lock, person, {'error': 'Add an account first; receipts are matched to its charges'})
        if not key:
            return _finish_run(open_db, lock, person, {'error': 'The admin has to add the email screening key (Admin → Connections)'})
        if not client or not token:
            return _finish_run(open_db, lock, person, {'error': 'Reconnect Google'}, 'expired')
        try:
            credentials = (connect or _credentials)(client, token)
        except GoogleError:
            return _finish_run(open_db, lock, person, {'error': 'Google access expired or was withdrawn'}, 'expired')
        space = workspace(root, person)
        cursor = space / 'cursor.json'
        end = (now or datetime.now(zone)).astimezone(zone).replace(microsecond=0)
        begin = datetime.fromisoformat(read_json(cursor)['until']).astimezone(zone) if cursor.exists() \
            else datetime.combine((end - timedelta(days=FIRST_DAYS)).date(), time.min, zone)
        from finance.services.jev import JevClient
        jev = JevClient(space / 'jev-cache', api_key=key)
        for start_at, until in windows(begin, end):
            with lock, open_db() as db:
                if not admin.allowed(db, person, 'gmail_import') or not vault.has(db, f'google-token:{person}'):
                    return None  # switched off or disconnected while running
            batch, counts = collect(credentials, space, start_at, until, jev=jev)
            totals['checked'] += counts['titles']
            totals['read'] += counts['bodies']
            if counts['bodies']:
                with lock, open_db() as db:
                    added = import_messages(db, batch, Path(root), account, start_at.strftime('%Y-%m'))
                totals['items'] += added['inventory_added']
                totals['trips'] += added['groups_created']
                totals['review'] += added['review_records']
            write_json(cursor, {'until': until.isoformat()})
        return _finish_run(open_db, lock, person, totals)
    except Exception as error:  # one person's failure never stops the others or the API; details stay in the log
        print(f'[finance-api] gmail {person} failed: {error.__class__.__name__}', flush=True)
        return _finish_run(open_db, lock, person, {**totals, 'error': 'The last read stopped early; it continues tomorrow'})


def _credentials(client, token):
    from google.auth.exceptions import RefreshError, TransportError
    from google.auth.transport.requests import Request as AuthRequest
    from google.oauth2.credentials import Credentials
    value = Credentials(token=None, refresh_token=token, token_uri=TOKEN, client_id=client['id'], client_secret=client['secret'], scopes=[SCOPE])
    try:
        value.refresh(AuthRequest())
    except RefreshError as error:
        if 'invalid_grant' in str(error) or 'unauthorized_client' in str(error):  # withdrawn, or given to another client
            raise GoogleError('expired') from None
        raise
    except TransportError:
        raise RuntimeError('Google unreachable') from None
    return value


def start_daily(path, lock, interval=60):
    root = os.environ.get('FINANCE_PRIVATE_DIR', '').strip()
    if not root or not os.environ.get('FINANCE_SECRETS_KEY_FILE', '').strip():
        return None
    from finance.ledger.database import LedgerDB

    def open_db():
        return LedgerDB(path, create=False, upgrade=False)

    def loop():
        import time as clock
        while True:
            try:
                with lock, open_db() as db:
                    people = due(db)
                for person in people:
                    run_person(open_db, lock, person, root)
            except Exception as error:
                print(f'[finance-api] gmail check failed: {error.__class__.__name__}', flush=True)
            clock.sleep(interval)

    thread = threading.Thread(target=loop, name='gmail', daemon=True)
    thread.start()
    return thread
