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
        for key in ("a", "b"):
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
