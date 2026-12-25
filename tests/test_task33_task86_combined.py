"""Cross-feature verification on the isolated #391 + #380 conflict candidate."""
import json
import os
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch
import test_tactical_history as existing
from test_mimikyu_disguise_phase3 import _mimikyu_gamemaster
import pvpoke_team_battle as battle
import pvpoke_tactical_history as history

class CombinedRuleAndSaveTests(unittest.TestCase):
    setUp=existing.SavedHistoryTests.setUp

    def save_hidden_position(self):
        app=self.app
        app.gm.update(json.loads(_mimikyu_gamemaster(app.work).read_bytes()))
        mimi=next(row for row in app.gm["pokemon"] if row["speciesId"]=="mimikyu")
        app.species["mimikyu"]=mimi
        app.catalog["mimikyu"]={key:mimi[key] for key in ("fastMoves","chargedMoves")}
        app.master.write_text(json.dumps(app.gm))
        member={"species":"mimikyu","fast":"SHADOW_CLAW","charged1":"SHADOW_SNEAK",
                "charged2":"PLAY_ROUGH","atk":4,"def":14,"hp":15,"level_override":25}
        with patch.object(battle.secrets,"randbits",return_value=0):
            code,state=app.request("start",{"quick_three":True,"own_members":app.rows[:3],
                "opponent_members":[app.rows[3],app.rows[4],member]})
        self.assertEqual(code,200,state)
        app.battles.append((state["battle_id"],None))
        self.assertNotIn("disguise_model",state)
        code,saved=app.request("history",{"action":"save","revision":state["revision"],**app.reference(state)})
        self.assertEqual(code,200,saved)
        self.assertEqual(app.request("close",app.reference(state))[0],200)
        app.battles.pop()
        return saved["saved"]

    def finish(self,state,fail_save=False):
        seen=False
        for _ in range(300):
            if state["status"]!="battle":break
            legal=state["observation"]["legal_actions"]
            action=next((a for a in ("shield_yes","charge_1","charge_0","fast","wait") if a in legal),legal[0])
            before=state["revision"]
            if fail_save:
                with patch.object(history.HistoryStore,"save_result",side_effect=sqlite3.OperationalError):
                    state=self.app.step(state,action)
            else:
                state=self.app.step(state,action)
            self.assertGreater(state["revision"],before)
            if state["observation"] and any(r["species"]=="mimikyu" for r in state["observation"]["opponent"]["revealed"]):
                seen=True
            if seen:
                self.assertEqual(state["disguise_model"],battle.DISGUISE_MODEL)
            else:
                self.assertNotIn("disguise_model",state)
                self.assertNotIn("mimikyu",json.dumps(state))
        self.assertTrue(seen,"must encounter a previously hidden Mimikyu")
        self.assertEqual(state["status"],"terminated")
        self.assertIsNone(state["observation"])
        return state

    def test_saved_hidden_replay_keeps_rule_and_save_independent_on_rematch_and_conflict(self):
        app=self.app
        with patch.dict(os.environ,{"PVP_QUICK_POSITION_HISTORY_ENABLED":"1"}):
            record=self.save_hidden_position()
            ident=record["battle_id"]
            self.assertEqual(app.request("history",{"action":"favorite","battle_id":ident,"favorite":True}),(200,{"favorite":True}))
            code,replay=app.request("history",{"action":"replay",**record})
            self.assertEqual(code,200,replay)
            state=replay["session"]
            self.assertNotIn("disguise_model",state)
            self.assertNotIn("practice_save",state)
            self.assertNotIn("mimikyu",json.dumps(state["observation"]))
            completed=self.finish(state)
            self.assertEqual(completed["practice_save"],"saved")
            self.assertEqual(completed["disguise_model"],battle.DISGUISE_MODEL)
            self.assertEqual(app.request("state",app.reference(completed)),(200,completed))
            code,rematch=app.request("rematch",{**app.reference(completed),"revision":completed["revision"]})
            self.assertEqual(code,200,rematch)
            self.assertEqual(rematch["observation"],state["observation"])
            self.assertEqual(rematch["revision"],completed["revision"]+1)
            self.assertNotIn("disguise_model",rematch)
            self.assertNotIn("practice_save",rematch)
            self.assertNotIn("mimikyu",json.dumps(rematch["observation"]))
            self.assertEqual(len(self.store.list("instance")),1)
            failed=self.finish(rematch,True)
            self.assertEqual(failed["practice_save"],"unavailable")
            self.assertEqual(failed["disguise_model"],battle.DISGUISE_MODEL)
            contrary="opponent_ko_win" if failed["result"]["outcome"]=="self_ko_win" else "self_ko_win"
            self.store.save_result("instance",ident,failed["battle_id"],failed["revision"],contrary)
            before=self.store.list("instance")
            for _ in range(2):
                code,after=app.request("state",app.reference(failed))
                self.assertEqual(code,200,after)
                self.assertEqual(after["practice_save"],"conflict")
                self.assertEqual(after["result"],failed["result"])
                self.assertEqual(after["disguise_model"],battle.DISGUISE_MODEL)
            self.assertEqual(app.request("rematch",{**app.reference(failed),"revision":failed["revision"]})[0],409)
            self.assertEqual(app.request("close",app.reference(failed))[0],409)
            self.assertEqual(self.store.list("instance"),before)
            self.assertTrue(before[0]["favorite"])
            self.assertEqual(history.HistoryStore(self.root).list("oauth:"+"b"*64),[])
            with closing(sqlite3.connect(self.store.path)) as db:
                rows=db.execute("SELECT owner,battle_id,session_id,revision,outcome FROM native_results ORDER BY revision").fetchall()
            self.assertEqual(rows,[("instance",ident,completed["battle_id"],completed["revision"],completed["result"]["outcome"]),
                                   ("instance",ident,failed["battle_id"],failed["revision"],contrary)])
