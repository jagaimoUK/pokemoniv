"""Synthetic guardrails for phone import and source-bound count scoring."""
import importlib.util
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from battle_video_review import build, validate, SCHEMA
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
        data = dict(schema="battle_video_observations_v1", source_identity=identity(),
                    video=dict(time_base="1/1000", first_video_pts=1000),
                    options=dict(start_ms=100), methods=dict(raw="portrait_v1"),
                    frames=[dict(frame_index=i, pts=1000+i, t_ms=i, t_us=i*1000,
                                 raw=dict(self_hp=.3, opponent_hp=None),
                                 quality_flags=[]) for i in range(100, 800)])
        data["frames"][290]["quality_flags"] = ["source_pts_gap_candidate"]
        annotations = dict(source_identity=identity(), events=[[1391, "self", "fast_start"]])
        doc = build(data, annotations=annotations)
        self.assertTrue(doc["sampled"])
        self.assertEqual(sum(p[-1] == "gap" for p in doc["points"]), 1)
        self.assertEqual(doc["points"][doc["events"][0][0]][:3], [391, 1391, 291000])
        self.assertNotIn("a"*64, str(doc))
        annotations["source_identity"]["stream_index"] = 1
        with self.assertRaises(ValueError):
            build(data, annotations=annotations)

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
