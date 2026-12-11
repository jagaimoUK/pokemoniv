"""Bounded, process-local web sessions for the native 6-to-3 practice battle."""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
import csv
from hashlib import sha256
import io
import json
import logging
import os
from pathlib import Path
import re
import secrets
from threading import Lock, Timer
from time import monotonic

from pvpoke_app_input import load_gl_import_rankings
import pvpoke_meta_presets as meta_presets
from pvpoke_party_backend import PartyBuilder
import pvpoke_party_core as core
from pvpoke_rl_step_client import NativeStepError
from pvpoke_rl_team_env import OUTCOME_REWARD, SCHEMA, QuickPracticeEnvironment, SixToThreeEnvironment
from pvpoke_rl_team_preview import FIELDS, six, prepared
from pvpoke_tactical_frontier import (
    FrontierUnavailable, PinnedTrialMaster, TacticalFrontier,
    generate_banked_charge_frontier, generate_shield_frontier,
)

PAGE_PATH = "/app/team-battle"
APP_PATH = "/app-api/team-battle/"
API_PATH = "/api/team-battle/"
OPERATIONS = ("start", "state", "step", "review", "scenario-review", "tactical-lesson", "tactical-points", "tactical-fork", "rematch", "close")
APP_ROUTES = frozenset(APP_PATH + operation for operation in OPERATIONS)
API_ROUTES = frozenset(API_PATH + operation for operation in OPERATIONS)
SCOPE_HEADER = "X-PvPoke-Battle-Scope"
MAX_REQUEST_BYTES = 16384
RULESET = "cp1500-lv50-v1"
CPU_MODES = ("manual", "random", "counter", "meta", "mirror")
MOVE_FIELDS = ("fast", "charged1", "charged2")
CPU_POOL_SIZE = 24
EVAL_META_SIZE = 24
EVAL_SHIELDS = ((2, 2), (1, 1), (0, 0))
SHIELD_WEIGHTS = {(2, 2): 0.50, (1, 1): 0.30, (0, 0): 0.20}
PREVIEW_SCHEMA = "rl-6v3-preview-v1"
SESSION_SCHEMA = "team-battle-v1"
DISGUISE_MODEL = "provisional-v1"
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{32}")
SCOPE = re.compile(r"[0-9a-f]{64}")

_ROLE_SCORES_PATH = Path(__file__).resolve().parent / "data" / "cp1500_role_scores_20261015.json"

_ALL_TYPES = (
    "normal", "fire", "water", "electric", "grass", "ice",
    "fighting", "poison", "ground", "flying", "psychic", "bug",
    "rock", "ghost", "dragon", "dark", "steel", "fairy",
)
_TYPE_SUPER = {
    "normal": (),
    "fire": ("grass", "ice", "bug", "steel"),
    "water": ("fire", "ground", "rock"),
    "electric": ("water", "flying"),
    "grass": ("water", "ground", "rock"),
    "ice": ("grass", "ground", "flying", "dragon"),
    "fighting": ("normal", "ice", "rock", "dark", "steel"),
    "poison": ("grass", "fairy"),
    "ground": ("fire", "electric", "poison", "rock", "steel"),
    "flying": ("grass", "fighting", "bug"),
    "psychic": ("fighting", "poison"),
    "bug": ("grass", "psychic", "dark"),
    "rock": ("fire", "ice", "flying", "bug"),
    "ghost": ("psychic", "ghost"),
    "dragon": ("dragon",),
    "dark": ("psychic", "ghost"),
    "steel": ("ice", "rock", "fairy"),
    "fairy": ("fighting", "dragon", "dark"),
}
_TYPE_RESIST = {
    "normal": ("rock", "steel"),
    "fire": ("fire", "water", "rock", "dragon"),
    "water": ("water", "grass", "dragon"),
    "electric": ("electric", "grass", "dragon"),
    "grass": ("fire", "grass", "poison", "flying", "bug", "dragon", "steel"),
    "ice": ("fire", "water", "ice", "steel"),
    "fighting": ("poison", "flying", "psychic", "bug", "fairy"),
    "poison": ("poison", "ground", "rock", "ghost"),
    "ground": ("grass", "bug"),
    "flying": ("electric", "rock", "steel"),
    "psychic": ("psychic", "steel"),
    "bug": ("fire", "fighting", "poison", "flying", "ghost", "steel", "fairy"),
    "rock": ("fighting", "ground", "steel"),
    "ghost": ("dark",),
    "dragon": ("steel",),
    "dark": ("fighting", "dark", "fairy"),
    "steel": ("fire", "water", "electric", "steel"),
    "fairy": ("fire", "poison", "steel"),
}
_TYPE_IMMUNE = {
    "normal": ("ghost",),
    "electric": ("ground",),
    "fighting": ("ghost",),
    "poison": ("steel",),
    "ground": ("flying",),
    "psychic": ("dark",),
    "ghost": ("normal",),
    "dragon": ("fairy",),
}


def enabled():
    return os.environ.get("PVP_TEAM_BATTLE_ENABLED") == "1"


class BattleRequestError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _type_multiplier(atk_type, def_types):
    mult = 1.0
    se = _TYPE_SUPER.get(atk_type, ())
    nve = _TYPE_RESIST.get(atk_type, ())
    imm = _TYPE_IMMUNE.get(atk_type, ())
    for def_type in def_types or ():
        t = str(def_type).lower()
        if t in imm:
            mult *= 0.390625
        elif t in se:
            mult *= 1.6
        elif t in nve:
            mult *= 0.625
    return mult


def shared_weakness_metrics(sids, species):
    """Measure shared defensive weaknesses and type diversity across a partial or full roster."""
    weak_counts = []
    double_weak_counts = []
    seen_types = set()
    for sid in sids:
        for t in (species.get(sid, {}).get("types") or ()):
            if t and t != "none":
                seen_types.add(str(t).lower())
    for atk_type in _ALL_TYPES:
        weak = 0
        double_weak = 0
        for sid in sids:
            mult = _type_multiplier(atk_type, species.get(sid, {}).get("types") or ())
            if mult > 1.05:
                weak += 1
                if mult > 2.0:
                    double_weak += 1
        weak_counts.append(weak)
        double_weak_counts.append(double_weak)
    max_shared_weak = max(weak_counts, default=0)
    excess_shared_weak = sum(max(0, c - 2) for c in weak_counts)
    double_weak_overlap = sum(max(0, c - 1) for c in double_weak_counts)
    return {
        "max_shared_weak": max_shared_weak,
        "excess_shared_weak": excess_shared_weak,
        "double_weak_overlap": double_weak_overlap,
        "unique_types": len(seen_types),
    }


@lru_cache(maxsize=1)
def load_role_scores():
    """Load bundled CP1500 role priors keyed by (dex, is_shadow)."""
    scores = {}
    try:
        data = json.loads(_ROLE_SCORES_PATH.read_text(encoding="utf-8"))
        cols = data.get("columns", [])
        idx = {name: i for i, name in enumerate(cols)}
        for row in data.get("rows", []):
            dex = row[idx["dex"]]
            name = str(row[idx["name"]])
            is_shadow = "シャドウ" in name or "shadow" in name.lower()
            entry = {
                "overall": float(row[idx["overall"]]) / 100.0,
                "leads": float(row[idx["leads"]]) / 100.0,
                "closers": float(row[idx["closers"]]) / 100.0,
                "switches": float(row[idx["switches"]]) / 100.0,
                "consistency": float(row[idx["consistency"]]) / 100.0,
            }
            key = (int(dex), is_shadow)
            prev = scores.get(key)
            if prev is None or entry["overall"] > prev["overall"]:
                scores[key] = entry
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return scores


def _is_legal_cpu_species(sid, raw):
    return (bool(raw)
            and "mega" not in (raw.get("tags") or ())
            and not sid.startswith("minior")
            and not (raw.get("formChange") and sid != "mimikyu"))


def _validate_level_overrides(rows):
    for row in rows:
        level = row.get("level_override")
        if level is None:
            continue
        if type(level) is str:
            level = float(level)
        if type(level) not in (int, float) or not 1 <= level <= 50 or level * 2 % 1 != 0:
            raise ValueError("Invalid saved level override")


def prepare_roster(rows, *, catalog, species, cpms, engine):
    """Convert Party Builder cards in their original slot order."""
    if type(rows) is not list or len(rows) != 6 or any(type(row) is not dict for row in rows):
        raise ValueError("Exactly six saved members are required")
    _validate_level_overrides(rows)
    normalized = PartyBuilder._normalize(rows, catalog, species, cpms, engine, "対戦パーティ")
    return six([prepared_card(row) for row in normalized], prepared, with_ids=True)


def prepare_free_roster(rows, *, catalog, species, cpms, engine, label="自由編成", size=6):
    """Validate and normalize a custom roster without mutating moves."""
    if type(rows) is not list or len(rows) != size or any(type(row) is not dict for row in rows):
        raise BattleRequestError(400, f"{size}体の編成を指定してください")
    allowed = {"species", *MOVE_FIELDS, "atk", "def", "hp", "level_override"}
    for row in rows:
        if not row.keys() <= allowed:
            raise BattleRequestError(400, "編成メンバーの項目が不正です")
        sid = str(row.get("species") or "").strip().lower()
        if sid.endswith("_shadow-shadow"):
            sid = sid.removesuffix("-shadow")
        raw = species.get(sid)
        if not sid or sid not in catalog or not _is_legal_cpu_species(sid, raw):
            raise BattleRequestError(422, f"{label}: この対戦ルールで使用できないポケモンです ({sid or '未選択'})")
    try:
        _validate_level_overrides(rows)
        normalized = PartyBuilder._normalize(rows, catalog, species, cpms, engine, label)
        cards = [prepared_card(row) for row in normalized]
        if size == 6:
            return six(cards, prepared, with_ids=True)
        result = [prepared(card) for card in cards]
        if any(len({row[key] for row in result}) != size
               for key in ("species", "combatant_id", "roster_clause_id")):
            raise ValueError("同じ種族（図鑑番号）は重複指定できません")
        return result
    except ValueError as error:
        raise BattleRequestError(422, str(error)) from error


