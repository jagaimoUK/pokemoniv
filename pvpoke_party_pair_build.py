"""Bounded pair-first construction from already calculated matchup cells."""

from dataclasses import dataclass
from itertools import combinations

import pvpoke_party_core as core


BEAM_WIDTH = 24
SHARED_OPPONENT_LIMIT = 24
TWO_ALLOCATIONS = tuple((a, b) for a, b, spare in core.ALLOCATIONS if spare == 0)
WEIGHT_PRECISION = 10**9


class _WeightedCells:
    def __init__(self, weights):
        self.all = (1 << len(weights)) - 1
        groups = {}
        for position, weight in enumerate(weights):
            units = round(weight * WEIGHT_PRECISION)
            if units:
                groups[units] = groups.get(units, 0) | (1 << position)
        # Arbitrary importance values can produce hundreds of distinct weights.
        # Store those weights by binary digit to bound the number of bit counts.
        if len(groups) > 30:
            digits = {}
            for units, mask in groups.items():
                while units:
                    digit = units & -units
                    digits[digit] = digits.get(digit, 0) | mask
                    units -= digit
            groups = digits
        self.groups = tuple(groups.items())

    def weight(self, mask):
        return sum(units * (group & mask).bit_count() for units, group in self.groups)


@dataclass(frozen=True)
class _Coverage:
    wins: int = 0
    backups: int = 0
    firm: int = 0
    firm_backups: int = 0
    missing: int = 0

    def add(self, other):
        return _Coverage(
            self.wins | other.wins, self.backups | (self.wins & other.wins),
            self.firm | other.firm, self.firm_backups | (self.firm & other.firm),
            self.missing | other.missing,
        )

    def rank(self, cells):
        return (
            cells.weight(self.missing),
            cells.weight(cells.all & ~(self.wins | self.missing)),
            cells.weight(self.wins & ~(self.backups | self.missing)),
            -cells.weight(self.firm), -cells.weight(self.firm_backups),
        )


@dataclass(frozen=True)
class _Branch:
    roster: tuple
    profile: _Coverage
    rank: tuple
    focus: int = 0


def _combatant(rows):
    wins = firm = missing = 0
    for offset, rating in enumerate(rows):
        bit = 1 << offset
        if rating is None:
            missing |= bit
        elif rating > 500:
            wins |= bit
            if rating >= 550:
                firm |= bit
    return _Coverage(wins=wins, firm=firm, missing=missing)


def _opening_pairs(ids, locked, clauses, profiles, solo, cells, width):
    if len(locked) >= 2:
        options = combinations(locked, 2)
    elif locked:
        options = ((locked[0], x) for x in ids if clauses[x] != clauses[locked[0]])
    else:
        options = ((a, b) for a, b in combinations(ids, 2) if clauses[a] != clauses[b])

    seeds = []
    for a, b in options:
        first, second = profiles[a], profiles[b]
        combined = first.add(second)
        rescue_a = cells.weight(second.wins & ~(first.wins | first.missing))
        rescue_b = cells.weight(first.wins & ~(second.wins | second.missing))
        seeds.append(_Branch((a, b), combined, combined.rank(cells), min(rescue_a, rescue_b)))

    # Retain openings for broad coverage, mutual rescue, and solo strength.
    orders = (
        sorted(seeds, key=lambda x: (x.rank, -x.focus, x.roster)),
        sorted(seeds, key=lambda x: (x.rank[0], -x.focus, x.rank[1:], x.roster)),
        sorted(seeds, key=lambda x: (x.rank[0], -min(solo[a] for a in x.roster), x.rank[1:], x.roster)),
    )
    kept = {}
    seed_members = set()
    for column in zip(*orders):
        for item in column:
            pair = frozenset(clauses[x] for x in item.roster)
            if pair not in seed_members:
                kept[item.roster] = item
                seed_members.add(pair)
            if len(kept) == width:
                return list(kept.values()), len(seeds)
    # Alternative forms/IVs may still matter when there are few species pairs.
    for item in orders[0]:
        kept.setdefault(item.roster, item)
        if len(kept) == width:
            break
    return list(kept.values()), len(seeds)


