"""Public-only Discounted TD(lambda) + Potential-Based Shaping policy (v4).

Reuses v3's species-agnostic public tactical abstraction, canonical semantic
actions, and 11-feature public 6->3 selection representation without modifying
v1/v2/v3 or leaking any private opponent information.

Key algorithmic upgrades over v3's first-visit terminal-only Monte Carlo:
1. Potential-Based Reward Shaping (PBRS) from strictly PUBLIC battle progress
   (own remaining HP fraction, publicly observable opponent HP fraction,
   public shield differential, own energy readiness) combined with discounted
   backward TD(lambda) / SARSA(lambda) updates on verified terminal KO matches.
   - Timeout / truncated / unsupported matches perform ZERO updates.
   - PBRS preserves optimal terminal-KO policy invariance while assigning
     immediate negative credit to wasted voluntary 'wait' turns and immediate
     positive credit to damage/energy/shield gains.
2. Decoupled exploration during training (0 < epsilon < 1): higher selection
   exploration to avoid small-sample trio collapse, lower tactical exploration
   to avoid poisoning battle trajectories with ~35 random mistakes per match.
3. Stronger L2 ridge regularization + diminishing step size on non-bias
   selection weights to prevent small-sample overfitting.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import random

from pvpoke_rl_mc_train import LearningError, MAX_STATES, public_state
from tools.rl_mc_v3 import (
    CANONICAL_PRIORITY,
    CANONICAL_TACTIC_ACTIONS,
    DEFAULT_GAMEMASTER,
    SELECTION_FEATURES,
    WEIGHT_BOUND,
    abstract_tactical_view,
    get_public_oracle,
    selection_features_for,
)

VERSION = "rl-public-td-v4"
Q_BOUND = 2.0
DEFAULT_GAMMA = 0.97
DEFAULT_LAMBDA = 0.70
DEFAULT_SHAPING_BETA = 0.50
DEFAULT_TACTICS_PRIOR_WEIGHT = 2.0
DEFAULT_TACTICS_PRIOR_VALUE = -0.50
DEFAULT_SELECTION_ALPHA = 0.16
DEFAULT_SELECTION_L2 = 0.08
DEFAULT_TRAIN_SELECTION_EPS = 0.35
DEFAULT_TRAIN_TACTICS_EPS = 0.06


def public_battle_potential(view):
    """Compute bounded public state potential Phi(s) in [-1, 1] from public view only.

    Uses:
    - Own 3-Pokemon HP fraction (public to self)
    - Opponent publicly observable HP fraction: revealed members use their
      public 5% HP bucket (0 if fainted); unrevealed members have never entered
      battle so their remaining HP fraction is publicly known to be 1.0.
    - Public shield differential: (own_shields - opponent_shields) / 2.0
    - Own alive team energy readiness (public to self; never reads opponent energy)
    """
    own = view["own"]
    enemy = view["opponent"]
    team = own["team"]
    if type(team) is not list or len(team) != 3:
        raise LearningError("Invalid own team for public potential")

    own_hp_frac = sum(
        max(0.0, min(1.0, m["hp"] / max(1, m["max_hp"])))
        for m in team
    ) / 3.0

    revealed = enemy["revealed"]
    if type(revealed) is not list or len(revealed) > 3:
        raise LearningError("Invalid revealed opponent list for public potential")
    unrevealed_count = 3 - len(revealed)
    opp_hp_sum = float(unrevealed_count)
    for member in revealed:
        if member["fainted"]:
            continue
        bucket = member["hp_bucket_5pct"]
        if type(bucket) is not int or not 0 <= bucket <= 20:
            raise LearningError("Invalid public opponent HP bucket")
        opp_hp_sum += bucket / 20.0
    opp_hp_frac = opp_hp_sum / 3.0

    shield_diff = (own["shields"] - enemy["shields"]) / 2.0
    own_energy_frac = sum(
        (m["energy_points"] / 100.0) if m["hp"] > 0 else 0.0
        for m in team
    ) / 3.0

    phi = 0.65 * (own_hp_frac - opp_hp_frac) + 0.20 * shield_diff + 0.15 * own_energy_frac
    return max(-1.0, min(1.0, float(phi)))


class DiscountedTDV4Policy:
    """v4 public-only learner: ridge-regularized linear 6->3 + TD(lambda) 3v3."""

    MODEL_VERSION = VERSION

    def __init__(self, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER,
                 gamma=DEFAULT_GAMMA, td_lambda=DEFAULT_LAMBDA,
                 shaping_beta=DEFAULT_SHAPING_BETA,
                 selection_alpha=DEFAULT_SELECTION_ALPHA,
                 selection_l2=DEFAULT_SELECTION_L2,
                 selection_epsilon=None, tactics_epsilon=None):
        if type(seed) is not int:
            raise ValueError("Policy seed must be an integer")
        if not 0.0 < gamma <= 1.0 or not 0.0 <= td_lambda <= 1.0:
            raise ValueError("Invalid TD discount or lambda")
        if not 0.0 <= shaping_beta <= 1.0:
            raise ValueError("Invalid shaping beta")
        self._rng = random.Random(seed)
        self._gamemaster_path = str(Path(gamemaster_path).resolve())
        self._oracle = get_public_oracle(self._gamemaster_path)
        self._gamma = float(gamma)
        self._lambda = float(td_lambda)
        self._shaping_beta = float(shaping_beta)
        self._selection_alpha = float(selection_alpha)
        self._selection_l2 = float(selection_l2)
        self._selection_epsilon = selection_epsilon
        self._tactics_epsilon = tactics_epsilon
        self._selection_weights = [0.0] * len(SELECTION_FEATURES)
        self._selection_updates = 0
        self._values = {"selection": {}, "tactics": {}}
        self.completed_matches = 0

    @staticmethod
    def conservative_q(count, q_val, *,
                       prior_weight=DEFAULT_TACTICS_PRIOR_WEIGHT,
                       prior_value=DEFAULT_TACTICS_PRIOR_VALUE):
        return (count * q_val + prior_weight * prior_value) / (count + prior_weight)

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
        key, canonical_legal, _, _ = abstract_tactical_view(view, self._oracle)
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
                feat = selection_features_for(view, action, self._oracle)
            else:
                scored = []
                best_score = None
                for act in legal:
                    feat_a = selection_features_for(view, act, self._oracle)
                    score = round(self._score_selection_features(feat_a), 9)
                    if best_score is None or score > best_score:
                        best_score = score
                        scored = [(act, feat_a)]
                    elif score == best_score:
                        scored.append((act, feat_a))
                action, feat = self._rng.choice(scored)
            return action, ("selection", base_key, action, feat)

        key, canonical_legal, _, canon_to_raw = abstract_tactical_view(view, self._oracle)
        phi = public_battle_potential(view)
        table = self._values["tactics"].get(key, {})
        eff_eps = self._effective_epsilon("tactics", epsilon)
        if self._rng.random() < eff_eps:
            canon_action = self._rng.choice(canonical_legal)
        else:
            estimates = {
                a: self.conservative_q(*table[a]) if a in table else DEFAULT_TACTICS_PRIOR_VALUE
                for a in canonical_legal
            }
            best = max(estimates.values())
            ties = [a for a in canonical_legal if estimates[a] == best]
            canon_action = min(ties, key=lambda a: CANONICAL_PRIORITY.index(a))
        raw_action = canon_to_raw[canon_action]
        return raw_action, ("tactics", key, canon_action, phi)

    def audit_decision(self, view, raw_action):
        """Read-only coverage/value audit matching the exact internal v4 representation."""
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
                }
            feat = selection_features_for(view, raw_action, self._oracle)
            score = self._score_selection_features(feat)
            return {
                "kind": "selection",
                "has_state": True,
                "has_action": True,
                "learned_return": score,
                "optional_tactical": False,
                "negative_with_unseen_alt": False,
                "unseen_with_positive_alt": False,
            }

        key, canonical_legal, raw_to_canon, _ = abstract_tactical_view(view, self._oracle)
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
        return {
            "kind": "tactics",
            "has_state": has_state,
            "has_action": has_action,
            "learned_return": learned_return,
            "optional_tactical": optional_tactical,
            "negative_with_unseen_alt": neg_unseen_alt,
            "unseen_with_positive_alt": unseen_pos_alt,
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
            raise LearningError("Invalid v4 selection training record")
        _, sel_key, sel_action, sel_feat = sel_record
        if (type(sel_key) is not str or len(sel_key) != 64 or
                type(sel_action) is not str or
                type(sel_feat) is not tuple or len(sel_feat) != len(SELECTION_FEATURES) or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in sel_feat)):
            raise LearningError("Invalid v4 selection features")

        trajectory = []
        for item in decisions[1:]:
            if type(item) is not tuple or len(item) != 4:
                raise LearningError("Invalid v4 tactical training decision")
            kind, key, action, phi = item
            if (kind != "tactics" or type(key) is not str or len(key) != 64 or
                    any(c not in "0123456789abcdef" for c in key) or
                    action not in CANONICAL_TACTIC_ACTIONS or
                    type(phi) not in (int, float) or not math.isfinite(phi) or
                    not -1.0 <= phi <= 1.0):
                raise LearningError("Invalid v4 tactical training decision")
            trajectory.append((key, action, float(phi)))

        # Check state budget BEFORE mutating any table or weights.
        states = self._values["tactics"]
        fresh_keys = {key for key, _, _ in trajectory if key not in states}
        if len(states) + len(fresh_keys) > MAX_STATES:
            raise LearningError("Training state budget exhausted")

        # 1. Selection update: ridge-regularized SGD with diminishing step size.
        step_alpha = self._selection_alpha / (1.0 + 0.04 * self._selection_updates)
        pred = self._score_selection_features(sel_feat)
        err = float(selection_reward) - pred
        new_weights = []
        for idx, (w, x) in enumerate(zip(self._selection_weights, sel_feat)):
            if idx == 0:
                # Bias absorbs overall training win-rate offset faster without L2 decay.
                updated = w + (1.5 * step_alpha) * err
            else:
                updated = w + step_alpha * (err * float(x) - self._selection_l2 * w)
            updated = max(-WEIGHT_BOUND, min(WEIGHT_BOUND, updated))
            if not math.isfinite(updated):
                raise LearningError("Non-finite v4 selection weight")
            new_weights.append(updated)
        self._selection_weights = new_weights
        self._selection_updates += 1

        # 2. Tactical offline backward TD(lambda) / SARSA(lambda) with PBRS.
        # Compute all lambda-return targets against the pre-episode Q snapshot
        # so multi-step updates within one episode are stable and order-consistent.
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
                    next_q = 0.0
                    g_lambda = r_t
                else:
                    key_next, act_next, phi_next = trajectory[t + 1]
                    r_t = self._shaping_beta * (self._gamma * phi_next - phi_t)
                    next_q = _q_lookup(key_next, act_next)
                    g_lambda = r_t + self._gamma * (
                        (1.0 - self._lambda) * next_q + self._lambda * g_lambda
                    )
                targets[t] = max(-Q_BOUND, min(Q_BOUND, g_lambda))

            # Aggregate per unique (key, action) in this episode so repeated
            # visits within one match don't disproportionately drown out other turns.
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
            },
            "selection_linear": {
                "features": list(SELECTION_FEATURES),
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
            raise LearningError("Invalid v4 learning checkpoint")
        td_cfg = payload["td_config"]
        if (type(td_cfg) is not dict or
                set(td_cfg) != {"gamma", "td_lambda", "shaping_beta"} or
                any(type(td_cfg[k]) not in (int, float) or not math.isfinite(td_cfg[k])
                    for k in ("gamma", "td_lambda", "shaping_beta")) or
                not 0.0 < td_cfg["gamma"] <= 1.0 or
                not 0.0 <= td_cfg["td_lambda"] <= 1.0 or
                not 0.0 <= td_cfg["shaping_beta"] <= 1.0):
            raise LearningError("Invalid v4 TD config")
        sel_lin = payload["selection_linear"]
        if (type(sel_lin) is not dict or
                set(sel_lin) != {"features", "weights", "updates"} or
                tuple(sel_lin["features"]) != SELECTION_FEATURES or
                type(sel_lin["updates"]) is not int or sel_lin["updates"] < 0 or
                type(sel_lin["weights"]) is not list or
                len(sel_lin["weights"]) != len(SELECTION_FEATURES) or
                any(type(w) not in (int, float) or not math.isfinite(w) or
                    not -WEIGHT_BOUND <= w <= WEIGHT_BOUND
                    for w in sel_lin["weights"])):
            raise LearningError("Invalid v4 selection linear weights")
        tables = payload["values"]
        if type(tables) is not dict or set(tables) != {"selection", "tactics"}:
            raise LearningError("Invalid v4 checkpoint tables")
        if type(tables["selection"]) is not dict or len(tables["selection"]) != 0:
            raise LearningError("Unexpected v4 tabular selection table")
        tactics = tables["tactics"]
        if type(tactics) is not dict or len(tactics) > MAX_STATES:
            raise LearningError("Invalid v4 tactical state budget")

        instance = cls(
            seed=seed,
            gamemaster_path=gamemaster_path,
            gamma=td_cfg["gamma"],
            td_lambda=td_cfg["td_lambda"],
            shaping_beta=td_cfg["shaping_beta"],
        )
        instance._selection_weights = [float(w) for w in sel_lin["weights"]]
        instance._selection_updates = sel_lin["updates"]
        for key, rows in tactics.items():
            if (type(key) is not str or len(key) != 64 or
                    any(c not in "0123456789abcdef" for c in key) or
                    type(rows) is not dict or len(rows) > len(CANONICAL_TACTIC_ACTIONS)):
                raise LearningError("Invalid v4 tactical checkpoint state")
            restored = {}
            for action, pair in rows.items():
                if (action not in CANONICAL_TACTIC_ACTIONS or
                        type(pair) not in (list, tuple) or len(pair) != 2 or
                        type(pair[0]) is not int or pair[0] < 1 or
                        type(pair[1]) not in (float, int) or
                        not math.isfinite(pair[1]) or not -Q_BOUND <= pair[1] <= Q_BOUND):
                    raise LearningError("Invalid v4 tactical checkpoint value")
                restored[action] = (pair[0], float(pair[1]))
            instance._values["tactics"][key] = restored
        instance.completed_matches = payload["completed_matches"]
        return instance


class GuardedWaitV4Policy(DiscountedTDV4Policy):
    """Evaluation-only wait-guard overlay for a restored, unchanged v4 checkpoint."""

    def choose(self, view, *, epsilon=0.0):
        kind, _, _ = public_state(view)
        if kind != "tactics" or type(epsilon) not in (int, float) or epsilon != 0:
            return super().choose(view, epsilon=epsilon)

        # Preserve RNG stream parity with base v4.
        self._rng.random()
        key, canonical_legal, _, canon_to_raw = abstract_tactical_view(view, self._oracle)
        phi = public_battle_potential(view)
        table = self._values["tactics"].get(key, {})
        has_attack = any(
            a == "fast" or a.startswith("charge_") for a in canonical_legal
        )
        wait_count, wait_q = table.get("wait", (0, 0.0))
        candidates = (
            tuple(a for a in canonical_legal if a != "wait")
            if ("wait" in canonical_legal and has_attack and
                (wait_count < 2 or wait_q <= 0.0))
            else canonical_legal
        )
        estimates = {
            a: self.conservative_q(*table[a]) if a in table else DEFAULT_TACTICS_PRIOR_VALUE
            for a in candidates
        }
        best = max(estimates.values())
        ties = [a for a in candidates if estimates[a] == best]
        canon_action = min(ties, key=lambda a: CANONICAL_PRIORITY.index(a))
        return canon_to_raw[canon_action], ("tactics", key, canon_action, phi)
