"""Isolated native session lifetime checks using the pinned approved snapshot."""
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import Mock, patch
import pvpoke_batch_v2 as engine
import pvpoke_team_battle as battle
import pvpoke_tactical_switch_catch as catch

@unittest.skipUnless(os.environ.get("TASK86_APPROVED_DATA_DIR"), "requires pinned offline GameMaster")
class SwitchCatchRestart(unittest.TestCase):
    def test_fresh_worker_before_swap_and_scope_revision_and_capacity(self):
        root = Path(os.environ["TASK86_APPROVED_DATA_DIR"])
        gm = json.loads((root/"gamemaster.json").read_bytes())
        species = {r["speciesId"]:r for r in gm["pokemon"]}
        catalog = {sid:{"fastMoves":r["fastMoves"],"chargedMoves":engine.charged_move_pool(r)}
                   for sid,r in species.items()}
        js = Path("vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text()
        cpms = [float(x) for x in re.search(r"var cpms = \[([^\]]+)\]",js)[1].split(",")]
        own = "a"*64
        sessions = battle.BattleSessions(capacity=1)
        def assert_status(code, fn, *args, **kwargs):
            with self.assertRaises(battle.BattleRequestError) as e:
                fn(*args,**kwargs)
            self.assertEqual(e.exception.status,code)
        def start():
            return catch.start(sessions,own,{catch.SELECTOR:catch.PROBLEM_ID},root/"gamemaster.json",
                               catalog=catalog,species=species,cpms=cpms,engine=engine)
        with patch.dict(os.environ,{catch.ENABLE:"1"}), patch.object(engine,"game_data",return_value=(gm,cpms,species)):
            initial=start()
            bid=initial["battle_id"]
            session=sessions._sessions[bid]
            orig_engine=session.environment
            orig_replay=session.fixed_replay
            old_close=Mock(wraps=orig_engine.close)
            try:
                assert_status(503,start)
                payload={"battle_id":bid,"revision":initial["revision"]}
                assert_status(404,sessions.operate,"b"*64,"restart",payload)
                assert_status(409,sessions.operate,own,"restart",{**payload,"revision":10000})
                # Simulate any restore failure. The staged environment closes, while the acquired
                # slot, current revision, observation and prior comparison remain intact.
                broken=Mock()
                broken.reset.side_effect=ValueError("isolated native start failure")
                with patch.object(session,"make_environment",return_value=broken):
                    assert_status(503,sessions.operate,own,"restart",payload)
                broken.close.assert_called_once_with()
                self.assertIs(session.environment,orig_engine)
                self.assertIs(session.fixed_replay,orig_replay)
                self.assertEqual(sessions.operate(own,"state",{"battle_id":bid}),initial)
                with patch.object(orig_engine,"close",old_close):
                    reset=sessions.operate(own,"restart",payload)
                old_close.assert_called_once_with()
                self.assertEqual(reset["observation"],initial["observation"])
                self.assertEqual(reset["revision"],initial["revision"]+1)
                self.assertNotIn("exercise_result",reset)
                self.assertNotIn("seed",reset)
                self.assertEqual(len(sessions._sessions),1)
                assert_status(409,sessions.operate,own,"restart",payload)
                again=sessions.operate(own,"restart",{"battle_id":bid,"revision":reset["revision"]})
                self.assertEqual(again["observation"],initial["observation"])
                self.assertEqual(again["revision"],reset["revision"]+1)
                self.assertEqual(len(sessions._sessions),1)
            finally:sessions.operate(own,"close",{"battle_id":bid})
            self.assertFalse(sessions._sessions)
