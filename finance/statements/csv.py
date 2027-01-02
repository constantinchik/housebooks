"""Existing exact Amex required-field identity, with complete source rows retained."""
from finance.sorting.transactions import import_csv
from .model import Statement, Flow


def parse_amex(path,namespace,date_format='%d %b %Y',period_start=None,period_end=None,currency='CAD'):
    rows=import_csv(path,namespace=namespace,date_format=date_format,currency=currency)
    if not rows and (not period_start or not period_end):
        raise ValueError('Empty Amex CSV requires explicit statement dates')
    start=period_start or min(r['date'] for r in rows)
    end=period_end or max(r['date'] for r in rows)
    from datetime import date
    if date.fromisoformat(start)>date.fromisoformat(end):raise ValueError('Invalid explicit CSV period')
    result=Statement('amex-csv','Amex','credit',start,end,currency=currency)
    for row in rows:
        signed=int(__import__('decimal').Decimal(row['amount'])*100)
        result.flows.append(Flow(row['date'],row['processed_date'],row['description'],max(signed,0),max(-signed,0),
                           'payment' if row['kind']=='card_settlement' else 'charge' if signed>=0 else 'credit',
                           {'csv_raw':row['raw'],'provenance':row['provenance'][0],'date_basis':'explicit_csv'},origin=row['id']))
    # CSV has no independent balance summary; exhaustive parsed row coverage is explicit.
    result.controls={'csv_rows':len(rows),'signed_cents':sum(r.signed for r in result.flows),
                     'control_basis':'all required-field CSV rows, not an invented statement balance'}
    return result
