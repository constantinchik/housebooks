import base64
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from finance.server import api
from finance.sorting import brands
from finance.networth import wealth
from finance.ledger.database import LedgerDB
from finance.household.owners import AccessError
from finance.networth.wealth import WealthError

PNG = b"\x89PNG\r\n\x1a\nsynthetic"


class BrandTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.directory.name))
        self.path = self.root / "ledger.sqlite3"
        self.db = LedgerDB(self.path)
        self.db.connection.execute("UPDATE people SET is_admin=1 WHERE id='P0001'")

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def row(self, brand):
        found = self.db.connection.execute("SELECT * FROM brand_settings WHERE id=?", (brand,)).fetchone()
        return dict(found) if found else None

    def test_a_change_keeps_the_other_fields_and_reset_removes_it(self):
        brands.save(self.db, "P0001", "corner-cafe", {"name": " Corner  Cafe ", "match": ["corner cafe", '"cc"', "corner cafe"], "color": "#AA0011"}, logo=PNG, root=self.root)
        brands.save(self.db, "P0001", "corner-cafe", {"hidden": True})
        row = self.row("corner-cafe")
        self.assertEqual((row["name"], json.loads(row["match_json"]), row["color"], row["hidden"]), ("Corner Cafe", ["corner cafe", '"cc"'], "#aa0011", 1))
        self.assertEqual((self.root / "Sources/BrandLogos" / row["logo"]).read_bytes(), PNG)
        brands.save(self.db, "P0001", "corner-cafe", {"color": None})  # back to the default
        self.assertIsNone(self.row("corner-cafe")["color"])
        brands.save(self.db, "P0001", "corner-cafe", {"logo": None})
        self.assertIsNone(self.row("corner-cafe")["logo"])
        brands.reset(self.db, "P0001", "corner-cafe")
        self.assertIsNone(self.row("corner-cafe"))
        actions = [r[0] for r in self.db.connection.execute("SELECT action FROM wealth_events WHERE entity='brand' ORDER BY id")]
        self.assertEqual(actions, ["save", "save", "save", "save", "reset"])
        with self.assertRaises(WealthError):
            brands.reset(self.db, "P0001", "corner-cafe")

    def test_only_an_admin_and_only_valid_values(self):
        other = wealth.add_person(self.db, "Sample Person")
        with self.assertRaises(AccessError):
            brands.save(self.db, other, "corner-cafe", {"hidden": True})
        with self.assertRaises(AccessError):
            brands.reset(self.db, other, "corner-cafe")
        for brand, fields in (("Bad Id", {"hidden": True}), ("x", {}), ("x", {"name": ""}), ("x", {"match": []}), ("x", {"match": ["*"]}),
                              ("x", {"color": "red"}), ("x", {"hidden": 1}), ("x", {"logo": "a.png"})):
            with self.assertRaises(WealthError, msg=(brand, fields)):
                brands.save(self.db, "P0001", brand, fields)
        with self.assertRaises(WealthError):
            brands.save(self.db, "P0001", "x", {}, logo=b"<svg/>", root=self.root)
        self.assertIsNone(self.row("x"))

    def test_api(self):
        with mock.patch.dict(os.environ, {"FINANCE_PRIVATE_DIR": str(self.root)}):
            body = {"id": "corner-cafe", "name": "Corner Cafe", "match": ["corner cafe"], "data_base64": base64.b64encode(PNG).decode()}
            self.assertEqual(api.handle("/brands/save", body, self.path), (200, {"id": "corner-cafe"}))
            self.assertTrue(self.row("corner-cafe")["logo"].endswith(".png"))
            self.assertEqual(api.handle("/brands/reset", {"id": "corner-cafe"}, self.path)[0], 200)


if __name__ == "__main__":
    unittest.main()
