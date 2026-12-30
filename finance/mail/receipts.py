"""Conservative text adapters: explicit money/dates, approximate evidence separately."""
from datetime import datetime, timezone
from email.utils import parseaddr
import re
from zoneinfo import ZoneInfo

from finance.household.zone import default_zone
from .content import evidence_parts, text_body
from finance.household.inventory import item_category
from finance.ledger.storage import digest
from finance.sorting.transactions import money


def normalize_text(text):
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines() if line.strip())


def currency(text):
    codes = set(re.findall(r"\b(CAD|USD|EUR|GBP)\b", text))
    if any(symbol in text for symbol in ("CDN$", "CA$", "C$")):
        codes.add("CAD")
    return next(iter(codes)) if len(codes) == 1 else None


def field(text, labels):
    match = re.search(r"^(?:" + labels + r")[ \t]*[:#-]?[ \t]*([^\n]+)$", text, re.I | re.M)
    return match.group(1).strip() if match else None


def total(text, labels=r"(?:Order |Grand |Final )?Total|Amount paid"):
    matches = re.findall(r"^(?:" + labels + r")[ \t]*(?:\((?:CAD|USD|EUR|GBP)\))?[ \t]*:?[ \t]*\s*"
                         r"(?:(?:CAD|USD|EUR|GBP|CA\$|CDN\$|C\$)\s*)?\$?\s*(-?[\d,]+\.\d{2})"
                         r"(?:[ \t]*(?:CAD|USD|EUR|GBP))?[ \t]*$", text, re.I | re.M)
    values = {str(money(value)) for value in matches}
    return next(iter(values)) if len(values) == 1 else None


def date_candidates(text):
    candidates = re.findall(r"^(?:(?:Order |Trip |Payment |Receipt )?Date)[ \t]*:[ \t]*([^\n]+)$", text, re.I | re.M)
    # English dates used by Uber/retail receipts. Never mine received timestamps as dates.
    candidates += re.findall(r"^(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),? )?"
                             r"((?:[A-Z][a-z]+\.? \d{1,2},? \d{4})|(?:\d{1,2} [A-Z][a-z]+ \d{4}))$", text, re.M)
    return candidates


def receipt_date(text):
    found = set()
    for candidate in date_candidates(text):
        for format_string in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
            try:
                found.add(datetime.strptime(candidate.replace(".", ""), format_string).date().isoformat())
                break
            except ValueError:
                pass
        else:
            return None
    return next(iter(found)) if len(found) == 1 else None


def ordered_lines(text):
    """Retain quantified source lines; repeated order blocks do not repeat inventory."""
    found = re.findall(r"^(\d+)\s*x\s+(.+?)\s+[—-]\s+(?:(?:CAD|USD)\s*)?\$?([\d,]+\.\d{2})$", text, re.M | re.I)
    found += [(quantity, description, amount) for description, quantity, amount in re.findall(
        r"^\*\s+([^\n]+)\nQuantity:[ \t]*(\d+)\n\$?([\d,]+\.\d{2})[ \t]+(?:CAD|USD|EUR|GBP)$", text, re.M | re.I)]
    found += re.findall(r"^x(\d+)[ \t]+([^\n]+)\n\$?([\d,]+\.\d{2})(?:[ \t]+(?:CAD|USD|EUR|GBP))?$", text, re.M | re.I)
    return [{"quantity": int(quantity), "description": description.strip(), "line_amount": str(money(amount))}
            for quantity, description, amount in dict.fromkeys(found)]


def uber_payments(text):
    """Every charge an Uber receipt lists (method, amount, time); a later tip is its own charge."""
    payments = []
    for method, amount, day, clock, half in re.findall(
            r"^([^\n]+)\n(-?\$[\d,]+\.\d{2})\n(\d{1,2}/\d{1,2}/\d{2}),?\s+(\d{1,2}:\d{2})\s*([ap])\.?m\.?$", text, re.I | re.M):
        try:
            at = datetime.strptime(f"{day} {clock} {half}m", "%m/%d/%y %I:%M %p")
        except ValueError:
            return []  # another date layout: never guess
        card = re.search(r"(\d{4})$", method)
        payments.append({"amount": str(money(amount.replace("$", ""))), "date": at.date().isoformat(),
                         "time": at.strftime("%H:%M"), "card": card.group(1) if card else None})
    return payments


