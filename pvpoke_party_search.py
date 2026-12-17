"""Second-stage construction search using only already computed matchup cells."""
from itertools import combinations, permutations

import pvpoke_party_core as core

MAX_TEAMS = 6
PAIR_WIDTH = 6
DIAGONAL = ((0, 0), (1, 1), (2, 2))


def align(base, roster, clauses):
    """Keep identical and same-species slots in place for counterfactual comparisons."""
    remaining = [key for key in roster if key not in base]
    result = [key if key in roster else None for key in base]
    for i, key in enumerate(base):
        sibling = next((x for x in remaining if clauses[x] == clauses[key]), None)
        if sibling is not None:
            result[i] = sibling
            remaining.remove(sibling)
    choices = iter(remaining)
    return tuple(x if x is not None else next(choices) for x in result)


def shortlist(base, pool, opponents, matrix, weights, clauses, *, locked=(), seeds=(),
              allowed=None, limit=MAX_TEAMS, origins=None, prioritize_seeds=False):
    """Bounded one/two-slot restarts from the actual static winner or editor six.

    Score the same targets for every team. The old beam/local results are seeds,
    not a filter. The shortlist itself is not evidence for changing the winner.
    """
    base = tuple(base)
    if (len(base) != 6 or len({clauses[x] for x in base}) != 6 or not opponents
            or not 1 <= limit <= MAX_TEAMS or len(pool) > 48):
        raise ValueError("構築比較の候補範囲が不正です")
    locked = set(locked)
    available = tuple(i for i in range(6) if i not in locked)
    seen = {}
    requested = 0

    def valid(team):
        return (len(team) == 6 and len({clauses[x] for x in team}) == 6
                and (not origins or len({origins.get(x, x) for x in team}) == 6)
                and all(old == new or (i not in locked and (allowed is None or allowed(i, new)))
                        for i, (old, new) in enumerate(zip(base, team))))

    def assess(team):
        nonlocal requested
        team = tuple(team)
        if not valid(team):
            return None
        requested += 1
        key = tuple(sorted(team))
        if key in seen:
            return seen[key]
        profiles = [core.team_summary(team, opponents, matrix, weights, s) for s in DIAGONAL]
        if not all(p["complete"] for p in profiles):
            seen[key] = None
            return None
        rank = tuple(core._summary_rank(p) for p in profiles)
        changes = [i for i in range(6) if base[i] != team[i]]
        same = all(clauses[base[i]] == clauses[team[i]] for i in changes)
        worst = max((p["d0"], p["severity0"], p["d1"]) for p in profiles)
        backup = sum(p["backup_coverage"] for p in profiles)
        result = dict(roster=team, changes=changes, same=same, rank=rank, worst=worst,
                      backup=backup, key=key)
        seen[key] = result
        return result

    origin = assess(base)
    if origin is None:
        return [dict(roster=list(base), reason="baseline")], {"incomplete": True, "evaluated": 1}
    old = []
    for team in seeds:
        if len(team) != 6 or len({clauses[x] for x in team}) != 6:
            continue
        item = assess(align(base, team, clauses))
        if item:
            old.append(item)
    singles = {}
    for i in available:
        singles[i] = []
        for new in pool:
            if new in base:
                continue
            item = assess((*base[:i], new, *base[i+1:]))
            if item:
                singles[i].append((new, item))

    # Take different specialists per slot, including candidates that individually
    # worsen the rank. A/C and B/D can cover complementary holes only together.
    starts = {}
    for i, group in singles.items():
        choices = []
        orderings = [
            sorted(group, key=lambda x: (x[1]["rank"][d], x[1]["worst"], x[0]))
            for d in (2, 0, 1)
        ]
        orderings.append(sorted(group, key=lambda x: (-x[1]["backup"], x[0])))
        for column in zip(*orderings):
            for key, _ in column:
                if key not in choices:
                    choices.append(key)
            if len(choices) >= PAIR_WIDTH:
                break
        starts[i] = choices[:PAIR_WIDTH]
    attempts = 0
    for i, j in combinations(available, 2):
        for a in starts[i]:
            for b in starts[j]:
                if clauses[a] == clauses[b]:
                    continue
                trial = list(base)
                trial[i], trial[j] = a, b
                attempts += 1
                assess(trial)

    eligible = [s for s in seen.values() if s and s["changes"]]
    plans = []
    picked = set()

    def add(item, reason):
        if item and item["key"] not in picked and len(plans) < limit:
            picked.add(item["key"])
            plans.append(dict(roster=list(item["roster"]), reason=reason))

    def robustness(x):
        return (x["worst"], -x["backup"], x["rank"][2], len(x["changes"]), x["key"])

    add(origin, "baseline")
    if prioritize_seeds:
        for s in old[:3]:
            add(s, "owned_combo")
    strict = [x for x in eligible if x["rank"][2] < origin["rank"][2]]
    add(min(strict, key=lambda x: (x["rank"][2], robustness(x)), default=None), "coverage")
    # Reserve separate seats for the same species and for change of species.
    add(min((x for x in eligible if x["same"]), key=robustness, default=None), "same_species")
    add(min((x for x in eligible if not x["same"]), key=robustness, default=None), "stability")
    for d in (0, 1):
        add(min(eligible, key=lambda x: (x["rank"][d], robustness(x)), default=None), f"shield_{d}")
    add(min((x for x in eligible if len(x["changes"]) == 2), key=robustness, default=None), "pair")
    for s in old:
        add(s, "static")
        if len(plans) >= min(limit - 1, 4):
            break
    # Sample complementary coverage first, not six arbitrary variants of a leader.
    while len(plans) < limit:
        remaining = [s for s in eligible if s["key"] not in picked]
        if not remaining:
            break
        used = {x for team in plans for x in team["roster"]}
        next_item = min(remaining, key=lambda x: (-len(set(x["roster"]) - used), robustness(x)))
        add(next_item, "alternative")
    return plans, dict(evaluated=len(seen), reused=requested-len(seen), pair_trials=attempts,
                       incomplete=sum(s is None for s in seen.values()), pair_width=PAIR_WIDTH,
                       candidate_count=len(pool), team_limit=limit)


