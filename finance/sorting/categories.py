"""The budget categories, kept in the ledger (schema 30, docs/categories.md).

A category is its id (C0001). The name, meaning, icon and colour are what people and the AI see, and can change.
Everything stored refers to ids. Names come in from the AI, the command line and old files, and are resolved here.
"""
from dataclasses import dataclass
import re

ID = re.compile(r'C[0-9]{4,}')
DEFAULT_LIST = 'L0001'
FIELDS = ('name', 'meaning', 'icon', 'color')
COLORS = 13  # palette slots to choose from; the next one is spending without a category


@dataclass(frozen=True)
class Category:
    id: str
    name: str
    meaning: str  # what belongs in it: how the AI decides
    icon: str
    color: int  # a slot of the chart palette (--series-N in finance.css)
    jev: bool = True  # Jev may choose it; the others need a rule, the AI or a person
    trips: bool = True  # its spending may be added to a trip by the place on the statement
    moved_to: str = None  # when removed: the category everything went to


# What a new ledger starts with. Migration 30 is made from this, so a shipped row never changes here.
DEFAULTS = (
    Category('C0001', 'Housing & Utilities', 'Rent, phone, internet, insurance and household utilities, including recurring bills', 'house-plug', 1, trips=False),
    Category('C0002', 'Food & Drink', 'Groceries, restaurants, alcohol and food delivery; meals and drinks rather than entertainment admission', 'utensils', 2),
    Category('C0003', 'Shopping', 'Physical goods, including costumes; excludes food', 'shopping-cart', 3),
    Category('C0004', 'Digital', 'One-off software purchases and credit packs', 'app-window', 4, trips=False),
    Category('C0005', 'Fun', 'Attractions, events, entertainment admission and nightlife activities', 'party-popper', 5),
    Category('C0006', 'Travel', 'Flights, hotels, trip rental cars and other transport during trips', 'plane', 6),
    Category('C0007', 'Giving', 'Evidenced gifts or charitable donations; a personal relationship alone is insufficient', 'hand-heart', 7),
    Category('C0008', 'Subscription', 'Recurring SaaS, Prime and other memberships; excludes Housing & Utilities bills', 'calendar-sync', 8, trips=False),
    Category('C0009', 'Transportation', 'Everyday local transit, rides, fuel and transport', 'car', 9),
    Category('C0010', 'Personal Care', 'Haircuts, grooming, pharmacy and other personal care', 'heart-pulse', 10),
    Category('C0011', 'Fees & Interest', 'Bank and card fees, interest, government and tax costs', 'percent', 11, jev=False, trips=False),
    Category('C0012', 'Partner Reimbursements', 'Money paid to or back from a partner for shared costs', 'handshake', 12, jev=False, trips=False),
    Category('C0013', 'Cash', 'ATM withdrawals', 'banknote', 13, jev=False),
)
_ORIGINAL = {c.name: c.id for c in DEFAULTS}


class Categories:
    """One list of categories, in order."""

    def __init__(self, active, removed=()):
        self.active = tuple(active)
        self._by_id = {c.id: c for c in (*removed, *self.active)}
        self._ids = {c.id for c in self.active}
        self._named = {c.name: c.id for c in (*removed, *self.active)}  # an active one wins

    @property
    def names(self):
        return tuple(c.name for c in self.active)

    def __contains__(self, identifier):
        return identifier in self._ids

    def _now(self, identifier):
        """The active category an id stands for: itself, or where a removed one was moved to. None: gone."""
        for _ in self._by_id:
            if identifier in self._ids:
                return identifier
            identifier = getattr(self._by_id.get(identifier), 'moved_to', None)
        return None

    def resolve(self, value):
        """The id for an id or a name; None for no category."""
        if value in (None, ''):
            return None
        found = self._now(value if value in self._by_id else self._named.get(value)) if isinstance(value, str) else None
        if found is None:
            raise ValueError('Invalid budget category')
        return found

    def name(self, identifier):
        """How to show an id, a removed category's too; None for no category."""
        return self._by_id[identifier].name if identifier in self._by_id else identifier or None

    def past(self, value):
        """The id a value in the history stands for: changes before schema 30 were written with the original names."""
        return self._now(_ORIGINAL.get(value, value))

    def meanings(self):
        return {c.name: c.meaning for c in self.active}

    def questions(self, template):
        """Jev's question about these categories, from prompts/transaction_category.json."""
        question = template['category']
        criteria = {**{c.name: c.meaning for c in self.active if c.jev}, 'needs_review': question['criteria']['needs_review']}
        return {**template, 'category': {**question, 'criteria': criteria}}

    def from_jev(self, answer, threshold):
        """The id Jev is sure about, or None."""
        chosen = answer and next((c for c in self.active if c.jev and c.name == answer['choice']), None)
        sure = chosen and answer['confidence'] >= threshold and answer['probabilities'][answer['choice']] >= threshold
        return chosen.id if sure else None

    def rules(self, document, *, names=False):
        """A rules document that refers to ids, or to names for people to read."""
        convert = self.name if names else self.resolve
        return {**document, 'rules': [{**r, 'category': convert(r['category'])} if isinstance(r, dict) and r.get('category') else r for r in document.get('rules', [])]}


