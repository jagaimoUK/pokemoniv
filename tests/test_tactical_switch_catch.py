"""Grading contracts for the isolated fixed switch-catch entrance."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from pvpoke_tactical_switch_catch import PROBLEM_ID, SwitchCatchReplay, _verify_hit, enabled

def board(turn,phase,slot,clock,hp,events,shields=2):
    return {"turn":turn,"phase":phase,"elapsed_ms":turn*500,"recent_events":events,
            "own":{"active_slot":slot,"switch_timer_ms":clock,"shields":shields,"team":[
                {"combatant_id":i,"species":sid,"hp":value}
                for i,(sid,value) in enumerate(zip(("lead","reserve"),hp,strict=True))]},
            "opponent":{"active_species":"cpu"}}

class SwitchCatchEvidence(unittest.TestCase):
    def cases(self):
        history=[{"seq":5,"kind":"fast"}]
        switch={"seq":6,"turn":11,"kind":"switch","actor":"self","species":"reserve","previous_species":"lead","forced":False}
        cue={"seq":7,"turn":11,"kind":"charge_announced","actor":"opponent","species":"cpu"}
        hit={"seq":8,"turn":11,"kind":"charged","actor":"opponent","species":"cpu","move_id":"M","shielded":False}
        opening=board(11,"turn",0,0,(100,100),history)
        prompt=board(11,"shield",1,45000,(100,100),[*history,switch,cue])
        final=board(12,"turn",1,35500,(100,50),[*history,switch,cue,hit])
        valid={"status":"caught","turn":11,"receiver":"reserve","move_id":"M","hp_lost":50}
        other={"status":"lead_hit","turn":11,"receiver":"lead","move_id":"M","hp_lost":70}
        replay=SwitchCatchReplay(b"fixture")
        replay.comparison={"caught":valid,"lead_hit":other}
        return replay,opening,prompt,final
    def test_only_verified_actual_gets_comparison(self):
        r,o,p,f=self.cases()
        self.assertEqual(r.problem_id,PROBLEM_ID)
        self.assertIsNone(r.observe(o,o,p))
        result=r.observe(o,p,f)
        self.assertEqual(result,{"status":"switch_catch_compared","actual":"caught",**r.comparison})
        result["caught"]["hp_lost"]=0
        self.assertEqual(r.comparison["caught"]["hp_lost"],50)
    def test_gap_force_wrong_target_and_changed_damage_are_not_success(self):
        for defect in ("gap","force","wrong_move","identity","wrong_slot","changed_hp","interrupt"):
            with self.subTest(defect=defect):
                r,o,p,f=self.cases()
                if defect=="gap":
                    p["recent_events"].pop(1)
                elif defect=="force":
                    p["recent_events"][1]["forced"]=True
                elif defect=="wrong_move":
                    f["recent_events"][-1]["move_id"]="X"
                elif defect=="identity":
                    f["own"]["team"][1]["combatant_id"]="other"
                elif defect=="wrong_slot":
                    f["own"]["team"][0]["hp"]=99
                elif defect=="changed_hp":
                    f["own"]["team"][1]["hp"]=51
                else:f=None
                self.assertEqual(r.observe(o,p,f),{"status":"switch_catch_unverified"})
    def test_correct_shield_branch_is_not_a_catch_comparison(self):
        r,o,p,f=self.cases()
        f["own"]["shields"]=1
        f["recent_events"][-1]["shielded"]=True
        self.assertEqual(r.observe(o,p,f),{"status":"switch_catch_shielded"})
    def test_switch_under_same_approved_data_feature_defaults_off(self):
        with patch.dict("os.environ",{},clear=True):
            self.assertFalse(enabled())
        with patch.dict("os.environ",{"PVP_TACTICAL_SWITCH_CATCH_ENABLED":"1"},clear=True):
            self.assertTrue(enabled())
        with patch.dict("os.environ",{"PVP_TACTICAL_SWITCH_CATCH_ENABLED":"1","PVP_TACTICAL_FIXED_LESSONS_ENABLED":"0"},clear=True):
            self.assertFalse(enabled())
