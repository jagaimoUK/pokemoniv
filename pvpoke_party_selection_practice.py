"""Static select-only review, independent of live battle state and endpoints."""
from pvpoke_party_core import role_orders, static_bounds, lookup


def _selection(value):
    if (not isinstance(value, (list, tuple)) or len(value) != 3
            or any(not isinstance(x, str) for x in value) or len(set(value)) != 3):
        raise ValueError("Choose an ordered trio")
    return tuple(value)


def _canonical(choice):
    return choice[0], *sorted(choice[1:])


def pattern_source(data, version):
    from pvpoke_calculation_version import content_hash
    from pvpoke_data_snapshot import FILES, SOURCE_UPDATED_AT
    try:
        pinned = content_hash(data / "gamemaster.json") == FILES["gamemaster.json"][1]
    except OSError:
        pinned = False
    from pvpoke_party_opponent_contrast import tactics_revision
    return {"schema": "patterns-v2", "tactics": tactics_revision(version),
            "calculation": version[:12], "updated_at": SOURCE_UPDATED_AT if pinned else None}


def _opponent_estimates(orders, own_roster, matrix):
    """Uncalibrated public-six coverage and lead fit. No access to the submitted picks."""
    # Reuse the same 1v1 cells. Positive is good for the opposing side.
    def edge(a, b):
        values = [lookup(matrix, a, b, (n, n)) for n in range(3)]
        if any(x is None for x in values):
            return None
        return 1500 - sum(values)

    rivals = {b for order in orders for b in order}
    edges = {(a, b): edge(a, b) for a in own_roster for b in rivals}
    estimates = []
    for order in orders:
        row = {"selection": list(order), "score": None}
        estimates.append(row)
        if any(edges[a, b] is None for a in own_roster for b in order):
            continue
        best = [max(edges[a, b] for b in order) for a in own_roster]
        lead = [edges[a, order[0]] for a in own_roster]
        scale = len(own_roster) * 3
        row.update(score=round((sum(best) + sum(lead)) / (2 * scale), 1),
                   coverage=round(sum(best) / scale, 1), lead=round(sum(lead) / scale, 1),
                   covered=sum(x > 0 for x in best),
                   strongest=own_roster[best.index(max(best))], weakest=own_roster[best.index(min(best))],
                   high=round(max(best) / 3, 1), low=round(min(best) / 3, 1))
    return estimates



def recommendation_preview(comparisons, own_roster, matrix):
    """Reuse the existing recommended row. No second static_bounds pass."""
    top = comparisons[0]
    orders = [r["selection"] for r in top["cells"]]
    patterns = [{"selection": [lead, *back], "own_relative_floor": row["floor"],
                 "own_lead_rating_2_2": lookup(matrix, top["selection"][0], lead)}
                for row in top["cells"] for lead, a, b in [row["selection"]]
                for back in ((a, b), (b, a))]
    return {"kind": "static_relative_comparison", "selected": {"selection": top["selection"]},
            "opponent_patterns": patterns, "opponent_estimates": _opponent_estimates(orders, own_roster, matrix),
            "comparison": comparisons, "alternatives": [], "backline_order_scored": False}


def review_after_choice(chosen, own_roster, opponent_roster, matrix, *,
                        own_clause=None, opponent_clause=None, mega_ids=None,
                        max_megas=None, suggested=()):
    """Use server-resolved rosters, rules, matrix and optional recommended orders.

    Call only after submission for this particular practice problem. The caller
    owns masking of opponent orders before selection and job/account isolation.
    The saved roster is not changed, and no battle session is started.
    """
    choice = _selection(chosen)
    if len(own_roster) != 6 or len(opponent_roster) != 6:
        raise ValueError("Selection practice requires two six-member rosters")
    own = list(role_orders(own_roster, clause=own_clause, mega_ids=mega_ids, max_megas=max_megas))
    enemy = list(role_orders(opponent_roster, clause=opponent_clause,
                             mega_ids=mega_ids, max_megas=max_megas))
    legal = {_canonical(x) for x in own}
    if _canonical(choice) not in legal or not enemy:
        raise ValueError("Selection is illegal under the current rules")
    comparisons = {choice: "selected"}
    for order in own:
        if set(order) == set(choice) and _canonical(order) != _canonical(choice):
            comparisons.setdefault(order, "same_trio_other_lead")
    for raw in suggested[:3]:
        order = _selection(raw)
        if _canonical(order) in legal and _canonical(order) not in map(_canonical, comparisons):
            comparisons[order] = "other_suggestion"

    def score(order, source):
        rows = []
        for against in enemy:
            value = static_bounds(order, against, matrix)
            rows.append({"selection": list(against),
                         "own_relative_floor": None if value is None else value[0],
                         "own_lead_rating_2_2": lookup(matrix, order[0], against[0])})
        complete = all(r["own_relative_floor"] is not None for r in rows)
        # Never compare partially observed rows as if their worst matchup were known.
        rows.sort(key=lambda r: (r["own_relative_floor"] is None,
                                r["own_relative_floor"] or 0, r["selection"]))
        return {"selection": list(order), "source": source,
                "relative_floor": rows[0]["own_relative_floor"] if complete else None,
                "complete": complete}, rows

    current, patterns = score(choice, "selected")
    alternatives_scored = [score(order, source) for order, source in list(comparisons.items())[1:]]
    alternates = [row for row, _ in alternatives_scored]
    # Return just the already calculated static cells for the user's and two
    # alternative legal orders. These use the same opposing columns/rules;
    # sorting each score row independently must not transpose matchups.
    comparison_scored = [(current, patterns), *sorted(
        alternatives_scored, key=lambda item: item[0]["source"] != "other_suggestion")[:2]]
    comparison = [{
        "selection": row["selection"], "source": row["source"],
        "cells": [{"selection": entry["selection"], "floor": entry["own_relative_floor"]}
                  for entry in entries],
    } for row, entries in comparison_scored]
    for row in alternates:
        row["delta_from_selection"] = (
            round(row["relative_floor"] - current["relative_floor"], 6)
            if row["complete"] and current["complete"] else None
        )
    for row in list(patterns):
        lead, back_a, back_b = row["selection"]
        patterns.append({**row, "selection": [lead, back_b, back_a]})
    return {"kind": "static_relative_comparison", "backline_order_scored": False,
            "selected": current, "opponent_patterns": patterns, "alternatives": alternates,
            "comparison": comparison, "opponent_estimates": _opponent_estimates(enemy, own_roster, matrix)}


