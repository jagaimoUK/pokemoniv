"""Owner-scoped record snapshots and canonical event projection."""
from collections import defaultdict
from dataclasses import dataclass, replace
import base64
from contextlib import closing
import hmac
import json
import os
from pathlib import Path
import re

from pvpoke_tactical_replay_eligibility import NATIVE_SCHEMA, assess_past_replay, inspect_past_replay
from pvpoke_tournament_ai import MAX_REPORT_BYTES, REDACT_TOKEN, REPORT_SCHEMA_EVENT, _atom, _json, _owner, digest, server_actor, SPECIES
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_history import validate_alias
from pvpoke_tournament_registry import EVENT_ID, ID, FIELDS, RosterCatalog, _stored_game
from pvpoke_tournament_rehearsal import _snapshot

SCHEMA = REPORT_SCHEMA_EVENT
PREPARE = "prepare-event-analysis"
RUN = "run-event-vertex-review"
RUN_RECORDS = "run-record-vertex-review"
MAX_GAMES = 256
MOVE = re.compile(r"[A-Z0-9_]{1,100}\Z")
EXACT_RESUME_SCHEMA = "tournament-exact-resume-v1"
EXACT_RESUME_REQUIRED = (
    "owner_scope",
    "data_version_ids",
    "turn",
    "hp",
    "energy",
    "shields",
    "switch_clock",
    "seed",
    "legal_actions",
    "events",
)
_REPLAY_FIELD_MAP = {
    "actions": "legal_actions",
    "clock": "switch_clock",
    "engine_provenance": "data_version_ids",
}


def assess_exact_resume(
    owner,
    record,
    *,
    trusted_checkpoint=None,
    checkpoint_owner=None,
    engine_revision=None,
    game_data_sha256=None,
    gamemaster=None,
):
    """Gate exact mid-battle resume on one owner, data/engine versions, and full legal state."""
    def reject(status, missing=(), reusable_replay_id=None):
        ordered = [k for k in EXACT_RESUME_REQUIRED if k in missing]
        return {
            "schema": EXACT_RESUME_SCHEMA,
            "eligible": False,
            "status": status,
            "missing": ordered,
            "fallback": "from_start_practice_only",
            "reusable_replay_id": reusable_replay_id,
        }

    if not _atom(owner, REDACT_TOKEN):
        return reject("owner_mismatch", ("owner_scope",))
    if trusted_checkpoint is not None:
        if (
            type(checkpoint_owner) is not str
            or not _atom(checkpoint_owner, REDACT_TOKEN)
            or not hmac.compare_digest(owner, checkpoint_owner)
        ):
            return reject("owner_mismatch", ("owner_scope",))

    base = inspect_past_replay(record, trusted_checkpoint=trusted_checkpoint, engine_revision=engine_revision)
    if trusted_checkpoint is None:
        return reject(base.status, EXACT_RESUME_REQUIRED[1:] if base.status == "missing_data" else ())

    missing = {_REPLAY_FIELD_MAP.get(k, k) for k in base.missing}
    history = trusted_checkpoint.get("history") if type(trusted_checkpoint) is dict else None
    invalid_shields = False
    missing_seed_only = False
    missing_shields_only = False
    if type(history) is dict:
        if history.get("seed") is None:
            missing.add("seed")
            missing_seed_only = True
        if history.get("starting_shields") is None:
            missing.add("shields")
            missing_shields_only = (
                history.get("initial_conditions") == [[], []]
                and "studied_entry" not in history
            )
        state = history.get("state")
        if type(state) is dict:
            sides = state.get("sides")
            if sides is None or (type(sides) is list and len(sides) < 2):
                missing.add("shields")
            elif type(sides) is list and len(sides) == 2:
                for side in sides:
                    if type(side) is dict:
                        sh = side.get("shields")
                        if sh is None:
                            missing.add("shields")
                        elif type(sh) is not int or not 0 <= sh <= 2:
                            invalid_shields = True
        if (
            engine_revision is None
            or trusted_checkpoint.get("engine_revision") is None
            or history.get("game_data_sha256") is None
        ):
            missing.add("data_version_ids")
    elif engine_revision is None:
        missing.add("data_version_ids")

    if base.status == "ready":
        if invalid_shields:
            return reject("invalid_checkpoint", missing)
        if missing:
            return reject("missing_data", missing)
        if game_data_sha256 is not None and (
            type(game_data_sha256) is not str or history.get("game_data_sha256") != game_data_sha256
        ):
            return reject("version_mismatch", ("data_version_ids",))
        if gamemaster is None:
            return reject("verification_unavailable", ("legal_actions",))
        verified = assess_past_replay(
            record,
            trusted_checkpoint=trusted_checkpoint,
            gamemaster=gamemaster,
            engine_revision=engine_revision,
        )
        if verified.status == "verified_native_exact":
            return {
                "schema": EXACT_RESUME_SCHEMA,
                "eligible": True,
                "status": "verified_native_exact",
                "missing": [],
                "fallback": "exact_resume_available",
                "reusable_replay_id": record["battle_id"],
            }
        extra = set(missing)
        if verified.status == "version_mismatch":
            extra.add("data_version_ids")
        elif verified.status == "verification_unavailable":
            extra.add("legal_actions")
        return reject(verified.status, extra)

    status = base.status
    if status == "version_mismatch":
        missing.add("data_version_ids")
    elif status == "invalid_checkpoint" and missing_seed_only and not base.missing and not invalid_shields:
        if (
            type(history) is dict
            and history.get("schema") == NATIVE_SCHEMA
            and type(history.get("handoff")) is dict
            and "result" in history
            and type(history.get("horizon")) is int
            and 1 <= history["horizon"] <= 500
        ):
            status = "missing_data"
    elif status == "unsupported_checkpoint" and missing_shields_only and not base.missing and not invalid_shields:
        status = "missing_data"
    return reject(status, missing)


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
    analysis = report["analysis"]
    if type(analysis) is not dict or set(analysis) != {"static", "dynamic"} or analysis["dynamic"] is not None:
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
    if analysis["static"] is not None:
        from pvpoke_tournament_cp_projection import has_calculation, valid_fact
        if not valid_fact(analysis["static"], report["own"], rosters) or not has_calculation(analysis["static"]):
            return False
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


