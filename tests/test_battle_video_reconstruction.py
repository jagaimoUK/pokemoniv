"""Offline GM and phone review contract. Synthetic observations only."""
from pathlib import Path
import hashlib
import json
from copy import deepcopy
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
from test_battle_video_infer import ENGINE, GAMEMASTER, SELF, frame, scenario, series, window
import battle_video_infer as solver
from battle_video_review import build, validate
from battle_video_score import score_reconstruction, score_counts

VERSION = hashlib.sha256(GAMEMASTER.read_bytes()).hexdigest()


def measurements():
    rows = series(frame(0,1,1,0,0),frame(500),frame(1500,158/164,190/196,9/35,9/55))
    rows.update(source_identity=dict(sha256="a"*64, first_video_pts_us=0,
                                     measurement_time_reference="first_video_frame"),
                video=dict(time_base="1/1000",first_video_pts=0), options=dict(start_ms=0),
                methods=dict(raw="profile"))
    for i, row in enumerate(rows["frames"]):
        row.update(frame_index=i, pts=row["t_ms"], t_us=row["t_ms"]*1000)
    return rows


def connected(*windows, **opts):
    return scenario(*(windows or [window()]),gamemaster_sha256=VERSION,
                    reconstruction={"rules":"current","start_turn":11,
                                    "hp_calibrated":True}, **opts)


