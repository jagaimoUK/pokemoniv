"""Bounded, process-local web sessions for the native 6-to-3 practice battle."""
from contextlib import ExitStack, contextmanager
from copy import copy, deepcopy
from dataclasses import dataclass, field
from functools import lru_cache
import csv
import io
import json
from hashlib import sha256
import logging
import os
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
from threading import Lock, Timer
from time import monotonic

from pvpoke_app_input import load_gl_import_rankings
import pvpoke_meta_presets as meta_presets
from pvpoke_party_backend import PartyBuilder
import pvpoke_party_core as core
from pvpoke_rl_team_env import OUTCOME_REWARD, SCHEMA, QuickPracticeEnvironment, SixToThreeEnvironment
from pvpoke_practice_env import PracticeSelection
from pvpoke_rl_team_preview import FIELDS, six, prepared

PAGE_PATH = "/app/team-battle"
APP_PATH = "/app-api/team-battle/"
API_PATH = "/api/team-battle/"
CONTINUITY_OPERATION = "party-continuity"
OPERATIONS = ("history", "start", "state", "step", "review", "scenario-review", "rematch", "restart", "close",
              CONTINUITY_OPERATION, "switch-compare", "selection-roles")
APP_ROUTES = frozenset(APP_PATH + operation for operation in OPERATIONS)
API_ROUTES = frozenset(API_PATH + operation for operation in OPERATIONS)
SCOPE_HEADER = "X-PvPoke-Battle-Scope"
DIAGNOSTIC_HEADER = "X-PvPoke-Battle-Diagnostic"
_DIAGNOSTIC = re.compile(r"(form|move):([a-z0-9_-]{1,64})(?::([A-Z0-9_]{1,96}))?")


def diagnostic_message(value):
    if value == "observed_cp":
        return "指定CPと個体値の組み合わせを確認してください。一致する個体がありません。"
    match = _DIAGNOSTIC.fullmatch(value or "")
    if not match:
        return None
    kind, species, move = match.groups()
    if kind == "form" and move is None:
        return f"この練習対戦では未対応のポケモンです ({species})"
    if kind == "move" and move:
        return f"この練習対戦では未対応の技です ({species}: {move})"
    return None
MAX_REQUEST_BYTES = 16384
MAX_QUICK_GAMEMASTER_BYTES = 5 * 1024 * 1024  # Same ceiling as approved upstream fetch.
RULESET = "cp1500-lv50-v1"
CPU_MODES = ("manual", "random", "counter", "meta", "mirror")
MOVE_FIELDS = ("fast", "charged1", "charged2")
CPU_POOL_SIZE = 24
EVAL_META_SIZE = 24
EVAL_SHIELDS = ((2, 2), (1, 1), (0, 0))
SHIELD_WEIGHTS = {(2, 2): 0.50, (1, 1): 0.30, (0, 0): 0.20}
PREVIEW_SCHEMA = "rl-6v3-preview-v1"
SESSION_SCHEMA = "team-battle-v1"
# User-approved Web practice rules only; this is not a Pokémon GO parity claim.
# Engine/RL and IV analysis have independent version and eligibility metadata.
DISGUISE_MODEL = "practice-disguise-v1"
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
    def __init__(self, status, message, *, diagnostic=None):
        super().__init__(message)
        self.status = status
        self.diagnostic = diagnostic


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


def _is_legal_cpu_species(sid, raw, *, allow_cramorant=False):
    return (bool(raw)
            and "mega" not in (raw.get("tags") or ())
            and not sid.startswith("minior")
            and not (raw.get("formChange") and sid != "mimikyu"
                     and not (allow_cramorant and sid == "cramorant")))


def _validate_level_overrides(rows):
    for row in rows:
        level = row.get("level_override")
        if level is None:
            continue
        if type(level) is str:
            level = float(level)
        if type(level) not in (int, float) or not 1 <= level <= 50 or level * 2 % 1 != 0:
            raise ValueError("Invalid saved level override")


def _battle_move_catalog(engine):
    gamemaster, _, _ = engine.game_data()
    return {row["moveId"]: row for row in gamemaster["moves"]}


def _unsupported_move(row, moves):
    for field in MOVE_FIELDS:
        move_id = row[field]
        if field == "charged2" and move_id == "":
            continue
        move = moves.get(move_id)
        if not move or move.get("formChange") or {"instant", "ignoresFaint"}.intersection(move.get("tags") or ()):
            return move_id
    return None


def _require_battle_members(rows, species, engine, label):
    moves = _battle_move_catalog(engine)
    for row in rows:
        sid = row["species"]
        if not _is_legal_cpu_species(sid, species.get(sid), allow_cramorant=True):
            raise BattleRequestError(422, f"{label}: この練習対戦では未対応のポケモンです ({sid})",
                                     diagnostic=f"form:{sid}")
        move = _unsupported_move(row, moves)
        if move:
            raise BattleRequestError(422, f"{label}: この練習対戦では未対応の技です ({sid}: {move})",
                                     diagnostic=f"move:{sid}:{move}")


def _validate_move_types(row, label):
    if any(key in row and type(row[key]) is not str for key in MOVE_FIELDS):
        raise BattleRequestError(422, f"{label}: 技の形式が不正です")