@dataclass(frozen=True)
class _Record:
    opponent: str
    name: str
    roster: str
    slots: str
    series: str | None
    game: int | None
    raw: str
    source: str
    event: str | None
    revision: str | None
    set_number: int | None
    round_label: str | None
    played_on: str | None
    materials: str
    edit_ref: str | None
    own: str | None

    def ref(self, owner):
        # 64 URL-safe characters, including the roster index. 256 references
        # plus own party fit the existing gateway limit. Never trust the index.
        # 30 bytes of immutable identity = 40 base64 characters, then the version.
        identity = digest([owner, self.roster, self.source])[:28]
        version_fields = [identity, self.slots, self.raw, self.event, self.revision]
        if self.edit_ref is not None:
            version_fields.extend((self.edit_ref, self.own))
        version = digest(version_fields)[:36]
        return base64.urlsafe_b64encode(bytes.fromhex(self.roster + identity + version)).decode("ascii")

    def next_revision(self, ref, event):
        return digest([ref, event, self.slots, self.raw])


def _records(db, owner, *, event=None, opponent=None, rosters=None, offset=0, limit=MAX_GAMES+1, events_only=False, unassigned_only=False, series=None):
    """One effective relationship per original game, even before the first write.

    An explicit NULL overrides an imported event. A missing relation inherits it.
    The source key is scoped by owner and immutable roster in both namespaces.
    """
    tables = {t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    relation = "tournament_record_events_v1" in tables
    effective = "CASE WHEN b.revision IS NULL THEN g.original ELSE b.event_id END" if relation else "g.original"
    details = "tournament_workflow_series_details_v1" in tables
    edited = "tournament_match_edits_v1" in tables
    links = """(SELECT json_group_object(m.kind,m.material_id) FROM tournament_record_materials_v1 m
               WHERE m.owner=r.owner AND m.roster=r.id AND m.source_key=g.source AND m.material_id IS NOT NULL
            )""" if "tournament_record_materials_v1" in tables else "'{}'"
    bindings = dict(owner=owner, event=event, opponent=opponent, limit=limit, offset=offset, series=series,
                    unassigned_only=unassigned_only,
                    rosters=json.dumps(rosters) if rosters else None)
    sql = f"""
        WITH games AS (
          SELECT s.roster,s.id series,g.game,g.record,'bo3:'||s.id||':'||g.game source,
                 l.event original,coalesce(l.source_num,s.source_num) number,s.rowid seq
          FROM tournament_games_v1 g JOIN tournament_series_v1 s ON s.owner=g.owner AND s.id=g.series
          LEFT JOIN tournament_series_import_labels_v1 l ON l.owner=s.owner AND l.roster=s.roster AND l.series_id=s.id
          WHERE g.owner=:owner
          UNION ALL
          SELECT u.roster,NULL,NULL,u.record,'unordered:'||u.record_key,
                 CASE WHEN json_valid(u.record) THEN json_extract(u.record,'$.event') END,NULL,u.rowid
          FROM tournament_unassigned_games_v1 u WHERE u.owner=:owner
        )
        SELECT r.opponent,o.name,r.id,r.slots,g.series,g.game,g.record,g.source,
               {effective} AS event_id,{"b.revision" if relation else "NULL"},
               g.number,{"d.round_label,d.played_on" if details else "NULL,NULL"},{links},
               {"ed.base_ref,ed.own,ed.body" if edited else "NULL,NULL,NULL"}
        FROM games g JOIN tournament_rosters_v1 r ON r.owner=:owner AND r.id=g.roster
        JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
        {"LEFT JOIN tournament_record_events_v1 b ON b.owner=r.owner AND b.roster=r.id AND b.source_key=g.source" if relation else ""}
        {"LEFT JOIN tournament_workflow_series_details_v1 d ON d.owner=r.owner AND d.series_id=g.series" if details else ""}
        {"LEFT JOIN tournament_match_edits_v1 ed ON ed.rowid=(SELECT max(x.rowid) FROM tournament_match_edits_v1 x WHERE x.owner=r.owner AND x.roster=r.id AND x.source_key=g.source)" if edited else ""}
        WHERE (:opponent IS NULL OR r.opponent=:opponent)
          AND (:series IS NULL OR g.series=:series)
          AND (:rosters IS NULL OR r.id IN (SELECT value FROM json_each(:rosters)))
          AND (:event IS NULL OR {effective}=:event)
          AND (NOT :unassigned_only OR {effective} IS NULL)
        ORDER BY o.rowid,r.rowid,g.series IS NULL,g.seq,g.game,g.source LIMIT :limit OFFSET :offset"""
    if events_only:
        return [key for key, in db.execute(f"SELECT DISTINCT event_id FROM ({sql}) WHERE event_id IS NOT NULL ORDER BY event_id",
                                           bindings) if _atom(key, EVENT_ID)]
    return (_effective_record(_Record(*row[:-1]), row[-1]) for row in db.execute(sql, bindings))


def _effective_record(row, body):
    """Corrections own the editable fields. PGTM evidence can arrive later."""
    if body is None:
        return row
    original = _read_game(row)
    if "observed_picks" in original:
        edited = _stored_game(json.loads(body))
        if edited["lead"] is None and edited["bench"] == [None, None]:
            body = _json(dict(original, outcome=edited["outcome"]))
    return replace(row, raw=body)


def rehearsal(registry, owner, event):
    """Feed the existing rehearsal calculator its original BO3-only input."""
    from pvpoke_tournament_rehearsal import MAX_EVENTS, MAX_GAMES as max_bo3, _aggregate
    with _snapshot(registry) as db:
        if event is None:
            ids = _records(db, owner, events_only=True, limit=-1) if db is not None else []
            visible = ids[:MAX_EVENTS]
            events = []
            if visible and db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='tournament_workflow_events_v1'"
            ).fetchone():
                events = [dict(event_id=key, name=name, date=day) for key, name, day in db.execute(
                    """SELECT event_id,name,happened_on FROM tournament_workflow_events_v1
                       WHERE owner=? AND event_id IN (SELECT value FROM json_each(?))""",
                    (owner, json.dumps(visible)),
                )]
            return dict(event_ids=visible, has_more=len(ids)>MAX_EVENTS, events=events)
        assigned, unknown = [], 0
        if db is not None:
            for r in _records(db, owner, event=event, limit=-1):
                if r.series is None:
                    unknown += 1
                else:
                    assigned.append((r.opponent,r.roster,r.slots,r.raw))
                    if len(assigned)>max_bo3:
                        raise Denied("tournament_event_too_large",422)
        if not assigned and not unknown:
            raise Denied("tournament_event_not_found",404)
    result = _aggregate(RosterCatalog(registry.load_catalog()) if assigned else None, assigned)
    return dict(event_id=event, identity_source="registered_event_id", unassigned_rows=unknown, **result)


