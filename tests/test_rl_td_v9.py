"""Unit and native integration tests for v9 Disguise-Aware TD(lambda) policy."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import stat
import tempfile
import unittest

from pvpoke_rl_mc_generalized import GeneralizedMonteCarloPolicy
from pvpoke_rl_mc_train import LearningError, PublicMonteCarloPolicy, play_episode
from pvpoke_rl_team_env import SixToThreeEnvironment
from test_mimikyu_pr123_integration import MIMIKYU_ROW, make_mimikyu_gm
from test_rl_mc_train import FakeMatch
from test_rl_mc_v3 import _poke, _tactic_view
from tools.rl_mc_v3 import AbstractedMonteCarloPolicy
from tools.rl_multi_env import TRAIN_ROSTERS
from tools.rl_td_v4 import DiscountedTDV4Policy
from tools.rl_td_v5 import EnergySwitchTDV5Policy
from tools.rl_td_v6 import TargetedTDV6Policy
from tools.rl_td_v7 import (
    ADV_FEATURES,
    BRANCH_NAMES,
    ResidualAdvantageTDV7Policy,
    _adv_features_for,
    _extract_tactical_context_v7,
)
from tools.rl_td_v8 import TargetedResidualTDV8Policy
from tools.rl_td_v9 import (
    DisguiseAwareTDV9Policy,
    GuardedWaitV9Policy,
    V9_ADV_FEATURES,
    V9_DISGUISE_ADV_FEATURES,
    VERSION,
    _D_ADV_INDEX,
    _disguise_adv_features_for,
    _disguise_ctx_features_for,
    _disguise_value_features,
    _extract_public_disguise_info,
    _v9_prior_logit,
)
from tools.run_rl_multi import run_experiment, run_multi_seed_experiment


def _wrap_six(roster, prefix):
    return [
        {**deepcopy(row), "combatant_id": f"{prefix}{idx}", "roster_clause_id": row["species"]}
        for idx, row in enumerate(roster)
    ]


class V9DisguisePolicyTests(unittest.TestCase):
    def test_t15_strict_non_mimikyu_equivalence_to_v7(self):
        team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35, hp=25, max_hp=120),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        views = [
            _tactic_view(team, "clodsire", phase="shield", legal=["shield_yes", "shield_no"]),
            _tactic_view(team, "clodsire", phase="replace", legal=["switch_1", "switch_2"]),
            _tactic_view(team, "clodsire", phase="turn", legal=["wait", "fast", "charge_0", "charge_1", "switch_1"]),
            _tactic_view(team, "clodsire", phase="turn", legal=["wait", "fast"]),
        ]
        v7 = ResidualAdvantageTDV7Policy(seed=7)
        v9 = DisguiseAwareTDV9Policy(seed=7)
        for v in views:
            self.assertEqual(v9.choose(v, epsilon=0.0)[0], v7.choose(v, epsilon=0.0)[0])

        # Full non-Mimikyu native train + eval matches v7 bit-for-bit.
        rep_v7 = run_experiment(
            policy_variant="v7", train_episodes=8,
            evaluate_seen=4, evaluate_unseen=4, seed=19, epsilon=0.25,
        )
        rep_v9 = run_experiment(
            policy_variant="v9", train_episodes=8,
            evaluate_seen=4, evaluate_unseen=4, seed=19, epsilon=0.25,
        )
        self.assertEqual(
            rep_v9["checkpoint"]["selection_linear_weights"],
            rep_v7["checkpoint"]["selection_linear_weights"],
        )
        for feat in ADV_FEATURES:
            self.assertEqual(
                rep_v9["checkpoint"]["tactical_adv_weights"][feat],
                rep_v7["checkpoint"]["tactical_adv_weights"][feat],
            )
            self.assertEqual(
                rep_v9["checkpoint"]["tactical_adv_stat_n"][feat],
                rep_v7["checkpoint"]["tactical_adv_stat_n"][feat],
            )
        for d_feat in V9_DISGUISE_ADV_FEATURES:
            self.assertEqual(rep_v9["checkpoint"]["tactical_adv_weights"][d_feat], 0.0)
            self.assertEqual(rep_v9["checkpoint"]["tactical_adv_stat_n"][d_feat], 0)
        for split_key in ("seen_rosters_fresh_seeds", "unseen_rosters_fresh_seeds"):
            for k in ("wins", "losses", "draws"):
                self.assertEqual(
                    rep_v9["evaluation"][split_key]["metrics"]["trained"][k],
                    rep_v7["evaluation"][split_key]["metrics"]["trained"][k],
                )

    def test_t08_t16_public_only_invariance_fail_closed_and_timeouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            gm_path, _ = make_mimikyu_gm(Path(tmp))
            p1 = DisguiseAwareTDV9Policy(seed=11, gamemaster_path=gm_path)
            p2 = DisguiseAwareTDV9Policy(seed=11, gamemaster_path=gm_path)

            base_six = list(TRAIN_ROSTERS["train_base"][:5]) + [MIMIKYU_ROW]
            own = _wrap_six(base_six, "own")
            opp = _wrap_six(base_six, "opp")
            pub = [{"species": r["species"], "roster_clause_id": r["roster_clause_id"]} for r in opp]

            with SixToThreeEnvironment(
                gm_path, own, pub, opp, (0, 1, 5), 0, ruleset_id="great-league-v1"
            ) as env_with, SixToThreeEnvironment(
                gm_path, own, pub, opp, (0, 1, 2), 0, ruleset_id="great-league-v1"
            ) as env_without:
                prev_a, _ = env_with.reset(seed=17)
                prev_b, _ = env_without.reset(seed=17)
                self.assertEqual(p1.choose(prev_a, epsilon=0.0), p2.choose(prev_b, epsilon=0.0))

                obs_a, *_ = env_with.step("0,1,5|5")
                obs_b, *_ = env_without.step("0,1,5|5")
                self.assertEqual(p1.choose(obs_a, epsilon=0.0), p2.choose(obs_b, epsilon=0.0))

                injected = deepcopy(obs_a)
                injected["private_replay"] = {"opponent_bench": ["mimikyu"]}
                injected["opponent"]["hidden_disguise"] = "busted"
                injected["opponent"]["unseen_ivs"] = [0, 15, 15]
                self.assertEqual(p1.choose(obs_a, epsilon=0.0), p2.choose(injected, epsilon=0.0))

            team = [
                _poke("mimikyu", "SHADOW_CLAW", "SHADOW_SNEAK", 45, "PLAY_ROUGH", 60),
                _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
                _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
            ]
            intact_view = _tactic_view(team, "mimikyu")
            intact_view["own"]["team"][0]["disguise"] = "intact"
            intact_view["opponent"]["active_disguise"] = "intact"
            intact_view["opponent"]["revealed"][0]["disguise"] = "intact"

            busted_view = deepcopy(intact_view)
            busted_view["opponent"]["active_disguise"] = "busted"
            busted_view["opponent"]["revealed"][0]["disguise"] = "busted"
            self.assertNotEqual(p1.encode_state(intact_view), p1.encode_state(busted_view))

            bad_opp = deepcopy(intact_view)
            bad_opp["opponent"]["active_disguise"] = "unknown"
            with self.assertRaises(LearningError):
                p1.choose(bad_opp, epsilon=0.0)

            bad_own = deepcopy(intact_view)
            bad_own["own"]["team"][0]["disguise"] = "broken"
            with self.assertRaises(LearningError):
                p1.choose(bad_own, epsilon=0.0)

        # Timeout & malformed episodes discarded cleanly with zero updates.
        for final in ("timeout", "poisoned", "mislabeled", "boolean_selection"):
            res = play_episode(FakeMatch(final=final), p1, epsilon=0.0, learn=True)
            self.assertEqual(res["status"], "discarded")
            self.assertFalse(res["updated"])
        self.assertEqual(p1.completed_matches, 0)
        self.assertEqual(p1._disguise_adv_weights, [0.0] * len(V9_DISGUISE_ADV_FEATURES))

    def test_disguise_intact_shield_conservation_and_busted_separation(self):
        with tempfile.TemporaryDirectory() as tmp:
            gm_path, _ = make_mimikyu_gm(Path(tmp))
            policy = DisguiseAwareTDV9Policy(
                seed=5, gamemaster_path=gm_path,
                min_branch_updates=2, min_feat_samples=2, lcb_z=0.5, deviation_margin=0.04,
            )
            team = [
                _poke("mimikyu", "SHADOW_CLAW", "SHADOW_SNEAK", 45, "PLAY_ROUGH", 60, hp=100, max_hp=120),
                _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
                _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
            ]
            intact_shield = _tactic_view(
                team, "azumarill", phase="shield",
                legal=["shield_yes", "shield_no"], own_shields=2, enemy_shields=2,
            )
            intact_shield["own"]["team"][0]["disguise"] = "intact"

            busted_shield = deepcopy(intact_shield)
            busted_shield["own"]["team"][0]["disguise"] = "busted"

            hp1_intact_shield = deepcopy(intact_shield)
            hp1_intact_shield["own"]["team"][0]["hp"] = 1

            sel_view = FakeMatch(final="win").reset(seed=1)[0]
            _, sel_rec = policy.choose(sel_view, epsilon=0.0)

            d_info = _extract_public_disguise_info(intact_shield)
            ctx = _extract_tactical_context_v7(intact_shield, policy._oracle)
            d_vf = _disguise_value_features(d_info)
            d_cf = _disguise_ctx_features_for("shield", d_info)
            # Check exploration prior encourages shield_no & charge_alt when Disguise intact.
            self.assertLess(_v9_prior_logit("shield", "shield_yes", "shield_yes", d_info), 0.5)
            d_opp_intact = {
                "own_intact": 0.0, "own_busted": 0.0, "own_hp_gt_one": True,
                "opp_intact": 1.0, "opp_busted": 0.0,
            }
            self.assertGreater(
                _v9_prior_logit("charge", "charge_best", "charge_alt", d_opp_intact),
                _v9_prior_logit("charge", "charge_best", "charge_best", d_opp_intact),
            )

            for outcome, chosen_canon in (
                (-1, "shield_yes"), (-1, "shield_yes"),
                (1, "shield_no"), (1, "shield_no"), (1, "shield_no"),
            ):
                is_base = chosen_canon == ctx["baseline"]
                tac_rec = (
                    "tactics", "shield", chosen_canon, is_base, ctx["phi"],
                    ctx["value_feat"] + d_vf,
                    ctx["branch_ctx_feat"] + d_cf,
                    _adv_features_for(ctx, chosen_canon) + _disguise_adv_features_for(ctx, d_info, chosen_canon),
                )
                policy.learn([sel_rec, tac_rec], reward=outcome, selection_reward=outcome)

            idx_intact = _D_ADV_INDEX["sh_own_disguise_intact"]
            self.assertGreater(policy._disguise_adv_weights[idx_intact], 0.0)
            self.assertGreaterEqual(policy._disguise_adv_stat_n[idx_intact], 3)

            # Intact Mimikyu with HP > 1 learns to save shield (shield_no).
            act_intact, _ = policy.choose(intact_shield, epsilon=0.0)
            self.assertEqual(act_intact, "shield_no")
            audit_intact = policy.audit_decision(intact_shield, act_intact)
            self.assertTrue(audit_intact["lcb_deviated"])

            # Busted Mimikyu and 1-HP intact Mimikyu keep heuristic baseline (shield_yes).
            self.assertEqual(policy.choose(busted_shield, epsilon=0.0)[0], "shield_yes")
            self.assertEqual(policy.choose(hp1_intact_shield, epsilon=0.0)[0], "shield_yes")

            # Check snapshot & restore roundtrip and cross-version isolation.
            snap = policy.snapshot()
            self.assertEqual(snap["schema"], VERSION)
            self.assertEqual(tuple(snap["tactical_linear"]["adv_features"]), V9_ADV_FEATURES)
            restored = DisguiseAwareTDV9Policy.restore(
                json.loads(json.dumps(snap)), seed=5, gamemaster_path=gm_path,
            )
            self.assertEqual(restored.snapshot(), snap)

            for other_cls in (
                PublicMonteCarloPolicy,
                GeneralizedMonteCarloPolicy,
                AbstractedMonteCarloPolicy,
                DiscountedTDV4Policy,
                EnergySwitchTDV5Policy,
                TargetedTDV6Policy,
                ResidualAdvantageTDV7Policy,
                TargetedResidualTDV8Policy,
            ):
                with self.assertRaises(LearningError):
                    other_cls.restore(snap)
                with self.assertRaises(LearningError):
                    DisguiseAwareTDV9Policy.restore(other_cls(seed=1).snapshot())

    def test_native_smoke_and_multi_seed_runner_with_freeze_selection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ckpt = Path(tmpdir) / "v9-smoke.json"
            rep = run_experiment(
                policy_variant="v9", train_episodes=4,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                save_path=ckpt, guarded_ablation=True,
            )
            self.assertTrue(ckpt.is_file())
            self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
            self.assertEqual(rep["model_schema"], VERSION)
            snap = json.loads(ckpt.read_text(encoding="utf-8"))
            guarded = GuardedWaitV9Policy.restore(snap, seed=21)
            self.assertEqual(json.loads(json.dumps(guarded.snapshot())), snap)

        multi = run_multi_seed_experiment(
            policy_variant="v9", seeds=(12, 42),
            train_episodes=4, evaluate_seen=2, evaluate_unseen=2,
            freeze_selection=True, stage1_episodes=2,
        )
        self.assertEqual(multi["policy_variant"], "v9")
        self.assertTrue(multi["freeze_selection"])
        self.assertEqual(multi["model_schema"], VERSION)


if __name__ == "__main__":
    unittest.main()
