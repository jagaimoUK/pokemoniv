"""A saved answer must be attributable to one owner, game, calculation and frame."""
from copy import deepcopy
import json
import shutil
from unittest import TestCase, skipUnless
from unittest.mock import patch

from pvpoke_battle_video_consult import landmarks
from pvpoke_tournament_budget import Denied
from test_battle_video_team import SavedGame, document, solve


class SourceAnchors(TestCase):
    def test_clip_clock_observations_and_gaps_are_preserved(self):
        doc = document(*[("wait","wait")]*5)
        doc["clock"][3] = 6000000
        for i,p in enumerate(doc["points"]):
            p[1]+=6000
            p[3]=1000-i*150
        doc["points"][1][-1] = "gap"
        doc["events"] = [[3,"opponent","switch"],[4,"self","shield"],[5,"result","loss"]]
        entries = {r["focus"]:r for r in landmarks(doc,2)}
        self.assertEqual(sorted(entries),[2,3,4,5])
        for i in (2,3,4):
            self.assertNotIn("drops",entries[i])
        self.assertEqual(entries[5]["drops"],[[0,150,4]])
        self.assertEqual(entries[5]["source_us"],8500000)
        self.assertEqual(entries[5]["pts"],8507)
        self.assertEqual(entries[5]["clip_us"],2500000)
        self.assertEqual(entries[5]["labels"],[["result","loss"]])


class VisualConsultations(SavedGame, TestCase):
    def test_saved_marks_anchor_consultation_without_replacing_game_facts(self):
        doc = document((None, None), (None, None))
        del doc["team"]
        doc["clock"][3] = 6_000_000
        doc["stream"] = dict(schema="battle_video_stream_position_v1", boundary="manual",
                             offset_us=4_000_000, end_us=7_500_000)
        doc["events"] = [[2, "result", "loss"]]
        for point, hp in zip(doc["points"], [(950, 900), (650, 790), (610, 790)], strict=True):
            point[1] += 6000
            point[3:5] = hp

        switch_us = 10_300_000
        marks = [[switch_us, "self", "switch"], [10_400_000, "opponent", "shield"],
                 [10_750_000, "result", "win"]]
        save_args = dict(ref=self.refs[0], review=doc, focus=1, topic="timing")
        saved = self.call("save-video-review", **save_args, previous=None, visual=marks)
        args = dict(ref=self.refs[0], version=saved["version"], focus=1, candidate=None,
                    exercise=None, questions=["review"], confirm=None)
        report = self.call("video-consult", **args)["report"]
        self.assertEqual(report["visual"], marks)
        self.assertEqual(report["result"], "loss")
        evidence = {point["focus"]: point for point in report["evidence"]}
        self.assertEqual(evidence[1]["source_us"], 10_500_000)
        self.assertEqual(evidence[1]["drops"], [[1, 110, 0]])
        self.assertEqual(evidence[2]["labels"], [["result", "loss"]])

        anchored_args = dict(args, visual_us=switch_us)
        anchored = self.call("video-consult", **anchored_args)["report"]
        self.assertEqual(anchored["visual_us"], switch_us)
        self.assertEqual(anchored["visual"], marks)
        self.assertNotEqual(anchored["calculation_id"], report["calculation_id"])
        for injected in (dict(visual_us=10_500_000), dict(visual_us=switch_us, focus=0),
                         dict(visual=[[switch_us, "opponent", "switch"]])):
            with self.subTest(injected=injected):
                request = dict(args, operation="video-consult")
                request.update(injected)
                self.assertTrue(self.store.request(self.actor, request)["errors"])

        confirm = anchored["calculation_id"]
        answer = self.call("video-consult", **dict(anchored_args, confirm=confirm))
        restored = self.call("read-video-review", ref=self.refs[0])
        original, = restored["consultations"]
        self.assertEqual(original["id"], answer["saved_id"])
        self.assertEqual(original["report"], anchored)
        self.assertEqual(restored["saved"]["visual"], marks)

        edited_marks = [marks[0], [10_425_000, "opponent", "shield"], marks[2]]
        updated = self.call("save-video-review", **save_args, previous=saved["version"], visual=edited_marks)
        updated_args = dict(anchored_args, version=updated["version"])
        for stale_args in (anchored_args, updated_args):
            with self.subTest(version=stale_args["version"]), self.assertRaises(Denied):
                self.call("video-consult", **dict(stale_args, confirm=confirm))
        current = self.call("video-consult", **updated_args)["report"]
        self.assertEqual(current["visual"], edited_marks)
        self.assertNotEqual(current["calculation_id"], confirm)
        self.assertEqual(current["visual_us"], switch_us)
        restored = self.call("read-video-review", ref=self.refs[0])
        self.assertEqual(restored["consultations"], [original])
        self.assertEqual(restored["saved"]["visual"], edited_marks)
        upgraded = dict(save_args, review=dict(save_args["review"], schema="battle_video_review_v2"))
        self.call("save-video-review", **upgraded, previous=updated["version"],
                  viewer=dict(marks=[edited_marks[0][0]], edits=[], position=edited_marks[0][0]))
        self.assertEqual(self.call("read-video-review", ref=self.refs[0])["consultations"], [original])
        self.assertEqual(self.call("list-records"), self.records)

    def test_editing_a_mark_outside_the_report_invalidates_confirmation(self):
        doc = document((None, None))
        del doc["team"]
        doc["points"][1][1:3] = [250007, 250_000_000]
        marks = [[2_000_000 + 24_000_000 * i, ("self", "opponent")[i % 2], "switch"]
                 for i in range(11)]
        save_args = dict(ref=self.refs[0], review=doc, focus=1, topic="timing")
        saved = self.call("save-video-review", **save_args, previous=None, visual=marks)
        args = dict(ref=self.refs[0], version=saved["version"], focus=1, candidate=None,
                    exercise=None, questions=["review"], confirm=None)
        report = self.call("video-consult", **args)["report"]
        self.assertEqual(report["visual"], marks[1:])

        edited = [[3_000_000, "self", "switch"], *marks[1:]]
        updated = self.call("save-video-review", **save_args, previous=saved["version"], visual=edited)
        current_args = dict(args, version=updated["version"])
        current = self.call("video-consult", **current_args)["report"]
        self.assertEqual(current["visual"], report["visual"])
        self.assertNotEqual(current["calculation_id"], report["calculation_id"])
        with self.assertRaises(Denied):
            self.call("video-consult", **dict(current_args, confirm=report["calculation_id"]))