def _read_game(row):
    record = json.loads(row.raw)
    if row.series is None:
        record = {k:v for k,v in record.items() if k not in {"event","series","series_id","game"}}
    return _stored_game(record)


def _list_slots(raw):
    try:
        slots = json.loads(raw)
    except (TypeError, ValueError):
        return []
    # RosterCatalog.slot omits unknown CP. The choices and game outcome
    # remain available even when a CP-based comparison is not possible.
    return slots if (type(slots) is list and len(slots) == 6 and
                     all(type(slot) is dict and set(FIELDS) <= slot.keys() <= {*FIELDS, "cp"} for slot in slots)) else []


def list_records(registry, owner, offset, *, event=None, unassigned_only=False,
                 opponent=None, page_size=MAX_GAMES, video_status=False):
    if (type(video_status) is not bool or type(offset) is not int or not 0 <= offset <= 1_000_000
            or type(page_size) is not int or not 1 <= page_size <= MAX_GAMES
            or (event is not None and not _atom(event, EVENT_ID))
            or (opponent is not None and not _atom(opponent, ID))
            or type(unassigned_only) is not bool or (event is not None and unassigned_only)):
        raise Denied("invalid_input", 400)
    with _snapshot(registry) as db:
        if db is None:
            return dict(records=[], events=[], rosters=[], materials=[], more=False)
        rows = list(_records(db, owner, event=event, opponent=opponent, offset=offset,
                             limit=page_size+1, unassigned_only=unassigned_only))
        video = set()
        if video_status and db.execute("SELECT 1 FROM sqlite_master WHERE name='tournament_video_reviews_v1'").fetchone():
            for item in rows[:page_size]:
                if db.execute("""SELECT 1 FROM tournament_video_reviews_v1
                        WHERE owner=? AND roster=? AND source_key=? LIMIT 1""",
                        (owner, item.roster, item.source)).fetchone():
                    video.add((item.roster, item.source))
        materials = _materials(db, owner)
        events = [dict(event_id=k, name=n, date=d) for k,n,d in db.execute(
            "SELECT event_id,name,happened_on FROM tournament_workflow_events_v1 WHERE owner=? ORDER BY rowid DESC",
            (owner,))] if db.execute("SELECT 1 FROM sqlite_master WHERE name='tournament_workflow_events_v1'").fetchone() else []
    records, rosters = [], {}
    for row in rows[:page_size]:
        if row.roster not in rosters:
            rosters[row.roster] = dict(roster_id=row.roster, opponent_id=row.opponent,
                                       name=row.name, slots=_list_slots(row.slots))
        try:
            game = _read_game(row) if rosters[row.roster]["slots"] else None
        except (ValueError, TypeError, KeyError, AttributeError):
            game = None
        ref=row.ref(owner)
        records.append(dict(ref=ref, record_id=ref[:40], roster_id=row.roster, event_id=row.event,
                            series_id=row.series, game=row.game, set_number=row.set_number,
                            round_label=row.round_label, played_on=row.played_on,
                            outcome=game and game["outcome"], lead=game and game["lead"],
                            picks=(game.get("observed_picks") or game["bench"]) if game else [],
                            unverified=game is None, materials=json.loads(row.materials)))
        if video_status:
            records[-1]["video_saved"] = (row.roster, row.source) in video
    return dict(records=records, rosters=list(rosters.values()), events=events, materials=materials, more=len(rows)>page_size)


