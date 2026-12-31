"""Paired, retrospective BO3 descriptions. No prediction or external requests."""
from collections import Counter, defaultdict
import json
from datetime import date
from math import sqrt
import re

from pvpoke_tournament_ai import digest
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_event_analysis import _list_slots, _read_game, _selected, _snapshot

CHANGES = ("same", "lead", "same_set", "swap1", "swap2", "swap3", "unknown")
TAGS = ("ABB", "XAB", "ACC", "stable", "back", "lure", "counter_lure", "counter_lead", "adapt")
VIEWS = ("winner", "loser")


def _marker(video, seconds):
    return (type(video) is str and re.fullmatch(r"[A-Za-z0-9_-]{11}", video)
            and type(seconds) is int and 0 <= seconds < 86400)


def validate_note(value):
    """A game owns all its references. Extra feeds never create a new observation."""
    fields = {"video_id", "seconds", "region", "own", "enemy"}
    if (type(value) is not dict or not fields <= value.keys() <= fields | {"sources", "appearance", "no_video"}
            or type(value.get("no_video", False)) is not bool
            or (value.get("no_video") and value["video_id"] is not None)
            or value["region"] not in ("domestic", "overseas", "unknown")
            or (value["video_id"] is None) != (value["seconds"] is None)):
        raise Denied("invalid_input", 400)
    if value["video_id"] is not None and not _marker(value["video_id"], value["seconds"]):
        raise Denied("invalid_input", 400)
    seen = {value["video_id"]}
    sources = value.get("sources", [])
    if type(sources) is not list or (sources and value["video_id"] is None):
        raise Denied("invalid_input", 400)
    for s in sources:
        if (type(s) is not dict or set(s) != {"video_id", "seconds", "outcome", "matched"}
                or not _marker(s["video_id"], s["seconds"]) or s["video_id"] in seen
                or s["outcome"] not in (None, "win", "loss", "draw") or type(s["matched"]) is not bool):
            raise Denied("invalid_input", 400)
        seen.add(s["video_id"])
    appearance = value.get("appearance", {})
    if (type(appearance) is not dict or not appearance.keys() <= {"own","enemy"}
            or (appearance and value["video_id"] is None)):
        raise Denied("invalid_input", 400)
    for order in appearance.values():
        if type(order) is not list or len(order) != 3:
            raise Denied("invalid_input", 400)
        known = [pick for pick in order if pick is not None]
        if not known or any(type(pick) is not str or not pick for pick in known) or len(set(known)) != len(known):
            raise Denied("invalid_input", 400)
    for key in ("own", "enemy"):
        tags = value[key]
        if type(tags) is dict:
            if not tags or any(k not in TAGS or type(v) is not bool for k, v in tags.items()):
                raise Denied("invalid_input", 400)
            continue
        if tags is not None and (type(tags) is not list or len(tags) > len(TAGS)
                                 or not all(tag in TAGS for tag in tags) or len(set(tags)) != len(tags)):
            raise Denied("invalid_input", 400)
    return value


def video_sources(note):
    if not note or not note["video_id"]:
        return []
    main = dict(video_id=note["video_id"], seconds=note["seconds"])
    if note.get("appearance"):
        main["appearance"] = note["appearance"]
    return [main, *note.get("sources", [])]


def _source_conflict(games):
    # Two broadcasts can start at different times. Confirm the same play by
    # hand, then check chronological order within each feed independently.
    previous = {}
    for game in games:
        outcome = game["outcome"]
        for side, order in (game["note"] or {}).get("appearance", {}).items():
            lead = game[side]["lead"]
            if lead and (order[0] not in (None,lead) or lead in order[1:]):
                return "source_order"
        for source in video_sources(game["note"]):
            video, second = source["video_id"], source["seconds"]
            if not source.get("matched", True) or second <= previous.get(video, -1):
                return "source_time"
            previous[video] = second
            result = source.get("outcome")
            if result and outcome and result != outcome:
                return "source_outcome"
            outcome = outcome or result  # Compare feeds only. Never overwrite the recorded result.
    return None


def _rate(k, n, r):
    # Wilson score interval without continuity correction. N excludes unknowns.
    result = dict(k=k, n=n, r=r, u=r-n, rate=None, low=None, high=None,
                  worst=k/r if r else None, best=(k+r-n)/r if r else None)
    if n:
        z = 1.959963984540054
        center = k + z*z/2
        width = z * sqrt(k*(n-k)/n + z*z/4)
        result.update(rate=k/n, low=0 if not k else (center-width)/(n+z*z),
                      high=1 if k == n else (center+width)/(n+z*z))
    return result


