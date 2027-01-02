"""Statements people upload themselves (docs/statements.md).

Upload -> find the account (finance/statements/identify.py; asked when unsure) -> read -> the person checks what was found -> import. Known layouts use the built-in parsers. A CSV with
unknown columns asks which is which, once per account. A PDF nothing here can read waits; with AI parsing on for
that person, the AI job may read it (`uploads.py waiting|file|propose`), and its rows must add up to the statement's
balances and still be confirmed by the person.
"""
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re

from finance.household import admin, owners
from . import identify
from finance.networth import wealth
from finance.ledger.database import cents
from finance.ledger.sources import archive_bytes, registered_source_path
from .batch import apply_batch, description_key, parse_document, plan_batch, policy
from .model import Flow, ParseError, quantity, units
from .pdf import FORMATS, extract_pdf, parse_pages
from .rows import FORMAT as ROWS, parse_rows
from .wealthsimple import COLUMNS as WEALTHSIMPLE_COLUMNS, FORMAT as WEALTHSIMPLE
from finance.ledger.storage import canonical
from finance.sorting.transactions import REQUIRED as AMEX_COLUMNS

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 5000
PREVIEW_ROWS = 300
LABELS = {'cibc-chequing': 'CIBC bank account', 'rbc-chequing': 'RBC bank account', 'cibc-visa-credit': 'CIBC Visa', 'rbc-mastercard': 'RBC Mastercard',
          'walmart-mastercard': 'Walmart Mastercard', 'shakepay-card': 'Shakepay card', 'shakepay-wallet': 'Shakepay wallet',
          'amex-csv': 'Amex CSV', WEALTHSIMPLE: 'Wealthsimple CSV', ROWS: 'Your CSV'}
DATE_FORMATS = {'YYYY-MM-DD': '%Y-%m-%d', 'YYYY/MM/DD': '%Y/%m/%d', 'YYYYMMDD': '%Y%m%d', 'MM/DD/YYYY': '%m/%d/%Y', 'DD/MM/YYYY': '%d/%m/%Y',
                'MM-DD-YYYY': '%m-%d-%Y', 'DD-MM-YYYY': '%d-%m-%Y', 'DD.MM.YYYY': '%d.%m.%Y', 'DD.MM.YY': '%d.%m.%y', 'D Mon YYYY': '%d %b %Y', 'Mon D, YYYY': '%b %d, %Y', 'MM/DD/YY': '%m/%d/%y'}
BANK_NAMES = {'cibc': r'\bcibc\b', 'rbc': r'\brbc\b|royal bank', 'walmart': r'walmart', 'shakepay': r'shakepay'}
CONFIG = {'shakepay_card_control': 'paired_funding'}
KEPT = ('proposal', 'suggestions', 'found', 'matched', 'notes')  # survives reading a file again


class UploadError(ValueError):
    pass


def _row(db, upload_id):
    row = db.connection.execute('SELECT * FROM statement_uploads WHERE id=?', (upload_id,)).fetchone() if isinstance(upload_id, int) else None
    if not row:
        raise UploadError('This upload is gone')
    return dict(row)


def owned(db, person, upload_id):
    row = _row(db, upload_id)
    if row['account_id'] not in owners.editable_accounts(db, person) if row['account_id'] else row['person_id'] not in owners.editable_people(db, person):
        raise owners.AccessError("You can't change this upload")
    return row


def _save(db, upload_id, status, *, fmt=None, reason=None, detail=None):
    db.connection.execute('UPDATE statement_uploads SET status=?, format=?, reason=?, detail_json=?, updated_at=? WHERE id=?',
                          (status, fmt, reason, canonical(detail or {}), wealth._now(), upload_id))
    return public(_row(db, upload_id))


def public(row):
    return {'id': row['id'], 'account_id': row['account_id'], 'filename': row['filename'], 'media': row['media'], 'status': row['status'],
            'format': LABELS.get(row['format'], row['format']), 'reason': row['reason'], 'job': row['job'], **json.loads(row['detail_json'])}


def _name(filename):
    name = re.sub(r'[^\w .()\-]+', '_', Path(str(filename or '').replace('\\', '/')).name).strip(' .')
    return name[-120:] or 'statement'


def _text(content):
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            text = content.decode(encoding)
        except UnicodeDecodeError:
            continue
        return None if '\x00' in text else text
    return None


def _check_account(db, person, account):
    if not isinstance(account, str) or account not in owners.editable_accounts(db, person):
        raise owners.AccessError("You can't add statements to this account")
    plan = db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (account,)).fetchone()
    if plan and plan[0] == 'CASH_ON_HAND':
        raise UploadError('Cash on hand has no statements')


def _check_new(db, sha, owner, account=None, upload_id=0):
    """The same file can't be added to an account twice, nor to any of the person's while the account isn't known."""
    ids = [account] if account else [a['id'] for a in identify.accounts(db, owner)]
    marks = ','.join('?' * len(ids)) or 'NULL'
    name = "COALESCE((SELECT display_name FROM account_settings s WHERE s.account_id=a.id), a.name)"
    row = db.connection.execute(f"SELECT {name} FROM sources x JOIN accounts a ON a.id=x.account_id WHERE x.kind='Statements' AND x.sha256=? AND a.id IN ({marks})", (sha, *ids)).fetchone()
    if row:
        raise UploadError(f'This file is already imported to {row[0]}')
    if db.connection.execute(f"SELECT 1 FROM statement_uploads WHERE sha256=? AND id<>? AND status<>'dismissed' AND (account_id IN ({marks}) OR (account_id IS NULL AND person_id=?))",
                             (sha, upload_id, *ids, owner)).fetchone():
        raise UploadError('This file is already uploaded; it is in the list below')


