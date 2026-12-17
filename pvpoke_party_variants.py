"""Legal development targets, kept separate from today's confirmed cards."""
from pvpoke_iv_modes import select_ranked_opponent_ivs, species_iv_floor
from pvpoke_mega import can_evolve_to, is_mega_form


def expand(pool, base, meta, species, cpms, normalize, *, theory, development, owned_ids):
    """Never create an actual individual from an equal IV tuple.

    Only use normalized current cards obtained from the ledger as starting
    points for development. Keep one explicit source per proposed target.
    """
    result = list(pool)
    known = {x["id"] for x in result}
    evidence = {}
    skipped = 0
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
        if not theory and target["level"] < origin["level"]:
            return
        key = target["id"]
        if key in known:
            return
        if len(result) >= 48:
            skipped += 1
            return
        known.add(key)
        result.append(target)
        evidence[key] = dict(kind=reason, current=origin["id"], requires_training=not theory)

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
    # Optional development must never silently convert a current-CP search.
    for card in pool:
        if not theory and (not development or card["id"] not in owned_ids):
            continue
        sid = card["species"]
        ivs = card["atk"], card["def"], card["hp"]
        if not theory:
            add(card, sid, moves(card), ivs, "power_up")
        for target, variants in templates.items():
            if target != sid and (theory or not can_evolve_to(sid, target, species)):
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
