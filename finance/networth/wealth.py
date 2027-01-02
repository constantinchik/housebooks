"""Net Worth writes (people, plans, room baselines, flows, manual values, next actions,
quotes) and the per-person room summary. Every change is recorded in wealth_events."""
from datetime import date, datetime, timezone
import json
import re

from . import room
from finance.ledger import currencies
from finance.ledger.storage import canonical

PERSON = re.compile(r'^P\d{4,}$')
ACTION = re.compile(r'^A\d{4,}$')
FLOW = re.compile(r'^F\d{4,}$')
SYMBOL = re.compile(r'^[A-Z0-9.\-]{2,16}$')
PLAN_OF_ROOM = {'TFSA': ('TFSA',), 'FHSA': ('FHSA',), 'RRSP': ('RRSP', 'GROUP_RRSP')}
MAX_MINOR = 10**12


class WealthError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


def _date(value, name='date', optional=False):
    if value in (None, '') and optional:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise WealthError(f'{name} must be YYYY-MM-DD') from None


def _minor(value, name='amount', allow_zero=True, allow_negative=False):
    if isinstance(value, bool) or not isinstance(value, int):
        raise WealthError(f'{name} must be a whole number of cents')
    if (value < 0 and not allow_negative) or (value == 0 and not allow_zero) or abs(value) > MAX_MINOR:
        raise WealthError(f'{name} is out of range')
    return value


def _text(value, name, limit, optional=True):
    if value in (None, ''):
        if optional:
            return None
        raise WealthError(f'{name} is required')
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise WealthError(f'{name} is limited to {limit} characters')
    return ' '.join(value.split())


def _event(db, person_id, entity, entity_id, action, payload, actor):
    db.connection.execute('INSERT INTO wealth_events(person_id,entity,entity_id,action,payload_json,created_at) VALUES(?,?,?,?,?,?)',
                          (person_id, entity, entity_id, action, canonical({**payload, 'actor': actor}), _now()))


def _person(db, person_id):
    if not isinstance(person_id, str) or not PERSON.match(person_id) or not db.connection.execute(
            'SELECT 1 FROM people WHERE id=?', (person_id,)).fetchone():
        raise WealthError('Unknown person')
    return person_id


def _owned(db, person_id, account_id):
    if not isinstance(account_id, str) or not db.connection.execute(
            'SELECT 1 FROM account_owners WHERE person_id=? AND account_id=?', (person_id, account_id)).fetchone():
        raise WealthError('Unknown account for this person')
    return account_id


def _next_id(db, table, prefix):
    row = db.connection.execute(f"SELECT MAX(CAST(substr(id,2) AS INTEGER)) FROM {table}").fetchone()
    return f'{prefix}{(row[0] or 0) + 1:04d}'


# --- people and accounts -------------------------------------------------------------

def set_person(db, person_id, *, display_name=None, authentik_sub=None, actor='cli'):
    with db.atomic():
        _person(db, person_id)
        if display_name is not None:
            db.connection.execute('UPDATE people SET display_name=? WHERE id=?', (_text(display_name, 'Name', 60, False), person_id))
        if authentik_sub is not None:
            sub = _text(authentik_sub, 'Authentik subject', 128, True)
            db.connection.execute('UPDATE people SET authentik_sub=? WHERE id=?', (sub, person_id))
        _event(db, person_id, 'person', person_id, 'update', {'display_name': display_name, 'authentik_sub': bool(authentik_sub)}, actor)


def add_person(db, display_name, *, authentik_sub=None, actor='cli'):
    if authentik_sub is not None and (not isinstance(authentik_sub, str) or not 1 <= len(authentik_sub) <= 128):
        raise WealthError('The Authentik user id is 1 to 128 characters')
    with db.atomic():
        if authentik_sub and db.connection.execute('SELECT 1 FROM people WHERE authentik_sub=?', (authentik_sub,)).fetchone():
            raise WealthError('That Authentik user is already linked to a person')
        person_id = _next_id(db, 'people', 'P')
        db.connection.execute('INSERT INTO people(id,display_name,authentik_sub,created_at) VALUES(?,?,?,?)',
                              (person_id, _text(display_name, 'Name', 60, False), authentik_sub or None, _now()))
        _event(db, person_id, 'person', person_id, 'create', {'display_name': display_name}, actor)
        return person_id