def prepare_fixed_cpu(rows, *, catalog, species, cpms, engine):
    """Normalize 0..6 fixed CPU slots while strictly preserving specified forms and moves."""
    if type(rows) is not list or len(rows) > 6 or any(type(row) is not dict for row in rows):
        raise BattleRequestError(400, "CPU固定枠は0〜6体で指定してください")
    if not rows:
        return []
    allowed = {"species", *MOVE_FIELDS}
    filled = []
    for row in rows:
        if not row.keys() <= allowed:
            raise BattleRequestError(400, "CPU固定枠の項目が不正です")
        sid = str(row.get("species") or "").strip().lower()
        if sid.endswith("_shadow-shadow"):
            sid = sid.removesuffix("-shadow")
        raw = species.get(sid)
        if not sid or sid not in catalog or not _is_legal_cpu_species(sid, raw):
            raise BattleRequestError(422, f"CPU固定枠: このルールで使用できないポケモンです ({sid or '未選択'})")
        if all(row.get(k) for k in MOVE_FIELDS):
            entry = {"species": sid, **{k: str(row[k]).strip().upper() for k in MOVE_FIELDS}}
        else:
            default_row = PartyBuilder._default_member_row(sid, catalog)
            entry = {
                "species": sid,
                "fast": str(row.get("fast") or default_row["fast"]).strip().upper(),
                "charged1": str(row.get("charged1") or default_row["charged1"]).strip().upper(),
                "charged2": str(row.get("charged2") or default_row["charged2"]).strip().upper(),
            }
            if entry["charged1"] == entry["charged2"] and not row.get("charged2"):
                charged_pool = catalog[sid].get("chargedMoves") or []
                alt = next((m for m in charged_pool if m != entry["charged1"]), entry["charged2"])
                entry["charged2"] = alt
        filled.append(entry)
    try:
        normalized = PartyBuilder._normalize(filled, catalog, species, cpms, engine, "CPU固定枠")
    except ValueError as error:
        raise BattleRequestError(422, str(error)) from error
    result = [prepared(prepared_card(row)) for row in normalized]
    if len({row["roster_clause_id"] for row in result}) != len(result):
        raise BattleRequestError(422, "CPU固定枠に同じ種族（図鑑番号）が重複しています")
    return result


def prepared_card(row):
    return {key: row["id" if key == "combatant_id" else key] for key in FIELDS}


def cpu_mode(payload):
    """Validate battle setup payload and return cpu_mode."""
    mode = payload.get("cpu_mode", "manual")
    allowed = {"party_id", "own_members", "opponent_party_id", "opponent_members", "cpu_mode", "cpu_fixed"}
    if not payload.keys() <= allowed or mode not in CPU_MODES:
        raise BattleRequestError(400, "Invalid battle setup")
    has_party = "party_id" in payload
    has_own = "own_members" in payload
    if has_party == has_own:
        raise BattleRequestError(400, "Invalid battle setup")
    if has_party and (type(payload["party_id"]) is not str or not 1 <= len(payload["party_id"]) <= 64):
        raise BattleRequestError(400, "Invalid party ID")
    if has_own and (type(payload["own_members"]) is not list or len(payload["own_members"]) != 6):
        raise BattleRequestError(400, "Invalid own roster")
    has_opp_id = "opponent_party_id" in payload
    has_opp_members = "opponent_members" in payload
    has_fixed = "cpu_fixed" in payload
    if mode == "manual":
        if has_fixed or (has_opp_id and has_opp_members):
            raise BattleRequestError(400, "Invalid battle setup")
        if has_opp_id and (type(payload["opponent_party_id"]) is not str or not 1 <= len(payload["opponent_party_id"]) <= 64):
            raise BattleRequestError(400, "Invalid party ID")
        if has_opp_members and (type(payload["opponent_members"]) is not list or len(payload["opponent_members"]) != 6):
            raise BattleRequestError(400, "Invalid opponent roster")
        if not has_party and not has_opp_id and not has_opp_members:
            raise BattleRequestError(400, "Invalid battle setup")
    elif mode == "mirror":
        if has_opp_id or has_opp_members or has_fixed:
            raise BattleRequestError(400, "Invalid battle setup")
    else:
        if has_opp_id or has_opp_members:
            raise BattleRequestError(400, "Invalid battle setup")
        if has_fixed:
            fixed = payload["cpu_fixed"]
            if type(fixed) is not list or len(fixed) > 6 or any(type(r) is not dict for r in fixed):
                raise BattleRequestError(400, "Invalid CPU fixed slots")
    return mode


def saved_party(get_party, party_id):
    try:
        party = get_party(party_id)
    except ValueError as error:
        raise BattleRequestError(404, "Saved party not found") from error
    if party.get("ruleset") not in (None, "cp1500-lv50"):
        raise BattleRequestError(422, "Unsupported saved ruleset")
    return party


def public_cards(roster):
    return [{"species": row["species"], **{key: row[key] for key in MOVE_FIELDS}} for row in roster]


def ranked_cpu_pool(rankings, *, catalog, species, cpms, engine, excluded_clauses=frozenset(), limit=CPU_POOL_SIZE):
    pool, used = [], set(excluded_clauses)
    for sid in sorted(rankings, key=lambda sid: (-rankings[sid], sid)):
        entry, raw = catalog.get(sid), species.get(sid)
        if not entry or not _is_legal_cpu_species(sid, raw):
            continue
        moves = entry.get("default_moves")
        if not moves:
            continue
        try:
            normalized, = PartyBuilder._normalize(
                [{"species": sid, **moves}], catalog, species, cpms, engine, "CPU")
            row = prepared(prepared_card(normalized))
        except ValueError:
            continue
        clause = row["roster_clause_id"]
        if clause not in used:
            pool.append(row)
            used.add(clause)
        if len(pool) == limit:
            break
    if len(pool) + len(excluded_clauses) < 6:
        raise BattleRequestError(503, "Great League CPU roster data unavailable")
    return pool


def _load_meta_targets(rankings, pool, *, catalog, species, cpms, engine):
    """Build weighted Great League meta targets reusing bundled preset data when available."""
    meta_rows = []
    try:
        gl_preset = next((x for x in meta_presets.bundled()["items"] if x.get("id") == "pvpoke:great"), None)
    except Exception:
        gl_preset = None
    if gl_preset and gl_preset.get("csv"):
        raw_rows = []
        for fields in csv.reader(io.StringIO(gl_preset["csv"])):
            if len(fields) < 4:
                continue
            sid = fields[0].strip().lower()
            if sid.endswith("_shadow-shadow"):
                sid = sid.removesuffix("-shadow")
            entry, raw = catalog.get(sid), species.get(sid)
            if not entry or not _is_legal_cpu_species(sid, raw):
                continue
            fast, c1, c2 = fields[1].strip().upper(), fields[2].strip().upper(), fields[3].strip().upper()
            if fast in entry.get("fastMoves", ()) and c1 in entry.get("chargedMoves", ()) and c2 in entry.get("chargedMoves", ()) and c1 != c2:
                raw_rows.append({"species": sid, "fast": fast, "charged1": c1, "charged2": c2})
        if len(raw_rows) >= 6:
            normalized = PartyBuilder._normalize(raw_rows, catalog, species, cpms, engine, "メタ")
            dedup = {}
            for row in normalized:
                dedup.setdefault(row["id"], prepared(prepared_card(row)))
            sorted_rows = sorted(
                dedup.values(),
                key=lambda r: (-float(rankings.get(r["species"], 50.0)), r["species"], r["combatant_id"]),
            )[:EVAL_META_SIZE]
            meta_rows = sorted_rows
    if len(meta_rows) < 6:
        meta_rows = list(pool)
    meta_rows_for_weights = [
        {"id": row["combatant_id"], "species": row["species"], "meta_group_id": row["species"]}
        for row in meta_rows
    ]
    group_weights = {
        row["species"]: max(0.25, float(rankings.get(row["species"], 50.0)) / 100.0)
        for row in meta_rows
    }
    weights = core.weight_rows(meta_rows_for_weights, group_weights)
    return meta_rows, weights


def _matrix_from_callbacks(own_rows, opp_rows, *, simulate_matrix=None, rate_matchups=None,
                           shields_list=EVAL_SHIELDS):
    """Obtain a {(own_id, opp_id, shield): rating} dict via cached matrix or rate_matchups."""
    if simulate_matrix is not None:
        return simulate_matrix(own_rows, opp_rows, shields_list)
    matrix = {}
    if rate_matchups is None:
        return matrix
    for shield in shields_list:
        try:
            values = rate_matchups(own_rows, opp_rows, shields=shield)
        except TypeError:
            if shield != (1, 1):
                continue
            values = rate_matchups(own_rows, opp_rows)
        for a, own in enumerate(own_rows):
            for b, opp in enumerate(opp_rows):
                matrix[(own["combatant_id"], opp["combatant_id"], tuple(shield))] = values[a][b]
    return matrix


def _active_shields_in_matrix(roster_ids, target_ids, matrix):
    found = []
    for sh in EVAL_SHIELDS:
        if any(core.lookup(matrix, own, enemy, sh) is not None for own in roster_ids for enemy in target_ids):
            found.append(sh)
    if not found:
        for sh in core.ALL_SHIELDS:
            if any(core.lookup(matrix, own, enemy, sh) is not None for own in roster_ids for enemy in target_ids):
                found.append(sh)
                break
    return tuple(found) or (core.STANDARD,)


def _member_role_profiles(candidate_ids, target_ids, weights, matrix, id_to_row, species, role_scores):
    """Compute per-candidate lead/switch/closer/consistency profiles from matrix and priors."""
    profiles = {}
    for cid in candidate_ids:
        row = id_to_row[cid]
        sid = row["species"]
        raw_sp = species.get(sid, {})
        dex = int(raw_sp.get("dex") or 0)
        is_shadow = "shadow" in sid.split("_")
        prior = role_scores.get((dex, is_shadow)) or role_scores.get((dex, False)) or {}

        def _weighted_strength(sh):
            tot_w = 0.0
            acc = 0.0
            for tid in target_ids:
                val = core.lookup(matrix, cid, tid, sh)
                if val is not None:
                    w = weights.get(tid, 0.0)
                    tot_w += w
                    acc += w * core.strength(val)
            return (acc / tot_w) if tot_w > 0 else 0.0

        s22 = _weighted_strength((2, 2))
        s11 = _weighted_strength((1, 1))
        s00 = _weighted_strength((0, 0))
        fallback = s11 or s22 or s00
        lead = 0.7 * (s22 or fallback) + 0.3 * prior.get("leads", fallback)
        switch = 0.7 * (s11 or fallback) + 0.3 * prior.get("switches", fallback)
        closer = 0.7 * (s00 or fallback) + 0.3 * prior.get("closers", fallback)
        consistency = prior.get("consistency", 0.75)
        profiles[cid] = {
            "lead": lead,
            "switch": switch,
            "closer": closer,
            "consistency": consistency,
        }
    return profiles


