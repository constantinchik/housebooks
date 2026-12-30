"""Reparse archived native statements and repair only transaction descriptions.

Money, dates, balances, row count and source type must match the stored parse exactly;
any other difference stops the whole repair. Raw/source rows stay immutable, and a
description that a human already corrected is never replaced.
"""
from datetime import datetime, timezone
import hashlib
import json

from .sources import registered_source_path
from finance.statements import parse_pdf
from finance.statements.pdf import VERSION
from .storage import canonical

STABLE = ("date", "posted", "debit", "credit", "balance", "source_type", "timestamp")


def description_repairs(db, formats=None):
    plan = []
    documents = db.connection.execute(
        "SELECT d.source_id,d.format,s.* FROM statement_documents d JOIN sources s ON s.id=d.source_id "
        "WHERE d.format<>'amex-csv' ORDER BY d.source_id").fetchall()
    for document in documents:
        if formats and document["format"] not in formats:
            continue
        source = dict(document)
        content = registered_source_path(db, source).read_bytes()
        if hashlib.sha256(content).hexdigest() != source["sha256"]:
            raise ValueError(f"Archived statement bytes changed for source {source['id']}")
        flows = parse_pdf(content, document["format"]).flows
        stored = db.connection.execute(
            "SELECT row_key,transaction_id,raw_json FROM statement_rows WHERE source_id=? AND row_key LIKE 'fiat:%'",
            (source["id"],)).fetchall()
        stored = sorted(stored, key=lambda r: int(r["row_key"].split(":")[1]))
        if len(stored) != len(flows):
            raise ValueError(f"Source {source['id']}: reparsed row count differs; refusing description repair")
        for flow, row in zip(flows, stored):
            old = json.loads(row["raw_json"])
            if any(old.get(field) != getattr(flow, field) for field in STABLE):
                raise ValueError(f"Source {source['id']} {row['row_key']}: money/date/balance differs; refusing repair")
            if flow.description == old["description"]:
                continue
            current = db.connection.execute("SELECT description FROM transactions WHERE id=?", (row["transaction_id"],)).fetchone()[0]
            human = db.connection.execute(
                "SELECT 1 FROM corrections WHERE public_id=? AND field='description' AND origin='human'", (row["transaction_id"],)).fetchone()
            plan.append({"transaction_id": row["transaction_id"], "source_id": source["id"], "row_key": row["row_key"],
                         "old": current, "new": flow.description,
                         "action": "keep_human" if human or current != old["description"] else "repair"})
    return plan


def apply_description_repairs(db, plan):
    now = datetime.now(timezone.utc).isoformat()
    with db.atomic():
        for entry in plan:
            if entry["action"] != "repair":
                continue
            db.connection.execute("UPDATE transactions SET description=? WHERE id=? AND description=?",
                                  (entry["new"], entry["transaction_id"], entry["old"]))
            db.connection.execute(
                "INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,?,?,?,?,?,?)",
                (entry["transaction_id"], "description", canonical(entry["old"]), canonical(entry["new"]),
                 f"Reparsed archived source {entry['source_id']} {entry['row_key']} with {VERSION}; money/date/balance unchanged",
                 "parser_repair", now))
    return sum(entry["action"] == "repair" for entry in plan)
