"""Explicit GL preview for party building, registered opponents and saved scenarios."""
import json
import time
from itertools import chain, combinations, zip_longest
from collections import Counter

import pvpoke_party_core as core
import pvpoke_party_complement as complement
import pvpoke_party_counters as counters
import pvpoke_party_dynamic as dynamic
import pvpoke_party_strategy_report as report
from pvpoke_calculation_version import calculation_version
from pvpoke_mega import is_mega_form


def sample(rows, weights, limit):
    """Round-robin across forms, then moves. No dex-level elimination."""
    from pvpoke_party_pair_build import sample_ids
    by_id = {p["id"]:p for p in rows if not is_mega_form(p["species"])
             and not p["species"].startswith("minior")}
    groups = {k:p["species"] for k,p in by_id.items()}
    return [by_id[k] for k in sample_ids(by_id, weights, groups, limit)]


def code(cell):
    if cell["status"] != "completed":
        return "T" if cell.get("reason") == "timeout" else "?"
    return {dynamic.WIN:"W",dynamic.LOSS:"L",dynamic.DRAW:"D"}.get(cell["outcome"],"?")


def explain(rows):
    """Only mark a remedy for an observed loss and a verified win."""
    result = []
    for base, pick, policy, both, *other in zip(*rows, strict=True):
        if other:
            # Both alternate trios change only selection; neither may look at
            # the actual enemy trio when it is chosen.
            pick = next(k for k in "W?TDL" if k in (pick,*other))
        if base != "L":
            result.append("unknown" if base in "T?" else "other")
        elif pick == policy == "W":
            result.append("either")
        elif pick == "W":
            result.append("selection")
        elif policy == "W":
            result.append("policy")
        elif both == "W" and pick in "LD" and policy in "LD":
            result.append("both")
        elif all(v == "L" for v in (pick, policy, both)):
            result.append("remaining")
        elif "D" in (pick,policy,both) and all(v in "LD" for v in (pick,policy,both)):
            result.append("draw")
        else:
            result.append("unknown")
    return result


def delta(before, after, *, indices=None):
    pairs = list(zip(before,after,strict=True))
    selected = list(enumerate(pairs)) if indices is None else [(i, pairs[i]) for i in indices]
    return dict(common=sum(a in "WLD" and b in "WLD" for _,(a,b) in selected),
                improved=[i for i,(a,b) in selected if a in "LD" and b=="W"],
                worse=[i for i,(a,b) in selected if a=="W" and b in "LD"],
                draws_lost=[i for i,(a,b) in selected if a=="D" and b=="L"],
                unresolved=sum(a in "T?" or b in "T?" for _,(a,b) in selected))


def _practice_groups(panel, lines):
    if len(panel) != 60 or len(set(panel)) != 60 or not lines:
        return None
    groups = {}
    for i, order in enumerate(panel):
        groups.setdefault(order[0], []).append(i)
    if len(groups) != 6 or any(len(v) != 10 for v in groups.values()):
        return None
    return groups


def _practice_profile(groups, line):
    return [sum(line[i] == "W" for i in indices) for indices in groups.values()]


def _practice_improves(base, candidate, before, after):
    return (sum(after) > sum(before) and candidate.count("L") <= base.count("L")
            and min(after) >= min(before) and all(not a or b for a,b in zip(before,after)))


def practice_alternative(panel, lines):
    """One fixed standard-policy trio across every preview, never a per-row oracle."""
    groups = _practice_groups(panel, lines)
    if not groups:
        return None
    # Missing outcomes can mask reversals. Only describe complete comparisons.
    if any(len(line) != len(panel) or set(line) - set("WLD") for line in lines):
        return None
    base = _practice_profile(groups, lines[0])
    options = [(sorted(wins), sum(wins), -line.count("L"), -i)
               for i,line in enumerate(lines[1:], 1)
               if _practice_improves(lines[0], line, base, wins := _practice_profile(groups, line))]
    if not options:
        return None
    i = -max(options)[-1]
    return dict(index=i, difference=delta(lines[0],lines[i]), floor_before=min(base),
                floor_after=min(_practice_profile(groups, lines[i])))