def _zone(config):
    return ZoneInfo(config["timezone"]) if config.get("timezone") else default_zone()


def trip_identity(text, raw_body, zone=None):
    reference = field(text, r"Trip ID|Receipt ID")
    url_match = re.search(r"https://(?:riders|rider)\.uber\.com/trips?/([A-Za-z0-9-]+)", raw_body)
    if not reference and url_match:
        reference = url_match.group(1)
    started = field(text, r"Pickup time|Trip started|Trip start|Start time")
    pickup = field(text, r"Pickup(?: address)?(?=[ \t]*:)|From(?=[ \t]*:)")
    dropoff = field(text, r"Dropoff(?: address)?(?=[ \t]*:)|To(?=[ \t]*:)")
    if not (started and pickup and dropoff):
        route_points = re.findall(r"^(\d{1,2}:\d{2}(?:[ \t]*[AP]M)?)[ \t]*(?:\n|[|•])[ \t]*([^\n]+)$", text, re.I | re.M)
        if len(route_points) == 2:
            started, pickup = route_points[0]
            dropoff = route_points[1][1]
    evidence = {"started_at": started, "pickup": pickup, "dropoff": dropoff}
    key = None
    if started and pickup and dropoff:
        try:
            instant = received_instant(started).astimezone(timezone.utc).isoformat()
        except ValueError:
            # An explicit local time requires the receipt's explicit calendar date.
            day = receipt_date(text)
            parsed_time = None
            for pattern in ("%I:%M %p", "%H:%M"):
                try:
                    parsed_time = datetime.strptime(started, pattern).time().isoformat()
                    break
                except ValueError:
                    pass
            instant = None
            if day and parsed_time:
                local = datetime.fromisoformat(f"{day}T{parsed_time}").replace(tzinfo=zone)
                evidence["timezone_assumption"] = zone.key
                # Repeated/nonexistent DST wall times cannot identify an exact trip.
                if local.utcoffset() == local.replace(fold=1).utcoffset():
                    instant = local.astimezone(timezone.utc).isoformat()
        if instant:
            key = "uber_route_" + digest([instant, pickup.casefold(), dropoff.casefold()])[:24]
    return reference, key, evidence


def transfer_relationship(text, config):
    candidates = re.findall(r"^(?:Transfer from|Transfer to|Sender(?: name)?|Sent by|Recipient(?: name)?|Counterparty|From|To)[ \t]*:[ \t]*([^\n]+)$", text, re.I | re.M)
    candidates += re.findall(r"^(.+?) (?:has sent you|sent you) (?:an? )?(?:Interac )?e-?transfer", text, re.I | re.M)
    def normalized(value):
        name, address = parseaddr(value)
        return (address if "@" in address else value).strip().casefold()
    matches = []
    for candidate in candidates:
        for identity, relationship in config.get("relationships", {}).items():
            aliases = [identity, *relationship.get("aliases", [])]
            if normalized(candidate) in {normalized(alias) for alias in aliases}:
                matches.append((candidate, identity, relationship))
    identities = {identity for _, identity, _ in matches}
    return list(dict.fromkeys(candidates)), matches[0] if len(identities) == 1 else None