def add(db, person, account, filename, content, root, *, for_person=None, actor='web'):
    """Keep the file, then read it. Without an account, the statement itself says whose it is, or the person does."""
    if account:
        _check_account(db, person, account)
    else:
        for_person = for_person or person
        owners.require_person(db, person, for_person)
    if not content or len(content) > MAX_BYTES:
        raise UploadError('Files are up to 8 MB')
    media = 'pdf' if _is_pdf(content) else 'csv'
    if media == 'csv' and (not _text(content) or not str(filename).lower().endswith(('.csv', '.txt'))):
        raise UploadError('Upload a PDF or CSV statement')
    sha = hashlib.sha256(content).hexdigest()
    owner = owners.main_owner(db, account) if account else for_person
    _check_new(db, sha, owner, account)
    name = _name(filename)
    path = Path(root) / 'Uploads' / owner / sha[:16] / name
    archive_bytes(path, content, sha, root=Path(root))
    now = wealth._now()
    with db.atomic():
        upload_id = db.connection.execute('SELECT COALESCE(MAX(id),0)+1 FROM statement_uploads').fetchone()[0]
        db.connection.execute("INSERT INTO statement_uploads(id,person_id,account_id,filename,media,sha256,size,path,status,detail_json,created_at,updated_at) "
                              "VALUES(?,?,?,?,?,?,?,?,'unreadable',?,?,?)", (upload_id, owner, account or None, name, media, sha, len(content), str(path),
                                                                               canonical({'matched': 'chosen by you'} if account else {}), now, now))
        wealth._event(db, owner, 'upload', str(upload_id), 'add', {'account_id': account, 'sha256': sha}, actor)
    return read(db, upload_id, root)


def _content(row):
    content = Path(row['path']).read_bytes()
    if hashlib.sha256(content).hexdigest() != row['sha256']:
        raise UploadError('The uploaded file changed on disk')
    return content


def _banks_named(pages):
    text = ' '.join(str(w[4]) for page in pages for w in page['words'])
    return {name for name, pattern in BANK_NAMES.items() if re.search(pattern, text, re.I)}


def _month_end(day):
    return f'{day[:7]}-{monthrange(int(day[:4]), int(day[5:7]))[1]:02d}'


def _documents(db, row, content):
    """(documents to import, label) for a file this code can read; raises ParseError when it can't, or _Columns."""
    base = {'path': row['path'], 'account': row['account_id'], 'currency': db.account(row['account_id'])['currency'], 'binding_reason': 'Confirmed on upload'}
    detail = json.loads(row['detail_json'])
    if detail.get('proposal'):
        printed = (detail.get('found') or {}).get('currency')
        if printed and printed != base['currency']:
            raise ParseError(f'This statement is in {printed}, but the account is in {base["currency"]}. Choose the right account')
        plan = (detail.get('found') or {}).get('plan')
        if plan and (plan in identify.OWED) != (_kind(db, row['account_id']) == 'credit'):
            raise ParseError(f'This is a statement of {"a credit card or loan" if plan in identify.OWED else "a bank account"}, and the account chosen is not. Choose the right account')
        return [{**base, **detail['proposal'], 'format': ROWS, 'account_kind': _kind(db, row['account_id'])}], ROWS
    if row['media'] == 'pdf':
        pages = _pages(content)
        institution = db.account(row['account_id'])['institution']
        mine = identify.bank_key(institution)
        named = _banks_named(pages)
        if named and not any(name in mine for name in named) and any(mine in bank or bank in mine for bank in BANK_NAMES):
            raise ParseError(f'This looks like a statement from {" or ".join(sorted(n.upper() if len(n) < 5 else n.title() for n in named))}, '
                             f'but the account is at {institution}. Choose the right account')
        # Banks' layouts can be alike enough for another bank's parser to accept them, so only this bank's are tried.
        for fmt in FORMATS:
            if fmt.split('-')[0] not in mine:
                continue
            try:
                parse_pages(pages, fmt)
            except (ValueError, KeyError, IndexError, TypeError):
                continue
            return [{**base, 'format': fmt, 'institution_confirmed': True}], fmt
        raise _Unreadable('This statement layout is not supported yet')
    rows = identify.csv_rows(_text(content))
    header = [c.strip() for c in rows[0]] if rows else []
    if set(AMEX_COLUMNS) <= set(header):
        sample = next((r[header.index('Date')] for r in rows[1:] if len(r) == len(header)), '')
        fmt = next((f for f in ('%d %b %Y', '%m/%d/%Y', '%Y-%m-%d') if _day(sample, f)), None)
        if fmt:
            return [{**base, 'format': 'amex-csv', 'date_format': fmt, 'institution_confirmed': True}], 'amex-csv'
    if header == WEALTHSIMPLE_COLUMNS:
        days = sorted(r[0] for r in rows[1:] if r)
        if days:
            return [{**base, 'format': WEALTHSIMPLE, 'start': days[0][:8] + '01', 'end': _month_end(days[-1]), 'institution_confirmed': True}], WEALTHSIMPLE
    saved = db.connection.execute('SELECT columns_json FROM csv_columns WHERE account_id=?', (row['account_id'],)).fetchone()
    columns = json.loads(saved[0]) if saved else None
    if not columns or columns['header'] != header:
        raise _Columns(rows)
    return csv_documents(base, rows, columns, _kind(db, row['account_id'])), ROWS


class _Columns(Exception):
    """The person has to say what the columns are."""


class _Unreadable(ParseError):
    """No built-in parser can read it. ai: whether the AI could (not when it's locked or damaged)."""

    def __init__(self, message, ai=True, found=None):
        super().__init__(message)
        self.ai, self.found = ai, found


def _pages(content):
    try:
        return extract_pdf(content)
    except ParseError as error:
        locked = 'ncrypted' in str(error)
        raise _Unreadable('It is password-protected; save a copy without the password' if locked
                          else 'It has no readable text (a scan or picture)', ai=not locked) from None
    except Exception:  # a damaged file raises the PDF library's own errors
        raise _Unreadable('The PDF is damaged', ai=False) from None


