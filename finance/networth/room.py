"""Contribution room per plan: pure functions, no I/O.

Each function takes the person's latest CRA baseline for the plan and the plan's flows
(dicts with date, amount_minor, kind, payer, tax_year) and returns room, used, remaining,
deadline, warnings and the step-by-step explanation the web shows in its tooltip.
Amounts are integer cents.
"""
from datetime import date, timedelta

from . import registered_limits as limits


def _d(value):
    return value if isinstance(value, date) else date.fromisoformat(value)


def _step(label, amount):
    return {'label': label, 'amount_minor': amount}


def _sum(flows, kinds, start=None, end=None, payer=None):
    total = 0
    for flow in flows:
        when = _d(flow['date'])
        if flow['kind'] not in kinds or (start and when < start) or (end and when > end):
            continue
        if payer and flow.get('payer') != payer:
            continue
        total += flow['amount_minor']
    return total


def _business_day(value):
    while value.weekday() >= 5:
        value += timedelta(days=1)
    return value


def rrsp_window_end(year):
    """Last day of the first 60 days of `year` (Mar 1, or Feb 29 in a leap year)."""
    return date(year, 1, 1) + timedelta(days=59)


def rrsp_deadline(tax_year):
    return _business_day(rrsp_window_end(tax_year + 1))


def tfsa(baseline, flows, today):
    """baseline: {'tax_year', 'as_of', 'amount_minor'} — CRA room on Jan 1 of tax_year."""
    today = _d(today)
    start = _d(baseline['as_of'])
    steps = [_step(f"CRA room on {start.isoformat()}", baseline['amount_minor'])]
    room = baseline['amount_minor']
    warnings = []
    for year in range(baseline['tax_year'] + 1, today.year + 1):
        limit = limits.tfsa_limit(year)
        if limit is None:
            warnings.append(f'TFSA dollar limit for {year} is unknown')
            continue
        room += limit
        steps.append(_step(f'+ {year} dollar limit (Jan 1)', limit))
        restored = _sum(flows, ('withdrawal', 'transfer_out'), max(start, date(year - 1, 1, 1)), date(year - 1, 12, 31))
        if restored:
            room += restored
            steps.append(_step(f'+ {year - 1} withdrawals restored', restored))
    used = _sum(flows, ('contribution',), start, today)
    if used:
        steps.append(_step('− contributions since then', -used))
    remaining = room - used
    if remaining < 0:
        warnings.append('Over the TFSA limit: CRA charges 1% a month on the highest excess')
    steps.append(_step('= room left', remaining))
    next_limit = limits.tfsa_limit(today.year + 1)
    next_withdrawals = _sum(flows, ('withdrawal', 'transfer_out'), date(today.year, 1, 1), date(today.year, 12, 31))
    return {'plan': 'TFSA', 'year': today.year, 'room_minor': room, 'used_minor': used, 'remaining_minor': remaining,
            'deadline': None, 'steps': steps, 'warnings': warnings,
            'next': None if next_limit is None else {'date': date(today.year + 1, 1, 1).isoformat(),
                                                     'room_minor': remaining + next_limit + next_withdrawals,
                                                     'added_minor': next_limit + next_withdrawals},
            'note': 'A withdrawal adds its amount back on the next Jan 1.'}


