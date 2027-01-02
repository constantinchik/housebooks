"""Which account an uploaded statement belongs to (docs/statements.md).

`inspect` says what the file shows: bank, kind of account, the last digits of its number, period and balances.
`match` compares that with the person's accounts, strongest evidence first:
  number    the account's or card's last four digits were seen on an earlier statement of the account
  balance   it opens with what the account's statement before it closed with (or the other way round)
  columns   a CSV with the columns the account's last file had
  only      the only account of that kind at that bank, and nothing says otherwise
Anything less is asked. Only the last four digits of a number are ever kept (`account_numbers`), and an answer
teaches them, so the next file finds its account by itself.
"""
import csv
from datetime import date
import io
import json
import re

from finance.ledger import currencies
from finance.ledger.sources import registered_source_path
from .geometry import lines
from .pdf import FORMATS, extract_pdf, parse_pages
from .wealthsimple import COLUMNS as WEALTHSIMPLE_COLUMNS
from finance.sorting.transactions import REQUIRED as AMEX_COLUMNS

# Brands before the banks behind them ("Simplii Financial, a division of CIBC").
BANKS = {'simplii': ('Simplii', r'simplii'), 'mbna': ('MBNA', r'\bmbna\b'), 'walmart': ('Walmart', r'walmart'), 'shakepay': ('Shakepay', r'shakepay'),
         'amex': ('Amex', r'\bamex\b|american express'), 'cibc': ('CIBC', r'\bcibc\b|canadian imperial bank'), 'rbc': ('RBC', r'\brbc\b|royal bank'),
         'tdbank': ('TD', r'\btd\b|toronto.dominion'), 'bmo': ('BMO', r'\bbmo\b|bank of montreal'), 'scotiabank': ('Scotiabank', r'scotia'),
         'tangerine': ('Tangerine', r'tangerine'), 'eqbank': ('EQ Bank', r'\beq bank\b|equitable bank'), 'wealthsimple': ('Wealthsimple', r'wealthsimple'),
         'desjardins': ('Desjardins', r'desjardins'), 'nationalbank': ('National Bank', r'national bank of canada|banque nationale|^national bank$'),
         'rogers': ('Rogers Bank', r'rogers bank'), 'pcfinancial': ('PC Financial', r"\bpc (?:financial|bank|money)|president.?s choice"),
         'neo': ('Neo', r'\bneo financial|^neo$'), 'capitalone': ('Capital One', r'capital one'), 'canadiantire': ('Canadian Tire Bank', r'canadian tire bank|triangle (?:world|master)')}
PARSED = ('cibc', 'rbc', 'walmart', 'shakepay')  # banks with built-in parsers; a format's name starts with one of these
FORMAT_ACCOUNT = {'cibc-chequing': ('Chequing', 'CASH'), 'rbc-chequing': ('Chequing', 'CASH'), 'cibc-visa-credit': ('Visa', 'CARD'), 'rbc-mastercard': ('Mastercard', 'CARD'),
                  'walmart-mastercard': ('Mastercard', 'CARD'), 'shakepay-card': ('Card', 'PREPAID_CARD'), 'shakepay-wallet': ('Wallet', 'CRYPTO')}
AI_KINDS = {'chequing': ('Chequing', 'CASH'), 'savings': ('Savings', 'CASH'), 'credit_card': ('Credit card', 'CARD'), 'loan': ('Loan', 'LOAN'),
            'prepaid_card': ('Prepaid card', 'PREPAID_CARD'), 'crypto': ('Wallet', 'CRYPTO'), 'investment': ('Investments', 'NONREG'), 'other': (None, None)}
OWED = ('CARD', 'LOAN')
KIND = {'CASH': 'bank account', 'CARD': 'credit card', 'LOAN': 'loan', 'PREPAID_CARD': 'prepaid card', 'CRYPTO': 'wallet'}
FAMILY = {'CASH': ('CASH',), 'CARD': OWED, 'LOAN': OWED, 'PREPAID_CARD': ('PREPAID_CARD', 'CARD'), 'CRYPTO': ('CRYPTO',),
          'NONREG': ('NONREG', 'TFSA', 'FHSA', 'RRSP', 'GROUP_RRSP')}
HIDDEN = r'Xx*•#'
NUMBERS = (re.compile(rf'(?:account|card|a/c)\s?(?:number|no\.?|num\.?|#)\s?:?\s?((?:[\d{HIDDEN}]+[ -]?)+)', re.I),
           re.compile(r'\bending (?:in |with )?:?\s?(\d{4})\b', re.I),
           re.compile(rf'(?<![\d{HIDDEN}])((?:\d{{4}}[ -]?[\d{HIDDEN}]{{4}}[ -]?[\d{HIDDEN}]{{4}}[ -]?\d{{4}})|(?:[{HIDDEN}]{{2,}}[ -]?)+\d{{4}})(?!\d)'))
