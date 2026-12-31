"""In-process inspection of one completed strategic preview. Never run a battle or save.

Only use owner-checked job objects, not client reports. The request must preserve
the original filters including any resolved scenario weights and revisions. Recompute context()
with the active owner's job key at read time. This is not an access check.
"""
from dataclasses import dataclass, field as attribute
from itertools import permutations
import json
import math

import pvpoke_party_core as core
import pvpoke_party_complement as groups
import pvpoke_party_field as field


_STANDARD = ("base", "other", "reserve")
_HOLD = ("base_hold", "other_hold")
_ENVIRONMENTS = ("current", "first", "second")


def _check(ok):
    if not ok:
        raise ValueError("補完比較の条件・版・計算結果が一致しません")


def _target(report, request, run_key, field_id, match):
    if report.get("kind") != "strategic_preview":
        report = report.get("workspace") or {}
    _check(report.get("kind") == "strategic_preview" and report.get("calculation_version"))
    _check(isinstance(run_key, str) and run_key.strip() and isinstance(request, dict))
    areas = report["fields"]
    ids = [a["id"] for a in areas]
    stages = request.get("_resolved_scenarios")
    if stages is not None:
        _check(len(stages) == 3 and tuple(ids) == _ENVIRONMENTS)
        def revisions(rows):
            return [(a["id"], a["revision"]) for a in rows]
        _check(revisions(stages) == revisions(areas))
        if "scenario_refs" in request:
            _check(revisions(request["scenario_refs"]) == revisions(stages))
    else:
        _check(ids == ["selected"] and areas[0]["revision"] is None and
               request.get("scenario_refs") is None)
    _check(field_id in ids)
    idx = ids.index(field_id)
    area = areas[idx]
    _check(type(match) is int and 0 <= match < len(area["matches"]))
    return report, area, area["matches"][match], stages[idx]["rows"] if stages else None


def context(report, request, *, run_key, field_id="selected", match=0):
    """Identity of this run, roster builds, locks, environment and frozen cells."""
    root, area, panel, _ = _target(report, request, run_key, field_id, match)
    rosters = root["teams"]
    cards = {k: root["labels"][k] for team in [*rosters, panel["foe"]] for k in team}
    for p in panel["plans"]:
        for row in p.get("coverage", []):
            preview = row["preview"]
            if preview in root["labels"]:
                cards[preview] = root["labels"][preview]
    return core.digest(["group-review-v1", run_key, root["calculation_version"], request,
                        field_id, area["revision"], match, rosters, cards, panel])


def _reindex(root, match):
    """Index only the stored 6×6×9 preview arrays. Missing values stay unknown."""
    teams, cards, foe = root["teams"], root["labels"], match["foe"]
    _check(len(teams) == len(match["plans"]) in (1, 2))
    for six in [*teams, foe]:
        _check(len(six) == len(set(six)) == len({cards[k]["species"] for k in six}) == 6)
    _check(all(len(row) == 3 and set(row) <= set(foe) for row in match["panel"]))
    public, matrix, plans = {}, {}, []
    for team, plan in zip(teams, match["plans"], strict=True):
        coverage = plan.get("coverage", [])
        _check(len(coverage) == 6 and {c["target"] for c in coverage} == set(foe))
        for c in coverage:
            enemy, preview = c["target"], c["preview"]
            _check(preview and public.setdefault(enemy, preview) == preview)
            if preview in cards:
                _check(cards[preview]["species"] == cards[enemy]["species"])
            ratings = c["all_ratings"]
            _check(len(ratings) == 6)
            for own, row in zip(team, ratings, strict=True):
                _check(len(row) == 9)
                for pair, value in zip(core.ALL_SHIELDS, row, strict=True):
                    _check(value is None or type(value) in (int, float) and 0 <= value <= 1000)
                    _check(matrix.setdefault((own, preview, pair), value) == value)
        results = plan["results"]
        _check(len(results) == 4 and [r["policy"] for r in results] ==
               ["standard", "standard", "save_shield", "save_shield"])
        _check(all(list(results[i]["order"]) == list(results[i + 2]["order"]) for i in (0, 1)))
        slim = []
        for r in [*results] + ([plan["extra"]] if plan.get("extra") else []):
            line = r["outcomes"]
            _check(isinstance(line, str) and len(line) == 60 and set(line) <= set("WLDT?"))
            _check(len(r["order"]) == len(set(r["order"])) == 3 and set(r["order"]) <= set(team))
            slim.append(dict(order=list(r["order"]), outcomes=line))
        _check(len({(r["order"][0], *sorted(r["order"][1:])) for r in slim[:2]+slim[4:]}) == len(slim) - 2)
        codes = [v["outcomes"] for v in slim]
        if len(codes) == 4:
            codes.append("?" * 60)
        plans.append(dict(results=slim[:4], extra=slim[4] if len(slim) == 5 else None,
                          remedies=field.explain(codes)))
    _check(len(set(public.values())) == 6)
    return dict(foe=foe, panel=match["panel"], plans=plans), public, matrix