def evaluate_cpu_team(roster_ids, *, meta_ids, weights, matrix, id_to_row, species,
                      role_profiles, active_shields=None, focus_ids=(), focus_weights=None):
    """Evaluate a complete 6-member team across coverage, synergy, redundancy, weaknesses, roles, and 3-pick flexibility."""
    shields = active_shields or _active_shields_in_matrix(roster_ids, meta_ids, matrix)
    raw_sw = {sh: SHIELD_WEIGHTS.get(sh, 1.0 / len(shields)) for sh in shields}
    sw_total = sum(raw_sw.values()) or 1.0
    norm_sw = {sh: raw_sw[sh] / sw_total for sh in shields}
    primary_sh = (1, 1) if (1, 1) in shields else shields[0]

    w_d0 = w_sev0 = w_d1 = w_cov = 0.0
    for sh in shields:
        sw = norm_sw[sh]
        ts = core.team_summary(roster_ids, meta_ids, matrix, weights, sh)
        w_d0 += sw * ts["d0"]
        w_sev0 += sw * ts["severity0"]
        w_d1 += sw * ts["d1"]
        w_cov += sw * ts["coverage"]

    focus_d0 = focus_sev0 = focus_d1 = focus_cov = 0.0
    if focus_ids and focus_weights:
        for sh in shields:
            sw = norm_sw[sh]
            fts = core.team_summary(roster_ids, focus_ids, matrix, focus_weights, sh)
            focus_d0 += sw * fts["d0"]
            focus_sev0 += sw * fts["severity0"]
            focus_d1 += sw * fts["d1"]
            focus_cov += sw * fts["coverage"]

    # Mutual complementarity across all pairs using core.pair_summary.
    pair_eval_ids = focus_ids if (focus_ids and len(meta_ids) < 6) else meta_ids
    pair_eval_weights = focus_weights if (focus_ids and len(meta_ids) < 6) else weights
    balances = []
    member_best_balance = {cid: 0.0 for cid in roster_ids}
    for i, a in enumerate(roster_ids):
        for b in roster_ids[i + 1:]:
            ps = core.pair_summary(a, b, pair_eval_ids, matrix, pair_eval_weights, primary_sh)
            bal = ps["balance"]
            balances.append(bal)
            if bal > member_best_balance[a]:
                member_best_balance[a] = bal
            if bal > member_best_balance[b]:
                member_best_balance[b] = bal
    mean_balance = sum(balances) / len(balances) if balances else 0.0
    min_member_balance = min(member_best_balance.values(), default=0.0)

    # Shared defensive weakness & type diversity.
    weak_info = shared_weakness_metrics([id_to_row[cid]["species"] for cid in roster_ids], species)

    # Off-meta / severe blowout resilience: fraction of targets where team's best rating < 350.
    blowout_w = 0.0
    for tid in meta_ids:
        vals = [core.lookup(matrix, cid, tid, primary_sh) for cid in roster_ids]
        known = [v for v in vals if v is not None]
        if known and max(known) < 350:
            blowout_w += weights.get(tid, 0.0)

    # Role balance across lead / safe-switch / closer.
    leads = sorted((role_profiles[cid]["lead"] for cid in roster_ids), reverse=True)
    switches = sorted((role_profiles[cid]["switch"] for cid in roster_ids), reverse=True)
    closers = sorted((role_profiles[cid]["closer"] for cid in roster_ids), reverse=True)
    avg_consistency = sum(role_profiles[cid]["consistency"] for cid in roster_ids) / len(roster_ids)
    role_score = (
        0.35 * (sum(leads[:2]) / 2.0)
        + 0.35 * (sum(switches[:2]) / 2.0)
        + 0.30 * (sum(closers[:2]) / 2.0)
    )

    # 3-pokemon selection flexibility across legal triples.
    top_targets = sorted(meta_ids, key=lambda tid: -weights.get(tid, 0.0))[:12]
    if focus_ids:
        top_targets = list(dict.fromkeys([*focus_ids, *top_targets]))[:12]
    top_w_raw = {tid: (focus_weights.get(tid, 0.0) * 0.65 + weights.get(tid, 0.0) * 0.35)
                 if (focus_ids and focus_weights) else weights.get(tid, 0.0)
                 for tid in top_targets}
    top_w_sum = sum(top_w_raw.values()) or 1.0
    top_weights = {tid: v / top_w_sum for tid, v in top_w_raw.items()}

    triple_scores = []
    for trio in core.legal_triples(roster_ids):
        ts = core.team_summary(trio, top_targets, matrix, top_weights, primary_sh)
        triple_scores.append((ts["d0"], ts["severity0"], -ts["coverage"]))
    triple_scores.sort()
    top5 = triple_scores[:5]
    flex_d0 = sum(x[0] for x in top5) / len(top5) if top5 else 1.0
    flex_cov = sum(-x[2] for x in top5) / len(top5) if top5 else 0.0

    # Composite minimization loss (lower is stronger / better complemented).
    loss = (
        w_d0 * 1.40
        + w_sev0 * 0.90
        + w_d1 * 0.35
        - w_cov * 0.70
        + (focus_d0 * 1.70 + focus_sev0 * 1.00 + focus_d1 * 0.45 - focus_cov * 0.90)
        + weak_info["excess_shared_weak"] * 0.14
        + weak_info["double_weak_overlap"] * 0.08
        - 0.012 * weak_info["unique_types"]
        + blowout_w * 0.25
        - mean_balance * 0.45
        - min_member_balance * 0.25
        + flex_d0 * 0.45
        - flex_cov * 0.30
        - role_score * 0.20
        - avg_consistency * 0.08
    )
    metrics = {
        "loss": round(loss, 6),
        "d0": round(w_d0, 6),
        "d1": round(w_d1, 6),
        "coverage": round(w_cov, 6),
        "focus_d0": round(focus_d0, 6),
        "focus_coverage": round(focus_cov, 6),
        "mean_balance": round(mean_balance, 6),
        "max_shared_weak": weak_info["max_shared_weak"],
        "excess_shared_weak": weak_info["excess_shared_weak"],
        "flex_d0": round(flex_d0, 6),
        "flex_cov": round(flex_cov, 6),
        "role_score": round(role_score, 6),
    }
    return loss, metrics


