import hashlib
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from pvpoke_match_record_csv import MatchRecordError, import_csv
from pvpoke_match_record_store import MatchRecordStore


class OwnerCsvExport(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "owner #1.sqlite"
        self.store = MatchRecordStore(self.path)

    def save(self, owner, rowid, when=None, note=None):
        self.store.save(owner, {"battle_id": rowid, "source": "manual", "played_at": when, "notes": note})

    def test_owner_scope_and_exact_roundtrip(self):
        self.save("owner:a", "same", "2026-12-14T15:05:00Z", "=危険な式")
        self.save("owner:b", "same", "2026-12-14T15:05:00Z", "other secret")
        self.save("owner:a", "missing")
        b = self.store.export_owned_csv("owner:a")
        rows = import_csv(b)
        self.assertEqual([(r["battle_id"], r["notes"]) for r in rows], [("missing", None), ("same", "=危険な式")])
        self.assertNotIn(b"other secret", b)
        self.assertEqual(import_csv(self.store.export_owned_csv("owner:' OR 1=1 --")), [])

    def test_inclusive_start_exclusive_end_civil_day(self):
        cases = {"midnight": "2026-12-14T15:00:00Z", "before": "2026-12-14T14:59:59Z",
                 "end": "2026-12-15T15:00:00Z", "civil": "2026-12-15", "unknown": None}
        for i, when in cases.items():
            self.save("owner:a", i, when)
        result = self.store.export_owned_csv("owner:a", start_day=date(2026, 12, 15),
                                            end_day=date(2026, 12, 16), local_zone=ZoneInfo("Asia/Tokyo"))
        self.assertEqual([r["battle_id"] for r in import_csv(result)], ["civil", "midnight"])

    def test_readonly_and_empty_contract(self):
        self.assertEqual(import_csv(self.store.export_owned_csv("owner:a")), [])
        self.assertFalse(self.path.exists())
        self.save("owner:a", "a")
        before = hashlib.sha256(self.path.read_bytes()).digest()
        self.store.export_owned_csv("owner:a")
        self.assertEqual(before, hashlib.sha256(self.path.read_bytes()).digest())

    def test_validation_and_bad_data(self):
        self.save("owner:a", "valid")
        with self.assertRaises(MatchRecordError):
            self.store.export_owned_csv("")
        with self.assertRaises(MatchRecordError):
            self.store.export_owned_csv("owner:a", start_day=date(2026, 12, 16), end_day=date(2026, 12, 14))
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO match_records_v1 VALUES(?,?,?)", ("owner:b", "broken", "{"))
        self.assertEqual(len(import_csv(self.store.export_owned_csv("owner:a"))), 1)
        with self.assertRaises(MatchRecordError):
            self.store.export_owned_csv("owner:b")
