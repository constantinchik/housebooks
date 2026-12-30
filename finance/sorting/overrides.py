"""Human overrides of a transaction's budget category and type, and saving them as known rules.

Every change goes through LedgerDB.correct (origin 'human'), so it is audited and categorize
leaves it alone. Clearing an override writes an origin 'human_clear' correction that restores
the automatic value (what the row had before the first override of the current streak); the
row is then decided by rules again.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from .categorize import status_for
from .merchants import KINDS, match_rule, merchant_key, public_rule, validate_rules
from finance.ledger.storage import canonical, write_json

FIELDS = ("accepted_category", "kind")
# A removed category lets go of the rows people put in it, like a clear (finance/sorting/category_removal.py).
HUMAN = ("human", "human_clear", "category_removed")
UNSET = object()


class OverrideError(ValueError):
    pass


# --------------------------------------------------------------------------- queries

def _row(db, identifier):
    row = db.connection.execute(
        "SELECT id, description, account_id, kind, accepted_category FROM transactions WHERE id=?", (identifier,)).fetchone()
    if row is None:
        raise OverrideError(f"Unknown transaction {identifier}")
    return {"id": row[0], "description": row[1], "account_id": row[2], "kind": row[3], "accepted_category": row[4]}


def _human_history(db, identifier, field):
    return db.connection.execute(
        "SELECT origin, old_json FROM corrections WHERE public_id=? AND field=? AND origin=ANY(?) ORDER BY id",
        (identifier, field, list(HUMAN))).fetchall()


def is_overridden(db, identifier, field):
    history = _human_history(db, identifier, field)
    return bool(history) and history[-1][0] == "human"


def automatic_value(db, identifier, field):
    """Value before the first override of the current streak (after the last clear)."""
    streak = []
    for origin, old in _human_history(db, identifier, field):
        streak = streak + [old] if origin == "human" else []
    if not streak:
        raise OverrideError(f"{identifier} has no {field} override")
    value = json.loads(streak[0])
    return db.categories.past(value) if field == 'accepted_category' else value


def merchant_ids(db, identifier):
    """Every transaction (any account) with the same merchant key as `identifier`."""
    key = merchant_key(_row(db, identifier)["description"])
    rows = db.connection.execute("SELECT id, description FROM transactions ORDER BY date, position, id").fetchall()
    return key, [r[0] for r in rows if merchant_key(r[1]) == key]


def protected_ids(db):
    """Rows categorize must not change: the latest human decision on category/kind is an
    override, or a reviewed migrated category no person has touched since."""
    latest, before = {}, {}
    for public_id, origin in db.connection.execute(
            "SELECT public_id, origin FROM corrections WHERE field IN ('accepted_category','kind') "
            "AND origin IN ('human','human_clear','category_removed','category_restored') ORDER BY id"):
        if origin == "category_restored":  # as if it was never removed
            latest[public_id] = before.pop(public_id, None)
            if latest[public_id] is None:
                del latest[public_id]
            continue
        if origin == "category_removed":
            before[public_id] = latest.get(public_id)
        latest[public_id] = origin
    human = {i for i, origin in latest.items() if origin == "human"}
    migrated = {r[0] for r in db.connection.execute(
        "SELECT id FROM transactions WHERE reviewed=1 AND accepted_category IS NOT NULL AND accepted_category<>''")}
    return human | (migrated - set(latest))


# --------------------------------------------------------------------------- writes

def _checked(db, kind, category):
    """The category as its id, once the type and category make sense."""
    if kind is not UNSET and kind not in KINDS:
        raise OverrideError(f"Unknown type {kind!r}")
    try:
        return category if category is UNSET else db.categories.resolve(category)
    except ValueError:
        raise OverrideError(f"Unknown category {category!r}") from None


def _sync_status(db, identifier):
    row = _row(db, identifier)
    db.connection.execute("UPDATE transactions SET status=? WHERE id=?",
                          (status_for(row["kind"], row["accepted_category"] or None), identifier))


def override(db, ids, *, kind=UNSET, category=UNSET, reason):
    """Set type and/or category on every id (one atomic change). Unchanged values are skipped."""
    category = _checked(db, kind, category)
    if not isinstance(reason, str) or not reason.strip():
        raise OverrideError("A reason is required")
    if kind is UNSET and category is UNSET:
        raise OverrideError("Nothing to change")
    target_kind = kind
    changed = []
    with db.atomic():
        for identifier in dict.fromkeys(ids):
            row = _row(db, identifier)
            if target_kind is UNSET and row["kind"] != "spending":
                continue  # a category-only change never touches income, transfers or card payments
            new_kind = row["kind"] if target_kind is UNSET else target_kind
            # Only spending carries a budget category.
            new_category = row["accepted_category"] if category is UNSET else category
            if new_kind != "spending":
                new_category = row["accepted_category"] if category is UNSET else None
            fields = []
            if new_kind != row["kind"]:
                db.correct("transactions", identifier, "kind", new_kind, reason)
                fields.append("kind")
            if (new_category or None) != (row["accepted_category"] or None) and (new_kind == "spending" or category is not UNSET):
                db.correct("transactions", identifier, "accepted_category", new_category, reason)
                fields.append("accepted_category")
            if fields:
                _sync_status(db, identifier)
                changed.append({"id": identifier, "fields": fields})
    return changed


def clear(db, ids, *, reason):
    """Restore the automatic category/type of overridden rows; categorize may decide them again."""
    if not isinstance(reason, str) or not reason.strip():
        raise OverrideError("A reason is required")
    cleared = []
    now = datetime.now(timezone.utc).isoformat()
    with db.atomic():
        for identifier in dict.fromkeys(ids):
            row = _row(db, identifier)
            fields = []
            for field in FIELDS:
                if not is_overridden(db, identifier, field):
                    continue
                value = automatic_value(db, identifier, field)
                db.connection.execute(f"UPDATE transactions SET {field}=? WHERE id=?", (value, identifier))
                db.connection.execute(
                    "INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,?,?,?,?,?,?)",
                    (identifier, field, canonical(row[field]), canonical(value), reason, "human_clear", now))
                fields.append(field)
            if not fields:
                raise OverrideError(f"{identifier} has no override to clear")
            _sync_status(db, identifier)
            cleared.append({"id": identifier, "fields": fields})
        db.monthly()
    return cleared


# --------------------------------------------------------------------------- known rules

def rules_sha(path):
    """Fingerprint of a rules source: a person's rules in the ledger (rules.DbRules) or a JSON file."""
    if hasattr(path, "sha"):
        return path.sha()
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load_rules(path):
    document = path.document() if hasattr(path, "document") else json.loads(Path(path).read_text(encoding="utf-8"))
    return document, validate_rules(document)