def fhsa(baseline, flows, today, first_year=None):
    """baseline: CRA participation room on Jan 1 of tax_year (includes carryforward)."""
    today = _d(today)
    year = baseline['tax_year']
    room = baseline['amount_minor']
    steps = [_step(f'CRA participation room {year}', room)]
    warnings = []
    lifetime_used = _sum(flows, ('contribution',))
    while year < today.year:
        unused = max(room - _sum(flows, ('contribution',), date(year, 1, 1), date(year, 12, 31)), 0)
        carry = min(unused, limits.FHSA_MAX_CARRYFORWARD)
        year += 1
        room = limits.FHSA_ANNUAL + carry
        steps = [_step(f'{year} annual room', limits.FHSA_ANNUAL), _step(f'+ carried from {year - 1} (max $8,000)', carry)]
    lifetime_left = limits.FHSA_LIFETIME - lifetime_used + _sum(flows, ('contribution',), date(year, 1, 1), date(year, 12, 31))
    if lifetime_left < room:
        steps.append(_step('limited by the $40,000 lifetime maximum', lifetime_left - room))
        room = max(lifetime_left, 0)
    used = _sum(flows, ('contribution',), date(year, 1, 1), date(year, 12, 31))
    if used:
        steps.append(_step(f'− {year} contributions', -used))
    remaining = room - used
    if remaining < 0:
        warnings.append('Over the FHSA limit: CRA charges 1% a month on the excess')
    steps.append(_step('= room left', remaining))
    end = None if first_year is None else date(first_year + limits.FHSA_PARTICIPATION_YEARS, 12, 31).isoformat()
    unused_now = max(remaining, 0)
    return {'plan': 'FHSA', 'year': year, 'room_minor': room, 'used_minor': used, 'remaining_minor': remaining,
            'deadline': date(year, 12, 31).isoformat(), 'steps': steps, 'warnings': warnings,
            'lifetime': {'used_minor': lifetime_used, 'limit_minor': limits.FHSA_LIFETIME, 'participation_ends': end},
            'next': {'date': date(year + 1, 1, 1).isoformat(),
                     'room_minor': min(limits.FHSA_ANNUAL + min(unused_now, limits.FHSA_MAX_CARRYFORWARD),
                                       limits.FHSA_LIFETIME - lifetime_used)},
            'note': 'No grace period: contributions count only in the calendar year they land.'}


def _rrsp_tax_year(flow):
    if flow.get('tax_year'):
        return int(flow['tax_year'])
    when = _d(flow['date'])
    # First-60-days contributions default to the previous year's deduction.
    return when.year - 1 if when <= rrsp_window_end(when.year) else when.year


def rrsp(baseline, flows, today):
    """baseline: CRA RRSP deduction limit for tax_year, which counts only contributions
    reported up to the first 60 days of that year."""
    today = _d(today)
    year = baseline['tax_year']
    cutoff = rrsp_window_end(year)
    steps = [_step(f'CRA room {year}', baseline['amount_minor'])]
    warnings = []
    by_source = {}
    used = 0
    for flow in flows:
        if flow['kind'] != 'contribution' or _d(flow['date']) <= cutoff or _rrsp_tax_year(flow) != year:
            continue
        used += flow['amount_minor']
        key = flow.get('account_label') or flow.get('account_id') or 'RRSP'
        by_source[key] = by_source.get(key, 0) + flow['amount_minor']
    for label, amount in by_source.items():
        steps.append(_step(f'− {label} after {cutoff.strftime("%b %-d, %Y")}', -amount))
    remaining = baseline['amount_minor'] - used
    if remaining < 0:
        over = -remaining
        warnings.append('Within the $2,000 lifetime buffer (not deductible)' if over <= limits.RRSP_OVERCONTRIBUTION_BUFFER
                        else 'Over the RRSP limit beyond the $2,000 buffer: CRA charges 1% a month on the excess')
    steps.append(_step('= room left', remaining))
    deadline = rrsp_deadline(year)
    next_limit = limits.rrsp_limit(year + 1)
    return {'plan': 'RRSP', 'year': year, 'room_minor': baseline['amount_minor'], 'used_minor': used,
            'remaining_minor': remaining, 'by_source': by_source, 'deadline': deadline.isoformat(),
            'steps': steps, 'warnings': warnings,
            'next': None if next_limit is None else {'date': date(year + 1, 1, 1).isoformat(), 'up_to_minor': max(remaining, 0) + next_limit,
                                                     'estimate': True},
            'note': 'CRA allows up to $2,000 over with no penalty (not deductible).'}


def match_progress(flows, cap_minor, year):
    """Employer contributions in a calendar year against the plan's yearly match cap."""
    total = 0
    reached = None
    for flow in sorted(flows, key=lambda f: f['date']):
        when = _d(flow['date'])
        if when.year != year or flow['kind'] != 'contribution' or flow.get('payer') != 'employer':
            continue
        total += flow['amount_minor']
        if cap_minor and reached is None and total >= cap_minor:
            reached = when.isoformat()
    return {'year': year, 'received_minor': total, 'cap_minor': cap_minor, 'reached': reached}
