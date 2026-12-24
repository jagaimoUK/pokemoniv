"""Second-stage construction search using only already computed matchup cells."""
from itertools import combinations, permutations

import pvpoke_party_core as core

MAX_TEAMS = 6
PAIR_WIDTH = 6
DIAGONAL = ((0, 0), (1, 1), (2, 2))


def stable_card(card, key):
    """Move slots belong in the replay identity, never in a ranking tie."""
    return (card.get("species", ""), card.get("fast", ""),
            tuple(sorted(k for k in (card.get("charged1"),card.get("charged2")) if k)),
            tuple(card.get(x,0) for x in ("atk","def","hp","level","cp")), key)


def align(base, roster, clauses, *, stable=None):
    """Keep identical and same-species slots in place for counterfactual comparisons."""
    order = stable.__getitem__ if stable else clauses.__getitem__
    remaining = sorted((key for key in roster if key not in base), key=order)
    result = [key if key in roster else None for key in base]
    for i, key in enumerate(base):
        sibling = next((x for x in remaining if clauses[x] == clauses[key]), None)
        if sibling is not None:
            result[i] = sibling
            remaining.remove(sibling)
    for i in sorted((i for i,x in enumerate(result) if x is None), key=lambda j:order(base[j])):
        result[i] = remaining.pop(0)
    return tuple(result)


def shortlist(base, pool, opponents, matrix, weights, clauses, *, locked=(), seeds=(),
              allowed=None, limit=MAX_TEAMS, origins=None, prioritize_seeds=False,
              frontier=None, boundary_ids=(), cards=None, history_ids=()):
    """Bounded one/two-slot restarts from the actual static winner or editor six.

    Score the same targets for every team. The old beam/local results are seeds,
    not a filter. The shortlist itself is not evidence for changing the winner.
    """
    base = tuple(base)
    if (len(base) != 6 or len({clauses[x] for x in base}) != 6 or not opponents
            or not 1 <= limit <= MAX_TEAMS or len(pool) > 48):
        raise ValueError("構築比較の候補範囲が不正です")
    locked = set(locked)
    stable = {x:stable_card((cards or {}).get(x,{"species":clauses[x]}),x) for x in pool}
    available = sorted((i for i in range(6) if i not in locked), key=lambda i: stable[base[i]])
    pool = sorted(pool,key=stable.__getitem__)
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
                      backup=backup, key=key, margin=sum(p["margin"] for p in profiles))
        seen[key] = result
        return result

    origin = assess(base)
    if origin is None:
        return [dict(roster=list(base), reason="baseline")], {"incomplete": True, "evaluated": 1}
    old = []
    for team in seeds:
        if len(team) != 6 or len({clauses[x] for x in team}) != 6:
            continue
        item = assess(align(base, team, clauses, stable=stable))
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

    # A history-only IV can be compared but cannot win in owned mode.
    # Keep its measured single swap for display, without consuming the
    # pair starts or the screening queue of usable alternatives. If there
    # are no legal alternatives, retain the full history comparison.
    history = set(history_ids)
    references = []
    if history and limit >= 3 and any(x and x["changes"] and history.isdisjoint(x["roster"])
                                      for x in seen.values()):
        references = [item for group in singles.values() for key, item in group if key in history]
    if references:
        old = [x for x in old if history.isdisjoint(x["roster"])]
        singles = {i: [(key, item) for key, item in group if key not in history]
                   for i, group in singles.items()}

    # Take different specialists per slot, including candidates that individually
    # worsen the rank. A/C and B/D can cover complementary holes only together.
    starts = {}
    for i, group in singles.items():
        choices = []
        orderings = [
            sorted(group, key=lambda x: (x[1]["rank"][d], x[1]["worst"], stable[x[0]]))
            for d in (2, 0, 1)
        ]
        orderings.append(sorted(group, key=lambda x: (-x[1]["backup"], stable[x[0]])))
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

    eligible = [s for s in seen.values() if s and s["changes"]
                and (not references or history.isdisjoint(s["roster"]))]
    plans = []
    picked = set()

    def add(item, reason):
        if item and item["key"] not in picked and len(plans) < limit:
            picked.add(item["key"])
            plans.append(dict(roster=list(item["roster"]), reason=reason))

    def robustness(x):
        return (x["worst"], -x["backup"], x["rank"][2], -x["margin"], len(x["changes"]), tuple(sorted(stable[k] for k in x["roster"])))

    add(origin, "baseline")
    if prioritize_seeds and old:
        add(old[0], "owned_combo")
    # A novel per-hit damage/CMP boundary is a reason to simulate, not
    # evidence of a win. Never infer ownership or override a lock here.
    boundary = set(boundary_ids)
    if boundary:
        add(min((x for x in eligible if x["same"] and len(x["changes"]) == 1
                 and boundary.intersection(x["roster"])), key=robustness, default=None), "boundary")
    if prioritize_seeds:
        for s in old[1:3]:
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
    if references:
        # Reserve one comparison, using spare seats only when the main
        # search could not fill them. Keep the original and reserved seats.
        if len(plans) == limit:
            plans.pop()
        for item in sorted(references, key=robustness)[:limit - len(plans)]:
            add(item, "history_hypothesis")
    if frontier is not None:
        # When there are only eight species, all 28 legal sets fit in
        # the two-slot neighbourhood. For larger inputs stratify by changed
        # incumbent (including static losers) before taking further pairs.
        frontier.append(plans[0])
        queue = sorted(eligible, key=robustness)
        buckets = {}
        for x in queue:
            key = tuple(sorted(stable[base[i]] for i in x["changes"]))
            buckets.setdefault(key, []).append(x)
        while buckets and len(frontier) < 64:
            for k in sorted(buckets, key=lambda x:(len(x),x)):
                x = buckets[k].pop(0)
                frontier.append(dict(roster=list(x["roster"]), reason="probe"))
                if not buckets[k]:
                    del buckets[k]
                if len(frontier) == 64:
                    break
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


