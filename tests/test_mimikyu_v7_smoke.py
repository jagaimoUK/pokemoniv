"""Smoke and integration tests verifying v7 recommended baseline with Mimikyu Disguise (PR #123)."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import stat
import tempfile
import unittest

from pvpoke_rl_mc_train import LearningError
from pvpoke_rl_team_env import SixToThreeEnvironment
from test_mimikyu_pr123_integration import MIMIKYU_ROW, make_mimikyu_gm
from test_rl_mc_v3 import _poke, _tactic_view
from tools.rl_multi_env import (
    HELDOUT_UNSEEN_ROSTERS,
    TRAIN_ROSTERS,
    MultiOpponentEpisodeEnv,
    MultiOpponentNativeBattle,
    build_matchup_rosters,
)
from tools.rl_td_v6 import TargetedTDV6Policy
from tools.rl_td_v7 import ResidualAdvantageTDV7Policy
from tools.rl_td_v8 import TargetedResidualTDV8Policy
from tools.run_rl_mc import read_checkpoint, save_new_checkpoint
from tools.run_rl_multi import (
    build_evaluation_scenarios,
    build_training_schedule,
    evaluate_split,
    train_multi_opponent,
)


def _wrap_six(roster, prefix):
    return [
        {**deepcopy(row), "combatant_id": f"{prefix}{idx}", "roster_clause_id": row["species"]}
        for idx, row in enumerate(roster)
    ]


class MimikyuV7SmokeTests(unittest.TestCase):
    def test_v7_public_only_invariance_with_mimikyu_disguise_t08_t16(self):
        with tempfile.TemporaryDirectory() as tmp:
            gm_path, _ = make_mimikyu_gm(Path(tmp))
            policy_a = ResidualAdvantageTDV7Policy(seed=7, gamemaster_path=gm_path)
            policy_b = ResidualAdvantageTDV7Policy(seed=7, gamemaster_path=gm_path)

            base_six = list(TRAIN_ROSTERS["train_base"][:5]) + [MIMIKYU_ROW]
            own = _wrap_six(base_six, "own")
            opp = _wrap_six(base_six, "opp")
            pub = [{"species": r["species"], "roster_clause_id": r["roster_clause_id"]} for r in opp]

            # T-08 / T-16: 6->3 selection and hidden bench Mimikyu stay invariant to opponent's secret choices.
            with SixToThreeEnvironment(
                gm_path, own, pub, opp, (0, 1, 5), 0, ruleset_id="great-league-v1"
            ) as env_with_mim_bench, SixToThreeEnvironment(
                gm_path, own, pub, opp, (0, 1, 2), 0, ruleset_id="great-league-v1"
            ) as env_no_mim_bench:
                prev_a, _ = env_with_mim_bench.reset(seed=17)
                prev_b, _ = env_no_mim_bench.reset(seed=17)
                self.assertEqual(prev_a, prev_b)
                self.assertEqual(
                    policy_a.choose(prev_a, epsilon=0.0),
                    policy_b.choose(prev_b, epsilon=0.0),
                )

                obs_a, *_ = env_with_mim_bench.step("0,1,5|5")
                obs_b, *_ = env_no_mim_bench.step("0,1,5|5")
                self.assertEqual(obs_a, obs_b)
                self.assertEqual(obs_a["own"]["team"][0]["disguise"], "intact")
                self.assertNotIn("active_disguise", obs_a["opponent"])
                self.assertEqual(
                    policy_a.choose(obs_a, epsilon=0.0),
                    policy_b.choose(obs_b, epsilon=0.0),
                )

                injected = deepcopy(obs_a)
                injected["private_replay"] = {"opponent_bench": ["mimikyu"]}
                injected["opponent"]["hidden_disguise"] = "busted"
                injected["opponent"]["unseen_ivs"] = [0, 15, 15]
                self.assertEqual(
                    policy_a.choose(obs_a, epsilon=0.0),
                    policy_b.choose(injected, epsilon=0.0),
                )

            # T-08 / T-16: encode_state distinguishes public intact vs busted and fails closed on invalid value.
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
            self.assertNotEqual(policy_a.encode_state(intact_view), policy_a.encode_state(busted_view))

            bad_view = deepcopy(intact_view)
            bad_view["opponent"]["active_disguise"] = "unknown"
            with self.assertRaises(LearningError):
                policy_a.choose(bad_view, epsilon=0.0)

    def test_v7_plays_mimikyu_respecting_t01_to_t04_disguise_transitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            gm_path, _ = make_mimikyu_gm(Path(tmp))
            policy = ResidualAdvantageTDV7Policy(seed=12, gamemaster_path=gm_path)
            mim_roster = (MIMIKYU_ROW, *TRAIN_ROSTERS["train_base"][:5])
            opp_roster = TRAIN_ROSTERS["train_mud_flyer"]
            own_six, opp_pub, opp_priv = build_matchup_rosters(mim_roster, opp_roster)

            # T-01, T-02, T-03: v7 native play preserves Disguise on shield_yes and busts once with -1 Def.
            shield_preserved = False
            busted_with_def_drop = False
            with MultiOpponentNativeBattle(gm_path) as worker:
                env = MultiOpponentEpisodeEnv(
                    worker, own_six, opp_pub, opp_priv, (0, 1, 2), 0,
                    opponent_policy="standard", opponent_policy_seed=100,
                )
                view, _ = env.reset(seed=100)
                for _ in range(500):
                    if view["phase"] == "select_three":
                        act = "0,1,2|0"
                        pre_shield_intact = False
                    else:
                        mim = view["own"]["team"][0]
                        act, _ = policy.choose(view, epsilon=0.0)
                        pre_shield_intact = (
                            view["phase"] == "shield"
                            and act == "shield_yes"
                            and view["own"]["active_slot"] == 0
                            and mim.get("disguise") == "intact"
                        )
                    view, _, term, trunc, _ = env.step(act)
                    if term or trunc:
                        break
                    mim_after = view["own"]["team"][0]
                    if pre_shield_intact:
                        self.assertEqual(mim_after.get("disguise"), "intact")
                        self.assertEqual(mim_after.get("buffs"), [0, 0])
                        shield_preserved = True
                    if mim_after.get("disguise") == "busted" and not busted_with_def_drop:
                        self.assertEqual(mim_after.get("buffs"), [0, -1])
                        busted_with_def_drop = True

                replay = worker.private_replay()
                events = replay.get("disguise_events", [])
                self.assertEqual(len(events), 1)
                self.assertTrue(shield_preserved)
                self.assertTrue(busted_with_def_drop)

            # T-04: After Disguise busts on side 0, switch-out and re-entry preserves busted and [-1 Def] once.
            own = _wrap_six(mim_roster, "own")
            opp = _wrap_six(opp_roster, "opp")
            pub = [{"species": r["species"], "roster_clause_id": r["roster_clause_id"]} for r in opp]
            with SixToThreeEnvironment(
                gm_path, own, pub, opp, (0, 1, 2), 0, ruleset_id="great-league-v1"
            ) as env:
                view, _ = env.reset(seed=7)
                view, *_ = env.step("0,1,2|0")
                busted = False
                switched_out = False
                reentered = False
                for _ in range(260):
                    if view["phase"] == "select_three":
                        act = "0,1,2|0"
                    elif not busted:
                        # Force shield_no so opponent's first charged attack busts Disguise cleanly.
                        act = "shield_no" if "shield_no" in view["legal_actions"] else policy.choose(view, epsilon=0.0)[0]
                    elif not switched_out:
                        act = "switch_1" if "switch_1" in view["legal_actions"] else policy.choose(view, epsilon=0.0)[0]
                    else:
                        if view["own"]["active_slot"] != 0 and "switch_0" in view["legal_actions"]:
                            act = "switch_0"
                        else:
                            act = "wait" if "wait" in view["legal_actions"] else policy.choose(view, epsilon=0.0)[0]
                    view, _, term, trunc, _ = env.step(act)
                    if term or trunc:
                        break
                    mim = view["own"]["team"][0]
                    if mim.get("disguise") == "busted":
                        busted = True
                    if busted and view["own"]["active_slot"] == 1:
                        switched_out = True
                    if switched_out and view["own"]["active_slot"] == 0:
                        self.assertEqual(mim.get("disguise"), "busted")
                        self.assertEqual(mim.get("buffs"), [0, -1])
                        reentered = True
                        break
                self.assertTrue(reentered)

    def test_v7_mimikyu_smoke_training_evaluation_and_checkpoint_protection_t15(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            gm_path, _ = make_mimikyu_gm(tmp_dir)
            mim_train = {
                **TRAIN_ROSTERS,
                "train_mimikyu": (MIMIKYU_ROW, *TRAIN_ROSTERS["train_base"][:5]),
            }
            mim_unseen = {
                **HELDOUT_UNSEEN_ROSTERS,
                "unseen_mimikyu": (MIMIKYU_ROW, *HELDOUT_UNSEEN_ROSTERS["unseen_primeape_alpha"][:5]),
            }

            learner = ResidualAdvantageTDV7Policy(seed=12, gamemaster_path=gm_path)
            schedule = build_training_schedule(24, 12, rosters=mim_train)
            with MultiOpponentNativeBattle(gm_path) as worker:
                train_stats = train_multi_opponent(
                    learner, schedule, epsilon=0.25, rosters=mim_train, worker=worker,
                )
                self.assertEqual(train_stats["episodes"], 24)
                self.assertEqual(train_stats["updates"], train_stats["complete"])
                self.assertEqual(learner.completed_matches, train_stats["complete"])
                self.assertGreater(train_stats["complete"], 0)
                self.assertEqual(
                    train_stats["complete"] + train_stats["discarded"],
                    train_stats["episodes"],
                )

                ckpt = tmp_dir / "mimikyu-v7.json"
                save_new_checkpoint(ckpt, learner)
                self.assertEqual(stat.S_IMODE(ckpt.stat().st_mode), 0o600)
                with self.assertRaises(FileExistsError):
                    save_new_checkpoint(ckpt, learner)

                restored = read_checkpoint(ckpt, 70012, ResidualAdvantageTDV7Policy)
                # Ensure restoration with mimikyu GM works cleanly and cross-version fails closed.
                snap = learner.snapshot()
                t_eval = ResidualAdvantageTDV7Policy.restore(snap, seed=70012, gamemaster_path=gm_path)
                u_eval = ResidualAdvantageTDV7Policy(seed=70012, gamemaster_path=gm_path)
                self.assertEqual(restored.snapshot(), snap)
                for other_cls in (TargetedTDV6Policy, TargetedResidualTDV8Policy):
                    with self.assertRaises(LearningError):
                        other_cls.restore(snap, seed=1, gamemaster_path=gm_path)

                scenarios = build_evaluation_scenarios("unseen", 8, 12)
                for idx, sc in enumerate(scenarios):
                    if idx % 2 == 0:
                        sc["own_roster_name"] = "unseen_mimikyu"
                    else:
                        sc["opponent_roster_name"] = "unseen_mimikyu"

                snap_before_eval = deepcopy(t_eval.snapshot())
                raw_ckpt_before = ckpt.read_bytes()
                eval_report = evaluate_split(
                    trained=t_eval, untrained=u_eval,
                    scenarios=scenarios, rosters=mim_unseen, worker=worker,
                )
                self.assertFalse(eval_report["evaluation_policy_updated"])
                self.assertEqual(t_eval.snapshot(), snap_before_eval)
                self.assertEqual(ckpt.read_bytes(), raw_ckpt_before)
                trained_m = eval_report["metrics"]["trained"]
                self.assertEqual(trained_m["episodes"], 8)
                self.assertEqual(trained_m["public_wait_reasons"]["fast_available_when_waiting"], 0)
                self.assertEqual(trained_m["learned_coverage"]["tactical_state_hits"], trained_m["learned_coverage"]["tactical_decisions"])


if __name__ == "__main__":
    unittest.main()