def grant(db, viewer_id, subject_id, level='view', *, actor='cli'):
    if level not in ('view', 'edit'):
        raise WealthError('Level must be view or edit')
    with db.atomic():
        _person(db, viewer_id), _person(db, subject_id)
        db.connection.execute('INSERT INTO access_grants(viewer_id,subject_id,level,created_at) VALUES(?,?,?,?) '
                              'ON CONFLICT(viewer_id,subject_id) DO UPDATE SET level=excluded.level', (viewer_id, subject_id, level, _now()))
        _event(db, subject_id, 'grant', viewer_id, 'set', {'level': level}, actor)


def revoke(db, viewer_id, subject_id, *, actor='cli'):
    """Stop `viewer_id` seeing (or editing) `subject_id`'s data."""
    with db.atomic():
        if not db.connection.execute('DELETE FROM access_grants WHERE viewer_id=? AND subject_id=?', (viewer_id, subject_id)).rowcount:
            raise WealthError('No such grant')
        _event(db, subject_id, 'grant', viewer_id, 'revoke', {}, actor)


def add_account(db, account_id, institution, name, plan, *, person_id='P0001', share_bp=10000, opened_on=None,
                first_fhsa_year=None, employer=None, match_cap_minor=None, currency=None, actor='cli'):
    with db.atomic():
        _person(db, person_id)
        if not db.connection.execute('SELECT 1 FROM accounts WHERE id=?', (account_id,)).fetchone():
            db.add_account(account_id, institution, account_id, name, _money(currency) if currency else None)
        db.connection.execute('INSERT INTO account_owners(account_id,person_id,share_bp) VALUES(?,?,?) ON CONFLICT DO NOTHING',
                              (account_id, person_id, share_bp))
        set_plan(db, account_id, plan, opened_on=opened_on, first_fhsa_year=first_fhsa_year, employer=employer,
                 match_cap_minor=match_cap_minor, actor=actor)
        return account_id


def set_plan(db, account_id, plan, *, opened_on=None, first_fhsa_year=None, employer=None, match_cap_minor=None, actor='cli'):
    with db.atomic():
        db.account(account_id)
        db.connection.execute('INSERT INTO account_plans(account_id,plan,opened_on,first_fhsa_year,employer,match_cap_minor) VALUES(?,?,?,?,?,?) '
                              'ON CONFLICT(account_id) DO UPDATE SET plan=excluded.plan, opened_on=excluded.opened_on, '
                              'first_fhsa_year=excluded.first_fhsa_year, employer=excluded.employer, match_cap_minor=excluded.match_cap_minor',
                              (account_id, plan, _date(opened_on, 'Opened on', True), first_fhsa_year, employer,
                               None if match_cap_minor is None else _minor(match_cap_minor, 'Match cap')))
        _event(db, None, 'account_plan', account_id, 'set', {'plan': plan}, actor)


# --- room baselines, flows, manual values, openings -----------------------------------

def add_room_baseline(db, person_id, plan, tax_year, as_of, amount_minor, *, source='cra_my_account', note=None, actor='web'):
    if plan not in PLAN_OF_ROOM:
        raise WealthError('Plan must be TFSA, FHSA or RRSP')
    if source not in ('cra_my_account', 'noa', 'manual'):
        raise WealthError('Unknown source')
    if isinstance(tax_year, bool) or not isinstance(tax_year, int) or not 2009 <= tax_year <= 2100:
        raise WealthError('Tax year is out of range')
    with db.atomic():
        _person(db, person_id)
        cursor = db.connection.execute('INSERT INTO room_baselines(person_id,plan,tax_year,as_of,amount_minor,source,note,created_at) VALUES(?,?,?,?,?,?,?,?) RETURNING id',
                                       (person_id, plan, tax_year, _date(as_of, 'As of'), _minor(amount_minor, 'Room', allow_negative=True), source,
                                        _text(note, 'Note', 300), _now()))
        baseline_id = cursor.fetchone()[0]
        _event(db, person_id, 'room_baseline', str(baseline_id), 'add',
               {'plan': plan, 'tax_year': tax_year, 'as_of': as_of, 'amount_minor': amount_minor, 'source': source}, actor)
        return baseline_id


