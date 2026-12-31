"""Reproducible local synthetic experiment. Print only aggregate and synthetic evidence."""
from collections import Counter
from contextlib import closing
import csv
from hashlib import sha256
from itertools import combinations, permutations, product
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import pvpoke_batch_v2 as engine
from pvpoke_battle_service import BattleService
from pvpoke_calculation_version import calculation_version
from pvpoke_data_snapshot import FILES, SEED
from pvpoke_direct_backend import DirectMatrixClient
from pvpoke_party_backend import PartyBuilder
import pvpoke_role_shadow as model

# Predeclared, disjoint third partner/enemy groups. K is an additional unseen species panel.
FRIENDS = (("clodsire","wigglytuff"),("azumarill","skarmory"),("altaria","charjabug"))
FOES = (("fearow","azumarill","skarmory"),("fearow","clodsire","wigglytuff"),
        ("dewgong","malamar","diggersby"))
UNSEEN = ("feraligatr","medicham","corsola_galarian","dunsparce","jellicent","jumpluff")
UNSEEN2 = ("stunfisk_galarian","ninetales","grumpig","furret","milotic","carbink")
IVS = [(0,15,15),(15,0,0),(0,15,14),(7,8,12),(10,12,10),(3,14,12)]
LABELS = "ABCDEF"
BUDGET = 4
# All six possible leads; no evaluation results enter choose_three.
HELD = ((0,1,2),(1,2,3),(2,3,4),(3,4,5),(4,5,0),(5,0,1))


def summary(rows):
    return dict(Counter(r["kind"] if r["score"] is None else str(r["score"]) for r in rows))


def perf(rows):
    samples=sorted(r["ms"] for r in rows)
    return dict(n=len(rows),hits=sum(r["cached"] for r in rows),
                p50=round(samples[math.ceil(len(rows)*.50)-1],4),
                p95=round(samples[math.ceil(len(rows)*.95)-1],4),
                total_ms=round(sum(samples),2))


def compare_subsets(rows, selected, top):
    # One population for all subsets. Count unresolved outcomes separately.
    sets=["".join(s) for s in combinations(LABELS,BUDGET)]
    core={k for k,v in selected.items() if v!="audit"}
    draws=[s for s in sets if core<=set(s)] if "audit" in selected.values() else []
    def estimate(data):
        misses={s:0 for s in sets}
        unknown={s:0 for s in sets}
        cases=undecided=0
        for r in data:
            winners={k for k,v in r.items() if v["score"]==1}
            missing={k for k,v in r.items() if v["score"] is None}
            if not winners:
                undecided+=bool(missing)
                continue
            cases+=1
            for s in sets:
                if winners.isdisjoint(s):
                    if missing.isdisjoint(s):
                        misses[s]+=1
                    else:
                        unknown[s]+=1
        return dict(n=len(data),wins=cases,unknown_opportunities=undecided,
                    missed=misses,indeterminate=unknown,
                    audit_expected=sum(misses[s] for s in draws)/len(draws) if draws else None,
                    audit_possible=sum(unknown[s] for s in draws)/len(draws) if draws else None)
    complete=[r for r in rows if all(v["score"] is not None for v in r.values())]
    aligned=[r for r in complete if len({v["rng"] for v in r.values()})==1]
    return dict(top="".join(sorted(top)),candidate="".join(sorted(selected)),audit_options=draws,
                full=estimate(rows),complete=estimate(complete),aligned=estimate(aligned))


