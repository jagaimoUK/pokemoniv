import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from battle_video_score import score_hud


class HudBindingTests(unittest.TestCase):
    def setup_inputs(self):
        ident={"sha256":"a"*64,"stream_index":0,"first_video_pts_us":6000,
               "measurement_time_reference":"first_video_frame"}
        def frame(i,t,hp):
            return {"frame_index":i,"t_us":t,"t_seconds":t/1_000_000,"raw":{"opponent_hp":hp}}
        measurement={"source_identity":ident,"options":{"start_ms":0,"end_ms":100},
                     "frames":[frame(1,10000,.6),frame(2,20000,.1),frame(3,20000,.61),
                               frame(4,30000,None)]}
        label={"measurement_ref":{**ident,"label_time_reference":"container_pts"},
               "scored_ranges_us":[[6000,76000]],
               "columns":["frame_us","player_hp_pct","opponent_hp_pct","fire_punch_fill_pct","swift_fill_pct"],
               "samples":[[16000,None,60,None,None],[26000,None,61,None,None],
                          [36000,None,64,None,None],[46000,None,63,None,None],
                          [56000,None,None,None,None],[116000,None,42,None,None]],
               "tolerance_pp":{"hp":3,"gauge":6}}
        return measurement,label

    def test_origin_normalization_and_fixed_denominator(self):
        m,l=self.setup_inputs()
        got=score_hud(m,l)["opponent_hp"]
        self.assertEqual(got["eligible_known_labels"],4)
        self.assertEqual(got["within_tolerance_rate"],.25)
        self.assertEqual(got["sample_outcomes"],{"within_tolerance":1,"duplicate_timestamp_ambiguous":1,
                         "detector_missing_value":1,"expected_frame_absent":1,"truth_unknown":1,
                         "outside_scored_scope":1})
        m["options"]["end_ms"]=15
        got=score_hud(m,l)["opponent_hp"]
        self.assertEqual(got["eligible_known_labels"],4)
        self.assertEqual(got["sample_outcomes"]["measurement_window_excludes"],3)

    def test_frame_index_disambiguates_only_same_timestamp(self):
        m,l=self.setup_inputs()
        l["columns"].append("frame_index")
        l["samples"]=[[26000,None,61,None,None,3],[16000,None,60,None,None,2]]
        got=score_hud(m,l)["opponent_hp"]
        self.assertEqual(got["sample_outcomes"],{"within_tolerance":1,"frame_index_time_conflict":1})

    def test_different_media_or_origin_must_fail(self):
        m,l=self.setup_inputs()
        l["measurement_ref"]["sha256"]="b"*64
        with self.assertRaisesRegex(ValueError,"source identity"):
            score_hud(m,l)
        l["measurement_ref"]["sha256"]="a"*64
        l["measurement_ref"]["first_video_pts_us"]=0
        with self.assertRaisesRegex(ValueError,"PTS mismatch"):
            score_hud(m,l)

