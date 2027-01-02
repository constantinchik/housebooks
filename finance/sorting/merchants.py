"""Deterministic merchant keys and ordered known-transaction rules.

A merchant key collapses statement noise (store numbers, reference codes,
locations, issuer category suffixes) so repeated purchases are reviewed and
classified once. Keys only group rows; they never merge or delete transactions.
"""
import functools
import re

ISSUER_SUFFIXES = (
    "Restaurants", "Transportation", "Retail and Grocery", "Personal and Household Expenses",
    "Professional and Financial Services", "Hotel, Entertainment and Recreation",
    "Home and Office Improvement", "Health and Education", "Foreign Currency Transactions",
    "Other Transactions",
)
SUFFIX = re.compile(r"\s+(?:" + "|".join(map(re.escape, ISSUER_SUFFIXES)) + r")$", re.I)
PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT", "CO", "CA", "US", "INTEAB"}
PLACES = ("SAN FRANCISCO", "MONT-ROYAL", "TORONTO", "VANCOUVER", "MONTREAL", "OTTAWA", "WINNIPEG",
          "MISSISSAUGA", "VAUGHAN", "BARRIE", "ETOBICOKE", "OAKVILLE", "HUNTSVILLE", "AMSTERDAM",
          "INDIANAPOLIS", "EDMONTON", "NORTH YORK", "SCARBOROUGH", "MARKHAM", "RICHMOND HILL",
          "BRAMPTON", "CALGARY", "NEW YORK", "SEATTLE", "LONDON")
PREFIXES = re.compile(r"^(?:TST-|SQ \*|SP |LS |PAYPAL \*|N2P\*V |MERPAGO\*|OCT\*)\s*")
KINDS = ("spending", "income", "internal_transfer", "card_settlement", "asset_acquisition", "asset_disposal", "not_real")


@functools.lru_cache(maxsize=20000)  # the same few thousand texts are looked at again and again
def merchant_key(description):
    """Uppercase grouping key; stable for one merchant across store/location/reference noise."""
    text = SUFFIX.sub("", " ".join((description or "").split()))
    raw = description or ""
    # Amex/RBC/CIBC credit layouts pad the merchant field before the location field.
    padded = re.split(r"\s{2,}", raw.strip(), maxsplit=1)
    if len(padded) == 2 and not raw.startswith(("e-Transfer", "VISA DEBIT", "INTL VISA")):
        text = SUFFIX.sub("", padded[0])
    text = text.upper()
    text = re.sub(r"^E-TRANSFER SENT\s+(.*)\s+[A-Z0-9]{6}$", r"E-TRANSFER SENT \1", text)  # trailing reference only
    text = re.sub(r"^(?:INTL )?VISA DEB(?:IT)? RETAIL PURCHASE\s+", "", text)
    text = re.sub(r"^RETAIL PURCHASE\s+\d+\s+", "", text)
    text = PREFIXES.sub("", text)
    text = re.sub(r"\*\s*\S*\d\S*", "*", text)           # AMZN MKTP CA*AB1C234D5 -> AMZN MKTP CA*
    text = re.sub(r"/\S*$", "", text) if text.startswith("PRESTO") else text
    text = re.sub(r"\b\d[\d.,]*\s+[A-Z]{3}\s+@\s+[\d.]+$", "", text)  # foreign amount/rate
    text = re.sub(r"#\s*\S*", " ", text)
    text = re.sub(r"\b\S*\d\S*\b", " ", text)            # store numbers, refs, phone numbers
    text = re.sub(r"[*\-/(,.\s]+$", "", " ".join(text.split()))
    changed = True
    while changed and text:
        changed = False
        words = text.split()
        if len(words) > 1 and words[-1] in PROVINCES:
            text = " ".join(words[:-1]); changed = True
            continue
        for place in PLACES:
            if text.endswith(" " + place) or (text.endswith(place) and len(text) > len(place) + 3 and not text.startswith(place)):
                text = text[: -len(place)].rstrip(" -,"); changed = True
                break
    return " ".join(text.split()) or (description or "").strip().upper()


def validate_rules(document):
    """Ordered private rules: {"rules":[{"merchant"|"pattern", optional "account", "kind", "category", "reason"}]}."""
    from .categories import plausible
    if document is None:
        return []
    rules = document.get("rules") if isinstance(document, dict) else None
    if not isinstance(rules, list):
        raise ValueError("Known rules require a rules list")
    result = []
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) - {"merchant", "pattern", "account", "kind", "category", "reason"}:
            raise ValueError("Unknown known-rule fields")
        if bool(rule.get("merchant")) == bool(rule.get("pattern")):
            raise ValueError("Known rule needs exactly one of merchant or pattern")
        kind = rule.get("kind", "spending")
        if kind not in KINDS:
            raise ValueError("Invalid known-rule kind")
        category = rule.get("category")
        if kind == "spending" and not plausible(category):
            raise ValueError(f"Spending rule requires a budget category: {rule.get('merchant') or rule.get('pattern')}")
        if kind != "spending" and category is not None:
            raise ValueError("Only spending rules carry a budget category")
        if not isinstance(rule.get("reason"), str) or not rule["reason"].strip():
            raise ValueError("Known rule requires a reason")
        compiled = re.compile(rule["pattern"], re.I) if rule.get("pattern") else None
        result.append({**rule, "kind": kind, "category": category, "_pattern": compiled,
                       "_merchant": merchant_key(rule["merchant"]) if rule.get("merchant") else None})
    return result


def match_rule(rules, description, account=None):
    """First matching rule wins; account-scoped rules only match their account."""
    key = merchant_key(description)
    for rule in rules:
        if rule.get("account") not in (None, account):
            continue
        if rule["_merchant"] is not None and rule["_merchant"] == key:
            return rule
        if rule["_pattern"] is not None and rule["_pattern"].search(" ".join((description or "").split())):
            return rule
    return None


def public_rule(rule):
    return {k: v for k, v in rule.items() if not k.startswith("_") and v is not None}
