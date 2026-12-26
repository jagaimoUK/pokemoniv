"""One generated MP4 feeds all three offline commands without manual conversion."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from array import array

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
            data = json.loads((folder/observations).read_text())
            plan = dict(schema="battle_video_segments_v1", local_processing_permitted=True,
                        source_identity=data["source_identity"],
                        segments=[["match",0,500],["non_battle",500,1060],["match",1060,1700]])
            (folder/"segments.json").write_text(json.dumps(plan))
            bounded = dict(data, options=dict(data["options"],end_ms=1700))
            (folder/"bounded.json").write_text(json.dumps(bounded))
            cli("battle_video_stream.py","bounded.json","segments.json","--output-dir","reviews")
            second = json.loads((folder/"reviews/game-02.json").read_text())
            self.assertEqual(second["clock"][3], 1060000)
            self.assertEqual(second["points"][0][2], 40000)
            self.assertEqual(second["points"][0][1], data["frames"][22]["pts"])
            self.assertEqual(len(list((folder/"reviews").glob("game-*.json"))), 2)
            from battle_video_stream import split
            for bad in (dict(local_processing_permitted=False),dict(source_identity={}),
                        dict(segments=[["match",0,600],["match",500,1700]])):
                with self.assertRaises(ValueError):
                    split(bounded,dict(plan,**bad))
            practice = dict(source_identity=data["source_identity"], end_pts=data["frames"][30]["pts"],
                            initial=dict(self=dict(hp=158,energy=9,shields=1),
                                         opponent=dict(hp=190,energy=11,shields=1)))
            (folder/"practice.json").write_text(json.dumps(practice))
            members = json.loads((ROOT/"tests/fixtures/strategy_rows.json").read_text())[:6]
            members[0]["fast"] = "WATER_GUN"
            for member in members:
                member["energy_points"] = 0
            stamps = [data["frames"][i]["pts"] for i in (0,10,20,30)]
            team = dict(source_identity=data["source_identity"], start_pts=stamps[0],
                        teams=[[members[i] for i in slots] for slots in ([0,1,4],[2,3,5])],
                        reserves=[members[i] for i in (2,3,5)], shields=[1,1],
                        steps=[[stamps[1],["fast","wait"],"fast"],[stamps[2],"fast","wait"],
                               [stamps[3],"fast","wait"]])
            (folder/"team.json").write_text(json.dumps(team))
            cli("battle_video_review.py", observations, "--scenario", "scenario.json", "--gm", str(GAMEMASTER),
                "--practice", "practice.json",
                "--team", "team.json",
                "--output", "review.json")
            review = json.loads((folder / "review.json").read_text())
            self.assertEqual(review["windows"][0][3][1], [3])
            self.assertEqual(review["practice"][0], 30)
            self.assertEqual(review["practice"][3], [["opponent_ko_win",47,12],["opponent_ko_win",37,None]])
            from pvpoke_battle_video_team import calculate
            raw = GAMEMASTER.read_bytes()
            partial = calculate(review,10,raw=raw)
            self.assertEqual(len(partial["options"]), 2, partial)
            result = calculate(review,30,raw=raw)
            self.assertEqual(result["status"], "ok", result)
            only, = result["options"]
            self.assertEqual(only["hits"],[3,1])
            self.assertEqual(only["sides"][0]["team"][0][1:4],[158,164,9])
            auto = dict(team,end_pts=stamps[-1])
            del auto["steps"]
            (folder/"auto.json").write_text(json.dumps(auto))
            cli("battle_video_review.py", observations, "--scenario", "scenario.json", "--gm", str(GAMEMASTER),
                "--team", "auto.json", "--output", "auto-review.json")
            inferred = json.loads((folder/"auto-review.json").read_text())
            self.assertEqual(inferred["team"]["steps"],[[i,None,None] for i in (10,20,30)])
            self.assertEqual(calculate(inferred,30,raw=raw)["options"][0]["actions"],only["actions"])
            replay = calculate(review,30,only["id"],["switch_1"],True,raw=raw)
            self.assertEqual(replay["state"]["active"],1,replay)
            self.assertEqual(replay["state"]["switch_ms"],45000)
            self.assertEqual(replay["state"]["own"][0]["energy"],9)
            self.assertIsNotNone(replay["outcome"])
            from pvpoke_battle_video_review import validate
            import copy
            invalid = copy.deepcopy(review)
            invalid["practice"][1][5] = 1000
            with self.assertRaises(ValueError):
                validate(invalid)
            self.assertEqual(review["points"][review["windows"][0][1]][2], 1500000)
            self.assertNotIn("sha256", json.dumps(review))
            self.assertEqual(review["engine"][0], inference["gamemaster_sha256"])
            if os.getenv("EXPORT_SYNTHETIC_REVIEW"):
                with Path(os.environ["EXPORT_SYNTHETIC_REVIEW"]).open("x") as output:
                    json.dump(review, output)
                with Path(os.environ["EXPORT_SYNTHETIC_REVIEW"]).with_suffix(".mp4").open("xb") as video:
                    video.write((folder / "synthetic.mp4").read_bytes())
            self.assertEqual(inference["windows"][0]["inference"]["self"]["candidate_counts"], [3])
            self.assertFalse(inference["eligible_for_automatic_training"])
            features = json.loads((folder / "features.json").read_text())
            self.assertEqual(features["audio"]["status"], "no_track")
            changes = features["bar_alignment"]["changes"]
            self.assertIn([1450000, 1500000], [c["witness_window_us"] for c in changes])


    def test_one_turn_truth_with_independent_audio_and_false_visual_cues(self):
        # Pinned synthetic GM: Water Gun gives 3 energy/landed turn and
        # Azumarill's Bubble lands once at turn 3. Truth is defined before analysis.
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            profile = synthetic_profile()
            profile["excluded_ranges_ms"] = [{"start_ms": 1750, "end_ms": 2250, "reason": "switch"}]
            (folder / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
            hit_ms = (500, 1000, 1500)
            audio_ms = tuple(t + 80 for t in hit_ms)
            fps, duration_ms, sample_rate = 20, 2650, 48000

            def values(t):
                own_hits = sum(t >= h for h in hit_ms)
                return (1 if t < 1500 else 158 / 164, (196 - 2 * own_hits) / 196,
                        3 * own_hits / 35, 3 * own_hits / 55)

            # One 50 ms flash at each hit and one non-battle flash. Both rising
            # and falling edges may cause candidate detections, not move labels.
            flashes = (*hit_ms, 2350)
            cached = {}
            with (folder / "frames.rgb").open("wb") as output:
                for t in range(0, duration_ms, 1000 // fps):
                    state = (values(t), t in flashes, 1750 <= t < 2250)
                    if state not in cached:
                        image = synthetic_frame(profile, dict(zip(FIELDS, state[0])),
                                                cover=("opponent_hp", .2, .8) if state[2] else None)
                        if state[1]:
                            for y in range(235, 565):
                                start = (y * WIDTH + 16) * 3
                                image[start:start + 328 * 3] = b"\xff" * (328 * 3)
                        cached[state] = image
                    output.write(cached[state])
            with wave.open(str(folder / "sound.wav"), "wb") as sound:
                sound.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
                wave_samples = array("h", (int(16000 * math.sin(2 * math.pi * 480 * i / sample_rate))
                                           if any(t <= i * 1000 / sample_rate < t + 90
                                                  for t in (*audio_ms, 2420))
                                           else 0 for i in range(duration_ms * sample_rate // 1000)))
                if sys.byteorder != "little":
                    wave_samples.byteswap()
                sound.writeframes(wave_samples.tobytes())
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error",
                            "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size",
                            f"{WIDTH}x{HEIGHT}", "-framerate", str(fps), "-i", "frames.rgb",
                            "-i", "sound.wav", "-c:v", "libx264rgb", "-crf", "0", "-threads", "1",
                            "-c:a", "alac", "synthetic.mp4"], cwd=folder, capture_output=True, check=True)
            source = folder / "synthetic.mp4"
            source_digest = hashlib.sha256(source.read_bytes()).digest()
            spec = scenario(window(), window(a=1750, b=2250, turns=1),
                            window(a=2500, b=2550, turns=3))
            spec.update(hp_tolerance=.009, charge_tolerance=.016)
            (folder / "scenario.json").write_text(json.dumps(spec), encoding="utf-8")

            timings = {}
            def cli(stage, *args):
                start = time.perf_counter()
                result = subprocess.run([sys.executable, str(ROOT / "tools" / f"battle_video_{stage}.py"),
                                         *args], cwd=folder, capture_output=True, timeout=30)
                timings[stage] = round(time.perf_counter() - start, 3)
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

            cli("measure", "synthetic.mp4", "--profile", "profile.json", "--output-dir", "measurements")
            observed_path = "measurements/observations.json"
            cli("infer", observed_path, "scenario.json", "--gm", str(GAMEMASTER), "--output", "inference.json")
            cli("features", "synthetic.mp4", "--start-ms", "350", "--end-ms", "2600",
                "--observations-json", observed_path, "--output", "features.json", "--frames-dir", "frames")

            frames = json.loads((folder / observed_path).read_text())["frames"]
            errors = {name: [] for name in FIELDS}
            excluded_values = 0
            for row in frames:
                t = row["t_ms"]
                for field, expected in zip(FIELDS, values(t)):
                    measured = row["raw"][field]
                    if 1750 <= t < 2250:
                        self.assertIsNone(measured)
                        excluded_values += 1
                    else:
                        self.assertIsNotNone(measured, (t, field, row["quality_flags"]))
                        errors[field].append(abs(measured - expected))
            self.assertEqual((sum(map(len, errors.values())), excluded_values), (172, 40))
            self.assertLessEqual(max(max(v) for v in errors.values()), .016)

            inferred = json.loads((folder / "inference.json").read_text())
            self.assertFalse(inferred["eligible_for_automatic_training"])
            summaries = [row["inference"]["self"] for row in inferred["windows"]]
            self.assertEqual([(x["status"], x["candidate_counts"]) for x in summaries],
                             [("conditional_unique", [3]), ("unresolved", [0, 1]), ("contradiction", [])])
            self.assertEqual(inferred["windows"][0]["inference"]["opponent"]["candidate_counts"], [1])

            features = json.loads((folder / "features.json").read_text())
            self.assertEqual(features["audio"]["status"], "present")
            self.assertEqual(features["label_metadata"]["verification"], "unverified")
            self.assertTrue(all(x["status"] == "unverified_coincidence" for x in features["coincidences"]))
            frames_manifest = json.loads((folder / "frames/timestamps.json").read_text())
            self.assertEqual([x["t_us"] for x in frames_manifest], [x["t_us"] for x in features["video"]])
            charge_witnesses = [x["witness_window_us"] for x in features["bar_alignment"]["changes"]
                                if x["metric"] == "self_charge_1"]
            self.assertEqual(charge_witnesses, [[(t - 50) * 1000, t * 1000] for t in hit_ms])

            visual = [x["t_us"] for x in features["video"] if x["visual_candidate"]]
            audio = features["audio"]["candidates_t_us"]

            def compare(expected_ms, actual_us, tolerance_us):
                unmatched = list(actual_us)
                errors_us, missed = [], 0
                for expected in expected_ms:
                    expected_us = expected * 1000
                    nearest = min(unmatched, key=lambda t: abs(t - expected_us), default=None)
                    if nearest is None or abs(nearest - expected_us) > tolerance_us:
                        missed += 1
                        continue
                    unmatched.remove(nearest)
                    errors_us.append(abs(nearest - expected_us))
                return errors_us, missed, len(unmatched)

            visual_error, visual_missed, visual_extra = compare(hit_ms, visual, 20_000)
            audio_error, audio_missed, audio_extra = compare(audio_ms, audio, 25_000)
            self.assertEqual((len(visual_error), visual_missed), (3, 0), visual)
            self.assertEqual((len(audio_error), audio_missed), (3, 0), audio)
            self.assertGreater(visual_extra, 0)
            self.assertGreater(audio_extra, 0)
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), source_digest)
            print("Synthetic pipeline only:", {
                "measured_values": sum(map(len, errors.values())), "excluded_values": excluded_values,
                "max_error_percentage_points": {k: round(100 * max(v), 3) for k, v in errors.items()},
                "one_turn_count_absolute_error": abs(3 - summaries[0]["candidate_counts"][0]),
                "visual": {"max_error_us": max(visual_error), "misses": visual_missed, "extra": visual_extra},
                "audio": {"max_error_us": max(audio_error), "misses": audio_missed, "extra": audio_extra},
                "local_cli_wall_seconds": timings,
            })


if __name__ == "__main__":
    unittest.main()
