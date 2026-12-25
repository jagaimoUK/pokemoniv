import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from battle_video_benchmark import lock, summarize


class CohortTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.ledger = self.folder/"ledger.json"
        self.case = dict(game="a", split="development", session="session", family="source",
                         label_version="v1", window_ms=[0,2000], strata=["synthetic"])
        for key in ("a", "b", "c"):
            folder = self.folder/key
            folder.mkdir()
            ref = dict(sha256=key*64, stream_index=0, first_video_pts_us=0,
                       measurement_time_reference="first_video_frame")
            (folder/"labels.json").write_text(json.dumps(dict(
                schema="battle_video_labels_v1", source_identity=ref,
                fast_counts=[dict(side="self", count=1, window_ms=[0,1500])])))
            (folder/"features.json").write_text(json.dumps(dict(
                schema="battle_video_features_v1", source_identity=ref, window_ms=[0,2000],
                video=[], audio=dict(status="no_track", candidates_t_us=[]))))
        self.write(self.case)

    def write(self, *cases):
        self.ledger.write_text(json.dumps(dict(schema="battle_video_ledger_v1", tolerance_us=50000, games=cases)))

    def write_events(self, game, labels, candidates):
        root = self.folder / game
        label_path = root / "labels.json"
        label_data = json.loads(label_path.read_text())
        label_data["event_labels"] = labels
        label_path.write_text(json.dumps(label_data))
        feature_path = root / "features.json"
        features = json.loads(feature_path.read_text())
        features["event_candidates"] = {
            name: dict(candidates_us=times, method="synthetic")
            for name, times in candidates.items()
        }
        feature_path.write_text(json.dumps(features))

    def assert_event_metrics(self, metrics, **expected):
        self.assertEqual({name: metrics[name] for name in expected}, expected)

    def test_event_metrics_pool_intervals_and_group_by_visibility(self):
        self.write(self.case, dict(self.case, game="b"), dict(self.case, game="c"))
        reviewed = [[100_000, 1_500_000]]
        self.write_events("a", {"self_switch": dict(
            reviewed_us=reviewed, visibility="visible",
            events_us=[[200_000, 210_000], [400_000, 410_000], [600_000, 610_000]],
        )}, {"self_switch": [160_000, 370_000, 590_000, 800_000, 1_800_000]})
        self.write_events("b", {"self_switch": dict(
            reviewed_us=reviewed, visibility="visible",
            events_us=[[200_000, 210_000], [400_000, 410_000], [600_000, 610_000], [800_000, 810_000]],
        )}, {"self_switch": [225_000, 430_000]})
        self.write_events("c", {"self_switch": dict(
            reviewed_us=reviewed, visibility="occluded", events_us=[[200_000, 200_000]],
        )}, {"self_switch": [250_001, 1_900_000]})

        data = summarize(self.folder, lock(self.folder)[0], "development", "e" * 40)

        self.assertEqual(data["events"]["self_switch"], dict(tp=5, fp=2, fn=3, scored=3))
        self.assertEqual(set(data["event_metrics"]), {"self_switch"})
        metrics = data["event_metrics"]["self_switch"]
        self.assert_event_metrics(
            metrics, tp=5, fp=2, fn=3, precision=5 / 7, recall=5 / 8,
            median_abs_interval_error_us=20_000, median_signed_interval_error_us=-10_000,
            unscored_candidates=2, unavailable_truth=0,
        )
        self.assertEqual(set(metrics["by_visibility"]), {"visible", "occluded"})
        self.assert_event_metrics(
            metrics["by_visibility"]["visible"], tp=5, fp=1, fn=2, precision=5 / 6, recall=5 / 7,
            median_abs_interval_error_us=20_000, median_signed_interval_error_us=-10_000,
            unscored_candidates=1, unavailable_truth=0,
        )
        self.assert_event_metrics(
            metrics["by_visibility"]["occluded"], tp=0, fp=1, fn=1, precision=0, recall=0,
            median_abs_interval_error_us=None, median_signed_interval_error_us=None,
            unscored_candidates=1, unavailable_truth=0,
        )
        for group in metrics["by_visibility"].values():
            self.assertNotIn("by_visibility", group)

    def test_event_metrics_keep_sides_kinds_and_unavailable_truth_separate(self):
        self.write(self.case, dict(self.case, game="b"))
        reviewed = [[100_000, 1_900_000]]
        self.write_events("a", {
            "self_shield": dict(reviewed_us=reviewed, events_us=[[250_000, 250_000]]),
            "opponent_shield": dict(reviewed_us=reviewed, events_us=[]),
            "opponent_switch": dict(reviewed_us=reviewed, events_us=[[250_000, 250_000]]),
            "result_win": dict(reviewed_us=reviewed, events_us=[[1_500_000, 1_500_000]]),
        }, {
            "self_shield": [], "opponent_shield": [250_000], "opponent_switch": [255_000],
            "result_win": [1_500_000],
        })
        self.write_events("b", {
            "self_shield": dict(reviewed_us=[], events_us=[], visibility="occluded"),
            "opponent_switch": dict(reviewed_us=reviewed, visibility="occluded",
                                    events_us=[[250_000, 250_000], [750_000, 750_000]]),
            "result_loss": dict(reviewed_us=reviewed, events_us=[[1_500_000, 1_500_000]]),
        }, {"self_shield": [250_000, 750_000]})

        data = summarize(self.folder, lock(self.folder)[0], "development", "e" * 40)

        self.assertEqual(data["events"]["opponent_switch"],
                         dict(tp=1, fp=0, fn=0, scored=1, detector_unavailable=1))
        self.assertEqual(data["events"]["result_loss"], dict(detector_unavailable=1))
        metrics = data["event_metrics"]
        self.assertEqual(set(metrics), {"self_shield", "opponent_shield", "opponent_switch",
                                        "result_win", "result_loss"})
        self.assert_event_metrics(metrics["self_shield"], tp=0, fp=0, fn=1, precision=None, recall=0,
                                  unscored_candidates=2, unavailable_truth=0)
        self.assert_event_metrics(metrics["opponent_shield"], tp=0, fp=1, fn=0, precision=0, recall=None)
        self.assert_event_metrics(metrics["opponent_switch"], tp=1, fp=0, fn=0, precision=1, recall=1,
                                  median_signed_interval_error_us=5_000, unavailable_truth=2)
        self.assert_event_metrics(metrics["result_win"], tp=1, fp=0, fn=0, precision=1, recall=1,
                                  median_abs_interval_error_us=0, median_signed_interval_error_us=0)
        unavailable_metrics = dict(
            tp=None, fp=None, fn=None, precision=None, recall=None, median_abs_interval_error_us=None,
            median_signed_interval_error_us=None, unscored_candidates=0, unavailable_truth=1,
        )
        self.assert_event_metrics(metrics["result_loss"], **unavailable_metrics)
        self.assertEqual(set(metrics["result_loss"]["by_visibility"]), {"unspecified"})
        self.assert_event_metrics(metrics["result_loss"]["by_visibility"]["unspecified"],
                                  **unavailable_metrics)
        self.assert_event_metrics(metrics["opponent_switch"]["by_visibility"]["occluded"],
                                  **dict(unavailable_metrics, unavailable_truth=2))
        self.assert_event_metrics(metrics["self_shield"]["by_visibility"]["occluded"],
                                  **dict(unavailable_metrics, unavailable_truth=0, unscored_candidates=2))

    def test_lock_rejects_truth_outside_reviewed_window_without_detector(self):
        self.write_events("a", {"self_switch": dict(
            reviewed_us=[[100_000, 500_000]], events_us=[[450_000, 550_000]],
        )}, {})

        with self.assertRaisesRegex(ValueError, "event label outside jointly reviewed windows"):
            lock(self.folder)

    def test_manual_interval_match_cannot_raise_automatic_accuracy(self):
        root = self.folder / "a"
        source = json.loads((root/"features.json").read_text())["source_identity"]
        prediction = dict(schema="battle_video_inference_v1", source_identity=source,
                          analysis_type="offline_conditional_intervals_not_replay",
                          windows=[dict(from_ms=0, to_ms=1500, inference=dict(
                              self=dict(status="conditional_unique", candidate_counts=[1])))])
        seal = lock(self.folder)[0]
        for kind in ("offline_conditional_intervals_not_replay", None):
            if kind is None:
                prediction.pop("analysis_type")
            (root/"inference.json").write_text(json.dumps(prediction))
            data = summarize(self.folder, seal, "development", "e"*40)
            fast = data["metrics"]["self_fast"]
            self.assertEqual((fast["hits"], fast["n"], fast["fraction"]), (0, 1, 0))
            game = data["games"]["a"]
            self.assertEqual(game["metrics"]["self_fast"]["outcomes"]["unresolved"], 1)
            audit = game["conditional_fast_counts"]
            self.assertFalse(audit["eligible_for_automatic_accuracy"])
            self.assertEqual(audit["by_side"]["self"]["counts"]["matched_exact"], 1)

    def test_automatic_counts_require_exact_window_side_and_video_only_input(self):
        path = self.folder / "a" / "features.json"
        data = json.loads(path.read_text())
        seal = lock(self.folder)[0]
        detector = dict(method="synthetic", input="video_only")
        data["automatic_fast_counts"] = detector
        for side, end, hits, expected in (("self",1500,1,1), ("opponent",1500,1,0),
                                          ("self",1499,1,0), ("self",1500,0,0)):
            detector["intervals"] = [dict(side=side, window_ms=[0,end], hits=hits)]
            path.write_text(json.dumps(data))
            row = summarize(self.folder, seal, "development", "e"*40)["metrics"]["self_fast"]
            self.assertEqual((row["hits"], row["n"]), (expected, 1))
        detector["input"] = "scenario"
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "video-only"):
            summarize(self.folder, seal, "development", "e"*40)

    def test_lock_rejects_invalid_fast_labels_before_predictions_exist(self):
        path = self.folder / "a" / "labels.json"
        base = json.loads(path.read_text())
        overlap = dict(side="self", window_ms=[1000, 1501], reason="timing_unknown")
        episode = dict(side="self", window_us=[0, 1500000], fully_reviewed=True, events=[])
        (path.parent / "features.json").unlink()
        for changes in (
            dict(fast_counts=base["fast_counts"]*2),
            dict(fast_unknown_windows=[overlap]),
            dict(fast_unknown_windows=[dict(overlap, side="opponent", count=0)]),
            dict(fast_episode_windows=[episode]),
            dict(fast_counts=[], fast_episode_windows=[episode, episode]),
            dict(fast_counts=[], fast_episode_windows=[episode], fast_unknown_windows=[overlap]),
            dict(fast_counts=[dict(side="self", count=1, window_ms=[0, 2001])]),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                path.write_text(json.dumps({**base, **changes}))
                lock(self.folder)

    def test_game_distribution_and_overlapping_assertion_on_unknown(self):
        self.write(self.case, dict(self.case, game="b"), dict(self.case, game="c"))
        for key, labels in (
            ("a", dict(fast_counts=[dict(side="self", count=0, window_ms=[i*100,(i+1)*100]) for i in range(19)])),
            ("c", dict(fast_counts=[], fast_unknown_windows=[dict(side="self", window_ms=[200,350], reason="video_gap")])),
        ):
            path = self.folder / key / "labels.json"
            path.write_text(json.dumps({**json.loads(path.read_text()), **labels}))
            feature_path = path.with_name("features.json")
            intervals = ([dict(side="self", window_ms=x["window_ms"], hits=0) for x in labels["fast_counts"]]
                         if key=="a" else [dict(side="self", window_ms=[199,349], hits=1),
                                          dict(side="opponent", window_ms=[200,350], hits=0)])
            feature_path.write_text(json.dumps(dict(json.loads(feature_path.read_text()),
                automatic_fast_counts=dict(input="video_only", method="synthetic", intervals=intervals))))
        data = summarize(self.folder, lock(self.folder)[0], "development", "e"*40)
        row = data["metrics"]["self_fast"]
        self.assertEqual((row["hits"], row["n"], row["fraction"], row["assertions_on_unknown"]), (19, 20, .95, 1))
        self.assertEqual(row["by_game"], dict(games_at_or_above_95=1, games_below_95=1, games_without_labels=1,
                                            mean=.5, median=.5, minimum=0, maximum=1))
        self.assertEqual(data["metrics_with_assertions_on_unknown"], ["self_fast"])
        self.assertIn("self_fast", data["insufficient_metrics"])

    def test_missing_is_failure_unlabelled_is_separate_and_no_auto_pass(self):
        seal = lock(self.folder)[0]
        data = summarize(self.folder, seal, "development", "e"*40)
        self.assertEqual(data["frozen_game_count"], 0)
        self.assertEqual(data["metrics"]["self_fast"]["fraction"], 0)
        self.assertIsNone(data["metrics"]["opponent_fast"]["fraction"])
        self.assertAlmostEqual(data["metrics"]["self_fast"]["wilson95"][1], .79345, places=4)
        labels = self.folder/"a"/"labels.json"
        labels.write_text(labels.read_text()+" ")
        with self.assertRaisesRegex(ValueError, "changed"):
            summarize(self.folder, seal, "development", "e"*40)

    def test_reject_split_leakage_duplicate_window_and_tuned_holdout(self):
        for second in (self.case, dict(self.case, game="b", split="calibration"),
                       dict(self.case, game="b", session="s2", split="calibration"),
                       dict(self.case, game="b", split="frozen", real=True, human_blind=True,
                            session="new", family="new", adjudicated=True, used_for_tuning=True)):
            self.write(self.case, second)
            with self.assertRaises(ValueError):
                lock(self.folder)
        self.write(self.case, dict(self.case, game="b"))
        (self.folder/"b"/"labels.json").write_bytes((self.folder/"a"/"labels.json").read_bytes())
        with self.assertRaisesRegex(ValueError,"duplicate source window"):
            lock(self.folder)
