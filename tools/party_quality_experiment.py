"""Reproducible, isolated Party comparison. Run with the pinned Docker data snapshot."""
import argparse
import hashlib
from itertools import combinations
import json
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["PVP_ENGINE"] = "direct"

import pvpoke_batch_v2 as engine
import pvpoke_meta_live as meta
import pvpoke_party_continuity as paired
import pvpoke_party_core as core
from pvpoke_data_snapshot import FILES, SEED
from pvpoke_mega import load_cpms
from pvpoke_party_backend import PartyBuilder
from pvpoke_tactical_history import engine_revision

# Synthetic cards only. The opponent pool is disjoint between tuning and evaluation.
EXTRA = """
primeape KARATE_CHOP ICE_PUNCH CLOSE_COMBAT
sableye SHADOW_CLAW FOUL_PLAY POWER_GEM
feraligatr SHADOW_CLAW HYDRO_CANNON ICE_BEAM
dunsparce ROLLOUT DRILL_RUN ROCK_SLIDE
jumpluff FAIRY_WIND ENERGY_BALL ACROBATICS
talonflame INCINERATE FLY FLAME_CHARGE
lanturn SPARK SURF THUNDERBOLT
malamar PSYWAVE FOUL_PLAY SUPER_POWER
drapion POISON_STING AQUA_TAIL CRUNCH
corsola_galarian ASTONISH NIGHT_SHADE POWER_GEM
mandibuzz SNARL AERIAL_ACE DARK_PULSE
diggersby MUD_SHOT FIRE_PUNCH SCORCHING_SANDS
toxapex POISON_JAB BRINE SLUDGE_WAVE
gastrodon MUD_SLAP BODY_SLAM EARTH_POWER
venusaur VINE_WHIP FRENZY_PLANT SLUDGE_BOMB
sandslash_alolan POWDER_SNOW ICE_PUNCH DRILL_RUN
poliwrath COUNTER SCALD ICE_PUNCH
machamp KARATE_CHOP CROSS_CHOP ROCK_SLIDE
dewgong ICE_SHARD ICY_WIND DRILL_RUN
marowak_alolan FIRE_SPIN BONE_CLUB SHADOW_BONE
lapras PSYWAVE SURF ICE_BEAM
snorlax LICK BODY_SLAM EARTHQUAKE
dragonair DRAGON_BREATH AQUA_TAIL BODY_SLAM
noctowl WING_ATTACK SKY_ATTACK SHADOW_BALL
ariados POISON_STING CROSS_POISON LUNGE
umbreon SNARL FOUL_PLAY LAST_RESORT
gligar WING_ATTACK AERIAL_ACE DIG
granbull CHARM CLOSE_COMBAT CRUNCH
swampert MUD_SHOT HYDRO_CANNON EARTHQUAKE
swellow WING_ATTACK SKY_ATTACK BRAVE_BIRD
gardevoir CHARM TRIPLE_AXEL SHADOW_BALL
vigoroth COUNTER BODY_SLAM ROCK_SLIDE
medicham COUNTER ICE_PUNCH PSYCHIC
altaria DRAGON_BREATH SKY_ATTACK MOONBLAST
whiscash MUD_SHOT MUD_BOMB SCALD
walrein POWDER_SNOW ICICLE_SPEAR EARTHQUAKE
registeel LOCK_ON ZAP_CANNON FOCUS_BLAST
bastiodon SMACK_DOWN STONE_EDGE FLAMETHROWER
pachirisu VOLT_SWITCH THUNDER_PUNCH THUNDERBOLT
drifblim ASTONISH ICY_WIND SHADOW_BALL
toxicroak COUNTER MUD_BOMB SLUDGE_BOMB
abomasnow POWDER_SNOW WEATHER_BALL_ICE ENERGY_BALL
serperior VINE_WHIP FRENZY_PLANT AERIAL_ACE
stunfisk_galarian MUD_SHOT ROCK_SLIDE EARTHQUAKE
greninja WATER_SHURIKEN NIGHT_SLASH HYDRO_CANNON
carbink ROCK_THROW ROCK_SLIDE MOONBLAST
goodra DRAGON_BREATH AQUA_TAIL THUNDER_PUNCH
charjabug VOLT_SWITCH DISCHARGE X_SCISSOR
greedent BULLET_SEED BODY_SLAM CRUNCH
corviknight SAND_ATTACK SKY_ATTACK PAYBACK
"""
SETS = {
    "tune": (range(8), (0, 1, 2, 3, 4, 5)),
    "evaluation-a": ((0, 2, 4, 5, 8, 10, 12, 14), tuple(range(6, 12))),
    "evaluation-b": ((1, 3, 6, 9, 11, 13, 15, 18), tuple(range(12, 18))),
    "evaluation-c": ((2, 4, 7, 8, 12, 15, 17, 19), (18, 19, 16, 13, 10, 9)),
}
# Frozen after the first split exposed a loss on crossed opponent orders.
# Six new test rosters, 36 unseen opponents; no cherry picking individual runs.
for block in range(6):
    SETS[f"blind-{block+1}"] = ([(block*3 + j*7) % 20 for j in range(8)],
                               list(range(20+6*block, 26+6*block)))