@skipUnless(shutil.which("node"), "native engine requires Node")
class Consultations(SavedGame,TestCase):
    def context(self,doc,index=0):
        ref = self.save(doc,index)
        only, = self.call("video-team",**ref,candidate=None,actions=[],finish=False,save=False)["options"]
        return dict(**ref,candidate=only["id"])

    @staticmethod
    def request(ref,**kwargs):
        args = dict(**ref,exercise=None,questions=["review"],confirm=None)
        args.update(kwargs)
        return args

    def test_previous_choice_compares_same_opponent_action_without_overclaiming(self):
        doc = document(("switch_1","fast"))
        doc["team"]["teams"][0][0][9] = 80
        doc["team"]["reserves"] = []
        doc["events"] = [[1,"self","switch"]]
        ref = self.context(doc)
        report = self.call("video-consult",**self.request(ref))["report"]
        self.assertEqual(report["result"],"loss")
        c = report["calculation"]
        self.assertEqual(c["selection"]["status"],"missing_six")
        self.assertEqual(c["previous"]["pair"],["switch_1","fast"])
        lines = {action:outcome for action,outcome,_ in c["previous"]["lines"]}
        self.assertEqual(lines["switch_1"],"opponent_ko_win")
        self.assertEqual(lines["fast"],"self_ko_win")
        self.assertTrue(all(not a.startswith("switch") for a,*_ in c["lines"]))
        self.assertEqual(c["state"]["switch_ms"],45000)
        self.assertIn(["self","switch"],report["evidence"][0]["labels"])

    def test_same_calculation_saved_reopened_and_foreign_trial_refused(self):
        doc = document(("fast","fast"))
        ref = self.context(doc)
        other = self.context(doc,1)
        trial = self.call("video-team",**ref,actions=["switch_1"],finish=True,save=True)
        request = self.request(ref,exercise=trial["saved_id"])
        preview = self.call("video-consult",**request)["report"]
        self.assertFalse(self.call("read-video-review",ref=self.refs[0])["consultations"])
        self.assertEqual(preview["calculation"]["trial"]["outcome"],trial["outcome"])
        self.assertEqual(preview["calculation"]["trial"]["turns"],trial["turns"])
        self.assertEqual(preview["calculation"]["state"],trial["start"])
        self.assertEqual(set(v for _,v,_ in preview["calculation"]["previous"]["lines"]),{"self_ko_win"})
        lines = preview["calculation"]["selection"]["lines"]
        self.assertEqual(len(lines),60)
        self.assertEqual(len({tuple(sorted(order)) for order,_,_ in lines}),20)
        self.assertEqual(len({tuple(order) for order,_,_ in lines}),60)
        self.assertNotIn("seed",json.dumps(preview))
        self.assertNotIn("opponent_energy",json.dumps(preview))
        with self.assertRaises(Denied):
            self.call("video-consult",self.other,**request)
        with self.assertRaises(Denied):
            self.call("video-consult",**dict(request,**other))
        with self.assertRaises(Denied):
            self.call("video-consult",**dict(request,focus=0))
        with self.assertRaises(Denied):
            self.call("video-consult",**dict(request,confirm="0"*64))
        payload = dict(request,confirm=preview["calculation_id"],questions=["selection","timing","intent"],lineup=59)
        saved = self.call("video-consult",**payload)
        self.assertEqual(preview,saved["report"])
        self.assertEqual(saved,self.call("video-consult",**payload))
        restored = self.call("read-video-review",ref=self.refs[0])["consultations"]
        self.assertEqual(len(restored),1)
        self.assertEqual(restored[0]["report"],preview)
        self.assertEqual(restored[0]["questions"],payload["questions"])
        self.assertEqual(restored[0]["lineup"],59)
        self.assertFalse(self.call("read-video-review",ref=self.refs[1])["consultations"])
        self.assertEqual(self.call("list-records"),self.records)
        self.assertNotIn(preview["calculation_id"],json.dumps(self.call("prepare-record-analysis",
                          refs=self.refs,own=[None]*6)["report"]))

    def test_failure_or_old_version_never_accepted_as_calculated_advice(self):
        doc = document(("fast","fast"))
        ref = self.context(doc)
        args = self.request(ref)
        with patch("pvpoke_battle_video_consult.calculate",return_value={"status":"timeout"}):
            self.assertEqual(self.call("video-consult",**args),{"status":"timeout"})
        with patch("pvpoke_battle_video_team.revision",return_value="f"*64):
            self.assertEqual(self.call("video-consult",**args),{"status":"version"})
        bad = dict(args,candidate="0"*64)
        self.assertEqual(self.call("video-consult",**bad),{"status":"stale"})
        for fields in (dict(questions=["review","review"]),dict(topic="anything"),dict(video="raw"),dict(lineup=True),
                       dict(questions=["unsupported"]),dict(report={}),dict(focus=True)):
            wrong = dict(operation="video-consult",**args)
            wrong.update(fields)
            self.assertTrue(self.store.request(self.actor,wrong)["errors"])
        self.assertFalse(self.call("read-video-review",ref=self.refs[0])["consultations"])
        doc["asset"] = "b"*64
        self.save(doc,previous=ref["version"])
        with self.assertRaises(Denied):
            self.call("video-consult",**args)

    def test_observation_only_does_not_auto_select_or_invent_a_simulation(self):
        doc = document((None,None))
        ref = self.save(doc)
        result = self.call("video-consult",**self.request(dict(**ref,candidate=None)))
        self.assertEqual(result["report"]["calculation"],{"status":"choose_candidate"})
        no_team = deepcopy(doc)
        del no_team["team"]
        ref = self.save(no_team,1)
        result = self.call("video-consult",**self.request(dict(**ref,candidate=None)))
        self.assertEqual(result["report"]["calculation"],{"status":"missing_team"})

    def test_post_result_frames_are_not_evidence_of_a_loss(self):
        doc = document(*[("wait","wait")]*5)
        doc["events"] = [[2,"result","loss"]]
        for i,p in enumerate(doc["points"]):
            p[3] = 1000 if i<4 else 200
        args = self.request(dict(**self.save(doc),candidate=None))
        report = self.call("video-consult",**args)["report"]
        self.assertEqual([p["focus"] for p in report["evidence"]],[1,2])
        self.assertTrue(all("drops" not in p for p in report["evidence"]))
        bad = dict(args,operation="video-consult",focus=4)
        self.assertTrue(self.store.request(self.actor,bad)["errors"])
