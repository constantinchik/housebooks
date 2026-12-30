"""Transaction groups: create, edit, archive, add and remove members (all audited)."""
from datetime import date, datetime, timezone
import hashlib
from pathlib import Path
import re

from finance.ledger.storage import canonical

COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')
# Common pictographs, flags, keycaps and joined emoji. The web form offers presets.
EMOJI = re.compile(r'(?:[0-9#*]\ufe0f?\u20e3|[\U0001f1e6-\U0001f1ff]{2}|'
                   r'[\U0001f300-\U0001faff\u2600-\u27bf]\ufe0f?[\U0001f3fb-\U0001f3ff]?'
                   r'(?:\u200d[\U0001f300-\U0001faff\u2600-\u27bf]\ufe0f?[\U0001f3fb-\U0001f3ff]?)*)')
MAX_MEMBERS_PER_CALL = 2000
MAX_PHOTO_BYTES = 100_000  # shown at 96x64 at most; the web form sends twice that size, about 10 KB
UNSET = object()


class GroupError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


def _event(db, group_id, action, payload, actor):
    db.connection.execute('INSERT INTO group_events(group_id,action,payload_json,created_at) VALUES(?,?,?,?)',
                          (group_id, action, canonical({**payload, 'actor': actor}), _now()))


def _clean(name=UNSET, description=UNSET, color=UNSET, emoji=UNSET, start_date=UNSET, end_date=UNSET):
    fields = {}
    if name is not UNSET:
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise GroupError('A group needs a name (up to 80 characters)')
        fields['name'] = ' '.join(name.split())
    if description is not UNSET:
        if description is not None and (not isinstance(description, str) or len(description) > 500):
            raise GroupError('Description is limited to 500 characters')
        fields['description'] = (description or '').strip() or None
    if color is not UNSET:
        if color not in (None, '') and not (isinstance(color, str) and COLOR.match(color)):
            raise GroupError('Colour must look like #1a2b3c')
        fields['color'] = color or None
    if emoji is not UNSET:
        if emoji not in (None, '') and (not isinstance(emoji, str) or len(emoji) > 16 or not EMOJI.fullmatch(emoji)):
            raise GroupError('Choose an emoji for the group')
        fields['emoji'] = emoji or None
    for key, value in (('start_date', start_date), ('end_date', end_date)):
        if value is UNSET:
            continue
        if value in (None, ''):
            fields[key] = None
            continue
        try:
            date.fromisoformat(value)
        except (TypeError, ValueError):
            raise GroupError(f'{key.replace("_", " ").capitalize()} must be YYYY-MM-DD') from None
        fields[key] = value
    return fields


def _check_dates(db, group_id, fields):
    row = db.connection.execute('SELECT start_date,end_date FROM groups WHERE id=?', (group_id,)).fetchone() if group_id else None
    start = fields.get('start_date', row[0] if row else None)
    end = fields.get('end_date', row[1] if row else None)
    if start and end and start > end:
        raise GroupError('The start date is after the end date')


def _exists(db, group_id):
    row = db.connection.execute('SELECT archived FROM groups WHERE id=?', (group_id,)).fetchone()
    if row is None:
        raise GroupError(f'Unknown group {group_id}')
    return row


def _name_taken(db, name, group_id=None, person_id=None):
    """Group names are unique per person, case-insensitively."""
    if person_id is None and group_id is not None:
        person_id = db.connection.execute('SELECT person_id FROM groups WHERE id=?', (group_id,)).fetchone()[0]
    row = db.connection.execute('SELECT id FROM groups WHERE person_id=? AND lower(name)=lower(?)', (person_id or 'P0001', name)).fetchone()
    return row is not None and row[0] != group_id


def create(db, *, name, description=None, color=None, emoji=UNSET, start_date=None, end_date=None, transaction_ids=None, actor='cli', person_id='P0001'):
    fields = _clean(name=name, description=description, color=color, emoji=emoji, start_date=start_date, end_date=end_date)
    _check_dates(db, None, fields)
    with db.atomic():
        if _name_taken(db, fields['name'], person_id=person_id):
            raise GroupError(f'A group named "{fields["name"]}" already exists')
        last = db.connection.execute("SELECT MAX(CAST(substr(id,2) AS INTEGER)) FROM groups").fetchone()[0] or 0
        group_id = f'G{last + 1:04d}'
        db.connection.execute(
            'INSERT INTO groups(id,name,description,color,emoji,start_date,end_date,archived,created_at,person_id) VALUES(?,?,?,?,?,?,?,0,?,?)',
            (group_id, fields['name'], fields['description'], fields['color'], fields.get('emoji'), fields['start_date'], fields['end_date'], _now(), person_id))
        _event(db, group_id, 'create', fields, actor)
        if transaction_ids is not None:
            add(db, group_id, transaction_ids, actor=actor)
    return group_id


