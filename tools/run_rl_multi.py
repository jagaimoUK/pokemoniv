#!/usr/bin/env python3
"""Local multi-roster, multi-opponent Monte Carlo training & independent evaluation runner.

Reuses existing 6v3 selection (SixToThreeSelection), native 3v3 engine
(createTeamSession / chooseTeamCpu), MC learners (v1/v2), checkpoint protection,
and public metric verification without modifying production or practice-battle UI.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pvpoke_rl_mc_train import play_episode, public_state
from pvpoke_rl_team_env import verified_6v3_return
from tools.evaluate_rl_mc import (
    BASELINE_SELECTION, MAX_DECISIONS, _metrics, fixed_public_action,
)
from tools.rl_multi_env import (
    ALL_TRAIN_OPPONENT_TACTIC_POLICIES, GAME_DATA, HELDOUT_UNSEEN_ROSTERS,
    OPPONENT_SELECTION_POLICIES, OPPONENT_TACTIC_POLICIES, TRAIN_ROSTERS,
    MultiOpponentEpisodeEnv, MultiOpponentNativeBattle, assert_disjoint_rosters,
    build_matchup_rosters, select_opponent_trio,
)
from tools.rl_mc_v3 import AbstractedMonteCarloPolicy, GuardedWaitV3Policy
from tools.rl_td_v4 import DiscountedTDV4Policy, GuardedWaitV4Policy
from tools.rl_td_v5 import EnergySwitchTDV5Policy, GuardedWaitV5Policy
from tools.rl_td_v6 import TargetedTDV6Policy, GuardedWaitV6Policy
from tools.rl_td_v7 import ResidualAdvantageTDV7Policy, GuardedWaitV7Policy
from tools.rl_td_v8 import TargetedResidualTDV8Policy, GuardedWaitV8Policy
from tools.rl_td_v9 import DisguiseAwareTDV9Policy, GuardedWaitV9Policy
from tools.rl_wait_guard import GuardedWaitMonteCarloPolicy
from tools.run_rl_mc import POLICY_VARIANTS, read_checkpoint, save_new_checkpoint

MULTI_POLICY_VARIANTS = {
    **POLICY_VARIANTS,
    "v3": AbstractedMonteCarloPolicy,
    "v4": DiscountedTDV4Policy,
    "v5": EnergySwitchTDV5Policy,
    "v6": TargetedTDV6Policy,
    "v7": ResidualAdvantageTDV7Policy,
    "v8": TargetedResidualTDV8Policy,
    "v9": DisguiseAwareTDV9Policy,
}
GUARDED_VARIANTS = {
    "v2": GuardedWaitMonteCarloPolicy,
    "v3": GuardedWaitV3Policy,
    "v4": GuardedWaitV4Policy,
    "v5": GuardedWaitV5Policy,
    "v6": GuardedWaitV6Policy,
    "v7": GuardedWaitV7Policy,
    "v8": GuardedWaitV8Policy,
    "v9": GuardedWaitV9Policy,
}

STAGE1_SEED_OFFSET = 50000
SEEN_EVAL_OFFSET = 100000
UNSEEN_EVAL_OFFSET = 200000
EVAL_POLICY_SEED_OFFSET = 70000
UNSEEN_POLICY_SEED_DELTA = 1000
MAX_SEED = 2**32 - 500000


def _timing_stats(elapsed_sec, episodes, decisions):
    safe_sec = max(elapsed_sec, 1e-9)
    return {
        "elapsed_sec": round(elapsed_sec, 4),
        "episodes_per_sec": round(episodes / safe_sec, 3),
        "decisions_per_sec": round(decisions / safe_sec, 2),
        "ms_per_decision": round((elapsed_sec * 1000.0) / decisions, 3) if decisions else None,
    }


def build_training_schedule(count, seed, *, rosters=TRAIN_ROSTERS,
                            rare_branch_focus=False):
    if type(count) is not int or not 0 <= count <= 512:
        raise ValueError("Training episodes must be 0..512")
    roster_names = tuple(rosters)
    if len(roster_names) < 2:
        raise ValueError("At least two training rosters are required")
    tactic_pool = (
        ALL_TRAIN_OPPONENT_TACTIC_POLICIES if rare_branch_focus
        else OPPONENT_TACTIC_POLICIES
    )
    rng = random.Random(seed)
    schedule = []
    for index in range(count):
        episode_seed = seed + index
        own_name = roster_names[index % len(roster_names)]
        opp_candidates = [n for n in roster_names if n != own_name]
        if rare_branch_focus:
            opp_name = opp_candidates[(index // len(roster_names)) % len(opp_candidates)]
        else:
            opp_name = rng.choice(opp_candidates)
        opp_tactic = tactic_pool[index % len(tactic_pool)]
        opp_sel_policy = OPPONENT_SELECTION_POLICIES[
            (index // len(tactic_pool)) % len(OPPONENT_SELECTION_POLICIES)
        ]
        opp_chosen, opp_lead = select_opponent_trio(opp_sel_policy, episode_seed + 17)
        schedule.append({
            "episode_seed": episode_seed,
            "own_roster_name": own_name,
            "opponent_roster_name": opp_name,
            "opponent_tactic_policy": opp_tactic,
            "opponent_selection_policy": opp_sel_policy,
            "opponent_chosen_three": opp_chosen,
            "opponent_lead": opp_lead,
        })
    return schedule


def build_evaluation_scenarios(split_kind, count, seed):
    if split_kind not in ("seen", "unseen"):
        raise ValueError("split_kind must be 'seen' or 'unseen'")
    if type(count) is not int or not 0 <= count <= 64:
        raise ValueError("Evaluation episodes must be 0..64")
    if split_kind == "seen":
        rosters = TRAIN_ROSTERS
        offset = SEEN_EVAL_OFFSET
    else:
        rosters = HELDOUT_UNSEEN_ROSTERS
        offset = UNSEEN_EVAL_OFFSET
    roster_names = tuple(rosters)
    rng = random.Random(seed + offset)
    scenarios = []
    for index in range(count):
        episode_seed = seed + offset + index
        own_name = roster_names[index % len(roster_names)]
        opp_candidates = [n for n in roster_names if n != own_name]
        opp_name = opp_candidates[(index // len(roster_names)) % len(opp_candidates)]
        if len(opp_candidates) > 1 and index >= len(roster_names):
            opp_name = rng.choice(opp_candidates)
        opp_tactic = OPPONENT_TACTIC_POLICIES[index % len(OPPONENT_TACTIC_POLICIES)]
        opp_sel_policy = OPPONENT_SELECTION_POLICIES[
            (index // len(OPPONENT_TACTIC_POLICIES)) % len(OPPONENT_SELECTION_POLICIES)
        ]
        opp_chosen, opp_lead = select_opponent_trio(opp_sel_policy, episode_seed + 31)
        scenarios.append({
            "episode_seed": episode_seed,
            "own_roster_name": own_name,
            "opponent_roster_name": opp_name,
            "opponent_tactic_policy": opp_tactic,
            "opponent_selection_policy": opp_sel_policy,
            "opponent_chosen_three": opp_chosen,
            "opponent_lead": opp_lead,
        })
    return scenarios


def train_multi_opponent(policy, schedule, *, epsilon=0.25,
                         rosters=TRAIN_ROSTERS, worker=None):
    stats = {
        "episodes": len(schedule),
        "complete": 0,
        "discarded": 0,
        "discard_reasons": {},
        "wins": 0,
        "draws": 0,
        "losses": 0,
        "decisions": 0,
        "updates": 0,
        "rosters_used": sorted({item["own_roster_name"] for item in schedule}),
        "opponent_tactic_policies_used": sorted(
            {item["opponent_tactic_policy"] for item in schedule}
        ),
        "opponent_selection_policies_used": sorted(
            {item["opponent_selection_policy"] for item in schedule}
        ),
    }
    if not schedule:
        stats["timing"] = _timing_stats(0.0, 0, 0)
        return stats

    def _run_with(active_worker):
        t0 = perf_counter()
        for item in schedule:
            own_six, opp_pub, opp_priv = build_matchup_rosters(
                rosters[item["own_roster_name"]],
                rosters[item["opponent_roster_name"]],
            )
            env = MultiOpponentEpisodeEnv(
                active_worker, own_six, opp_pub, opp_priv,
                item["opponent_chosen_three"], item["opponent_lead"],
                ruleset_id="great-league-v1",
                opponent_policy=item["opponent_tactic_policy"],
                opponent_policy_seed=item["episode_seed"],
            )
            result = play_episode(
                env, policy, seed=item["episode_seed"], epsilon=epsilon, learn=True,
            )
            stats[result["status"]] += 1
            stats["decisions"] += result["decisions"]
            stats["updates"] += int(result["updated"])
            if result["status"] == "complete":
                stats[{1: "wins", 0: "draws", -1: "losses"}[result["reward"]]] += 1
            else:
                reason = result.get("outcome")
                reason = reason if reason in ("timeout", "unsupported") else "other"
                stats["discard_reasons"][reason] = stats["discard_reasons"].get(reason, 0) + 1
        stats["timing"] = _timing_stats(
            perf_counter() - t0, len(schedule), stats["decisions"]
        )

    if worker is not None:
        _run_with(worker)
    else:
        with MultiOpponentNativeBattle(GAME_DATA) as owned_worker:
            _run_with(owned_worker)
    return stats


def evaluate_multi_one(policy, label, scenario, *, rosters, worker,
                       max_decisions=MAX_DECISIONS,
                       fixed_selection=BASELINE_SELECTION,
                       override_selection=None):
    """Evaluate one scenario with ZERO learning updates and public-only views."""
    own_six, opp_pub, opp_priv = build_matchup_rosters(
        rosters[scenario["own_roster_name"]],
        rosters[scenario["opponent_roster_name"]],
    )
    episode_seed = scenario["episode_seed"]
    learned = policy.snapshot()["values"] if policy is not None else None
    state_hits = action_hits = 0
    lcb_comparable = lcb_deviated = 0
    value_sign_counts = {"positive": 0, "zero": 0, "negative": 0, "unseen_action": 0}
    optional_tactical_counts = {
        "decisions": 0, "positive": 0, "zero": 0, "negative": 0,
        "unseen_action": 0, "negative_with_unseen_alternative": 0,
        "unseen_with_positive_alternative": 0,
    }
    selection_seen = selection_action_seen = None
    selection_action = None
    action_counts = {"wait": 0, "fast": 0, "charged": 0,
                     "switch": 0, "shield": 0, "selection": 0}
    final_public_clock = None
    wait_reasons = {
        "forced_only_wait": 0, "optional_wait": 0,
        "cooldown_forced": 0, "other_forced": 0,
        "fast_available_when_waiting": 0,
        "charge_available_when_waiting": 0,
        "switch_available_when_waiting": 0,
        "optional_turn_wait": 0, "optional_other_phase_wait": 0,
    }

    env = MultiOpponentEpisodeEnv(
        worker, own_six, opp_pub, opp_priv,
        scenario["opponent_chosen_three"], scenario["opponent_lead"],
        ruleset_id="great-league-v1",
        opponent_policy=scenario["opponent_tactic_policy"],
        opponent_policy_seed=episode_seed,
    )
    view, _ = env.reset(seed=episode_seed)
    for step in range(1, max_decisions + 1):
        if view is None:
            raise ValueError("No active public evaluation observation")
        if view["phase"] == "select_three" and override_selection is not None:
            action = override_selection
        elif label == "fixed":
            action = fixed_public_action(view, selection=fixed_selection)
        else:
            action, _ = policy.choose(view, epsilon=0.0)
        if action not in view["legal_actions"]:
            raise ValueError("Policy produced an illegal action")
        if view["phase"] != "select_three":
            clock = (view.get("elapsed_ms"), view.get("turn"))
            if all(type(n) is int and n >= 0 for n in clock):
                final_public_clock = {"elapsed_ms": clock[0], "turn": clock[1]}
        action_group = (
            "charged" if action.startswith("charge_") else
            "switch" if action.startswith("switch_") else
            "shield" if action.startswith("shield_") else
            "selection" if view["phase"] == "select_three" else action
        )
        action_counts[action_group] += 1
        if action == "wait":
            legal = view["legal_actions"]
            if legal == ["wait"]:
                wait_reasons["forced_only_wait"] += 1
                if view["phase"] == "turn":
                    current = view["own"]["team"][view["own"]["active_slot"]]
                    cooldown = current.get("cooldown_ms")
                    if type(cooldown) is int and cooldown > 500:
                        wait_reasons["cooldown_forced"] += 1
                    else:
                        wait_reasons["other_forced"] += 1
                else:
                    wait_reasons["other_forced"] += 1
            else:
                wait_reasons["optional_wait"] += 1
                wait_reasons["switch_available_when_waiting"] += int(
                    any(a.startswith("switch_") for a in legal))
                wait_reasons[
                    "optional_turn_wait" if view["phase"] == "turn"
                    else "optional_other_phase_wait"
                ] += 1
                wait_reasons["fast_available_when_waiting"] += int("fast" in legal)
                wait_reasons["charge_available_when_waiting"] += int(
                    any(a.startswith("charge_") for a in legal))

        if policy is not None and hasattr(policy, "audit_decision"):
            audit = policy.audit_decision(view, action)
            kind = audit["kind"]
            if kind == "selection":
                selection_action = action
                selection_seen = audit["has_state"]
                selection_action_seen = audit["has_action"]
            has_state = audit["has_state"]
            has_action = audit["has_action"]
            state_hits += int(has_state)
            action_hits += int(has_action)
            lcb_comparable += int(bool(audit.get("lcb_comparable")))
            lcb_deviated += int(bool(audit.get("lcb_deviated")))
            if has_action:
                learned_return = audit["learned_return"]
                value_sign = ("positive" if learned_return > 0 else
                              "negative" if learned_return < 0 else "zero")
                value_sign_counts[value_sign] += 1
            else:
                value_sign = "unseen_action"
                value_sign_counts["unseen_action"] += 1
            if audit["optional_tactical"]:
                optional_tactical_counts["decisions"] += 1
                optional_tactical_counts[value_sign] += 1
                optional_tactical_counts["negative_with_unseen_alternative"] += int(
                    audit["negative_with_unseen_alt"]
                )
                optional_tactical_counts["unseen_with_positive_alternative"] += int(
                    audit["unseen_with_positive_alt"]
                )
        else:
            kind, key, _ = (policy.encode_state(view) if learned is not None
                            else public_state(view))
            if kind == "selection":
                selection_action = action
            if learned is not None:
                actions_seen = learned[kind].get(key, {})
                has_state = bool(actions_seen)
                has_action = action in actions_seen
                state_hits += int(has_state)
                action_hits += int(has_action)
                if has_action:
                    learned_return = actions_seen[action][1]
                    value_sign = ("positive" if learned_return > 0 else
                                  "negative" if learned_return < 0 else "zero")
                    value_sign_counts[value_sign] += 1
                else:
                    value_sign_counts["unseen_action"] += 1
                if kind == "tactics" and len(view["legal_actions"]) > 1:
                    optional_tactical_counts["decisions"] += 1
                    sign = value_sign if has_action else "unseen_action"
                    optional_tactical_counts[sign] += 1
                    if has_action and learned_return < 0:
                        optional_tactical_counts["negative_with_unseen_alternative"] += int(
                            any(a not in actions_seen
                                for a in view["legal_actions"] if a != action))
                    if not has_action:
                        optional_tactical_counts["unseen_with_positive_alternative"] += int(
                            any(actions_seen.get(a, (0, 0))[1] > 0
                                for a in view["legal_actions"] if a != action))
                if kind == "selection":
                    selection_seen = has_state
                    selection_action_seen = has_action

        view, reward, terminated, truncated, info = env.step(action)
        if terminated or truncated:
            target = verified_6v3_return(reward, terminated, truncated, info)
            return {
                "status": "complete" if target is not None else "discarded",
                "reward": target,
                "outcome": info.get("outcome") if type(info) is dict else None,
                "decisions": step,
                "opponent_tactic_policy": scenario["opponent_tactic_policy"],
                "public_clock_before_final_action": final_public_clock,
                "action_counts": action_counts,
                "public_wait_reasons": wait_reasons,
                "lcb_audit": {
                    "comparable_decisions": lcb_comparable,
                    "deviations": lcb_deviated,
                },
                "coverage": None if learned is None else {
                    "state_hits": state_hits,
                    "chosen_action_hits": action_hits,
                    "value_sign_counts": value_sign_counts,
                    "optional_tactical_counts": optional_tactical_counts,
                    "selection_state_seen": selection_seen,
                    "selection_action_seen": selection_action_seen,
                },
                "selection_action": selection_action,
            }
    raise RuntimeError("Episode exceeded evaluation decision budget")


def _selection_analysis(rows, fixed_rows):
    chosen = [r["selection_action"] for r in rows if r.get("selection_action") is not None]
    counts = {}
    for act in chosen:
        counts[act] = counts.get(act, 0) + 1
    diff_pairs = [
        (r["reward"], f["reward"])
        for r, f in zip(rows, fixed_rows)
        if r.get("selection_action") != f.get("selection_action")
        and r["status"] == "complete" and f["status"] == "complete"
    ]
    return {
        "unique_selections": len(counts),
        "top_selections": sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5],
        "different_from_fixed_total": sum(
            r.get("selection_action") != f.get("selection_action")
            for r, f in zip(rows, fixed_rows)
        ),
        "when_different_from_fixed": {
            "both_completed": len(diff_pairs),
            "candidate_better": sum(a > b for a, b in diff_pairs),
            "equal_return": sum(a == b for a, b in diff_pairs),
            "candidate_worse": sum(a < b for a, b in diff_pairs),
        },
    }


def _by_opponent_policy(rows):
    grouped = {}
    for row in rows:
        name = row["opponent_tactic_policy"]
        bucket = grouped.setdefault(name, {
            "episodes": 0, "complete": 0, "discarded": 0,
            "wins": 0, "losses": 0, "draws": 0,
        })
        bucket["episodes"] += 1
        if row["status"] == "complete":
            bucket["complete"] += 1
            bucket[{1: "wins", 0: "draws", -1: "losses"}[row["reward"]]] += 1
        else:
            bucket["discarded"] += 1
    return grouped


def _resolve_matched_selection(fixed_selection_mode, scenario):
    if fixed_selection_mode is None:
        return None
    if fixed_selection_mode == "matched_random":
        rng = random.Random(scenario["episode_seed"] + 503)
        chosen = tuple(sorted(rng.sample(range(6), 3)))
        lead = rng.choice(chosen)
        return f"{chosen[0]},{chosen[1]},{chosen[2]}|{lead}"
    return fixed_selection_mode


def evaluate_split(*, trained, untrained, scenarios, rosters, guarded=None,
                   fixed_selection=BASELINE_SELECTION,
                   fixed_selection_mode=None, worker=None):
    if not scenarios:
        return {"episodes": 0, "evaluation_policy_updated": False}
    participants = [("fixed", None), ("untrained", untrained), ("trained", trained)]
    if guarded is not None:
        participants.append(("guarded", guarded))
    prior = {
        name: json.dumps(policy.snapshot(), sort_keys=True)
        for name, policy in participants if policy is not None
    }
    results = {kind: [] for kind, _ in participants}
    timings = {kind: 0.0 for kind, _ in participants}

    def _run_with(active_worker):
        for scenario in scenarios:
            override = _resolve_matched_selection(fixed_selection_mode, scenario)
            extra = {"override_selection": override} if override is not None else {}
            for kind, policy in participants:
                t0 = perf_counter()
                row = evaluate_multi_one(
                    policy, kind, scenario, rosters=rosters,
                    worker=active_worker, fixed_selection=fixed_selection,
                    **extra,
                )
                timings[kind] += perf_counter() - t0
                results[kind].append(row)

    if worker is not None:
        _run_with(worker)
    else:
        with MultiOpponentNativeBattle(GAME_DATA) as owned_worker:
            _run_with(owned_worker)

    # Fail closed if any evaluation policy was mutated during evaluation.
    if any(json.dumps(policy.snapshot(), sort_keys=True) != prior[name]
           for name, policy in participants if policy is not None):
        raise RuntimeError("Independent evaluation mutated a policy checkpoint")

    def pairwise(candidate, competitor, prefix):
        pairs = [
            (a["reward"], b["reward"])
            for a, b in zip(results[candidate], results[competitor])
            if a["status"] == "complete" and b["status"] == "complete"
        ]
        selected = [
            (a.get("selection_action"), b.get("selection_action"))
            for a, b in zip(results[candidate], results[competitor])
            if a.get("selection_action") is not None and b.get("selection_action") is not None
        ]
        return {
            "both_completed": len(pairs),
            prefix + "_better": sum(a > b for a, b in pairs),
            "equal_return": sum(a == b for a, b in pairs),
            prefix + "_worse": sum(a < b for a, b in pairs),
            "selection_compared": len(selected),
            "same_selection": sum(a == b for a, b in selected),
            "different_selection": sum(a != b for a, b in selected),
        }

    metrics = {}
    for kind in results:
        m = _metrics(results[kind])
        m["timeout_rate"] = round(
            m["discard_reasons"].get("timeout", 0) / m["episodes"], 4
        ) if m["episodes"] else None
        m["timing"] = _timing_stats(timings[kind], m["episodes"], m["total_decisions"])
        m["selection_analysis"] = _selection_analysis(results[kind], results["fixed"])
        m["by_opponent_policy"] = _by_opponent_policy(results[kind])
        m["lcb_audit"] = {
            "comparable_decisions": sum(
                row.get("lcb_audit", {}).get("comparable_decisions", 0)
                for row in results[kind]
            ),
            "deviations": sum(
                row.get("lcb_audit", {}).get("deviations", 0)
                for row in results[kind]
            ),
        }
        metrics[kind] = m

    comparisons = {
        "trained_vs_fixed": pairwise("trained", "fixed", "trained"),
        "trained_vs_untrained": pairwise("trained", "untrained", "trained"),
        "untrained_vs_fixed": pairwise("untrained", "fixed", "untrained"),
    }
    if guarded is not None:
        comparisons["guarded_vs_trained"] = pairwise("guarded", "trained", "guarded")
        comparisons["guarded_vs_fixed"] = pairwise("guarded", "fixed", "guarded")

    return {
        "episodes": len(scenarios),
        "evaluation_policy_updated": False,
        "rosters_used": sorted({s["own_roster_name"] for s in scenarios} |
                               {s["opponent_roster_name"] for s in scenarios}),
        "opponent_tactic_policies_used": sorted(
            {s["opponent_tactic_policy"] for s in scenarios}
        ),
        "metrics": metrics,
        "paired": comparisons,
    }


def run_experiment(*, policy_variant="v2", train_episodes=24,
                   evaluate_seen=12, evaluate_unseen=12, seed=12,
                   epsilon=0.25, load_path=None, save_path=None,
                   guarded_ablation=False, fixed_selection_mode=None,
                   lcb_coeff=None, rare_branch_focus=False,
                   freeze_selection=False, stage1_episodes=None):
    if policy_variant not in MULTI_POLICY_VARIANTS:
        raise ValueError("Unknown policy variant")
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise ValueError("Invalid experiment seed")
    if not 0 <= epsilon <= 1:
        raise ValueError("epsilon must be in [0,1]")
    if guarded_ablation and policy_variant not in GUARDED_VARIANTS:
        raise ValueError("--guarded-ablation is supported for v2, v3, v4, and v5 only")
    if fixed_selection_mode is not None and type(fixed_selection_mode) is not str:
        raise ValueError("fixed_selection_mode must be a string or None")
    if lcb_coeff is not None:
        if policy_variant not in ("v5", "v6"):
            raise ValueError("--lcb-coeff is supported for v5 and v6 only")
        if type(lcb_coeff) not in (int, float) or lcb_coeff < 0:
            raise ValueError("lcb_coeff must be non-negative")
    if freeze_selection and policy_variant not in ("v7", "v8", "v9"):
        raise ValueError("--freeze-selection is supported for v7, v8, and v9 only")
    if stage1_episodes is not None and (type(stage1_episodes) is not int or not 1 <= stage1_episodes <= 512):
        raise ValueError("stage1_episodes must be 1..512")

    assert_disjoint_rosters(TRAIN_ROSTERS, HELDOUT_UNSEEN_ROSTERS)
    train_schedule = build_training_schedule(
        train_episodes, seed, rare_branch_focus=rare_branch_focus,
    )
    seen_scenarios = build_evaluation_scenarios("seen", evaluate_seen, seed)
    unseen_scenarios = build_evaluation_scenarios("unseen", evaluate_unseen, seed)

    stage1_schedule = None
    if freeze_selection and load_path is None and train_episodes > 0:
        s1_count = stage1_episodes if stage1_episodes is not None else min(128, train_episodes)
        stage1_schedule = build_training_schedule(
            s1_count, seed + STAGE1_SEED_OFFSET, rare_branch_focus=False,
        )

    # Assert strict seed separation across train / seen-eval / unseen-eval (and stage1).
    train_seeds = {s["episode_seed"] for s in train_schedule}
    seen_seeds = {s["episode_seed"] for s in seen_scenarios}
    unseen_seeds = {s["episode_seed"] for s in unseen_scenarios}
    stage1_seeds = {s["episode_seed"] for s in stage1_schedule} if stage1_schedule else set()
    if ((train_seeds & seen_seeds) or (train_seeds & unseen_seeds) or
            (seen_seeds & unseen_seeds) or (stage1_seeds & train_seeds) or
            (stage1_seeds & seen_seeds) or (stage1_seeds & unseen_seeds)):
        raise RuntimeError("Train and evaluation seed windows must be disjoint")

    policy_class = MULTI_POLICY_VARIANTS[policy_variant]
    policy_kwargs = {"lcb_coeff": float(lcb_coeff)} if lcb_coeff is not None else {}
    if load_path is not None:
        learner = read_checkpoint(load_path, seed, policy_class)
        if freeze_selection:
            learner._freeze_selection = True
    else:
        learner_kwargs = {**policy_kwargs}
        if freeze_selection:
            learner_kwargs["freeze_selection"] = True
        learner = policy_class(seed=seed, **learner_kwargs)

    stage1_stats = None
    with MultiOpponentNativeBattle(GAME_DATA) as worker:
        if stage1_schedule is not None:
            stage1_policy = ResidualAdvantageTDV7Policy(seed=seed + STAGE1_SEED_OFFSET)
            stage1_stats = train_multi_opponent(
                stage1_policy, stage1_schedule, epsilon=epsilon,
                rosters=TRAIN_ROSTERS, worker=worker,
            )
            learner._selection_weights = list(stage1_policy._selection_weights)
            learner._selection_updates = stage1_policy._selection_updates
        train_stats = train_multi_opponent(
            learner, train_schedule, epsilon=epsilon,
            rosters=TRAIN_ROSTERS, worker=worker,
        )
        if save_path is not None:
            save_new_checkpoint(save_path, learner)

        snapshot = learner.snapshot()

        def _make_eval_policies(split_policy_seed):
            trained_p = policy_class.restore(snapshot, seed=split_policy_seed)
            untrained_p = policy_class(seed=split_policy_seed, **policy_kwargs)
            guarded_p = (
                GUARDED_VARIANTS[policy_variant].restore(snapshot, seed=split_policy_seed)
                if guarded_ablation else None
            )
            return trained_p, untrained_p, guarded_p

        seen_eval = None
        if seen_scenarios:
            t_seen, u_seen, g_seen = _make_eval_policies(seed + EVAL_POLICY_SEED_OFFSET)
            seen_eval = evaluate_split(
                trained=t_seen, untrained=u_seen,
                scenarios=seen_scenarios, rosters=TRAIN_ROSTERS,
                guarded=g_seen, fixed_selection_mode=fixed_selection_mode,
                worker=worker,
            )

        unseen_eval = None
        if unseen_scenarios:
            t_unseen, u_unseen, g_unseen = _make_eval_policies(
                seed + EVAL_POLICY_SEED_OFFSET + UNSEEN_POLICY_SEED_DELTA
            )
            unseen_eval = evaluate_split(
                trained=t_unseen, untrained=u_unseen,
                scenarios=unseen_scenarios, rosters=HELDOUT_UNSEEN_ROSTERS,
                guarded=g_unseen, fixed_selection_mode=fixed_selection_mode,
                worker=worker,
            )

    checkpoint_info = {
        "loaded_from": str(load_path) if load_path else None,
        "saved_to": str(save_path) if save_path else None,
        "cumulative_completed_matches": learner.completed_matches,
        "selection_states": len(snapshot["values"]["selection"]),
        "tactical_states": len(snapshot["values"]["tactics"]),
    }
    if "selection_linear" in snapshot:
        checkpoint_info["selection_linear_updates"] = snapshot["selection_linear"]["updates"]
        checkpoint_info["selection_linear_weights"] = dict(
            zip(snapshot["selection_linear"]["features"], snapshot["selection_linear"]["weights"])
        )
    if "tactical_linear" in snapshot:
        checkpoint_info["tactical_branch_updates"] = snapshot["tactical_linear"]["branch_updates"]
        checkpoint_info["tactical_adv_weights"] = dict(
            zip(snapshot["tactical_linear"]["adv_features"], snapshot["tactical_linear"]["adv_weights"])
        )
        checkpoint_info["tactical_adv_stat_n"] = dict(
            zip(snapshot["tactical_linear"]["adv_features"], snapshot["tactical_linear"]["adv_stat_n"])
        )

    return {
        "mode": "local_multi_roster_multi_opponent_mc_v1",
        "policy_variant": policy_variant,
        "model_schema": snapshot["schema"],
        "fixed_selection_mode": fixed_selection_mode,
        "rare_branch_focus": rare_branch_focus,
        "freeze_selection": freeze_selection,
        "seed": seed,
        "epsilon": epsilon,
        "checkpoint": checkpoint_info,
        "isolation_verified": {
            "disjoint_unseen_rosters": True,
            "disjoint_seed_windows": True,
            "disjoint_split_eval_rng": True,
            "evaluation_learning_disabled": True,
            "public_only_observations": True,
        },
        "stage1_training": stage1_stats,
        "training": train_stats,
        "evaluation": {
            "seen_rosters_fresh_seeds": seen_eval,
            "unseen_rosters_fresh_seeds": unseen_eval,
        },
        "limits": {
            "note": (
                "Small-sample synthetic multi-roster diagnostic; not a live-meta "
                "competitive win-rate guarantee. v1/v2 exact keys do not transfer "
                "to unseen species; v3/v4/v5/v6 transfer via public type/move abstraction "
                "and linear 6v3 selection features."
            ),
        },
    }


def _aggregate_split(reports, split_key):
    splits = [r["evaluation"][split_key] for r in reports if r["evaluation"][split_key] is not None]
    if not splits:
        return None
    participants = tuple(splits[0]["metrics"])
    agg_metrics = {}
    for who in participants:
        rows = [sp["metrics"][who] for sp in splits]
        episodes = sum(m["episodes"] for m in rows)
        complete = sum(m["complete"] for m in rows)
        wins = sum(m["wins"] for m in rows)
        losses = sum(m["losses"] for m in rows)
        draws = sum(m["draws"] for m in rows)
        timeouts = sum(m["discard_reasons"].get("timeout", 0) for m in rows)
        fast_wait = sum(m["public_wait_reasons"]["fast_available_when_waiting"] for m in rows)
        total_decisions = sum(m["total_decisions"] for m in rows)
        elapsed = sum(m["timing"]["elapsed_sec"] for m in rows)
        lcb_comp = sum(m.get("lcb_audit", {}).get("comparable_decisions", 0) for m in rows)
        lcb_dev = sum(m.get("lcb_audit", {}).get("deviations", 0) for m in rows)
        cov_rows = [m["learned_coverage"] for m in rows if m.get("learned_coverage") is not None]
        tac_dec = sum(c["tactical_decisions"] for c in cov_rows)
        tac_st_hits = sum(c["tactical_state_hits"] for c in cov_rows)
        tac_act_hits = sum(c["tactical_action_hits"] for c in cov_rows)
        agg_metrics[who] = {
            "episodes": episodes,
            "complete": complete,
            "wins": wins,
            "losses": losses,
            "draws": draws,
            "timeouts": timeouts,
            "win_fraction_among_completed": round(wins / complete, 4) if complete else None,
            "fast_available_when_waiting": fast_wait,
            "lcb_comparable_decisions": lcb_comp,
            "lcb_deviations": lcb_dev,
            "tactical_state_hit_fraction": round(tac_st_hits / tac_dec, 4) if tac_dec else None,
            "tactical_action_hit_fraction": round(tac_act_hits / tac_dec, 4) if tac_dec else None,
            "timing": _timing_stats(elapsed, episodes, total_decisions),
        }

    paired_keys = tuple(splits[0]["paired"])
    agg_paired = {}
    for pk in paired_keys:
        p_rows = [sp["paired"][pk] for sp in splits]
        keys = tuple(p_rows[0])
        agg_paired[pk] = {k: sum(row[k] for row in p_rows) for k in keys}
    return {"metrics": agg_metrics, "paired": agg_paired}


def run_multi_seed_experiment(*, policy_variant="v6", seeds=(12, 42, 99),
                              train_episodes=128, evaluate_seen=16,
                              evaluate_unseen=16, epsilon=0.25,
                              guarded_ablation=False, fixed_selection_mode=None,
                              lcb_coeff=None, rare_branch_focus=False,
                              freeze_selection=False, stage1_episodes=None):
    seed_list = tuple(seeds)
    if not seed_list or len(seed_list) > 8 or len(set(seed_list)) != len(seed_list):
        raise ValueError("Expected 1..8 distinct integer seeds")
    reports = [
        run_experiment(
            policy_variant=policy_variant,
            train_episodes=train_episodes,
            evaluate_seen=evaluate_seen,
            evaluate_unseen=evaluate_unseen,
            seed=s,
            epsilon=epsilon,
            guarded_ablation=guarded_ablation,
            fixed_selection_mode=fixed_selection_mode,
            lcb_coeff=lcb_coeff,
            rare_branch_focus=rare_branch_focus,
            freeze_selection=freeze_selection,
            stage1_episodes=stage1_episodes,
        )
        for s in seed_list
    ]
    mean_adv_stat_n = None
    if all("tactical_adv_stat_n" in r["checkpoint"] for r in reports):
        feat_keys = tuple(reports[0]["checkpoint"]["tactical_adv_stat_n"])
        mean_adv_stat_n = {
            k: round(sum(r["checkpoint"]["tactical_adv_stat_n"][k] for r in reports) / len(reports), 2)
            for k in feat_keys
        }
    return {
        "mode": "local_multi_seed_rl_comparison_v1",
        "policy_variant": policy_variant,
        "model_schema": reports[0]["model_schema"],
        "fixed_selection_mode": fixed_selection_mode,
        "rare_branch_focus": rare_branch_focus,
        "freeze_selection": freeze_selection,
        "lcb_coeff": lcb_coeff,
        "seeds": list(seed_list),
        "train_episodes_per_seed": train_episodes,
        "training_summary": {
            "episodes": sum(r["training"]["episodes"] for r in reports),
            "complete": sum(r["training"]["complete"] for r in reports),
            "wins": sum(r["training"]["wins"] for r in reports),
            "losses": sum(r["training"]["losses"] for r in reports),
            "draws": sum(r["training"]["draws"] for r in reports),
            "timeouts": sum(r["training"]["discard_reasons"].get("timeout", 0) for r in reports),
            "mean_tactical_states": round(
                sum(r["checkpoint"]["tactical_states"] for r in reports) / len(reports), 1
            ),
            "mean_adv_stat_n": mean_adv_stat_n,
        },
        "aggregated_evaluation": {
            "seen_rosters_fresh_seeds": _aggregate_split(reports, "seen_rosters_fresh_seeds"),
            "unseen_rosters_fresh_seeds": _aggregate_split(reports, "unseen_rosters_fresh_seeds"),
        },
        "per_seed_summary": [
            {
                "seed": r["seed"],
                "tactical_states": r["checkpoint"]["tactical_states"],
                "train_complete": r["training"]["complete"],
                "seen_trained_wld": (
                    [r["evaluation"]["seen_rosters_fresh_seeds"]["metrics"]["trained"][k]
                     for k in ("wins", "losses", "draws")]
                    if r["evaluation"]["seen_rosters_fresh_seeds"] else None
                ),
                "unseen_trained_wld": (
                    [r["evaluation"]["unseen_rosters_fresh_seeds"]["metrics"]["trained"][k]
                     for k in ("wins", "losses", "draws")]
                    if r["evaluation"]["unseen_rosters_fresh_seeds"] else None
                ),
            }
            for r in reports
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--policy", choices=tuple(MULTI_POLICY_VARIANTS), default="v2")
    p.add_argument("--train", type=int, default=24)
    p.add_argument("--evaluate-seen", type=int, default=12)
    p.add_argument("--evaluate-unseen", type=int, default=12)
    p.add_argument("--seed", type=int, default=12)
    p.add_argument(
        "--seeds", default=None,
        help="Optional comma-separated seeds (1..8) for multi-seed aggregation",
    )
    p.add_argument("--epsilon", type=float, default=0.25)
    p.add_argument("--lcb-coeff", type=float, default=None)
    p.add_argument("--load", type=Path)
    p.add_argument("--save", type=Path)
    p.add_argument("--eval-only", action="store_true")
    p.add_argument("--guarded-ablation", action="store_true")
    p.add_argument("--rare-branch-focus", action="store_true")
    p.add_argument("--freeze-selection", action="store_true")
    p.add_argument("--stage1-train", type=int, default=None)
    p.add_argument(
        "--fixed-selection", default=None,
        help="Optional matched selection override during evaluation ('matched_random' or 'i,j,k|lead')",
    )
    args = p.parse_args()
    train_count = 0 if args.eval_only else args.train
    try:
        if args.seeds is not None:
            if args.load is not None or args.save is not None:
                raise ValueError("--seeds cannot be combined with --load or --save")
            seed_list = [int(part.strip()) for part in args.seeds.split(",") if part.strip()]
            report = run_multi_seed_experiment(
                policy_variant=args.policy,
                seeds=seed_list,
                train_episodes=train_count,
                evaluate_seen=args.evaluate_seen,
                evaluate_unseen=args.evaluate_unseen,
                epsilon=args.epsilon,
                guarded_ablation=args.guarded_ablation,
                fixed_selection_mode=args.fixed_selection,
                lcb_coeff=args.lcb_coeff,
                rare_branch_focus=args.rare_branch_focus,
                freeze_selection=args.freeze_selection,
                stage1_episodes=args.stage1_train,
            )
        else:
            report = run_experiment(
                policy_variant=args.policy,
                train_episodes=train_count,
                evaluate_seen=args.evaluate_seen,
                evaluate_unseen=args.evaluate_unseen,
                seed=args.seed,
                epsilon=args.epsilon,
                load_path=args.load,
                save_path=args.save,
                guarded_ablation=args.guarded_ablation,
                fixed_selection_mode=args.fixed_selection,
                lcb_coeff=args.lcb_coeff,
                rare_branch_focus=args.rare_branch_focus,
                freeze_selection=args.freeze_selection,
                stage1_episodes=args.stage1_train,
            )
    except (ValueError, RuntimeError, FileExistsError) as exc:
        p.error(str(exc))
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
