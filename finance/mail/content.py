"""Select saved body representations and supplied attachment text; never open paths/downloads."""
from html.parser import HTMLParser
import re
from finance.ledger.storage import digest


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if tag in ("br", "p", "div", "tr", "li", "td", "th"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        if tag in ("p", "div", "tr", "li", "td", "th"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def html_text(value):
    parser = PlainText()
    parser.feed(value)
    return "".join(parser.parts)


def uninformative(text):
    if not text.strip():
        return True
    # A short body with actual structured receipt fields is not a placeholder.
    if re.search(r"\b(?:total|amount paid|order\s*#|receipt\s*#|quantity)\b", text, re.I):
        return False
    return len(text.strip()) < 300 and bool(re.search(
        r"(?:view|read|display|requires?|supports?).{0,50}(?:html|browser)|"
        r"(?:receipt|invoice|statement).{0,50}attach|attach.{0,50}(?:receipt|invoice|statement)|"
        r"(?:html|plain.text).{0,50}(?:message|version|client|available)|(?:see|view).{0,20}attach", text, re.I | re.S))


def select_body(value):
    plain, html = value.get("text", ""), value.get("html", "")
    if not isinstance(plain, str) or not isinstance(html, str):
        raise ValueError("Saved text/html content must be Unicode strings")
    rendered = html_text(html) if html else ""
    html_financial = bool(re.search(r"\b(?:total|amount paid|order\s*#|receipt\s*#|quantity)\b", rendered, re.I))
    plain_financial = bool(re.search(r"\b(?:total|amount paid|order\s*#|receipt\s*#|quantity)\b", plain, re.I))
    short_stub = len(plain.strip()) < 160 and not plain_financial and html_financial
    if rendered.strip() and (not plain.strip() or uninformative(plain) or short_stub):
        return rendered, "html", "substantive_html_over_plain_stub" if plain.strip() else "html_only"
    return plain, "text", "plain_body" if plain.strip() else "empty_body"


def attachment_entries(message):
    """Allow enrichment of Gmail attachment-review metadata with inline extracted content."""
    entries = {}
    for name in ("attachments", "attachments_review"):
        values = message.get(name, [])
        if not isinstance(values, list):
            raise ValueError("attachments/attachments_review must be lists")
        for entry in values:
            if not isinstance(entry, dict):
                raise ValueError("Attachment entry must be an object")
            entry = dict(entry)
            for field in ("text", "html", "filename", "mime_type", "mimeType"):
                if entry.get(field) is None and field in entry:
                    entry[field] = ""
            for field in ("text", "html", "filename", "mime_type", "mimeType"):
                if field in entry and not isinstance(entry[field], str):
                    raise ValueError("Attachment content/name/MIME fields must be strings")
            if "provenance" in entry and not isinstance(entry["provenance"], dict):
                raise ValueError("Attachment provenance must be an object")
            identifier = entry.get("attachment_id") or entry.get("filename")
            if not identifier:
                if entry.get("text") or entry.get("html"):
                    raise ValueError("Supplied attachment content needs attachment_id or filename")
                continue
            if not isinstance(identifier, str):
                raise ValueError("Attachment identity must be a string")
            key = ("id:" if entry.get("attachment_id") else "filename:") + identifier
            prior = entries.get(key, {})
            for field in ("text", "html"):
                if prior.get(field) and entry.get(field) and prior[field] != entry[field]:
                    raise ValueError("Conflicting supplied attachment content for one identity")
            merged = {**prior, **entry}
            for field in ("text", "html", "filename", "mime_type", "mimeType"):
                merged[field] = entry.get(field) or prior.get(field, "")
            entries[key] = merged
    return entries


def evidence_parts(message):
    body, representation, reason = select_body(message)
    parts = []
    descriptors = []
    for key, entry in attachment_entries(message).items():
        value = dict(entry)
        mime = entry.get("mime_type", entry.get("mimeType", ""))
        if mime == "text/html" and not value.get("html") and re.search(r"<(?:html|body|table|p|div)\b", value.get("text", ""), re.I):
            value["html"], value["text"] = value["text"], ""
        text, selected, selection = select_body(value)
        descriptor = {field: entry[field] for field in ("attachment_id", "filename", "source_sha256", "provenance", "size") if field in entry}
        descriptor.update(key=key, mime_type=mime, text_supplied=bool(text.strip()))
        descriptors.append(descriptor)
        if not text.strip():
            continue
        content_hash = digest({"text": entry.get("text", ""), "html": entry.get("html", "")})
        parts.append({"kind": "attachment", "key": key, "text": text, "raw_html": value.get("html", ""),
                      "content_sha256": content_hash, "representation": selected, "selection": selection,
                      "provenance": descriptor})
    if body.strip() and not (parts and uninformative(body)) or not parts:
        parts.insert(0, {"kind": "body", "key": "body", "text": body, "raw_html": message.get("html", ""),
                         "content_sha256": digest({"text": message.get("text", ""), "html": message.get("html", "")}),
                         "representation": representation, "selection": reason, "provenance": {}})
    return parts, descriptors


def text_body(message):
    """Full saved evidence for body confirmation, including supplied attachments."""
    parts, _ = evidence_parts(message)
    return "\n\n".join(("[Supplied attachment: " + part["provenance"].get("filename", part["key"]) + "]\n" if part["kind"] == "attachment" else "") + part["text"] for part in parts)
