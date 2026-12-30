"""Merchant keys, known rules, one-decision-per-merchant categorization, description repair and receipt linking."""
import json
from pathlib import Path
import tempfile
import unittest

from finance.sorting.categorize import apply_categories, plan_categories
from finance.ledger.database import LedgerDB
from finance.mail.linking import link_records
from finance.sorting.merchants import match_rule, merchant_key, validate_rules
from finance.ledger.repair import apply_description_repairs, description_repairs
from finance.statements.batch import apply_batch, plan_batch, policy
from finance.statements.model import Flow
from finance.ledger.storage import prompt
from statement_fixtures import bank, pdf
from test_finance import response

ROOT = Path(__file__).resolve().parents[1]


class MerchantKeys(unittest.TestCase):
    def test_statement_noise_collapses_to_one_merchant(self):
        cases = {
            "SKIPTHEDISHES": ["SKIPTHEDISHES           WINNIPEG", "SKIPTHEDISHES           WINNIPEG (BROAD"],
            "JIMMY THE GREEK": ["JIMMY THE GREEK #12 003 TORONTO", "JIMMY THE GREEK #12"],
            "LISBON": ["LISBON 247", "LISBON 247 TORONTO ON Restaurants"],
            "AMZN MKTP": ["AMZN MKTP CA*AA0A000A0  866-216-1072", "AMZN MKTP CA*000AA0A00  866-216-1072"],
            "PRESTO FARE": ["PRESTO FARE/AB1CDEFGHJ  TORONTO", "PRESTO FARE/KL2MNPQRST  TORONTO"],
            "E-TRANSFER SENT SYNTHETIC LANDLORD": ["e-Transfer sent Synthetic Landlord ABC12X", "e-Transfer sent Synthetic Landlord XYZQRS"],
            "ALIEXPRESS": ["VISA DEBIT RETAIL PURCHASE aliexpress 000000000000", "aliexpress"],
        }
        for key, descriptions in cases.items():
            for description in descriptions:
                self.assertEqual(merchant_key(description), key, description)
        self.assertNotEqual(merchant_key("UBER TRIP               TORONTO"), merchant_key("UBER EATS               TORONTO"))

    def test_rules_validate_and_first_match_wins_within_account(self):
        rules = validate_rules({"rules": [
            {"account": "chequing", "pattern": "^Online Banking transfer - \\d+$", "kind": "card_settlement", "reason": "card payment"},
            {"merchant": "SKIPTHEDISHES           WINNIPEG", "category": "Food & Drink", "reason": "delivery"},
            {"pattern": "SKIP", "category": "Shopping", "reason": "never reached"}]})
        self.assertEqual(match_rule(rules, "SKIPTHEDISHES           WINNIPEG (BROAD")["category"], "Food & Drink")
        self.assertEqual(match_rule(rules, "Online Banking transfer - 0000", "chequing")["kind"], "card_settlement")
        self.assertIsNone(match_rule(rules, "Online Banking transfer - 0000", "other-account"))
        for bad in ({"rules": [{"merchant": "X", "reason": "no category for spending"}]},
                    {"rules": [{"merchant": "X", "pattern": "X", "category": "Fun", "reason": "both"}]},
                    {"rules": [{"merchant": "X", "kind": "internal_transfer", "category": "Fun", "reason": "category on transfer"}]},
                    {"rules": [{"merchant": "X", "category": "Fun"}]},
                    {"rules": [{"merchant": "X", "category": "Not a category", "reason": "r"}]}):
            with self.assertRaises(ValueError):
                validate_rules(bad)

    def test_csv_merchant_lookup_reads_the_rules_file(self):
        from finance.sorting.transactions import merchant_categories
        known = merchant_categories({"rules": [
            {"merchant": "SYNTHETIC CAFE 001", "category": "Food & Drink", "reason": "first wins"},
            {"merchant": "SYNTHETIC CAFE 002", "category": "Fun", "reason": "same key, ignored"},
            {"merchant": "SYNTHETIC TEST", "kind": "internal_transfer", "reason": "not a category"},
            {"pattern": "^OTHER", "category": "Fun", "reason": "patterns are categorize/import-only"}]})
        self.assertEqual(known, {"SYNTHETIC CAFE": {"category": "Food & Drink", "reason": "first wins"}})

    def test_import_policy_applies_known_rules_but_not_to_card_payments(self):
        rules = {"rules": [{"pattern": "^e-Transfer sent Own Savings", "kind": "internal_transfer", "reason": "own account"},
                           {"merchant": "SYNTHETIC CAFE 001", "category": "Food & Drink", "reason": "cafe"}]}
        flow = lambda description, typ="withdrawal": Flow("2026-01-01", "2026-01-01", description, 100, 0, typ, {})
        self.assertEqual(policy({"known_rules": rules}, flow("e-Transfer sent Own Savings X1Y2Z3"), "a", "rbc-chequing")[0], "internal_transfer")
        self.assertEqual(policy({"known_rules": rules}, flow("SYNTHETIC CAFE 002 TORONTO"), "a", "rbc-chequing")[:2], ("spending", "Food & Drink"))
        self.assertEqual(policy({"known_rules": rules}, flow("SYNTHETIC CAFE 001", "payment"), "a", "rbc-chequing")[0], "card_settlement")


