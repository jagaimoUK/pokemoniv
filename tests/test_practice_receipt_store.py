from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from pvpoke_practice_observation import ScopedMatchRecord, summarize_opponent_observations
from pvpoke_practice_receipt_store import ApprovedObservation, PrivateObservationReceiptStore


class ReceiptStoreTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "receipts.sqlite"
        self.scope = {"owner_key": "owner-a", "battle_format": "gbl_gl_3v3"}
        self.row = ScopedMatchRecord(**self.scope, evidence="verified_observed", record={
            "battle_id": "same", "source": "video", "league": "great_league",
            "played_at": "2026-12-10T12:00:00+09:00", "opponent_lead": "a",
            "opponent_roster": [{"species_id": s, "charged_moves": ["not stored"]} for s in ("a", "b", "c")],
            "memo": "not stored",
        })
        self.approved = {}

    def connect(self):
        return PrivateObservationReceiptStore(self.path, resolve_approved=lambda *key: self.approved.get(key))

    def allow(self, row):
        self.approved[(row.owner_key, row.battle_format, row.record["battle_id"])] = ApprovedObservation(row, True)

    @staticmethod
    def scope_for(row):
        return {"owner_key": row.owner_key, "battle_format": row.battle_format}

    def test_approved_exact_projection_round_trips_after_restart(self):
        self.allow(self.row)
        store = self.connect()
        first = store.issue(**self.scope, battle_id="same")
        reordered = replace(self.row, record={**self.row.record, "memo": "unrelated change",
                            "opponent_roster": list(reversed(self.row.record["opponent_roster"]))})
        self.allow(reordered)
        self.assertEqual(first, self.connect().issue(**self.scope, battle_id="same"))
        rows = self.connect().joined_rows(**self.scope, records={"same": reordered})
        self.assertEqual(len(rows), 1)
        self.assertNotIn("memo", rows[0].record)
        self.assertNotIn("charged_moves", rows[0].record["opponent_roster"][0])
        rollup = summarize_opponent_observations(rows, **self.scope, start=date(2026, 12, 10),
                                                end=date(2026, 12, 10), opponent_species=("a", "b", "c"))
        self.assertEqual((rollup.sample_size, rollup.rate_ppm), (1, 1_000_000))
        self.assertNotIn(b"not stored", self.path.read_bytes())

    def test_provider_must_approve_and_scope_exactly(self):
        store = self.connect()
        lookup = (self.row.owner_key, self.row.battle_format, "same")
        for denied in (None, {"permitted": True}, ApprovedObservation(self.row, False),
                       ApprovedObservation(replace(self.row, owner_key="wrong"), True),
                       ApprovedObservation(replace(self.row, battle_format="tournament_gl_6to3"), True),
                       ApprovedObservation(replace(self.row, evidence="unverified_manual"), True),
                       ApprovedObservation(replace(self.row, record={**self.row.record, "source": "manual"}), True),
                       ApprovedObservation(replace(self.row, record={**self.row.record, "battle_id": "wrong"}), True)):
            with self.subTest(decision=type(denied)), self.assertRaisesRegex(ValueError, "unavailable"):
                self.approved[lookup] = denied
                store.issue(**self.scope, battle_id="same")
        self.assertEqual(store.joined_rows(**self.scope, records={"same": self.row}), ())

    def test_missing_changed_and_mixed_scopes_are_never_silently_dropped(self):
        self.allow(self.row)
        store = self.connect()
        store.issue(**self.scope, battle_id="same")
        changed = replace(self.row, record={**self.row.record, "opponent_lead": "b"})
        self.allow(changed)
        with self.assertRaisesRegex(ValueError, "cannot be replaced"):
            store.issue(**self.scope, battle_id="same")
        for rows in ({}, {"same": changed}):
            with self.assertRaisesRegex(ValueError, "missing or changed"):
                store.joined_rows(**self.scope, records=rows)
        for mixed in (replace(self.row, owner_key="other"),
                      replace(self.row, battle_format="tournament_gl_6to3"), self.row.record):
            with self.assertRaisesRegex(ValueError, "scope mismatch"):
                store.joined_rows(**self.scope, records={"same": mixed})

    def test_withdrawal_is_partitioned_and_does_not_delete_or_reactivate(self):
        others = (replace(self.row, owner_key="other"),
                  replace(self.row, battle_format="tournament_gl_6to3"))
        store = self.connect()
        for row in (self.row, *others):
            self.allow(row)
            store.issue(**self.scope_for(row), battle_id="same")
        self.assertFalse(store.withdraw(owner_key="unknown", battle_format=self.row.battle_format, battle_id="same"))
        self.assertTrue(store.withdraw(**self.scope, battle_id="same"))
        restarted = self.connect()
        self.assertFalse(restarted.withdraw(**self.scope, battle_id="same"))
        self.assertEqual(restarted.joined_rows(**self.scope, records={}), ())
        with self.assertRaisesRegex(ValueError, "cannot be replaced"):
            restarted.issue(**self.scope, battle_id="same")
        for row in others:
            self.assertEqual(len(restarted.joined_rows(**self.scope_for(row), records={"same": row})), 1)

    def test_same_receipt_concurrent_issuance_is_idempotent(self):
        self.allow(self.row)
        store = self.connect()
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(store.issue, **self.scope, battle_id="same") for _ in range(8)]
            values = [job.result(timeout=8) for job in jobs]
        self.assertTrue(all(value == values[0] for value in values))
        self.assertEqual(len(store.joined_rows(**self.scope, records={"same": self.row})), 1)

    def test_scope_limit_fails_closed_including_existing_oversize_store(self):
        self.allow(self.row)
        other = replace(self.row, record={**self.row.record, "battle_id": "other"})
        self.allow(other)
        store = self.connect()
        store.issue(**self.scope, battle_id="same")
        with patch("pvpoke_practice_receipt_store.MAX_RECORDS", 1):
            with self.assertRaisesRegex(ValueError, "exceed"):
                store.issue(**self.scope, battle_id="other")
        store.issue(**self.scope, battle_id="other")
        with patch("pvpoke_practice_receipt_store.MAX_RECORDS", 1):
            with self.assertRaisesRegex(ValueError, "review receipts exceed"):
                store.joined_rows(**self.scope, records={"same": self.row})

    def test_refuses_and_preserves_existing_application_db(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE existing (v TEXT)")
            db.execute("INSERT INTO existing VALUES ('keep')")
        baseline = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "dedicated"):
            self.connect()
        self.assertEqual(self.path.read_bytes(), baseline)
