from copy import deepcopy
import unittest

from pvpoke_match_statistics import summarize_matches


def entry(battle_id, played_at, outcome, **fields):
    return {"record": {"battle_id": battle_id, "source": "manual",
                       "played_at": played_at, "outcome": outcome, **fields}}


class MatchOutcomeStatisticsTests(unittest.TestCase):
    def test_period_keeps_separate_denominators_and_undated_counts(self):
        rows = [
            entry("obs-win", "2026-12-07T15:00:00Z", "win"),
            entry("obs-draw", "2026-12-08", "draw"),
            entry("obs-interrupted", "2026-12-08", "interrupted"),
            entry("obs-unknown", "2026-12-08", None),
            entry("obs-outside", "2026-12-08T15:00:00Z", "win"),
            entry("obs-undated", None, "win"),
            entry("sim-loss", "2026-12-08", "loss", source="simulation"),
            entry("sim-undated", None, "win", source="simulation"),
        ]
        original = deepcopy(rows)
        result = summarize_matches(rows, time_zone="Asia/Tokyo", start="2026-12-08", end="2026-12-09")
        self.assertEqual(rows, original)
        self.assertEqual(result["observed"]["in_period"], {
            "records": 4, "wins": 1, "losses": 0, "draws": 1, "interrupted": 1,
            "unknown_outcome": 1, "completed_denominator": 2, "win_rate": 0.5,
        })
        self.assertEqual(result["simulated"]["in_period"]["completed_denominator"], 1)
        self.assertEqual(result["simulated"]["in_period"]["win_rate"], 0)
        self.assertEqual(result["observed"]["undated_records"], 1)
        self.assertEqual(result["simulated"]["undated_records"], 1)

    def test_open_and_partial_set_is_not_reclassified(self):
        rows = [
            entry("first", "2026-12-07", "loss", set_id="s", set_position=1),
            entry("third", "2026-12-08", "win", set_id="s", set_position=3),
            entry("unknown", "2026-12-08", "unknown", set_id="unknown", set_position=1),
            entry("sim", "2026-12-08", "draw", source="simulation", set_id="s",
                  set_position=1, set_status="complete"),
        ]
        result = summarize_matches(rows, time_zone="UTC", start="2026-12-08")
        first, unknown = result["observed"]["sets"]
        self.assertEqual((first["status"], first["partial_window"]), ("incomplete", True))
        self.assertEqual(first["missing_positions"], [2])
        self.assertEqual(first["outcomes"]["completed_denominator"], 1)
        self.assertEqual(first["outcomes"]["win_rate"], 1)
        self.assertEqual(unknown["status"], "unknown")
        self.assertIsNone(unknown["outcomes"]["win_rate"])
        self.assertEqual(result["simulated"]["sets"][0]["status"], "complete")
        self.assertEqual(result["simulated"]["sets"][0]["outcomes"]["draws"], 1)

    def test_empty_groups_have_no_win_rate(self):
        result = summarize_matches([], time_zone="UTC")
        for kind in ("observed", "simulated"):
            self.assertEqual(result[kind]["in_period"]["completed_denominator"], 0)
            self.assertIsNone(result[kind]["in_period"]["win_rate"])

    def test_completed_set_is_incomplete_inside_a_partial_window(self):
        rows = [
            entry("first", "2026-12-07", "loss", set_id="s", set_position=1),
            entry("second", "2026-12-08", "win", set_id="s", set_position=2, set_status="complete"),
        ]
        group = summarize_matches(rows, time_zone="UTC", start="2026-12-08")["observed"]["sets"][0]
        self.assertEqual((group["status"], group["recorded_status"]), ("incomplete", "complete"))
        self.assertTrue(group["partial_window"])
        self.assertEqual(group["outcomes"]["completed_denominator"], 1)