class Categorize(unittest.TestCase):
    def setUp(self):
        self.db = LedgerDB(); self.db.add_account("card", "Amex", "card"); self.db.add_account("bank", "RBC", "bank")
        self.n = 0

    def tearDown(self):
        self.db.close()

    def add(self, description, amount, *, account="card", kind="spending", category=None, date="2030-01-10", reviewed=False):
        self.n += 1
        return self.db.insert("transactions", {"id": f"orig-{self.n}", "date": date, "description": description, "amount": amount,
                                               "currency": "CAD", "kind": kind, "accepted_category": category,
                                               "status": "classified" if category else "needs_review", "raw": {"n": self.n},
                                               "provenance": []}, account=account, reviewed=reviewed)

    def test_rules_merchant_propagation_refunds_and_human_protection(self):
        rule = self.add("e-Transfer sent Own Savings A1B2C3", "500.00", account="bank")
        known = self.add("SYNTHETIC BISTRO 001     TORONTO", "20.00", category="Food & Drink", reviewed=True)
        same = self.add("SYNTHETIC BISTRO 002     TORONTO", "31.00")
        purchase = self.add("SYNTHETIC GADGETS", "40.00", category="Shopping")
        refund = self.add("", "-40.00", date="2030-01-20")
        test_charge = self.add("SYNTHETIC TEST LAB", "0.70")
        test_refund = self.add("", "-0.70", date="2030-01-12")
        human = self.add("SYNTHETIC DINER", "9.00")
        self.db.correct("transactions", human, "accepted_category", "Fun", "Human decision")
        rules = validate_rules({"rules": [
            {"account": "bank", "pattern": "^e-Transfer sent Own Savings\\b", "kind": "internal_transfer", "reason": "own account"},
            {"merchant": "SYNTHETIC TEST LAB", "kind": "internal_transfer", "reason": "refunded test charges"},
            {"merchant": "SYNTHETIC DINER", "category": "Food & Drink", "reason": "rule loses to the human decision"}]})
        plan = plan_categories(self.db, rules)
        decided = {c["id"]: (c["to"]["kind"], c["to"]["category"], c["source"]) for c in plan["changes"]}
        self.assertEqual(decided[rule], ("internal_transfer", None, "rule"))
        self.assertEqual(decided[same], ("spending", "C0002", "merchant_key"))
        self.assertEqual(decided[refund], ("spending", "C0003", "refund_match"))
        self.assertEqual(decided[test_charge][:2], ("internal_transfer", None))
        self.assertEqual(decided[test_refund], ("internal_transfer", None, "refund_match"))
        self.assertNotIn(human, decided)   # human Fun stays, even though a rule says Food & Drink
        self.assertNotIn(known, decided)
        self.assertEqual(plan["unknown"], [])
        before = self.db.monthly()[0]["unclassified"]
        self.assertEqual(apply_categories(self.db, plan), len(plan["changes"]))
        self.assertNotEqual(self.db.monthly()[0]["unclassified"], before)
        self.assertEqual(self.db.monthly()[0]["unclassified"], "0.00")
        status = dict(self.db.connection.execute("SELECT id,status FROM transactions").fetchall())
        self.assertEqual((status[rule], status[same]), ("excluded_internal_transfer", "classified"))
        origins = {r[0] for r in self.db.connection.execute("SELECT origin FROM corrections WHERE field='category_decision'")}
        self.assertEqual(origins, {"rule", "merchant_key", "refund_match"})
        self.assertEqual(plan_categories(self.db, rules)["changes"], [])   # idempotent
        self.assertEqual(self.db.connection.execute("SELECT accepted_category FROM transactions WHERE id=?", (human,)).fetchone()[0], "C0005")

    def test_stale_plan_is_rejected(self):
        row = self.add("SYNTHETIC BISTRO 001     TORONTO", "20.00")
        plan = plan_categories(self.db, validate_rules({"rules": [{"merchant": "SYNTHETIC BISTRO", "category": "Food & Drink", "reason": "r"}]}))
        self.db.correct("transactions", row, "accepted_category", "Fun", "Human changed it meanwhile")
        with self.assertRaisesRegex(ValueError, "changed since"):
            apply_categories(self.db, plan)

    def test_jev_once_per_merchant_and_never_for_personal_transfers(self):
        rows = [self.add(f"SYNTHETIC NOODLES {i:03d}  TORONTO", f"{10 + i}.00") for i in range(4)]
        low = self.add("SYNTHETIC MYSTERY", "5.00")
        personal = self.add("e-Transfer sent Synthetic Friend Q1W2E3", "30.00", account="bank")
        questions = prompt("transaction_category")
        unsure = response(questions, "Fun"); unsure["answers"]["category"]["confidence"] = 0.4
        responses = {"SYNTHETIC NOODLES": response(questions, "Food & Drink"), "SYNTHETIC MYSTERY": unsure,
                     "E-TRANSFER SENT SYNTHETIC FRIEND": response(questions, "Giving")}
        plan = plan_categories(self.db, [], questions=questions, responses=responses)
        self.assertEqual(set(plan["jev"]), {"SYNTHETIC NOODLES", "SYNTHETIC MYSTERY"})
        self.assertEqual(sorted(plan["jev"]["SYNTHETIC NOODLES"]["rows"]), sorted(rows))
        decided = {c["id"]: c["to"]["category"] for c in plan["changes"]}
        self.assertEqual([decided[r] for r in rows], ["C0002"] * 4)
        self.assertNotIn(low, decided); self.assertNotIn(personal, decided)
        self.assertEqual({g["merchant"] for g in plan["unknown"]}, {"SYNTHETIC MYSTERY", "E-TRANSFER SENT SYNTHETIC FRIEND"})

    def test_jev_review_answer_is_never_a_category(self):
        row = self.add("SYNTHETIC ATM", "60.00")
        questions = prompt("transaction_category")
        plan = plan_categories(self.db, [], questions=questions, responses={"SYNTHETIC ATM": response(questions, "needs_review")})
        self.assertNotIn(row, {c["id"] for c in plan["changes"]})
        self.assertEqual(plan["unknown"][0]["merchant"], "SYNTHETIC ATM")