def _selected(db, owner, refs, *, target=None, writing=False):
    if (type(refs) is not list or not 1 <= len(refs) <= MAX_GAMES or
            not all(type(ref) is str and re.fullmatch(r"[a-zA-Z0-9_-]{64}", ref) for ref in refs)):
        raise Denied("invalid_input", 400)
    expected = {ref[:40]:ref for ref in refs}
    if len(expected) != len(refs):
        raise Denied("invalid_input", 400)
    if db is None:
        raise Denied("registry_not_found", 404)
    rosters = sorted({base64.urlsafe_b64decode(ref)[:16].hex() for ref in refs})
    selected = []
    for row in _records(db, owner, rosters=rosters, limit=-1):
        current = row.ref(owner)
        prior = expected.get(current[:40])
        if prior is None:
            continue
        replay = writing and row.revision == row.next_revision(prior, target)
        if current != prior and not replay:
            raise Denied("stale_input", 409)
        selected.append(row)
    if len(selected) != len(refs):
        raise Denied("registry_not_found", 404)
    return selected


def verify_role_records(registry, actor, payload):
    """Bind worker requests to current records authorized by the registry bearer."""
    refs = payload.get("review_refs", [payload.get("review_ref")])
    if not isinstance(refs, list) or not 1 <= len(refs) <= 3:
        raise Denied("invalid_input", 400)
    owner = _owner(actor)
    with _snapshot(registry) as db:
        records = {r.ref(owner):r for r in _selected(db, owner, refs)}
    plans = payload.get("plans") if "review_refs" in payload else [payload]
    if not isinstance(plans, list) or len(plans) != len(refs):
        raise Denied("invalid_input", 400)
    for ref, plan in zip(refs, plans):
        row = records[ref]
        game = _read_game(row)
        slots = [{k:s[k] or "" for k in FIELDS} | ({"cp":s["cp"]} if "cp" in s else {})
                 for s in _list_slots(row.slots)]
        seen = game.get("observed_picks", [i for i in [game["lead"], *game["bench"]] if i is not None])
        if not isinstance(plan, dict) or plan.get("side") not in ("own","enemy"):
            raise Denied("invalid_input", 400)
        reverse = plan["side"] == "enemy"
        if (payload.get("enemy") != slots or plan.get("observed") != ([] if reverse else seen)
                or plan.get("lead") != (None if reverse else game["lead"])):
            raise Denied("stale_input", 409)


def _role_issues(note, enemy):
    """Omitted fields predate capture. Present values must match the save contract."""
    if type(note) is not dict:
        raise Denied("source_review_required", 409)
    video = note.get("video", [])
    reported = note.get("reported", [None]*3)
    bad = {}
    if (type(video) is not list or len(video)>12 or
            any(type(e) is not list or len(e)!=2 or (e[0] is not None and e[0] not in enemy) or
                (e[1]!="lead" if i==0 else e[1] not in ("forced","switch","unknown"))
                for i,e in enumerate(video))):
        bad["video"] = video
    if type(reported) is not list or len(reported)!=3 or not all(s is None or s in enemy for s in reported):
        bad["reported"] = reported
    return bad


def _role_view(note, enemy):
    # Never expose arbitrary legacy strings or objects in a report or repair prompt.
    if type(note) is not dict:
        # No field-level repair is safe. Keep other matches and the list readable.
        return dict(unreadable=True, video=None, reported=None)
    note = {k:note[k] for k in ("own","side","plan","notes","video","reported") if k in note}
    bad = _role_issues(note, enemy)
    if not bad:
        return note
    preview = {k: v if v is None or v in enemy else "…" for k,v in bad.items()}
    return dict(note, **dict.fromkeys(bad), repair_preview=preview)


