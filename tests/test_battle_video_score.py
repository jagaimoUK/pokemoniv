import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from battle_video_score import evaluate, score


class ScoreTest(unittest.TestCase):
    def test_maximum_matching_then_minimum_jitter_and_outside_exclusion(self):
        result = score([1, 8, 13, 20, 90], [[9, 9], [14, 14]], [[0, 22]], 5)
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (2, 2, 0))
        self.assertEqual(result["signed_interval_errors_us"], [-1, -1])
        self.assertEqual(result["unscored_candidates"], 1)

    def test_missing_and_true_zero_are_distinct(self):
        self.assertIsNone(score([], [], [], 0)["fp"])
        self.assertEqual(score([], [], [[1, 3]], 0)["fp"], 0)
        self.assertIsNone(score([], [], [[1, 3]], 0)["precision"])
        self.assertEqual(score([], [[2, 2]], [[1, 3]], 0)["recall"], 0)

    def test_interval_precision_and_duplicate_detection(self):
        out = score([11, 11], [[10, 12]], [[1, 20]], 0)
        self.assertEqual(out["signed_interval_errors_us"], [0])
        self.assertEqual(out["precision"], 0.5)

    def test_reject_unreviewed_truth(self):
        with self.assertRaises(ValueError):
            score([], [[3, 3]], [[1, 2]], 0)

    def test_missing_audio_is_not_false_negative(self):
        f = {"schema": "battle_video_features_v1", "window_ms": [0, 10],
             "video": [], "audio": {"status": "no_track", "candidates_t_us": []}}
        labels = {"schema": "battle_video_labels_v1",
                  "channels": {"audio": {"reviewed_us": [[0, 10000]], "events_us": [[0, 1]]}}}
        result = evaluate(f, labels, 50000, [])
        self.assertEqual(result["channels"]["audio"]["status"], "source_unavailable")
        self.assertIsNone(result["channels"]["audio"]["fn"])

    def test_hp_drop_uses_original_time_and_does_not_bridge_hidden_frames(self):
        from battle_video_score import visible_hp_drops
        frames = [{"t_seconds": i / 100, "phase": None, "quality_flags": [],
                   "raw": {"opponent_hp": hp}}
                  for i, hp in enumerate([.9, .5, None, .4, .3, None, .1])]
        output = visible_hp_drops({"frames": frames, "options": {"source_gap_ms": 100}},
                                  "opponent_hp")
        self.assertEqual(output, [10000, 40000])

    def test_count_range_does_not_assert_a_hit(self):
        from battle_video_score import score_counts
        inference = {"windows": [{"from_ms": 0, "to_ms": 2, "inference": {
            "self": {"status": "unresolved", "candidate_counts": [0, 2]},
            "opponent": {"status": "conditional_unique", "candidate_counts": [0]}}}]}
        labels = [{"window_ms": [0, 2], "side": "self", "count": 1},
                  {"window_ms": [0, 2], "side": "opponent", "count": 1}]
        out = score_counts(inference, labels)["counts"]
        self.assertEqual(out["interval_excludes_truth"], 1)
        self.assertEqual(out["undercount"], 1)

    def test_duplicate_pts_excludes_ambiguous_frames_without_changing_indices(self):
        from unittest.mock import patch
        from battle_video_features import get_video_window
        with patch("battle_video_features.probe", return_value={"frames": [
                {"best_effort_timestamp_time": "0.00"},
                {"best_effort_timestamp_time": "0.01"},
                {"best_effort_timestamp_time": "0.01"},
                {"best_effort_timestamp_time": "0.02"}]}):
            origin, window, missing, ambiguous = get_video_window("unused", 0, 20001)
        self.assertEqual((origin, window, missing, ambiguous),
                         (0, [(0, 0), (3, 20000)], 0, 2))
