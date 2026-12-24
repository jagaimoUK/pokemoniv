"""Summarize synthetic check outputs without importing either planner."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys


def paired(rows):
    transitions = Counter()
    for row in rows:
        if row:
            transitions.update(row["transitions"])
    minimum = maximum = 0
    for key, n in transitions.items():
        left,right = key.split("/")
        def win(code, upper):
            return int(code=="W") if code in ("W","L","D") else upper
        minimum += n*(win(right,0)-win(left,1))
        maximum += n*(win(right,1)-win(left,0))
    return dict(sets=sum(bool(row) for row in rows), omitted=sum(not row for row in rows),
                **{k:sum(row[k] for row in rows if row) for k in (
                    "requested","common","before_wins","after_wins","wins_to_losses","losses_to_wins")},
                conservative_bounds=[minimum,maximum],transitions=dict(transitions))


def recall(row):
    all_teams = row["plan"]["exhaustive"]
    assert len({tuple(p["team"]) for p in all_teams}) == 28
    improved = [p for p in all_teams if p["decision"] in ("more_matched_wins","balanced_tradeoff")]
    positive = [p for p in all_teams if p["gain"]>0]
    eligible = max([0]+[p["lower"] for p in improved])
    counts = dict(verified=len(improved), positive=len(positive), teams=len(all_teams))
    for key in ("before","plan"):
        candidates = list(map(sorted,row[key]["finalists"]))
        found = [p for p in improved if p["team"] in candidates]
        counts[key+"_hits"] = len(found)
        counts[key+"_regret"] = eligible-max([0]+[p["lower"] for p in found])
        counts[key+"_positive"] = sum(p["team"] in candidates for p in positive)
    return counts


def metric(rows, field):
    # Compare simple rules on the same 28 alternatives. Resolve ties in
    # favour of the baseline, then lexicographically. Log adverse examples.
    picked = []
    for row in rows:
        teams = row["plan"]["exhaustive"]
        if field == "planner":
            member = sorted(row["plan"]["roster"])
            picked.append(next(t for t in teams if t["team"]==member))
        else:
            scored = [t for t in teams if t[field] is not None]
            if scored:
                picked.append(min(scored,key=lambda t:(-t[field],t["team"])))
    return dict(sets=len(picked),lost_answer_sets=sum(t["holes"]>0 for t in picked),
                win_to_loss=sum(t["losses"] for t in picked),gain=sum(t["gain"] for t in picked),
                missing=sum(t["missing"] for t in picked))


def report(rows):
    checks = Counter()
    enumerated = [r for r in rows if r["plan"]["exhaustive"]]
    for row in enumerated:
        checks.update(recall(row))
    def times(key):
        results = [r[key] for r in rows]
        diagnostics = Counter()
        for p in results:
            diagnostics.update(p["reasons"])
        return dict(lineups=sum(bool(p["selection"]) for p in results),
                    median_s=median(p["seconds"] for p in results),
                    max_s=max(p["seconds"] for p in results),
                    warm_median_s=median(p["warm_seconds"] for p in results),
                    warm_executed=sum(p["warm_executed"] for p in results),
                    retries=sum(len(p.get("interrupted",[])) for p in results),
                    first_pass_retryable=sum(p["interrupted"][0]["retryable"] for p in results if p.get("interrupted")),
                    median_trials=median(p["executed"]+p["screened"].get("executed",0) for p in results),
                    uncomputed=dict(diagnostics))
    def by_set(row):
        def delta(trials):
            return trials["after_wins"]-trials["before_wins"] if trials else None
        return dict(split=row["split"],**{k:delta(row["held_out"][k]) for k in
                    ("exchange","selection","same_roster")})
    return dict(splits=[by_set(r) for r in rows], recall=dict(checks),
                move_unavailable=sum(not r["held_out"]["changed_move"] for r in rows),
                timings={k: times(k) for k in ("before","plan")},
                metric_diagnostics={k:metric(enumerated,k) for k in
                    ("capped","linear","bounded","terminal_hp","planner")},
                **{k:paired([r["held_out"][k] for r in rows]) for k in
                   ("exchange","selection","same_roster")},
                changes={name:{k:paired([r["held_out"]["per_change"][i][k]
                                         if i<len(r["held_out"]["per_change"]) else None for r in rows])
                               for k in ("exchange","selection")}
                         for i,name in enumerate(("standard","seed","iv","move"))})


if __name__=="__main__":
    rows = [json.loads(s) for file in sys.argv[1:]
            for s in Path(file).read_text(encoding="utf-8-sig").splitlines() if s.strip()]
    assert len(rows)==len(set(r["split"] for r in rows))
    groups = {"development":range(5),"initial_review":range(5,16),"confirmation":range(16,40),
              "balanced":range(40,64), "lineups":range(64,112), "retained":range(112,160),
              "rescreen":range(160,176), "large_pool":range(176,188)}
    assert all(any(r["split"] in group for group in groups.values()) for r in rows)
    output = {}
    for name,group in groups.items():
        sample = [r for r in rows if r["split"] in group]
        if sample:
            missing = sorted(set(group)-{r["split"] for r in sample})
            output[name] = dict(missing_splits=missing, **report(sample))
    print(json.dumps(output,indent=2))
