from dataclasses import replace
from datetime import date
import unittest

from pvpoke_practice_observation import summarize_opponent_observations
from pvpoke_practice_observation_review import (
    ServerObservationReceipt, reviewed_observation_rows, reviewed_projection_sha256,
)


class ReviewBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.scope = {"owner_key": "account-one", "battle_format": "gbl_gl_3v3"}
        self.battle = {"battle_id": "a", "source": "video", "league": "great_league",
                       "played_at": "2026-12-10T10:00:00+09:00", "opponent_lead": "a",
                       "opponent_roster": [{"species_id": s, "private_move": "not copied"}
                                           for s in ("a", "b", "c")], "memo": "not copied"}
        self.receipt = ServerObservationReceipt(**self.scope, battle_id="a", source="video",
                                                projection_sha256=reviewed_projection_sha256(self.battle),
                                                permitted=True)

    def run_join(self, *receipts):
        return reviewed_observation_rows({"a": self.battle}, receipts, **self.scope)

    def test_linked_evidence_reaches_existing_aggregation_once(self):
        self.battle["opponent_roster"].reverse()
        rows = self.run_join(self.receipt, self.receipt)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("memo", rows[0].record)
        self.battle["opponent_roster"][0]["species_id"] = "changed_after_join"
        aggregate = summarize_opponent_observations(
            rows, **self.scope, start=date(2026, 12, 10), end=date(2026, 12, 10),
            opponent_species=("a", "b", "c"))
        self.assertEqual((aggregate.sample_size, aggregate.rate_ppm), (1, 1_000_000))

    def test_manual_claim_without_receipt_and_no_consent_are_excluded(self):
        self.battle["source"] = "manual"
        self.battle["verified_observed"] = True
        self.assertEqual(self.run_join(), ())
        self.assertEqual(self.run_join(replace(self.receipt, permitted=False)), ())
        with self.assertRaises(ValueError):
            self.run_join(replace(self.receipt, source="manual"))

    def test_changed_record_or_missing_record_fails_closed(self):
        self.battle["opponent_lead"] = "b"
        with self.assertRaisesRegex(ValueError, "missing or changed"):
            self.run_join(self.receipt)
        with self.assertRaisesRegex(ValueError, "missing or changed"):
            reviewed_observation_rows({}, [self.receipt], **self.scope)

    def test_other_owner_or_format_is_rejected(self):
        for invalid in (replace(self.receipt, owner_key="other"),
                        replace(self.receipt, battle_format="tournament_gl_6to3")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "scope mismatch"):
                self.run_join(invalid)

    def test_conflicting_receipts_do_not_suppress_a_reviewed_match(self):
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.run_join(self.receipt, replace(self.receipt, permitted=False))

    def test_json_shaped_approval_claim_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "scope mismatch"):
            self.run_join(vars(self.receipt))