def _validate_single_charge(row, sid, catalog, species):
    """Allow an empty second slot only if both catalogs agree."""
    from pvpoke_batch_v2 import charged_move_pool
    pool = (catalog.get(sid) or {}).get("chargedMoves") or ()
    if (len(set(pool)) == 1 and not row.get("charged2", "").strip() and
            set(pool) != set(charged_move_pool(species.get(sid, {})))):
        raise BattleRequestError(422, f"ゲージ技の一覧が一致しません ({sid})",
                                 diagnostic=f"single_charged:{sid}")


def prepare_roster(rows, *, catalog, species, cpms, engine):
    """Convert Party Builder cards in their original slot order."""
    if type(rows) is not list or len(rows) != 6 or any(type(row) is not dict for row in rows):
        raise ValueError("Exactly six saved members are required")
    _validate_level_overrides(rows)
    # The current simulator cannot represent Mega or a third charged move.
    # Never silently flatten a saved card when constructing a live roster.
    from pvpoke_mega import is_mega_form
    for row in rows:
        sid = str(row.get("species") or "").strip().lower()
        if sid.endswith("_shadow-shadow"):
            sid = sid.removesuffix("-shadow")
        _validate_move_types(row, "保存パーティ")
        _validate_single_charge(row, sid, catalog, species)
        if row.get("mega_level") not in (None, "") or row.get("charged3") not in (None, ""):
            raise BattleRequestError(422, "保存パーティのメガ段階・追加ゲージ技はこの対戦で使えません")
        if is_mega_form(sid) or "mega" in ((species.get(sid) or {}).get("tags") or ()):
            raise BattleRequestError(422, "保存パーティのメガ・ゲンシ形態はこの対戦で使えません")
    normalized = PartyBuilder._normalize(rows, catalog, species, cpms, engine, "対戦パーティ")
    roster = six([prepared_card(row) for row in normalized], prepared, with_ids=True)
    _require_battle_members(roster, species, engine, "保存パーティ")
    return roster


def observed_cp_row(row):
    if "cp" not in row:
        return row
    return {**{key: value for key, value in row.items() if key != "cp"}, "observed_cp": row["cp"]}


def prepare_free_roster(rows, *, catalog, species, cpms, engine, label="自由編成", size=6):
    """Validate and normalize a custom roster without mutating moves."""
    if type(rows) is not list or len(rows) != size or any(type(row) is not dict for row in rows):
        raise BattleRequestError(400, f"{size}体の編成を指定してください")
    allowed = {"species", *MOVE_FIELDS, "atk", "def", "hp", "level_override", "cp"}
    for row in rows:
        if not row.keys() <= allowed:
            raise BattleRequestError(400, "編成メンバーの項目が不正です")
        sid = str(row.get("species") or "").strip().lower()
        if sid.endswith("_shadow-shadow"):
            sid = sid.removesuffix("-shadow")
        _validate_move_types(row, label)
        _validate_single_charge(row, sid, catalog, species)
        raw = species.get(sid)
        if not sid or sid not in catalog or not _is_legal_cpu_species(sid, raw, allow_cramorant=True):
            raise BattleRequestError(422, f"{label}: この対戦ルールで使用できないポケモンです ({sid or '未選択'})")
    try:
        _validate_level_overrides(rows)
        normalized = PartyBuilder._normalize([observed_cp_row(row) for row in rows],
                                             catalog, species, cpms, engine, label)
        cards = [prepared_card(row) for row in normalized]
        _require_battle_members(cards, species, engine, label)
        if size == 6:
            return six(cards, prepared, with_ids=True)
        result = [prepared(card) for card in cards]
        if any(len({row[key] for row in result}) != size
               for key in ("species", "combatant_id", "roster_clause_id")):
            raise ValueError("同じ種族（図鑑番号）は重複指定できません")
        return result
    except BattleRequestError:
        raise
    except ValueError as error:
        raise BattleRequestError(422, str(error), diagnostic="observed_cp" if "CP" in str(error)
                                 and any(row.get("cp") is not None for row in rows) else None) from error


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
        if not sid or sid not in catalog or not _is_legal_cpu_species(sid, raw, allow_cramorant=True):
            raise BattleRequestError(422, f"CPU固定枠: このルールで使用できないポケモンです ({sid or '未選択'})")
        charged_pool = catalog[sid].get("chargedMoves") or []
        single = len(set(charged_pool)) == 1
        _validate_move_types(row, "CPU固定枠")
        _validate_single_charge(row, sid, catalog, species)
        if all(row.get(k) for k in MOVE_FIELDS):
            entry = {"species": sid, **{k: str(row[k]).strip().upper() for k in MOVE_FIELDS}}
        else:
            default_row = PartyBuilder._default_member_row(sid, catalog)
            # The general default helper assumes two charged moves. A valid
            # singleton recommendation must retain its recommended fast move.
            dm = catalog[sid].get("default_moves")
            if (single and isinstance(dm, dict) and dm.get("charged2") == ""
                    and dm.get("charged1") in charged_pool
                    and set(charged_pool) == set(engine.charged_move_pool(raw))
                    and dm.get("fast") in catalog[sid].get("fastMoves", ())
                    and dm.get("fast") in raw.get("fastMoves", ())):
                default_row = dm
            entry = {
                "species": sid,
                "fast": str(row.get("fast") or default_row["fast"]).strip().upper(),
                "charged1": str(row.get("charged1") or default_row["charged1"]).strip().upper(),
                # Keep the empty second slot for a catalog-confirmed singleton;
                # the generic PartyBuilder fallback can repeat the first move.
                "charged2": "" if single and not row.get("charged2") else
                    str(row.get("charged2") or default_row["charged2"]).strip().upper(),
            }
            if not single and entry["charged1"] == entry["charged2"] and not row.get("charged2"):
                alt = next((m for m in charged_pool if m != entry["charged1"]), entry["charged2"])
                entry["charged2"] = alt
        filled.append(entry)
    try:
        normalized = PartyBuilder._normalize(filled, catalog, species, cpms, engine, "CPU固定枠")
    except ValueError as error:
        raise BattleRequestError(422, str(error)) from error
    result = [prepared(prepared_card(row)) for row in normalized]
    _require_battle_members(result, species, engine, "CPU固定枠")
    if len({row["roster_clause_id"] for row in result}) != len(result):
        raise BattleRequestError(422, "CPU固定枠に同じ種族（図鑑番号）が重複しています")
    return result