def _assignments(order, targets, matrix, names):
    """For each opponent split, count each ordered pair of distinct answers once.

    The cheapest feasible split is a static example, never an observed shield use.
    Missing cells invalidate only the affected opponent allocations.
    """
    result = []
    for left, right in groups.TWO_ALLOCATIONS:
        costs = {}
        for mon in order:
            for target, shields in zip(targets, (left, right), strict=True):
                scores = [core.lookup(matrix, mon, target, (own, shields)) for own in range(3)]
                if None not in scores:
                    costs[mon, target] = next((i for i, score in enumerate(scores) if score > 500), 3)
        answers = []
        if len(costs) == 6:
            for x, y in permutations(order, 2):
                a, b = costs[x, targets[0]], costs[y, targets[1]]
                if a + b <= 2:
                    answers.append([names[x], names[y], a, b])
            answers.sort(key=lambda row: (row[2] + row[3], row))
        result.append(answers if len(costs) == 6 else None)
    return result


def _roles(panel, group, weights, before, after):
    """Compare only paired decisions. Each joint selection has exactly one role."""
    x, y = group["members"]
    enabled = not group["excluded"] and group["weight"] != 0
    rows = []
    for lead in (x, y, None):
        raw = [i for i, t in enumerate(panel) if x in t and y in t
               and (t[0] not in (x, y) if lead is None else t[0] == lead)]
        active = [i for i in raw if enabled and weights[i] > 0]
        common = [i for i in active if before[i] in "WLD" and after[i] in "WLD"]
        a, b = (groups._record(line, common) for line in (before, after))
        rows.append(dict(lead=lead, raw=raw, active=active, before=a, after=b,
                         difference=field.delta(before, after, indices=active),
                         lost_last_win=(a["wins"] > 0 and b["wins"] == 0)
                         if active and len(active) == len(common) else None))
    return rows


def prepare(report, request, *, run_key, field_id="selected", match=0):
    """Prepare an inspection from stored coverage, using the unmodified main response."""
    token = context(report, request, run_key=run_key, field_id=field_id, match=match)
    root, area, panel, rows = _target(report, request, run_key, field_id, match)
    cards = root["labels"]
    data, public, matrix = _reindex(root, panel)
    weights = request.get("group_weights", {})
    if weights is None:
        weights = {}
    if rows is not None:
        weights = {}
        for row in rows:
            _check(weights.setdefault(row["species"], row["weight"]) == row["weight"])
    _check(isinstance(weights, dict) and all(type(x) in (int, float)
           and math.isfinite(x) and x >= 0 for x in weights.values()))
    excluded = {s for s, v in weights.items() if not v}
    known = {cards[k]["species"]: {} for k in data["foe"]}
    # Other matchups may name unrelated cores. This local review changes none of them.
    inputs = request.get("complement_groups", [])
    _check(isinstance(inputs, list) and len(inputs) <= 500)
    # The job already validated against the full catalog. Revalidate shape and
    # duplicates before ignoring cores absent from this particular opponent.
    for g in inputs:
        _check(isinstance(g, dict) and isinstance(g.get("members"), list)
               and all(isinstance(k, str) for k in g["members"]))
    species = {k: {} for g in inputs for k in g["members"]}
    valid = groups.group_inputs(inputs, species)
    relevant = {k: v for k, v in valid.items() if set(k) <= known.keys()}
    field._complements(data, root["teams"], cards, public, matrix,
                       relevant, excluded)
    targets = {cards[k]["species"]: public[k] for k in data["foe"]}
    for p, saved in zip(data["plans"], panel["plans"], strict=True):
        if "complements" in saved:
            _check(core.digest(saved["complements"]) == core.digest(p["complements"]))
        # Do not alter the persisted analysis, weight inputs or selector.
        standard = p["results"][:2] + ([p["extra"]] if p["extra"] else [])
        names = {k: cards[k]["species"] for row in standard for k in row["order"]}
        p["answers"] = [[_assignments(row["order"], [targets[m] for m in g["members"]], matrix, names)
                         for row in standard] for g in p["complements"]["groups"] if len(g["members"]) == 2]
        for row in p["results"] + ([p["extra"]] if p["extra"] else []):
            row["order"] = [cards[k]["species"] for k in row["order"]]
    hypothetical = field_id in ("first", "second")
    source = panel["source"]
    # A specified six (including an input copied from registration) is not
    # evidence that these opponents actually fielded a particular three.
    meta = dict(environment=field_id, revision=area["revision"], match=match,
                evidence=source, environment_hypothesis=hypothetical,
                opponent_basis="specified" if source == "specified" else "hypothesis",
                hypothesis=hypothetical or source != "specified",
                result_kind="calculation", static_basis="base")
    # Keep no owner, raw job inputs, account IDs, individual stats or original references.
    return Review(token, json.dumps([meta, data["plans"]], ensure_ascii=False, allow_nan=False))