MONEY = re.compile(r'\d\.\d\d(?!\d)')
ELSEWHERE = re.compile(r'\b(?:to|from)\b', re.I)


# --- what a file shows ------------------------------------------------------------------

def bank_key(text):
    """One key per bank however its name is written; an unknown bank is its own letters."""
    plain = re.sub(r'[-_]+', ' ', str(text or '')).casefold().strip()
    return next((key for key, (_, pattern) in BANKS.items() if re.search(pattern, plain)), re.sub(r'[^a-z]', '', plain))


def same_bank(a, b):
    a, b = bank_key(a), bank_key(b)
    if not a or not b:
        return False
    return a == b or (a not in BANKS and b not in BANKS and min(len(a), len(b)) >= 5 and (a in b or b in a))


def named_banks(pages):
    """Banks named in the text, in the order they appear (the letterhead comes before a shop in the rows)."""
    text = '\n'.join(line.text for line in lines(pages))
    found = {key: m.start() for key in PARSED if (m := re.search(BANKS[key][1], text, re.I))}
    return sorted(found, key=found.get)


def _below(line, following):
    """The number printed under an "Account number" or "Card number" heading that ends its row."""
    if len(line.words) < 2:
        return []
    first, second = line.words[-2], line.words[-1]
    if not re.fullmatch(r'(?:account|card) (?:number|no\.?):?', f'{first[4]} {second[4]}', re.I):
        return []
    value = ''.join(word[4] for word in following.words if word[0] >= first[0] - 8)
    digits = re.fullmatch(rf'[\d{HIDDEN} -]{{2,}}?(\d{{4}})', value)
    return [digits[1]] if digits else []


def endings(pages):
    """Last four digits of the account and card numbers printed on the first page, outside the rows with amounts."""
    found, rows = [], list(lines(pages[:1]))
    for n, line in enumerate(rows):
        text, right = '', None
        for word in line.words:
            text += ('' if right is None else ' ' if word[0] - right < 8 else '\t') + word[4]
            right = word[2]
        for i, pattern in enumerate(NUMBERS):
            # A bare number on a row with amounts, or in a payment "to" or "from" a card, is someone else's.
            if i and MONEY.search(text) or i == 2 and ELSEWHERE.search(text):
                continue
            for value in pattern.findall(text):
                digits = re.search(r'(\d{4})[ -]*$', re.sub(r'(?<=\d)[ -](?=\d)', '', value))
                if digits:
                    found.append(digits[1])
        found += _below(line, rows[n + 1]) if n + 1 < len(rows) else []
    return list(dict.fromkeys(found))[:4]


def _facts(bank=None, name=None, plan=None, **more):
    return {'bank': bank, 'name': name, 'plan': plan, 'endings': [], **{k: v for k, v in more.items() if v is not None}}


def _period(result):  # only the built-in layouts, which are Canadian
    money = next((b for b in result.balances if b.symbol == 'CAD'), None)
    return {'start': result.start, 'end': result.end, 'opening': money and money.opening, 'closing': money and money.closing, 'currency': 'CAD'}


def inspect_pdf(pages):
    """(facts, whether a built-in parser reads it)."""
    named, numbers = named_banks(pages), endings(pages)
    read = []
    # Banks' layouts can be alike enough for another bank's parser to accept them, so the first bank named wins.
    for bank in named or PARSED:
        for fmt in FORMATS:
            if fmt.split('-')[0] == bank:
                try:
                    read.append((fmt, parse_pages(pages, fmt)))
                except (ValueError, KeyError, IndexError, TypeError):
                    continue
        if named and read:
            break
    if not read:
        text = '\n'.join(line.text for line in lines(pages[:1]))
        first = min(((m.start(), label) for label, pattern in BANKS.values() if (m := re.search(pattern, text, re.I))), default=(0, None))[1]
        return {**_facts(first), 'endings': numbers}, False
    kinds = {FORMAT_ACCOUNT[fmt] for fmt, _ in read}
    fmt, result = read[0]
    if len(read) > 1:  # readable, but the page doesn't say whose it is
        name, plan = next(iter(kinds)) if len(kinds) == 1 else (None, None)
        return {**_facts(None, name, plan, **_period(result)), 'endings': numbers}, True
    return {**_facts(BANKS[fmt.split('-')[0]][0], *FORMAT_ACCOUNT[fmt], format=fmt, **_period(result)), 'endings': numbers}, True


def csv_rows(text):
    """Cells of a CSV. Where the comma is the decimal sign, files separate columns with semicolons (or tabs)."""
    first = next((line for line in text.splitlines() if line.strip()), '')
    return list(csv.reader(io.StringIO(text), delimiter=max(',;\t', key=first.count)))