def _build_complementary_teams(mode, pool, fixed_rows, meta_rows, weights, matrix, *,
                               species, rng, focus_rows=()):
    """Use core.beam_search and multi-factor team evaluation to produce completed rosters."""
    id_to_row = {row["combatant_id"]: row for row in [*fixed_rows, *pool]}
    candidate_ids = list(id_to_row.keys())
    fixed_ids = [row["combatant_id"] for row in fixed_rows]
    clause = {cid: row["roster_clause_id"] for cid, row in id_to_row.items()}
    meta_ids = [row["combatant_id"] for row in meta_rows]
    focus_ids = [row["combatant_id"] for row in focus_rows]
    focus_weights = {cid: 1.0 / len(focus_ids) for cid in focus_ids} if focus_ids else None
    active_shields = _active_shields_in_matrix(candidate_ids, meta_ids, matrix)
    raw_sw = {sh: SHIELD_WEIGHTS.get(sh, 1.0 / len(active_shields)) for sh in active_shields}
    sw_total = sum(raw_sw.values()) or 1.0
    norm_sw = {sh: raw_sw[sh] / sw_total for sh in active_shields}

    role_scores = load_role_scores()
    role_profiles = _member_role_profiles(
        candidate_ids, meta_ids, weights, matrix, id_to_row, species, role_scores)

    # Precompute per-candidate type weakness vectors and memoize partial ranks for fast mobile start.
    weak_vecs = {}
    double_weak_vecs = {}
    cand_types = {}
    for cid in candidate_ids:
        types = species.get(id_to_row[cid]["species"], {}).get("types") or ()
        cand_types[cid] = frozenset(str(t).lower() for t in types if t and t != "none")
        mults = [_type_multiplier(atk_type, types) for atk_type in _ALL_TYPES]
        weak_vecs[cid] = tuple(1 if m > 1.05 else 0 for m in mults)
        double_weak_vecs[cid] = tuple(1 if m > 2.0 else 0 for m in mults)

    # Precompute per-candidate per-shield target rating/strength tuples for exact team_summary math.
    target_weights = [weights.get(tid, 0.0) for tid in meta_ids]
    shield_tables = []
    for sh in active_shields:
        sw = norm_sw[sh]
        rows_by_cid = {}
        for cid in candidate_ids:
            vals = [core.lookup(matrix, cid, tid, sh) for tid in meta_ids]
            rows_by_cid[cid] = [(v, core.strength(v)) for v in vals]
        shield_tables.append((sw, rows_by_cid))

    focus_tables = []
    if focus_ids and focus_weights:
        f_weights = [focus_weights.get(tid, 0.0) for tid in focus_ids]
        for sh in active_shields:
            sw = norm_sw[sh]
            rows_by_cid = {}
            for cid in candidate_ids:
                vals = [core.lookup(matrix, cid, tid, sh) for tid in focus_ids]
                rows_by_cid[cid] = [(v, core.strength(v)) for v in vals]
            focus_tables.append((sw, rows_by_cid))

    def _fast_summary_metrics(partial_ids, tables, t_weights):
        w_d0 = w_sev0 = w_d1 = w_cov = 0.0
        for sw, rows_by_cid in tables:
            d0 = d1 = sev0 = cov = 0.0
            cand_rows = [rows_by_cid[cid] for cid in partial_ids]
            for j, w in enumerate(t_weights):
                winners = 0
                best_r = -1
                best_s = 0.0
                missing = False
                for r_list in cand_rows:
                    val, st = r_list[j]
                    if val is None:
                        missing = True
                        break
                    if val > 500:
                        winners += 1
                    if val > best_r:
                        best_r = val
                    if st > best_s:
                        best_s = st
                if missing:
                    continue
                cov += w * best_s
                if winners == 0:
                    d0 += w
                    if best_r < 500:
                        sev0 += w * ((500 - best_r) / 500.0)
                elif winners == 1:
                    d1 += w
            w_d0 += sw * d0
            w_sev0 += sw * sev0
            w_d1 += sw * d1
            w_cov += sw * cov
        return w_d0, w_sev0, w_d1, w_cov

    partial_cache = {}

    def _partial_rank(partial_ids):
        key = tuple(sorted(partial_ids))
        cached = partial_cache.get(key)
        if cached is not None:
            return cached
        w_d0, w_sev0, w_d1, w_cov = _fast_summary_metrics(key, shield_tables, target_weights)
        f_loss = 0.0
        if focus_tables:
            f_d0, f_sev0, f_d1, f_cov = _fast_summary_metrics(key, focus_tables, f_weights)
            f_loss = f_d0 * 1.70 + f_sev0 * 1.00 + f_d1 * 0.45 - f_cov * 0.90

        excess_shared = 0
        double_overlap = 0
        for idx in range(len(_ALL_TYPES)):
            wc = sum(weak_vecs[cid][idx] for cid in key)
            if wc > 2:
                excess_shared += wc - 2
            dc = sum(double_weak_vecs[cid][idx] for cid in key)
            if dc > 1:
                double_overlap += dc - 1
        unique_types = len(set().union(*(cand_types[cid] for cid in key))) if key else 0
        role_bonus = (
            max((role_profiles[cid]["lead"] for cid in key), default=0.0)
            + max((role_profiles[cid]["switch"] for cid in key), default=0.0)
            + max((role_profiles[cid]["closer"] for cid in key), default=0.0)
        ) / 3.0
        score = (
            w_d0 * 1.40 + w_sev0 * 0.90 + w_d1 * 0.35 - w_cov * 0.70
            + f_loss
            + excess_shared * 0.14
            + double_overlap * 0.08
            - 0.012 * unique_types
            - 0.10 * role_bonus
        )
        res = (round(score, 6),)
        partial_cache[key] = res
        return res

    if len(fixed_ids) == 6:
        loss, metrics = evaluate_cpu_team(
            fixed_ids, meta_ids=meta_ids, weights=weights, matrix=matrix,
            id_to_row=id_to_row, species=species, role_profiles=role_profiles,
            active_shields=active_shields, focus_ids=focus_ids, focus_weights=focus_weights)
        notice = None
        if metrics["d0"] > 0.25 or metrics["excess_shared_weak"] > 0:
            notice = "固定枠の制約により一部の環境メタや共通弱点を補完しきれていません（指定枠を保持して対戦します）。"
        return [fixed_ids], metrics, notice

    discovered = {}

    def _collect(search_locks, width, expansion, max_finalists):
        built = core.beam_search(
            candidate_ids, meta_ids, matrix, weights,
            locks=search_locks, width=width, expansion=expansion,
            clause=clause, rank_fn=_partial_rank, max_finalists=max_finalists,
        )
        for item in built["finalists"]:
            key = frozenset(item["roster"])
            if key not in discovered:
                discovered[key] = list(item["roster"])

    _collect(fixed_ids, width=10, expansion=14, max_finalists=6)

    fixed_clauses = {clause[cid] for cid in fixed_ids}
    anchor_candidates = [cid for cid in candidate_ids if cid not in fixed_ids and clause[cid] not in fixed_clauses]
    if mode == "random" and anchor_candidates:
        sample_anchors = list(anchor_candidates)
        rng.shuffle(sample_anchors)
        chosen_anchors = []
        seen_anchor_types = set()
        for cid in sample_anchors:
            primary_type = tuple(species.get(id_to_row[cid]["species"], {}).get("types") or ())[:1]
            if primary_type not in seen_anchor_types or len(chosen_anchors) < 5:
                chosen_anchors.append(cid)
                seen_anchor_types.add(primary_type)
            if len(chosen_anchors) >= 5:
                break
        for anchor in chosen_anchors:
            try:
                _collect([*fixed_ids, anchor], width=4, expansion=10, max_finalists=3)
            except ValueError:
                continue
    elif anchor_candidates:
        # Explore diverse top anchors to avoid greedy local optima in meta/counter modes.
        chosen_anchors = []
        seen_types = set()
        for cid in anchor_candidates:
            ptype = tuple(species.get(id_to_row[cid]["species"], {}).get("types") or ())[:1]
            if ptype not in seen_types:
                chosen_anchors.append(cid)
                seen_types.add(ptype)
            if len(chosen_anchors) >= 2:
                break
        for anchor in chosen_anchors:
            try:
                _collect([*fixed_ids, anchor], width=5, expansion=10, max_finalists=3)
            except ValueError:
                continue

    scored = []
    for roster_ids in discovered.values():
        loss, metrics = evaluate_cpu_team(
            roster_ids, meta_ids=meta_ids, weights=weights, matrix=matrix,
            id_to_row=id_to_row, species=species, role_profiles=role_profiles,
            active_shields=active_shields, focus_ids=focus_ids, focus_weights=focus_weights)
        scored.append((loss, tuple(sorted(roster_ids)), roster_ids, metrics))
    scored.sort(key=lambda item: (item[0], item[1]))

    best_loss, _, best_roster, best_metrics = scored[0]
    notice = None
    if fixed_ids and (best_metrics["d0"] > 0.25 or best_metrics["excess_shared_weak"] > 0):
        notice = "固定枠の制約により一部の環境メタや共通弱点を補完しきれていません（実現可能な範囲の最善を編成しました）。"

    if mode != "random":
        return [best_roster], best_metrics, notice

    # Random mode draws from multiple diverse, quality-validated completed rosters.
    best_d0 = best_metrics["d0"]
    best_weak = best_metrics["max_shared_weak"]
    qualified = [
        item for item in scored
        if item[0] <= best_loss + 0.14
        and item[3]["d0"] <= best_d0 + 0.08
        and item[3]["max_shared_weak"] <= max(2, best_weak)
    ]
    if len(qualified) < 3:
        qualified = scored[:min(6, len(scored))]

    diverse = [qualified[0]]
    for item in qualified[1:]:
        cand_set = set(item[2])
        if all(len(cand_set - set(prev[2])) >= 2 for prev in diverse):
            diverse.append(item)
        if len(diverse) >= 6:
            break
    if len(diverse) < min(4, len(qualified)):
        for item in qualified:
            if item not in diverse:
                diverse.append(item)
            if len(diverse) >= min(6, len(qualified)):
                break

    chosen = rng.choice(diverse)
    return [chosen[2]], chosen[3], notice


def generate_cpu_roster(mode, player_public_six, manual_six, *, rng, rate_matchups=None,
                        simulate_matrix=None, game_data, fixed_cpu_inputs=()):
    """Build the CPU roster and optional evaluation artifacts solely from public cards and game data."""
    if mode == "manual":
        return manual_six, None, None
    if mode == "mirror":
        return prepare_roster(player_public_six, **game_data), None, None

    fixed_rows = prepare_fixed_cpu(fixed_cpu_inputs or [], **game_data)
    fixed_clauses = {row["roster_clause_id"] for row in fixed_rows}
    rankings, _ = load_gl_import_rankings()
    pool = ranked_cpu_pool(rankings, **game_data, excluded_clauses=fixed_clauses)
    all_candidates = [*fixed_rows, *pool]
    id_to_row = {row["combatant_id"]: row for row in all_candidates}

    meta_rows, weights = _load_meta_targets(rankings, all_candidates, **game_data)
    # Default-IV replicas of the player's public cards (never private IVs or private picks).
    public_opponents = prepare_roster(player_public_six, **game_data) if mode == "counter" else []
    eval_targets_by_id = {row["combatant_id"]: row for row in meta_rows}
    for row in public_opponents:
        eval_targets_by_id.setdefault(row["combatant_id"], row)
    eval_targets = list(eval_targets_by_id.values())

    matrix = _matrix_from_callbacks(
        all_candidates, eval_targets,
        simulate_matrix=simulate_matrix, rate_matchups=rate_matchups,
        shields_list=EVAL_SHIELDS,
    )

    rosters, _metrics, notice = _build_complementary_teams(
        mode, pool, fixed_rows, meta_rows, weights, matrix,
        species=game_data["species"], rng=rng, focus_rows=public_opponents,
    )
    selected_ids = list(rosters[0])
    rng.shuffle(selected_ids)
    cpu_six = [id_to_row[cid] for cid in selected_ids]

    # Pre-compute public 6v6 scores against player's public cards for choose_cpu_three.
    opp_replicas = public_opponents or prepare_roster(player_public_six, **game_data)
    scores_or_context = {
        "mode": mode,
        "cpu_six": cpu_six,
        "opp_replicas": opp_replicas,
        "matrix": matrix,
        "simulate_matrix": simulate_matrix,
        "rate_matchups": rate_matchups,
    }
    return cpu_six, scores_or_context, notice


def choose_cpu_three(scores, rng):
    """Select CPU's 3-member battle team and lead using only public information."""
    if scores is None:
        return rng.sample(range(6), 3)
    if isinstance(scores, list):
        # Legacy list-of-lists scores compatibility.
        def coverage(trio):
            covered = [max(column) for column in zip(*(scores[i] for i in trio))]
            total = sum(sum(scores[i]) for i in trio)
            return (total,) if len(covered) == 1 else (min(covered), sum(covered), total)

        options = sorted(combinations(range(6), 3), key=coverage, reverse=True)
        trio = rng.choice(options[:4])
        lead = rng.choice(sorted(trio, key=lambda i: sum(scores[i]), reverse=True)[:2])
        bench = [i for i in trio if i != lead]
        rng.shuffle(bench)
        return [lead, *bench]

    cpu_six = scores["cpu_six"]
    opp_replicas = scores["opp_replicas"]
    cpu_ids = [row["combatant_id"] for row in cpu_six]
    opp_ids = [row["combatant_id"] for row in opp_replicas]
    id_to_slot = {cid: idx for idx, cid in enumerate(cpu_ids)}
    cpu_clause = {row["combatant_id"]: row["roster_clause_id"] for row in cpu_six}
    opp_clause = {row["combatant_id"]: row["roster_clause_id"] for row in opp_replicas}

    existing_matrix = scores.get("matrix", {})
    missing_shields = tuple(
        sh for sh in core.ALL_SHIELDS
        if any(core.lookup(existing_matrix, c, o, sh) is None for c in cpu_ids for o in opp_ids)
    )
    mat_extra = _matrix_from_callbacks(
        cpu_six, opp_replicas,
        simulate_matrix=scores.get("simulate_matrix"),
        rate_matchups=scores.get("rate_matchups"),
        shields_list=missing_shields,
    ) if missing_shields else {}
    combined = {**existing_matrix, **mat_extra}
    if all(core.lookup(combined, c, o, sh) is not None for c in cpu_ids for o in opp_ids for sh in core.ALL_SHIELDS):
        picked = core.choose_three(
            cpu_ids, opp_ids, combined,
            clause=cpu_clause, enemy_clause=opp_clause,
        )
        recs = picked.get("recommendations") or []
        if recs:
            top_k = recs[:2] if scores["mode"] == "counter" else recs[:3]
            chosen = rng.choice(top_k)["selection"]
            return [id_to_slot[cid] for cid in chosen]

    # Fallback when only partial shields are available (e.g. mocked single-shield tests).
    active_sh = _active_shields_in_matrix(cpu_ids, opp_ids, combined)[0]
    row_scores = [
        [core.lookup(combined, c, o, active_sh) or 500 for o in opp_ids]
        for c in cpu_ids
    ]
    return choose_cpu_three(row_scores, rng)