def evaluate(work):
    for f,(_,expected) in FILES.items():
        assert sha256((SEED/f).read_bytes()).hexdigest()==expected
    _,cpms,sp=engine.game_data()
    cat={k:dict(fastMoves=r["fastMoves"],chargedMoves=engine.charged_move_pool(r)) for k,r in sp.items()}
    raw={r["species"]:{k:r[k] for k in engine.HEADER}
         for r in json.loads(Path("tests/fixtures/strategy_rows.json").read_text())}
    with open("pvpoke_meta_opponents.csv") as f:
        for row in csv.reader(f):
            raw.setdefault(row[0],dict(zip(engine.HEADER[:4],row)))
    def norm(r):
        return PartyBuilder._normalize([r],cat,sp,cpms,engine,"audit",level_policy="preset")[0]
    def card(name,iv):
        return norm({**raw[name],**dict(zip(engine.HEADER[4:],iv))})
    locked=Path("tests/holdout_roles.json").read_bytes()
    assert sha256(locked).hexdigest()=="98fe94807a688d82137a924365bb5d5d7004995930b6cfce1fa779c77bf20b11"
    panel=json.loads(locked)
    rows={s:norm(raw[s]) for group in (*FRIENDS,*FOES,UNSEEN,UNSEEN2,*panel["friends"],*panel["foes"]) for s in group}
    variants={k:card("quagsire",iv) for k,iv in zip(LABELS,IVS)}
    def get(keys):
        return [rows[s] for s in keys]
    master=engine.DATA/"gamemaster.json"
    report={"snapshot":sha256(master.read_bytes()).hexdigest(),"version":calculation_version(engine.DATA),
            "inputs":{k:[r["species"],r["level"],r["cp"]] for k,r in {**variants,**rows}.items()}}
    with closing(DirectMatrixClient(gamemaster=master,log_dir=work)) as client:
        service=BattleService(client)
        group={k:model.role(service,v,rows["fearow"],max_spend=1) for k,v in variants.items()}
        bonus={k:model.role(service,v,rows["azumarill"],(2,2),max_spend=1,required=False)
               for k,v in variants.items()}
        report["roles"]={k:[group[k],bonus[k]] for k in LABELS}
        scores={k:0 for k in LABELS}
        for shields in engine.SCENARIOS["all"]:
            for k,values in zip(LABELS,client.simulate(list(variants.values()),get(FOES[0]),shields)[1:],strict=True):
                scores[k]+=sum(int(float(x)>500) for x in values[1:4])*(2 if shields in ((0,0),(1,1)) else 1)
        ranked=sorted(scores,key=lambda k:(-scores[k],k))
        report["screen"]=model.screen(scores,[group,bonus],BUDGET,seed=31)
        selected=report["screen"]["selected"]
        report.update(scores=scores,top=ranked[:BUDGET],protected=selected,
                      requirements=model.requirements(scores,[group,bonus]))
    def grid(v,f,o,**opts):
        return [model.trial(a,b,**opts) for a,b in product(permutations([v,*get(f)]),permutations(get(o)))]
    with model.Trials(master) as runner:
        report["cross"]={}
        cold=[]; warm=[]
        panels={"calibration":[],"without_rank_foes":[],"held_out":[]}
        report["evidence"]={}
        for label,teams,foes,seed in [("calibration",FRIENDS,FOES,31),
                ("held_out",panel["friends"],panel["foes"],panel["seed"])]:
            for i,f in enumerate(teams):
                for j,o in enumerate(foes):
                    specs=[t for v in variants.values() for t in grid(v,f,o,seed=seed)]
                    batch=runner.run(specs,contrast="quagsire")
                    assert all(r["kind"] in ("ko","clock_unresolved","draw") for r in batch)
                    cold.extend(batch)
                    if not i and not j:
                        warm.extend(runner.run(specs[:32]))
                    records={k:batch[n*36:(n+1)*36] for n,k in enumerate(LABELS)}
                    ref=[dict(zip(LABELS,z)) for z in zip(*records.values())]
                    panels[label].extend(ref)
                    if label=="calibration" and j:
                        panels["without_rank_foes"].extend(ref)
                    key=f"{label}-{i+1}x{j+1}"
                    report["cross"][key]=dict(scores={k:summary(v) for k,v in records.items()},
                        ab=model.paired(records["A"],records["B"]))
                    report["evidence"][key]=[
                        ["".join({1:"W",-1:"L",0:"D",None:"?"}[v["score"]] for v in r.values()),
                         len({v["rng"] for v in r.values()})==1] for r in ref]
        report["subsets"]={label:compare_subsets(ref,selected,ranked[:BUDGET])
                           for label,ref in panels.items()}
        report["perf"]={"cold":perf(cold),"warm_sample":perf(warm)}
        report["worker"]=runner.version
        variants_ab=[variants[k] for k in "AB"]
        report["replies"]={}
        baseline=runner.run(grid(variants["A"],panel["friends"][0],panel["foes"][0],
                                 seed=panel["seed"]),contrast="reply")
        for reply in ("hold","save_shield","catch","farm"):
            response=runner.run(grid(variants["A"],panel["friends"][0],panel["foes"][0],
                                     seed=panel["seed"],reply=reply),contrast="reply")
            report["replies"][reply]=model.paired(response,baseline)
        public=get([*FOES[2],"medicham","corsola_galarian","jumpluff"])
        allies=get([*FRIENDS[0],*FRIENDS[1],"charjabug"])
        builder=PartyBuilder(work)
        def evaluate_six(teammates,opponents):
            matrix,stats=model.selection_matrix(runner,variants_ab+teammates,opponents,
                                                builder=builder,engine=engine,work=work)
            comparison=model.reselect(runner,variants_ab,teammates,opponents,matrix,HELD,seed=71)
            a,b=comparison.pop("outcomes")
            cells=comparison.pop("conditions")
            assert all(r["kind"] in ("ko","draw","clock_unresolved") for rs in cells.values() for r in rs)
            return dict(comparison,matrix=stats,cell_scores={k:summary(rs) for k,rs in cells.items()})
        report["reselected"]=evaluate_six(allies,public)
        # Separate sensitivity control: deliberately underlevel three alternatives.
        # No claim about the frequency or quality of these choices in real play.
        stress=allies[:2]+[norm(dict(raw[r["species"]],level_override=15)) for r in allies[2:]]
        report["low_level_control"]=evaluate_six(stress,get(UNSEEN2))
        report["fresh_six"]=evaluate_six(get([*panel["friends"][0],*panel["friends"][1],"milotic"]),
                                        get([*panel["foes"][0],*panel["foes"][1]]))
    return report


if __name__=="__main__":
    with TemporaryDirectory() as temp, patch.object(engine,"DATA",Path(temp)/"data"):
        start=perf_counter()
        report=evaluate(Path(temp))
        report["wall_seconds"]=round(perf_counter()-start,3)
        print(json.dumps(report,ensure_ascii=False,indent=2))