def _video_roles(db, owner, key):
    if not key:
        return False
    item = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND kind='roles' AND id=?",
                      (owner, key)).fetchone()
    if not item:
        raise Denied("source_review_required", 409)
    roles = json.loads(item[0])
    # Older role notes may omit the video field entirely.
    if type(roles) is not dict or type(roles.get("video", [])) is not list:
        raise Denied("source_review_required", 409)
    return bool(roles.get("video"))


def link_records(db, owner, refs, event, *, material=None, requested_material=None):
    # A single revision serializes both event and supporting-material changes.
    # Bind a replay to the whole operation so it cannot become a new mixed batch.
    # A retry sends the same request, without the private history
    # the server carried forward when storing the first copy.
    target = digest([sorted(refs), event, requested_material or material]) if type(refs) is list and all(type(r) is str for r in refs) else None
    rows = _selected(db, owner, refs, target=target, writing=True)
    changes, updated = [], {}
    for row in rows:
        current = row.ref(owner)
        if material is not None:
            kind, key = material
            if key and (kind == "video" or (kind == "roles" and _video_roles(db, owner, key))):
                from pvpoke_tournament_bo3 import require_video_allowed
                require_video_allowed(db, owner, row)
            previous = json.loads(row.materials).get(kind)
            changed = previous != key
            if changed:
                db.execute("""INSERT INTO tournament_record_materials_v1 VALUES (?,?,?,?,?)
                    ON CONFLICT(owner,roster,source_key,kind) DO UPDATE SET material_id=excluded.material_id""",
                    (owner,row.roster,row.source,kind,key))
                if kind in ("roles", "bo3") and previous:
                    # Identical notes on two matches share a content ID.
                    db.execute("""DELETE FROM tournament_materials_v1 WHERE owner=? AND kind=? AND id=?
                                  AND NOT EXISTS (SELECT 1 FROM tournament_record_materials_v1
                                                  WHERE owner=? AND kind=? AND material_id=?)""",
                               (owner, kind, previous, owner, kind, previous))
        else:
            changed = row.event != event
        if changed:
            revision = row.next_revision(current, target)
            effective = row.event if material is not None else event
            changes.append((owner, row.roster, row.source, effective, revision))
            row = replace(row, event=effective, revision=revision)
        updated[current[:40]] = row.ref(owner)
    db.executemany("""INSERT INTO tournament_record_events_v1 VALUES (?,?,?,?,?)
        ON CONFLICT(owner,roster,source_key) DO UPDATE SET event_id=excluded.event_id,revision=excluded.revision""",
        changes)
    return dict(changed=len(changes), refs=[updated[r[:40]] for r in refs])


