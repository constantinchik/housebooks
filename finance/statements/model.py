"""Typed exact-value parse results and statement controls."""
from dataclasses import dataclass, field, asdict
from decimal import Decimal, InvalidOperation
from functools import cached_property


class ParseError(ValueError):
    pass


def units(text, precision=2):
    original=str(text).strip().replace('−','-').replace(',','').replace('CA$','').replace('$','')
    if original.startswith('(') and original.endswith(')'):original='-'+original[1:-1]
    try:value=Decimal(original)
    except InvalidOperation:raise ParseError('Invalid source quantity') from None
    if not value.is_finite() or max(0,-value.as_tuple().exponent)>precision:
        raise ParseError('Unsupported source quantity precision')
    result=int(value*(10**precision))
    if not -(2**63)<result<2**63:raise ParseError('Source quantity exceeds signed integer range')
    return result


def quantity(value, precision=2):
    sign='-' if value<0 else ''; value=abs(value)
    return f'{sign}{value//10**precision}.{value%10**precision:0{precision}d}'


@dataclass
class Flow:
    date: str
    posted: str
    description: str
    debit: int
    credit: int
    source_type: str
    evidence: dict
    timestamp: str | None = None
    balance: int | None = None
    origin: str = ''
    reference: str | None = None

    @property
    def signed(self): return self.debit-self.credit

    def fact(self):
        return {k:v for k,v in vars(self).items() if k not in ('evidence','origin')}


@dataclass
class Asset:
    date: str
    timestamp: str | None
    symbol: str
    kind: str
    quantity_units: int
    quantity_text: str
    description: str
    evidence: dict

    def fact(self):return {k:v for k,v in vars(self).items() if k!='evidence'}


@dataclass
class Balance:
    symbol: str
    opening: int
    debit: int
    credit: int
    closing: int
    evidence: dict

    def check(self, debit, credit, *, liability=False):
        if (debit,credit)!=(self.debit,self.credit):raise ParseError(f'{self.symbol} debit/credit totals do not reconcile')
        expected=self.opening+(debit-credit if liability else credit-debit)
        if expected!=self.closing:raise ParseError(f'{self.symbol} opening/movements/closing do not reconcile')


@dataclass
class Statement:
    format: str
    institution: str
    account_kind: str
    start: str
    end: str
    flows: list[Flow] = field(default_factory=list)
    assets: list[Asset] = field(default_factory=list)
    balances: list[Balance] = field(default_factory=list)
    controls: dict = field(default_factory=dict)
    requires_pair: bool = False
    currency: str = 'CAD'  # of the flows; the built-in layouts are all Canadian

    def check(self):
        for balance in self.balances:
            if balance.symbol==self.currency:
                balance.check(sum(r.debit for r in self.flows),sum(r.credit for r in self.flows),liability=self.account_kind=='credit')
            else:
                balance.check(sum(-r.quantity_units for r in self.assets if r.symbol==balance.symbol and r.quantity_units<0),
                              sum(r.quantity_units for r in self.assets if r.symbol==balance.symbol and r.quantity_units>0))
        if not self.balances and not self.requires_pair:raise ParseError('No independent statement controls')
        return self

    @cached_property
    def logical_hash(self):
        from finance.ledger.storage import digest
        return digest(self.logical())

    def logical(self):
        return {'format':self.format,'start':self.start,'end':self.end,'flows':[r.fact() for r in self.flows],
                'assets':[r.fact() for r in self.assets],
                'balances':[{k:v for k,v in asdict(b).items() if k!='evidence'} for b in self.balances],
                **({'currency':self.currency} if self.currency!='CAD' else {})}  # older hashes stay as they were
