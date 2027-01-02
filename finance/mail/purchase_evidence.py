"""Read purchase lines and travel facts from supported Gmail layouts."""
from datetime import date, datetime
from decimal import Decimal
from email.utils import parseaddr
from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urlsplit

from finance.household import settings
from finance.household.zone import default_zone
from .content import html_text, select_body
from .receipts import currency, normalize_text, parse_message, total
from finance.ledger.storage import digest
from .trip_places import trip_city

IMAGE_PATHS = {
    "m.media-amazon.com": re.compile(r"/images/I/([A-Za-z0-9+_-]+?)(?:\._[A-Za-z0-9_,]+_)?\.jpg"),
    "calvinklein.scene7.com": re.compile(r"/is/image/CalvinKlein/[A-Za-z0-9_-]+"),
    "c1.neweggimages.com": re.compile(r"/NeweggImage/ProductImageCompressAll200/[A-Za-z0-9_-]+\.(?:jpg|png)"),
    "img.vevorstatic.com": re.compile(r"/[A-Za-z0-9_-]+%2F[A-Za-z0-9_-]+%2Fgoods_img-v1%2F[A-Za-z0-9_.-]+\.(?:jpg|png)"),
    "cdn.shopify.com": re.compile(r"/s/files/(?:\d+/){4}files/[A-Za-z0-9_-]+\.(?:jpg|png|webp)"),
}
CONSUMABLE = re.compile(r"\b(cream|serum|shampoo|soap|gel|lotion|vitamin|supplement|food|chocolate|coffee|tea|"
                        r"snacks?|filters? cartridges?|detergent|paper (?:towels?|bag)|tissues?|toner|ink cartridge)\b", re.I)
CATEGORIES = {
    "Clothing": r"\b(sweater|shirt|trunks?|boxers?|socks?|jacket|hoodie|boots?|shoes?|pants|trousers?|shorts|dress|gloves?|hat|brim|underwear)\b",
    "Technology": r"\b(cables?|webcam|camera|speakers?|earbuds?|headphones?|laptop|ssd|hard drive|monitor|usb|charger|adapter|router|keyboard|mouse|tripod|battery|microphone|phone case|smart plug)\b",
    "Home": r"\b(lamp|desk|chair|drill|screwdriver|furniture|shelves|shelf|rug|blanket|pillow|tools?|organizer|vacuum|scale|cookware|pan|kettle|water dispenser|aluminum channel|travel towel)\b",
}
MOBILE = {"airalo.com": "Airalo"}
TRAVEL_PROVIDER = {
    "connect.sncf": "SNCF", "monbillet.sncf": "SNCF", "sncf-connect.com": "SNCF",
    "send.flyflair.com": "Flair", "flyflair.com": "Flair",
    "alamo.com": "Alamo", "goalamo.com": "Alamo", "cartrawler.com": "CarTrawler",
    "airbnb.com": "Airbnb", "acerentacar.com": "ACE",
    "communications.flyporter.com": "Porter",
}
AIRPORT_CITIES = {"YYC": "Calgary", "YYZ": "Toronto", "YUL": "Montréal", "YVR": "Vancouver",
                  "YOW": "Ottawa", "YEG": "Edmonton", "YHZ": "Halifax", "YTZ": "Toronto"}
CK_LINE = re.compile(r"^(.+?)\s+(?:CAD\s*)?\$([\d,]+\.\d{2})\s+Quantity:\s*(\d+)\s+Colou?r:\s*(.+?)\s+Size:\s*([^\n]+)$", re.M)
AMAZON_ORDER_ID = re.compile(r"\d{3}-\d{7}-\d{7}")
NEWEGG_MANAGE_PATH = re.compile(r"/mr/[A-Za-z0-9_-]{16}/[A-Za-z0-9_.~-]{100,600}")
NEWEGG_ORDER_TOTAL = re.compile(
    r"^Order Total[ \t]*:?[ \t]*(?:\n[ \t]*)?(?:CAD[ \t]*)?\$([\d,]+\.\d{2})(?:[ \t]+CAD)?$",
    re.I | re.M,
)


def sender_domain(message):
    return parseaddr(message.get("sender", message.get("from", "")))[1].lower().rpartition("@")[2]


def normalized(value):
    return " ".join(re.findall(r"\w+", value.casefold()))


def item_category(description):
    if CONSUMABLE.search(description):
        return None
    return next((category for category, pattern in CATEGORIES.items() if re.search(pattern, description, re.I)), None)


