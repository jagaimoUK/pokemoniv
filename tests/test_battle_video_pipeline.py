"""One generated MP4 feeds all three offline commands without manual conversion."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_battle_video_infer import GAMEMASTER, scenario, window
from test_battle_video_measure import FIELDS, HEIGHT, WIDTH, synthetic_frame, synthetic_profile

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(all(shutil.which(tool) for tool in ("node", "ffmpeg", "ffprobe")),
                     "requires local Node and FFmpeg")
class PipelineTests(unittest.TestCase):
    def test_bars_feed_both_tools_without_timestamp_conversion(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            profile = synthetic_profile()
            (folder / "profile.json").write_text(json.dumps(profile))
            for name, values in (("before", (1, 1, 0, 0)),
                                 ("after", (158 / 164, 190 / 196, 9 / 35, 9 / 55))):
                pixels = synthetic_frame(profile, dict(zip(FIELDS, values)))
                (folder / f"{name}.ppm").write_bytes(f"P6\n{WIDTH} {HEIGHT}\n255\n".encode() + pixels)
            subprocess.run(["ffmpeg", "-v", "error", "-loop", "1", "-framerate", "20", "-t", "1.5",
                            "-i", "before.ppm", "-loop", "1", "-framerate", "20", "-t", "0.2",
                            "-i", "after.ppm", "-filter_complex_threads", "1", "-filter_complex",
                            "[0:v][1:v]concat=n=2:v=1:a=0", "-c:v", "libx264rgb", "-crf", "0",
                            "-threads", "1", "synthetic.mp4"], cwd=folder, capture_output=True, check=True)
            spec = scenario(window())
            spec.update(hp_tolerance=.018, charge_tolerance=.016)
            (folder / "scenario.json").write_text(json.dumps(spec))

            def cli(script, *args):
                proc = subprocess.run([sys.executable, str(ROOT / "tools" / script), *args], cwd=folder,
                                      capture_output=True)
                self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))

            cli("battle_video_measure.py", "synthetic.mp4", "--profile", "profile.json",
                "--output-dir", "measurements")
            observations = "measurements/observations.json"
            cli("battle_video_infer.py", observations, "scenario.json", "--gm", str(GAMEMASTER),
                "--output", "inference.json")
            cli("battle_video_features.py", "synthetic.mp4", "--start-ms", "1350",
                "--end-ms", "1600", "--observations-json", observations, "--output", "features.json")
            inference = json.loads((folder / "inference.json").read_text())
            self.assertEqual(inference["windows"][0]["inference"]["self"]["candidate_counts"], [3])
            self.assertFalse(inference["eligible_for_automatic_training"])
            features = json.loads((folder / "features.json").read_text())
            self.assertEqual(features["audio"]["status"], "no_track")
            changes = features["bar_alignment"]["changes"]
            self.assertIn([1450000, 1500000], [c["witness_window_us"] for c in changes])


if __name__ == "__main__":
    unittest.main()
