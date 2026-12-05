"""Public-only Rare-Branch Targeted Residual Advantage TD(lambda) policy (v8).

Extends v7's contextual baseline-subtracted residual TD(lambda) + LCB gate
without modifying v1..v7 or leaking private opponent state:

1. Context-Conditioned & Under-Visited Targeted Exploration:
   During training (0 < epsilon < 1), routine/high-frequency turns keep a strong
   baseline prior (protecting selection learning and episode quality), while
   rare strategic conditions (resisted/low-HP shields, bad-matchup bench swaps,
   shield-baiting charges, low-HP finishes) AND under-visited non-bias features
   (n < target_feat_samples) receive concentrated exploration budget.
2. Per-Feature Adaptive Learning Rate:
   Instead of decaying step sizes by total match count (which starves rare
   features encountered late in training), each advantage weight decays using
   its own empirical feature sample count adv_stat_n[j].
3. Strict Schema Isolation:
   Uses schema 'rl-public-residual-td-v8' and rejects v1..v7 checkpoints.
"""
from __future__ import annotations

import math
from pathlib import Path

from pvpoke_rl_mc_train import LearningError, public_state
from tools.rl_mc_v3 import (
    CANONICAL_TACTIC_ACTIONS,
    DEFAULT_GAMEMASTER,
    WEIGHT_BOUND,
)
from tools.rl_td_v4 import DEFAULT_GAMMA, DEFAULT_LAMBDA, DEFAULT_SHAPING_BETA
from tools.rl_td_v5 import (
    DEFAULT_V5_SELECTION_ALPHA,
    DEFAULT_V5_SELECTION_L2,
    V5_SELECTION_FEATURES,
    v5_selection_features_for,
)
from tools.rl_td_v7 import (
    ADV_FEATURES,
    BRANCH_CTX_FEATURES,
    BRANCH_NAMES,
    DEFAULT_ADV_ALPHA,
    DEFAULT_ADV_L2,
    DEFAULT_CTX_ALPHA,
    DEFAULT_CTX_L2,
    DEFAULT_DEVIATION_MARGIN,
    DEFAULT_LCB_Z,
    DEFAULT_MIN_BRANCH_UPDATES,
    DEFAULT_MIN_FEAT_SAMPLES,
    DEFAULT_VALUE_ALPHA,
    DEFAULT_VALUE_L2,
    ResidualAdvantageTDV7Policy,
    TACTIC_WEIGHT_BOUND,
    VALUE_FEATURES,
    _ADV_INDEX,
    _adv_features_for,
    _extract_tactical_context_v7,
    _softmax_probs,
)

VERSION = "rl-public-residual-td-v8"
DEFAULT_TARGET_FEAT_SAMPLES = 20
DEFAULT_V8_SELECTION_EPS = 0.40

_RARE_TRIGGER_FEATURES = frozenset((
    "sh_own_low_hp",
    "sh_resisted_threat",
    "sh_enemy_low_hp",
    "rep_enemy_low_hp",
    "rep_rank_close",
    "chg_alt_enemy_has_shield",
    "chg_sw_bad_matchup_keep",
    "sw_bad_matchup",
    "sw_severe_threat",
    "sw_own_low_hp_energy",
))
_RARE_TRIGGER_INDICES = frozenset(_ADV_INDEX[name] for name in _RARE_TRIGGER_FEATURES)
_BIAS_FEATURE_INDICES = frozenset(
    _ADV_INDEX[name]
    for name in ("sh_bias", "rep_bias", "chg_fast_bias", "chg_alt_bias", "chg_sw_bias", "sw_bias")
)


def is_rare_or_undervisited_candidate(adv_feat, adv_stat_n, target_feat_samples):
    """Return True if candidate activates a rare strategic trigger or under-visited non-bias feature."""
    for idx, x in enumerate(adv_feat):
        if abs(x) <= 0.1:
            continue
        if idx in _RARE_TRIGGER_INDICES:
            return True
        if idx not in _BIAS_FEATURE_INDICES and adv_stat_n[idx] < target_feat_samples:
            return True
    return False


