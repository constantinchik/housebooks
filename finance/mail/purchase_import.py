"""Persist email purchases through the same ledger writer used by statement imports."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from finance.household import groups
from finance.ledger.workflows import propose_links, receipt
from finance.household.owners import OWNER, main_owner, record_owners
from .place_photos import photo_for
from .purchase_evidence import IMAGE_PATHS, normalized, parse_purchase_message
from finance.ledger.sources import archive_bytes, register_source, registered_source_path
from finance.ledger.storage import canonical, digest, private_file, read_json
from .trip_places import has_clues, mentions_place, trip_city

ACTOR = "purchase-mail"
MAX_IMAGE_BYTES = 3_000_000
PURCHASE_KINDS = {"order_confirmation", "order_update", "paid_receipt", "travel_booking"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def photo_format(data):
    if len(data) > MAX_IMAGE_BYTES:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def archive_photo(root, data, extension):
    sha = hashlib.sha256(data).hexdigest()
    archive_bytes(root / "Sources" / "InventoryPhotos" / f"{sha}.{extension}", data, sha, root=root)
    return sha, extension


def download_photo(root, url):
    parsed = urlsplit(url)
    pattern = IMAGE_PATHS.get(parsed.netloc)
    if not pattern or parsed.scheme != "https" or parsed.query or parsed.fragment or not pattern.fullmatch(parsed.path):
        return None
    try:
        with build_opener(NoRedirect).open(Request(url), timeout=12) as response:
            declared_type = response.headers.get_content_type()
            data = response.read(MAX_IMAGE_BYTES + 1)
    except (URLError, TimeoutError, OSError):
        return None
    detected = photo_format(data)
    if not detected or detected[1] != declared_type:
        return None
    return archive_photo(root, data, detected[0])


def attach_verified_photo(db, item_id, root, image, source_url, reason, *, replace=False):
    if not re.fullmatch(r"I\d{4,}", item_id) or not reason.strip() or len(reason) > 300:
        raise ValueError("A valid item ID and review reason are required")
    if source_url is None:
        source_url = "owner-upload"
    else:
        source = urlsplit(source_url)
        if source.scheme != "https" or not source.hostname or source.username or source.password or source.query:
            raise ValueError("Use a public HTTPS product-page URL without query parameters")
    root = Path(root)
    image_path = private_file(image, root=root, create_parents=False)
    with image_path.open("rb") as stream:
        data = stream.read(MAX_IMAGE_BYTES + 1)
    detected = photo_format(data)
    if not detected:
        raise ValueError("Supply a JPEG, PNG, or WebP image no larger than 3 MB")
    with db.atomic():
        if not db.connection.execute("SELECT 1 FROM items WHERE id=?", (item_id,)).fetchone():
            raise ValueError("Unknown inventory item")
        old = db.connection.execute(
            "SELECT sha256, extension, source_url FROM inventory_photos WHERE item_id=?", (item_id,)
        ).fetchone()
        same_photo = old is not None and old["sha256"] == hashlib.sha256(data).hexdigest()
        if old and not same_photo and not replace:
            raise ValueError("This item already has a different photo. Use --replace to update it.")
        sha, ext = archive_photo(root, data, detected[0])
        if same_photo:
            return False
        db.connection.execute(
            """INSERT INTO inventory_photos VALUES(?,?,?,?) ON CONFLICT(item_id) DO UPDATE SET
               sha256=excluded.sha256, extension=excluded.extension, source_url=excluded.source_url""",
            (item_id, sha, ext, source_url),
        )
        db.connection.execute(
            """INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at)
               VALUES(?, 'inventory_photo', ?, ?, ?, 'manual_photo', ?)""",
            (item_id, canonical(dict(old) if old else None),
             canonical({"sha256": sha, "extension": ext, "source_url": source_url}), reason.strip(),
             datetime.now(timezone.utc).isoformat()),
        )
    return True


def purchase_identity(row):
    if row.get("merchant") and row.get("reference"):
        return (normalized(row["merchant"]), normalized(row["reference"]))


def canonical_record(db, row, person=OWNER):
    # The old ledger already contains reviewed receipt records and their confirmed links.
    # Reuse them only when merchant and explicit order identity agree.
    identity = purchase_identity(row)
    if identity and row["kind"] in PURCHASE_KINDS:
        records = db.connection.execute(
            """SELECT id, merchant, reference, kind FROM records
               WHERE upper(reference)=upper(?) AND superseded_by IS NULL
               ORDER BY reviewed DESC, CASE WHEN kind='order_update' THEN 1 ELSE 0 END, position""",
            (row["reference"],),
        )
        owner_of = record_owners(db)  # the same order in two people's mail stays two records
        for record in records:
            if owner_of.get(record["id"], OWNER) == person and record["kind"] in PURCHASE_KINDS and purchase_identity(dict(record)) == identity:
                return record["id"]
    return db.lookup("records", row["id"])


def enrich_record(db, identifier, incoming):
    row = db.connection.execute("SELECT kind, reviewed, extra_json FROM records WHERE id=?", (identifier,)).fetchone()
    facts = json.loads(row["extra_json"])
    found_order_button = incoming.get("order_url") and not facts.get("order_url")
    if found_order_button:
        facts["order_url"] = incoming["order_url"]
    if facts.get("mail_purchase") and facts.get("line_items") and (
        incoming["kind"] == "order_update" or not incoming.get("line_items")
    ):
        if found_order_button:
            db.connection.execute("UPDATE records SET extra_json=? WHERE id=?", (canonical(facts), identifier))
        return
    promotion = not row["reviewed"] and row["kind"] == "order_update" and incoming["kind"] == "order_confirmation"
    if (promotion or not facts.get("line_items")) and incoming.get("line_items"):
        facts["line_items"] = incoming["line_items"]
    if not facts.get("taxes") and incoming.get("taxes"):
        facts["taxes"] = incoming["taxes"]
    facts["mail_purchase"] = True
    if "travel" in incoming:
        travel = facts.get("travel") or {}
        if not travel.get("reference") or incoming["travel"].get("reference"):
            facts["travel"] = incoming["travel"]
    db.connection.execute("UPDATE records SET extra_json=? WHERE id=?", (canonical(facts), identifier))
    if promotion:
        from finance.ledger.database import cents
        amount = incoming.get("amount")
        db.connection.execute(
            """UPDATE records SET kind='order_confirmation',status=?,date=COALESCE(?,date),
               amount_minor=COALESCE(?,amount_minor),amount_text=COALESCE(?,amount_text),
               currency=COALESCE(?,currency),source_json=? WHERE id=?""",
            (incoming["status"], incoming.get("date"), cents(amount) if amount else None, amount,
             incoming.get("currency"), canonical(incoming["source"]), identifier),
        )


def item_identity(line):
    description = line.get("description") or ""
    legacy = re.fullmatch(r"(.+?);\s*colou?r\s+([^;]+);\s*size\s+(.+)", description, re.I)
    if legacy:
        return tuple(normalized(value) for value in legacy.groups())
    return tuple(normalized(line.get(key, "") or "") for key in ("description", "color", "size"))


def put_items(db, record_id, row, photos):
    if row["kind"] not in ("order_confirmation", "paid_receipt") or not purchase_identity(row):
        return 0, 0
    existing = defaultdict(list)
    for old in db.connection.execute("SELECT id, description, name, quantity, extra_json FROM items WHERE record_id=? ORDER BY position", (record_id,)):
        identity = item_identity({**json.loads(old["extra_json"]), "description": old["description"] or old["name"]})
        existing[identity].append(old)
    inserted = 0
    pictured = 0
    occurrence = defaultdict(int)
    for line in row.get("line_items", []):
        key = item_identity(line)
        occurrence[key] += 1
        index = occurrence[key] - 1
        candidates = existing[key]
        old = candidates[index] if index < len(candidates) else None
        category = line.get("inventory_category")
        if not old and (not category or line.get("quantity", 0) < 1 or not row.get("currency")):
            continue
        if old:
            item_id = old["id"]
            extras = json.loads(old["extra_json"])
            for field in ("color", "size"):
                if line.get(field) and not extras.get(field):
                    extras[field] = line[field]
            db.connection.execute("UPDATE items SET extra_json=? WHERE id=?", (canonical(extras), item_id))
        else:
            stable = "mail_item_" + digest([record_id, key, index])[:32]
            item_id = db.lookup("items", stable)
            if not item_id:
                name = line["description"].split(" | ", 1)[0][:120]
                item_id = db.insert("items", {
                    "id": stable, "name": name, "description": line["description"], "quantity": line["quantity"],
                    "category": category, "record_id": record_id, "record_ids": [record_id],
                    "line_amount": line.get("line_amount"), "currency": row["currency"],
                    **{k: line[k] for k in ("color", "size") if line.get(k)},
                })
                inserted += 1
        url = line.get("photo_url")
        if url in photos:
            sha, ext = photos[url]
            pictured += db.connection.execute("INSERT INTO inventory_photos VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
                                              (item_id, sha, ext, url)).rowcount
    return inserted, pictured


def create_trip(db, destination, start, end, *, actor=ACTOR, person_id="P0001"):
    name = trip_city(destination)
    n = 2
    candidate = name
    while db.connection.execute("SELECT 1 FROM groups WHERE person_id=? AND lower(name)=lower(?)", (person_id, candidate)).fetchone():
        candidate = f"{name[:73]} ({n})"
        n += 1
    group_id = groups.create(db, name=candidate, description="Created from travel booking evidence.",
                             emoji="✈️", start_date=start, end_date=end, actor=actor, person_id=person_id)
    picture_trip(db, group_id, destination, actor=actor, person_id=person_id)
    return group_id


def picture_trip(db, group_id, destination, *, actor=ACTOR, person_id="P0001"):
    """Give a new trip a picture of its destination. The trip matters more: without one it shows its emoji."""
    root = os.environ.get("FINANCE_PRIVATE_DIR", "").strip()
    if not root:
        return
    used = {row[0] for row in db.connection.execute("SELECT photo FROM groups WHERE person_id=? AND photo IS NOT NULL", (person_id,))}
    try:
        if found := photo_for(root, destination, used):
            groups.set_photo(db, group_id, found[0], root, source=found[1], actor=actor)
    except (OSError, ValueError, KeyError) as error:
        print(f"[finance-api] no photo for {group_id}: {type(error).__name__}", flush=True)


def put_trip(db, record_id, travel, person=OWNER):
    if not travel.get("reference"):
        return 0
    # Two people on one booking each get their own trip.
    key = digest([travel["provider"], travel["reference"], *([] if person == OWNER else [person])])
    old = db.connection.execute("SELECT group_id FROM travel_bookings WHERE booking_key=? OR record_id=?",
                                (key, record_id)).fetchone()
    if old:
        return 0
    start = travel["start"]
    end = travel.get("end")
    # A different booking during an existing trip can be attached explicitly in review.
    overlap = db.connection.execute(
        """SELECT 1 FROM groups
           WHERE person_id=? AND archived=0 AND start_date IS NOT NULL AND start_date<=?
             AND COALESCE(end_date,start_date)>=? LIMIT 1""",
        (person, (date.fromisoformat(end or start) + timedelta(days=1)).isoformat(),
         (date.fromisoformat(start) - timedelta(days=1)).isoformat()),
    ).fetchone()
    group_id = None if overlap or not travel.get("anchor", True) else create_trip(
        db, travel["destination"], start, end, person_id=person)
    db.connection.execute("INSERT INTO travel_bookings VALUES(?,?,?,?,?,?)",
                          (key, record_id, travel["destination"], start, end, group_id))
    return int(group_id is not None)


def add_reconciled_travel_members(db, *, group_id=None):
    return apply_trip_matches(db, apply=True, group_id=group_id)["added"]


def apply_trip_matches(db, *, apply=False, group_id=None):
    with db.atomic():
        plan = {key: ids for key, ids in trip_matches(db).items() if group_id is None or key[0] == group_id}
        added = 0
        if apply:
            for (target, reason), ids in plan.items():
                for offset in range(0, len(ids), groups.MAX_MEMBERS_PER_CALL):
                    subset = ids[offset:offset + groups.MAX_MEMBERS_PER_CALL]
                    added += len(groups.add(db, target, subset, actor=ACTOR, reason=reason))
        return {"matches": [{"group": target, "reason": reason, "transactions": ids}
                            for (target, reason), ids in plan.items()], "added": added}


def trip_matches(db):
    trips = db.connection.execute(
        """SELECT g.id, g.name, g.person_id, COALESCE(g.start_date,min(b.start_date)) AS start,
                  COALESCE(g.end_date,g.start_date,max(COALESCE(b.end_date,b.start_date))) AS end
           FROM groups g JOIN travel_bookings b ON b.group_id=g.id
           WHERE g.archived=0 GROUP BY g.id ORDER BY g.id"""
    ).fetchall()
    plan = defaultdict(list)
    local_groups = defaultdict(list)
    confirmed_ids = set()
    excluded_categories = {c.id for c in db.categories.active if not c.trips}
    for trip in trips:
        group_id = trip["id"]
        destinations = {trip_city(row["destination"]) for row in db.connection.execute(
            "SELECT destination FROM travel_bookings WHERE group_id=?", (group_id,)
        )}
        name = re.sub(r" · \d{4}-\d{2}-\d{2}(?: \(\d+\))?$", "", trip["name"])
        if has_clues(name):
            destinations.add(name)
        unavailable = {row[0] for row in db.connection.execute(
            """SELECT transaction_id FROM group_transactions WHERE group_id=?
               UNION SELECT j.value FROM group_events ge, jsonb_array_elements_text(ge.payload_json::jsonb->'transactions') AS j(value)
                      WHERE ge.group_id=? AND ge.action='remove'""",
            (group_id, group_id),
        )}
        confirmed = {row[0] for row in db.connection.execute(
            """SELECT DISTINCT t.id FROM travel_bookings b JOIN links l ON l.record_id=b.record_id
               JOIN transactions t ON t.id=l.transaction_id
               WHERE b.group_id=? AND l.status IN ('confirmed','matched_reference') AND t.kind='spending'
                 AND t.account_id IN (SELECT account_id FROM account_owners WHERE person_id=?)""",
            (group_id, trip["person_id"]),
        )}
        confirmed_ids.update(confirmed)
        if confirmed - unavailable:
            plan[(group_id, "Confirmed booking receipt")].extend(sorted(confirmed - unavailable))
        for row in db.connection.execute(
            """SELECT id,description,accepted_category FROM transactions
               WHERE kind='spending' AND date BETWEEN ? AND ?
                 AND account_id IN (SELECT account_id FROM account_owners WHERE person_id=?) ORDER BY id""",
            (trip["start"], trip["end"], trip["person_id"]),
        ):
            if row["id"] not in confirmed and row["accepted_category"] not in excluded_categories and any(
                mentions_place(row["description"], destination) for destination in destinations
            ):
                local_groups[row["id"]].append((group_id, row["id"] not in unavailable))
    for identifier, candidates in local_groups.items():
        if identifier not in confirmed_ids and len(candidates) == 1 and candidates[0][1]:
            plan[(candidates[0][0], "Destination on statement during booked trip dates")].append(identifier)
    return plan


def import_messages(db, path, root, account, period, *, fetch_photo=download_photo):
    counts = dict(records_added=0, inventory_added=0, photos_added=0, groups_created=0,
                  review_records=0, trip_transactions_added=0)
    messages = read_json(path)["messages"]
    if not messages:
        return counts
    source = register_source(db, path, account=account, period=period, kind="Evidence",
                             root=root, version_collisions=True)
    batch = "purchase-mail:" + str(source["id"])
    if db.connection.execute("SELECT 1 FROM imports WHERE identity=?", (batch,)).fetchone():
        return counts
    # Parse independently of the live database, then fetch only unambiguous product URLs.
    # Store the content-addressed bytes before entering the write transaction.
    incoming = [row for message in sorted(read_json(source["archive_path"])["messages"], key=lambda m: m["internal_ms"])
                for row in parse_purchase_message(message)]
    urls = sorted({line["photo_url"] for row in incoming if row["kind"] in ("order_confirmation", "paid_receipt")
                   for line in row.get("line_items", []) if line.get("inventory_category") and line.get("photo_url")})
    with ThreadPoolExecutor(max_workers=5) as pool:
        photos = {url: asset for url, asset in zip(urls, pool.map(lambda url: fetch_photo(root, url), urls)) if asset}
    person = main_owner(db, account)
    with db.atomic():
        if db.connection.execute("SELECT 1 FROM imports WHERE identity=?", (batch,)).fetchone():
            return counts
        for row in incoming:
            if row["kind"] == "order_update" and not canonical_record(db, row, person):
                row["status"] = "needs_review"
            identifier = canonical_record(db, row, person)
            if identifier is None:
                identifier = db.insert("records", row)
                counts["records_added"] += 1
            else:
                enrich_record(db, identifier, row)
            db.connection.execute("INSERT INTO record_sources VALUES(?,?) ON CONFLICT DO NOTHING", (identifier, source["id"]))
            items, images = put_items(db, identifier, row, photos)
            counts["inventory_added"] += items
            counts["photos_added"] += images
            travel = row.get("travel")
            if travel:
                counts["groups_created"] += put_trip(db, identifier, travel, person)
            counts["review_records"] += int(row["status"] == "needs_review" or bool(travel and travel.get("review")))
        counts["inserted_links"] = propose_links(db, trip_counts=counts)
        receipt(db, batch, source, account, "purchase-mail", counts)
    return counts


def backfill_order_links(db, *, apply=False):
    records_by_source = defaultdict(dict)
    for record in db.connection.execute(
        """SELECT r.id, r.merchant, r.reference, rs.source_id
           FROM records r JOIN record_sources rs ON rs.record_id=r.id
           WHERE r.superseded_by IS NULL AND (r.extra_json::jsonb->>'order_url') IS NULL
             AND EXISTS (SELECT 1 FROM items i WHERE i.record_id=r.id)
             AND EXISTS (SELECT 1 FROM imports im WHERE im.source_id=rs.source_id AND im.kind='purchase-mail')
           ORDER BY rs.source_id,r.id"""
    ):
        identity = purchase_identity(dict(record))
        if identity:
            records_by_source[record["source_id"]].setdefault(identity, []).append(record["id"])
    candidates = defaultdict(dict)
    for source_id, records in records_by_source.items():
        source = db.connection.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        messages = read_json(registered_source_path(db, source))["messages"]
        for message in messages:
            for incoming in parse_purchase_message(message):
                if url := incoming.get("order_url"):
                    for identifier in records.get(purchase_identity(incoming), ()):
                        candidates[identifier].setdefault(url, source_id)
    plan = [(identifier, *next(iter(urls.items()))) for identifier, urls in sorted(candidates.items()) if len(urls) == 1]
    applied = 0
    if apply and plan:
        with db.atomic():
            for identifier, url, source_id in plan:
                row = db.connection.execute("SELECT extra_json FROM records WHERE id=? AND superseded_by IS NULL", (identifier,)).fetchone()
                if row is None or (facts := json.loads(row["extra_json"])).get("order_url"):
                    continue
                facts["order_url"] = url
                db.connection.execute("UPDATE records SET extra_json=? WHERE id=?", (canonical(facts), identifier))
                db.connection.execute(
                    """INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at)
                       VALUES(?,'order_url','null',?,?,?,?)""",
                    (identifier, canonical(url), f"Order button in archived Gmail source {source_id}", ACTOR,
                     datetime.now(timezone.utc).isoformat()),
                )
                applied += 1
    return {"records": [identifier for identifier, _, _ in plan], "applied": applied}


def backfill_payments(db, *, apply=False):
    """Read the charges in archived receipts imported before their layout was understood, then match them."""
    incoming = {}
    for source in db.connection.execute(
            "SELECT * FROM sources s WHERE EXISTS (SELECT 1 FROM imports i WHERE i.source_id=s.id AND i.kind='purchase-mail') ORDER BY id").fetchall():
        for message in read_json(registered_source_path(db, source))["messages"]:
            for row in parse_purchase_message(message):
                if row.get("payments"):
                    incoming[message["id"]] = row
    plan = [(stored, incoming[stored["message_id"]]) for stored in db.connection.execute(
        """SELECT id, merchant, kind, amount_minor, amount_text, currency, status, extra_json,
                  source_json::jsonb->>'message_id' AS message_id FROM records
           WHERE (merchant='Uber' OR ((kind IN ('unsupported','estimate_booking') OR kind='paid_receipt' AND amount_minor IS NULL) AND reviewed=0
                                      AND (extra_json::jsonb->>'mail_purchase') IN ('true','1')))
             AND source_json IS NOT NULL AND (extra_json::jsonb->'payments') IS NULL ORDER BY id""").fetchall()
        if stored["message_id"] in incoming]
    result = {"records": [stored["id"] for stored, _ in plan], "applied": 0}
    if apply and plan:
        from finance.ledger.database import cents
        with db.atomic():
            for stored, row in plan:
                old = {key: stored[key] for key in ("merchant", "kind", "currency", "status", "amount_minor", "amount_text")}
                new = dict(old, currency=old["currency"] or row["currency"],
                           status=row["status"] if old["status"] == "needs_review" else old["status"])
                if old["merchant"] != "Uber":
                    new.update(merchant=row["merchant"], kind=row["kind"], currency=row["currency"],
                               amount_minor=cents(row["amount"]), amount_text=row["amount"])
                read = {key: row[key] for key in ("payments", "merchant_clues") if key in row}
                facts = {**json.loads(stored["extra_json"]), **read}
                db.connection.execute(
                    "UPDATE records SET merchant=?, kind=?, currency=?, status=?, amount_minor=?, amount_text=?, extra_json=? WHERE id=?",
                    (*new.values(), canonical(facts), stored["id"]))
                db.connection.execute(
                    """INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at)
                       VALUES(?,'payments',?,?,'Charges listed in the archived receipt',?,?)""",
                    (stored["id"], canonical(old), canonical({**new, **read}), ACTOR,
                     datetime.now(timezone.utc).isoformat()))
            result.update(applied=len(plan), inserted_links=propose_links(db))
    return result


def review_link(db, link_id, decision, reason):
    """Confirm or reject a suggested charge, or put the last decision back ("reopened")."""
    if decision not in ("confirmed", "rejected", "reopened") or not isinstance(link_id, str) or not re.fullmatch(r"L\d{4,}", link_id):
        raise ValueError("A receipt link and review decision are required")
    with db.atomic():
        previous = db.connection.execute(
            """SELECT l.status FROM links l JOIN records r ON r.id=l.record_id
               WHERE l.id=? AND (r.extra_json::jsonb->>'mail_purchase') IN ('1','true')""", (link_id,)
        ).fetchone()
        pending = ("proposed", "review", "review_ambiguous")
        if decision == "reopened":
            last = db.connection.execute(
                "SELECT old_json, value_json FROM corrections WHERE public_id=? AND field='status' ORDER BY id DESC LIMIT 1", (link_id,)
            ).fetchone()
            before = json.loads(last["old_json"]) if last else None
            if previous is None or before not in pending or json.loads(last["value_json"]) != previous["status"]:
                raise ValueError("This receipt match has no decision to undo")
            # Confirming a booking's charge also put it in the trip's group, which this would not take back.
            if previous["status"] == "confirmed" and db.connection.execute(
                "SELECT 1 FROM links l JOIN travel_bookings b ON b.record_id=l.record_id WHERE l.id=?", (link_id,)
            ).fetchone():
                raise ValueError("A booking's charge can't be unlinked here")
            db.correct("links", link_id, "status", before, reason)
            return
        if previous is None or previous["status"] not in pending:
            raise ValueError("This receipt match is no longer awaiting review")
        db.correct("links", link_id, "status", decision, reason)
        add_reconciled_travel_members(db)


def attach_receipt(db, record_id, transaction_id, reason):
    """Confirm the charge a person picked for a receipt, whether or not the matcher suggested it."""
    if not isinstance(record_id, str) or not isinstance(transaction_id, str):
        raise ValueError("Choose a receipt and a charge")
    with db.atomic():
        record = db.connection.execute(
            """SELECT id, amount_minor, currency FROM records WHERE id=? AND superseded_by IS NULL
               AND (extra_json::jsonb->>'mail_purchase') IN ('1','true')""", (record_id,)).fetchone()
        charge = db.connection.execute("SELECT id, account_id, amount_minor, currency FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        if not record or not charge:
            raise ValueError("That receipt or charge no longer exists")
        # A link shows the receipt to everyone who sees the charge, so it stays with its owner's accounts.
        if not db.connection.execute("SELECT 1 FROM account_owners WHERE account_id=? AND person_id=?",
                                     (charge["account_id"], record_owners(db).get(record_id, OWNER))).fetchone():
            raise ValueError("Choose a charge on the receipt owner's own account")
        link = db.connection.execute("SELECT id, status FROM links WHERE record_id=? AND transaction_id=?", (record_id, transaction_id)).fetchone()
        if link and link["status"] == "confirmed":
            return link["id"]
        link_id = link["id"] if link else db.insert("links", {
            "id": "link_" + digest([transaction_id, record_id])[:24], "transaction_id": transaction_id, "record_id": record_id,
            "status": "review", "evidence": {"chosen_by_person": True, "same_amount": record["amount_minor"] == charge["amount_minor"],
                                             "same_currency": record["currency"] == charge["currency"]}})
        db.correct("links", link_id, "status", "confirmed", reason)
        add_reconciled_travel_members(db)
        return link_id


def review_trip(db, record_id, group_id, actor, *, person="P0001"):
    if not isinstance(record_id, str):
        raise ValueError("A booking record is required")
    with db.atomic():
        booking = db.connection.execute("SELECT * FROM travel_bookings WHERE record_id=? AND group_id IS NULL", (record_id,)).fetchone()
        if not booking:
            raise ValueError("This booking is no longer awaiting group review")
        if group_id == "new":
            group_id = create_trip(db, booking["destination"], booking["start_date"], booking["end_date"], actor=actor, person_id=person)
        elif not isinstance(group_id, str) or not db.connection.execute(
            "SELECT 1 FROM groups WHERE id=? AND archived=0", (group_id,)
        ).fetchone():
            raise ValueError("Choose an open trip group")
        db.connection.execute("UPDATE travel_bookings SET group_id=? WHERE record_id=?", (group_id, record_id))
        groups._event(db, group_id, "booking_attached", {"record_id": record_id}, actor)
        add_reconciled_travel_members(db, group_id=group_id)
        return group_id
