import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from battle_video_audio_audit import window_audit
from battle_video_score import score, span


class AudioAudit(unittest.TestCase):
    def run_audit(self, review, rows=None, status="present"):
        if rows is None:
            rows = [{"t_us": t, "rms_dbfs": -40} for t in range(0, 100001, 20000)]
        labels = [{"group": "shield_scene", "reviewed_us": [0, 100000], **review}]
        audio = {"status": status, "frames": rows, "candidates_t_us": [40000]}
        return window_audit(audio, labels, [0, 100000], span, score, 0)["shield_scene"][0]

    def test_same_time_does_not_identify_sound(self):
        result = self.run_audit({"transient_reviewed": False})
        self.assertEqual(result["generic_candidate_count"], 1)
        self.assertIsNone(result["generic_transient_score"])
        self.assertIsNone(result["source_identity_score"])
        self.assertEqual(result["source_identity"], "unknown")

    def test_independent_generic_positive_and_negative(self):
        pos = self.run_audit({"transient_reviewed": True, "transients_us": [[40000, 40000]]})
        self.assertEqual(pos["generic_transient_score"]["tp"], 1)
        neg = self.run_audit({"transient_reviewed": True, "transients_us": []})
        self.assertEqual(neg["generic_transient_score"]["fp"], 1)
        with self.assertRaises(ValueError):
            self.run_audit({"transient_reviewed": False, "transients_us": []})

    def test_truncated_audio_and_per_block_gap_are_unknown(self):
        for rows in ([{"t_us": 60000, "rms_dbfs": -40}, {"t_us": 80000, "rms_dbfs": -40}],
                     [{"t_us": 0, "rms_dbfs": -40}, {"t_us": 100000, "rms_dbfs": -40, "gap_before": True}]):
            result = self.run_audit({"transient_reviewed": True, "transients_us": []}, rows)
            self.assertEqual(result["decoded_status"], "insufficient_decoded_coverage")
            self.assertIsNone(result["generic_transient_score"])
            self.assertIsNone(result["generic_rate_per_second"])

    def test_source_attribution_requires_separate_evidence(self):
        with self.assertRaises(ValueError):
            self.run_audit({"transient_reviewed": False, "source_identity": "separately_verified"})

    def test_silent_decoded_audio_is_not_missing(self):
        rows = [{"t_us": t, "rms_dbfs": -90} for t in range(0,100001,20000)]
        self.assertEqual(self.run_audit({"transient_reviewed": False}, rows, "silent")["decoded_status"], "usable")
