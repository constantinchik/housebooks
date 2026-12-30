"""Title screening never authorizes marking read."""
from finance.services.jev import evaluate_many
from finance.ledger.storage import digest


def metadata_rows(data):
    rows = data.get("messages", data) if isinstance(data, dict) else data
    if isinstance(rows, dict):
        rows = [dict(value, id=key) for key, value in rows.items()]
    if not isinstance(rows, list):
        raise ValueError("metadata must be a list, messages list, or ID-keyed object")
    result = {}
    for row in rows:
        identifier = row["id"]
        if not isinstance(identifier, str) or not identifier or identifier in result:
            raise ValueError("Message IDs must be nonempty and unique")
        received = row.get("received_at", row.get("internal_ms", row.get("internalDate")))
        sender = row.get("sender", row.get("from"))
        if sender is None or received is None or "subject" not in row:
            raise ValueError("Each message needs sender/from, subject, received_at/internal_ms/internalDate")
        if not isinstance(sender, str) or not isinstance(row["subject"], str) or not isinstance(received, (str, int)) or isinstance(received, bool):
            raise ValueError("Metadata sender/subject must be strings and timestamp a string or integer")
        result[identifier] = {"id": identifier, "sender": sender, "subject": row["subject"], "received_at": received}
    return result


def screen(data, questions, **evaluation_options):
    states = metadata_rows(data)
    title_states = {identifier: {key: state[key] for key in ("id", "sender", "subject")}
                    for identifier, state in states.items()}
    evaluations = evaluate_many(title_states, questions, **evaluation_options)
    decisions = {}
    for identifier, result in evaluations.items():
        answers = result.answers
        route = "review"
        financial = answers.get("financial_evidence", {}).get("noul")
        if financial is not None:
            # Finance routing never depends on personal attention or bulk marketing.
            if financial >= 0.8:
                route = "read_body"
            elif financial <= 0.2:
                route = "skip"
            # Intermediate financial probability needs title review; type is descriptive only.
        # Old frozen question snapshots still validate; missing Noul remains review.
        decisions[identifier] = {"id": identifier, "metadata_hash": digest(states[identifier]),
                               "route": route, "routing_basis": "financial_evidence" if financial is not None else "financial_evidence_unavailable",
                               "attention_review": not answers or answers.get("attention", {}).get("noul", 1) > 0.1, "answers": answers, "receipt": result.receipt}
    return {"schema_version": 1, "stage": "title_only", "decisions": decisions}