def prepared_card(row):
    return {key: row["id" if key == "combatant_id" else key] for key in FIELDS}


def cpu_mode(payload):
    """Validate battle setup payload and return cpu_mode."""
    mode = payload.get("cpu_mode", "manual")
    allowed = {"party_id", "own_members", "opponent_party_id", "opponent_members", "cpu_mode", "cpu_fixed", "best_of_three"}
    if "best_of_three" in payload and type(payload["best_of_three"]) is not bool:
        raise BattleRequestError(400, "Invalid set format")
    for id_key in ("party_id", "opponent_party_id"):
        revision_key = id_key.removesuffix("_id") + "_revision"
        allowed.add(revision_key)
        if revision_key in payload and (id_key not in payload
                or type(payload[revision_key]) is not int or payload[revision_key] < 1):
            raise BattleRequestError(400, "Invalid saved party revision")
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


def saved_party(get_party, party_id, expected_revision=None):
    try:
        party = get_party(party_id)
    except ValueError as error:
        raise BattleRequestError(404, "Saved party not found") from error
    if expected_revision is not None and party.get("revision") != expected_revision:
        raise BattleRequestError(409, "保存パーティが更新されました。接続し直してから再選択してください")
    if party.get("ruleset") not in (None, "cp1500-lv50") or party.get("mega_rules"):
        raise BattleRequestError(422, "Unsupported saved ruleset")
    return party


def public_cards(roster):
    return [{"species": row["species"], **{key: row[key] for key in MOVE_FIELDS}} for row in roster]


def ranked_cpu_pool(rankings, *, catalog, species, cpms, engine, excluded_clauses=frozenset(), limit=CPU_POOL_SIZE):
    pool, used = [], set(excluded_clauses)
    battle_moves = _battle_move_catalog(engine)
    for sid in sorted(rankings, key=lambda sid: (-rankings[sid], sid)):
        entry, raw = catalog.get(sid), species.get(sid)
        if not entry or not _is_legal_cpu_species(sid, raw):
            continue
        moves = entry.get("default_moves")
        if not moves or _unsupported_move(moves, battle_moves):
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
        battle_moves = _battle_move_catalog(engine)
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
                row = {"species": sid, "fast": fast, "charged1": c1, "charged2": c2}
                if not _unsupported_move(row, battle_moves):
                    raw_rows.append(row)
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
                               species, rng, focus_rows=(), practice_pick=None, practice_recover=None):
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
    if practice_pick is not None:
        # The ordinary battle path may loosen relative quality when variety is
        # scarce. Practice must not call such candidates verified.
        priority = sorted(meta_ids, key=lambda mid: (-weights[mid], mid))[:3]

        def complete_and_countered(roster):
            return (all(core.lookup(matrix, a, b, sh) is not None
                        for a in roster for b in meta_ids for sh in EVAL_SHIELDS)
                    and all(sum(any(core.lookup(matrix, a, b, sh) > 500 for a in roster)
                                for sh in EVAL_SHIELDS) >= 2 for b in priority))

        def absolute_quality(metrics):
            return metrics["d0"] <= .25 and metrics["max_shared_weak"] <= 3

        qualified = [item for item in qualified if absolute_quality(item[3])
                     and complete_and_countered(item[2])]
        if not qualified:
            raise ValueError("環境メタへの相性補完を確認できた相手候補がありません")
    elif len(qualified) < 3:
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

    if practice_pick is None:
        chosen = rng.choice(diverse)
    else:
        from pvpoke_party_selection_practice import MissingPracticeBand
        try:
            chosen = practice_pick(diverse, id_to_row, qualified)
        except MissingPracticeBand:
            if practice_recover is None or fixed_ids:
                raise

            def verify(roster):
                if not complete_and_countered(roster):
                    return None
                loss, metrics = evaluate_cpu_team(
                    roster, meta_ids=meta_ids, weights=weights, matrix=matrix,
                    id_to_row=id_to_row, species=species, role_profiles=role_profiles,
                    active_shields=active_shields, focus_ids=focus_ids, focus_weights=focus_weights)
                if (not absolute_quality(metrics) or loss > best_loss + .14
                        or metrics["d0"] > best_d0 + .08
                        or metrics["max_shared_weak"] > max(2, best_weak)):
                    return None
                return loss, tuple(sorted(roster)), roster, metrics

            chosen = practice_recover(pool, verify)
            if chosen is None:
                raise
    return [chosen[2]], chosen[3], notice