FAST_FINISH_PROBLEM_ID = "fast-finish-v1"
SHIELD_CHOICE_PROBLEM_ID = "shield-choice-v1"
SWITCH_CATCH_PROBLEM_ID = "switch-catch-v1"
BANKED_CHARGE_PROBLEM_ID = "banked-charge-v1"
SWITCH_WINDOW_PROBLEM_ID = "switch-window-v1"
FAINT_REPLACEMENT_PROBLEM_ID = "faint-replacement-v1"
COMEBACK_PROBLEM_ID = "comeback-v1"
HOLD_LEAD_PROBLEM_ID = "hold-lead-v1"
CHARGE_TIMING_PROBLEM_ID = "charge-timing-v1"
TACTICAL_PROBLEM_ID = "low-hp-lead-v1"
RANDOM_TACTICAL_PROBLEM_ID = "random-fixed-v1"
TACTICAL_FIXED_IDS = (
    TACTICAL_PROBLEM_ID, FAST_FINISH_PROBLEM_ID, SHIELD_CHOICE_PROBLEM_ID,
    SWITCH_CATCH_PROBLEM_ID, BANKED_CHARGE_PROBLEM_ID, SWITCH_WINDOW_PROBLEM_ID,
    FAINT_REPLACEMENT_PROBLEM_ID, COMEBACK_PROBLEM_ID, HOLD_LEAD_PROBLEM_ID, CHARGE_TIMING_PROBLEM_ID,
)
RANDOM_FIXED_ATTEMPTS = 3
RANDOM_FIXED_RECENT_LIMIT = 128
# Curated public lesson text, not a dump of the fixture or a prediction that
# uses the opponent's unseen moves, reserves, or energy.
TACTICAL_LESSONS = {
    TACTICAL_PROBLEM_ID: (("低HPの先発を残すか", "控えを出したときの被弾と、先発を後で使う価値を比べる。"),
                         ("Keep a low-HP lead?", "Compare damage to the reserve with the value of keeping the lead for later.")),
    FAST_FINISH_PROBLEM_ID: (("通常技で倒してゲージを貯める", "相手が次のゲージ技を打つ前に通常技で倒せるなら、ゲージを次の対面に残せる。"),
                            ("Farm down with fast moves", "If fast moves can finish before the next charged move, you can save energy for the next matchup.")),
    SHIELD_CHOICE_PROBLEM_ID: (("盾を使うか温存するか", "残HPだけでなく、次の対面で必要な盾も含めて比べる。"),
                              ("Shield or save it?", "Weigh the HP you save against how much you'll need the shield in the next matchup.")),
    SWITCH_CATCH_PROBLEM_ID: (("交代受け", "相手の技のタイミングを読めた場合、別のポケモンで受けて先発を温存できる。"),
                             ("Catch a charged move", "If you read the timing correctly, another Pokémon can take the move and preserve your lead.")),
    BANKED_CHARGE_PROBLEM_ID: (("ゲージを残して交代", "使わなかったゲージは戻ったときに使えるが、戻れるまでの時間も考える。"),
                              ("Bank energy before switching", "You can use unspent energy on return, but account for when you'll be able to switch back.")),
    SWITCH_WINDOW_PROBLEM_ID: (("交代時計と通常技", "時計が切れても、通常技の動作中はすぐに交代できないことがある。"),
                               ("Switch timer and fast moves", "A fast move in progress can delay the switch even after the timer runs out.")),
    FAINT_REPLACEMENT_PROBLEM_ID: (("先発を倒させて控えを出す", "先発を失う代わりに、控えのHPと交代の自由を残せる場面がある。"),
                                   ("Let the lead faint", "Losing the lead can preserve a reserve's HP and keep your next switch available.")),
    COMEBACK_PROBLEM_ID: (("不利な盤面からの逆転", "相手の交代でゲージ技の受け手が変わると、同じ技でも結果が変わる。"),
                         ("Find a route back from behind", "An opposing switch can change who takes the charged move and turn the outcome.")),
    HOLD_LEAD_PROBLEM_ID: (("有利な盤面を守る", "残り体数の差だけで安心せず、最後まで残したい控えを考える。"),
                           ("Protect a lead", "A Pokémon advantage isn't a guarantee. Decide which reserve you want to keep for the end.")),
    CHARGE_TIMING_PROBLEM_ID: (("技カウントとゲージ技のタイミング", "相手の直近のゲージ技から通常技を数え、もう一発待った場合の反撃を考える。"),
                              ("Count moves to time a charged attack", "Count fast moves since the last charged move and consider the reply one more attack could allow.")),
}
_TACTICAL_ROSTER = (
    ("quagsire", "MUD_SHOT", "AQUA_TAIL", "STONE_EDGE", 28.5),
    ("clodsire", "POISON_STING", "STONE_EDGE", "EARTHQUAKE", 30),
    ("azumarill", "BUBBLE", "ICE_BEAM", "PLAY_ROUGH", 45.5),
    ("fearow", "PECK", "DRILL_PECK", "DRILL_RUN", 28),
    ("skarmory", "STEEL_WING", "SKY_ATTACK", "BRAVE_BIRD", 27),
    ("wigglytuff", "CHARM", "ICY_WIND", "SWIFT", 29.5),
)


def tactical_trial_enabled():
    # This fixture is not a validated live-GBL exercise. Never enable it by default.
    return os.environ.get("PVP_TACTICAL_TRIAL_ENABLED") == "1"


def setup_tactical_trial(payload, **game_data):
    if not tactical_trial_enabled():
        raise BattleRequestError(404, "Tactical trial is unavailable")
    if payload.keys() != {"tactical_problem"}:
        raise BattleRequestError(400, "Invalid tactical trial request")
    problem_id = payload["tactical_problem"]
    if problem_id not in TACTICAL_FIXED_IDS:
        raise BattleRequestError(404, "Unknown tactical problem")
    rows = [{"species": species, "fast": fast, "charged1": first, "charged2": second,
             "atk": 0, "def": 15, "hp": 15, "level_override": level}
            for species, fast, first, second, level in _TACTICAL_ROSTER]
    own = prepare_free_roster(rows[:3], size=3, label="試験：自分の3体", **game_data)
    opponent = prepare_free_roster(rows[3:], size=3, label="試験：CPUの3体", **game_data)
    frontier = TacticalFrontier(12, ("wait",) * 11 + ("shield_no",) + ("wait",) * 7,
                               "turn", ("wait", "switch_1"), 33, expected_turn=19)
    if problem_id == FAST_FINISH_PROBLEM_ID:
        opponent = [opponent[i] for i in (2, 0, 1)]
        repeat_fast = ("fast", "wait")
        prefix = (
            repeat_fast * 7 + ("charge_0", "wait", "fast", "shield_yes", "wait")
            + repeat_fast * 2 + ("charge_1", "wait") + repeat_fast * 3
            + ("fast", "shield_yes", "wait") + repeat_fast * 2
            + ("charge_0", "wait") + repeat_fast * 5 + ("switch_1", "wait")
            + repeat_fast * 10 + ("charge_0", "wait") + repeat_fast * 3
        )
        frontier = TacticalFrontier(
            12, prefix, "turn", ("fast", "charge_0"),
            expected_turn=78, verify_fast_finish=True,
        )
    if problem_id == SHIELD_CHOICE_PROBLEM_ID:
        frontier = TacticalFrontier(
            73, ("fast", "wait") * 5 + ("fast",), "shield", ("shield_yes", "shield_no"),
            expected_turn=11, verify_shield_tradeoff=True,
        )
    if problem_id == SWITCH_CATCH_PROBLEM_ID:
        frontier = TacticalFrontier(
            13, ("fast", "wait") * 5, "turn", ("wait", "switch_2"),
            expected_turn=11, switch_catch_slot=2,
        )
    if problem_id == BANKED_CHARGE_PROBLEM_ID:
        frontier = TacticalFrontier(
            31, ("fast", "wait") * 4, "turn", ("charge_0", "switch_1"),
            expected_turn=9, banked_charge_slot=1,
        )
    if problem_id == SWITCH_WINDOW_PROBLEM_ID:
        prefix = (
            "wait", "fast", "wait", "wait", "wait", "fast", "wait", "switch_2",
            "wait", "wait", "fast", "shield_yes", "wait", "fast", "wait", "wait",
            "wait", "fast", "wait", "wait", "wait", "wait", "fast", "wait",
            "shield_yes", "wait", "fast", "wait", "wait", "fast", "wait", "wait",
            "fast", "wait", "wait", "wait", "fast", "wait", "fast", "wait",
            "wait",
        )
        frontier = TacticalFrontier(131, prefix, "turn", ("wait", "fast"),
                                   expected_turn=40, switch_window_slot=0)
    if problem_id == FAINT_REPLACEMENT_PROBLEM_ID:
        frontier = TacticalFrontier(
            211, ("wait",) * 11 + ("shield_no",) + ("wait",) * 11,
            "turn", ("wait", "switch_1"), 33, expected_turn=23, faint_replacement_slot=1,
        )
    if problem_id == COMEBACK_PROBLEM_ID:
        prefix = (
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "charge_0", "wait", "fast", "shield_yes", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "charge_0", "wait", "fast", "wait", "fast",
            "shield_yes", "wait", "fast", "wait", "fast", "wait", "charge_0", "wait",
            "fast", "wait", "fast", "wait", "fast", "switch_1", "fast", "wait",
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "fast", "wait", "fast", "wait", "charge_0", "wait", "wait", "fast",
            "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "charge_0", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "fast", "switch_0", "fast", "wait", "charge_0",
            "wait", "fast", "wait", "switch_1", "fast", "wait", "fast", "wait",
            "charge_0", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "switch_2", "fast", "wait", "wait", "fast", "wait", "wait", "fast",
            "wait", "wait", "fast", "wait", "fast", "wait", "wait", "charge_0",
            "wait", "fast", "wait", "wait", "fast", "wait", "wait", "fast",
            "wait",
        )
        frontier = TacticalFrontier(233, prefix, "turn", ("wait", "fast"),
                                   expected_turn=117, verify_comeback=True)
    if problem_id == HOLD_LEAD_PROBLEM_ID:
        own = [own[i] for i in (1, 2, 0)]
        prefix = (
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "shield_yes", "wait", "fast", "wait", "charge_0", "wait", "fast",
            "wait", "fast", "wait", "fast", "wait", "fast", "shield_yes", "wait", "fast",
            "wait", "fast", "wait", "charge_0", "wait", "fast", "wait", "fast", "wait",
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "charge_0",
            "wait", "wait", "fast", "wait", "fast", "wait", "switch_1", "fast", "wait",
            "wait", "fast", "wait", "wait", "fast", "wait", "wait", "fast", "wait",
            "wait", "fast", "wait", "wait", "charge_0", "wait", "fast", "wait", "wait",
            "fast", "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait",
            "fast", "wait", "wait", "charge_0", "wait", "fast", "wait", "wait",
        )
        frontier = TacticalFrontier(223, prefix, "turn", ("switch_0", "switch_2"),
                                   expected_turn=87, verify_hold_lead=True)
    if problem_id == CHARGE_TIMING_PROBLEM_ID:
        opponent = [opponent[i] for i in (1, 0, 2)]
        prefix = (
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "charge_0",
            "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "charge_0", "wait", "fast", "shield_no", "wait", "fast", "wait", "fast", "wait",
            "fast", "wait", "charge_0", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "charge_0", "switch_1", "fast", "wait", "fast", "shield_no",
            "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "fast", "wait", "charge_0", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "fast", "wait", "fast", "shield_no", "wait", "charge_0",
            "switch_0", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "charge_0", "shield_no", "switch_1", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "wait", "fast", "wait", "fast", "wait", "charge_0",
            "wait", "fast", "wait", "fast", "wait", "fast", "wait", "switch_2", "fast",
            "wait", "wait", "fast", "shield_no", "wait", "fast", "wait", "wait", "fast",
            "wait", "wait", "fast", "wait", "wait",
        )
        frontier = TacticalFrontier(223, prefix, "turn", ("charge_0", "fast"),
                                   expected_turn=115, verify_charge_timing=True)
    return own, opponent, frontier


