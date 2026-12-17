"""Read-only, owner-scoped event evidence and canonical provider projection."""
from collections import defaultdict
import json
import re

from pvpoke_tournament_ai import MAX_REPORT_BYTES, REPORT_SCHEMA_EVENT, _atom, _json, _owner, digest, SPECIES
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import EVENT_ID, ID, FIELDS, RosterCatalog, _stored_game
from pvpoke_tournament_rehearsal import _snapshot

SCHEMA = REPORT_SCHEMA_EVENT
PREPARE = "prepare-event-analysis"
RUN = "run-event-vertex-review"
MAX_GAMES = 256
MOVE = re.compile(r"[A-Z0-9_]{1,100}\Z")


def _ids(own, catalog):
    if type(own) is not list or len(own) != 6:
        raise Denied("invalid_own_party", 400)
    result = []
    for value in own:
        if value is None:
            result.append(None)
            continue
        if type(value) is str:
            value = dict(species=value, fast=None, charged1=None, charged2=None)
        if not _member(value, catalog):
            raise Denied("invalid_own_party", 400)
        result.append(dict(value))
    return result


def _member(value, catalog):
    if type(value) is not dict or set(value) != set(FIELDS) or not _atom(value["species"], SPECIES):
        return False
    if any(m is not None and not _atom(m, MOVE) for k, m in value.items() if k != "species"):
        return False
    if value["charged1"] is not None and value["charged1"] == value["charged2"]:
        return False
    if catalog is None:
        return True
    row = catalog.get(value["species"])
    return type(row) is dict and all(m is None or m in row.get("fastMoves" if k == "fast" else "chargedMoves", ())
                                      for k, m in value.items() if k != "species")


def _sample(rows):
    return dict(games=len(rows), wins=sum(m["outcome"] == "win" for m in rows),
                losses=sum(m["outcome"] == "loss" for m in rows), draws=sum(m["outcome"] == "draw" for m in rows),
                outcome_unknown=sum(m["outcome"] is None for m in rows), lead_known=sum(m["lead"] is not None for m in rows),
                trio_known=sum(len(m["selected"]) == 3 for m in rows))


def _frequencies(rosters, matches):
    buckets = defaultdict(lambda: dict(eligible=0, lead_known=0, lead_seen=0, trio_known=0, trio_seen=0, partial_seen=0))
    for row in matches:
        full = len(row["selected"]) == 3
        for species in rosters[row["roster"]]:
            f = buckets[species]
            f["eligible"] += 1
            f["lead_known"] += row["lead"] is not None
            f["lead_seen"] += species == row["lead"]
            f["trio_known"] += full
            f["trio_seen"] += full and species in row["selected"]
            f["partial_seen"] += not full and species in row["selected"]
    return [dict(species=sid, **bucket) for sid, bucket in sorted(buckets.items())]


def valid_report(report, catalog=None):
    if type(report) is not dict or set(report) != {"schema","own","opponents","observations","analysis"} or report["schema"] != SCHEMA:
        return False
    if report["analysis"] != {"static":None,"dynamic":None}:
        return False
    try:
        if _ids(report["own"], catalog) != report["own"]:
            return False
    except Denied:
        return False
    opponents = report["opponents"]
    if type(opponents) is not list or not 1 <= len(opponents) <= MAX_GAMES:
        return False
    rosters = {}
    for i, item in enumerate(opponents, 1):
        if (type(item) is not dict or set(item) != {"id","slots"} or item["id"] != f"R{i:03d}"
                or type(item["slots"]) is not list or len(item["slots"]) != 6 or not all(_member(x, catalog) for x in item["slots"])):
            return False
        members = {s["species"] for s in item["slots"]}
        if len(members) != 6:
            return False
        rosters[item["id"]] = members
    obs = report["observations"]
    if type(obs) is not dict or set(obs) != {"matches","sample","frequencies"}:
        return False
    matches = obs["matches"]
    if type(matches) is not list or not 1 <= len(matches) <= MAX_GAMES:
        return False
    series_scopes, series_slots, seen = {}, set(), set()
    for i, row in enumerate(matches, 1):
        if (type(row) is not dict or set(row) != {"id","roster","series","game","lead","bench","selected","outcome"}
                or row["id"] != f"M{i:03d}" or type(row["roster"]) is not str or row["roster"] not in rosters
                or row["outcome"] not in (None,"win","loss","draw")
                or type(row["bench"]) is not list or len(row["bench"]) != 2 or type(row["selected"]) is not list
                or not all(_atom(v,SPECIES) for v in row["selected"])):
            return False
        seen.add(row["roster"])
        if row["series"] is not None:
            if not _atom(row["series"], re.compile(r"S[0-9]{3}\Z")) or series_scopes.setdefault(row["series"],row["roster"]) != row["roster"]:
                return False
            if row["series"] != f"S{list(series_scopes).index(row['series'])+1:03d}":
                return False
        if row["game"] is not None:
            if row["series"] is None or type(row["game"]) is not int or not 1 <= row["game"] <= 3 or (row["series"],row["game"]) in series_slots:
                return False
            series_slots.add((row["series"],row["game"]))
        explicit = [v for v in [row["lead"],*row["bench"]] if v is not None]
        if (not all(_atom(v,SPECIES) for v in explicit) or len(set(explicit)) != len(explicit)
                or row["selected"] != sorted(set(row["selected"])) or len(row["selected"]) > 3
                or not set(row["selected"]) <= rosters[row["roster"]]
                or (row["selected"] != sorted(explicit) and (explicit or len(row["selected"]) != 3))):
            return False
    return obs["sample"] == _sample(matches) and obs["frequencies"] == _frequencies(rosters,matches)