def _parse_message(message, config=None, *, supplied_text=None):
    config = config or {}
    identifier = message["id"]
    text = normalize_text(text_body(message) if supplied_text is None else supplied_text)
    sender_text = message.get("sender", message.get("from", ""))
    sender = parseaddr(sender_text)[1].lower()
    domain = sender.rpartition("@")[2]
    received_at = message.get("received_at")
    if received_at is None:
        received_at = datetime.fromtimestamp(int(message.get("internal_ms", message.get("internalDate"))) / 1000, ZoneInfo("UTC")).isoformat()
    received = received_instant(received_at)
    source = {"message_id": identifier, "body_sha256": digest({"text": message.get("text", ""), "html": message.get("html", "")}),
              "normalized_text_sha256": digest(text), "sender": sender_text, "received_at": received_at,
              "url": "https://mail.google.com/mail/u/0/#all/" + identifier, "parser": "bounded-text-v3"}
    subject = message.get("subject", "")
    combined = subject + "\n" + text
    base = {"source": source, "date": receipt_date(text), "currency": currency(text), "amount": total(text),
            "items": [], "status": "needs_review", "kind": "unsupported", "reference": None, "merchant": None, "notes": []}
    blocks, shared_date, preamble_dates = [(None, text)], None, []
    if domain == "amazon.ca" or domain.endswith(".amazon.ca"):
        ordered_title = bool(re.search(r"^Ordered:|order confirmation", subject, re.I))
        paid_evidence = bool(re.search(r"paid|receipt|payment confirmation|refund", subject, re.I) or re.search(r"^Amount paid\b", text, re.I | re.M))
        base.update(merchant="Amazon.ca", kind="paid_receipt" if paid_evidence and not ordered_title else "order_confirmation")
        matches = list(re.finditer(r"Order(?: number| #| ID)?\s*[:#]?\s*(\d{3}-\d{7}-\d{7})", text, re.I))
        if matches:
            preamble = text[:matches[0].start()]
            shared_date = receipt_date(preamble)
            preamble_dates = date_candidates(preamble)
            grouped = {}
            for index, match in enumerate(matches):
                grouped.setdefault(match.group(1), []).append(text[match.end():matches[index+1].start() if index+1 < len(matches) else len(text)])
            blocks = [(ref, "\n".join(parts)) for ref, parts in grouped.items()]
    elif domain == "uber.com" or domain.endswith(".uber.com"):
        reference, key, evidence = trip_identity(text, text + "\n" + message.get("html", ""), _zone(config))
        base.update(merchant="Uber", reference=reference, trip_key=key, trip_evidence=evidence, kind="paid_receipt")
        if payments := uber_payments(text):
            base["payments"] = payments
        # Canadian receipts print a bare "$"; the company named in the footer settles the currency.
        if not base["currency"] and re.search(r"^Uber [^\n]*\bCanada Inc\b", text, re.I | re.M):
            base["currency"] = "CAD"
        tip = total(text, "Tip")
        if re.search(r"updated|revised|tip (?:was )?added|thanks for tipping|post.tip", combined, re.I) or tip is not None and money(tip) > 0:
            base["kind"] = "receipt_revision"
        if not re.search(r"receipt|thanks for riding|thanks for tipping|your .+ trip with uber", combined, re.I):
            base["kind"] = "estimate_booking"
        blocks = [(reference, text)]
    elif domain in ("skipthedishes.com", "skip.com") or domain.endswith(".skipthedishes.com"):
        base.update(merchant="Skip", reference=field(text, r"Order(?: ID| number| #)?"), kind="paid_receipt")
        blocks = [(base["reference"], text)]
    else:
        generic = re.search(r"^Your (.+?) receipt\s*\[#([A-Za-z0-9-]+)\]", subject, re.I)
        if generic:
            base.update(merchant=generic.group(1), reference=generic.group(2), kind="paid_receipt")
        elif (domain == "stripe.com" or domain.endswith(".stripe.com") or
              re.search(r"receipt", subject, re.I) and total(text, "Amount paid") is not None):
            base.update(merchant=field(text, r"Merchant|Receipt from|Paid to"), reference=field(text, r"Receipt(?: number| #| ID)?|Invoice(?: number| #| ID)?"), kind="paid_receipt")
        blocks = [(base["reference"], text)]
    records = []
    for reference, block in blocks:
        record = dict(base, source=dict(source), items=[], notes=[], reference=reference)
        if record["merchant"] == "Amazon.ca":
            record.update(amount=total(block), currency=currency(block) or currency(text), date=receipt_date(block) if date_candidates(block) else shared_date)
        if re.search(r"\b(?:unpaid|amount due|payment due)\b", combined, re.I):
            record["kind"] = "bill"
        elif re.search(r"\b(?:estimate|estimated total|booking confirmation|authorization hold)\b", subject, re.I):
            record["kind"] = "estimate_booking"
        elif re.search(r"\b(?:transfer|e-transfer)\b", subject, re.I):
            record["kind"] = "transfer"
        if record["kind"] == "transfer":
            counterparties, matched = transfer_relationship(text, config)
            record["transfer_counterparties"] = counterparties
            record["purpose"] = ""
            if matched:
                counterparty, identity, relationship = matched
                record["counterparty"] = counterparty
                record["purpose"] = "rent" if relationship["role"] == "landlord" else field(text, r"Message(?=[ \t]*:)") or ""
                record["relationship_override"] = {"source": "runtime_config_counterparty", "identity": identity, "role": relationship["role"]}
                if relationship["role"] == "landlord":
                    record["category_override"] = "Housing & Utilities"
        record["date_evidence"] = {"kind": "explicit" if record["date"] else "missing_or_unresolved", "transaction_date_inferred": False}
        if not record["date"] and not date_candidates(block) and not preamble_dates:
            record["approximate_date"] = received.astimezone(_zone(config)).date().isoformat()
            record["date_evidence"]["kind"] = "received_date_approximate"
            record["notes"].append("Received date is approximate evidence only; transaction date remains unknown")
        record["line_items"] = ordered_lines(block)
        for line in record["line_items"]:
            if sum(other["description"] == line["description"] for other in record["line_items"]) > 1:
                note = "Conflicting quantified lines for one listing; inventory requires review"
                if note not in record["notes"]:
                    record["notes"].append(note)
                record["inventory_review"] = True
                continue
            description = line["description"]
            catalog = config.get("durable_items", {}).get(description)
            if record["merchant"] == "Amazon.ca" and catalog and catalog.get("durable") is True and catalog.get("name"):
                record["items"].append({**line, "id": "item_" + digest([record["merchant"], reference, description])[:24],
                                        "name": catalog["name"], "category": item_category(catalog.get("category", "")), "evidence": "runtime durable_items mapping + quantified ordered line"})
        complete = all(record.get(k) for k in ("date", "currency", "amount", "merchant")) and bool(reference or record.get("trip_key") or record.get("payments"))
        if record["kind"] in ("paid_receipt", "receipt_revision") and complete:
            record["status"] = "parsed"
        elif record["kind"] == "order_confirmation" and complete:
            record["status"] = "parsed_order"
        else:
            record["notes"].append("Nonspending or incomplete explicit identity/date/currency/total; inspect original evidence")
        if record.get("inventory_review"):
            record["status"] = "needs_review"
        record["id"] = "record_" + digest([identifier, reference, record["kind"]])[:24]
        records.append(record)
    return records


def parse_message(message, config=None):
    """Parse each supplied evidence part independently and retain its exact provenance."""
    parts, descriptors = evidence_parts(message)
    body_hash = digest({"text": message.get("text", ""), "html": message.get("html", "")})
    records = []
    for part in parts:
        value = {key: value for key, value in message.items() if key not in ("attachments", "attachments_review")}
        value["html"] = part["raw_html"]
        parsed = _parse_message(value, config, supplied_text=part["text"])
        for record in parsed:
            record["source"].update(body_sha256=body_hash, content_sha256=part["content_sha256"],
                                    evidence_part={**{key: part[key] for key in ("kind", "key", "representation", "selection")}, **part["provenance"]},
                                    attachments_review=descriptors)
            if part["kind"] == "attachment":
                record["id"] = "record_" + digest([message["id"], part["key"], record["reference"], record["kind"]])[:24]
            records.append(record)
    return records


def received_instant(value):
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("Receipt received_at requires a timezone-aware ISO timestamp")
    return instant
