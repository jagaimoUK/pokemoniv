"""Frozen recommendations only. Cross all six own leads with every opponent policy."""
import argparse
from collections import Counter
import json
from pathlib import Path

from party_reliability_check import Replay, SPLITS, UNSEEN, inputs, outcome, paired
from party_reliability_report import paired as aggregate

SEED = 233
POLICIES = ("standard", "catch", "save_shield")
# Balance lead and both backline slots. Do not read tuning metrics to
# decide which recommendation or which cases to use.
SLOTS = [(i, (i+1)%6, (i+4)%6) for i in range(6)]


def verify(r, row):
    cards, _ = inputs(r, row["split"])
    own_count = len(SPLITS[row["split"]][0])
    prepared = [r.dynamic.battle.prepared_card(x) for x in cards]
    refs = {}
    def cases(p, foe):
        chosen = p["selection"]
        order = p["roster"]
        trios = [(tuple(order[i] for i in slot), "standard") for slot in SLOTS]
        def compare(lines):
            keys = [(own, tuple(i+own_count for i in group), policy, foe)
                    for own,policy in lines for group in UNSEEN]
            refs.update(dict.fromkeys(keys))
            return keys
        return {"exchange":compare(trios),
                "selection":compare([(tuple(chosen[0]),chosen[1])]) if chosen else []}
    reports = {foe:[cases(row[k],foe) for k in ("before","plan")] for foe in POLICIES}
    keys = list(refs)
    for i in range(0,len(keys),48):
        batch = keys[i:i+48]
        results = r.dynamic._run_stage(r.game_path,r.digest,prepared,batch,10,seed=SEED)
        assert all(outcome(x) in {"W","D","L","clock","unsupported"} for x in results)
        refs.update(zip(batch,results,strict=True))
    def compare(a,b):
        if not a or not b:
            return None
        return paired([refs[k] for k in a],[refs[k] for k in b])
    return {foe:{k:compare(a[k],b[k]) for k in a} for foe,(a,b) in reports.items()}


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("files",nargs="+",type=Path)
    args = parser.parse_args()
    rows = [json.loads(s) for f in args.files
            for s in f.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
    assert sorted(row["split"] for row in rows) in (list(range(40,64)),list(range(64,112)),list(range(112,160)),
                                                    list(range(160,176)),list(range(176,188)))
    assert all(Counter(slot[i] for slot in SLOTS) == Counter(range(6)) for i in range(3))
    r = Replay(Path(__file__).resolve().parents[1])
    reports = [verify(r,row) for row in rows]
    print(json.dumps({foe:{key:aggregate([p[foe][key] for p in reports])
                           for key in ("exchange","selection")} for foe in POLICIES},indent=2))
