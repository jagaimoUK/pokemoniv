import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import battle_video_infer as runner

GAMEMASTER = ROOT / "tests/fixtures/strategy_gamemaster.json"
ENGINE = ROOT / "vendor/pvpoke"
SELF = {"species":"quagsire","fast":"WATER_GUN","charged":["AQUA_TAIL","STONE_EDGE"],
        "ivs":{"attack":0,"defense":15,"hp":15},"level":28.5,"cp":1476}
ENEMY = {"species":"azumarill","fast":"BUBBLE","charged":["ICE_BEAM","PLAY_ROUGH"],
         "ivs":{"attack":0,"defense":15,"hp":15},"level":45.5,"cp":1499}


def frame(t, s=None, o=None, c1=None, c2=None, flags=None):
    return {"t_ms":t,"raw":dict(zip(runner.FIELDS,[s,o,c1,c2])),
            "quality_flags":flags or []}


def series(*frames):
    return {"schema":runner.SCHEMA,"frames":list(frames)}


def window(a=0, b=1500, p="a", q="b", turns=3, **extra):
    return {"from_ms":a,"to_ms":b,"self":p,"opponent":q,"kind":"steady",
            "turn_budget":turns,"phase":{"self":"ready","opponent":"ready"},
            "stages":{"self":[0,0],"opponent":[0,0]}, **extra}


def scenario(*windows, own=None, enemy=None, calibrated=True, **extra):
    return {"schema":runner.SCENARIO_SCHEMA,
            "roster":{"self":own or {"a":{**SELF,"initial_energy":0}},
                      "opponent":enemy or {"b":ENEMY}},
            "windows":list(windows),"hp_tolerance":0,"charge_tolerance":0,
            "clock_slack_ms":0,"radial_energy_calibrated":calibrated, **extra}


