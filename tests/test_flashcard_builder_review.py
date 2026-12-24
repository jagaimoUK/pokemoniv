"""Exercise real builder review mode using a synthetic pinned snapshot."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import build_flashcard_catalog as builder
from tools.verify_flashcard_catalog import Invalid, canonical, load, sha
from test_flashcard_publisher_coverage import make_fixture


class BuilderReviewTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.source = self.root / 'sources'
        self.source.mkdir()
        self.raw, self.manifest, self.previous_bytes = make_fixture()
        self.manifest_file = self.root / 'manifest.json'
        self.previous = self.root / 'previous.json'
        self.out = self.root / 'review'
        self.write_inputs()
        self.previous.write_bytes(self.previous_bytes)
        self.anchors = dict(expected_previous_sha256=sha(self.previous_bytes),
                            expected_manifest_sha256=sha(canonical(self.manifest)))

    def write_inputs(self):
        for name, value in self.raw.items():
            (self.source / name).write_bytes(value)
        self.manifest_file.write_bytes(canonical(self.manifest))

    def review(self, **overrides):
        opts = self.anchors | overrides
        return builder.build_review(self.source, self.manifest_file, self.previous, self.out, **opts)

    def cli_args(self, *extra):
        return [sys.executable, str(Path(builder.__file__).resolve()), str(self.source),
                '--review-only', '--manifest', str(self.manifest_file),
                '--previous', str(self.previous), '--review-dir', str(self.out),
                '--expected-manifest-sha256', self.anchors['expected_manifest_sha256'],
                '--expected-previous-sha256', self.anchors['expected_previous_sha256'], *extra]

    def test_actual_cli_review_only_no_live_write(self):
        result = subprocess.run(self.cli_args(), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertIn(b'UNAPPROVED', result.stdout)
        self.assertEqual(self.previous.read_bytes(), self.previous_bytes)
        candidate = (self.out / 'candidate.json').read_bytes()
        receipt = load((self.out / 'proposed_receipt.json').read_bytes())
        self.assertEqual(sha(candidate), receipt['candidate_catalog_sha256'])
        self.assertEqual(receipt['previous_catalog_sha256'], self.anchors['expected_previous_sha256'])
        self.assertEqual(load(candidate)['decks'], load(self.previous_bytes)['decks'])

    def test_each_input_once_even_if_source_changes_after_first_read(self):
        real_read = Path.read_bytes
        counts = {}
        source_to_modify = self.source / 'gamemaster.json'
        def unstable_read(path):
            v = real_read(path)
            if path.parent == self.source:
                counts[path.name] = counts.get(path.name, 0) + 1
            if path == source_to_modify:
                path.write_bytes(b'corrupted after capture')
            return v
        with patch.object(Path, 'read_bytes', unstable_read):
            stage = self.review()
        self.assertEqual(counts, dict.fromkeys(self.raw, 1))
        self.assertEqual(load(stage.candidate)['sources']['sha256']['gamemaster.json'],
                         sha(self.raw['gamemaster.json']))

    def test_wrong_manifest_and_previous_anchor_leave_no_output(self):
        with self.assertRaisesRegex(Invalid, 'manifest anchor mismatch'):
            self.review(expected_manifest_sha256='0' * 64)
        with self.assertRaisesRegex(Invalid, 'previous catalog anchor mismatch'):
            self.review(expected_previous_sha256='0' * 64)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.previous.read_bytes(), self.previous_bytes)

    def test_raw_changed_after_manifest_leaves_no_output(self):
        (self.source / 'legacy.csv').write_bytes(b'b,F,X,Y\n')
        with self.assertRaisesRegex(Invalid, 'source byte hash mismatch'):
            self.review()
        self.assertFalse(self.out.exists())

    def test_existing_directory_never_overwrites(self):
        self.out.mkdir()
        existing = self.out / 'candidate.json'
        existing.write_bytes(b'existing')
        with self.assertRaises(FileExistsError):
            self.review()
        self.assertEqual(existing.read_bytes(), b'existing')
        self.assertFalse((self.out / 'proposed_receipt.json').exists())

    def test_unusable_preset_is_rejected_before_output(self):
        self.raw['legacy.csv'] = b'a,F,X,UNKNOWN\n'
        self.manifest['legacy.csv']['sha256'] = sha(self.raw['legacy.csv'])
        self.anchors['expected_manifest_sha256'] = sha(canonical(self.manifest))
        self.write_inputs()
        with self.assertRaisesRegex(Invalid, 'unusable preset'):
            self.review()
        self.assertFalse(self.out.exists())

    def test_ranking_excess_and_duplicate_charges_not_present_as_legal(self):
        rows = load(self.raw['rankings-1500.json'])
        rows[0]['moveset'] = ['F', 'X', 'Y', 'X']
        rows[1]['moveset'] = ['F', 'X', 'X']
        self.raw['rankings-1500.json'] = canonical(rows)
        self.manifest['rankings-1500.json']['sha256'] = sha(self.raw['rankings-1500.json'])
        self.anchors['expected_manifest_sha256'] = sha(canonical(self.manifest))
        self.write_inputs()
        stage = self.review()
        league = load(stage.candidate)['leagues'][0]
        self.assertEqual(league['rows'], [])
        self.assertEqual(league['unavailable'], ['a', 'b'])
        self.assertEqual(load(stage.proposed_receipt)['coverage']['rank_unavailable_reasons']['1500'],
                         {'a': 'moveset_shape', 'b': 'duplicate_charged'})


if __name__ == '__main__':
    unittest.main()