def _identify(db, row):
    """Find the account of an upload that has none yet. Returns the upload as shown when the person has to say."""
    detail = {k: v for k, v in json.loads(row['detail_json']).items() if k in KEPT}
    content, readable, overlap = _content(row), True, None
    if detail.get('proposal'):
        proposal = detail['proposal']
        facts = {**detail['found'], 'start': proposal['start'], 'end': proposal['end'], **{k: proposal[k] and units(proposal[k]) for k in ('opening', 'closing')}}
    elif row['media'] == 'pdf':
        facts, readable = identify.inspect_pdf(_pages(content))
    else:
        facts = identify.inspect_csv(_text(content), row['filename'])

        def overlap(account):
            try:
                documents, _ = _documents(db, {**row, 'account_id': account}, content)
                _bind(db, documents, False)
            except (_Columns, ValueError):
                return 0
            return sum(b != 'new' for d in documents for b in d['bindings'].values())
    account, reason, likely = identify.match(db, row['person_id'], facts, overlap)
    detail['found'] = facts
    if account:
        db.connection.execute('UPDATE statement_uploads SET account_id=?, detail_json=? WHERE id=?', (account, canonical({**detail, 'matched': reason}), row['id']))
        return None
    if not readable:
        raise _Unreadable('This statement layout is not supported yet', found=facts)
    return _save(db, row['id'], 'needs_account', detail={**detail, 'likely': likely, 'suggested': identify.suggestion(facts), 'start': facts.get('start'), 'end': facts.get('end')})


def assign(db, person, upload_id, account, *, actor='web'):
    """The person says which account a file is for; its number is remembered for the next one."""
    row = _row(db, upload_id)
    if row['status'] == 'imported':
        raise UploadError('An imported statement stays in its account')
    _check_account(db, person, account)
    _check_new(db, row['sha256'], row['person_id'], account, upload_id)
    detail = {k: v for k, v in json.loads(row['detail_json']).items() if k in KEPT}
    with db.atomic():
        db.connection.execute('UPDATE statement_uploads SET account_id=?, person_id=?, detail_json=? WHERE id=?',
                              (account, owners.main_owner(db, account), canonical({**detail, 'matched': 'chosen by you'}), upload_id))
        wealth._event(db, person, 'upload', str(upload_id), 'account', {'account_id': account}, actor)
    result = read(db, upload_id)
    if result['status'] != 'problem':  # a wrong pick must not teach the wrong number
        identify.learn(db, account, _printed(db, _row(db, upload_id)))
    return result


def _printed(db, row):
    """The number endings on the file itself."""
    found = (json.loads(row['detail_json']).get('found') or {}).get('endings')
    if found or row['media'] != 'pdf':
        return found or []
    try:
        return identify.endings(extract_pdf(_content(row)))
    except Exception:  # scans and damaged files show none
        return []


def without_account(db, person):
    return [r[0] for r in db.connection.execute("SELECT id FROM statement_uploads WHERE person_id=? AND status='needs_account' ORDER BY id", (person,))]


def plan_of(db, account):
    row = db.connection.execute('SELECT plan FROM account_plans WHERE account_id=?', (account,)).fetchone()
    return row and row[0]


def _kind(db, account):
    return 'credit' if plan_of(db, account) in wealth.OWED else 'bank'


def _day(text, fmt):
    try:
        return datetime.strptime(' '.join(str(text).split()), fmt).date().isoformat()
    except ValueError:
        return None


def _amount(text):
    clean = re.sub(r'[^\d.,()\-−]', '', str(text or ''))
    decimal = re.fullmatch(r'(\(?[-−]?[\d.]+),(\d{1,2})(\)?[-−]?)', clean)
    if decimal:  # 1.234,56: a comma with one or two digits after it is the decimal sign
        clean = decimal[1].replace('.', '') + '.' + decimal[2] + decimal[3]
    return units(clean) if re.search(r'\d', clean) else None


def guess_columns(rows):
    """A starting point for the column picker, from header names and values."""
    has_header = bool(rows) and not any(_day(c, f) for c in rows[0] for f in DATE_FORMATS.values())
    header = [c.strip() for c in rows[0]] if rows else []
    body = [r for r in rows[1 if has_header else 0:] if any(c.strip() for c in r)][:50]

    def find(pattern, taken=()):
        return next((i for i, name in enumerate(header) if has_header and i not in taken and re.search(pattern, name, re.I)), None)

    def fits(i, fmt):
        return i is not None and body and all(len(r) > i and _day(r[i], fmt) for r in body)
    day = find(r'transaction date|^date|date')
    if day is None:
        day = next((i for i in range(len(header)) if any(fits(i, f) for f in DATE_FORMATS.values())), None)
    fmt = next((name for name, f in DATE_FORMATS.items() if fits(day, f)), 'YYYY-MM-DD')
    description = find(r'descri|merchant|payee|details|memo|narrative|name', (day,))
    if description is None:  # the wordiest column
        words = {i: sum(len(re.findall(r'[^\W\d_]', r[i])) for r in body if len(r) > i) for i in range(len(header)) if i != day}
        description = max(words, key=words.get) if words and max(words.values()) else None
    out, into = find(r'debit|withdraw|money out|paid out'), find(r'credit|deposit|money in|paid in')
    split = out is not None and into is not None and out != into
    balance = find(r'balance')
    return {'has_header': has_header, 'date': day, 'date_format': fmt, 'description': description,
            'amount': None if split else find(r'amount|cad', (balance,)), 'out': out if split else None, 'in': into if split else None, 'balance': balance, 'positive': 'in'}


def check_columns(columns, width):
    clean = {'has_header': bool(columns.get('has_header')), 'positive': 'out' if columns.get('positive') == 'out' else 'in',
             'date_format': columns.get('date_format') if columns.get('date_format') in DATE_FORMATS else 'YYYY-MM-DD'}
    for key in ('date', 'description', 'amount', 'out', 'in', 'balance'):
        value = columns.get(key)
        clean[key] = value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < width else None
    if clean['date'] is None or clean['description'] is None:
        raise UploadError('Choose the date and description columns')
    if clean['amount'] is None and (clean['out'] is None or clean['in'] is None):
        raise UploadError('Choose the amount column, or both the money out and money in columns')
    return clean


