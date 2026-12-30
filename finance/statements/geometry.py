"""Small word/coordinate helpers shared by explicit per-format parsers."""
from dataclasses import dataclass
from datetime import date
import re
from .model import ParseError, units

MONTHS={m.lower():i+1 for i,m in enumerate(('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'))}
MONTH=r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)'
NUMBER=re.compile(r'^[+\-]?(?:\$|CA\$)?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$')


@dataclass
class Line:
    page: int
    y: float
    words: list

    @property
    def text(self):return ' '.join(w[4] for w in sorted(self.words,key=lambda w:w[0]))
    def crop(self,left,right):return Line(self.page,self.y,[w for w in self.words if left<=w[0]<right])
    def evidence(self):return {'page':self.page,'y':self.y,'tokens':self.words}


def lines(pages):
    for page in pages:
        grouped=[]
        for word in sorted(page['words'],key=lambda w:(w[1],w[0])):
            if len(word)<5 or not isinstance(word[4],str):raise ParseError('Malformed PDF word')
            group=next((g for g in grouped[-8:] if abs(g[0]-word[1])<2.5),None)
            if group is None:group=[word[1],[]];grouped.append(group)
            group[1].append(word)
        for y,words in sorted(grouped):yield Line(page['number'],y,sorted(words,key=lambda w:w[0]))


def numbers(words,precision=2):
    result=[]; previous=''
    for w in sorted(words,key=lambda w:w[0]):
        text=w[4].replace('−','-')
        if NUMBER.fullmatch(text) and ('.' in text or precision==8):
            if previous in ('-','+') and text[0] not in ('-','+'):text=previous+text
            result.append((w,units(text,precision),text))
        previous=text
    return result


def one_amount(words,precision=2,optional=False):
    found=numbers(words,precision)
    if not found and optional:return None
    if len(found)!=1:raise ParseError('Missing or ambiguous amount in source cell')
    return found[0][1]


def month_number(month):return MONTHS[month[:3].lower()]


def period(pages):
    # Only explicit statement date grammar, never filenames or current clock.
    text='\n'.join(line.text for line in lines(pages))
    iso=re.findall(r'(\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})',text,re.I)
    spans=[]
    if iso:spans=iso
    else:
        pattern=rf'({MONTH})\s+(\d{{1,2}}),?\s+(?:(\d{{4}})\s+)?(?:to|–|—|-)\s*({MONTH})\s+(\d{{1,2}}),?\s+(\d{{4}})'
        for a,day,year,b,last,endyear in re.findall(pattern,text,re.I):
            ey=int(endyear);sy=int(year) if year else ey-int(month_number(a)>month_number(b))
            try:spans.append((date(sy,month_number(a),int(day)).isoformat(),date(ey,month_number(b),int(last)).isoformat()))
            except ValueError:raise ParseError('Invalid explicit statement dates') from None
    if not spans:raise ParseError('Explicit statement period not found')
    if len(set(spans))!=1:raise ParseError('Conflicting statement periods')
    start,end=spans[0]
    try:
        if date.fromisoformat(start)>date.fromisoformat(end) or (date.fromisoformat(end)-date.fromisoformat(start)).days>62:
            raise ParseError('Invalid or unsupported statement period length')
    except ValueError:raise ParseError('Invalid statement period') from None
    return start,end


def row_date(text,start,end,*,posted=False):
    text=text.strip().strip(',')
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}',text):
        try:value=date.fromisoformat(text)
        except ValueError:raise ParseError('Invalid source date') from None
        if not date.fromisoformat(start)<=value<=date.fromisoformat(end):raise ParseError('Source date outside statement period')
        return value.isoformat()
    m=re.fullmatch(rf'({MONTH})\s+(\d{{1,2}})|(\d{{1,2}})\s+({MONTH})',text,re.I)
    if not m:return None
    month=month_number(m[1] or m[4]); day=int(m[2] or m[3]); possible=[]
    from datetime import timedelta
    lower=date.fromisoformat(start)-(timedelta(days=31) if not posted else timedelta())
    for year in range(lower.year,date.fromisoformat(end).year+1):
        try:d=date(year,month,day)
        except ValueError:continue
        if lower<=d<=date.fromisoformat(end):possible.append(d.isoformat())
    if len(possible)!=1:raise ParseError('Transaction year/date not uniquely determined by statement period')
    return possible[0]


def summary_value(pages,labels,left,right):
    matches=[]
    for line in lines(pages):
        cell=line.crop(left,right)
        if any(re.match(label,cell.text,re.I) for label in labels):
            if any('%' in w[4] for w in cell.words):continue # A separately printed rate unit is not money.
            found=numbers(cell.words)
            if len(found)==1:matches.append((found[0][1],cell.evidence()))
    if not matches or len({v for v,e in matches})!=1:raise ParseError('Missing/conflicting summary control: '+labels[0])
    return matches[0]
