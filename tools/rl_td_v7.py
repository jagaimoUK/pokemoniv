"""Public-only Contextual Dueling Residual Advantage TD(lambda) policy (v7).

Replaces v6's sparse per-state tactical tables with a heuristic-anchored,
confounder-subtracted residual advantage learner gated by feature-level
empirical lower confidence bounds (LCB):

1. Untrained behavior (weights == 0) is strictly identical to the canonical
   priority heuristic baseline (CANONICAL_PRIORITY[0] at every step).
2. Routine {wait, fast} turns never receive residual overrides or tactical
   updates, eliminating voluntary fast-available wait loops structurally.
3. Baseline Context Subtraction (Dueling / Robinson Residual):
   At the 4 strategic branches (shield, replace, charge, turn-switch), a linear
   state value baseline V_psi(s) and branch-specific baseline context model
   W_b(s) are trained on baseline-action steps ONLY, estimating E[G^lambda | s, a_base]
   on the same context features without majority-action gradient leakage.
4. Non-baseline trajectories regress A_theta(s, a) = G^lambda - Q_base(s) and
   track per-feature empirical sample counts and variance (SE). At inference,
   deviation from the heuristic baseline occurs ONLY when the LCB-penalized
   residual advantage clears the margin, preventing noise-driven regressions.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import random

from pvpoke_rl_mc_train import LearningError, public_state
from tools.rl_mc_v3 import (
    CANONICAL_PRIORITY,
    CANONICAL_TACTIC_ACTIONS,
    DEFAULT_GAMEMASTER,
    WEIGHT_BOUND,
    _eff_to_signed,
    get_public_oracle,
)
from tools.rl_td_v4 import (
    DEFAULT_GAMMA,
    DEFAULT_LAMBDA,
    DEFAULT_SHAPING_BETA,
    DEFAULT_TRAIN_SELECTION_EPS,
    public_battle_potential,
)
from tools.rl_td_v5 import (
    DEFAULT_V5_SELECTION_ALPHA,
    DEFAULT_V5_SELECTION_L2,
    V5_SELECTION_FEATURES,
    abstract_tactical_view_v5,
    v5_selection_features_for,
)

VERSION = "rl-public-residual-td-v7"
TACTIC_WEIGHT_BOUND = 4.0
DEFAULT_DEVIATION_MARGIN = 0.04
DEFAULT_LCB_Z = 1.0
DEFAULT_MIN_BRANCH_UPDATES = 8
DEFAULT_MIN_FEAT_SAMPLES = 5
DEFAULT_VALUE_ALPHA = 0.08
DEFAULT_VALUE_L2 = 0.01
DEFAULT_CTX_ALPHA = 0.10
DEFAULT_CTX_L2 = 0.02
DEFAULT_ADV_ALPHA = 0.14
DEFAULT_ADV_L2 = 0.03

VALUE_FEATURES = (
    "bias",
    "phi",
    "active_hp_diff",
    "matchup_score",
    "shield_diff",
    "own_energy",
    "bench_best_score",
    "alive_diff",
)

BRANCH_NAMES = ("shield", "replace", "charge", "switch")

BRANCH_CTX_FEATURES = {
    "shield": (
        "ctx_sh_bias",
        "ctx_sh_own_low_hp",
        "ctx_sh_own_mid_hp",
        "ctx_sh_resisted_threat",
        "ctx_sh_super_threat",
        "ctx_sh_low_energy",
        "ctx_sh_last_shield",
        "ctx_sh_enemy_low_hp",
    ),
    "replace": (
        "ctx_rep_bias",
        "ctx_rep_rank_close",
        "ctx_rep_alt_energy_adv",
        "ctx_rep_alt_hp_adv",
        "ctx_rep_enemy_low_hp",
    ),
    "charge": (
        "ctx_chg_bias",
        "ctx_chg_enemy_low",
        "ctx_chg_enemy_mid_low",
        "ctx_chg_own_healthy_shield",
        "ctx_chg_enemy_has_shield",
        "ctx_chg_alt_cheaper",
        "ctx_chg_bad_matchup_keep",
    ),
    "switch": (
        "ctx_sw_bias",
        "ctx_sw_bad_matchup",
        "ctx_sw_severe_threat",
        "ctx_sw_own_low_hp_energy",
        "ctx_sw_best_gain",
    ),
}

ADV_FEATURES = (
    # Branch: shield (shield_no vs shield_yes baseline)
    "sh_bias",
    "sh_own_low_hp",
    "sh_own_mid_hp",
    "sh_resisted_threat",
    "sh_super_threat",
    "sh_low_energy",
    "sh_last_shield",
    "sh_enemy_low_hp",
    # Branch: replace (switch_alt vs switch_best baseline)
    "rep_bias",
    "rep_rank_close",
    "rep_alt_energy_adv",
    "rep_alt_hp_adv",
    "rep_enemy_low_hp",
    # Branch: charge -> fast (fast vs charge_best baseline)
    "chg_fast_bias",
    "chg_fast_enemy_low",
    "chg_fast_enemy_mid_low",
    "chg_fast_own_healthy_shield",
    # Branch: charge -> charge_alt (charge_alt vs charge_best baseline)
    "chg_alt_bias",
    "chg_alt_enemy_has_shield",
    "chg_alt_cheaper",
    "chg_alt_enemy_low",
    # Branch: charge -> switch_* (hold energy & swap vs charge_best baseline)
    "chg_sw_bias",
    "chg_sw_bad_matchup_keep",
    # Branch: switch (turn without charge legal: switch_* vs fast baseline)
    "sw_bias",
    "sw_bad_matchup",
    "sw_severe_threat",
    "sw_own_low_hp_energy",
    "sw_cand_gain",
    "sw_is_alt",
)
_ADV_INDEX = {name: idx for idx, name in enumerate(ADV_FEATURES)}


def _softmax_probs(logits):
    if not logits:
        return []
    m = max(logits)
    exps = [math.exp(max(-20.0, min(20.0, x - m))) for x in logits]
    total = sum(exps)
    if total <= 0.0 or not math.isfinite(total):
        return [1.0 / len(logits)] * len(logits)
    return [e / total for e in exps]


def _extract_tactical_context_v7(view, oracle):
    """Extract strictly public battle context, canonical mappings, and branch."""
    _, canonical_legal, raw_to_canon, canon_to_raw = abstract_tactical_view_v5(view, oracle)
    ordered = sorted(canonical_legal, key=CANONICAL_PRIORITY.index)
    baseline = ordered[0]
    phase = view["phase"]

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

    own_hp_frac = active["hp"] / max(1, active["max_hp"])
    enemy_hp_frac = enemy_entry["hp_bucket_5pct"] / 20.0
    own_energy = float(active["energy_points"])
    own_shields = int(own["shields"])
    enemy_shields = int(enemy["shields"])

    charged_ids = [m["move_id"] for m in active["charged_moves"]]
    own_off_mult = oracle.member_offense_mult(
        active["species"], active["fast_move"], charged_ids, enemy_species,
    )
    enemy_thr_mult = oracle.opponent_public_threat_mult(
        enemy_species, enemy_entry["seen_moves"], active["species"],
    )
    cur_matchup = (_eff_to_signed(own_off_mult) - _eff_to_signed(enemy_thr_mult)) / 2.0

    charge_meta = {}
    for cname in ("charge_best", "charge_alt"):
        raw_act = canon_to_raw.get(cname)
        if raw_act is not None:
            idx = int(raw_act.split("_", 1)[1])
            cm = active["charged_moves"][idx]
            charge_meta[cname] = {
                "cost": float(cm["energy_cost"]),
                "dpe": oracle.move_dpe_eff(active["species"], cm["move_id"], enemy_species),
            }

    switch_meta = {}
    for sname in ("switch_best", "switch_alt"):
        raw_act = canon_to_raw.get(sname)
        if raw_act is not None:
            idx = int(raw_act.split("_", 1)[1])
            cand = team[idx]
            cand_charged = [m["move_id"] for m in cand["charged_moves"]]
            c_off = oracle.member_offense_mult(
                cand["species"], cand["fast_move"], cand_charged, enemy_species,
            )
            c_thr = oracle.opponent_public_threat_mult(
                enemy_species, enemy_entry["seen_moves"], cand["species"],
            )
            c_hp = cand["hp"] / max(1, cand["max_hp"])
            c_matchup = (_eff_to_signed(c_off) - _eff_to_signed(c_thr)) / 2.0
            c_rank = (_eff_to_signed(c_off) - _eff_to_signed(c_thr)) + 0.25 * c_hp
            switch_meta[sname] = {
                "hp_frac": c_hp,
                "energy": float(cand["energy_points"]),
                "matchup": c_matchup,
                "rank": c_rank,
            }

    bench_scores = []
    for idx, cand in enumerate(team):
        if idx == slot or cand["hp"] <= 0:
            continue
        cand_charged = [m["move_id"] for m in cand["charged_moves"]]
        c_off = oracle.member_offense_mult(
            cand["species"], cand["fast_move"], cand_charged, enemy_species,
        )
        c_thr = oracle.opponent_public_threat_mult(
            enemy_species, enemy_entry["seen_moves"], cand["species"],
        )
        c_hp = cand["hp"] / max(1, cand["max_hp"])
        c_matchup = (_eff_to_signed(c_off) - _eff_to_signed(c_thr)) / 2.0
        bench_scores.append(c_matchup + 0.20 * c_hp)
    best_bench_score = max(bench_scores) if bench_scores else cur_matchup

    own_alive = sum(1 for m in team if m["hp"] > 0)
    opp_fainted = sum(1 for m in enemy["revealed"] if m["fainted"])
    opp_alive = max(0, 3 - opp_fainted)

    phi = public_battle_potential(view)
    value_feat = (
        1.0,
        phi,
        own_hp_frac - enemy_hp_frac,
        cur_matchup,
        (own_shields - enemy_shields) / 2.0,
        own_energy / 100.0,
        max(-1.0, min(1.0, best_bench_score)),
        (own_alive - opp_alive) / 3.0,
    )

    legal_set = set(canonical_legal)
    if phase == "shield" and {"shield_yes", "shield_no"} <= legal_set:
        branch = "shield"
        candidates = ("shield_yes", "shield_no")
    elif phase == "replace" and "switch_best" in legal_set and "switch_alt" in legal_set:
        branch = "replace"
        candidates = ("switch_best", "switch_alt")
    elif phase == "turn" and ("charge_best" in legal_set or "charge_alt" in legal_set):
        non_wait = tuple(a for a in ordered if a != "wait")
        if len(non_wait) >= 2:
            branch = "charge"
            candidates = non_wait
        else:
            branch = "routine"
            candidates = (baseline,)
    elif phase == "turn" and "fast" in legal_set and (
        "switch_best" in legal_set or "switch_alt" in legal_set
    ):
        branch = "switch"
        candidates = tuple(a for a in ordered if a != "wait")
    else:
        branch = "routine"
        candidates = (baseline,)

    ctx = {
        "phase": phase,
        "branch": branch,
        "baseline": baseline,
        "candidates": candidates,
        "canonical_legal": canonical_legal,
        "raw_to_canon": raw_to_canon,
        "canon_to_raw": canon_to_raw,
        "phi": phi,
        "value_feat": value_feat,
        "own_hp_frac": own_hp_frac,
        "enemy_hp_frac": enemy_hp_frac,
        "own_energy": own_energy,
        "own_shields": own_shields,
        "enemy_shields": enemy_shields,
        "own_off_mult": own_off_mult,
        "enemy_thr_mult": enemy_thr_mult,
        "cur_matchup": cur_matchup,
        "charge_meta": charge_meta,
        "switch_meta": switch_meta,
    }
    ctx["branch_ctx_feat"] = _branch_ctx_features_for(ctx)
    return ctx


def _branch_ctx_features_for(ctx):
    """Context features used strictly to estimate baseline expected return E[G | s, a_base]."""
    branch = ctx["branch"]
    if branch == "routine":
        return ()
    own_hp = ctx["own_hp_frac"]
    enemy_hp = ctx["enemy_hp_frac"]
    own_en = ctx["own_energy"]
    enemy_shields = ctx["enemy_shields"]
    own_shields = ctx["own_shields"]
    cur_m = ctx["cur_matchup"]

    if branch == "shield":
        return (
            1.0,
            1.0 if own_hp < 0.30 else 0.0,
            1.0 if 0.30 <= own_hp < 0.65 else 0.0,
            1.0 if ctx["enemy_thr_mult"] <= 0.75 else 0.0,
            1.0 if ctx["enemy_thr_mult"] >= 1.50 else 0.0,
            1.0 if own_en < 35.0 else 0.0,
            1.0 if own_shields == 1 else 0.0,
            1.0 if enemy_hp <= 0.25 else 0.0,
        )
    if branch == "replace":
        best_m = ctx["switch_meta"].get("switch_best", {})
        alt_m = ctx["switch_meta"].get("switch_alt", {})
        rank_diff = best_m.get("rank", 0.0) - alt_m.get("rank", 0.0)
        en_adv = (alt_m.get("energy", 0.0) - best_m.get("energy", 0.0)) / 50.0
        hp_adv = alt_m.get("hp_frac", 0.0) - best_m.get("hp_frac", 0.0)
        return (
            1.0,
            1.0 if rank_diff < 0.35 else 0.0,
            max(-1.0, min(1.0, en_adv)),
            max(-1.0, min(1.0, hp_adv)),
            1.0 if enemy_hp <= 0.30 else 0.0,
        )
    if branch == "charge":
        best_c = ctx["charge_meta"].get("charge_best", {})
        alt_c = ctx["charge_meta"].get("charge_alt", {})
        cheaper = (best_c.get("cost", 50.0) - alt_c.get("cost", 50.0)) / 40.0 if alt_c else 0.0
        best_sw = ctx["switch_meta"].get("switch_best", {})
        sw_gain = best_sw.get("matchup", cur_m) - cur_m if best_sw else 0.0
        return (
            1.0,
            1.0 if enemy_hp <= 0.20 else 0.0,
            1.0 if enemy_hp <= 0.35 else 0.0,
            1.0 if (own_hp >= 0.55 and enemy_shields > 0 and own_en < 80.0) else 0.0,
            1.0 if enemy_shields > 0 else 0.0,
            max(-1.0, min(1.0, cheaper)),
            1.0 if (cur_m <= -0.25 and sw_gain >= 0.35) else 0.0,
        )
    if branch == "switch":
        best_sw = ctx["switch_meta"].get("switch_best", {})
        best_gain = best_sw.get("matchup", cur_m) - cur_m if best_sw else 0.0
        return (
            1.0,
            1.0 if (cur_m <= -0.20 and best_gain >= 0.30) else 0.0,
            1.0 if (ctx["enemy_thr_mult"] >= 1.50 and best_gain >= 0.20) else 0.0,
            1.0 if (own_hp < 0.28 and own_en >= 30.0 and best_sw.get("hp_frac", 0.0) >= 0.40) else 0.0,
            max(-1.0, min(1.0, best_gain)),
        )
    return ()


def _adv_features_for(ctx, canon_action):
    """Return residual advantage feature tuple (all zeros for heuristic baseline)."""
    vec = [0.0] * len(ADV_FEATURES)
    branch = ctx["branch"]
    if branch == "routine" or canon_action == ctx["baseline"]:
        return tuple(vec)

    def _set(name, val):
        vec[_ADV_INDEX[name]] = float(val)

    own_hp = ctx["own_hp_frac"]
    enemy_hp = ctx["enemy_hp_frac"]
    own_en = ctx["own_energy"]
    enemy_shields = ctx["enemy_shields"]
    own_shields = ctx["own_shields"]
    cur_m = ctx["cur_matchup"]

    if branch == "shield" and canon_action == "shield_no":
        _set("sh_bias", 1.0)
        _set("sh_own_low_hp", 1.0 if own_hp < 0.30 else 0.0)
        _set("sh_own_mid_hp", 1.0 if 0.30 <= own_hp < 0.65 else 0.0)
        _set("sh_resisted_threat", 1.0 if ctx["enemy_thr_mult"] <= 0.75 else 0.0)
        _set("sh_super_threat", 1.0 if ctx["enemy_thr_mult"] >= 1.50 else 0.0)
        _set("sh_low_energy", 1.0 if own_en < 35.0 else 0.0)
        _set("sh_last_shield", 1.0 if own_shields == 1 else 0.0)
        _set("sh_enemy_low_hp", 1.0 if enemy_hp <= 0.25 else 0.0)
    elif branch == "replace" and canon_action == "switch_alt":
        best_m = ctx["switch_meta"].get("switch_best", {})
        alt_m = ctx["switch_meta"].get("switch_alt", {})
        rank_diff = best_m.get("rank", 0.0) - alt_m.get("rank", 0.0)
        en_adv = (alt_m.get("energy", 0.0) - best_m.get("energy", 0.0)) / 50.0
        hp_adv = alt_m.get("hp_frac", 0.0) - best_m.get("hp_frac", 0.0)
        _set("rep_bias", 1.0)
        _set("rep_rank_close", 1.0 if rank_diff < 0.35 else 0.0)
        _set("rep_alt_energy_adv", max(-1.0, min(1.0, en_adv)))
        _set("rep_alt_hp_adv", max(-1.0, min(1.0, hp_adv)))
        _set("rep_enemy_low_hp", 1.0 if enemy_hp <= 0.30 else 0.0)
    elif branch == "charge":
        if canon_action == "fast":
            _set("chg_fast_bias", 1.0)
            _set("chg_fast_enemy_low", 1.0 if enemy_hp <= 0.20 else 0.0)
            _set("chg_fast_enemy_mid_low", 1.0 if enemy_hp <= 0.35 else 0.0)
            _set(
                "chg_fast_own_healthy_shield",
                1.0 if (own_hp >= 0.55 and enemy_shields > 0 and own_en < 80.0) else 0.0,
            )
        elif canon_action == "charge_alt":
            best_c = ctx["charge_meta"].get("charge_best", {})
            alt_c = ctx["charge_meta"].get("charge_alt", {})
            cheaper = (best_c.get("cost", 50.0) - alt_c.get("cost", 50.0)) / 40.0
            _set("chg_alt_bias", 1.0)
            _set("chg_alt_enemy_has_shield", 1.0 if enemy_shields > 0 else 0.0)
            _set("chg_alt_cheaper", max(-1.0, min(1.0, cheaper)))
            _set("chg_alt_enemy_low", 1.0 if enemy_hp <= 0.35 else 0.0)
        elif canon_action in ("switch_best", "switch_alt"):
            sw_m = ctx["switch_meta"].get(canon_action, {})
            cand_gain = sw_m.get("matchup", cur_m) - cur_m
            _set("chg_sw_bias", 1.0)
            _set(
                "chg_sw_bad_matchup_keep",
                1.0 if (cur_m <= -0.25 and cand_gain >= 0.35) else 0.0,
            )
    elif branch == "switch" and canon_action in ("switch_best", "switch_alt"):
        sw_m = ctx["switch_meta"].get(canon_action, {})
        cand_gain = sw_m.get("matchup", cur_m) - cur_m
        _set("sw_bias", 1.0)
        _set("sw_bad_matchup", 1.0 if (cur_m <= -0.20 and cand_gain >= 0.30) else 0.0)
        _set(
            "sw_severe_threat",
            1.0 if (ctx["enemy_thr_mult"] >= 1.50 and cand_gain >= 0.20) else 0.0,
        )
        _set(
            "sw_own_low_hp_energy",
            1.0 if (own_hp < 0.28 and own_en >= 30.0 and sw_m.get("hp_frac", 0.0) >= 0.40) else 0.0,
        )
        _set("sw_cand_gain", max(-1.0, min(1.0, cand_gain)))
        _set("sw_is_alt", 1.0 if canon_action == "switch_alt" else 0.0)

    return tuple(vec)


def _prior_logit(branch, baseline, canon_action):
    """Training exploration prior keeping baseline dominant so episodes remain clean."""
    if canon_action == baseline:
        if branch == "switch":
            return 3.2
        if branch == "charge":
            return 1.3
        if branch == "shield":
            return 1.4
        if branch == "replace":
            return 1.0
        return 0.0
    if branch == "charge":
        if canon_action == "charge_alt":
            return 0.1
        if canon_action == "fast":
            return 0.0
        return -1.6
    if branch == "switch" and canon_action == "switch_alt":
        return -0.8
    return 0.0


class ResidualAdvantageTDV7Policy:
    """v7 public-only learner: contextual dueling residual TD(lambda) with LCB gate."""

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
        if type(seed) is not int:
            raise ValueError("Policy seed must be an integer")
        if not 0.0 < gamma <= 1.0 or not 0.0 <= td_lambda <= 1.0:
            raise ValueError("Invalid TD discount or lambda")
        if not 0.0 <= shaping_beta <= 1.0:
            raise ValueError("Invalid shaping beta")
        if (type(deviation_margin) not in (int, float) or
                not math.isfinite(deviation_margin) or deviation_margin < 0.0):
            raise ValueError("Invalid deviation margin")
        if type(lcb_z) not in (int, float) or not math.isfinite(lcb_z) or lcb_z < 0.0:
            raise ValueError("Invalid LCB z-score")
        if type(min_branch_updates) is not int or min_branch_updates < 0:
            raise ValueError("Invalid min_branch_updates")
        if type(min_feat_samples) is not int or min_feat_samples < 1:
            raise ValueError("Invalid min_feat_samples")

        self._rng = random.Random(seed)
        self._gamemaster_path = str(Path(gamemaster_path).resolve())
        self._oracle = get_public_oracle(self._gamemaster_path)
        self._gamma = float(gamma)
        self._lambda = float(td_lambda)
        self._shaping_beta = float(shaping_beta)
        self._deviation_margin = float(deviation_margin)
        self._lcb_z = float(lcb_z)
        self._min_branch_updates = min_branch_updates
        self._min_feat_samples = min_feat_samples
        self._value_alpha = float(value_alpha)
        self._value_l2 = float(value_l2)
        self._ctx_alpha = float(ctx_alpha)
        self._ctx_l2 = float(ctx_l2)
        self._adv_alpha = float(adv_alpha)
        self._adv_l2 = float(adv_l2)
        self._selection_alpha = float(selection_alpha)
        self._selection_l2 = float(selection_l2)
        self._selection_epsilon = selection_epsilon
        self._freeze_selection = bool(freeze_selection)

        self._selection_weights = [0.0] * len(V5_SELECTION_FEATURES)
        self._selection_updates = 0
        self._value_weights = [0.0] * len(VALUE_FEATURES)
        self._value_updates = 0
        self._branch_ctx_weights = {
            b: [0.0] * len(BRANCH_CTX_FEATURES[b]) for b in BRANCH_NAMES
        }
        self._adv_weights = [0.0] * len(ADV_FEATURES)
        self._adv_stat_n = [0] * len(ADV_FEATURES)
        self._adv_stat_sum = [0.0] * len(ADV_FEATURES)
        self._adv_stat_sq = [0.0] * len(ADV_FEATURES)
        self._branch_updates = {b: 0 for b in BRANCH_NAMES}
        self._values = {"selection": {}, "tactics": {}}
        self.completed_matches = 0

    def _effective_selection_epsilon(self, epsilon):
        if epsilon <= 0.0:
            return 0.0
        if epsilon >= 1.0:
            return 1.0
        if self._freeze_selection and self._selection_updates > 0:
            return 0.0
        if self._selection_epsilon is not None:
            return float(self._selection_epsilon)
        return max(float(epsilon), DEFAULT_TRAIN_SELECTION_EPS)

    def encode_state(self, view):
        kind, base_key, legal = public_state(view)
        if kind == "selection":
            return "selection", base_key, legal
        key, canonical_legal, _, _ = abstract_tactical_view_v5(view, self._oracle)
        return "tactics", key, canonical_legal

    def _score_selection_features(self, feat):
        return sum(w * x for w, x in zip(self._selection_weights, feat))

    def _predict_value(self, feat):
        return sum(w * x for w, x in zip(self._value_weights, feat))

    def _predict_branch_ctx(self, branch, ctx_feat):
        if branch not in self._branch_ctx_weights or not ctx_feat:
            return 0.0
        return sum(w * x for w, x in zip(self._branch_ctx_weights[branch], ctx_feat))

    def _predict_adv(self, feat):
        return sum(w * x for w, x in zip(self._adv_weights, feat))

    def _lcb_adv_score(self, feat):
        """Lower confidence bound on residual advantage using per-feature SE."""
        mean_adv = self._predict_adv(feat)
        var_sum = 0.0
        for idx, x in enumerate(feat):
            if abs(x) <= 1e-9:
                continue
            n = self._adv_stat_n[idx]
            if n < self._min_feat_samples:
                # Insufficient evidence for this feature -> strong uncertainty penalty.
                var_sum += (x * 1.0) ** 2
            else:
                mu = self._adv_stat_sum[idx] / n
                emp_var = max(0.02, (self._adv_stat_sq[idx] / n) - (mu * mu))
                se_sq = emp_var / n
                var_sum += (x * x) * se_sq
        unc = self._lcb_z * math.sqrt(var_sum)
        return mean_adv - unc

    def _greedy_branch_choice(self, ctx):
        baseline = ctx["baseline"]
        branch = ctx["branch"]
        if branch == "routine" or self._branch_updates.get(branch, 0) < self._min_branch_updates:
            return baseline
        best_act = baseline
        best_lcb = self._deviation_margin
        for cand in ctx["candidates"]:
            if cand == baseline:
                continue
            lcb_score = round(self._lcb_adv_score(_adv_features_for(ctx, cand)), 9)
            if lcb_score > best_lcb:
                best_lcb = lcb_score
                best_act = cand
        return best_act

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
            logits = [
                _prior_logit(branch, baseline, c) + max(-0.5, min(0.5, self._predict_adv(cand_feats[c])))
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

    def audit_decision(self, view, raw_action):
        """Read-only coverage, residual-value, and deviation audit."""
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

        ctx = _extract_tactical_context_v7(view, self._oracle)
        raw_to_canon = ctx["raw_to_canon"]
        if raw_action not in raw_to_canon:
            raise LearningError("Audited action is not legal")
        canon_action = raw_to_canon[raw_action]
        branch = ctx["branch"]
        has_model = self._value_updates > 0
        if has_model:
            q_base = self._predict_value(ctx["value_feat"]) + self._predict_branch_ctx(
                branch, ctx["branch_ctx_feat"],
            )
            q_est = q_base + (
                0.0 if canon_action == ctx["baseline"]
                else self._predict_adv(_adv_features_for(ctx, canon_action))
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
            raise LearningError("Invalid v7 selection training record")
        _, sel_key, sel_action, sel_feat = sel_record
        if (type(sel_key) is not str or len(sel_key) != 64 or
                type(sel_action) is not str or
                type(sel_feat) is not tuple or len(sel_feat) != len(V5_SELECTION_FEATURES) or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in sel_feat)):
            raise LearningError("Invalid v7 selection features")

        trajectory = []
        for item in decisions[1:]:
            if type(item) is not tuple or len(item) != 8:
                raise LearningError("Invalid v7 tactical training decision")
            kind, branch, canon_action, is_baseline, phi, val_feat, ctx_feat, adv_feat = item
            if (kind != "tactics" or
                    (branch != "routine" and branch not in BRANCH_NAMES) or
                    canon_action not in CANONICAL_TACTIC_ACTIONS or
                    type(is_baseline) is not bool or
                    type(phi) not in (int, float) or not math.isfinite(phi) or
                    not -1.0 <= phi <= 1.0 or
                    type(val_feat) is not tuple or len(val_feat) != len(VALUE_FEATURES) or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in val_feat)):
                raise LearningError("Invalid v7 tactical training decision")
            expected_ctx_len = 0 if branch == "routine" else len(BRANCH_CTX_FEATURES[branch])
            if (type(ctx_feat) is not tuple or len(ctx_feat) != expected_ctx_len or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in ctx_feat)):
                raise LearningError("Invalid v7 branch context features")
            expected_adv_len = 0 if branch == "routine" else len(ADV_FEATURES)
            if (type(adv_feat) is not tuple or len(adv_feat) != expected_adv_len or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in adv_feat)):
                raise LearningError("Invalid v7 residual advantage features")
            trajectory.append((branch, is_baseline, float(phi), val_feat, ctx_feat, adv_feat))

        # 1. Compact ridge-regularized linear selection update (skipped when frozen).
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
                    raise LearningError("Non-finite v7 selection weight")
                new_sel.append(updated)
            self._selection_weights = new_sel
            self._selection_updates += 1

        # 2. Compute PBRS + bootstrapped V_psi TD(lambda) targets.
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

            # Freeze baseline return predictions Q_base(s) BEFORE updates.
            q_base_old = [
                v_preds[t] + (
                    0.0 if trajectory[t][0] == "routine"
                    else self._predict_branch_ctx(trajectory[t][0], trajectory[t][4])
                )
                for t in range(n_steps)
            ]

            # 2a. Update state value baseline V_psi on ALL steps.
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
                    raise LearningError("Non-finite v7 value weight")
                new_v.append(updated)
            self._value_weights = new_v
            self._value_updates += 1

            # 2b. Update branch-specific baseline context W_b STRICTLY on baseline-action steps.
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
                        raise LearningError("Non-finite v7 context weight")
                    new_cw.append(updated)
                self._branch_ctx_weights[branch] = new_cw

            # 2c. Update residual advantage weights A_theta STRICTLY on non-baseline steps,
            # regressing observed empirical advantage (G_t - Q_base_old[t]) with L2 + SE tracking.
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

            # Record empirical episode-mean advantages per active feature for LCB gate.
            for idx, cnt in ep_feat_counts.items():
                ep_mu = ep_feat_adv_sums[idx] / cnt
                self._adv_stat_n[idx] += 1
                self._adv_stat_sum[idx] += ep_mu
                self._adv_stat_sq[idx] += ep_mu * ep_mu

            if total_dev_steps > 0:
                mean_branch_upd = sum(self._branch_updates.values()) / len(BRANCH_NAMES)
                lr_a = self._adv_alpha / (1.0 + 0.004 * mean_branch_upd)
                inv_d = 1.0 / total_dev_steps
                new_adv = []
                for idx, (w, g_sum) in enumerate(zip(self._adv_weights, adv_grad)):
                    if idx in ep_feat_counts or g_sum != 0.0:
                        updated = w + lr_a * (g_sum * inv_d - self._adv_l2 * w)
                    else:
                        updated = w
                    updated = max(-TACTIC_WEIGHT_BOUND, min(TACTIC_WEIGHT_BOUND, updated))
                    if not math.isfinite(updated):
                        raise LearningError("Non-finite v7 advantage weight")
                    new_adv.append(updated)
                self._adv_weights = new_adv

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
                "value_features": list(VALUE_FEATURES),
                "value_weights": [round(w, 8) for w in self._value_weights],
                "value_updates": self._value_updates,
                "branch_ctx_features": {b: list(BRANCH_CTX_FEATURES[b]) for b in BRANCH_NAMES},
                "branch_ctx_weights": {
                    b: [round(w, 8) for w in self._branch_ctx_weights[b]] for b in BRANCH_NAMES
                },
                "adv_features": list(ADV_FEATURES),
                "adv_weights": [round(w, 8) for w in self._adv_weights],
                "adv_stat_n": list(self._adv_stat_n),
                "adv_stat_sum": [round(s, 8) for s in self._adv_stat_sum],
                "adv_stat_sq": [round(s, 8) for s in self._adv_stat_sq],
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
            raise LearningError("Invalid v7 learning checkpoint")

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
            raise LearningError("Invalid v7 TD config")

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
            raise LearningError("Invalid v7 selection linear weights")

        tac_lin = payload["tactical_linear"]
        expected_tac = {
            "value_features", "value_weights", "value_updates",
            "branch_ctx_features", "branch_ctx_weights",
            "adv_features", "adv_weights", "adv_stat_n", "adv_stat_sum", "adv_stat_sq",
            "branch_updates",
        }
        if (type(tac_lin) is not dict or set(tac_lin) != expected_tac or
                tuple(tac_lin["value_features"]) != VALUE_FEATURES or
                tuple(tac_lin["adv_features"]) != ADV_FEATURES or
                type(tac_lin["value_updates"]) is not int or tac_lin["value_updates"] < 0 or
                type(tac_lin["value_weights"]) is not list or
                len(tac_lin["value_weights"]) != len(VALUE_FEATURES) or
                type(tac_lin["adv_weights"]) is not list or
                len(tac_lin["adv_weights"]) != len(ADV_FEATURES) or
                type(tac_lin["adv_stat_n"]) is not list or len(tac_lin["adv_stat_n"]) != len(ADV_FEATURES) or
                type(tac_lin["adv_stat_sum"]) is not list or len(tac_lin["adv_stat_sum"]) != len(ADV_FEATURES) or
                type(tac_lin["adv_stat_sq"]) is not list or len(tac_lin["adv_stat_sq"]) != len(ADV_FEATURES) or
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
            raise LearningError("Invalid v7 tactical linear weights")

        for b in BRANCH_NAMES:
            if (tuple(tac_lin["branch_ctx_features"][b]) != BRANCH_CTX_FEATURES[b] or
                    type(tac_lin["branch_ctx_weights"][b]) is not list or
                    len(tac_lin["branch_ctx_weights"][b]) != len(BRANCH_CTX_FEATURES[b]) or
                    any(type(w) not in (int, float) or not math.isfinite(w) or
                        not -TACTIC_WEIGHT_BOUND <= w <= TACTIC_WEIGHT_BOUND
                        for w in tac_lin["branch_ctx_weights"][b])):
                raise LearningError("Invalid v7 branch context weights")

        tables = payload["values"]
        if (type(tables) is not dict or set(tables) != {"selection", "tactics"} or
                type(tables["selection"]) is not dict or len(tables["selection"]) != 0 or
                type(tables["tactics"]) is not dict or len(tables["tactics"]) != 0):
            raise LearningError("Unexpected v7 tabular tables")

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
        instance._selection_weights = [float(w) for w in sel_lin["weights"]]
        instance._selection_updates = sel_lin["updates"]
        instance._value_weights = [float(w) for w in tac_lin["value_weights"]]
        instance._value_updates = tac_lin["value_updates"]
        instance._branch_ctx_weights = {
            b: [float(w) for w in tac_lin["branch_ctx_weights"][b]] for b in BRANCH_NAMES
        }
        instance._adv_weights = [float(w) for w in tac_lin["adv_weights"]]
        instance._adv_stat_n = list(tac_lin["adv_stat_n"])
        instance._adv_stat_sum = [float(s) for s in tac_lin["adv_stat_sum"]]
        instance._adv_stat_sq = [float(s) for s in tac_lin["adv_stat_sq"]]
        instance._branch_updates = dict(tac_lin["branch_updates"])
        instance.completed_matches = payload["completed_matches"]
        return instance


class GuardedWaitV7Policy(ResidualAdvantageTDV7Policy):
    """Compatibility alias: v7 already enforces routine-wait prevention structurally."""