class DescriptionRepair(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT, prefix=".smoke-"); root = Path(self.tmp.name)
        self.db = LedgerDB(root / "private" / "ledger.sqlite3"); self.db.add_account("rbc", "RBC", "synthetic-rbc")
        path = root / "rbc.pdf"; pdf(path, bank("rbc-chequing"))
        docs = [{"path": str(path), "format": "rbc-chequing", "account": "rbc"}]
        self.assertTrue(apply_batch(self.db, plan_batch(self.db, docs, {}), {})["complete"])
        self.row = self.db.connection.execute("SELECT transaction_id,raw_json,source_id,row_key FROM statement_rows WHERE row_key='fiat:1'").fetchone()

    def tearDown(self):
        self.db.close(); self.tmp.cleanup()

    def reparsed(self, **changes):
        """Simulate a corrected parser: the archived source now parses row fiat:1 differently."""
        from unittest.mock import patch
        from finance.ledger import repair
        real = repair.parse_pdf
        def parse(content, format):
            result = real(content, format)
            for field, value in changes.items():
                setattr(result.flows[1], field, value)
            return result
        return patch.object(repair, "parse_pdf", parse)

    def test_repairs_only_descriptions_and_is_idempotent(self):
        old = json.loads(self.row["raw_json"])["description"]
        with self.reparsed(description="Corrected wrapped payee"):
            plan = description_repairs(self.db)
            self.assertEqual([(p["transaction_id"], p["old"], p["new"], p["action"]) for p in plan],
                             [(self.row["transaction_id"], old, "Corrected wrapped payee", "repair")])
            self.assertEqual(apply_description_repairs(self.db, plan), 1)
            self.assertEqual(self.db.connection.execute("SELECT description FROM transactions WHERE id=?",
                                                        (self.row["transaction_id"],)).fetchone()[0], "Corrected wrapped payee")
            self.assertEqual(self.db.connection.execute("SELECT origin FROM corrections WHERE field='description'").fetchone()[0], "parser_repair")
            self.assertEqual(apply_description_repairs(self.db, description_repairs(self.db)), 0)   # idempotent
        self.assertEqual(json.loads(self.db.connection.execute("SELECT raw_json FROM statement_rows WHERE row_key='fiat:1'").fetchone()[0])["description"], old)

    def test_human_description_is_kept_and_money_differences_refuse(self):
        self.db.correct("transactions", self.row["transaction_id"], "description", "Human wording", "Human reviewed")
        with self.reparsed(description="Corrected wrapped payee"):
            self.assertEqual(description_repairs(self.db)[0]["action"], "keep_human")
        with self.reparsed(description="Corrected wrapped payee", debit=1):
            with self.assertRaisesRegex(ValueError, "money/date/balance differs"):
                description_repairs(self.db)