def csv_documents(base, rows, columns, kind):
    """One document per calendar month, so a yearly download fills every month of the checklist."""
    body = [(n, r) for n, r in enumerate(rows, start=1) if any(c.strip() for c in r)][1 if columns['has_header'] else 0:]
    if len(body) > MAX_ROWS:
        raise ParseError(f'That is more than {MAX_ROWS} rows; split the file')
    fmt, parsed = DATE_FORMATS[columns['date_format']], []
    cell = lambda r, key: r[columns[key]] if columns[key] is not None and columns[key] < len(r) else ''
    for number, r in body:
        day = _day(cell(r, 'date'), fmt)
        if not day:
            raise ParseError(f'Row {number}: “{cell(r, "date")}” is not a {columns["date_format"]} date')
        if columns['amount'] is not None:
            amount = _amount(cell(r, 'amount'))
            signed = None if amount is None else amount if columns['positive'] == 'out' else -amount
        else:
            out, into = _amount(cell(r, 'out')), _amount(cell(r, 'in'))
            signed = None if out is None and into is None else abs(out or 0) - abs(into or 0)
        if signed is None:
            raise ParseError(f'Row {number} has no amount')
        parsed.append({'row': number, 'date': day, 'description': ' '.join(cell(r, 'description').split()) or 'No description',
                       'signed': signed, 'balance': _amount(cell(r, 'balance'))})
    if not parsed:
        raise ParseError('There are no transactions in this file')
    ordered = parsed if parsed[0]['date'] <= parsed[-1]['date'] else parsed[::-1]
    ordered, sign = _chain(ordered, kind)
    months, last = defaultdict(list), max(p['date'] for p in parsed)
    for p in ordered:
        months[p['date'][:7]].append(p)
    documents = []
    for month, items in sorted(months.items()):
        document = {**base, 'format': ROWS, 'account_kind': kind, 'start': f'{month}-01',
                    'end': last if month == date.today().isoformat()[:7] else _month_end(f'{month}-01'),
                    'rows': [{'row': p['row'], 'date': p['date'], 'description': p['description'], 'amount': quantity(p['signed'])} for p in items]}
        if sign:
            document.update(opening=quantity(items[0]['balance'] - sign * items[0]['signed']), closing=quantity(items[-1]['balance']), basis='running balance column')
        documents.append(document)
    return documents


def _chain(rows, kind):
    """Rows in the order their running balance follows, and how money out moves it (+1 owed, -1 held); sign 0 if it never adds up."""
    if any(r['balance'] is None for r in rows):
        return rows, 0
    sign = 1 if kind == 'credit' else -1
    for candidate in (rows, sorted(rows[::-1], key=lambda r: r['date']), rows[::-1]):
        dates = [r['date'] for r in candidate]
        if dates == sorted(dates) and all(b['balance'] == a['balance'] + sign * b['signed'] for a, b in zip(candidate, candidate[1:])):
            return candidate, sign
    return rows, 0


def _bind(db, documents, skip_lookalikes=True):
    """Say for every row whether it is new or already in the ledger, so overlapping files never count twice."""
    exact, loose = defaultdict(list), defaultdict(list)
    account = documents[0]['account']
    for r in db.connection.execute('SELECT id,date,description,amount_minor FROM transactions WHERE account_id=? ORDER BY date,position,id', (account,)):
        exact[r['date'], description_key(r['description']), r['amount_minor']].append(r['id'])
        loose[r['date'], r['amount_minor']].append(r['id'])
    used, lookalikes, pending = set(), 0, []
    for document in documents:
        document['bindings'] = {}
        for index, row in enumerate(document['rows']):
            minor = cents(row['amount'])
            match = next((i for i in exact[row['date'], description_key(row['description']), minor] if i not in used), None)
            if match:
                used.add(match)
                document['bindings'][str(index)] = match
            else:
                pending.append((document, index, row['date'], minor))
    for document, index, day, minor in pending:
        match = next((i for i in loose[day, minor] if i not in used), None)
        lookalikes += bool(match)
        if match and skip_lookalikes:
            used.add(match)
            document['bindings'][str(index)] = match
        else:
            document['bindings'][str(index)] = 'new'
    return lookalikes


def _partner(db, row, fmt, result):
    """A Shakepay card and wallet statement of one month prove each other, so they are imported together."""
    if not fmt.startswith('shakepay-'):
        return None
    for other in db.connection.execute("SELECT * FROM statement_uploads WHERE person_id=? AND id<>? AND media='pdf' AND account_id IS NOT NULL AND status IN ('ready','problem') ORDER BY id DESC",
                                       (row['person_id'], row['id'])):
        try:
            documents, other_fmt = _documents(db, dict(other), _content(other))
            found = parse_pages(extract_pdf(_content(other)), other_fmt)
        except (_Columns, ValueError, OSError):
            continue
        if other_fmt.startswith('shakepay-') and other_fmt != fmt and (found.start, found.end) == (result.start, result.end):
            return dict(other), documents
    return None


def _plan(db, row, skip_lookalikes=True):
    from finance.sorting.rules import documents_for_accounts
    content = _content(row)
    documents, fmt = _documents(db, row, content)
    lookalikes = _bind(db, documents, skip_lookalikes) if fmt == ROWS else 0
    partner = None
    if fmt.startswith('shakepay-'):
        partner = _partner(db, row, fmt, parse_pages(extract_pdf(content), fmt))
        if partner:
            documents = [{**d, 'pair': f'upload-{min(row["id"], partner[0]["id"])}'} for d in (*documents, *partner[1])]
    config = {**CONFIG, 'known_rules_by_account': documents_for_accounts(db, [d['account'] for d in documents])}
    return plan_batch(db, documents, config), config, fmt, partner and partner[0], lookalikes


