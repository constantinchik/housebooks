"""Weekly backups of the ledger: made, checked, thinned out, and reported in /health."""
from datetime import datetime, timezone
import errno
import os
from pathlib import Path
import threading
import time
from finance.ledger.database import PARTIAL, LedgerDB
from finance.ledger import pg


DAY = 24 * 3600
BACKUP_EVERY_SECONDS = 7 * DAY
# Checked every hour, so a backup a day late means a day of failed attempts.
BACKUP_OVERDUE_SECONDS = 8 * DAY
_backup_error = None


def backup_status(directory, now=None):
    """When the last good backup was made, and why the latest attempt failed. Never raises, and names no paths."""
    now = time.time() if now is None else now
    try:
        existing = sorted(Path(directory).glob('ledger-*.zip'))
        made = existing[-1].stat().st_mtime if existing else None
    except OSError:
        existing, made = [], None
    return {'last_at': datetime.fromtimestamp(made, timezone.utc).isoformat() if made is not None else None,
            'overdue': made is None or now - made > BACKUP_OVERDUE_SECONDS, 'kept': len(existing), 'error': _backup_error}


def _backup_reason(error):
    if isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT):
        return 'The disk is full'
    if isinstance(error, OSError):
        return 'The backup folder can\'t be written'
    if isinstance(error, pg.DatabaseError):
        return 'The database couldn\'t be read'
    return 'The backup didn\'t pass its check'


def _made_at(path):
    """When a backup was made, from its name (a copied file can have a newer date)."""
    try:
        return datetime.strptime(path.name.split('-')[1], '%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)


def thin_backups(root, now):
    """Keep every backup of the last 7 days (one may be from just before an upgrade), then the newest of each week
    for a month, then the newest of each month. Only the app's own ledger-*.zip files are ever removed."""
    kept, removed = set(), []
    for path in sorted(root.glob('ledger-*.zip'), key=_made_at, reverse=True):
        made = _made_at(path)
        age = now - made.timestamp()
        if age <= 7 * DAY:
            continue
        slot = ('week', *made.isocalendar()[:2]) if age <= 31 * DAY else ('month', made.year, made.month)
        if slot in kept:
            path.unlink()
            removed.append(path)
        kept.add(slot)
    return removed


def backup_if_due(directory, path=None, now=None):
    """A logical backup when the newest one is a week old (or missing); then clears the ones no longer needed."""
    root = Path(directory)
    existing = sorted(root.glob('ledger-*.zip')) if root.is_dir() else []
    now = time.time() if now is None else now
    if existing and now - existing[-1].stat().st_mtime < BACKUP_EVERY_SECONDS:
        return None
    for stale in root.glob('ledger-*.zip' + PARTIAL):  # left by a backup that was killed
        if now - stale.stat().st_mtime > 3600:
            stale.unlink(missing_ok=True)
    with LedgerDB(path, create=False, upgrade=False) as db:
        made = db.backup(root)
    thin_backups(root, now)
    return made


def backup_now_if_due(directory, lock, path=None):
    """One turn of the hourly check. A failed backup must never stop the API: it is reported in /health and retried."""
    global _backup_error
    try:
        with lock:
            made = backup_if_due(directory, path)
        if made:
            print(f'[finance-api] backup {made}', flush=True)
        _backup_error = None
    except Exception as error:
        _backup_error = _backup_reason(error)
        print(f'[finance-api] backup failed: {error.__class__.__name__}: {error}', flush=True)


def start_backups(lock, interval=3600):
    directory = os.environ.get('FINANCE_BACKUP_DIR', '').strip()
    if not directory:
        return None

    def loop():
        while True:
            backup_now_if_due(directory, lock)
            time.sleep(interval)

    thread = threading.Thread(target=loop, name='backups', daemon=True)
    thread.start()
    return thread
