"""Unit and native integration tests for v5 Energy/Switch-Aware TD(lambda) + LCB policy."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import stat
import tempfile
import unittest

from pvpoke_rl_mc_generalized import GeneralizedMonteCarloPolicy
from pvpoke_rl_mc_train import LearningError, PublicMonteCarloPolicy, play_episode
from test_rl_mc_train import FakeMatch
from test_rl_mc_v3 import _poke, _tactic_view
from tools.rl_mc_v3 import AbstractedMonteCarloPolicy
from tools.rl_td_v4 import DiscountedTDV4Policy
from tools.rl_td_v5 import (
    EnergySwitchTDV5Policy,
    GuardedWaitV5Policy,
    VERSION,
    abstract_tactical_view_v5,
    lcb_select_canonical,
)
from tools.rl_mc_v3 import get_public_oracle
from tools.run_rl_multi import run_experiment


class V5TDPolicyTests(unittest.TestCase):
    def test_lcb_selection_prevents_v4_wait_loop_while_allowing_strong_challengers(self):
        # Exact numbers from v4's 1-state wait loop: wait(n=41, q=-0.184) vs fast(n=15, q=-0.241).
        loop_table = {"wait": (41, -0.184), "fast": (15, -0.241)}
        self.assertEqual(
            lcb_select_canonical(("wait", "fast"), loop_table),
            "fast",
            "LCB must not deviate to wait on small noisy negative-Q margin",
        )

        # Insufficient visits (< 3) must stay on baseline even with high mean.
        low_visit = {"fast": (10, -0.2), "switch_best": (2, 0.9)}
        self.assertEqual(lcb_select_canonical(("wait", "fast", "switch_best"), low_visit), "fast")

        # Genuinely superior challenger with sufficient support clears LCB and is chosen.
        strong_challenger = {"fast": (10, -0.2), "switch_best": (10, 0.45)}
        self.assertEqual(
            lcb_select_canonical(("wait", "fast", "switch_best"), strong_challenger),
            "switch_best",
        )

    def test_energy_and_switch_lock_distinguish_public_states_without_private_leak(self):
        oracle = get_public_oracle()
        team_low_e = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        team_low_e[0]["energy_points"] = 10
        team_high_e = deepcopy(team_low_e)
        team_high_e[0]["energy_points"] = 80

        v_low_unlocked = _tactic_view(team_low_e, "clodsire", phase="shield", legal=["shield_yes", "shield_no"])
        v_high_unlocked = _tactic_view(team_high_e, "clodsire", phase="shield", legal=["shield_yes", "shield_no"])
        v_high_locked = deepcopy(v_high_unlocked)
        v_high_locked["own"]["switch_timer_ms"] = 25000

        k_low, _, _, _ = abstract_tactical_view_v5(v_low_unlocked, oracle)
        k_high, _, _, _ = abstract_tactical_view_v5(v_high_unlocked, oracle)
        k_locked, _, _, _ = abstract_tactical_view_v5(v_high_locked, oracle)
        self.assertNotEqual(k_low, k_high)
        self.assertNotEqual(k_high, k_locked)

        # Private/hidden fields must never affect v5 state or choice.
        v_injected = deepcopy(v_high_locked)
        v_injected["private_replay"] = {"opponent_team": ["secret"]}
        v_injected["opponent"]["unseen_ivs"] = [15, 15, 15]
        k_inj, _, _, _ = abstract_tactical_view_v5(v_injected, oracle)
        self.assertEqual(k_locked, k_inj)
        p1 = EnergySwitchTDV5Policy(seed=7)
        p2 = EnergySwitchTDV5Policy(seed=7)
        self.assertEqual(p1.choose(v_high_locked, epsilon=0.0), p2.choose(v_injected, epsilon=0.0))

    def test_timeout_excluded_and_cross_version_checkpoints_fail_closed(self):
        policy = EnergySwitchTDV5Policy(seed=5)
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
        restored = EnergySwitchTDV5Policy.restore(json.loads(json.dumps(snap)), seed=5)
        self.assertEqual(restored.snapshot(), snap)

        for other_cls in (
            PublicMonteCarloPolicy,
            GeneralizedMonteCarloPolicy,
            AbstractedMonteCarloPolicy,
            DiscountedTDV4Policy,
        ):
            with self.assertRaises(LearningError):
                other_cls.restore(snap)
            with self.assertRaises(LearningError):
                EnergySwitchTDV5Policy.restore(other_cls(seed=1).snapshot())

        bad = deepcopy(snap)
        bad["td_config"]["lcb_min_visits"] = 0
        with self.assertRaises(LearningError):
            EnergySwitchTDV5Policy.restore(bad)

    def test_run_experiment_v5_free_and_fixed_selection_modes_and_checkpoint_protection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ckpt = Path(tmpdir) / "v5-smoke.json"
            free_rep = run_experiment(
                policy_variant="v5", train_episodes=4,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                save_path=ckpt, guarded_ablation=True,
            )
            self.assertTrue(ckpt.is_file())
            self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
            self.assertEqual(free_rep["model_schema"], VERSION)
            self.assertIsNone(free_rep["fixed_selection_mode"])
            unseen_cov = free_rep["evaluation"]["unseen_rosters_fresh_seeds"]["metrics"]["trained"]["learned_coverage"]
            self.assertGreater(unseen_cov["tactical_state_hit_fraction"], 0.0)

            # Eval-only with matched_random fixed selection must match all candidates' selections and not touch ckpt.
            raw_before = ckpt.read_bytes()
            fixed_rep = run_experiment(
                policy_variant="v5", train_episodes=0,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                load_path=ckpt, guarded_ablation=True,
                fixed_selection_mode="matched_random",
            )
            self.assertEqual(ckpt.read_bytes(), raw_before)
            self.assertEqual(fixed_rep["fixed_selection_mode"], "matched_random")
            for split in ("seen_rosters_fresh_seeds", "unseen_rosters_fresh_seeds"):
                paired = fixed_rep["evaluation"][split]["paired"]
                self.assertEqual(paired["trained_vs_fixed"]["same_selection"], 2)
                self.assertEqual(paired["trained_vs_fixed"]["different_selection"], 0)
                self.assertEqual(paired["trained_vs_untrained"]["same_selection"], 2)
                self.assertEqual(paired["trained_vs_untrained"]["different_selection"], 0)

            # Overwriting existing checkpoint must fail closed.
            with self.assertRaises(FileExistsError):
                run_experiment(
                    policy_variant="v5", train_episodes=2,
                    evaluate_seen=1, evaluate_unseen=1, seed=21,
                    save_path=ckpt,
                )
            self.assertEqual(ckpt.read_bytes(), raw_before)

            # GuardedWaitV5Policy restores cleanly without mutation.
            snap = json.loads(raw_before.decode("utf-8"))
            guarded = GuardedWaitV5Policy.restore(snap, seed=21)
            self.assertEqual(json.loads(json.dumps(guarded.snapshot())), snap)


if __name__ == "__main__":
    unittest.main()
