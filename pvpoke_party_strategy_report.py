"""Read-only evidence for a fixed selection against each opposing lineup."""
import pvpoke_party_core as core
from pvpoke_party_evidence import role_conflicts


def coverage(team, foes, public, matrix):
    """Use the same public replicas as selection, never the actual enemy builds."""
    targets = {public[k]: k for k in foes}
    rows = []
    for preview, target in targets.items():
        ratings = [[core.lookup(matrix, k, preview, pair) for pair in core.ALL_SHIELDS]
                   for k in team]
        rows.append(dict(target=target, preview=preview, all_ratings=ratings,
                         ratings=[line[::4] for line in ratings]))
    conflicts = role_conflicts(team, targets, matrix)
    for conflict in conflicts:
        conflict["foes"] = [targets[k] for k in conflict["foes"]]
    return rows, conflicts


def steps(results, extra):
    """Compare the three displayed lines without picking a winner per opponent.

    A loss across just these lines can still have an answer in the primary
    shield-saving line or the third, precommitted selection.
    """
    base, alternate, hold, both = (row["outcomes"] for row in results)
    reserve = extra["outcomes"] if extra else "?" * len(base)
    result = []
    for start, pick, end, other, third in zip(base, alternate, both, hold, reserve, strict=True):
        path = start + pick + end
        if "T" in path or "?" in path:
            change = "unknown"
        elif path == "LWW":
            change = "selection"
        elif path == "LLW":
            change = "tactic"
        elif path == "LLL":
            if other == third == "L":
                change = "remaining"
            elif other in "WD" or third in "WD":
                change = "other"
            else:
                change = "unknown"
        elif end != "W" and ("W" in (start, pick) or end == "L" and "D" in (start, pick)):
            change = "regressed"
        else:
            change = "other"
        result.append(change)
    return result


def _mark_transitions(events, facts):
    """Match an observed transition only when its after-state is unambiguous."""
    for key, name in (("first_ko", "faint"), ("first_replacement", "replace"),
                      ("first_voluntary_switch", "switch")):
        transition = facts.get(key)
        if not transition:
            continue
        own, foe = transition.get("own", {}), transition.get("opponent", {})
        matches = [e for e in events
                   if e["turn"] == transition.get("turn") and e["shields"] == transition.get("shields")
                   and e["opponent"] == foe.get("species")
                   and all(e[k] == own.get(k) for k in ("species", "hp", "energy"))]
        if len(matches) != 1:
            continue
        for event in transition.get("events", []):
            side = {"self": "self", "opponent": "foe"}.get(event.get("side"))
            if side:
                matches[0].setdefault("flags", []).append(f"{side}_{name}")


def trace(cell):
    """Bounded projection of the native observations, also safe for old cache rows."""
    facts = cell.get("facts") or {}
    events = []
    # A faint and the following replacement can have the same turn. Preserve
    # the worker's order rather than grouping or interpolating missing turns.
    for point in (facts.get("checkpoints") or [])[:5]:
        keys = ("turn", "hp", "max_hp", "energy", "shields", "opponent_shields")
        if (not all(type(point.get(k)) is int for k in keys)
                or not all(isinstance(point.get(k), str) for k in ("species", "opponent"))):
            continue
        event = {k: point[k] for k in (*keys, "species", "opponent")}
        for k in ("clock", "opponent_hp_bucket", "estimated_energy"):
            if type(point.get(k)) is int:
                event[k] = point[k]
        events.append(event)
    _mark_transitions(events, facts)
    decision = facts.get("decision") or {}
    if (decision.get("available") == "shield_yes" and decision.get("chosen") == "shield_no"
            and type(decision.get("turn")) is int and isinstance(decision.get("species"), str)):
        decision = {k: decision[k] for k in ("turn", "species", "available", "chosen")}
    else:
        decision = None
    reason = cell.get("reason")
    if reason not in (None, "timeout", "turn_limit", "decision_budget", "unsupported",
                      "pending", "time_budget", "worker_timeout", "native_unavailable"):
        reason = "uncomputed"
    return dict(events=events, decision=decision, reason=reason)