def _training_meta_snapshot():
    """A pinned curated roster input, never a source of observed usage rates."""
    try:
        data = meta_presets.bundled()
    except (OSError, ValueError) as error:
        raise BattleRequestError(422, "同梱メタを読み取れません") from error
    if not isinstance(data, dict):
        raise BattleRequestError(422, "メタの出典情報を確認できません")
    retrieved, revision = data.get("retrieved"), data.get("upstream_commit")
    if (not isinstance(retrieved, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", retrieved) or
            not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision)):
        raise BattleRequestError(422, "メタの取得日と版を確認できません")
    try:
        if date.fromisoformat(retrieved) > date.today():
            raise ValueError("Future retrieval date")
    except ValueError as error:
        raise BattleRequestError(422, "メタの取得日が不正です") from error
    if not isinstance(data.get("items"), list):
        raise BattleRequestError(422, "スーパーリーグのメタを確認できません")
    matches = [item for item in data["items"] if isinstance(item, dict) and item.get("id") == "pvpoke:great"]
    if (len(matches) != 1 or matches[0].get("cp") != 1500 or matches[0].get("source") != "pvpoke" or
            not isinstance(matches[0].get("csv"), str) or len(matches[0]["csv"]) > 64 * 1024):
        raise BattleRequestError(422, "スーパーリーグのメタを確認できません")
    return matches[0]["csv"], {"provider": "PvPoke", "league": "great", "cp_cap": 1500,
                                "retrieved": retrieved, "revision": revision}


def setup_meta_generated_tactical(payload, **game_data):
    if not tactical_trial_enabled():
        raise BattleRequestError(404, "Tactical trial is unavailable")
    required = {"tactical_generated", "own_members", "opponent_source"}
    if (not required <= payload.keys() <= required | {"tactical_goal"} or
            ("tactical_goal" in payload and payload["tactical_goal"] != "banked_charge") or
            payload["tactical_generated"] is not True or payload["opponent_source"] != "pvpoke_gl_snapshot"):
        raise BattleRequestError(400, "Invalid tactical meta source")
    own = prepare_free_roster(payload["own_members"], size=3, label="自分の3体", **game_data)
    source, provenance = _training_meta_snapshot()
    catalog, cpu, clauses = game_data["catalog"], [], set()
    for line in csv.reader(io.StringIO(source)):
        if len(line) != 4:
            continue
        sid, fast, charge_a, charge_b = (part.strip() for part in line)
        entry = catalog.get(sid)
        if (not entry or fast not in entry.get("fastMoves", ()) or charge_a == charge_b or
                charge_a not in entry.get("chargedMoves", ()) or charge_b not in entry.get("chargedMoves", ())):
            continue
        try:
            row, = prepare_free_roster([{"species": sid, "fast": fast, "charged1": charge_a,
                                        "charged2": charge_b}], size=1, label="同梱メタ", **game_data)
        except BattleRequestError:
            continue
        clause = row["roster_clause_id"]
        if clause in clauses:
            continue
        cpu.append(row)
        clauses.add(clause)
        if len(cpu) == 3:
            return own, cpu, provenance
    raise BattleRequestError(422, "このメタから合法な相手3体を作れませんでした")


def setup_generated_tactical_rosters(payload, **game_data):
    if not tactical_trial_enabled():
        raise BattleRequestError(404, "Tactical trial is unavailable")
    if (payload.keys() != {"tactical_generated", "own_members", "opponent_members"} or
            payload["tactical_generated"] is not True):
        raise BattleRequestError(400, "Request must specify both teams for a synthetic tactical exercise")
    return setup_quick_rosters({"quick_three": True, "own_members": payload["own_members"],
                                "opponent_members": payload["opponent_members"]}, **game_data)


def setup_quick_rosters(payload, **game_data):
    if payload.get("quick_three") is not True or not (
            {"quick_three", "own_members"} <= payload.keys() <=
            {"quick_three", "own_members", "opponent_members"}):
        raise BattleRequestError(400, "Invalid quick battle setup")
    own = prepare_free_roster(payload["own_members"], size=3, label="自分の3体", **game_data)
    opposing = payload.get("opponent_members", public_cards(own))
    cpu = prepare_free_roster(opposing, size=3, label="CPUの3体", **game_data)
    return own, cpu


def setup_rosters(payload, get_party, *, rate_matchups=None, simulate_matrix=None, **game_data):
    mode = cpu_mode(payload)
    own = saved_party(get_party, payload["party_id"]) if "party_id" in payload else None
    opponent_id = payload.get("opponent_party_id")
    opponent = (
        saved_party(get_party, opponent_id)
        if opponent_id is not None and (own is None or opponent_id != payload.get("party_id"))
        else own
    )
    try:
        if own is not None:
            own_six = prepare_roster(own.get("members"), **game_data)
        else:
            own_six = prepare_free_roster(payload["own_members"], **game_data, label="自分の6体")
        if mode == "manual":
            if "opponent_members" in payload:
                manual_six = prepare_free_roster(payload["opponent_members"], **game_data, label="CPUの6体")
            elif opponent_id is not None:
                manual_six = prepare_roster(opponent.get("members"), **game_data)
            else:
                manual_six = prepare_roster(own.get("opponents"), **game_data)
        else:
            manual_six = None
        rng = secrets.SystemRandom()
        opponent_six, scores, notice = generate_cpu_roster(
            mode, public_cards(own_six), manual_six,
            rng=rng, rate_matchups=rate_matchups, simulate_matrix=simulate_matrix,
            game_data=game_data, fixed_cpu_inputs=payload.get("cpu_fixed") or (),
        )
    except BattleRequestError:
        raise
    except ValueError as error:
        raise BattleRequestError(422, "Both sides need six valid Great League members") from error
    return own_six, opponent_six, choose_cpu_three(scores, rng), notice


def public_observation(view, fast_timing=()):
    """Keep the HTTP response on the engine's public observation contract."""
    def pick(row, keys):
        return {key: row[key] for key in keys.split()}

    base = pick(view, "schema phase ruleset_id legal_actions")
    if view["schema"] == PREVIEW_SCHEMA:
        return {**base,
                "own_six": [{key: row[key] for key in FIELDS} for row in view["own_six"]],
                "opponent_public_six": [pick(row, "species roster_clause_id known_moves")
                                        for row in view["opponent_public_six"]],
                "opponent_selected_three_known": False}
    if view["schema"] != SCHEMA:
        raise ValueError("Unknown battle observation schema")
    own, opponent = view["own"], view["opponent"]
    team = []
    for row in own["team"]:
        member = pick(row, "species hp max_hp energy_points buffs cooldown_ms combatant_id fast_move")
        if "disguise" in row:
            member["disguise"] = row["disguise"]
        member["charged_moves"] = [pick(move, "move_id energy_cost") for move in row["charged_moves"]]
        team.append(member)
    event_fields = ("seq", "turn", "kind", "actor", "species",
                    "move_id", "shielded", "previous_species", "forced", "by_move", "disguise")
    enemy_out = {**pick(opponent, "active_species shields"),
                 "revealed": [{**pick(row, "species fainted hp_bucket_5pct seen_moves"),
                               **({"disguise": row["disguise"]} if "disguise" in row else {})}
                              for row in opponent["revealed"]]}
    if "active_disguise" in opponent:
        enemy_out["active_disguise"] = opponent["active_disguise"]
    return {**base, **pick(view, "turn elapsed_ms"),
            "own": {**pick(own, "active_slot shields switch_timer_ms"), "team": team},
            "opponent": enemy_out,
            "fast_timing": [pick(row, "actor turns left started_turn")
                            for row in fast_timing],
            "recent_events": [{key: row[key] for key in event_fields if key in row}
                              for row in view["recent_events"]]}


