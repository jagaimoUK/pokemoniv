"""Unit and native integration tests for v4 Discounted TD(lambda) + PBRS policy."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import stat
import tempfile
import unittest

from pvpoke_rl_mc_generalized import GeneralizedMonteCarloPolicy
from pvpoke_rl_mc_train import LearningError, PublicMonteCarloPolicy, play_episode
from test_rl_mc_train import FakeMatch, preview
from test_rl_mc_v3 import _poke, _tactic_view
from tools.rl_mc_v3 import AbstractedMonteCarloPolicy
from tools.rl_td_v4 import (
    DiscountedTDV4Policy,
    GuardedWaitV4Policy,
    VERSION,
    public_battle_potential,
)
from tools.run_rl_multi import run_experiment


class V4TDPolicyTests(unittest.TestCase):
    def test_public_potential_is_bounded_monotonic_and_hides_private_fields(self):
        team_full = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35, hp=150, max_hp=150),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45, hp=120, max_hp=120),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60, hp=180, max_hp=180),
        ]
        team_hurt = deepcopy(team_full)
        team_hurt[0]["hp"] = 30
        team_hurt[0]["energy_points"] = 0

        v_good = _tactic_view(team_full, "clodsire", own_shields=2, enemy_shields=1)
        v_bad = _tactic_view(team_hurt, "clodsire", own_shields=0, enemy_shields=2)
        p_good = public_battle_potential(v_good)
        p_bad = public_battle_potential(v_bad)
        self.assertGreaterEqual(p_good, -1.0)
        self.assertLessEqual(p_good, 1.0)
        self.assertGreaterEqual(p_bad, -1.0)
        self.assertLessEqual(p_bad, 1.0)
        self.assertGreater(p_good, p_bad)

        # Adding arbitrary private/hidden fields must not change potential or state.
        v_injected = deepcopy(v_good)
        v_injected["private_replay"] = {"opponent_team": ["hidden"]}
        v_injected["opponent"]["unseen_ivs"] = [15, 15, 15]
        self.assertEqual(public_battle_potential(v_good), public_battle_potential(v_injected))

        p1 = DiscountedTDV4Policy(seed=11)
        p2 = DiscountedTDV4Policy(seed=11)
        self.assertEqual(p1.choose(v_good, epsilon=0.0), p2.choose(v_injected, epsilon=0.0))

    def test_td_lambda_penalizes_early_hp_losing_wait_even_in_a_winning_episode(self):
        policy = DiscountedTDV4Policy(seed=3, gamma=0.95, td_lambda=0.5, shaping_beta=0.6)
        _, sel_rec = policy.choose(preview(), epsilon=0.0)
        k_early = "1" * 64
        k_mid = "2" * 64
        k_late = "3" * 64

        # Synthetic winning trajectory (+1):
        # Step 0: wait drops public potential from 0.10 to -0.45 immediately.
        # Steps 1..15: fast recovers potential to +0.50 and ends in a verified KO win (+1).
        decisions = [sel_rec, ("tactics", k_early, "wait", 0.10)]
        for i in range(15):
            phi = -0.45 + (0.95 * i / 14.0)
            key = k_mid if i < 14 else k_late
            decisions.append(("tactics", key, "fast", phi))

        policy.learn(decisions, reward=1, selection_reward=1)
        snap = policy.snapshot()["values"]["tactics"]
        q_early_wait = snap[k_early]["wait"][1]
        q_late_fast = snap[k_late]["fast"][1]
        self.assertLess(q_early_wait, 0.0, "HP-losing early wait should get negative TD return")
        self.assertGreater(q_late_fast, 0.5, "Terminal winning fast should get strong positive TD return")
        self.assertGreater(q_late_fast - q_early_wait, 0.8)

    def test_decoupled_exploration_respects_boundary_epsilons(self):
        policy = DiscountedTDV4Policy(seed=5)
        self.assertEqual(policy._effective_epsilon("selection", 0.0), 0.0)
        self.assertEqual(policy._effective_epsilon("tactics", 0.0), 0.0)
        self.assertEqual(policy._effective_epsilon("selection", 1.0), 1.0)
        self.assertEqual(policy._effective_epsilon("tactics", 1.0), 1.0)
        self.assertGreater(
            policy._effective_epsilon("selection", 0.25),
            policy._effective_epsilon("tactics", 0.25),
        )

    def test_timeout_and_invalid_rewards_do_not_update_v4_and_checkpoints_are_isolated(self):
        policy = DiscountedTDV4Policy(seed=7)
        for final in ("timeout", "poisoned", "mislabeled", "boolean_selection"):
            res = play_episode(FakeMatch(final=final), policy, epsilon=0.0, learn=True)
            self.assertEqual(res["status"], "discarded")
            self.assertFalse(res["updated"])
        self.assertEqual(policy.completed_matches, 0)
        self.assertEqual(policy.snapshot()["selection_linear"]["updates"], 0)
        self.assertEqual(policy.snapshot()["values"]["tactics"], {})

        win_res = play_episode(FakeMatch(final="win"), policy, epsilon=0.0, learn=True)
        self.assertTrue(win_res["updated"])
        snap = policy.snapshot()
        self.assertEqual(snap["schema"], VERSION)
        restored = DiscountedTDV4Policy.restore(json.loads(json.dumps(snap)), seed=7)
        self.assertEqual(restored.snapshot(), snap)

        # Cross-version checkpoints must fail closed.
        for other_cls in (PublicMonteCarloPolicy, GeneralizedMonteCarloPolicy, AbstractedMonteCarloPolicy):
            with self.assertRaises(LearningError):
                other_cls.restore(snap)
            with self.assertRaises(LearningError):
                DiscountedTDV4Policy.restore(other_cls(seed=1).snapshot())

        # Out-of-bounds TD config or Q value must fail closed.
        bad = deepcopy(snap)
        bad["td_config"]["gamma"] = 1.5
        with self.assertRaises(LearningError):
            DiscountedTDV4Policy.restore(bad)

        bad_q = deepcopy(snap)
        first_key = next(iter(bad_q["values"]["tactics"]))
        first_act = next(iter(bad_q["values"]["tactics"][first_key]))
        bad_q["values"]["tactics"][first_key][first_act] = [1, 9.5]
        with self.assertRaises(LearningError):
            DiscountedTDV4Policy.restore(bad_q)

    def test_run_experiment_v4_native_smoke_and_checkpoint_protection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ckpt = Path(tmpdir) / "v4-smoke.json"
            report = run_experiment(
                policy_variant="v4", train_episodes=4,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                save_path=ckpt, guarded_ablation=True,
            )
            self.assertTrue(ckpt.is_file())
            self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
            self.assertEqual(report["model_schema"], VERSION)
            self.assertTrue(report["isolation_verified"]["evaluation_learning_disabled"])
            unseen_cov = report["evaluation"]["unseen_rosters_fresh_seeds"]["metrics"]["trained"]["learned_coverage"]
            self.assertGreater(unseen_cov["tactical_state_hit_fraction"], 0.0)
            self.assertEqual(unseen_cov["selection_state_hits"], 2)

            # Verify existing checkpoint is never overwritten.
            raw_before = ckpt.read_bytes()
            with self.assertRaises(FileExistsError):
                run_experiment(
                    policy_variant="v4", train_episodes=2,
                    evaluate_seen=1, evaluate_unseen=1, seed=21,
                    save_path=ckpt,
                )
            self.assertEqual(ckpt.read_bytes(), raw_before)

            # Verify GuardedWaitV4Policy does not mutate restored checkpoint.
            snap = json.loads(raw_before.decode("utf-8"))
            guarded = GuardedWaitV4Policy.restore(snap, seed=21)
            self.assertEqual(json.loads(json.dumps(guarded.snapshot())), snap)


if __name__ == "__main__":
    unittest.main()
