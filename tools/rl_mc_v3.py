"""Public-only abstracted & factorized Monte Carlo policy (v3).

Solves the 0% state reuse of v1/v2 on unseen species, movesets, and IVs without
modifying v1/v2 checkpoints or leaking any private opponent information:

- 6->3 Selection: Lightweight linear Monte Carlo scorer over 10 public matchup
  features computed strictly from own_six, opponent_public_six (species +
  known_moves), and static public GameMaster type/move rules. Untrained weights
  start at 0.0 (no hand-tuned bias before training).
- 3v3 Tactics: Species-agnostic abstracted public state keys paired with
  canonical semantic tactical actions (charge_best/charge_alt, switch_best/
  switch_alt, fast, wait, shield_yes, shield_no) deterministically mapped back
  to legal raw actions.

Never accesses private_replay, hidden opponent selections, hidden IVs, or
unrevealed opponent moves.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import random

from pvpoke_rl_mc_train import LearningError, MAX_STATES, public_state

VERSION = "rl-public-mc-abstracted-v3"
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GAMEMASTER = ROOT / "tests" / "fixtures" / "strategy_gamemaster.json"

SUPER_EFFECTIVE = 1.6
RESISTED = 0.625
DOUBLE_RESISTED = 0.390625

# Exact defensive type traits matching vendor/pvpoke/src/js/battle/DamageCalculator.js
TYPE_TRAITS = {
    "normal": {"weak": frozenset({"fighting"}), "resist": frozenset(), "immune": frozenset({"ghost"})},
    "fighting": {"weak": frozenset({"flying", "psychic", "fairy"}), "resist": frozenset({"rock", "bug", "dark"}), "immune": frozenset()},
    "flying": {"weak": frozenset({"rock", "electric", "ice"}), "resist": frozenset({"fighting", "bug", "grass"}), "immune": frozenset({"ground"})},
    "poison": {"weak": frozenset({"ground", "psychic"}), "resist": frozenset({"fighting", "poison", "bug", "fairy", "grass"}), "immune": frozenset()},
    "ground": {"weak": frozenset({"water", "grass", "ice"}), "resist": frozenset({"poison", "rock"}), "immune": frozenset({"electric"})},
    "rock": {"weak": frozenset({"fighting", "ground", "steel", "water", "grass"}), "resist": frozenset({"normal", "flying", "poison", "fire"}), "immune": frozenset()},
    "bug": {"weak": frozenset({"flying", "rock", "fire"}), "resist": frozenset({"fighting", "ground", "grass"}), "immune": frozenset()},
    "ghost": {"weak": frozenset({"ghost", "dark"}), "resist": frozenset({"poison", "bug"}), "immune": frozenset({"normal", "fighting"})},
    "steel": {"weak": frozenset({"fighting", "ground", "fire"}), "resist": frozenset({"normal", "flying", "rock", "bug", "steel", "grass", "psychic", "ice", "dragon", "fairy"}), "immune": frozenset({"poison"})},
    "fire": {"weak": frozenset({"ground", "rock", "water"}), "resist": frozenset({"bug", "steel", "fire", "grass", "ice", "fairy"}), "immune": frozenset()},
    "water": {"weak": frozenset({"grass", "electric"}), "resist": frozenset({"steel", "fire", "water", "ice"}), "immune": frozenset()},
    "grass": {"weak": frozenset({"flying", "poison", "bug", "fire", "ice"}), "resist": frozenset({"ground", "water", "grass", "electric"}), "immune": frozenset()},
    "electric": {"weak": frozenset({"ground"}), "resist": frozenset({"flying", "steel", "electric"}), "immune": frozenset()},
    "psychic": {"weak": frozenset({"bug", "ghost", "dark"}), "resist": frozenset({"fighting", "psychic"}), "immune": frozenset()},
    "ice": {"weak": frozenset({"fighting", "fire", "steel", "rock"}), "resist": frozenset({"ice"}), "immune": frozenset()},
    "dragon": {"weak": frozenset({"dragon", "ice", "fairy"}), "resist": frozenset({"fire", "water", "grass", "electric"}), "immune": frozenset()},
    "dark": {"weak": frozenset({"fighting", "fairy", "bug"}), "resist": frozenset({"ghost", "dark"}), "immune": frozenset({"psychic"})},
    "fairy": {"weak": frozenset({"poison", "steel"}), "resist": frozenset({"fighting", "bug", "dark"}), "immune": frozenset({"dragon"})},
}

CANONICAL_TACTIC_ACTIONS = frozenset((
    "wait", "fast", "charge_best", "charge_alt",
    "switch_best", "switch_alt", "shield_yes", "shield_no",
))
CANONICAL_PRIORITY = (
    "shield_yes", "charge_best", "charge_alt", "fast",
    "switch_best", "switch_alt", "shield_no", "wait",
)
SELECTION_FEATURES = (
    "bias",
    "lead_offense",
    "lead_defense",
    "lead_safe_frac",
    "trio_coverage",
    "trio_best_answer",
    "trio_shared_weakness",
    "trio_type_diversity",
    "lead_fast_dpt",
    "lead_charge_speed",
    "trio_avg_dpt",
)
WEIGHT_BOUND = 3.0
DEFAULT_SELECTION_ALPHA = 0.12
DEFAULT_SELECTION_L2 = 0.005

_ORACLE_CACHE = {}


def type_effectiveness(move_type, target_types):
    mtype = str(move_type).lower()
    mult = 1.0
    for raw in target_types:
        dtype = str(raw).lower()
        if dtype == "none" or dtype not in TYPE_TRAITS:
            continue
        traits = TYPE_TRAITS[dtype]
        if mtype in traits["weak"]:
            mult *= SUPER_EFFECTIVE
        elif mtype in traits["resist"]:
            mult *= RESISTED
        elif mtype in traits["immune"]:
            mult *= DOUBLE_RESISTED
    return mult


def _eff_to_signed(mult):
    # Map effectiveness multiplier to [-1, 1] via log_1.6.
    if mult <= 0:
        return -1.0
    score = math.log(mult) / math.log(SUPER_EFFECTIVE)
    return max(-1.0, min(1.0, score / 2.0))


def _eff_tier(mult):
    if mult >= 1.5:
        return 2
    if mult <= 0.7:
        return 0
    return 1


class PublicMatchupOracle:
    """Read-only public GameMaster lookup (types and static move metadata only)."""

    def __init__(self, gamemaster_path=DEFAULT_GAMEMASTER):
        path = Path(gamemaster_path).resolve()
        data = json.loads(path.read_text(encoding="utf-8"))
        self.species_types = {}
        for poke in data.get("pokemon", []):
            sid = poke.get("speciesId")
            if isinstance(sid, str):
                types = tuple(
                    t.lower() for t in poke.get("types", [])
                    if isinstance(t, str) and t.lower() != "none"
                )
                self.species_types[sid] = types
        self.moves = {}
        for move in data.get("moves", []):
            mid = move.get("moveId")
            if isinstance(mid, str):
                turns = int(move.get("turns") or max(1, round((move.get("cooldown") or 500) / 500)))
                self.moves[mid] = {
                    "type": str(move.get("type", "normal")).lower(),
                    "power": float(move.get("power") or 0.0),
                    "energy": float(move.get("energy") or 0.0),
                    "energy_gain": float(move.get("energyGain") or 0.0),
                    "turns": max(1, turns),
                }

    def types_of(self, species_id):
        return self.species_types.get(species_id, ())

    def move_info(self, move_id):
        return self.moves.get(move_id, {
            "type": "normal", "power": 1.0, "energy": 50.0,
            "energy_gain": 3.0, "turns": 2,
        })

    def move_effectiveness(self, move_id, target_species):
        m = self.move_info(move_id)
        return type_effectiveness(m["type"], self.types_of(target_species))

    def move_dpe_eff(self, attacker_species, move_id, target_species):
        m = self.move_info(move_id)
        atk_types = self.types_of(attacker_species)
        stab = 1.2 if m["type"] in atk_types else 1.0
        eff = type_effectiveness(m["type"], self.types_of(target_species))
        energy = max(1.0, m["energy"])
        return (max(1.0, m["power"]) * stab * eff) / energy

    def member_offense_mult(self, species_id, fast_id, charged_ids, target_species):
        atk_types = self.types_of(species_id)
        best = 0.0
        for mid in (fast_id, *charged_ids):
            m = self.move_info(mid)
            eff = type_effectiveness(m["type"], self.types_of(target_species))
            stab = 1.15 if m["type"] in atk_types else 1.0
            val = eff * stab
            if val > best:
                best = val
        return best if best > 0 else 1.0

    def opponent_public_threat_mult(self, enemy_species, seen_moves, own_species):
        """Conservative threat using ONLY opponent's public STAB types + seen moves."""
        own_types = self.types_of(own_species)
        worst = 1.0
        candidate_types = list(self.types_of(enemy_species))
        for mid in seen_moves:
            candidate_types.append(self.move_info(mid)["type"])
        if not candidate_types:
            return 1.0
        worst = max(type_effectiveness(t, own_types) for t in candidate_types)
        return worst

    def fast_dpt(self, species_id, fast_id):
        m = self.move_info(fast_id)
        stab = 1.2 if m["type"] in self.types_of(species_id) else 1.0
        return (m["power"] * stab) / max(1, m["turns"])

    def charge_speed(self, fast_id, charged_ids):
        fm = self.move_info(fast_id)
        ept = fm["energy_gain"] / max(1, fm["turns"])
        min_energy = min((max(1.0, self.move_info(c)["energy"]) for c in charged_ids), default=50.0)
        return min(1.0, (ept / min_energy) * 8.0)


