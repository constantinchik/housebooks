"""Brand logos and colours for the whole household, changed by the admin (Admin → Brands).

The app ships with well-known brands (web/src/lib/finance/brand-defaults.ts). A row here changes one of them, where an
empty column keeps the default, or adds a brand of the household's own.
"""
import hashlib
import json
from pathlib import Path
import re

from finance.household.admin import require_admin
from finance.networth.wealth import WealthError, _event, _now

FIELDS = ('name', 'match', 'color', 'hidden', 'logo')
ID = re.compile(r'[a-z0-9][a-z0-9-]{0,59}')
MAX_LOGO_BYTES = 100_000


def _names(value):
    if value is None:
        return None
    if not isinstance(value, list) or not 1 <= len(value) <= 40:
        raise WealthError('Give 1 to 40 names')
    names = []
    for item in value:
        name = ' '.join(item.split()) if isinstance(item, str) else ''
        if not 1 <= len(name) <= 80 or not re.search(r'\w', name):
            raise WealthError('Each name needs a letter or digit, and at most 80 characters')
        if name not in names:
            names.append(name)
    return json.dumps(names, ensure_ascii=False)


def _checked(fields):
    values = {}
    if 'name' in fields:
        name = fields['name']
        name = ' '.join(name.split()) if isinstance(name, str) else None
        if name is not None and not 1 <= len(name) <= 60:
            raise WealthError('Name the brand in up to 60 characters')
        values['name'] = name
    if 'match' in fields:
        values['match_json'] = _names(fields['match'])
    if 'color' in fields:
        color = fields['color']
        if color is not None and not (isinstance(color, str) and re.fullmatch('#[0-9a-fA-F]{6}', color)):
            raise WealthError('Choose a colour like #1f6feb')
        values['color'] = color and color.lower()
    if 'logo' in fields:
        if fields['logo'] is not None:
            raise WealthError('Send a new logo as a picture')
        values['logo'] = None
    if 'hidden' in fields:
        if not isinstance(fields['hidden'], bool):
            raise WealthError('A logo is shown or hidden')
        values['hidden'] = int(fields['hidden'])
    return values


def save(db, admin, brand, fields, *, logo=None, root=None, actor='web'):
    """Change a brand or add one. Only the given fields change; None puts a field back to the default."""
    require_admin(db, admin)
    if not isinstance(brand, str) or not ID.fullmatch(brand):
        raise WealthError('Unknown brand')
    values = _checked(fields)
    if logo is not None:
        from finance.mail.purchase_import import photo_format
        from finance.ledger.sources import archive_bytes
        detected = photo_format(logo)
        if not detected or len(logo) > MAX_LOGO_BYTES:
            raise WealthError('Use a JPEG, PNG or WebP logo up to 100 KB; it is shown small, so 96x96 is enough')
        sha = hashlib.sha256(logo).hexdigest()
        values['logo'] = f'{sha}.{detected[0]}'
        archive_bytes(Path(root) / 'Sources' / 'BrandLogos' / values['logo'], logo, sha, root=Path(root))
    if not values:
        raise WealthError('Nothing to change')
    with db.atomic():
        db.connection.execute('INSERT INTO brand_settings(id,updated_at) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at', (brand, _now()))
        db.connection.execute(f"UPDATE brand_settings SET {', '.join(f'{k}=?' for k in values)} WHERE id=?", (*values.values(), brand))
        _event(db, admin, 'brand', brand, 'save', values, actor)
    return {'id': brand}


def reset(db, admin, brand, *, actor='web'):
    """Back to how the app ships it; a brand the household added is gone."""
    require_admin(db, admin)
    with db.atomic():
        row = db.connection.execute('SELECT * FROM brand_settings WHERE id=?', (brand,)).fetchone()
        if not row:
            raise WealthError('This brand has no changes')
        db.connection.execute('DELETE FROM brand_settings WHERE id=?', (brand,))
        _event(db, admin, 'brand', brand, 'reset', {'was': dict(row)}, actor)
    return {'id': brand}