def add_flow(db, person_id, account_id, flow_date, amount_minor, *, kind='contribution', payer='self', from_account_id=None,
             tax_year=None, confirmed=False, origin=None, note=None, evidence=None, actor='web'):
    if kind not in ('contribution', 'withdrawal', 'transfer_in', 'transfer_out', 'purchase'):
        raise WealthError('Unknown flow kind')
    if payer not in ('member', 'employer', 'self'):
        raise WealthError('Unknown payer')
    with db.atomic():
        _person(db, person_id)
        _owned(db, person_id, account_id)
        if from_account_id:
            _owned(db, person_id, from_account_id)
        flow_id = _next_id(db, 'account_flows', 'F')
        origin = origin or f'manual:{flow_id}'
        existing = db.connection.execute('SELECT id FROM account_flows WHERE account_id=? AND origin=?', (account_id, origin)).fetchone()
        if existing:
            return existing[0]
        db.connection.execute('INSERT INTO account_flows(id,account_id,from_account_id,date,amount_minor,kind,payer,tax_year,confirmed,origin,note,evidence_json,created_at) '
                              'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                              (flow_id, account_id, from_account_id, _date(flow_date), _minor(amount_minor, 'Amount', allow_zero=False), kind, payer,
                               tax_year, 1 if confirmed else 0, origin, _text(note, 'Note', 300), canonical(evidence or {}), _now()))
        _event(db, person_id, 'flow', flow_id, 'add', {'account_id': account_id, 'date': flow_date, 'amount_minor': amount_minor,
                                                       'kind': kind, 'payer': payer, 'from': from_account_id, 'confirmed': bool(confirmed)}, actor)
        return flow_id


def remove_flow(db, person_id, flow_id, *, actor='web'):
    if not isinstance(flow_id, str) or not FLOW.match(flow_id):
        raise WealthError('Unknown flow')
    with db.atomic():
        row = db.connection.execute('SELECT account_id FROM account_flows WHERE id=? AND removed=0', (flow_id,)).fetchone()
        if not row:
            raise WealthError('Unknown flow')
        _owned(db, _person(db, person_id), row[0])
        db.connection.execute('UPDATE account_flows SET removed=1 WHERE id=?', (flow_id,))
        _event(db, person_id, 'flow', flow_id, 'remove', {}, actor)


def add_value_snapshot(db, account_id, as_of, value_minor, *, symbol='', units_text=None, unit_price_text=None, origin='manual', actor='cli'):
    with db.atomic():
        db.account(account_id)
        db.connection.execute('INSERT INTO value_snapshots(account_id,as_of,symbol,value_minor,units_text,unit_price_text,origin,created_at) VALUES(?,?,?,?,?,?,?,?) '
                              'ON CONFLICT(account_id,as_of,symbol) DO UPDATE SET value_minor=excluded.value_minor, units_text=excluded.units_text, '
                              'unit_price_text=excluded.unit_price_text, origin=excluded.origin',
                              (account_id, _date(as_of, 'As of'), symbol, _minor(value_minor, 'Value'), units_text, unit_price_text, origin, _now()))
        _event(db, None, 'value_snapshot', account_id, 'set', {'as_of': as_of, 'value_minor': value_minor, 'symbol': symbol}, actor)


MANUAL_KEYS = {
    'emergency_target': ('amount_minor',),
}


def set_manual(db, person_id, key, value, as_of, *, actor='web'):
    if key not in MANUAL_KEYS or not isinstance(value, dict):
        raise WealthError('Unknown value')
    clean = {}
    for field in MANUAL_KEYS[key]:
        clean[field] = _minor(value.get(field), field.replace('_', ' '))
    if key == 'employer_equity':
        if clean['tax_rate_bp'] > 10000:
            raise WealthError('Tax rate is a percentage up to 100')
        next_tender = _text(value.get('next_tender'), 'Next tender', 40)
        if next_tender:
            clean['next_tender'] = next_tender
    with db.atomic():
        _person(db, person_id)
        clean['currency'] = _money(value['currency']) if value.get('currency') else currencies.household(db.connection)
        db.connection.execute('INSERT INTO manual_values(person_id,key,value_json,as_of,updated_at) VALUES(?,?,?,?,?) '
                              'ON CONFLICT(person_id,key) DO UPDATE SET value_json=excluded.value_json, as_of=excluded.as_of, updated_at=excluded.updated_at',
                              (person_id, key, canonical(clean), _date(as_of, 'As of'), _now()))
        _event(db, person_id, 'manual_value', key, 'set', {**clean, 'as_of': as_of}, actor)


COINS = currencies.COINS  # hand-entered in units of 1e-8


def _money(code):
    if code not in currencies.MONEY:
        raise WealthError('Choose a currency from the list')
    return code


INVESTED = ('TFSA', 'FHSA', 'RRSP', 'GROUP_RRSP', 'NONREG')
OWED = ('CARD', 'LOAN')


def cash_account_id(person_id, currency):
    """Cash on hand: one account per person and currency (web: cashAccountCurrency)."""
    return f'cash-on-hand-{currency.lower()}-{person_id.lower()}'