def practice_references(panel, lines):
    """Report extra wins outside the guard, without treating a clock as a loss."""
    groups = _practice_groups(panel, lines)
    if not groups or len(lines[0]) != len(panel) or set(lines[0]) - set("WLDT"):
        return []
    base = lines[0]
    before = _practice_profile(groups, base)
    complete = all(len(line) == len(panel) and set(line) <= set("WLD") for line in lines)
    references = []
    for i, line in enumerate(lines[1:], 1):
        if len(line) != len(panel) or set(line) - set("WLDT"):
            continue
        after = _practice_profile(groups, line)
        # Even granting all clock finishes to the baseline, this line wins more.
        if sum(after) <= sum(before) + base.count("T"):
            continue
        if complete and _practice_improves(base, line, before, after):
            continue
        references.append(dict(index=i, difference=delta(base,line),
            clocks=[base.count("T"),line.count("T")],
            lead_drops=[dict(lead=k,before=a,after=b) for k,a,b in zip(groups,before,after)
                        if b < a]))
    return references


def fixed_order(before, after, order, cards):
    """Keep exact cards, then one-for-one same-species edits and a unique swap.

    A multi-species replacement has no implicit slot correspondence. Never
    invent one to manufacture a before/after result.
    """
    mapped = {k:k for k in before if k in after}
    for k in before:
        if k not in mapped:
            same = [a for a in after if a not in mapped.values()
                    and cards[k]["roster_clause_id"]==cards[a]["roster_clause_id"]]
            if len(same)==1:
                mapped[k] = same[0]
    if len(mapped)==5:
        a, = set(before)-set(mapped)
        b, = set(after)-set(mapped.values())
        mapped[a] = b
    return tuple(mapped[k] for k in order) if all(k in mapped for k in order) else None


def answer_changes(before, after, opponents, matrix):
    """Find verified losses and new sole answers at equal shields."""
    lost, sole = {}, {}
    for foe in dict.fromkeys(opponents):
        for n in range(3):
            def rating(card):
                return core.lookup(matrix, card, foe, (n, n))
            if any(rating(card) is None for card in set(before) | set(after)):
                continue
            winners = tuple(card for card in before if rating(card) > 500)
            remaining = tuple(card for card in after if rating(card) > 500)
            if winners and not remaining:
                lost.setdefault((foe, winners), []).append(n)
            elif len(winners) >= 2 and len(remaining) == 1:
                sole.setdefault((foe, winners, remaining[0]), []).append(n)
    return ([dict(target=q, members=list(keys), shields=s) for (q,keys),s in lost.items()],
            [dict(target=q, members=list(keys), sole=k, shields=s)
             for (q,keys,k),s in sole.items()])


def lost_answers(before, after, opponents, matrix):
    return answer_changes(before, after, opponents, matrix)[0]


