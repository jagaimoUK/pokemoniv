"""Unit and native integration tests for v7 Residual Tactical Advantage TD(lambda)."""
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
from tools.rl_td_v5 import EnergySwitchTDV5Policy
from tools.rl_td_v6 import TargetedTDV6Policy
from tools.rl_td_v7 import (
    ADV_FEATURES,
    BRANCH_NAMES,
    GuardedWaitV7Policy,
    ResidualAdvantageTDV7Policy,
    VERSION,
    _ADV_INDEX,
    _adv_features_for,
    _extract_tactical_context_v7,
)
from tools.run_rl_multi import run_experiment, run_multi_seed_experiment


class V7ResidualPolicyTests(unittest.TestCase):
    def test_untrained_matches_v6_heuristic_and_routine_turns_stay_baseline(self):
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
        v7 = ResidualAdvantageTDV7Policy(seed=7)
        for v in views:
            act6, _ = v6.choose(v, epsilon=0.0)
            act7, rec7 = v7.choose(v, epsilon=0.0)
            self.assertEqual(act7, act6)
            self.assertEqual(rec7[0], "tactics")
            ctx = _extract_tactical_context_v7(v, v7._oracle)
            self.assertEqual(_adv_features_for(ctx, ctx["baseline"]), (0.0,) * len(ADV_FEATURES))

        # Routine turn never deviates even if all advantage weights & sample counts are saturated positive.
        v7._adv_weights = [2.0] * len(ADV_FEATURES)
        v7._adv_stat_n = [50] * len(ADV_FEATURES)
        v7._adv_stat_sum = [100.0] * len(ADV_FEATURES)
        v7._adv_stat_sq = [200.0] * len(ADV_FEATURES)
        v7._branch_updates = {b: 50 for b in BRANCH_NAMES}
        routine_view = _tactic_view(team, "clodsire", phase="turn", legal=["wait", "fast"])
        act_routine, _ = v7.choose(routine_view, epsilon=0.0)
        self.assertEqual(act_routine, "fast")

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
        tv_injected["opponent"]["hidden_charge_energy"] = 99

        p1 = ResidualAdvantageTDV7Policy(seed=11)
        p2 = ResidualAdvantageTDV7Policy(seed=11)
        self.assertEqual(p1.choose(tv, epsilon=0.0)[0], p2.choose(tv_injected, epsilon=0.0)[0])

        for final in ("timeout", "poisoned", "mislabeled", "boolean_selection"):
            res = play_episode(FakeMatch(final=final), p1, epsilon=0.0, learn=True)
            self.assertEqual(res["status"], "discarded")
            self.assertFalse(res["updated"])
        self.assertEqual(p1.completed_matches, 0)
        self.assertEqual(p1._value_updates, 0)
        self.assertEqual(p1._adv_weights, [0.0] * len(ADV_FEATURES))

        win_res = play_episode(FakeMatch(final="win"), p1, epsilon=0.25, learn=True)
        self.assertTrue(win_res["updated"])
        snap = p1.snapshot()
        self.assertEqual(snap["schema"], VERSION)
        restored = ResidualAdvantageTDV7Policy.restore(json.loads(json.dumps(snap)), seed=11)
        self.assertEqual(restored.snapshot(), snap)

        for other_cls in (
            PublicMonteCarloPolicy,
            GeneralizedMonteCarloPolicy,
            AbstractedMonteCarloPolicy,
            DiscountedTDV4Policy,
            EnergySwitchTDV5Policy,
            TargetedTDV6Policy,
        ):
            with self.assertRaises(LearningError):
                other_cls.restore(snap)
            with self.assertRaises(LearningError):
                ResidualAdvantageTDV7Policy.restore(other_cls(seed=1).snapshot())

    def test_residual_learning_adapts_strategic_branch_deviation(self):
        policy = ResidualAdvantageTDV7Policy(
            seed=3, min_branch_updates=2, min_feat_samples=2, lcb_z=0.5, deviation_margin=0.04,
        )
        team_low = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35, hp=20, max_hp=120),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        team_low[0]["energy_points"] = 10
        shield_view = _tactic_view(
            team_low, "clodsire", phase="shield",
            legal=["shield_yes", "shield_no"], own_shields=2, enemy_shields=1,
        )
        sel_view = FakeMatch(final="win").reset(seed=1)[0]
        _, sel_rec = policy.choose(sel_view, epsilon=0.0)

        # Teach that shield_yes on low HP yields negative return while shield_no yields positive.
        for outcome, chosen_canon in ((-1, "shield_yes"), (-1, "shield_yes"), (1, "shield_no"), (1, "shield_no"), (1, "shield_no")):
            ctx = _extract_tactical_context_v7(shield_view, policy._oracle)
            is_base = chosen_canon == ctx["baseline"]
            tac_rec = (
                "tactics", "shield", chosen_canon, is_base,
                ctx["phi"], ctx["value_feat"], ctx["branch_ctx_feat"],
                _adv_features_for(ctx, chosen_canon),
            )
            policy.learn([sel_rec, tac_rec], reward=outcome, selection_reward=outcome)

        self.assertGreater(policy._adv_weights[_ADV_INDEX["sh_own_low_hp"]], 0.0)
        chosen, _ = policy.choose(shield_view, epsilon=0.0)
        self.assertEqual(chosen, "shield_no")
        audit = policy.audit_decision(shield_view, chosen)
        self.assertTrue(audit["lcb_comparable"])
        self.assertTrue(audit["lcb_deviated"])

    def test_native_smoke_evaluation_and_multi_seed_runner(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ckpt = Path(tmpdir) / "v7-smoke.json"
            rep = run_experiment(
                policy_variant="v7", train_episodes=6,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                save_path=ckpt, guarded_ablation=True,
            )
            self.assertTrue(ckpt.is_file())
            self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
            self.assertEqual(rep["model_schema"], VERSION)
            self.assertIn("tactical_branch_updates", rep["checkpoint"])
            self.assertIn("lcb_audit", rep["evaluation"]["unseen_rosters_fresh_seeds"]["metrics"]["trained"])
            snap = json.loads(ckpt.read_text(encoding="utf-8"))
            guarded = GuardedWaitV7Policy.restore(snap, seed=21)
            self.assertEqual(json.loads(json.dumps(guarded.snapshot())), snap)

        multi = run_multi_seed_experiment(
            policy_variant="v7", seeds=(12, 42),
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
