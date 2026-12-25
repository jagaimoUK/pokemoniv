import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from battle_video_score import evaluate,score_counts,score_event_classes
from battle_video_shield import onsets,violet_edges,WIDTH,HEIGHT


class EventTests(unittest.TestCase):
    def event_fixture(self):
        identity = {"sha256": "a" * 64, "stream_index": 0,
                    "first_video_pts_us": 600_000, "measurement_time_reference": "first_video_frame"}
        features = {
            "schema": "battle_video_features_v1", "source_identity": identity, "window_ms": [0, 1000],
            "video": [], "audio": {"status": "present", "frames": [], "candidates_t_us": [150_000, 750_000]},
            "event_candidates": {"shield_visible": {"method": "edges", "candidates_us": [150_007, 750_000]}},
        }
        labels = {"schema": "battle_video_labels_v1", "source_identity": identity.copy(), "event_labels": {
            "shield_visible": {"label_time_reference": "container_pts", "reviewed_us": [[650_000, 899_999]],
                               "events_us": [[749_998, 750_000]]},
        }}
        return features, labels

    def test_container_pts_labels_are_shifted_for_scoring_and_audio_context(self):
        features, labels = self.event_fixture()
        report = evaluate(features, labels, 10, [], review_radius_us=250_000)
        event = report["event_classes"]["shield_visible"]
        self.assertEqual((event["tp"], event["fp"], event["fn"], event["unscored_candidates"]), (1, 0, 0, 1))
        self.assertEqual(event["signed_interval_errors_us"], [7])
        audio = report["audio_review"]
        context, = audio["visual_reference_context"]
        self.assertEqual(context["visible_interval_us"], [149_998, 150_000])
        self.assertEqual(context["nearby_audio_candidate_us"], [150_000])
        self.assertEqual(audio["candidates"][1]["nearby_visual_events"], [])

    def test_event_clock_requires_supported_reference_and_container_identity(self):
        for problem in ("unsupported_clock", "conflicting_clocks", "missing_label_identity",
                        "missing_feature_identity", "other_pts_origin"):
            with self.subTest(problem=problem):
                features, labels = self.event_fixture()
                if problem == "unsupported_clock":
                    labels["event_labels"]["shield_visible"]["label_time_reference"] = "stream_time"
                elif problem == "conflicting_clocks":
                    labels["label_time_reference"] = "first_video_frame"
                elif problem == "missing_label_identity":
                    del labels["source_identity"]
                elif problem == "missing_feature_identity":
                    del features["source_identity"]
                else:
                    labels["source_identity"]["first_video_pts_us"] += 1
                with self.assertRaises(ValueError):
                    evaluate(features, labels, 0, [])

    def test_event_scoring_excludes_feature_window_end(self):
        features, labels = self.event_fixture()
        annotation = {"reviewed_us": [[900_000, 1_000_000]], "events_us": [[999_999, 999_999]]}
        labels["event_labels"]["shield_visible"] = annotation
        features["event_candidates"]["shield_visible"]["candidates_us"] = [1_000_000]
        result = evaluate(features, labels, 1, [])["event_classes"]["shield_visible"]
        self.assertEqual((result["tp"], result["fp"], result["fn"], result["unscored_candidates"]), (0, 0, 1, 1))
        annotation["events_us"] = [[1_000_000, 1_000_000]]
        with self.assertRaises(ValueError):
            evaluate(features, labels, 1, [])

    def test_unknown_fast_count_has_no_zero(self):
        rows=[{"window_ms":[10,20],"side":"self","reason":"actor_unattributed"}]
        report=score_counts({"windows":[]}, [], rows)
        self.assertIsNone(report["counts"])
        self.assertEqual(report["not_scored_unknown"],{"actor_unattributed":1})
        with self.assertRaisesRegex(ValueError,"overlaps"):
            score_counts({"windows":[]},[{"window_ms":[10,20],"side":"self","count":0}],rows)

    def test_event_classes_never_borrow_audio_or_generic_vision(self):
        label=lambda:{"reviewed_us":[[0,100]],"events_us":[[45,50]]}
        data={"shield_visible":{"method":"edges","candidates_us":[48]},
              "audio":{"method":"peak","candidates_us":[48]}}
        scored=score_event_classes(data,{k:label() for k in ("shield_visible","classified_audio_effect","move_title_visible")},[0,100],0)
        self.assertEqual(scored["shield_visible"]["tp"],1)
        self.assertEqual(scored["classified_audio_effect"]["status"],"detector_unavailable")
        self.assertIsNone(scored["move_title_visible"]["fn"])

    def test_shield_candidate_requires_reviewed_lead_in_and_repeated_sighting(self):
        rows=[(0,0,0,0),(1,33000,0,0),(2,66000,200,8),(3,99000,280,10),(4,132000,320,9)]
        self.assertEqual(onsets(rows,"edges"),[66000])
        self.assertEqual(onsets(rows[2:],"edges"),[])
        self.assertEqual(onsets(rows[:3]+[(4,99000,280,10)],"edges"),[])
        self.assertEqual(onsets(rows,"color_baseline"),[])

    def test_long_violet_edge_and_scattered_purple_particles(self):
        rgba=bytearray(WIDTH*HEIGHT*3)
        def pixel(x,y):
            i=(y*WIDTH+x)*3
            rgba[i:i+3]=bytes((230,145,240))
        for i in range(0,42):
            pixel(38+round(i*.63),95+i)
        self.assertGreaterEqual(violet_edges(rgba)[1],1)
        rgba[:]=bytes(len(rgba))
        for y in range(60,240,13):
            for x in range(21,123,13):
                pixel(x,y)
        self.assertEqual(violet_edges(rgba)[1],0)
