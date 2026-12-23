"""Preview-only evidence. Never use private battle state or change inventory."""
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import pvpoke_party_core as core
from pvpoke_iv_search import profile_boundaries
from pvpoke_missing_analysis import AnalysisUnavailable
from pvpoke_party_search import DIAGONAL


def targets_for(foes, base, matrix, weights):
    """Preserve explicit picks upstream. Stratify the preset on baseline risk."""
    def profile(card):
        key = card["id"]
        answers = [[core.lookup(matrix, x, key, sh) for x in base] for sh in DIAGONAL]
        known = [col for col in answers if None not in col]
        n = min((sum(x>500 for x in col) for col in known), default=7)
        worst = min((max(col) for col in known), default=1001)
        return n, -weights.get(key,0), worst, card["species"], key

    risk = sorted(foes,key=profile)
    common = sorted(foes,key=lambda c:(-weights.get(c["id"],0), c["species"], c["id"]))
    seen, result = set(), []
    for pair in zip(risk,common):
        for card in pair:
            clause = card["roster_clause_id"]
            if clause in seen:
                continue
            result.append(card)
            seen.add(clause)
            if len(result)==6:
                return result
    return result


def _eligible(card, species):
    s = card["species"]
    gm = species.get(s,{})
    return (card.get("charged2") and not card.get("charged3") and
            not gm.get("formChange") and gm.get("originalFormId",s) in (None,s) and
            not s.startswith(("aegislash","cramorant","minior","mimikyu")))


def boundaries(pool, base, targets, species, path):
    """Per-hit thresholds on identical opponents with neutral stages."""
    same = {x["species"]:x for x in base}
    rows = {x["id"]:x for x in pool if x["species"] in same and _eligible(x,species)}
    foes = [q for q in targets if _eligible(q,species)]
    if not foes or not any(k!=same[p["species"]]["id"] for k,p in rows.items()):
        return {}, "no_pair"
    try:
        profiles = profile_boundaries(path,Path(__file__).parent/"vendor"/"pvpoke",rows,
            [dict(opponent=q,buffs=[[0,0],[0,0]]) for q in foes])
    except AnalysisUnavailable:
        return {}, "unavailable"
    result = {}
    for k, row in rows.items():
        ref = same[row["species"]]
        if ref["id"]==k or ref["id"] not in profiles:
            continue
        changes = []
        for q, left, right in zip(foes,profiles[ref["id"]],profiles[k]):
            # Distinguish actual fast breakpoints from merely changing the move.
            delta = {}
            for name,index in (("cmp",1),("dealt",2),("received",3)):
                if left[index]!=right[index]:
                    delta[name]=[left[index],right[index]]
            # Count how many identical unshielded blows can be survived.
            for name,index in (("fast_survived",3),("first_survived",6),("second_survived",7)):
                old,new = ((p[0]-1)//p[index] for p in (left,right))
                if old!=new:
                    delta[name]=[old,new]
            if delta:
                changes.append(dict(opponent=q["id"],**delta))
        result[k]=dict(reference=ref["id"],fast_changed=ref["fast"]!=row["fast"],
                       hp=[profiles[ref["id"]][0][0],profiles[k][0][0]],changes=changes)
    return result, "profiled" if len(foes)==len(targets) else "partial"


def role_conflicts(team, foes, matrix):
    """Check shared answers with a joint two-shield budget on each side."""
    conflicts = []
    for a,b in combinations(foes,2):
        def answers(q,sh):
            return {x for x in team if (core.lookup(matrix,x,q,sh) or 0)>500}
        if any(core.lookup(matrix,x,q,s) is None for x in team for q in (a,b) for s in core.ALL_SHIELDS):
            continue
        shared = [x for x in team if all(answers(q,(0,0))=={x} for q in (a,b))]
        vulnerable = []
        for u,v in ((0,0),(1,0),(0,1),(1,1),(2,0),(0,2)):
            if not any(x!=y for i in range(3) for j in range(3-i)
                       for x in answers(a,(i,u)) for y in answers(b,(j,v))):
                vulnerable.append([u,v])
        if shared or vulnerable:
            conflicts.append(dict(foes=[a,b],shared=shared,blocked=vulnerable))
    return sorted(conflicts,key=lambda c:(not c["shared"],-len(c["blocked"]),c["foes"]))


def answer_guard(builder, initial, plans, cards, targets, meta, matrix, versions, engine, work):
    """Check all known sole answers, including non-sampled meta hypotheses.

    Extra simulation is needed only if every old answer left the roster. A
    single replacement win suffices. Missing evidence is not a known loss.
    """
    scope = {q["id"]:q for q in [*meta,*targets]}
    needed = defaultdict(set)
    at_risk = []
    for foe in scope:
        for shield in core.ALL_SHIELDS:
            old = [core.lookup(matrix,x,foe,shield) for x in initial]
            # A known answer is still evidence when another slot has no
            # result. Entirely unmeasured directions cannot establish a loss.
            winners = {x for x,v in zip(initial,old) if v is not None and v>500}
            if not winners:
                continue
            for i,p in enumerate(plans[1:],1):
                if winners.intersection(p["roster"]):
                    continue
                new = {x for x in p["roster"] if x not in initial or core.lookup(matrix,x,foe,shield) is None}
                at_risk.append((i,foe,shield,new))
                needed[shield].update((x,foe) for x in new if core.lookup(matrix,x,foe,shield) is None)
    for sh,pairs in needed.items():
        by_own = defaultdict(set)
        for x,q in pairs:
            by_own[x].add(q)
        for x,qs in by_own.items():
            matrix,_ = builder._matrix(None,[cards[x]],[scope[q] for q in sorted(qs)],versions,
                engine,work,enemy_ids=set(),full_conditions=True,known=matrix,shields_list=[sh])
    for p in plans:
        p.update(lost_answers=[],answer_risks=[],missing=False)
    for i,q,sh,new in at_risk:
        p=plans[i]
        values=[core.lookup(matrix,x,q,sh) for x in new]
        if any(v is not None and v>500 for v in values):
            continue
        if None in values:
            p["missing"]=True
        elif q not in p["lost_answers"]:
            p["lost_answers"].append(q)
        p["answer_risks"].append(dict(foe=q,shield=list(sh),unknown=None in values))
    return len(scope)