def _team(slots, picks, lead=None):
    ids = [slots[i]["species"] for i in picks if i is not None]
    if not all(type(s) is str and s for s in ids) or len(set(ids)) != len(ids):
        raise ValueError()
    return dict(lead=slots[lead]["species"] if lead is not None else None, picks=sorted(ids))


def basis(rows, number):
    # Earlier choices can change the meaning of a later counter-pick. Material
    # and event links do not change what was played.
    return digest([[r.game, r.slots, r.raw, r.own] for r in rows if r.game <= number])


def _teams(row):
    raw = _read_game(row)
    slots = _list_slots(row.slots)
    if not slots:
        raise ValueError()
    enemy = _team(slots, raw.get("observed_picks", [raw["lead"], *raw["bench"]]), raw["lead"])
    pgtm = raw.get("own_pgtm", {})
    own = (_team(json.loads(row.own), range(3), 0) if row.own else
           _team(pgtm.get("slots"), pgtm.get("picks", [])))
    return raw, own, enemy


def validate_appearance(row, note):
    if note.get("appearance"):
        _, own, enemy = _teams(row)
        for side, order in note["appearance"].items():
            team = own if side == "own" else enemy
            if any(pick is not None and pick not in team["picks"] for pick in order):
                raise Denied("invalid_input", 400)


def require_video_allowed(db, owner, row):
    """A missing bookmark is not a declaration that the game was not recorded."""
    key = json.loads(row.materials).get("bo3")
    if key:
        item = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND kind='bo3' AND id=?",
                          (owner, key)).fetchone()
        if not item or json.loads(item[0])["note"].get("no_video"):
            raise Denied("source_review_required", 409)


def _game(db, owner, row, rows):
    raw, own, enemy = _teams(row)
    key = json.loads(row.materials).get("bo3")
    note, stale, history = None, False, []
    context = basis(rows, row.game)
    if key:
        item = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND kind='bo3' AND id=?",
                          (owner, key)).fetchone()
        if not item:
            raise ValueError()
        stored = json.loads(item[0])
        note = validate_note(stored["note"])
        history = stored.get("source_history", [])
        for side in ("own", "enemy"):
            # Legacy checked boxes prove positives, not review of other boxes.
            # An empty confirmed list was the explicit "none" option.
            tags = note[side]
            if type(tags) is list:
                note[side] = {tag: True for tag in tags} if tags else dict.fromkeys(TAGS, False)
        if stored["basis"] != context:
            stale = note["own"] is not None or note["enemy"] is not None or bool(note.get("appearance"))
            note.update(own=None, enemy=None)
            note.pop("appearance", None)
        else:
            # Explicit first appearances affect only this retrospective view.
            # Neither PGTM display order nor two visible reserves imply a lead.
            for side, order in note.get("appearance", {}).items():
                team = own if side == "own" else enemy
                if not team["lead"] and order[0]:
                    team.update(lead=order[0], lead_source="video_review")
    return dict(ref=row.ref(owner), game=row.game, own=own, enemy=enemy, outcome=raw["outcome"],
                note=note, source_history=history, stale=stale, basis=context, source="pgtm" if "source_match" in raw else "registry",
                corrected=row.edit_ref is not None)


def _delta(a, b):
    if not a or not b or len(a["picks"]) != 3 or len(b["picks"]) != 3:
        return None
    return len(set(b["picks"]) - set(a["picks"]))


def _transition(first, previous, current, side):
    a, b = previous[side], current and current[side]
    delta = _delta(a, b)
    lead = "unknown"
    if b and a["lead"] and b["lead"]:
        lead = "kept" if a["lead"] == b["lead"] else "changed"
    elif b and (delta == 3 or any(x["lead"] and len(y["picks"]) == 3 and x["lead"] not in y["picks"]
                                   for x, y in ((a, b), (b, a)))):
        lead = "changed"  # Logical exclusion, never assign an unseen lead.
    change = "unknown"
    if delta:
        change = "swap" + str(delta)
    elif delta == 0:
        change = {"kept": "same", "changed": "lead", "unknown": "same_set"}[lead]
    restored = None
    if previous is not first:
        # Returning requires one common G1/G3 trio different from G2. Even
        # partial G1/G3 can force that only common trio to be exactly G2.
        original = first[side]
        common = set(original["picks"]) | set(b["picks"] if b else [])
        if len(common) > 3 or (len(common) == 3 and common == set(a["picks"])):
            restored = False
        elif _delta(original, b) == 0 and len(set(a["picks"]) | common) > 3:
            restored = True
    # Conservative upper bounds on categories compatible with partial observations.
    possible = [change]
    if change == "same_set":
        # The trio is known, but either lead choice is still possible. Keep
        # the observation separate without counting it against either choice.
        possible.extend(("same", "lead"))
    elif change == "unknown":
        left, right = set(a["picks"]), set(b["picks"] if b else [])
        minimum, maximum = max(0, len(left | right)-3), 3-len(left & right)
        possible = ["swap"+str(i) for i in range(max(1, minimum), maximum+1)]
        if not minimum:
            if lead != "changed":
                possible.append("same")
            if lead != "kept":
                possible.append("lead")
            if lead == "unknown":
                possible.append("same_set")
    return dict(change=change, possible=possible, lead=lead, delta=delta, restored=restored,
                tags=(current and current["note"] or {}).get(side))


