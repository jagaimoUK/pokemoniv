"""Unit and native integration tests for v6 Targeted Exploration TD(lambda) & multi-seed eval."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import random
import stat
import tempfile
import unittest

from pvpoke_rl_mc_generalized import GeneralizedMonteCarloPolicy
from pvpoke_rl_mc_train import LearningError, PublicMonteCarloPolicy, play_episode
from test_rl_mc_train import FakeMatch
from test_rl_mc_v3 import _poke, _tactic_view
from tools.rl_mc_v3 import AbstractedMonteCarloPolicy
from tools.rl_td_v4 import DiscountedTDV4Policy
from tools.rl_td_v5 import EnergySwitchTDV5Policy
from tools.rl_td_v6 import (
    GuardedWaitV6Policy,
    TargetedTDV6Policy,
    VERSION,
    pick_targeted_exploration_action,
    targeted_tactics_epsilon,
)
from tools.run_rl_multi import run_experiment, run_multi_seed_experiment


class V6TargetedPolicyTests(unittest.TestCase):
    def test_targeted_exploration_allocates_budget_to_strategic_branches(self):
        self.assertEqual(targeted_tactics_epsilon(("wait", "fast"), "turn", 0.0), 0.0)
        self.assertEqual(targeted_tactics_epsilon(("wait", "fast"), "turn", 1.0), 1.0)
        self.assertEqual(targeted_tactics_epsilon(("wait",), "turn", 0.25), 0.0)
        routine = targeted_tactics_epsilon(("wait", "fast"), "turn", 0.25)
        shield = targeted_tactics_epsilon(("shield_yes", "shield_no"), "shield", 0.25)
        replace = targeted_tactics_epsilon(("switch_best", "switch_alt"), "replace", 0.25)
        switch_turn = targeted_tactics_epsilon(("wait", "fast", "switch_best"), "turn", 0.25)
        charge_alt = targeted_tactics_epsilon(("wait", "fast", "charge_best", "charge_alt"), "turn", 0.25)
        self.assertLessEqual(routine, 0.02)
        self.assertGreaterEqual(shield, 0.35)
        self.assertGreaterEqual(replace, 0.35)
        self.assertGreaterEqual(switch_turn, 0.35)
        self.assertGreaterEqual(charge_alt, 0.35)

    def test_targeted_picker_prefers_under_visited_strategic_candidates(self):
        rng = random.Random(42)
        table = {"fast": (12, 0.1), "charge_best": (10, 0.2)}
        picks = [
            pick_targeted_exploration_action(
                ("wait", "fast", "charge_best", "charge_alt", "switch_best"),
                "turn", table, rng, min_visits=3,
            )
            for _ in range(30)
        ]
        # Under-visited strategic actions charge_alt and switch_best should dominate.
        self.assertTrue(all(p in ("charge_alt", "switch_best", "wait") for p in picks))
        self.assertGreaterEqual(sum(p in ("charge_alt", "switch_best") for p in picks), 24)

    def test_public_only_invariance_and_checkpoint_isolation(self):
        team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        tv = _tactic_view(team, "clodsire", phase="shield", legal=["shield_yes", "shield_no"])
        tv_injected = deepcopy(tv)
        tv_injected["private_replay"] = {"opponent_team": ["hidden"]}
        tv_injected["opponent"]["unseen_ivs"] = [15, 15, 15]

        p1 = TargetedTDV6Policy(seed=11)
        p2 = TargetedTDV6Policy(seed=11)
        self.assertEqual(p1.choose(tv, epsilon=0.0), p2.choose(tv_injected, epsilon=0.0))

        for final in ("timeout", "poisoned", "mislabeled", "boolean_selection"):
            res = play_episode(FakeMatch(final=final), p1, epsilon=0.0, learn=True)
            self.assertEqual(res["status"], "discarded")
            self.assertFalse(res["updated"])
        self.assertEqual(p1.completed_matches, 0)

        win_res = play_episode(FakeMatch(final="win"), p1, epsilon=0.0, learn=True)
        self.assertTrue(win_res["updated"])
        snap = p1.snapshot()
        self.assertEqual(snap["schema"], VERSION)
        restored = TargetedTDV6Policy.restore(json.loads(json.dumps(snap)), seed=11)
        self.assertEqual(restored.snapshot(), snap)

        for other_cls in (
            PublicMonteCarloPolicy,
            GeneralizedMonteCarloPolicy,
            AbstractedMonteCarloPolicy,
            DiscountedTDV4Policy,
            EnergySwitchTDV5Policy,
        ):
            with self.assertRaises(LearningError):
                other_cls.restore(snap)
            with self.assertRaises(LearningError):
                TargetedTDV6Policy.restore(other_cls(seed=1).snapshot())

    def test_v6_audit_tracks_lcb_deviations_and_multi_seed_runner_works(self):
        policy = TargetedTDV6Policy(seed=5)
        team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        tv = _tactic_view(team, "clodsire", legal=["wait", "fast", "switch_1"])
        _, key, _ = policy.encode_state(tv)
        policy._values["tactics"][key] = {
            "fast": (10, -0.2),
            "switch_best": (10, 0.5),
        }
        chosen, _ = policy.choose(tv, epsilon=0.0)
        self.assertEqual(chosen, "switch_1")
        audit = policy.audit_decision(tv, chosen)
        self.assertTrue(audit["lcb_comparable"])
        self.assertTrue(audit["lcb_deviated"])

        with tempfile.TemporaryDirectory() as tmpdir:
            ckpt = Path(tmpdir) / "v6-smoke.json"
            rep = run_experiment(
                policy_variant="v6", train_episodes=4,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                save_path=ckpt, guarded_ablation=True,
            )
            self.assertTrue(ckpt.is_file())
            self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
            self.assertEqual(rep["model_schema"], VERSION)
            self.assertIn("lcb_audit", rep["evaluation"]["unseen_rosters_fresh_seeds"]["metrics"]["trained"])
            snap = json.loads(ckpt.read_text(encoding="utf-8"))
            guarded = GuardedWaitV6Policy.restore(snap, seed=21)
            self.assertEqual(json.loads(json.dumps(guarded.snapshot())), snap)

        multi = run_multi_seed_experiment(
            policy_variant="v6", seeds=(12, 42),
            train_episodes=4, evaluate_seen=2, evaluate_unseen=2,
            fixed_selection_mode="matched_random",
        )
        self.assertEqual(multi["mode"], "local_multi_seed_rl_comparison_v1")
        self.assertEqual(multi["seeds"], [12, 42])
        self.assertEqual(
            multi["aggregated_evaluation"]["unseen_rosters_fresh_seeds"]["metrics"]["trained"]["episodes"],
            4,
        )


if __name__ == "__main__":
    unittest.main()
