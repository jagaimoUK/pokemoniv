"""Isolated fixed scenarios exercised against the ordinary native 3v3 worker."""
from dataclasses import replace
import json
import unittest

from pvpoke_tactical_frontier import FrontierUnavailable, TacticalFrontier
from pvpoke_team_battle import BattleRequestError, BattleSessions, RULESET
from pvpoke_rl_team_env import QuickPracticeEnvironment
from test_rl_team_env import GAME_DATA, action_for, rosters


SCENE = TacticalFrontier(12, ("wait",) * 11 + ("shield_no",) + ("wait",) * 7,
                         "turn", ("wait", "switch_1"), 33)
SCOPE = "a" * 64


class TacticalFrontierTests(unittest.TestCase):
    def setUp(self):
        own, _, enemy, _, _ = rosters()
        self.own, self.enemy = own[:3], enemy[3:]

    def worker(self):
        return QuickPracticeEnvironment(GAME_DATA, self.own, self.enemy, ruleset_id=RULESET)

    def test_repeat_has_same_low_hp_and_two_legal_alternatives(self):
        with self.worker() as env:
            first = SCENE.restore(env)
            self.assertEqual(SCENE.restore(env), first)
            self.assertEqual(first["turn"], 19)
            self.assertEqual(first["own"]["team"][0]["hp"], 53)
            switched, _, end, stop, _ = env.step("switch_1")
            self.assertFalse(end or stop)
            self.assertEqual(switched["own"]["active_slot"], 1)
            self.assertEqual(SCENE.restore(env), first)
            waited, _, end, stop, _ = env.step("wait")
            self.assertFalse(end or stop)
            self.assertEqual(waited["own"]["active_slot"], 0)

    def test_bad_prefix_or_drift_fails_closed(self):
        with self.worker() as env:
            for scene in (replace(SCENE, prefix=("shield_yes",)),
                          replace(SCENE, phase="shield"),
                          replace(SCENE, choices=("wait", "shield_yes")),
                          replace(SCENE, max_hp_percent=1)):
                with self.subTest(scene=scene), self.assertRaises(FrontierUnavailable):
                    scene.restore(env)
        for kwargs in ({"seed": True}, {"prefix": ()}, {"prefix": ("wait",) * 129},
                       {"choices": ("wait", "wait")}, {"max_hp_percent": 0}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                replace(SCENE, **kwargs)

    def start(self, battle, **kwargs):
        return battle.start(SCOPE, GAME_DATA, self.own, self.enemy, [0, 1, 2], **kwargs)

    def test_session_rematch_restores_frontier_not_fresh_full_hp(self):
        battle = BattleSessions()
        start = self.start(battle, quick=True, tactical_frontier=SCENE)
        bid = {"battle_id": start["battle_id"]}
        self.addCleanup(battle.operate, SCOPE, "close", bid)
        self.assertTrue(start["tactical_practice"])
        for key in ("seed", "prefix", "tactical_frontier"):
            self.assertNotIn(key, start)
        visible = start["observation"]["opponent"]["revealed"]
        self.assertFalse(any(key in row for row in visible
                             for key in ("hp", "energy_points", "charged_moves", "combatant_id")))
        with self.assertRaises(BattleRequestError) as wrong_scope:
            battle.operate("b" * 64, "state", bid)
        self.assertEqual(wrong_scope.exception.status, 404)

        current = start
        for _ in range(550):
            if current["status"] != "battle":
                break
            current = battle.operate(SCOPE, "step", {**bid, "revision": current["revision"],
                                     "action": action_for(current["observation"])})
        self.assertEqual(current["status"], "terminated", current["result"])
        revision = {**bid, "revision": current["revision"]}
        # The current review assumes a full, unseeded frontier. Don't give
        # invented tactical comparisons until its baseline accepts a prefix.
        self.assertEqual(battle.operate(SCOPE, "review", revision), {"status": "unverified"})
        report = battle.operate(SCOPE, "scenario-review", {**revision, "include_hypothetical": True})
        self.assertTrue(report["tactical_opening"], report)
        self.assertEqual(report["decision"]["turn"], start["observation"]["turn"])
        self.assertEqual(report["decision"]["phase"], "turn")
        self.assertEqual(report["decision"]["played"]["action"], "fast")
        for pattern in report["patterns"]:
            choices = pattern["first_choices"]
            self.assertTrue({"wait", "switch_1"} <= {x["choice"]["action"] for x in choices}, report)
            for row in choices:
                self.assertEqual(row["choice"]["turn"], start["observation"]["turn"])
                self.assertEqual(set(row["result"]), {"outcome", "turns", "elapsed_ms", "hp_percent", "shields"})
        serialized = json.dumps(report)
        for forbidden in ("handoff", "seed", "prefix", "opponent_team", "combatant_id", "energy_points",
                          "fearow", "skarmory", "wigglytuff"):
            self.assertNotIn('"'+forbidden+'"', serialized)
        again = battle.operate(SCOPE, "rematch", revision)
        self.assertEqual(again["observation"], start["observation"])
        self.assertGreater(again["revision"], current["revision"])

    def test_stale_scenario_does_not_hold_capacity_or_affect_normal_session(self):
        battle = BattleSessions(capacity=1)
        with self.assertRaises(BattleRequestError) as stale:
            self.start(battle, quick=True, tactical_frontier=replace(SCENE, max_hp_percent=1))
        self.assertEqual(stale.exception.status, 422)
        with self.assertRaises(BattleRequestError):
            self.start(battle, tactical_frontier=SCENE)
        normal = self.start(battle, quick=True)
        self.addCleanup(battle.operate, SCOPE, "close", {"battle_id": normal["battle_id"]})
        self.assertNotIn("tactical_practice", normal)
        own = normal["observation"]["own"]["team"][0]
        self.assertEqual(own["hp"], own["max_hp"])


if __name__ == "__main__":
    unittest.main()