def _scope(group, positions, scheduled, standard, a, b):
    active = [] if group["excluded"] or group["weight"] == 0 else positions
    prior, later = (groups._record(v, active) for v in (a, b))
    change = field.delta(a, b, indices=active)
    static = group["review"]["static_known"]
    joint = static and group["structural"] > 0
    all_lost = [i for i in active if all(row[i] == "L" for row in standard)]
    unresolved = [i for i in active if any(row[i] in "T?" for row in standard)]
    # An inspection priority only. Do not send post-battle evidence to a selector.
    if not active:
        attention = "excluded"
    elif not static or unresolved:
        attention = "incomplete"
    elif all_lost:
        attention = "joint_and_losses" if joint else "losses_only"
    elif joint:
        attention = "static_only"
    else:
        attention = "no_joint_signal"
    return dict(members=group["members"], scheduled=scheduled, active=len(active), before=prior, after=later,
                difference=change, all_standard_lost=all_lost, unresolved=unresolved,
                lost_last_win=(prior["wins"] > 0 and not later["wins"])
                if active and not change["unresolved"] else None,
                attention=attention, static_known=static, static_signal=group["structural"],
                shared_shields=group["burden"], coverage=group["cover"],
                manual=group["weight"], locked=group["locked"],
                static_suggestion=group["suggested"] if static and active and group["weight"] is None else None,
                registered=group["registered"], selected=group["selected"])