def update(db, group_id, *, actor='cli', **changes):
    unknown = set(changes) - {'name', 'description', 'color', 'emoji', 'start_date', 'end_date'}
    if unknown:
        raise GroupError(f'Unknown group fields: {sorted(unknown)}')
    fields = _clean(**changes)
    if not fields:
        raise GroupError('Nothing to change')
    with db.atomic():
        _exists(db, group_id)
        _check_dates(db, group_id, fields)
        if 'name' in fields and _name_taken(db, fields['name'], group_id):
            raise GroupError(f'A group named "{fields["name"]}" already exists')
        db.connection.execute(f'UPDATE groups SET {", ".join(f"{k}=?" for k in fields)} WHERE id=?', (*fields.values(), group_id))
        _event(db, group_id, 'update', fields, actor)
    return fields


def set_archived(db, group_id, archived, *, actor='cli'):
    with db.atomic():
        _exists(db, group_id)
        if not archived and db.connection.execute(
            "SELECT 1 FROM group_events WHERE group_id=? AND action='merged_into'", (group_id,)
        ).fetchone():
            raise GroupError('This group was merged into another group')
        db.connection.execute('UPDATE groups SET archived=? WHERE id=?', (1 if archived else 0, group_id))
        _event(db, group_id, 'archive' if archived else 'unarchive', {}, actor)


def set_photo(db, group_id, data, root, *, source=None, actor='cli'):
    """Show a picture for the group; the file is stored by its content. `source` is the page it came from."""
    from finance.mail.purchase_import import photo_format  # imports this module
    from finance.ledger.sources import archive_bytes
    detected = photo_format(data)
    if not detected or len(data) > MAX_PHOTO_BYTES:
        raise GroupError('Use a JPEG, PNG or WebP photo up to 100 KB; it is shown small, so 192x128 is enough')
    sha = hashlib.sha256(data).hexdigest()
    photo = f'{sha}.{detected[0]}'
    with db.atomic():
        _exists(db, group_id)
        if db.connection.execute('SELECT photo FROM groups WHERE id=?', (group_id,)).fetchone()[0] == photo:
            return photo
        archive_bytes(Path(root) / 'Sources' / 'GroupPhotos' / photo, data, sha, root=Path(root))
        db.connection.execute('UPDATE groups SET photo=? WHERE id=?', (photo, group_id))
        _event(db, group_id, 'photo', {'photo': photo, **({'source': source} if source else {})}, actor)
    return photo


def remove_photo(db, group_id, *, actor='cli'):
    with db.atomic():
        _exists(db, group_id)
        if db.connection.execute('UPDATE groups SET photo=NULL WHERE id=? AND photo IS NOT NULL', (group_id,)).rowcount:
            _event(db, group_id, 'photo', {'photo': None}, actor)


def listed(db, person_id='P0001'):
    """A person's open groups with the dates shown for them."""
    return [dict(r) for r in db.connection.execute(
        """SELECT g.id, g.name, g.description, g.emoji, g.photo, COALESCE(g.start_date, MIN(t.date)) AS start_date,
                  COALESCE(g.end_date, MAX(t.date)) AS end_date, COUNT(t.id) AS transactions
           FROM groups g LEFT JOIN group_transactions gt ON gt.group_id=g.id LEFT JOIN transactions t ON t.id=gt.transaction_id
           WHERE g.archived=0 AND g.person_id=? GROUP BY g.id ORDER BY g.id""", (person_id,))]


def _group_selection(group_ids):
    if (not isinstance(group_ids, list) or not 1 <= len(group_ids) <= 100
            or not all(isinstance(group_id, str) and re.fullmatch(r'G\d{4,}', group_id) for group_id in group_ids)):
        raise GroupError('Select up to 100 groups')
    return list(dict.fromkeys(group_ids))


def archive_many(db, group_ids, *, actor='cli'):
    ids = _group_selection(group_ids)
    with db.atomic():
        archived = []
        for group_id in ids:
            if not _exists(db, group_id)[0]:
                set_archived(db, group_id, True, actor=actor)
                archived.append(group_id)
        return archived


