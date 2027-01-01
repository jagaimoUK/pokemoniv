"""Use the repository's existing JS runtime; no media, API or browser needed."""
from pathlib import Path
import subprocess
import unittest


class BattleVideoBatchBridgeTests(unittest.TestCase):
    def test_batch_bridge_r01_input(self):
        result = subprocess.run(
            ["node", str(Path(__file__).with_name("test_battle_video_batch_bridge.cjs"))],
            capture_output=True, text=True, timeout=40, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"passes":20', result.stdout)

    def test_formal_wrapper_explicit_r01_save(self):
        result = subprocess.run(
            ["node", str(Path(__file__).with_name("test_battle_video_formal_ui.cjs"))],
            capture_output=True, text=True, timeout=40, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"passes":15', result.stdout)