def _schedule(teams, foe, public, matrix, cards, focus):
    """Freeze every choice before simulation, then pair all policies per opponent."""
    preview = [public[k] for k in foe]
    plans = [counters.plan(t, foe, [public[k] for k in t], preview, matrix, focus=focus)
             for t in teams]
    # Aggregate the danger rankings symmetrically. A union in insertion
    # order would discard every ranking after the first full list of 60.
    rankings = [{order: i for i,order in enumerate(p["enemy"])} for p in plans]
    def priority(order):
        positions = [rank[order] for rank in rankings]
        return min(positions), sum(positions), order
    threats = sorted(rankings[0], key=priority)
    # Rotate the lead before assigning a second backline to any lead.
    by_lead = {k: [] for k in sorted(foe)}
    for order in threats:
        by_lead[order[0]].append(order)
    panel = [o for group in zip(*by_lead.values(), strict=True) for o in group]
    for p in plans:
        tags = dict(zip(p.pop("enemy"), p["tags"], strict=True))
        p["tags"] = [tags[o] for o in panel]
        if len(p["choices"]) != 2:
            raise ValueError("比較可能な選出が不足しています")
    lines = [(p["choices"][index][1], policy) for policy in ("standard", "save_shield")
             for index in range(2) for p in plans]
    lines.extend((p["reserve"], "standard") for p in plans if p["reserve"])
    lost, sole = [], []
    if len(teams) == 2:
        order = fixed_order(teams[0], teams[1], plans[0]["choices"][0][1], cards)
        plans[1]["fixed_order"] = order
        if order:
            lines.append((order, "standard"))
        lost, sole = answer_changes(*teams, preview, matrix)
    lines = list(dict.fromkeys(lines))
    trials = [(ours, o, policy, "standard") for o in panel for ours, policy in lines]
    return dict(foe=foe, panel=panel, plans=plans, lost_answers=lost, sole_answers=sole), trials


def _summarize(match, cells):
    plans, panel = match["plans"], match["panel"]
    for p in plans:
        results = []
        for policy in ("standard","save_shield"):
            for label,ours in p["choices"]:
                outcomes = [cells[ours,o,policy,"standard"] for o in panel]
                results.append(dict(order=ours,role=label,policy=policy,**dynamic.tally(outcomes),
                                    outcomes="".join(map(code,outcomes)),
                                    traces=[report.trace(cell) for cell in outcomes]))
        p["results"] = results
        if p["reserve"]:
            extra = [cells[p["reserve"],o,"standard","standard"] for o in panel]
            text = "".join(map(code,extra))
            p["extra"] = dict(order=p["reserve"],outcomes=text,**dynamic.tally(extra))
        # A missing fifth line cannot establish an unresolved weakness.
        reserve = p["extra"]["outcomes"] if p["reserve"] else "?" * len(panel)
        p["remedies"] = explain([row["outcomes"] for row in results]+[reserve])
        p["steps"] = report.steps(results, p.get("extra"))
        p["difference"] = [delta(a["outcomes"],b["outcomes"])
                           for a,b in zip(plans[0]["results"],results)]
        if "extra" in p and "extra" in plans[0]:
            p["difference"].append(delta(plans[0]["extra"]["outcomes"],p["extra"]["outcomes"]))
        if p.get("fixed_order"):
            fixed = [cells[p["fixed_order"],o,"standard","standard"] for o in panel]
            text = "".join(map(code,fixed))
            p["fixed"] = dict(outcomes=text,**dynamic.tally(fixed),
                difference=delta(plans[0]["results"][0]["outcomes"],text))
        standard = results[:2] + ([p["extra"]] if "extra" in p else [])
        lines = [r["outcomes"] for r in standard]
        p["practice"] = practice_alternative(panel, lines)
        p["practice_references"] = practice_references(panel, lines)


def _protected_lines(panel, lines, analysis):
    """Keep the practice guard and flag disappearing responses to a whole core.

    These are comparisons of complete lines against the same active challenges.
    The current choice, raw weighted optimum and trade-offs remain available.
    """
    active = [i for i, w in enumerate(analysis["weights"]) if w]
    if not analysis["complete"] or analysis.get("missing_static"):
        return dict(index=None, alternatives=[])
    leads = {}
    for i in active:
        leads.setdefault(panel[i][0], []).append(i)
    profiles = [_practice_profile(leads, line) for line in lines]
    base = "".join(lines[0][i] for i in active)
    eligible = [0]
    alternatives = []
    for j, line in enumerate(lines[1:], 1):
        trial = "".join(line[i] for i in active)
        improves = _practice_improves(base, trial, profiles[0], profiles[j])
        lost = []
        for group in analysis["groups"]:
            if group["excluded"] or group["weight"] == 0:
                continue
            members = set(group["members"])
            indices = [i for i in active if members.issubset(panel[i])]
            if any(lines[0][i] == "W" for i in indices) and not any(line[i] == "W" for i in indices):
                lost.append(group["members"])
        if improves and not any(len(k) == 2 for k in lost):
            eligible.append(j)
        alternatives.append(dict(index=j, practice_improves=improves,
                                 floor=min(profiles[j]), lost_last_win=lost,
                                 difference=delta(lines[0], line, indices=active)))
    index = min(eligible, key=lambda i: (analysis["exposure"][i]["low"], -sum(profiles[i]), i))
    return dict(index=index, floor=min(profiles[0]), alternatives=alternatives)


