"""Offline, opt-in comparison. No recommendation writes or saved battle access."""
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor, wait
from collections import Counter

from pvpoke_battle_service import _json_hash
from pvpoke_missing_analysis import battle_facts
from pvpoke_role_evaluation import _meets
from pvpoke_party_core import choose_three
from pvpoke_team_battle import prepared_card, RULESET as OLD

NEW = "cp1500-lv50-go2026-270-v1"


def role(service, member, target, shields=(1, 1), *, max_spend, min_hp=1,
         min_energy=0, required=True):
    """One explicit full-start matchup. Preserve evidence for later inspection."""
    if type(required) is not bool or any(type(x) is not int or x < 0 for x in (*shields, max_spend, min_hp, min_energy)):
        raise ValueError("invalid role threshold")
    if len(shields) != 2 or max(shields) > 2 or max_spend > shields[0] or min_energy > 100:
        raise ValueError("invalid role budget")
    def spec(row, shield):
        return dict(species_id=row["species"], level=row["level"],
                    ivs=dict(attack=row["atk"], defense=row["def"], hp=row["hp"]),
                    moves=dict(fast=row["fast"], charged=[row["charged1"],row.get("charged2")]),
                    initial=dict(hp="full", energy=0, shields=shield, stages=[0,0]))
    inputs = [spec(row,s) for row,s in zip((member,target),shields)]
    evidence = dict(inputs=inputs, required=required, max_spend=max_spend, min_hp=min_hp,
                    min_energy=min_energy, status="unknown")
    if any(r.get("mega_level") or r.get("charged3") or not r.get("charged2")
           or r["species"].startswith("minior") for r in (member,target)):
        return dict(evidence,reason="unsupported",unscored=True)
    request=dict(schema="battle-spec-v1",mode="standard",
                 rules=dict(league="great",cp_cap=1500),combatants=inputs)
    result=service.simulate(request)
    if result.get("status")=="unsupported":
        return dict(evidence,reason="unsupported",unscored=True)
    if result.get("status") in ("complete","partial"):
        # Verify the returned normalized start, including the actual full HP of both builds.
        expected,_=service._prepare(request)
        normalized=result.get("spec")
        if (normalized!=expected or result.get("versions")!=service.versions or
                normalized.get("calculation_version")!=service.calculation_version or
                result.get("battle_key")!=_json_hash(normalized)):
            raise ValueError("role engine or start mismatch")
        evidence["source"]={k:normalized[k] for k in
                            ("schema","mode","calculation_version","rules","policies")}
        evidence["source"]["versions"]=dict(result["versions"])
        _checked(evidence)
    if result.get("status") != "complete":
        return dict(evidence,reason=result.get("outcome") or result.get("status","uncomputed"))
    end = result["terminal"][0]
    requirement = dict(outcomes=["self_win"], minimum=dict(
        hp=min_hp, energy=min_energy, shields_remaining=shields[0]-max_spend))
    status = ("met" if _meets(requirement, battle_facts(result)) else
              "partial" if result["outcome"]=="self_win" else "missed")
    return dict(evidence,status=status,rating=result["rating"],terminal=end,
                spent=result["shields_used"][0])


def _level(value):
    return type(value) in (int,float) and 1<=value<=50 and value*2%1==0


def _sha(value):
    return isinstance(value,str) and len(value)==64 and all(c in "0123456789abcdef" for c in value)


