import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.battle_video_clip_handoff import review_clips
from tools.battle_video_features import analyse


def report(times, candidates, audio=None):
    return {"schema":"battle_video_features_v1","window_ms":[0,20000],
            "video":[{"t_us":t,"frame_index":i,"visual_candidate":t in candidates} for i,t in enumerate(times)],
            "audio":audio or {"status":"no_track"}, "private_video_name":"DO_NOT_LEAK",
            "label_metadata":{"move_id":"DO_NOT_LEAK"}}


class ReviewClipHandoffTests(unittest.TestCase):
    def test_clip_is_not_an_attribution_replay_or_onset(self):
        features=report(range(0,4_000_000,40_000),{800_000,840_000,2_400_000})
        flags=[{"kind":"ambiguous_contributors","interval_us":[2_260_000,2_320_000]}]
        result=review_clips(features,flags)
        clips=result["clips"]
        self.assertEqual(len(clips),2)
        self.assertEqual(clips[0]["window_us"],[400000,1200000])
        self.assertEqual(clips[1]["source"],"ambiguous_contributors")
        self.assertTrue(all(not c["replay_eligible"] and c["actor"] is None and c["move_onset_us"] is None for c in clips))
        self.assertNotIn("DO_NOT_LEAK",json.dumps(result))
        self.assertNotIn("fast_count",json.dumps(result))

    def test_switch_and_native_pts_gap_block_candidate_windows(self):
        times=[i for i in range(0,4_000_000,40_000) if not 2_080_000<=i<2_480_000]
        result=review_clips(report(times,{800_000,2_000_000,3_320_000}),
                            [{"kind":"switch","interval_us":[800000,840000]}])
        self.assertEqual(result["counts"]["blocked_transition_or_gap"],2)
        self.assertEqual([r["witness_interval_us"] for r in result["clips"]],[[3320000,3320000]])

    def test_audio_first_and_gap_blocks_are_not_new_onsets(self):
        pts=list(range(0,4_000_000,40_000))
        audio={"status":"present","frames":[{"t_us":t,"gap_before":t==400_000} for t in pts],
               "candidates_t_us":[0,400_000,1_200_000]}
        result=review_clips(report(pts,set(),audio))
        self.assertEqual(result["counts"]["review_cues"],1)
        self.assertEqual(result["clips"][0]["source"],"audio_amplitude_candidate")
        self.assertEqual(result["clips"][0]["witness_interval_us"],[1200000,1200000])

    def test_measured_hp_window_survives_overlapping_unclassified_cues(self):
        pts=list(range(0,4_000_000,40_000))
        features=report(pts,{1_200_000,1_800_000})
        flag={"kind":"hp_change","interval_us":[1_590_000,1_610_000]}
        no_label=review_clips({**features,"bar_alignment":{"changes":[flag]}})
        self.assertEqual(no_label["clips"][0]["source"],"visual_delta_candidate")
        self.assertFalse(any(c["source"]=="hp_change" for c in no_label["clips"]))
        measured=review_clips(features,[flag],limit=1)
        self.assertEqual((measured["clips"][0]["source"],measured["clips"][0]["witness_interval_us"]),
                         ("hp_change",[1590000,1610000]))
        self.assertEqual(measured["clips"][0]["window_us"],[1190000,2010000])
        self.assertIsNone(measured["clips"][0]["actor"])
        self.assertIsNone(measured["clips"][0]["move_onset_us"])
        self.assertFalse(measured["clips"][0]["replay_eligible"])
        # Same calculated bounds still keep the explicitly measured provenance.
        same_point=review_clips(features,[{"kind":"hp_change","interval_us":[1200000,1200000]}])
        self.assertEqual(same_point["clips"][0]["source"],"hp_change")

    def test_hp_priority_does_not_override_switch_or_attribution_ambiguity(self):
        pts=range(0,4_000_000,40_000)
        features=report(pts,{1_200_000,2_800_000})
        hp={"kind":"hp_change","interval_us":[1_590_000,1_610_000]}
        result=review_clips(features,[hp,{"kind":"switch","interval_us":[1_600_000,1_650_000]}])
        self.assertGreater(result["counts"]["blocked_transition_or_gap"],0)
        self.assertFalse(any(c["source"]=="hp_change" for c in result["clips"]))
        candidate=review_clips(features,[hp,{"kind":"ambiguous_contributors","interval_us":[1_590_000,1_610_000]}])
        self.assertTrue(all(c["actor"] is None and c["move_onset_us"] is None and not c["replay_eligible"]
                            for c in candidate["clips"]))
        self.assertEqual(candidate["clips"][0]["source"],"hp_change")

    def test_hard_cap_and_strict_flag_shape(self):
        pts=range(0,20_000_000,40_000)
        features=report(pts,{i*1_000_000 for i in range(1,19)})
        output=review_clips(features)
        self.assertEqual((len(output["clips"]),output["counts"]["clip_limit_suppressed"]),(12,6))
        self.assertEqual(review_clips({**features,"ambiguous_duplicate_frames_in_window":1})["status"],
                         "source_time_ambiguous")
        self.assertEqual(len(review_clips(features,limit=2)["clips"]),2)
        with self.assertRaises(ValueError):
            review_clips(features, [{"kind":"effect_candidate","interval_us":[0,1],"name":"wrong"}])
        with self.assertRaises(ValueError):
            review_clips(features,limit=0)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires local ffmpeg")
    def test_real_decode_of_synthetic_video_to_local_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            path=folder/"PRIVATE_SOURCE_NAME.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:size=96x160:rate=25:duration=3",
                "-vf","drawbox=x=0:y=0:w=70:h=100:color=white:t=fill:enable='between(t,0.8,1.0)'",
                "-c:v","mpeg4",str(path)],check=True)
            before=hashlib.sha256(path.read_bytes()).hexdigest()
            features=analyse(path,0,2800)
            report_path=folder/"PRIVATE_FEATURES_NAME.json"
            report_path.write_text(json.dumps(features))
            command=[sys.executable,"tools/battle_video_clip_handoff.py","--features",str(report_path)]
            result=subprocess.run(command,text=True,capture_output=True,check=True)
            self.assertEqual(json.loads(result.stdout),review_clips(features))
            self.assertGreater(len(json.loads(result.stdout)["clips"]),0)
            self.assertNotIn("PRIVATE_",result.stdout)
            self.assertEqual({f.name for f in folder.iterdir()},{path.name,report_path.name})
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)
