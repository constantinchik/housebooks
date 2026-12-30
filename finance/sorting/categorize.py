"""Categorize existing ledger rows: known rules, then one decision per merchant, then Jev.

Order of precedence for a row without a human decision:
1. Known rule (transaction type and/or budget category) from the private rules file.
2. Same merchant key as rows that already carry exactly one category.
3. A refund inherits the category of its matching earlier purchase.
4. Jev, called once per merchant key and applied to every row with that key.
Anything else stays needs_review. Human corrections and reviewed migrated categories
are never replaced; raw source rows are never edited.
"""
from collections import defaultdict
from datetime import date, datetime, timezone
import re

from finance.services.jev import evaluate_many
from .merchants import match_rule, merchant_key, public_rule
from finance.ledger.storage import canonical

REFUND_WINDOW_DAYS = 45
# Person-to-person payments carry names and no merchant meaning; they go to human review, never to Jev.
PERSONAL = re.compile(r"e-?transfer", re.I)


def status_for(kind, category):
    if kind == "spending":
        return "classified" if category else "needs_review"
    return "excluded_" + kind


def protected_ids(db):
    """Human overrides (latest human decision is not a clear) and untouched reviewed migrated categories."""
    from .overrides import protected_ids as current
    return current(db)


def plan_categories(db, rules, *, questions=None, client=None, responses=None, threshold=0.85, workers=2, accounts=None):
    """accounts: limit the plan to these accounts (a person's own rows with their own rules)."""
    rows, categories = db.rows("transactions"), db.categories
    rules = [{**rule, "category": categories.resolve(rule["category"])} for rule in rules]
    if accounts is not None:
        rows = [r for r in rows if r["account_id"] in set(accounts)]
    minor = dict(db.connection.execute("SELECT id,amount_minor FROM transactions").fetchall())
    protected = protected_ids(db)
    state = {r["id"]: {"kind": r["kind"], "category": r.get("accepted_category") or None, "source": None, "reason": None}
             for r in rows}
    by_id = {r["id"]: r for r in rows}

    # 1. Known transaction types and merchants.
    for row in rows:
        if row["id"] in protected:
            continue
        rule = match_rule(rules, row["description"], row["account_id"])
        if rule:
            state[row["id"]].update(kind=rule["kind"], category=rule["category"] if rule["kind"] == "spending" else None,
                                    source="rule", reason=rule["reason"], rule=public_rule(rule))

    def open_rows():
        return [r for r in rows if r["id"] not in protected and state[r["id"]]["kind"] == "spending"
                and not state[r["id"]]["category"]]

    # 2. One decision per merchant: unanimous known category for the same key.
    known = defaultdict(set)
    for row in rows:
        decided = state[row["id"]]
        if decided["kind"] == "spending" and decided["category"]:
            known[merchant_key(row["description"])].add(decided["category"])
    for row in open_rows():
        seen = known.get(merchant_key(row["description"]), set())
        if len(seen) == 1:
            state[row["id"]].update(category=next(iter(seen)), source="merchant_key",
                                    reason="Same merchant key as categorized rows: " + merchant_key(row["description"]))

    # 3. Refunds follow their purchase (same account, exact opposite amount, purchase first).
    #    A purchase that a rule moved out of spending (e.g. refunded test charges) takes its refund along.
    def refund_pass():
        for row in open_rows():
            if minor[row["id"]] >= 0:
                continue
            refund_day = date.fromisoformat(row["date"])
            matches = [o for o in rows if o["account_id"] == row["account_id"] and minor[o["id"]] == -minor[row["id"]]
                       and o["kind"] == "spending" and (state[o["id"]]["kind"] != "spending" or state[o["id"]]["category"])
                       and 0 <= (refund_day - date.fromisoformat(o["date"])).days <= REFUND_WINDOW_DAYS]
            decisions = {(state[o["id"]]["kind"], state[o["id"]]["category"]) for o in matches}
            if len(decisions) == 1:
                kind, category = decisions.pop()
                state[row["id"]].update(kind=kind, category=category, source="refund_match",
                                        reason="Refund of purchase " + min(matches, key=lambda o: o["date"])["id"])
    refund_pass()

    # 4. Jev once per merchant key (representative = largest purchase in the group).
    jev = {}
    if questions is not None and (client is not None or responses is not None):
        groups = defaultdict(list)
        for row in open_rows():
            if not PERSONAL.search(row["description"]):
                groups[merchant_key(row["description"])].append(row)
        representatives = {key: max(group, key=lambda r: (abs(minor[r["id"]]), r["id"])) for key, group in groups.items()}
        states = {key: {"merchant": key, "description": " ".join(rep["description"].split()),
                        "amount": rep["amount"], "currency": rep["currency"]} for key, rep in representatives.items()}
        if responses is not None:
            responses = {key: value for key, value in responses.items() if key in states}
            states = {key: value for key, value in states.items() if key in responses}
        evaluations = evaluate_many(states, questions, client=client, responses=responses, workers=workers)
        for key, evaluation in evaluations.items():
            answer = evaluation.answers.get("category")
            jev[key] = {"answer": answer, "receipt": evaluation.receipt, "rows": [r["id"] for r in groups[key]]}
            chosen = categories.from_jev(answer, threshold)
            if chosen:
                for row in groups[key]:
                    state[row["id"]].update(category=chosen, source="jev",
                                            reason=f"Jev once per merchant key {key!r} (confidence {answer['confidence']:.2f})")
        refund_pass()

    changes = []
    for row in rows:
        new = state[row["id"]]
        old_category = row.get("accepted_category") or None
        if (new["kind"], new["category"]) != (row["kind"], old_category):
            changes.append({"id": row["id"], "account_id": row["account_id"], "description": row["description"],
                            "amount": row["amount"], "from": {"kind": row["kind"], "category": old_category},
                            "to": {"kind": new["kind"], "category": new["category"]},
                            "source": new["source"], "reason": new["reason"], "rule": new.get("rule")})
    remaining = defaultdict(lambda: {"rows": 0, "total_minor": 0, "examples": set()})
    for row in rows:
        decided = state[row["id"]]
        if decided["kind"] == "spending" and not decided["category"]:
            group = remaining[merchant_key(row["description"])]
            group["rows"] += 1
            group["total_minor"] += minor[row["id"]]
            if len(group["examples"]) < 3:
                group["examples"].add(" ".join(row["description"].split()))
    unknown = sorted(({"merchant": key, "rows": g["rows"], "total": f"{g['total_minor'] / 100:.2f}", "examples": sorted(g["examples"])}
                      for key, g in remaining.items()), key=lambda g: (-g["rows"], g["merchant"]))
    return {"changes": changes, "unknown": unknown, "jev": jev, "by_id": by_id}


def apply_categories(db, plan):
    now = datetime.now(timezone.utc).isoformat()
    with db.atomic():
        for change in plan["changes"]:
            kind, category = change["to"]["kind"], db.categories.resolve(change["to"]["category"])
            current = db.connection.execute("SELECT kind,accepted_category FROM transactions WHERE id=?", (change["id"],)).fetchone()
            if (current["kind"], current["accepted_category"] or None) != (change["from"]["kind"], change["from"]["category"]):
                raise ValueError("Ledger changed since the categorization plan; re-run the plan")
            db.connection.execute("UPDATE transactions SET kind=?,accepted_category=?,status=? WHERE id=?",
                                  (kind, category, status_for(kind, category), change["id"]))
            db.connection.execute(
                "INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES(?,?,?,?,?,?,?)",
                (change["id"], "category_decision", canonical(change["from"]), canonical(change["to"]),
                 change["reason"], change["source"], now))
        db.monthly()  # Reject aggregation overflow before commit.
    return len(plan["changes"])
