"""Read-only analysis of overlapping cores in a completed GL team preview.

A row in the panel is one lead and an unordered bench. Registration counts
describe forms, while the matrix and battle results refer to exact builds.
No selector or battle policy receives these post-simulation observations.
"""
from copy import deepcopy
from itertools import combinations, permutations
import math

import pvpoke_party_core as core
from pvpoke_party_pair_build import TWO_ALLOCATIONS


def group_inputs(rows, species):
    """Optional per-request observations and overrides. Never update a saved meta."""
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError("補完グループは500組まで指定できます")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) - {
                "members", "weight", "locked", "registered", "selected"}:
            raise ValueError("補完グループの形式が不正です")
        members = row.get("members")
        if (not isinstance(members, list) or len(members) not in (2, 3)
                or any(not isinstance(k, str) or k not in species for k in members)
                or len({species[k].get("dex") or k.removesuffix("_shadow")
                        for k in members}) != len(members)):
            raise ValueError("補完グループには異なる2〜3種を指定してください")
        key = tuple(sorted(members))
        if key in result:
            raise ValueError("同じ補完グループが重複しています")
        weight, locked = row.get("weight"), row.get("locked", False)
        if (type(locked) is not bool or locked and weight is None
                or weight is not None and (type(weight) not in (int, float) or not 0 <= weight <= 20)):
            raise ValueError("補完の手動重要度は0〜20で指定してください")
        item = dict(weight=weight, locked=locked)
        for kind in ("registered", "selected"):
            value = row.get(kind)
            if value is not None and (
                    not isinstance(value, list) or len(value) != 2 or
                    any(type(n) is not int for n in value) or
                    not 0 <= value[0] <= value[1] <= 10_000_000 or value[1] == 0):
                raise ValueError("補完の観測値は件数と正の分母を指定してください")
            item[kind] = list(value) if value is not None else None
        result[key] = item
    return result


def _burden(trio, targets, matrix):
    """Distinct answers with a *single* budget of two shields per team.

    For each opponent allocation minimize the shields needed to win each
    independent matchup. Assigning the same answer twice is not permitted.
    Even a feasible assignment is only a static screen, not a battle win.
    """
    splits = TWO_ALLOCATIONS if len(targets) == 2 else core.ALLOCATIONS
    costs = {}
    for q in targets:
        for p in trio:
            for enemy in range(3):
                values = [core.lookup(matrix, p, q, (ours, enemy)) for ours in range(3)]
                if None in values:
                    return None
                costs[p, q, enemy] = next((i for i, v in enumerate(values) if v > 500), 3)
    solo = joint = 0
    for split in splits:
        needs = tuple(zip(targets, split))
        if any(all(costs[p, q, s] > 2 for p in trio) for q, s in needs):
            solo += 1
        elif not any(sum(costs[p, q, s] for p, (q, s) in zip(order, needs)) <= 2
                     for order in permutations(trio, len(targets))):
            joint += 1
    return dict(splits=len(splits), uncovered=solo, joint_only=joint)


def _cover(team, targets, matrix):
    """Use only standard replicas of the opposing six. Draws are neutral."""
    rescue = [0] * len(targets)
    common = 0
    for p in team:
        for n in range(3):
            row = [core.lookup(matrix, p, q, (n, n)) for q in targets]
            if None in row:
                return None
            common += min(row) > 500
            if max(row) > 500:
                for i, v in enumerate(row):
                    rescue[i] += v < 500
    return dict(rescues=rescue, common_answers=common, tested=3 * len(team))


def _record(line, indices):
    counts = "".join(line[i] for i in indices)
    return dict(wins=counts.count("W"), losses=counts.count("L"), draws=counts.count("D"),
                timeouts=counts.count("T"), pending=counts.count("?"), total=len(counts))


