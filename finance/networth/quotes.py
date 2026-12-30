"""Live prices for the Net Worth page (keyless public sources).

Requests carry only ticker symbols: nothing about the person, accounts or amounts.
- BTC-CAD, ETH-CAD: Kraken public Ticker (latest) and OHLC (daily closes).
- XEQT.TO, USD-CAD: Yahoo Finance chart API (latest + daily closes). Unofficial, so
  USD-CAD falls back to the Bank of Canada daily rate (Valet API) when Yahoo fails.
The job writes `quotes` (latest) and `prices` (daily closes) through LedgerDB; the web reads both.
"""
from datetime import datetime, timezone
import json
import threading
from urllib.parse import quote
from urllib.request import Request, urlopen

from finance.household import settings
from .wealth import record_price, record_quote

USER_AGENT = 'Mozilla/5.0 (compatible; finance-api)'
KRAKEN = {'BTC-CAD': ('XBTCAD', 'CAD'), 'ETH-CAD': ('ETHCAD', 'CAD')}
YAHOO = {'XEQT.TO': ('XEQT.TO', 'CAD'), 'USD-CAD': ('CAD=X', 'CAD')}
INTERVAL_SECONDS = 300


def http_get(url, timeout=15):
    request = Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https hosts below
        return json.loads(response.read(2_000_000))


def micros(value):
    return int(round(float(value) * 1_000_000))


def _day(seconds):
    return datetime.fromtimestamp(int(seconds), timezone.utc).date().isoformat()


def kraken(symbol, get):
    pair, currency = KRAKEN[symbol]
    ticker = get(f'https://api.kraken.com/0/public/Ticker?pair={pair}')
    if ticker.get('error'):
        raise ValueError(f'kraken: {ticker["error"]}')
    last = next(iter(ticker['result'].values()))['c'][0]
    ohlc = get(f'https://api.kraken.com/0/public/OHLC?pair={pair}&interval=1440')
    rows = next(v for k, v in ohlc['result'].items() if k != 'last')
    closes = [(_day(r[0]), micros(r[4])) for r in rows[-400:]]
    return {'price_micros': micros(last), 'currency': currency, 'source': 'kraken', 'closes': closes}


def yahoo(symbol, get):
    ticker, currency = YAHOO[symbol]
    data = get(f'https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker)}?range=1y&interval=1d')
    result = data['chart']['result'][0]
    meta = result['meta']
    closes = [(_day(t), micros(c)) for t, c in zip(result.get('timestamp') or [], result['indicators']['quote'][0]['close']) if c]
    return {'price_micros': micros(meta['regularMarketPrice']), 'currency': meta.get('currency') or currency,
            'source': 'yahoo', 'closes': closes}


def bank_of_canada_usdcad(get):
    data = get('https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json?recent=40')
    obs = [(o['d'], micros(o['FXUSDCAD']['v'])) for o in data['observations'] if o.get('FXUSDCAD', {}).get('v')]
    return {'price_micros': obs[-1][1], 'currency': 'CAD', 'source': 'bank-of-canada', 'closes': obs}


def fetch_all(get=http_get):
    """Returns {symbol: quote-or-error}. One failing source never blocks the others."""
    out = {}
    for symbol in KRAKEN:
        try:
            out[symbol] = kraken(symbol, get)
        except Exception as error:  # noqa: BLE001 - network/shape errors are reported, not raised
            out[symbol] = {'error': f'{error.__class__.__name__}: {error}'[:200]}
    for symbol in YAHOO:
        try:
            out[symbol] = yahoo(symbol, get)
        except Exception as error:  # noqa: BLE001
            out[symbol] = {'error': f'{error.__class__.__name__}: {error}'[:200]}
            if symbol == 'USD-CAD':
                try:
                    out[symbol] = bank_of_canada_usdcad(get)
                except Exception as fallback:  # noqa: BLE001
                    out[symbol] = {'error': f'yahoo and bank of canada failed: {fallback.__class__.__name__}'}
    return out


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
    results = fetch_all(get)
    with LedgerDB(db_path, create=False) as db:
        stored = store(db, results)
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
                results = fetch_all()
                from finance.ledger.database import LedgerDB
                with lock, LedgerDB(db_path, create=False) as db:
                    stored = store(db, results)
                errors = {k: v['error'] for k, v in results.items() if 'error' in v}
                if errors:
                    print(f'[finance-api] quotes stored {stored}; errors {errors}', flush=True)
            except Exception as error:  # noqa: BLE001 - keep the loop alive
                print(f'[finance-api] quote job failed: {error.__class__.__name__}', flush=True)
            wake.wait(interval)

    thread = threading.Thread(target=loop, name='quotes', daemon=True)
    thread.start()
    return thread