@unittest.skipUnless(shutil.which("node"), "Node is needed for pinned engine integration")
class InferenceTests(unittest.TestCase):
    def run_case(self, observations, spec, gm=GAMEMASTER):
        return runner.infer(observations,spec,gm,ENGINE)

    def test_known_counts_mixed_native_repeatable_and_unchanged(self):
        obs=series(frame(0,1,1,0,0),frame(1500,158/164,190/196,9/35,9/55))
        spec=scenario(window())
        frozen = copy.deepcopy(obs)
        first = self.run_case(obs,spec)
        self.assertEqual(first,self.run_case(obs,spec))
        self.assertEqual(obs,frozen)
        self.assertEqual(first["gamemaster_sha256"],hashlib.sha256(GAMEMASTER.read_bytes()).hexdigest())
        self.assertFalse(first["eligible_for_automatic_training"])
        r=first["windows"][0]["inference"]
        self.assertEqual(r["self"]["candidate_counts"],[3])
        self.assertEqual(r["opponent"]["candidate_counts"],[1])
        self.assertEqual(r["opponent"]["status"],"conditional_unique")

    def test_native_move_timings_1_to_5_quantized(self):
        gm = json.loads(GAMEMASTER.read_text())
        # 4- and 5-turn moves ARE actual pinned fixture move records; their
        # users below are artificial variants, not new claims of GO legality.
        for f in ("VOLT_SWITCH","INCINERATE"):
            user = copy.deepcopy(next(x for x in gm["pokemon"] if x["speciesId"] == "quagsire"))
            user["speciesId"] = f"synthetic_{f.lower()}"
            user["fastMoves"] = [f]
            gm["pokemon"].append(user)
        by_move={"WATER_GUN":(1,3,"quagsire"),
                 "MUD_SHOT":(2,9,"quagsire"),
                 "BUBBLE":(3,11,"azumarill"),
                 "VOLT_SWITCH":(4,16,"synthetic_volt_switch"),
                 "INCINERATE":(5,20,"synthetic_incinerate")}
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"gm.json"
            path.write_text(json.dumps(gm))
            for key,(turns,energy,species) in by_move.items():
                with self.subTest(move=key):
                    row={**(ENEMY if key=="BUBBLE" else SELF),
                         "species":species,"fast":key,"initial_energy":0}
                    cost=55 if key=="BUBBLE" else 35
                    length=turns*500
                    obs=series(frame(0,c1=0),frame(length,c1=energy/cost))
                    spec=scenario(window(b=length,turns=turns),own={"a":row})
                    r=self.run_case(obs,spec,path)["windows"][0]["inference"]["self"]
                    self.assertEqual(r["candidate_counts"],[1])
                    self.assertEqual(r["move_hypotheses"][key]["turns_per_move"],turns)
                    if turns > 1:
                        q=self.run_case(obs,scenario(window(b=length,turns=turns-1),own={"a":row}),path)
                        self.assertEqual(q["windows"][0]["inference"]["self"]["status"],"contradiction")

    def test_saturated_charge_caps_before_spending_and_flags_are_scoped(self):
        obs=series(frame(0,1,1,1,1,["self_charge_1:full_lower_bound_only"]),
                   frame(1000,None,191/196,1,1,
                         ["self_hp:obscured_or_unknown_color", "self_charge_1:full_lower_bound_only",
                          "self_charge_2:full_lower_bound_only", "source_pts_gap_candidate"]))
        w=window(b=1000,turns=2,after_charge={"side":"self","move_id":"AQUA_TAIL","shielded":True})
        spec=scenario(w,own={"a":{**SELF,"initial_energy":98}})
        out=self.run_case(obs,spec)["windows"][0]
        q=out["inference"]["self"]
        self.assertEqual(q["candidate_counts"],[2])
        self.assertEqual(q["energy_after_range"],[65,65])
        self.assertTrue(q["gauge_evidence"]["end"][0]["lower_bound_only"])
        self.assertIn("opponent_hp",out["observations"][1]["usable_fields"])
        self.assertNotIn("self_hp",out["observations"][1]["usable_fields"])
        self.assertIn("video_frame_gap_annotated_turn_bound_only",out["diagnostics"])
        self.assertEqual(q["status"],"unresolved")

    def test_saturation_only_is_ambiguous(self):
        obs=series(frame(0,c1=1,c2=1),frame(1500,c1=1,c2=1))
        r=self.run_case(obs,scenario(window(),own={"a":{**SELF,"initial_energy":90}}))
        q=r["windows"][0]["inference"]["self"]
        self.assertEqual(q["candidate_counts"],[0,1,2,3])
        self.assertEqual(q["status"],"unresolved")
        self.assertEqual(q["energy_after_range"],[90,99])

    def test_switch_keeps_banked_energy_and_does_not_reuse_old_arc(self):
        obs=series(frame(0,c1=0),frame(1000,c1=6/35),
                   frame(2000,c1=3/35),frame(3000,c1=12/35))
        spec=scenario(window(b=1000,turns=2),window(a=1000,b=2000,p="c",turns=2),
                      window(a=2000,b=3000,turns=2),
                      own={"a":{**SELF,"initial_energy":0},"c":{**SELF,"initial_energy":0}})
        results=self.run_case(obs,spec)["windows"]
        self.assertEqual([x["inference"]["self"]["candidate_counts"] for x in results],[[2],[1],[2]])
        self.assertEqual(results[-1]["inference"]["self"]["energy_after_range"],[12,12])
        for r in results[1:]:
            self.assertIn("switch_boundary_start_observation_not_reused",r["diagnostics"])

    def test_unknown_iv_and_legal_unknown_opponent_moves(self):
        obs=series(frame(0,1,1,0,0),frame(1500,158/164,190/196,9/35,9/55))
        spec=scenario(window(),enemy={"b":{"species":"azumarill","cp":1499}})
        r=self.run_case(obs,spec)
        self.assertGreater(r["profiles"]["opponent"]["b"]["iv_level_combinations"],1)
        self.assertIn("BUBBLE",r["windows"][0]["inference"]["opponent"]["move_hypotheses"])
        self.assertIn(1,r["windows"][0]["inference"]["opponent"]["candidate_counts"])
        self.assertIn(3,r["windows"][0]["inference"]["self"]["candidate_counts"])

    def test_confirmed_enemy_charged_energy_lower_bound(self):
        obs=series(frame(0),frame(1500))
        w=window(after_charge={"side":"opponent","move_id":"ICE_BEAM","shielded":None})
        spec=scenario(w,enemy={"b":{**ENEMY,"initial_energy":[44,55]}})
        result=self.run_case(obs,spec)["windows"][0]["inference"]["opponent"]
        self.assertEqual(result["candidate_counts"],[0,1])
        self.assertEqual(result["energy_cost_at_end"],55)
        self.assertEqual(result["energy_after_range"],[0,11])
        result=self.run_case(obs,scenario(w,enemy={"b":{**ENEMY,"initial_energy":43}}))
        self.assertEqual(result["windows"][0]["inference"]["opponent"]["status"],"contradiction")

    def test_calibration_excluded_phase_broadens_even_when_sample_skips_it(self):
        obs=series(frame(0,1,1,0,0),frame(1500,.5,.5,1,1))
        obs["calibration"]={"excluded_ranges_ms":[{"start_ms":400,"end_ms":800,"reason":"switch"}]}
        r=self.run_case(obs,scenario(window()))["windows"][0]
        self.assertIn("excluded_phase_crossing_no_continuity",r["diagnostics"])
        self.assertEqual(r["inference"]["self"]["candidate_counts"],[0,1,2,3])
        self.assertEqual(r["inference"]["self"]["status"],"unresolved")

    def test_missing_or_duplicate_raw_does_not_create_evidence(self):
        obs=series(frame(0,c1=0,c2=0),frame(498,c1=1),
                   frame(498,c1=0),frame(1000,flags=["self_charge_1:nonmonotone_fill"]))
        w=window(a=498,b=1000,turns=1)
        out=self.run_case(obs,scenario(w))["windows"][0]
        self.assertEqual(out["inference"]["self"]["candidate_counts"],[0,1])
        self.assertIn("ambiguous_millisecond_timestamp",out["observations"][0]["quality_flags"])
        self.assertIn("missing_raw_measurement",out["diagnostics"])

    def test_clock_inconsistency_rejected_before_estimating_turns(self):
        obs=series(frame(0),frame(1))
        out=self.run_case(obs,scenario(window(b=1,turns=60)))["windows"][0]
        self.assertIn("turn_budget_exceeds_elapsed_video_time",out["diagnostics"])
        self.assertEqual(out["inference"]["self"]["candidate_counts"],[])
        self.assertEqual(out["inference"]["self"]["status"],"contradiction")

    def test_turn_phase_unknown_admits_prewindow_attack_and_faint_unresolved(self):
        obs=series(frame(0),frame(500,s=None,o=0,c1=3/35))
        w=window(b=500,turns=1,fainted="opponent")
        w["phase"]["opponent"]="unknown"
        out=self.run_case(obs,scenario(w))["windows"][0]["inference"]
        self.assertIn(1,out["opponent"]["candidate_counts"])
        self.assertEqual(out["self"]["candidate_counts"],[1])
        self.assertEqual(out["self"]["status"],"unresolved")

    def test_unsupported_dynamic_broadens_instead_of_claiming_hits(self):
        gm = json.loads(GAMEMASTER.read_text())
        native=copy.deepcopy(next(x for x in gm["pokemon"] if x["speciesId"]=="quagsire"))
        native["speciesId"]="mimikyu"
        gm["pokemon"].append(native)
        obs=series(frame(0,c1=0),frame(1500,c1=9/35))
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/"gm"
            file.write_text(json.dumps(gm))
            spec=scenario(window(),own={"a":{**SELF,"species":"mimikyu","initial_energy":0}})
            r=self.run_case(obs,spec,file)["windows"][0]
            self.assertIn("unsupported_dynamic_or_mega_form",r["diagnostics"])
            self.assertEqual(r["inference"]["self"]["candidate_counts"],[0,1,2,3])
            self.assertEqual(r["inference"]["self"]["status"],"unresolved")

    def test_reject_wrong_gm_illegal_move_and_uncalibrated_arc(self):
        obs=series(frame(0,c1=0),frame(1500,c1=1))
        with self.assertRaisesRegex(ValueError,"GM hash"):
            self.run_case(obs,scenario(window(),gamemaster_sha256="1"*64))
        with self.assertRaisesRegex(ValueError,"outside the pinned species pool"):
            self.run_case(obs,scenario(window(),own={"a":{**SELF,"fast":"INCINERATE"}}))
        out=self.run_case(obs,scenario(window(),calibrated=False))["windows"][0]
        self.assertEqual(out["inference"]["self"]["candidate_counts"],[0,1,2,3])
        self.assertIn("gauge_to_energy_uncalibrated",out["diagnostics"])

    def test_cli_new_output_protects_existing_data(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            args=[sys.executable,str(ROOT/"tools/battle_video_infer.py")]
            obs, spec, out = [folder/x for x in ("measure.json","scenario.json","result.json")]
            obs.write_text(json.dumps(series(frame(0),frame(1500))))
            spec.write_text(json.dumps(scenario(window())))
            cmd=[*args,str(obs),str(spec),"--gm",str(GAMEMASTER),"--output",str(out)]
            subprocess.run(cmd,check=True,capture_output=True)
            report=out.read_bytes()
            self.assertEqual(json.loads(report)["schema"],runner.RESULT_SCHEMA)
            self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,2)
            self.assertEqual(out.read_bytes(),report)


if __name__=="__main__":
    unittest.main()