def cash_account_name(currency):
    return f'Cash on hand ({currency})'


def set_balance(db, person_id, account_id, as_of, amount_minor, *, currency=None, note=None, actor='web'):
    """A hand-entered, dated balance: money held, coins held (BTC/ETH in 1e-8), what is owed (cards, loans),
    or an investment account's value, which is stored as a value snapshot like a statement's."""
    with db.atomic():
        _owned(db, _person(db, person_id), account_id)
        plan = db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (account_id,)).fetchone()
        plan = plan[0] if plan else None
        if not plan or plan == 'EQUITY':
            raise WealthError("This account's balance can't be entered by hand")
        own = db.account(account_id)['currency']
        currency = currency or own
        if not (plan == 'CRYPTO' and currency in COINS):
            _money(currency)
        if plan in (*INVESTED, *OWED) and currency != own:
            raise WealthError(f'Enter this account in {own}')
        day = _date(as_of, 'As of')
        amount = _minor(amount_minor, 'Balance', allow_negative=currency not in COINS and plan not in INVESTED)
        if plan in INVESTED:
            add_value_snapshot(db, account_id, day, amount, actor=actor)
            return {'account_id': account_id, 'as_of': day, 'currency': currency, 'amount_minor': amount}
        db.connection.execute('INSERT INTO account_balances(account_id,as_of,currency,amount_minor,note,created_at) VALUES(?,?,?,?,?,?) '
                              'ON CONFLICT(account_id,as_of,currency) DO UPDATE SET amount_minor=excluded.amount_minor, note=excluded.note',
                              (account_id, day, currency, amount, _text(note, 'Note', 300), _now()))
        _event(db, person_id, 'account_balance', account_id, 'set', {'as_of': day, 'currency': currency, 'amount_minor': amount}, actor)
        return {'account_id': account_id, 'as_of': day, 'currency': currency, 'amount_minor': amount}


def set_cash_on_hand(db, person_id, currency, as_of, amount_minor, *, actor='web'):
    """Cash on hand in one currency: its own account per person (created on first use), then a dated balance."""
    _money(currency)
    with db.atomic():
        _person(db, person_id)
        account_id = cash_account_id(person_id, currency)
        if not db.connection.execute('SELECT 1 FROM accounts WHERE id=?', (account_id,)).fetchone():
            add_account(db, account_id, 'cash', cash_account_name(currency), 'CASH_ON_HAND', person_id=person_id, currency=currency, actor=actor)
        return set_balance(db, person_id, account_id, as_of, amount_minor, currency=currency, actor=actor)


def set_asset_opening(db, person_id, account_id, symbol, as_of, units, cost_minor, *, evidence, actor='cli'):
    if symbol not in ('BTC', 'ETH'):
        raise WealthError('Symbol must be BTC or ETH')
    with db.atomic():
        _owned(db, _person(db, person_id), account_id)
        db.connection.execute('INSERT INTO asset_openings(person_id,account_id,symbol,as_of,units,cost_minor,evidence_json,created_at) VALUES(?,?,?,?,?,?,?,?) '
                              'ON CONFLICT(account_id,symbol) DO UPDATE SET as_of=excluded.as_of, units=excluded.units, cost_minor=excluded.cost_minor, '
                              'evidence_json=excluded.evidence_json',
                              (person_id, account_id, symbol, _date(as_of, 'As of'), _minor(units, 'Units'), _minor(cost_minor, 'Cost'),
                               canonical(evidence), _now()))
        _event(db, person_id, 'asset_opening', f'{account_id}:{symbol}', 'set', {'units': units, 'cost_minor': cost_minor, 'as_of': as_of}, actor)


# --- per-person settings ---------------------------------------------------------------

def parse_day(value):
    return date.fromisoformat(_date(value, 'Today'))


def _timezone(value):
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise WealthError('Time zone must be an IANA name like America/Vancouver') from None
    return value


SETTINGS = {
    'timezone': _timezone,
    'employer_name': lambda v: _text(v, 'Employer name', 60, False),
    'equity_plan_name': lambda v: _text(v, 'Equity plan name', 60, False),
    'equity_target_bp': lambda v: str(_minor(v, 'Equity target')) if isinstance(v, int) and v <= 10000 else (_ for _ in ()).throw(WealthError('Equity target is a percentage up to 100')),
    'setup_guide': lambda v: 'done',
    'currency': lambda v: _money(v),
}