def _roster_change(panel, comparisons):
    """Review an offered replacement using both teams' precommitted alternatives."""
    if len(comparisons) != 2:
        return None
    picks = [report["protected"]["index"] for report, _ in comparisons]
    if None in picks:
        return dict(indices=picks, index=None, reason="incomplete" if any(comparisons[0][0]["weights"]) else "excluded")
    base, _ = comparisons[0]
    rows = [lines[i] for (_, lines), i in zip(comparisons, picks, strict=True)]
    metrics = complement._compare(rows, base["weights"])
    guard = _protected_lines(panel, rows, dict(base, **metrics))
    return dict(indices=picks, exposure=metrics["exposure"], **guard)


def _score_complements(analyses):
    panel = analyses[0]["panel"]
    comparisons = [(analysis, analysis["lines"]) for analysis in analyses]
    complement.align(comparisons)
    for analysis, lines in comparisons:
        analysis["protected"] = _protected_lines(panel, lines, analysis)
    return _roster_change(panel, comparisons)


def reweight_complements(match, changes):
    """Apply one set of overrides to every roster in this frozen matchup."""
    analyses = [complement.reweight(plan["complements"], changes) for plan in match["plans"]]
    return dict(complements=analyses, complement_change=_score_complements(analyses))


def _complements(match, teams, cards, public, matrix, inputs, excluded):
    """Reuse the exact same simulations and public replicas as the field view."""
    forms = {k: cards[k]["species"] for k in match["foe"]}
    previews = {sid: public[k] for k, sid in forms.items()}
    panel = [tuple(forms[k] for k in row) for row in match["panel"]]
    previous = None
    analyses = []
    for plan, team in zip(match["plans"], teams, strict=True):
        standard = plan["results"][:2] + ([plan["extra"]] if plan.get("extra") else [])
        lines = [r["outcomes"] for r in standard]
        analysis = complement.analyze(
            team, previews, matrix, panel, [r["order"] for r in standard], lines,
            inputs=inputs, excluded=excluded, previous=previous,
            remaining=[i for i, why in enumerate(plan["remedies"]) if why == "remaining"])
        plan["complements"] = analysis
        analyses.append(analysis)
        if previous is None:
            previous = lines[0]
    change = _score_complements(analyses)
    if change is not None:
        match["complement_change"] = change


