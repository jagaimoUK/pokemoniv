"""Blind third-line comparison with an optional 60 x 60 oracle, on synthetic data."""
import argparse
from itertools import permutations
import json
from pathlib import Path
from random import Random
from time import monotonic
from unittest.mock import patch
from collections import Counter

from party_reliability_check import Replay, SPLITS, outcome

# These groups are evaluated only after freezing both reserve policies.
HOLDOUT = tuple(range(419001, 419007))


def balanced_reserve(team, preview, choices, matrix):
    """Cover the preview matchups where both other trios have poor margins."""
    def margin(p, q):
        return sum(matrix[p, q, (s, s)] - 500 for s in range(3))

    def score(order, q):
        # Include both lead pressure and the best available backline.
        return margin(order[0], q) + max(margin(p, q) for p in order[1:])

    floors = {q: max(score(order, q) for order in choices) for q in preview}
    def rank(order):
        covered = sorted(max(floors[q], score(order, q)) for q in preview)
        return covered, sum(score(order, q) for q in preview), order

    return max((t for t in permutations(sorted(team), 3)
                if all(t[0] != c[0] and set(t) != set(c) for c in choices)), key=rank)


def check(r, split, exhaustive, transfer=False):
    import pvpoke_party_counters as counters
    from pvpoke_app_catalog import enrich_catalog
    start = monotonic()
    enrich_catalog(r.catalog, r.species)
    pool = r.fixture.cards()
    indices = (list(SPLITS[split][0])[:6] + list(SPLITS[split][1]) if split in (78, 110)
               else Random(split).sample(range(len(pool)), 12))
    cards = r.normalize([pool[i] for i in indices])
    assert len(cards) == 12 and len({p["roster_clause_id"] for p in cards}) == 12
    data = {p["id"]: p for p in cards}
    own, foe = list(data)[:6], list(data)[6:]
    public = {}
    for k in own + foe:
        raw = r.fixture.PartyBuilder._default_member_row(data[k]["species"], r.catalog)
        if raw["charged1"] == raw["charged2"]:
            raw["charged2"] = ""
        p = r.normalize([raw])[0]
        data[p["id"]] = p
        public[k] = p["id"]
    with patch.object(r.search, "DIAGONAL", r.core.ALL_SHIELDS):
        matrix = r.matrix(list(data.values()), list(data.values()))
    preview = [public[k] for k in foe]
    plan = counters.plan(own, foe, [public[k] for k in own], preview, matrix)
    choices = [order for _, order in plan["choices"]]
    orders = [*choices, plan["reserve"], balanced_reserve(own, preview, choices, matrix)]
    assert len(set(plan["enemy"])) == 60 and all(orders)
    def key(t):
        return (t[0], *sorted(t[1:]))
    # Preserve the chosen bench order. Only the oracle collapses swapped benches.
    universe = {key(t): key(t) for t in r.core.role_orders(own)}
    for t in orders:
        universe[key(t)] = t
    refs = {k: i for i, k in enumerate(own + foe)}
    prepared = [r.dynamic.battle.prepared_card(p) for p in cards]
    def slots(t):
        return tuple(refs[k] for k in t)
    if transfer:
        from pvpoke_party_field import practice_alternative
        # Freeze the training panel, then change the opponent's IVs and
        # one legal move where possible. Never feed these variants to plan().
        rng = Random(split + 2026)
        changed, moves_changed = [], 0
        attacks = {m["moveId"]:m for m in r.master["moves"]}
        for index in indices[6:]:
            raw = dict(pool[index], atk=rng.randrange(16), hp=rng.randrange(8,16))
            raw["def"] = rng.randrange(8,16)
            entry = r.species[raw["species"]]
            for move in entry["chargedMoves"]:
                if move in (raw["charged1"], raw["charged2"]):
                    continue
                variant = dict(raw, charged2=move)
                if r.dynamic._supported(r.normalize([variant])[0], r.species, attacks):
                    raw = variant
                    moves_changed += 1
                    break
            changed.append(r.normalize([raw])[0])
        alternatives = [*prepared[:6], *map(r.dynamic.battle.prepared_card, changed)]
        def simulate(panel, picks, policy, seed):
            trials = [(slots(t), slots(e), "standard", policy) for t in picks for e in plan["enemy"]]
            scores = []
            for start_at in range(0, len(trials), 96):
                scores.extend(r.dynamic._run_stage(r.game_path,r.digest,panel,trials[start_at:start_at+96],12,seed=seed))
            unfinished = Counter(outcome(row) for row in scores)
            for key in ("W", "L", "D", "clock"):
                unfinished.pop(key, None)
            if len(scores)!=len(trials) or unfinished:
                raise ValueError(f"Incomplete response in {split}, {policy}, {seed}: {unfinished}")
            return [scores[i:i+60] for i in range(0, len(scores), 60)]
        from party_reliability_check import paired
        training = simulate(prepared, orders[:3], "standard", r.dynamic.paired.SEED)
        lines = ["".join("T" if outcome(c)=="clock" else outcome(c) for c in line) for line in training]
        suggestion = practice_alternative(plan["enemy"], lines)
        chosen = suggestion["index"] if suggestion else 0
        most_wins = max(range(3), key=lambda i:lines[i].count("W"))
        picks = [orders[i] for i in dict.fromkeys((0,chosen,most_wins))]
        unseen = []
        for seed, policy in ((739,"standard"),(853,"catch"),(967,"save_shield")):
            rows = dict(zip(picks, simulate(alternatives,picks,policy,seed),strict=True))
            unseen.append(dict(policy=policy, seed=seed,
                guarded=paired(rows[orders[0]],rows[orders[chosen]]),
                most_wins=paired(rows[orders[0]],rows[orders[most_wins]])))
        return dict(split=split, seconds=round(monotonic()-start,3), indices=indices, orders=list(map(slots,orders[:3])),
                    chosen=chosen, most_wins=most_wins, moves_changed=moves_changed,
                    training=lines, validation=unseen)
    scenarios = []
    for seed, policy in ((137, "standard"), (953, "catch"), (953, "save_shield")):
        full = exhaustive and policy == "standard"
        test = list(dict.fromkeys(orders + (list(universe.values()) if full else [])))
        trials = [(slots(t), slots(e), "standard", policy) for t in test for e in plan["enemy"]]
        outcomes = []
        for start_at in range(0, len(trials), 96):
            rows = r.dynamic._run_stage(r.game_path, r.digest, prepared, trials[start_at:start_at+96], 12, seed=seed)
            for row in rows:
                result = outcome(row)
                if result not in ("W", "L", "D", "clock"):
                    raise ValueError(result)
                outcomes.append("T" if result == "clock" else result)
        scores = {t: "".join(outcomes[i*60:(i+1)*60]) for i, t in enumerate(test)}
        def line(t):
            return dict(slots=slots(t), wins=scores[t].count("W"), unknown=scores[t].count("T"),
                        outcomes=scores[t])
        scenarios.append(dict(seed=seed, policy=policy, lines=[line(t) for t in orders],
                              oracle=[line(t) for t in universe.values()] if full else None))
    return dict(split=split, seconds=round(monotonic()-start, 3), indices=indices, scenarios=scenarios)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--holdout", action="store_true")
    modes.add_argument("--transfer", action="store_true")
    args = parser.parse_args()
    replay = Replay(Path(__file__).resolve().parents[1])
    cases = range(673101,673111) if args.transfer else HOLDOUT if args.holdout else (78,110)
    for case in cases:
        print(json.dumps(check(replay, case, case in (78, 110, *HOLDOUT[:2]), args.transfer)), flush=True)