def set_settings(db, person_id, settings, *, actor='web'):
    """Set or clear (value None or "") per-person settings. Returns the keys changed."""
    if not isinstance(settings, dict) or not settings:
        raise WealthError('No settings given')
    unknown = set(settings) - set(SETTINGS)
    if unknown:
        raise WealthError(f'Unknown settings: {", ".join(sorted(unknown))}')
    clean = {k: (None if v in (None, '') else str(SETTINGS[k](v))) for k, v in settings.items()}
    with db.atomic():
        _person(db, person_id)
        for key, value in clean.items():
            if value is None:
                db.connection.execute('DELETE FROM person_settings WHERE person_id=? AND key=?', (person_id, key))
            else:
                db.connection.execute('INSERT INTO person_settings(person_id,key,value,updated_at) VALUES(?,?,?,?) '
                                      'ON CONFLICT(person_id,key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at',
                                      (person_id, key, value, _now()))
        _event(db, person_id, 'settings', person_id, 'set', clean, actor)
    return sorted(clean)


def settings_for(db, person_id):
    return {r[0]: r[1] for r in db.connection.execute('SELECT key, value FROM person_settings WHERE person_id=?', (person_id,))}


def set_holding_name(db, person_id, account_id, name, *, actor='web'):
    with db.atomic():
        _owned(db, _person(db, person_id), account_id)
        clean = _text(name, 'Holding name', 60)
        if not db.connection.execute('UPDATE account_plans SET holding_name=? WHERE account_id=?', (clean, account_id)).rowcount:
            raise WealthError('Account has no plan')
        _event(db, person_id, 'account_plan', account_id, 'holding_name', {'holding_name': clean}, actor)


def set_credit_limit(db, person_id, account_id, limit_minor, effective_from, *, remove=False, actor='web'):
    """A card's credit limit from a date on; remove=True deletes the entry for that date."""
    with db.atomic():
        _owned(db, _person(db, person_id), account_id)
        day = _date(effective_from, 'Effective date')
        if remove:
            if not db.connection.execute('DELETE FROM credit_limits WHERE account_id=? AND effective_from=?', (account_id, day)).rowcount:
                raise WealthError('No credit limit on that date')
            _event(db, person_id, 'credit_limit', account_id, 'remove', {'effective_from': day}, actor)
            return {'account_id': account_id, 'effective_from': day, 'removed': True}
        plan = db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (account_id,)).fetchone()
        if plan and plan[0] != 'CARD':
            raise WealthError('Only a credit card has a credit limit')
        amount = _minor(limit_minor, 'Credit limit', allow_zero=False)
        db.connection.execute('INSERT INTO credit_limits(account_id,effective_from,limit_minor,updated_at) VALUES(?,?,?,?) '
                              'ON CONFLICT(account_id,effective_from) DO UPDATE SET limit_minor=excluded.limit_minor, updated_at=excluded.updated_at',
                              (account_id, day, amount, _now()))
        _event(db, person_id, 'credit_limit', account_id, 'set', {'effective_from': day, 'limit_minor': amount}, actor)
        return {'account_id': account_id, 'effective_from': day, 'limit_minor': amount}


WAIVER_REASONS = ('no_activity', 'unavailable', 'other')


def _has_statement(db, account_id, period):
    return db.connection.execute("SELECT 1 FROM sources WHERE account_id=? AND period=? AND kind='Statements'", (account_id, period)).fetchone() is not None