def generate_cpu_roster(mode, player_public_six, manual_six, *, rng, rate_matchups=None,
                        simulate_matrix=None, game_data, fixed_cpu_inputs=(), practice_pick=None, practice_recover=None):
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
        species=game_data["species"], rng=rng, focus_rows=public_opponents, practice_pick=practice_pick,
        practice_recover=practice_recover,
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


def _quick_saved_roster(entry, get_party, **game_data):
    if not isinstance(entry, dict) or set(entry) != {"id", "revision"}:
        raise BattleRequestError(400, "保存編成と版を指定してください")
    pid, revision = entry["id"], entry["revision"]
    if (not isinstance(pid, str) or not 1 <= len(pid) <= 64
            or type(revision) is not int or not 1 <= revision <= 2**53-1):
        raise BattleRequestError(400, "保存編成と版を指定してください")
    try:
        rows = saved_party(get_party, pid, revision).get("members")
    except BattleRequestError as error:
        if error.status == 404:
            raise BattleRequestError(409, "保存編成が変更されました。再接続して選び直してください") from error
        raise
    if not isinstance(rows, list) or len(rows) != 3 or any(not isinstance(row, dict) for row in rows):
        raise BattleRequestError(422, "保存した相手の編成は3体必要です")
    fields = ("species", *MOVE_FIELDS, "atk", "def", "hp", "level_override")
    return prepare_free_roster([{k: row[k] for k in fields if k in row} for row in rows],
                               size=3, label="CPUの3体", **game_data)


def setup_quick_rosters(payload, get_party, **game_data):
    sources = {"opponent_members", "opponent_saved", "opponent_saved_draw"}
    if payload.get("quick_three") is not True or not (
            {"quick_three", "own_members"} <= payload.keys() <= {"quick_three", "own_members"} | sources):
        raise BattleRequestError(400, "Invalid quick battle setup")
    if len(sources & payload.keys()) > 1:
        raise BattleRequestError(400, "相手の編成方法を1つ選んでください")
    own = prepare_free_roster(payload["own_members"], size=3, label="自分の3体", **game_data)
    if "opponent_saved" in payload:
        cpu = _quick_saved_roster(payload["opponent_saved"], get_party, **game_data)
    elif "opponent_saved_draw" in payload:
        draw = payload["opponent_saved_draw"]
        if not isinstance(draw, dict) or set(draw) != {"candidates", "seed"}:
            raise BattleRequestError(400, "抽選条件が不正です")
        entries, seed = draw["candidates"], draw["seed"]
        if (not isinstance(entries, list) or not 1 <= len(entries) <= 32
                or type(seed) is not int or not 0 <= seed <= 0xffffffff):
            raise BattleRequestError(400, "抽選条件が不正です")
        rosters = {}
        for entry in entries:
            roster = _quick_saved_roster(entry, get_party, **game_data)
            if entry["id"] in rosters:
                raise BattleRequestError(400, "抽選候補が重複しています")
            rosters[entry["id"]] = roster
        chosen = min(rosters, key=lambda pid: (sha256(
            json.dumps(["saved-3v3-v1", seed, pid], separators=(",", ":")).encode("ascii")
        ).digest(), pid))
        cpu = rosters[chosen]
    else:
        cpu = prepare_free_roster(payload.get("opponent_members", public_cards(own)),
                                  size=3, label="CPUの3体", **game_data)
    return own, cpu


def setup_rosters(payload, get_party, *, rate_matchups=None, simulate_matrix=None, **game_data):
    mode = cpu_mode(payload)
    own = saved_party(get_party, payload["party_id"], payload.get("party_revision")) if "party_id" in payload else None
    opponent_id = payload.get("opponent_party_id")
    opponent = (
        saved_party(get_party, opponent_id, payload.get("opponent_party_revision"))
        if opponent_id is not None and (own is None or opponent_id != payload.get("party_id"))
        else own
    )
    if opponent_id is not None and opponent is own and "opponent_party_revision" in payload:
        if own["revision"] != payload["opponent_party_revision"]:
            raise BattleRequestError(409, "保存された相手パーティが更新されました。再選択してください")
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


