"""Static select-only review, independent of live battle state and endpoints."""
from pvpoke_party_core import role_orders, static_bounds, lookup


def _selection(value):
    if (not isinstance(value, (list, tuple)) or len(value) != 3
            or any(not isinstance(x, str) for x in value) or len(set(value)) != 3):
        raise ValueError("Choose an ordered trio")
    return tuple(value)


def _canonical(choice):
    return choice[0], *sorted(choice[1:])


def review_after_choice(chosen, own_roster, opponent_roster, matrix, *,
                        own_clause=None, opponent_clause=None, mega_ids=None,
                        max_megas=None, suggested=()):
    """Use server-resolved rosters, rules, matrix and optional recommended orders.

    Call only after submission for this particular practice problem. The caller
    owns masking of opponent orders before selection and job/account isolation.
    The saved roster is not changed, and no battle session is started.
    """
    choice = _selection(chosen)
    if len(own_roster) != 6 or len(opponent_roster) != 6:
        raise ValueError("Selection practice requires two six-member rosters")
    own = list(role_orders(own_roster, clause=own_clause, mega_ids=mega_ids, max_megas=max_megas))
    enemy = list(role_orders(opponent_roster, clause=opponent_clause,
                             mega_ids=mega_ids, max_megas=max_megas))
    legal = {_canonical(x) for x in own}
    if _canonical(choice) not in legal or not enemy:
        raise ValueError("Selection is illegal under the current rules")
    comparisons = {choice: "selected"}
    for order in own:
        if set(order) == set(choice) and _canonical(order) != _canonical(choice):
            comparisons.setdefault(order, "same_trio_other_lead")
    for raw in suggested[:3]:
        order = _selection(raw)
        if _canonical(order) in legal and _canonical(order) not in map(_canonical, comparisons):
            comparisons[order] = "other_suggestion"

    def score(order, source):
        rows = []
        for against in enemy:
            value = static_bounds(order, against, matrix)
            rows.append({"selection": list(against),
                         "own_relative_floor": None if value is None else value[0],
                         "own_lead_rating_2_2": lookup(matrix, order[0], against[0])})
        complete = all(r["own_relative_floor"] is not None for r in rows)
        # Never compare partially observed rows as if their worst matchup were known.
        rows.sort(key=lambda r: (r["own_relative_floor"] is None,
                                r["own_relative_floor"] or 0, r["selection"]))
        return {"selection": list(order), "source": source,
                "relative_floor": rows[0]["own_relative_floor"] if complete else None,
                "complete": complete}, rows

    current, patterns = score(choice, "selected")
    alternates = [score(order, source)[0] for order, source in list(comparisons.items())[1:]]
    for row in alternates:
        row["delta_from_selection"] = (
            round(row["relative_floor"] - current["relative_floor"], 6)
            if row["complete"] and current["complete"] else None
        )
    for row in list(patterns):
        lead, back_a, back_b = row["selection"]
        patterns.append({**row, "selection": [lead, back_b, back_a]})
    return {"kind": "static_relative_comparison", "backline_order_scored": False,
            "selected": current, "opponent_patterns": patterns, "alternatives": alternates}
