"""Legal development targets, kept separate from today's confirmed cards."""
from pvpoke_iv_modes import select_ranked_opponent_ivs, species_iv_floor
from collections import Counter
from pvpoke_mega import can_evolve_to, discover_reachable_forms, is_mega_form


def expand(pool, base, meta, species, cpms, normalize, *, theory, development, owned_ids,
           variant_limit=None, allow_evolution=True, move_variants=True, preserve_ids=(), catalog=None):
    """Never create an actual individual from an equal IV tuple.

    Only use normalized current cards obtained from the ledger as starting
    points for development. Keep one explicit source per proposed target.
    """
    result = list(pool)
    known = {x["id"] for x in result}
    evidence = {}
    skipped = 0
    counts = Counter()
    evolution_cache = {}
    base_ids = {card["id"] for card in base}
    preserve_ids = set(preserve_ids) | base_ids
    templates = {}
    for card in [*base, *meta[:24]]:
        sid = card["species"]
        if is_mega_form(sid) or sid.startswith("minior") or card.get("charged3"):
            continue
        templates.setdefault(sid, []).append(card)

    def add(origin, sid, moves, ivs, reason):
        nonlocal skipped
        raw = dict(species=sid, fast=moves[0], charged1=moves[1], charged2=moves[2],
                   atk=ivs[0], hp=ivs[2], **{"def": ivs[1]})
        try:
            target, = normalize([raw])
        except (ValueError, KeyError, TypeError):
            return
        if target["cp"] > 1500 or (not theory and target["level"] < origin["level"]):
            return
        key = target["id"]
        if key in known:
            return
        category_limit = (3 if move_variants else 4) if allow_evolution else (6 if move_variants else 8)
        if reason == "moves":
            category_limit = 2
        if variant_limit is not None and (len(evidence) >= variant_limit or
                (reason in ("power_up", "evolve", "moves") and counts[reason] >= category_limit)):
            skipped += 1
            return
        if len(result) >= 48:
            protected = preserve_ids | set(evidence) | {e["current"] for e in evidence.values()} | {origin["id"]}
            # Trim only the tail of the bounded reusable pool, not fixed/input/manual cards
            # nor the exact source of any reported hypothetical build.
            removable = next((i for i in range(len(result)-1, -1, -1)
                              if result[i]["id"] not in protected), None) if variant_limit is not None else None
            if removable is None:
                skipped += 1
                return
            result.pop(removable)
            skipped += 1
        known.add(key)
        result.append(target)
        evidence[key] = dict(kind=reason, current=origin["id"], requires_training=not theory)
        counts[reason] += 1

    def moves(p):
        return p["fast"], p["charged1"], p["charged2"]

    if theory:
        for card in base:
            sid = card["species"]
            gm = species[sid]
            options = select_ranked_opponent_ivs(gm, cpms, ("rank1", "attack", "defense"),
                floor=species_iv_floor(gm, moves(card)))
            for mode, values in options.items():
                add(card, sid, moves(card), values[:3], mode)
    # Current actual cards and planned targets carry separate identities. Manual IVs
    # alone are not a confirmed physical origin for evolution or level changes.
    for card in pool:
        if card["id"] not in {p["id"] for p in result}:
            continue
        if not theory and (not development or card["id"] not in owned_ids):
            continue
        sid = card["species"]
        ivs = card["atk"], card["def"], card["hp"]
        if not theory:
            add(card, sid, moves(card), ivs, "power_up")
        target_templates = templates
        reachable = None
        if catalog is not None and not theory and allow_evolution:
            if sid not in evolution_cache:
                evolution_cache[sid] = discover_reachable_forms(sid, species, ())["evolutions"]
            reachable = set(evolution_cache[sid])
            target_templates = {target: rows for target, rows in templates.items()
                                if target in reachable or target == sid}
            for target in evolution_cache[sid]:
                if target not in catalog or target.startswith("minior"):
                    continue
                entry = catalog[target]
                restricted = set(species[target].get("eliteMoves") or ()) | {"RETURN", "FRUSTRATION"}
                fasts = [m for m in entry["fastMoves"] if m not in restricted]
                charged = [m for m in entry["chargedMoves"] if m not in restricted]
                default = entry.get("default_moves") or {}
                if not fasts or not charged:
                    continue
                fast = default.get("fast")
                one = default.get("charged1")
                two = default.get("charged2")
                fast = fast if fast in fasts else fasts[0]
                one = one if one in charged else charged[0]
                two = two if two in charged and two != one else next((m for m in charged if m != one), "")
                ordinary = dict(fast=fast,charged1=one,charged2=two)
                previous = (x for x in target_templates.get(target, ()) if moves(x) != moves(ordinary))
                target_templates[target] = [ordinary, *previous]
        for target, variants in target_templates.items():
            if target != sid:
                if theory or not allow_evolution:
                    continue
                if not (target in reachable if reachable is not None else can_evolve_to(sid, target, species)):
                    continue
            if target == sid and not move_variants:
                continue
            for template in variants[:2]:
                chosen = moves(template)
                if target == sid and chosen == moves(card):
                    continue
                if not theory:
                    # Exclude special and legacy moves from unverified TM paths.
                    restricted = set(species[target].get("eliteMoves") or ()) | {
                        "RETURN", "FRUSTRATION"}
                    if (set(chosen) & restricted or "FRUSTRATION" in moves(card)
                            or sid.endswith("_shadow") != target.endswith("_shadow")):
                        continue
                add(card, target, chosen, ivs, "evolve" if target != sid else "moves")
    return result, evidence, skipped