class ProductImage(HTMLParser):
    def __init__(self, tag):
        super().__init__(convert_charrefs=True)
        self.value = None
        self.feed(tag)

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        attributes = dict(attrs)
        try:
            url = urlsplit(attributes.get("src") or "")
        except ValueError:
            return
        pattern = IMAGE_PATHS.get(url.netloc)
        allowed_resize = not url.query or (url.netloc == "cdn.shopify.com"
                                          and re.fullmatch(r"(?:v=\d+|width=\d+)(?:&(?:v=\d+|width=\d+))*", url.query))
        allowed_resize = allowed_resize or (url.netloc == "img.vevorstatic.com" and re.fullmatch(r"timestamp=\d+", url.query))
        match = pattern.fullmatch(url.path) if pattern and url.scheme in ("http", "https") and allowed_resize else None
        if match and url.netloc == "m.media-amazon.com":
            self.value = ("https://" + url.netloc + "/images/I/" + match[1] + ".jpg", attributes.get("alt") or "")
        elif match:
            self.value = ("https://" + url.netloc + url.path, attributes.get("alt") or "")


def photo_candidates(markup):
    pieces = re.split(r"(<img\b[^>]*>)", markup, flags=re.I)
    for tag, following in zip(pieces[1::2], pieces[2::2]):
        image = ProductImage(tag).value
        if image:
            url, alt = image
            yield url, normalized(alt or html_text(following)[:450])


def photo_for(line, photos):
    name = normalized(line["description"])
    color = normalized(line.get("color", ""))
    matches = {url for url, text in photos if len(name) >= 10 and (
        text == name or (len(text) >= 32 and name.startswith(text)) or (name in text and len(name) >= 18)
    ) and (not color or re.search(r"\b" + re.escape(color) + r"\b", text))}
    return next(iter(matches)) if len(matches) == 1 else None


class OrderButtons(HTMLParser):
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.links, self.href = [], None
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "a":
            self.href = attributes.get("href")
            self.labels = [attributes.get("aria-label") or "", attributes.get("title") or ""]
            self.text = []
        elif tag == "img" and self.href:
            self.labels.append(attributes.get("alt") or "")

    def handle_data(self, text):
        if self.href:
            self.text.append(text)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, {normalized(value) for value in [*self.labels, " ".join(self.text)]}))
            self.href = None


def amazon_order_destination(url, reference):
    if url.scheme != "https" or url.netloc != "www.amazon.ca" or url.fragment:
        return None
    if url.path == "/gp/r.html":
        destinations = parse_qs(url.query, keep_blank_values=True).get("U", [])
        if len(destinations) != 1:
            return None
        url = urlsplit(destinations[0])
    if (url.scheme == "https" and url.netloc == "www.amazon.ca" and not url.fragment
            and url.path == "/your-orders/order-details" and AMAZON_ORDER_ID.fullmatch(reference)
            and parse_qs(url.query, keep_blank_values=True).get("orderID") == [reference]):
        return "https://www.amazon.ca/your-orders/order-details?orderID=" + reference
    return None


def merchant_order_url(domain, subject, reference, buttons):
    if not reference:
        return None
    results = set()
    for href, labels in buttons:
        try:
            url = urlsplit(href)
            if domain == "amazon.ca" or domain.endswith(".amazon.ca"):
                if labels.intersection(("view order", "view or edit order", "view order details", "order details")):
                    if destination := amazon_order_destination(url, reference):
                        results.add(destination)
            elif (domain == "newegg.ca" and "view or manage order" in labels
                  and one(r"^Order confirmed:\s*Newegg order #\s*(\d{6,20})\b", subject) == reference
                  and url.scheme == "https" and url.netloc == "www.newegg.com" and not url.query and not url.fragment
                  and NEWEGG_MANAGE_PATH.fullmatch(url.path)):
                # Newegg's first-party confirmation button opens its email verification flow.
                results.add("https://www.newegg.com" + url.path)
        except ValueError:
            continue
    return next(iter(results)) if len(results) == 1 else None


