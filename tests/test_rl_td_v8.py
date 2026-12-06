"""Unit and native integration tests for v8 Rare-Branch Targeted Residual TD(lambda)."""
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
from tools.rl_multi_env import ALL_TRAIN_OPPONENT_TACTIC_POLICIES, OPPONENT_TACTIC_POLICIES
from tools.rl_td_v4 import DiscountedTDV4Policy
from tools.rl_td_v5 import EnergySwitchTDV5Policy
from tools.rl_td_v6 import TargetedTDV6Policy
from tools.rl_td_v7 import (
    ADV_FEATURES,
    BRANCH_NAMES,
    ResidualAdvantageTDV7Policy,
    _ADV_INDEX,
    _adv_features_for,
    _extract_tactical_context_v7,
)
from tools.rl_td_v8 import (
    GuardedWaitV8Policy,
    TargetedResidualTDV8Policy,
    VERSION,
    _v8_prior_logit,
    is_rare_or_undervisited_candidate,
)
from tools.run_rl_multi import (
    build_evaluation_scenarios,
    build_training_schedule,
    run_experiment,
    run_multi_seed_experiment,
)


class V8RareBranchPolicyTests(unittest.TestCase):
    def test_untrained_matches_v6_and_routine_turns_stay_baseline(self):
        team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35, hp=25, max_hp=120),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        views = [
            _tactic_view(team, "clodsire", phase="shield", legal=["shield_yes", "shield_no"]),
            _tactic_view(team, "clodsire", phase="replace", legal=["switch_1", "switch_2"]),
            _tactic_view(team, "clodsire", phase="turn", legal=["wait", "fast", "charge_0", "charge_1", "switch_1"]),
            _tactic_view(team, "clodsire", phase="turn", legal=["wait", "fast", "switch_1"]),
            _tactic_view(team, "clodsire", phase="turn", legal=["wait", "fast"]),
        ]
        v6 = TargetedTDV6Policy(seed=7)
        v8 = TargetedResidualTDV8Policy(seed=7)
        for v in views:
            act6, _ = v6.choose(v, epsilon=0.0)
            act8, _ = v8.choose(v, epsilon=0.0)
            self.assertEqual(act8, act6)

        v8._adv_weights = [2.0] * len(ADV_FEATURES)
        v8._adv_stat_n = [50] * len(ADV_FEATURES)
        v8._adv_stat_sum = [100.0] * len(ADV_FEATURES)
        v8._adv_stat_sq = [200.0] * len(ADV_FEATURES)
        v8._branch_updates = {b: 50 for b in BRANCH_NAMES}
        routine_view = _tactic_view(team, "clodsire", phase="turn", legal=["wait", "fast"])
        act_routine, _ = v8.choose(routine_view, epsilon=0.0)
        self.assertEqual(act_routine, "fast")

    def test_targeted_rare_prior_and_per_feature_adaptive_step(self):
        team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35, hp=20, max_hp=120),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        shield_low = _tactic_view(team, "clodsire", phase="shield", legal=["shield_yes", "shield_no"])
        ctx_low = _extract_tactical_context_v7(shield_low, TargetedResidualTDV8Policy(seed=1)._oracle)
        feat_no = _adv_features_for(ctx_low, "shield_no")
        stat_saturated = [40] * len(ADV_FEATURES)
        self.assertTrue(is_rare_or_undervisited_candidate(feat_no, stat_saturated, 20))
        self.assertLess(
            _v8_prior_logit("shield", "shield_yes", "shield_yes", {"shield_no": True}),
            _v8_prior_logit("shield", "shield_yes", "shield_yes", {"shield_no": False}),
        )

        # Late rare feature keeps higher step size than already-frequent feature.
        p = TargetedResidualTDV8Policy(seed=3, adv_alpha=0.20)
        p._adv_stat_n[_ADV_INDEX["chg_fast_bias"]] = 200
        sel_view = FakeMatch(final="win").reset(seed=1)[0]
        _, sel_rec = p.choose(sel_view, epsilon=0.0)
        tac_rec = (
            "tactics", "shield", "shield_no", False,
            ctx_low["phi"], ctx_low["value_feat"], ctx_low["branch_ctx_feat"], feat_no,
        )
        p.learn([sel_rec, tac_rec], reward=1, selection_reward=1)
        self.assertGreater(p._adv_weights[_ADV_INDEX["sh_own_low_hp"]], 0.05)

    def test_public_only_invariance_and_cross_version_isolation(self):
        team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        tv = _tactic_view(team, "clodsire", phase="shield", legal=["shield_yes", "shield_no"])
        tv_injected = deepcopy(tv)
        tv_injected["private_replay"] = {"opponent_team": ["hidden"]}
        tv_injected["opponent"]["unseen_ivs"] = [15, 15, 15]

        p1 = TargetedResidualTDV8Policy(seed=11)
        p2 = TargetedResidualTDV8Policy(seed=11)
        self.assertEqual(p1.choose(tv, epsilon=0.0)[0], p2.choose(tv_injected, epsilon=0.0)[0])

        for final in ("timeout", "poisoned", "mislabeled", "boolean_selection"):
            res = play_episode(FakeMatch(final=final), p1, epsilon=0.0, learn=True)
            self.assertEqual(res["status"], "discarded")
            self.assertFalse(res["updated"])
        self.assertEqual(p1.completed_matches, 0)

        win_res = play_episode(FakeMatch(final="win"), p1, epsilon=0.25, learn=True)
        self.assertTrue(win_res["updated"])
        snap = p1.snapshot()
        self.assertEqual(snap["schema"], VERSION)
        restored = TargetedResidualTDV8Policy.restore(json.loads(json.dumps(snap)), seed=11)
        self.assertEqual(restored.snapshot(), snap)

        for other_cls in (
            PublicMonteCarloPolicy,
            GeneralizedMonteCarloPolicy,
            AbstractedMonteCarloPolicy,
            DiscountedTDV4Policy,
            EnergySwitchTDV5Policy,
            TargetedTDV6Policy,
            ResidualAdvantageTDV7Policy,
        ):
            with self.assertRaises(LearningError):
                other_cls.restore(snap)
            with self.assertRaises(LearningError):
                TargetedResidualTDV8Policy.restore(other_cls(seed=1).snapshot())

    def test_rare_branch_focus_schedule_isolation_and_native_smoke(self):
        sched = build_training_schedule(24, 12, rare_branch_focus=True)
        self.assertEqual({s["opponent_tactic_policy"] for s in sched}, set(ALL_TRAIN_OPPONENT_TACTIC_POLICIES))
        eval_unseen = build_evaluation_scenarios("unseen", 16, 12)
        self.assertEqual({s["opponent_tactic_policy"] for s in eval_unseen}, set(OPPONENT_TACTIC_POLICIES))

        with tempfile.TemporaryDirectory() as tmpdir:
            ckpt = Path(tmpdir) / "v8-smoke.json"
            rep = run_experiment(
                policy_variant="v8", train_episodes=6,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                save_path=ckpt, guarded_ablation=True, rare_branch_focus=True,
            )
            self.assertTrue(ckpt.is_file())
            self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
            self.assertEqual(rep["model_schema"], VERSION)
            self.assertTrue(rep["rare_branch_focus"])
            self.assertIn("tactical_adv_stat_n", rep["checkpoint"])
            snap = json.loads(ckpt.read_text(encoding="utf-8"))
            guarded = GuardedWaitV8Policy.restore(snap, seed=21)
            self.assertEqual(json.loads(json.dumps(guarded.snapshot())), snap)

        multi = run_multi_seed_experiment(
            policy_variant="v8", seeds=(12, 42),
            train_episodes=6, evaluate_seen=2, evaluate_unseen=2,
            fixed_selection_mode="matched_random", rare_branch_focus=True,
        )
        self.assertEqual(multi["mode"], "local_multi_seed_rl_comparison_v1")
        self.assertTrue(multi["rare_branch_focus"])
        self.assertIsNotNone(multi["training_summary"]["mean_adv_stat_n"])

    def test_two_stage_freeze_selection_protects_weights_and_runs_cleanly(self):
        for cls in (ResidualAdvantageTDV7Policy, TargetedResidualTDV8Policy):
            p = cls(seed=5, freeze_selection=True)
            p._selection_weights = [0.25, 0.5, -0.3, 0.1, 0.2, -0.1, 0.05]
            p._selection_updates = 12
            self.assertEqual(p._effective_selection_epsilon(0.25), 0.0)
            snap_before_sel = list(p._selection_weights)
            res = play_episode(FakeMatch(final="win"), p, epsilon=0.25, learn=True)
            self.assertTrue(res["updated"])
            self.assertEqual(p._selection_weights, snap_before_sel)
            self.assertEqual(p._selection_updates, 12)
            self.assertGreater(p._value_updates, 0)

        with self.assertRaises(ValueError):
            run_experiment(
                policy_variant="v6", train_episodes=2, evaluate_seen=1, evaluate_unseen=1,
                freeze_selection=True,
            )

        rep = run_experiment(
            policy_variant="v8", train_episodes=6, stage1_episodes=4,
            evaluate_seen=2, evaluate_unseen=2, seed=21,
            rare_branch_focus=True, freeze_selection=True,
        )
        self.assertTrue(rep["freeze_selection"])
        self.assertIsNotNone(rep["stage1_training"])
        self.assertEqual(rep["stage1_training"]["episodes"], 4)
        self.assertEqual(
            rep["checkpoint"]["selection_linear_updates"],
            rep["stage1_training"]["complete"],
        )
        self.assertGreater(sum(rep["checkpoint"]["tactical_branch_updates"].values()), 0)


if __name__ == "__main__":
    unittest.main()
