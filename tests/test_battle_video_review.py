"""Synthetic guardrails for phone import and source-bound count scoring."""
import importlib.util
from pathlib import Path
import shutil
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from battle_video_review import build, validate, MAX_POINTS, ReviewCapacityError, SCHEMA, V2
from battle_video_score import evaluate


def identity():
    return dict(sha256="a"*64, stream_index=0, first_video_pts_us=1000000,
                measurement_time_reference="first_video_frame")


def sample():
    def candidate():
        return ["conditional_unique", [1], [5, 15], [["TEST", 3, 5, [1, 2]]]]
    return dict(schema=SCHEMA, asset="a"*64, method="portrait", sampled=False,
                engine=["b"*64, "c"*64, False], clock=[1, 1000, 1000, 0],
                points=[[i, 1000+i*500, i*500000, 800, 400, None, 100, "partial"]
                        for i in range(4)], events=[],
                windows=[[0, 3, [3, 3], candidate(), candidate()]])


def measurements(count):
    return dict(schema="battle_video_observations_v1", source_identity=identity(),
                video=dict(time_base="1/1000", first_video_pts=1000),
                options=dict(start_ms=100), methods=dict(raw="portrait_v1"),
                frames=[dict(frame_index=i, pts=1000+i, t_ms=i, t_us=i*1000,
                             raw=dict(self_hp=.3, opponent_hp=None),
                             quality_flags=[]) for i in range(100, 100+count)])