def inspect_csv(text, filename):
    rows = csv_rows(text)
    header = [c.strip() for c in rows[0]] if rows else []
    if set(AMEX_COLUMNS) <= set(header):
        return _facts('Amex', 'Credit card', 'CARD', format='amex-csv')
    if header == WEALTHSIMPLE_COLUMNS:
        return _facts('Wealthsimple', 'Cash', 'CASH', format='wealthsimple-csv', currency='CAD')
    plain = re.sub(r'[-_.]+', ' ', filename)
    return _facts(next((label for label, pattern in BANKS.values() if re.search(pattern, plain, re.I)), None), header=header,
                  digits=[d for d in re.findall(r'(?<!\d)\d{4}(?!\d)', filename) if not d.startswith(('19', '20'))])


def from_ai(reading, printed=()):
    """What the AI read off the statement, in the same shape. `printed`: endings found in the text itself."""
    name, plan = AI_KINDS.get(reading.get('account_kind'), (None, None))
    bank, last = ' '.join(str(reading.get('bank') or '').split())[:60], re.search(r'(\d{4})\D*$', str(reading.get('account_ending') or ''))
    known = BANKS.get(bank_key(bank))
    kind, currency = reading.get('account_kind'), str(reading.get('currency') or '').strip().upper()
    return {**_facts(known[0] if known else bank or None, ' '.join(str(reading.get('account_name') or '').split())[:60] or name, plan, type=kind if kind in ('chequing', 'savings') else None, currency=currency if currency in currencies.MONEY else None),
            'endings': list(dict.fromkeys([*printed, *([last[1]] if last else [])]))[:4]}


# --- whose it is ------------------------------------------------------------------------

def accounts(db, person):
    """The person's accounts a statement can go to (joint ones included, archived ones not)."""
    return [dict(r) for r in db.connection.execute(
        "SELECT a.id, a.institution, a.currency, COALESCE(s.display_name, a.name) AS name, p.plan FROM accounts a JOIN account_owners o ON o.account_id=a.id "
        "LEFT JOIN account_plans p ON p.account_id=a.id LEFT JOIN account_settings s ON s.account_id=a.id "
        "WHERE o.person_id=? AND p.plan IS DISTINCT FROM 'CASH_ON_HAND' AND COALESCE(s.archived,0)=0 ORDER BY s.sort_order NULLS LAST, a.id", (person,))]


def _keep(db, account, ending, seen):
    """Keep a number; `seen` ('YYYY-MM') only ever moves forward."""
    db.connection.execute('INSERT INTO account_numbers(account_id,ending,seen) VALUES(?,?,?) ON CONFLICT(account_id,ending) DO UPDATE SET '
                          'seen=GREATEST(account_numbers.seen, excluded.seen)', (account, ending, seen))


def learn(db, account, found, seen=None):
    """These digits are this account's from now on, and no longer another one's of the same owner."""
    found = [e for e in found if re.fullmatch(r'\d{4}', str(e))]
    if not found:
        return
    marks = ','.join('?' * len(found))
    db.connection.execute(f"DELETE FROM account_numbers WHERE ending IN ({marks}) AND account_id<>? AND account_id IN (SELECT account_id FROM account_owners WHERE person_id IN "
                          "(SELECT person_id FROM account_owners WHERE account_id=?))", (*found, account, account))
    db.connection.execute("DELETE FROM account_numbers WHERE account_id=? AND ending=''", (account,))
    for ending in found:
        _keep(db, account, ending, seen)


def _statements(db, account):
    """The account's imported PDF statements, newest first."""
    return db.connection.execute("SELECT * FROM sources WHERE account_id=? AND kind='Statements' AND lower(filename) LIKE '%.pdf' ORDER BY period DESC, id DESC", (account,)).fetchall()


def _read(db, source):
    try:
        return set(endings(extract_pdf(registered_source_path(db, source).read_bytes())))
    except Exception:  # an old file that moved or can't be read only means there is nothing to compare
        return set()


def known_endings(db, account):
    """The account's digits; the first time, from its newest imported PDF ('' remembers that it showed none)."""
    rows = {r[0] for r in db.connection.execute('SELECT ending FROM account_numbers WHERE account_id=?', (account,))}
    if not rows:
        sources = _statements(db, account)
        if not sources:
            return set()
        rows = _read(db, sources[0]) or {''}
        for ending in rows:
            _keep(db, account, ending, sources[0]['period'][:7])
    return rows - {''}


