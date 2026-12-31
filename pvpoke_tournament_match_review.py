"""Review a saved match without changing imported observations or paid analysis."""
from contextlib import closing
from dataclasses import replace
import json
import re

from pvpoke_tournament_ai import digest
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_event_analysis import _ids, _list_slots, _read_game, _records, _role_view, _selected
from pvpoke_tournament_registry import RosterCatalog, _game, _json, _keys


def _review(db, owner, row):
    slots = _list_slots(row.slots)
    if not slots:
        raise Denied("unverified_tournament_records", 422)

    def public(item):
        try:
            game = _read_game(item)
        except (ValueError, TypeError, KeyError, AttributeError):
            game = None
        event = db.execute(
            "SELECT name,happened_on FROM tournament_workflow_events_v1 WHERE owner=? AND event_id=?",
            (owner, item.event),
        ).fetchone()
        ref = item.ref(owner)
        saved = db.execute(
            """SELECT ref,snapshot FROM tournament_match_reflections_v1
               WHERE owner=? AND record_id=? ORDER BY (ref=?) DESC,rowid DESC LIMIT 1""",
            (owner, ref[:40], ref),
        ).fetchone()
        links = json.loads(item.materials)

        def linked(kind):
            if kind not in links:
                return None
            value = db.execute(
                "SELECT CASE WHEN kind='roles' THEN content ELSE summary END FROM tournament_materials_v1 WHERE owner=? AND kind=? AND id=?",
                (owner, kind, links[kind]),
            ).fetchone()
            data = json.loads(value[0]) if value else None
            if kind == "roles" and value is not None:
                return _role_view(data, [slot["species"] for slot in slots])
            return data

        return dict(ref=ref, review_slot=digest(["role-copy", ref]), game=item.game, set_number=item.set_number, round_label=item.round_label,
                    played_on=item.played_on, event_name=event[0] if event else None,
                    event_date=event[1] if event else None, observation=game,
                    own=json.loads(item.own) if item.own else None,
                    saved=dict(current=saved[0] == ref, **json.loads(saved[1])) if saved else None,
                    practice=linked("practice"), roles=linked("roles"))

    siblings = [row] if row.series is None else _records(db, owner, rosters=[row.roster], series=row.series, limit=3)
    return dict(name=row.name, roster_id=row.roster, slots=slots,
                series=row.series is not None, series_id=row.series, matches=[public(item) for item in siblings])


def _correct(db, registry, owner, ref, args):
    game = _game(args["lead"], args["bench"], args["outcome"])
    own = args["own"]
    if own is not None:
        if not isinstance(own, list) or len(own) != 3 or not all(isinstance(x, dict) for x in own):
            raise Denied("invalid_own_party", 400)
        own = _ids([*own, None, None, None], RosterCatalog(registry.load_catalog()).species)[:3]
        if len({m["species"] for m in own}) != 3:
            raise Denied("invalid_own_party", 400)
        own = _json(own)
    prior = db.execute(
        "SELECT body,own,applied_ref FROM tournament_match_edits_v1 WHERE owner=? AND base_ref=?", (owner, ref),
    ).fetchone()
    if prior:
        old = json.loads(prior[0])
        if _game(old["lead"], old["bench"], old["outcome"]) == game and prior[1] == own:
            # A lost response can be replayed while its result is current.
            # Another correction or a link change invalidates the old result.
            _selected(db, owner, [prior[2]])
            return {"ref": prior[2]}
        raise Denied("stale_input", 409)
    row, = _selected(db, owner, [ref])
    if row.series is None:
        raise Denied("match_not_in_series", 422)
    observed = _read_game(row)
    if "observed_picks" in observed:
        if game["lead"] is not None or game["bench"] != [None, None]:
            raise Denied("linked_match_selection", 422)
        game.update({k: observed[k] for k in ("observed_picks", "observed_source", "source_match", "display_order", "own_pgtm") if k in observed})
    if game == observed and own == row.own:
        return {"ref": ref}
    body = _json(game)
    updated = replace(row, raw=body, own=own, edit_ref=ref).ref(owner)
    db.execute("INSERT INTO tournament_match_edits_v1 VALUES (?,?,?,?,?,?,?)",
               (owner, row.roster, row.source, ref, body, own, updated))
    return {"ref": updated}