def decide(db, row, entries, config, suggestions):
    """Every row of an upload with its type, category and who decided it: rule, seen (same merchant before), jev, ai, you."""
    from finance.sorting.merchants import merchant_key
    from finance.sorting.rules import accounts_of
    from .batch import origin
    accounts = accounts_of(db, row['person_id'])
    seen = defaultdict(set)
    if accounts:
        for r in db.connection.execute("SELECT description,accepted_category FROM transactions WHERE kind='spending' AND accepted_category IS NOT NULL "
                                       f"AND account_id IN ({','.join('?' * len(accounts))})", accounts):
            seen[merchant_key(r['description'])].add(r['accepted_category'])
    answers = {r['merchant_key']: r['answer'] for r in db.connection.execute(
        "SELECT merchant_key,answer FROM upload_questions WHERE upload_id=? AND status='answered'", (row['id'],))}
    rows = []
    for entry in entries:
        fresh, bindings, result = set(entry['new_origins']), entry['document'].get('bindings', {}), entry['result']
        shape = type('Shape', (), {'format': result['format'], 'logical_hash': entry['logical_hash']})
        for i, raw in enumerate(result['flows']):
            flow = Flow(**raw)
            try:
                kind, category, reason = policy(config, flow, row['account_id'], result['format'], paired_funding=True)
            except ParseError:
                kind, category, reason = 'spending', None, None
            key, by = merchant_key(flow.description), 'rule' if reason else None
            if kind == 'spending' and not category:
                if key in answers and _still(db, answers[key]):
                    kind, category, by = (*choice(db, answers[key]), 'you')
                elif len(seen.get(key, ())) == 1:
                    category, by = next(iter(seen[key])), 'seen'
                elif key in suggestions and _still(db, suggestions[key]['choice']):
                    kind, category, by = (*choice(db, suggestions[key]['choice']), suggestions[key]['by'])
            rows.append({'date': flow.date, 'description': flow.description, 'amount_minor': flow.signed, 'kind': kind, 'category': category, 'by': by, 'key': key,
                         'new': bindings[str(i)] == 'new' if bindings else origin(shape, flow, i) in fresh})
    return rows


KIND_CHOICES = ('internal_transfer', 'income', 'card_settlement')


def choice(db, value):
    """(type, category id): an answer is a budget category, or a type that isn't spending."""
    if value in KIND_CHOICES:
        return value, None
    try:
        category = db.categories.resolve(value)
    except ValueError:
        category = None
    if not category:
        raise UploadError('Choose a category')
    return 'spending', category


def _still(db, value):
    """Whether an earlier answer still means something: its category may have been removed since."""
    try:
        return choice(db, value)
    except UploadError:
        return None


def current_rows(db, upload_id):
    """All rows of a readable upload as they stand (the preview keeps only the first ones)."""
    row = _row(db, upload_id)
    plan, config, *_ = _plan(db, row)
    mine = [e for e in plan['documents'] if e['document']['account'] == row['account_id'] and not e['reason']]
    return decide(db, row, mine, config, json.loads(row['detail_json']).get('suggestions') or {})


PAIR, OVERLAP = re.compile('paired wallet|card pair|reconciled card|Paired'), re.compile('overlap|existing period|already')


def _settled(db, row, reason):
    """Whether reading the file another way can't help: its rows are here already, or it waits for its pair."""
    return bool(OVERLAP.search(reason) or PAIR.search(reason) and not _pair_read_by_ai(db, row))


def _same_month(db, row, where):
    """Other uploads of this person at the same provider whose statement covers the same dates."""
    found = json.loads(row['detail_json'])
    span = [(d.get('start'), d.get('end')) for d in (found, found.get('found') or {}) if d.get('start')]
    if not span or not row['account_id']:
        return []
    mine, result = db.account(row['account_id'])['institution'], []
    for other in db.connection.execute(f"SELECT * FROM statement_uploads WHERE person_id=? AND id<>? AND media='pdf' AND account_id IS NOT NULL AND account_id<>? AND {where} ORDER BY id",
                                       (row['person_id'], row['id'], row['account_id'])).fetchall():
        detail = json.loads(other['detail_json'])
        if identify.same_bank(db.account(other['account_id'])['institution'], mine) and any((d.get('start'), d.get('end')) == span[0] for d in (detail, detail.get('found') or {})):
            result.append(dict(other))
    return result


def _pair_read_by_ai(db, row):
    """The other half was read by the AI, so the built-in check of one against the other can't happen: read this one the same way."""
    return any(json.loads(o['detail_json']).get('ai') for o in _same_month(db, row, "status IN ('ready','imported')"))


def waiting_for_pair(db, row):
    return [o['id'] for o in _same_month(db, row, "status='problem'")]


def _friendly(reason):
    if 'paired wallet' in reason or 'card pair' in reason or 'reconciled card' in reason:
        return 'Upload the Shakepay card and wallet statements of the same month; they are checked against each other'
    if 'overlap' in reason or 'existing period' in reason:
        return 'Some of these transactions are already in the ledger from another file for this month, so it was not imported'
    if 'reconcile' in reason:
        return f'The amounts don’t add up to the statement’s balances ({reason})'
    return reason


def _prefer_parser(db, row):
    """Drop an AI reading once a built-in parser can read the file (a parser learned its layout since)."""
    detail = json.loads(row['detail_json'])
    if row['media'] != 'pdf' or not detail.get('proposal'):
        return row
    detail = {k: v for k, v in detail.items() if k in ('matched', 'notes')}  # what the AI said about the account and its rows goes too
    try:
        if row['account_id']:
            if any(e['reason'] for e in _plan(db, {**row, 'detail_json': canonical(detail)})[0]['documents']):
                return row
        elif not identify.inspect_pdf(_pages(_content(row)))[1]:
            return row
    except (ValueError, OSError):
        return row
    db.connection.execute('UPDATE statement_uploads SET detail_json=? WHERE id=?', (canonical(detail), row['id']))
    return _row(db, row['id'])


