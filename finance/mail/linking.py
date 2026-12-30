"""Evidence links only; receipts never add statement spending."""
from collections import defaultdict
from datetime import date
import re
from finance.ledger.storage import digest
from finance.sorting.transactions import money


STOP = {"the", "inc", "ltd", "corp", "store", "north", "south", "east", "west", "york", "toronto", "canada", "online", "cibc"}


# Shops whose statement name differs from the name in their emails.
STATEMENT_NAMES = {"wikimedia": "wikipedia"}


def receipt_describes(record, transaction):
    """Does this statement row carry the receipt's merchant, by its name or its email address?"""
    clues = record.get("merchant_clues") or [record["merchant"]]
    names = [*clues, *(name for key, name in STATEMENT_NAMES.items() if any(key in clue.casefold() for clue in clues))]
    return any(merchant_tokens_match(name, transaction["description"]) for name in names)


def merchant_tokens_match(merchant, description):
    """Any significant merchant word (4+ letters) appears in the description, ignoring spacing/punctuation."""
    if not merchant:
        return False
    compact = re.sub(r"[^a-z0-9]", "", description.casefold())
    words = [w for w in re.findall(r"[a-z0-9]+", merchant.casefold()) if len(w) >= 4 and w not in STOP]
    return any(word in compact for word in words)


def make_link(transaction, record, status, evidence):
    return {"id": "link_" + digest([transaction["id"], record["id"]])[:24],
            "transaction_id": transaction["id"], "record_id": record["id"], "status": status, "evidence": evidence}


def link_payments(transactions, records):
    """Match each charge listed on a merchant's receipts to its own statement row by amount and date.

    The fare email and the later tip email repeat the fare payment, so payments are matched once
    and every email listing one gets the link. Rows post on the payment day or up to three days
    later (one day earlier covers time zones), including across a month end."""
    payments = {}
    for record in records:
        for payment in record["payments"]:
            key = (record["currency"] or "", payment["amount"], payment["date"], payment["time"], payment.get("card") or "")
            payments.setdefault(key, []).append(record)
    rows = sorted(transactions, key=lambda t: t["id"])
    open_payments, open_rows = set(payments), {t["id"] for t in rows}
    found = {}
    for days in (0, 1, 2, 3, -1):
        # Payments of one amount and day are interchangeable, and so are the rows of one day.
        same = defaultdict(list)
        for key in sorted(open_payments):
            same[key[:3]].append(key)
        for (unit, amount, day), keys in same.items():
            candidates = [t for t in rows if t["id"] in open_rows and unit in ("", t["currency"]) and money(t["amount"]) == money(amount)
                          and (date.fromisoformat(t["date"]) - date.fromisoformat(day)).days == days]
            if not candidates:
                continue
            certain = len(candidates) <= len(keys)
            pairs = list(zip(keys, candidates)) if certain else [(key, t) for key in keys for t in candidates]
            for key, transaction in pairs:
                open_payments.discard(key)
                open_rows.discard(transaction["id"])
                for record in payments[key]:
                    found.setdefault((transaction["id"], record["id"]), make_link(
                        transaction, record, "matched_reference" if certain else "review_ambiguous",
                        {"exact_reference": False, "merchant": True, "days": abs(days), "same_currency": bool(unit), "same_amount": True,
                         "transaction_date_known": True, "payment": {"amount": amount, "date": day, "time": key[3]}}))
    return list(found.values())


def link_records(transactions, records):
    """Receipts that list their charges match by those; the rest by their total."""
    shops = defaultdict(list)
    for record in records:
        if record.get("payments") and record.get("merchant") and not record.get("superseded_by"):
            shops[record["merchant"].casefold()].append(record)
    links, handled = [], set()
    for shop in shops.values():
        rows = [t for t in transactions if receipt_describes(shop[0], t)]
        # A charge in another currency than the receipt's still needs a person to look.
        # A bare "$" counts when shop, cents and date all agree on one row, and is otherwise left to review too.
        units = {t["currency"] for t in rows}
        found = link_payments(rows, [r for r in shop if not r.get("currency") or r["currency"] in units])
        links += found
        handled |= {r["id"] for r in shop if r.get("currency") in units} | {link["record_id"] for link in found}
    return links + _link_by_total(transactions, [r for r in records if r["id"] not in handled])


