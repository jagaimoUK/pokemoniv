"""Offline synthetic audit. Report every split, including failures and regressions."""
import json
import time
from itertools import combinations, permutations, product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest.mock import patch

from party_reliability_check import Replay, SPLITS


def score(team, foes, matrix):
    # Separate exhaustive reference for equal-weight, fully populated tiny fixtures.
    shields = list(product(range(3), repeat=2))
    pairs = list(combinations(foes, 2))
    cells = [[matrix[p,q,s] for p in team] for q in foes for s in shields]
    wins = [sum(v>500 for v in c) for c in cells]
    strong = [sum(v>=550 for v in c) for c in cells]
    splits = [(a,b) for a,b in shields if a+b<=2]
    blocked = sum(not any(matrix[x,f,(i,u)]>500 and matrix[y,g,(j,v)]>500
                          for x,y in permutations(team,2) for i,j in splits)
                  for f,g in pairs for u,v in splits)
    return (wins.count(0),blocked,wins.count(1),-sum(n>0 for n in strong),-sum(n>1 for n in strong))


def audit(r, split, subset):
    import pvpoke_party_field as field
    from pvpoke_party_pair_build import propose
    from pvpoke_app_catalog import enrich_catalog
    from pvpoke_calculation_version import calculation_version
    t0 = time.monotonic()
    engine = r.fixture.engine
    engine.DATA = r.fixture.SEED
    enrich_catalog(r.catalog,r.species)
    pool = r.fixture.cards()
    cards = r.normalize([pool[i] for i in subset])
    data = {p["id"]:p for p in cards}
    ids = list(data)
    assert len(ids)==14
    clause = {k:c["roster_clause_id"] for k,c in data.items()}
    weights = r.core.weight_rows(cards[8:])
    foes = ids[8:]
    with patch.object(r.search,"DIAGONAL",r.core.ALL_SHIELDS):
        matrix = r.matrix(cards[:8],cards[8:])
    base = r.fixture.PartyBuilder._build_legal(ids[:8],foes,matrix,weights,[],clause,{})["roster"]
    start = time.monotonic()
    pair = propose(ids[:8],foes,matrix,weights,[],clause)[0]["roster"]
    search_ms = round(1000*(time.monotonic()-start),2)
    legal = [t for t in combinations(ids[:8],6) if len({clause[k] for k in t})==6]
    best = min(score(t,foes,matrix) for t in legal)
    with TemporaryDirectory() as path:
        work = Path(path)
        b = r.fixture.PartyBuilder(work)
        params = dict(pool=cards[:8],locked=[],indices=[],meta=cards[8:],weights=weights,
                      enemy=cards[8:],version=calculation_version(engine.DATA),engine=engine,
                      catalog=r.catalog,species=r.species,cpms=r.cpms,work=work,inventory=None)
        args = dict(mode="build",build_source="theory")
        if split==78:
            args["watch_backs"] = [0,4]
        result = field.run(b,args,None,**params)
        assert set(pair)==set(result["teams"][0])
        teams = [base,*result["teams"]]
        public = {}
        for k in ids:
            row = b._default_member_row(data[k]["species"],r.catalog)
            if row["charged2"]==row["charged1"]:
                row["charged2"]=""
            p = r.normalize([row])[0]
            public[k]=p["id"]
            data[p["id"]]=p
        with patch.object(r.search,"DIAGONAL",r.core.ALL_SHIELDS):
            whole = r.matrix(list(data.values()),list(data.values()))
        watch = [public[foes[i]] for i in args["watch_backs"]] if split==78 else None
        m = field.evaluate(b,teams,foes,public,whole,data,r.master,time.monotonic()+30,watch)
    def names(keys):
        return [data[k]["species"] for k in keys]
    def desc(team,p,source):
        d = p["difference"][0]
        a = p["acc"]
        return dict(source=source,team=names(team),primary=names(p["choices"][0][1]),
                    alternate=p["choices"][1][0],second=names(p["choices"][1][1]),
                    target=names(a["targets"]) if a else [],covered=a["covered"] if a else None,
                    reserve=names(p["reserve"]),reserve_outcomes=p["extra"]["outcomes"],
                    outcomes=[x["outcomes"] for x in p["results"]],primary_delta=d,
                    lost_to=[names(m["panel"][i]) for i in d["worse"]])
    return dict(split=split,count=len(legal),reference=best,proposed=score(pair,foes,matrix),
                found=score(pair,foes,matrix)==best,search_ms=search_ms,
                seconds=round(time.monotonic()-t0,3),opponent=names(foes),
                panel=[names(t) for t in m["panel"]],comparison=result["aggregate"]["comparison"],
                pinned=names(result["origins"][1]["counter"]["order"]) if len(result["origins"])>1
                and result["origins"][1].get("counter") else [],
                plans=[desc(t,p,s) for t,p,s in zip(teams,m["plans"],
                        ["legacy",*(x["source"] for x in result["origins"])],strict=True)])


if __name__=="__main__":
    r = Replay(Path(__file__).resolve().parents[1])
    cases = {k:[*SPLITS[k][0],*SPLITS[k][1]] for k in (78,110)}
    for seed in range(2026122401,2026122404):
        cases[seed] = Random(seed).sample(range(56),14)
    for k,group in cases.items():
        print(json.dumps(audit(r,k,group)),flush=True)
