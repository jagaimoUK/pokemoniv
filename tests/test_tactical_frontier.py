"""Isolated fixed scenarios exercised against the ordinary native 3v3 worker."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pvpoke_tactical_frontier import FrontierUnavailable, TacticalFrontier
from pvpoke_team_battle import BattleRequestError, BattleSessions, RULESET
from pvpoke_rl_team_env import QuickPracticeEnvironment
from test_rl_team_env import GAME_DATA, action_for, rosters


SCENE = TacticalFrontier(12, ("wait",) * 11 + ("shield_no",) + ("wait",) * 7,
                         "turn", ("wait", "switch_1"), 33, expected_turn=19)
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
                          replace(SCENE, max_hp_percent=1), replace(SCENE, expected_turn=20)):
                with self.subTest(scene=scene), self.assertRaises(FrontierUnavailable):
                    scene.restore(env)
        for kwargs in ({"seed": True}, {"prefix": ()}, {"prefix": ("wait",) * 129},
                       {"choices": ("wait", "wait")}, {"max_hp_percent": 0}, {"expected_turn": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                replace(SCENE, **kwargs)

    def test_fixed_position_is_valid_at_three_held_out_seeds_for_both_cpu_assumptions(self):
        # Not a win-rate estimate: these fixture trials only prove the exercise
        # is reachable and the two modeled policies can compare both legal options.
        for seed in (17, 43, 101):
            with self.subTest(seed=seed), self.worker() as env:
                scenario = replace(SCENE, seed=seed)
                view = scenario.restore(env)
                self.assertEqual(view["turn"], 19)
                actions = []
                for _ in range(550):
                    action = action_for(view)
                    actions.append(action)
                    view, _, end, stop, info = env.step(action)
                    if end or stop:
                        break
                self.assertTrue(end and not stop, info)
                expected = {k: info[k] for k in ("outcome", "elapsed_ms", "turns")}
                report = env.practice_tactical_opening(scenario, actions, expected)
                self.assertTrue(report["tactical_opening"], report)
                self.assertEqual({p["id"] for p in report["patterns"]},
                                 {"current_cpu", "shield_conserving"})
                for pattern in report["patterns"]:
                    self.assertTrue({"wait", "switch_1"}.issubset(
                        row["choice"]["action"] for row in pattern["first_choices"]), report)

    def test_legal_fast_and_charged_alternatives_do_not_prove_a_fast_finish(self):
        # Both choices are legal after four fast attacks, but the target is
        # still nearly full. Legal choices alone do not prove a fast finish.
        bad = TacticalFrontier(12, ("fast", "wait") * 4, "turn",
                               ("fast", "charge_0"), expected_turn=9, verify_fast_finish=True)
        with self.worker() as env:
            with self.assertRaisesRegex(FrontierUnavailable, "fast finish"):
                bad.restore(env)

    def test_banked_charge_rejects_a_frontier_without_enough_energy(self):
        for seed in (71, 193, 311):
            banked = TacticalFrontier(seed, ("fast", "wait") * 4, "turn",
                                      ("charge_0", "switch_1"), expected_turn=9, banked_charge_slot=1)
            early = replace(banked, prefix=("fast", "wait") * 3, expected_turn=7)
            with self.subTest(seed=seed), self.worker() as env:
                first = banked.restore(env)
                self.assertEqual(first["own"]["active_slot"], 0)
                self.assertEqual(first["own"]["team"][0]["energy_points"], 36)
                self.assertEqual(banked.restore(env), first)
                with self.assertRaisesRegex(FrontierUnavailable, "no longer reachable"):
                    early.restore(env)

    def _ko_scenario(self, problem_id):
        import os
        import re
        from unittest.mock import patch

        from pvpoke_team_battle import setup_tactical_trial
        from test_battle_api import web

        gm = json.loads(GAME_DATA.read_bytes())
        species = {row["speciesId"]: row for row in gm["pokemon"]}
        catalog = {sid: {"fastMoves": row["fastMoves"], "chargedMoves": web.engine.charged_move_pool(row)}
                   for sid, row in species.items()}
        pokemon_js = Path("vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text()
        cpms = [float(x) for x in re.search(r"var cpms = \[([^\]]+)\]", pokemon_js)[1].split(",")]
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            own, enemy, template = setup_tactical_trial({"tactical_problem": problem_id},
                species=species, catalog=catalog, cpms=cpms, engine=web.engine)
        return own, enemy, template

    def test_comeback_held_out_seeds_and_actual_opponent_switch_counterexample(self):
        own, enemy, template = self._ko_scenario("comeback-v1")
        with QuickPracticeEnvironment(GAME_DATA, own, enemy, ruleset_id=RULESET) as env:
            for seed in (89, 197, 373):
                with self.subTest(seed=seed):
                    frontier = replace(template, seed=seed)
                    view = frontier.restore(env)
                    self.assertEqual(view, frontier.restore(env))

            class TimeoutOnContinuation:
                def reset(self, **kwargs):
                    self.count = 0
                    return env.reset(**kwargs)

                def step(self, action):
                    self.count += 1
                    if self.count == len(template.prefix) + 1:
                        return None, None, False, True, {"outcome": "timeout"}
                    return env.step(action)

            with self.assertRaisesRegex(FrontierUnavailable, "expected KO"):
                template.restore(TimeoutOnContinuation())

        self._check_opponent_counterexample("comeback", own, enemy, template)

    def test_hold_lead_requires_public_advantage_and_reproduces_at_held_out_seeds(self):
        own, enemy, template = self._ko_scenario("hold-lead-v1")
        with QuickPracticeEnvironment(GAME_DATA, own, enemy, ruleset_id=RULESET) as env:
            for seed in (67, 179, 397):
                with self.subTest(seed=seed):
                    frontier = replace(template, seed=seed)
                    view = frontier.restore(env)
                    self.assertEqual(view, frontier.restore(env))
                    self.assertEqual(view["own"]["team"][2]["hp"], 164)

            class FewerPublicOpponentsFainted:
                def reset(self, **kwargs):
                    return env.reset(**kwargs)

                def step(self, action):
                    observation, *rest = env.step(action)
                    if observation and observation["turn"] == 87:
                        observation = {**observation, "opponent": {**observation["opponent"],
                            "revealed": [{**p, "fainted": False} for p in observation["opponent"]["revealed"]]}}
                    return observation, *rest

            with self.assertRaisesRegex(FrontierUnavailable, "no longer has a public advantage"):
                template.restore(FewerPublicOpponentsFainted())
        self._check_opponent_counterexample("hold-lead", own, enemy, template)

    def test_charge_timing_public_count_and_delayed_opponent_counterexample(self):
        own, enemy, template = self._ko_scenario("charge-timing-v1")
        with QuickPracticeEnvironment(GAME_DATA, own, enemy, ruleset_id=RULESET) as env:
            for seed in (113, 239, 401):
                with self.subTest(seed=seed):
                    scene = replace(template, seed=seed)
                    view = scene.restore(env)
                    self.assertEqual(view, scene.restore(env))

            class MissingObservedFastMove:
                def reset(self, **kwargs):
                    return env.reset(**kwargs)

                def step(self, action):
                    observation, *rest = env.step(action)
                    if observation and observation["turn"] == 115:
                        observation = {**observation, "recent_events": [
                            e for e in observation["recent_events"]
                            if not (e["turn"] == 114 and e["actor"] == "opponent" and e["kind"] == "fast")
                        ]}
                    return observation, *rest

            with self.assertRaisesRegex(FrontierUnavailable, "charge count changed"):
                template.restore(MissingObservedFastMove())
        self._check_opponent_counterexample("charge-timing", own, enemy, template)

    def _check_opponent_counterexample(self, case, own, enemy, template):
        import os
        import subprocess
        result = subprocess.run(["node", "tests/tactical_comeback_counterexample.cjs"],
            input=json.dumps({"case": case, "seed": template.seed, "prefix": template.prefix, "gamemasterPath": str(GAME_DATA),
                "handoff": {"schema": "rl-private-3v3-handoff-v1", "ruleset_id": RULESET,
                            "own_team": own, "opponent_team": enemy}}),
            text=True, capture_output=True, timeout=10,
            env={**os.environ, "PVP_PVPOKE_SOURCE": str(Path("vendor/pvpoke").resolve())})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_generated_shield_search_never_spins_without_a_public_candidate(self):
        from pvpoke_tactical_frontier import generate_shield_frontier

        class OnlyWait:
            steps = 0

            def reset(self, **kwargs):
                return {"phase": "turn", "legal_actions": ["wait"]}, {}

            def step(self, action):
                self.steps += 1
                if action != "wait":
                    raise AssertionError("Illegal training action")
                return {"phase": "turn", "legal_actions": ["wait"]}, None, False, False, {}

        env = OnlyWait()
        with self.assertRaisesRegex(FrontierUnavailable, "No verified generated shield decision"):
            generate_shield_frontier(env, 41)
        self.assertEqual(env.steps, 32)

    def test_generated_banked_charge_preserves_legal_exit_and_same_decision(self):
        from pvpoke_tactical_frontier import generate_banked_charge_frontier

        for seed in (19, 37, 179):
            with self.subTest(seed=seed), self.worker() as env:
                frontier, view = generate_banked_charge_frontier(env, seed)
                self.assertEqual(frontier.choices, ("charge_0", "switch_1"))
                self.assertEqual(view["own"]["switch_timer_ms"], 0)
                self.assertEqual(frontier.restore(env), view)

    def test_generated_banked_charge_fails_closed_when_clock_never_reopens(self):
        from pvpoke_tactical_frontier import generate_banked_charge_frontier

        class NoSwitch:
            steps = 0

            def reset(self, **kwargs):
                return {"phase": "turn", "legal_actions": ["wait", "charge_0"],
                        "own": {"active_slot": 0, "switch_timer_ms": 500}}, {}

            def step(self, action):
                assert action == "wait"
                self.steps += 1
                return (*self.reset()[:1], None, False, False, {})

        env = NoSwitch()
        with self.assertRaisesRegex(FrontierUnavailable, "No verified generated banked charge"):
            generate_banked_charge_frontier(env, 37)
        self.assertEqual(env.steps, 32)

    def test_faint_replacement_requires_the_same_charge_and_a_forced_switch(self):
        for seed in (83, 179, 359):
            scene = replace(SCENE, seed=seed, prefix=SCENE.prefix + ("wait",) * 4,
                            expected_turn=23, faint_replacement_slot=1)
            with self.subTest(seed=seed), self.worker() as env:
                decision = scene.restore(env)
                self.assertEqual(decision["own"]["team"][0]["hp"], 41)
                self.assertEqual(scene.restore(env), decision)
                early = replace(scene, prefix=SCENE.prefix, expected_turn=19)
                with self.assertRaisesRegex(FrontierUnavailable, "No same-turn charge"):
                    early.restore(env)

                class ChangedReplacement:
                    def reset(self, **kwargs):
                        return env.reset(**kwargs)

                    def step(self, action):
                        observation, *rest = env.step(action)
                        if observation and action == "switch_1":
                            observation = {**observation, "recent_events": [
                                {**e, "forced": False} if e["kind"] == "switch" and e["actor"] == "self" else e
                                for e in observation["recent_events"]
                            ]}
                        return observation, *rest

                with self.assertRaisesRegex(FrontierUnavailable, "forced replacement did not preserve"):
                    scene.restore(ChangedReplacement())

    def test_switch_window_rejects_early_or_unavailable_targets_and_changed_fast_move(self):
        from test_battle_api import web
        from pvpoke_team_battle import setup_tactical_trial
        from unittest.mock import patch
        import os
        import re

        gm = json.loads(GAME_DATA.read_bytes())
        species = {row["speciesId"]: row for row in gm["pokemon"]}
        catalog = {sid: {"fastMoves": row["fastMoves"], "chargedMoves": web.engine.charged_move_pool(row)}
                   for sid, row in species.items()}
        pokemon_js = Path("vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text()
        cpms = [float(x) for x in re.search(r"var cpms = \[([^\]]+)\]", pokemon_js)[1].split(",")]
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            own, enemy, template = setup_tactical_trial({"tactical_problem": "switch-window-v1"},
                species=species, catalog=catalog, cpms=cpms, engine=web.engine)
        with QuickPracticeEnvironment(GAME_DATA, own, enemy, ruleset_id=RULESET) as env:
            for seed in (37, 137, 331):
                with self.subTest(seed=seed):
                    frontier = replace(template, seed=seed)
                    view = frontier.restore(env)
                    self.assertEqual(frontier.restore(env), view)
                    self.assertEqual(view["own"]["switch_timer_ms"], 1000)
                    early = replace(frontier, prefix=frontier.prefix[:-1], expected_turn=None)
                    with self.assertRaises(FrontierUnavailable):
                        early.restore(env)
                    with self.assertRaisesRegex(FrontierUnavailable, "one turn away"):
                        replace(frontier, switch_window_slot=2).restore(env)

            # A pure witness mutation: with the same successful public replay,
            # a fast action that no longer locks the next normal turn must
            # invalidate the problem instead of advertising a false difference.
            class ChangedFastMove:
                def reset(self, **kwargs):
                    return env.reset(**kwargs)

                def step(self, action):
                    observation, *rest = env.step(action)
                    if action == "fast" and observation and observation["turn"] == 41:
                        observation = {**observation, "legal_actions": ["wait", "switch_0"]}
                    return observation, *rest

            with self.assertRaisesRegex(FrontierUnavailable, "no longer delays"):
                template.restore(ChangedFastMove())

    def test_switch_catch_requires_opponent_to_throw_on_the_same_turn(self):
        for seed in (59, 191, 307):
            catch = TacticalFrontier(seed, ("fast", "wait") * 5, "turn", ("wait", "switch_2"),
                                     expected_turn=11, switch_catch_slot=2)
            early = replace(catch, prefix=("fast", "wait") * 4, expected_turn=9)
            with self.subTest(seed=seed), self.worker() as env:
                first = catch.restore(env)
                self.assertEqual(first["elapsed_ms"], 5000)
                self.assertEqual(first["own"]["active_slot"], 0)
                self.assertEqual(first["own"]["switch_timer_ms"], 0)
                self.assertEqual(catch.restore(env), first)
                with self.assertRaisesRegex(FrontierUnavailable, "No same-turn charge"):
                    early.restore(env)

    def test_shield_tradeoff_rejects_stale_damage_in_three_held_out_fixtures(self):
        changed = json.loads(GAME_DATA.read_text())
        for move in changed["moves"]:
            if move["moveId"] in {"DRILL_PECK", "DRILL_RUN"}:
                move["power"] = 1
        with TemporaryDirectory() as directory:
            gm = Path(directory) / "gamemaster.json"
            gm.write_text(json.dumps(changed))
            for seed in (17, 43, 101):
                frontier = TacticalFrontier(
                    seed, ("fast", "wait") * 5 + ("fast",), "shield", ("shield_yes", "shield_no"),
                    expected_turn=11, verify_shield_tradeoff=True,
                )
                with self.subTest(seed=seed), self.worker() as env:
                    self.assertEqual(frontier.restore(env)["phase"], "shield")
                with QuickPracticeEnvironment(gm, self.own, self.enemy, ruleset_id=RULESET) as env:
                    with self.assertRaises(FrontierUnavailable):
                        frontier.restore(env)

    def test_damaged_move_data_cannot_silently_requalify_the_position(self):
        changed = json.loads(GAME_DATA.read_text())
        for move in changed["moves"]:
            if move["moveId"] in {"PECK", "DRILL_PECK", "DRILL_RUN"}:
                move["power"] = 1
        with TemporaryDirectory() as directory:
            gm = Path(directory) / "gamemaster.json"
            gm.write_text(json.dumps(changed))
            with QuickPracticeEnvironment(gm, self.own, self.enemy, ruleset_id=RULESET) as env:
                with self.assertRaisesRegex(FrontierUnavailable, "low-HP condition"):
                    SCENE.restore(env)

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
