"""Frozen synthetic controls. Compare two checkouts using one adjudicator."""
from unittest.mock import patch
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import argparse
import json
from random import Random
import subprocess
import sys
import time

if __package__:
    from .party_review_replay import Replay, paired, outcome
else:
    from party_review_replay import Replay, paired, outcome

# Splits 0..4 are development, 5..15 were the first evaluation and are
# regression cases now. Keep their original results, including declines.
SPLITS = [
    (range(8), range(8, 14)),
    ((1, 4, 7, 11, 12, 14, 18, 19), (8, 13, 22, 23, 26, 28)),
    ((14, 15, 19, 22, 26, 32, 39, 43), (6, 20, 25, 30, 34, 45)),
    ((3, 7, 17, 25, 31, 34, 41, 46), (11, 16, 21, 29, 38, 47)),
    ((0, 6, 8, 20, 24, 40, 42, 49), (1, 2, 12, 35, 44, 52)),
    ((2, 12, 16, 21, 27, 38, 45, 50), (3, 9, 18, 33, 42, 51)),
    ((5, 10, 13, 24, 29, 36, 46, 52), (4, 7, 15, 31, 49, 53)),
    ((6, 11, 15, 23, 28, 32, 44, 51), (0, 8, 17, 39, 48, 55)),
    ((4, 8, 10, 19, 21, 36, 39, 53), (5, 12, 14, 34, 42, 55)),
    ((2, 14, 18, 27, 31, 42, 44, 49), (7, 11, 21, 32, 37, 43)),
    ((1, 6, 17, 22, 33, 40, 41, 54), (3, 13, 16, 24, 35, 47)),
    ((7, 9, 15, 25, 28, 30, 34, 35), (10, 12, 20, 27, 49, 54)),
    ((2, 4, 13, 16, 26, 31, 32, 47), (0, 9, 18, 39, 53, 55)),
    ((0, 8, 14, 27, 29, 48, 50, 55), (1, 4, 23, 33, 37, 46)),
    ((5, 16, 20, 35, 37, 42, 43, 54), (2, 9, 26, 28, 31, 52)),
    ((3, 7, 11, 26, 36, 39, 45, 53), (6, 10, 19, 22, 32, 41)),
]
# Fresh independent confirmation after the first negative selection result.
# Fixed seed and count. No filtering on battle outcomes or move compatibility.
for seed in range(2026122300,2026122396):
    sample = Random(seed).sample(range(56),14)
    SPLITS.append((tuple(sample[:8]),tuple(sample[8:])))
# Splits 112..159 are a separate confirmation set fixed before evaluation.
for split in range(112, 160):
    sample = Random(2026122500 + split - 112).sample(range(56), 14)
    SPLITS.append((tuple(sample[:8]), tuple(sample[8:])))

# Second holdout for screening experiments, after 112..159 became diagnostics.
for seed in range(2026122600, 2026122616):
    sample = Random(seed).sample(range(56), 14)
    SPLITS.append((tuple(sample[:8]), tuple(sample[8:])))

# Fixed larger roster pool, to evaluate truncation of the candidate screen.
for seed in range(2026122700, 2026122712):
    sample = Random(seed).sample(range(56), 22)
    SPLITS.append((tuple(sample[:16]), tuple(sample[16:])))

UNSEEN = [(0,4,1),(1,4,5),(2,0,4),(3,5,1),(4,2,3),(5,1,2),
          (0,3,4),(1,2,5),(2,4,5),(3,0,2),(4,1,5),(5,2,3)]


def inputs(r, split):
    own, foe = SPLITS[split]
    pool = r.fixture.cards()
    cards = r.normalize([pool[i] for i in (*own,*foe)])
    return cards, [x["id"] for x in cards]


