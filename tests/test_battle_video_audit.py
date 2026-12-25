"""Regression tests for immutable denominators and actor-specific event scoring."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from battle_video_score import score, score_counts, score_event_classes, score_hud, evaluate


def prediction(value=0):
    return {"from_ms": 0, "to_ms": 10, "inference": {
        "self": {"status": "conditional_unique", "candidate_counts": [value]}}}


def manual():
    return {"columns": ["frame_us", "player_hp_pct", "opponent_hp_pct",
                        "charge_1_fill_pct", "charge_2_fill_pct"],
            "samples": [[50, 72, 0, None, 80]], "tolerance_pp": {"hp": 3, "gauge": 6}}


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.known = {"side": "self", "window_ms": [0, 10], "count": 0}
        self.frames = {"frames": [{"t_us": 50, "raw": {"self_hp": .68, "opponent_hp": .03},
                                   "field_quality": {"self_charge_1": {"display_depth_fraction": .6},
                                                     "self_charge_2": {"display_depth_bounds": [.76, .9]}}}]}

    def test_no_crossing_unreviewed_gap_within_tolerance(self):
        got = score([51], [[49, 49]], [[0, 49], [51, 100]], 100)
        self.assertEqual([got[x] for x in ("tp", "fp", "fn")], [0, 1, 1])

    def test_known_count_without_inference_is_a_miss(self):
        features = {"schema": "battle_video_features_v1", "window_ms": [0, 10],
                    "video": [], "audio": {"status": "no_track", "candidates_t_us": []}}
        labels = {"schema": "battle_video_labels_v1", "fast_counts": [self.known]}
        got = evaluate(features, labels, 0, [])["fast_counts"]
        self.assertEqual(got["by_side"]["self"]["counts"]["unresolved"], 1)
        self.assertEqual(got["by_side"]["self"]["exact_rate"], 0)
        self.assertIsNone(got["by_side"]["opponent"]["exact_rate"])

    def test_dont_silently_overwrite_or_inflate(self):
        for preds, labels in [([prediction(), prediction(2)], [self.known]),
                              ([], [self.known]*2),
                              ([], [self.known, {**self.known, "window_ms": [5, 15]}]),
                              ([], [{**self.known, "window_ms": [3, 3]}]),
                              ([prediction(False)], [self.known])]:
            with self.subTest(preds=preds, labels=labels), self.assertRaises(ValueError):
                score_counts({"windows": preds}, labels)

    def test_unknown_window_does_not_earn_credit_for_zero(self):
        hidden = {"window_ms": [0, 10], "side": "self", "reason": "motion_overlap"}
        other = {**self.known, "side": "opponent"}
        got = score_counts({"windows": [prediction()]}, [other], [hidden])
        self.assertEqual(got["windows"], 1)
        self.assertEqual(got["by_side"]["self"]["assertions_on_unknown"], 1)
        self.assertEqual(got["by_side"]["opponent"]["counts"]["unresolved"], 1)

    def test_neutral_names_unknown_assertion_and_interval_are_separate(self):
        got = score_hud(self.frames, manual())
        self.assertEqual(got["self_hp"]["within_tolerance_rate"], 0)
        self.assertEqual(got["opponent_hp"]["within_tolerance_rate"], 1)
        self.assertEqual(got["self_charge_1"]["eligible_known_labels"], 0)
        self.assertEqual(got["self_charge_1"]["assertions_on_unknown"], 1)
        self.assertEqual(got["self_charge_2"]["within_tolerance_rate"], 0)

    def test_percentages_never_use_booleans_or_nonfinite_numbers(self):
        for invalid in (True, float("nan"), float("inf"), "7", -1):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                score_hud(self.frames, {**manual(), "samples": [[50, invalid, 0, 10, 20]]})

    def test_actor_and_outcome_are_separate(self):
        names = ["self_fast_start", "opponent_fast_hit", "self_fast_cancel", "opponent_switch",
                 "self_shield", "result_win", "result_loss", "result_draw", "result_interrupt", "result_unknown"]
        data = {n: {"candidates_us": [23] if n == "self_fast_start" else [], "method": "synthetic"} for n in names}
        labels = {n: {"reviewed_us": [[0, 50]], "events_us": [[20, 22]], "visibility": "clear"} for n in names}
        got = score_event_classes(data, labels, [0, 50], 1)
        self.assertEqual(got["self_fast_start"]["signed_interval_errors_us"], [1])
        self.assertEqual(got["opponent_fast_hit"]["fn"], 1)
        self.assertEqual(got["self_fast_cancel"]["visibility"], "clear")