def _materials(db, owner, *, timeline=False):
    """An editable role belongs to a roster. The unscoped picker is read-only."""
    tables = {t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "tournament_materials_v1" not in tables:
        return []
    opponents = {}
    if {"tournament_record_materials_v1","tournament_rosters_v1"} <= tables:
        for key,rid,raw in db.execute("""SELECT m.material_id,r.id,r.slots FROM tournament_record_materials_v1 m
                                        JOIN tournament_rosters_v1 r ON r.owner=m.owner AND r.id=m.roster
                                        WHERE m.owner=? AND m.kind='roles' AND m.material_id IS NOT NULL""", (owner,)):
            opponents.setdefault(key, {})[rid] = {s["species"] for s in _list_slots(raw)}
    result = []
    for key,kind,raw in db.execute("""SELECT id,kind,CASE WHEN kind='roles' THEN content ELSE summary END
                                     FROM tournament_materials_v1 WHERE owner=? ORDER BY rowid""", (owner,)):
        data = json.loads(raw)
        if kind == "roles":
            teams = opponents.get(key, {})
            if timeline:
                for rid, ids in teams.items():
                    result.append((rid, dict(id=key,kind=kind,**_role_view(data, list(ids)))))
                continue
            common = set.intersection(*teams.values()) if teams else set()
            data = _role_view(data, list(common))
        item = dict(id=key,kind=kind,**data)
        result.append((None, item) if timeline else item)
    return result


def read_saved_analysis(registry, owner, key):
    with _snapshot(registry) as db:
        if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE name='tournament_materials_v1'").fetchone():
            raise Denied("registry_not_found",404)
        row = db.execute("""SELECT content FROM tournament_materials_v1
                            WHERE owner=? AND id=? AND kind='analysis'""",(owner,key)).fetchone()
    if row is None:
        raise Denied("registry_not_found",404)
    report = json.loads(row[0])
    if not valid_report(report):
        raise Denied("unverified_tournament_records",422)
    return dict(report=report)


def _practice_store():
    # The tournament gateway accepts only the private application root key.
    # Its battle-history principal is therefore the existing instance owner,
    # not the browser OAuth principal. Never accept an owner from the client.
    from pvpoke_archive import archive_dir
    from pvpoke_tactical_history import HistoryStore, native_history_enabled
    if not native_history_enabled() or not (os.environ.get("PVP_ARCHIVE_DIR") or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")):
        raise Denied("practice_history_unavailable", 503)
    return HistoryStore(archive_dir(Path(".")))


def _practice_owner(owner):
    from pvpoke_tactical_history import owner_for
    if not hmac.compare_digest(owner, _owner(server_actor(private_root_key=True))):
        raise Denied("admin_required", 403)
    return owner_for()


def list_practice_positions(owner):
    principal = _practice_owner(owner)
    try:
        return {"positions": _practice_store().list_native(principal)}
    except ValueError:
        raise Denied("practice_history_unavailable", 503) from None


def _practice_material(owner, value):
    from pvpoke_tactical_history import engine_revision
    from pvpoke_tactical_replay_eligibility import RECORD_ID
    ident = value["battle_id"]
    if type(ident) is not str or not RECORD_ID.fullmatch(ident):
        raise Denied("invalid_input", 400)
    principal = _practice_owner(owner)
    try:
        saved_kind, checkpoint = _practice_store().get(principal, "native", ident)
    except ValueError:
        raise Denied("practice_history_unavailable", 503) from None
    if saved_kind == "missing":
        raise Denied("registry_not_found", 404)
    if saved_kind != "native" or checkpoint is None:
        raise Denied("practice_checkpoint_unverified", 422)
    status = inspect_past_replay({"battle_id": ident, "source": "simulation"},
                                trusted_checkpoint=checkpoint, engine_revision=engine_revision())
    if status.status != "ready":
        raise Denied("practice_checkpoint_" + status.status, 422)
    return {"battle_id": ident}


def link_material(registry, owner, refs, kind, value):
    """Attach an immutable registry copy or an owner-verified local reference.

    Video bookmarks are manual metadata. No URL, file, external party ID or
    battle checkpoint is accepted as evidence of a played game. A private
    practice reference only bookmarks a separate simulation.
    """
    if kind not in ("video","party","analysis","practice","roles","bo3") or (value is not None and type(value) is not dict):
        raise Denied("invalid_input",400)
    summary = content = key = requested_material = None
    if kind in ("roles", "bo3") and (type(refs) is not list or len(refs) != 1):
        raise Denied("invalid_input",400)
    if kind == "bo3" and value is not None:
        from pvpoke_tournament_bo3 import validate_note
        if set(value) != {"note", "basis"} or not _atom(value["basis"], re.compile(r"[a-f0-9]{64}")):
            raise Denied("invalid_input", 400)
        content = dict(note=validate_note(value["note"]), basis=value["basis"])
        summary = {}  # The video ID and annotations stay out of general projections.
    elif kind == "roles" and value is not None:
        if (not value or
                set(value)-{"repair"}!={"video","reported","plan","side","own","notes"} or
                ("repair" in value and value["repair"] is not True) or
                value["side"] not in ("own","enemy")):
            raise Denied("invalid_input",400)
        with _snapshot(registry) as db:
            row, = _selected(db,owner,refs)
        enemy = [r["species"] for r in json.loads(row.slots)]
        own = value["own"]
        catalog = RosterCatalog(registry.load_catalog()).species
        if (type(own) is not list or len(own)!=6 or
                not all(type(s) is str and s in catalog for s in own + enemy) or
                any(len({str(catalog[s].get("dex") or s.replace("_shadow", "")) for s in team}) != 6
                    for team in (own, enemy))):
            raise Denied("invalid_input",400)
        plan = value["plan"]
        if (type(plan) is not list or len(plan)!=3 or
                not all(type(s) is str and s in (own if value["side"]=="own" else enemy) for s in plan)
                or len(set(plan))!=3 or _role_issues(value, enemy) or
                type(value["notes"]) is not str or len(value["notes"])>240):
            raise Denied("invalid_input",400)
        summary = content = {k:v for k,v in value.items() if k != "repair"}
    elif kind == "practice" and value is not None:
        if type(refs) is not list or len(refs) != 1 or set(value) != {"battle_id"}:
            raise Denied("invalid_input", 400)
        summary = content = _practice_material(owner, value)
    elif value is None:
        pass
    elif set(value) == {"id"} and _atom(value["id"],ID):
        key = value["id"]
    elif kind == "video" and set(value) == {"label","seconds","nonce"}:
        label = validate_alias(value["label"])
        seconds = value["seconds"]
        if (not label or not _atom(value["nonce"],ID) or any(c in label for c in "/\\:")
                or (seconds is not None and (type(seconds) is not int or not 0 <= seconds <= 86400))):
            raise Denied("invalid_input",400)
        summary = dict(label=label,seconds=seconds)
        content = dict(**summary, nonce=value["nonce"])
    elif kind == "party" and set(value) == {"own"}:
        own = _ids(value["own"], RosterCatalog(registry.load_catalog()).species)
        if not all(own) or len({x["species"] for x in own})!=6:
            raise Denied("invalid_own_party",400)
        summary = content = dict(own=own)
    elif kind == "analysis" and set(value) == {"digest","own"} and _atom(value["digest"],re.compile(r"[0-9a-f]{64}")):
        # Recompute the selected snapshot, never persist a client report. A
        # replay can use the original immutable copy after refs have advanced.
        if type(refs) is not list or not all(type(r) is str for r in refs):
            raise Denied("invalid_input",400)
        key = digest([owner,kind,value,sorted(refs)])[:32]
        with _snapshot(registry) as db:
            known = db is not None and any(m["id"]==key for m in _materials(db,owner))
        if not known:
            packet = prepare_records(registry, owner, refs, value["own"])
            if packet["digest"] != value["digest"]:
                raise Denied("stale_input",409)
            content = packet["report"]
            summary = content["observations"]["sample"]
    else:
        raise Denied("invalid_input",400)
    with closing(registry._db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if kind == "roles" and content is not None:
            row, = _selected(db, owner, refs, writing=True)
            prior_key = json.loads(row.materials).get("roles")
            prior = {}
            if prior_key:
                item = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND kind='roles' AND id=?",
                                  (owner, prior_key)).fetchone()
                if not item:
                    raise Denied("source_review_required", 409)
                prior = json.loads(item[0])
            bad = _role_issues(prior, enemy)
            if bool(bad) != value.get("repair", False):
                raise Denied("source_review_required", 409)
            # Keep the replaced fields in private content only, including on later edits.
            original = prior.get("_original", {})
            history = prior.get("_original_history", [])
            if type(original) is not dict or type(history) is not list:
                raise Denied("source_review_required", 409)
            repeated = {k:v for k,v in bad.items() if k in original}
            if original or bad:
                content = dict(content, _original={**bad, **original})
            if history or repeated:
                content["_original_history"] = history + ([repeated] if repeated else [])
        if kind == "bo3" and content is not None:
            from pvpoke_tournament_bo3 import basis, validate_appearance, video_sources
            key = digest([owner, kind, content])[:32]
            requested_material = (kind, key)
            target = digest([sorted(refs), None, requested_material]) if all(type(x) is str for x in refs) else None
            row, = _selected(db, owner, refs, target=target, writing=True)
            if row.series is None:
                raise Denied("match_not_in_series", 422)
            links = json.loads(row.materials)
            if content["note"].get("no_video") and (
                    links.get("video") or _video_roles(db, owner, links.get("roles")) or db.execute(
                    "SELECT 1 FROM tournament_video_reviews_v1 WHERE owner=? AND roster=? AND source_key=? LIMIT 1",
                    (owner, row.roster, row.source)).fetchone()):
                raise Denied("source_review_required", 409)
            previous = links.get("bo3")
            if previous:
                item = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND kind='bo3' AND id=?",
                                  (owner, previous)).fetchone()
                if not item:
                    raise Denied("registry_not_found", 404)
                prior = json.loads(item[0])
                # An older form did not know about these optional controls.
                # Removing recorded evidence must be an explicit empty value.
                if any(prior["note"].get(k) and k not in content["note"] for k in ("sources","appearance","no_video")):
                    raise Denied("stale_input", 409)
                earlier = video_sources(prior["note"])
                if earlier and content["note"].get("no_video"):
                    raise Denied("source_review_required", 409)
                history = prior.get("source_history", [])
                if earlier and earlier != video_sources(content["note"]):
                    history.append(earlier)
                if history:
                    content["source_history"] = history
                key = digest([owner, kind, content])[:32]
            siblings = _records(db, owner, rosters=[row.roster], series=row.series, limit=3)
            if basis(siblings, row.game) != content["basis"]:
                raise Denied("stale_input", 409)
            validate_appearance(row, content["note"])
        if content is not None:
            key = key or digest([owner,kind,content])[:32]
            inserted = db.execute("INSERT OR IGNORE INTO tournament_materials_v1 VALUES (?,?,?,?,?)",
                                  (owner,key,kind,_json(summary),_json(content)))
            if kind == "roles" and not inserted.rowcount:
                stored = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND kind='roles' AND id=?",
                                    (owner, key)).fetchone()
                if not stored or _json(json.loads(stored[0])) != _json(content):
                    raise Denied("source_review_required", 409)
        materials = _materials(db, owner)
        if key is not None and not any(m["id"]==key and m["kind"]==kind for m in materials):
            raise Denied("registry_not_found",404)
        result = link_records(db, owner, refs, None, material=(kind,key), requested_material=requested_material)
        if kind in ("roles", "bo3") and result["changed"]:
            materials = _materials(db, owner)
        return dict(**result, materials=materials, material_id=key)



