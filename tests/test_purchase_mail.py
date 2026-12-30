from unittest.mock import patch
import tempfile
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
import json
import unittest

from finance.ledger.database import LedgerDB
from finance.ledger.workflows import propose_links
from finance.server import api
from finance.household.groups import GroupError, add, merge, remove
from finance.mail.purchase_evidence import parse_purchase_message
from finance.mail.purchase_import import (
    attach_receipt, attach_verified_photo, backfill_order_links, backfill_payments, import_messages, review_link, review_trip)
from finance.ledger.storage import write_json


def mail(id, sender, subject, text, html=""):
    return {"id": id, "sender": sender, "subject": subject, "text": text, "html": html,
            "received_at": "2030-11-24T15:24:00+00:00", "internal_ms": 1921764240000, "attachments_review": []}


def order(id, subject="Ordered: Webcam", reference="123-1234567-1234567"):
    return mail(id, "orders@amazon.ca", subject, f"""Order # {reference}
* Studio Webcam
Quantity: 1
$39.99 CAD
* Hand Soap
Quantity: 1
$5.99 CAD
Total
$45.98 CAD""", """<img src="https://m.media-amazon.com/images/I/51example._SS90_.jpg" alt="Studio Webcam">
    <img src="https://tracking.example/open.jpg" alt="Studio Webcam">""")


def uber(id, total, *payments, day="Nov 30, 2030"):
    """The real layout: bare dollars, no currency, no trip ID, one block per charge."""
    paid = "".join(f"Apple Pay Test Card ••••0000\n${amount}\n{at}\n" for amount, at in payments)
    tip = "Tip\n$2.00\n" if len(payments) > 1 else ""
    return mail(id, "noreply@uber.com", "Your Saturday evening trip with Uber",
                f"{day}\nThanks for riding, Sam\nTotal\n${total}\n{tip}Payments\n{paid}Uber Rasier Canada Inc.")


class PurchaseMailTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.db = LedgerDB(self.root / "ledger.sqlite")
        self.addCleanup(self.db.close)
        self.db.add_account("test-card", "Test", "test-card")

    def batch(self, name, *messages):
        path = self.root / f"{name}.json"
        write_json(path, {"messages": messages})
        return import_messages(self.db, path, self.root, "test-card", "2030-11",
                               fetch_photo=lambda root, url: ("a" * 64, "jpg"))

    def test_order_first_then_statement_and_repeat(self):
        imported = self.batch("first", order("gmail-1"))
        self.assertEqual((imported["inventory_added"], imported["photos_added"]), (1, 1))
        self.assertEqual(len(self.db.rows("links")), 0)
        self.assertEqual(len(self.db.rows("transactions")), 0)
        self.assertEqual(self.batch("first", order("gmail-1"))["inventory_added"], 0)
        self.assertEqual(self.batch("resend", order("gmail-2"))["inventory_added"], 0)
        self.assertEqual(self.batch("shipment", order("gmail-3", "Shipped: Webcam"))["inventory_added"], 0)
        self.assertEqual(len(self.db.rows("records")), 1)
        self.assertEqual(len(self.db.rows("records")[0]["line_items"]), 2)
        transaction_id = self.db.insert("transactions", {
            "id": "statement-row", "date": "2030-11-24", "amount": "45.98", "currency": "CAD",
            "description": "AMZN MKTP CA", "kind": "spending", "raw": {},
        }, account="test-card")
        self.assertEqual(propose_links(self.db), 1)
        link, = self.db.rows("links")
        self.assertEqual((link["transaction_id"], link["status"]), (transaction_id, "review"))
        review_link(self.db, link["id"], "confirmed", "Reviewed the merchant and source")
        propose_links(self.db)
        self.assertEqual(self.db.rows("links")[0]["status"], "confirmed")
        self.assertEqual(len(self.db.rows("items")), 1)

    def test_a_match_decision_can_be_undone(self):
        self.batch("undo", order("undo-order"))
        self.charge("undo-charge", "2030-11-24", "45.98", "AMAZON.CA")
        propose_links(self.db)
        link = self.db.rows("links")[0]
        before = link["status"]
        with self.assertRaisesRegex(ValueError, "no decision to undo"):
            review_link(self.db, link["id"], "reopened", "Undone")
        for decision in ("rejected", "confirmed"):
            review_link(self.db, link["id"], decision, "Reviewed")
            self.assertEqual(self.db.rows("links")[0]["status"], decision)
            review_link(self.db, link["id"], "reopened", "Undone")
            self.assertEqual(self.db.rows("links")[0]["status"], before)
        with self.assertRaisesRegex(ValueError, "no decision to undo"):
            review_link(self.db, link["id"], "reopened", "Undone twice")

    def test_same_provider_booking_reuses_group_and_overlap_can_be_reviewed(self):
        def ticket(id, ref):
            return mail(id, "tickets@monbillet.sncf", f"Your ticket {ref} for your journey on 02/12/2030",
                        "LYON > MARSEILLE on 02/12/2030 at 08:05")

        self.assertEqual(self.batch("rail", ticket("ticket-1", "AB12CD"))["groups_created"], 1)
        self.assertEqual(self.batch("rail-copy", ticket("ticket-2", "AB12CD"))["groups_created"], 0)
        self.assertEqual(self.batch("rail-overlap", ticket("ticket-3", "EF34GH"))["groups_created"], 0)
        pending = self.db.connection.execute("SELECT record_id FROM travel_bookings WHERE group_id IS NULL").fetchone()
        group = review_trip(self.db, pending[0], "G0001", "owner")
        self.assertEqual(group, "G0001")
        self.assertEqual(self.db.connection.execute("SELECT COUNT(*) FROM travel_bookings WHERE group_id=?", (group,)).fetchone()[0], 2)
        self.assertEqual(self.db.status()["foreign_key_check"], [])

    def test_a_new_trip_gets_a_photo_of_its_destination(self):
        def ticket(id, ref, to, day):
            return mail(id, "tickets@monbillet.sncf", f"Your ticket {ref} for your journey", f"LYON > {to} on {day}/2030 at 08:05")

        folder = self.root / "PlacePhotos"
        folder.mkdir(mode=0o700)
        for name in ("north1", "north2", "ville"):
            (folder / f"{name}.webp").write_bytes(b"RIFF0000WEBP" + name.encode())
        (folder / "index.json").write_text(json.dumps({
            "northville": [{"file": "north1.webp", "source": "https://example.com/1"}, {"file": "north2.webp"}],
            "ville": [{"file": "ville.webp"}], "brokenport": [{"file": "missing.webp"}]}), encoding="utf-8")
        with patch.dict(os.environ, {"FINANCE_PRIVATE_DIR": str(self.root)}):
            for id, ref, to, day in (("a", "AB12CD", "NORTHVILLE", "02/03"), ("b", "EF34GH", "NORTHVILLE CENTRAL", "02/06"),
                                     ("c", "IJ56KL", "NOWHERE", "02/09"), ("d", "MN78OP", "BROKENPORT", "02/11")):
                self.assertEqual(self.batch(id, ticket(id, ref, to, day))["groups_created"], 1)
        photos = [row[0] for row in self.db.connection.execute("SELECT photo FROM groups ORDER BY id")]
        stored = [(self.root / "Sources/GroupPhotos" / photo).read_bytes()[12:] if photo else None for photo in photos]
        # A second trip there gets the other picture; no picture, or a broken one, never stops the trip.
        self.assertEqual(stored, [b"north1", b"north2", None, None])

    def test_confirmed_trip_charge_respects_manual_removal(self):
        message = mail("paid-rail", "tickets@connect.sncf",
                       "Your trip Lyon - Marseille, outbound on Friday, 6 December 2030",
                       "- Reference number AB12CD / SAMPLE\n- Processed on 5 Dec 2030, 10:00:00\n- Order total : €31.00")
        self.batch("paid-rail", message)
        transaction = self.db.insert("transactions", {
            "id": "rail-txn", "date": "2030-12-05", "amount": "31.00", "currency": "EUR",
            "description": "SNCF WEB", "kind": "spending", "raw": {},
        }, account="test-card")
        propose_links(self.db)
        link, = self.db.rows("links")
        review_link(self.db, link["id"], "confirmed", "Reviewed ticket payment")
        self.assertEqual(self.db.connection.execute("SELECT transaction_id FROM group_transactions").fetchone()[0], transaction)
        with self.assertRaisesRegex(ValueError, "can't be unlinked"):
            review_link(self.db, link["id"], "reopened", "Undone")
        remove(self.db, "G0001", [transaction], actor="owner")
        propose_links(self.db)
        self.assertIsNone(self.db.connection.execute("SELECT 1 FROM group_transactions").fetchone())

    def test_trip_dates_and_destination_match_spending_after_groups_are_merged(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        Path(private.name, "trip-places.json").write_text(json.dumps({
            "aliases": {"Northville": "northville(?: .+)?", "Eastport": "eastport|aeroport skyway(?: .+)?"},
            "clues": {"northville": r"\bnvtransit\b", "eastport": r"\bskyway\b"},
        }), encoding="utf-8")
        environment = patch.dict(os.environ, {"FINANCE_PRIVATE_DIR": private.name})
        environment.start()
        self.addCleanup(environment.stop)
        for key, route in (
            ("AB12CD", "EASTPORT > NORTHVILLE CENTRAL on 04/11/2030 at 10:15"),
            ("EF34GH", "NORTHVILLE > Aéroport Skyway 9 on 11/11/2030 at 10:15"),
        ):
            self.batch(key, mail(key, "tickets@monbillet.sncf", f"Your ticket {key} for your journey", route))
        self.assertEqual([row[0] for row in self.db.connection.execute("SELECT name FROM groups ORDER BY id")],
                         ["Northville", "Eastport"])

        def transaction(key, day, description, kind="spending", category=None):
            return self.db.insert("transactions", {
                "id": key, "date": day, "amount": "12.00", "currency": "CAD", "description": description,
                "kind": kind, "accepted_category": category, "raw": {},
            }, account="test-card")

        northville = transaction("northville", "2030-11-04", "NVTRANSIT 000000000000")
        interval = transaction("interval", "2030-11-07", "Merchant Eastport")
        eastport = transaction("eastport", "2030-11-11", "SKYWAY TERMINAL")
        transaction("bill", "2030-11-07", "Monthly bill Eastport", category="Subscription")
        transaction("remote", "2030-11-07", "Remote merchant")
        manual = transaction("manual", "2030-11-07", "Ticket approved by owner")
        transaction("outside", "2030-11-12", "Cafe Eastport")
        transaction("transfer", "2030-11-07", "Transfer Eastport", kind="internal_transfer")
        propose_links(self.db)
        remove(self.db, "G0001", [northville], actor="owner")
        add(self.db, "G0001", [manual, eastport], actor="owner")
        with self.assertRaises(GroupError):
            merge(self.db, "G0002", ["G0001", "G0002", "G9999"], actor="owner")
        result = merge(self.db, "G0002", ["G0001", "G0002"], actor="owner")
        self.assertEqual(result["archived"], ["G0001"])
        self.assertEqual(tuple(self.db.connection.execute(
            "SELECT name,start_date,end_date FROM groups WHERE id='G0002'").fetchone()),
            ("Eastport", "2030-11-04", "2030-11-11"))
        self.assertEqual({r[0] for r in self.db.connection.execute(
            "SELECT transaction_id FROM group_transactions WHERE group_id='G0002'")}, {interval, manual, eastport})
        self.assertEqual(self.db.connection.execute(
            "SELECT count(*) FROM group_transactions WHERE group_id='G0001'").fetchone()[0], 0)
        later = transaction("later", "2030-11-07", "Local Cafe Northville")
        propose_links(self.db)
        self.assertEqual({r[0] for r in self.db.connection.execute(
            "SELECT transaction_id FROM group_transactions WHERE group_id='G0002'")}, {interval, manual, eastport, later})
        self.assertEqual(self.db.connection.execute(
            "SELECT count(*) FROM travel_bookings WHERE group_id='G0002'").fetchone()[0], 2)

    def test_image_is_matched_to_the_product_and_consumables_are_in_receipt(self):
        parsed, = parse_purchase_message(order("gmail-1"))
        self.assertEqual(parsed["line_items"][0]["photo_url"], "https://m.media-amazon.com/images/I/51example.jpg")
        self.assertIsNone(parsed["line_items"][1]["inventory_category"])
        self.assertTrue(parsed["line_items"][1]["consumable"])

    def test_order_buttons_follow_exact_amazon_order_across_a_combined_email(self):
        first, second, other = "123-1234567-1234567", "321-7654321-7654321", "555-1111111-2222222"
        prefix = "https://www.amazon.ca/your-orders/order-details?orderID="
        link = "https://www.amazon.ca/gp/r.html?U=" + quote(prefix + first + "&ref_=email", safe="")
        message = mail("amazon-buttons", "orders@amazon.ca", "Ordered: Cable and Webcam",
                       f"Order # {first}\n* Studio Webcam\nQuantity: 1\n$39.99 CAD\nTotal\n$39.99 CAD\n"
                       f"Order # {second}\n* USB Cable\nQuantity: 1\n$15.00 CAD\nTotal\n$15.00 CAD",
                       f'<a href="{link}">View or edit order</a><a href="{prefix}{second}">View order</a>'
                       f'<a href="{prefix}{other}">View order</a>'
                       f'<a href="https://www.amazon.ca.evil.test/your-orders/order-details?orderID={second}">View order</a>')
        self.assertEqual({row["reference"]: row.get("order_url") for row in parse_purchase_message(message)},
                         {first: prefix + first, second: prefix + second})
        self.assertEqual(self.batch("amazon-buttons", message)["records_added"], 2)
        self.assertEqual({row["order_url"] for row in self.db.rows("records")}, {prefix + first, prefix + second})
        # Simulate records from the release before order links were extracted.
        with self.db.atomic():
            self.db.connection.execute("UPDATE records SET extra_json=(extra_json::jsonb - 'order_url')::text")
        records = [row["id"] for row in self.db.rows("records")]
        self.assertEqual(backfill_order_links(self.db), {"records": records, "applied": 0})
        self.assertEqual(backfill_order_links(self.db, apply=True), {"records": records, "applied": 2})
        self.assertEqual(backfill_order_links(self.db, apply=True), {"records": [], "applied": 0})
        self.assertEqual(self.db.status()["counts"]["corrections"], 2)

    def charge(self, id, day, amount, description="UBER TRIP TESTVILLE"):
        return self.db.insert("transactions", {
            "id": id, "namespace": "test-card", "date": day, "processed_date": None, "description": description,
            "amount": amount, "currency": "CAD", "raw": {}, "provenance": [], "kind": "spending", "status": "needs_review",
            "accepted_category": None}, account="test-card")

    def matched(self):
        return {(l["record_id"], l["transaction_id"]) for l in self.db.rows("links") if l["status"] == "matched_reference"}

    def test_uber_fare_and_tip_match_their_own_charges_across_a_month_end(self):
        fare, tip = ("11.00", "11/30/30 11:22 p.m."), ("2.00", "12/1/30 9:05 a.m.")
        self.batch("rides", uber("ride", "11.00", fare), uber("ride-tip", "13.00", fare, tip),
                   uber("other", "14.00", ("14.00", "11/30/30 6:10 p.m.")))
        ride, tipped, other = [row["id"] for row in self.db.rows("records")]
        self.assertEqual({(r["currency"], r["status"]) for r in self.db.rows("records")}, {("CAD", "parsed")})
        self.assertEqual(self.db.rows("links"), [])  # no statement yet
        first, second, third = self.charge("a", "2030-12-01", "11.00"), self.charge("b", "2030-12-02", "2.00"), self.charge("c", "2030-11-30", "14.00")
        propose_links(self.db)
        self.assertEqual(self.matched(), {(ride, first), (tipped, first), (tipped, second), (other, third)})
        self.assertEqual(len(self.db.rows("links")), 4)  # nothing left to review
        self.assertEqual(propose_links(self.db), 0)

    def test_uber_identical_charges_pair_up_but_an_extra_one_asks(self):
        self.batch("twins", uber("one", "5.00", ("5.00", "11/30/30 1:00 p.m.")), uber("two", "5.00", ("5.00", "11/30/30 8:00 p.m.")))
        self.charge("a", "2030-11-30", "5.00"), self.charge("b", "2030-11-30", "5.00")
        propose_links(self.db)
        self.assertEqual(len(self.matched()), 2)
        self.assertEqual(len({t for _, t in self.matched()}), 2)
        self.charge("c", "2030-11-30", "5.00")
        propose_links(self.db)
        self.assertEqual(self.matched(), set())
        self.assertEqual({l["status"] for l in self.db.rows("links")}, {"review_ambiguous"})

    def test_uber_payments_backfill_keeps_human_decisions(self):
        self.batch("ride", uber("ride", "11.00", ("11.00", "11/30/30 6:10 p.m.")))
        with self.db.atomic():
            self.db.connection.execute("UPDATE records SET currency=NULL,status='needs_review',extra_json=(extra_json::jsonb - 'payments')::text")
        first, second = self.charge("a", "2030-11-30", "11.00"), self.charge("b", "2030-11-30", "4.00")
        propose_links(self.db)
        wrong = next(l["id"] for l in self.db.rows("links") if l["transaction_id"] == second)
        review_link(self.db, wrong, "rejected", "Different ride")
        record = self.db.rows("records")[0]["id"]
        self.assertEqual(backfill_payments(self.db), {"records": [record], "applied": 0})
        self.assertEqual(backfill_payments(self.db, apply=True)["applied"], 1)
        self.assertEqual({l["transaction_id"]: l["status"] for l in self.db.rows("links")}, {first: "matched_reference", second: "rejected"})
        self.assertEqual(backfill_payments(self.db, apply=True), {"records": [], "applied": 0})

    def test_any_shop_receipt_matches_its_exact_charge(self):
        texts = {
            "phone": ("Gadget Mobile <pay@gadgetmobile.ca>", "Your receipt for Payment", "Total: $45.20"),
            "usd": ("Sample Tools <invoice@billing.example>", "Your receipt from Sample Tools #1111-2222",
                    "Total $10.00 Amount paid $10.00\nCharged CA$14.71 using 1 USD = 1.471 CAD"),
            "ride": ("Lyft Receipts <no-reply@lyftmail.com>", "Your ride with Sam on November 24", "Apple Pay (Visa)\n$20.99\nStandard fare\n$18.58\nHST\n$2.41"),
            "bare": ("Sample Sauna <hi@samplesauna.example>", "Receipt", "Subtotal\n$99.00\nTotal\n$111.87"),
            "owner": ("Tiny Shop <hi@tinyshop.example>", "Order confirmation", "Total:\n$33.10\nTiny Shop is owned and operated by Bigparent Holdings inc."),
        }
        self.batch("shops", *[mail(id, *parts) for id, parts in texts.items()])
        for id, amount, name in (("a", "45.20", "GADGET MOBILE"), ("b", "14.71", "SAMPLE TOOLS"), ("c", "20.99", "LYFT *RIDE"),
                                 ("d", "111.87", "SAMPLESAUNA"), ("e", "45.20", "GROCER"), ("f", "33.10", "BIGPARENT HOLD")):
            self.charge(id, "2030-11-24", amount, name)
        propose_links(self.db)
        rows = {t["id"]: t["description"] for t in self.db.rows("transactions")}
        self.assertEqual(sorted(rows[t] for _, t in self.matched()), ["BIGPARENT HOLD", "GADGET MOBILE", "LYFT *RIDE", "SAMPLE TOOLS", "SAMPLESAUNA"])
        self.assertEqual(len(self.db.rows("links")), 5)

    def test_emails_that_charged_nothing_are_not_receipts(self):
        for subject, text in (("Your booking has been confirmed", "Haircut\nTotal: $50.00"), ("Sample Maid sent a quote", "Total: $167.00"),
                              ("Your payment was declined", "Total: $20.00"), ("Purchase Confirmed: Kayak", "Total\nCA$40.00\nTotal Pending\nCA$40.00"),
                              ("Your receipt", "Total: $20.00\nTotal: $30.00"), ("Invoice Receipt", "Paid: ₴35.99"),
                              ("Refunded - your purchase", "Total: $20.00")):
            row, = parse_purchase_message(mail("none", "Shop <a@shop.ca>", subject, text))
            self.assertNotIn("payments", row, subject)

    def test_backfill_reads_an_old_receipt_and_keeps_its_id(self):
        self.batch("old", mail("old", "Gadget Mobile <pay@gadgetmobile.ca>", "Your receipt for Payment", "Total: $45.20"))
        record = self.db.rows("records")[0]["id"]
        with self.db.atomic():
            self.db.connection.execute("""UPDATE records SET merchant=NULL,kind='unsupported',status='needs_review',currency=NULL,
                amount_minor=NULL,amount_text=NULL,extra_json=(extra_json::jsonb - 'payments' - 'merchant_clues')::text""")
        charge = self.charge("a", "2030-11-25", "45.20", "GADGET MOBILE")
        self.assertEqual(backfill_payments(self.db, apply=True)["applied"], 1)
        row, = self.db.rows("records")
        self.assertEqual((row["id"], row["merchant"], row["kind"], row["amount"], row["currency"]),
                         (record, "Gadget Mobile", "paid_receipt", "45.20", "CAD"))
        self.assertEqual(self.matched(), {(record, charge)})

    def test_a_person_can_attach_any_charge_and_it_stays(self):
        self.batch("old", mail("old", "Gadget Mobile <pay@gadgetmobile.ca>", "Your receipt for Payment", "Total: $45.20"))
        record = self.db.rows("records")[0]["id"]
        charge = self.charge("a", "2031-02-01", "46.00", "SOMETHING ELSE")
        link = attach_receipt(self.db, record, charge, "Chosen")
        self.assertEqual(attach_receipt(self.db, record, charge, "Again"), link)
        propose_links(self.db)
        row, = self.db.rows("links")
        self.assertEqual((row["id"], row["record_id"], row["transaction_id"], row["status"]), (link, record, charge, "confirmed"))
        self.assertEqual(self.db.status()["counts"]["corrections"], 1)
        for bad in ((record, "T9999"), ("R9999", charge), (record, None)):
            with self.assertRaises(ValueError):
                attach_receipt(self.db, *bad, "Chosen")
        self.db.add_account("someone-else", "Test", "someone-else")
        self.db.connection.execute("DELETE FROM account_owners WHERE account_id='someone-else'")
        theirs = self.db.insert("transactions", {"id": "x", "date": "2030-11-24", "amount": "45.20", "currency": "CAD", "description": "X",
                                                 "kind": "spending", "raw": {}}, account="someone-else")
        with self.assertRaisesRegex(ValueError, "own account"):
            attach_receipt(self.db, record, theirs, "Chosen")

    def test_newegg_confirmation_uses_the_html_order_total_and_image_button(self):
        url = "https://www.newegg.com/mr/" + "A" * 16 + "/" + "b" * 225
        markup = f'<table><tr><td>Order Total</td><td>$123.45</td></tr></table><a href="{url}"><img alt="View Or Manage Order"></a>'
        message = mail("newegg-button", "orders@newegg.ca", "Order confirmed: Newegg order #12345678 (1 item)",
                       "Order Date\n03/04/2030\nSample Gadget\nQty: 1\nTotal\n$110.00", markup)
        row, = parse_purchase_message(message)
        self.assertEqual((row["amount"], row["currency"], row["order_url"]), ("123.45", "CAD", url))
        self.assertIsNone(row["line_items"][0]["line_amount"])
        row, = parse_purchase_message({**message, "text": message["text"].replace("Total", "Order Total")})
        self.assertIsNone(row["amount"])
        row, = parse_purchase_message({**message, "subject": "Shipped: Newegg order #12345678"})
        self.assertNotIn("order_url", row)

    def test_reviewed_clothing_keeps_identity_and_gets_correct_variant_photo(self):
        record_id = self.db.insert("records", {
            "id": "old-order", "merchant": "Calvin Klein", "reference": "12345678",
            "kind": "paid_receipt", "date": "2030-11-24", "amount": "50.00",
            "currency": "CAD", "status": "parsed",
        }, reviewed=True)
        for color in ("Red", "Grey"):
            self.db.insert("items", {
                "id": f"old-{color}", "record_id": record_id, "quantity": 1,
                "name": "Cotton Knit Sweater", "category": "Clothing",
                "description": f"Cotton Knit Sweater; colour {color}; size M",
            }, reviewed=True)
        message = mail("ck", "orders@esw.calvinklein.com", "Order confirmation", """ORDER NUMBER 12345678
Cotton Knit Sweater CAD $25.00 Quantity: 1 Colour: Grey Size: M
Cotton Knit Sweater CAD $25.00 Quantity: 1 Colour: Red Size: M""", """<img src="https://calvinklein.scene7.com/is/image/CalvinKlein/grey">Cotton Knit Sweater
<img src="https://calvinklein.scene7.com/is/image/CalvinKlein/red">Cotton Knit Sweater""")
        result = self.batch("ck", message)
        self.assertEqual((result["inventory_added"], result["photos_added"]), (0, 2))
        photos = dict(self.db.connection.execute("SELECT item_id,source_url FROM inventory_photos"))
        self.assertTrue(photos["I0001"].endswith("/red"))
        self.assertTrue(photos["I0002"].endswith("/grey"))

    def test_verified_photo_is_audited_and_retry_safe(self):
        message = order("gmail-no-photo")
        message["html"] = ""
        self.batch("order", message)
        path = self.root / "verified.jpg"
        path.write_bytes(b"\xff\xd8\xffsynthetic")
        source = "https://retailer.example/products/studio-webcam"
        self.assertTrue(attach_verified_photo(self.db, "I0001", self.root, path, source, "Verified SKU"))
        self.assertFalse(attach_verified_photo(self.db, "I0001", self.root, path, source, "Verified SKU"))
        self.assertEqual(self.db.connection.execute("SELECT count(*) FROM corrections WHERE field='inventory_photo'").fetchone()[0], 1)
        path.write_bytes(b"\xff\xd8\xffdifferent")
        with self.assertRaisesRegex(ValueError, "different photo"):
            attach_verified_photo(self.db, "I0001", self.root, path, source, "Verified SKU")
        self.assertTrue(attach_verified_photo(self.db, "I0001", self.root, path, None, "Owner photo", replace=True))
        self.assertFalse(attach_verified_photo(self.db, "I0001", self.root, path, None, "Owner photo", replace=True))
        audit = self.db.connection.execute(
            "SELECT old_json,value_json FROM corrections WHERE field='inventory_photo' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        previous, current = map(json.loads, audit)
        self.assertEqual((previous["source_url"], current["source_url"]), (source, "owner-upload"))
        self.assertEqual(len(list((self.root / "Sources/InventoryPhotos").glob("*.jpg"))), 2)

    def test_a_sold_or_broken_item_is_archived_and_can_come_back(self):
        # The order is from 2030; archive dates can't be in the future, so this one was bought earlier.
        self.batch("order", order("gmail-archive"))
        self.db.connection.execute("UPDATE records SET date='2020-01-10'")
        self.db.connection.commit()
        path = self.root / "ledger.sqlite"
        archives = lambda: [tuple(r) for r in self.db.connection.execute("SELECT item_id, reason, ended_on, sold_minor, currency FROM item_archives")]
        call = lambda step, **body: api.handle(f"/inventory/{step}", {"id": "I0001", "actor": "owner", **body}, path)
        for body, message in (({"reason": "lost", "ended_on": "2021-01-10"}, "sold or is broken"),
                              ({"reason": "sold", "ended_on": "2021-01-10"}, "sold for"),
                              ({"reason": "sold", "ended_on": "2021-01-10", "sold_minor": -1}, "sold for"),
                              ({"reason": "broken", "ended_on": "soon"}, "Enter the date"),
                              ({"reason": "broken", "ended_on": "2020-01-09"}, "before it was bought"),
                              ({"reason": "broken", "ended_on": "2999-01-01"}, "future")):
            with self.assertRaisesRegex(ValueError, message):
                call("archive", **body)
        with self.assertRaisesRegex(ValueError, "Unknown inventory item"):
            call("archive", id="I9999", reason="broken", ended_on="2021-01-10")
        self.assertEqual(call("archive", reason="sold", ended_on="2021-01-10", sold_minor=1500)[0], 200)
        self.assertEqual(archives(), [("I0001", "sold", "2021-01-10", 1500, "CAD")])
        call("archive", reason="broken", ended_on="2021-01-11", sold_minor=999)
        self.assertEqual(archives(), [("I0001", "broken", "2021-01-11", 0, "CAD")])
        self.batch("resend", order("gmail-again"))  # the same order again leaves it archived
        self.assertEqual(len(archives()), 1)
        call("restore")
        self.assertEqual(archives(), [])
        with self.assertRaisesRegex(ValueError, "isn't archived"):
            call("restore")
        self.assertEqual(self.db.connection.execute("SELECT count(*) FROM corrections WHERE field='archive'").fetchone()[0], 3)


if __name__ == "__main__":
    unittest.main()
