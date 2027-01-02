"""How each account looks and when its statements are due (schema 17), edited in the app.

Replaces the private accounts.json. Image paths are relative to the private folder; uploads are
stored content-addressed under AccountImages/ (PNG, JPEG, WebP; SVG only from the old config,
served sandboxed by the web). Accounts are created here too, owned by the person who adds them.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from finance.mail.purchase_import import photo_format
from finance.ledger import currencies
from finance.ledger.sources import archive_bytes
from finance.ledger.storage import canonical

TYPES = ('chequing', 'savings', 'credit_card', 'prepaid_card', 'wallet', 'investment', 'other')
PLANS = ('CASH', 'CASH_ON_HAND', 'CARD', 'PREPAID_CARD', 'CRYPTO', 'TFSA', 'FHSA', 'RRSP', 'GROUP_RRSP', 'NONREG', 'LOAN')
FIELDS = ('display_name', 'type', 'color', 'sort_order', 'online_banking', 'statements_from', 'statement_every', 'archived')
CARD_PLANS = ('CARD', 'PREPAID_CARD')
IMAGE_KINDS = {'logo': 'logo', 'logo-dark': 'logo_dark', 'card': 'card_art'}
MAX_IMAGE_BYTES = 2 * 1024 * 1024


class AccountSettingsError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


def _event(db, person_id, account_id, action, payload, actor):
    db.connection.execute('INSERT INTO wealth_events(person_id,entity,entity_id,action,payload_json,created_at) VALUES(?,?,?,?,?,?)',
                          (person_id, 'account_settings', account_id, action, canonical({**payload, 'actor': actor}), _now()))


def _clean(fields):
    unknown = set(fields) - set(FIELDS)
    if unknown:
        raise AccountSettingsError(f'Unknown account settings: {", ".join(sorted(unknown))}')
    clean = {}
    for key, value in fields.items():
        if value in (None, ''):
            clean[key] = 0 if key == 'archived' else None
            continue
        if key == 'display_name':
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 80:
                raise AccountSettingsError('A name is 1 to 80 characters')
            clean[key] = ' '.join(value.split())
        elif key == 'type':
            if value not in TYPES:
                raise AccountSettingsError('Unknown account type')
            clean[key] = value
        elif key == 'color':
            if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{3,8}', value):
                raise AccountSettingsError('Colour is a hex value like #005daa')
            clean[key] = value
        elif key == 'sort_order':
            if isinstance(value, bool) or not isinstance(value, int) or not -1000 <= value <= 1000:
                raise AccountSettingsError('Order is a whole number')
            clean[key] = value
        elif key == 'online_banking':
            if not isinstance(value, str) or not re.fullmatch(r'https://[^\s@]+', value) or len(value) > 300:
                raise AccountSettingsError('The sign-in link must be an https address')
            clean[key] = value
        elif key == 'statements_from':
            if not isinstance(value, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', value):
                raise AccountSettingsError('First statement month is YYYY-MM')
            clean[key] = value
        elif key == 'statement_every':
            if value not in (1, 2, 3, 4, 6, 12):
                raise AccountSettingsError('Statements come every 1, 2, 3, 4, 6 or 12 months')
            clean[key] = value
        elif key == 'archived':
            if not isinstance(value, bool):
                raise AccountSettingsError('Archived is true or false')
            clean[key] = int(value)
    return clean


def set_settings(db, person_id, account_id, fields, *, actor='web'):
    """Change some settings of an account (None or "" clears one). Returns the fields changed."""
    clean = _clean(fields)
    with db.atomic():
        db.account(account_id)
        if any(clean.get(k) is not None for k in ('statements_from', 'statement_every')):
            plan = db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (account_id,)).fetchone()
            if plan and plan[0] == 'CASH_ON_HAND':
                raise AccountSettingsError('Cash on hand has no statement schedule')
        db.connection.execute('INSERT INTO account_settings(account_id,updated_at) VALUES(?,?) ON CONFLICT DO NOTHING', (account_id, _now()))
        if clean:
            db.connection.execute(f'UPDATE account_settings SET {", ".join(f"{k}=?" for k in clean)}, updated_at=? WHERE account_id=?',
                                  (*clean.values(), _now(), account_id))
        _event(db, person_id, account_id, 'set', clean, actor)
    return sorted(clean)


def set_card_kind(db, person_id, account_id, plan, *, actor='web'):
    """Switch a card between credit (CARD: limits, utilization) and prepaid (PREPAID_CARD). Returns True if it changed."""
    if plan not in CARD_PLANS:
        raise AccountSettingsError('A card is a credit card or a prepaid card')
    with db.atomic():
        db.account(account_id)
        current = db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (account_id,)).fetchone()
        if not current or current[0] not in CARD_PLANS:
            raise AccountSettingsError('Only a card can switch between credit and prepaid')
        if current[0] == plan:
            return False
        db.connection.execute('UPDATE account_plans SET plan=? WHERE account_id=?', (plan, account_id))
        _event(db, person_id, account_id, 'set', {'plan': plan}, actor)
    return True


# What already says an amount in the account's currency.
KEPT_AMOUNTS = ('transactions', 'statement_documents', 'account_balances', 'value_snapshots', 'credit_limits', 'account_flows', 'asset_openings')


def set_currency(db, person_id, account_id, currency, *, actor='web'):
    """The currency an account is kept in, while nothing is in it yet: amounts are never reinterpreted. Returns True if it changed."""
    if currency not in currencies.MONEY:
        raise AccountSettingsError('Choose a currency from the list')
    with db.atomic():
        if db.account(account_id)['currency'] == currency:
            return False
        if any(db.connection.execute(f'SELECT 1 FROM {table} WHERE account_id=? LIMIT 1', (account_id,)).fetchone() for table in KEPT_AMOUNTS):
            raise AccountSettingsError('This account already has amounts in its currency. Add another account for the other one')
        db.connection.execute('UPDATE accounts SET currency=? WHERE id=?', (currency, account_id))
        _event(db, person_id, account_id, 'set', {'currency': currency}, actor)
    return True


def save_image(db, person_id, account_id, kind, data, root, *, actor='web'):
    """Store an uploaded logo or card image and point the account at it."""
    if kind not in IMAGE_KINDS:
        raise AccountSettingsError('Unknown image kind')
    if not isinstance(data, bytes) or len(data) > MAX_IMAGE_BYTES:
        raise AccountSettingsError('Images are up to 2 MB')
    detected = photo_format(data)
    if not detected:
        raise AccountSettingsError('Upload a PNG, JPEG or WebP image')
    sha = hashlib.sha256(data).hexdigest()
    relative = f'AccountImages/{sha}.{detected[0]}'
    archive_bytes(Path(root) / relative, data, sha, root=Path(root))
    with db.atomic():
        db.account(account_id)
        db.connection.execute('INSERT INTO account_settings(account_id,updated_at) VALUES(?,?) ON CONFLICT DO NOTHING', (account_id, _now()))
        db.connection.execute(f'UPDATE account_settings SET {IMAGE_KINDS[kind]}=?, updated_at=? WHERE account_id=?', (relative, _now(), account_id))
        _event(db, person_id, account_id, 'image', {'kind': kind, 'sha256': sha}, actor)
    return relative


def remove_image(db, person_id, account_id, kind, *, actor='web'):
    if kind not in IMAGE_KINDS:
        raise AccountSettingsError('Unknown image kind')
    with db.atomic():
        db.connection.execute(f'UPDATE account_settings SET {IMAGE_KINDS[kind]}=NULL, updated_at=? WHERE account_id=?', (_now(), account_id))
        _event(db, person_id, account_id, 'image', {'kind': kind, 'removed': True}, actor)


def _slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')[:40] or 'account'


def create_account(db, person_id, name, institution, plan, *, account_type=None, currency=None, actor='web'):
    """A new account owned by `person_id`, with a readable unique id. Returns the id."""
    from finance.networth import wealth
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise AccountSettingsError('A name is 1 to 80 characters')
    if currency is not None and currency not in currencies.MONEY:
        raise AccountSettingsError('Choose a currency from the list')
    if plan not in PLANS:
        raise AccountSettingsError('Unknown account kind')
    if plan == 'CASH_ON_HAND':
        institution, account_type = 'cash', None
    elif plan in CARD_PLANS:
        account_type = None  # the card kind says how it is shown
    elif not isinstance(institution, str) or not 1 <= len(institution.strip()) <= 60:
        raise AccountSettingsError('An institution is 1 to 60 characters')
    base = _slug(f'{institution} {name}' if plan != 'CASH_ON_HAND' else f'physical cash {name}')
    if re.fullmatch(r'cash-on-hand-[a-z]{3}-p\d{4,}', base):
        base = f'{base}-account'
    account_id, n = base, 2
    while db.connection.execute('SELECT 1 FROM accounts WHERE id=? OR namespace=?', (account_id, account_id)).fetchone():
        account_id, n = f'{base}-{n}', n + 1
    with db.atomic():
        institution_id = re.sub(r'[^A-Za-z0-9._-]+', '-', institution.strip()).strip('-.') or 'bank'
        db.add_account(account_id, institution_id, account_id, ' '.join(name.split()), currency)
        db.connection.execute('DELETE FROM account_owners WHERE account_id=?', (account_id,))  # add_account defaults to the owner
        db.connection.execute('INSERT INTO account_owners(account_id,person_id,share_bp) VALUES(?,?,10000)', (account_id, person_id))
        wealth.set_plan(db, account_id, plan, actor=actor)
        set_settings(db, person_id, account_id, {'display_name': ' '.join(name.split()), 'type': account_type} if account_type else
                     {'display_name': ' '.join(name.split())}, actor=actor)
    return account_id


def import_config(db, path, *, actor='cli'):
    """Load the old accounts.json once: every known field of every existing account."""
    document = json.loads(Path(path).expanduser().read_text(encoding='utf-8'))
    accounts = document.get('accounts', {}) if isinstance(document, dict) else {}
    keys = {'displayName': 'display_name', 'type': 'type', 'color': 'color', 'order': 'sort_order', 'onlineBanking': 'online_banking',
            'statementsFrom': 'statements_from', 'statementEvery': 'statement_every'}
    images = {'logo': 'logo', 'logoDark': 'logo_dark', 'cardArt': 'card_art'}
    imported, skipped = [], []
    with db.atomic():
        for account_id, config in accounts.items():
            if not db.connection.execute('SELECT 1 FROM accounts WHERE id=?', (account_id,)).fetchone():
                skipped.append(account_id)
                continue
            owner = db.connection.execute('SELECT person_id FROM account_owners WHERE account_id=? ORDER BY share_bp DESC, person_id LIMIT 1',
                                          (account_id,)).fetchone()
            set_settings(db, owner[0] if owner else 'P0001', account_id, {keys[k]: v for k, v in config.items() if k in keys}, actor=actor)
            for key, column in images.items():
                value = config.get(key)
                if isinstance(value, str) and value and not value.startswith('/') and '..' not in Path(value).parts:
                    db.connection.execute(f'UPDATE account_settings SET {column}=? WHERE account_id=?', (value, account_id))
            imported.append(account_id)
    return {'imported': imported, 'skipped': skipped}