def _winning_side(game):
    return {"win": "own", "loss": "enemy", "draw": "draw"}.get(game and game["outcome"])


def _series(games):
    index = {g["game"]: g for g in games}
    first, second, third = (index.get(i) for i in (1, 2, 3))
    winner, next_winner = _winning_side(first), _winning_side(second)
    if first and first["outcome"] == "draw":
        return None, "draw"
    if not winner:
        return None, "g1_missing"
    if third and next_winner == winner:
        return None, "after_sweep"
    if third and not next_winner:
        return None, "unresolved_g2"
    tied = next_winner in ("own", "enemy") and next_winner != winner
    final = _winning_side(third) if tied else next_winner
    if next_winner == "draw":
        # A third game can complete two wins after a draw. It was not played
        # from 1-1, so it never enters the deciding-game cohort.
        last = _winning_side(third)
        final = last if last in (winner, None) else "draw"
    item = dict(games=games, g1=winner, final=final)
    for stage, previous, current in (("g2", first, second), ("g3", second, third)):
        if stage == "g3" and not tied:
            continue
        item[stage] = dict(result=_winning_side(current))
        for view in VIEWS:
            side = winner if view == "winner" else ("enemy" if winner == "own" else "own")
            item[stage][view] = _transition(first, previous, current, side)
    return item, None


def _sensitivity(decisions, membership):
    """Range after omitting one opponent/event at a time, never a confidence interval."""
    groups = defaultdict(list)
    for index, won in decisions:
        key = membership[index]
        if key is None:
            return None  # Do not invent independent events for undated/unattached sets.
        groups[key].append(won)
    if len(groups) < 2:
        return None
    k = sum(won for _, won in decisions)
    rates = [(k-sum(group))/(len(decisions)-len(group)) for group in groups.values()]
    return dict(groups=len(groups), low=min(rates), high=max(rates))


def _summary(sets, stage, membership):
    sample = [s for s in sets if stage in s]
    total = len(sample)

    def metric(decisions, eligible, *, draws=0):
        k = sum(hit for _, hit in decisions)
        result = _rate(k, len(decisions), eligible)
        result["draws"] = draws
        for field, keys in membership.items():
            spread = _sensitivity(decisions, keys)
            if spread:
                result[field] = spread
        return result

    def row(view, subset, known=None):
        def wins(final):
            decisions, draws = [], 0
            for s in subset:
                outcome = s["final"] if final else s[stage]["result"]
                if outcome == "draw":
                    draws += 1
                elif outcome is not None:
                    won = (outcome == s["g1"]) == (view == "winner")
                    decisions.append((s["index"], won))
            return metric(decisions, len(subset)-draws, draws=draws)

        frequency = None
        if known is not None:
            matches = {s["index"] for s in subset}
            trials = [(s["index"], s["index"] in matches) for s in known]
            frequency = metric(trials, total)
        return dict(count=len(subset), frequency=frequency, win=wins(False), final=wins(True))

    pairs = defaultdict(list)
    for s in sample:
        pairs[tuple(s[stage][v]["change"] for v in VIEWS)].append(s)
    def identifiable(condition):
        # Denominators are specific to the question. A known contradiction
        # on either side is a definite negative, even if the other is missing.
        if "unknown" in condition.values():
            return None
        return [s for s in sample if all(s[stage][v]["change"] == k for v, k in condition.items())
                or any(k not in s[stage][v]["possible"] for v, k in condition.items())]

    summary = dict(pairs=[])
    for key, items in sorted(pairs.items()):
        known = identifiable(dict(zip(VIEWS, key)))
        summary["pairs"].append(dict(changes=key, **{v: row(v, items, known) for v in VIEWS}))
    for view in VIEWS:
        rows = {key: row(view, [s for s in sample if s[stage][view]["change"] == key],
                         identifiable({view: key})) for key in CHANGES}
        if stage == "g3":
            rows["return"] = row(view, [s for s in sample if s[stage][view]["restored"]],
                                 [s for s in sample if s[stage][view]["restored"] is not None])
        labels = {}
        for tag in TAGS:
            tagged = [s for s in sample if tag in (s[stage][view]["tags"] or {})]
            yes = [s for s in tagged if s[stage][view]["tags"][tag]]
            no = [s for s in tagged if not s[stage][view]["tags"][tag]]
            labels[tag] = dict(row(view, yes, tagged), negative=row(view, no))
        leads_known = [s for s in sample if s[stage][view]["lead"] != "unknown"]
        leads = {key: row(view, [s for s in sample if s[stage][view]["lead"] == key],
                          leads_known if key != "unknown" else None) for key in ("kept", "changed", "unknown")}
        summary[view] = dict(overall=row(view, sample, sample), rows=rows, labels=labels, leads=leads)
    summary["draws"] = sum(g["outcome"] == "draw" for s in sample for g in s["games"]
                           if g["game"] == (2 if stage == "g2" else 3))
    return summary


