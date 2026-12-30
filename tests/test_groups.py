from datetime import datetime, timedelta, timezone
import errno
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

from finance.server import api, backups as weekly
from finance.household import groups
from finance.ledger import pg
from finance.ledger.database import LedgerDB
from finance.household.groups import GroupError


def make_ledger(path):
    with LedgerDB(path) as db:
        if True:
            db.add_account("card", "SyntheticCard", "synthetic-card", "Synthetic Visa")
            for i, (day, amount, kind, category) in enumerate([("2030-01-03", "12.34", "spending", "Food & Drink"),
                                                               ("2030-01-04", "-2.00", "spending", "Food & Drink"),
                                                               ("2030-01-05", "80.00", "spending", "Travel"),
                                                               ("2030-01-06", "500.00", "internal_transfer", None)]):
                db.insert("transactions", {"id": f"s{i}", "date": day, "description": f"SYNTHETIC {i}", "amount": amount,
                                           "currency": "CAD", "kind": kind, "accepted_category": category,
                                           "status": "classified", "raw": {"i": i}, "provenance": []}, account="card")


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(os.path.realpath(self.directory.name)) / "ledger.sqlite3"
        make_ledger(self.path)
        self.db = LedgerDB(self.path, create=False)

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def events(self):
        return [(a, json.loads(p)) for a, p in self.db.connection.execute("SELECT action, payload_json FROM group_events ORDER BY id")]

    def test_photo_is_stored_by_content_and_survives_a_merge(self):
        root = Path(os.path.realpath(self.directory.name))
        a, b = groups.create(self.db, name="Trip to Alberta"), groups.create(self.db, name="Alberta hotel")
        png = b"\x89PNG\r\n\x1a\nsynthetic"
        photo = groups.set_photo(self.db, b, png, root, source="https://example.com/photo")
        self.assertEqual((root / "Sources/GroupPhotos" / photo).read_bytes(), png)
        groups.set_photo(self.db, b, png, root)  # the same picture again: no event
        self.assertEqual([e for e in self.events() if e[0] == "photo"], [("photo", {"photo": photo, "source": "https://example.com/photo", "actor": "cli"})])
        with self.assertRaises(GroupError):
            groups.set_photo(self.db, a, b"<svg/>", root)
        groups.merge(self.db, a, [a, b])
        self.assertEqual([(g["id"], g["photo"]) for g in groups.listed(self.db)], [(a, photo)])
        groups.remove_photo(self.db, a)
        self.assertIsNone(groups.listed(self.db)[0]["photo"])

    def test_lifecycle_is_audited(self):
        gid = groups.create(self.db, name="  Trip to   Alberta ", start_date="2030-01-01", end_date="2030-01-10", actor="owner")
        self.assertEqual(gid, "G0001")
        self.assertEqual(groups.create(self.db, name="Wedding"), "G0002")
        self.assertEqual(groups.add(self.db, gid, ["T0001", "T0003", "T0001"], actor="owner"), ["T0001", "T0003"])
        self.assertEqual(groups.add(self.db, gid, ["T0001"]), [])  # idempotent, no event
        groups.add(self.db, "G0002", ["T0001"])  # many-to-many
        self.assertEqual(groups.remove(self.db, gid, ["T0003"]), ["T0003"])
        groups.update(self.db, gid, name="Alberta 2030", color="#00a888", actor="owner")
        groups.set_archived(self.db, gid, True)
        self.assertEqual([a for a, _ in self.events()], ["create", "create", "add", "add", "remove", "update", "archive"])
        self.assertEqual(self.events()[0][1], {"name": "Trip to Alberta", "description": None, "color": None,
                                               "start_date": "2030-01-01", "end_date": "2030-01-10", "actor": "owner"})
        row = self.db.connection.execute("SELECT name, color, archived FROM groups WHERE id=?", (gid,)).fetchone()
        self.assertEqual(tuple(row), ("Alberta 2030", "#00a888", 1))

    def test_validation(self):
        groups.create(self.db, name="Trip")
        for kwargs in ({"name": " "}, {"name": "x" * 81}, {"name": "trip"}, {"name": "A", "color": "red"},
                       {"name": "B", "start_date": "2030-02-01", "end_date": "2030-01-01"}, {"name": "C", "start_date": "Jan 1"}):
            with self.assertRaises(GroupError, msg=kwargs):
                groups.create(self.db, **kwargs)
        with self.assertRaises(GroupError):
            groups.add(self.db, "G0001", ["T9999"])
        with self.assertRaises(GroupError):
            groups.add(self.db, "G0009", ["T0001"])
        with self.assertRaises(GroupError):
            groups.update(self.db, "G0001", end_date="2020-01-01", start_date="2021-01-01")
        groups.set_archived(self.db, "G0001", True)
        with self.assertRaises(GroupError):
            groups.add(self.db, "G0001", ["T0001"])

    def test_history_and_groups_cannot_be_deleted(self):
        groups.create(self.db, name="Trip")
        for sql in ("DELETE FROM groups", "DELETE FROM group_events", "UPDATE group_events SET action='x'"):
            with self.assertRaises(pg.DatabaseError):
                self.db.connection.execute(sql)