def plan(r, split, *, exhaustive_check=True):
    cards, ids = inputs(r, split)
    n = len(SPLITS[split][0])
    if n != 8 and exhaustive_check:
        raise ValueError("large pools require --orders-only")
    clauses = {c["id"]:c["roster_clause_id"] for c in cards}
    with patch.object(r.search,"DIAGONAL",r.core.ALL_SHIELDS):
        matrix = r.matrix(cards[:n],cards[n:])
    pool, foes, base = ids[:n], ids[n:], ids[:6]
    mapping = dict(zip(ids,cards))
    frontier = []
    improved = hasattr(r.dynamic, "screen")
    start = perf_counter()
    plans, stats = r.search.shortlist(base,pool,foes,matrix,r.core.weight_rows(cards[n:]),clauses,
                                     **({"frontier":frontier, "cards":mapping} if improved else {}))
    with TemporaryDirectory() as tmp:
        cache = r.fixture.PartyBuilder(Path(tmp))
        screen = {}
        deadline = time.monotonic()+(r.dynamic.CONSTRUCTION_SECONDS if improved else 12)
        if improved:
            plans, screen = r.dynamic.screen(plans,frontier,mapping,foes,r.master,{},cache=cache,
                                             deadline=deadline,cancelled=lambda:False,matrix=matrix)
            from pvpoke_party_evidence import answer_guard
            answer_guard(cache,base,plans,mapping,cards[n:],[],matrix,None,None,None)
        else:
            for p in plans:
                p["lost_answers"] = r.search.lost_answers(base,p["roster"],foes,matrix)
        report = r.dynamic.evaluate(plans,mapping,foes,matrix,r.master,{},cache=cache,
                                    **({"deadline":deadline} if improved else {}))
        interrupted = []
        # Reproduce the application's resume path, recording first-pass
        # shortfalls and the full time spent. Never silently drop a split.
        if improved:
            for _ in range(3):
                if not report["retryable"] or screen.get("retryable"):
                    break
                assert report["mandatory_incomplete"] and report["recommended"]==0
                interrupted.append(dict(retryable=report["retryable"],executed=report["executed"]))
                report = r.dynamic.evaluate(plans,mapping,foes,matrix,r.master,{},cache=cache)
        elapsed = round(perf_counter()-start,3)
        assert not screen.get("retryable") and not report["retryable"], (screen,report["reasons"])
        if improved:
            rerun = r.dynamic.evaluate(plans,mapping,foes,matrix,r.master,{"more":True},cache=cache)
            assert not rerun["retryable"], rerun["reasons"]
            assert report["recommended"] == rerun["recommended"]
            for key in ("paired","best","validated","rotation"):
                assert [p[key] for p in report["plans"]] == [p[key] for p in rerun["plans"]]
        warm_start = perf_counter()
        warm = r.dynamic.evaluate(plans,mapping,foes,matrix,r.master,{},cache=cache)
        warm_seconds = round(perf_counter()-warm_start,3)
        assert not warm["retryable"], warm["reasons"]
        assert report["recommended"] == warm["recommended"]
        exhaustive = []
        if improved and exhaustive_check:
            assert {frozenset(p["roster"]) for p in frontier} == set(map(frozenset, combinations(pool,6)))
            answer_guard(cache,base,frontier,mapping,cards[n:],[],matrix,None,None,None)
            for index in range(1,len(frontier),5):
                batch = [frontier[0],*frontier[index:index+5]]
                ref = r.dynamic.evaluate(batch,mapping,foes,matrix,r.master,{},cache=cache)
                assert not ref["retryable"], ref["reasons"]
                for item in ref["plans"][bool(exhaustive):]:
                    team = item["roster"]
                    weights = r.core.weight_rows(cards[n:])
                    quality = r.core.team_summary(team,foes,matrix,weights)
                    linear = sum(weights[q]*max(r.core.lookup(matrix,x,q) for x in team) for q in foes)
                    complete = [ref["cells"][u["cell"]]["facts"]["end"]["hp"] for u in item["runs"]
                                if u["kind"]=="fixed" and ref["cells"][u["cell"]]["status"]=="completed"]
                    exhaustive.append(dict(team=sorted(ids.index(x) for x in team),
                        holes=len(item["lost_answers"]), linear=round(linear,4),
                        capped=quality["coverage"], bounded=quality["margin"],
                        terminal_hp=round(sum(complete)/len(complete),4) if complete else None,
                        decision=item["decision"], gain=item["paired"]["win_gain"],
                        losses=item["paired"]["lost"], lower=item["paired"]["lower"],
                        missing=item["counts"]["uncomputed"]))
    winner = report["plans"][report["recommended"]]
    roster = [ids.index(x) for x in winner["roster"]]
    def picks(p):
        b = p.get("best")
        if b is None:
            return None
        return [[ids.index(p["roster"][i]) for i in b["slots"]],b["policy"]]
    return dict(diagnostics=[dict(decision=p["decision"], panels=[
                    [d["lower"],d["regressed"],d["dropped"],d["uncomputed_to_loss"]] if d else []
                    for d in [p["paired"],p.get("rotation"),p.get("validated")]]) for p in report["plans"]] if improved else [],
                exhaustive=exhaustive,roster=roster,warm_seconds=warm_seconds,
                warm_executed=warm["executed"], selection=picks(winner), original=picks(report["plans"][0]),
                finalists=[[ids.index(x) for x in p["roster"]] for p in plans],
                screened=screen, selected=report["recommended"], seconds=elapsed,
                interrupted=interrupted, executed=report["executed"]+sum(a["executed"] for a in interrupted),
                reused=report["reused"], reasons=report["reasons"],
                fixed=winner["counts"], common=winner["paired"]["common"],
                measured=stats["evaluated"], cases=[[ids.index(x)-n for x in group] for group in report["cases"]])