@unittest.skipUnless(shutil.which("node"), "Pinned PvPoke runs in Node")
class ConnectedTests(unittest.TestCase):
    def run_case(self, spec, data=None):
        return solver.infer(data or measurements(),spec,GAMEMASTER,ENGINE)

    def test_cp_candidates_link_hp_damage_and_later_observations(self):
        spec = connected(enemy={"b":{"species":"azumarill","cp_candidates":[1499]}})
        report = self.run_case(spec)
        self.assertGreater(report["profiles"]["opponent"]["b"]["iv_level_combinations"],1)
        result = report["reconstruction"]
        self.assertEqual(result["privateHp"]["3"], {"self":[158],"opponent":[190]})
        self.assertEqual(result["result"]["opponent"]["fast"],["BUBBLE",3])
        self.assertEqual(result["result"]["self"]["hitTurns"],[1,2,3])
        self.assertFalse(report["eligible_for_automatic_training"])

    def test_anchors_survive_sampling_never_publish_integer_hp(self):
        spec = connected(window(b=500,turns=1),window(a=500,turns=2,
                         phase={"self":"ready","opponent":"unknown"}))
        doc = build(measurements(), spec, GAMEMASTER)
        validate(doc)
        self.assertEqual(doc["schema"],"battle_video_review_v2")
        self.assertEqual(doc["reconstruction"]["anchors"],[[0,11],[1,12],[2,14]])
        self.assertEqual(doc["reconstruction"]["spans"][0]["result"]["opponent"]["hitTurns"],[3])
        for key in ("privateHp","maxHp","ivs","cp_candidates","hpRatio","initial_hp_points"):
            self.assertNotIn(key,json.dumps(doc))
        report = self.run_case(spec)["reconstruction"]
        self.assertEqual(report["privateHp"]["1"]["opponent"],[194])

    def test_charge_cost_and_shield_land_only_on_next_turn(self):
        spec = connected(window(b=500,turns=1),window(a=500,turns=2,
                    phase={"self":"unknown","opponent":"unknown"}),
                    own={"a":{**SELF,"initial_energy":35}})
        spec["reconstruction"]["actions"] = [
            {"turn":1,"type":"charge","side":"self","move":"AQUA_TAIL","shielded":True},
            {"turn":1,"type":"fast","side":"opponent"}]
        data = series(frame(0,1,1),frame(500),frame(1500,158/164,195/196,0))
        r = self.run_case(spec, data)["reconstruction"]
        self.assertEqual(r["result"]["self"]["energy"],[0,0])
        self.assertEqual(r["result"]["opponent"]["hitTurns"],[2])
        self.assertEqual(r["privateHp"]["1"]["opponent"],[196])

    def test_switch_uses_incoming_hp_and_energy_and_ignores_unused_bench(self):
        spec = connected(window(b=500,turns=1),window(a=500,turns=2,p="c"),
            own={"a":{**SELF,"initial_energy":0,"initial_hp_points":"full"},
                 "unused":{"species":"quagsire","charged":["AQUA_TAIL"]},
                 "c":{**SELF,"initial_energy":15,"initial_hp_points":120}})
        spec["reconstruction"]["actions"] = [
            {"turn":1,"type":"switch","side":"self","slot":2,"cooldown":90},
            {"turn":2,"type":"fast","side":"self"}]
        obs = series(frame(0,1,1),frame(500,120/164,c1=15/35),frame(1500,120/164,c1=18/35))
        r = self.run_case(spec,obs)["reconstruction"]
        self.assertEqual(r["result"]["self"]["energy"],[18,18])
        self.assertEqual(r["privateHp"]["0"]["self"],[164])
        self.assertEqual(r["privateHp"]["1"]["self"],[120])

    def test_full_gauge_is_cost_or_above_even_with_pixel_error(self):
        spec = connected(window(b=500,turns=1),own={"a":SELF})
        spec["charge_tolerance"] = .06
        obs = series(frame(0,c1=1),frame(500,c1=1))
        r = self.run_case(spec,obs)["reconstruction"]
        self.assertEqual(r["result"]["self"]["energy"],[35,100])

    def test_uncertainty_does_not_promote_baseline_or_partial_search(self):
        for change,status in (({"limit":1},"truncated"),({"rules":"unknown"},"unknown_rules"),
                              ({"rules":"legacy"},"unsupported"),({},"unverified")):
            spec = connected()
            spec["reconstruction"].update(change)
            if not change:
                del spec["gamemaster_sha256"]
            report = self.run_case(spec)
            self.assertEqual(report["reconstruction"]["result"]["status"],status)
            self.assertNotIn("self",report["reconstruction"]["result"])
            self.assertFalse(report["reconstruction"]["privateHp"])
            self.assertEqual(report["windows"][0]["inference"]["self"]["status"],"unresolved")

    def test_ambiguous_clock_and_calibration_cannot_create_turns(self):
        with self.assertRaisesRegex(ValueError, "anchored steady"):
            self.run_case(connected(window(turns=[2,3])))
        spec = connected()
        del spec["hp_tolerance"]
        with self.assertRaisesRegex(ValueError,"calibrated HP"):
            self.run_case(spec)
        data = measurements()
        data["frames"][1]["quality_flags"] = ["excluded_phase:unknown"]
        with self.assertRaisesRegex(ValueError,"excluded phase"):
            self.run_case(connected(), data)

    def test_contradiction_is_not_confused_with_timeout(self):
        data = measurements()
        data["frames"][-1]["raw"]["opponent_hp"] = 1
        result = self.run_case(connected(),data)["reconstruction"]
        self.assertEqual(result["result"]["status"],"conflict")
        self.assertEqual(result["privateHp"],{"failedTurn":3})

    def test_long_recording_keeps_independent_spans_and_unanchored_gap(self):
        data = measurements()
        for i,ms in enumerate([76500,77000],3):
            data["frames"].append(dict(frame(ms),frame_index=i,pts=ms,t_us=ms*1000))
        spec = connected(window(),window(a=76500,b=77000,turns=1))
        spec["reconstruction"] = {"segments":[
            {"rules":"current","first_window":0,"last_window":0,"start_turn":0,"limit":1},
            {"rules":"current","first_window":1,"last_window":1,"start_turn":153}]}
        doc = build(data,spec,GAMEMASTER)["reconstruction"]
        self.assertEqual(doc["anchors"],[[0,0],[2,3],[3,153],[4,154]])
        self.assertEqual(doc["spans"][0]["result"]["status"],"truncated")
        self.assertEqual(doc["spans"][1]["result"]["self"]["energy"],[0,100])
        spec["reconstruction"]["segments"][1]["initial"] = {"self":{"a":{"energy":20}}}
        doc = build(data,spec,GAMEMASTER)["reconstruction"]
        self.assertEqual(doc["spans"][1]["result"]["self"]["energy"],[20,23])
        spec["reconstruction"]["segments"][1]["start_turn"] = 2
        with self.assertRaisesRegex(ValueError,"non-overlapping"):
            self.run_case(spec,data)

    def test_reload_rejects_unpinned_or_impossible_results(self):
        doc = build(measurements(),connected(),GAMEMASTER)
        for change in ("unverified","private","action","clock"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                copy = deepcopy(doc)
                part = copy["reconstruction"]["spans"][0]
                if change == "unverified":
                    copy["engine"][2] = False
                elif change == "private":
                    part["result"]["self"]["privateHp"] = [25]
                elif change == "action":
                    part["actions"] = [{"turn":1,"type":"fast","side":"self"}]*2
                else:
                    copy["reconstruction"]["anchors"][-1][1] = 20
                    part["result"]["turns"] = 9
                validate(copy)

    def test_annotated_accuracy_cannot_substitute_for_automatic_counts(self):
        report = self.run_case(connected())
        labels = [{"window_ms":[0,1500],"side":"self","count":3}]
        audit = score_reconstruction(report,labels)
        self.assertFalse(audit["eligible_for_automatic_accuracy"])
        self.assertEqual(audit["by_side"]["self"]["counts"]["matched_exact"],1)
        self.assertEqual(score_counts(report,labels)["counts"]["matched_exact"],0)
        report["reconstruction"]["result"]["self"]["count"] = [1,3]
        self.assertEqual(score_reconstruction(report,labels)["counts"]["matched_exact"],0)
        report["reconstruction"]["result"]["status"] = "truncated"
        self.assertEqual(score_reconstruction(report,labels)["counts"]["unresolved"],1)


if __name__ == "__main__":
    unittest.main()
