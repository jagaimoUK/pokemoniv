from dataclasses import asdict
from datetime import date
import unittest
from unittest.mock import patch

from pvpoke_practice_observation import ScopedMatchRecord, summarize_opponent_observations


OWNER = "synthetic-owner"
GBL = "gbl_gl_3v3"
TOURNAMENT = "tournament_gl_6to3"
START = END = date(2026, 3, 2)
TRIO = ("lanturn", "clodsire", "quagsire")


def record(record_id, *, owner=OWNER, battle_format=GBL, evidence="verified_observed",
           when="2026-03-01T15:00:00Z", lead="lanturn", species=TRIO, **extra):
    source = {"verified_observed": "video", "unverified_manual": "manual",
              "simulation": "simulation"}[evidence]
    payload = {
        "battle_id": record_id, "source": source, "played_at": when,
        "league": "スーパーリーグ", "opponent_lead": lead,
        "opponent_roster": [None if item is None else {"species_id": item} for item in species],
        **extra,
    }
    return ScopedMatchRecord(owner, battle_format, evidence, payload)


def summarize(rows, **kwargs):
    args = dict(owner_key=OWNER, battle_format=GBL, start=START, end=END, opponent_species=TRIO)
    return summarize_opponent_observations(rows, **{**args, **kwargs})


class PracticeObservationTests(unittest.TestCase):
    def test_deduplication_timezone_bounds_and_lead_identity(self):
        first = record("first")
        rows = [
            first,
            record("first", when="2026-03-02T00:00:00+09:00",
                   species=("quagsire", "lanturn", "clodsire"), notes="not part of observation"),
            record("last", when="2026-03-02T14:59:59Z", lead="clodsire"),
            record("earlier", when="2026-03-01T14:59:59Z"),
            record("later", when="2026-03-02T15:00:00Z"),
        ]
        summary = summarize(rows)
        self.assertEqual((summary.observed_matches, summary.sample_size, summary.rate_ppm), (1, 2, 500_000))
        self.assertEqual(summarize(reversed(rows)), summary)
        for private in (OWNER, "first", "last", *TRIO):
            self.assertNotIn(private, str(asdict(summary)))

    def test_zero_in_complete_sample_is_not_missing_or_incomplete(self):
        nonmatch = record("one", lead="clodsire")
        zero = summarize([nonmatch])
        self.assertEqual((zero.observed_matches, zero.sample_size, zero.rate_ppm), (0, 1, 0))
        for rows in ([], [nonmatch, record("unknown-bench", species=("lanturn", None, "quagsire"))],
                     [nonmatch, record("unknown-time", when=None)],
                     [nonmatch, record("date-only", when="2026-03-02")],
                     [nonmatch, record("unknown-lead", lead=None)]):
            summary = summarize(rows)
            self.assertEqual((summary.observed_matches, summary.sample_size, summary.rate_ppm), (None, None, None))

    def test_unverified_manual_and_simulation_do_not_count(self):
        rows = [record("manual", evidence="unverified_manual", when=None),
                record("sim", evidence="simulation", when=None)]
        self.assertIsNone(summarize(rows).rate_ppm)
        self.assertEqual(summarize([*rows, record("real", lead="clodsire")]).rate_ppm, 0)
        with self.assertRaisesRegex(ValueError, "source and evidence"):
            summarize([record("claim", source="manual")])
        with self.assertRaisesRegex(ValueError, "source and evidence"):
            summarize([record("claim", source="simulation")])
        with self.assertRaisesRegex(ValueError, "scope mismatch"):
            summarize([{"owner_key": OWNER, "battle_format": GBL, "source": "video"}])

    def test_rejects_other_owners_rules_or_league_instead_of_merging(self):
        gbl = record("gbl")
        tournament = record("tournament", battle_format=TOURNAMENT)
        self.assertEqual(summarize([tournament], battle_format=TOURNAMENT).rate_ppm, 1_000_000)
        for mismatch in (record("other", owner="other-owner"), tournament):
            with self.subTest(mismatch=mismatch), self.assertRaisesRegex(ValueError, "scope mismatch"):
                summarize([gbl, mismatch])
        with self.assertRaisesRegex(ValueError, "league mismatch"):
            summarize([record("unknown-league", league=None)])
        with self.assertRaisesRegex(ValueError, "scope mismatch"):
            summarize([gbl], battle_format=TOURNAMENT)

    def test_conflicting_identity_rejects_the_whole_sample(self):
        observed = record("repeated")
        for mismatch in (record("repeated", lead="quagsire"), record("repeated", when="2026-03-02T09:00:00Z"),
                         record("repeated", evidence="unverified_manual")):
            with self.subTest(mismatch=mismatch), self.assertRaisesRegex(ValueError, "conflicting"):
                summarize([observed, mismatch])

    def test_window_row_limit_and_bounded_observation(self):
        with self.assertRaisesRegex(ValueError, "window"):
            summarize([], start=date(2024, 1, 1))
        with self.assertRaisesRegex(ValueError, "lineup"):
            summarize([], opponent_species=("lanturn", "lanturn", "quagsire"))
        with patch("pvpoke_practice_observation.MAX_RECORDS", 2):
            self.assertEqual(summarize([record("one"), record("one")]).sample_size, 1)
            with self.assertRaisesRegex(ValueError, "sample exceeds"):
                summarize([record("one"), record("one"), record("one")])