def _checked(row):
    """Require both requested starts, exact limits and normalized engine identity."""
    try:
        # Only an explicit unsupported skip may lack an engine identity.
        skipped = row.get("unscored") is True
        if skipped and (row["status"]!="unknown" or row["reason"]!="unsupported"
                        or {"source","terminal","rating","spent","score"} & row.keys()):
            raise ValueError("invalid unscored role")
        own,foe=row["inputs"]
        for side in (own,foe):
            start=side["initial"]
            if (not _level(side["level"]) or not side["species_id"] or not side["moves"]["fast"]
                    or len(side["moves"]["charged"])!=2 or not side["moves"]["charged"][0]
                    or (not skipped and not side["moves"]["charged"][1])
                    or any(type(side["ivs"][k]) is not int or not 0<=side["ivs"][k]<=15
                           for k in ("attack","defense","hp"))
                    or type(start["shields"]) is not int or not 0<=start["shields"]<=2
                    or start!=dict(hp="full",energy=0,shields=start["shields"],stages=[0,0])):
                raise ValueError("invalid role start")
        limits={k:row[k] for k in ("max_spend","min_hp","min_energy")}
        if (any(type(v) is not int or v<0 for v in limits.values()) or
                limits["min_energy"]>100 or limits["max_spend"]>own["initial"]["shields"]):
            raise ValueError("invalid role thresholds")
        if skipped:
            return own,foe,limits,None
        source=row["source"]
        versions=source["versions"]
        hashes=[versions[k] for k in ("engine","game_data")]
        if (not all(map(_sha,hashes)) or source["calculation_version"]!=_json_hash(hashes)
                or source["schema"]!="battle-spec-v1" or source["mode"]!="standard"
                or source["policies"]!=dict(attack=["standard"]*2,shield=["standard"]*2,bait=[True]*2)
                or source["rules"]!=dict(league="great",cp_cap=1500,max_level=50,cup_id="all")):
            raise ValueError("invalid role provenance")
        return own,foe,limits,source
    except (KeyError,TypeError,AttributeError) as exc:
        raise ValueError("missing role evidence") from exc


def requirements(scores, roles):
    """One role is a single matchup, with the same thresholds for every build."""
    if not scores or not roles:
        raise ValueError("missing role evidence")
    mandatory = []
    subjects = {}
    origin = None
    reasons = {}
    for index,group in enumerate(roles):
        if set(group) != set(scores):
            raise ValueError("missing role evidence")
        conditions = set()
        evaluated = set()
        for k, row in group.items():
            if type(row.get("required")) is not bool or row.get("status") not in ("met","partial","missed","unknown"):
                raise ValueError("invalid role evidence")
            own, foe, limits, source = _checked(row)
            if source is not None:
                if origin is not None and origin!=source:
                    raise ValueError("mixed role provenance")
                origin=source
                evaluated.add(json.dumps([own["species_id"],own["moves"]],sort_keys=True))
            if row["status"]=="unknown" and row.get("reason"):
                reasons.setdefault(k,[]).append(dict(role=index,reason=row["reason"]))
            fields=dict(limits,required=row["required"],foe=foe,start=own["initial"])
            identity = {f:v for f,v in own.items() if f!="initial"}
            if subjects.setdefault(k,identity) != identity:
                raise ValueError("mixed role identities")
            conditions.add(json.dumps(fields,sort_keys=True))
        if len(conditions)!=1 or len(evaluated)>1:
            raise ValueError("mismatched role conditions")
        if next(iter(group.values()))["required"]:
            mandatory.append(group)
    def joint(k):
        states = {g[k]["status"] for g in mandatory}
        if not states:
            return "optional"
        if "missed" in states:
            return "missed"
        if "partial" in states:
            return "partial"
        return "unknown" if "unknown" in states else "met"
    states = {k:joint(k) for k in scores}
    status = next(s for s in ("met","unknown","partial","missed","optional") if s in states.values())
    return dict(status=status, by_candidate=states, unknown_reasons=reasons)


def _resources(row):
    # Only compare two known wins in the same role. All three scales are [0,1].
    t=row.get("terminal")
    if (row["status"] not in ("met","partial") or not t or not t.get("max_hp")
            or any(t.get(f) is None for f in ("hp","energy_points","shields"))):
        return None
    return t["hp"]/t["max_hp"], t["energy_points"]/100, t["shields"]/2