def verify(r, split, before, after):
    cards, _ = inputs(r, split)
    n = len(SPLITS[split][0])
    def key(order):
        return order[0], frozenset(order[1:])
    assert len(set(map(key,UNSEEN))) == len(UNSEEN)
    assert not set(map(key,UNSEEN)).intersection(key(c) for p in (before,after) for c in p["cases"])
    # Same input, varying a held-out IV, moves and seed in separate trials.
    def run(c, seed, changed_slot=None):
        trios = []
        for p in (before,after):
            lineup = p["selection"]
            trios.append((tuple(lineup[0]),lineup[1]) if lineup else None)
            trios.extend((tuple(p["roster"][i] for i in slots),"standard")
                         for slots in ((0,3,5),(2,4,1),(1,5,4),(4,2,0)))
        for p in (before,after):
            pick = p["original"]
            trios.append((tuple(pick[0]),pick[1]) if pick else None)
        tests = [[(own,tuple(i+n for i in order),policy,("standard","save_shield","catch")[j%3])
                  for j,order in enumerate(UNSEEN) if changed_slot is None or changed_slot in order] if trio else []
                 for trio in trios for own,policy in [trio or ((),None)]]
        unique = list(dict.fromkeys(t for ts in tests for t in ts))
        prepared = [r.dynamic.battle.prepared_card(x) for x in c]
        rows = []
        for i in range(0,len(unique),48):
            rows.extend(r.dynamic._run_stage(r.game_path,r.digest,prepared,unique[i:i+48],10,seed=seed))
        assert all(outcome(row) in {"W","D","L","clock","unsupported"} for row in rows)
        results = dict(zip(unique,rows,strict=True))
        return [[results[t] for t in ts] for ts in tests]

    groups = [run(cards,71),run(cards,127)]
    raw = r.fixture.cards()[SPLITS[split][1][0]]
    alt, = r.normalize([dict(raw,atk=3,hp=14)])
    assert alt["id"]!=cards[n]["id"]
    groups.append(run(cards[:n]+[alt]+cards[n+1:],71,0))
    changed = cards.copy()
    m = cards[n+1]
    choices = sorted(set(r.species[m["species"]]["chargedMoves"])-{m["charged1"],m["charged2"],"FRUSTRATION","RETURN"})
    if choices:
        source = r.fixture.cards()[SPLITS[split][1][1]]
        changed[n+1], = r.normalize([dict(source,charged2=choices[0])])
        assert changed[n+1]["id"]!=m["id"]
        groups.append(run(changed,71,1))
    def collect(lo,hi):
        return [row for group in groups for trials in group[lo:hi] for row in trials]
    return dict(coverage=[bool(before["selection"]),bool(after["selection"])],
                same_roster=paired(collect(10,11),collect(11,12)) if before["original"] and after["original"] else None,
                per_change=[dict(selection=paired(g[0],g[5]) if g[0] and g[5] else None,
                   exchange=paired(sum(g[1:5],[]),sum(g[6:10],[]))) for g in groups],
                selection=paired(collect(0,1),collect(5,6)) if before["selection"] and after["selection"] else None,
                exchange=paired(collect(1,5),collect(6,10)),changed_move=bool(choices))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--baseline",type=Path)
    p.add_argument("--orders-only",action="store_true",help="Skip exhaustive diagnostics, retain full production plan")
    p.add_argument("--splits",nargs="+",type=int,default=[0])
    args = p.parse_args()
    r = Replay(args.root.resolve())
    if args.baseline:
        command = [sys.executable, __file__, "--root", str(args.baseline),
                   "--splits", *map(str, args.splits)]
        if args.orders_only:
            command.append("--orders-only")
        proc = subprocess.run(command, capture_output=True, check=True)
        old = [json.loads(line) for line in proc.stdout.splitlines()]
        returned_splits = [row.get("split") for row in old]
        if returned_splits != args.splits:
            p.error(f"baseline returned splits {returned_splits}, expected {args.splits}")
    for j,split in enumerate(args.splits):
        new = plan(r,split,exhaustive_check=not args.orders_only)
        row = dict(split=split, plan=new)
        if args.baseline:
            before = old[j]["plan"]
            row.update(before=before, held_out=verify(r,split,before,new))
        print(json.dumps(row,sort_keys=True),flush=True)


if __name__=="__main__":
    main()
