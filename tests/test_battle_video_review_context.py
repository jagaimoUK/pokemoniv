import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from battle_video_review_context import audio_context, fast_labels


class ReviewContextTests(unittest.TestCase):
    def test_count_only_verified_started_and_hit_or_cancel(self):
        scope={"window_us":[0,20000],"side":"self","fully_reviewed":True,"events":[
            {"attacker":"self", "start_us":[1000,1500],"status":"hit_visible","outcome_us":[2000,2500]},
            {"attacker":"self", "start_us":[6000,6500],"status":"cancel_visible","outcome_us":[8000,9000]}]}
        r=fast_labels([scope])
        self.assertEqual(r["countable"][0]["count"],1)
        self.assertEqual(fast_labels([{**scope,"events":[]}])["countable"][0]["count"],0)

    def test_unknown_fast_is_not_zero(self):
        scope={"window_us":[0,20000],"side":"self","fully_reviewed":False,
               "events":[{"attacker":None,"status":"unknown","start_us":[1000,1200]}]}
        r=fast_labels([scope])
        self.assertEqual(r["countable"],[])
        self.assertIsNone(r["unscored"][0]["count"])
        self.assertIn("attacker_unknown",r["unscored"][0]["reasons"])
        self.assertIn("outcome_unknown",r["unscored"][0]["reasons"])

    def test_audio_context_does_not_attribute_competing_visuals(self):
        features={"audio":{"status":"present","frames":[
            {"t_us":100000,"rms_dbfs":-31.,"gap_before":True},
            {"t_us":120000,"rms_dbfs":-14.,"gap_before":False}],
            "candidates_t_us":[120000]}}
        labels={k:{"events_us":[[119000,121000]]} for k in ("shield_visible","opponent_hp_drop")}
        candidate=audio_context(features,labels)["candidates"][0]
        self.assertIsNone(candidate["source_identification"])
        self.assertEqual(len(candidate["nearby_visual_events"]),2)
        self.assertEqual(candidate["rms_envelope"][0]["offset_us"],-20000)
        self.assertTrue(candidate["rms_envelope"][0]["audio_gap_before"])
        self.assertIsNone(audio_context({"audio":{"status":"no_track"}},labels)["candidates"])

