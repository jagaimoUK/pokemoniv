"""Legal development targets, kept separate from today's confirmed cards."""
from pvpoke_iv_modes import select_ranked_opponent_ivs, species_iv_floor
from collections import Counter, defaultdict
from itertools import zip_longest
from pvpoke_mega import can_evolve_to, discover_reachable_forms, is_mega_form


def restricted_moves(gm):
    return set(gm.get("eliteMoves") or ()) | set(gm.get("legacyMoves") or ()) | {"RETURN", "FRUSTRATION"}


def ordinary_alternatives(card, entry, gm, moves):
    """Generate legal same-form alternatives independently of preset templates.
    Preserve single-charge restrictions, avoid introducing elite moves, and
    sample coverage types and pacing separately before simulating a proposal.
    """
    restricted = restricted_moves(gm)
    if not card.get("charged2") or "FRUSTRATION" in (card["charged1"], card["charged2"]):
        return []
    current = (card["charged1"], card["charged2"])
    options = []
    for i in (0,1):
        other = current[1-i]
        for new in sorted(set(entry.get("chargedMoves",()))-restricted-set(current)):
            info = moves.get(new,{})
            if not info.get("energy") or info.get("formChange"):
                continue
            pair = list(current)
            pair[i] = new
            # Retaining a learned restricted move does not require acquiring it.
            key = (info.get("type")==moves.get(other,{}).get("type"),
                   min(info["energy"],moves.get(other,{}).get("energy",100)),
                   -info.get("power",0)/info["energy"], new, other)
            options.append((key,dict(fast=card["fast"],charged1=pair[0],charged2=pair[1])))
    alternatives = [row for _,row in sorted(options,key=lambda item:item[0])[:1]]
    fast = [k for k in sorted(set(entry.get("fastMoves",()))-restricted-{card["fast"]})
            if moves.get(k,{}).get("energyGain") and not moves[k].get("formChange")]
    if fast:
        replacement = max(fast,key=lambda k:moves[k]["energyGain"]/max(1,moves[k].get("cooldown",500)))
        alternatives.append(dict(fast=replacement,charged1=current[0],charged2=current[1]))
    return alternatives


def expand(pool, base, meta, species, cpms, normalize, *, theory, development, owned_ids,
           variant_limit=None, allow_evolution=True, move_variants=True, preserve_ids=(), catalog=None, move_data=None,
           frozen_species=(), move_locked_species=()):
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
        if not any(p["id"] == origin["id"] for p in result):
            skipped += 1
            return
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

    deferred_ivs = []
    move_options = defaultdict(list)
    # Take at least one IV per original species before the second extreme.
    if theory:
        alternatives = {}
        for card in sorted(base,key=lambda p:p["species"]):
            sid = card["species"]
            if sid in frozen_species:
                continue
            gm = species[sid]
            options = select_ranked_opponent_ivs(gm, cpms, ("rank1", "attack", "defense"),
                floor=species_iv_floor(gm, moves(card)))
            alternatives[sid] = (card,options)
        for mode in ("rank1","attack","defense"):
            for sid,(card,options) in alternatives.items():
                if mode in options:
                    deferred_ivs.append((card, sid, moves(card), options[mode][:3], mode))
    # Current actual cards and planned targets carry separate identities. Manual IVs
    # alone are not a confirmed physical origin for evolution or level changes.
    for card in sorted(pool, key=lambda c:(c["id"] not in base_ids, c["species"], c["id"])):
        if card["species"] in frozen_species:
            continue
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
                restricted = restricted_moves(species[target])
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
        if move_variants and catalog and move_data and sid in catalog:
            extras = ordinary_alternatives(card,catalog[sid],species[sid],move_data)
            target_templates = {**target_templates, sid:[*extras,*templates.get(sid,())]}
        for target, variants in target_templates.items():
            if target != sid:
                if theory or not allow_evolution:
                    continue
                if not (target in reachable if reachable is not None else can_evolve_to(sid, target, species)):
                    continue
            if target in frozen_species or (target == sid and (not move_variants or sid in move_locked_species)):
                continue
            for template in variants[:2]:
                chosen = moves(template)
                if (target == sid and chosen[0] == card["fast"]
                        and set(chosen[1:]) == set(moves(card)[1:])):
                    continue
                learned = set(moves(card)) if target==sid else set()
                if ((set(chosen)-learned) & restricted_moves(species[target]) or
                        "FRUSTRATION" in moves(card) or sid.endswith("_shadow") != target.endswith("_shadow")):
                    continue
                if target == sid:
                    move_options[sid].append((card, target, chosen, ivs, "moves"))
                else:
                    add(card, target, chosen, ivs, "evolve")
    # Try different species before a second move proposal for any one origin.
    # Unused move slots remain available to the IV search.
    for round_ in zip_longest(*move_options.values()):
        for option in round_:
            if option is not None:
                add(*option)
    for option in deferred_ivs:
        add(*option)
    return result, evidence, skipped
