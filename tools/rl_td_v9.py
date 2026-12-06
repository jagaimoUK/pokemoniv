"""Public-only Disguise-Aware Residual Advantage TD(lambda) policy (v9).

Extends v7's contextual dueling residual TD(lambda) + LCB gate with
Mimikyu's public Disguise state (own active/bench public state & opponent
revealed active_disguise) without breaking v1..v8 or degrading non-Mimikyu
performance (T-15):

1. Exact Non-Mimikyu Equivalence (T-15):
   When neither active Pokémon exposes a Disguise state (`disguise is None`),
   all v9 extra features are strictly 0.0, exploration priors match v7, and
   episodes without Disguise delegate directly to `ResidualAdvantageTDV7Policy.learn`.
2. Public-Only Observation Invariance (T-08 / T-16):
   Reads only own team's public `disguise` and opponent's revealed `active_disguise`,
   failing closed on any invalid value and never reading hidden bench Pokémon.
3. Disguise-Aware Exploration & Adaptive Feature LR:
   When `own_disguise == "intact"` (and HP > 1) faces a charged move, lowers the
   `shield_yes` exploration prior so `shield_no` (Disguise tanking) is sampled
   adequately; when `opp active_disguise == "intact"`, encourages testing cheaper
   `charge_alt` moves; updates Disguise advantage weights with per-feature
   adaptive learning rates `adv_alpha / (1 + 0.04 * n)` so sparse Mimikyu turns
   still converge cleanly.
4. Strict Schema Isolation:
   Uses schema 'rl-public-disguise-td-v9' and rejects v1..v8 checkpoints.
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
    _adv_features_for,
    _extract_tactical_context_v7,
    _prior_logit,
    _softmax_probs,
)

VERSION = "rl-public-disguise-td-v9"
_VALID_DISGUISE_VALUES = (None, "intact", "busted")

V9_DISGUISE_VALUE_FEATURES = (
    "own_disguise_intact",
    "own_disguise_busted",
    "opp_disguise_intact",
    "opp_disguise_busted",
)
V9_VALUE_FEATURES = VALUE_FEATURES + V9_DISGUISE_VALUE_FEATURES

V9_DISGUISE_CTX_FEATURES = {
    "shield": ("ctx_sh_own_disguise_intact", "ctx_sh_own_disguise_busted"),
    "replace": (),
    "charge": ("ctx_chg_opp_disguise_intact", "ctx_chg_opp_disguise_busted"),
    "switch": ("ctx_sw_own_disguise_intact",),
}
V9_BRANCH_CTX_FEATURES = {
    b: BRANCH_CTX_FEATURES[b] + V9_DISGUISE_CTX_FEATURES[b] for b in BRANCH_NAMES
}

V9_DISGUISE_ADV_FEATURES = (
    "sh_own_disguise_intact",
    "sh_own_disguise_busted",
    "chg_fast_opp_disguise_intact",
    "chg_alt_opp_disguise_intact",
    "sw_own_disguise_intact_bad",
)
V9_ADV_FEATURES = ADV_FEATURES + V9_DISGUISE_ADV_FEATURES
_D_ADV_INDEX = {name: idx for idx, name in enumerate(V9_DISGUISE_ADV_FEATURES)}


def _extract_public_disguise_info(view):
    """Extract and fail-closed-validate public active Disguise state."""
    own = view.get("own")
    opp = view.get("opponent")
    if type(own) is not dict or type(opp) is not dict:
        raise LearningError("Invalid public view structure for disguise extraction")
    team = own.get("team")
    slot = own.get("active_slot")
    if type(team) is not list or type(slot) is not int or not 0 <= slot < len(team):
        raise LearningError("Invalid own active slot")
    for member in team:
        if type(member) is not dict:
            raise LearningError("Invalid own team entry")
        m_disguise = member.get("disguise")
        if m_disguise not in _VALID_DISGUISE_VALUES:
            raise LearningError("Invalid own disguise state")
    own_active = team[slot]
    own_disguise = own_active.get("disguise")
    own_hp = own_active.get("hp", 0)
    if type(own_hp) not in (int, float) or not math.isfinite(own_hp):
        raise LearningError("Invalid own active hp")

    opp_disguise = opp.get("active_disguise")
    if opp_disguise not in _VALID_DISGUISE_VALUES:
        raise LearningError("Invalid opponent active_disguise state")

    return {
        "own_intact": 1.0 if own_disguise == "intact" else 0.0,
        "own_busted": 1.0 if own_disguise == "busted" else 0.0,
        "own_hp_gt_one": own_hp > 1,
        "opp_intact": 1.0 if opp_disguise == "intact" else 0.0,
        "opp_busted": 1.0 if opp_disguise == "busted" else 0.0,
    }


def _disguise_value_features(d_info):
    return (
        d_info["own_intact"],
        d_info["own_busted"],
        d_info["opp_intact"],
        d_info["opp_busted"],
    )


def _disguise_ctx_features_for(branch, d_info):
    if branch == "shield":
        return (
            1.0 if (d_info["own_intact"] > 0.0 and d_info["own_hp_gt_one"]) else 0.0,
            d_info["own_busted"],
        )
    if branch == "charge":
        return (d_info["opp_intact"], d_info["opp_busted"])
    if branch == "switch":
        return (d_info["own_intact"],)
    return ()


def _disguise_adv_features_for(ctx, d_info, canon_action):
    vec = [0.0] * len(V9_DISGUISE_ADV_FEATURES)
    branch = ctx["branch"]
    if branch == "routine" or canon_action == ctx["baseline"]:
        return tuple(vec)

    if branch == "shield" and canon_action == "shield_no":
        if d_info["own_intact"] > 0.0 and d_info["own_hp_gt_one"]:
            vec[_D_ADV_INDEX["sh_own_disguise_intact"]] = 1.0
        elif d_info["own_busted"] > 0.0:
            vec[_D_ADV_INDEX["sh_own_disguise_busted"]] = 1.0
    elif branch == "charge":
        if d_info["opp_intact"] > 0.0:
            if canon_action == "fast":
                vec[_D_ADV_INDEX["chg_fast_opp_disguise_intact"]] = 1.0
            elif canon_action == "charge_alt":
                vec[_D_ADV_INDEX["chg_alt_opp_disguise_intact"]] = 1.0
    elif branch == "switch" and canon_action in ("switch_best", "switch_alt"):
        if d_info["own_intact"] > 0.0:
            sw_m = ctx["switch_meta"].get(canon_action, {})
            cand_gain = sw_m.get("matchup", ctx["cur_matchup"]) - ctx["cur_matchup"]
            if ctx["cur_matchup"] <= -0.20 and cand_gain >= 0.30:
                vec[_D_ADV_INDEX["sw_own_disguise_intact_bad"]] = 1.0

    return tuple(vec)


def _v9_prior_logit(branch, baseline, canon_action, d_info):
    """Adjust training exploration ONLY when public Disguise state is active; else exact v7."""
    if branch == "shield" and d_info["own_intact"] > 0.0 and d_info["own_hp_gt_one"]:
        if canon_action == baseline:
            return 0.15
        if canon_action == "shield_no":
            return 0.0
    if branch == "charge" and d_info["opp_intact"] > 0.0:
        if canon_action == baseline:
            return 0.4
        if canon_action == "charge_alt":
            return 0.5
        if canon_action == "fast":
            return 0.0
        return -1.6
    return _prior_logit(branch, baseline, canon_action)


class DisguiseAwareTDV9Policy(ResidualAdvantageTDV7Policy):
    """v9 public-only learner: v7 residual TD(lambda) + Mimikyu Disguise features."""

    MODEL_VERSION = VERSION

    def __init__(self, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER,
                 gamma=DEFAULT_GAMMA, td_lambda=DEFAULT_LAMBDA,
                 shaping_beta=DEFAULT_SHAPING_BETA,
                 deviation_margin=DEFAULT_DEVIATION_MARGIN,
                 lcb_z=DEFAULT_LCB_Z,
                 min_branch_updates=DEFAULT_MIN_BRANCH_UPDATES,
                 min_feat_samples=DEFAULT_MIN_FEAT_SAMPLES,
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
        self._disguise_val_weights = [0.0] * len(V9_DISGUISE_VALUE_FEATURES)
        self._disguise_ctx_weights = {
            b: [0.0] * len(V9_DISGUISE_CTX_FEATURES[b]) for b in BRANCH_NAMES
        }
        self._disguise_adv_weights = [0.0] * len(V9_DISGUISE_ADV_FEATURES)
        self._disguise_adv_stat_n = [0] * len(V9_DISGUISE_ADV_FEATURES)
        self._disguise_adv_stat_sum = [0.0] * len(V9_DISGUISE_ADV_FEATURES)
        self._disguise_adv_stat_sq = [0.0] * len(V9_DISGUISE_ADV_FEATURES)

    def _predict_disguise_value(self, d_feat):
        if not any(d_feat):
            return 0.0
        return sum(w * x for w, x in zip(self._disguise_val_weights, d_feat))

    def _predict_disguise_ctx(self, branch, d_ctx_feat):
        if branch not in self._disguise_ctx_weights or not d_ctx_feat or not any(d_ctx_feat):
            return 0.0
        return sum(w * x for w, x in zip(self._disguise_ctx_weights[branch], d_ctx_feat))

    def _predict_disguise_adv(self, d_adv_feat):
        if not d_adv_feat or not any(d_adv_feat):
            return 0.0
        return sum(w * x for w, x in zip(self._disguise_adv_weights, d_adv_feat))

    def _lcb_adv_score_v9(self, base_adv, d_adv):
        if not any(d_adv):
            return self._lcb_adv_score(base_adv)
        mean_adv = self._predict_adv(base_adv) + self._predict_disguise_adv(d_adv)
        var_sum = 0.0
        for idx, x in enumerate(base_adv):
            if abs(x) <= 1e-9:
                continue
            n = self._adv_stat_n[idx]
            if n < self._min_feat_samples:
                var_sum += (x * 1.0) ** 2
            else:
                mu = self._adv_stat_sum[idx] / n
                emp_var = max(0.02, (self._adv_stat_sq[idx] / n) - (mu * mu))
                var_sum += (x * x) * (emp_var / n)
        for idx, x in enumerate(d_adv):
            if abs(x) <= 1e-9:
                continue
            n = self._disguise_adv_stat_n[idx]
            if n < self._min_feat_samples:
                var_sum += (x * 1.0) ** 2
            else:
                mu = self._disguise_adv_stat_sum[idx] / n
                emp_var = max(0.02, (self._disguise_adv_stat_sq[idx] / n) - (mu * mu))
                var_sum += (x * x) * (emp_var / n)
        unc = self._lcb_z * math.sqrt(var_sum)
        return mean_adv - unc

    def _greedy_branch_choice_v9(self, ctx, d_info):
        baseline = ctx["baseline"]
        branch = ctx["branch"]
        if branch == "routine" or self._branch_updates.get(branch, 0) < self._min_branch_updates:
            return baseline
        best_act = baseline
        best_lcb = self._deviation_margin
        for cand in ctx["candidates"]:
            if cand == baseline:
                continue
            base_adv = _adv_features_for(ctx, cand)
            d_adv = _disguise_adv_features_for(ctx, d_info, cand)
            lcb_score = round(self._lcb_adv_score_v9(base_adv, d_adv), 9)
            if lcb_score > best_lcb:
                best_lcb = lcb_score
                best_act = cand
        return best_act

    def choose(self, view, *, epsilon=0.2):
        if type(epsilon) not in (float, int) or not math.isfinite(epsilon) or not 0 <= epsilon <= 1:
            raise ValueError("epsilon must be between 0 and 1")
        kind, base_key, legal = public_state(view)
        if kind == "selection":
            return super().choose(view, epsilon=epsilon)

        d_info = _extract_public_disguise_info(view)
        ctx = _extract_tactical_context_v7(view, self._oracle)
        branch = ctx["branch"]
        baseline = ctx["baseline"]
        candidates = ctx["candidates"]
        d_val_feat = _disguise_value_features(d_info)
        d_ctx_feat = _disguise_ctx_features_for(branch, d_info) if branch != "routine" else ()

        if epsilon >= 1.0:
            canon_action = self._rng.choice(ctx["canonical_legal"])
            base_adv = _adv_features_for(ctx, canon_action)
            d_adv = _disguise_adv_features_for(ctx, d_info, canon_action)
        elif epsilon <= 0.0 or branch == "routine":
            canon_action = self._greedy_branch_choice_v9(ctx, d_info)
            if branch != "routine":
                base_adv = _adv_features_for(ctx, canon_action)
                d_adv = _disguise_adv_features_for(ctx, d_info, canon_action)
            else:
                base_adv = ()
                d_adv = ()
        else:
            cand_base = {c: _adv_features_for(ctx, c) for c in candidates}
            cand_disg = {c: _disguise_adv_features_for(ctx, d_info, c) for c in candidates}
            logits = [
                _v9_prior_logit(branch, baseline, c, d_info)
                + max(-0.5, min(0.5, self._predict_adv(cand_base[c]) + self._predict_disguise_adv(cand_disg[c])))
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
            base_adv = cand_base[canon_action]
            d_adv = cand_disg[canon_action]

        val_feat = ctx["value_feat"] + d_val_feat
        ctx_feat = (ctx["branch_ctx_feat"] + d_ctx_feat) if branch != "routine" else ()
        adv_feat = (base_adv + d_adv) if branch != "routine" else ()
        record = (
            "tactics",
            branch,
            canon_action,
            canon_action == baseline,
            ctx["phi"],
            val_feat,
            ctx_feat,
            adv_feat,
        )
        return ctx["canon_to_raw"][canon_action], record

    def audit_decision(self, view, raw_action):
        kind, _, legal = public_state(view)
        if kind == "selection":
            return super().audit_decision(view, raw_action)

        d_info = _extract_public_disguise_info(view)
        ctx = _extract_tactical_context_v7(view, self._oracle)
        raw_to_canon = ctx["raw_to_canon"]
        if raw_action not in raw_to_canon:
            raise LearningError("Audited action is not legal")
        canon_action = raw_to_canon[raw_action]
        branch = ctx["branch"]
        has_model = self._value_updates > 0
        if has_model:
            d_val_feat = _disguise_value_features(d_info)
            d_ctx_feat = _disguise_ctx_features_for(branch, d_info) if branch != "routine" else ()
            q_base = (
                self._predict_value(ctx["value_feat"])
                + self._predict_disguise_value(d_val_feat)
                + self._predict_branch_ctx(branch, ctx["branch_ctx_feat"])
                + self._predict_disguise_ctx(branch, d_ctx_feat)
            )
            if canon_action == ctx["baseline"]:
                q_est = q_base
            else:
                q_est = (
                    q_base
                    + self._predict_adv(_adv_features_for(ctx, canon_action))
                    + self._predict_disguise_adv(_disguise_adv_features_for(ctx, d_info, canon_action))
                )
        else:
            q_est = None
        optional_tactical = len(legal) > 1
        lcb_comparable = (
            branch != "routine"
            and self._branch_updates.get(branch, 0) >= self._min_branch_updates
        )
        lcb_deviated = len(ctx["canonical_legal"]) > 1 and canon_action != ctx["baseline"]
        return {
            "kind": "tactics",
            "has_state": has_model,
            "has_action": has_model,
            "learned_return": q_est,
            "optional_tactical": optional_tactical,
            "negative_with_unseen_alt": False,
            "unseen_with_positive_alt": False,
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
            raise LearningError("Invalid v9 selection training record")
        _, sel_key, sel_action, sel_feat = sel_record
        if (type(sel_key) is not str or len(sel_key) != 64 or
                type(sel_action) is not str or
                type(sel_feat) is not tuple or len(sel_feat) != len(V5_SELECTION_FEATURES) or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in sel_feat)):
            raise LearningError("Invalid v9 selection features")

        base_val_len = len(VALUE_FEATURES)
        base_adv_len = len(ADV_FEATURES)
        trajectory = []
        base_decisions = [sel_record]
        has_disguise = False

        for item in decisions[1:]:
            if type(item) is not tuple or len(item) != 8:
                raise LearningError("Invalid v9 tactical training decision")
            kind, branch, canon_action, is_baseline, phi, val_feat, ctx_feat, adv_feat = item
            if (kind != "tactics" or
                    (branch != "routine" and branch not in BRANCH_NAMES) or
                    canon_action not in CANONICAL_TACTIC_ACTIONS or
                    type(is_baseline) is not bool or
                    type(phi) not in (int, float) or not math.isfinite(phi) or
                    not -1.0 <= phi <= 1.0 or
                    type(val_feat) is not tuple or len(val_feat) != len(V9_VALUE_FEATURES) or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in val_feat)):
                raise LearningError("Invalid v9 tactical training decision")
            expected_ctx_len = 0 if branch == "routine" else len(V9_BRANCH_CTX_FEATURES[branch])
            if (type(ctx_feat) is not tuple or len(ctx_feat) != expected_ctx_len or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in ctx_feat)):
                raise LearningError("Invalid v9 branch context features")
            expected_adv_len = 0 if branch == "routine" else len(V9_ADV_FEATURES)
            if (type(adv_feat) is not tuple or len(adv_feat) != expected_adv_len or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in adv_feat)):
                raise LearningError("Invalid v9 residual advantage features")

            base_vf = val_feat[:base_val_len]
            d_vf = val_feat[base_val_len:]
            if branch == "routine":
                base_cf, d_cf = (), ()
                base_af, d_af = (), ()
            else:
                base_ctx_len = len(BRANCH_CTX_FEATURES[branch])
                base_cf = ctx_feat[:base_ctx_len]
                d_cf = ctx_feat[base_ctx_len:]
                base_af = adv_feat[:base_adv_len]
                d_af = adv_feat[base_adv_len:]

            if any(d_vf) or any(d_cf) or any(d_af):
                has_disguise = True

            trajectory.append((
                branch, is_baseline, float(phi),
                base_vf, d_vf, base_cf, d_cf, base_af, d_af,
            ))
            base_decisions.append((
                kind, branch, canon_action, is_baseline, phi,
                base_vf, base_cf, base_af,
            ))

        # T-15 strict non-Mimikyu equivalence: delegate pure non-Disguise episodes bit-for-bit to v7.
        if not has_disguise:
            super().learn(base_decisions, reward=reward, selection_reward=selection_reward)
            return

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
                    raise LearningError("Non-finite v9 selection weight")
                new_sel.append(updated)
            self._selection_weights = new_sel
            self._selection_updates += 1

        # 2. Combined PBRS + bootstrapped TD(lambda) targets & dueling residual updates.
        n_steps = len(trajectory)
        if n_steps > 0:
            v_preds = [
                self._predict_value(item[3]) + self._predict_disguise_value(item[4])
                for item in trajectory
            ]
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
                    else (
                        self._predict_branch_ctx(trajectory[t][0], trajectory[t][5])
                        + self._predict_disguise_ctx(trajectory[t][0], trajectory[t][6])
                    )
                )
                for t in range(n_steps)
            ]

            base_val_grad = [0.0] * len(VALUE_FEATURES)
            d_val_grad = [0.0] * len(V9_DISGUISE_VALUE_FEATURES)
            for (_, _, _, b_vf, d_vf, _, _, _, _), tgt, v_old in zip(trajectory, targets, v_preds):
                err_v = tgt - v_old
                for idx, x in enumerate(b_vf):
                    base_val_grad[idx] += err_v * float(x)
                for idx, x in enumerate(d_vf):
                    if x != 0.0:
                        d_val_grad[idx] += err_v * float(x)

            inv_n = 1.0 / n_steps
            lr_v = self._value_alpha / (1.0 + 0.002 * self._value_updates)
            new_bv = []
            for idx, (w, g_sum) in enumerate(zip(self._value_weights, base_val_grad)):
                reg = 0.0 if idx == 0 else self._value_l2 * w
                updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, w + lr_v * (g_sum * inv_n - reg)))
                if not math.isfinite(updated):
                    raise LearningError("Non-finite v9 value weight")
                new_bv.append(updated)
            self._value_weights = new_bv

            new_dv = []
            for w, g_sum in zip(self._disguise_val_weights, d_val_grad):
                if g_sum != 0.0:
                    updated = w + lr_v * (g_sum * inv_n - self._value_l2 * w)
                    updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, updated))
                else:
                    updated = w
                if not math.isfinite(updated):
                    raise LearningError("Non-finite v9 disguise value weight")
                new_dv.append(updated)
            self._disguise_val_weights = new_dv
            self._value_updates += 1

            base_ctx_grads = {b: [0.0] * len(BRANCH_CTX_FEATURES[b]) for b in BRANCH_NAMES}
            d_ctx_grads = {b: [0.0] * len(V9_DISGUISE_CTX_FEATURES[b]) for b in BRANCH_NAMES}
            ctx_counts = {b: 0 for b in BRANCH_NAMES}
            for t, (branch, is_base, _, _, _, b_cf, d_cf, _, _) in enumerate(trajectory):
                if branch == "routine" or not is_base:
                    continue
                err_ctx = targets[t] - q_base_old[t]
                bcg = base_ctx_grads[branch]
                for idx, x in enumerate(b_cf):
                    bcg[idx] += err_ctx * float(x)
                dcg = d_ctx_grads[branch]
                for idx, x in enumerate(d_cf):
                    if x != 0.0:
                        dcg[idx] += err_ctx * float(x)
                ctx_counts[branch] += 1

            for branch, c_count in ctx_counts.items():
                if c_count == 0:
                    continue
                lr_c = self._ctx_alpha / (1.0 + 0.003 * self._branch_updates[branch])
                inv_c = 1.0 / c_count
                new_cw = []
                for idx, (w, g_sum) in enumerate(zip(self._branch_ctx_weights[branch], base_ctx_grads[branch])):
                    reg = 0.0 if idx == 0 else self._ctx_l2 * w
                    updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, w + lr_c * (g_sum * inv_c - reg)))
                    if not math.isfinite(updated):
                        raise LearningError("Non-finite v9 context weight")
                    new_cw.append(updated)
                self._branch_ctx_weights[branch] = new_cw

                new_dcw = []
                for w, g_sum in zip(self._disguise_ctx_weights[branch], d_ctx_grads[branch]):
                    if g_sum != 0.0:
                        updated = w + lr_c * (g_sum * inv_c - self._ctx_l2 * w)
                        updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, updated))
                    else:
                        updated = w
                    if not math.isfinite(updated):
                        raise LearningError("Non-finite v9 disguise context weight")
                    new_dcw.append(updated)
                self._disguise_ctx_weights[branch] = new_dcw

            base_adv_grad = [0.0] * len(ADV_FEATURES)
            d_adv_grad = [0.0] * len(V9_DISGUISE_ADV_FEATURES)
            adv_branch_counts = {b: 0 for b in BRANCH_NAMES}
            b_feat_sums, b_feat_counts = {}, {}
            d_feat_sums, d_feat_counts = {}, {}
            total_dev_steps = 0

            for t, (branch, is_base, _, _, _, _, _, b_af, d_af) in enumerate(trajectory):
                if branch == "routine" or is_base:
                    continue
                obs_adv = max(-1.5, min(1.5, targets[t] - q_base_old[t]))
                pred_adv = self._predict_adv(b_af) + self._predict_disguise_adv(d_af)
                err_a = obs_adv - pred_adv
                for idx, x in enumerate(b_af):
                    if x != 0.0:
                        base_adv_grad[idx] += err_a * float(x)
                        if abs(x) > 0.1:
                            b_feat_sums[idx] = b_feat_sums.get(idx, 0.0) + obs_adv
                            b_feat_counts[idx] = b_feat_counts.get(idx, 0) + 1
                for idx, x in enumerate(d_af):
                    if x != 0.0:
                        d_adv_grad[idx] += err_a * float(x)
                        if abs(x) > 0.1:
                            d_feat_sums[idx] = d_feat_sums.get(idx, 0.0) + obs_adv
                            d_feat_counts[idx] = d_feat_counts.get(idx, 0) + 1
                adv_branch_counts[branch] += 1
                total_dev_steps += 1

            for idx, cnt in b_feat_counts.items():
                ep_mu = b_feat_sums[idx] / cnt
                self._adv_stat_n[idx] += 1
                self._adv_stat_sum[idx] += ep_mu
                self._adv_stat_sq[idx] += ep_mu * ep_mu

            for idx, cnt in d_feat_counts.items():
                ep_mu = d_feat_sums[idx] / cnt
                self._disguise_adv_stat_n[idx] += 1
                self._disguise_adv_stat_sum[idx] += ep_mu
                self._disguise_adv_stat_sq[idx] += ep_mu * ep_mu

            if total_dev_steps > 0:
                inv_d = 1.0 / total_dev_steps
                mean_branch_upd = sum(self._branch_updates.values()) / len(BRANCH_NAMES)
                lr_base = self._adv_alpha / (1.0 + 0.015 * mean_branch_upd)
                new_ba = []
                for idx, (w, g_sum) in enumerate(zip(self._adv_weights, base_adv_grad)):
                    if idx in b_feat_counts or g_sum != 0.0:
                        updated = w + lr_base * (g_sum * inv_d - self._adv_l2 * w)
                    else:
                        updated = w
                    updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, updated))
                    if not math.isfinite(updated):
                        raise LearningError("Non-finite v9 advantage weight")
                    new_ba.append(updated)
                self._adv_weights = new_ba

                new_da = []
                for idx, (w, g_sum) in enumerate(zip(self._disguise_adv_weights, d_adv_grad)):
                    if idx in d_feat_counts or g_sum != 0.0:
                        lr_j = self._adv_alpha / (1.0 + 0.04 * self._disguise_adv_stat_n[idx])
                        updated = w + lr_j * (g_sum * inv_d - self._adv_l2 * w)
                    else:
                        updated = w
                    updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, updated))
                    if not math.isfinite(updated):
                        raise LearningError("Non-finite v9 disguise advantage weight")
                    new_da.append(updated)
                self._disguise_adv_weights = new_da

            for branch in BRANCH_NAMES:
                if ctx_counts[branch] > 0 or adv_branch_counts[branch] > 0:
                    self._branch_updates[branch] += 1

        self.completed_matches += 1

    def snapshot(self):
        return {
            "schema": self.MODEL_VERSION,
            "completed_matches": self.completed_matches,
            "td_config": {
                "gamma": self._gamma,
                "td_lambda": self._lambda,
                "shaping_beta": self._shaping_beta,
                "deviation_margin": self._deviation_margin,
                "lcb_z": self._lcb_z,
                "min_branch_updates": self._min_branch_updates,
                "min_feat_samples": self._min_feat_samples,
                "value_alpha": self._value_alpha,
                "value_l2": self._value_l2,
                "ctx_alpha": self._ctx_alpha,
                "ctx_l2": self._ctx_l2,
                "adv_alpha": self._adv_alpha,
                "adv_l2": self._adv_l2,
            },
            "selection_linear": {
                "features": list(V5_SELECTION_FEATURES),
                "weights": [round(w, 8) for w in self._selection_weights],
                "updates": self._selection_updates,
            },
            "tactical_linear": {
                "value_features": list(V9_VALUE_FEATURES),
                "value_weights": [
                    round(w, 8) for w in (*self._value_weights, *self._disguise_val_weights)
                ],
                "value_updates": self._value_updates,
                "branch_ctx_features": {
                    b: list(V9_BRANCH_CTX_FEATURES[b]) for b in BRANCH_NAMES
                },
                "branch_ctx_weights": {
                    b: [
                        round(w, 8)
                        for w in (*self._branch_ctx_weights[b], *self._disguise_ctx_weights[b])
                    ]
                    for b in BRANCH_NAMES
                },
                "adv_features": list(V9_ADV_FEATURES),
                "adv_weights": [
                    round(w, 8) for w in (*self._adv_weights, *self._disguise_adv_weights)
                ],
                "adv_stat_n": list(self._adv_stat_n) + list(self._disguise_adv_stat_n),
                "adv_stat_sum": [
                    round(s, 8) for s in (*self._adv_stat_sum, *self._disguise_adv_stat_sum)
                ],
                "adv_stat_sq": [
                    round(s, 8) for s in (*self._adv_stat_sq, *self._disguise_adv_stat_sq)
                ],
                "branch_updates": dict(self._branch_updates),
            },
            "values": self._values,
        }

    @classmethod
    def restore(cls, payload, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER):
        expected_top = {
            "schema", "completed_matches", "td_config",
            "selection_linear", "tactical_linear", "values",
        }
        if (type(payload) is not dict or set(payload) != expected_top or
                payload["schema"] != cls.MODEL_VERSION or
                type(payload["completed_matches"]) is not int or
                payload["completed_matches"] < 0):
            raise LearningError("Invalid v9 learning checkpoint")

        td_cfg = payload["td_config"]
        expected_cfg = {
            "gamma", "td_lambda", "shaping_beta", "deviation_margin", "lcb_z",
            "min_branch_updates", "min_feat_samples",
            "value_alpha", "value_l2", "ctx_alpha", "ctx_l2", "adv_alpha", "adv_l2",
        }
        if (type(td_cfg) is not dict or set(td_cfg) != expected_cfg or
                any(type(td_cfg[k]) not in (int, float) or not math.isfinite(td_cfg[k])
                    for k in ("gamma", "td_lambda", "shaping_beta", "deviation_margin", "lcb_z",
                              "value_alpha", "value_l2", "ctx_alpha", "ctx_l2", "adv_alpha", "adv_l2")) or
                type(td_cfg["min_branch_updates"]) is not int or td_cfg["min_branch_updates"] < 0 or
                type(td_cfg["min_feat_samples"]) is not int or td_cfg["min_feat_samples"] < 1 or
                not 0.0 < td_cfg["gamma"] <= 1.0 or
                not 0.0 <= td_cfg["td_lambda"] <= 1.0 or
                not 0.0 <= td_cfg["shaping_beta"] <= 1.0 or
                td_cfg["deviation_margin"] < 0.0 or td_cfg["lcb_z"] < 0.0):
            raise LearningError("Invalid v9 TD config")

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
            raise LearningError("Invalid v9 selection linear weights")

        tac_lin = payload["tactical_linear"]
        expected_tac = {
            "value_features", "value_weights", "value_updates",
            "branch_ctx_features", "branch_ctx_weights",
            "adv_features", "adv_weights", "adv_stat_n", "adv_stat_sum", "adv_stat_sq",
            "branch_updates",
        }
        if (type(tac_lin) is not dict or set(tac_lin) != expected_tac or
                tuple(tac_lin["value_features"]) != V9_VALUE_FEATURES or
                tuple(tac_lin["adv_features"]) != V9_ADV_FEATURES or
                type(tac_lin["value_updates"]) is not int or tac_lin["value_updates"] < 0 or
                type(tac_lin["value_weights"]) is not list or
                len(tac_lin["value_weights"]) != len(V9_VALUE_FEATURES) or
                type(tac_lin["adv_weights"]) is not list or
                len(tac_lin["adv_weights"]) != len(V9_ADV_FEATURES) or
                type(tac_lin["adv_stat_n"]) is not list or len(tac_lin["adv_stat_n"]) != len(V9_ADV_FEATURES) or
                type(tac_lin["adv_stat_sum"]) is not list or len(tac_lin["adv_stat_sum"]) != len(V9_ADV_FEATURES) or
                type(tac_lin["adv_stat_sq"]) is not list or len(tac_lin["adv_stat_sq"]) != len(V9_ADV_FEATURES) or
                any(type(n) is not int or n < 0 for n in tac_lin["adv_stat_n"]) or
                any(type(s) not in (int, float) or not math.isfinite(s)
                    for s in (*tac_lin["adv_stat_sum"], *tac_lin["adv_stat_sq"])) or
                any(type(w) not in (int, float) or not math.isfinite(w) or
                    not -TACTIC_WEIGHT_BOUND <= w <= TACTIC_WEIGHT_BOUND
                    for w in (*tac_lin["value_weights"], *tac_lin["adv_weights"])) or
                type(tac_lin["branch_ctx_features"]) is not dict or
                set(tac_lin["branch_ctx_features"]) != set(BRANCH_NAMES) or
                type(tac_lin["branch_ctx_weights"]) is not dict or
                set(tac_lin["branch_ctx_weights"]) != set(BRANCH_NAMES) or
                type(tac_lin["branch_updates"]) is not dict or
                set(tac_lin["branch_updates"]) != set(BRANCH_NAMES) or
                any(type(v) is not int or v < 0 for v in tac_lin["branch_updates"].values())):
            raise LearningError("Invalid v9 tactical linear weights")

        for b in BRANCH_NAMES:
            if (tuple(tac_lin["branch_ctx_features"][b]) != V9_BRANCH_CTX_FEATURES[b] or
                    type(tac_lin["branch_ctx_weights"][b]) is not list or
                    len(tac_lin["branch_ctx_weights"][b]) != len(V9_BRANCH_CTX_FEATURES[b]) or
                    any(type(w) not in (int, float) or not math.isfinite(w) or
                        not -TACTIC_WEIGHT_BOUND <= w <= TACTIC_WEIGHT_BOUND
                        for w in tac_lin["branch_ctx_weights"][b])):
                raise LearningError("Invalid v9 branch context weights")

        tables = payload["values"]
        if (type(tables) is not dict or set(tables) != {"selection", "tactics"} or
                type(tables["selection"]) is not dict or len(tables["selection"]) != 0 or
                type(tables["tactics"]) is not dict or len(tables["tactics"]) != 0):
            raise LearningError("Unexpected v9 tabular tables")

        instance = cls(
            seed=seed,
            gamemaster_path=gamemaster_path,
            gamma=td_cfg["gamma"],
            td_lambda=td_cfg["td_lambda"],
            shaping_beta=td_cfg["shaping_beta"],
            deviation_margin=td_cfg["deviation_margin"],
            lcb_z=td_cfg["lcb_z"],
            min_branch_updates=td_cfg["min_branch_updates"],
            min_feat_samples=td_cfg["min_feat_samples"],
            value_alpha=td_cfg["value_alpha"],
            value_l2=td_cfg["value_l2"],
            ctx_alpha=td_cfg["ctx_alpha"],
            ctx_l2=td_cfg["ctx_l2"],
            adv_alpha=td_cfg["adv_alpha"],
            adv_l2=td_cfg["adv_l2"],
        )
        base_val_len = len(VALUE_FEATURES)
        base_adv_len = len(ADV_FEATURES)
        instance._selection_weights = [float(w) for w in sel_lin["weights"]]
        instance._selection_updates = sel_lin["updates"]
        instance._value_weights = [float(w) for w in tac_lin["value_weights"][:base_val_len]]
        instance._disguise_val_weights = [float(w) for w in tac_lin["value_weights"][base_val_len:]]
        instance._value_updates = tac_lin["value_updates"]
        for b in BRANCH_NAMES:
            b_len = len(BRANCH_CTX_FEATURES[b])
            cw = tac_lin["branch_ctx_weights"][b]
            instance._branch_ctx_weights[b] = [float(w) for w in cw[:b_len]]
            instance._disguise_ctx_weights[b] = [float(w) for w in cw[b_len:]]
        instance._adv_weights = [float(w) for w in tac_lin["adv_weights"][:base_adv_len]]
        instance._disguise_adv_weights = [float(w) for w in tac_lin["adv_weights"][base_adv_len:]]
        instance._adv_stat_n = list(tac_lin["adv_stat_n"][:base_adv_len])
        instance._disguise_adv_stat_n = list(tac_lin["adv_stat_n"][base_adv_len:])
        instance._adv_stat_sum = [float(s) for s in tac_lin["adv_stat_sum"][:base_adv_len]]
        instance._disguise_adv_stat_sum = [float(s) for s in tac_lin["adv_stat_sum"][base_adv_len:]]
        instance._adv_stat_sq = [float(s) for s in tac_lin["adv_stat_sq"][:base_adv_len]]
        instance._disguise_adv_stat_sq = [float(s) for s in tac_lin["adv_stat_sq"][base_adv_len:]]
        instance._branch_updates = dict(tac_lin["branch_updates"])
        instance.completed_matches = payload["completed_matches"]
        return instance


class GuardedWaitV9Policy(DisguiseAwareTDV9Policy):
    """Compatibility alias: v9 already enforces routine-wait prevention structurally."""