def learn_all(db, apply=False):
    """Read the digits off every account's PDF statements, with the month each was last seen. Without `apply`, only report."""
    class Undo(Exception):
        pass
    found = {}
    try:
        with db.atomic():
            for r in db.connection.execute('SELECT id FROM accounts ORDER BY id').fetchall():
                for source in _statements(db, r[0]):
                    for ending in _read(db, source):
                        _keep(db, r[0], ending, source['period'][:7])
                rows = db.connection.execute("SELECT ending, seen FROM account_numbers WHERE account_id=? AND ending<>'' ORDER BY seen DESC NULLS LAST, ending", (r[0],)).fetchall()
                if rows:
                    db.connection.execute("DELETE FROM account_numbers WHERE account_id=? AND ending=''", (r[0],))
                    found[r[0]] = [[x[0], x[1]] for x in rows]
            if not apply:
                raise Undo
    except Undo:
        pass
    return {'accounts': found, 'applied': apply}


def _continues(db, account, facts):
    """True if the balances run on from (or into) a neighbouring statement, False if they contradict one, None if unknown."""
    if facts.get('opening') is None or facts.get('closing') is None:
        return None
    start, end, verdict = date.fromisoformat(facts['start']), date.fromisoformat(facts['end']), None
    currency = db.account(account)['currency']
    for r in db.connection.execute('SELECT period_start,period_end,controls_json FROM statement_documents WHERE account_id=?', (account,)):
        money = next((b for b in json.loads(r['controls_json']).get('balances') or [] if b.get('symbol') == currency), None)
        if not money:
            continue
        first, last = date.fromisoformat(r['period_start']), date.fromisoformat(r['period_end'])
        if 0 <= (start - last).days <= 1 and last < end:
            same = money['closing'] == facts['opening']
        elif 0 <= (first - end).days <= 1 and first > start:
            same = money['opening'] == facts['closing']
        elif (first, last) == (start, end):
            if (money['opening'], money['closing']) == (facts['opening'], facts['closing']):
                continue
            same = False
        else:
            continue
        if not same:
            return False
        verdict = True if money['closing'] or money['opening'] else verdict
    return verdict


def match(db, person, facts, overlap=None):
    """(account id or None, how it was found, likely account ids). overlap(id) counts rows already in that account."""
    mine = [a for a in accounts(db, person) if facts.get('currency') in (None, a['currency'])]
    plan, bank, seen = facts.get('plan'), facts.get('bank'), set(facts.get('endings') or [])
    known = {a['id']: known_endings(db, a['id']) for a in mine}
    # A prepaid card may be set up here as either kind of card.
    side = [a for a in mine if not plan or not a['plan'] or a['plan'] in FAMILY.get(plan, (plan,)) or (a['plan'] in OWED) == (plan in OWED)]
    numbered = [a for a in side if known[a['id']] & (seen | set(facts.get('digits') or []))]
    if len(numbered) == 1:
        ending = sorted(known[numbered[0]['id']] & (seen | set(facts.get('digits') or [])))[0]
        return numbered[0]['id'], f'number ending {ending}', []
    fits = [a for a in numbered or side if (not plan or not a['plan'] or a['plan'] in FAMILY.get(plan, (plan,))) and (not bank or same_bank(bank, a['institution']))]
    if facts.get('header'):
        same = [a for a in fits if (row := db.connection.execute('SELECT columns_json FROM csv_columns WHERE account_id=?', (a['id'],)).fetchone())
                and json.loads(row[0]).get('header') == facts['header']]
        if len(same) > 1 and overlap:
            counts = {a['id']: overlap(a['id']) for a in same}
            best = max(counts.values())
            if best and list(counts.values()).count(best) == 1:
                same = [a for a in same if counts[a['id']] == best]
        if len(same) == 1:
            return same[0]['id'], 'same columns as before', []
        fits = same or fits
    runs = {a['id']: _continues(db, a['id'], facts) for a in fits}
    follows = [a for a in fits if runs[a['id']]]
    if len(follows) == 1:
        return follows[0]['id'], 'balance follows its last statement', []
    if len(fits) == 1 and bank and plan:  # never "the only account there is": the next statement may be of a new one
        only = fits[0]['id']
        if runs[only] is not False and not (seen and known[only]):
            return only, f'your only {bank} {KIND.get(plan, "account")}', []
    return None, None, [a['id'] for a in fits] if bank or facts.get('header') or len(fits) < 5 else []


def suggestion(facts):
    """The account to offer when none matches; None when the file doesn't say enough."""
    if not facts.get('bank') or not facts.get('plan'):
        return None
    bank, name = facts['bank'], facts.get('name') or 'Account'
    return {'institution': bank, 'plan': facts['plan'], 'type': facts.get('type'), 'currency': facts.get('currency'), 'name': name if same_bank(bank, name) or bank.casefold() in name.casefold() else f'{bank} {name}'}