def screen(scores, roles, budget, seed):
    """Protect a joint solution before sampling. This is not a recommendation."""
    if not scores or type(budget) is not int or not 1 <= budget <= len(scores):
        raise ValueError("invalid candidate budget")
    ranked = sorted(scores, key=lambda k: (-scores[k], k))
    evidence = requirements(scores, roles)
    states = evidence["by_candidate"]
    chosen = {}
    joint = [k for k in ranked if states[k]=="met"]
    possible=[k for k in ranked if states[k]=="unknown"]
    if joint:
        chosen[joint[0]] = "required"
    elif possible:
        chosen.update((k,"needs_evidence") for k in possible[:budget])
        for g in roles:
            for k in ranked:
                if g[k]["required"] and g[k]["status"]=="met":
                    if len(chosen)<budget:
                        chosen.setdefault(k,"representative")
                    break
    else:
        # Individual representatives are diagnostic only. Never combine their wins.
        for group in roles:
            passing = [k for k in ranked if group[k]["required"] and group[k]["status"]=="met"]
            if passing:
                chosen[passing[0]] = "diagnostic"
    if len(chosen) > budget:
        # Known failures do not combine into a success. No feasible answer is lost.
        chosen={k:"diagnostic" for k in ranked if k in chosen}
        chosen=dict(list(chosen.items())[:budget])
    if len(chosen) < budget:
        chosen.setdefault(ranked[0],"baseline")
    while len(chosen) < budget-1:
        def distance(k):
            values=[]
            for j in chosen:
                pairs=[(_resources(g[k]),_resources(g[j])) for g in roles]
                ds=[sum(abs(x-y) for x,y in zip(a,b))/3 for a,b in pairs if a and b]
                if ds:
                    values.append(sum(ds)/len(ds))
            return min(values,default=-1)
        k=max((k for k in ranked if k not in chosen),key=distance)
        chosen[k]="resource" if distance(k)>=0 else "rank_fallback"
    if len(chosen)<budget:
        chosen[random.Random(seed).choice([k for k in ranked if k not in chosen])]="audit"
    omitted=[k for k in possible if k not in chosen]
    missing=[k for k in ranked if any(g[k]["status"] in ("met","partial") and
                                      _resources(g[k]) is None for g in roles)]
    return dict(evidence,selected=chosen,omitted_unknown=omitted,omitted_count=len(omitted),
                missing_resources=missing,audit="sampled" if "audit" in chosen.values() else "no_slot")


def trial(ours, enemy, *, rules=NEW, policy="party", reply="standard", seed=31,
          shields=(2,2), initial=((),()), decisions=300, previews=((),())):
    if any(len(team)!=3 or any(row.get("charged3") or row.get("mega_level") or
           row["species"].startswith("minior") for row in team) for team in (ours,enemy)):
        raise ValueError("unsupported trio")
    if len(previews)!=2 or (policy!="practice" and any(previews)):
        raise ValueError("invalid public preview")
    for preview,team in zip(previews,(enemy,ours)):
        if preview and (len(preview)!=6 or len(set(preview))!=6 or
                        not {r["species"] for r in team}<=set(preview)):
            raise ValueError("invalid public preview")
    return dict(previews=[sorted(p) for p in previews],handoff=dict(schema="rl-private-3v3-handoff-v1",ruleset_id=rules,
                own_team=list(map(prepared_card,ours)),opponent_team=list(map(prepared_card,enemy))),
                seed=seed,policy=policy,reply=reply,shields=shields,initial=initial,maxDecisions=decisions)