def _v8_prior_logit(branch, baseline, canon_action, cand_is_rare):
    """Allocate exploration to rare/under-visited candidates while keeping routine turns clean."""
    if canon_action == baseline:
        any_rare = any(cand_is_rare.values())
        if branch == "switch":
            return 0.3 if any_rare else 4.0
        if branch == "shield":
            return 0.2 if any_rare else 1.8
        if branch == "replace":
            return 0.2 if any_rare else 1.3
        if branch == "charge":
            return 0.4 if any_rare else 1.5
        return 0.0
    rare = cand_is_rare.get(canon_action, False)
    if branch == "charge":
        if canon_action in ("switch_best", "switch_alt"):
            return 0.0 if rare else -1.8
        return 0.3 if rare else -0.2
    if branch == "switch" and canon_action == "switch_alt":
        return -0.2 if rare else -1.0
    return 0.2 if rare else -0.2


class TargetedResidualTDV8Policy(ResidualAdvantageTDV7Policy):
    """v8 public-only learner: v7 dueling residual TD + rare-branch targeted exploration."""

    MODEL_VERSION = VERSION

    def __init__(self, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER,
                 gamma=DEFAULT_GAMMA, td_lambda=DEFAULT_LAMBDA,
                 shaping_beta=DEFAULT_SHAPING_BETA,
                 deviation_margin=DEFAULT_DEVIATION_MARGIN,
                 lcb_z=DEFAULT_LCB_Z,
                 min_branch_updates=DEFAULT_MIN_BRANCH_UPDATES,
                 min_feat_samples=DEFAULT_MIN_FEAT_SAMPLES,
                 target_feat_samples=DEFAULT_TARGET_FEAT_SAMPLES,
                 value_alpha=DEFAULT_VALUE_ALPHA,
                 value_l2=DEFAULT_VALUE_L2,
                 ctx_alpha=DEFAULT_CTX_ALPHA,
                 ctx_l2=DEFAULT_CTX_L2,
                 adv_alpha=DEFAULT_ADV_ALPHA,
                 adv_l2=DEFAULT_ADV_L2,
                 selection_alpha=DEFAULT_V5_SELECTION_ALPHA,
                 selection_l2=DEFAULT_V5_SELECTION_L2,
                 selection_epsilon=None,
                 freeze_selection=False):
        if type(target_feat_samples) is not int or target_feat_samples < 1:
            raise ValueError("Invalid target_feat_samples")
        super().__init__(
            seed=seed,
            gamemaster_path=gamemaster_path,
            gamma=gamma,
            td_lambda=td_lambda,
            shaping_beta=shaping_beta,
            deviation_margin=deviation_margin,
            lcb_z=lcb_z,
            min_branch_updates=min_branch_updates,
            min_feat_samples=min_feat_samples,
            value_alpha=value_alpha,
            value_l2=value_l2,
            ctx_alpha=ctx_alpha,
            ctx_l2=ctx_l2,
            adv_alpha=adv_alpha,
            adv_l2=adv_l2,
            selection_alpha=selection_alpha,
            selection_l2=selection_l2,
            selection_epsilon=selection_epsilon,
            freeze_selection=freeze_selection,
        )
        self._target_feat_samples = target_feat_samples

    def _effective_selection_epsilon(self, epsilon):
        if epsilon <= 0.0:
            return 0.0
        if epsilon >= 1.0:
            return 1.0
        if self._freeze_selection and self._selection_updates > 0:
            return 0.0
        if self._selection_epsilon is not None:
            return float(self._selection_epsilon)
        return max(float(epsilon), DEFAULT_V8_SELECTION_EPS)

    def choose(self, view, *, epsilon=0.2):
        if type(epsilon) not in (float, int) or not math.isfinite(epsilon) or not 0 <= epsilon <= 1:
            raise ValueError("epsilon must be between 0 and 1")
        kind, base_key, legal = public_state(view)
        if kind == "selection":
            eff_eps = self._effective_selection_epsilon(epsilon)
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

        ctx = _extract_tactical_context_v7(view, self._oracle)
        branch = ctx["branch"]
        baseline = ctx["baseline"]
        candidates = ctx["candidates"]

        if epsilon >= 1.0:
            canon_action = self._rng.choice(ctx["canonical_legal"])
            adv_feat = _adv_features_for(ctx, canon_action)
        elif epsilon <= 0.0 or branch == "routine":
            canon_action = self._greedy_branch_choice(ctx)
            adv_feat = _adv_features_for(ctx, canon_action) if branch != "routine" else ()
        else:
            cand_feats = {c: _adv_features_for(ctx, c) for c in candidates}
            cand_is_rare = {
                c: (c != baseline and is_rare_or_undervisited_candidate(
                    cand_feats[c], self._adv_stat_n, self._target_feat_samples,
                ))
                for c in candidates
            }
            logits = [
                _v8_prior_logit(branch, baseline, c, cand_is_rare)
                + max(-0.5, min(0.5, self._predict_adv(cand_feats[c])))
                for c in candidates
            ]
            probs = _softmax_probs(logits)
            r = self._rng.random()
            cum = 0.0
            canon_action = candidates[-1]
            for c, p in zip(candidates, probs):
                cum += p
                if r <= cum:
                    canon_action = c
                    break
            adv_feat = cand_feats[canon_action]

        record = (
            "tactics",
            branch,
            canon_action,
            canon_action == baseline,
            ctx["phi"],
            ctx["value_feat"],
            ctx["branch_ctx_feat"],
            adv_feat if branch != "routine" else (),
        )
        return ctx["canon_to_raw"][canon_action], record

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
            raise LearningError("Invalid v8 selection training record")
        _, sel_key, sel_action, sel_feat = sel_record
        if (type(sel_key) is not str or len(sel_key) != 64 or
                type(sel_action) is not str or
                type(sel_feat) is not tuple or len(sel_feat) != len(V5_SELECTION_FEATURES) or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in sel_feat)):
            raise LearningError("Invalid v8 selection features")

        trajectory = []
        for item in decisions[1:]:
            if type(item) is not tuple or len(item) != 8:
                raise LearningError("Invalid v8 tactical training decision")
            kind, branch, canon_action, is_baseline, phi, val_feat, ctx_feat, adv_feat = item
            if (kind != "tactics" or
                    (branch != "routine" and branch not in BRANCH_NAMES) or
                    canon_action not in CANONICAL_TACTIC_ACTIONS or
                    type(is_baseline) is not bool or
                    type(phi) not in (int, float) or not math.isfinite(phi) or
                    not -1.0 <= phi <= 1.0 or
                    type(val_feat) is not tuple or len(val_feat) != len(VALUE_FEATURES) or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in val_feat)):
                raise LearningError("Invalid v8 tactical training decision")
            expected_ctx_len = 0 if branch == "routine" else len(BRANCH_CTX_FEATURES[branch])
            if (type(ctx_feat) is not tuple or len(ctx_feat) != expected_ctx_len or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in ctx_feat)):
                raise LearningError("Invalid v8 branch context features")
            expected_adv_len = 0 if branch == "routine" else len(ADV_FEATURES)
            if (type(adv_feat) is not tuple or len(adv_feat) != expected_adv_len or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in adv_feat)):
                raise LearningError("Invalid v8 residual advantage features")
            trajectory.append((branch, is_baseline, float(phi), val_feat, ctx_feat, adv_feat))

        # 1. Selection linear ridge update (skipped when frozen).
        if not self._freeze_selection:
            step_alpha = self._selection_alpha / (1.0 + 0.05 * self._selection_updates)
            pred_sel = self._score_selection_features(sel_feat)
            err_sel = float(selection_reward) - pred_sel
            new_sel = []
            for idx, (w, x) in enumerate(zip(self._selection_weights, sel_feat)):
                if idx == 0:
                    updated = w + (1.5 * step_alpha) * err_sel
                else:
                    updated = w + step_alpha * (err_sel * float(x) - self._selection_l2 * w)
                updated = max(-WEIGHT_BOUND, min(WEIGHT_BOUND, updated))
                if not math.isfinite(updated):
                    raise LearningError("Non-finite v8 selection weight")
                new_sel.append(updated)
            self._selection_weights = new_sel
            self._selection_updates += 1

        # 2. PBRS + bootstrapped TD(lambda) targets.
        n_steps = len(trajectory)
        if n_steps > 0:
            v_preds = [self._predict_value(item[3]) for item in trajectory]
            targets = [0.0] * n_steps
            g_lambda = 0.0
            for t in range(n_steps - 1, -1, -1):
                phi_t = trajectory[t][2]
                if t == n_steps - 1:
                    r_t = float(reward) + self._shaping_beta * (0.0 - phi_t)
                    g_lambda = r_t
                else:
                    phi_next = trajectory[t + 1][2]
                    r_t = self._shaping_beta * (self._gamma * phi_next - phi_t)
                    v_next = v_preds[t + 1]
                    g_lambda = r_t + self._gamma * (
                        (1.0 - self._lambda) * v_next + self._lambda * g_lambda
                    )
                targets[t] = max(-2.0, min(2.0, g_lambda))

            q_base_old = [
                v_preds[t] + (
                    0.0 if trajectory[t][0] == "routine"
                    else self._predict_branch_ctx(trajectory[t][0], trajectory[t][4])
                )
                for t in range(n_steps)
            ]

            val_grad = [0.0] * len(VALUE_FEATURES)
            for (_, _, _, val_feat, _, _), tgt, v_old in zip(trajectory, targets, v_preds):
                err_v = tgt - v_old
                for idx, x in enumerate(val_feat):
                    val_grad[idx] += err_v * float(x)
            inv_n = 1.0 / n_steps
            lr_v = self._value_alpha / (1.0 + 0.002 * self._value_updates)
            new_v = []
            for idx, (w, g_sum) in enumerate(zip(self._value_weights, val_grad)):
                reg = 0.0 if idx == 0 else self._value_l2 * w
                updated = w + lr_v * (g_sum * inv_n - reg)
                updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, updated))
                if not math.isfinite(updated):
                    raise LearningError("Non-finite v8 value weight")
                new_v.append(updated)
            self._value_weights = new_v
            self._value_updates += 1

            ctx_grads = {
                b: [0.0] * len(BRANCH_CTX_FEATURES[b]) for b in BRANCH_NAMES
            }
            ctx_counts = {b: 0 for b in BRANCH_NAMES}
            for t, (branch, is_base, _, _, ctx_feat, _) in enumerate(trajectory):
                if branch == "routine" or not is_base:
                    continue
                err_ctx = targets[t] - q_base_old[t]
                cg = ctx_grads[branch]
                for idx, x in enumerate(ctx_feat):
                    cg[idx] += err_ctx * float(x)
                ctx_counts[branch] += 1

            for branch, c_count in ctx_counts.items():
                if c_count == 0:
                    continue
                lr_c = self._ctx_alpha / (1.0 + 0.003 * self._branch_updates[branch])
                inv_c = 1.0 / c_count
                old_w = self._branch_ctx_weights[branch]
                cg = ctx_grads[branch]
                new_cw = []
                for idx, (w, g_sum) in enumerate(zip(old_w, cg)):
                    reg = 0.0 if idx == 0 else self._ctx_l2 * w
                    updated = w + lr_c * (g_sum * inv_c - reg)
                    updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, updated))
                    if not math.isfinite(updated):
                        raise LearningError("Non-finite v8 context weight")
                    new_cw.append(updated)
                self._branch_ctx_weights[branch] = new_cw

            adv_grad = [0.0] * len(ADV_FEATURES)
            adv_branch_counts = {b: 0 for b in BRANCH_NAMES}
            ep_feat_adv_sums = {}
            ep_feat_counts = {}
            total_dev_steps = 0

            for t, (branch, is_base, _, _, _, adv_feat) in enumerate(trajectory):
                if branch == "routine" or is_base:
                    continue
                obs_adv = max(-1.5, min(1.5, targets[t] - q_base_old[t]))
                pred_adv = self._predict_adv(adv_feat)
                err_a = obs_adv - pred_adv
                for idx, x in enumerate(adv_feat):
                    if x != 0.0:
                        adv_grad[idx] += err_a * float(x)
                        if abs(x) > 0.1:
                            ep_feat_adv_sums[idx] = ep_feat_adv_sums.get(idx, 0.0) + obs_adv
                            ep_feat_counts[idx] = ep_feat_counts.get(idx, 0) + 1
                adv_branch_counts[branch] += 1
                total_dev_steps += 1

            # Update per-feature stats BEFORE computing adaptive step size.
            for idx, cnt in ep_feat_counts.items():
                ep_mu = ep_feat_adv_sums[idx] / cnt
                self._adv_stat_n[idx] += 1
                self._adv_stat_sum[idx] += ep_mu
                self._adv_stat_sq[idx] += ep_mu * ep_mu

            if total_dev_steps > 0:
                inv_d = 1.0 / total_dev_steps
                new_adv = []
                for idx, (w, g_sum) in enumerate(zip(self._adv_weights, adv_grad)):
                    if idx in ep_feat_counts or g_sum != 0.0:
                        lr_j = self._adv_alpha / (1.0 + 0.04 * self._adv_stat_n[idx])
                        updated = w + lr_j * (g_sum * inv_d - self._adv_l2 * w)
                    else:
                        updated = w
                    updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, updated))
                    if not math.isfinite(updated):
                        raise LearningError("Non-finite v8 advantage weight")
                    new_adv.append(updated)
                self._adv_weights = new_adv

            for branch in BRANCH_NAMES:
                if ctx_counts[branch] > 0 or adv_branch_counts[branch] > 0:
                    self._branch_updates[branch] += 1

        self.completed_matches += 1

    def snapshot(self):
        snap = super().snapshot()
        snap["schema"] = self.MODEL_VERSION
        snap["td_config"]["target_feat_samples"] = self._target_feat_samples
        return snap

    @classmethod
    def restore(cls, payload, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER):
        if type(payload) is not dict or payload.get("schema") != cls.MODEL_VERSION:
            raise LearningError("Invalid v8 learning checkpoint")
        td_cfg = payload.get("td_config")
        if type(td_cfg) is not dict or "target_feat_samples" not in td_cfg:
            raise LearningError("Invalid v8 TD config")
        target_feat_samples = td_cfg["target_feat_samples"]
        if type(target_feat_samples) is not int or target_feat_samples < 1:
            raise LearningError("Invalid v8 target_feat_samples")

        v7_compat = dict(payload)
        v7_compat["schema"] = ResidualAdvantageTDV7Policy.MODEL_VERSION
        v7_cfg = dict(td_cfg)
        v7_cfg.pop("target_feat_samples")
        v7_compat["td_config"] = v7_cfg
        restored_v7 = ResidualAdvantageTDV7Policy.restore(
            v7_compat, seed=seed, gamemaster_path=gamemaster_path,
        )

        instance = cls(
            seed=seed,
            gamemaster_path=gamemaster_path,
            gamma=restored_v7._gamma,
            td_lambda=restored_v7._lambda,
            shaping_beta=restored_v7._shaping_beta,
            deviation_margin=restored_v7._deviation_margin,
            lcb_z=restored_v7._lcb_z,
            min_branch_updates=restored_v7._min_branch_updates,
            min_feat_samples=restored_v7._min_feat_samples,
            target_feat_samples=target_feat_samples,
            value_alpha=restored_v7._value_alpha,
            value_l2=restored_v7._value_l2,
            ctx_alpha=restored_v7._ctx_alpha,
            ctx_l2=restored_v7._ctx_l2,
            adv_alpha=restored_v7._adv_alpha,
            adv_l2=restored_v7._adv_l2,
        )
        instance._selection_weights = list(restored_v7._selection_weights)
        instance._selection_updates = restored_v7._selection_updates
        instance._value_weights = list(restored_v7._value_weights)
        instance._value_updates = restored_v7._value_updates
        instance._branch_ctx_weights = {
            b: list(restored_v7._branch_ctx_weights[b]) for b in BRANCH_NAMES
        }
        instance._adv_weights = list(restored_v7._adv_weights)
        instance._adv_stat_n = list(restored_v7._adv_stat_n)
        instance._adv_stat_sum = list(restored_v7._adv_stat_sum)
        instance._adv_stat_sq = list(restored_v7._adv_stat_sq)
        instance._branch_updates = dict(restored_v7._branch_updates)
        instance.completed_matches = restored_v7.completed_matches
        return instance


class GuardedWaitV8Policy(TargetedResidualTDV8Policy):
    """Compatibility alias: v8 already enforces routine-wait prevention structurally."""