@dataclass(frozen=True)
class Review:
    token: str
    _data: str = attribute(repr=False)

    def compare(self, *, current, plan=0, before="base", after="other", members=(),
                both_in_back=False, changes=()):
        """Return diagnostic rows only. A weight edit is temporary and costs no matrix or battle."""
        if current != self.token:
            raise ValueError("比較元が変わりました。現在の分析結果を確認してください")
        meta, plans = json.loads(self._data)
        _check(type(plan) is int and 0 <= plan < len(plans))
        _check(isinstance(changes, (tuple, list)))
        p = plans[plan]
        if changes:
            modified = field.reweight_complements(dict(plans=plans), list(changes))
            r = modified["complements"][plan]
        else:
            r = p["complements"]
        lines = dict(zip(("base", "other", *_HOLD), p["results"], strict=True))
        if p.get("extra"):
            lines["reserve"] = p["extra"]
        _check(before != after and before in lines and after in lines)
        panel, weights = r["panel"], r["weights"]
        _check(isinstance(members, (tuple, list)) and len(members) in (0, 2, 3)
               and all(isinstance(s, str) for s in members))
        focus = tuple(sorted(members))
        _check(type(both_in_back) is bool and (not both_in_back or len(focus) == 2))
        lookup = {tuple(g["members"]): g for g in r["groups"]}
        _check(not focus or focus in lookup)
        for change in changes:
            _check(tuple(sorted(change["members"])) in lookup)
        active = [i for i, w in enumerate(weights) if w]
        a, b = (lines[name]["outcomes"] for name in (before, after))
        standard = [lines[k]["outcomes"] for k in _STANDARD if k in lines]

        def matching(group, backs=False):
            wanted = set(group)
            return [i for i, t in enumerate(panel) if wanted.issubset(t[1:] if backs else t)]

        visible = matching(focus, both_in_back)
        disabled = focus and (lookup[focus]["excluded"] or lookup[focus]["weight"] == 0)
        shown = [] if disabled else [i for i in visible if weights[i]]
        detail = (_scope(lookup[focus], shown, len(visible), standard, a, b) if focus else None)
        summary = []
        assignments = iter(p["answers"])
        for g in lookup.values():
            indices = matching(g["members"])
            summary.append(_scope(g, [i for i in indices if weights[i]], len(indices), standard, a, b))
            if len(g["members"]) == 2:
                summary[-1].update(roles=_roles(panel, g, weights, a, b), answers=next(assignments))
                if plan and before == "base":
                    original = plans[0]["results"][0]["outcomes"]
                    summary[-1]["roster_roles"] = _roles(panel, g, weights, original, a)
        records = []
        for i in shown:
            codes = {name: line["outcomes"][i] for name, line in lines.items()}
            wins = [name for name, code in codes.items() if code == "W"]
            # The existing S02 and S05 three columns are results[0,1,3].
            displayed_lost = all(codes[k] == "L" for k in ("base", "other", "other_hold"))
            records.append(dict(index=i, opponent=panel[i], codes=codes,
                other_wins=[n for n in wins if n not in (before, after)],
                displayed_lost=displayed_lost,
                unlisted_wins=[k for k in ("reserve", "base_hold") if k in wins],
                rescued=a[i] == "L" and b[i] == "W", lost=a[i] == "W" and b[i] in "LD",
                remedy_from_base=p["remedies"][i]))
        by_lead = []
        for lead in sorted({t[0] for t in panel}):
            targets = [i for i in shown if panel[i][0] == lead]
            if targets:
                by_lead.append(dict(lead=lead, before=groups._record(a, targets),
                                    after=groups._record(b, targets),
                                    difference=field.delta(a, b, indices=targets)))
        tested = sum(any(c != "?" for c in line) for line in standard)
        complete = sum(all(c in "WLD" for c in line) for line in standard)
        coverage = dict(own_possible=60, own_scheduled=len(standard), own_with_result=tested,
                        own_unchecked=60-tested, own_complete=complete, opponent_possible=60,
                        opponent_with_result=sum(any(l[i] != "?" for l in standard) for i in range(60)),
                        opponent_complete=sum(all(l[i] in "WLD" for l in standard) for i in range(60)),
                        active=len(active), scope=len(visible), shown=len(shown))
        choices = []
        for k in (*_STANDARD, *_HOLD):
            if k in lines:
                line = lines[k]["outcomes"]
                choices.append(dict(key=k, order=lines[k]["order"], policy="save_shield" if k in _HOLD else "standard",
                                    overall=groups._record(line, active), focus=groups._record(line, shown),
                                    all_rows=groups._record(line, range(60))))
        return dict(context=meta, plan=plan, before=before, after=after, coverage=coverage, choices=choices,
                    focus_review=detail,
                    members=list(focus), both_in_back=both_in_back, groups=summary, by_lead=by_lead,
                    overall_delta=field.delta(a, b, indices=active), focus_delta=field.delta(a, b, indices=shown),
                    rows=records, exposure=r["exposure"], total_weight=r["total_weight"],
                    static_complete=not r["missing_static"], temporary=bool(changes))


def projection(result, request, *, run_key, selection):
    """Build display metadata for the selected opponent from a server-owned snapshot."""
    _check(isinstance(selection, dict) and set(selection) == {
        "field", "revision", "match", "foe", "version"})
    args = dict(run_key=run_key, field_id=selection["field"], match=selection["match"])
    root, area, panel, _ = _target(result, request, **args)
    _check(selection["version"] == root["calculation_version"]
           and type(selection["revision"]) is type(area["revision"])
           and selection["revision"] == area["revision"] and selection["foe"] == panel["foe"])
    review = prepare(root, request, **args)
    view = review.compare(current=context(root, request, **args))
    pairs = [{key: group[key] for key in (
        "members", "registered", "selected", "locked", "manual",
        "static_known", "static_signal", "active")}
        for group in view["groups"] if len(group["members"]) == 2]
    _check(len(pairs) == 15)
    for pair, group in zip(pairs, (g for g in view["groups"] if len(g["members"]) == 2), strict=True):
        pair["roles"] = [{k: role[k] for k in ("lead", "raw", "active")} for role in group["roles"]]
        pair["answers"] = group["answers"]
    # Policies on the same trio share a static table, not a new selection.

    return dict(pairs=pairs, shield_splits=groups.TWO_ALLOCATIONS, active=[row["index"] for row in view["rows"]],
                unchecked=view["coverage"]["own_unchecked"],
                hypothetical=view["context"]["hypothesis"])