def orders(team, opponents, matrix, *, exclude=(), count=2, cards=None):
    """Rank all legal 20 groups and 120 orders, without a dynamic Cartesian product.

    Rank at preview, before the opposing lead is known. An opponent may have
    multiple hypotheses. Do not count two hypotheses as two distinct members.
    """
    team = tuple(team)
    # Opponents are unique by clause here, with any IV/move hypotheses in
    # separate cases. Compare leads against the entire preview, not a hidden pick.
    if len(team) != 6 or len(opponents) < 3:
        return [], {}
    stable = {p: stable_card((cards or {}).get(p,{}),p) for p in team}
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
            # Stable even when equivalent bench roles are registered in a
            # different order. Lead safety does not reveal a hidden selection.
            ranked.append((quality, lead[team[a]], lead[team[b]],
                           tuple(stable[team[j]] for j in (a,b,c)), (a, b, c)))
    ranked.sort(reverse=True)
    selected = []
    # Keep the strongest coverage line and its distinct alternative.
    # Also sample a high-pressure lead and the lowest exposure to counters.
    # Each choice has a different lead and backline combination.
    def take(ordering):
        for *_, slots in ordering:
            if slots in exclude or any(slots[0] == s[0] or set(slots)==set(s) for s in selected):
                continue
            selected.append(slots)
            return

    for n in range(count):
        if n == 2:
            take(sorted(ranked,key=lambda x:(x[1][1],x[0],x[2]),reverse=True))
        elif n == 3:
            take(sorted(ranked,key=lambda x:(x[1][0],x[0],x[1][1]),reverse=True))
        else:
            take(ranked)
    return selected, dict(groups=len(groups), orders=len(ranked), opponent_groups=len(targets),
                          matchable=sum(q[0] == 3 for q, _ in groups),
                          worst_matched=max(q[0] for q, _ in groups))