def evaluate_panels(builder, teams, panels, public, matrix, cards, master, deadline, focus=None,
                    *, progress=None):
    """Round-robin opposing rosters on one clock. Count overlapping trials only once."""
    matches, queues = [], []
    for foe, source in panels:
        match, trials = _schedule(teams, foe, public, matrix, cards, focus if source == "specified" else None)
        match["source"] = source
        matches.append(match)
        queues.append(trials)
    # One enemy trio and its paired options per roster, round-robin. Each queue
    # holds a constant number of options for each of the 60 opposing orders.
    blocks = []
    for match, queue in zip(matches, queues, strict=True):
        width = len(queue) // len(match["panel"])
        blocks.append([queue[i:i+width] for i in range(0, len(queue), width)])
    trials = list(dict.fromkeys(key for cycle in zip_longest(*blocks, fillvalue=())
                                for group in cycle for key in group))
    cells = {}
    executed = cached = 0
    def report_batch(batch, *_):
        # Native snapshots contain the current chunk, including cache hits.
        # Count each scheduled battle only once across overlapping panels.
        progress(dynamic.tally(list(chain(cells.values(), batch.values()))), len(trials))

    for start in range(0, len(trials), dynamic.CONSTRUCTION_LIMIT):
        if builder._cancel:
            raise ValueError("cancelled")
        chunk = trials[start:start + dynamic.CONSTRUCTION_LIMIT]
        batch, ran, reused, _, _ = dynamic._native(chunk, cards, master, deadline=deadline,
            cache=builder, cancelled=lambda:builder._cancel, construction=True,
            on_progress=report_batch if progress else None)
        cells.update(batch)
        executed += ran
        cached += reused
    for match, queue in zip(matches, queues, strict=True):
        match["pending"] = sum(cells[k].get("reason") in dynamic.RETRYABLE for k in queue)
        _summarize(match, cells)
        for team, plan in zip(teams, match["plans"], strict=True):
            plan["coverage"], plan["conflicts"] = report.coverage(team, match["foe"], public, matrix)
    # A worker can spend several turns on a row and still need to retry it.
    # Activity and cache hits are diagnostics, not disjoint result buckets.
    tally = dynamic.tally(cells.values())
    pending = sum(v.get("reason") in dynamic.RETRYABLE for v in cells.values())
    return matches, dict(executed=executed, cached=cached, unique=len(trials),
                         completed=tally["completed"], timeouts=tally["timeouts"], pending=pending,
                         unavailable=tally["other_uncomputed"]-pending)


def evaluate(builder, teams, foe, public, matrix, cards, master, deadline, focus=None):
    """Single-panel entry point for the offline audit."""
    matches, counts = evaluate_panels(builder, teams, [(foe, "specified")], public, matrix,
                                      cards, master, deadline, focus)
    return dict(matches[0], **counts)


def aggregate(fields):
    """Show downside separately. No implicit probability or loss for missing data."""
    values = []
    for field in fields:
        tests = [row["plans"][0]["results"][0] for row in field["matches"]]
        counts = {k:sum(t[k] for t in tests) for k in ("wins","losses","draws","uncomputed","requested")}
        counts["timeouts"] = sum(t.get("timeouts", 0) for t in tests)
        counts["other_uncomputed"] = counts["uncomputed"] - counts["timeouts"]
        total = counts["requested"]
        values.append(dict(**counts, low=counts["losses"]/total if total else None,
                           high=(counts["losses"]+counts["uncomputed"])/total if total else None))
    full = bool(values) and all(v["requested"] for v in values) and not any(
        result["uncomputed"] for field in fields for match in field["matches"]
        for plan in match["plans"] for result in plan["results"] + ([plan["extra"]] if "extra" in plan else []))
    for field,view in zip(fields,values):
        diffs = [m["plans"][1]["difference"][0] for m in field["matches"] if len(m["plans"])>1]
        if diffs:
            view["compared"] = dict(common=sum(d["common"] for d in diffs),
                improved=sum(len(d["improved"]) for d in diffs),
                worse=sum(len(d["worse"]) for d in diffs),draws_lost=sum(len(d["draws_lost"]) for d in diffs),
                unresolved=sum(d["unresolved"] for d in diffs))
    # Evaluate the same precommitted primary policy against every lineup.
    resolved = regressions = remaining = 0
    compared = all(len(m["plans"]) == 2 for f in fields for m in f["matches"])
    if compared:
        for field in fields:
            for m in field["matches"]:
                a,b = m["plans"]
                for i,why in enumerate(a["remedies"]):
                    if why=="remaining":
                        remaining += 1
                        resolved += b["results"][0]["outcomes"][i]=="W"
                regressions += sum(len(d["worse"])+len(d["draws_lost"]) for d in b["difference"])
    fixed_lost = 0
    unavailable = 0
    if compared:
        for field in fields:
            for m in field["matches"]:
                second = m["plans"][1]
                if "fixed_order" in second and not second.get("fixed"):
                    unavailable += 1
                if second.get("fixed"):
                    diff = second["fixed"]["difference"]
                    fixed_lost += len(diff["worse"])+len(diff["draws_lost"])
                    if diff["unresolved"]:
                        full = False
    def answer_count(key):
        return sum(len(scope.get(key, [])) for field in fields for scope in (field,*field["matches"]))
    lost, sole = answer_count("lost_answers"), answer_count("sole_answers")
    status = ("single" if not compared else "lost_answer" if lost else "incomplete" if not full else
              "regressed" if regressions or fixed_lost else "unmapped" if unavailable else
              "candidate" if resolved else "no_gain")
    return dict(environments=values, complete=full,
                comparison=dict(status=status,lost_answers=lost,sole_answers=sole,resolved=resolved,remaining=remaining,
                                regressions=regressions,fixed_lost=fixed_lost,unmapped=unavailable),
                worst=max(v["low"] for v in values) if full else None)