STARTING = Categories(DEFAULTS)


def plausible(value):
    """A category as it may stand in a file: an original name or an id. The ledger checks it again when writing."""
    return isinstance(value, str) and (value in _ORIGINAL or bool(ID.fullmatch(value)))


def load(connection):
    rows = connection.execute('SELECT id,name,meaning,icon,color,jev,trips,moved_to,removed_at FROM categories WHERE list_id=? ORDER BY position,id', (DEFAULT_LIST,)).fetchall()
    made = [(Category(*r[:5], jev=bool(r[5]), trips=bool(r[6]), moved_to=r[7]), r[8]) for r in rows]
    return Categories([c for c, removed in made if not removed], [c for c, removed in made if removed])


# --- editing (Admin -> Categories) --------------------------------------------------------

def slug(name):
    """What a category is called in links; the web makes the same one (lib/finance/categories.ts)."""
    return re.sub(r'[^a-z0-9]+', '-', name.lower().replace('&', ' ')).strip('-')


def _checked(db, identifier, fields):
    from finance.networth.wealth import WealthError
    values = {}
    if 'name' in fields:
        name = ' '.join(fields['name'].split()) if isinstance(fields['name'], str) else ''
        if not 1 <= len(name) <= 40 or not slug(name):
            raise WealthError('Name the category in up to 40 letters and digits')
        # Names that already mean something to the app, the AI or a link.
        if ID.fullmatch(name.upper()) or slug(name) in ('uncategorized', 'needs-review', 'income', 'internal-transfer', 'card-settlement', 'asset-acquisition', 'asset-disposal'):
            raise WealthError(f'“{name}” already has a meaning here. Choose another name')
        other = next((c for c in db.categories.active if c.id != identifier and slug(c.name) == slug(name)), None)
        if other:
            raise WealthError(f'There is already a category called {other.name}')
        values['name'] = name
    if 'meaning' in fields:
        meaning = ' '.join(fields['meaning'].split()) if isinstance(fields['meaning'], str) else ''
        if not 1 <= len(meaning) <= 300:
            raise WealthError('Say what belongs here, in up to 300 characters')
        values['meaning'] = meaning
    if 'icon' in fields:
        if not isinstance(fields['icon'], str) or not re.fullmatch('[a-z0-9-]{1,40}', fields['icon']):
            raise WealthError('Choose an icon')
        values['icon'] = fields['icon']
    if 'color' in fields:
        if type(fields['color']) is not int or not 1 <= fields['color'] <= COLORS:
            raise WealthError('Choose a colour')
        values['color'] = fields['color']
    return values


def save(db, admin, identifier, fields, *, actor='web'):
    """Change a category, or add one at the end (identifier None). It keeps its id, so nothing sorted into it moves."""
    from finance.household.admin import require_admin
    from finance.networth.wealth import WealthError, _event, _now
    require_admin(db, admin)
    with db.atomic():
        if identifier is not None and identifier not in db.categories:
            raise WealthError('This category is gone')
        values = _checked(db, identifier, fields)
        if not values or identifier is None and set(values) != set(FIELDS):
            raise WealthError('Fill in the name, what belongs here, a colour and an icon')
        c, action = db.connection, 'save' if identifier else 'add'
        if identifier:
            c.execute(f"UPDATE categories SET {', '.join(f'{k}=?' for k in values)}, updated_at=? WHERE id=?", (*values.values(), _now(), identifier))
        else:
            number, position = c.execute('SELECT MAX(CAST(substr(id,2) AS INTEGER))+1, MAX(position)+1 FROM categories').fetchone()
            identifier = f'C{number:04d}'
            c.execute('INSERT INTO categories(id,list_id,name,meaning,icon,color,position,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                      (identifier, DEFAULT_LIST, *(values[k] for k in FIELDS), position, _now()))
        _event(db, admin, 'category', identifier, action, values, actor)
    db.forget_categories()
    return {'id': identifier}


def move(db, admin, identifier, to, *, actor='web'):
    """Put a category at another place in the list (0 is the top)."""
    from finance.household.admin import require_admin
    from finance.networth.wealth import WealthError, _event
    require_admin(db, admin)
    with db.atomic():
        order = [c.id for c in db.categories.active]
        if identifier not in order or type(to) is not int or not 0 <= to < len(order):
            raise WealthError('The list changed. Reload and try again')
        order.remove(identifier)
        order.insert(to, identifier)
        for position, one in enumerate(order, 1):
            db.connection.execute('UPDATE categories SET position=? WHERE id=?', (position, one))
        _event(db, admin, 'category', identifier, 'move', {'to': to}, actor)
    db.forget_categories()
    return {'id': identifier}