def public_observation(view, fast_timing=(), hit_effects=()):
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
        for field in ("disguise", "gulp_form"):
            if field in row:
                member[field] = row[field]
        member["charged_moves"] = [
            {**pick(move, "move_id energy_cost"),
             **({"swipe_profile": move["swipe_profile"]} if "swipe_profile" in move else {})}
            for move in row["charged_moves"]
        ]
        team.append(member)
    event_fields = ("seq", "turn", "kind", "actor", "species",
                    "move_id", "shielded", "previous_species", "forced", "by_move", "disguise")
    enemy_out = {**pick(opponent, "active_species shields"),
                 "revealed": [{**pick(row, "species fainted hp_bucket_5pct seen_moves"),
                               **({"disguise": row["disguise"]} if "disguise" in row else {})}
                              for row in opponent["revealed"]]}
    for field in ("active_disguise", "active_gulp_form"):
        if field in opponent:
            enemy_out[field] = opponent[field]
    public_events = [{key: row[key] for key in event_fields if key in row}
                     for row in view["recent_events"]]
    targets = {"self": {row["species"] for row in own["team"]},
               "opponent": {row["species"] for row in opponent["revealed"]}}
    hits = {event["seq"]: event for event in public_events
            if event["kind"] in ("fast", "charged") and event.get("shielded") is False}
    if isinstance(hit_effects, (list, tuple)):
        for label in hit_effects[:24]:
            if type(label) is not dict or type(label.get("seq")) is not int:
                continue
            event = hits.get(label["seq"])
            target = label.get("target_species")
            effect = label.get("effect")
            if not event or event["actor"] not in ("self", "opponent") or type(target) is not str or effect not in ("super", "resisted"):
                continue
            defender = "opponent" if event["actor"] == "self" else "self"
            if target in targets[defender]:
                event["ui_hit_effect"] = {"target_species": target, "kind": effect}
    turn = view["turn"]
    charged_prev_turn = (
        view["phase"] == "turn"
        and type(turn) is int
        and any(
            event.get("kind") == "charged" and event.get("turn") == turn - 1
            for event in public_events
        )
    )
    fast_rows = []
    for row in fast_timing:
        item = pick(row, "actor turns left started_turn")
        # Battle.js resolves any floating fast attack on the immediate post-charge turn.
        if charged_prev_turn and type(item.get("started_turn")) is int and item["started_turn"] < turn:
            item["left"] = 1
        fast_rows.append(item)
    return {**base, **pick(view, "turn elapsed_ms"),
            "own": {**pick(own, "active_slot shields switch_timer_ms"), "team": team},
            "opponent": enemy_out,
            "fast_timing": fast_rows,
            "recent_events": public_events}


def _public_enemy_has_disguise(observation):
    enemy = (observation or {}).get("opponent", {})
    return (enemy.get("active_species") == "mimikyu" or
            any(row.get("species") == "mimikyu" for row in enemy.get("revealed", [])))


from pvpoke_model_timeline_projection import ModelTimelineCapture


@dataclass
class BattleSession:
    scope: str
    environment: SixToThreeEnvironment | QuickPracticeEnvironment
    observation: dict | None
    expires_at: float
    disguise_model: str | None
    make_environment: object = None
    roster_notice: str | None = None
    seed: int = 0
    quick: bool = False
    fixed_replay: object | None = field(default=None, repr=False)
    master_files: ExitStack | None = field(default=None, repr=False)
    exercise_opening: dict | None = field(default=None, repr=False)
    exercise_result: dict | None = None
    selection: str | None = None
    review_actions: list = field(default_factory=list)
    model_capture: object | None = field(default=None, repr=False)
    model_timeline: dict | None = field(default=None, repr=False)
    model_timeline_revision: int | None = field(default=None, repr=False)
    review_result: dict | None = None
    scenario_result: dict | None = None
    revision: int = 0
    status: str = "select_three"
    result: dict | None = None
    practice_save: str | None = None
    lock: Lock = field(default_factory=Lock)
    timer: Timer | None = None
    closed: bool = False
    terminal_public_disguise: bool = False
    set_games: list | None = None

    def reset_model_capture(self):
        self.model_capture = ModelTimelineCapture() if not self.fixed_replay else None
        self.model_timeline = None
        self.model_timeline_revision = None
        self.observe_model()

    def observe_model(self):
        if self.model_capture is not None and self.observation and self.observation.get("schema") == SCHEMA:
            self.model_capture.observe(self.observation)

    def finish_model_capture(self):
        capture = self.model_capture
        self.model_capture = None
        if capture is None or not capture.valid or self.status != "terminated":
            return
        # This is the same accepted worker, still alive before close. Only the
        # emitted event array crosses into the projector. Never publish raw
        # privateReplay (seed, unrevealed information or exact hidden state).
        try:
            replay = self.environment.private_replay()
            replay = replay.get("battle", replay)
            outcome = replay.get("result", {})
            if (outcome.get("terminated") is not True or outcome.get("outcome") != self.result["outcome"] or
                    replay.get("state", {}).get("turn") != self.result["turns"] + 1):
                return
            self.model_timeline = capture.finish(self.result, replay.get("events"))
            if self.model_timeline is not None:
                self.model_timeline_revision = self.revision
        except Exception:
            self.model_timeline = None
            self.model_timeline_revision = None

    def set_summary(self):
        if self.set_games is None:
            return {}
        wins = sum(game["outcome"] == "self_ko_win" for game in self.set_games)
        losses = sum(game["outcome"] == "opponent_ko_win" for game in self.set_games)
        complete = max(wins, losses) == 2
        decided = self.result and self.result["outcome"] in ("self_ko_win", "opponent_ko_win")
        return {"best_of_three": {"wins": wins, "losses": losses, "complete": complete,
                                  "game": len(self.set_games) + int(not decided),
                                  "games": deepcopy(self.set_games)}}

    def reset_exercise(self):
        self.exercise_opening = self.observation if hasattr(self.fixed_replay, "observe") else None
        self.exercise_result = None

    def save_practice_result(self, battle_id):
        if (self.status == "terminated" and self.practice_save not in ("saved", "conflict")
                and self.fixed_replay and self.fixed_replay.mode == "saved_tactical_replay"
                and self.result and self.result.get("outcome") in
                    ("self_ko_win", "opponent_ko_win", "simultaneous_ko")):
            self.practice_save = self.fixed_replay.save_completion(
                battle_id, self.revision, self.result["outcome"])

    def snapshot(self, battle_id):
        disguise_model = self.disguise_model
        if self.quick and (_public_enemy_has_disguise(self.observation) or
                (self.status in ("terminated", "truncated") and self.terminal_public_disguise)):
            # Only preserve metadata already public during the match. At KO or
            # timeout the worker no longer supplies an observation; never
            # inspect its private terminal state to recover the label.
            disguise_model = DISGUISE_MODEL
        return {"schema": SESSION_SCHEMA, "battle_id": battle_id, "revision": self.revision,
                **({"disguise_model": disguise_model} if disguise_model else {}),
                **({"roster_notice": self.roster_notice} if self.roster_notice else {}),
                **({"mode": self.fixed_replay.mode, "tactical_source": self.fixed_replay.source}
                   if self.fixed_replay else {"mode": "quick_three"} if self.quick else {}),
                **({"exercise_result": deepcopy(self.exercise_result)} if self.exercise_result else {}),
                **({"practice_save": self.practice_save} if self.practice_save else {}),
                **({"exercise_id": self.fixed_replay.problem_id}
                   if self.fixed_replay and self.fixed_replay.mode in ("fixed_tactical_lesson", "generated_shield") else {}),
                **({"tactical_data": self.fixed_replay.public_provenance}
                   if self.fixed_replay and self.fixed_replay.mode == "generated_shield" else {}),
                **self.set_summary(),
                "status": self.status, "observation": deepcopy(self.observation),
                "result": deepcopy(self.result)}


