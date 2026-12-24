"""Team-preview hypotheses. No battle outcomes or hidden choices enter selection."""
from itertools import combinations, permutations
from functools import lru_cache

import pvpoke_party_core as core


def templates(team, public_six, matrix):
    """Choose representative structures, preserving the full six-to-three universe.

    A and B here are tactical roles, not positions on a registration sheet.
    A repeated role never means repeating the same Pokémon.
    """
    @lru_cache(None)
    def value(p, q):
        values = [core.lookup(matrix, p, q, (n, n)) for n in range(3)]
        if None in values:
            raise ValueError("選出の仮説を作る対面が不足しています")
        return sum(values) / 3 - 500

    def rescue(a, b):
        return sum(max(0, min(value(a, q), -value(b, q))) for q in public_six)

    def lure(a, b, c):
        # Shared pursuer of both backs which the lead can remove.
        chased = sum(max(0, min(value(a,q), -value(b,q), -value(c,q))) for q in public_six)
        finish = sum(max(0, min(-value(a,q), value(b,q), value(c,q))) for q in public_six)
        return chased * finish

    def pressure(pair):
        a, b = pair
        # Few distinct answers and a strong best member in each matchup.
        return (sum(min(value(a,q), value(b,q)) > 0 for q in public_six),
                sum(max(value(a,q), value(b,q)) for q in public_six))

    def safety(k):
        return min(value(k,q) for q in public_six)

    pairs = list(combinations(sorted(team), 2))
    threat = max(pairs, key=pressure)
    complement = max(pairs, key=lambda p: (rescue(*p)*rescue(*p[::-1]), pressure(p)))
    x = max(sorted(set(team)-set(complement)), key=safety)
    abb = max(permutations(sorted(team), 3), key=lambda p: lure(*p))
    a, b = complement
    # These are possible structures, not a frequency distribution.
    patterns = {"pressure": [tuple([k, *threat]) for k in sorted(set(team)-set(threat),
                                                                  key=lambda p: (-safety(p),p))],
                "XAB": [(x,a,b)], "ABX": [(a,x,b),(b,x,a)]}
    if lure(*abb) > 0:
        patterns["ABB"] = [abb]
    return patterns


def counters(team, backs, public_six, matrix, *, clause=None, fixed=(), expected_lead=None):
    """Assign different counters, with at most two shields per side.

    Rank the *pair* before choosing a lead that protects their common holes.
    Reject pairs that require impossible shield budgets. A partial solution is
    a hypothesis, never a guaranteed counter.
    """
    if len(set(backs)) != 2 or not set(backs) <= set(public_six):
        raise ValueError("相手の控え候補が不正です")
    a, b = backs
    allocations = [(i,j) for i in range(3) for j in range(3-i)]
    options = []
    def group(k):
        return clause[k] if clause else k
    pinned = {group(k): k for k in fixed}
    team = sorted(k for k in team if pinned.get(group(k),k)==k)
    for c, d in permutations(team, 2):
        if group(c)==group(d):
            continue
        left = [core.lookup(matrix, c,a,s) for s in core.ALL_SHIELDS]
        right = [core.lookup(matrix, d,b,s) for s in core.ALL_SHIELDS]
        if None in left or None in right:
            continue
        # Counter means a genuine answer at equal shields, not just 2 vs 0.
        if any(max(v[0],v[4],v[8]) <= 500 for v in (left,right)):
            continue
        margins = [max(min(left[3*i+u],right[3*j+v]) for i,j in allocations)-500
                   for u,v in allocations]
        if max(margins) <= 0:
            continue
        for lead in team:
            if group(lead) in (group(c),group(d)) or len({*fixed,lead,c,d})>6:
                continue
            protection = 0
            safety, first = [], []
            for q in public_six:
                for n in (0,1,2):
                    z = [core.lookup(matrix,k,q,(n,n)) for k in (lead,c,d)]
                    if None in z:
                        break
                    safety.append(z[0])
                    if q == expected_lead:
                        first.append(z[0])
                    protection += max(0,min(z[0]-500,500-z[1],500-z[2]))
                else:
                    continue
                break
            else:
                options.append(((sum(x>0 for x in margins),protection,min(margins),sum(margins),
                                 min(first,default=0),sum(first),min(safety),sum(safety)),
                                (lead,c,d)))
    if not options:
        return None
    rank, order = max(options)
    return dict(order=order, targets=tuple(backs), covered=rank[0], tested=len(allocations),
                lead_rescue=rank[1]>0)


def prediction(forecast, preview, specified=None):
    if specified:
        if not set(specified) <= set(preview):
            raise ValueError("指定の後続候補が相手6体に含まれません")
        # A user hypothesis is not evidence of the actual lead.
        return "specified", None, tuple(specified)
    role = "ABB" if "ABB" in forecast else "pressure"
    lead, *backs = forecast[role][0]
    return role, lead, backs


def plan(ours, theirs, public_ours, public_theirs, matrix, *, focus=None):
    """Freeze both sides' tactics from their own cards and the opposing preview."""
    import pvpoke_party_search as search
    enemy = templates(theirs, public_ours, matrix)
    own = templates(ours, public_theirs, matrix)
    # Predict the opponent's likely backline using public replicas only.
    expected = templates(public_theirs, public_ours, matrix)
    anticipated = templates(public_ours, public_theirs, matrix)
    def reply(team, preview, forecast, specified=None):
        role, lead, backs = prediction(forecast,preview,specified)
        acc = counters(team, backs, preview, matrix, expected_lead=lead)
        if acc:
            acc["against"] = role
        return acc
    acc = reply(ours, public_theirs, expected, focus)
    if focus:
        backs = [theirs[public_theirs.index(k)] for k in focus]
        enemy["specified"] = [(k,*backs) for k in theirs if k not in backs]
    counter = reply(theirs, public_ours, anticipated)
    if counter:
        enemy["ACC" if counter["against"]=="ABB" else "reply"] = [counter["order"]]
    if acc:
        own["ACC" if acc["against"] in ("ABB","specified") else "reply"] = [acc["order"]]
    slots, search_stats = search.orders(ours, public_theirs, matrix, count=4)
    if not slots:
        raise ValueError("全選出の比較に必要な対面が不足しています")
    primary = tuple(ours[i] for i in slots[0])
    choices = [("standard",primary)]
    for label in ("ACC","reply","XAB","ABB","ABX"):
        for order in own.get(label,[]):
            if order[0]!=primary[0] or set(order)!=set(primary):
                choices.append((label,order))
                break
        if len(choices)>1:
            break
    if len(choices)==1 and len(slots)>1:
        choices.append(("alternative",tuple(ours[i] for i in slots[1])))
    # Third precommitted line deliberately changes lead and group. No outcomes used.
    reserve = next((tuple(ours[i] for i in group) for group in slots[2:]+slots[1:2]
                    if all(ours[group[0]]!=o[0] and {ours[i] for i in group}!=set(o)
                           for _,o in choices)),None)
    # Order by threat for early timeouts but retain every lead/bench combination.
    def key(t):
        return (t[0],*sorted(t[1:]))
    tags = {}
    for label, rows in enemy.items():
        for row in rows:
            tags.setdefault(key(row),[]).append(label)
    universe = [key(t) for t in core.role_orders(theirs)]
    danger = set(enemy["pressure"][0][1:])
    priority = [t for t in universe if danger<=set(t)]
    ordered = list(dict.fromkeys([*tags, *priority, *universe]))
    return dict(choices=choices,reserve=reserve,search=search_stats, acc=acc, counter=counter, enemy=ordered,
                tags=[tags.get(k,[]) for k in ordered], structures=own)