def _statement_month(db, person_id, account_id, period, remove):
    _owned(db, _person(db, person_id), account_id)
    plan = db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (account_id,)).fetchone()
    if not remove and plan and plan[0] == 'CASH_ON_HAND':
        raise WealthError('Cash on hand has no statement months')
    if not isinstance(period, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', period):
        raise WealthError('Month must be YYYY-MM')


def set_statement_waiver(db, person_id, account_id, period, reason=None, note=None, *, remove=False, actor='web'):
    """Settle a month with no statement (it stops counting as missing); remove=True un-settles it."""
    with db.atomic():
        _statement_month(db, person_id, account_id, period, remove)
        if remove:
            if not db.connection.execute('DELETE FROM statement_waivers WHERE account_id=? AND period=?', (account_id, period)).rowcount:
                raise WealthError('That month is not settled')
            _event(db, person_id, 'statement_waiver', account_id, 'remove', {'period': period}, actor)
            return {'account_id': account_id, 'period': period, 'removed': True}
        if reason not in WAIVER_REASONS:
            raise WealthError('Reason must be one of ' + ', '.join(WAIVER_REASONS))
        clean = _text(note, 'Note', 200)
        if reason == 'other' and not clean:
            raise WealthError('Say why there is no statement')
        if _has_statement(db, account_id, period):
            raise WealthError('That month already has a statement')
        db.connection.execute('DELETE FROM statement_snoozes WHERE account_id=? AND period=?', (account_id, period))
        db.connection.execute('INSERT INTO statement_waivers(account_id,period,reason,note,created_at) VALUES(?,?,?,?,?) '
                              'ON CONFLICT(account_id,period) DO UPDATE SET reason=excluded.reason, note=excluded.note, created_at=excluded.created_at',
                              (account_id, period, reason, clean, _now()))
        _event(db, person_id, 'statement_waiver', account_id, 'set', {'period': period, 'reason': reason, 'note': clean}, actor)
        return {'account_id': account_id, 'period': period, 'reason': reason}


def set_statement_snooze(db, person_id, account_id, period, until=None, *, remove=False, actor='web'):
    """A month whose statement isn't out yet is not overdue before `until`; remove=True ends the snooze."""
    with db.atomic():
        _statement_month(db, person_id, account_id, period, remove)
        if remove:
            if not db.connection.execute('DELETE FROM statement_snoozes WHERE account_id=? AND period=?', (account_id, period)).rowcount:
                raise WealthError('That month is not snoozed')
            _event(db, person_id, 'statement_snooze', account_id, 'remove', {'period': period}, actor)
            return {'account_id': account_id, 'period': period, 'removed': True}
        day = _date(until, 'Snooze date')
        if day[:7] < period:
            raise WealthError('Snooze to a day after the month starts')
        if _has_statement(db, account_id, period):
            raise WealthError('That month already has a statement')
        if db.connection.execute('SELECT 1 FROM statement_waivers WHERE account_id=? AND period=?', (account_id, period)).fetchone():
            raise WealthError('That month is settled')
        db.connection.execute('INSERT INTO statement_snoozes(account_id,period,until,created_at) VALUES(?,?,?,?) '
                              'ON CONFLICT(account_id,period) DO UPDATE SET until=excluded.until, created_at=excluded.created_at',
                              (account_id, period, day, _now()))
        _event(db, person_id, 'statement_snooze', account_id, 'set', {'period': period, 'until': day}, actor)
        return {'account_id': account_id, 'period': period, 'until': day}


# --- next actions ---------------------------------------------------------------------

def _action_fields(title=None, due_date=None, due_label=None):
    fields = {}
    if title is not None:
        fields['title'] = _text(title, 'Title', 160, False)
    if due_date is not None:
        fields['due_date'] = _date(due_date, 'Date', True)
    if due_label is not None:
        fields['due_label'] = _text(due_label, 'Date label', 20)
    return fields


HOLDING = re.compile(r'^H\d{4,}$')
HOLDING_FIELDS = ('name', 'issuer', 'held_at', 'currency', 'liquid', 'vested_minor', 'unvested_gross_minor', 'tax_rate_bp', 'as_of', 'next_event')


def _holding_fields(fields, *, creating):
    unknown = set(fields) - set(HOLDING_FIELDS)
    if unknown:
        raise WealthError(f'Unknown holding fields: {", ".join(sorted(unknown))}')
    clean = {}
    if creating or 'name' in fields:
        clean['name'] = _text(fields.get('name'), 'Name', 80, False)
    for key, label in (('issuer', 'Issuer'), ('held_at', 'Held at')):
        if key in fields:
            clean[key] = _text(fields[key], label, 80)
    if 'next_event' in fields:
        clean['next_event'] = _text(fields['next_event'], 'Next chance to sell', 40)
    if creating or 'currency' in fields:
        clean['currency'] = _money(fields['currency'])
    if 'liquid' in fields:
        if not isinstance(fields['liquid'], bool):
            raise WealthError('Liquid is true or false')
        clean['liquid'] = int(fields['liquid'])
    for key, label in (('vested_minor', 'Vested value'), ('unvested_gross_minor', 'Unvested value')):
        if key in fields:
            clean[key] = _minor(fields[key], label)
    if 'tax_rate_bp' in fields:
        clean['tax_rate_bp'] = _minor(fields['tax_rate_bp'], 'Tax at vest')
        if clean['tax_rate_bp'] > 10000:
            raise WealthError('Tax at vest is a percentage up to 100')
    if creating or 'as_of' in fields:
        clean['as_of'] = _date(fields.get('as_of'), 'As of')
    return clean


def set_holding(db, person_id, holding_id=None, *, actor='web', **fields):
    """Create a manually entered holding (no id) or change one. Returns its id."""
    with db.atomic():
        _person(db, person_id)
        now = _now()
        if holding_id is None:
            clean = _holding_fields({**fields, 'currency': fields.get('currency') or currencies.household(db.connection)}, creating=True)
            holding_id = _next_id(db, 'holdings', 'H')
            columns = ['id', 'person_id', *clean, 'created_at', 'updated_at']
            db.connection.execute(f'INSERT INTO holdings({",".join(columns)}) VALUES({",".join("?" * len(columns))})',
                                  (holding_id, person_id, *clean.values(), now, now))
            _event(db, person_id, 'holding', holding_id, 'create', clean, actor)
            return holding_id
        if not isinstance(holding_id, str) or not HOLDING.match(holding_id) or not db.connection.execute(
                'SELECT 1 FROM holdings WHERE id=? AND person_id=?', (holding_id, person_id)).fetchone():
            raise WealthError('Unknown holding')
        clean = _holding_fields(fields, creating=False)
        if clean:
            db.connection.execute(f'UPDATE holdings SET {", ".join(f"{k}=?" for k in clean)}, updated_at=? WHERE id=?',
                                  (*clean.values(), now, holding_id))
            _event(db, person_id, 'holding', holding_id, 'update', clean, actor)
        return holding_id


def archive_holding(db, person_id, holding_id, archived=True, *, actor='web'):
    with db.atomic():
        if not isinstance(holding_id, str) or not db.connection.execute(
                'UPDATE holdings SET archived=?, updated_at=? WHERE id=? AND person_id=?',
                (int(bool(archived)), _now(), holding_id, _person(db, person_id))).rowcount:
            raise WealthError('Unknown holding')
        _event(db, person_id, 'holding', holding_id, 'archive' if archived else 'restore', {}, actor)


def create_action(db, person_id, title, *, due_date=None, due_label=None, state='open', actor='web'):
    if state not in ('open', 'done'):
        raise WealthError('State must be open or done')
    fields = _action_fields(title, due_date or '', due_label or '')
    with db.atomic():
        _person(db, person_id)
        action_id = _next_id(db, 'actions', 'A')
        now = _now()
        db.connection.execute('INSERT INTO actions(id,person_id,due_date,due_label,title,state,done_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)',
                              (action_id, person_id, fields.get('due_date'), fields.get('due_label'), fields['title'], state,
                               now if state == 'done' else None, now, now))
        _event(db, person_id, 'action', action_id, 'create', {**fields, 'state': state}, actor)
        return action_id


def update_action(db, person_id, action_id, *, title=None, due_date=None, due_label=None, state=None, actor='web'):
    if not isinstance(action_id, str) or not ACTION.match(action_id):
        raise WealthError('Unknown action')
    if state not in (None, 'open', 'done', 'removed'):
        raise WealthError('State must be open, done or removed')
    fields = _action_fields(title, due_date, due_label)
    with db.atomic():
        if not db.connection.execute('SELECT 1 FROM actions WHERE id=? AND person_id=?', (action_id, _person(db, person_id))).fetchone():
            raise WealthError('Unknown action')
        if state:
            fields['state'] = state
            fields['done_at'] = _now() if state == 'done' else None
        if not fields:
            return []
        fields['updated_at'] = _now()
        db.connection.execute('UPDATE actions SET ' + ', '.join(f'{k}=?' for k in fields) + ' WHERE id=?', (*fields.values(), action_id))
        _event(db, person_id, 'action', action_id, 'update', {k: v for k, v in fields.items() if k != 'updated_at'}, actor)
        return sorted(k for k in fields if k not in ('updated_at', 'done_at'))


# --- quotes and prices ----------------------------------------------------------------

def record_quote(db, symbol, price_micros, currency, source, fetched_at=None):
    if not SYMBOL.match(symbol) or not isinstance(price_micros, int) or price_micros <= 0:
        raise WealthError('Bad quote')
    db.connection.execute('INSERT INTO quotes(symbol,price_micros,currency,fetched_at,source) VALUES(?,?,?,?,?) '
                          'ON CONFLICT(symbol) DO UPDATE SET price_micros=excluded.price_micros, currency=excluded.currency, '
                          'fetched_at=excluded.fetched_at, source=excluded.source',
                          (symbol, price_micros, currency, fetched_at or _now(), source))


def record_price(db, symbol, day, close_micros, currency, source, *, replace=True):
    if not SYMBOL.match(symbol) or not isinstance(close_micros, int) or close_micros <= 0:
        raise WealthError('Bad price')
    verb = 'INSERT INTO' if not replace else 'INSERT INTO'
    conflict = ('DO UPDATE SET close_micros=excluded.close_micros, currency=excluded.currency, source=excluded.source'
                if replace else 'DO NOTHING')
    db.connection.execute(f'{verb} prices(symbol,date,close_micros,currency,source) VALUES(?,?,?,?,?) ON CONFLICT(symbol,date) {conflict}',
                          (symbol, _date(day), close_micros, currency, source))


# --- room summary (read) --------------------------------------------------------------

def _flows_for(db, person_id, plans):
    marks = ','.join('?' * len(plans))
    rows = db.connection.execute(
        f'''SELECT f.date, f.amount_minor, f.kind, f.payer, f.tax_year, f.account_id, f.confirmed, a.name AS account_name, p.plan
            FROM account_flows f JOIN account_plans p ON p.account_id=f.account_id JOIN accounts a ON a.id=f.account_id
            JOIN account_owners o ON o.account_id=f.account_id AND o.person_id=?
            WHERE f.removed=0 AND p.plan IN ({marks}) ORDER BY f.date, f.id''', (person_id, *plans)).fetchall()
    return [dict(r, account_label=r['account_name']) for r in rows]


def _baseline(db, person_id, plan):
    row = db.connection.execute('SELECT tax_year, as_of, amount_minor, source FROM room_baselines WHERE person_id=? AND plan=? '
                                'ORDER BY tax_year DESC, as_of DESC, id DESC LIMIT 1', (person_id, plan)).fetchone()
    return dict(row) if row else None


def room_summary(db, person_id, today=None):
    today = today or date.today()
    _person(db, person_id)
    result = {'person_id': person_id, 'today': str(today), 'plans': {}}
    for plan, plans in PLAN_OF_ROOM.items():
        baseline = _baseline(db, person_id, plan)
        flows = _flows_for(db, person_id, plans)
        if not baseline:
            result['plans'][plan] = {'plan': plan, 'missing_baseline': True}
            continue
        if plan == 'TFSA':
            summary = room.tfsa(baseline, flows, today)
        elif plan == 'FHSA':
            first = db.connection.execute("SELECT MIN(first_fhsa_year) FROM account_plans p JOIN account_owners o ON o.account_id=p.account_id "
                                          "WHERE o.person_id=? AND p.plan='FHSA'", (person_id,)).fetchone()[0]
            summary = room.fhsa(baseline, flows, today, first_year=first)
        else:
            summary = room.rrsp(baseline, flows, today)
        summary['baseline'] = baseline
        summary['by_account'] = _by_account(flows, summary)
        result['plans'][plan] = summary
    matches = []
    for row in db.connection.execute('''SELECT p.account_id, p.employer, p.match_cap_minor, a.name FROM account_plans p
                                        JOIN accounts a ON a.id=p.account_id JOIN account_owners o ON o.account_id=p.account_id
                                        WHERE o.person_id=? AND p.match_cap_minor IS NOT NULL''', (person_id,)):
        flows = [f for f in _flows_for(db, person_id, ('GROUP_RRSP',)) if f['account_id'] == row['account_id']]
        matches.append({'account_id': row['account_id'], 'employer': row['employer'], 'account_name': row['name'],
                        **room.match_progress(flows, row['match_cap_minor'], today.year)})
    result['matches'] = matches
    return result


def _by_account(flows, summary):
    """Contributions inside the summary's counting window, per account (bar segments)."""
    plan, year = summary['plan'], summary['year']
    totals = {}
    for flow in flows:
        if flow['kind'] != 'contribution':
            continue
        when = date.fromisoformat(flow['date'])
        if plan == 'RRSP':
            if when <= room.rrsp_window_end(year) or room._rrsp_tax_year(flow) != year:
                continue
        elif plan == 'FHSA':
            if when.year != year:
                continue
        elif when < date.fromisoformat(summary['baseline']['as_of']) or when.year != year:
            continue
        entry = totals.setdefault(flow['account_id'], {'account_id': flow['account_id'], 'account_name': flow['account_name'],
                                                       'plan': flow['plan'], 'amount_minor': 0, 'pending_minor': 0})
        entry['amount_minor'] += flow['amount_minor']
        if not flow['confirmed']:
            entry['pending_minor'] += flow['amount_minor']
    return list(totals.values())


def dumps(value):
    return json.dumps(value, sort_keys=True)
