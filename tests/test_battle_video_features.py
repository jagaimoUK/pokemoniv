import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from array import array
from unittest.mock import patch

from tools.battle_video_features import analyse, audio_features, get_audio

CLI = Path(__file__).resolve().parents[1] / "tools" / "battle_video_features.py"


class AudioTimelineTests(unittest.TestCase):
    def test_gap_never_creates_an_onset_or_fills_missing_cells(self):
        def info(n, t):
            return (f"[Parsed_ashowinfo_2 @ synthetic] n:{n} pts:{t} "
                    "fmt:s16 channels:1 chlayout:mono rate:48000 nb_samples:1920")

        # Each 40 ms decoded frame splits into two 20 ms observations. A
        # silence-to-audio transition across a 60 ms missing region is not a cue.
        log = "\n".join((info(0, 1_000_000), info(1, 1_100_000)))
        pcm = array("h", [0] * 1920 + [16_000] * 1920)
        output = audio_features(log, pcm, 1_000_000, 0, 150_000)
        self.assertEqual(output["status"], "present")
        self.assertEqual([x["t_us"] for x in output["frames"]], [0, 20_000, 100_000, 120_000])
        self.assertTrue(output["frames"][2]["gap_before"])
        self.assertEqual(output["candidates_t_us"], [])
        self.assertEqual(audio_features(log, pcm[:-1], 1_000_000, 0, 150_000)["status"], "failed")
        self.assertEqual(audio_features(info(0, "NOPTS"), array("h"),
                                        1_000_000, 0, 150_000)["status"], "failed")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires local FFmpeg")
class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.active = cls.folder / "active.mp4"
        cls.no_track = cls.folder / "no_track.mp4"
        cls.silent = cls.folder / "silent.mp4"
        video = "color=black:size=96x160:rate=25:duration=1.8"
        effects = (
            "drawbox=x=0:y=0:w=70:h=100:color=white:t=fill:enable='between(t,0.60,0.76)',"
            "drawbox=x=30:y=40:w=50:h=90:color=white:t=fill:enable='between(t,0.68,0.88)',"
            "select='not(eq(n,17)+eq(n,18)+eq(n,26))'"
        )
        audio = ("aevalsrc=0.6*sin(2*PI*480*t)*between(t\\,0.08\\,0.28):s=48000:d=0.4")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", video, "-itsoffset", "0.6",
                        "-f", "lavfi", "-i", audio, "-vf", effects, "-fps_mode", "passthrough",
                        "-c:v", "mpeg4", "-c:a", "aac", str(cls.active)], check=True)
        for extras, target in (
            (["-an"], cls.no_track),
            (["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=1.8", "-map", "0:v:0", "-map",
              "1:a:0", "-c:a", "aac"], cls.silent),
        ):
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(cls.active), *extras, "-c:v", "copy",
                            str(target)], check=True)

    def test_audio_states_and_absent_window(self):
        for path, state in ((self.no_track, "no_track"), (self.silent, "silent"),
                            (self.active, "present")):
            with self.subTest(state=state):
                self.assertEqual(analyse(path, 0, 1400)["audio"]["status"], state)
        self.assertEqual(analyse(self.active, 1200, 1400)["audio"]["status"], "no_samples_in_window")
        with patch("tools.battle_video_features.run", side_effect=OSError):
            self.assertEqual(get_audio(self.active, [{"codec_type": "audio"}], 0, 0, 100000)["status"],
                             "failed")

    def test_vfr_offsets_and_unverified_overlapping_effects(self):
        result = analyse(self.active, 480, 1000)
        times = [v["t_us"] for v in result["video"]]
        self.assertEqual(times[0], 480000)
        self.assertTrue(all(t < 1_000_000 for t in times))
        deltas = {b - a for a, b in zip(times, times[1:])}
        self.assertEqual(deltas, {40000, 120000})
        self.assertGreaterEqual(sum(row["visual_candidate"] for row in result["video"]), 2)
        self.assertTrue(any(row["video_t_us"] == 600000 and
                            any(50000 <= d <= 120000 for d in row["audio_minus_video_us"])
                            for row in result["coincidences"]), result)
        self.assertTrue(all(row["status"] == "unverified_coincidence" for row in result["coincidences"]))
        self.assertEqual(result["label_metadata"]["verification"], "unverified")
        self.assertIsNone(result["label_metadata"]["move_id"])

    def test_repeatable_cli_native_frames_and_input_protection(self):
        original = hashlib.sha256(self.active.read_bytes()).digest()
        outputs = [self.folder / f"run_{i}.json" for i in range(2)]
        for i, output in enumerate(outputs):
            command = [sys.executable, str(CLI), str(self.active), "--start-ms", "480", "--end-ms",
                       "1000", "--output", str(output), "--bgm", "absent"]
            if i == 0:
                command += ["--frames-dir", str(self.folder / "frames")]
            subprocess.run(command, check=True)
        self.assertEqual(outputs[0].read_bytes(), outputs[1].read_bytes())
        frames = json.loads((self.folder / "frames/timestamps.json").read_text())
        rows = json.loads(outputs[0].read_text())["video"]
        self.assertEqual([r["t_us"] for r in frames], [r["t_us"] for r in rows])
        self.assertEqual(len(frames), len(list((self.folder / "frames").glob("*.png"))))
        self.assertEqual(hashlib.sha256(self.active.read_bytes()).digest(), original)
        same_path = subprocess.run(
            [sys.executable, str(CLI), str(self.active), "--start-ms", "0", "--end-ms", "1000",
             "--output", str(self.active)], capture_output=True)
        self.assertEqual(same_path.returncode, 2)
        self.assertEqual(hashlib.sha256(self.active.read_bytes()).digest(), original)

    def test_bar_alignment_keeps_uncertainty_and_rejects_occlusion(self):
        samples = {"schema": "battle_video_observations_v1", "frames": [
            {"t_ms": 560, "raw": {"self_hp": .9}, "quality_flags": []},
            {"t_ms": 600, "raw": {"self_hp": .8}, "quality_flags": []},
            {"t_ms": 640, "raw": {"self_hp": .6}, "quality_flags": ["occluded"]},
            {"t_ms": 760, "raw": {"self_hp": .5}, "quality_flags": []},
        ]}
        alignment = analyse(self.active, 480, 1000, observations=samples)["bar_alignment"]
        self.assertEqual(len(alignment["changes"]), 1)
        match = alignment["changes"][0]
        self.assertEqual(match["witness_window_us"], [560000, 600000])
        self.assertIn(0, match["visual_minus_observation_us"])
        self.assertTrue(any(50000 <= d <= 120000 for d in match["audio_minus_observation_us"]))
        self.assertEqual(alignment["status"], "unverified_coincidences_not_move_labels")

    def test_metadata_never_asserts_labels_and_rejects_invalid(self):
        result = analyse(self.no_track, 0, 200, metadata={
            "move_id": "SCRATCH", "form_id": "synthetic_form", "gm_version": "synthetic-v1",
            "label_source": "fixture-tag", "confidence": .5,
        })
        self.assertEqual(result["label_metadata"]["move_id"], "SCRATCH")
        self.assertEqual(result["label_metadata"]["verification"], "unverified")
        with self.assertRaises(ValueError):
            analyse(self.no_track, 0, 200, metadata={"verification": "verified"})
        with self.assertRaises(ValueError):
            analyse(self.no_track, 0, 200, metadata={"confidence": 2})
        with self.assertRaises(ValueError):
            analyse(self.no_track, 200, 200)


if __name__ == "__main__":
    unittest.main()
