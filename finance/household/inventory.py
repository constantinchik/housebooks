"""Inventory types are separate from monthly spending categories."""
from datetime import date, datetime, timedelta, timezone
import json

from finance.ledger import currencies
from finance.ledger.storage import canonical

ITEM_CATEGORIES = ("Clothing", "Technology", "Home", "Other")
ARCHIVE_REASONS = ("sold", "broken")


def item_category(value, *, allow_legacy=False):
    allowed = ("", *ITEM_CATEGORIES, *(["Shopping"] if allow_legacy else []))
    if value not in allowed:
        raise ValueError("Invalid item category; use Clothing, Technology, Home, Other or empty")
    return value


def archive_item(db, item_id, reason, *, ended_on=None, sold_minor=None, actor="web"):
    """Put away something no longer owned: sold (for how much) or broken (worth nothing). Archiving again changes it."""
    row = db.connection.execute(
        "SELECT r.date, r.currency, i.extra_json FROM items i JOIN records r ON r.id=i.record_id WHERE i.id=?", (item_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown inventory item")
    if reason not in ARCHIVE_REASONS:
        raise ValueError("Choose whether it was sold or is broken")
    try:
        day = date.fromisoformat(ended_on)
    except (TypeError, ValueError):
        raise ValueError("Enter the date it was sold or broke") from None
    # The writer's clock is UTC; "today" may already be a day further for the person.
    if day > (datetime.now(timezone.utc) + timedelta(hours=14)).date():
        raise ValueError("The date can't be in the future")
    if row["date"] and day.isoformat() < row["date"]:
        raise ValueError(f"The date can't be before it was bought ({row['date']})")
    if reason == "broken":
        sold_minor = 0
    elif type(sold_minor) is not int or not 0 <= sold_minor <= 10**11:
        raise ValueError("Enter what it was sold for, 0 or more")
    currency = json.loads(row["extra_json"]).get("currency") or row["currency"] or currencies.household(db.connection)
    new = {"reason": reason, "ended_on": day.isoformat(), "sold_minor": sold_minor, "currency": currency}
    with db.atomic():
        old = _archive(db, item_id)
        if old == new:
            return new
        now = datetime.now(timezone.utc).isoformat()
        db.connection.execute(
            """INSERT INTO item_archives(item_id, reason, ended_on, sold_minor, currency, created_at) VALUES(?,?,?,?,?,?)
               ON CONFLICT(item_id) DO UPDATE SET reason=excluded.reason, ended_on=excluded.ended_on,
               sold_minor=excluded.sold_minor, currency=excluded.currency""", (item_id, *new.values(), now))
        _log(db, item_id, old, new, f"Archived as {reason} (web: {actor})", now)
    return new


def restore_item(db, item_id, *, actor="web"):
    """Back among the things owned; what the archive said stays in the corrections log."""
    with db.atomic():
        old = _archive(db, item_id)
        if old is None:
            raise ValueError("This item isn't archived")
        db.connection.execute("DELETE FROM item_archives WHERE item_id=?", (item_id,))
        _log(db, item_id, old, None, f"Restored (web: {actor})", datetime.now(timezone.utc).isoformat())


def _archive(db, item_id):
    row = db.connection.execute("SELECT reason, ended_on, sold_minor, currency FROM item_archives WHERE item_id=?", (item_id,)).fetchone()
    return dict(row) if row else None


def _log(db, item_id, old, new, reason, now):
    db.connection.execute(
        "INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,'archive',?,?,?,'human',?)",
        (item_id, canonical(old), canonical(new), reason, now))
