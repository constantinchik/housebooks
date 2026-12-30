"""Build a synthetic ledger with the real LedgerDB (no private data)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from finance.ledger.database import LedgerDB  # noqa: E402

ROWS = [
    # date, amount, currency, kind, category, account
    ("2030-01-03", "12.34", "CAD", "spending", "Food & Drink", "card"),
    ("2030-01-04", "-2.00", "CAD", "spending", "Food & Drink", "card"),          # refund stays negative
    ("2030-01-05", "2450.00", "CAD", "spending", "Housing & Utilities", "bank"),
    ("2030-01-06", "7.89", "CAD", "spending", None, "card"),                       # uncategorized
    ("2030-01-07", "16.95", "CAD", "spending", "Fees & Interest", "bank"),
    ("2030-01-08", "60.00", "CAD", "spending", "Cash", "bank"),
    ("2030-01-09", "-900.00", "CAD", "card_settlement", None, "card"),
    ("2030-01-10", "500.00", "CAD", "internal_transfer", None, "bank"),
    ("2030-01-11", "-5227.46", "CAD", "income", None, "bank"),
    ("2030-01-12", "25.00", "CAD", "asset_acquisition", None, "bank"),
    ("2030-01-15", "9.99", "USD", "spending", "Subscription", "card"),
    ("2029-12-20", "40.00", "CAD", "spending", "Partner Reimbursements", "bank"),
    ("2029-12-21", "-15.00", "CAD", "spending", "Partner Reimbursements", "bank"),
    ("2029-12-22", "3.50", "CAD", "spending", "Transportation", "card"),
    ("2029-11-30", "-1.11", "CAD", "spending", None, "card"),                      # negative-only month
]


def main(path):
    with LedgerDB(path) as db:
        db.add_account("card", "SyntheticCard", "synthetic-card", "Synthetic Visa")
        db.add_account("bank", "SyntheticBank", "synthetic-bank")
        for i, (date, amount, currency, kind, category, account) in enumerate(ROWS):
            db.insert("transactions", {
                "id": f"synthetic-{i}", "date": date, "description": f"SYNTHETIC   MERCHANT {i}",
                "amount": amount, "currency": currency, "kind": kind, "accepted_category": category,
                "status": "classified" if category else "needs_review", "raw": {"i": i}, "provenance": [],
            }, account=account)


if __name__ == "__main__":
    main(sys.argv[1])
    from finance.ledger.pg import test_database_name  # noqa: E402
    print(test_database_name(sys.argv[1]))  # the test database this ledger lives in
