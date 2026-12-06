"""Unit and integration tests for v3 public-only abstracted & factorized MC policy."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import stat
import tempfile
import unittest

from pvpoke_rl_mc_generalized import GeneralizedMonteCarloPolicy
from pvpoke_rl_mc_train import LearningError, PublicMonteCarloPolicy, play_episode
from pvpoke_rl_team_preview import SixToThreeSelection
from test_rl_mc_train import FakeMatch, preview
from tools.rl_mc_v3 import (
    AbstractedMonteCarloPolicy,
    GuardedWaitV3Policy,
    SELECTION_FEATURES,
    VERSION,
    abstract_tactical_view,
    get_public_oracle,
    selection_features_for,
    type_effectiveness,
)
from tools.rl_multi_env import HELDOUT_UNSEEN_ROSTERS, TRAIN_ROSTERS, build_matchup_rosters
from tools.run_rl_multi import run_experiment


def _tactic_view(own_team, enemy_species, *, phase="turn", legal=None,
                 enemy_seen_moves=None, own_shields=2, enemy_shields=2,
                 active_slot=0):
    if legal is None:
        legal = ["wait", "fast", "charge_0", "charge_1", "switch_1", "switch_2"]
    return {
        "schema": "rl-native-3v3-v1",
        "ruleset_id": "great-league-v1",
        "phase": phase,
        "legal_actions": list(legal),
        "own": {
            "active_slot": active_slot,
            "shields": own_shields,
            "switch_timer_ms": 0,
            "team": own_team,
        },
        "opponent": {
            "active_species": enemy_species,
            "shields": enemy_shields,
            "revealed": [{
                "species": enemy_species,
                "hp_bucket_5pct": 16,
                "fainted": False,
                "seen_moves": list(enemy_seen_moves or []),
            }],
        },
    }


def _poke(species, fast, c0, e0, c1, e1, hp=120, max_hp=150):
    return {
        "species": species,
        "hp": hp,
        "max_hp": max_hp,
        "energy_points": 60,
        "buffs": [0, 0],
        "cooldown_ms": 0,
        "fast_move": fast,
        "charged_moves": [
            {"move_id": c0, "energy_cost": e0},
            {"move_id": c1, "energy_cost": e1},
        ],
    }


class V3PolicyTests(unittest.TestCase):
    def test_type_effectiveness_matches_pvpoke_multipliers(self):
        self.assertAlmostEqual(type_effectiveness("water", ("ground",)), 1.6)
        self.assertAlmostEqual(type_effectiveness("ground", ("flying",)), 0.390625)
        self.assertAlmostEqual(type_effectiveness("poison", ("steel",)), 0.390625)
        self.assertAlmostEqual(type_effectiveness("grass", ("water", "ground")), 1.6 * 1.6)
        self.assertAlmostEqual(type_effectiveness("fighting", ("normal", "fairy")), 1.6 * 0.625)

    def test_public_only_invariance_for_selection_and_tactics(self):
        own, pub, opp = build_matchup_rosters(
            TRAIN_ROSTERS["train_base"], HELDOUT_UNSEEN_ROSTERS["unseen_primeape_alpha"]
        )
        opp_alt = deepcopy(opp)
        opp_alt[0]["atk"] = 15
        opp_alt[0]["charged1"] = "CLOSE_COMBAT"
        sel_a = SixToThreeSelection(own, pub, opp, (0, 1, 2), 0, ruleset_id="great-league-v1").observe()
        sel_b = SixToThreeSelection(own, pub, opp_alt, (3, 4, 5), 5, ruleset_id="great-league-v1").observe()

        oracle = get_public_oracle()
        for act in sel_a["legal_actions"][:10]:
            self.assertEqual(
                selection_features_for(sel_a, act, oracle),
                selection_features_for(sel_b, act, oracle),
            )
        p1 = AbstractedMonteCarloPolicy(seed=7)
        p2 = AbstractedMonteCarloPolicy(seed=7)
        self.assertEqual(p1.choose(sel_a, epsilon=0.0), p2.choose(sel_b, epsilon=0.0))

        # Tactical invariance under injected private fields.
        team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        tv = _tactic_view(team, "clodsire")
        tv_injected = deepcopy(tv)
        tv_injected["private_replay"] = {"opponent_team": ["hidden"]}
        tv_injected["opponent"]["unseen_ivs"] = [0, 15, 15]
        self.assertEqual(p1.encode_state(tv), p2.encode_state(tv_injected))
        self.assertEqual(p1.choose(tv, epsilon=0.0), p2.choose(tv_injected, epsilon=0.0))

    def test_canonical_action_mapping_is_slot_and_move_order_invariant(self):
        oracle = get_public_oracle()
        # Swap charged move order (ICE_BEAM vs HYDRO_PUMP against skarmory) and bench slots 1 & 2.
        team_a = [
            _poke("azumarill", "BUBBLE", "PLAY_ROUGH", 60, "HYDRO_PUMP", 75),
            _poke("quagsire", "MUD_SHOT", "AQUA_TAIL", 35, "STONE_EDGE", 55),
            _poke("wigglytuff", "CHARM", "ICY_WIND", 45, "SWIFT", 35),
        ]
        team_b = [
            _poke("azumarill", "BUBBLE", "HYDRO_PUMP", 75, "PLAY_ROUGH", 60),
            _poke("wigglytuff", "CHARM", "ICY_WIND", 45, "SWIFT", 35),
            _poke("quagsire", "MUD_SHOT", "AQUA_TAIL", 35, "STONE_EDGE", 55),
        ]
        key_a, legal_a, r2c_a, c2r_a = abstract_tactical_view(_tactic_view(team_a, "skarmory"), oracle)
        key_b, legal_b, r2c_b, c2r_b = abstract_tactical_view(_tactic_view(team_b, "skarmory"), oracle)
        self.assertEqual(key_a, key_b)
        self.assertEqual(legal_a, legal_b)
        # Against skarmory (steel/flying), HYDRO_PUMP (water, neutral, STAB) beats PLAY_ROUGH (fairy, resisted).
        self.assertEqual(c2r_a["charge_best"], "charge_1")
        self.assertEqual(c2r_b["charge_best"], "charge_0")
        # Quagsire (water/ground, resists steel) beats Wigglytuff (fairy, weak to steel) as switch_best.
        self.assertEqual(c2r_a["switch_best"], "switch_1")
        self.assertEqual(c2r_b["switch_best"], "switch_2")
        self.assertEqual(r2c_a["charge_1"], "charge_best")
        self.assertEqual(r2c_b["charge_0"], "charge_best")

    def test_unseen_species_and_moves_reuse_trained_tactical_states_and_selection_weights(self):
        policy = AbstractedMonteCarloPolicy(seed=3)
        # Train on quagsire (water/ground) vs fearow (normal/flying) where STONE_EDGE hits SE.
        train_team = [
            _poke("quagsire", "MUD_SHOT", "STONE_EDGE", 55, "AQUA_TAIL", 35),
            _poke("skarmory", "STEEL_WING", "SKY_ATTACK", 50, "BRAVE_BIRD", 55),
            _poke("wigglytuff", "CHARM", "ICY_WIND", 45, "SWIFT", 35),
        ]
        train_tv = _tactic_view(train_team, "fearow", legal=["wait", "fast", "charge_0"])
        sel_view = preview()
        _, sel_rec = policy.choose(sel_view, epsilon=0.0)
        _, tac_rec = policy.choose(train_tv, epsilon=0.0)
        # Before training, audit reports zero learned coverage.
        self.assertFalse(policy.audit_decision(sel_view, sel_rec[2])["has_state"])
        self.assertFalse(policy.audit_decision(train_tv, "charge_0")["has_state"])

        policy.learn([sel_rec, tac_rec], reward=1, selection_reward=1)
        self.assertEqual(policy.completed_matches, 1)

        # Now evaluate on an UNSEEN species (primeape with ICE_PUNCH, SE vs fearow, weak to flying).
        unseen_team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35),
            _poke("clodsire", "MUD_SHOT", "MEGAHORN", 55, "SLUDGE_BOMB", 50),
            _poke("azumarill", "ROCK_SMASH", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        unseen_tv = _tactic_view(unseen_team, "fearow", legal=["wait", "fast", "charge_0"])
        # Same matchup abstraction: neutral/SE offense? Wait: quagsire has neutral/SE offense & neutral threat vs fearow;
        # let's check both primeape vs clodsire (SE ice_punch vs ground, neutral threat) or direct key transfer:
        # Compare primeape (ICE_PUNCH=SE vs fearow, threat=SE flying vs fighting) vs clodsire?
        # Quagsire vs skarmory? Actually fearow hits quagsire neutral, hits primeape SE.
        # Let's check unseen primeape with ICE_PUNCH vs quagsire? Let's test exact matching matchup class:
        # Train on wigglytuff (normal/fairy, ICY_WIND=SE vs fearow, neutral threat from normal/flying) ->
        # Same class as quagsire vs fearow!
        unseen_match_team = [
            _poke("primeape", "KARATE_CHOP", "ICE_PUNCH", 40, "CLOSE_COMBAT", 45),
            _poke("clodsire", "MUD_SHOT", "MEGAHORN", 55, "SLUDGE_BOMB", 50),
            _poke("azumarill", "ROCK_SMASH", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        # Primeape vs clodsire: ICE_PUNCH is SE vs clodsire (poison/ground), and clodsire STAB (poison/ground) is neutral vs fighting!
        # Same matchup tiers (offense=SE [2], enemy_threat=neutral [1]) as quagsire vs fearow!
        unseen_same_class_tv = _tactic_view(unseen_match_team, "clodsire", legal=["wait", "fast", "charge_0"])
        audit = policy.audit_decision(unseen_same_class_tv, "charge_0")
        self.assertTrue(audit["has_state"], "Unseen species primeape should reuse abstracted tactical state")
        self.assertTrue(audit["has_action"], "Unseen move ICE_PUNCH should reuse canonical charge_best")
        self.assertGreater(audit["learned_return"], 0.0)

        # Selection linear weights also activate on unseen rosters.
        own_u, pub_u, opp_u = build_matchup_rosters(
            HELDOUT_UNSEEN_ROSTERS["unseen_primeape_alpha"],
            HELDOUT_UNSEEN_ROSTERS["unseen_primeape_beta"],
        )
        unseen_sel = SixToThreeSelection(own_u, pub_u, opp_u, (0, 1, 2), 0, ruleset_id="great-league-v1").observe()
        chosen_sel, _ = policy.choose(unseen_sel, epsilon=0.0)
        sel_audit = policy.audit_decision(unseen_sel, chosen_sel)
        self.assertTrue(sel_audit["has_state"])
        self.assertTrue(sel_audit["has_action"])

    def test_timeout_does_not_update_v3_and_checkpoint_isolation_holds(self):
        policy = AbstractedMonteCarloPolicy(seed=5)
        for final in ("timeout", "poisoned", "mislabeled", "boolean_selection"):
            res = play_episode(FakeMatch(final=final), policy, epsilon=0.0, learn=True)
            self.assertEqual(res["status"], "discarded")
            self.assertFalse(res["updated"])
        self.assertEqual(policy.completed_matches, 0)
        self.assertEqual(policy.snapshot()["selection_linear"]["updates"], 0)
        self.assertEqual(policy.snapshot()["values"]["tactics"], {})

        # Valid win updates policy and round-trips cleanly.
        win_res = play_episode(FakeMatch(final="win"), policy, epsilon=0.0, learn=True)
        self.assertTrue(win_res["updated"])
        snap = policy.snapshot()
        self.assertEqual(snap["schema"], VERSION)
        restored = AbstractedMonteCarloPolicy.restore(json.loads(json.dumps(snap)), seed=5)
        self.assertEqual(restored.snapshot(), snap)

        # Cross-version checkpoints must fail closed.
        with self.assertRaises(LearningError):
            PublicMonteCarloPolicy.restore(snap)
        with self.assertRaises(LearningError):
            GeneralizedMonteCarloPolicy.restore(snap)
        with self.assertRaises(LearningError):
            AbstractedMonteCarloPolicy.restore(PublicMonteCarloPolicy(seed=1).snapshot())

        # Corrupted weights must fail closed.
        bad = deepcopy(snap)
        bad["selection_linear"]["weights"][0] = 999.0
        with self.assertRaises(LearningError):
            AbstractedMonteCarloPolicy.restore(bad)

    def test_pessimistic_q_and_guarded_wait_v3_prevent_unproven_wait_spiral(self):
        policy = AbstractedMonteCarloPolicy(seed=9)
        team = [
            _poke("primeape", "COUNTER", "ICE_PUNCH", 40, "NIGHT_SLASH", 35),
            _poke("skarmory", "AIR_SLASH", "SKY_ATTACK", 50, "DRILL_RUN", 45),
            _poke("azumarill", "BUBBLE", "ICE_BEAM", 55, "PLAY_ROUGH", 60),
        ]
        tv = _tactic_view(team, "clodsire", legal=["wait", "fast"])
        _, sel_rec = policy.choose(preview(), epsilon=0.0)
        _, key, _ = policy.encode_state(tv)
        # After 1 loss on fast, unseen wait must NOT override fast under pessimistic_q.
        policy.learn([sel_rec, ("tactics", key, "fast")], reward=-1, selection_reward=-1)
        self.assertEqual(policy.choose(tv, epsilon=0.0)[0], "fast")

        # After 1 noisy win on wait, base v3 prefers wait (-0.33 > -1.0), whereas
        # GuardedWaitV3Policy requires >=2 wait visits and preserves the checkpoint.
        policy.learn([sel_rec, ("tactics", key, "wait")], reward=1, selection_reward=1)
        snap = deepcopy(policy.snapshot())
        base = AbstractedMonteCarloPolicy.restore(snap, seed=9)
        guarded = GuardedWaitV3Policy.restore(snap, seed=9)
        self.assertEqual(base.choose(tv, epsilon=0.0)[0], "wait")
        self.assertEqual(guarded.choose(tv, epsilon=0.0)[0], "fast")
        self.assertEqual(guarded.snapshot(), snap)

    def test_run_experiment_v3_native_smoke_and_checkpoint_protection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ckpt = Path(tmpdir) / "v3-smoke.json"
            report = run_experiment(
                policy_variant="v3", train_episodes=4,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                save_path=ckpt, guarded_ablation=True,
            )
            self.assertTrue(ckpt.is_file())
            self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
            self.assertEqual(report["model_schema"], VERSION)
            self.assertTrue(report["isolation_verified"]["disjoint_split_eval_rng"])
            unseen_cov = report["evaluation"]["unseen_rosters_fresh_seeds"]["metrics"]["trained"]["learned_coverage"]
            self.assertGreater(unseen_cov["tactical_state_hit_fraction"], 0.0)
            self.assertEqual(unseen_cov["selection_state_hits"], 2)

            # Existing checkpoint must not be overwritten.
            raw_before = ckpt.read_bytes()
            with self.assertRaises(FileExistsError):
                run_experiment(
                    policy_variant="v3", train_episodes=2,
                    evaluate_seen=1, evaluate_unseen=1, seed=21,
                    save_path=ckpt,
                )
            self.assertEqual(ckpt.read_bytes(), raw_before)


if __name__ == "__main__":
    unittest.main()
