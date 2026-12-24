"""Run the small isolated JS contract within the existing party-builder test job."""
import shutil
import subprocess
import unittest
from pathlib import Path

class SpectatorUIContract(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_js_contract(self):
        result=subprocess.run(["node",str(Path(__file__).with_name("test_party_spectator_ui.cjs"))],
             capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
