"""Collect purchase and travel evidence from Gmail (read-only) into a private, resumable batch."""
from datetime import timedelta
from email.utils import parseaddr
from urllib.parse import quote
import base64
import re
import time

from .gmail import GmailReader
from finance.services.jev import JevClient
from .screen import screen
from finance.ledger.storage import private_directory, prompt, read_json, write_json

CANDIDATE_TYPES = {"paid_receipt", "estimate_booking", "order_confirmation", "order_update", "revision"}
TRAVEL_SUBJECT = re.compile(r"boarding pass|carte d.embarquement|\byour ticket\b|(?:your|votre) (?:trip|itinerary|reservation|voyage)|rental agreement|travel reminder|booking confirm", re.I)
PDF_SENDERS = {"sncf", "connect.sncf", "monbillet.sncf", "send.flyflair.com", "alamo.com", "goalamo.com"}
MAX_PDF_BYTES = 3_000_000


def should_read(message, decision):
    kind = decision["answers"].get("financial_record", {}).get("choice")
    return (decision["route"] == "read_body" and kind in CANDIDATE_TYPES
            or decision["route"] != "skip" and bool(TRAVEL_SUBJECT.search(message["subject"])))


def add_pdf_evidence(reader, message):
    domain = parseaddr(message["sender"])[1].rpartition("@")[2].lower()
    if domain not in PDF_SENDERS:
        return
    try:
        import pymupdf
    except ImportError:
        return
    for part in message["attachments_review"][:4]:
        attachment = part.get("attachment_id")
        if (not attachment or not (part.get("filename") or "").lower().endswith(".pdf")
                or part.get("size") is None or part["size"] > MAX_PDF_BYTES):
            continue
        raw = reader.get("messages/" + quote(message["id"], safe="") + "/attachments/" + quote(attachment, safe=""), {})
        if raw.get("size", MAX_PDF_BYTES + 1) > MAX_PDF_BYTES:
            continue
        encoded = raw.get("data", "")
        data = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF-"):
            continue
        try:
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if not document.needs_pass and document.page_count <= 12:
                    part["text"] = "\n".join(page.get_text() for page in document)[:80000]
                    part["mime_type"] = "application/pdf"
        except (RuntimeError, ValueError):
            continue


def collect(credentials, workspace, start, end, *, jev=None):
    """Screen one window of titles, then fetch only the bodies that look like purchases or travel. Resumable."""
    reader = GmailReader(credentials=credentials, retries=5)
    directory = private_directory(workspace / f"{int(start.timestamp())}-{int(end.timestamp())}")
    batch = directory / "messages.json"
    if batch.exists():
        return batch, read_json(directory / "counts.json")
    title_path = directory / "titles.json"
    if title_path.exists():
        metadata = read_json(title_path)
    else:
        metadata = {"messages": reader.metadata_window(start, end, workers=3, checkpoint=directory / "headers.json")}
        write_json(title_path, metadata)
    title_decisions = screen(metadata, prompt("email_screen"), client=jev or JevClient(workspace / "jev-cache"), workers=8)
    counts = {"titles": len(metadata["messages"]), "bodies": 0}
    title_decisions["decisions"] = {
        row["id"]: dict(title_decisions["decisions"][row["id"]], route="read_body")
        for row in metadata["messages"] if should_read(row, title_decisions["decisions"][row["id"]])
    }
    messages = reader.selected_bodies(metadata, title_decisions, checkpoint=directory / "bodies.json")
    for message in messages:
        add_pdf_evidence(reader, message)
    counts["bodies"] = len(messages)
    write_json(directory / "counts.json", counts)
    write_json(batch, {"schema_version": 1, "messages": messages})
    return batch, counts


def collect_retrying(credentials, workspace, start, end, *, jev=None, sleep=time.sleep):
    for attempt in range(3):
        try:
            return collect(credentials, workspace, start, end, jev=jev)
        except RuntimeError as error:
            # Gmail occasionally returns a transient 403 during a large list/read run.
            # Resume the same private checkpoint; persistent permission errors still fail the job.
            if "Gmail HTTP 403" not in str(error) or attempt == 2:
                raise
            sleep(3 * (attempt + 1))


def windows(start, end):
    """At most a week each and never across a month, since a batch is archived under one month."""
    while start < end:
        month_end = (start.replace(day=28, hour=0, minute=0, second=0, microsecond=0) + timedelta(days=4)).replace(day=1)
        boundary = min(end, start + timedelta(days=7), month_end)
        yield start, boundary
        start = boundary
