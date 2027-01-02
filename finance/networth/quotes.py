"""Live prices for the Net Worth page (keyless public sources), in every currency someone sees totals in.

Requests carry only ticker symbols: nothing about the person, accounts or amounts.
- BTC and ETH: Kraken public Ticker (latest) and OHLC (daily closes); through US dollars where Kraken has no pair.
- Every other currency something is kept in: Yahoo Finance chart API (latest + daily closes), always against the US dollar, as
  many pairs don't exist directly. It is unofficial, so the Canadian dollar falls back to the Bank of Canada (Valet API) and the
  rest to the European Central Bank's daily rates (Frankfurter).
- XEQT.TO (Yahoo), with Canadian registered accounts on.
The first round after a start asks for ten years of rates, so that old spending can be converted at the rate of its day; later ones for a year.
The job writes `quotes` (latest) and `prices` (daily closes) through LedgerDB as BTC-EUR, USD-EUR and so on; the web reads both.
"""
from datetime import datetime, timedelta, timezone
import json
import threading
from urllib.parse import quote
from urllib.request import Request, urlopen

from finance.household import settings
from finance.ledger import currencies
from .wealth import record_price, record_quote

USER_AGENT = 'Mozilla/5.0 (compatible; finance-api)'
KRAKEN = {'BTC': 'XBT', 'ETH': 'ETH'}
KRAKEN_MONEY = ('AUD', 'CAD', 'CHF', 'EUR', 'GBP', 'USD')
INTERVAL_SECONDS = 300


def http_get(url, timeout=15):
    request = Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https hosts below
        return json.loads(response.read(2_000_000))


def micros(value):
    return int(round(float(value) * 1_000_000))


def _day(seconds):
    return datetime.fromtimestamp(int(seconds), timezone.utc).date().isoformat()


def kraken(coin, money, get):
    pair = KRAKEN[coin] + money
    ticker = get(f'https://api.kraken.com/0/public/Ticker?pair={pair}')
    if ticker.get('error'):
        raise ValueError(f'kraken: {ticker["error"]}')
    last = next(iter(ticker['result'].values()))['c'][0]
    ohlc = get(f'https://api.kraken.com/0/public/OHLC?pair={pair}&interval=1440')
    rows = next(v for k, v in ohlc['result'].items() if k != 'last')
    return _quote(float(last), {_day(r[0]): float(r[4]) for r in rows[-400:]}, money, 'kraken')


def yahoo(ticker, currency, get, years=1):
    data = get(f'https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker)}?range={years}y&interval=1d')
    result = data['chart']['result'][0]
    meta = result['meta']
    closes = {_day(t): float(c) for t, c in zip(result.get('timestamp') or [], result['indicators']['quote'][0]['close']) if c}
    return _quote(float(meta['regularMarketPrice']), closes, meta.get('currency') or currency, 'yahoo')


def bank_of_canada(get):
    data = get('https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json?recent=40')
    closes = {o['d']: float(o['FXUSDCAD']['v']) for o in data['observations'] if o.get('FXUSDCAD', {}).get('v')}
    return _quote(closes[max(closes)], closes, 'CAD', 'bank-of-canada')


def central_bank(money, get, years=1):
    since = (datetime.now(timezone.utc).date() - timedelta(days=366 * years)).isoformat()
    data = get(f'https://api.frankfurter.dev/v1/{since}..?base=USD&symbols={money}')
    closes = {day: float(rates[money]) for day, rates in data['rates'].items()}
    return _quote(closes[max(closes)], closes, money, 'ecb')


def _quote(price, closes, currency, source):
    return {'price': price, 'closes': closes, 'currency': currency, 'source': source}


def _tried(*ways):
    """The first way that works, else what went wrong with the first one."""
    problem = None
    for way in ways:
        try:
            return way()
        except Exception as error:  # noqa: BLE001 - network/shape errors are reported, not raised
            problem = problem or {'error': f'{error.__class__.__name__}: {error}'[:200]}
    return problem


def per_dollar(money, get, years=1):
    """How much of a currency one US dollar is."""
    if money == 'USD':
        return _quote(1.0, {}, 'USD', 'fixed')
    return _tried(lambda: yahoo(f'{money}=X', money, get, years), lambda: bank_of_canada(get) if money == 'CAD' and years == 1 else central_bank(money, get, years))


