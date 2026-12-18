import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pvpoke_flashcards_sync_store as mod


CARD = "azumarill_shadow|BUBBLE|PLAY_ROUGH"
SEQ = "azumarill|BUBBLE|sequence:HYDRO_PUMP>PLAY_ROUGH>PLAY_ROUGH>PLAY_ROUGH"
DECK = "custom:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def review(id=CARD, last=2000):
    return dict(id=id, signature="[11,75,60,60,60]" if id == SEQ else "[11,60]",
                reps=1, ease=2.5, interval=1, due=86402000, lapses=0, seen=1,
                last=last, lastCorrect=True)


def op(n, base=0, id=CARD, value=None, kind="review"):
    return dict(kind=kind, id=id, base_rev=base, op_id=f"operation-{n:06d}",
                value=review(id) if value is None else value)


def deck(rows=()):
    return dict(id=DECK, name="個人デッキ", source="custom", rows=list(rows), extra=[],
                excluded=[CARD, SEQ])


class StoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "progress.sqlite")
        self.store = mod.FlashcardsSyncStore(self.path)

    def sync(self, since=0, *ops, owner="owner-a"):
        return self.store.sync(owner, dict(since=since, changes=list(ops)))

    def test_round_trip_and_restart(self):
        old = review()
        del old["lastCorrect"]
        self.sync(0, op(1, value=old), op(2, id=DECK, value=deck(), kind="deck"))
        self.store = mod.FlashcardsSyncStore(self.path)
        first = self.sync()
        self.assertEqual([x["value"] for x in first["changes"]], [old, deck()])
        self.sync(2, op(3, 1, value=review(last=50)))
        self.assertEqual(self.sync(2)["changes"][0]["value"]["last"], 50)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_stale_response_retry_not_current_value(self):
        self.sync(0, op(1))
        accepted, rejected = op(2, 1, value=review(last=500)), op(3, 1, value=review(last=9999))
        self.sync(1, accepted)
        conflict = self.sync(1, rejected)["conflicts"]
        self.sync(2, op(4, 2, value=review(last=20)))
        replay = self.sync(1, accepted, rejected)
        self.assertEqual(replay["accepted"][0]["rev"], 2)
        self.assertEqual(replay["conflicts"], conflict)
        self.assertEqual(replay["changes"][0]["value"]["last"], 20)
        with sqlite3.connect(self.path) as db:
            saved = db.execute("SELECT rejected FROM flash_sync_receipts WHERE op_id=?",
                               (rejected["op_id"],)).fetchone()[0]
        self.assertEqual(json.loads(saved), rejected)

    def test_undo_cas_and_tombstone(self):
        self.sync(0, op(1))
        remove = dict(kind="review", id=CARD, base_rev=1, op_id="undo-review-000001", delete=True)
        self.assertEqual(self.sync(1, remove)["changes"],
                         [dict(kind="review", id=CARD, rev=2, delete=True)])
        self.assertEqual(self.sync(0, op(2))["conflicts"][0]["current_rev"], 2)
        self.assertEqual(self.sync(2, op(3, 2))["accepted"][0]["rev"], 3)
        self.assertEqual(self.sync(2, {**remove, "op_id": "undo-review-000002"})["conflicts"][0]["current_rev"], 3)

    def test_owner_scoping_and_cursor_ahead(self):
        self.sync(0, op(1))
        self.assertFalse(self.sync(owner="owner-b")["changes"])
        self.sync(0, op(1, value=review(last=10)), owner="owner-b")
        self.assertEqual(self.sync()["changes"][0]["value"]["last"], 2000)
        with self.assertRaisesRegex(mod.FlashcardsSyncError, "cursor_ahead"):
            self.sync(1, owner="owner-c")

    def test_paging_row_and_byte_bounds(self):
        self.sync(0, op(1), op(2, id=SEQ), op(3, id=DECK, value=deck(), kind="deck"))
        for key, value in (("PAGE_ROWS", 1), ("PAGE_BYTES", 32)):
            cursor = 0
            with patch.object(mod, key, value):
                for rev in (1, 2, 3):
                    page = self.sync(cursor)
                    self.assertEqual([entry["rev"] for entry in page["changes"]], [rev])
                    self.assertEqual(page["more"], rev != 3)
                    cursor = page["cursor"]

    def test_between_pages_latest_replaces_unread_value(self):
        self.sync(0, op(1), op(2, id=SEQ))
        with patch.object(mod, "PAGE_ROWS", 1):
            first = self.sync()
            self.sync(1, op(3, 2, id=SEQ, value=review(SEQ, last=70)))
            second = self.sync(first["cursor"])
        self.assertEqual(second["cursor"], 3)
        self.assertEqual(second["changes"][0]["value"]["last"], 70)

    def test_request_and_batch_bounds_before_write(self):
        for key, value in (("MAX_REQUEST_BYTES", 400), ("MAX_BATCH", 1)):
            with patch.object(mod, key, value), self.assertRaises(mod.FlashcardsSyncError):
                self.sync(0, op(1), op(2, id=SEQ))
            self.assertFalse(self.path.exists())

    def test_large_deck_and_value_bounds(self):
        rows = [dict(species=f"mon{i}", fast=["BUBBLE"], charged=["PLAY_ROUGH"]) for i in range(1100)]
        value = deck(rows)
        d = op(2, id=DECK, value=value, kind="deck")
        with patch.object(mod, "MAX_VALUE_BYTES", 4096), self.assertRaises(mod.FlashcardsSyncError) as caught:
            self.sync(0, op(1), d)
        self.assertEqual(caught.exception.status, 413)
        self.assertFalse(self.path.exists())
        self.sync(0, op(1), d)
        self.assertEqual(self.sync()["changes"][1]["value"], value)

    def test_invalid_owner_and_invalid_operations(self):
        with self.assertRaises(mod.FlashcardsSyncError) as bad:
            self.sync(0, op(1), owner="../../owner-b")
        self.assertEqual(bad.exception.status, 401)
        for x in (dict(last=float("nan")), dict(due=True), dict(id=SEQ), dict(signature="[null,60]")):
            with self.assertRaises(mod.FlashcardsSyncError) as bad:
                self.sync(0, op(1), op(2, value={**review(), **x}))
            self.assertEqual(bad.exception.status, 400)
        self.assertFalse(self.path.exists())

    def test_changed_bytes_under_same_id_roll_back_batch(self):
        self.sync(0, op(1))
        with self.assertRaisesRegex(mod.FlashcardsSyncError, "operation_reused"):
            self.sync(0, op(2, id=SEQ), op(1, value=review(last=30)))
        self.assertEqual(self.sync()["revision"], 1)

    def test_quota_does_not_erase_values_or_receipts(self):
        existing = self.sync(0, op(1))
        for key, size in (("MAX_RECEIPTS", 1), ("MAX_OWNER_BYTES", 230)):
            with patch.object(mod, key, size):
                self.assertEqual(self.sync(0, op(1)), existing)
                with self.assertRaises(mod.FlashcardsSyncError) as caught:
                    self.sync(1, op(2, 1))
                self.assertEqual(caught.exception.status, 507)
                self.assertEqual(self.sync()["revision"], 1)

    def test_true_concurrent_cas(self):
        self.sync(0, op(1))
        line = threading.Barrier(2)
        def writer(n):
            store = mod.FlashcardsSyncStore(self.path)
            line.wait(timeout=3)
            return store.sync("owner-a", dict(since=1, changes=[op(n, 1, value=review(last=n))]))
        with ThreadPoolExecutor(max_workers=2) as pool:
            res = list(pool.map(writer, (2, 3)))
        self.assertEqual(sum(len(x["accepted"]) for x in res), 1)
        self.assertEqual(sum(len(x["conflicts"]) for x in res), 1)

    def test_private_path_symlink_and_unconfigured(self):
        insecure = self.path.with_name("public-file")
        insecure.touch()
        insecure.chmod(0o644)
        self.path.symlink_to(insecure)
        for p in (self.path, insecure, ""):
            with self.assertRaises(mod.FlashcardsSyncError) as caught:
                mod.FlashcardsSyncStore(p).sync("owner-a", {"since": 0, "changes": []})
            self.assertEqual(caught.exception.status, 503)
        self.assertEqual(insecure.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