def read(db, upload_id, root=None):
    """(Re)read an upload and store what was found, for the person to check."""
    row = _row(db, upload_id)
    if row['status'] in ('imported', 'dismissed'):
        return public(row)
    row = _prefer_parser(db, row)
    try:
        if not row['account_id']:
            asked = _identify(db, row)
            if asked:
                return asked
            row = _row(db, upload_id)
    except _Unreadable as error:
        return _save(db, upload_id, 'unreadable', reason=str(error), detail={**({'found': error.found} if error.found else {}), 'ai_can': error.ai})
    except (ValueError, OSError) as error:
        return _save(db, upload_id, 'problem', reason=_friendly(str(error)))
    kept = {k: v for k, v in json.loads(row['detail_json']).items() if k in KEPT}
    known = {k: kept[k] for k in ('found', 'matched') if k in kept}
    try:
        plan, config, fmt, partner, lookalikes = _plan(db, row)
    except _Columns as error:
        rows = error.args[0]
        return _save(db, upload_id, 'needs_columns', detail={**known, 'sample': [r[:20] for r in rows[:6]], 'guess': guess_columns(rows)})
    except _Unreadable as error:
        return _save(db, upload_id, 'unreadable', reason=str(error), detail={**known, 'ai_can': error.ai})
    except (ValueError, OSError) as error:
        return _save(db, upload_id, 'problem', reason=_friendly(str(error)), detail=kept)
    mine = [e for e in plan['documents'] if e['document']['account'] == row['account_id']]
    failed = next((e['reason'] for e in plan['documents'] if e['reason']), None)
    if failed:
        if row['media'] == 'pdf' and fmt != ROWS and not _settled(db, row, failed):  # a parser that doesn't understand all of it gives way to the AI
            return _save(db, upload_id, 'unreadable', reason=_friendly(failed), detail={**kept, 'ai_can': True})
        return _save(db, upload_id, 'problem', fmt=fmt, reason=_friendly(failed), detail=kept)
    new = sum(e['transaction_counts']['new'] for e in mine)
    have = sum(e['transaction_counts']['existing'] for e in mine)
    decided = decide(db, row, mine, config, kept.get('suggestions') or {})
    preview = [{k: v for k, v in r.items() if k != 'key'} for r in decided[:PREVIEW_ROWS]]
    balances = [b for e in mine for b in e['result']['balances'] if b['symbol'] == db.account(row['account_id'])['currency']]
    columns = {}
    if row['media'] == 'csv' and fmt == ROWS:  # so the columns can still be corrected
        rows = identify.csv_rows(_text(_content(row)))
        saved = json.loads(db.connection.execute('SELECT columns_json FROM csv_columns WHERE account_id=?', (row['account_id'],)).fetchone()[0])
        columns = {'sample': [r[:20] for r in rows[:6]], 'guess': {k: v for k, v in saved.items() if k != 'header'}}
    return _save(db, upload_id, 'ready', fmt=fmt, detail={
        **kept, **columns, 'start': min(e['result']['start'] for e in mine), 'end': max(e['result']['end'] for e in mine), 'new': new, 'existing': have, 'lookalikes': lookalikes,
        'rows': preview, 'more': max(0, new + have - len(preview)), 'opening_minor': balances[0]['opening'] if balances else None,
        'closing_minor': balances[-1]['closing'] if balances else None, 'with_upload': partner['id'] if partner else None, 'ai': 'proposal' in kept, 'coins': len([a for e in mine for a in e['result']['assets']])})


def set_columns(db, upload_id, columns, *, actor='web'):
    """Remember what this account's CSV columns mean, then read the file with them."""
    row = _row(db, upload_id)
    if row['media'] != 'csv' or row['status'] in ('imported', 'dismissed'):
        raise UploadError('This file has no columns to choose')
    rows = identify.csv_rows(_text(_content(row)))
    clean = {**check_columns(columns if isinstance(columns, dict) else {}, max(map(len, rows))), 'header': [c.strip() for c in rows[0]]}
    try:
        csv_documents({}, rows, clean, _kind(db, row['account_id']))  # say what's wrong before remembering it
    except ParseError as error:
        raise UploadError(str(error)) from None
    with db.atomic():
        db.connection.execute('INSERT INTO csv_columns(account_id,columns_json,updated_at) VALUES(?,?,?) ON CONFLICT(account_id) DO UPDATE SET '
                              'columns_json=excluded.columns_json, updated_at=excluded.updated_at', (row['account_id'], canonical(clean), wealth._now()))
    return read(db, upload_id)


