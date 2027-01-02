"""Lossless signed CSV imports, explicit category decisions, Decimal aggregation."""
from collections import Counter, defaultdict
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import io
from pathlib import Path
import re

from .categories import STARTING, plausible
from .merchants import merchant_key, validate_rules
from finance.ledger.storage import digest

EXCLUDED_KINDS = ("income", "internal_transfer", "asset_acquisition", "asset_disposal", "not_real")
REQUIRED = ("Date", "Date Processed", "Description", "Amount")


def money(value):
    text = str(value).strip().replace(",", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError("Invalid decimal money") from None
    if not amount.is_finite() or amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Money must be finite and have at most two decimal places")
    return amount


def iso_date(value, date_format):
    return datetime.strptime(value.strip(), date_format).date().isoformat()


def import_csv(path, *, namespace, date_format="%m/%d/%Y", currency="CAD"):
    if not namespace:
        raise ValueError("Stable statement/account namespace required")
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("Currency must be an ISO code alone")
    content = path if isinstance(path, bytes) else Path(path).read_bytes()
    source_hash = hashlib.sha256(content).hexdigest()
    occurrences = Counter()
    rows = []
    with io.StringIO(content.decode("utf-8-sig"), newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not set(REQUIRED) <= set(reader.fieldnames) or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("CSV requires unique Date, Date Processed, Description, Amount headers")
        for number, raw in enumerate(reader, start=2):
            if None in raw or any(v is None for v in raw.values()):
                raise ValueError(f"Malformed CSV row {number}")
            fingerprint = digest({key: raw[key] for key in REQUIRED})
            occurrences[fingerprint] += 1
            occurrence = occurrences[fingerprint]
            identifier = "txn_" + digest([namespace, fingerprint, occurrence])[:24]
            amount = money(raw["Amount"])
            settlement = bool(re.fullmatch(r"PAYMENT (?:RECEIVED|THANK YOU)(?:[ .-].*)?", raw["Description"].strip(), re.I)) and amount < 0
            rows.append({"id": identifier, "raw": raw, "date": iso_date(raw["Date"], date_format),
                         "processed_date": iso_date(raw["Date Processed"], date_format), "description": raw["Description"],
                         "amount": str(amount), "currency": currency,
                         "currency_evidence": "Explicit import assumption: Canadian Amex posted amounts in " + currency,
                         "kind": "card_settlement" if settlement else "spending", "namespace": namespace,
                         "provenance": [{"source_sha256": source_hash, "row": number, "occurrence": occurrence,
                                         "row_hash": fingerprint}], "accepted_category": None, "manual_override": None})
    return rows


def merchant_categories(document):
    """Explicit private mapping matched by merchant key (store numbers, references and locations ignored)."""
    if document is None:
        return {}
    if not isinstance(document, dict):
        raise ValueError("Merchant overrides must be an object")
    if "rules" in document:  # known-transactions rules file: merchant spending rules, first per key wins
        result = {}
        for rule in validate_rules(document):
            if rule["_merchant"] and rule["kind"] == "spending" and not rule.get("account"):
                result.setdefault(rule["_merchant"], {"category": rule["category"], "reason": rule["reason"]})
        return result
    else:
        entries = document.get("merchants", document)
    if not isinstance(entries, dict):
        raise ValueError("merchants must be an object")
    result = {}
    for merchant, entry in entries.items():
        category = entry.get("category") if isinstance(entry, dict) else entry
        if not isinstance(merchant, str) or not merchant.strip() or not plausible(category):
            raise ValueError("Merchant overrides require nonempty merchant names and valid categories")
        key = merchant_key(merchant)
        if key in result:
            raise ValueError("Duplicate normalized merchant override")
        result[key] = {"category": category, "reason": entry.get("reason") or "Private merchant override"} if isinstance(entry, dict) else {"category": category, "reason": "Private merchant override"}
    return result


def aggregate(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["date"][:7], row["currency"])].append(row)
    result = []
    for (month, currency), entries in sorted(groups.items()):
        totals = defaultdict(Decimal, {category: Decimal(0) for category in STARTING.names})
        unclassified = settlement = source = Decimal(0)
        excluded = defaultdict(Decimal)
        for row in entries:
            value = money(row["amount"])
            source += value
            if row["kind"] == "card_settlement":
                settlement += value
            elif row["kind"] in EXCLUDED_KINDS:
                excluded[row["kind"]] += value
            elif row.get("accepted_category"):
                totals[row["accepted_category"]] += value
            else:
                unclassified += value
        spending = sum(totals.values(), Decimal(0)) + unclassified
        assert spending + settlement + sum(excluded.values(),Decimal(0)) == source
        result.append({"month": month, "currency": currency, "row_count": len(entries),
                       "categories": {k: format(v, ".2f") for k, v in totals.items()},
                       "unclassified": format(unclassified, ".2f"), "settlement": format(settlement, ".2f"),
                       "spending": format(spending, ".2f"), "signed_source_total": format(source, ".2f")})
        if excluded:
            result[-1]["excluded_kinds"]={k:format(v,".2f") for k,v in sorted(excluded.items())}
            result[-1]["excluded_total"]=format(sum(excluded.values(),Decimal(0)),".2f")
    return result