def prepare(registry, actor, *, event_id, own, opponent_id=None):
    owner = _owner(actor)
    if not _atom(event_id, EVENT_ID) or (opponent_id is not None and not _atom(opponent_id,ID)):
        raise Denied("invalid_tournament_event",400)
    event_meta=None
    extra_rosters=[]
    with _snapshot(registry) as db:
        if db is None:
            raise Denied("tournament_event_not_found",404)
        # A single consistent read. Both joins are scoped to the authenticated owner
        # and explicit event membership, never a user label or display order.
        rows = db.execute("""SELECT r.opponent,o.name,r.id,r.slots,s.id,g.game,g.record,0 status
          FROM tournament_games_v1 g JOIN tournament_series_v1 s ON s.owner=g.owner AND s.id=g.series
          JOIN tournament_rosters_v1 r ON r.owner=s.owner AND r.id=s.roster
          JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
          WHERE g.owner=? AND (? IS NULL OR r.opponent=?) AND EXISTS (
             SELECT 1 FROM tournament_series_import_labels_v1 l WHERE l.owner=s.owner AND l.series_id=s.id AND l.roster=s.roster AND l.event=?)
          UNION ALL
          SELECT r.opponent,o.name,r.id,r.slots,NULL,NULL,u.record,1 status
          FROM tournament_unassigned_games_v1 u JOIN tournament_rosters_v1 r ON r.owner=u.owner AND r.id=u.roster
          JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
          WHERE u.owner=? AND (? IS NULL OR r.opponent=?)
          AND CASE WHEN json_valid(u.record) THEN json_extract(u.record,'$.event') END=?
          ORDER BY 1,3,8,5,6,7 LIMIT ?""",
          (owner,opponent_id,opponent_id,event_id,owner,opponent_id,opponent_id,event_id,MAX_GAMES+1)).fetchall()
        tables={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "tournament_workflow_events_v1" in tables:
            event_meta=db.execute("SELECT name,happened_on FROM tournament_workflow_events_v1 WHERE owner=? AND event_id=?",
                                  (owner,event_id)).fetchone()
        if "tournament_workflow_event_rosters_v1" in tables:
            extra_rosters=db.execute("""SELECT r.opponent,o.name,r.id,r.slots
                FROM tournament_workflow_event_rosters_v1 b JOIN tournament_rosters_v1 r ON r.owner=b.owner AND r.id=b.roster
                JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
                WHERE b.owner=? AND b.event_id=? AND (? IS NULL OR r.opponent=?) ORDER BY r.opponent,r.id LIMIT ?""",
                (owner,event_id,opponent_id,opponent_id,MAX_GAMES+1)).fetchall()
    if not rows:
        raise Denied("tournament_event_not_found",404)
    if len(rows) > MAX_GAMES:
        raise Denied("tournament_event_too_large",422)
    catalog = RosterCatalog(registry.load_catalog())
    own = _ids(own,catalog.species)
    groups, series, matches, ignored = {}, {}, [], 0
    for oid,name,rid,slots_json,sid,game,raw,unassigned in rows:
        try:
            slots=json.loads(slots_json)
            checked=catalog.roster(slots)
            if checked != slots:
                raise ValueError()
            record=json.loads(raw)
            if unassigned:
                if set(record)-{"lead","bench","outcome","observed_picks","observed_source","source_match","event","series","series_id","game"}:
                    raise ValueError()
                record={k:v for k,v in record.items() if k not in {"event","series","series_id","game"}}
            record=_stored_game(record)
        except (ValueError,TypeError,KeyError,AttributeError):
            ignored+=1
            continue
        g=groups.setdefault(rid,dict(id=f"R{len(groups)+1:03d}",opponent_id=oid,roster_id=rid,name=name,
                                      slots=checked,matches=[]))
        series_alias=None if sid is None else series.setdefault((rid,sid),f"S{len(series)+1:03d}")
        def species(index):
            return checked[index]["species"] if index is not None else None
        lead=species(record["lead"])
        bench=[species(i) for i in record["bench"]]
        picked=sorted(species(i) for i in record["observed_picks"]) if "observed_picks" in record else sorted(v for v in [lead,*bench] if v)
        match=dict(id=f"M{len(matches)+1:03d}",roster=g["id"],series=series_alias,game=game,lead=lead,bench=bench,
                   selected=picked,outcome=record["outcome"])
        matches.append(match)
        g["matches"].append(match)
    if len({r[2] for r in extra_rosters}|set(groups))>MAX_GAMES:
        raise Denied("tournament_event_too_large",422)
    for oid,name,rid,slots_json in extra_rosters:
        if rid in groups:
            continue
        try:
            slots=json.loads(slots_json)
            if catalog.roster(slots)!=slots:
                raise ValueError()
        except (ValueError,TypeError,KeyError,AttributeError):
            ignored+=1
            continue
        groups[rid]=dict(id=f"R{len(groups)+1:03d}",opponent_id=oid,roster_id=rid,name=name,slots=slots,matches=[])
    if not matches:
        raise Denied("unverified_tournament_records",422)
    rosters={g["id"]:{s["species"] for s in g["slots"]} for g in groups.values()}
    frequencies=_frequencies(rosters,matches)
    summary=dict(**_sample(matches), opponents=len({g["opponent_id"] for g in groups.values()}), roster_versions=len(groups),
                 unverified=ignored, unassigned=sum(m["series"] is None for m in matches), frequencies=frequencies,
                 result_scope="saved_event_observations_not_win_probability")
    report=dict(schema=SCHEMA,own=own,opponents=[
                    dict(id=g["id"],slots=[{k:s[k] for k in FIELDS} for s in g["slots"]]) for g in groups.values()],
                observations=dict(matches=matches,sample=_sample(matches),frequencies=frequencies),
                analysis=dict(static=None,dynamic=None))
    if not valid_report(report,catalog.species):
        raise Denied("unverified_tournament_records",422)
    practice=[]
    for g in groups.values():
        sample=_sample(g["matches"])
        losing=[m for m in g["matches"] if m["outcome"]=="loss"]
        g["sample"]=sample
        if not losing:
            continue
        match=min(losing,key=lambda m:(m["lead"] is None,-len(m["selected"]),m["id"]))
        ready=all(s["fast"] and s["charged1"] and
                  (s["charged2"] or len(set(catalog.species[s["species"]].get("chargedMoves",())))==1) for s in g["slots"])
        practice.append(dict(source="registered_observation_not_simulation",opponent_id=g["opponent_id"],roster_id=g["roster_id"],
          opponent_members=[{k:s[k] for k in FIELDS} for s in g["slots"]], sample=sample,
          opponent_lead=match["lead"],opponent_bench_unordered=match["bench"],opponent_selected_unordered=match["selected"],
          evidence_id=match["id"],selection_practice_ready=ready,dynamic_status="uncomputed",dynamic_reason="opponent_order_or_ivs_not_observed"))
    practice.sort(key=lambda p:(-p["sample"]["losses"],p["evidence_id"]))
    return dict(report=report,summary=summary,groups=list(groups.values()),practice=practice,
                event=dict(event_id=event_id,name=event_meta[0] if event_meta else None,date=event_meta[1] if event_meta else None),
                digest=digest([event_id,opponent_id,[(g["opponent_id"],g["roster_id"],g["slots"]) for g in groups.values()],ignored,report]),
                vertex_eligible=not ignored and len(_json(report)) <= MAX_REPORT_BYTES)