def lost_answers(before, after, opponents, matrix):
    """Do not silently trade a known 2-2 answer for a new hole."""
    lost = []
    for foe in opponents:
        old = [core.lookup(matrix, x, foe) for x in before]
        new = [core.lookup(matrix, x, foe) for x in after]
        if None not in old+new and max(old) > 500 >= max(new):
            lost.append(foe)
    return lost


def orders(team, opponents, matrix, *, exclude=(), count=2):
    """Rank all legal 20 groups and 120 orders, without a dynamic Cartesian product.

    Rank at preview, before the opposing lead is known. An opponent may have
    multiple hypotheses. Do not count two hypotheses as two distinct members.
    """
    team = tuple(team)
    # Opponents are unique by clause here, with any IV/move hypotheses in
    # separate cases. Compare leads against the entire preview, not a hidden pick.
    if len(team) != 6 or len(opponents) < 3:
        return [], {}
    targets = list(combinations(opponents, 3))
    lead = {}
    for p in team:
        values = [core.lookup(matrix, p, q, s) for q in opponents for s in DIAGONAL]
        if None in values:
            return [], {"incomplete": True}
        lead[p] = (min(values), sum(values))
    groups = []
    for slots in combinations(range(6), 3):
        trio = tuple(team[i] for i in slots)
        matched = [core.max_matching(trio, t, matrix, s) for t in targets for s in DIAGONAL]
        groups.append(((min(matched), sum(matched)), slots))
    ranked = []
    for quality, slots in groups:
        for a, b, c in permutations(slots):
            # Distinguish both backline orders. Stronger general safety is
            # preferred in the first replacement slot, a heuristic only.
            ranked.append((quality, lead[team[a]], lead[team[b]], (a, b, c)))
    ranked.sort(reverse=True)
    selected = []
    for *_, slots in ranked:
        if slots in exclude or (selected and (slots[0] == selected[0][0] or
                                              set(slots) == set(selected[0]))):
            continue
        selected.append(slots)
        if len(selected) == count:
            break
    return selected, dict(groups=len(groups), orders=len(ranked), opponent_groups=len(targets),
                          matchable=sum(q[0] == 3 for q, _ in groups),
                          worst_matched=max(q[0] for q, _ in groups))