def get_public_oracle(gamemaster_path=DEFAULT_GAMEMASTER):
    key = str(Path(gamemaster_path).resolve())
    oracle = _ORACLE_CACHE.get(key)
    if oracle is None:
        oracle = PublicMatchupOracle(key)
        _ORACLE_CACHE[key] = oracle
    return oracle


def parse_selection_action(action_id):
    trio_part, lead_part = action_id.split("|", 1)
    trio = tuple(int(x) for x in trio_part.split(","))
    lead = int(lead_part)
    return trio, lead


def selection_features_for(view, action_id, oracle):
    """Compute 10 public matchup features for candidate 6->3 selection action."""
    own_six = view["own_six"]
    opp_pub = view["opponent_public_six"]
    trio, lead = parse_selection_action(action_id)
    lead_row = own_six[lead]
    trio_rows = [own_six[i] for i in trio]

    lead_off_scores = []
    lead_def_scores = []
    lead_safe_count = 0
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
        if l_thr < 1.5:
            lead_safe_count += 1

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
    unique_types = set()
    dpts = []
    for m in trio_rows:
        unique_types.update(oracle.types_of(m["species"]))
        dpts.append(min(1.0, oracle.fast_dpt(m["species"], m["fast"]) / 5.0))
    lead_dpt = min(1.0, oracle.fast_dpt(lead_row["species"], lead_row["fast"]) / 5.0)
    lead_spd = oracle.charge_speed(lead_row["fast"], (lead_row["charged1"], lead_row["charged2"]))

    return (
        1.0,
        sum(lead_off_scores) / n_opp,
        sum(lead_def_scores) / n_opp,
        2.0 * (lead_safe_count / n_opp) - 1.0,
        2.0 * (trio_cov_count / n_opp) - 1.0,
        sum(trio_best_answers) / n_opp,
        -(worst_shared_weak / 3.0),
        (len(unique_types) - 3.0) / 3.0,
        2.0 * lead_dpt - 1.0,
        2.0 * lead_spd - 1.0,
        2.0 * (sum(dpts) / 3.0) - 1.0,
    )


