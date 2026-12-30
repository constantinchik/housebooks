import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
from http.server import ThreadingHTTPServer
import urllib.error
import urllib.request

from finance.ledger import pg
from finance.server import api
from finance.sorting import names
from finance.sorting import rules as rules_store
from finance.sorting.categorize import plan_categories
from finance.ledger.database import LedgerDB
from finance.sorting.merchants import validate_rules
from finance.sorting.overrides import (
    OverrideError, automatic_value, clear, is_overridden, merchant_ids, override, preview_rule, protected_ids, rules_sha, save_rule)

ROWS = [
    ("2030-01-03", "12.34", "spending", "Food & Drink", "card", "SYNTHETIC CAFE #12 TORONTO"),
    ("2030-01-09", "8.00", "spending", "Food & Drink", "bank", "SYNTHETIC CAFE #77 OTTAWA"),
    ("2030-01-10", "40.00", "spending", None, "card", "SYNTHETIC HARDWARE"),
    ("2030-01-11", "500.00", "internal_transfer", None, "bank", "TRANSFER TO SAVINGS"),
]


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(os.path.realpath(self.directory.name))
        self.path = root / "ledger.sqlite3"
        self.rules_path = root / "known-transactions.json"
        with LedgerDB(self.path) as db:
            db.add_account("card", "SyntheticCard", "synthetic-card", "Synthetic Visa")
            db.add_account("bank", "SyntheticBank", "synthetic-bank")
            for i, (date, amount, kind, category, account, description) in enumerate(ROWS):
                db.insert("transactions", {"id": f"s{i}", "date": date, "description": description, "amount": amount,
                                           "currency": "CAD", "kind": kind, "accepted_category": category,
                                           "status": "classified" if category else "needs_review", "raw": {"i": i},
                                           "provenance": []}, account=account)
        self.rules_path.write_text(json.dumps({"about": "synthetic", "rules": [
            {"pattern": "TRANSFER TO SAVINGS", "account": "bank", "kind": "internal_transfer", "reason": "Own account"},
            {"merchant": "SYNTHETIC CAFE", "category": "Food & Drink", "reason": "Cafe"},
            {"pattern": "SYNTHETIC", "category": "Shopping", "reason": "Broad synthetic pattern"},
        ]}, indent=2))

    def tearDown(self):
        self.directory.cleanup()

    def db(self):
        return LedgerDB(self.path, create=False)


class OverrideTests(LedgerCase):
    def test_override_is_audited_protected_and_clear_restores_automatic(self):
        with self.db() as db:
            changed = override(db, ["T0001"], category="Fun", reason="Birthday")
            self.assertEqual(changed, [{"id": "T0001", "fields": ["accepted_category"]}])
            self.assertTrue(is_overridden(db, "T0001", "accepted_category"))
            self.assertEqual(automatic_value(db, "T0001", "accepted_category"), "C0002")
            self.assertIn("T0001", protected_ids(db))
            # A second override keeps the original automatic value.
            override(db, ["T0001"], category="Travel", reason="Trip")
            self.assertEqual(automatic_value(db, "T0001", "accepted_category"), "C0002")
            # categorize leaves the human value alone.
            plan = plan_categories(db, validate_rules(json.loads(self.rules_path.read_text())))
            self.assertNotIn("T0001", {c["id"] for c in plan["changes"]})
            clear(db, ["T0001"], reason="Undo")
            row = db.connection.execute("SELECT accepted_category, status FROM transactions WHERE id='T0001'").fetchone()
            self.assertEqual(tuple(row), ("C0002", "classified"))
            self.assertFalse(is_overridden(db, "T0001", "accepted_category"))
            self.assertNotIn("T0001", protected_ids(db))  # rules may decide it again
            origins = [r[0] for r in db.connection.execute("SELECT origin FROM corrections WHERE public_id='T0001' ORDER BY id")]
            self.assertEqual(origins, ["human", "human", "human_clear"])

    def test_type_override_sets_status_and_clear_restores_type(self):
        with self.db() as db:
            override(db, ["T0003"], kind="internal_transfer", category=None, reason="Moved to savings")
            row = db.connection.execute("SELECT kind, accepted_category, status FROM transactions WHERE id='T0003'").fetchone()
            self.assertEqual(tuple(row), ("internal_transfer", None, "excluded_internal_transfer"))
            clear(db, ["T0003"], reason="Undo")
            row = db.connection.execute("SELECT kind, status FROM transactions WHERE id='T0003'").fetchone()
            self.assertEqual(tuple(row), ("spending", "needs_review"))

    def test_category_only_change_skips_rows_that_are_not_spending(self):
        with self.db() as db:
            changed = override(db, ["T0003", "T0004"], category="Fun", reason="Bulk")
            self.assertEqual(changed, [{"id": "T0003", "fields": ["accepted_category"]}])
            row = db.connection.execute("SELECT kind, accepted_category FROM transactions WHERE id='T0004'").fetchone()
            self.assertEqual(tuple(row), ("internal_transfer", None))

    def test_merchant_scope_spans_accounts_and_is_atomic(self):
        with self.db() as db:
            key, ids = merchant_ids(db, "T0001")
            self.assertEqual((key, ids), ("SYNTHETIC CAFE", ["T0001", "T0002"]))
            with self.assertRaises(OverrideError):
                override(db, ids + ["T9999"], category="Fun", reason="x")
            self.assertEqual(db.connection.execute("SELECT COUNT(*) FROM corrections WHERE origin='human'").fetchone()[0], 0)

    def test_invalid_values_and_missing_reason_are_refused(self):
        with self.db() as db:
            for kwargs in ({"category": "Snacks"}, {"kind": "gift"}, {}):
                with self.assertRaises(OverrideError):
                    override(db, ["T0001"], reason="x", **kwargs)
            with self.assertRaises(OverrideError):
                override(db, ["T0001"], category="Fun", reason=" ")
            with self.assertRaises(OverrideError):
                clear(db, ["T0001"], reason="nothing to clear")

    def test_untouched_reviewed_migrated_rows_stay_protected(self):
        with self.db() as db:
            db.connection.execute("UPDATE transactions SET reviewed=1 WHERE id='T0002'")
            self.assertIn("T0002", protected_ids(db))