def _combined(top, bottom, work, currency):
    """Two quotes worked into one, day by day; a day one of them has no close for uses its last one before."""
    failed = next((q for q in (top, bottom) if 'error' in q), None)
    if failed:
        return failed
    closes, last = {}, [None, None]
    for day in sorted({*top['closes'], *bottom['closes']}):
        last = [q['closes'].get(day, 1.0 if q['source'] == 'fixed' else before) for q, before in zip((top, bottom), last)]
        if None not in last:
            closes[day] = work(*last)
    source = next(q['source'] for q in (top, bottom) if q['source'] != 'fixed')
    return _quote(work(top['price'], bottom['price']), closes, currency, source)


def fetch_all(get=http_get, homes=('CAD',), others=('USD',), funds=True, years=1):
    """Returns {symbol: quote-or-error}, in each of `homes`. One failing source never blocks the others."""
    answers, out = {}, {}

    def once(url):  # several currencies to show totals in share most of what is asked
        if url not in answers:
            answers[url] = get(url)
        return answers[url]
    for home in homes:
        out.update(_in_one(once, home, others, years))
    if funds:
        out['XEQT.TO'] = _tried(lambda: yahoo('XEQT.TO', 'CAD', get))
    return {symbol: q if 'error' in q else {'price_micros': micros(q['price']), 'currency': q['currency'], 'source': q['source'],
                                            'closes': [(day, micros(close)) for day, close in sorted(q['closes'].items())]} for symbol, q in out.items()}


def _in_one(get, home, others, years):
    out = {}
    others = [c for c in others if c != home]
    dollars = {c: per_dollar(c, get, years) for c in {home, *others}} if others or home not in KRAKEN_MONEY else {}
    for money in others:
        out[f'{money}-{home}'] = _combined(dollars[home], dollars[money], lambda a, b: a / b, home)
    for coin in KRAKEN:
        if home in KRAKEN_MONEY:
            out[f'{coin}-{home}'] = _tried(lambda coin=coin: kraken(coin, home, get))
        else:
            out[f'{coin}-{home}'] = _combined(_tried(lambda coin=coin: kraken(coin, 'USD', get)), dollars[home], lambda a, b: a * b, home)
    return out


def wanted(db):
    """What to ask for. Ten years while a pair hasn't been asked for since the start."""
    homes, others = currencies.viewed(db.connection), currencies.in_use(db.connection)
    pairs = {(home, money) for home in homes for money in others if money != home}
    return {'homes': homes, 'others': others, 'funds': settings.value('canadian_accounts') == 'on', 'years': 1 if pairs <= _long else 10}


_long = set()  # (main currency, other one) whose whole history was asked for since the start


def _remember(asked, stored):
    if stored:  # a pair without a source isn't asked for again like this; with no answer at all the network was down
        _long.update((home, money) for home in asked['homes'] for money in asked['others'])


def store(db, results, fetched_at=None):
    stored = []
    with db.atomic():
        for symbol, result in results.items():
            if 'error' in result:
                continue
            record_quote(db, symbol, result['price_micros'], result['currency'], result['source'], fetched_at)
            for day, close in result.get('closes', []):
                record_price(db, symbol, day, close, result['currency'], result['source'])
            stored.append(symbol)
    return stored


def run_once(db_path, get=http_get):
    from finance.ledger.database import LedgerDB
    with LedgerDB(db_path, create=False) as db:
        settings.load(db)
        ask_for = wanted(db)
    results = fetch_all(get, **ask_for)
    with LedgerDB(db_path, create=False) as db:
        stored = store(db, results)
    _remember(ask_for, stored)
    return {'stored': stored, 'errors': {k: v['error'] for k, v in results.items() if 'error' in v}}


wake = threading.Event()  # switched on: don't wait for the next round


def start_background(db_path, lock, interval=INTERVAL_SECONDS):
    """Refresh quotes forever on a daemon thread (finance-api only), while the household has live prices on."""
    def loop():
        while True:
            wake.clear()
            if settings.value('prices').lower() != 'on':
                wake.wait(interval)
                continue
            try:
                from finance.ledger.database import LedgerDB
                with lock, LedgerDB(db_path, create=False) as db:
                    ask_for = wanted(db)
                results = fetch_all(**ask_for)
                with lock, LedgerDB(db_path, create=False) as db:
                    stored = store(db, results)
                _remember(ask_for, stored)
                errors = {k: v['error'] for k, v in results.items() if 'error' in v}
                if errors:
                    print(f'[finance-api] quotes stored {stored}; errors {errors}', flush=True)
            except Exception as error:  # noqa: BLE001 - keep the loop alive
                print(f'[finance-api] quote job failed: {error.__class__.__name__}', flush=True)
            wake.wait(interval)

    thread = threading.Thread(target=loop, name='quotes', daemon=True)
    thread.start()
    return thread