REVIEW_KINDS = ("lead_pressure", "shield_draw", "switch_timing")


def prioritized_reviews(packet, analysis):
    """Order verifiable saved observations by issues cited, not by causal impact."""
    matches = {m["id"]: m for m in packet["report"]["observations"]["matches"]}
    owners = {m["id"]: group for group in packet["groups"] for m in group["matches"]}
    timeline = {e["match_id"]: e for e in packet["timeline"]}
    issues, opposed = defaultdict(set), set()
    for item in analysis.get("hypotheses", ()):
        opposed.update(key for key in item["counterexamples"] if key in matches)
        if item["kind"] in REVIEW_KINDS:
            for key in item["evidence"]:
                if key in matches:
                    issues[key].add(item["kind"])
    candidates = []
    for key in sorted(issues, key=lambda m: (-len(issues[m]), m)):
        row, group, saved = matches[key], owners.get(key), timeline.get(key)
        if key in opposed or group is None or saved is None:
            continue
        name = validate_alias(group["name"])
        if not name or not row["selected"]:
            continue
        candidates.append(dict(match_id=key, opponent=name, game=row["game"],
                               round_label=saved["round_label"], played_on=saved["played_on"],
                               set_number=saved["set_number"],
                               issues=[k for k in REVIEW_KINDS if k in issues[key]]))
    return candidates[:3]