def confirm(db, upload_id, root, *, skip_lookalikes=True, actor='web'):
    """Import what the person checked, then categorize it with their own rules."""
    row = _row(db, upload_id)
    if row['status'] == 'imported':  # clicked twice, or it came in with its Shakepay pair
        return public(row)
    if row['status'] != 'ready' or row['job']:
        raise UploadError('This upload is still being worked on' if row['job'] else 'This upload is not ready to import')
    plan, config, fmt, partner, _ = _plan(db, row, skip_lookalikes)
    documents = [{**e['document'], 'archive_root': str(root)} for e in plan['documents']]
    plan = plan_batch(db, documents, config)
    failed = next((e['reason'] for e in plan['documents'] if e['reason']), None)
    if failed:
        raise UploadError(_friendly(failed))
    outcome = apply_batch(db, plan, config)
    if not outcome['complete']:
        raise UploadError(_friendly(next(d['reason'] for d in outcome['documents'] if d['disposition'] == 'rejected')))
    added = sum(d.get('transactions', 0) for d in outcome['documents'])
    source_ids = [d['source_id'] for d in outcome['documents'] if d.get('source_id')]
    marks = ','.join('?' * len(source_ids))
    from finance.sorting.rules import apply_rules
    apply_rules(db, row['person_id'], apply=True, only={r[0] for r in db.connection.execute(
        f'SELECT transaction_id FROM transaction_sources WHERE source_id IN ({marks})', source_ids)})
    for item in [row, partner] if partner else [row]:
        _apply_decisions(db, item, source_ids, actor)
        month = db.connection.execute(f'SELECT MAX(period) FROM sources WHERE account_id=? AND id IN ({marks})', (item['account_id'], *source_ids)).fetchone()[0]
        identify.learn(db, item['account_id'], _printed(db, item), month and month[:7])
    unsorted = db.connection.execute(
        "SELECT COUNT(*) FROM transactions t WHERE t.kind='spending' AND t.accepted_category IS NULL AND EXISTS "
        f"(SELECT 1 FROM transaction_sources ts WHERE ts.transaction_id=t.id AND ts.source_id IN ({marks}))", source_ids).fetchone()[0]
    for item in [row, partner] if partner else [row]:
        kept = {k: v for k, v in json.loads(item['detail_json']).items() if k in ('start', 'end', 'ai', 'matched')}
        _save(db, item['id'], 'imported', fmt=item['format'], detail={**kept, 'added': added, 'uncategorized': unsorted, 'source_ids': source_ids})
        wealth._event(db, item['person_id'], 'upload', str(item['id']), 'import', {'added': added, 'sources': source_ids}, actor)
    return public(_row(db, upload_id))


def _apply_decisions(db, row, source_ids, actor):
    """Put the person's answers (as their own choices) and the AI's suggestions (as automatic ones) on the imported rows."""
    from finance.sorting.categorize import apply_categories
    from finance.sorting.merchants import merchant_key
    from finance.sorting.overrides import override
    if not source_ids:
        return
    suggestions = json.loads(row['detail_json']).get('suggestions') or {}
    answers = {r['merchant_key']: r['answer'] for r in db.connection.execute(
        "SELECT merchant_key,answer FROM upload_questions WHERE upload_id=? AND status='answered'", (row['id'],))}
    changes, chosen = [], defaultdict(list)
    for t in open_transactions(db, row['account_id'], source_ids):
        key = merchant_key(t['description'])
        if key in answers and _still(db, answers[key]):
            chosen[answers[key]].append(t['id'])
        elif key in suggestions and _still(db, suggestions[key]['choice']):
            kind, category = choice(db, suggestions[key]['choice'])
            changes.append({'id': t['id'], 'from': {'kind': 'spending', 'category': None}, 'to': {'kind': kind, 'category': category},
                            'source': suggestions[key]['by'], 'reason': f'{"Jev" if suggestions[key]["by"] == "jev" else "AI"} on statement upload'})
    apply_categories(db, {'changes': changes})
    for value, ids in chosen.items():
        kind, category = choice(db, value)
        override(db, ids, kind=kind, category=category, reason=f'Answered on statement upload (web: {actor})')


def open_transactions(db, account, source_ids):
    """Imported spending from these files that still has no category."""
    if not source_ids:
        return []
    return db.connection.execute(
        "SELECT id,description,date,amount_minor FROM transactions WHERE account_id=? AND kind='spending' AND accepted_category IS NULL AND id IN "
        f"(SELECT transaction_id FROM transaction_sources WHERE source_id IN ({','.join('?' * len(source_ids))})) ORDER BY date,id", (account, *source_ids)).fetchall()


def dismiss(db, upload_id, *, restore=False, actor='web'):
    row = _row(db, upload_id)
    if row['status'] == 'imported':
        raise UploadError('An imported statement stays in the ledger')
    if restore:
        db.connection.execute("UPDATE statement_uploads SET status='unreadable' WHERE id=?", (upload_id,))
        return read(db, upload_id)
    db.connection.execute('UPDATE statement_uploads SET job=NULL, job_id=NULL WHERE id=?', (upload_id,))
    return _save(db, upload_id, 'dismissed')


# --- statements imported before uploads existed (CLI only) ------------------------------

def _shown(db, account, content, filename, stored):
    """(rows, start, end) of a file read again the way it was imported. A row is its date and amount: wording may be read better now."""
    row = {'path': filename, 'account_id': account, 'media': 'csv', 'detail_json': '{}'}
    documents = [{'path': filename, 'account': account, 'format': d['format'], 'institution_confirmed': True} for d in stored] if _is_pdf(content) \
        else _documents(db, row, content)[0]
    results = [parse_document(db, d, content=content)[0] for d in documents]
    rows = Counter((f.date, 'CAD', f.signed) for r in results for f in r.flows) + Counter((e.date, e.symbol, e.quantity_units) for r in results for e in r.assets)
    return rows, min((r.start for r in results), default=None), max((r.end for r in results), default=None)


def _kept(db, ids):
    """The rows the ledger has from these sources, as `_shown` gives them, and how many are transactions."""
    marks, rows, transactions = ','.join('?' * len(ids)), Counter(), set()
    for r in db.connection.execute(f'SELECT transaction_id, raw_json FROM statement_rows WHERE source_id IN ({marks})', ids):
        raw = json.loads(r['raw_json'])
        rows[(raw['date'], 'CAD', Flow(**raw).signed) if r['transaction_id'] else (raw['date'], raw['symbol'], raw['quantity_units'])] += 1
        transactions |= {r['transaction_id']} - {None}
    if not rows:  # the first importer only linked transactions to their file
        for r in db.connection.execute(f'SELECT t.id, t.date, t.amount_minor FROM transaction_sources x JOIN transactions t ON t.id=x.transaction_id WHERE x.source_id IN ({marks})', ids):
            rows[r['date'], 'CAD', r['amount_minor']] += 1
            transactions.add(r['id'])
    return rows, len(transactions)


def _is_pdf(content):
    return content[:1024].lstrip().startswith(b'%PDF-')