def _importance(groups, excluded):
    # A shared match gets a single vote. An explicit value takes precedence
    # over automatic suggestions. A zero does not erase the raw battle record.
    if excluded:
        return 0
    manual = [g["weight"] for g in groups if g["weight"] is not None]
    if manual:
        return max(manual)
    return max((g["suggested"] for g in groups if g["suggested"] is not None), default=1)


def _compare(lines, weights):
    total = math.fsum(weights)
    active = [i for i, w in enumerate(weights) if w]
    measures = []
    for line in lines:
        loss = math.fsum(w for w, c in zip(weights, line) if c == "L")
        unknown = math.fsum(w for w, c in zip(weights, line) if c in "T?")
        measures.append(dict(low=loss / total, high=(loss + unknown) / total) if total else None)
    # Compare one entire precommitted line with another. No per-battle oracle.
    complete = bool(active) and all(line[i] in "WLD" for line in lines for i in active)
    pick = None
    if total and complete:
        pick = min(range(len(lines)), key=lambda i: (
            measures[i]["low"], -sum(lines[i][j] == "W" for j in active), i))
    return dict(exposure=measures, total_weight=total, active_count=len(active),
                complete=complete, comparison_index=pick)


def _review(group, positions, lines, weights):
    """Describe the evidence for review separately from a precommitted weight.

    An all-loss observation is confined to the tested alternatives. Missing
    results widen the interval only if the known results are all losses.
    """
    active = [] if group["excluded"] or group["weight"] == 0 else [
        i for i in positions if weights[i] > 0]
    lost = possible = unresolved = rescued = 0
    for i in active:
        codes = {line[i] for line in lines}
        lost += codes == {"L"}
        possible += codes <= set("LT?")
        unresolved += bool(codes & set("T?"))
        rescued += lines[0][i] == "L" and "W" in codes
    signal = group["structural"]
    static_known = signal is not None and all(q is not None for q in group["burden"])
    if not active:
        reason = "excluded"
    elif lost:
        reason = "all_tested_lost"
    elif unresolved or not static_known:
        reason = "incomplete"
    elif signal > 0:
        reason = "static_pressure"
    else:
        reason = "no_joint_signal"
    return dict(reason=reason, active=len(active), unresolved=unresolved,
                all_lost_min=lost, all_lost_max=possible, rescued=rescued,
                static_known=static_known)


def _score(groups, panel, lines):
    by_index = [[] for _ in panel]
    positions = []
    for group in groups:
        members = set(group["members"])
        indices = [i for i, order in enumerate(panel) if members.issubset(order)]
        positions.append(indices)
        for i in indices:
            by_index[i].append(group)
    # Every row names all three pairs and the trio. Any excluded species
    # makes its entire row inactive, including overlaps with manual groups.
    weights = [_importance(items, any(g["excluded"] for g in items)) for items in by_index]
    for group, indices in zip(groups, positions, strict=True):
        group["review"] = _review(group, indices, lines, weights)
    missing = [g["members"] for g in groups
               if g["review"]["active"] and not g["review"]["static_known"]]
    return dict(groups=groups, weights=weights, missing_static=missing, **_compare(lines, weights))


def reweight(report, changes):
    """Re-score a trusted in-memory result without a new matrix or a battle.

    Only explicit, unlocked group weights can change. None clears an override.
    No new observations, edits to the panel, or changes to saved meta are made.
    """
    panel, lines = report["panel"], report["lines"]
    species = {name: {} for row in panel for name in row}
    updates = group_inputs(changes, species)
    if any(set(row) != {"members", "weight"} for row in changes):
        raise ValueError("再集計では補完グループと重要度だけを指定してください")
    groups = deepcopy(report["groups"])
    for group in groups:
        update = updates.get(tuple(group["members"]))
        if update:
            if group["locked"] and group["weight"] != update["weight"]:
                raise ValueError("固定した補完グループの重要度は変更できません")
            group["weight"] = update["weight"]
    return dict(panel=panel, lines=lines, tested_orders=report["tested_orders"],
                possible_orders=report["possible_orders"], **_score(groups, panel, lines))