def quick_gamemaster_bytes(game_master):
    """Bound the server-resolved document, preserving the roster validator's data."""
    if type(game_master) is not dict:
        raise BattleRequestError(503, "Quick battle game data unavailable")
    content = io.BytesIO()
    for part in json.JSONEncoder(ensure_ascii=False, separators=(",", ":"), allow_nan=False).iterencode(game_master):
        data = part.encode("utf-8")
        if content.tell() + len(data) > MAX_QUICK_GAMEMASTER_BYTES:
            raise BattleRequestError(503, "Quick battle game data exceeds size limit")
        content.write(data)
    if not content.tell():
        raise BattleRequestError(503, "Quick battle game data unavailable")
    return content.getvalue()


@contextmanager
def stage_fixed_gamemaster(content, *, prefix="pokemoniv-task86-"):
    with TemporaryDirectory(prefix=prefix) as directory:
        path = Path(directory) / "gamemaster.json"
        path.write_bytes(content)
        del content  # Do not retain an extra in-memory snapshot for the session lifetime.
        path.chmod(0o400)
        yield path


class BattleSessions:
    def __init__(self, *, capacity=2, idle_seconds=600):
        self._sessions = {}
        self._lock = Lock()
        self._capacity = capacity
        self._idle_seconds = idle_seconds

    def start(self, scope, gamemaster, own, opponent, chosen, *, ordered_selection=False, roster_notice=None,
              quick=False, fixed_replay=None, quick_game_master=None, practice_seed=None, best_of_three=False):
        if fixed_replay is not None and (not quick or gamemaster is not None or quick_game_master is not None):
            raise ValueError("A fixed replay requires pinned quick practice")
        if fixed_replay is None and quick != (quick_game_master is not None):
            raise ValueError("Quick practice requires a server game-data snapshot")
        with self._lock, ExitStack() as files:
            if len(self._sessions) >= self._capacity:
                raise BattleRequestError(503, "All battle slots are occupied")
            preview = [{key: row[key] for key in ("species", "roster_clause_id")} for row in opponent]
            if ordered_selection:
                for item, row in zip(preview, opponent):
                    item["known_moves"] = [row[key] for key in MOVE_FIELDS if row[key]]
            active_master = gamemaster
            if fixed_replay:
                active_master = files.enter_context(stage_fixed_gamemaster(fixed_replay.gamemaster))
            elif quick:
                active_master = files.enter_context(stage_fixed_gamemaster(
                    quick_gamemaster_bytes(quick_game_master), prefix="pokemoniv-quick-three-"))
            def make_environment():
                if quick:
                    environment_type = getattr(fixed_replay, "environment_type", QuickPracticeEnvironment)
                    return environment_type(active_master, own, opponent, ruleset_id=RULESET)
                return PracticeSelection(
                    gamemaster, own, preview, opponent, chosen, chosen[0], ruleset_id=RULESET,
                    ordered_selection=ordered_selection, web_ui=True)
            environment = make_environment()
            seed = secrets.randbits(32) if practice_seed is None else practice_seed
            try:
                if fixed_replay:
                    view = fixed_replay.restore(environment)
                else:
                    view, _ = environment.reset(seed=seed)
                if view is None:
                    raise BattleRequestError(422, "Quick battle roster is unsupported")
                observation = public_observation(view, environment.ui_fast_timing(), environment.ui_hit_effects())
            except Exception:
                environment.close()
                raise
            battle_id = secrets.token_urlsafe(24)
            # Both rosters of six are public; in quick practice only the user's
            # roster is known at start. Opponent disclosure comes from its view.
            known_roster = own if quick else own + opponent
            disguise_model = DISGUISE_MODEL if any(row["species"] == "mimikyu" for row in known_roster) else None
            session = BattleSession(scope, environment, observation,
                                    monotonic() + self._idle_seconds, disguise_model,
                                    make_environment=make_environment,
                                    roster_notice=roster_notice, seed=seed, quick=quick, fixed_replay=fixed_replay,
                                    status="battle" if quick else "select_three",
                                    selection="quick" if quick else None,
                                    set_games=[] if best_of_three else None)
            session.reset_exercise()
            session.reset_model_capture()
            try:
                self._schedule_expiry(battle_id, session, self._idle_seconds)
            except RuntimeError:
                environment.close()
                raise
            if quick:
                session.master_files = files.pop_all()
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
            with session.master_files or ExitStack():
                session.environment.close()
        finally:
            with self._lock:
                del self._sessions[battle_id]

    def operate(self, scope, operation, payload):
        fields = {"battle_id", "revision", "action"} if operation == "step" else {"battle_id"}
        if operation in ("rematch", "restart", "review", "scenario-review"):
            fields = {"battle_id", "revision"}
        if operation == "scenario-review":
            fields |= {"include_hypothetical"}
        same_selection = operation == "rematch" and "same_selection" in payload
        if same_selection:
            if payload["same_selection"] is not True:
                raise BattleRequestError(400, "Invalid rematch selection")
            fields |= {"same_selection"}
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
                session.save_practice_result(battle_id)
                if session.practice_save == "conflict":
                    raise BattleRequestError(409, "Conflicting saved practice result")
                if session.practice_save == "unavailable":
                    raise BattleRequestError(409, "Saved practice result is awaiting storage")
                self._remove(battle_id, session)
                return {"battle_id": battle_id, "closed": True}
            try:
                if session.fixed_replay and (
                    (operation == "rematch" and getattr(session.fixed_replay, "supports_rematch", True) is not True)
                    or operation in ("review", "scenario-review") or
                    (operation == "restart" and getattr(session.fixed_replay, "supports_active_restart", False) is not True)
                ):
                    raise BattleRequestError(409, "Ordinary battle operations are unavailable for tactical replays")
                if operation == "step":
                    self._step(session, payload["revision"], payload["action"])
                elif operation == "review":
                    if type(payload["revision"]) is not int:
                        raise BattleRequestError(400, "Invalid battle revision")
                    if payload["revision"] != session.revision or session.status != "terminated":
                        raise BattleRequestError(409, "Review requires the current KO result")
                    if session.review_result is None:
                        session.review_result = (
                            session.environment.practice_review(
                                session.selection, session.review_actions, session.result, session.seed,
                                **({"allow_loaded_cramorant_switches": True}
                                   if session.quick and session.master_files is not None else {}))
                            if session.selection and 0 < len(session.review_actions) <= 900
                            else {"status": "unverified"}
                        )
                    report = deepcopy(session.review_result)
                    # The new position-specific note needs the same immutable game
                    # snapshot as the accepted match, not the shared 6-to-3 data path.
                    if not session.quick or session.master_files is None:
                        report.pop("disguise_advice", None)
                    # Only the same authenticated, current, verified terminal
                    # session can return its sanitized model projection.
                    report.pop("model_timeline", None)
                    if (report.get("status") == "complete" and session.model_timeline_revision == session.revision and
                            session.model_timeline is not None):
                        report["model_timeline"] = deepcopy(session.model_timeline)
                    return report
                elif operation == "scenario-review":
                    if payload["include_hypothetical"] is not True or type(payload["revision"]) is not int:
                        raise BattleRequestError(400, "Explicit hypothetical review consent required")
                    if payload["revision"] != session.revision or session.status != "terminated":
                        raise BattleRequestError(409, "Scenario review requires the current KO result")
                    if session.scenario_result is None:
                        session.scenario_result = (
                            session.environment.practice_scenarios(session.selection, session.review_actions,
                                                                  session.result, session.seed)
                            if session.selection and 0 < len(session.review_actions) <= 900
                            else {"status": "unverified"}
                        )
                    return deepcopy(session.scenario_result)
                elif operation == "restart":
                    self._restart(session, payload["revision"])
                elif operation == "rematch":
                    if type(payload["revision"]) is not int:
                        raise BattleRequestError(400, "Invalid battle revision")
                    if payload["revision"] != session.revision or session.status not in ("terminated", "truncated"):
                        raise BattleRequestError(409, "Rematch requires the current finished match")
                    if session.set_summary().get("best_of_three", {}).get("complete"):
                        raise BattleRequestError(409, "The set has ended")
                    if same_selection and (session.quick or session.set_games is not None or not session.selection):
                        raise BattleRequestError(409, "Same-selection rematch requires a single six-to-three match")
                    session.save_practice_result(battle_id)
                    if session.practice_save == "conflict":
                        raise BattleRequestError(409, "Conflicting saved practice result")
                    if session.practice_save == "unavailable":
                        raise BattleRequestError(409, "Saved practice result is awaiting storage")
                    if session.fixed_replay:
                        view = session.fixed_replay.restore(session.environment)
                    else:
                        view, _ = session.environment.reset(seed=session.seed)
                        if same_selection:
                            view, _, terminated, truncated, _ = session.environment.step(session.selection)
                            if terminated or truncated or view is None or view.get("phase") != "turn":
                                session.environment.close()
                                raise BattleRequestError(503, "Could not restore the previous selection")
                    session.observation = public_observation(view, session.environment.ui_fast_timing(), session.environment.ui_hit_effects())
                    session.revision += 1
                    session.status = "battle" if session.quick or same_selection else "select_three"
                    session.result = None
                    session.terminal_public_disguise = False
                    session.practice_save = None
                    if not same_selection:
                        session.selection = "quick" if session.quick else None
                    session.review_actions.clear()
                    session.review_result = None
                    session.scenario_result = None
                    session.reset_exercise()
                    session.reset_model_capture()
            finally:
                session.expires_at = monotonic() + self._idle_seconds
            session.save_practice_result(battle_id)
            return session.snapshot(battle_id)
        finally:
            session.lock.release()

    @staticmethod
    def _restart(session, revision):
        if type(revision) is not int or revision < 0:
            raise BattleRequestError(400, "Invalid battle revision")
        if revision != session.revision or session.status != "battle" or not session.selection:
            raise BattleRequestError(409, "Restart requires the current active match")
        # Stage a new worker before retiring the active one. Only server-recorded
        # lineups/selection and the original seed enter a fresh simulation.
        fresh = session.make_environment()
        try:
            # A fixed lesson may stage its explicitly opted-in opening. Its comparison
            # is copied too, so a failed restore cannot change the active verdict.
            fixed = copy(session.fixed_replay) if session.fixed_replay else None
            view = fixed.restore(fresh) if fixed else fresh.reset(seed=session.seed)[0]
            if not session.quick:
                view, _, terminated, truncated, _ = fresh.step(session.selection)
                if terminated or truncated:
                    raise ValueError("Could not restart the selected battle")
            if view is None or view.get("phase") != "turn":
                raise ValueError("Restart did not produce an opening turn")
            observation = public_observation(view, fresh.ui_fast_timing(), fresh.ui_hit_effects())
        except Exception as error:
            fresh.close()
            raise BattleRequestError(503, "Could not restart the selected battle") from error
        old = session.environment
        session.environment = fresh
        session.observation = observation
        session.revision += 1
        session.result = None
        session.terminal_public_disguise = False
        session.review_actions.clear()
        session.review_result = None
        session.scenario_result = None
        session.reset_model_capture()
        if fixed:
            session.fixed_replay = fixed
            session.reset_exercise()
        old.close()

    @staticmethod
    def _step(session, revision, action):
        if type(revision) is not int or revision < 0 or type(action) is not str:
            raise BattleRequestError(400, "Invalid battle action or revision")
        if revision != session.revision or session.observation is None:
            raise BattleRequestError(409, "Battle revision has changed or battle has ended")
        swipe = re.fullmatch(r"(charge_[0-2]):(0|[1-9]|1[0-9]|2[0-4])", action)
        decision = swipe[1] if swipe else action
        if decision not in session.observation["legal_actions"]:
            raise BattleRequestError(422, "Action is not legal for the current decision")
        if swipe:
            own = session.observation["own"]
            learned = own["team"][own["active_slot"]]["charged_moves"]
            if not learned[int(decision[-1])].get("swipe_profile"):
                raise BattleRequestError(422, "Swipe practice is not calibrated for this move")
        if session.status == "select_three":
            session.selection = action
        elif len(session.review_actions) <= 900:
            session.review_actions.append(action)
        session.revision += 1
        previous = session.observation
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
                if session.set_games is not None and outcome in ("self_ko_win", "opponent_ko_win"):
                    session.set_games.append({**session.result, "own_species": [row["species"] for row in previous["own"]["team"]]})
                session.terminal_public_disguise = session.quick and _public_enemy_has_disguise(previous)
                session.finish_model_capture()
                session.observation = None
                session.environment.close()
            else:
                session.observation = public_observation(view, session.environment.ui_fast_timing(), session.environment.ui_hit_effects())
                session.status = "battle"
                session.observe_model()
            if session.exercise_opening is not None:
                session.exercise_result = session.fixed_replay.observe(session.exercise_opening, previous, session.observation)
                if session.exercise_result is not None:
                    session.exercise_opening = None
        except Exception as error:
            # A step may have advanced before the transport failed. Discard the
            # worker and never retry the action against an uncertain state.
            session.observation = None
            session.status = "unavailable"
            session.result = None
            session.model_capture = None
            session.model_timeline = None
            session.model_timeline_revision = None
            session.environment.close()
            logging.warning("Team battle step failed: %s", type(error).__name__)
            raise BattleRequestError(503, "Battle worker unavailable") from error
