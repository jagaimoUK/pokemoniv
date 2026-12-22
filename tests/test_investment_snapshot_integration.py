import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pvpoke_meta_investment_source as target
from pvpoke_data_snapshot import COMMIT, snapshot_metadata


class InvestmentSnapshotIntegration(unittest.TestCase):
    def setUp(self):
        target.load_context.cache_clear()
        target.previous_moves.cache_clear()
        self.addCleanup(target.load_context.cache_clear)
        self.addCleanup(target.previous_moves.cache_clear)
        self.tmp = self.enterContext(TemporaryDirectory())
        self.root = Path(self.tmp)
        # Test both loader modes explicitly, independent of the image's ENV.
        self.enterContext(patch.dict("os.environ", {"PVP_META_INVESTMENT_BUNDLED_ONLY": "0"}))
        self.enterContext(patch.object(target, "RUNTIME_SEED", self.root/"test-image-seed"))
        self.main = self.root / 'gamemaster.json'
        self.main.write_bytes(b'unchanged-default-runtime')
        self.source = {}
        self.payloads = {}
        for mode, commit, energy in [('current', 'a' * 40, 9), ('previous', 'b' * 40, 8)]:
            data = json.dumps({'moves': [{'moveId': 'FIXTURE_MOVE', 'energy': energy}], 'pokemon': []}).encode()
            self.source[mode] = {'commit': commit, 'files': {'gamemaster.json': ['data/gamemaster.json', hashlib.sha256(data).hexdigest()]}}
            self.payloads[f'https://raw.githubusercontent.com/pvpoke/pvpoke/{commit}/src/data/gamemaster.json'] = data
            cpms = ('var cpms = [' + ', '.join(['0.5'] * 100) + '];').encode()
            self.source[mode]['files']['Pokemon.js'] = ['js/pokemon/Pokemon.js', hashlib.sha256(cpms).hexdigest()]
            self.payloads[f'https://raw.githubusercontent.com/pvpoke/pvpoke/{commit}/src/js/pokemon/Pokemon.js'] = cpms
        self.fetch = self.enterContext(patch.object(target.engine, 'urlget', side_effect=self.payloads.__getitem__))
        self.enterContext(patch.object(target, 'manifest', return_value=self.source))

    def test_current_and_previous_use_distinct_assets_and_reuse_verified_files(self):
        _, _, _, game = target.load_context(self.root)
        _, moves = target.previous_moves(self.root)
        self.assertEqual(game.moves['FIXTURE_MOVE']['energy'], 9)
        self.assertEqual(moves['FIXTURE_MOVE']['energy'], 8)
        self.assertEqual(game.source_version, self.source['current']['commit'])
        self.assertEqual(self.fetch.call_count, 4)
        target.load_context.cache_clear()
        target.previous_moves.cache_clear()
        target.load_context(self.root)
        target.previous_moves(self.root)
        self.assertEqual(self.fetch.call_count, 4)
        self.assertEqual(self.main.read_bytes(), b'unchanged-default-runtime')
        self.assertEqual(snapshot_metadata()['source_commit'], COMMIT)

    def test_hash_mismatch_never_persists_download_or_mutates_default(self):
        self.fetch.side_effect = lambda url: b'bad'
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            target.load_context(self.root)
        self.assertEqual(self.main.read_bytes(), b'unchanged-default-runtime')
        self.assertEqual(list((self.root / 'meta_investment_data').rglob('gamemaster.json')), [])

    def test_bundled_snapshots_boot_without_upstream(self):
        with patch.object(target, "RUNTIME_SEED", self.root/"image_seed"):
            target.seed_snapshots(self.fetch)
            self.assertEqual(self.fetch.call_count, 4)
            self.fetch.reset_mock()
            with patch.dict("os.environ", {"PVP_META_INVESTMENT_BUNDLED_ONLY": "1"}):
                _, _, _, game = target.load_context(self.root/"empty_volume")
                _, moves = target.previous_moves(self.root/"empty_volume")
                self.assertEqual(game.moves["FIXTURE_MOVE"]["energy"], 9)
                self.assertEqual(moves["FIXTURE_MOVE"]["energy"], 8)
            self.fetch.assert_not_called()

    def test_bundled_only_rejects_missing_or_bad_seed_without_upstream(self):
        with (patch.object(target, "RUNTIME_SEED", self.root/"image_seed"),
              patch.dict("os.environ", {"PVP_META_INVESTMENT_BUNDLED_ONLY": "1"})):
            broken = target.RUNTIME_SEED / self.source["current"]["commit"]
            broken.mkdir(parents=True)
            (broken/"gamemaster.json").write_bytes(b"broken")
            with self.assertRaisesRegex(OSError, "reference is missing or invalid"):
                target.load_context(self.root/"empty_volume")
        self.fetch.assert_not_called()
        self.assertEqual(self.main.read_bytes(), b"unchanged-default-runtime")
