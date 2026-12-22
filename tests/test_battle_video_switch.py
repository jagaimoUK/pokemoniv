from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import battle_video_features
from battle_video_features import switch_candidates
from battle_video_score import evaluate


RISE = [(300, 500), (300, 495), (650, 490), (650, 485)]


def readings(hp, *, spacing=250_000, qualities=None):
    times = [1_000_000 + i * spacing for i in range(len(hp))]
    frames, visual, points = [], [], []
    for i, (time, (own, other)) in enumerate(zip(times, hp)):
        frame_index = 10 + 3 * i
        quality = qualities.get(i, "ok") if qualities else "ok"
        if quality == "ok" and (own is None or other is None):
            quality = "partial"
        frames.append(dict(
            frame_index=frame_index, t_us=time, t_ms=(time + 500) // 1000,
            raw=dict(self_hp=None if own is None else own / 1000,
                     opponent_hp=None if other is None else other / 1000),
            quality_flags=["source_pts_gap_candidate"] if quality == "gap" else [],
            phase="charge_animation" if quality == "excluded" else None,
        ))
        visual.append(dict(frame_index=frame_index, t_us=time, visual_candidate=False))
        points.append([frame_index, time // 1000, time - times[0], own, other, 100, 200, quality])
    return dict(schema="battle_video_observations_v1", frames=frames), visual, points


def shared_cases():
    yield "both sides and inclusive thresholds", readings([
        (580, 730), (550, 710), (700, 705), (730, 690),
        (720, 670), (710, 660), (700, 810), (700, 800),
    ], spacing=750_000), [{"index": 2, "side": "self"}, {"index": 6, "side": "opponent"}]
    yield "unknown opposite HP", readings([
        (300, 500), (300, None), (650, 490), (650, 485),
    ]), [{"index": 2, "side": "self"}]
    yield "charge animation", readings(RISE, qualities={1: "excluded"}), []
    yield "source gap", readings(RISE, qualities={2: "gap"}), []
    yield "long interval", readings(RISE, spacing=750_001), []
    yield "duplicate timestamps", readings(RISE, spacing=0), []
    yield "simultaneous rise", readings([(300, 300), (300, 300), (650, 650), (650, 650)]), []
    yield "simultaneous rise with unstable opposite HP", readings([
        (300, 300), (300, 300), (650, 650), (650, 300),
    ]), []
    yield "single false reading", readings([(300, 500), (300, 495), (650, 490), (300, 485)]), []
    yield "149 per mille rise", readings([(300, 500), (300, 495), (449, 490), (449, 485)]), []
    yield "31 per mille change in first pair", readings([
        (331, 500), (300, 495), (650, 490), (650, 485),
    ]), []
    yield "unknown same-side HP", readings([(300, 500), (300, 495), (650, 490), (None, 485)]), []


class SwitchTests(unittest.TestCase):
    def test_switch_candidates_from_sustained_side_specific_hp_rise(self):
        for title, (observations, visual, _), expected in shared_cases():
            with self.subTest(title=title):
                expected_events = {
                    side + "_switch": dict(
                        candidates_us=[visual[row["index"]]["t_us"] for row in expected if row["side"] == side],
                        method="stable_hp_rise_v1",
                    )
                    for side in ("self", "opponent")
                }
                self.assertEqual(switch_candidates(observations, visual, 0, 10_000_000), expected_events)

    def test_switch_requires_full_in_window_pts_aligned_observations(self):
        observations, visual, _ = readings(RISE)
        first, last = (visual[i]["t_us"] for i in (0, -1))
        wrong_pts = [*visual[:2], dict(visual[2], t_us=visual[2]["t_us"] + 1), visual[3]]
        wrong_frame = [*visual[:2], dict(visual[2], frame_index=visual[2]["frame_index"] + 1), visual[3]]
        for title, aligned, start, end in (
            ("missing first witness", visual, first + 1, last + 1),
            ("last witness at exclusive end", visual, first, last),
            ("different visual PTS", wrong_pts, first, last + 1),
            ("different visual frame index", wrong_frame, first, last + 1),
        ):
            with self.subTest(title=title):
                result = switch_candidates(observations, aligned, start, end)
                self.assertEqual(result["self_switch"]["candidates_us"], [])

    def test_switch_ignores_hidden_hp_but_accepts_a_hidden_gauge(self):
        observations, visual, _ = readings(RISE)
        flags = observations["frames"][1]["quality_flags"]
        flags[:] = ["self_charge_1:occluded"]
        result = switch_candidates(observations, visual, 0, 10_000_000)
        self.assertEqual(result["self_switch"]["candidates_us"], [visual[2]["t_us"]])
        flags[:] = ["self_hp:occluded"]
        result = switch_candidates(observations, visual, 0, 10_000_000)
        self.assertEqual(result["self_switch"]["candidates_us"], [])

    def test_feature_extraction_scores_only_source_matched_switch_candidates(self):
        observations, visual, _ = readings(RISE)
        source = Path(__file__).resolve()
        identity = dict(sha256=sha256(source.read_bytes()).hexdigest(), stream_index=2,
                        first_video_pts_us=40_123, measurement_time_reference="first_video_frame")
        labels = dict(schema="battle_video_labels_v1", source_identity=identity, event_labels={
            "self_switch": dict(reviewed_us=[[1_000_000, 1_750_000]], events_us=[[1_490_000, 1_495_000]]),
        })
        with patch.multiple(
            battle_video_features,
            get_video_window=Mock(return_value=(40_123, [], 0, 0)),
            probe=Mock(return_value={"streams": [{"index": 2, "codec_type": "video"}]}),
            get_visual=Mock(return_value=visual),
            get_audio=Mock(return_value={"status": "no_track", "candidates_t_us": []}),
        ):
            matched = battle_video_features.analyse(
                source, 1_000, 2_000, observations=dict(observations, source_identity=identity),
            )
            undeclared = battle_video_features.analyse(source, 1_000, 2_000, observations=observations)

        self.assertEqual(matched["source_identity"], identity)
        self.assertEqual(matched["event_candidates"]["self_switch"],
                         dict(method="stable_hp_rise_v1", candidates_us=[1_500_000]))
        scored = evaluate(matched, labels, 10_000, [])["event_classes"]["self_switch"]
        self.assertEqual(scored["status"], "scored")
        self.assertEqual((scored["tp"], scored["fp"], scored["fn"]), (1, 0, 0))
        self.assertEqual(scored["signed_interval_errors_us"], [5_000])

        self.assertIn("bar_alignment", undeclared)
        self.assertNotIn("event_candidates", undeclared)
        unavailable = evaluate(undeclared, labels, 10_000, [])["event_classes"]["self_switch"]
        self.assertEqual(unavailable["status"], "detector_unavailable")
        self.assertIsNone(unavailable["fn"])

    @unittest.skipUnless(shutil.which("node"), "Node.js required for browser parity")
    def test_browser_points_and_python_measurements_match(self):
        cases = list(shared_cases())
        script = (
            "const {videoSwitchCandidates} = require('./pvpoke_battle_video_stream.js');"
            "const data = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));"
            "console.log(JSON.stringify(data.map(points => videoSwitchCandidates(points))));"
        )
        child = subprocess.run(
            ["node", "-e", script], cwd=ROOT, input=json.dumps([points for _, (_, _, points), _ in cases]),
            text=True, capture_output=True, check=True, timeout=10,
        )
        browser_results = json.loads(child.stdout)
        self.assertEqual(len(browser_results), len(cases))
        for (title, (observations, visual, points), expected), browser in zip(cases, browser_results):
            with self.subTest(title=title):
                self.assertEqual(browser, expected)
                offset = observations["frames"][0]["t_us"]
                python_candidates = switch_candidates(observations, visual, 0, 10_000_000)
                for side in ("self", "opponent"):
                    times = [points[row["index"]][2] + offset for row in browser if row["side"] == side]
                    self.assertEqual(times, python_candidates[side + "_switch"]["candidates_us"])