def _write_rules(path, document):
    if hasattr(path, "write"):
        path.write(document)
    else:
        write_json(path, document)


def new_rule(description, kind, category, reason):
    merchant, key = " ".join(description.split()), merchant_key(description)
    if merchant_key(merchant) != key:  # some banks pad between columns, and the key depends on it: keep one that still matches
        merchant = key if merchant_key(key) == key else description.strip()
    rule = {"merchant": merchant, "kind": kind, "reason": reason}
    if kind == "spending":
        rule["category"] = category
        del rule["kind"]  # default kind, matching the existing file's style
    return rule


def preview_rule(path, db, identifier, *, kind, category):
    """Existing rules that already match this merchant (any of its transactions), first-match order."""
    category = _checked(db, kind, category)
    if kind == "spending" and not category:
        raise OverrideError("A spending rule needs a budget category")
    row = _row(db, identifier)
    key, ids = merchant_ids(db, identifier)
    rows = [_row(db, i) for i in ids]
    _, rules = _load_rules(path)
    conflicts = []
    for index, rule in enumerate(rules):
        if any(match_rule([rule], r["description"], r["account_id"]) for r in rows):
            conflicts.append({"index": index, "rule": public_rule({**rule, "category": db.categories.resolve(rule["category"])}),
                              "replaceable": bool(rule.get("merchant")) and rule["_merchant"] == key and not rule.get("account")})
    return {"merchant_key": key, "transactions": len(ids), "conflicts": conflicts, "sha256": rules_sha(path),
            "rule": new_rule(row["description"], kind, category, "placeholder")}


def save_rule(path, db, identifier, *, kind, category, reason, mode, expected_sha):
    """Add a merchant rule. mode: 'append' (only without conflicts), 'first' (before the first
    conflicting rule), 'replace' (the conflicting rule for exactly this merchant). Refuses if
    the file changed since the preview."""
    if rules_sha(path) != expected_sha:
        raise OverrideError("The rules file changed since the preview; review it again")
    preview = preview_rule(path, db, identifier, kind=kind, category=category)
    category = _checked(db, kind, category)
    document, _ = _load_rules(path)
    rules = document["rules"]
    rule = new_rule(_row(db, identifier)["description"], kind, category, reason)
    conflicts = preview["conflicts"]
    # Same merchant, same outcome already known: nothing to add (avoids duplicate rules).
    same = lambda c: (c["replaceable"] and c["rule"].get("kind", "spending") == kind
                      and c["rule"].get("category") == (category if kind == "spending" else None))
    if conflicts and same(conflicts[0]):
        return {"index": conflicts[0]["index"], "rule": conflicts[0]["rule"], "sha256": rules_sha(path), "existing": True}
    if mode == "append":
        if conflicts:
            raise OverrideError("Existing rules match this merchant; choose replace or first")
        rules.append(rule)
        position = len(rules) - 1
    elif mode == "first":
        position = conflicts[0]["index"] if conflicts else len(rules)
        rules.insert(position, rule)
    elif mode == "replace":
        replaceable = [c for c in conflicts if c["replaceable"]]
        if len(replaceable) != 1:
            raise OverrideError("Replace needs exactly one merchant rule for this merchant")
        position = replaceable[0]["index"]
        rules[position] = rule
    else:
        raise OverrideError(f"Unknown rule mode {mode!r}")
    validate_rules(document)  # never write an invalid file
    _write_rules(path, document)
    if hasattr(path, "write"):  # a rule in the ledger: the transaction it was made from shows it in its history
        old = next((c["rule"] for c in conflicts if c["index"] == position), None) if mode == "replace" else None
        db.connection.execute("INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,?,?,?,?,?,?)",
                              (identifier, "rule", canonical(old), canonical(rule), reason, "human", datetime.now(timezone.utc).isoformat()))
    return {"index": position, "rule": rule, "sha256": rules_sha(path)}