def request(registry, owner, args, op):
    fields = {
        "read-match-review": ("ref",),
        "correct-match-review": ("ref", "lead", "bench", "outcome", "own"),
        "save-match-reflection": ("ref", "refs"),
    }
    _keys(args, fields[op], ("analysis_id",) if op == "save-match-reflection" else ())
    ref = args["ref"]
    if not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9_-]{64}", ref):
        raise Denied("invalid_input", 400)
    if not registry.history.path.exists():
        raise Denied("registry_not_found", 404)
    with closing(registry._db()) as db, db:
        db.execute("BEGIN" if op == "read-match-review" else "BEGIN IMMEDIATE")
        if op == "correct-match-review":
            return _correct(db, registry, owner, ref, args)
        row, = _selected(db, owner, [ref])
        packet = _review(db, owner, row)
        if op == "read-match-review":
            return packet
        target_refs = args["refs"]
        by_ref = {item["ref"]: item for item in packet["matches"]}
        if (not isinstance(target_refs,list) or not 1 <= len(target_refs) <= 3
                or not all(isinstance(x,str) and x in by_ref for x in target_refs)
                or len(set(target_refs)) != len(target_refs) or ref not in target_refs):
            raise Denied("stale_input", 409)
        observations = [{k: item[k] for k in ("game", "observation", "own")}
                        for item in packet["matches"] if item["ref"] in target_refs]
        analysis_id = args.get("analysis_id")
        result = None
        if analysis_id is not None:
            if not isinstance(analysis_id,str) or not re.fullmatch(r"[0-9a-f]{32}",analysis_id):
                raise Denied("invalid_input", 400)
            saved = db.execute("SELECT result FROM analyses WHERE owner=? AND id=?", (owner, analysis_id)).fetchone()
            if not saved:
                raise Denied("history_not_found", 404)
            history = json.loads(saved[0])
            verified = history.get("verified_record_refs", [])
            if sorted(verified) != sorted(target_refs):
                raise Denied("stale_input", 409)
            result = dict(analysis=history["analysis"], calculations=history["calculations"],
                          match_numbers={m["id"]:by_ref[r]["game"] for m,r in zip(history["observations"],verified,strict=True)})
        snapshot = _json(dict(matches=observations, game=row.game, result=result,
                              species=[slot["species"] for slot in packet["slots"]]))
        db.execute(
            """INSERT INTO tournament_match_reflections_v1 VALUES (?,?,?,?)
               ON CONFLICT(owner,record_id,ref) DO UPDATE SET snapshot=excluded.snapshot
               WHERE snapshot<>excluded.snapshot""",
            (owner, ref[:40], ref, snapshot),
        )
        return {"saved": True}


# These are the user's own notes about their choice. Simulated or tournament
# win/loss data never enters this count.
SELECTION_REASONS = ("missed_backline", "overcommitted", "no_win_plan", "lured", "shared_weakness")


def selection_reflection(registry, owner, args, *, save):
    _keys(args, ("own","ruleset","stats",*(("id","reason","picks","opponents") if save else ())))
    species = RosterCatalog(registry.load_catalog()).species
    own = _ids(args["own"], species)
    if not all(own) or len({row["species"] for row in own}) != 6:
        raise Denied("invalid_own_party",400)
    stats = args["stats"]
    if (not isinstance(args["ruleset"],str) or not re.fullmatch(r"[a-z0-9-]{2,48}",args["ruleset"])
        or not isinstance(stats,list) or len(stats)!=6 or not all(
            isinstance(row,list) and len(row)==4 and all(
                x is None or (type(x) in (int,float) and 0<=x<=100) for x in row
            ) for row in stats
        )):
        raise Denied("invalid_input",400)
    context = digest([own,args["ruleset"],stats])
    if not save and not registry.history.path.exists():
        return {"counts": {}}
    with closing(registry._db()) as db, db:
        if save:
            ident, reason, picks = args["id"], args["reason"], args["picks"]
            opponents = _ids(args["opponents"],species)
            if (not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{32}",ident)
                or reason not in SELECTION_REASONS or not all(opponents)
                or not isinstance(picks,list) or len(picks)!=3
                or not all(type(i) is int and 0<=i<6 for i in picks) or len(set(picks))!=3):
                raise Denied("invalid_input",400)
            db.execute("BEGIN IMMEDIATE")
            value = (context,reason,_json(picks),_json(opponents))
            prior = db.execute("""SELECT context,reason,picks,opponents
                 FROM tournament_selection_reflections_v1 WHERE owner=? AND id=?""",(owner,ident)).fetchone()
            if prior is not None and prior != value:
                raise Denied("stale_input",409)
            if prior is None:
                if db.execute("SELECT count(*) FROM tournament_selection_reflections_v1 WHERE owner=?",(owner,)).fetchone()[0]>=512:
                    raise Denied("history_full",409)
                db.execute("INSERT INTO tournament_selection_reflections_v1 VALUES (?,?,?,?,?,?)",(owner,ident,*value))
        counts = dict(db.execute("""SELECT reason,count(*) FROM tournament_selection_reflections_v1
                                  WHERE owner=? AND context=? GROUP BY reason""",(owner,context)))
        return {"counts":counts}
