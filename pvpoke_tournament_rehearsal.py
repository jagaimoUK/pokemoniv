"""Observed rehearsal inputs from explicit tournament membership; no AI or writes."""
from collections import defaultdict
from contextlib import closing, contextmanager
import json
import sqlite3

from pvpoke_tournament_ai import _owner
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import EVENT_ID, FIELDS, Invalid, RosterCatalog, _stored_game

MAX_EVENTS = 100
MAX_GAMES = 4096
MAX_TASKS = 3

UNASSIGNED_EVENT = "CASE WHEN json_valid(u.record) THEN json_extract(u.record, '$.event') END"
EVENTS = f"""
  SELECT event FROM tournament_series_import_labels_v1 WHERE owner=?
  UNION
  SELECT {UNASSIGNED_EVENT} AS event FROM tournament_unassigned_games_v1 u WHERE u.owner=?
"""


@contextmanager
def _snapshot(registry):
    """Do not use the registry's schema-creating connection for reads."""
    path = registry.history.path
    if path.is_symlink():
        raise Denied("registry_unavailable", 503)
    if not path.is_file():
        yield None
        return
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
            db.execute("BEGIN")
            tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'tournament_%_v1'")}
            if "tournament_series_import_labels_v1" not in tables:
                yield None
            else:
                yield db
    except (OSError, sqlite3.Error):
        raise Denied("registry_unavailable", 503) from None


def list_events(registry, actor):
    owner = _owner(actor)
    with _snapshot(registry) as db:
        if db is None:
            return {"event_ids": [], "has_more": False}
        ids = [key for key, in db.execute(
            f"SELECT event FROM ({EVENTS}) WHERE event IS NOT NULL ORDER BY event LIMIT ?",
            (owner, owner, MAX_EVENTS+1)) if type(key) is str and EVENT_ID.fullmatch(key)]
    return {"event_ids": ids[:MAX_EVENTS], "has_more": len(ids)>MAX_EVENTS}


def _sample(games):
    return {"games": len(games), "wins": sum(r["outcome"] == "win" for r in games),
            "losses": sum(r["outcome"] == "loss" for r in games),
            "draws": sum(r["outcome"] == "draw" for r in games),
            "outcome_unknown": sum(r["outcome"] is None for r in games),
            "result_known": sum(r["outcome"] is not None for r in games),
            "lead_known": sum(r["lead"] is not None for r in games),
            "trio_known": sum("observed_picks" in r or
                              (r["lead"] is not None and None not in r["bench"]) for r in games)}


def _aggregate(catalog, rows):
    games, rosters, groups, discarded = [], {}, defaultdict(list), 0
    for opponent, roster, slots, raw in rows:
        if roster not in rosters:
            try:
                stored = json.loads(slots)
                checked = catalog.roster(stored)
                if any(item["species"] != stored[i]["species"] for i,item in enumerate(checked)):
                    raise Invalid("stored form changed")
                rosters[roster] = [{k:slot[k] for k in FIELDS} for slot in checked]
            except (TypeError, ValueError, KeyError, AttributeError):
                rosters[roster] = None
        try:
            record = json.loads(raw)
            if rosters[roster] is None:
                raise ValueError
            checked = _stored_game(record)
        except (TypeError, ValueError, KeyError, AttributeError):
            discarded += 1
            continue
        games.append(checked)
        groups[(opponent, roster)].append(checked)
    ranked = sorted(groups, key=lambda key: (-_sample(groups[key])["losses"], -len(groups[key]), key))
    tasks = []
    for opponent, roster in ranked:
        group = groups[(opponent, roster)]
        evidence = _sample(group)
        if evidence["losses"] == 0:
            continue
        slots = rosters[roster]
        by_pattern = defaultdict(list)
        for game in group:
            by_pattern[(game["lead"], tuple(game["bench"]), tuple(game.get("observed_picks", ())))].append(game)
        # Prefer a documented loss with a known lead, not the slot display order.
        losing = [k for k, records in by_pattern.items() if any(r["outcome"]=="loss" for r in records)]
        pattern = min(losing, key=lambda k: (k[0] is None,
          -sum(r["outcome"]=="loss" for r in by_pattern[k]), -sum(i is not None for i in k[1]),
          -len(k[2]), tuple(6 if i is None else i for i in (k[0], *k[1])), k[2]))
        def species(i):
            return slots[i]["species"] if i is not None else None
        suggestion = {"source": "registered_observation_not_simulation", "opponent_id": opponent,
            "roster_id": roster, "opponent_members": slots, "sample": evidence,
            "opponent_lead": species(pattern[0]), "opponent_bench_unordered": [species(i) for i in pattern[1]],
            "pattern_sample": _sample(by_pattern[pattern]), "bench_order": "unknown",
            "selection_practice_ready": all(slot["fast"] and slot["charged1"] and
                (slot["charged2"] or len(set(catalog.species[slot["species"]].get("chargedMoves", ()))) == 1)
                for slot in slots),
            "dynamic_status": "uncomputed", "dynamic_reason": "opponent_order_or_ivs_not_observed"}
        if pattern[2]:
            suggestion["opponent_selected_unordered"] = [species(i) for i in pattern[2]]
        tasks.append(suggestion)
        if len(tasks) == MAX_TASKS:
            break
    return {"sample": _sample(games), "unverified": discarded, "tasks": tasks,
            "verified_roster_versions": len(groups), "verified_opponents": len({k[0] for k in groups})}


def read_event(registry, actor, event_id):
    owner = _owner(actor)
    if type(event_id) is not str or not EVENT_ID.fullmatch(event_id):
        raise Denied("invalid_tournament_event", 400)
    with _snapshot(registry) as db:
        if db is None:
            raise Denied("tournament_event_not_found", 404)
        assigned = db.execute("""SELECT r.opponent,r.id,r.slots,g.record FROM tournament_games_v1 g
          JOIN tournament_series_v1 s ON s.owner=g.owner AND s.id=g.series
          JOIN tournament_rosters_v1 r ON r.owner=s.owner AND r.id=s.roster
          JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
          WHERE g.owner=? AND EXISTS (SELECT 1 FROM tournament_series_import_labels_v1 l
            WHERE l.owner=s.owner AND l.series_id=s.id AND l.roster=s.roster AND l.event=?)
          ORDER BY r.id,g.series,g.game LIMIT ?""", (owner, event_id, MAX_GAMES+1)).fetchall()
        unassigned = db.execute(f"""SELECT count(*) FROM tournament_unassigned_games_v1 u
          JOIN tournament_rosters_v1 r ON r.owner=u.owner AND r.id=u.roster
          JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
          WHERE u.owner=? AND {UNASSIGNED_EVENT}=?""", (owner,event_id)).fetchone()[0]
        if not assigned and not unassigned:
            raise Denied("tournament_event_not_found", 404)
    if len(assigned) > MAX_GAMES:
        raise Denied("tournament_event_too_large", 422)
    # Validate each saved roster against one current catalog, after closing the
    # read transaction. The previously captured SQLite rows are immutable.
    result = _aggregate(RosterCatalog(registry.load_catalog()), assigned) if assigned else dict(
        sample=_sample([]), unverified=0, tasks=[], verified_roster_versions=0, verified_opponents=0)
    return {"event_id": event_id, "identity_source": "registered_event_id",
            "unassigned_rows": unassigned, **result}