def retailer_order(domain, message, text):
    subject = message.get("subject", "")
    lines = []
    explicit_date = None
    amount = total(text)
    unit = currency(text)
    kind = "order_confirmation"
    if domain == "newegg.ca":
        ref = one(r"Newegg order #\s*(\d{6,20})", subject)
        merchant = "Newegg"
        order_date = one(r"^Order Date\n(\d{2}/\d{2}/\d{4})$", text)
        explicit_date = parse_date(order_date, ("%m/%d/%Y",)) if order_date else None
        unit = unit or "CAD"  # Canadian storefront receipt layout
        # Only an explicit order total can set the charge. A receipt can show other
        # prices in product recommendations, and the shipment emails omit the total.
        versions = [text, normalize_text(html_text(message.get("html") or ""))]
        totals = {amount.replace(",", "") for version in versions for amount in NEWEGG_ORDER_TOTAL.findall(version)}
        amount = next(iter(totals)) if len(totals) == 1 else None
        lines = [{"description": name, "quantity": int(qty), "line_amount": None}
                 for name, qty in re.findall(r"^([^\n]{12,330})\nQty:\s*(\d+)$", text[:text.find("IMPORTANT INFO")] if "IMPORTANT INFO" in text else text, re.M)]
    elif domain == "sys.vevor.com":
        ref = one(r"^Order No\.?\s*[:#]?\s*(\d{8,24})\b", text)
        merchant = "VEVOR"
        unit = "CAD" if re.search(r"\bC\s+\$", text) else unit
        amount = one(r"^Grand Total:\nC\s+\$([\d,]+\.\d{2})$", text)
        lines = [{"description": name, "quantity": int(qty), "line_amount": price.replace(",", "")}
                 for name, qty, price in re.findall(r"^(VEVOR [^\n]{10,400})\nX(\d+)\nC\s+\$([\d,]+\.\d{2})$", text, re.M)]
    elif domain == "waterdropfilter.com":
        ref = one(r"(?:^Order|from order)\s+#?([A-Z0-9-]{5,20})\b", subject)
        merchant = "Waterdrop"
        # The current template shows the original and discounted line price.
        lines = [{"description": " ".join(name.split()), "quantity": int(qty), "line_amount": price.replace(",", "")}
                 for name, qty, price in re.findall(r"^(Waterdrop [^\n]+(?:\n[^\n]+)?) × (\d+)\n[A-Z0-9-]+\n(?:\(-[^\n]+\)\n\$[\d,.]+\n)?\$([\d,]+\.\d{2})$", text, re.M)]
    elif domain == "mountainwarehouse.com":
        merchant = "Mountain Warehouse"
        kind = "paid_receipt"
        ref = one(r"^TID:\s*(\w+)\n(\d+)\n(\d+)\nItem$", text)
        order_date = one(r"^\w+, ([A-Za-z]+ \d{1,2}, \d{4}) \d", text)
        explicit_date = parse_date(order_date) if order_date else None
        ref = "-".join([explicit_date, *ref]) if ref and explicit_date else None
        amount = one(r"^TOTAL \(INCLUDING GST / HST\):\n\$([\d,]+\.\d{2})$", text)
        unit = "CAD" if amount else unit
        lines = [{"description": name.title(), "quantity": int(qty), "line_amount": price.replace(",", ""),
                  "color": color.title(), "size": size}
                 for name, color, size, qty, price in re.findall(
                     r"^([^\n]+)\nStyle : \d+\nColour : ([^\n]+)\nSize : ([^\n]+)\n(?:Promotion[^\n]*\n)?(\d+)\n\$([\d,]+\.\d{2})$",
                     text, re.M)]
    else:
        return None
    if not ref:
        return None
    if kind == "paid_receipt" and explicit_date and amount and unit:
        status = "parsed"
    else:
        status = "parsed_order" if lines else "needs_review"
    return {"merchant": merchant, "reference": ref, "kind": kind, "date": explicit_date,
            "currency": unit, "amount": amount.replace(",", "") if amount else None, "line_items": lines, "status": status}


def parse_date(value, formats=("%Y-%m-%d", "%d/%m/%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y")):
    for pattern in formats:
        try:
            return datetime.strptime(value.strip(), pattern).date().isoformat()
        except ValueError:
            continue
    return None


def one(pattern, value, flags=re.I | re.M):
    hits = set(re.findall(pattern, value, flags))
    return next(iter(hits)) if len(hits) == 1 else None