def run(builder, args, jid, *, pool, locked, indices, meta, weights, enemy, version, engine,
        catalog, species, cpms, work, inventory):
    from pvpoke_party_pair_build import propose
    if args.get("ruleset","cp1500-lv50") != "cp1500-lv50" or args.get("mega_rules"):
        raise ValueError("補完と選出の詳細比較は通常スーパーリーグ専用です")
    if args.get("opponent_hypotheses"):
        raise ValueError("追加技仮説の比較は通常の分析で行ってください。後続の対策では相手の技を伏せます")
    if not dynamic.battle.enabled():
        raise ValueError("3対3が無効のため詳細比較は未計算です")
    master = json.loads((engine.DATA/"gamemaster.json").read_bytes())
    moves = {m["moveId"]:m for m in master["moves"]}
    build = args["mode"]=="build"
    if any(is_mega_form(p["species"]) or p["species"].startswith("minior") for p in pool+enemy):
        raise ValueError("メガ・メテノはこの比較では未対応です")
    records = args.get("_resolved_scenarios")
    # The normal response stays identical to main. Even an empty list is an
    # explicit request for the optional per-group report. A completed report
    # can also be inspected later, using its existing coverage and outcomes.
    group_inputs = (complement.group_inputs(args["complement_groups"], species)
                    if "complement_groups" in args else None)
    if args.get("scenario_refs") is not None and not records:
        raise ValueError("保存版を取得できませんでした")
    if records and (build or len(records)!=3):
        raise ValueError("3環境の比較には自分の6体を入力してください")
    def norm(rows):
        return builder._normalize(rows,catalog,species,cpms,engine,"比較対象")
    cards, public, matrix = {}, {}, {}
    def register(rows):
        cards.update({p["id"]:p for p in rows})
        return [p["id"] for p in rows]
    def calculate(left,right):
        nonlocal matrix
        if builder._cancel:
            raise ValueError("cancelled")
        matrix,_ = builder._matrix(jid,[cards[k] for k in dict.fromkeys(left)],
            [cards[k] for k in dict.fromkeys(right)],version,engine,work,
            enemy_ids=set(),full_conditions=True,known=matrix)

    replicas = {}
    def reveal(ids):
        for k in ids:
            sid = cards[k]["species"]
            if sid not in replicas:
                row = builder._default_member_row(sid,catalog)
                if row["charged2"] == row["charged1"]:
                    row["charged2"] = ""
                replicas[sid] = register(norm([row]))[0]
            public[k] = replicas[sid]
        return [public[k] for k in ids]

    ids = register(pool)
    fixed = dict(zip(indices,locked,strict=True))
    if len(fixed)!=len(locked) or len({cards[k]["roster_clause_id"] for k in locked})!=len(locked):
        raise ValueError("固定枠に同種が含まれています")
    teams, origins, fields = [], [], []
    def add(team,source,pairs=()):
        if any(set(row)==set(team) for row in teams):
            return
        if len(team)!=6 or len({cards[k]["roster_clause_id"] for k in team})!=6:
            raise ValueError("同種重複または6体不足です")
        restored = builder._restore_build_slots(team,fixed) if build else list(team)
        if set(restored)!=set(team) or len(restored)!=6 or any(restored[i]!=k for i,k in fixed.items()):
            raise ValueError("固定枠を維持した6体にできません")
        teams.append(restored)
        origins.append(dict(source=source,pairs=pairs))
    if not build:
        add(ids,"input")
        previous = args.get("comparison_members")
        if previous is not None:
            if not isinstance(previous,list) or len(previous)!=6:
                raise ValueError("比較先の6体を確認してください")
            other = norm(previous)
            if any(is_mega_form(p["species"]) or p["species"].startswith("minior") for p in other):
                raise ValueError("比較先に未対応の姿があります")
            add(register(other),"comparison")
    target = register(enemy)
    pair_slots = args.get("watch_backs")
    watched = None
    if pair_slots is not None:
        if (not isinstance(pair_slots,list) or len(pair_slots)!=2 or
                any(type(i) is not int or not 0<=i<len(target) for i in pair_slots)
                or pair_slots[0]==pair_slots[1]):
            raise ValueError("相手6体から異なる後続候補2体を指定してください")
        watched = reveal([target[i] for i in pair_slots])
    started = time.monotonic()
    environments = records or [None]
    for index, env in enumerate(environments):
        if env:
            meta = builder._unique(norm(env["rows"]))
            weights = core.weight_rows(meta,{p["species"]:p["weight"] for p in env["rows"]})
            meta = [p for p in meta if weights[p["id"]]>0]
        candidates = sample(meta,weights,48)
        active = [p for p in candidates if dynamic._supported(p,species,moves)]
        if len({p["roster_clause_id"] for p in active}) < 6 and not enemy:
            raise ValueError("動的比較に対応したメタが6種に足りません")
        targets = register(candidates)
        totals = Counter()
        for p in meta:
            totals[p["species"]] += weights[p["id"]]
        if candidates:
            weights = core.weight_rows(candidates, totals)
        groups = {p["id"]:p["species"] for p in candidates}
        if not targets:
            raise ValueError("メタに通常スーパーリーグの候補がありません")
        area = register(sample(active,weights,16))
        if len({cards[k]["roster_clause_id"] for k in area})<6:
            area = register(active)
        calculate(area,targets)
        if build:
            calculate(ids,targets)
        clause = {k:p["roster_clause_id"] for k,p in cards.items()}
        def proposals(src,locks=(),count=3):
            if len({clause[k] for k in src})<6:
                return []
            return propose(src,targets,matrix,weights,list(locks),clause,limit=count,groups=groups)
        generated = proposals(area)
        if build:
            choices = proposals(ids,locked)
            if not choices:
                raise ValueError("固定と候補を満たす補完6体を作れません")
            def add_proposal(p, source):
                n = len(teams)
                add(p["roster"],source,p["pairs"])
                if len(teams)>n:
                    origins[-1].update({key:p[key] for key in ("stages","shared_shields","search","missing_cells")})
            add_proposal(choices[0],"pairs")
            # Counter-build for a forecast ABB using only the opposing public six.
            focus = target or (generated[0]["roster"] if generated else [])
            if focus:
                pub = reveal(focus)
                calculate(ids,pub)
                public_ours = reveal(teams[0])
                calculate(pub,public_ours)
                forecast = counters.templates(pub,public_ours,matrix)
                against,lead,back = counters.prediction(forecast,pub,watched)
                acc = counters.counters(ids,back,pub,matrix,clause=clause,fixed=locked,expected_lead=lead)
                if acc:
                    acc["against"] = against
                    pins = list(dict.fromkeys([*locked,*acc["order"]]))
                    if len(pins)<=6:
                        for proposal in proposals(ids,pins,1):
                            add_proposal(proposal,"ACC" if against in ("ABB","specified") else "reply")
                            if len(teams)>1:
                                origins[-1]["counter"] = acc
            for p in choices[1:]:
                if len(teams)>=2:
                    break
                add_proposal(p,"pairs")
        panels = []
        def include(row,source):
            if row and not any(set(g)==set(row) for g,_ in panels):
                panels.append((list(row),source))
        include(target,"specified")
        for p in generated[:2]:
            include(p["roster"],"meta")
        if area:
            for team in teams:
                public_team = reveal(team)
                calculate(area,public_team)
                # Two members which simultaneously pressure the same preview.
                pair = max((p for p in combinations(area,2) if clause[p[0]]!=clause[p[1]]),
                    key=lambda ab:sum(min(matrix[k,q,(s,s)] for k in ab)
                                  for q in public_team for s in range(3)),default=None)
                if pair:
                    for p in proposals(area,pair,1):
                        include(p["roster"],"pressure")
        if not panels:
            raise ValueError("比較できる相手6体がありません")
        if len(teams)==1 and build:
            origins[0]["only"] = True
        left = list(dict.fromkeys(k for team in teams for k in team))
        right = list(dict.fromkeys(k for foe,_ in panels for k in foe))
        view_left, view_right = reveal(left), reveal(right)
        calculate(left,[*targets,*view_right])
        calculate(right,view_left)
        calculate(view_left,view_right)
        calculate(view_right,view_left)
        lost, sole = [], []
        if len(teams) == 2:
            # The panel checks cover their replicas. Check the remaining meta variants once.
            extra_targets = [k for k in targets if k not in set(view_right)]
            lost, sole = answer_changes(*teams, extra_targets, matrix)
        # Apply a wall limit to each environment; unstarted trials stay unknown.
        deadline = time.monotonic()+dynamic.CONSTRUCTION_SECONDS
        last_update = None
        def progress(counts, total):
            nonlocal last_update
            now = time.monotonic()
            if last_update is not None and now - last_update < 1:
                return
            last_update = now
            done, clocks = counts["completed"], counts["timeouts"]
            # Report this environment's actual trials, not a time estimate.
            message = (f"環境 {index + 1}/{len(environments)}　3対3を検証中　"
                       f"全{total}戦のうち決着・引分 {done}戦、時計終了 {clocks}戦")
            builder._record(jid, "running", dict(progress=min(99, 100*(done+clocks)//total),
                                                  message=message))

        matches, counts = evaluate_panels(builder, teams, panels, public, matrix, cards, master,
                                          deadline, watched, progress=progress if jid else None)
        if group_inputs is not None:
            source_weights = ({p["species"]: p["weight"] for p in env["rows"]} if env else
                              args.get("group_weights") or {})
            excluded = {sid for sid, weight in source_weights.items() if weight == 0}
            for match in matches:
                _complements(match, teams, cards, public, matrix, group_inputs, excluded)
        fields.append(dict(id=env["id"] if env else "selected",revision=env["revision"] if env else None,
            matches=matches, trials=counts,lost_answers=lost,sole_answers=sole,
            meta_total=len(meta),meta_used=len(targets),eligible=len(active),
            shadow_meta=sum(p["species"].endswith("_shadow") for p in meta)))
    if builder._cancel:
        raise ValueError("cancelled")
    if calculation_version(engine.DATA)!=version:
        raise ValueError("計算中にデータが更新されました。再計算してください")
    return dict(kind="strategic_preview",teams=teams,origins=origins,fields=fields,
        calculation_version=version,full_teams=not build,
        aggregate=aggregate(fields),labels=builder._labels_for(cards.values()),
        scoped_seconds=round(time.monotonic()-started,3),inventory=inventory,source=args.get("build_source"),
        count=len(ids),shadows=sum(k["species"].endswith("_shadow") for k in pool))