def prepare_records(registry, owner, refs, own):
    with _snapshot(registry) as db:
        rows = _selected(db, owner, refs)
        materials = _materials(db,owner,timeline=True)
    return _project(registry, owner, rows, own, materials=materials)


def prepare(registry, actor, *, event_id, own, opponent_id=None):
    owner = _owner(actor)
    with _snapshot(registry) as db:
        return prepare_event(registry, db, owner, event_id=event_id, own=own, opponent_id=opponent_id)


def prepare_event(registry, db, owner, *, event_id, own, opponent_id=None):
    if not _atom(event_id, EVENT_ID) or (opponent_id is not None and not _atom(opponent_id,ID)):
        raise Denied("invalid_tournament_event",400)
    event_meta=None
    extra_rosters=[]
    if db is None:
        raise Denied("tournament_event_not_found",404)
    rows = list(_records(db, owner, event=event_id, opponent=opponent_id))
    materials = _materials(db,owner,timeline=True)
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
    return _project(registry, owner, rows, own, event_id, opponent_id, event_meta, extra_rosters, materials)


def _project(registry, owner, rows, own, event_id=None, opponent_id=None, event_meta=None, extra_rosters=(), materials=()):
    catalog = RosterCatalog(registry.load_catalog())
    own = _ids(own,catalog.species)
    groups, series, matches, ignored = {}, {}, [], 0
    timeline = []
    for row in rows:
        oid, name, rid, sid, game = row.opponent, row.name, row.roster, row.series, row.game
        try:
            slots=json.loads(row.slots)
            checked=catalog.roster(slots)
            if checked != slots:
                raise ValueError()
            record=_read_game(row)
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
        links=json.loads(row.materials)
        exact_resume=assess_exact_resume(owner,{"battle_id":f"reg:{match['id']}","source":"manual"})
        timeline.append(dict(match_id=match["id"], set_number=row.set_number, ref=row.ref(owner),
                             display_order=[species(i) for i in record.get("display_order", ())],
                             materials=[m for scope,m in materials if scope in (None,rid) and
                                        m["kind"] != "bo3" and links.get(m["kind"]) == m["id"]],
                             round_label=row.round_label, played_on=row.played_on,
                             exact_resume=exact_resume))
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
                 result_scope=("saved_event_observations_not_win_probability" if event_id else
                               "selected_observations_not_win_probability"))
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
        if not g["matches"]:
            continue
        match=min(losing or g["matches"],key=lambda m:(m["lead"] is None,-len(m["selected"]),m["id"]))
        ready=all(s["fast"] and s["charged1"] and
                  (s["charged2"] or len(set(catalog.species[s["species"]].get("chargedMoves",())))==1) for s in g["slots"])
        exact_resume=assess_exact_resume(owner,{"battle_id":f"reg:{match['id']}","source":"manual"})
        practice.append(dict(source="registered_observation_not_simulation",opponent_id=g["opponent_id"],roster_id=g["roster_id"],
          opponent_members=[{k:s[k] for k in FIELDS} for s in g["slots"]], sample=sample,
          opponent_lead=match["lead"],opponent_bench_unordered=match["bench"],opponent_selected_unordered=match["selected"],
          evidence_id=match["id"],selection_practice_ready=ready,dynamic_status="uncomputed",dynamic_reason="opponent_order_or_ivs_not_observed",
          exact_resume=exact_resume))
    practice.sort(key=lambda p:(-p["sample"]["losses"],p["evidence_id"]))
    return dict(report=report,summary=summary,groups=list(groups.values()),practice=practice,timeline=timeline,
                event=dict(event_id=event_id,name=event_meta[0] if event_meta else None,date=event_meta[1] if event_meta else None),
                digest=digest([event_id,opponent_id,[r.ref(owner) for r in rows],
                               [(g["opponent_id"],g["roster_id"],g["slots"]) for g in groups.values()],ignored,report]),
                vertex_eligible=not ignored and len(_json(report)) <= MAX_REPORT_BYTES)
