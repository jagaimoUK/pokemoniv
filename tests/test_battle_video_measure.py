"""Synthetic-only tests for video observables; no game frames or account data."""
import csv
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from tools.battle_video_measure import (
    FIELDS,
    measure_bins,
    measure_pixels,
    observations,
    samplers,
    validate_profile,
)

WIDTH, HEIGHT = 360, 800
FILL, YELLOW, EMPTY, OCCLUDED = (33, 220, 50), (225, 220, 28), (42, 42, 42), (66, 71, 220)
CLI = Path(__file__).resolve().parents[1] / "tools" / "battle_video_measure.py"


def synthetic_profile():
    pixel_specs = ((75, 95, 275, 109), (64, 150, 264, 164), (50, 590, 116, 656), (240, 590, 306, 656))
    result = {}
    for i, (x0, y0, x1, y1) in enumerate(pixel_specs):
        result[FIELDS[i]] = {
            "kind": "bar" if i < 2 else "arc",
            "roi": [x0 / WIDTH, y0 / HEIGHT, x1 / WIDTH, y1 / HEIGHT],
            "fill": [list(FILL), list(YELLOW)], "empty": [list(EMPTY)], "tolerance": 21,
        }
        if i >= 2:
            result[FIELDS[i]].update(radius_fraction=0.8, samples=100)
    return {"fields": result}


def synthetic_frame(profile, values, changed_color=False, cover=None, width=WIDTH, height=HEIGHT):
    img = bytearray(bytes(OCCLUDED) * width * height)
    for label, spec in profile["fields"].items():
        x0, y0, x1, y1 = spec["roi"]
        l, t, r, b = round(x0 * width), round(y0 * height), round(x1 * width), round(y1 * height)
        filled = bytes(YELLOW if changed_color else FILL)
        cx, cy = (l + r - 1) / 2, (t + b - 1) / 2
        radius = min(r - l, b - t) / 2 * spec.get("radius_fraction", 0.8)
        for y in range(t, b):
            for x in range(l, r):
                if spec["kind"] == "bar":
                    fraction = (x - l + .5) / (r - l)
                else:
                    if abs(math.hypot(x - cx, y - cy) - radius) > 2.6:
                        continue
                    fraction = ((math.degrees(math.atan2(y - cy, x - cx)) + 90) % 360) / 360
                color = filled if fraction < values[label] else bytes(EMPTY)
                if cover and label == cover[0] and cover[1] <= fraction < cover[2]:
                    color = bytes(OCCLUDED)
                idx = (y * width + x) * 3
                img[idx:idx + 3] = color
    return img


