"""Pure, explicit approximations for Pokémon GO show-six/pick-three.

Ratings are PvPoke Battle Ratings (0..1000), NOT probabilities. Unknown cells
must never be treated as losses. No ChatGPT-connected PvPoke tool is used.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations, permutations, product
import hashlib
import json
import math

STANDARD = (2, 2)
ALL_SHIELDS = tuple(product(range(3), repeat=2))
ALLOCATIONS = tuple(x for x in product(range(3), repeat=3) if sum(x) <= 2)
EVALUATION_VERSION = "party-static-v3"


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def combatant_id(p):
    payload = {k: p.get(k) for k in ("species", "fast", "charged1", "charged2",
                   "atk", "def", "hp", "level", "cp", "state")}
    if p.get("mega_level") is not None:
        payload["mega_level"] = p["mega_level"]
    if p.get("charged3"):
        payload["charged3"] = p["charged3"]
    return digest(payload)[:24]


def weight_rows(opponents, importance=None):
    """Deduplicate exact hypotheses; give each species group a fixed total weight."""
    importance = importance or {}
    groups = defaultdict(dict)
    for entry in opponents:
        gid = entry.get("meta_group_id") or entry["species"]
        groups[gid][entry["id"]] = entry
    if not groups:
        raise ValueError("対戦相手が空です")
    gweights = {}
    for gid in groups:
        value = importance.get(gid, 1)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError("メタ重要度は0以上の有限数です")
        gweights[gid] = value
    total = sum(gweights.values())
    if total <= 0:
        raise ValueError("メタ重要度がすべて0です")
    return {entry_id: gweights[gid] / total / len(items)
            for gid, items in groups.items() for entry_id in items}


def strength(rating, margin=50):
    return max(0.0, min(1.0, (rating - 500) / margin)) if rating is not None else None


def margin_value(rating):
    """Separate, signed, diminishing margin. Never a probability or coverage."""
    delta = rating - 500
    return delta / (100 + abs(delta))


def lookup(matrix, own, enemy, shields=STANDARD):
    return matrix.get((own, enemy, tuple(shields)))


def team_summary(team, opponents, matrix, weights, shields=STANDARD):
    """Return D0, D1 and severity with separately accounted unknown weight."""
    return _team_profile(team, opponents, matrix, weights, shields)[0]


def _team_profile(team, opponents, matrix, weights, shields=STANDARD):
    """Keep the full hole list for comparisons, not in the public payload."""
    d0 = d1 = severity = unknown = coverage = backup = margin = 0.0
    missing = []
    critical = []
    for enemy in opponents:
        w = weights.get(enemy, 0)
        vals = [lookup(matrix, own, enemy, shields) for own in team]
        if not vals or any(x is None for x in vals):
            unknown += w
            missing.append(enemy)
            continue
        vals.sort()
        best = vals[-1]
        coverage += w * strength(best)
        margin += w * margin_value(best)
        if best <= 500:
            d0 += w
            severity += w * max(0, (500 - best) / 500)
            critical.append({"opponent": enemy, "best_rating": best, "weight": w})
        elif len(vals) == 1 or vals[-2] <= 500:
            d1 += w
        else:
            # The same capped 500..550 margin as the primary answer. One
            # dominant member cannot count as its own backup.
            backup += w * strength(vals[-2])
    critical.sort(key=lambda x: (-x["weight"], x["best_rating"]))
    return {"d0": round(d0, 6), "d1": round(d1, 6),
            "severity0": round(severity, 6), "coverage": round(coverage, 6),
            "backup_coverage": round(backup, 6), "margin": round(margin, 8),
            "unknown_weight": round(unknown, 6), "missing": missing,
            # A zero-weight row still needs evidence to report a hole resolved.
            "critical": critical[:15], "complete": not missing}, critical


def pair_summary(a, b, opponents, matrix, weights, shields=STANDARD):
    rescue_ab = rescue_ba = cover = hole = unknown = 0.0
    breakers = []
    for enemy in opponents:
        w = weights.get(enemy, 0)
        ra, rb = lookup(matrix, a, enemy, shields), lookup(matrix, b, enemy, shields)
        if ra is None or rb is None:
            unknown += w
            continue
        sa, sb = strength(ra), strength(rb)
        rescue_ab += w * (1 - sa) * sb
        rescue_ba += w * (1 - sb) * sa
        cover += w * max(sa, sb)
        hole += w * (1 - sa) * (1 - sb)
        if max(ra, rb) <= 500:
            breakers.append({"opponent": enemy,
                "severity": round(w * (0.5 + 0.5 * max(0, (500 - max(ra, rb)) / 500)), 6),
                "draw_only": max(ra, rb) == 500})
    breakers.sort(key=lambda x: -x["severity"])
    return {"members": [a, b], "balance": round(math.sqrt(rescue_ab * rescue_ba), 6),
            "rescue_a_to_b": round(rescue_ab, 6), "rescue_b_to_a": round(rescue_ba, 6),
            "coverage": round(cover, 6), "hole": round(hole, 6),
            "unknown_weight": round(unknown, 6), "core_breakers": breakers[:8],
            "pressure": None, "absorb": None, "detail_status": "未計算"}


def max_matching(own, opponent, matrix, shield=STANDARD):
    """Small exact bipartite maximum matching; distinct answers are required."""
    edges = {x: [y for y in own if (r := lookup(matrix, y, x, shield)) is not None and r > 500]
             for x in opponent}
    def walk(i, taken):
        if i == len(opponent):
            return 0
        x = opponent[i]
        return max([walk(i + 1, taken)] +
                   [1 + walk(i + 1, taken | {y}) for y in edges[x] if y not in taken])
    return walk(0, frozenset())


def legal_triples(roster, *, clause=None, mega_ids=None, max_megas=None):
    if max_megas is not None:
        if isinstance(max_megas, bool) or not isinstance(max_megas, int) or not 0 <= max_megas <= 3:
            raise ValueError(f"3体選出のメガ許可数が不正です: {max_megas}")
        megas = set(mega_ids or ())
    else:
        megas = None
    for group in combinations(roster, 3):
        if clause and len({clause[x] for x in group}) != 3:
            continue
        if megas is not None and sum(1 for x in group if x in megas) > max_megas:
            continue
        yield group


def role_orders(roster, *, clause=None, mega_ids=None, max_megas=None):
    for triple in legal_triples(roster, clause=clause, mega_ids=mega_ids, max_megas=max_megas):
        for lead in triple:
            yield (lead, *(x for x in triple if x != lead))


def assignment_report(own, enemy, matrix):
    missing = [(a, b) for a in own for b in enemy if lookup(matrix, a, b) is None]
    if missing:
        return {"status": "未計算", "missing_cells": len(missing)}
    matching = max_matching(own, enemy, matrix)
    return {"status": "計算済み", "matching": matching,
            "deficit": round((len(enemy) - matching) / len(enemy), 6)}


def utility(ours, theirs, matrix, a, b, swap=False):
    mapping = (0, 2, 1) if swap else (0, 1, 2)
    cells = [lookup(matrix, ours[i], theirs[mapping[i]], (a[i], b[mapping[i]]))
             for i in range(3)]
    if any(v is None for v in cells):
        return None
    return sum((v - 500) / 500 for v in cells) / 3


def static_bounds(ours, theirs, matrix):
    """max own allocation; min opponent allocation; min/max backline matching.

    This is a static robustness diagnostic, not a 3v3 win probability.
    """
    low, high = -math.inf, -math.inf
    for a in ALLOCATIONS:
        lower_b, higher_b = math.inf, math.inf
        for b in ALLOCATIONS:
            x = utility(ours, theirs, matrix, a, b)
            y = utility(ours, theirs, matrix, a, b, swap=True)
            if x is None or y is None:
                return None
            lower_b = min(lower_b, x, y)
            higher_b = min(higher_b, max(x, y))
        low = max(low, lower_b)
        high = max(high, higher_b)
    return (round(low, 6), round(high, 6))


def choose_three(ours, enemies, matrix, *, max_enemies=60, clause=None, mega_ids=None,
                 max_megas=None, enemy_clause=None, enemy_mega_ids=None, enemy_max_megas=None,
                 comparison_rows=None):
    e_mega_ids = mega_ids if enemy_mega_ids is None else enemy_mega_ids
    e_max_megas = max_megas if enemy_max_megas is None else enemy_max_megas
    own_orders = list(role_orders(ours, clause=clause, mega_ids=mega_ids, max_megas=max_megas))
    enemy_orders = list(role_orders(enemies, clause=enemy_clause, mega_ids=e_mega_ids, max_megas=e_max_megas))
    if not own_orders or not enemy_orders:
        raise ValueError("合法な3体選出がありません")
    if len(enemy_orders) > max_enemies:
        raise ValueError("相手の選出が多すぎます")
    rows = []
    for order in own_orders:
        comparisons = []
        for opposing in enemy_orders:
            bounds = static_bounds(order, opposing, matrix)
            if bounds is None:
                return {"status": "未計算", "required_shields": len(ALL_SHIELDS),
                        "missing_condition": "相手6体の全9シールド条件が必要です"}
            comparisons.append((opposing, bounds))
        worst = min(x[1][0] for x in comparisons)
        rows.append({"selection": list(order), "worst": worst,
                     "optimistic_matching_worst": min(x[1][1] for x in comparisons),
                     "worst_opponent": list(min(comparisons, key=lambda x: x[1][0])[0]),
                     "comparisons": {"/".join(key): value[0] for key, value in comparisons}})
    rows.sort(key=lambda row: (-row["worst"], -row["optimistic_matching_worst"],
                               row["selection"]))
    chosen = [rows[0]]
    first = chosen[0]
    others = [r for r in rows[1:] if tuple(sorted(r["selection"])) != tuple(sorted(first["selection"]))]
    if others:
        target = "/".join(first["worst_opponent"])
        chosen.append(max(others, key=lambda r: (
            r["comparisons"][target] - first["comparisons"][target],
            r["worst"])))
    others = [r for r in rows[1:] if r not in chosen and r["selection"][0] != first["selection"][0]]
    if others:
        chosen.append(max(others, key=lambda r: r["worst"]))
    for row in chosen:
        if comparison_rows is not None:
            comparison_rows.append({"selection": row["selection"], "cells": [
                {"selection": list(order), "floor": row["comparisons"]["/".join(order)]}
                for order in enemy_orders]})
        row.pop("comparisons")
    return {"status": "計算済み", "model": EVALUATION_VERSION,
            "own_variants": len(own_orders), "opponent_variants": len(enemy_orders),
            "interpretation": "共有シールド2枚を使った静的な比較値（勝率ではない）",
            "recommendations": chosen}


def dangerous_pairs(triples, opponents, matrix, weights, clauses, *, top=20, limit=10):
    """Potential answer concentration and counter-switch traps, not certain defeats.

    Pair importance sqrt(w_x*w_y) is a search priority, NOT occurrence frequency.
    Exclude same-species move hypotheses from simultaneous opposing selections.
    """
    shortlist = sorted(opponents, key=lambda x: -weights.get(x, 0))[:top]
    scored = []
    for own in triples[:3]:
        for x, y in combinations(shortlist, 2):
            if clauses[x] == clauses[y]:
                continue
            if any(lookup(matrix, p, q) is None for p in own for q in (x, y)):
                continue
            deficit = (2 - max_matching(own, (x, y), matrix)) / 2
            trap = 0.0
            for main, counter in ((x, y), (y, x)):
                responses = [p for p in own if lookup(matrix, p, main) > 500]
                for answer in responses:
                    if all(lookup(matrix, p, main) <= 500 for p in own if p != answer):
                        trap = max(trap, (1 - strength(lookup(matrix, answer, counter))) *
                                   min(1 - strength(lookup(matrix, p, main))
                                       for p in own if p != answer))
            if deficit == 0 and trap <= 0:
                continue
            priority = math.sqrt(weights.get(x, 0) * weights.get(y, 0)) * (deficit + .5 * trap)
            scored.append({"own": list(own), "opponents": [x, y],
                           "assignment_deficit": deficit, "trap_risk": round(trap, 5),
                           "priority": round(priority, 6)})
    scored.sort(key=lambda x: -x["priority"])
    return scored[:limit]



def recommend_single_swaps(roster, candidates, opponents, matrix, weights, clause,
                           locked_slots=(), limit=5, *, mega_ids=(), max_megas=None):
    """Compare legal one-slot changes against the same complete 2-2 matrix.

    Keep the 2-2 ranking: replacements lack comparable cross-shield evidence.
    Never recommend incomplete matrix rows or changing locked slots.
    """
    before, old_critical = _team_profile(roster, opponents, matrix, weights)
    if not before["complete"]:
        return {"status": "unknown", "baseline": before, "items": []}
    baseline_rank = _summary_rank(before)
    old_holes = {x["opponent"] for x in old_critical}
    locked = set(locked_slots)
    improvements = []
    for slot, old in enumerate(roster):
        if slot in locked:
            continue
        other_clauses = {clause[x] for i, x in enumerate(roster) if i != slot}
        for new in candidates:
            if new == old or clause[new] in other_clauses:
                continue
            proposed = list(roster)
            proposed[slot] = new
            if max_megas is not None and sum(x in mega_ids for x in proposed) > max_megas:
                continue
            after, new_critical = _team_profile(proposed, opponents, matrix, weights)
            if not after["complete"]:
                continue
            ranking = _summary_rank(after)
            if ranking >= baseline_rank:
                continue
            # Diff the whole meta before applying either display limit.
            new_holes = {x["opponent"] for x in new_critical}
            improvements.append((ranking, slot, new, {
                "slot": slot, "out": old, "in": new, "after": after,
                "resolved": [x["opponent"] for x in old_critical
                             if x["opponent"] not in new_holes][:3],
                "new_holes": [x["opponent"] for x in new_critical
                              if x["opponent"] not in old_holes][:3],
            }))
    improvements.sort(key=lambda x: (x[0], x[1], x[2]))
    return {"status": "improved" if improvements else "no_improvement",
            "baseline": before, "items": [x[3] for x in improvements[:limit]]}



def iterative_party_optimization(roster, candidates, opponents, matrix, weights,
                                 clauses, locked_slots=(), max_steps=10,
                                 beam_width=8, max_finalists=3, *, mega_ids=(), max_megas=None):
    """Bounded monotone local search of real six-member rosters.

    Every transition strictly improves rank_partial on the SAME 2-2 matrix.
    This is a local search, not a guarantee of perfect coverage or global optimum.
    The initial slot order and locked slots are preserved throughout.
    """
    if len(roster) != 6 or len(set(roster)) != 6:
        raise ValueError("自分の6体が必要です")
    if not 1 <= max_steps <= 10 or not 1 <= beam_width <= 16 or not 1 <= max_finalists <= 3:
        raise ValueError("自動補完の探索上限が不正です")
    if any(x not in clauses for x in (*roster, *candidates)):
        raise ValueError("候補の種族制限情報がありません")
    if len({clauses[x] for x in roster}) != 6:
        raise ValueError("自分の6体に同種重複があります")
    locked = set(locked_slots)
    if any(type(x) is not int or not 0 <= x < 6 for x in locked_slots):
        raise ValueError("固定枠が不正です")

    # Include departed members as replacement choices for later steps.
    choices = list(dict.fromkeys((*roster, *candidates)))
    score_cache = {}
    def score(ordered):
        key = tuple(sorted(ordered))
        if key not in score_cache:
            summary = team_summary(ordered, opponents, matrix, weights)
            if not summary["complete"]:
                score_cache[key] = None
            else:
                score_cache[key] = _summary_rank(summary), summary
        return score_cache[key]

    baseline = score(tuple(roster))
    if baseline is None:
        return {"status": "unknown", "baseline": team_summary(roster, opponents, matrix, weights),
                "finalists": [], "explored": len(score_cache),
                "max_steps": max_steps, "beam_width": beam_width}

    first = {"roster": tuple(roster), "steps": (), "score": baseline[0],
             "summary": baseline[1], "stop": "searching"}
    frontier = [first]
    ended = {}
    visited = {tuple(sorted(roster))}
    for depth in range(max_steps):
        new = {}
        for state in frontier:
            current = state["roster"]
            current_rank = state["score"]
            has_improvement = False
            for slot, old in enumerate(current):
                if slot in locked:
                    continue
                blocked = {clauses[x] for j, x in enumerate(current) if j != slot}
                for candidate in choices:
                    if candidate == old or clauses[candidate] in blocked:
                        continue
                    trial = list(current)
                    trial[slot] = candidate
                    if max_megas is not None and sum(x in mega_ids for x in trial) > max_megas:
                        continue
                    key = tuple(sorted(trial))
                    assessed = score(tuple(trial))
                    if assessed is None or assessed[0] >= current_rank:
                        continue
                    has_improvement = True
                    if key in visited:
                        continue
                    step = {"slot": slot, "out": old, "in": candidate}
                    state_new = {"roster": tuple(trial),
                                 "steps": (*state["steps"], step),
                                 "score": assessed[0], "summary": assessed[1],
                                 "stop": "searching"}
                    existing = new.get(key)
                    if existing is None or (state_new["score"], len(state_new["steps"]),
                                            state_new["roster"]) < (
                                            existing["score"], len(existing["steps"]),
                                            existing["roster"]):
                        new[key] = state_new
            if not has_improvement:
                ended[tuple(sorted(current))] = {
                    **state, "stop": "no_further_improvement"}
        if not new:
            break
        # Keep promising alternative paths rather than a single greedy chain.
        frontier = sorted(new.values(),
                          key=lambda s: (s["score"], len(s["steps"]), s["roster"]))[:beam_width]
        visited.update(tuple(sorted(state["roster"])) for state in frontier)
    else:
        for state in frontier:
            ended[tuple(sorted(state["roster"]))] = {**state, "stop": "step_limit"}

    # A beam may have parked some paths that do not have any improving successor.
    # The finalists here are local search endpoints, or a declared step limit.
    results = sorted(ended.values(),
                     key=lambda s: (s["score"], len(s["steps"]), s["roster"]))
    finalists = []
    for state in results[:max_finalists]:
        before, explained = list(roster), []
        for step in state["steps"]:
            after = list(before)
            after[step["slot"]] = step["in"]
            explained.append({**step, "reason": explain_party_swap(
                before, after, step["out"], step["in"], opponents, matrix, weights)})
            before = after
        finalists.append({"roster": list(state["roster"]),
                          "steps": explained,
                          "summary": state["summary"],
                          "stop": state["stop"]})
    return {"status": "improved" if finalists and finalists[0]["steps"] else "no_improvement",
            "baseline": baseline[1], "finalists": finalists,
            "explored": len(score_cache), "max_steps": max_steps,
            "beam_width": beam_width, "scope": "候補範囲内の反復的な局所探索。全体最適・完全補完・3対3勝率は保証しません"}


def explain_party_swap(before, after, old, new, opponents, matrix, weights, limit=5):
    """Consequences of one actual search step, using the fixed 2-2 search basis."""
    diff = _explain_swap_for_shields(before, after, old, new, opponents,
                                     matrix, weights, STANDARD, limit)
    return {**diff, "before_roster": list(before), "after_roster": list(after)}


def party_matchup_heatmap(roster, opponents, matrix, shields=STANDARD):
    """Raw ratings in a declared shield condition; unknown stays null."""
    return [{"opponent": enemy,
             "ratings": [lookup(matrix, own, enemy, shields) for own in roster]}
            for enemy in opponents]


def party_matchup_brief(roster, opponents, matrix, weights, *, limit=3):
    """Summarize existing 2-2 cells, not live 3v3 or unknown opponent moves."""
    rows = {key: [] for key in ("favorable", "narrow", "difficult", "unknown")}
    if not roster:
        return rows
    for enemy in dict.fromkeys(opponents):
        values = [(member, lookup(matrix, member, enemy)) for member in roster]
        known = sorted(((member, rating) for member, rating in values if rating is not None),
                       key=lambda pair: -pair[1])
        winners = sum(rating > 500 for _, rating in known)
        if len(known) != len(values):
            bucket = "unknown"
        elif winners >= 2:
            bucket = "favorable"
        elif winners == 1:
            bucket = "narrow"
        else:
            bucket = "difficult"
        best = known[0] if known and bucket != "unknown" else (None, None)
        rows[bucket].append({"opponent": enemy, "member": best[0], "rating": best[1],
                             "answers": winners if bucket != "unknown" else None})
    for key, candidates in rows.items():
        candidates.sort(key=lambda row: (
            -weights.get(row["opponent"], 0),
            -(row["rating"] or 0) if key == "favorable" else (row["rating"] or 0),
            row["opponent"]))
        rows[key] = candidates[:limit]
    return rows


def rank_partial(roster, opponents, matrix, weights):
    summary = team_summary(roster, opponents, matrix, weights)
    return (*_summary_rank(summary), -summary["margin"])


def _summary_rank(result):
    return (result["unknown_weight"], result["d0"], result["severity0"],
            result["d1"], -result["coverage"])


def _prefer_backup(finalists, profiles, opponents, matrix):
    """Break only a first-place static tie, never change beam pruning.

    A better second answer is not worth losing the only answer elsewhere.
    Require complete standard meta evidence; for extra directional shields,
    check each opponent where either team has data. No extra simulations.
    """
    if len(finalists) < 2:
        return
    original = finalists[0]
    baseline = profiles[original]
    if not baseline["complete"]:
        return
    def reserve(profile):
        return profile["backup_coverage"], profile["margin"]

    tied = [r for r in finalists[1:] if profiles[r]["complete"]
            and _summary_rank(profiles[r]) == _summary_rank(baseline)
            and reserve(profiles[r]) > reserve(baseline)]
    for other in sorted(tied, key=lambda r: reserve(profiles[r]), reverse=True):
        if _preserves_answers(original, other, opponents, matrix):
            finalists.remove(other)
            finalists.insert(0, other)
            return


def _preserves_answers(before, after, opponents, matrix):
    for enemy in opponents:
        for shield in ALL_SHIELDS:
            old = [lookup(matrix, own, enemy, shield) for own in before]
            new = [lookup(matrix, own, enemy, shield) for own in after]
            if shield[0] > shield[1] and all(v is None for v in old + new):
                continue  # Direction not computed for this meta opponent.
            if None in old or None in new or max(old) > 500 >= max(new):
                return False
    return True


def beam_search(candidates, opponents, matrix, weights, *, locks=(),
                width=16, expansion=24, clause=None, rank_fn=None,
                is_legal=None, max_finalists=3):
    """Deterministic bounded beam with a one-slot local improvement pass."""
    candidates = list(dict.fromkeys(candidates))
    locks = list(dict.fromkeys(locks))
    if len(locks) > 6 or any(x not in candidates for x in locks):
        raise ValueError("固定枠が候補に存在しないか6体を超えています")
    if clause and len({clause[x] for x in locks}) != len(locks):
        raise ValueError("固定枠に同種が含まれています")
    if len(candidates) < 6:
        raise ValueError("構築候補が6体未満です")
    if not 1 <= width <= 32 or not 1 <= expansion <= 60:
        raise ValueError("探索幅が上限を超えています")
    rank = rank_fn or (lambda roster: rank_partial(roster, opponents, matrix, weights))
    # A charge-slot edit changes the replay ID but must not choose a
    # different species when every summary ties. Within a species retain
    # the deterministic card ID as a final discriminator.
    def tie(x):
        return (clause[x], x) if clause else ("", x)

    def team_key(team):
        return (tuple(clause[x] for x in team), team) if clause else team

    beam = [tuple(sorted(locks, key=tie))]
    for _depth in range(len(locks), 6):
        pool = {}
        for partial in beam:
            used_clauses = {clause[x] for x in partial} if clause else None
            remaining = [
                x for x in candidates
                if x not in partial
                and (used_clauses is None or clause[x] not in used_clauses)
                and (is_legal is None or is_legal(partial, x))
            ]
            nexts = sorted(remaining, key=lambda x: (rank((*partial, x)), tie(x)))[:expansion]
            for x in nexts:
                next_roster = tuple(sorted((*partial, x), key=tie))
                if next_roster not in pool:
                    pool[next_roster] = rank(next_roster)
        beam = sorted(pool, key=lambda x: (pool[x], team_key(x)))[:width]
        if not beam:
            raise ValueError("種族重複・メガ枠制限を満たして6体を組めません" if (clause or is_legal) else "合法な構築がありません")
    best = beam[0]
    for _ in range(2):
        ranked = [(rank(best), best)]
        for old in best:
            if old in locks:
                continue
            keep = [x for x in best if x != old]
            used_clauses = {clause[x] for x in keep} if clause else None
            for new in candidates:
                if new in keep:
                    continue
                if used_clauses is not None and clause[new] in used_clauses:
                    continue
                if is_legal is not None and not is_legal(keep, new):
                    continue
                trial = tuple(sorted((*keep, new), key=tie))
                ranked.append((rank(trial), trial))
        improved = min(ranked, key=lambda r:(r[0],team_key(r[1])))
        if improved[1] == best:
            break
        best = improved[1]
    finalists = list(set([best, *beam]))
    if rank_fn is None:
        # Only the final beam and its local improvement (at most width + 1).
        # Reuse the summaries for both ranking passes. The output cap must
        # not hide a tied winner or prevent returning a roster for cap zero.
        profiles = {r: team_summary(r, opponents, matrix, weights) for r in finalists}
        finalists.sort(key=lambda r: (_summary_rank(profiles[r]), team_key(r)))
        _prefer_backup(finalists, profiles, opponents, matrix)
        best = finalists[0]
        summary = profiles[best]
    else:
        finalists.sort(key=lambda r: (rank(r), team_key(r)))
        summary = team_summary(best, opponents, matrix, weights)
    return {"roster": list(best),
            "finalists": [{"roster": list(r)} for r in finalists[:max_finalists]],
            "summary": summary,
            "beam_width": width, "expansion": expansion,
            "explored_candidates": len(candidates),
            "scope": "指定候補内の暫定構築。グローバル最適は保証しません"}


def _explain_swap_for_shields(before, after, old, new, opponents, matrix, weights, shields=STANDARD, limit=8):
    benefits, costs = [], []
    for enemy in opponents:
        a = [lookup(matrix, own, enemy, shields) for own in before]
        b = [lookup(matrix, own, enemy, shields) for own in after]
        if any(v is None for v in a + b):
            continue
        na, nb = sum(v > 500 for v in a), sum(v > 500 for v in b)
        row = {
            "opponent": enemy,
            "weak_members": [own for own, v in zip(before, a) if v <= 500],
            "before_answers": na,
            "after_answers": nb,
            "before_best": max(a),
            "after_best": max(b),
            "out_rating": lookup(matrix, old, enemy, shields),
            "in_rating": lookup(matrix, new, enemy, shields),
            "weight": weights.get(enemy, 0),
        }
        backup_a = sorted(a)[-2] if len(a) > 1 else None
        backup_b = sorted(b)[-2] if len(b) > 1 else None
        if strength(backup_a) != strength(backup_b):
            row.update(before_backup=backup_a, after_backup=backup_b)
        backup_a, backup_b = strength(backup_a) or 0, strength(backup_b) or 0
        if nb > na or max(b) > max(a) or backup_b > backup_a:
            benefits.append(row)
        if nb < na or max(b) < max(a) or backup_b < backup_a:
            costs.append(row)
    benefits.sort(key=lambda r: (r["before_answers"] != 0, -r["weight"],
                                r["before_answers"], -r["after_best"]))
    costs.sort(key=lambda r: (r["after_answers"] != 0, -r["weight"], r["after_answers"]))
    return {
        "shields": list(shields),
        "benefits": benefits[:limit],
        "costs": costs[:limit],
        "benefit_count": len(benefits),
        "cost_count": len(costs),
    }


def compare_single_swap(roster, slot, replacement_id, opponents, matrix, weights,
                        *, shields_list=ALL_SHIELDS, display_targets=None, limit=8):
    """Compare a manual single-slot swap across all shield conditions."""
    if not isinstance(slot, int) or not 0 <= slot < len(roster):
        raise ValueError("交換枠の指定が不正です")
    before_roster = list(roster)
    old_id = before_roster[slot]
    after_roster = list(before_roster)
    after_roster[slot] = replacement_id
    targets = list(display_targets) if display_targets is not None else list(opponents)

    by_shield = {}
    for shield in shields_list:
        key = f"{shield[0]}-{shield[1]}"
        before_sum = team_summary(before_roster, opponents, matrix, weights, shield)
        after_sum = team_summary(after_roster, opponents, matrix, weights, shield)
        diff = _explain_swap_for_shields(
            before_roster, after_roster, old_id, replacement_id,
            opponents, matrix, weights, shields=shield, limit=limit)
        by_shield[key] = {
            "shields": list(shield),
            "before": before_sum,
            "after": after_sum,
            "coverage_delta": round(after_sum["coverage"] - before_sum["coverage"], 6),
            "severity_delta": round(after_sum["severity0"] - before_sum["severity0"], 6),
            "d0_delta": round(after_sum["d0"] - before_sum["d0"], 6),
            "d1_delta": round(after_sum["d1"] - before_sum["d1"], 6),
            "benefits": diff["benefits"],
            "costs": diff["costs"],
            "benefit_count": diff["benefit_count"],
            "cost_count": diff["cost_count"],
            "before_heatmap": party_matchup_heatmap(before_roster, targets, matrix, shield),
            "after_heatmap": party_matchup_heatmap(after_roster, targets, matrix, shield),
        }

    std_key = "2-2" if "2-2" in by_shield else next(iter(by_shield))
    return {
        "slot": slot,
        "old": old_id,
        "new": replacement_id,
        "before_roster": before_roster,
        "after_roster": after_roster,
        "heatmap_targets": targets,
        "shields": [list(s) for s in shields_list],
        "by_shield": by_shield,
        "summary": by_shield[std_key],
    }


def _solo_summary(member_id, opponents, matrix, weights, shields=STANDARD):
    coverage = win_weight = unknown = rating_sum = rated_weight = 0.0
    wins = evaluated = 0
    for enemy in opponents:
        w = weights.get(enemy, 0)
        rating = lookup(matrix, member_id, enemy, shields)
        if rating is None:
            unknown += w
            continue
        evaluated += 1
        coverage += w * strength(rating)
        rating_sum += w * rating
        rated_weight += w
        if rating > 500:
            wins += 1
            win_weight += w
    avg_rating = round(rating_sum / rated_weight, 1) if rated_weight > 0 else None
    return {
        "id": member_id,
        "coverage": round(coverage, 6),
        "wins": wins,
        "evaluated": evaluated,
        "win_weight": round(win_weight, 6),
        "avg_rating": avg_rating,
        "unknown_weight": round(unknown, 6),
    }


def evaluate_mega_importance(roster, variants_by_slot, opponents, matrix, weights,
                             *, mega_policy=None, shields_list=((2, 2), (1, 1), (0, 0))):
    """Quantify Mega Evolution importance from multi-shield form diffs, depth, and party contribution."""
    rule_allowed = True
    if isinstance(mega_policy, dict) and mega_policy.get("max_megas_in_three") == 0:
        rule_allowed = False

    base_shield_weights = {(2, 2): 0.50, (1, 1): 0.30, (0, 0): 0.20}

    items = []
    for slot, info in sorted(variants_by_slot.items()):
        mega_id = info.get("mega")
        if not mega_id:
            continue
        normal_id = info.get("normal")
        shadow_id = info.get("shadow")
        active_kind = info.get("active_kind") or ("mega" if roster[slot] == mega_id else "normal")

        forms = {}
        for kind, cid in (("normal", normal_id), ("shadow", shadow_id), ("mega", mega_id)):
            if cid:
                forms[kind] = {
                    "id": cid,
                    "solo": _solo_summary(cid, opponents, matrix, weights, STANDARD),
                    "by_shield": {
                        f"{s[0]}-{s[1]}": _solo_summary(cid, opponents, matrix, weights, s)
                        for s in shields_list
                    },
                }

        non_mega_ids = [cid for cid in (normal_id, shadow_id) if cid]

        def _unique_wins_for_shield(sh):
            wins_list = []
            win_w = 0.0
            for enemy in opponents:
                w = weights.get(enemy, 0)
                m_rating = lookup(matrix, mega_id, enemy, sh)
                if m_rating is None or m_rating <= 500:
                    continue
                non_ratings = [lookup(matrix, cid, enemy, sh) for cid in non_mega_ids]
                if non_ratings and all(r is not None and r <= 500 for r in non_ratings):
                    win_w += w
                    wins_list.append({
                        "opponent": enemy,
                        "mega_rating": m_rating,
                        "normal_rating": lookup(matrix, normal_id, enemy, sh) if normal_id else None,
                        "shadow_rating": lookup(matrix, shadow_id, enemy, sh) if shadow_id else None,
                        "weight": round(w, 6),
                    })
            wins_list.sort(key=lambda x: (-x["weight"], -x["mega_rating"]))
            return wins_list, win_w

        unique_wins, unique_win_weight = _unique_wins_for_shield(STANDARD)

        # Party contribution: mega roster vs best non-mega baseline roster (2-2 reference + per shield)
        mega_roster = list(roster)
        mega_roster[slot] = mega_id
        mega_team = team_summary(mega_roster, opponents, matrix, weights, STANDARD)

        baseline_kind = None
        baseline_team = None
        if non_mega_ids:
            candidates = []
            for kind in ("normal", "shadow"):
                cid = info.get(kind)
                if not cid:
                    continue
                alt_roster = list(roster)
                alt_roster[slot] = cid
                alt_sum = team_summary(alt_roster, opponents, matrix, weights, STANDARD)
                candidates.append((alt_sum["coverage"], -alt_sum["severity0"], kind, alt_sum))
            if candidates:
                candidates.sort(reverse=True)
                _, _, baseline_kind, baseline_team = candidates[0]

        if baseline_team is not None:
            coverage_gain = round(mega_team["coverage"] - baseline_team["coverage"], 6)
            severity_reduction = round(baseline_team["severity0"] - mega_team["severity0"], 6)
            d0_reduction = round(baseline_team["d0"] - mega_team["d0"], 6)
            d1_reduction = round(baseline_team["d1"] - mega_team["d1"], 6)
        else:
            coverage_gain = 0.0
            severity_reduction = 0.0
            d0_reduction = 0.0
            d1_reduction = 0.0

        # Multi-shield weighted evaluation across available shields
        active_shields = [
            s for s in shields_list
            if forms["mega"]["by_shield"].get(f"{s[0]}-{s[1]}", {}).get("evaluated", 0) > 0
        ]
        if not active_shields:
            active_shields = [STANDARD]
        raw_sw = {s: base_shield_weights.get(s, 1.0 / len(active_shields)) for s in active_shields}
        sw_total = sum(raw_sw.values()) or 1.0
        norm_sw = {s: raw_sw[s] / sw_total for s in active_shields}

        weighted_cov_gain = 0.0
        weighted_sev_red = 0.0
        weighted_d1_red = 0.0
        weighted_unique_weight = 0.0
        weighted_solo_lift = 0.0
        weighted_rating_lift = 0.0
        party_by_shield = {}

        for sh in active_shields:
            sk = f"{sh[0]}-{sh[1]}"
            sw = norm_sw[sh]
            m_team_s = team_summary(mega_roster, opponents, matrix, weights, sh)
            b_team_s = None
            if baseline_kind and info.get(baseline_kind):
                alt_r = list(roster)
                alt_r[slot] = info[baseline_kind]
                b_team_s = team_summary(alt_r, opponents, matrix, weights, sh)
            if b_team_s is not None:
                cg_s = m_team_s["coverage"] - b_team_s["coverage"]
                sr_s = b_team_s["severity0"] - m_team_s["severity0"]
                d1_s = b_team_s["d1"] - m_team_s["d1"]
            else:
                cg_s = sr_s = d1_s = 0.0
            weighted_cov_gain += sw * cg_s
            weighted_sev_red += sw * sr_s
            weighted_d1_red += sw * d1_s
            party_by_shield[sk] = {
                "coverage_gain": round(cg_s, 6),
                "severity_reduction": round(sr_s, 6),
                "d1_reduction": round(d1_s, 6),
            }

            _, uw_s = _unique_wins_for_shield(sh)
            weighted_unique_weight += sw * uw_s

            mega_solo_s = forms["mega"]["by_shield"][sk]
            non_mega_solos_s = [forms[k]["by_shield"][sk] for k in ("normal", "shadow") if k in forms]
            best_non_cov_s = max((x["coverage"] for x in non_mega_solos_s), default=mega_solo_s["coverage"])
            weighted_solo_lift += sw * (mega_solo_s["coverage"] - best_non_cov_s)
            if mega_solo_s["avg_rating"] is not None:
                non_avgs = [x["avg_rating"] for x in non_mega_solos_s if x["avg_rating"] is not None]
                best_non_avg_s = max(non_avgs) if non_avgs else mega_solo_s["avg_rating"]
                weighted_rating_lift += sw * (mega_solo_s["avg_rating"] - best_non_avg_s)

        best_non_mega_solo = max(
            (forms[k]["solo"]["coverage"] for k in ("normal", "shadow") if k in forms),
            default=forms["mega"]["solo"]["coverage"],
        )
        solo_coverage_lift = round(forms["mega"]["solo"]["coverage"] - best_non_mega_solo, 6)

        party_impact_score = min(
            50.0,
            max(0.0, weighted_cov_gain * 500.0 + weighted_sev_red * 250.0 + max(0.0, weighted_d1_red) * 150.0),
        )
        eff_unique_weight = max(unique_win_weight, weighted_unique_weight)
        unique_win_score = min(30.0, max(0.0, eff_unique_weight * 250.0))
        solo_lift_score = min(
            20.0,
            max(0.0, weighted_solo_lift * 220.0 + max(0.0, weighted_rating_lift) * 0.15),
        )
        index = round(party_impact_score + unique_win_score + solo_lift_score, 1)

        if index >= 75.0:
            tier = "必須級"
        elif index >= 50.0:
            tier = "有力"
        elif index >= 25.0:
            tier = "補完次第"
        else:
            tier = "非メガで代用可"

        diagnostic_notes = []
        s22_cov = forms["mega"]["by_shield"].get("2-2", {}).get("coverage", 0.0)
        s11_cov = forms["mega"]["by_shield"].get("1-1", {}).get("coverage", 0.0)
        s00_cov = forms["mega"]["by_shield"].get("0-0", {}).get("coverage", 0.0)
        if max(s11_cov, s00_cov) - s22_cov >= 0.05:
            diagnostic_notes.append("シールドが少ない対面（1-1 / 0-0）でメガの火力優位が出やすい傾向があります。")
        if (weighted_solo_lift >= 0.03 or weighted_rating_lift >= 15.0) and coverage_gain < 0.015:
            diagnostic_notes.append("単体性能は上がっていますが、他5体で既にカバー済みの相手が多いためパーティ全体の補完率伸びが控えめです。")
        if weighted_solo_lift < -0.02 and non_mega_ids:
            diagnostic_notes.append("CP1500制限下では攻撃上昇に伴い耐久（PL）が下がるため、通常/シャドウより耐えにくい対面があります。")

        items.append({
            "slot": slot,
            "active_id": roster[slot],
            "active_kind": active_kind,
            "mega_id": mega_id,
            "normal_id": normal_id,
            "shadow_id": shadow_id,
            "baseline_kind": baseline_kind,
            "forms": forms,
            "unique_mega_wins": unique_wins[:10],
            "unique_mega_win_count": len(unique_wins),
            "unique_mega_win_weight": round(unique_win_weight, 6),
            "party_contribution": {
                "mega": mega_team,
                "baseline": baseline_team,
                "coverage_gain": coverage_gain,
                "severity_reduction": severity_reduction,
                "d0_reduction": d0_reduction,
                "d1_reduction": d1_reduction,
                "by_shield": party_by_shield,
            },
            "importance_index": index,
            "tier": tier,
            "score_breakdown": {
                "party_impact": round(party_impact_score, 1),
                "unique_wins": round(unique_win_score, 1),
                "solo_lift": round(solo_lift_score, 1),
                "weighted_d1_reduction": round(weighted_d1_red, 6),
                "weighted_rating_lift": round(weighted_rating_lift, 1),
                "multi_shield_unique_weight": round(weighted_unique_weight, 6),
            },
            "diagnostic_notes": diagnostic_notes,
            "rule_allowed": rule_allowed,
        })

    items.sort(key=lambda x: (-x["importance_index"], x["slot"]))
    return {
        "items": items,
        "rule_allowed": rule_allowed,
        "shields": [list(s) for s in shields_list],
        "scope": "主要シールド（2-2 / 1-1 / 0-0）加重による同種族比較（通常/シャドウ/メガ）、回答の厚み・圧倒度・パーティ貢献度の指数化（0〜100）です。",
    }


