import copy
import unittest
from tools.stage_flashcard_catalog import prepare_stage, verify_reviewed_stage
from tools.verify_flashcard_catalog import canonical, load, sha, Invalid
from test_flashcard_publisher_coverage import make_fixture, finalize


class StageTests(unittest.TestCase):
    def setUp(self):
        self.raw, self.manifest, self.candidate = make_fixture()
        self.previous = self.candidate
        self.anchors = dict(expected_previous_sha256=sha(self.previous),
                            expected_manifest_sha256=sha(canonical(self.manifest)))

    def prepare(self, candidate=None, raw=None, manifest=None):
        return prepare_stage(candidate or self.candidate, self.previous,
                             raw or self.raw, manifest or self.manifest, **self.anchors)

    def test_valid_stage_and_external_digest(self):
        stage = self.prepare()
        received = stage.proposed_receipt
        expected = verify_reviewed_stage(stage, self.previous, self.raw, self.manifest,
                                         independently_reviewed_receipt=received,
                                         expected_reviewed_receipt_sha256=sha(received))
        self.assertEqual(expected["coverage"]["preset_unusable_rows"], {})
        self.assertEqual(stage.candidate, self.candidate)
        self.assertEqual(stage.previous_sha256, sha(self.previous))

    def test_manifest_with_matching_mutated_raw_not_trusted(self):
        raw = dict(self.raw); raw["move_names.csv"] += b"\n"
        m = copy.deepcopy(self.manifest); m["move_names.csv"]["sha256"] = sha(raw["move_names.csv"])
        with self.assertRaisesRegex(Invalid, "manifest anchor mismatch"):
            self.prepare(raw=raw, manifest=m)

    def test_wrong_previous_anchor(self):
        with self.assertRaisesRegex(Invalid, "previous catalog anchor mismatch"):
            prepare_stage(self.candidate, self.previous, self.raw, self.manifest,
                          expected_previous_sha256="0"*64,
                          expected_manifest_sha256=self.anchors["expected_manifest_sha256"])

    def test_stale_previous_and_fake_receipt(self):
        stage = self.prepare(); received = stage.proposed_receipt
        prior = load(self.previous); prior["retrieved"] = "2026-12-23"
        with self.assertRaisesRegex(Invalid, "stale previous"):
            verify_reviewed_stage(stage, finalize(prior), self.raw, self.manifest,
                                  independently_reviewed_receipt=received,
                                  expected_reviewed_receipt_sha256=sha(received))
        with self.assertRaisesRegex(Invalid, "independent receipt anchor"):
            verify_reviewed_stage(stage, self.previous, self.raw, self.manifest,
                                  independently_reviewed_receipt=received,
                                  expected_reviewed_receipt_sha256="0"*64)

    def test_consistent_but_unusable_preset_blocked(self):
        raw = dict(self.raw); raw["legacy.csv"] = b"a,F,X,Z\n"
        m = copy.deepcopy(self.manifest); m["legacy.csv"]["sha256"] = sha(raw["legacy.csv"])
        c = load(self.candidate); c["decks"][0]["rows"][0]["charged"] = ["X", "Z"]
        with self.assertRaisesRegex(Invalid, "unusable preset"):
            prepare_stage(finalize(c), self.previous, raw, m,
                          expected_previous_sha256=sha(self.previous),
                          expected_manifest_sha256=sha(canonical(m)))

    def test_reviewed_receipt_exact_bytes_required(self):
        stage = self.prepare(); another = stage.proposed_receipt+b" "
        with self.assertRaisesRegex(Invalid, "reviewed bytes differ"):
            verify_reviewed_stage(stage, self.previous, self.raw, self.manifest,
                                  independently_reviewed_receipt=another,
                                  expected_reviewed_receipt_sha256=sha(another))

if __name__ == "__main__":
    unittest.main()
