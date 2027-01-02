"""What the admin chooses for the whole household in the app: time zone, currencies, live prices, AI models, signing out of Authentik.

A choice here wins over the install's own setting (environment). finance-api keeps the choices in memory, because the
code that needs them often has no database at hand: `load` runs at the start and after each change.
"""
import os
import re
from zoneinfo import ZoneInfo, available_timezones

from finance.ledger import currencies
from finance.networth import wealth
from finance.networth.wealth import WealthError
from .admin import require_admin

MODEL = re.compile(r'[a-z0-9][A-Za-z0-9._-]{1,59}')
DEFAULTS = {'timezone': ('FINANCE_TIMEZONE', 'UTC'), 'prices': ('FINANCE_QUOTES', 'off'), 'ai_model': (None, None), 'ai_small_model': (None, None),
            'authentik_sign_out': (None, 'off'), 'currency': (None, currencies.DEFAULT), 'currencies': (None, ''), 'canadian_accounts': (None, '')}
_chosen = {}


def load(db):
    global _chosen
    _chosen = dict(db.connection.execute('SELECT key, value FROM household_settings').fetchall())


def value(key):
    variable, fallback = DEFAULTS[key]
    if key == 'canadian_accounts':  # until someone says: TFSA, FHSA and RRSP belong to a household that counts in Canadian dollars
        fallback = 'on' if value('currency') == 'CAD' else 'off'
    return _chosen.get(key) or (os.environ.get(variable, '').strip() if variable else None) or fallback


def _checked(key, given):
    if key not in DEFAULTS:
        raise WealthError('Unknown setting')
    if given in (None, ''):
        return None  # back to the install's own setting
    if key == 'timezone' and given not in available_timezones():
        raise WealthError('Choose a time zone from the list')
    if key == 'currency' and given not in currencies.MONEY:
        raise WealthError('Choose a currency from the list')
    if key == 'currencies':
        if not isinstance(given, list) or len(given) > 20 or any(c not in currencies.MONEY for c in given):
            raise WealthError('Choose up to 20 currencies from the list')
        return ','.join(sorted(set(given))) or None
    if key in ('prices', 'authentik_sign_out', 'canadian_accounts'):
        if not isinstance(given, bool):
            raise WealthError('This setting is on or off')
        return 'on' if given else 'off'
    if key.startswith('ai_') and not (isinstance(given, str) and MODEL.fullmatch(given)):
        raise WealthError('A model name has letters, digits, dots and dashes')
    return given


def _store(db, changes):
    for key, chosen in changes.items():
        db.connection.execute('DELETE FROM household_settings WHERE key=?', (key,))
        if chosen is not None:
            db.connection.execute('INSERT INTO household_settings(key,value,updated_at) VALUES(?,?,?)', (key, chosen, wealth._now()))


def save(db, person, fields, *, actor='web'):
    if not isinstance(fields, dict) or not fields:
        raise WealthError('Nothing to change')
    changes = {key: _checked(key, given) for key, given in fields.items()}
    with db.atomic():
        require_admin(db, person)
        _store(db, changes)
        wealth._event(db, None, 'household', 'settings', 'set', changes, actor)
    load(db)
    return {key: value(key) for key in DEFAULTS}


def first_zone(db, given):
    """The first person's browser knows the time zone, so nobody has to set it. Never replaces a choice."""
    if value('timezone') == 'UTC' and isinstance(given, str) and given in available_timezones():
        _store(db, {'timezone': given})


def guide_again(db, person, *, actor='web'):
    """Everyone gets the setup guide the next time they open the app."""
    with db.atomic():
        require_admin(db, person)
        shown = db.connection.execute("DELETE FROM person_settings WHERE key='setup_guide'").rowcount
        wealth._event(db, None, 'household', 'setup_guide', 'again', {'people': shown}, actor)
    return {'people': shown}


def zone():
    return ZoneInfo(value('timezone'))