def _link_by_total(transactions, records):
    links = []
    for transaction in transactions:
        description = transaction["description"].casefold()
        for record in records:
            if record.get("superseded_by"):
                continue
            reference = record.get("reference")
            exact = bool(reference and re.search(r"(?<!\w)" + re.escape(reference.casefold()) + r"(?!\w)", description))
            days = None
            candidate_date = record.get("date") or record.get("approximate_date")
            if candidate_date:
                days = abs((date.fromisoformat(transaction["date"]) - date.fromisoformat(candidate_date)).days)
            same_currency = transaction["currency"] == record.get("currency")
            # Incoming transfers are receipts for credits: compare the money that arrived.
            signed = -money(transaction["amount"]) if record.get("kind") == "transfer_in" else money(transaction["amount"])
            if record.get("kind") == "transfer_in" and signed <= 0:
                continue
            same_amount = record.get("amount") is not None and signed == money(record["amount"])
            merchant = record.get("merchant")
            aliases = {"Amazon.ca": ("amazon", "amzn"), "Uber": ("uber",), "Skip": ("skip",)}.get(merchant, (merchant.casefold(),) if merchant else ())
            same_merchant = any(alias in description for alias in aliases) or merchant_tokens_match(merchant, description)
            near = days is not None and days <= 3 and transaction["date"][:7] == candidate_date[:7]
            if not exact and not (same_merchant and near):
                continue
            status = "review"
            evidence = {"exact_reference": exact, "merchant": same_merchant, "days": days,
                        "same_currency": same_currency, "same_amount": same_amount, "transaction_date_known": bool(record.get("date")),
                        "date_evidence": record.get("date_evidence", {"kind": "explicit" if record.get("date") else "unknown"})}
            if exact and same_currency and same_amount and near and record["status"] == "parsed" and record.get("date"):
                status = "matched_reference"
            elif same_merchant and near and same_currency and same_amount and record["status"] == "parsed" and record.get("date"):
                status = "proposed"
            links.append(make_link(transaction, record, status, evidence))
    # An exact-amount candidate makes the same receipt's different-amount candidates irrelevant.
    exact_records = {l["record_id"] for l in links if l["evidence"]["same_amount"] and l["evidence"]["same_currency"]}
    links = [l for l in links if l["record_id"] not in exact_records or (l["evidence"]["same_amount"] and l["evidence"]["same_currency"])]
    # Mutually unique same-day paid matches settle otherwise ambiguous repeats (e.g. identical orders on different days).
    plausible = [l for l in links if l["status"] in ("proposed", "matched_reference")]
    same_day = [l for l in plausible if l["evidence"]["days"] == 0]
    settled = [l for l in same_day
               if sum(o["record_id"] == l["record_id"] for o in same_day) == 1
               and sum(o["transaction_id"] == l["transaction_id"] for o in same_day) == 1]
    taken_records = {l["record_id"] for l in settled}
    taken_transactions = {l["transaction_id"] for l in settled}
    links = [l for l in links if l in settled or l not in plausible
             or (l["record_id"] not in taken_records and l["transaction_id"] not in taken_transactions)]
    # A receipt or statement row with multiple plausible paid matches is never a unique match.
    for link in links:
        plausible = [other for other in links if other["status"] in ("proposed", "matched_reference")
                     and (other["transaction_id"] == link["transaction_id"] or other["record_id"] == link["record_id"])]
        if len(plausible) > 1 and link["status"] != "review":
            link["ambiguous"] = True
    for link in links:
        if link.pop("ambiguous", False):
            link["status"] = "review_ambiguous"
    return links
