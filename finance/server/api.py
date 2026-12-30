"""finance-api service: the ledger's owning process inside the `finance` Compose project.

HTTP on the internal Docker network only, never published: GET /health, and the POST routes in routes.py.
A background thread refreshes public prices when FINANCE_QUOTES=on (tickers only); another reads the Gmail of
people who connected it, once a day, while the admin has Gmail import on for them.
On start it creates or upgrades the ledger schema if needed, after a backup.
Every POST needs `Authorization: Bearer <token>` (FINANCE_API_TOKEN_FILE). The web app calls these
only after checking who is signed in, and passes the signed-in user for the audit reason.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
from pathlib import Path
import threading

from finance.ledger.database import NOT_INITIALIZED, LedgerDB, default_db
from finance.ledger import pg
from finance.household import logins, owners, settings
from finance.sorting import transaction_review
from finance.networth import quotes
from finance.household.groups import GroupError
from finance.networth.wealth import WealthError
from finance.sorting.overrides import OverrideError
from finance.ledger.schema import LATEST_VERSION as SCHEMA_VERSION
from . import backups
from .routes import handle

MAX_BODY = 64 * 1024
MAX_IMAGE_BODY = 3 * 1024 * 1024  # /accounts/image, /groups/photo and /brands/save carry one base64 image (up to 2 MB)
MAX_UPLOAD_BODY = 11 * 1024 * 1024  # 8 MB in base64
WRITE_LOCK = threading.Lock()


def health(path=None):
    """Open the ledger read-only and report whether it is usable. Never raises."""
    try:
        url = pg.resolve(path if path else None, create=False)
    except ValueError:
        return 503, {'status': 'error', 'reason': 'ledger missing'}
    try:
        connection = pg.connect(url)
        try:
            connection.execute("SET statement_timeout = '5s'")
            has_schema = connection.execute("SELECT 1 FROM pg_tables WHERE schemaname='public' AND tablename='schema_migrations'").fetchone()
            version = connection.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0] if has_schema else None
            if version != SCHEMA_VERSION:
                return 503, {'status': 'error', 'reason': f'unsupported schema {version}' if version else 'ledger missing'}
            connection.execute('SELECT COUNT(*) FROM transactions').fetchone()
        finally:
            connection.close()
    except pg.DatabaseError as error:
        return 503, {'status': 'error', 'reason': f'database: {error.__class__.__name__}'}
    result = {'status': 'ok', 'schema': version}
    directory = os.environ.get('FINANCE_BACKUP_DIR', '').strip()
    return 200, {**result, 'backup': backups.backup_status(directory)} if directory else result


def _token():
    file = os.environ.get('FINANCE_API_TOKEN_FILE', '').strip()
    if not file:
        return None
    try:
        token = Path(file).read_text(encoding='utf-8').strip()
    except OSError:
        return None
    return token if len(token) >= 32 else None


def prepare_ledger(path=None):
    """Upgrade the ledger schema at startup, taking a consistent backup first.

    An empty database stays empty (health reports it) until `finance ledger init` fills it, except in a ready-made
    install (FINANCE_CREATE_LEDGER=on), where the first start makes the ledger."""
    try:
        db = LedgerDB(path, create=False, upgrade=False)
    except ValueError as error:
        if str(error) == NOT_INITIALIZED and os.environ.get('FINANCE_CREATE_LEDGER', '').strip() == 'on':
            LedgerDB(path).close()  # refuses a database with anything else in it
            print('[finance-api] made an empty ledger', flush=True)
            return None
        print(f'[finance-api] no ledger yet ({error}); serving health only', flush=True)
        return None
    with db:
        version = db.schema_version()
        if version >= SCHEMA_VERSION:
            return None
        backups = os.environ.get('FINANCE_BACKUP_DIR', '').strip() or None
        backup = db.backup(backups)
        db.upgrade_schema()
        return {'from': version, 'to': SCHEMA_VERSION, 'backup': str(backup)}


class Handler(BaseHTTPRequestHandler):
    server_version = 'finance-api'
    sys_version = ''

    def _send(self, status, body):
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path != '/health':
            self._send(404, {'error': 'not found'})
            return
        self._send(*health())

    def do_POST(self):
        token = _token()
        supplied = self.headers.get('Authorization', '')
        if not token or not hmac.compare_digest(supplied.encode(), f'Bearer {token}'.encode()):
            self._send(401, {'error': 'unauthorized'})
            return
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0 or length > {'/accounts/image': MAX_IMAGE_BODY, '/groups/photo': MAX_IMAGE_BODY, '/brands/save': MAX_IMAGE_BODY, '/uploads/add': MAX_UPLOAD_BODY}.get(self.path, MAX_BODY):
            self._send(400, {'error': 'body required (max 64 KiB; images 3 MiB; statements 8 MB)'})
            return
        try:
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            self._send(400, {'error': 'invalid JSON'})
            return
        try:
            if self.path == '/services/test':  # only asks an outside service, which can take a while
                status, result = handle(self.path, body)
            elif self.path.startswith('/login/'):  # hashing a password must not hold up everyone else's changes
                status, result = handle(self.path, body, lock=WRITE_LOCK)
            else:
                with WRITE_LOCK:
                    status, result = handle(self.path, body)
        except owners.AccessError as error:
            status, result = 403, {'error': str(error)}
        except (OverrideError, GroupError, WealthError, ValueError) as error:  # incl. AccountSettingsError
            status, result = 422, {'error': str(error)}
        except pg.psycopg.errors.OperationalError as error:
            status, result = 503, {'error': f'ledger busy, retry ({error.__class__.__name__})'}
        self._send(status, result)

    def log_message(self, format, *args):  # health probes would flood the logs
        if self.command == 'POST':
            super().log_message(format, *args)


def show_setup_code():
    """While nobody has a password, print the code that makes the first one. Each start makes a new code."""
    if not logins.enabled():
        return
    try:
        with LedgerDB(default_db(), create=False, upgrade=False) as db:
            code = logins.setup_code(db)
    except ValueError:
        return  # no ledger yet; prepare_ledger said so
    if code:
        print(f'[finance-api] Nobody can sign in yet. Open the app and enter this setup code (it works once, for {logins.INVITE_DAYS} days): {code}', flush=True)


def load_settings():
    try:
        with LedgerDB(default_db(), create=False, upgrade=False) as db:
            settings.load(db)
    except ValueError:
        pass  # no ledger yet; prepare_ledger said so


def main():
    upgraded = prepare_ledger()
    load_settings()
    if upgraded:
        print(f"[finance-api] ledger schema {upgraded['from']} -> {upgraded['to']}; backup {upgraded['backup']}", flush=True)
    show_setup_code()
    quotes.start_background(default_db(), WRITE_LOCK)
    backups.start_backups(WRITE_LOCK)
    from finance.mail.google_mail import start_daily
    start_daily(default_db(), WRITE_LOCK)
    from finance.statements.pipeline import start_worker
    start_worker(default_db(), WRITE_LOCK)
    transaction_review.start_worker(default_db(), WRITE_LOCK)
    host = os.environ.get('FINANCE_API_HOST', '0.0.0.0')
    port = int(os.environ.get('FINANCE_API_PORT', '8000'))
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == '__main__':
    main()
