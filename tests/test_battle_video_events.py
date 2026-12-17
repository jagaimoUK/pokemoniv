import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from battle_video_score import score_counts,score_event_classes
from battle_video_shield import onsets,violet_edges,WIDTH,HEIGHT


class EventTests(unittest.TestCase):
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