def _expand(beam, ids, locked, clause, profiles, cells, depth, width):
    def order(branch):
        # Third member answers the opening's common weakness. The fourth
        # can cover the third's weakness even when the first pair already does.
        if depth in (3, 4):
            return (branch.rank[:2], -branch.focus, branch.rank[2:], branch.roster)
        return (branch.rank, branch.roster)

    next_branches = {}
    for branch in beam:
        needed = [x for x in locked if x not in branch.roster]
        used = {clause[x] for x in branch.roster}
        eligible = needed if needed else ids
        if depth == 3:
            focus = cells.all & ~(branch.profile.wins | branch.profile.missing)
        elif depth == 4:
            third = profiles[branch.roster[2]]
            focus = cells.all & ~(third.wins | third.missing)
        else:
            focus = 0
        for candidate in eligible:
            if clause[candidate] in used:
                continue
            roster = (*branch.roster, candidate)
            member = profiles[candidate]
            profile = branch.profile.add(member)
            trial = _Branch(roster, profile, profile.rank(cells), cells.weight(focus & member.wins))
            # The fourth-slot test depends on which exact card covered the
            # original pair. Later stages only depend on the roster itself.
            key = (frozenset(roster), candidate if depth == 3 else None)
            previous = next_branches.get(key)
            if previous is None or order(trial) < order(previous):
                next_branches[key] = trial

    ordered = sorted(next_branches.values(), key=order)
    kept = []
    openings = {}
    for branch in ordered:
        pair = frozenset(clause[x] for x in branch.roster[:2])
        if openings.get(pair, 0) < max(2, width // 4):
            kept.append(branch)
            openings[pair] = openings.get(pair, 0) + 1
        if len(kept) == width:
            return kept
    # A roster with two or more locks can have only one viable opening.
    for branch in ordered:
        if branch not in kept:
            kept.append(branch)
        if len(kept) == width:
            break
    return kept


def _answer_masks(roster, enemy, matrix):
    known, possible = [], []
    for enemy_shields in range(3):
        wins, maybe = [], []
        real_mask = maybe_mask = 0
        for own_shields in range(3):
            for slot, member in enumerate(roster):
                rating = core.lookup(matrix, member, enemy, (own_shields, enemy_shields))
                if rating is None:
                    maybe_mask |= 1 << slot
                elif rating > 500:
                    real_mask |= 1 << slot
            wins.append(real_mask)
            maybe.append(real_mask | maybe_mask)
        known.append(wins)
        possible.append(maybe)
    return known, possible


def _can_assign(first, second):
    for a, b in TWO_ALLOCATIONS:
        if first[a] and second[b] and (first[a] | second[b]).bit_count() >= 2:
            return True
    return False


def sample_ids(ids, weights, groups, limit):
    """Retain important forms even when their mass is split across many movesets."""
    buckets = {}
    for k in sorted(set(ids), key=lambda k: (-weights.get(k,0),k)):
        buckets.setdefault(groups.get(k,k),[]).append(k)
    order = sorted(buckets,key=lambda g: (-sum(weights.get(k,0) for k in buckets[g]),g))
    result = []
    while order and len(result)<limit:
        for g in order:
            result.append(buckets[g].pop(0))
            if len(result)==limit:
                break
        order = [g for g in order if buckets[g]]
    return result


def _shared_shields(roster, opponents, matrix, weights, clause, groups=None):
    targets = sample_ids(opponents, weights, groups or {}, SHARED_OPPONENT_LIMIT)
    masks = {x: _answer_masks(roster, x, matrix) for x in targets}
    counts = dict(covered=0, blocked=0, unknown=0)
    weighted = dict(blocked=0.0, unknown=0.0)
    issues = []
    for a, b in combinations(targets, 2):
        if clause.get(a, a) == clause.get(b, b):
            continue
        a_known, a_possible = masks[a]
        b_known, b_possible = masks[b]
        w = weights.get(a, 0) * weights.get(b, 0)
        pair_counts = dict(blocked=0, unknown=0)
        for sa, sb in TWO_ALLOCATIONS:
            if _can_assign(a_known[sa], b_known[sb]):
                counts["covered"] += 1
            else:
                status = "unknown" if _can_assign(a_possible[sa], b_possible[sb]) else "blocked"
                counts[status] += 1
                weighted[status] += w
                pair_counts[status] += 1
        if any(pair_counts.values()):
            issues.append({"opponents": [a, b], **pair_counts})
    return {
        **counts, "conditions": sum(counts.values()), "target_count": len(targets),
        "excluded_targets": len(opponents) - len(targets), "issues": issues[:8],
        "weighted_blocked": round(weighted["blocked"], 10),
        "weighted_unknown": round(weighted["unknown"], 10),
    }


def _describe(branch, shared, opponents, matrix, weights, search):
    def sort_target(row):
        return (-weights.get(row["opponent"], 0), -row["conditions"], row["opponent"])

    roster = list(branch.roster)
    pair_profiles = []
    for a, b in combinations(roster, 2):
        by_shield = []
        for shield in core.ALL_SHIELDS:
            profile = core.pair_summary(a, b, opponents, matrix, weights, shield)
            by_shield.append({
                "shield": list(shield), "balance": profile["balance"], "hole": profile["hole"],
                "coverage": profile["coverage"], "unknown_weight": profile["unknown_weight"],
            })
        pair_profiles.append({"members": [a, b], "by_shield": by_shield})
    stages = []
    for index, member in enumerate(roster[2:], start=2):
        earlier = (roster[2],) if index == 3 else roster[:index]
        targets = []
        backups = []
        for x in opponents:
            wins = reserves = 0
            for shield in core.ALL_SHIELDS:
                previous = [core.lookup(matrix, a, x, shield) for a in earlier]
                answer = core.lookup(matrix, member, x, shield)
                if answer is not None and answer > 500 and None not in previous:
                    already = sum(v > 500 for v in previous)
                    wins += already == 0
                    reserves += already == 1
            if wins:
                targets.append({"opponent": x, "conditions": wins})
            if reserves:
                backups.append({"opponent": x, "conditions": reserves})
        stages.append({"member": member, "answers": sorted(targets, key=sort_target)[:8],
                       "backups": sorted(backups, key=sort_target)[:8]})
    return {
        "roster": roster, "pairs": [roster[i:i + 2] for i in (0, 2, 4)],
        "pair_profiles": pair_profiles, "stages": stages, "shared_shields": shared, "search": search,
        "complete": branch.profile.missing == 0,
        "missing_cells": sum(core.lookup(matrix, a, b, s) is None
                             for a in roster for b in opponents for s in core.ALL_SHIELDS),
    }


def propose(ids, opponents, matrix, weights, locked, clause, *, limit=3, groups=None):
    """Return distinct static six-card hypotheses, keeping exact locked cards."""
    ids = sorted(set(ids), key=lambda x: (clause[x], x))
    candidates = set(ids)
    locked = tuple(dict.fromkeys(locked))
    opponents = tuple(dict.fromkeys(opponents))
    if not 1 <= limit <= BEAM_WIDTH or not opponents:
        raise ValueError("構築候補数または対戦相手の指定が不正です")
    if len(locked) > 6 or any(x not in candidates for x in locked):
        raise ValueError("固定枠が候補に存在しないか6体を超えています")
    locked_species = {clause[x] for x in locked}
    if len(locked_species) != len(locked):
        raise ValueError("固定枠に同種が含まれています")
    if len({clause[x] for x in ids}) < 6:
        raise ValueError("種族重複を避けて6体を組めません")
    ids = [x for x in ids if x in locked or clause[x] not in locked_species]
    cells = _WeightedCells([weights.get(x, 0) for x in opponents for _ in core.ALL_SHIELDS])
    profiles, solo = {}, {}
    for x in ids:
        rows = [core.lookup(matrix, x, o, s) for o in opponents for s in core.ALL_SHIELDS]
        profiles[x] = _combatant(rows)
        solo[x] = cells.weight(profiles[x].wins) + cells.weight(profiles[x].firm)
    beam, openings = _opening_pairs(ids, locked, clause, profiles, solo, cells, BEAM_WIDTH)
    for depth in range(3, 7):
        beam = _expand(beam, ids, locked, clause, profiles, cells, depth, BEAM_WIDTH)
    evaluated = [(x, _shared_shields(x.roster, opponents, matrix, weights, clause, groups)) for x in beam]
    evaluated.sort(key=lambda item: (
        item[0].rank[:2], item[1]["weighted_unknown"], item[1]["weighted_blocked"],
        item[0].rank[2:], item[0].roster,
    ))
    search = {"candidate_count": len(ids), "opening_pairs": openings,
              "final_rosters": len(evaluated), "opponent_count": len(opponents),
              "shield_conditions": len(core.ALL_SHIELDS), "beam_width": BEAM_WIDTH}
    # Keep the strongest static candidate. The other slots admit different
    # cores and species from the same bounded final field for dynamic checks.
    chosen = []
    species = {x: clause[x] for x in ids if x not in locked}
    chosen_species = []

    def variety(row):
        index, (branch, _) = row
        active = {species[x] for x in branch.roster if x in species}
        overlap = max((len(active & prior) for prior in chosen_species), default=0)
        return branch.rank[0], overlap, index

    while evaluated and len(chosen) < limit:
        eligible = enumerate(evaluated[:max(limit * 2, 6)])
        index, value = min(eligible, key=variety)
        chosen.append(value)
        chosen_species.append({species[x] for x in value[0].roster if x in species})
        evaluated.pop(index)
    return [_describe(branch, shared, opponents, matrix, weights, search) for branch, shared in chosen]