class ReceiptLinking(unittest.TestCase):
    def tx(self, identifier, date, amount, description):
        return {"id": identifier, "date": date, "amount": amount, "currency": "CAD", "description": description}

    def rec(self, identifier, date, amount, merchant, kind="paid_receipt"):
        return {"id": identifier, "date": date, "amount": amount, "currency": "CAD", "merchant": merchant, "kind": kind, "status": "parsed"}

    def test_token_merchants_exact_amount_pruning_and_same_day_pairing(self):
        transactions = [self.tx("t1", "2030-01-04", "30.10", "SKIP DELIVERY"), self.tx("t2", "2030-01-06", "30.10", "SKIP DELIVERY"),
                        self.tx("t3", "2030-01-05", "35.00", "e-Transfer sent Synthia Partnerly Q1W2E3"),
                        self.tx("t4", "2030-01-05", "50.96", "SYNTHETIC PIZZA"), self.tx("t5", "2030-01-06", "25.99", "SYNTHETIC PIZZA"),
                        self.tx("t6", "2030-01-08", "-40.00", "E-TRANSFER 0123 SYNTHIA PARTNERLY")]
        records = [self.rec("r1", "2030-01-04", "30.10", "Skip"), self.rec("r2", "2030-01-06", "30.10", "Skip"),
                   self.rec("r3", "2030-01-03", "35.00", "SYNTHIA PARTNERLY", "transfer_out"),
                   self.rec("r4", "2030-01-06", "25.99", "Synthetic Pizza"), self.rec("r5", "2030-01-08", "40.00", "Synthia Partnerly", "transfer_in")]
        links = {(l["transaction_id"], l["record_id"]): l["status"] for l in link_records(transactions, records)}
        self.assertEqual(links[("t1", "r1")], "proposed"); self.assertEqual(links[("t2", "r2")], "proposed")
        self.assertNotIn(("t1", "r2"), links); self.assertNotIn(("t2", "r1"), links)
        self.assertEqual(links[("t3", "r3")], "proposed")            # 'Partnerly' token despite different spelling/format
        self.assertEqual(links[("t5", "r4")], "proposed"); self.assertNotIn(("t4", "r4"), links)
        self.assertEqual(links[("t6", "r5")], "proposed")            # incoming transfer matches the credit
        self.assertNotIn(("t3", "r5"), links)                        # an outgoing payment never matches an incoming receipt


if __name__ == "__main__":
    unittest.main()
