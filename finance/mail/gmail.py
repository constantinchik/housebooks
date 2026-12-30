"""Explicit metadata-first Gmail reads with private resumable checkpoints.

Only GET list/get endpoints exist. Helper credentials are loaded only for --live.
"""
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from .screen import metadata_rows
from finance.ledger.storage import digest, read_json, write_json


def same_screen_metadata(left, right):
    def timestamp(value):
        if isinstance(value, int) or isinstance(value, str) and value.isdigit():
            return int(value) / 1000
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    return (left["sender"] == right["sender"] and left["subject"] == right["subject"]
            and timestamp(left["received_at"]) == timestamp(right["received_at"]))

EXCLUDED_LABELS = frozenset(("SENT", "DRAFT", "SPAM", "TRASH"))


def retryable_http(error):
    if error.code in (408, 429, 500, 502, 503, 504):
        return True
    if error.code != 403:
        return False
    try:
        # Inspect machine-readable reasons only; never print response content.
        payload = json.loads(error.read(65536))
        reasons = {entry.get("reason") for entry in payload.get("error", {}).get("errors", [])}
        return bool(reasons & {"rateLimitExceeded", "userRateLimitExceeded", "backendError"})
    except (ValueError, AttributeError, TypeError):
        return False


class GmailReader:
    def __init__(self, token=None, transport=None, *, credentials=None, retries=3, sleep=time.sleep):
        if not 0 <= retries <= 5:
            raise ValueError("retries must be 0..5")
        self.token, self.credentials = token, credentials
        self.transport = transport or self._get
        self.retries, self.sleep = retries, sleep

    def _get(self, path, parameters):
        url = "https://gmail.googleapis.com/gmail/v1/users/me/" + path + "?" + urlencode(parameters, doseq=True)
        headers = {}
        if self.credentials is not None:
            from google.auth.transport.requests import Request as AuthRequest
            self.credentials.before_request(AuthRequest(), "GET", url, headers)
        elif self.token:
            headers["Authorization"] = "Bearer " + self.token
        else:
            raise RuntimeError("Google credentials required")
        with urlopen(Request(url, headers=headers, method="GET"), timeout=30) as response:
            return json.load(response)

    def get(self, path, parameters):
        for attempt in range(self.retries + 1):
            try:
                return self.transport(path, parameters)
            except HTTPError as error:
                retryable = retryable_http(error)
                error.close()
                if not retryable or attempt == self.retries:
                    raise RuntimeError(f"Gmail HTTP {error.code}; response omitted; checkpoint retained") from None
            except (URLError, TimeoutError):
                if attempt == self.retries:
                    raise RuntimeError("Gmail transport failed; checkpoint retained; details omitted") from None
            except Exception:
                raise RuntimeError("Gmail request failed; details omitted; checkpoint retained") from None
            self.sleep(min(32, 2 ** attempt) + random.random() / 4)

    def metadata_window(self, start, end, *, max_messages=10000, checkpoint=None, workers=1):
        if max_messages < 1:
            raise ValueError("max_messages must be positive")
        if start >= end or start.tzinfo is None or end.tzinfo is None:
            raise ValueError("A valid timezone-aware Gmail window is required")
        query = (f"after:{int(start.timestamp()) - 1} before:{int(end.timestamp())} "
                 "-in:sent -in:drafts -in:spam -in:trash")
        scope = {"stage": "metadata", "query": query}
        state = checkpoint_state(checkpoint, scope, {"ids": [], "next_page": None, "seen_pages": [], "list_complete": False, "messages": {}})
        if len(state["ids"]) > max_messages:
            raise ValueError("Checkpoint exceeds message cap")
        while not state["list_complete"]:
            parameters = {"q": query, "maxResults": 100, "includeSpamTrash": "false"}
            if state["next_page"]:
                parameters["pageToken"] = state["next_page"]
            page = self.get("messages", parameters)
            identifiers = list(dict.fromkeys(state["ids"] + [entry["id"] for entry in page.get("messages", [])]))
            if len(identifiers) > max_messages:
                raise ValueError("Message cap exceeded; checkpoint retained")
            next_page = page.get("nextPageToken")
            if next_page and next_page in state["seen_pages"]:
                raise ValueError("Repeated Gmail page token")
            state.update(ids=identifiers, next_page=next_page, list_complete=not next_page)
            if next_page:
                state["seen_pages"].append(next_page)
            save_checkpoint(checkpoint, state)
        def load(identifier):
            raw = self.get("messages/" + quote(identifier, safe=""), {"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
            received = datetime.fromtimestamp(int(raw["internalDate"]) / 1000, timezone.utc)
            return decode_metadata(raw) if start <= received < end and not excluded(raw) else None

        missing = [identifier for identifier in state["ids"] if identifier not in state["messages"]]
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for identifier, message in zip(missing, pool.map(load, missing)):
                state["messages"][identifier] = message
                save_checkpoint(checkpoint, state)
        return [row for row in state["messages"].values() if row is not None]

    def selected_bodies(self, metadata, decisions, *, checkpoint=None, include_review=False, max_messages=10000):
        """Read only exact screened IDs; bind checkpoint to saved metadata and decision bytes."""
        states = metadata_rows(metadata)
        rows = metadata.get("messages", metadata) if isinstance(metadata, dict) else metadata
        if isinstance(rows, dict):
            rows = [dict(value, id=key) for key, value in rows.items()]
        by_id = {row["id"]: row for row in rows}
        if decisions.get("stage") != "title_only" or not isinstance(decisions.get("decisions"), dict):
            raise ValueError("Saved title_only decisions are required before body reads")
        selected = []
        for identifier, decision in decisions["decisions"].items():
            if identifier not in states or decision.get("id") != identifier or decision.get("metadata_hash") != digest(states[identifier]):
                raise ValueError("Title decisions do not match saved metadata")
            if decision.get("route") == "read_body" or include_review and decision.get("route") == "review":
                if not EXCLUDED_LABELS.intersection(by_id[identifier].get("labels", [])):
                    selected.append(identifier)
        if len(selected) > max_messages:
            raise ValueError("Selected bodies exceed message cap")
        scope = {"stage": "bodies", "metadata_hash": digest(metadata), "decisions_hash": digest(decisions), "include_review": include_review}
        state = checkpoint_state(checkpoint, scope, {"messages": {}})
        for identifier in selected:
            if identifier in state["messages"]:
                continue
            path = "messages/" + quote(identifier, safe="")
            # Labels may have changed since saved screening; exclude before full-body GET.
            current = self.get(path, {"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
            if excluded(current):
                state["messages"][identifier] = None
            elif not same_screen_metadata(metadata_rows([decode_metadata(current)])[identifier], states[identifier]):
                raise ValueError("Message metadata changed after title screening; re-screen before body reads")
            else:
                raw = self.get(path, {"format": "full"})
                if not same_screen_metadata(metadata_rows([decode_metadata(raw)])[identifier], states[identifier]):
                    raise ValueError("Message metadata changed during body read; re-screen")
                state["messages"][identifier] = None if excluded(raw) else decode_message(raw)
            save_checkpoint(checkpoint, state)
        return [state["messages"][identifier] for identifier in selected if state["messages"].get(identifier) is not None]


def checkpoint_state(path, scope, initial):
    state = read_json(path) if path and Path(path).exists() else {"schema_version": 1, "scope": scope, **initial}
    if state.get("scope") != scope:
        raise ValueError("Checkpoint scope changed; use a different checkpoint/output directory")
    return state


def save_checkpoint(path, state):
    if path:
        write_json(path, state)


def excluded(raw):
    return bool(EXCLUDED_LABELS.intersection(raw.get("labelIds", [])))


def decode_metadata(raw):
    headers = {h["name"].lower(): h["value"] for h in raw.get("payload", {}).get("headers", [])}
    return {"id": raw["id"], "from": headers.get("from", ""), "subject": headers.get("subject", ""),
            "internal_ms": int(raw["internalDate"]), "date_header": headers.get("date", ""), "labels": raw.get("labelIds", [])}


def decode_message(raw):
    metadata = decode_metadata(raw)
    bodies = {"text/plain": [], "text/html": []}
    attachments = []

    def walk(part):
        mime, body = part.get("mimeType"), part.get("body", {})
        if part.get("filename") or body.get("attachmentId"):
            attachments.append({"filename": part.get("filename") or "", "attachment_id": body.get("attachmentId"),
                                "mime_type": mime, "size": body.get("size")})
        elif mime in bodies and body.get("data"):
            encoded = body["data"]
            bodies[mime].append(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8", errors="replace"))
        for child in part.get("parts", []):
            walk(child)
    walk(raw.get("payload", {}))
    return {**metadata, "sender": metadata["from"],
            "received_at": datetime.fromtimestamp(metadata["internal_ms"] / 1000, timezone.utc).isoformat(),
            "text": "\n".join(bodies["text/plain"]), "html": "\n".join(bodies["text/html"]), "attachments_review": attachments}
