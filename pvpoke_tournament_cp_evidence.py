"""Bounded, local Great League opponent CP evidence; never a claimed actual IV build.

Only aggregate static ratings leave this module's analysis response. The
enumerator includes every compatible IV/PL under the declared battle domain;
the engine sees a deterministic, non-random sample and no private identifiers.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import product
import math
import re
from time import monotonic

from pvpoke_batch_v2 import charged_move_pool, valid_charged_pair
from pvpoke_mega import compute_cp, is_mega_form


API_PATH = "/api/tournament/cp-matchups"
METHOD = "cp_consistent_static_rating_sample_v1"
CP_CAP = 1500
MAX_LEVEL = 50
MAX_PAIRS = 12
MAX_OPPONENT_SLOTS = 72
MAX_REQUEST_BYTES = 24_000
SAMPLE_LIMIT = 5
SHIELDS = ((0, 0), (1, 1), (2, 2))
ENGINE_TIMEOUT = 2.5
# A future condition must not start after the shared deadline.
COMPUTE_BUDGET = 8.0
SID = re.compile(r"[a-z0-9_][a-z0-9_-]{0,79}\Z")
MOVE = re.compile(r"[A-Z0-9_]{1,100}\Z")
OWN_FIELDS = frozenset(("species", "fast", "charged1", "charged2", "atk", "def", "hp", "level"))
OPP_FIELDS = frozenset(("species", "fast", "charged1", "charged2", "cp"))


@dataclass(frozen=True, slots=True)
class CPCandidate:
    level: float
    attack: int
    defense: int
    stamina: int


def _level(level, cap=MAX_LEVEL):
    return (type(level) in (int, float) and 1 <= level <= cap
            and math.isfinite(level) and int(level * 2) == level * 2)


def _row(raw, fields):
    if raw is None:
        return True
    if type(raw) is not dict or raw.keys() != fields:
        return False
    if type(raw["species"]) is not str or not SID.fullmatch(raw["species"]):
        return False
    if any(raw[key] not in (None, "") and (type(raw[key]) is not str or not MOVE.fullmatch(raw[key]))
           for key in ("fast", "charged1", "charged2")):
        return False
    if fields == OPP_FIELDS:
        return raw["cp"] is None or type(raw["cp"]) is int and 10 <= raw["cp"] <= 99999
    return ((raw["level"] is None or _level(raw["level"], 55))
            and all(raw[k] is None or type(raw[k]) is int and 0 <= raw[k] <= 15
                    for k in ("atk", "def", "hp")))


def validate(payload):
    """Reject malformed worker requests before touching a compute slot."""
    if type(payload) is not dict or set(payload) != {"own", "opponents", "pairs"}:
        raise ValueError("Invalid tournament CP evidence shape")
    own, opponents, pairs = (payload[k] for k in ("own", "opponents", "pairs"))
    if (type(own) is not list or not 1 <= len(own) <= 6 or not all(_row(v, OWN_FIELDS) for v in own)
            or type(opponents) is not list or not 1 <= len(opponents) <= MAX_OPPONENT_SLOTS
            or not all(_row(v, OPP_FIELDS) for v in opponents)
            or type(pairs) is not list or not 1 <= len(pairs) <= MAX_PAIRS):
        raise ValueError("Invalid tournament CP evidence input")
    keys = set()
    for pair in pairs:
        if (type(pair) not in (list, tuple) or len(pair) != 2
                or any(type(v) is not int for v in pair)
                or not 0 <= pair[0] < len(own) or not 0 <= pair[1] < len(opponents)
                or tuple(pair) in keys):
            raise ValueError("Invalid or duplicate tournament matchup")
        keys.add(tuple(pair))


def _stats(raw):
    stats = raw.get("baseStats", {})
    return (tuple(stats[k] for k in ("atk", "def", "hp"))
            if isinstance(stats, dict) and all(type(stats.get(k)) in (int, float)
            and 0 < stats[k] <= 10000 for k in ("atk", "def", "hp")) else None)


def _bounds(raw):
    low, high = raw.get("levelFloor", 1), raw.get("levelCap", MAX_LEVEL)
    if not _level(low, 55) or not _level(high, 55):
        return None
    return (int(low * 2), min(int(high * 2), MAX_LEVEL * 2))


def _form(sid, species):
    raw = species.get(sid)
    # Explicit catalog form only. Special changing forms need a separate
    # matchup contract; never substitute the base/form's numbers.
    if (not isinstance(raw, dict) or is_mega_form(sid) or "mega" in (raw.get("tags") or ())
            or sid.startswith(("minior", "mimikyu", "cramorant")) or raw.get("formChange")):
        return None
    return raw


def enumerate_cp_candidates(species_id, observed_cp, species, cpms):
    """Return all IV/half-level matches for exact registered form, PL1–50.

    No Best Buddy or unknown level-boost assumption. No acquisition/IV-floor
    assumption beyond known catalog level bounds. Each binary search compares
    floor CP using the same operation order as the repository's CP function.
    """
    raw = _form(species_id, species)
    stats = _stats(raw) if raw is not None else None
    bounds = _bounds(raw) if raw is not None else None
    if (stats is None or bounds is None or type(observed_cp) is not int
            or not 10 <= observed_cp <= CP_CAP):
        return ()
    lower, upper = bounds
    if lower > upper:
        return ()
    if len(cpms) < upper - 1:
        raise ValueError("Incomplete CPM table")
    all_cpms = cpms[lower - 2:upper - 1]
    if (any(type(x) not in (int, float) or not math.isfinite(x) or not 0 < x < 2 for x in all_cpms)
            or any(a >= b for a, b in zip(all_cpms, all_cpms[1:]))):
        raise ValueError("Invalid CPM table")
    squared = tuple(cpm ** 2 for cpm in all_cpms)
    roots_def = tuple(math.sqrt(stats[1] + x) for x in range(16))
    roots_hp = tuple(math.sqrt(stats[2] + x) for x in range(16))
    found = []
    for atk, defn, hp in product(range(16), repeat=3):
        factor = (stats[0] + atk) * roots_def[defn] * roots_hp[hp]
        def cp_at(cpm_sq):
            return max(10, math.floor(factor * cpm_sq / 10.0))
        first = bisect_left(squared, observed_cp, key=cp_at)
        if first == len(squared) or cp_at(squared[first]) != observed_cp:
            continue
        end = bisect_right(squared, observed_cp, lo=first, key=cp_at)
        found.extend(CPCandidate((lower + i) / 2.0, atk, defn, hp) for i in range(first, end))
    return tuple(sorted(found, key=lambda c: (c.level, c.attack, c.defense, c.stamina)))


def _sample(candidates, stats, cpms):
    """Stable coverage of attack / defense / HP extremes, not a frequency sample."""
    if len(candidates) <= SAMPLE_LIMIT:
        return candidates
    def effective(c):
        cpm = cpms[int(c.level * 2) - 2]
        return ((stats[0] + c.attack) * cpm, (stats[1] + c.defense) * cpm,
                math.floor((stats[2] + c.stamina) * cpm))
    facts = [(effective(c), c) for c in candidates]
    key_atk = lambda row: row[0][0]
    key_def = lambda row: row[0][1]
    key_hp = lambda row: row[0][2]
    indexes = (min(facts, key=key_atk), max(facts, key=key_atk),
               max(facts, key=key_def), max(facts, key=key_hp),
               facts[len(facts)//2])
    result = list(dict.fromkeys(c for _, c in indexes))
    for c in candidates:
        if len(result) == SAMPLE_LIMIT:
            break
        if c not in result:
            result.append(c)
    return tuple(result)


def _moves(row, raw):
    fast, first, second = (row[k] or "" for k in ("fast", "charged1", "charged2"))
    return (fast, first, second) if (fast in raw.get("fastMoves", ())
            and valid_charged_pair(first, second, charged_move_pool(raw, cp_cap=CP_CAP))) else None


def _prepared(row, moves, candidate, cp):
    return dict(species=row["species"], fast=moves[0], charged1=moves[1], charged2=moves[2],
                atk=candidate.attack, hp=candidate.stamina, **{"def": candidate.defense},
                level=candidate.level, cp=cp)


def _owner_build(row, species, cpms):
    if row is None or any(row[k] is None for k in ("atk", "def", "hp", "level")):
        return None, "missing_own_build"
    raw = _form(row["species"], species)
    if raw is None:
        return None, "unsupported_form"
    bounds = _bounds(raw)
    if _stats(raw) is None or bounds is None:
        return None, "unsupported_stats"
    level = row["level"]
    if not bounds[0] <= level * 2 <= bounds[1]:
        return None, "own_level_outside_rules"
    moves = _moves(row, raw)
    if moves is None:
        return None, "missing_moves"
    candidate = CPCandidate(level, row["atk"], row["def"], row["hp"])
    cp = compute_cp(raw["baseStats"], dict(attack=row["atk"], defense=row["def"], hp=row["hp"]), level, cpms)
    if cp > CP_CAP:
        return None, "cp_outside_league"
    return _prepared(row, moves, candidate, cp), None


def _opponent_builds(row, species, cpms, cache):
    if row is None or row["cp"] is None:
        return 0, (), "missing_cp"
    if row["cp"] > CP_CAP:
        return 0, (), "cp_outside_league"
    raw = _form(row["species"], species)
    if raw is None:
        return 0, (), "unsupported_form"
    stats = _stats(raw)
    if stats is None or _bounds(raw) is None:
        return 0, (), "unsupported_stats"
    key = row["species"], row["cp"]
    if key not in cache:
        all_candidates = enumerate_cp_candidates(*key, species, cpms)
        cache[key] = len(all_candidates), _sample(all_candidates, stats, cpms)
    count, sampled = cache[key]
    if not count:
        return 0, (), "no_cp_match"
    moves = _moves(row, raw)
    if moves is None:
        return count, (), "missing_moves"
    return count, tuple(_prepared(row, moves, c, row["cp"]) for c in sampled), None


def build_matchup_evidence(*, own, opponents, pairs, species, cpms, simulate, deadline=None):
    """Return anonymous rating counts from at most three batched native calls.

    Callback receives exact prepared rows, shields; returns only a contiguous
    rectangular numeric 0..1000 matrix. Failed/partial results never become
    inferred outcomes. The worker owns the callback timeout and lease.
    """
    validate(dict(own=own, opponents=opponents, pairs=pairs))
    deadline = monotonic() + COMPUTE_BUDGET if deadline is None else deadline
    own_cache, enemy_cache, candidate_cache, rows = {}, {}, {}, []
    matrix_left, matrix_right, offsets_left, offsets_right, pending = [], [], {}, {}, []
    for left, right in pairs:
        if left not in own_cache:
            own_cache[left] = _owner_build(own[left], species, cpms)
        if right not in enemy_cache:
            enemy_cache[right] = _opponent_builds(opponents[right], species, cpms, candidate_cache)
        own_build, own_reason = own_cache[left]
        count, builds, enemy_reason = enemy_cache[right]
        row = dict(own_slot=left, opponent_index=right, status="uncomputed",
                   reason=own_reason or enemy_reason or "compute_unavailable",
                   candidate_count=count, sampled_count=0, conditions=[])
        rows.append(row)
        if own_build is None or not builds:
            continue
        if left not in offsets_left:
            offsets_left[left] = len(matrix_left)
            matrix_left.append(own_build)
        if right not in offsets_right:
            offsets_right[right] = len(matrix_right)
            matrix_right.extend(builds)
        pending.append((row, offsets_left[left], offsets_right[right], len(builds)))
        row["sampled_count"] = len(builds)
    if pending:
        for a, b in SHIELDS:
            if monotonic() >= deadline:
                break
            try:
                matrix = simulate(matrix_left, matrix_right, (a, b))
            except (OSError, ValueError, RuntimeError, TimeoutError):
                break
            if (type(matrix) not in (list, tuple) or len(matrix) != len(matrix_left)
                    or any(type(line) not in (list, tuple) or len(line) != len(matrix_right)
                           or any(type(value) is not int or not 0 <= value <= 1000 for value in line)
                           for line in matrix)):
                break
            for row, left, right, n in pending:
                ratings = matrix[left][right:right+n]
                above, below = sum(r > 500 for r in ratings), sum(r < 500 for r in ratings)
                row["conditions"].append(dict(own_shields=a, opponent_shields=b,
                                              above_500=above, equal_500=n-above-below, below_500=below))
        for row, *_ in pending:
            if len(row["conditions"]) == len(SHIELDS):
                row.update(status="computed", reason=None)
            elif row["conditions"]:
                row["status"] = "partial"
    return dict(method=METHOD, rows=rows)
