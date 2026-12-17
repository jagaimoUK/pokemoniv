"""Bridge from the existing Party job to the bounded, optional Native pass."""
import json
import time

import pvpoke_party_core as core
import pvpoke_party_dynamic as dynamic
import pvpoke_party_search as search
from pvpoke_calculation_version import calculation_version
from pvpoke_party_owned_build import OWNED, IDEAL, load_candidates
from pvpoke_mega import is_mega_form
import pvpoke_team_battle as battle


def locks_for(options):
    locks = options.get("locks", [{} for _ in range(6)])
    if type(locks) is not list or len(locks) != 6 or any(
            type(lock) is not dict or not set(lock) <= {"species", "individual", "moves"} or
            any(type(v) is not bool for v in lock.values()) for lock in locks):
        raise ValueError("固定条件が不正です")
    return locks


def compatible(old, new, lock):
    if (lock.get("species") or lock.get("individual")) and old["species"] != new["species"]:
        return False
    if lock.get("individual") and any(old[k] != new[k] for k in ("atk", "def", "hp", "level")):
        return False
    if lock.get("moves") and any(old[k] != new[k] for k in ("fast", "charged1", "charged2")):
        return False
    return True


def compare(builder, args, result, *, pool, enemy, meta, matrix, weights, hypotheses,
            catalog, species, cpms, engine, work):
    options = args["quality"]
    dynamic.settings(options)
    locks = locks_for(options)
    if (args.get("ruleset", "cp1500-lv50") != "cp1500-lv50" or args.get("mega_rules") is not None
            or getattr(engine, "CP_CAP", None) != 1500):
        return {"status": "unsupported_rules"}
    if not battle.enabled():
        return {"status": "disabled"}
    started = time.monotonic()
    initial = result["roster"]
    build = args["mode"] == "build"
    source = args.get("build_source") if build else options.get("source", OWNED)
    if source not in (OWNED, IDEAL):
        return {"status": "unsupported_source"}
    original = {p["id"]: p for p in pool}
    base = [original[k] for k in initial]
    if any(is_mega_form(p["species"]) or p.get("charged3") or p.get("mega_level") for p in base):
        return {"status": "unsupported_rules"}
    fixed = (set(range(6))-set(result["search"]["filled_slots"]) if build
             else set(args.get("locked_slots") or ()))
    if any(type(i) is not int or i not in range(6) for i in fixed):
        raise ValueError("固定枠の指定が正しくありません")
    normalize = lambda rows: builder._normalize(rows, catalog, species, cpms, engine, "比較候補")
    inventory = (result.get("search") or {}).get("inventory")
    owned_ids = {k for k in original if k not in {initial[i] for i in fixed}} if build else set()
    if source == OWNED and not build:
        candidates, inventory = load_candidates(catalog=catalog, species=species, cpms=cpms,
            engine=engine, fixed=[], capacity=42, normalize=normalize, pages=4)
        owned_ids = {p['id'] for p in candidates}
        pool = builder._unique(base+candidates)
    elif not build and len(pool) == 6 and source == IDEAL:
        extra = options.get("pool", [])
        if type(extra) is not list or len(extra) > 42:
            raise ValueError("候補は現在の6体と合わせて最大48体です")
        pool = builder._unique(base+(normalize(extra) if extra else meta[:24]))
    pool = [p for p in pool if not (is_mega_form(p["species"]) or p["species"].startswith("minior")
                                     or p.get("charged3") or p.get("mega_level"))]
    if not set(initial) <= {p["id"] for p in pool}:
        return {"status": "unsupported_rules"}
    from pvpoke_party_variants import expand
    development = options.get("development") is True
    pool, variants, omitted = expand(pool, base, meta, species, cpms, normalize,
        theory=source == IDEAL, development=development, owned_ids=owned_ids)
    # Keep the displayed preset order for reproducibility, and use explicitly
    # entered sixes verbatim. A hypothesis never becomes a confirmed sighting.
    targets, used = [], set()
    for p in enemy or meta:
        if p["roster_clause_id"] not in used:
            targets.append(p)
            used.add(p["roster_clause_id"])
        if len(targets) == 6:
            break
    if len(targets) < 3:
        return {"status": "insufficient_opponents"}
    opponents = [p["id"] for p in targets]
    versions = result["calculation_version"]
    matrix, cache = builder._matrix(None, pool, targets, versions, engine, work,
        enemy_ids=set(opponents), full_conditions=True, known=matrix)
    clauses = {p["id"]: p["roster_clause_id"] for p in pool}
    cards = {p["id"]: p for p in pool+targets+hypotheses}
    def allowed(i, key):
        # An individual lock is never resolved by IV equality. Without an
        # explicit link, the only provably identical card is the original.
        if locks[i].get("individual"):
            return False
        return compatible(base[i], cards[key], locks[i])
    seeds = (result.get("search") or result.get("optimization") or {}).get("finalists", [])
    aligned = [p["roster"] for p in seeds if set(p["roster"]) <= set(clauses)]
    target_weights = core.weight_rows(targets, args.get("group_weights") if not enemy else None)
    plans, stats = search.shortlist(initial, list(clauses), opponents, matrix, target_weights,
        clauses, locked=fixed, allowed=allowed, seeds=aligned,
        origins={key: v["current"] for key, v in variants.items() if v["requires_training"]})
    for p in plans:
        team = p["roster"]
        p["lost_answers"] = search.lost_answers(initial, team, opponents, matrix)
        p["by_shield"] = {f"{a}-{b}": core.party_matchup_heatmap(team, opponents, matrix, (a, b))
                          for a, b in core.ALL_SHIELDS}
        p["profiles"] = {f"{a}-{b}": core.team_summary(team, opponents, matrix, target_weights, (a,b))
                         for a, b in search.DIAGONAL}
        p["matching"] = core.assignment_report(team, opponents[:3], matrix)
    extra_cases = []
    for variant in hypotheses:
        prior = next((p for p in targets if p["species"] == variant["species"]), None)
        if prior and prior["id"] != variant["id"]:
            rest = [x for x in opponents if x != prior["id"]]
            extra_cases.append((variant["id"], *rest[:2]))
    if builder._cancel:
        raise ValueError("cancelled")
    master = json.loads((engine.DATA / "gamemaster.json").read_bytes())
    if calculation_version(engine.DATA) != versions:
        return {"status": "stale"}
    quality = dynamic.evaluate(plans, cards, opponents, matrix, master, options, extra_cases=extra_cases)
    if builder._cancel:
        raise ValueError("cancelled")
    if calculation_version(engine.DATA) != versions:
        return {"status": "stale"}
    if quality["status"] != "evaluated":
        return quality
    result["labels"].update(builder._labels_for(cards.values()))
    winner = quality["plans"][quality["recommended"]]
    result["recommended_roster"] = list(winner["roster"])
    quality.update(variants=variants, variants_omitted=omitted,
                   source=source, inventory=inventory, search=stats, cache=cache,
                   targets=opponents, target_source="specified" if enemy else "preset",
                   opponent_groups=len(list(core.legal_triples(opponents))),
                   opponent_orders=len(list(core.legal_triples(opponents))) * 6,
                   total_seconds=round(time.monotonic()-started, 3))
    return quality
