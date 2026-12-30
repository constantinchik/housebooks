"""Fill a test ledger with realistic rows from the CSV and message fixtures, so its guarantees are checked on them."""
from finance.ledger.workflows import propose_links, receipt, statement_rows
from finance.ledger.sources import register_source
from finance.ledger.storage import read_json
from finance.sorting.transactions import aggregate


def sorted_rows(rows, answers=None):
    """A ledger document whose spending has the category in `answers` ({row id: category}), else waits for review."""
    for row in rows:
        category = (answers or {}).get(row["id"]) if row["kind"] == "spending" else None
        row.update(accepted_category=category,
                   status="excluded_settlement" if row["kind"] != "spending" else "classified" if category else "needs_review")
    return {"schema_version": 1, "transactions": rows, "monthly": aggregate(rows)}


def add_statement(db, path, *, account, period):
    source = register_source(db, path, account=account, period=period)
    source, rows = statement_rows(db, source["id"], account)
    with db.atomic():
        for row in sorted_rows(rows)["transactions"]:
            identifier = db.insert("transactions", row, account=account)
            p = row["provenance"][0]
            db.connection.execute("INSERT INTO transaction_sources VALUES(?,?,?,?,?)", (identifier, source["id"], p["row"], p["row_hash"], p["occurrence"]))
        propose_links(db)
        receipt(db, "statement:" + str(source["id"]), source, account, "statement", {"rows": len(rows)})
    return len(rows)


def fixture_answers(path):
    return {key: value["answers"]["category"]["choice"] for key, value in read_json(path).items()
            if value["answers"]["category"]["choice"] != "needs_review"}


def month(reader, text, timezone="America/Toronto", **options):
    """One calendar month of mail headers."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    start = datetime.strptime(text, "%Y-%m").replace(tzinfo=ZoneInfo(timezone))
    return reader.metadata_window(start, start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1), **options)