OPPONENT_MODES = ("random", "hard", "even", "easy")
# PvPoke 1v1 rating margins, not win rates. Treat very small differences as noise.
MIN_DECISIVE_SHIELDS = 2
CLEAR_MARGIN = 20
EVEN_MARGIN = 12


def coverage_band(ours, theirs, matrix, shields):
    """Compare clean 1v1 answers on the public six, consistently across shields."""
    if len(ours) != 6 or len(theirs) != 6 or len(shields) < MIN_DECISIVE_SHIELDS:
        return None
    gaps = []
    for shield in shields:
        values = [[lookup(matrix, a, b, shield) for b in theirs] for a in ours]
        if any(v is None for row in values for v in row):
            return None
        # Compare the strongest available answer to each of the six cards on
        # both sides. Number of wins alone saturates when both teams cover all six.
        own_margin = sum(max(col) - 500 for col in zip(*values)) / 6
        enemy_margin = sum(500 - min(row) for row in values) / 6
        gaps.append(own_margin - enemy_margin)
    if min(gaps) >= -EVEN_MARGIN and sum(x >= CLEAR_MARGIN for x in gaps) >= MIN_DECISIVE_SHIELDS:
        return "easy"
    if max(gaps) <= EVEN_MARGIN and sum(x <= -CLEAR_MARGIN for x in gaps) >= MIN_DECISIVE_SHIELDS:
        return "hard"
    # A large reversal across shields is not evidence that the teams are even.
    if all(abs(x) <= 30 for x in gaps) and abs(sum(gaps) / len(gaps)) <= EVEN_MARGIN:
        return "even"
    return None


def choose_practice_opponent(mode, candidates, own_cards, simulate_matrix, rng, shields):
    if mode not in OPPONENT_MODES:
        raise ValueError("相手の抽選条件が不正です")
    if not candidates:
        raise ValueError("環境メタへの相性補完を確認できた相手候補がありません")
    if mode == "random":
        return rng.choice(candidates), None
    unique = {r["combatant_id"]: r for roster in candidates for r in roster}
    matrix = simulate_matrix(own_cards, list(unique.values()), shields)
    ours = [r["combatant_id"] for r in own_cards]
    matches = [roster for roster in candidates if coverage_band(
        ours, [r["combatant_id"] for r in roster], matrix, shields) == mode]
    if not matches:
        raise MissingPracticeBand("今回の候補に指定の相性は見つかりませんでした。別の相性かランダムを選べます")
    return rng.choice(matches), mode



class MissingPracticeBand(ValueError):
    """No exactly classified roster in the existing bounded candidate list."""


FALLBACK_TRIALS = 512
FALLBACK_EXACT_LIMIT = 16
FALLBACK_MAX_POOL = 24


def recover_practice_opponent(mode, own, pool, simulate, shields, verify, rng):
    """Bounded sampling after an empty even/easy bin; never weaker quality."""
    from hashlib import sha256
    import json
    from random import Random

    if mode not in ('even', 'easy') or not 6 <= len(pool) <= FALLBACK_MAX_POOL:
        return None
    by_id = {row['combatant_id']: row for row in pool}
    ids = sorted(by_id)
    if len(ids) != len(pool):
        return None
    ours = [row['combatant_id'] for row in own]
    seed = sha256(json.dumps(['6v3-bin-fallback-v1', mode, ours, ids],
                            separators=(',', ':')).encode()).digest()
    sample = Random(seed)
    measurements = simulate(own, [by_id[cid] for cid in ids], shields)
    tested, candidates, seen = 0, [], set()
    for _ in range(FALLBACK_TRIALS):
        roster = tuple(sorted(sample.sample(ids, 6)))
        if roster in seen:
            continue
        seen.add(roster)
        if len({by_id[cid]['roster_clause_id'] for cid in roster}) != 6:
            continue
        if coverage_band(ours, roster, measurements, shields) != mode:
            continue
        if tested >= FALLBACK_EXACT_LIMIT:
            break
        tested += 1
        item = verify(list(roster))
        if item is not None:
            candidates.append(item)
    return rng.choice(candidates) if candidates else None