def abstract_tactical_view(view, oracle):
    """Build species-agnostic public tactical key + canonical<->raw action maps."""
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

    own_shields = own["shields"]
    enemy_shields = enemy["shields"]
    if view["phase"] == "shield":
        shield_code = (own_shields, int(enemy_shields > 0))
    else:
        shield_code = (int(own_shields > 0), int(enemy_shields > 0))

    # Map raw legal actions to deterministic canonical semantic actions.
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
            "tactics_v3", view["ruleset_id"], "replace",
            switch_best_tier, enemy_hp_band, int(own_shields > 0),
            disguise_tag, list(canonical_legal),
        ]
    elif view["phase"] == "shield":
        data = [
            "tactics_v3", view["ruleset_id"], "shield",
            _eff_tier(enemy_thr_mult), own_hp_band, enemy_hp_band,
            list(shield_code), disguise_tag, list(canonical_legal),
        ]
    else:
        data = [
            "tactics_v3", view["ruleset_id"], "turn",
            _eff_tier(own_off_mult), _eff_tier(enemy_thr_mult),
            own_hp_band, enemy_hp_band, list(shield_code),
            switch_best_tier, disguise_tag, list(canonical_legal),
        ]

    wire = json.dumps(data, sort_keys=True, allow_nan=False,
                      ensure_ascii=True, separators=(",", ":")).encode()
    key = hashlib.sha256(VERSION.encode() + b":" + wire).hexdigest()
    return key, canonical_legal, raw_to_canon, canon_to_raw