class NameTests(LedgerCase):
    def test_transaction_and_merchant_names_are_logged_and_removable(self):
        with self.db() as db:
            self.assertEqual(names.rename_transactions(db, ["T0001", "T0002"], "  Corner   cafe ", reason="x"), ["T0001", "T0002"])
            self.assertEqual(names.rename_transactions(db, ["T0001"], "Corner cafe", reason="x"), [])
            self.assertEqual(db.connection.execute("SELECT name FROM transaction_names WHERE transaction_id='T0001'").fetchone()[0], "Corner cafe")
            self.assertEqual(names.rename_merchant(db, "T0001", "Cafe", reason="x"), {"merchant_key": "SYNTHETIC CAFE", "changed": True})
            names.rename_transactions(db, ["T0002"], "", reason="x")
            self.assertIsNone(db.connection.execute("SELECT 1 FROM transaction_names WHERE transaction_id='T0002'").fetchone())
            names.rename_merchant(db, "T0001", None, reason="x")
            self.assertIsNone(db.connection.execute("SELECT 1 FROM merchant_names").fetchone())
            events = db.connection.execute("SELECT target, old_name, new_name FROM name_events ORDER BY id").fetchall()
            self.assertEqual([tuple(e) for e in events], [("transaction", None, "Corner cafe"), ("transaction", None, "Corner cafe"),
                                                          ("merchant", None, "Cafe"), ("transaction", "Corner cafe", None), ("merchant", "Cafe", None)])
            with self.assertRaises(OverrideError):
                names.rename_transactions(db, ["T0001"], "x" * 121, reason="x")
            with self.assertRaises(OverrideError):
                names.rename_transactions(db, ["T0001", "T9999"], "Atomic", reason="x")
            self.assertEqual(db.connection.execute("SELECT name FROM transaction_names WHERE transaction_id='T0001'").fetchone()[0], "Corner cafe")