class Trials:
    """Local fixed snapshot. Stop between batches and retain only completed prefixes."""
    def __init__(self, master):
        self.master = Path(master)
        self.digest = sha256(self.master.read_bytes()).hexdigest()
        self.version = None
        self.stopped = False

    def __enter__(self):
        self.worker = subprocess.Popen(["node",str(Path(__file__).with_name("pvpoke_role_trials.js")),
                                        str(self.master)], text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        return self

    def __exit__(self, *exc):
        try:
            self.worker.stdin.close()
        except BrokenPipeError:
            pass
        self.worker.stdout.close()
        if self.worker.wait() and not self.stopped and not exc[0]:
            raise RuntimeError("comparison worker failed")

    def _stop(self):
        self.stopped=True
        if self.worker.poll() is None:
            self.worker.kill()
        self.worker.wait()

    def _exchange(self, payload):
        self.worker.stdin.write(payload)
        self.worker.stdin.flush()
        return json.loads(self.worker.stdout.readline())

    def run(self, specs, cancelled=lambda:False, *, contrast=None, interrupt=None):
        """Commit complete batches only. On failure return a prefix and explicit gaps."""
        if self.stopped:
            raise RuntimeError("restart comparison worker")
        results=[]
        def finish(reason):
            self._stop()
            return results+[dict(kind=reason,score=None) for _ in specs[len(results):]]
        def signal(check):
            try:
                return "cancelled" if check and check() else None
            except (Exception,KeyboardInterrupt):
                return "interrupt_error"
        def changed():
            try:
                return sha256(self.master.read_bytes()).hexdigest()!=self.digest
            except OSError:
                return True
        for i in range(0,len(specs),32):
            try:
                reason=signal(cancelled) or signal(interrupt)
                if reason:
                    return finish(reason)
                if changed():
                    return finish("context_error")
                chunk=specs[i:i+32]
                payload=json.dumps(chunk,allow_nan=False)+"\n"
                if interrupt is None:
                    response=self._exchange(payload)
                else:
                    # Kill the child before joining a blocked reader on any interruption.
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        try:
                            future=pool.submit(self._exchange,payload)
                            while not wait([future],timeout=.1).done:
                                reason=signal(interrupt)
                                if reason:
                                    return finish(reason)
                            response=future.result()
                        except BaseException:
                            self._stop()
                            raise
                if (changed() or not isinstance(response,dict) or response.get("fatal") or
                        response.get("master")!=self.digest or not _sha(response.get("revision")) or
                        not isinstance(response.get("code"),list) or len(response["code"])!=3 or
                        not all(map(_sha,response["code"]))):
                    return finish("context_error")
                rows=response.pop("results")
                if not isinstance(rows,list) or len(rows)!=len(chunk):
                    return finish("worker_error")
                if self.version is not None and self.version!=response:
                    return finish("context_error")
                for spec,row in zip(chunk,rows,strict=True):
                    if not _valid_result(row,spec):
                        return finish("worker_error")
                    row["context"]=_context(response,spec,contrast)
                    if isinstance(contrast,str) and contrast!="reply":
                        row["axis"]="IV_at_fixed_level"
                        row["build"]=_build(spec["handoff"]["own_team"],contrast)
                self.version=response
                results.extend(rows)
            except KeyboardInterrupt:
                return finish("cancelled")
            except (OSError,ValueError,KeyError,TypeError,AttributeError):
                return finish("worker_error")
        return results


def _valid_result(row,spec):
    if not isinstance(row,dict) or "score" not in row:
        return False
    kind=row.get("kind")
    score=row["score"]
    if kind=="trial_error":
        return score is None
    if (row.get("clock")!={OLD:240000,NEW:270000}.get(spec["handoff"]["ruleset_id"])
            or row.get("policy")!=spec["policy"] or row.get("previews")!=spec["previews"]):
        return False
    if kind in ("ko","draw"):
        return (type(score) is int and score in ((-1,1) if kind=="ko" else (0,))
                and (row.get("rng")=="none" or _sha(row.get("rng"))))
    return kind in ("search_cutoff","unsupported","clock_unresolved","unclassified") and score is None


def _build(team,species):
    focal,=[r for r in team if r["species"]==species]
    return {key:focal[key] for key in ("atk","def","hp","level","cp")}


def _context(version,spec,contrast):
    spec=json.loads(json.dumps(spec))
    team=spec["handoff"]["own_team"]
    if contrast=="reply":
        del spec["reply"]
    elif contrast is not None:
        if isinstance(contrast,dict):
            # Record both pools, not the outcome of the choice. Changes in
            # chosen order are allowed only under this explicit estimand.
            pool=contrast["own_six"]
            public=contrast["public_six"]
            if (any(c not in pool for c in team) or
                    any(c not in public for c in spec["handoff"]["opponent_team"])):
                raise ValueError("selection outside preview")
            team=spec["handoff"]["own_team"]=[dict(c) for c in pool]
            spec["public_six"]=public
            spec["selector"]=contrast["selector"]
            contrast=contrast["species"]
        focal,=[r for r in team if r["species"]==contrast]
        # IV variation at fixed level. CP is derived; never pool different levels.
        for key in ("combatant_id","atk","def","hp","cp"):
            del focal[key]
    payload=json.dumps([version,spec,contrast],sort_keys=True,allow_nan=False)
    return sha256(payload.encode()).hexdigest()


def paired(left, right):
    """Matched sensitivity bound and marginal known-outcome bound, same denominator."""
    lower=upper=marginal_low=marginal_high=0
    counts=Counter()
    forks=[0,0]
    failures=Counter()
    incomplete={"cancelled","worker_error","context_error","interrupt_error"}
    for a,b in zip(left,right,strict=True):
        failures.update(r["kind"] for r in (a,b) if r.get("kind") in incomplete|{"trial_error"})
        if not any(r.get("kind") in incomplete for r in (a,b)):
            if not a.get("context") or a["context"]!=b.get("context"):
                raise ValueError("unmatched conditions")
            if "build" in a or "build" in b:
                _fixed_level(a["build"],b["build"])
        x,y=(None if r["score"] is None else int(r["score"]==1) for r in (a,b))
        marginal_low+=(x or 0)-(1 if y is None else y)
        marginal_high+=(1 if x is None else x)-(y or 0)
        for i,r in enumerate((a,b)):
            forks[i]+=int(r.get("fork") is not None)
        if x is None or y is None:
            counts["missing_both" if x is None and y is None else
                   "missing_left" if x is None else "missing_right"]+=1
        elif not a.get("rng") or a["rng"]!=b.get("rng"):
            counts["unmatched_rng"]+=1
        else:
            counts["both" if x and y else "left_only" if x else "right_only" if y else "neither"]+=1
            lower+=x-y
            upper+=x-y
            continue
        lower-=1
        upper+=1
    matched=sum(counts[k] for k in ("both","left_only","right_only","neither"))
    invalid=bool(failures.keys() & incomplete) or (failures and not matched)
    status=("aborted" if invalid else "uncomputed" if not matched else
            "partial" if matched<len(left) else "complete")
    return dict(status=status,n=len(left),matched=matched,counts=dict(counts),
                errors=dict(failures),forks=forks,
                win_delta=[lower,upper] if left and not invalid else None,
                marginal_delta=[marginal_low,marginal_high] if left and not invalid else None)


def _fixed_level(a,b):
    if not _level(a.get("level")) or not _level(b.get("level")) or a["level"]!=b["level"] or (a["cp"]!=b["cp"] and
            all(a[f]==b[f] for f in ("atk","def","hp"))):
        raise ValueError("level or CP mismatch")


def select(six, public_six, matrix):
    """Use existing static comparator before the held-out enemy order is revealed."""
    if any(len(team)!=6 or len({r["id"] for r in team})!=6 or len({r["roster_clause_id"] for r in team})!=6 for team in (six,public_six)):
        raise ValueError("expected two legal sixes")
    result=choose_three([r["id"] for r in six],[r["id"] for r in public_six],matrix)
    if not result.get("recommendations"):
        return None
    index={r["id"]:r for r in six}
    return [index[k] for k in result["recommendations"][0]["selection"]]

def selection_digest(own, public, matrix, source=None):
    """Exact selector and relevant matrix cells, excluding unrelated cached rows."""
    from pvpoke_party_core import ALL_SHIELDS
    sources=[sha256(Path(__file__).with_name(f).read_bytes()).hexdigest() for f in
             ("pvpoke_party_core.py","pvpoke_party_backend.py","pvpoke_role_shadow.py")]
    cells=[(p["id"],q["id"],shield,matrix.get((p["id"],q["id"],shield)))
           for p in own for q in public for shield in ALL_SHIELDS]
    builds=list(map(prepared_card,[*own,*public]))
    return _json_hash([source,sources,builds,cells])


def _matrix_source(worker, fixture):
    from pvpoke_calculation_version import calculation_version
    gm=sha256(worker.master.read_bytes()).hexdigest()
    if gm!=worker.digest:
        worker._stop()
        raise ValueError("selection master changed")
    version="synthetic-control-v1" if fixture else calculation_version(worker.master.parent)
    if not fixture and (worker.master.name!="gamemaster.json" or not _sha(version)):
        raise ValueError("unverified matrix engine")
    return dict(game_data=gm,engine=version,rules="great-1500-lv50-nine-shields-v1",
                rollout=NEW,fixture=fixture)


def selection_matrix(worker, own, public, *, builder=None, engine=None, work=None, fixture=None):
    """Bind the generation inputs to the exact cells. Fixtures are controls only."""
    source=_matrix_source(worker,fixture is not None)
    if fixture is not None:
        matrix,stats=fixture,{}
    else:
        if (engine.DATA/"gamemaster.json").resolve()!=worker.master.resolve():
            raise ValueError("matrix data source mismatch")
        matrix,stats=builder._matrix(None,own,public,source["engine"],engine,work,
            enemy_ids={r["id"] for r in public},full_conditions=True,
            pinned_gamemaster=(worker.master,source["game_data"]))
    if source!=_matrix_source(worker,fixture is not None):
        raise ValueError("matrix generation changed")
    return dict(source=source,cells=matrix,digest=selection_digest(own,public,matrix,source)),stats


def reselect(worker, variants, allies, public, matrix, orders, *, seed):
    """Cross both builds with both frozen plans before revealing evaluation orders."""
    a,b=variants
    if (len(allies)!=5 or a["species"]!=b["species"] or a["id"]==b["id"] or not orders
            or any(a[k]!=b[k] for k in ("fast","charged1","charged2","roster_clause_id"))):
        raise ValueError("expected distinct, matched builds and held-out orders")
    _fixed_level(a,b)
    if any(len(order)!=3 or len(set(order))!=3 or
           any(type(n) is not int or not 0<=n<6 for n in order) for order in orders):
        raise ValueError("invalid held-out order")
    if not matrix:
        return dict(contribution="uncomputed")
    source=matrix.get("source",{})
    if (not isinstance(source,dict) or type(source.get("fixture")) is not bool or
            source!=_matrix_source(worker,source["fixture"])):
        raise ValueError("matrix context mismatch")
    selector=selection_digest([a,b,*allies],public,matrix["cells"],source)
    if selector!=matrix.get("digest"):
        raise ValueError("matrix cells changed")
    matrix=matrix["cells"]
    pools=[[v,*allies] for v in variants]
    plans=[select(pool,public,matrix) for pool in pools]
    if any(p is None for p in plans):
        return dict(contribution="uncomputed")
    slots=[[pool.index(m) for m in plan] for pool,plan in zip(pools,plans)]
    observed=[0 in indices for indices in slots]
    cells={}
    for label,pool in zip("AB",pools):
        previews=([p["species"] for p in public],[p["species"] for p in pool])
        contrast=dict(species=a["species"],own_six=list(map(prepared_card,pool)),
                      public_six=list(map(prepared_card,public)),selector=selector)
        for plan,indices in zip("AB",slots):
            specs=[trial([pool[i] for i in indices],[public[i] for i in order],
                         policy="practice",seed=seed,previews=previews) for order in orders]
            cells[label+plan]=worker.run(specs,contrast=contrast)
            if worker.stopped or all(r["kind"]=="trial_error" for r in cells[label+plan]):
                return dict(contribution="uncomputed",status="aborted",conditions=cells)
    comparisons={key:paired(cells[x],cells[y]) for key,x,y in (
        ("build_at_A","AA","BA"),("build_at_B","AB","BB"),
        ("replan_A","AA","AB"),("replan_B","BB","BA"),("total","AA","BB"))}
    presence=("unobserved","B_only","A_only","both")[2*observed[0]+observed[1]]
    states={c["status"] for c in comparisons.values()}
    status=("aborted" if "aborted" in states else "uncomputed" if states=={"uncomputed"}
            else "complete" if states=={"complete"} else "partial")
    return dict(plans=[[x["species"] for x in p] for p in plans],observed=observed,
                selection_presence=presence,status=status,
                contribution=presence if status=="complete" else status,
                matrix_digest=selector,matrix_source=source,conditions=cells,contrasts=comparisons,
                outcomes=[cells["AA"],cells["BB"]],ab=comparisons["total"])