class AbstractedMonteCarloPolicy:
    """v3 public-only learner: linear 6->3 selection + abstracted canonical 3v3 tactics."""

    MODEL_VERSION = VERSION

    def __init__(self, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER,
                 alpha=DEFAULT_SELECTION_ALPHA, l2=DEFAULT_SELECTION_L2):
        if type(seed) is not int:
            raise ValueError("Policy seed must be an integer")
        self._rng = random.Random(seed)
        self._gamemaster_path = str(Path(gamemaster_path).resolve())
        self._oracle = get_public_oracle(self._gamemaster_path)
        self._alpha = float(alpha)
        self._l2 = float(l2)
        self._selection_weights = [0.0] * len(SELECTION_FEATURES)
        self._selection_updates = 0
        self._values = {"selection": {}, "tactics": {}}
        self.completed_matches = 0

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
            if self._rng.random() < epsilon or self._selection_updates == 0:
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
        table = self._values["tactics"].get(key, {})
        if self._rng.random() < epsilon:
            canon_action = self._rng.choice(canonical_legal)
        else:
            # Pessimistic Bayesian shrinkage toward -1.0 (prior_weight=2.0):
            # prevents unseen actions from beating visited actions after an
            # early loss, while staying asymptotically unbiased as n grows.
            estimates = {
                a: self.pessimistic_q(*table[a]) if a in table else -1.0
                for a in canonical_legal
            }
            best = max(estimates.values())
            ties = [a for a in canonical_legal if estimates[a] == best]
            canon_action = min(ties, key=lambda a: CANONICAL_PRIORITY.index(a))
        raw_action = canon_to_raw[canon_action]
        return raw_action, ("tactics", key, canon_action)

    @staticmethod
    def pessimistic_q(count, mean, *, prior_weight=2.0):
        return (count * mean - prior_weight) / (count + prior_weight)

    def audit_decision(self, view, raw_action):
        """Read-only coverage/value audit matching the exact internal v3 representation."""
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
            raise LearningError("Invalid v3 selection training record")
        _, sel_key, sel_action, sel_feat = sel_record
        if (type(sel_key) is not str or len(sel_key) != 64 or
                type(sel_action) is not str or
                type(sel_feat) is not tuple or len(sel_feat) != len(SELECTION_FEATURES) or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in sel_feat)):
            raise LearningError("Invalid v3 selection features")

        tactic_items = []
        for item in decisions[1:]:
            if type(item) is not tuple or len(item) != 3:
                raise LearningError("Invalid tactical training decision")
            kind, key, action = item
            if (kind != "tactics" or type(key) is not str or len(key) != 64 or
                    any(c not in "0123456789abcdef" for c in key) or
                    action not in CANONICAL_TACTIC_ACTIONS):
                raise LearningError("Invalid v3 tactical decision")
            tactic_items.append((kind, key, action))

        unique_tactics = tuple(dict.fromkeys(tactic_items))
        fresh_keys = {key for _, key, _ in unique_tactics if key not in self._values["tactics"]}
        if len(self._values["tactics"]) + len(fresh_keys) > MAX_STATES:
            raise LearningError("Training state budget exhausted")

        # Update linear selection model (bounded SGD; exempt bias intercept from L2 decay).
        pred = self._score_selection_features(sel_feat)
        err = float(selection_reward) - pred
        new_weights = []
        for idx, (w, x) in enumerate(zip(self._selection_weights, sel_feat)):
            decay = 0.0 if idx == 0 else self._l2 * w
            updated = w + self._alpha * err * float(x) - decay
            updated = max(-WEIGHT_BOUND, min(WEIGHT_BOUND, updated))
            if not math.isfinite(updated):
                raise LearningError("Non-finite selection weight")
            new_weights.append(updated)
        self._selection_weights = new_weights
        self._selection_updates += 1

        # First-visit Monte Carlo update on canonical abstracted tactical states.
        states = self._values["tactics"]
        for _, key, action in unique_tactics:
            if key not in states:
                states[key] = {}
            count, mean = states[key].get(action, (0, 0.0))
            states[key][action] = (count + 1, mean + (reward - mean) / (count + 1))

        self.completed_matches += 1

    def snapshot(self):
        return {
            "schema": self.MODEL_VERSION,
            "completed_matches": self.completed_matches,
            "selection_linear": {
                "features": list(SELECTION_FEATURES),
                "weights": [round(w, 8) for w in self._selection_weights],
                "updates": self._selection_updates,
            },
            "values": self._values,
        }

    @classmethod
    def restore(cls, payload, *, seed=0, gamemaster_path=DEFAULT_GAMEMASTER):
        expected_top = {"schema", "completed_matches", "selection_linear", "values"}
        if (type(payload) is not dict or set(payload) != expected_top or
                payload["schema"] != cls.MODEL_VERSION or
                type(payload["completed_matches"]) is not int or
                payload["completed_matches"] < 0):
            raise LearningError("Invalid v3 learning checkpoint")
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
            raise LearningError("Invalid v3 selection linear weights")
        tables = payload["values"]
        if type(tables) is not dict or set(tables) != {"selection", "tactics"}:
            raise LearningError("Invalid v3 checkpoint tables")
        if type(tables["selection"]) is not dict or len(tables["selection"]) != 0:
            raise LearningError("Unexpected v3 tabular selection table")
        tactics = tables["tactics"]
        if type(tactics) is not dict or len(tactics) > MAX_STATES:
            raise LearningError("Invalid v3 tactical state budget")

        instance = cls(seed=seed, gamemaster_path=gamemaster_path)
        instance._selection_weights = [float(w) for w in sel_lin["weights"]]
        instance._selection_updates = sel_lin["updates"]
        for key, rows in tactics.items():
            if (type(key) is not str or len(key) != 64 or
                    any(c not in "0123456789abcdef" for c in key) or
                    type(rows) is not dict or len(rows) > len(CANONICAL_TACTIC_ACTIONS)):
                raise LearningError("Invalid v3 tactical checkpoint state")
            restored = {}
            for action, pair in rows.items():
                if (action not in CANONICAL_TACTIC_ACTIONS or
                        type(pair) not in (list, tuple) or len(pair) != 2 or
                        type(pair[0]) is not int or pair[0] < 1 or
                        type(pair[1]) not in (float, int) or
                        not math.isfinite(pair[1]) or not -1 <= pair[1] <= 1):
                    raise LearningError("Invalid v3 tactical checkpoint return")
                restored[action] = (pair[0], float(pair[1]))
            instance._values["tactics"][key] = restored
        instance.completed_matches = payload["completed_matches"]
        return instance