def backfill(db, *, apply=False, actor='cli'):
    """An imported upload for every statement file that has none. The ledger must hold the very same file (SHA-256); it is read
    again too, and one whose dates and amounts differ from the ledger is left out. A file today's parsers can't read is added
    with the reason in the report. Transactions are never added or changed."""
    files, report = defaultdict(list), {'added': [], 'already': 0, 'left_out': [], 'applied': apply}
    for source in db.connection.execute("SELECT * FROM sources WHERE kind='Statements' ORDER BY period, id").fetchall():
        files[source['account_id'], source['sha256']].append(source)
    with db.atomic():
        for (account, sha), sources in files.items():
            ids, first, unread = [s['id'] for s in sources], sources[0], None
            if db.connection.execute("SELECT 1 FROM statement_uploads WHERE sha256=? AND account_id=? AND status<>'dismissed'", (sha, account)).fetchone():
                report['already'] += 1
                continue
            about = {'account_id': account, 'filename': first['filename'], 'source_ids': ids}
            stored = db.connection.execute(f"SELECT * FROM statement_documents WHERE source_id IN ({','.join('?' * len(ids))}) ORDER BY period_start", ids).fetchall()
            start, end = (stored[0]['period_start'], max(d['period_end'] for d in stored)) if stored else (None, None)
            try:
                path = registered_source_path(db, first)
                content = path.read_bytes()
                if hashlib.sha256(content).hexdigest() != sha:
                    raise UploadError('The archived file changed on disk')
                have, transactions = _kept(db, ids)
                try:
                    shown, first_day, last_day = _shown(db, account, content, first['filename'], stored)
                except (_Columns, ParseError) as error:
                    if not stored or not have:
                        raise UploadError(f'It can’t be read, and the ledger has no statement for it ({error})') from None
                    unread = 'its columns are not known' if isinstance(error, _Columns) else str(error)
                else:
                    if shown != have:
                        raise UploadError(f'Reads differently now: {(shown - have).total()} rows not in the ledger, {(have - shown).total()} no longer read')
                    start, end = start or first_day, end or last_day
            except (ValueError, OSError) as error:
                report['left_out'].append({**about, 'reason': str(error)})
                continue
            detail = {'start': start, 'end': end, 'added': transactions, 'source_ids': ids}
            report['added'].append({**about, **detail, **({'not_read_again': unread} if unread else {})})
            if not apply:
                continue
            owner, when = owners.main_owner(db, account), json.loads(first['metadata_json']).get('registered_at') or wealth._now()
            upload_id = db.connection.execute('SELECT COALESCE(MAX(id),0)+1 FROM statement_uploads').fetchone()[0]
            db.connection.execute("INSERT INTO statement_uploads(id,person_id,account_id,filename,media,sha256,size,path,status,format,detail_json,created_at,updated_at) "
                                  "VALUES(?,?,?,?,?,?,?,?,'imported',?,?,?,?)", (upload_id, owner, account, _name(first['filename']), 'pdf' if _is_pdf(content) else 'csv',
                                                                                 sha, len(content), str(path), stored[0]['format'] if stored else None, canonical(detail), when, when))
            wealth._event(db, owner, 'upload', str(upload_id), 'backfill', {'account_id': account, 'sha256': sha, 'sources': ids}, actor)
    return report


# --- the AI job's side (CLI only) ------------------------------------------------------

def waiting_for_ai(db):
    """Unreadable PDFs of people the admin switched AI parsing on for."""
    return [{'id': r['id'], 'person_id': r['person_id'], 'account_id': r['account_id'], 'filename': r['filename'], 'path': r['path'], 'reason': r['reason'],
             'account_kind': _kind(db, r['account_id']) if r['account_id'] else None} for r in db.connection.execute(
        "SELECT u.* FROM statement_uploads u JOIN people p ON p.id=u.person_id WHERE u.status='unreadable' AND u.media='pdf' AND p.ai_parsing=1 AND p.active=1 ORDER BY u.id")]


def propose(db, upload_id, proposal, found=None):
    """Rows an AI read from a PDF. They must reconcile to the printed balances; the person still confirms them."""
    row = _row(db, upload_id)
    if not admin.allowed(db, row['person_id'], 'ai_parsing'):
        raise owners.AccessError('AI parsing is off for this person')
    if row['media'] != 'pdf' or row['status'] not in ('unreadable', 'problem'):
        raise UploadError('This upload is not waiting to be read')
    if not isinstance(proposal, dict) or not {'start', 'end', 'opening', 'closing', 'rows'} <= set(proposal) <= {'start', 'end', 'opening', 'closing', 'rows', 'coins'} or len(proposal['rows']) > MAX_ROWS:
        raise UploadError('A proposal has start, end, opening, closing and rows, and coins for a crypto account')
    rows = [{'row': n, **{k: r.get(k) for k in ('date', 'description', 'amount', 'time', 'movement') if r.get(k)}} for n, r in enumerate(proposal['rows'], start=1)]
    proposal = {**proposal, 'rows': rows, 'basis': 'printed balances, read by AI'}
    before = {k: v for k, v in json.loads(row['detail_json']).items() if k in ('found', 'matched', 'notes')}
    found = {**(before.get('found') or {}), **(found or {})}
    if not row['account_id']:
        if not found.get('plan'):
            raise UploadError('Choose the account first')
        parse_rows({**proposal, 'account_kind': 'credit' if found['plan'] in identify.OWED else 'bank', 'currency': found.get('currency')}, 'Statement', row['sha256'])
    _save(db, upload_id, 'unreadable', reason=row['reason'], detail={**before, 'found': found, 'proposal': proposal})
    result = read(db, upload_id)
    if result['status'] not in ('ready', 'needs_account'):  # never keep a reading that doesn't add up
        _save(db, upload_id, 'unreadable', reason=row['reason'], detail={**before, 'ai_can': True})
        raise UploadError(result['reason'] or 'The rows could not be read')
    return result
