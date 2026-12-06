"""Public-only Energy/Switch-Aware TD(lambda) with LCB Deviation & Compact Selection (v5).

Builds on v4's potential-based public shaping + discounted TD(lambda) while
addressing the 3 diagnosed bottlenecks without breaking v1/v2/v3/v4 or leaking
any private opponent information:

1. Baseline-Anchored LCB Deviation (eliminates 1-state wait loops):
   Instead of shrinking toward a fixed negative prior (which penalized
   lower-visit actions more than high-visit looping actions), greedy tactical
   selection stays on the canonical baseline (CANONICAL_PRIORITY[0]) unless a
   challenger has >= min_visits on BOTH sides AND clears a symmetric confidence
   margin: Q(s, a) - c/sqrt(n_a) > Q(s, base) + c/sqrt(n_base).
2. Energy & Switch-Lock Public Tactical Abstraction:
   Adds public own active energy band (0/1/2) and public own switch-timer lock
   bit (switch_timer_ms > 500) to turn/shield abstracted states so shield
   conservation and safe-swap decisions are distinguishable.
3. Compact, Non-Collinear 7-Feature Ridge Selection:
   Removes redundant collinear features that overfit timeout-censored training
   rosters, applies stronger L2 ridge shrinkage on non-bias weights, and keeps
   timeouts strictly excluded from training (never treated as wins or losses).
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import random

from pvpoke_rl_mc_train import LearningError, MAX_STATES, public_state
from tools.rl_mc_v3 import (
    CANONICAL_PRIORITY,
    CANONICAL_TACTIC_ACTIONS,
    DEFAULT_GAMEMASTER,
    WEIGHT_BOUND,
    _eff_tier,
    _eff_to_signed,
    get_public_oracle,
    parse_selection_action,
)
from tools.rl_td_v4 import (
    DEFAULT_GAMMA,
    DEFAULT_LAMBDA,
    DEFAULT_SHAPING_BETA,
    DEFAULT_TRAIN_SELECTION_EPS,
    DEFAULT_TRAIN_TACTICS_EPS,
    Q_BOUND,
    public_battle_potential,
)

VERSION = "rl-public-td-v5"
V5_SELECTION_FEATURES = (
    "bias",
    "lead_offense",
    "lead_defense",
    "trio_coverage",
    "trio_best_answer",
    "trio_shared_weakness",
    "trio_pace",
)
DEFAULT_LCB_MIN_VISITS = 3
DEFAULT_LCB_COEFF = 0.15
DEFAULT_V5_SELECTION_ALPHA = 0.10
DEFAULT_V5_SELECTION_L2 = 0.25


def v5_selection_features_for(view, action_id, oracle):
    """Compute 7 compact, non-collinear public matchup features for 6->3 selection."""
    own_six = view["own_six"]
    opp_pub = view["opponent_public_six"]
    trio, lead = parse_selection_action(action_id)
    lead_row = own_six[lead]
    trio_rows = [own_six[i] for i in trio]

    lead_off_scores = []
    lead_def_scores = []
    trio_cov_count = 0
    trio_best_answers = []
    worst_shared_weak = 0

    for opp in opp_pub:
        opp_sp = opp["species"]
        opp_known = opp.get("known_moves", [])

        l_off = oracle.member_offense_mult(
            lead_row["species"], lead_row["fast"],
            (lead_row["charged1"], lead_row["charged2"]), opp_sp,
        )
        l_thr = oracle.opponent_public_threat_mult(opp_sp, opp_known, lead_row["species"])
        lead_off_scores.append(_eff_to_signed(l_off))
        lead_def_scores.append(-_eff_to_signed(l_thr))

        covered = False
        weak_members = 0
        best_answer = -2.0
        for m in trio_rows:
            m_off = oracle.member_offense_mult(
                m["species"], m["fast"], (m["charged1"], m["charged2"]), opp_sp,
            )
            m_thr = oracle.opponent_public_threat_mult(opp_sp, opp_known, m["species"])
            if m_off >= 1.5:
                covered = True
            if m_thr >= 1.5:
                weak_members += 1
            ans = _eff_to_signed(m_off) - _eff_to_signed(m_thr)
            if ans > best_answer:
                best_answer = ans
        if covered:
            trio_cov_count += 1
        if weak_members > worst_shared_weak:
            worst_shared_weak = weak_members
        trio_best_answers.append(max(-1.0, min(1.0, best_answer / 2.0)))

    n_opp = max(1, len(opp_pub))
    paces = [
        oracle.charge_speed(m["fast"], (m["charged1"], m["charged2"]))
        for m in trio_rows
    ]
    avg_pace = sum(paces) / 3.0

    return (
        1.0,
        sum(lead_off_scores) / n_opp,
        sum(lead_def_scores) / n_opp,
        2.0 * (trio_cov_count / n_opp) - 1.0,
        sum(trio_best_answers) / n_opp,
        -(worst_shared_weak / 3.0),
        2.0 * avg_pace - 1.0,
    )


def abstract_tactical_view_v5(view, oracle):
    """Build v5 public tactical key (with own energy band + switch lock) and canonical maps."""
    kind, _, legal = public_state(view)
    if kind != "tactics":
        raise LearningError("Expected tactical public observation")

    own = view["own"]
    enemy = view["opponent"]
    team = own["team"]
    slot = own["active_slot"]
    active = team[slot]
    enemy_species = enemy["active_species"]
    seen_entries = [m for m in enemy["revealed"] if m["species"] == enemy_species]
    if len(seen_entries) != 1:
        raise LearningError("Active opponent must be publicly revealed")
    enemy_entry = seen_entries[0]

    charged_ids = [m["move_id"] for m in active["charged_moves"]]
    own_off_mult = oracle.member_offense_mult(
        active["species"], active["fast_move"], charged_ids, enemy_species,
    )
    enemy_thr_mult = oracle.opponent_public_threat_mult(
        enemy_species, enemy_entry["seen_moves"], active["species"],
    )

    own_hp_frac = active["hp"] / max(1, active["max_hp"])
    own_hp_band = 0 if own_hp_frac < 0.35 else (1 if own_hp_frac < 0.70 else 2)
    enemy_hp_bucket = enemy_entry["hp_bucket_5pct"]
    enemy_hp_band = 0 if enemy_hp_bucket <= 7 else (1 if enemy_hp_bucket <= 14 else 2)

    # New public tactical context: own active energy band & switch-timer lock bit.
    energy = active["energy_points"]
    if type(energy) is not int or not 0 <= energy <= 100:
        raise LearningError("Invalid public energy_points")
    own_energy_band = 0 if energy < 35 else (1 if energy < 65 else 2)
    switch_timer_ms = own["switch_timer_ms"]
    if type(switch_timer_ms) is not int or switch_timer_ms < 0:
        raise LearningError("Invalid public switch_timer_ms")
    switch_locked = int(switch_timer_ms > 500)

    own_shields = own["shields"]
    enemy_shields = enemy["shields"]
    if view["phase"] == "shield":
        shield_code = (own_shields, int(enemy_shields > 0))
    else:
        shield_code = (int(own_shields > 0), int(enemy_shields > 0))

    raw_to_canon = {}
    canon_to_raw = {}
    for simple in ("wait", "fast", "shield_yes", "shield_no"):
        if simple in legal:
            raw_to_canon[simple] = simple
            canon_to_raw[simple] = simple

    legal_charges = [a for a in legal if a.startswith("charge_")]
    if legal_charges:
        def charge_rank(act):
            idx = int(act.split("_", 1)[1])
            mid = active["charged_moves"][idx]["move_id"]
            cost = active["charged_moves"][idx]["energy_cost"]
            return (round(oracle.move_dpe_eff(active["species"], mid, enemy_species), 6), -cost, -idx)
        ordered_charges = sorted(legal_charges, key=charge_rank, reverse=True)
        for cname, raw_act in zip(("charge_best", "charge_alt"), ordered_charges):
            raw_to_canon[raw_act] = cname
            canon_to_raw[cname] = raw_act

    legal_switches = [a for a in legal if a.startswith("switch_")]
    switch_best_tier = -1
    if legal_switches:
        def switch_rank(act):
            idx = int(act.split("_", 1)[1])
            cand = team[idx]
            cand_charged = [m["move_id"] for m in cand["charged_moves"]]
            c_off = oracle.member_offense_mult(cand["species"], cand["fast_move"], cand_charged, enemy_species)
            c_thr = oracle.opponent_public_threat_mult(enemy_species, enemy_entry["seen_moves"], cand["species"])
            hp_f = cand["hp"] / max(1, cand["max_hp"])
            score = _eff_to_signed(c_off) - _eff_to_signed(c_thr) + 0.25 * hp_f
            return (round(score, 6), round(hp_f, 4), -idx)
        ordered_switches = sorted(legal_switches, key=switch_rank, reverse=True)
        best_score = switch_rank(ordered_switches[0])[0]
        switch_best_tier = 1 if best_score >= 0.15 else 0
        for cname, raw_act in zip(("switch_best", "switch_alt"), ordered_switches):
            raw_to_canon[raw_act] = cname
            canon_to_raw[cname] = raw_act

    disguise_tag = ""
    if "disguise" in active or "active_disguise" in enemy:
        disguise_tag = f"{active.get('disguise', '')}:{enemy.get('active_disguise', '')}"

    canonical_legal = tuple(sorted(canon_to_raw))
    if view["phase"] == "replace":
        data = [
            "tactics_v5", view["ruleset_id"], "replace",
            switch_best_tier, enemy_hp_band, int(own_shields > 0),
            disguise_tag, list(canonical_legal),
        ]
    elif view["phase"] == "shield":
        data = [
            "tactics_v5", view["ruleset_id"], "shield",
            _eff_tier(enemy_thr_mult), own_hp_band, enemy_hp_band,
            own_energy_band, switch_locked,
            list(shield_code), disguise_tag, list(canonical_legal),
        ]
    else:
        data = [
            "tactics_v5", view["ruleset_id"], "turn",
            _eff_tier(own_off_mult), _eff_tier(enemy_thr_mult),
            own_hp_band, enemy_hp_band, own_energy_band, switch_locked,
            list(shield_code), switch_best_tier, disguise_tag,
            list(canonical_legal),
        ]

    wire = json.dumps(data, sort_keys=True, allow_nan=False,
                      ensure_ascii=True, separators=(",", ":")).encode()
    key = hashlib.sha256(VERSION.encode() + b":" + wire).hexdigest()
    return key, canonical_legal, raw_to_canon, canon_to_raw


def lcb_select_canonical(canonical_legal, table, *,
                         min_visits=DEFAULT_LCB_MIN_VISITS,
                         lcb_coeff=DEFAULT_LCB_COEFF):
    """Baseline-anchored symmetric LCB selection (no visit-count bias toward loops).

    Starts from the canonical priority baseline and deviates to a challenger only
    when BOTH baseline and challenger have >= min_visits AND:
        Q(challenger) - c / sqrt(n_challenger) > Q(baseline) + c / sqrt(n_baseline)
    """
    ordered = sorted(canonical_legal, key=CANONICAL_PRIORITY.index)
    baseline = ordered[0]
    if len(ordered) == 1 or baseline not in table:
        return baseline
    base_n, base_q = table[baseline]
    if base_n < min_visits:
        return baseline
    base_upper = base_q + lcb_coeff / math.sqrt(base_n)

    chosen = baseline
    best_lcb = base_upper
    for candidate in ordered[1:]:
        if candidate not in table:
            continue
        cand_n, cand_q = table[candidate]
        if cand_n < min_visits:
            continue
        cand_lcb = cand_q - lcb_coeff / math.sqrt(cand_n)
        if cand_lcb > best_lcb:
            best_lcb = cand_lcb
            chosen = candidate
    return chosen


class EnergySwitchTDV5Policy:
    """v5 public-only learner: energy/switch-aware TD(lambda) + LCB deviation + compact ridge selection."""

    MODEL_VERSION = VERSION

    def __init__(self, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER,
                 gamma=DEFAULT_GAMMA, td_lambda=DEFAULT_LAMBDA,
                 shaping_beta=DEFAULT_SHAPING_BETA,
                 lcb_min_visits=DEFAULT_LCB_MIN_VISITS,
                 lcb_coeff=DEFAULT_LCB_COEFF,
                 selection_alpha=DEFAULT_V5_SELECTION_ALPHA,
                 selection_l2=DEFAULT_V5_SELECTION_L2,
                 selection_epsilon=None, tactics_epsilon=None):
        if type(seed) is not int:
            raise ValueError("Policy seed must be an integer")
        if not 0.0 < gamma <= 1.0 or not 0.0 <= td_lambda <= 1.0:
            raise ValueError("Invalid TD discount or lambda")
        if not 0.0 <= shaping_beta <= 1.0:
            raise ValueError("Invalid shaping beta")
        if type(lcb_min_visits) is not int or lcb_min_visits < 1:
            raise ValueError("Invalid LCB min_visits")
        if type(lcb_coeff) not in (int, float) or not math.isfinite(lcb_coeff) or lcb_coeff < 0:
            raise ValueError("Invalid LCB coefficient")
        self._rng = random.Random(seed)
        self._gamemaster_path = str(Path(gamemaster_path).resolve())
        self._oracle = get_public_oracle(self._gamemaster_path)
        self._gamma = float(gamma)
        self._lambda = float(td_lambda)
        self._shaping_beta = float(shaping_beta)
        self._lcb_min_visits = lcb_min_visits
        self._lcb_coeff = float(lcb_coeff)
        self._selection_alpha = float(selection_alpha)
        self._selection_l2 = float(selection_l2)
        self._selection_epsilon = selection_epsilon
        self._tactics_epsilon = tactics_epsilon
        self._selection_weights = [0.0] * len(V5_SELECTION_FEATURES)
        self._selection_updates = 0
        self._values = {"selection": {}, "tactics": {}}
        self.completed_matches = 0

    def _effective_epsilon(self, kind, epsilon):
        if epsilon <= 0.0:
            return 0.0
        if epsilon >= 1.0:
            return 1.0
        if kind == "selection":
            if self._selection_epsilon is not None:
                return float(self._selection_epsilon)
            return max(float(epsilon), DEFAULT_TRAIN_SELECTION_EPS)
        if self._tactics_epsilon is not None:
            return float(self._tactics_epsilon)
        return min(float(epsilon), DEFAULT_TRAIN_TACTICS_EPS)

    def encode_state(self, view):
        kind, base_key, legal = public_state(view)
        if kind == "selection":
            return "selection", base_key, legal
        key, canonical_legal, _, _ = abstract_tactical_view_v5(view, self._oracle)
        return "tactics", key, canonical_legal

    def _score_selection_features(self, feat):
        return sum(w * x for w, x in zip(self._selection_weights, feat))

    def choose(self, view, *, epsilon=0.2):
        if type(epsilon) not in (float, int) or not math.isfinite(epsilon) or not 0 <= epsilon <= 1:
            raise ValueError("epsilon must be between 0 and 1")
        kind, base_key, legal = public_state(view)
        if kind == "selection":
            eff_eps = self._effective_epsilon("selection", epsilon)
            if self._rng.random() < eff_eps or self._selection_updates == 0:
                action = self._rng.choice(legal)
                feat = v5_selection_features_for(view, action, self._oracle)
            else:
                scored = []
                best_score = None
                for act in legal:
                    feat_a = v5_selection_features_for(view, act, self._oracle)
                    score = round(self._score_selection_features(feat_a), 9)
                    if best_score is None or score > best_score:
                        best_score = score
                        scored = [(act, feat_a)]
                    elif score == best_score:
                        scored.append((act, feat_a))
                action, feat = self._rng.choice(scored)
            return action, ("selection", base_key, action, feat)

        key, canonical_legal, _, canon_to_raw = abstract_tactical_view_v5(view, self._oracle)
        phi = public_battle_potential(view)
        table = self._values["tactics"].get(key, {})
        eff_eps = self._effective_epsilon("tactics", epsilon)
        if self._rng.random() < eff_eps:
            canon_action = self._rng.choice(canonical_legal)
        else:
            canon_action = lcb_select_canonical(
                canonical_legal, table,
                min_visits=self._lcb_min_visits,
                lcb_coeff=self._lcb_coeff,
            )
        raw_action = canon_to_raw[canon_action]
        return raw_action, ("tactics", key, canon_action, phi)

    def audit_decision(self, view, raw_action):
        """Read-only coverage/value audit matching the exact internal v5 representation."""
        kind, _, legal = public_state(view)
        if kind == "selection":
            if self._selection_updates == 0:
                return {
                    "kind": "selection",
                    "has_state": False,
                    "has_action": False,
                    "learned_return": None,
                    "optional_tactical": False,
                    "negative_with_unseen_alt": False,
                    "unseen_with_positive_alt": False,
                    "lcb_comparable": False,
                    "lcb_deviated": False,
                }
            feat = v5_selection_features_for(view, raw_action, self._oracle)
            score = self._score_selection_features(feat)
            return {
                "kind": "selection",
                "has_state": True,
                "has_action": True,
                "learned_return": score,
                "optional_tactical": False,
                "negative_with_unseen_alt": False,
                "unseen_with_positive_alt": False,
                "lcb_comparable": False,
                "lcb_deviated": False,
            }

        key, canonical_legal, raw_to_canon, _ = abstract_tactical_view_v5(view, self._oracle)
        if raw_action not in raw_to_canon:
            raise LearningError("Audited action is not legal")
        canon_action = raw_to_canon[raw_action]
        table = self._values["tactics"].get(key, {})
        has_state = bool(table)
        has_action = canon_action in table
        learned_return = table[canon_action][1] if has_action else None
        optional_tactical = len(legal) > 1
        neg_unseen_alt = False
        unseen_pos_alt = False
        if optional_tactical:
            if has_action and learned_return < 0:
                neg_unseen_alt = any(a not in table for a in canonical_legal if a != canon_action)
            if not has_action:
                unseen_pos_alt = any(table.get(a, (0, 0.0))[1] > 0 for a in canonical_legal if a != canon_action)
        ordered = sorted(canonical_legal, key=CANONICAL_PRIORITY.index)
        baseline = ordered[0]
        base_n = table.get(baseline, (0, 0.0))[0]
        lcb_comparable = (
            len(ordered) > 1 and base_n >= self._lcb_min_visits and
            any(table.get(a, (0, 0.0))[0] >= self._lcb_min_visits for a in ordered[1:])
        )
        lcb_deviated = len(ordered) > 1 and canon_action != baseline
        return {
            "kind": "tactics",
            "has_state": has_state,
            "has_action": has_action,
            "learned_return": learned_return,
            "optional_tactical": optional_tactical,
            "negative_with_unseen_alt": neg_unseen_alt,
            "unseen_with_positive_alt": unseen_pos_alt,
            "lcb_comparable": lcb_comparable,
            "lcb_deviated": lcb_deviated,
        }

    def learn(self, decisions, *, reward, selection_reward):
        if (type(reward) is not int or reward not in (-1, 0, 1) or
                type(selection_reward) is not int or selection_reward not in (-1, 0, 1) or
                reward != selection_reward or
                type(decisions) is not list or not decisions):
            raise LearningError("Only verified 6v3 terminal returns may train")
        if decisions[0][0] != "selection" or sum(d[0] == "selection" for d in decisions) != 1:
            raise LearningError("Each episode must start with exactly one selection")

        sel_record = decisions[0]
        if type(sel_record) is not tuple or len(sel_record) != 4:
            raise LearningError("Invalid v5 selection training record")
        _, sel_key, sel_action, sel_feat = sel_record
        if (type(sel_key) is not str or len(sel_key) != 64 or
                type(sel_action) is not str or
                type(sel_feat) is not tuple or len(sel_feat) != len(V5_SELECTION_FEATURES) or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in sel_feat)):
            raise LearningError("Invalid v5 selection features")

        trajectory = []
        for item in decisions[1:]:
            if type(item) is not tuple or len(item) != 4:
                raise LearningError("Invalid v5 tactical training decision")
            kind, key, action, phi = item
            if (kind != "tactics" or type(key) is not str or len(key) != 64 or
                    any(c not in "0123456789abcdef" for c in key) or
                    action not in CANONICAL_TACTIC_ACTIONS or
                    type(phi) not in (int, float) or not math.isfinite(phi) or
                    not -1.0 <= phi <= 1.0):
                raise LearningError("Invalid v5 tactical training decision")
            trajectory.append((key, action, float(phi)))

        states = self._values["tactics"]
        fresh_keys = {key for key, _, _ in trajectory if key not in states}
        if len(states) + len(fresh_keys) > MAX_STATES:
            raise LearningError("Training state budget exhausted")

        # 1. Compact ridge-regularized linear selection update.
        step_alpha = self._selection_alpha / (1.0 + 0.05 * self._selection_updates)
        pred = self._score_selection_features(sel_feat)
        err = float(selection_reward) - pred
        new_weights = []
        for idx, (w, x) in enumerate(zip(self._selection_weights, sel_feat)):
            if idx == 0:
                updated = w + (1.5 * step_alpha) * err
            else:
                updated = w + step_alpha * (err * float(x) - self._selection_l2 * w)
            updated = max(-WEIGHT_BOUND, min(WEIGHT_BOUND, updated))
            if not math.isfinite(updated):
                raise LearningError("Non-finite v5 selection weight")
            new_weights.append(updated)
        self._selection_weights = new_weights
        self._selection_updates += 1

        # 2. Offline backward TD(lambda) / SARSA(lambda) with PBRS on verified KO.
        n_steps = len(trajectory)
        if n_steps > 0:
            def _q_lookup(k, a):
                entry = states.get(k, {}).get(a)
                return entry[1] if entry is not None else 0.0

            targets = [0.0] * n_steps
            g_lambda = 0.0
            for t in range(n_steps - 1, -1, -1):
                key_t, act_t, phi_t = trajectory[t]
                if t == n_steps - 1:
                    r_t = float(reward) + self._shaping_beta * (0.0 - phi_t)
                    g_lambda = r_t
                else:
                    key_next, act_next, phi_next = trajectory[t + 1]
                    r_t = self._shaping_beta * (self._gamma * phi_next - phi_t)
                    next_q = _q_lookup(key_next, act_next)
                    g_lambda = r_t + self._gamma * (
                        (1.0 - self._lambda) * next_q + self._lambda * g_lambda
                    )
                targets[t] = max(-Q_BOUND, min(Q_BOUND, g_lambda))

            ep_sums = {}
            ep_counts = {}
            for (key_t, act_t, _), target_t in zip(trajectory, targets):
                pair = (key_t, act_t)
                ep_sums[pair] = ep_sums.get(pair, 0.0) + target_t
                ep_counts[pair] = ep_counts.get(pair, 0) + 1

            for (key_t, act_t), total_target in ep_sums.items():
                ep_target = total_target / ep_counts[(key_t, act_t)]
                if key_t not in states:
                    states[key_t] = {}
                count, q_old = states[key_t].get(act_t, (0, 0.0))
                new_count = count + 1
                lr = max(0.08, 1.0 / new_count)
                q_new = q_old + lr * (ep_target - q_old)
                q_new = max(-Q_BOUND, min(Q_BOUND, q_new))
                states[key_t][act_t] = (new_count, q_new)

        self.completed_matches += 1

    def snapshot(self):
        return {
            "schema": self.MODEL_VERSION,
            "completed_matches": self.completed_matches,
            "td_config": {
                "gamma": self._gamma,
                "td_lambda": self._lambda,
                "shaping_beta": self._shaping_beta,
                "lcb_min_visits": self._lcb_min_visits,
                "lcb_coeff": self._lcb_coeff,
            },
            "selection_linear": {
                "features": list(V5_SELECTION_FEATURES),
                "weights": [round(w, 8) for w in self._selection_weights],
                "updates": self._selection_updates,
            },
            "values": self._values,
        }

    @classmethod
    def restore(cls, payload, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER):
        expected_top = {"schema", "completed_matches", "td_config", "selection_linear", "values"}
        if (type(payload) is not dict or set(payload) != expected_top or
                payload["schema"] != cls.MODEL_VERSION or
                type(payload["completed_matches"]) is not int or
                payload["completed_matches"] < 0):
            raise LearningError("Invalid v5 learning checkpoint")
        td_cfg = payload["td_config"]
        expected_cfg = {"gamma", "td_lambda", "shaping_beta", "lcb_min_visits", "lcb_coeff"}
        if (type(td_cfg) is not dict or set(td_cfg) != expected_cfg or
                any(type(td_cfg[k]) not in (int, float) or not math.isfinite(td_cfg[k])
                    for k in ("gamma", "td_lambda", "shaping_beta", "lcb_coeff")) or
                type(td_cfg["lcb_min_visits"]) is not int or td_cfg["lcb_min_visits"] < 1 or
                not 0.0 < td_cfg["gamma"] <= 1.0 or
                not 0.0 <= td_cfg["td_lambda"] <= 1.0 or
                not 0.0 <= td_cfg["shaping_beta"] <= 1.0 or
                td_cfg["lcb_coeff"] < 0.0):
            raise LearningError("Invalid v5 TD config")
        sel_lin = payload["selection_linear"]
        if (type(sel_lin) is not dict or
                set(sel_lin) != {"features", "weights", "updates"} or
                tuple(sel_lin["features"]) != V5_SELECTION_FEATURES or
                type(sel_lin["updates"]) is not int or sel_lin["updates"] < 0 or
                type(sel_lin["weights"]) is not list or
                len(sel_lin["weights"]) != len(V5_SELECTION_FEATURES) or
                any(type(w) not in (int, float) or not math.isfinite(w) or
                    not -WEIGHT_BOUND <= w <= WEIGHT_BOUND
                    for w in sel_lin["weights"])):
            raise LearningError("Invalid v5 selection linear weights")
        tables = payload["values"]
        if type(tables) is not dict or set(tables) != {"selection", "tactics"}:
            raise LearningError("Invalid v5 checkpoint tables")
        if type(tables["selection"]) is not dict or len(tables["selection"]) != 0:
            raise LearningError("Unexpected v5 tabular selection table")
        tactics = tables["tactics"]
        if type(tactics) is not dict or len(tactics) > MAX_STATES:
            raise LearningError("Invalid v5 tactical state budget")

        instance = cls(
            seed=seed,
            gamemaster_path=gamemaster_path,
            gamma=td_cfg["gamma"],
            td_lambda=td_cfg["td_lambda"],
            shaping_beta=td_cfg["shaping_beta"],
            lcb_min_visits=td_cfg["lcb_min_visits"],
            lcb_coeff=td_cfg["lcb_coeff"],
        )
        instance._selection_weights = [float(w) for w in sel_lin["weights"]]
        instance._selection_updates = sel_lin["updates"]
        for key, rows in tactics.items():
            if (type(key) is not str or len(key) != 64 or
                    any(c not in "0123456789abcdef" for c in key) or
                    type(rows) is not dict or len(rows) > len(CANONICAL_TACTIC_ACTIONS)):
                raise LearningError("Invalid v5 tactical checkpoint state")
            restored = {}
            for action, pair in rows.items():
                if (action not in CANONICAL_TACTIC_ACTIONS or
                        type(pair) not in (list, tuple) or len(pair) != 2 or
                        type(pair[0]) is not int or pair[0] < 1 or
                        type(pair[1]) not in (float, int) or
                        not math.isfinite(pair[1]) or not -Q_BOUND <= pair[1] <= Q_BOUND):
                    raise LearningError("Invalid v5 tactical checkpoint value")
                restored[action] = (pair[0], float(pair[1]))
            instance._values["tactics"][key] = restored
        instance.completed_matches = payload["completed_matches"]
        return instance


class GuardedWaitV5Policy(EnergySwitchTDV5Policy):
    """Evaluation-only wait-guard overlay for a restored, unchanged v5 checkpoint."""

    def choose(self, view, *, epsilon=0.0):
        kind, _, _ = public_state(view)
        if kind != "tactics" or type(epsilon) not in (int, float) or epsilon != 0:
            return super().choose(view, epsilon=epsilon)

        # Preserve RNG stream parity with base v5.
        self._rng.random()
        key, canonical_legal, _, canon_to_raw = abstract_tactical_view_v5(view, self._oracle)
        phi = public_battle_potential(view)
        table = self._values["tactics"].get(key, {})
        has_attack = any(
            a == "fast" or a.startswith("charge_") for a in canonical_legal
        )
        wait_count, wait_q = table.get("wait", (0, 0.0))
        candidates = (
            tuple(a for a in canonical_legal if a != "wait")
            if ("wait" in canonical_legal and has_attack and
                (wait_count < self._lcb_min_visits or wait_q <= 0.0))
            else canonical_legal
        )
        canon_action = lcb_select_canonical(
            candidates, table,
            min_visits=self._lcb_min_visits,
            lcb_coeff=self._lcb_coeff,
        )
        return canon_to_raw[canon_action], ("tactics", key, canon_action, phi)
