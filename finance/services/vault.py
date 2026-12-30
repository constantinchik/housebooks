"""Secrets in the ledger (Google tokens and client, API keys), encrypted with a key file kept outside it.

Backups hold only ciphertext; without FINANCE_SECRETS_KEY_FILE they can't be read, so connections are made again.
"""
import base64
import hashlib
import json
import os
from pathlib import Path

from finance.networth.wealth import _now


class VaultError(ValueError):
    pass


def _cipher():
    from cryptography.fernet import Fernet
    file = os.environ.get('FINANCE_SECRETS_KEY_FILE', '').strip()
    try:
        key = Path(file).read_text(encoding='utf-8').strip() if file else ''
    except OSError:
        key = ''
    if len(key) < 32:
        raise VaultError('Connections are not set up on the server (secrets key missing)')
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def put(db, name, value):
    text = _cipher().encrypt(json.dumps(value).encode()).decode()
    db.connection.execute('INSERT INTO secrets(name,ciphertext,updated_at) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET '
                          'ciphertext=excluded.ciphertext, updated_at=excluded.updated_at', (name, text, _now()))


def get(db, name):
    from cryptography.fernet import InvalidToken
    row = db.connection.execute('SELECT ciphertext FROM secrets WHERE name=?', (name,)).fetchone()
    if not row:
        return None
    try:
        return json.loads(_cipher().decrypt(row[0].encode()))
    except InvalidToken:
        raise VaultError('A saved secret was encrypted with another key; enter it again') from None


def drop(db, name):
    db.connection.execute('DELETE FROM secrets WHERE name=?', (name,))


def has(db, name):
    return bool(db.connection.execute('SELECT 1 FROM secrets WHERE name=?', (name,)).fetchone())