class RuleTests(LedgerCase):
    def test_preview_lists_every_matching_rule_in_order(self):
        with self.db() as db:
            preview = preview_rule(self.rules_path, db, "T0001", kind="spending", category="Fun")
        self.assertEqual(preview["merchant_key"], "SYNTHETIC CAFE")
        self.assertEqual([(c["index"], c["replaceable"]) for c in preview["conflicts"]], [(1, True), (2, False)])
        self.assertEqual(preview["sha256"], rules_sha(self.rules_path))

    def test_replace_first_and_append_modes(self):
        with self.db() as db:
            sha = rules_sha(self.rules_path)
            with self.assertRaises(OverrideError):  # conflicts exist
                save_rule(self.rules_path, db, "T0001", kind="spending", category="Fun", reason="r", mode="append", expected_sha=sha)
            result = save_rule(self.rules_path, db, "T0001", kind="spending", category="Fun", reason="r", mode="replace", expected_sha=sha)
            rules = json.loads(self.rules_path.read_text())["rules"]
            self.assertEqual(result["index"], 1)
            self.assertEqual(rules[1], {"merchant": "SYNTHETIC CAFE #12 TORONTO", "reason": "r", "category": "C0005"})
            self.assertEqual(len(rules), 3)
            # Hardware is only matched by the broad pattern: "first" puts the new rule before it.
            result = save_rule(self.rules_path, db, "T0003", kind="spending", category="Shopping", reason="tools",
                               mode="first", expected_sha=rules_sha(self.rules_path))
            rules = json.loads(self.rules_path.read_text())
            self.assertEqual(result["index"], 2)
            self.assertEqual(rules["rules"][2]["merchant"], "SYNTHETIC HARDWARE")
            self.assertEqual(rules["about"], "synthetic")  # rest of the document kept
            validate_rules(rules)

    def test_saving_an_identical_rule_again_adds_nothing(self):
        with self.db() as db:
            before = self.rules_path.read_bytes()
            result = save_rule(self.rules_path, db, "T0001", kind="spending", category="Food & Drink", reason="again",
                               mode="first", expected_sha=rules_sha(self.rules_path))
            self.assertEqual((result["index"], result["existing"]), (1, True))
            self.assertEqual(self.rules_path.read_bytes(), before)

    def test_stale_preview_is_refused_and_nothing_written(self):
        with self.db() as db:
            before = self.rules_path.read_bytes()
            with self.assertRaises(OverrideError):
                save_rule(self.rules_path, db, "T0001", kind="spending", category="Fun", reason="r", mode="first", expected_sha="0" * 64)
            self.assertEqual(self.rules_path.read_bytes(), before)

    def test_replace_never_rewrites_a_pattern_rule(self):
        with self.db() as db:
            with self.assertRaises(OverrideError):
                save_rule(self.rules_path, db, "T0003", kind="spending", category="Fun", reason="r", mode="replace",
                          expected_sha=rules_sha(self.rules_path))


class ApiTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.token_file = Path(self.directory.name) / "token"
        self.token_file.write_text("t" * 40)
        self.original_rules = json.loads(self.rules_path.read_text())
        self.env = mock.patch.dict(os.environ, {"FINANCE_API_TOKEN_FILE": str(self.token_file),
                                                "FINANCE_DATABASE_URL": pg.resolve(self.path, create=False)})
        with self.db() as db:  # the owner's rules live in the ledger (schema 16)
            rules_store.import_file(db, "P0001", self.rules_path)
        self.env.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.env.stop()
        super().tearDown()

    def post(self, route, body, token="t" * 40):
        request = urllib.request.Request(self.url + route, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def test_requires_the_token(self):
        self.assertEqual(self.post("/transactions/override", {"id": "T0001", "category": "Fun", "reason": "x"}, token=None)[0], 401)
        self.assertEqual(self.post("/transactions/override", {"id": "T0001", "category": "Fun", "reason": "x"}, token="w" * 40)[0], 401)
        with self.db() as db:
            self.assertFalse(is_overridden(db, "T0001", "accepted_category"))

    def test_merchant_rule_flow_over_http(self):
        status, preview = self.post("/transactions/preview", {"id": "T0001", "scope": "merchant_rule", "category": "Fun"})
        self.assertEqual((status, preview["count"]), (200, 2))
        status, result = self.post("/transactions/override", {
            "id": "T0001", "scope": "merchant_rule", "category": "Fun", "reason": "Cafe is fun", "actor": "owner",
            "rule": {"mode": "replace", "sha256": preview["rule"]["sha256"]}})
        self.assertEqual(status, 200, result)
        self.assertEqual(result["count"], 2)
        with self.db() as db:
            reasons = {r[0] for r in db.connection.execute("SELECT reason FROM corrections WHERE origin='human'")}
        self.assertEqual(reasons, {"Cafe is fun (web: owner)"})
        with self.db() as db:
            stored = rules_store.DbRules(db, "P0001").document()["rules"]
        self.assertEqual(sum(1 for r in stored if r.get("reason", "").startswith("Cafe is fun")), 1)
        self.assertEqual(json.loads(self.rules_path.read_text()), self.original_rules)  # the old file is no longer written
        status, rules = self.post("/rules/remove", {"index": len(stored) - 1, "sha256": "stale"})
        self.assertEqual(status, 422)
        with self.db() as db:
            sha = rules_store.DbRules(db, "P0001").sha()
        status, removed = self.post("/rules/remove", {"index": 0, "sha256": sha})
        self.assertEqual(status, 200, removed)
        status, cleared = self.post("/transactions/clear", {"id": "T0002", "reason": "Undo"})
        self.assertEqual((status, cleared["cleared"][0]["fields"]), (200, ["accepted_category"]))

    def test_errors_are_422_and_bad_bodies_400(self):
        self.assertEqual(self.post("/transactions/override", {"id": "T0001", "category": "Snacks", "reason": "x"})[0], 422)
        self.assertEqual(self.post("/transactions/override", {"id": "T0001", "category": "Fun"})[0], 422)
        request = urllib.request.Request(self.url + "/transactions/override", data=b"[1]", method="POST",
                                         headers={"Authorization": "Bearer " + "t" * 40})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request)
        self.assertEqual(caught.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