ORDERS = ((0, 1, 2), (3, 4, 5))
BASE = "69d6620cae3c26746b0614547b7ef8cbf8cc9cfb"


def cards():
    raw = json.loads((ROOT / "tests/fixtures/strategy_rows.json").read_bytes())
    rows = [{k: row[k] for k in engine.HEADER} for row in raw]
    rows += [dict(zip(engine.HEADER, [*line.split(), 0, 15, 15]))
             for line in EXTRA.strip().splitlines()]
    return rows


def load_game():
    for name, (_, expected) in FILES.items():
        if hashlib.sha256((SEED / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Use the approved GameMaster and CPM snapshot")
    master = json.loads((SEED / "gamemaster.json").read_bytes())
    species = {p["speciesId"]: p for p in master["pokemon"]}
    catalog = {sid: {key: row.get(key, []) for key in ("fastMoves", "chargedMoves", "tags")}
               | {"name": row["speciesName"]} for sid, row in species.items()}
    return master, species, catalog, load_cpms(str(SEED / "Pokemon.js"))


def exact_reference(pool, foes, matrix, weights, fixed=()):
    """All unordered legal sixes under the production 2-2 objective, including ties."""
    legal = [tuple(sorted(p["id"] for p in group)) for group in combinations(pool, 6)
             if len({p["roster_clause_id"] for p in group}) == 6
             and set(fixed).issubset({p["id"] for p in group})]
    scores = [(core.rank_partial(team, foes, matrix, weights), team) for team in legal]
    best = min(scores)[0]
    return best, [team for score, team in scores if score == best], len(scores)


def as_input(row):
    return {k: row[k] for k in engine.HEADER} | {"level_override": row["level"]}


def native_baseline(own, foes, master, catalog, cpms, enemy_orders=ORDERS):
    def sets(rows, prefix, orders=ORDERS):
        return [{"id": prefix+str(i), "members": [as_input(rows[k]) for k in order]}
                for i, order in enumerate(orders)]
    trials = []
    for policy in paired.POLICIES:
        result = paired.request(dict(quick_three=True, ruleset_id=paired.battle.RULESET,
            policy=policy, candidates=sets(own, "lead"), cases=sets(foes, "opponent", enemy_orders)),
            game_master=master, catalog=catalog, cpms=cpms, engine=engine)
        trials.extend([[policy, r["candidate_id"], r["case_id"], r.get("outcome", r.get("reason"))]
                       for r in result["rows"]])
    return trials


def counts(trials):
    outcomes = [r[-1] for r in trials]
    wins, losses, draws, timeouts = [outcomes.count(k) for k in (
        "self_ko_win", "opponent_ko_win", "simultaneous_ko", "timeout")]
    return dict(requested=len(trials), completed=wins+losses+draws, wins=wins, losses=losses,
                draws=draws, timeouts=timeouts, other_uncomputed=len(trials)-wins-losses-draws-timeouts)


def comparison(legacy, by_id, foes, matrix, master, catalog, cpms):
    import pvpoke_party_dynamic as dynamic
    import pvpoke_party_search as search
    start = perf_counter()
    foe_ids = [row["id"] for row in foes]
    base = legacy["roster"]
    plans, work = search.shortlist(base, list(by_id), foe_ids, matrix, core.weight_rows(foes),
        {k: row["roster_clause_id"] for k, row in by_id.items()},
        seeds=[p["roster"] for p in legacy["search"]["finalists"]])
    for plan in plans:
        plan["lost_answers"] = search.lost_answers(base, plan["roster"], foe_ids, matrix)
    report = dynamic.evaluate(plans, {**by_id, **{p["id"]: p for p in foes}}, foe_ids, matrix, master, {})
    summary = []
    for p in report["plans"]:
        runs = [r for r in p["runs"] if r["kind"] == "fixed" and r["case"] < 2 and r["self"] in ("standard","hold")]
        fixed = [report["cells"][r["cell"]] for r in runs]
        rows = [r.get("outcome", r.get("reason")) for r in fixed]
        summary.append(dict(roster=[by_id[i]["species"] for i in p["roster"]],
            reason=p["reason"], paired=p["paired"], decision=p["decision"], best=p["best"],
            outcomes=rows, counts=counts([[r] for r in rows]), all_fixed=p["counts"],
            worst_opponents=[i for i in range(2) if
                all(code == "opponent_ko_win" for r, code in zip(runs, rows) if r["case"] == i)]))
    elapsed = round(perf_counter()-start, 3)
    # Held-out orders never enter candidate selection or ranking.
    holdout = (((2, 4, 0), (5, 1, 3)), ((0, 5, 3), (4, 2, 1)), ((3, 1, 0), (1, 4, 2)))
    validation = []
    for i in (0, report["recommended"]):
        selected = [by_id[x] for x in report["plans"][i]["roster"]]
        trials = [r for pair in holdout for r in native_baseline(selected, foes, master, catalog, cpms, pair)]
        validation.append(dict(counts=counts(trials), outcomes=[t[-1] for t in trials]))
    def paired_metrics(rows):
        return dynamic._paired(*[[dict(status="completed", outcome=r) if r in
            (dynamic.WIN, dynamic.LOSS, dynamic.DRAW) else dict(status="uncomputed", reason=r)
            for r in p["outcomes"]] for p in rows])
    matched = paired_metrics(validation)
    return dict(proposals=summary, recommended=report["recommended"], search=work,
        extra_seconds=elapsed, validation=validation, matched_holdout=matched,
        **{k: report[k] for k in ("counts","requested","reused","executed","limit","seconds")})


def run(name, work, game, improved=False):
    master, species, catalog, cpms = game
    own_ids, foe_ids = SETS[name]
    source = cards()
    candidates = [source[i] for i in own_ids]
    targets = [source[i] for i in foe_ids]
    csv = "".join(",".join(r[k] for k in engine.HEADER[:4])+"\n" for r in targets)
    meta.sync(work, csv, species)
    builder = PartyBuilder(work)
    params = dict(mode="build", complete_partial=True, completion_heatmap=True, members=[{}]*6,
                  candidate_pool=candidates, build_source="theory", strategy_refinement=True,
                  locked_slots=[], ruleset="cp1500-lv50", meta_preset_id="legacy")
    started = perf_counter()
    report = builder._compute(None, params, catalog, species, cpms, engine, work)
    static_s = perf_counter()-started
    pool = builder._normalize(candidates, catalog, species, cpms, engine, "自分")
    by_id = {p["id"]: p for p in pool}
    foes = builder._normalize([{k: t[k] for k in engine.HEADER[:4]} for t in targets],
                              catalog, species, cpms, engine, "相手")
    opponents = [p["id"] for p in foes]
    matrix, reused = builder._matrix(None, pool, foes, report["calculation_version"], engine,
        work, enemy_ids=set(), full_conditions=True)
    best, tied, possible = exact_reference(pool, opponents, matrix, core.weight_rows(foes))
    original = [by_id[i] for i in report["roster"]]
    started = perf_counter()
    trials = native_baseline(original, foes, master, catalog, cpms)
    native_s = perf_counter()-started
    names = lambda group: [by_id[i]["species"] for i in group]
    result = dict(name=name, inputs=core.digest([pool, foes, params]), meta=report["meta"]["sha256"],
        matrix_version=report["calculation_version"], candidates=names(by_id),
        opponent_order=[r["species"] for r in foes], roster=names(report["roster"]),
        proposals=[names(r["roster"]) for r in report["search"]["finalists"]],
        exact=dict(legal=possible, tied=len(tied), rank=best, matches=tuple(sorted(report["roster"])) in tied),
        static_cache=report["cache"], full_reference_cache=reused, trials=trials, counts=counts(trials),
        static_seconds=round(static_s, 3), native_seconds=round(native_s, 3))

    if improved:
        result["comparison"] = comparison(report, by_id, foes, matrix, master, catalog, cpms)
        old = result["comparison"]["proposals"][0]["outcomes"]
        assert old == [t[-1] for t in trials], "Legacy Native row parity failed"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--improved", action="store_true")
    parser.add_argument("--sets", nargs="+", choices=SETS, default=list(SETS))
    opts = parser.parse_args()
    engine.DATA = SEED
    game = load_game()
    summary = dict(baseline=BASE, seed=paired.SEED, ruleset=paired.battle.RULESET,
                   gm=FILES["gamemaster.json"][1], native=engine_revision(), sets=[])
    for name in opts.sets:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["PVP_ARCHIVE_DIR"] = tmp
            result = run(name, Path(tmp), game, opts.improved)
            summary["sets"].append(result)
            print(name, result["counts"], file=sys.stderr)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