def _decision_signature(public_view):
    canonical = json.dumps(public_view, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(canonical.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class TacticalReplayPoint:
    base: TacticalFrontier
    actions: tuple[str, ...]
    signature: str
    masked: bool

    @property
    def seed(self):
        return self.base.seed

    @property
    def prefix(self):
        return self.base.prefix + self.actions

    def restore(self, environment):
        view = self.base.restore(environment)
        for action in self.actions:
            if not view or action not in view["legal_actions"]:
                raise FrontierUnavailable("The tactical replay action is no longer legal")
            view, _, ended, stopped, _ = environment.step(action)
            if ended or stopped:
                raise FrontierUnavailable("The tactical replay ended before its decision")
        if (not view or _decision_signature(public_observation(view, environment.ui_fast_timing()))
                != self.signature):
            raise FrontierUnavailable("The tactical replay does not match the recorded public decision")
        return view


def _fixed_farm_observed_review(session):
    """Extract the allowlisted final values from the completed live worker."""
    unavailable = {"status": "unavailable"}
    if session.status != "terminated" or not session.review_actions:
        return unavailable
    try:
        replay = session.environment.private_replay()
        terminal = replay["result"]
        state = replay["state"]
        own = state["sides"][0]
        slot = own["active_slot"]
        if type(slot) is not int or not 0 <= slot < len(own["team"]):
            return unavailable
        active = own["team"][slot]
        first = replay["decisions"][len(session.tactical_frontier.prefix)]
        events = replay["events"]
        action = session.review_actions[0]
        hp, max_hp, energy = (active[k] for k in ("hp", "max_hp", "energy_points"))
        start_turn = first["turn"]
        turns = session.result["turns"]
        if (terminal["terminated"] is not True or terminal["truncated"] is not False
                or terminal["outcome"] != session.result["outcome"] or state["turn"] != turns + 1
                or first["actions"][0] != action or type(start_turn) is not int
                or not 0 <= start_turn <= state["turn"]
                or any(type(value) is not int for value in (hp, max_hp, energy))
                or max_hp <= 0 or not 0 <= hp <= max_hp or not 0 <= energy <= 100
                or not isinstance(active["species"], str) or not active["species"]
                or not isinstance(events, list) or not events
                or any(event["seq"] != index or type(event["turn"]) is not int
                       for index, event in enumerate(events, 1))):
            return unavailable
        target = session.fixed_farm_target
        knockouts = [event["turn"] for event in events
                     if event["kind"] == "faint" and event["actor"] == 1
                     and event["species"] == target and start_turn <= event["turn"] <= state["turn"]]
    except (NativeStepError, KeyError, IndexError, TypeError, ValueError):
        return unavailable
    return {"status": "observed", "first_action": action, "target": target,
            "target_ko_turn": min(knockouts, default=None), "turns": turns,
            "own_active": {"species": active["species"], "hp": hp, "max_hp": max_hp,
                           "energy_points": energy}}


@dataclass
class BattleSession:
    scope: str
    environment: SixToThreeEnvironment | QuickPracticeEnvironment
    observation: dict | None
    expires_at: float
    disguise_model: str | None
    roster_notice: str | None = None
    seed: int = 0
    quick: bool = False
    tactical_frontier: TacticalFrontier | TacticalReplayPoint | None = None
    replay_rosters: tuple | None = None
    replay_points: dict = field(default_factory=dict)
    tactical_lesson_id: str | None = None
    generated_tactical: bool = False
    tactical_meta_provenance: dict | None = None
    trial_master: PinnedTrialMaster | None = field(default=None, repr=False)
    trial_files: ExitStack | None = field(default=None, repr=False)
    fixed_farm_target: str | None = None
    selection: str | None = None
    review_actions: list = field(default_factory=list)
    review_result: dict | None = None
    scenario_result: dict | None = None
    revision: int = 0
    status: str = "select_three"
    result: dict | None = None
    lock: Lock = field(default_factory=Lock)
    timer: Timer | None = None
    closed: bool = False

    def snapshot(self, battle_id):
        return {"schema": SESSION_SCHEMA, "battle_id": battle_id, "revision": self.revision,
                **({"disguise_model": self.disguise_model} if self.disguise_model else {}),
                **({"roster_notice": self.roster_notice} if self.roster_notice else {}),
                **({"mode": "quick_three"} if self.quick else {}),
                **({"tactical_practice": True} if self.tactical_frontier else {}),
                **({"masked_tactical": True} if self.tactical_lesson_id or
                   (isinstance(self.tactical_frontier, TacticalReplayPoint) and self.tactical_frontier.masked) else {}),
                **({"tactical_replay": True} if isinstance(self.tactical_frontier, TacticalReplayPoint) else {}),
                **({"tactical_source": "synthetic_meta_snapshot", "tactical_meta": deepcopy(self.tactical_meta_provenance)}
                   if self.tactical_meta_provenance else
                   {"tactical_source": "synthetic_custom"} if self.generated_tactical else {}),
                "status": self.status, "observation": deepcopy(self.observation),
                "result": deepcopy(self.result)}


class BattleSessions:
    def __init__(self, *, capacity=2, idle_seconds=600):
        self._sessions = {}
        self._lock = Lock()
        self._capacity = capacity
        self._idle_seconds = idle_seconds
        self._random_fixed_last = {}
        self._random_fixed_inflight = set()

    def start_random_tactical(self, scope, gamemaster, payload, **game_data):
        if not tactical_trial_enabled():
            raise BattleRequestError(404, "Tactical trial is unavailable")
        if payload != {"tactical_problem": RANDOM_TACTICAL_PROBLEM_ID}:
            raise BattleRequestError(400, "Invalid tactical trial request")
        with self._lock:
            if scope in self._random_fixed_inflight:
                raise BattleRequestError(409, "A random tactical draw is already in progress")
            self._random_fixed_inflight.add(scope)
            last = self._random_fixed_last.get(scope)
            previous = last[0] if last and monotonic() - last[1] < self._idle_seconds else None
        try:
            choices = [problem for problem in TACTICAL_FIXED_IDS if problem != previous]
            secrets.SystemRandom().shuffle(choices)
            for problem in choices[:RANDOM_FIXED_ATTEMPTS]:
                try:
                    own, opponent, frontier = setup_tactical_trial({"tactical_problem": problem}, **game_data)
                except BattleRequestError as error:
                    # Fixed roster/moves can disappear as the rules change.
                    # Do not disclose the rejected fixture's details.
                    if error.status not in (400, 404, 422):
                        raise
                    continue
                try:
                    result = self.start(scope, gamemaster, own, opponent, None, quick=True,
                                        tactical_frontier=frontier, tactical_lesson_id=problem)
                except BattleRequestError as error:
                    # Retry only when the fixed replay no longer fits its rules.
                    # Never retry capacity, auth, or unrelated engine errors.
                    if not isinstance(error.__cause__, FrontierUnavailable):
                        raise
                    continue
                with self._lock:
                    self._random_fixed_last.pop(scope, None)
                    self._random_fixed_last[scope] = (problem, monotonic())
                    if len(self._random_fixed_last) > RANDOM_FIXED_RECENT_LIMIT:
                        del self._random_fixed_last[next(iter(self._random_fixed_last))]
                return result
            raise BattleRequestError(422, "No valid random tactical exercise is available")
        finally:
            with self._lock:
                self._random_fixed_inflight.discard(scope)

    def start(self, scope, gamemaster, own, opponent, chosen, *, ordered_selection=False,
              roster_notice=None, quick=False, tactical_frontier=None, tactical_lesson_id=None,
              generated_tactical=False, tactical_meta_provenance=None, tactical_goal=None,
              _pinned_trial_master=None, _fixed_farm_target=None):
        if _pinned_trial_master is not None and (
                not isinstance(_pinned_trial_master, PinnedTrialMaster) or gamemaster is not None or
                not generated_tactical or not tactical_meta_provenance or not quick):
            raise BattleRequestError(400, 'Pinned tactical data requires an isolated trial')
        if tactical_goal is not None and (tactical_goal != "banked_charge" or
                                          not generated_tactical or tactical_meta_provenance is None):
            raise BattleRequestError(400, "Invalid generated tactical goal")
        forked = isinstance(tactical_frontier, TacticalReplayPoint)
        if generated_tactical and (not quick or (tactical_frontier is not None and not forked)
                                   or not tactical_trial_enabled()):
            raise BattleRequestError(400, "Invalid generated tactical session")
        if tactical_meta_provenance is not None and not generated_tactical:
            raise BattleRequestError(400, "Meta provenance requires a generated exercise")
        if tactical_frontier is not None and (not quick or not isinstance(tactical_frontier, (TacticalFrontier, TacticalReplayPoint))):
            raise BattleRequestError(400, "Tactical practice requires a trusted quick battle")
        if tactical_lesson_id is not None and (not tactical_frontier or tactical_lesson_id not in TACTICAL_LESSONS):
            raise BattleRequestError(400, "Masked practice requires a tactical exercise")
        with self._lock, ExitStack() as trial_files:
            if len(self._sessions) >= self._capacity:
                raise BattleRequestError(503, "All battle slots are occupied")
            preview = [{key: row[key] for key in ("species", "roster_clause_id")} for row in opponent]
            if ordered_selection:
                for item, row in zip(preview, opponent):
                    item["known_moves"] = [row[key] for key in MOVE_FIELDS]
            active_master = (gamemaster if _pinned_trial_master is None else
                             trial_files.enter_context(_pinned_trial_master.staged()))
            environment = (QuickPracticeEnvironment(active_master, own, opponent, ruleset_id=RULESET)
                           if quick else SixToThreeEnvironment(
                               gamemaster, own, preview, opponent, chosen, chosen[0], ruleset_id=RULESET,
                               ordered_selection=ordered_selection, web_ui=True))
            seed = tactical_frontier.seed if tactical_frontier else secrets.randbits(32)
            try:
                if generated_tactical and not forked:
                    generator = (generate_banked_charge_frontier if tactical_goal == "banked_charge"
                                 else generate_shield_frontier)
                    tactical_frontier, view = generator(environment, seed)
                elif tactical_frontier:
                    view = tactical_frontier.restore(environment)
                else:
                    view, _ = environment.reset(seed=seed)
                if view is None:
                    raise BattleRequestError(422, "Quick battle roster is unsupported")
                observation = public_observation(view, environment.ui_fast_timing())
            except FrontierUnavailable as error:
                environment.close()
                message = "Tactical practice is unavailable"
                if generated_tactical and not forked:
                    message = ("この編成ではゲージ技を残して交代する局面を確認できませんでした"
                               if tactical_goal == "banked_charge"
                               else "指定した編成ではシールド練習の局面を作れませんでした")
                raise BattleRequestError(422, message) from error
            except Exception:
                environment.close()
                raise
            battle_id = secrets.token_urlsafe(24)
            # Both rosters of six are public. The model marker must not disclose
            # whether an unrevealed opponent was actually selected.
            known_opponent = (opponent if _pinned_trial_master is None else observation["opponent"]["revealed"])
            disguise_model = DISGUISE_MODEL if any(row["species"] == "mimikyu" for row in own + known_opponent) else None
            session = BattleSession(scope, environment, observation,
                                    monotonic() + self._idle_seconds, disguise_model,
                                    roster_notice=roster_notice, seed=seed, quick=quick,
                                    tactical_frontier=tactical_frontier, tactical_lesson_id=tactical_lesson_id,
                                    replay_rosters=(gamemaster, deepcopy(own), deepcopy(opponent))
                                    if isinstance(tactical_frontier, TacticalFrontier) else None,
                                    generated_tactical=generated_tactical,
                                    tactical_meta_provenance=deepcopy(tactical_meta_provenance),
                                    trial_master=_pinned_trial_master,
                                    fixed_farm_target=_fixed_farm_target,
                                    status="battle" if quick else "select_three",
                                    selection="quick" if quick else None)
            try:
                self._schedule_expiry(battle_id, session, self._idle_seconds)
            except RuntimeError:
                environment.close()
                raise
            if _pinned_trial_master is not None:
                session.trial_files = trial_files.pop_all()
            self._sessions[battle_id] = session
            return session.snapshot(battle_id)

    def _schedule_expiry(self, battle_id, session, delay):
        session.timer = Timer(delay, self._expire, args=(battle_id, session))
        session.timer.daemon = True
        session.timer.start()

    def _expire(self, battle_id, session):
        with session.lock:
            if session.closed:
                return
            remaining = session.expires_at - monotonic()
            if remaining > 0:
                self._schedule_expiry(battle_id, session, remaining)
            else:
                self._remove(battle_id, session)

    def _remove(self, battle_id, session):
        session.closed = True
        session.timer.cancel()
        try:
            session.environment.close()
        finally:
            try:
                if session.trial_files is not None:
                    session.trial_files.close()
            finally:
                with self._lock:
                    del self._sessions[battle_id]

    def operate(self, scope, operation, payload):
        fields = {"battle_id", "revision", "action"} if operation == "step" else {"battle_id"}
        if operation in ("rematch", "review", "scenario-review", "tactical-lesson", "tactical-points", "tactical-fork"):
            fields = {"battle_id", "revision"}
        if operation == "scenario-review":
            fields |= {"include_hypothetical"}
        if operation == "tactical-fork":
            fields |= {"decision"}
        battle_id = payload.get("battle_id")
        if (payload.keys() != fields or type(battle_id) is not str or
                not SESSION_ID.fullmatch(battle_id)):
            raise BattleRequestError(400, "Invalid battle request")
        with self._lock:
            session = self._sessions.get(battle_id)
            if session is None or session.scope != scope:
                raise BattleRequestError(404, "Battle session not found")
        if not session.lock.acquire(blocking=False):
            raise BattleRequestError(409, "Battle action is in progress")
        try:
            if session.closed:
                raise BattleRequestError(404, "Battle session not found")
            if session.expires_at <= monotonic():
                self._remove(battle_id, session)
                raise BattleRequestError(404, "Battle session expired")
            if operation == "close":
                self._remove(battle_id, session)
                return {"battle_id": battle_id, "closed": True}
            try:
                if operation == "step":
                    self._step(session, payload["revision"], payload["action"])
                elif operation == "review":
                    if type(payload["revision"]) is not int:
                        raise BattleRequestError(400, "Invalid battle revision")
                    if payload["revision"] != session.revision or session.status != "terminated":
                        raise BattleRequestError(409, "Review requires the current KO result")
                    if session.review_result is None:
                        session.review_result = (
                            session.environment.practice_review(session.selection, session.review_actions,
                                                                session.result, session.seed)
                            if session.selection and not session.tactical_frontier and 0 < len(session.review_actions) <= 900
                            else {"status": "unverified"}
                        )
                    return deepcopy(session.review_result)
                elif operation == "tactical-lesson":
                    if type(payload["revision"]) is not int:
                        raise BattleRequestError(400, "Invalid battle revision")
                    if not tactical_trial_enabled() or not session.tactical_lesson_id:
                        raise BattleRequestError(404, "No masked lesson for this battle")
                    finished = session.status == "terminated" or (
                        session.status == "truncated" and session.result.get("outcome") == "timeout")
                    if payload["revision"] != session.revision or not finished:
                        raise BattleRequestError(409, "Tactical lesson requires the current finished match")
                    return {lang: {"title": copy[0], "note": copy[1]} for lang, copy in
                            zip(("ja", "en"), TACTICAL_LESSONS[session.tactical_lesson_id], strict=True)}
                elif operation in ("tactical-points", "tactical-fork"):
                    if type(payload["revision"]) is not int:
                        raise BattleRequestError(400, "Invalid battle revision")
                    if not tactical_trial_enabled() or not session.replay_rosters:
                        raise BattleRequestError(404, "No tactical replay for this battle")
                    finished = session.status == "terminated" or (
                        session.status == "truncated" and session.result.get("outcome") == "timeout")
                    if payload["revision"] != session.revision or not finished:
                        raise BattleRequestError(409, "Tactical replay requires the current finished match")
                    if operation == "tactical-points":
                        return {"points": [{"decision": index, **data}
                                           for index, (data, _) in session.replay_points.items()]}
                    requested = payload["decision"]
                    if type(requested) is not int or requested not in session.replay_points:
                        raise BattleRequestError(422, "That tactical decision is unavailable")
                    _, signature = session.replay_points[requested]
                    replay = TacticalReplayPoint(session.tactical_frontier, tuple(session.review_actions[:requested]),
                                                 signature, bool(session.tactical_lesson_id))
                    gamemaster, own, opponent = session.replay_rosters
                    return self.start(scope, gamemaster, own, opponent, None, quick=True, tactical_frontier=replay,
                                      generated_tactical=session.generated_tactical,
                                      tactical_meta_provenance=session.tactical_meta_provenance,
                                      _pinned_trial_master=session.trial_master)
                elif operation == "scenario-review":
                    if payload["include_hypothetical"] is not True or type(payload["revision"]) is not int:
                        raise BattleRequestError(400, "Explicit hypothetical review consent required")
                    if payload["revision"] != session.revision or session.status != "terminated":
                        raise BattleRequestError(409, "Scenario review requires the current KO result")
                    if session.scenario_result is None:
                        if session.tactical_frontier:
                            action_count = len(session.review_actions)
                            session.scenario_result = (
                                session.environment.practice_tactical_opening(
                                    session.tactical_frontier, session.review_actions, session.result)
                                if 0 < action_count <= 900 - len(session.tactical_frontier.prefix)
                                else {"status": "unverified"}
                            )
                        else:
                            session.scenario_result = (
                                session.environment.practice_scenarios(session.selection, session.review_actions,
                                                                      session.result, session.seed)
                                if session.selection and 0 < len(session.review_actions) <= 900
                                else {"status": "unverified"}
                            )
                    return deepcopy(session.scenario_result)
                elif operation == "rematch":
                    if type(payload["revision"]) is not int:
                        raise BattleRequestError(400, "Invalid battle revision")
                    if payload["revision"] != session.revision or session.status not in ("terminated", "truncated"):
                        raise BattleRequestError(409, "Rematch requires the current finished match")
                    if session.tactical_frontier:
                        try:
                            view = session.tactical_frontier.restore(session.environment)
                        except FrontierUnavailable as error:
                            session.environment.close()
                            raise BattleRequestError(422, "Tactical practice is unavailable") from error
                    else:
                        view, _ = session.environment.reset(seed=session.seed)
                    session.observation = public_observation(view, session.environment.ui_fast_timing())
                    session.revision += 1
                    session.status = "battle" if session.quick else "select_three"
                    session.result = None
                    session.selection = "quick" if session.quick else None
                    session.review_actions.clear()
                    session.replay_points.clear()
                    session.review_result = None
                    session.scenario_result = None
            finally:
                session.expires_at = monotonic() + self._idle_seconds
            return session.snapshot(battle_id)
        finally:
            session.lock.release()

    @staticmethod
    def _step(session, revision, action):
        if type(revision) is not int or revision < 0 or type(action) is not str:
            raise BattleRequestError(400, "Invalid battle action or revision")
        if revision != session.revision or session.observation is None:
            raise BattleRequestError(409, "Battle revision has changed or battle has ended")
        if action not in session.observation["legal_actions"]:
            raise BattleRequestError(422, "Action is not legal for the current decision")
        if session.status == "select_three":
            session.selection = action
        elif len(session.review_actions) <= 900:
            if session.replay_rosters and len(session.observation["legal_actions"]) >= 2:
                state = session.observation
                own = state["own"]
                active = own["team"][own["active_slot"]]
                # Only fields already visible to this player at the decision.
                snapshot = {**{key: active[key] for key in ("species", "hp", "max_hp", "energy_points")},
                            **{key: own[key] for key in ("shields", "switch_timer_ms")},
                            "can_switch": any(action.startswith("switch_") for action in state["legal_actions"])}
                session.replay_points[len(session.review_actions)] = (
                    {**{key: state[key] for key in ("turn", "elapsed_ms", "phase")}, "own": snapshot},
                    _decision_signature(state),
                )
            session.review_actions.append(action)
        session.revision += 1
        try:
            view, _, terminated, truncated, info = session.environment.step(action)
            if terminated or truncated:
                outcome = info["outcome"]
                if ((terminated and (truncated or outcome not in OUTCOME_REWARD)) or
                        (truncated and outcome not in ("timeout", "unsupported"))):
                    raise ValueError("Invalid battle outcome")
                session.status = "terminated" if terminated else "truncated"
                session.result = {"outcome": outcome, "turns": info["turns"],
                                  "elapsed_ms": info["elapsed_ms"]}
                if session.fixed_farm_target is not None:
                    session.result["farm_review"] = _fixed_farm_observed_review(session)
                session.observation = None
                session.environment.close()
            else:
                session.observation = public_observation(view, session.environment.ui_fast_timing())
                if session.trial_master is not None and any(
                        row["species"] == "mimikyu" for row in session.observation["opponent"]["revealed"]):
                    session.disguise_model = DISGUISE_MODEL
                session.status = "battle"
        except Exception as error:
            # A step may have advanced before the transport failed. Discard the
            # worker and never retry the action against an uncertain state.
            session.observation = None
            session.status = "unavailable"
            session.result = None
            session.environment.close()
            logging.warning("Team battle step failed: %s", type(error).__name__)
            raise BattleRequestError(503, "Battle worker unavailable") from error
