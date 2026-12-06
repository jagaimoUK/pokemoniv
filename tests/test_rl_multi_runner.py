"""Tests for multi-roster, multi-opponent RL runner, isolation, and checkpoint protection."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from pvpoke_rl_mc_generalized import GeneralizedMonteCarloPolicy
from pvpoke_rl_mc_train import PublicMonteCarloPolicy
from tools.rl_multi_env import (
    HELDOUT_UNSEEN_ROSTERS,
    OPPONENT_SELECTION_POLICIES,
    OPPONENT_TACTIC_POLICIES,
    TRAIN_ROSTERS,
    assert_disjoint_rosters,
    build_matchup_rosters,
    select_opponent_trio,
)
from tools.run_rl_multi import (
    build_evaluation_scenarios,
    build_training_schedule,
    evaluate_split,
    run_experiment,
)


class MultiRunnerUnitTests(unittest.TestCase):
    def test_train_and_unseen_rosters_are_strictly_disjoint(self):
        assert_disjoint_rosters(TRAIN_ROSTERS, HELDOUT_UNSEEN_ROSTERS)
        train_species = {row["species"] for r in TRAIN_ROSTERS.values() for row in r}
        unseen_species = {row["species"] for r in HELDOUT_UNSEEN_ROSTERS.values() for row in r}
        self.assertNotIn("primeape", train_species)
        self.assertIn("primeape", unseen_species)

        overlapping = dict(HELDOUT_UNSEEN_ROSTERS)
        overlapping["leak"] = TRAIN_ROSTERS["train_base"]
        with self.assertRaises(ValueError):
            assert_disjoint_rosters(TRAIN_ROSTERS, overlapping)

    def test_train_and_eval_seed_windows_are_disjoint(self):
        train = build_training_schedule(24, 12)
        seen = build_evaluation_scenarios("seen", 12, 12)
        unseen = build_evaluation_scenarios("unseen", 12, 12)
        t_seeds = {s["episode_seed"] for s in train}
        s_seeds = {s["episode_seed"] for s in seen}
        u_seeds = {s["episode_seed"] for s in unseen}
        self.assertFalse(t_seeds & s_seeds)
        self.assertFalse(t_seeds & u_seeds)
        self.assertFalse(s_seeds & u_seeds)

        # Every configured opponent tactic & selection policy appears in training.
        self.assertEqual(
            {s["opponent_tactic_policy"] for s in train},
            set(OPPONENT_TACTIC_POLICIES),
        )
        self.assertEqual(
            {s["opponent_selection_policy"] for s in train},
            set(OPPONENT_SELECTION_POLICIES),
        )

    def test_public_matchup_view_omits_hidden_opponent_moves_and_ivs(self):
        own, pub, opp = build_matchup_rosters(
            TRAIN_ROSTERS["train_base"], HELDOUT_UNSEEN_ROSTERS["unseen_primeape_alpha"]
        )
        self.assertEqual(len(own), 6)
        self.assertEqual(len(pub), 6)
        self.assertEqual(len(opp), 6)
        for row in pub:
            self.assertEqual(set(row), {"species", "roster_clause_id"})
        for sel_policy in OPPONENT_SELECTION_POLICIES:
            trio, lead = select_opponent_trio(sel_policy, 42)
            self.assertEqual(len(trio), 3)
            self.assertEqual(len(set(trio)), 3)
            self.assertIn(lead, trio)

    def test_evaluation_receives_matched_scenarios_and_never_updates_models(self):
        trained = GeneralizedMonteCarloPolicy(seed=5)
        untrained = GeneralizedMonteCarloPolicy(seed=5)
        scenarios = build_evaluation_scenarios("unseen", 4, 12)
        calls = []

        def fake_eval_one(policy, label, scenario, *, rosters, worker, fixed_selection="0,1,2|0"):
            calls.append((label, scenario["episode_seed"], scenario["own_roster_name"],
                          scenario["opponent_tactic_policy"]))
            return {
                "status": "complete",
                "reward": 1 if label == "trained" else -1,
                "outcome": "self_ko_win" if label == "trained" else "opponent_ko_win",
                "decisions": 10,
                "opponent_tactic_policy": scenario["opponent_tactic_policy"],
                "public_clock_before_final_action": {"elapsed_ms": 5000, "turn": 10},
                "action_counts": {
                    "wait": 1, "fast": 7, "charged": 1, "switch": 0,
                    "shield": 0, "selection": 1,
                },
                "public_wait_reasons": {
                    "forced_only_wait": 1, "optional_wait": 0,
                    "cooldown_forced": 1, "other_forced": 0,
                    "fast_available_when_waiting": 0,
                    "charge_available_when_waiting": 0,
                    "switch_available_when_waiting": 0,
                    "optional_turn_wait": 0, "optional_other_phase_wait": 0,
                },
                "coverage": None if policy is None else {
                    "state_hits": 2 if label == "trained" else 0,
                    "chosen_action_hits": 1 if label == "trained" else 0,
                    "value_sign_counts": {
                        "positive": 1 if label == "trained" else 0,
                        "zero": 0, "negative": 0,
                        "unseen_action": 9 if label == "trained" else 10,
                    },
                    "optional_tactical_counts": {
                        "decisions": 8,
                        "positive": 1 if label == "trained" else 0,
                        "zero": 0, "negative": 0,
                        "unseen_action": 7 if label == "trained" else 8,
                        "negative_with_unseen_alternative": 0,
                        "unseen_with_positive_alternative": 0,
                    },
                    "selection_state_seen": False,
                    "selection_action_seen": False,
                },
                "selection_action": "0,1,3|3" if label == "trained" else "0,1,2|0",
            }

        snap_before = deepcopy(trained.snapshot())
        with (patch("tools.run_rl_multi.evaluate_multi_one", side_effect=fake_eval_one),
              patch.object(trained, "learn", side_effect=AssertionError("learn() forbidden in eval")),
              patch.object(untrained, "learn", side_effect=AssertionError("learn() forbidden in eval"))):
            report = evaluate_split(
                trained=trained, untrained=untrained,
                scenarios=scenarios, rosters=HELDOUT_UNSEEN_ROSTERS,
                worker=object(),
            )

        self.assertEqual(trained.snapshot(), snap_before)
        self.assertFalse(report["evaluation_policy_updated"])
        # All 3 candidates faced the exact same 4 scenarios in order.
        for idx in range(4):
            triad = calls[idx * 3:(idx + 1) * 3]
            self.assertEqual([c[0] for c in triad], ["fixed", "untrained", "trained"])
            self.assertEqual(len({c[1:] for c in triad}), 1)
        self.assertEqual(report["metrics"]["trained"]["wins"], 4)
        self.assertEqual(report["metrics"]["fixed"]["losses"], 4)
        self.assertEqual(
            report["metrics"]["trained"]["selection_analysis"]["when_different_from_fixed"]["candidate_better"],
            4,
        )
        self.assertIn("timing", report["metrics"]["trained"])
        self.assertIn("timeout_rate", report["metrics"]["trained"])
        self.assertIn("by_opponent_policy", report["metrics"]["trained"])

    def test_evaluation_fails_closed_if_policy_mutated(self):
        trained = PublicMonteCarloPolicy(seed=1)
        untrained = PublicMonteCarloPolicy(seed=1)
        scenarios = build_evaluation_scenarios("seen", 1, 12)

        def mutating_eval(policy, label, scenario, *, rosters, worker, fixed_selection="0,1,2|0"):
            if label == "trained":
                policy.completed_matches += 1
            return {
                "status": "complete", "reward": 0, "outcome": "simultaneous_ko",
                "decisions": 1, "opponent_tactic_policy": scenario["opponent_tactic_policy"],
                "public_clock_before_final_action": None,
                "action_counts": {"wait": 0, "fast": 0, "charged": 0, "switch": 0, "shield": 0, "selection": 1},
                "public_wait_reasons": {
                    "forced_only_wait": 0, "optional_wait": 0, "cooldown_forced": 0, "other_forced": 0,
                    "fast_available_when_waiting": 0, "charge_available_when_waiting": 0,
                    "switch_available_when_waiting": 0, "optional_turn_wait": 0, "optional_other_phase_wait": 0,
                },
                "coverage": None if policy is None else {
                    "state_hits": 0, "chosen_action_hits": 0,
                    "value_sign_counts": {"positive": 0, "zero": 0, "negative": 0, "unseen_action": 1},
                    "optional_tactical_counts": {
                        "decisions": 0, "positive": 0, "zero": 0, "negative": 0, "unseen_action": 0,
                        "negative_with_unseen_alternative": 0, "unseen_with_positive_alternative": 0,
                    },
                    "selection_state_seen": False, "selection_action_seen": False,
                },
                "selection_action": "0,1,2|0",
            }

        with patch("tools.run_rl_multi.evaluate_multi_one", side_effect=mutating_eval):
            with self.assertRaises(RuntimeError):
                evaluate_split(
                    trained=trained, untrained=untrained,
                    scenarios=scenarios, rosters=TRAIN_ROSTERS,
                    worker=object(),
                )

    def test_checkpoint_protection_and_native_smoke_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            existing = tmp / "existing.json"
            existing.write_text('{"sentinel":"keep_intact"}', encoding="utf-8")
            with self.assertRaises(FileExistsError):
                run_experiment(
                    policy_variant="v2", train_episodes=2,
                    evaluate_seen=1, evaluate_unseen=1, seed=21,
                    save_path=existing,
                )
            self.assertEqual(existing.read_text(encoding="utf-8"), '{"sentinel":"keep_intact"}')

            ckpt = tmp / "trained-v2.json"
            report = run_experiment(
                policy_variant="v2", train_episodes=4,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                save_path=ckpt, guarded_ablation=True,
            )
            self.assertTrue(ckpt.is_file())
            self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
            self.assertEqual(report["training"]["episodes"], 4)
            self.assertEqual(report["evaluation"]["seen_rosters_fresh_seeds"]["episodes"], 2)
            self.assertEqual(report["evaluation"]["unseen_rosters_fresh_seeds"]["episodes"], 2)
            self.assertIn("guarded", report["evaluation"]["unseen_rosters_fresh_seeds"]["metrics"])
            self.assertTrue(report["isolation_verified"]["disjoint_unseen_rosters"])
            self.assertTrue(report["isolation_verified"]["evaluation_learning_disabled"])

            # Load saved checkpoint in eval-only mode and ensure it is untouched.
            raw_before = ckpt.read_bytes()
            eval_only = run_experiment(
                policy_variant="v2", train_episodes=0,
                evaluate_seen=2, evaluate_unseen=2, seed=21,
                load_path=ckpt,
            )
            self.assertEqual(ckpt.read_bytes(), raw_before)
            self.assertEqual(eval_only["training"]["episodes"], 0)
            self.assertEqual(
                eval_only["checkpoint"]["cumulative_completed_matches"],
                report["checkpoint"]["cumulative_completed_matches"],
            )


if __name__ == "__main__":
    unittest.main()