def report(registry, owner, refs, region=None, start=None, end=None):
    try:
        for bound in (start, end):
            if bound is not None and date.fromisoformat(bound).isoformat() != bound:
                raise ValueError()
        if start and end and start > end:
            raise ValueError()
    except (ValueError, TypeError):
        raise Denied("invalid_input", 400) from None
    if region not in (None, "domestic", "overseas", "unknown"):
        raise Denied("invalid_input", 400)
    grouped = defaultdict(list)
    excluded, events, opponents = Counter(), Counter(), Counter()
    sets, unassigned, no_event = [], 0, 0
    candidates, markers, conflicts = {}, Counter(), []
    membership = dict(by_event=[], by_opponent=[])
    with _snapshot(registry) as db:
        for row in _selected(db, owner, refs):
            if row.series is None:
                unassigned += 1
            else:
                grouped[row.series].append(row)
        # A clipped selection must not turn a known deciding game into a missing one.
        sizes = dict(db.execute("""SELECT series,count(*) FROM tournament_games_v1
                     WHERE owner=? AND series IN (SELECT value FROM json_each(?)) GROUP BY series""",
                                (owner, json.dumps(list(grouped)))))
        dates = dict(db.execute("SELECT event_id,happened_on FROM tournament_workflow_events_v1 WHERE owner=?",
                                (owner,))) if db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='tournament_workflow_events_v1'").fetchone() else {}
        for series, rows in grouped.items():
            if sizes[series] != len(rows):
                excluded["partial"] += 1
                continue
            if len({r.event for r in rows}) != 1:
                excluded["mixed_event"] += 1
                continue
            try:
                games = [_game(db, owner, r, rows) for r in rows]
            except (ValueError, TypeError, KeyError, IndexError, AttributeError, Denied):
                excluded["invalid"] += 1
                continue
            item, reason = _series(games)
            if reason:
                excluded[reason] += 1
                continue
            keys = [(s["video_id"], s["seconds"]) for g in games for s in video_sources(g["note"])]
            markers.update(keys)
            candidates[series] = (item, keys)
        for series, (item, keys) in candidates.items():
            regions = {g["note"]["region"] for g in item["games"] if g["note"]} - {"unknown"}
            item["region"] = next(iter(regions)) if len(regions) == 1 else "unknown"
            conflict = "duplicate_time" if any(markers[k] > 1 for k in keys) else _source_conflict(item["games"])
            if conflict:
                item["conflict"] = conflict
                conflicts.append(item)
                excluded[conflict] += 1
                continue
            if region and region != item["region"]:
                excluded["region"] += 1
                continue
            rows = grouped[series]
            day = rows[0].played_on or dates.get(rows[0].event)
            if (start or end) and not day:
                excluded["undated"] += 1
                continue
            if (start and day < start) or (end and day > end):
                excluded["date"] += 1
                continue
            item["day"] = day
            item["index"] = len(sets)
            membership["by_event"].append(rows[0].event)
            membership["by_opponent"].append(rows[0].opponent)
            sets.append(item)
            if rows[0].event:
                events[rows[0].event] += 1
            else:
                no_event += 1
            opponents[rows[0].opponent] += 1
    return dict(sets=sets, conflicts=conflicts, unassigned=unassigned, excluded=dict(excluded),
                events=len(events), no_event=no_event, opponents=len(opponents),
                g2=_summary(sets, "g2", membership), g3=_summary(sets, "g3", membership))
