"""Test-only atomic compare/replace proof; NOT a catalog publication entry point.

Only temporary fixture data are written. No trusted authorization provider
is implemented. Receipt equality here demonstrates binding, not authority.
"""
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

try:
    import fcntl
except ImportError:
    fcntl = None

from tools.stage_flashcard_catalog import prepare_stage, verify_reviewed_stage
from tools.verify_flashcard_catalog import Invalid, canonical, load, sha
from test_flashcard_publisher_coverage import make_fixture, finalize


class UncertainDurability(OSError):
    """Replacement visible, directory fsync failed; inspect instead of retrying."""


def _write_all(fp, data):
    fp.write(data)


def _fixture_atomic_replace(target, stage, raw, manifest, receipt, digest,
                            write_all=_write_all):
    """Prototype only, reachable from this test module, with synthetic review data."""
    # Lock lives independently of the replaced inode. No production lock or
    # runtime API is wired to this prototype. Only cooperative writers count.
    lock_path = target.with_name(target.name + '.lock')
    with lock_path.open('a+b') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        previous = target.read_bytes()
        verify_reviewed_stage(stage, previous, raw, manifest,
                              independently_reviewed_receipt=receipt,
                              expected_reviewed_receipt_sha256=digest)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent,
                    prefix=target.name + '.', suffix='.tmp', delete=False) as fp:
                temporary = Path(fp.name)
                write_all(fp, stage.candidate)
                fp.flush()
                os.fsync(fp.fileno())
            # Read back exact temporary bytes before replacing; short/silent
            # writes are not verification success.
            if temporary.read_bytes() != stage.candidate:
                raise Invalid('incomplete candidate write')
            # Detect a non-cooperating writer before replacement, but do not
            # claim this check provides an atomic CAS against such a writer.
            if target.read_bytes() != previous:
                raise Invalid('baseline changed before fixture replacement')
            os.replace(temporary, target)
            try:
                parent_fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(parent_fd)
                finally:
                    os.close(parent_fd)
            except OSError as exc:
                raise UncertainDurability('replace completed; directory durability unconfirmed') from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


@unittest.skipUnless(fcntl is not None and hasattr(os, 'O_DIRECTORY'),
                     'POSIX atomic replacement proof only')
class PublishFixtureTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.target = self.root / 'fixture-catalog.json'
        self.raw, self.manifest, self.previous = make_fixture()
        self.target.write_bytes(self.previous)
        self.a = self.stage('2026-12-25')
        self.b = self.stage('2026-12-26')

    def stage(self, retrieved):
        val = load(self.previous)
        val['retrieved'] = retrieved
        return prepare_stage(finalize(val), self.previous, self.raw, self.manifest,
                             expected_previous_sha256=sha(self.previous),
                             expected_manifest_sha256=sha(canonical(self.manifest)))

    def replace(self, stage, **changes):
        # Known synthetic expected digest only; not an actual review approval.
        evidence = dict(receipt=stage.proposed_receipt,
                        digest=sha(stage.proposed_receipt)) | changes
        return _fixture_atomic_replace(self.target, stage, self.raw, self.manifest, **evidence)

    def assert_no_temp(self):
        self.assertEqual(list(self.root.glob('*.tmp')), [])

    def test_stale_baseline_refused(self):
        self.target.write_bytes(self.b.candidate)
        with self.assertRaisesRegex(Invalid, 'stale previous'):
            self.replace(self.a)
        self.assertEqual(self.target.read_bytes(), self.b.candidate)
        self.assert_no_temp()

    def test_receipt_substitution_refused(self):
        with self.assertRaisesRegex(Invalid, 'independent receipt anchor'):
            self.replace(self.a, receipt=self.b.proposed_receipt)
        # Even with a matching digest, a different candidate receipt fails.
        with self.assertRaisesRegex(Invalid, 'reviewed bytes differ'):
            self.replace(self.a, receipt=self.b.proposed_receipt,
                         digest=sha(self.b.proposed_receipt))
        self.assertEqual(self.target.read_bytes(), self.previous)
        self.assert_no_temp()

    def test_two_competing_candidates_only_one_succeeds(self):
        start = threading.Barrier(2)
        results = []
        def compete(stage):
            try:
                start.wait(timeout=3)
                self.replace(stage)
                results.append(('success', stage.candidate))
            except BaseException as exc:
                results.append(('error', exc))
        threads = [threading.Thread(target=compete, args=(stage,)) for stage in (self.a, self.b)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
            self.assertFalse(t.is_alive())
        success = [v for status, v in results if status == 'success']
        failure = [v for status, v in results if status == 'error']
        self.assertEqual(len(success), 1)
        self.assertEqual(len(failure), 1)
        self.assertIsInstance(failure[0], Invalid)
        self.assertIn('stale previous', str(failure[0]))
        self.assertEqual(self.target.read_bytes(), success[0])
        self.assert_no_temp()

    def test_reader_never_sees_partial_candidate(self):
        halfway = threading.Event()
        finish = threading.Event()
        errors = []
        def split_write(fp, data):
            mid = len(data) // 2
            fp.write(data[:mid])
            fp.flush()
            halfway.set()
            if not finish.wait(timeout=3):
                raise TimeoutError('fixture writer gate')
            fp.write(data[mid:])
        def run():
            try:
                self.replace(self.a, write_all=split_write)
            except BaseException as exc:
                errors.append(exc)
        writer = threading.Thread(target=run)
        writer.start()
        try:
            self.assertTrue(halfway.wait(timeout=3))
            # Existing reader has old inode; fresh reader must also see full old
            # bytes during partial write of the candidate's separate file.
            with self.target.open('rb') as open_reader:
                prefix = open_reader.read(10)
                self.assertEqual(self.target.read_bytes(), self.previous)
                finish.set()
                writer.join(timeout=5)
                self.assertFalse(writer.is_alive())
                self.assertEqual(prefix + open_reader.read(), self.previous)
            self.assertEqual(self.target.read_bytes(), self.a.candidate)
            self.assertEqual(errors, [])
        finally:
            finish.set()
            writer.join(timeout=5)
        self.assert_no_temp()

    def test_mid_write_failure_preserves_previous(self):
        def interrupted_write(fp, data):
            fp.write(data[:10])
            fp.flush()
            raise OSError('synthetic mid-write failure')
        with self.assertRaisesRegex(OSError, 'mid-write'):
            self.replace(self.a, write_all=interrupted_write)
        self.assertEqual(self.target.read_bytes(), self.previous)
        self.assert_no_temp()

    def test_silent_short_write_preserves_previous(self):
        def short_write(fp, data):
            fp.write(data[:10])
        with self.assertRaisesRegex(Invalid, 'incomplete candidate write'):
            self.replace(self.a, write_all=short_write)
        self.assertEqual(self.target.read_bytes(), self.previous)
        self.assert_no_temp()

    def test_detects_out_of_band_baseline_change_before_replace(self):
        def overwrite_fixture(fp, data):
            fp.write(data)
            self.target.write_bytes(self.b.candidate)
        with self.assertRaisesRegex(Invalid, 'baseline changed before'):
            self.replace(self.a, write_all=overwrite_fixture)
        self.assertEqual(self.target.read_bytes(), self.b.candidate)
        self.assert_no_temp()

    def test_replace_failure_preserves_previous(self):
        with patch('os.replace', side_effect=OSError('synthetic replace failure')):
            with self.assertRaisesRegex(OSError, 'replace failure'):
                self.replace(self.a)
        self.assertEqual(self.target.read_bytes(), self.previous)
        self.assert_no_temp()

    def test_post_replace_durability_failure_is_not_clean_rollback(self):
        real_fsync = os.fsync
        # fstat is portable across POSIX systems; avoid assuming procfs.
        import stat
        def fail_directory_only(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError('synthetic directory fsync failure')
            return real_fsync(fd)
        with patch('os.fsync', side_effect=fail_directory_only):
            with self.assertRaisesRegex(UncertainDurability, 'durability unconfirmed'):
                self.replace(self.a)
        self.assertEqual(self.target.read_bytes(), self.a.candidate)
        self.assert_no_temp()
        # A retry tied to the old baseline is stale, not an implicit recovery.
        with self.assertRaisesRegex(Invalid, 'stale previous'):
            self.replace(self.a)


if __name__ == '__main__':
    unittest.main()