class GuardedWaitV3Policy(AbstractedMonteCarloPolicy):
    """Evaluation-only wait-guard overlay for a restored, unchanged v3 checkpoint."""

    def choose(self, view, *, epsilon=0.0):
        kind, _, _ = public_state(view)
        if kind != "tactics" or type(epsilon) not in (int, float) or epsilon != 0:
            return super().choose(view, epsilon=epsilon)

        # Preserve RNG stream parity with base v3.
        self._rng.random()
        key, canonical_legal, _, canon_to_raw = abstract_tactical_view(view, self._oracle)
        table = self._values["tactics"].get(key, {})
        has_attack = any(
            a == "fast" or a.startswith("charge_") for a in canonical_legal
        )
        wait_count, wait_mean = table.get("wait", (0, 0.0))
        candidates = (
            tuple(a for a in canonical_legal if a != "wait")
            if ("wait" in canonical_legal and has_attack and
                (wait_count < 2 or wait_mean <= 0.0))
            else canonical_legal
        )
        estimates = {
            a: self.pessimistic_q(*table[a]) if a in table else -1.0
            for a in candidates
        }
        best = max(estimates.values())
        ties = [a for a in candidates if estimates[a] == best]
        canon_action = min(ties, key=lambda a: CANONICAL_PRIORITY.index(a))
        return canon_to_raw[canon_action], ("tactics", key, canon_action)