class PixelMeasurementTests(unittest.TestCase):
    def test_known_bars_arcs_zero_full_and_palette_change_two_resolutions(self):
        profile = synthetic_profile()
        for width, height in ((360, 800), (720, 1600)):
            sample = samplers(validate_profile(profile)[0], width, height)
            for expected in ((0.7, 0.52, 0.35, 0.63), (0.12, 0.27, 1, 0), (1, 0, 0.18, 0.81)):
                vals = dict(zip(FIELDS, expected))
                for state in (False, True):
                    image = synthetic_frame(profile, vals, state, width=width, height=height)
                    data, flags, _ = measure_pixels(image, sample)
                    for key, value in vals.items():
                        self.assertLessEqual(abs(data[key] - value), 0.02, (key, value, data[key]))
                    if expected[2] == 1:
                        self.assertIn("self_charge_1:full_lower_bound_only", flags)

    def test_occluded_boundary_small_and_large_and_nonmonotone(self):
        profile = synthetic_profile()
        sample = samplers(validate_profile(profile)[0], WIDTH, HEIGHT)
        vals = dict(zip(FIELDS, (0.7, 0.52, 0.35, 0.63)))
        for low, high, flag in ((0.66, 0.74, "boundary_obscured"),
                                (0.1, 0.9, "obscured_or_unknown_color")):
            data, flags, _ = measure_pixels(synthetic_frame(profile, vals, cover=("self_hp", low, high)), sample)
            self.assertIsNone(data["self_hp"])
            self.assertIn("self_hp:" + flag, flags)
            self.assertAlmostEqual(data["opponent_hp"], vals["opponent_hp"])
        self.assertEqual(measure_bins([1] * 5 + [0, 1] + [0] * 10)[:2], (None, "nonmonotone_fill"))
        self.assertEqual(measure_bins([None] * 20)[:2], (None, "obscured_or_unknown_color"))
        self.assertEqual(measure_bins([1] * 20 + [None] + [0] * 79)[:2], (0.205, "minor_boundary_uncertainty"))
        self.assertEqual(measure_bins([1] * 99 + [None])[:2], (None, "boundary_obscured"))

    def test_bar_requires_a_unique_visible_outline_when_tracking(self):
        profile = synthetic_profile()
        profile["fields"]["self_hp"]["track_y"] = {
            "radius": .03, "rim": [[250, 250, 250]], "tolerance": 10}
        profile["fields"]["self_charge_1"] = {"kind": "arc", "unavailable": "not_visible"}
        vals = dict(zip(FIELDS, (.72, .52, .2, .63)))
        calibrated = synthetic_profile()
        coords = calibrated["fields"]["self_hp"]["roi"]
        calibrated["fields"]["self_hp"]["roi"] = [coords[0], coords[1] + .02, coords[2], coords[3] + .02]
        actual = synthetic_frame(calibrated, vals)
        for y in (110, 125):
            for x in range(75, 275):
                p = (y * WIDTH + x) * 3
                actual[p:p + 3] = b"\xfa\xfa\xfa"
        sample = samplers(validate_profile(profile)[0], WIDTH, HEIGHT)
        data, flags, _ = measure_pixels(actual, sample)
        self.assertAlmostEqual(data["self_hp"], .72)
        self.assertIn("self_charge_1:not_visible", flags)
        data, flags, _ = measure_pixels(synthetic_frame(calibrated, vals), sample)
        self.assertIsNone(data["self_hp"])
        self.assertIn("self_hp:missing_or_ambiguous_bar_outline", flags)

    def test_geometry_verified_hp_moves_and_ignores_half_outline(self):
        profile = synthetic_profile()
        profile["fields"]["self_hp"].update(
            track_y={"radius": .02, "rim": [[250] * 3], "tolerance": 10},
            track_x_offsets=[0, .0375], track_width_scales=[1, .8])
        shape = synthetic_profile()
        left, top, right, bottom = 89, 101, 249, 115
        shape["fields"]["self_hp"]["roi"] = [left/WIDTH, top/HEIGHT, right/WIDTH, bottom/HEIGHT]
        vals = dict(zip(FIELDS, (.75,.55,.3,.5)))
        image = synthetic_frame(shape, vals)
        frame = samplers(validate_profile(profile)[0], WIDTH, HEIGHT)
        def pixel(x, y):
            idx = (y*WIDTH+x)*3
            image[idx:idx+3] = bytes([250]*3)
        for j in (top-1, bottom):
            for i in range(left-1, right+1):
                pixel(i,j)
        self.assertIsNone(measure_pixels(image, frame)[0]["self_hp"])
        for i in (left-1,right):
            for j in range(top,bottom):
                pixel(i,j)
        self.assertAlmostEqual(measure_pixels(image, frame)[0]["self_hp"], .75)

    def test_vertical_gauge_depth_kept_out_of_energy_evidence(self):
        profile = synthetic_profile()
        key = "self_charge_1"
        profile["fields"][key]["kind"] = "vertical"
        img = bytearray(bytes(EMPTY) * WIDTH * HEIGHT)
        for y in range(623, 656):
            for x in range(50,116):
                idx = (y*WIDTH+x)*3
                img[idx:idx+3] = bytes(FILL)
        frame = samplers(validate_profile(profile)[0], WIDTH, HEIGHT)
        raw, flags, quality = measure_pixels(img, frame)
        self.assertIsNone(raw[key])
        self.assertEqual(quality[key]["display_depth_fraction"], .5)
        self.assertIn(f"{key}:vertical_depth_not_energy",flags)
        img[(627*WIDTH+50)*3:(647*WIDTH+116)*3] = bytes(OCCLUDED) * (20*WIDTH+66)
        self.assertIsNone(measure_pixels(img, frame)[2][key]["display_depth_fraction"])

    def test_vertical_cropped_saturation_not_reported_as_full(self):
        profile = synthetic_profile()
        key = "self_charge_1"
        profile["fields"][key].update(kind="vertical", depth_extent_y=[.70,.85],
                                       active_ranges_ms=[[40,70]])
        sc = samplers(validate_profile(profile)[0],WIDTH,HEIGHT)
        img = bytes(FILL) * WIDTH * HEIGHT
        self.assertIn(key + ":outside_calibrated_phase", measure_pixels(img,sc,70)[1])
        raw, flags, q = measure_pixels(img,sc,45)
        self.assertIsNone(raw[key])
        self.assertIsNone(q[key]["display_depth_fraction"])
        self.assertAlmostEqual(q[key]["display_depth_bounds"][0], .75)
        self.assertEqual(q[key]["display_depth_bounds"][1], 1)
        self.assertIn(key + ":cropped_depth_boundary", flags)

    def test_invalid_profiles_fail_before_decode(self):
        profile = synthetic_profile()
        profile["fields"]["self_hp"]["empty"] = profile["fields"]["self_hp"]["fill"]
        with self.assertRaisesRegex(ValueError, "overlap"):
            validate_profile(profile)
        profile = synthetic_profile()
        profile["excluded_ranges_ms"] = [
            {"start_ms": 0, "end_ms": 100, "reason": "charged_animation"},
            {"start_ms": 50, "end_ms": 70, "reason": "switch"},
        ]
        with self.assertRaisesRegex(ValueError, "overlap"):
            validate_profile(profile)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "local FFmpeg/FFprobe required")
class OfflineVideoCLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.profile = synthetic_profile()
        cls.profile_file = cls.root / "profile.json"
        cls.profile_file.write_text(json.dumps(cls.profile), encoding="utf-8")
        cls.source = cls.root / "vfr.mp4"
        plan = [(0.8, .7, .2, .15), (.76, .59, .35, .22), (.66, .46, .6, .4),
                (.56, .4, 1, .52), (.56, .4, 0, .52)]
        durations = (.04, .16, .04, .04, .12)
        concat_lines = []
        for i, data in enumerate(plan):
            name = f"f{i}.ppm"
            (cls.root / name).write_bytes(
                f"P6\n{WIDTH} {HEIGHT}\n255\n".encode() +
                synthetic_frame(cls.profile, dict(zip(FIELDS, data)), changed_color=(i > 1)))
            concat_lines += [f"file {name}", f"duration {durations[i]}"]
        (cls.root / "frames.txt").write_text("\n".join(concat_lines), encoding="utf-8")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "concat", "-safe", "1",
                        "-i", "frames.txt", "-fps_mode", "vfr", "-c:v", "libx264rgb", "-crf", "0",
                        "-threads", "1", "-output_ts_offset", "2", str(cls.source)],
                       cwd=cls.root, capture_output=True, check=True)

    def test_vfr_exact_gap_and_no_implicit_missing_frames(self):
        result = observations(self.source, self.profile)
        frames = result["frames"]
        self.assertGreater(result["video"]["first_video_pts"], 0)
        self.assertEqual([r["t_ms"] for r in frames], [0, 40, 200, 240, 280])
        self.assertEqual(result["video"]["decoded_frames"], 5)
        self.assertIn("source_pts_gap_candidate", frames[2]["quality_flags"])
        self.assertEqual(frames[2]["changes"], {})  # never compare across the PTS gap
        self.assertIn("self_charge_1:full_lower_bound_only", frames[3]["quality_flags"])
        self.assertLessEqual(abs(frames[3]["raw"]["self_hp"] - .56), .02)
        self.assertTrue(any(f["changes"] for f in frames))
        self.assertTrue(all(all(v is None for v in f["text_observations"].values()) for f in frames))

    def test_175_observations_align_with_177_source_timestamps(self):
        from tools.battle_video_features import analyse

        result = observations(self.source, self.profile)
        features = analyse(self.source, 0, 300, observations=result)
        self.assertEqual(features["video_origin_source_pts_us"], 2_000_000)
        self.assertEqual([r["t_us"] for r in features["video"]], [0, 40000, 200000, 240000, 280000])
        self.assertEqual(features["bar_alignment"]["status"], "unverified_coincidences_not_move_labels")
        changes = features["bar_alignment"]["changes"]
        hp = [c for c in changes if c["metric"] == "self_hp"]
        self.assertEqual(hp[0]["witness_window_us"], [0, 40000])
        self.assertEqual(hp[0]["observed_delta"], -.04)
        self.assertTrue(all(a != 40_000 or b < 200_000
                            for a, b in (c["witness_window_us"] for c in changes)))

    def test_lossy_yuv420_mp4_keeps_alignment_and_palette(self):
        source = self.root / "yuv420.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-copyts", "-i", str(self.source),
                        "-fps_mode", "passthrough", "-c:v", "libx264", "-crf", "23", "-bf", "2",
                        "-pix_fmt", "yuv420p", "-threads", "1", str(source)],
                       capture_output=True, check=True)
        result = observations(source, self.profile)
        self.assertEqual(result["video"]["source_pixel_format"], "yuv420p")
        self.assertEqual([r["t_ms"] for r in result["frames"]], [0, 40, 200, 240, 280])
        expected = ((.8, .7, .2, .15), (.76, .59, .35, .22), (.66, .46, .6, .4),
                    (.56, .4, 1., .52), (.56, .4, 0., .52))
        known_arcs = 0
        for row, target in zip(result["frames"], expected, strict=True):
            for field, value in zip(FIELDS, target, strict=True):
                measured = row["raw"][field]
                if measured is None:
                    self.assertTrue(field.startswith("self_charge_"), (field, row["quality_flags"]))
                    self.assertTrue(any(flag.startswith(f"{field}:") for flag in row["quality_flags"]))
                    continue
                known_arcs += field.startswith("self_charge_")
                self.assertLessEqual(abs(measured - value), .025, (field, row["t_ms"]))
        self.assertGreaterEqual(known_arcs, 3)
        # On some FFmpeg versions the narrow compressed ring may remain unknown.
        if result["frames"][3]["raw"]["self_charge_1"] == 1:
            self.assertIn("self_charge_1:full_lower_bound_only", result["frames"][3]["quality_flags"])

    def test_sample_buckets_and_masked_phase_reset(self):
        profile = synthetic_profile()
        profile["excluded_ranges_ms"] = [{"start_ms": 200, "end_ms": 240, "reason": "charged_animation"}]
        result = observations(self.source, profile, start_ms=30, end_ms=280, fps=Fraction(10))
        self.assertEqual([f["t_ms"] for f in result["frames"]], [40, 200, 240])
        masked = result["frames"][1]
        self.assertIn("excluded_phase:charged_animation", masked["quality_flags"])
        self.assertTrue(all(value is None for value in masked["raw"].values()))
        self.assertTrue(all(value is None for value in masked["smoothed"].values()))
        self.assertEqual(result["frames"][-1]["changes"], {})
        result = observations(self.source, self.profile, start_ms=30, end_ms=240, fps=Fraction(5))
        self.assertEqual([f["t_ms"] for f in result["frames"]], [40])
        profile["excluded_ranges_ms"] = [{"start_ms": 80, "end_ms": 120, "reason": "switch"}]
        result = observations(self.source, profile, fps=Fraction(5), gap_ms=200)
        self.assertEqual([f["t_ms"] for f in result["frames"]], [0, 200])
        self.assertIn("gap_across_excluded_phase", result["frames"][1]["quality_flags"])
        self.assertEqual(result["frames"][1]["changes"], {})

    def test_cli_json_csv_reproducible_and_existing_outputs_protected(self):
        def run(output, *extra):
            return subprocess.run([sys.executable, str(CLI), str(self.source), "--profile", str(self.profile_file),
                                   "--output-dir", str(output), *extra], capture_output=True)
        before = hashlib.sha256(self.source.read_bytes()).digest()
        first, second = self.root / "first", self.root / "second"
        for output in (first, second):
            result = run(output, "--fps", "10")
            self.assertEqual(result.returncode, 0, result.stderr.decode())
        # force same-run artifacts to be compared as bytes, not just decoded counts
        for filename in ("observations.json", "observations.csv"):
            self.assertEqual((first / filename).read_bytes(), (second / filename).read_bytes())
        self.assertEqual(run(first).returncode, 2)
        self.assertEqual(run(self.source).returncode, 2)
        self.assertEqual(run(self.root / "out-of-range", "--start-ms", "1000").returncode, 2)
        self.assertFalse((self.root / "out-of-range").exists())
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).digest(), before)
        rows = json.loads((first / "observations.json").read_text())["frames"]
        with (first / "observations.csv").open(newline="") as handle:
            csv_rows = list(csv.DictReader(handle))
        self.assertEqual([r["t_ms"] for r in rows], [int(r["t_ms"]) for r in csv_rows])
        self.assertEqual([r["raw"]["self_hp"] for r in rows], [float(r["raw_self_hp"]) for r in csv_rows])


if __name__ == "__main__":
    unittest.main()