class StartupTests(unittest.TestCase):
    def test_startup_never_creates_a_ledger_and_is_a_no_op_when_current(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(os.path.realpath(directory))
            path = root / "ledger"
            self.assertIsNone(api.prepare_ledger(path))  # no database: nothing created
            self.assertEqual(api.health(path)[0], 503)
            LedgerDB(path).close()
            with mock.patch.dict(os.environ, {"FINANCE_BACKUP_DIR": str(root / "Backups")}):
                self.assertIsNone(api.prepare_ledger(path))  # current version: nothing to upgrade
            self.assertEqual(api.health(path), (200, {"status": "ok", "schema": 34}))

    def test_weekly_backup_runs_when_due(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(os.path.realpath(directory))
            LedgerDB(root / "ledger").close()
            backups = root / "Backups"
            made = weekly.backup_if_due(backups, root / "ledger").stat().st_mtime
            self.assertIsNone(weekly.backup_if_due(backups, root / "ledger", now=made + 6.9 * 86400))
            self.assertIsNotNone(weekly.backup_if_due(backups, root / "ledger", now=made + 7 * 86400))

    def test_old_backups_thin_out_to_one_a_week_then_one_a_month(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            now = datetime(2030, 6, 30, 12, tzinfo=timezone.utc)
            for days in range(200):  # one a day, newest first
                (root / f"ledger-{now - timedelta(days=days):%Y%m%dT%H%M%S%fZ}-{days:08x}.zip").touch()
            others = [root / "sqlite-cutover-20300101T000000Z-aaaaaaaa.zip", root / "ledger-20300101T000000000000Z-aaaaaaaa.sqlite3"]
            for path in others:
                path.touch()
            weekly.thin_backups(root, now.timestamp())
            left = [p.name[7:15] for p in sorted(root.glob("ledger-*.zip"))]
            self.assertEqual(left, ["20291231", "20300131", "20300228", "20300331", "20300430", "20300529",  # newest of each month
                                    "20300602", "20300609", "20300616", "20300622",                # newest of each week
                                    *(f"203006{day}" for day in range(23, 31))])                    # the last 7 days
            self.assertTrue(all(path.exists() for path in others))
            self.assertEqual(weekly.thin_backups(root, now.timestamp()), [])

    def test_interrupted_backup_never_looks_finished(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(os.path.realpath(directory))
            LedgerDB(root / "ledger").close()
            backups = root / "Backups"
            seen = []

            def killed(target, *_):
                target.write_bytes(b"half")
                seen.extend(p.name for p in backups.iterdir())
                raise OSError(errno.ENOSPC, "No space left on device")

            with mock.patch("finance.ledger.database.write_backup", killed), LedgerDB(root / "ledger", create=False) as db:
                with self.assertRaises(OSError):
                    db.backup(backups)
            self.assertTrue(seen[0].endswith(".zip.partial"))
            self.assertEqual(list(backups.iterdir()), [])
            # What a killed process leaves behind doesn't count as today's backup, and is cleared once it is old.
            left, busy = backups / "ledger-20300101T000000000000Z-aaaaaaaa.zip.partial", backups / "ledger-20300101T000000000000Z-bbbbbbbb.zip.partial"
            left.write_bytes(b"half"); busy.write_bytes(b"half")
            os.utime(left, (0, 0))
            self.assertIsNotNone(weekly.backup_if_due(backups, root / "ledger"))
            self.assertEqual((left.exists(), busy.exists()), (False, True))

    def test_health_reports_backups_that_fail_or_are_overdue(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(os.path.realpath(directory))
            LedgerDB(root / "ledger").close()
            backups, lock = root / "Backups", threading.Lock()
            self.addCleanup(setattr, weekly, "_backup_error", None)
            with mock.patch.dict(os.environ, {"FINANCE_BACKUP_DIR": str(backups)}):
                with mock.patch("finance.ledger.database.write_backup", side_effect=OSError(errno.ENOSPC, "full")):
                    weekly.backup_now_if_due(backups, lock, root / "ledger")
                status, body = api.health(root / "ledger")
                self.assertEqual((status, body["status"]), (200, "ok"))  # still usable
                self.assertEqual(body["backup"], {"last_at": None, "overdue": True, "kept": 0, "error": "The disk is full"})
                weekly.backup_now_if_due(backups, lock, root / "ledger")
                fresh = api.health(root / "ledger")[1]["backup"]
                self.assertEqual((fresh["overdue"], fresh["kept"], fresh["error"]), (False, 1, None))
                made = datetime.fromisoformat(fresh["last_at"]).timestamp()
                self.assertFalse(weekly.backup_status(backups, now=made + 7.5 * 86400)["overdue"])
                self.assertTrue(weekly.backup_status(backups, now=made + 8.5 * 86400)["overdue"])


class ApiGroupTests(unittest.TestCase):
    def test_create_group_with_members_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(os.path.realpath(directory)) / "ledger.sqlite3"
            make_ledger(path)
            with self.assertRaises(GroupError):
                api.handle("/groups/create", {"name": "Trip", "emoji": "🏕️", "transactions": ["T9999"]}, path)
            status, created = api.handle("/groups/create", {"name": "Trip", "emoji": "🏕️", "transactions": ["T0001"]}, path)
            self.assertEqual((status, created), (200, {"id": "G0001"}))
            with LedgerDB(path, create=False) as db:
                self.assertEqual(db.connection.execute("SELECT emoji FROM groups").fetchone()[0], "🏕️")
                self.assertEqual(db.connection.execute("SELECT transaction_id FROM group_transactions").fetchone()[0], "T0001")

    def test_group_routes_and_selection_override(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(os.path.realpath(directory)) / "ledger.sqlite3"
            make_ledger(path)
            status, created = api.handle("/groups/create", {"name": "Trip", "actor": "owner"}, path)
            self.assertEqual((status, created), (200, {"id": "G0001"}))
            self.assertEqual(api.handle("/groups/add", {"id": "G0001", "transactions": ["T0001", "T0002"]}, path)[1]["added"], ["T0001", "T0002"])
            self.assertEqual(api.handle("/groups/remove", {"id": "G0001", "transactions": ["T0002"]}, path)[1]["removed"], ["T0002"])
            self.assertTrue(api.handle("/groups/archive", {"id": "G0001", "archived": True}, path)[1]["archived"])
            status, result = api.handle("/transactions/override", {"scope": "selection", "ids": ["T0001", "T0003"],
                                                                   "category": "Fun", "reason": "Trip spending"}, path)
            self.assertEqual((status, result["count"]), (200, 2))
            with self.assertRaises(GroupError):
                api.handle("/groups/update", {"id": "G0001"}, path)


if __name__ == "__main__":
    unittest.main()