def align(comparisons):
    """A team change can expose new cores. Score both rosters on their union."""
    if len(comparisons) > 1:
        first = comparisons[0][0]
        for analysis, lines in comparisons:
            if (analysis["panel"] != first["panel"] or tuple(lines) != tuple(analysis["lines"])
                    or list(map(bool, analysis["weights"])) != list(map(bool, first["weights"]))):
                raise ValueError("相手選出の順番・判定対象・対戦結果をそろえてください")
        weights = [max(group) for group in zip(*(a["weights"] for a, _ in comparisons), strict=True)]
        for analysis, lines in comparisons:
            analysis.update(weights=weights, **_compare(lines, weights))


def analyze(team, previews, matrix, panel, orders, lines, *, inputs=None, excluded=(),
            previous=None, remaining=()):
    """Compare already simulated standard lines, indexed like the field view.

    'previews' maps opposing form to public replica. 'panel' uses forms, not
    build IDs. The diagnostic index never replaces a recommendation. 'previous'
    compares the same panel in the original order with the previous roster.
    """
    inputs = inputs or {}
    universe = {(a, *sorted((b, c))) for a,b,c in core.role_orders(previews)}
    if (len(team) != 6 or len(set(team)) != 6 or len(previews) != 6
            or len(panel) != 60 or any(len(o) != 3 for o in panel)
            or {(a, *sorted((b, c))) for a,b,c in panel} != universe
            or not orders or len(orders) != len(lines)
            or any(len(o) != 3 or len(set(o)) != 3 or not set(o) <= set(team) for o in orders)
            or any(len(line) != 60 or set(line) - set("WLDT?")
                   for line in [*lines, *([previous] if previous is not None else [])])):
        raise ValueError("補完比較には同じ相手6体の先発別60通りが必要です")
    groups = []
    panel = tuple(tuple(row) for row in panel)
    lines = tuple(lines)
    excluded = set(excluded)
    remaining = set(remaining)
    for size in (2, 3):
        for members in combinations(sorted(previews), size):
            observed = inputs.get(members, {})
            targets = [previews[q] for q in members]
            indices = [i for i, order in enumerate(panel) if all(q in order for q in members)]
            burden = [_burden(order, targets, matrix) for order in orders]
            cover = _cover(team, targets, matrix)
            # A bounded stress test, not a forecast. Measure the share of
            # shield allocations where individual answers cannot coexist.
            # Mutually rescuing cores have a separate route into the screen.
            base = burden[0]
            suggested = structural = None
            registered = observed.get("registered")
            if base is not None and cover is not None:
                structural = max(base["joint_only"] / base["splits"],
                                 min(cover["rescues"]) / cover["tested"])
                # Registration can amplify evidence, but cannot create it.
                # Selected threes have a different denominator and stay separate.
                rate = registered[0] / registered[1] if registered else 0
                suggested = 1 + structural * (1 + rate)
            row = dict(members=members, cover=cover, burden=burden, structural=structural,
                       suggested=suggested,
                       weight=observed.get("weight"), locked=observed.get("locked", False),
                       registered=registered, selected=observed.get("selected"),
                       excluded=any(k in excluded for k in members),
                       results=[_record(line, indices) for line in lines],
                       all_standard_lost=[i for i in indices if all(line[i] == "L" for line in lines)],
                       remaining=[i for i in indices if i in remaining])
            if size == 2:
                behind = [i for i in indices if panel[i][0] not in members]
                row["both_in_back"] = [_record(line, behind) for line in lines]
            if previous is not None:
                row["lost"] = [i for i in indices if previous[i] == "W" and lines[0][i] in "LD"]
                row["gained"] = [i for i in indices if previous[i] in "LD" and lines[0][i] == "W"]
            groups.append(row)
    tested = len({(a, *sorted((b, c))) for a, b, c in orders})
    return dict(panel=panel, lines=lines, tested_orders=tested, possible_orders=len(universe),
                **_score(groups, panel, lines))
