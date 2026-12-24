"""Task 33 public quick-practice model metadata, through real HTTP/native battle."""
import json
import unittest
from unittest.mock import patch

import test_team_battle_http as base
from test_mimikyu_disguise_phase3 import _mimikyu_gamemaster
import pvpoke_team_battle as battle

class PublicDisguiseTerminalTests(unittest.TestCase):
    # Reuse fixture/helper methods without inheriting unrelated test cases in CI.
    setUp = base.TeamBattleHTTPTests.setUp
    server = base.TeamBattleHTTPTests.server
    request = base.TeamBattleHTTPTests.request
    close_battles = base.TeamBattleHTTPTests.close_battles
    reference = staticmethod(base.TeamBattleHTTPTests.reference)
    step_payload = base.TeamBattleHTTPTests.step_payload
    step = base.TeamBattleHTTPTests.step
    _snapshot_revision = staticmethod(base.TeamBattleHTTPTests._snapshot_revision)
    _open_mimikyu_cost_match = base.TeamBattleHTTPTests._open_mimikyu_cost_match
    _finish_mimikyu_cost_match = base.TeamBattleHTTPTests._finish_mimikyu_cost_match

    def _with_hidden_mimikyu(self):
        self.gm.update(json.loads(_mimikyu_gamemaster(self.work).read_bytes()))
        mimi = next(row for row in self.gm["pokemon"] if row["speciesId"] == "mimikyu")
        self.species["mimikyu"] = mimi
        self.catalog["mimikyu"] = {key: mimi[key] for key in ("fastMoves", "chargedMoves")}
        member = {"species": "mimikyu", "fast": "SHADOW_CLAW", "charged1": "SHADOW_SNEAK",
                  "charged2": "PLAY_ROUGH", "atk": 4, "def": 14, "hp": 15, "level_override": 25}
        with patch.object(battle.secrets, "randbits", return_value=0):
            code, state = self.request("start", {"quick_three": True,
                "own_members": self.rows[:3], "opponent_members": [self.rows[3], self.rows[4], member]})
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], None))
        self.assertNotIn("disguise_model", state)
        self.assertNotIn("mimikyu", json.dumps(state["observation"]))
        return state

    def test_retain_already_disclosed_enemy_model_on_ko_and_rematch(self):
        initial = self._open_mimikyu_cost_match()
        self.assertEqual(initial["disguise_model"], battle.DISGUISE_MODEL)
        terminal, _ = self._finish_mimikyu_cost_match(initial, "charge_1")
        self.assertIsNone(terminal["observation"])
        self.assertEqual(terminal["disguise_model"], battle.DISGUISE_MODEL)
        self.assertEqual(set(terminal["result"]), {"outcome", "turns", "elapsed_ms"})
        code, fetched = self.request("state", self.reference(terminal))
        self.assertEqual(code, 200)
        self.assertEqual(fetched["disguise_model"], battle.DISGUISE_MODEL)
        code, rematch = self.request("rematch", self._snapshot_revision(terminal))
        self.assertEqual(code, 200, rematch)
        self.assertEqual(rematch["observation"]["opponent"]["active_disguise"], "intact")
        self.assertEqual(rematch["disguise_model"], battle.DISGUISE_MODEL)

    def test_never_disclosed_enemy_stays_hidden_at_ko(self):
        state = self._with_hidden_mimikyu()
        for _ in range(300):
            if state["status"] != "battle":
                break
            legal = state["observation"]["legal_actions"]
            state = self.step(state, next((x for x in ("shield_no", "wait") if x in legal), legal[0]))
            self.assertNotIn("disguise_model", state)
            self.assertNotIn("mimikyu", json.dumps(state))
        self.assertEqual(state["status"], "terminated", state)
        self.assertIsNone(state["observation"])
        self.assertNotIn("disguise_model", state)
        code, rematch = self.request("rematch", self._snapshot_revision(state))
        self.assertEqual(code, 200, rematch)
        self.assertNotIn("disguise_model", rematch)

    def test_enemy_revealed_during_match_is_hidden_again_at_rematch(self):
        state = self._with_hidden_mimikyu()
        first_reveal = None
        for _ in range(300):
            if state["status"] != "battle":
                break
            view = state["observation"]
            legal = view["legal_actions"]
            state = self.step(state, next((x for x in ("shield_yes", "charge_1", "charge_0", "fast", "wait")
                                          if x in legal), legal[0]))
            if state["observation"] and any(r["species"] == "mimikyu" for r in state["observation"]["opponent"]["revealed"]):
                first_reveal = first_reveal or state["revision"]
            if first_reveal is None:
                self.assertNotIn("disguise_model", state)
            else:
                self.assertEqual(state["disguise_model"], battle.DISGUISE_MODEL)
        self.assertIsNotNone(first_reveal, state)
        self.assertEqual(state["status"], "terminated", state)
        code, rematch = self.request("rematch", self._snapshot_revision(state))
        self.assertEqual(code, 200, rematch)
        self.assertNotIn("disguise_model", rematch)
        self.assertNotIn("mimikyu", json.dumps(rematch["observation"]))

    def test_timeout_retains_public_model_but_worker_failure_does_not_forge_result(self):
        # Same real native worker, but use its ordinary horizon limit to reach
        # timeout without simulating hundreds of actions.
        from pvpoke_rl_team_env import ThreeVThreeEnvironment
        def reset_short(environment, *, seed):
            return ThreeVThreeEnvironment.reset(environment, environment._handoff, seed=seed, horizon=1)
        with patch.object(battle.QuickPracticeEnvironment, "reset", reset_short):
            initial = self._open_mimikyu_cost_match()
        timed_out = self.step(initial, "wait")
        self.assertEqual((timed_out["status"], timed_out["result"]["outcome"]), ("truncated", "timeout"))
        self.assertEqual(timed_out["disguise_model"], battle.DISGUISE_MODEL)
        self.assertNotIn("reward", timed_out["result"])

        code, running = self.request("rematch", self._snapshot_revision(timed_out))
        self.assertEqual(code, 200, running)
        session = self.sessions._sessions[running["battle_id"]]
        with patch.object(session.environment, "step", side_effect=RuntimeError("synthetic transport failure")):
            self.assertEqual(self.request("step", self.step_payload(running, "wait"))[0], 503)
        code, failed = self.request("state", self.reference(running))
        self.assertEqual(code, 200, failed)
        self.assertEqual(failed["status"], "unavailable")
        self.assertIsNone(failed["result"])
        self.assertNotIn("disguise_model", failed)