def merge(db, target, group_ids, *, name=UNSET, actor='cli'):
    ids = _group_selection(group_ids)
    if len(ids) < 2 or target not in ids:
        raise GroupError('Select at least two groups and choose which to keep')
    with db.atomic():
        dates = []
        for group_id in ids:
            row = db.connection.execute("SELECT archived,start_date,end_date FROM groups WHERE id=?", (group_id,)).fetchone()
            if row is None or row["archived"]:
                raise GroupError('Only open groups can be merged')
            dates.extend(day for day in (row["start_date"], row["end_date"]) if day)
        changes = {"start_date": min(dates), "end_date": max(dates)} if dates else {}
        if name is not UNSET:
            changes["name"] = name
        if changes:
            update(db, target, actor=actor, **changes)

        moved = 0
        sources = [group_id for group_id in ids if group_id != target]
        for source in sources:
            transactions = [row[0] for row in db.connection.execute(
                "SELECT transaction_id FROM group_transactions WHERE group_id=? ORDER BY transaction_id", (source,)
            )]
            moved += db.connection.execute(
                """INSERT INTO group_transactions(group_id,transaction_id,added_at)
                   SELECT ?,transaction_id,added_at FROM group_transactions WHERE group_id=? ON CONFLICT DO NOTHING""",
                (target, source),
            ).rowcount
            bookings = [row[0] for row in db.connection.execute(
                "SELECT record_id FROM travel_bookings WHERE group_id=?", (source,)
            )]
            db.connection.execute("UPDATE travel_bookings SET group_id=? WHERE group_id=?", (target, source))
            db.connection.execute("DELETE FROM group_transactions WHERE group_id=?", (source,))
            set_archived(db, source, True, actor=actor)
            _event(db, source, 'merged_into', {'group': target, 'bookings': bookings, 'transactions': transactions}, actor)
        for source in sources:
            removed = [row[0] for row in db.connection.execute(
                """SELECT DISTINCT j.value FROM group_events ge, jsonb_array_elements_text(ge.payload_json::jsonb->'transactions') AS j(value)
                   WHERE ge.group_id=? AND ge.action='remove' AND NOT EXISTS
                    (SELECT 1 FROM group_transactions gt WHERE gt.group_id=? AND gt.transaction_id=j.value)""",
                (source, target),
            )]
            if removed:
                _event(db, target, 'remove', {'transactions': removed, 'from_group': source}, actor)
        # The kept group's own photo stays; without one it takes the first the others have.
        photo = next((row[0] for source in [target, *sources] for row in db.connection.execute(
            'SELECT photo FROM groups WHERE id=? AND photo IS NOT NULL', (source,))), None)
        if photo and db.connection.execute('UPDATE groups SET photo=? WHERE id=? AND photo IS NULL', (photo, target)).rowcount:
            _event(db, target, 'photo', {'photo': photo}, actor)
        _event(db, target, 'merge', {'groups': sources, 'members_added': moved}, actor)
        from finance.mail.purchase_import import add_reconciled_travel_members
        added = add_reconciled_travel_members(db, group_id=target)
        return {'id': target, 'archived': sources, 'members_added': moved, 'trip_transactions_added': added}


def _ids(db, transaction_ids):
    ids = list(dict.fromkeys(transaction_ids or []))
    if not ids:
        raise GroupError('Select at least one transaction')
    if len(ids) > MAX_MEMBERS_PER_CALL:
        raise GroupError(f'At most {MAX_MEMBERS_PER_CALL} transactions at a time')
    placeholders = ','.join('?' * len(ids))
    known = {r[0] for r in db.connection.execute(f'SELECT id FROM transactions WHERE id IN ({placeholders})', ids)}
    missing = [i for i in ids if i not in known]
    if missing:
        raise GroupError(f'Unknown transactions: {", ".join(missing[:5])}')
    return ids


def add(db, group_id, transaction_ids, *, actor='cli', reason=None):
    """Add members (idempotent). Archived groups take no new members."""
    with db.atomic():
        if _exists(db, group_id)[0]:
            raise GroupError('This group is archived; unarchive it to add transactions')
        ids = _ids(db, transaction_ids)
        now = _now()
        added = [i for i in ids if db.connection.execute(
            'INSERT INTO group_transactions(group_id,transaction_id,added_at) VALUES(?,?,?) ON CONFLICT DO NOTHING', (group_id, i, now)).rowcount]
        if added:
            payload = {'transactions': added}
            if reason:
                payload['reason'] = reason
            _event(db, group_id, 'add', payload, actor)
    return added


def remove(db, group_id, transaction_ids, *, actor='cli'):
    with db.atomic():
        _exists(db, group_id)
        ids = _ids(db, transaction_ids)
        removed = [i for i in ids if db.connection.execute(
            'DELETE FROM group_transactions WHERE group_id=? AND transaction_id=?', (group_id, i)).rowcount]
        if removed:
            _event(db, group_id, 'remove', {'transactions': removed}, actor)
    return removed