class ReviewTests(unittest.TestCase):
    def test_alignment_uses_exact_time_and_does_not_drop_other_fields(self):
        from battle_video_features import align_bar_changes
        rows = [dict(t_ms=i*40, t_us=411+i*40000, raw=dict(self_hp=.95-i*.1,opponent_hp=.7-i*.1),
                     quality_flags=["self_charge_1:uncalibrated_display","opponent_hp:obscured"])
                for i in range(2)]
        obs = dict(schema="battle_video_observations_v1", frames=rows)
        visual = [dict(t_us=r["t_us"],visual_candidate=False) for r in rows]
        changes = align_bar_changes(obs,visual,dict(candidates_t_us=[41111]),0,50000)["changes"]
        self.assertEqual([r["metric"] for r in changes], ["self_hp"])
        self.assertEqual(changes[0]["witness_window_us"], [411,40411])
        self.assertEqual(changes[0]["audio_minus_observation_us"], [700])

    def test_extra_data_impossible_count_and_end_events_rejected(self):
        validate(sample())
        for edit in (lambda d: d.update(hidden="unexpected"),
                     lambda d: d["windows"][0][3][1].__setitem__(0, 2),
                     lambda d: d["points"][1].__setitem__(1, 1501),
                     lambda d: d["windows"][0][3][3][0].append("extra"),
                     lambda d: d.update(events=[[1,"opponent","fast_hit"],[2,"opponent","fast_hit"]]),
                     lambda d: d["windows"][0].__setitem__(3, ["conditional_unique",[3],[4,5],
                            [["TEST",1,1,[1,2]],["IMPLAUSIBLE",5,1,[1,2]]]]),
                     lambda d: d.update(events=[[0, "result", "win"], [1, "self", "switch"]]),
                     lambda d: d.update(events=[[i, "opponent", "shield"] for i in range(3)]),
                     lambda d: d.update(events=[[1, "self", "fast_hit"], [1, "self", "fast_cancel"]])):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                d = sample()
                edit(d)
                validate(d)

    def test_sampling_keeps_annotated_original_pts_and_gap(self):
        data = measurements(700)
        data["frames"][290]["quality_flags"] = ["source_pts_gap_candidate"]
        annotations = dict(source_identity=identity(), events=[[1391, "self", "fast_start"]])
        doc = build(data, annotations=annotations)
        self.assertEqual(doc["schema"], SCHEMA)
        self.assertTrue(doc["sampled"])
        self.assertEqual(sum(p[-1] == "gap" for p in doc["points"]), 1)
        self.assertEqual(doc["points"][doc["events"][0][0]][:3], [391, 1391, 291000])
        self.assertNotIn("a"*64, str(doc))
        annotations["source_identity"]["stream_index"] = 1
        with self.assertRaises(ValueError):
            build(data, annotations=annotations)

    def test_v2_keeps_every_measured_point_through_the_point_limit(self):
        data = measurements(MAX_POINTS)
        data["frames"][290]["quality_flags"] = ["source_pts_gap_candidate"]
        annotations = dict(source_identity=identity(), events=[[1391, "self", "fast_start"]])
        doc = build(data, annotations=annotations, v2=True)
        self.assertEqual(doc["schema"], V2)
        self.assertFalse(doc["sampled"])
        self.assertEqual([point[:3] for point in doc["points"]],
                         [[r["frame_index"], r["pts"], r["t_us"]-100000] for r in data["frames"]])
        self.assertEqual(doc["points"][290][-1], "gap")
        self.assertEqual(doc["events"], [[291, "self", "fast_start"]])
        data["options"]["sample_fps"] = 10
        self.assertTrue(build(data, v2=True)["sampled"])

        data = measurements(MAX_POINTS+1)
        for args in (dict(v2=True), dict(scenario={"reconstruction": {}})):
            with self.subTest(args=args), self.assertRaisesRegex(ReviewCapacityError, "4,096 points.*Split"):
                build(data, **args)

    def test_v2_rejects_a_document_that_cannot_hold_all_of_its_points(self):
        data = measurements(MAX_POINTS)
        origin = 10**13
        data["video"]["first_video_pts"] = origin
        data["source_identity"]["first_video_pts_us"] = origin*1000
        data["options"]["start_ms"] = 0
        for row in data["frames"]:
            row.update(frame_index=row["frame_index"]+10**9, pts=origin+row["t_ms"]+80_000_000,
                       raw=dict(self_hp=1, opponent_hp=1), field_quality={
                           name: {"display_depth_fraction": 1} for name in ("self_charge_1", "self_charge_2")})
            row["t_ms"] += 80_000_000
            row["t_us"] = row["t_ms"]*1000
        self.assertEqual(build(data)["schema"], SCHEMA)
        with self.assertRaisesRegex(ReviewCapacityError, "240,000 characters.*Split"):
            build(data, v2=True)

    @unittest.skipUnless(shutil.which("node"), "Pinned PvPoke runs in Node")
    def test_reconstruction_automatically_keeps_every_measured_point(self):
        from test_battle_video_reconstruction import connected, frame, GAMEMASTER, measurements as connected_measurements

        data = connected_measurements()
        anchors = {r["t_ms"]: r for r in data["frames"]}
        times = sorted(anchors.keys() | set(range(0, 1501, 5)))
        data["frames"] = [dict(anchors.get(t, frame(t)), frame_index=i, pts=t, t_us=t*1000)
                          for i, t in enumerate(times)]
        doc = build(data, connected(), GAMEMASTER)
        self.assertEqual(doc["schema"], V2)
        self.assertFalse(doc["sampled"])
        self.assertEqual([point[1] for point in doc["points"]], times)
        self.assertEqual(doc["reconstruction"]["anchors"], [[0, 11], [300, 14]])

    def test_unrelated_or_out_of_scope_inference(self):
        f = dict(schema="battle_video_features_v1", window_ms=[10, 100], source_identity=identity(),
                 video=[], audio=dict(candidates_t_us=[], status="no_track"))
        labels = dict(schema="battle_video_labels_v1", source_identity=identity(),
                      fast_counts=[dict(window_ms=[10, 100], side="self", count=1)])
        pred = dict(source_identity=identity(), windows=[])
        self.assertEqual(evaluate(f, labels, 0, [], inference=pred)["fast_counts"]["counts"]["unresolved"], 1)
        pred["source_identity"]["sha256"] = "b"*64
        with self.assertRaisesRegex(ValueError, "mismatch"):
            evaluate(f, labels, 0, [], inference=pred)
        pred["source_identity"] = identity()
        labels["fast_counts"][0]["window_ms"][0] = 9
        with self.assertRaisesRegex(ValueError, "outside"):
            evaluate(f, labels, 0, [], inference=pred)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional portrait detector")
    def test_portrait_bars_require_edges_and_gauge_is_display_only(self):
        import numpy as np
        from battle_video_portrait import measure
        frame = np.full((800, 360, 3), 80, dtype=np.uint8)
        frame[400:410, 40:138] = 245
        frame[401:409, 40:138] = 68
        frame[402:408, 40:89] = [20, 222, 143]
        frame[242:248, 180:229] = [20, 222, 143]
        yy, xx = np.indices(frame.shape[:2])
        circle = (xx-111)**2+(yy-716)**2 <= 27**2
        frame[circle] = 10
        frame[circle & (yy >= 716)] = 170
        for factor in (1, 2):
            image = frame.repeat(factor, axis=0).repeat(factor, axis=1)
            values, _, q = measure(image.tobytes(), 360*factor, 800*factor)
            self.assertEqual(values["self_hp"], .5)
            self.assertIsNone(values["opponent_hp"])
            self.assertIsNone(values["self_charge_1"])
            self.assertAlmostEqual(q["self_charge_1"]["display_depth_fraction"], .5, delta=.03)
            self.assertEqual(q["self_charge_2"]["reason"], "button_not_verified")
        with self.assertRaises(ValueError):
            measure(b"", 360, 720)
