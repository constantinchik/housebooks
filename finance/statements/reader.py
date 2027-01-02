"""Reads any statement with the AI, and believes a reading only when it proves itself.

No bank is known here. The AI copies the rows out (prompts/statement_read.md); `mistakes` then checks them with the
statement's own numbers: opening + rows = closing, for the money and for every coin. What doesn't add up goes back with
the exact gap and, where running balances are printed, the row it starts at. A statement without balances has to
read the same twice. When that doesn't help either, the account's owner is asked, and the answer goes into the next try.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta

from finance.ledger import currencies
from finance.services import ai
from . import identify
from .model import ParseError, quantity, units
from .rows import COINS, MOVEMENTS

TRIES = 4
MAX_PAGES = 12
MAX_TEXT = 200_000


class Unread(ValueError):
    """It could not be read. question: what to ask the owner, when an answer could help; options: likely answers."""

    def __init__(self, message, question=None, options=()):
        super().__init__(message)
        self.question, self.options = question, [o for o in options if o][:4]


def _object(**properties):
    return {'type': 'object', 'additionalProperties': False, 'required': list(properties), 'properties': properties}


TEXT = {'type': 'string'}
DIRECTION = {'type': 'string', 'enum': ['out', 'in']}
SCHEMA = _object(
    readable={'type': 'boolean'}, problem=TEXT, question=TEXT, options={'type': 'array', 'items': TEXT},
    bank=TEXT, account_name=TEXT, account_kind={'type': 'string', 'enum': list(identify.AI_KINDS)}, account_ending=TEXT, currency=TEXT,
    start=TEXT, end=TEXT, opening=TEXT, closing=TEXT,
    rows={'type': 'array', 'items': _object(date=TEXT, time=TEXT, description=TEXT, amount=TEXT, direction=DIRECTION, movement={'type': 'string', 'enum': list(MOVEMENTS)}, balance=TEXT)},
    coins={'type': 'array', 'items': _object(symbol=TEXT, opening=TEXT, closing=TEXT, rows={'type': 'array', 'items': _object(
        date=TEXT, time=TEXT, description=TEXT, quantity=TEXT, direction=DIRECTION, movement={'type': 'string', 'enum': ['trade', 'reward', 'transfer']})})})


def pages(content):
    """The statement as text laid out like the page, or page pictures when it is a scan."""
    import base64
    import pymupdf
    with pymupdf.open(stream=content, filetype='pdf') as document:
        if document.page_count > MAX_PAGES * 4:
            raise Unread('This file has too many pages for one statement')
        text = []
        for page in document:
            lines = defaultdict(list)
            for x0, y0, x1, y1, word, *_ in page.get_text('words', sort=True):
                lines[round((y0 + y1) / 2 / 4)].append((x0, word))
            out = []
            for _, words in sorted(lines.items()):
                line = ''
                for x, word in sorted(words):
                    line = line.ljust(int(x / 5)) if int(x / 5) > len(line) + 1 else line + ' '
                    line += word
                out.append(line.rstrip())
            text.append('\n'.join(out))
        joined = '\n\n--- next page ---\n\n'.join(text)
        if len(joined.strip()) > 400:
            if len(joined) > MAX_TEXT:
                raise Unread('This file is too long for one statement')
            return joined, []
        if document.page_count > MAX_PAGES:
            raise Unread(f'Scans can have up to {MAX_PAGES} pages')
        return '', [base64.b64encode(page.get_pixmap(dpi=150).tobytes('png')).decode() for page in document]


def _plain(text):
    return str(text or '').strip().lstrip('-+−$ ')


def _signed(row, key='amount'):
    return ('-' if row['direction'] == 'in' else '') + _plain(row[key])


def proposal(found):
    """The reading in the form uploads keep: amounts as text, positive when money leaves."""
    printed = bool(found['opening'].strip() and found['closing'].strip())
    result = {'start': found['start'].strip(), 'end': found['end'].strip(), 'opening': found['opening'].strip() if printed else None, 'closing': found['closing'].strip() if printed else None,
              'rows': [{'date': r['date'].strip(), 'time': r['time'].strip(), 'description': r['description'], 'amount': _signed(r), 'movement': r['movement']} for r in found['rows']]}
    coins = [{'symbol': c['symbol'].strip().upper(), 'opening': c['opening'].strip() or '0', 'closing': c['closing'].strip() or '0',
              'rows': [{'date': r['date'].strip(), 'time': r['time'].strip(), 'description': r['description'], 'movement': r['movement'],
                        'quantity': ('-' if r['direction'] == 'out' else '') + _plain(r['quantity'])} for r in c['rows']]}
             for c in found['coins'] if c['rows'] or any(x in '123456789' for x in c['opening'] + c['closing'])]
    return {**result, **({'coins': coins} if coins else {})}


def _first_break(rows, opening, owed):
    """Where the printed running balances stop following the rows: that is where the mistake is."""
    best = None
    for ordered in (rows, rows[::-1]):  # some banks print the newest first
        balance, since, kept = opening, None, 0
        for row in ordered:
            balance += units(_signed(row)) * (1 if owed else -1)
            since = since or row
            if not row['balance'].strip():
                continue
            try:
                printed = units(row['balance'])
            except ParseError:
                continue
            if printed != balance:
                break
            since, kept = None, kept + 1
        else:
            continue
        if best is None or kept > best[0]:
            best = kept, since, row, printed, balance
    if not best or not best[0]:  # never followed: the column means something else here
        return None
    _, since, row, printed, balance = best
    return (f'The printed running balances follow your rows up to the one before "{since["description"][:80]}" on {since["date"]}. At "{row["description"][:80]}" on {row["date"]} '
            f'the printed balance is {quantity(printed)}, but your rows give {quantity(balance)}. Look for the mistake between those two.')


def mistakes(found, owed):
    """What is wrong with a reading, in words the AI can act on; empty when everything adds up."""
    wrong = []
    try:
        start, end = date.fromisoformat(found['start'].strip()), date.fromisoformat(found['end'].strip())
        if start > end:
            raise ValueError
    except ValueError:
        return ['start and end must be the statement period as YYYY-MM-DD, earliest first.']
    earliest = start - timedelta(days=31 if owed else 0)
    for name, rows, key, places in [('rows', found['rows'], 'amount', 2), *((f'{c["symbol"]} rows', c['rows'], 'quantity', 8) for c in found['coins'])]:
        for n, row in enumerate(rows, start=1):
            try:
                units(_signed(row, key), places)
            except ParseError:
                wrong.append(f'{name} {n}: "{row[key]}" is not a plain number with up to {places} decimals.')
            try:
                fine = earliest <= date.fromisoformat(row['date'].strip()) <= end
            except ValueError:
                fine = False
            if not fine:
                wrong.append(f'{name} {n}: {row["date"]} is not a date in the statement period {start} to {end}.')
            if not row['description'].strip():
                wrong.append(f'{name} {n} has no description.')
    if wrong:
        return wrong[:10]
    if found['opening'].strip() and found['closing'].strip():
        try:
            opening, closing = units(found['opening']), units(found['closing'])
        except ParseError:
            return ['opening and closing must be plain numbers, like 1234.50 or -12.00.']
        moved = sum(units(_signed(r)) for r in found['rows'])
        gap = closing - opening - (moved if owed else -moved)
        if gap:
            more = (gap > 0) == owed
            wrong.append(f'The rows are off by {quantity(abs(gap))}: the printed balances need {quantity(abs(gap))} more {"out" if more else "in"} (or less {"in" if more else "out"}). '
                         f'A row was missed, repeated, misread or has the wrong direction.')
            twice = [r for r in found['rows'] if units(_plain(r['amount'])) * 2 == abs(gap)]
            if twice:
                wrong.append(f'A row of {quantity(abs(gap) // 2)} in the wrong direction would explain it, like "{twice[0]["description"][:80]}" on {twice[0]["date"]}. Check it on the statement.')
            place = _first_break(found['rows'], opening, owed)
            if place:
                wrong.append(place)
    for coin in found['coins']:
        try:
            gap = units(coin['closing'] or '0', 8) - units(coin['opening'] or '0', 8) - sum(-units(_signed(r, 'quantity'), 8) for r in coin['rows'])
        except ParseError:
            wrong.append(f'{coin["symbol"]}: opening and closing must be plain numbers with up to 8 decimals.')
            continue
        if gap:
            wrong.append(f'The {coin["symbol"]} rows are off by {quantity(abs(gap), 8)}: the printed balances need {quantity(abs(gap), 8)} more {"in" if gap > 0 else "out"}.')
    return wrong


def _lines(found):
    return Counter([(r['date'].strip(), 'money', units(_signed(r))) for r in found['rows']] + [(r['date'].strip(), c['symbol'], units(_signed(r, 'quantity'), 8)) for c in found['coins'] for r in c['rows']])


def _about_account(plan):
    what = {'CARD': 'a credit card', 'LOAN': 'a loan', 'CRYPTO': 'a crypto wallet or exchange account', 'PREPAID_CARD': 'a prepaid card'}.get(plan, 'a bank or cash account')
    return f'\nThis is {what}.\n'


def read_statement(content, plan=None, institution=None, *, notes=(), known=False, currency=None, ask=None):
    """(proposal, what the statement says about its account). `plan` and `institution`: the account it is for, if that is `known`
    already, and `currency` the one it is kept in; otherwise the statement says what kind it is. `notes`: what the owner answered or explained about this file."""
    ask = ask or ai.ask
    text, images = pages(content)
    base = ai.instructions('statement_read') + (_about_account(plan) if known else '') + (ai.fence('STATEMENT', ai.mask(text)) if text else '\nThe statement is in the attached page images.\n')
    if notes:
        base += '\nWhat the owner of the account says about this statement (it explains the statement; the numbers still have to be the printed ones):' + ai.fence('OWNER', '\n'.join(ai.mask(n) for n in notes))
    note, earlier, wrong, found = '', None, [], None
    for attempt in range(TRIES):
        found = ask(base + note, SCHEMA, images, **({'effort': 'medium'} if attempt and note else {}))
        question = found['question'].strip()[:300]
        printed = found['opening'].strip() and found['closing'].strip()
        if not found['readable'] or not found['rows'] and not found['coins'] and not printed:
            raise Unread((found['problem'].strip() or 'The AI could not find transactions in it')[:200].rstrip('.'), question, found['options'])
        printed_in = found['currency'].strip().upper()
        if printed_in and printed_in not in currencies.MONEY:
            raise Unread(f'Amounts in {printed_in[:20]} can’t be kept yet')
        if currency and printed_in not in ('', currency):
            raise Unread(f'This statement is in {printed_in}, but the account is in {currency}. Choose the right account')
        about = identify.from_ai(found)
        unit_name = printed_in or currency or 'money'
        if institution and identify.bank_key(found['bank']) in identify.BANKS and identify.bank_key(institution) in identify.BANKS and not identify.same_bank(found['bank'], institution):
            raise Unread(f'This looks like a statement from {found["bank"][:40]}, but the account is at {institution}. Choose the right account')
        if not known and not about['plan']:
            raise Unread('It doesn’t say what kind of account it is for. Choose the account, and it is read again')
        owed = (plan if known else about['plan']) in identify.OWED
        if known and plan:  # the account the person chose decides
            about['plan'] = plan
        elif known and (about['plan'] in identify.OWED):
            about['plan'] = 'CASH'
        unsupported = next((c['symbol'] for c in proposal(found).get('coins', ()) if c['symbol'] not in COINS), None)
        if unsupported:
            raise Unread(f'Only {" and ".join(COINS)} can be kept so far, and this statement has {unsupported[:12]}')
        wrong = mistakes(found, owed)
        if not wrong:
            if proposal(found)['opening'] is not None:
                return proposal(found), about
            lines = _lines(found)  # nothing printed to check against: two separate readings must agree
            if lines == earlier:
                return proposal(found), about
            differ = (lines - earlier) + (earlier - lines) if earlier else None
            earlier = lines
            note = '' if not differ else '\nTwo readings of this statement differ in these rows. Look at each one again:\n' + '\n'.join(
                f'- {day}: {quantity(abs(amount), 2 if unit == "money" else 8)} {unit_name if unit == "money" else unit}' for day, unit, amount in list(differ)[:20]) + '\n'
            wrong = ['Two readings of it did not agree']
            continue
        note = '\nAn earlier reading of this statement was wrong:\n' + '\n'.join(f'- {w}' for w in wrong) + '\nRead it again carefully. Do not change a correct row to fit.\n'
    gap = next((w.split(':')[0].replace('The rows are', 'The rows it found are') for w in wrong if w.startswith('The ')), wrong[0].rstrip('.'))
    raise Unread(f'The AI read it {TRIES} times, and it still doesn’t add up. {gap}'[:300],
                 question or 'What should it know about this statement? For example rows that look odd, or money that is missing from the list.', found['options'])