class AirbnbReservation(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.references = set()
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        if tag != "a":
            return
        try:
            url = urlsplit(dict(attributes).get("href") or "")
        except ValueError:
            return
        if url.scheme != "https" or url.netloc not in ("airbnb.com", "www.airbnb.com", "www.airbnb.ca"):
            return
        if url.path != "/trips/v1":
            return
        for key in parse_qs(url.query).get("airbnbStayConfirmationId", []):
            if re.fullmatch(r"[A-Z0-9]{6,14}", key):
                self.references.add(key)


def travel_facts(message, text, domain):
    subject = message.get("subject", "")
    provider = TRAVEL_PROVIDER.get(domain)
    # Forwarded references are accepted only with an explicit provider in the forwarded evidence.
    if not provider and domain == "gmail.com" and subject.lower().startswith("fwd:") and re.search(r"@(?:email\.)?flyflair\.com\b|\bFlair Airlines\b", text, re.I):
        provider = "Flair"
    if not provider:
        return None
    if re.search(r"\bcancel(?:led|lation)\b|\brefund\b", subject, re.I):
        return {"provider": provider, "review": "Check cancellation or refund"}
    reference = destination = start = end = None
    if provider == "SNCF":
        dated_route = one(r"^([^\n>]{2,90})\s*>\s*([^\n>]{2,90})\s+on (\d{2}/\d{2}/\d{4})(?: at|$)", text)
        titled_route = one(r"Your trip .+?\s+-\s+(.+?), outbound on \w+, (\d{1,2} [A-Za-z]+ \d{4})", subject)
        reference = (one(r"Your ticket ([A-Z0-9]{6}) for your journey", subject)
                     or one(r"(?:Booking reference|Booking no\.|Reference|Order number|Dossier voyage)\s*[:#]\s*([A-Z0-9-]{6,20})\b", text)
                     or one(r"^-\s*Reference number\s+([A-Z0-9]{6})\b", text))
        if dated_route:
            destination, start = dated_route[1], parse_date(dated_route[2])
        elif titled_route:
            destination, start = titled_route[0], parse_date(titled_route[1])
    elif provider == "Flair":
        flight = one(r"Boarding Pass for [A-Z0-9]+ [A-Z]{3}-([A-Z]{3}) (\d{1,2}-[A-Z]{3}-\d{4})", subject)
        reference = (one(r"\b(?:reservation (?:code|number)|booking reference)\s*:?\s*([A-Z0-9]{6})\b", text)
                     or one(r"^Fwd:\s*([A-Z0-9]{6}):", subject))
        if flight:
            destination = AIRPORT_CITIES.get(flight[0], flight[0])
            start = parse_date(flight[1], ("%d-%b-%Y",))
    elif provider == "Alamo":
        reference = one(r"Alamo Rental Agreement\s+(\d{6,20})", subject)
        timestamps = re.findall(r"^\w{3} ([A-Za-z]+ \d{1,2}, \d{4}) \d{1,2}:\d{2} [AP]M$", text, re.M)
        days = sorted({day for value in timestamps if (day := parse_date(value))})
        airport = one(r"^([A-Z][A-Z ]{2,32}) INTL ARPT$", text, re.M)
        if airport and days:
            destination, start, end = airport.title(), days[0], days[-1]
    elif provider == "ACE":
        reference = one(r"^Reservation Number:\s*([A-Z0-9-]{5,20})$", text)
        pickup = one(r"^Pick-Up\n(\d{1,2})\n([A-Z]{3})\n[\d:APM ]+\n([^\n]{2,70})$", text)
        dropoff = one(r"^Drop-Off\n(\d{1,2})\n([A-Z]{3})\n[\d:APM ]+\n([^\n]{2,70})$", text)
        if pickup and dropoff:
            year = int(message["received_at"][:4])
            start = parse_date(f"{pickup[0]} {pickup[1]} {year}")
            end = parse_date(f"{dropoff[0]} {dropoff[1]} {year}")
            destination = pickup[2]
            if start and abs((date.fromisoformat(start) - date.fromisoformat(message["received_at"][:10])).days) > 90:
                start = None
            if not (start and end and start <= end):
                end = None
    elif provider == "Airbnb":
        reference = one(r"\bConfirmation code\s*:?\s*([A-Z0-9]{6,14})\b", text)
        sources = AirbnbReservation(message.get("html") or "").references
        if not reference and len(sources) == 1:
            reference = next(iter(sources))
        destination = one(r"(?:trip to|reservation in) ([^\n,.]{2,60})[,\.]", text)
        dates = one(r"\b\w{3}, ([A-Za-z]{3} \d{1,2})\s+\w{3}, ([A-Za-z]{3} \d{1,2})\b", text)
        if dates:
            year = int(message["received_at"][:4])
            start = parse_date(f"{dates[0]}, {year}")
            end = parse_date(f"{dates[1]}, {year}")
            if start and end and end < start:
                end = parse_date(f"{dates[1]}, {year + 1}")
            # The reminder subject corroborates the start date and year.
            if not start or parse_date(subject.split(" - ")[-1]) != start:
                start = end = None
    if reference and destination and start:
        return {"provider": provider, "reference": reference.upper(), "destination": trip_city(" ".join(destination.split())[:65]),
                "start": start, "end": end, "anchor": provider not in ("ACE", "Alamo", "CarTrawler")}
    return {"provider": provider, "review": "Check booking reference, destination, or travel dates"}


NOT_A_CHARGE = re.compile(r"\b(quote|estimate|cancel\w*|refund\w*|declined|failed|authorized|reminder|paid you|shipped|delivered|"
                          r"out for delivery|on the way|in transit|updated|amount due|appointment)\b", re.I)
CHARGED = re.compile(r"\b(receipt|paid|payment|purchase|order confirm\w*|order \d+ confirm\w*|your ride with|booking details|you got tickets|your tickets)\b", re.I)
DOLLARS = r"(?P<unit>CA|CDN|C|US)?\$[ \t]?(?P<amount>\d[\d,]*\.\d{2})(?!\d)"
# Most explicit first: what the card was charged, then what was paid, then a plain total.
CHARGE_LINES = [re.compile(pattern, re.I | re.M) for pattern in (
    r"\bCharged[ \t]+" + DOLLARS + r"(?= using\b)",
    r"^(?:Apple Pay|Google Pay|PayPal|Visa|Mastercard|American Express|Amex)\b[^\n$]*\n" + DOLLARS + "$",
    DOLLARS + r"[ \t]+paid by\b",
    r"\b(?:Amount paid|You paid|Total charged|Total charges)\*?:?\s*" + DOLLARS.replace(r"\$[", r"\$?["),
    r"(?<!sub )(?<!sub-)\b(?:Grand total|Total)[ \t]*:?\s*" + DOLLARS,
    r"^Amount:?\s*" + DOLLARS,
)]
CANADIAN = re.compile(r"\b(?:HST|GST|Canada|Ontario|Toronto|CAD)\b", re.I)


def general_receipt(message, text):
    """A purchase from any shop whose email says what was charged; None when it is not clearly one charge."""
    subject = message.get("subject", "")
    if NOT_A_CHARGE.search(subject) or not CHARGED.search(subject) or re.search(r"\bTotal Pending\b", text, re.I):
        return None
    hits = next((found for pattern in CHARGE_LINES if (found := {
        ((m["unit"] or "").upper(), m["amount"].replace(",", "")) for m in pattern.finditer(text)
        if Decimal(m["amount"].replace(",", "")) > 0})), set())
    if len({amount for _, amount in hits}) != 1:
        return None
    unit, amount = max(hits)
    domain = sender_domain(message)
    if unit:
        money_unit = "USD" if unit == "US" else "CAD"
    else:
        money_unit = currency(text) or ("CAD" if domain.endswith(".ca") or CANADIAN.search(text) else
                                       "USD" if settings.value("currency") == "USD" else None)  # shops at home print a bare "$"
    name = parseaddr(message.get("sender", message.get("from", "")))[0]
    # Billing services send for the shop, which the subject then names.
    shop = one(r"^Your receipt from (.+?)(?: #[\d-]+)?$", subject) or one(r"^Payment confirmation: .*\((.+)\)$", subject)
    host = domain.split(".")[-2] if "." in domain else domain
    merchant = shop or re.sub(r"\s+(?:Receipts?|Orders?)$", "", name).strip() or host
    # Statements may carry the legal owner named in the footer instead of the shop.
    owner = one(r"\boperated by ([^\n]{4,60}?),? inc\b", text)
    day = datetime.fromisoformat(message["received_at"].replace("Z", "+00:00")).astimezone(default_zone()).date().isoformat()
    return {"merchant": merchant, "kind": "paid_receipt", "amount": amount, "currency": money_unit, "status": "parsed",
            "payments": [{"amount": amount, "date": day, "time": "", "card": None}], "merchant_clues": [merchant, host, *([owner] if owner else [])]}


def parse_purchase_message(message):
    domain = sender_domain(message)
    plain, _, _ = select_body(message)
    # A few providers send markup inside their nominal plain-text part.
    if re.search(r"<(?:!doctype|html|table)\b", plain, re.I):
        plain = html_text(plain)
    text = normalize_text(plain)
    for part in message.get("attachments_review", []):
        if part.get("text"):
            text += "\n" + normalize_text(part["text"])
    base = parse_message(message)[0]
    base["source"]["subject"] = message.get("subject", "")
    trip = travel_facts(message, text, domain)
    if trip:
        base.update(id="record_" + digest([message["id"], "travel_booking"])[:24],
                    kind="travel_booking", merchant=trip["provider"], travel=trip, mail_purchase=True)
        if trip.get("reference"):
            base.update(reference=trip["reference"], status="parsed_booking")
        if trip["provider"] == "SNCF":
            payment = one(r"Processed on (\d{1,2} [A-Za-z]+ \d{4})", text)
            amount = one(r"Order total\s*:\s*€\s*([\d.]+\.\d{2})", text)
            if payment and amount and (day := parse_date(payment)):
                base.update(date=day, amount=amount, currency="EUR", status="parsed")
        yield base
        return

    markup = message.get("html") or ""
    photos = list(photo_candidates(markup))
    buttons = OrderButtons(markup).links
    if domain == "amazon.ca" or domain.endswith(".amazon.ca"):
        parsed = parse_message(message)
    elif domain == "esw.calvinklein.com":
        lines = [{"description": name, "quantity": int(qty), "line_amount": amount.replace(",", ""), "color": color, "size": size}
                 for name, amount, qty, color, size in CK_LINE.findall(text)]
        reference = one(r"ORDER NUMBER\s*[:#]?\s*(\d{6,20})", text)
        base.update(merchant="Calvin Klein", reference=reference, kind="order_confirmation", currency=currency(text),
                    amount=total(text), line_items=lines, status="parsed_order" if lines and reference else "needs_review")
        parsed = [base]
    elif domain in MOBILE:
        base.update(merchant=MOBILE[domain], kind="order_confirmation", amount=total(text), currency=currency(text))
        parsed = [base]
    else:
        base.update(retailer_order(domain, message, text) or {})
        parsed = [base]

    followup = bool(re.search(r"^(?:shipped|delivered|shipping|shipment|cancel|refund|track your|a shipment)\b", message.get("subject", ""), re.I))
    for label, amount in re.findall(r"^(Tax(?:es)?|Estimated GST/HST)\s*:?\s*\n(?:C\s*)?\$([\d,]+\.\d{2})(?: CAD)?$", text, re.M | re.I):
        for row in parsed:
            row["taxes"] = [{"label": label, "amount": amount.replace(",", "")}]
    for row in parsed:
        if followup and row["kind"] == "order_confirmation":
            row.update(kind="order_update")
        if url := merchant_order_url(domain, message.get("subject", ""), row.get("reference"), buttons):
            row["order_url"] = url
        row["mail_purchase"] = True
        row["source"]["subject"] = message.get("subject", "")
        lines = row.get("line_items", [])
        ck_photos = [(url, name) for url, name in photos if "calvinklein.scene7.com" in url]
        # The CK template lists product photos in receipt order and repeats names for color variants.
        # Pair by order only if every product label and the full line count corroborate the layout.
        ck_ordered = domain == "esw.calvinklein.com" and len(lines) == len(ck_photos) and all(
            len(label) >= 12 and normalized(line["description"]).startswith(label)
            for line, (_, label) in zip(lines, ck_photos)
        )
        for index, line in enumerate(lines):
            line["inventory_category"] = item_category(line["description"])
            line["photo_url"] = ck_photos[index][0] if ck_ordered else photo_for(line, photos)
            if not line["photo_url"] and len(row["line_items"]) == 1:
                product_urls = {url for url, _ in photos if any(
                    fragment in url for fragment in ("/ProductImageCompressAll200/", "%2Fgoods_img-v1%2F")
                )}
                if domain == "waterdropfilter.com":
                    product_urls = {url for url, _ in photos if "cdn.shopify.com/" in url and "logo" not in url.lower()}
                if len(product_urls) == 1:
                    line["photo_url"] = next(iter(product_urls))
            line["consumable"] = bool(CONSUMABLE.search(line["description"]))
        row["id"] = "record_" + digest([message["id"], row.get("reference"), row["kind"], "purchase-mail"])[:24]
        unread = row["kind"] in ("unsupported", "estimate_booking") or row["kind"] == "paid_receipt" and row.get("amount") is None
        if unread and not row.get("payments"):
            row.update(general_receipt(message, text) or {})
        yield row
