"""Private, owner-scoped video notes. Never used for game facts or provider reports."""
from contextlib import closing
from fractions import Fraction
import json
import re
import secrets
import time

from pvpoke_tournament_ai import digest
import pvpoke_battle_video_archive as archive
from pvpoke_tournament_budget import Denied

SCHEMA = "battle_video_review_v1"
SUBJECTS = ("self", "opponent")
ACTIONS = ("fast_start", "fast_hit", "fast_cancel", "switch", "shield")
RESULTS = ("win", "loss", "draw", "interrupt", "unknown")
MAX_VISUAL = 160
SCENE_LIFETIME_SECONDS = 7 * 24 * 60 * 60


def check(ok):
    if not ok:
        raise ValueError("invalid video review")


def number(x, limit=2**53-1, minimum=0):
    check(type(x) is int and minimum <= x <= limit)
    return x


def pair(x, limit):
    check(type(x) is list and len(x) == 2)
    check(number(x[0], limit) <= number(x[1], limit))


def validate(doc):
    """Strict positive schema. All imported hypotheses remain untrusted, conditional notes."""
    v2 = type(doc) is dict and doc.get("schema") == archive.V2
    optional = {"practice","team","stream"}
    if v2:
        optional.add("reconstruction")
    check(type(doc) is dict and set(doc) - optional == {"schema", "asset", "clock", "points", "events",
                                           "method", "engine", "windows", "sampled"})
    check(doc["schema"] in (SCHEMA, archive.V2) and doc["method"] in ("portrait", "profile"))
    check(type(doc["asset"]) is str and re.fullmatch("[a-f0-9]{64}", doc["asset"]))
    check(type(doc["sampled"]) is bool)
    clock = doc["clock"]
    check(type(clock) is list and len(clock) == 4)
    n, d, origin, clip = clock
    base = Fraction(number(n, 10**9, 1), number(d, 10**9, 1))
    number(origin, minimum=-10**14)
    number(clip, 86_400_000_000)
    pts = doc["points"]
    check(type(pts) is list and 1 <= len(pts) <= (archive.MAX_POINTS if v2 else 260))
    prev = (-1, -1)
    for point in pts:
        check(type(point) is list and len(point) == 8)
        index, stamp, elapsed, *values, flag = point
        number(index)
        number(stamp, minimum=-10**14)
        number(elapsed, 86_400_000_000)
        check(round((stamp-origin)*base*1_000_000) == elapsed+clip)
        check(index > prev[0] and elapsed > prev[1])
        prev = (index, elapsed)
        check(flag in ("ok", "gap", "excluded", "partial"))
        for v in values:
            if v is not None:
                number(v, 1000)
                check(flag != "excluded")
    if "stream" in doc:
        stream = doc["stream"]
        check(type(stream) is dict and set(stream) == {"schema","boundary","offset_us","end_us"})
        check(stream["schema"]=="battle_video_stream_position_v1" and stream["boundary"] in ("manual","auto"))
        offset = number(stream["offset_us"],86_400_000_000)
        number(stream["end_us"],86_400_000_000-offset,clip+pts[-1][2]+1)
    events = doc["events"]
    check(type(events) is list and len(events) <= 160)
    seen = set()
    result = None
    prior_event = -1
    shields = {s: 0 for s in SUBJECTS}
    for item in events:
        check(type(item) is list and len(item) == 3)
        i, who, kind = item
        number(i, len(pts)-1)
        check(i >= prior_event and result is None)
        prior_event = i
        check(type(who) is str and type(kind) is str and tuple(item) not in seen)
        seen.add(tuple(item))
        if who == "result":
            check(result is None and kind in RESULTS)
            result = kind
        else:
            check(who in SUBJECTS and kind in ACTIONS)
            if kind == "shield":
                shields[who] += 1
                check(shields[who] <= 2)
            if kind in ("fast_hit", "fast_cancel"):
                check(not {(i, who, "fast_hit"), (i, who, "fast_cancel")} <= seen)
    windows = doc["windows"]
    check(type(windows) is list and len(windows) <= (240 if v2 else 60))
    engine = doc["engine"]
    if windows:
        check(type(engine) is list and len(engine) == 3 and type(engine[2]) is bool)
        check(all(type(h) is str and re.fullmatch("[a-f0-9]{64}", h) for h in engine[:2]))
    else:
        check(engine is None)
    previous = 0
    for w in windows:
        check(type(w) is list and len(w) == 5)
        a, b, turns, own, foe = w
        check(previous <= number(a, len(pts)-1) < number(b, len(pts)-1))
        previous = b
        if turns is not None:
            pair(turns, 60)
            check(turns[1] <= (pts[b][2]-pts[a][2]+499999)//500000+3)
        for actor, side in zip(SUBJECTS, (own, foe)):
            check(type(side) is list and len(side) == 4)
            state, counts, energy, moves = side
            check(state in ("contradiction", "conditional_unique", "unresolved"))
            check(type(counts) is list and len(counts) <= 61)
            check([number(c, 60) for c in counts] == sorted(set(counts)))
            if counts:
                check(turns is not None and counts[-1] <= turns[1])
            check((state == "contradiction") == (not counts))
            if state == "conditional_unique":
                check(len(counts) == 1 and turns is not None)
            if energy is not None:
                pair(energy, 100)
            check(type(moves) is list and len(moves) <= 24)
            check(bool(moves) == bool(counts))
            for move in moves:
                check(type(move) is list and len(move) == 4)
                name, turns_per_move, gain, damage = move
                check(type(name) is str and re.fullmatch("[A-Z0-9_]{1,60}", name))
                number(turns_per_move, 5, 1)
                number(gain, 100)
                if damage is not None:
                    pair(damage, 5000)
            check(len({m[0] for m in moves}) == len(moves))
            if state == "conditional_unique":
                check(all(counts[0] <= (turns[1]+m[1]-1)//m[1] for m in moves))
            # The start point represents the prior state. End hits are included.
            hits = sum(a < i <= b and who == actor and action == "fast_hit"
                       for i, who, action in events)
            if counts:
                check(hits <= counts[-1])
    if "practice" in doc:
        validate_practice(doc)
    if "team" in doc:
        from pvpoke_battle_video_team import validate_team
        validate_team(doc)
    if "reconstruction" in doc:
        archive.validate_reconstruction(doc)
    check(len(json.dumps(doc, separators=(",", ":"))) <= (archive.MAX_DOCUMENT if v2 else 22000))
    return result


def validate_practice(doc):
    trial = doc["practice"]
    check(type(trial) is list and len(trial) == 5)
    idx, own, foe, alternatives, version = trial
    number(idx, len(doc["points"])-1)
    check(type(version) is str and re.fullmatch("[a-f0-9]{64}", version))
    w = next((r for r in doc["windows"] if r[1] == idx), None)
    check(w and all(p[7] not in ("excluded","gap") for p in doc["points"][w[0]:idx+1]))
    check(all(v for v in doc["points"][idx][3:5]))
    for i, actor, kind in doc["events"]:
        check(i > idx or (actor != "result" and (i < w[0] or kind not in ("shield","switch"))))
    for actor, side, state in zip(SUBJECTS, w[3:], (own, foe)):
        check(type(state) is list and len(state) == 13)
        check(type(state[0]) is str and re.fullmatch("[a-z0-9_-]{1,60}", state[0]))
        check(all(type(m) is str and re.fullmatch("[A-Z0-9_]{1,60}", m) for m in state[1:4]))
        check(len(set(state[1:4])) == 3 and side[0] == "conditional_unique" and
              [m[0] for m in side[3]] == [state[1]])
        number(state[4], 1500, 10)
        number(state[5], number(state[12], 1000, 1), 1)
        check(side[2] and side[2][0] <= number(state[6], 100) <= side[2][1])
        spent = sum(i <= idx and who == actor and kind == "shield" for i,who,kind in doc["events"])
        number(state[7], 2-spent)
        for iv in state[8:11]:
            number(iv, 15)
        number(state[11], 102, 2)
    check(own[7] == 1 and type(alternatives) is list and len(alternatives) == 2)
    for i, result in enumerate(alternatives):
        check(type(result) is list and len(result) == 3)
        check(result[0] in ("self_ko_win", "opponent_ko_win", "simultaneous_ko", "timeout"))
        number(result[1], 2000, 1)
        if i == 0:
            number(result[2], result[1], 1)
        else:
            check(result[2] is None)


def _visual_interval(review):
    stream = review.get("stream", {})
    start = review["clock"][3]
    # Without an explicit segment end only the observed span is known.
    stop = stream.get("end_us", start + review["points"][-1][2] + 1)
    return review["asset"], stream.get("offset_us"), start, stop


def validate_visual(review, rows, previous_count=0):
    """Manual marks use source microseconds, independent of sampled event indices."""
    check(type(rows) is list and len(rows) <= max(MAX_VISUAL, previous_count))
    _, offset, start, stop = _visual_interval(review)
    offset = offset or 0
    previous = offset + start
    seen = set()
    shields = dict.fromkeys(SUBJECTS, 0)
    finish = None
    for row in rows:
        check(type(row) is list and len(row) == 3)
        stamp, side, kind = row
        previous = number(stamp, offset + stop - 1, previous)
        check(type(side) is str and type(kind) is str and tuple(row) not in seen)
        seen.add(tuple(row))
        check(finish is None or stamp == finish)
        if side == "result":
            check(finish is None and kind in RESULTS)
            finish = stamp
        else:
            check(side in SUBJECTS and kind in ("switch", "shield"))
            if kind == "shield":
                shields[side] += 1
                check(shields[side] <= 2)


def _saved_review(db, identity):
    row = db.execute("""SELECT version,content FROM tournament_video_reviews_v1
            WHERE owner=? AND roster=? AND source_key=? ORDER BY rowid DESC LIMIT 1""", identity).fetchone()
    return (row[0], archive.unpacked(db, identity, *row)) if row else (None, None)


SCENE_NOTE_SCOPE = "owner=? AND roster=? AND source_key=? AND ref=? AND version=? AND source_us=?"
SCENE_NOTE_HISTORY_PAGE = 12


def _scene_note(db, key):
    row = db.execute(f"""SELECT revision,content FROM tournament_video_scene_notes_v1
        WHERE {SCENE_NOTE_SCOPE}""", key).fetchone()
    return dict(revision=row[0], note=json.loads(row[1]) if row[1] is not None else None) if row else dict(revision=0, note=None)


def _read_scene_note(db, key, asset):
    data = _scene_note(db, key)
    cleared_revision = data["revision"]
    if data["note"] is not None:
        # A deletion removes all earlier edits. A dated first entry follows
        # the last empty revision; a legacy row with no edit date cannot prove a deletion.
        first = db.execute(f"""SELECT revision,edited_at_ms FROM tournament_video_scene_note_history_v1
            WHERE {SCENE_NOTE_SCOPE} ORDER BY revision LIMIT 1""", key).fetchone()
        cleared_revision = first[0] - 1 if first and first[1] is not None else 0
    return dict(data, cleared_revision=cleared_revision,
                draft_scope=digest(["video-scene-note-draft-v1", *key, asset]))


def _save_scene_note(db, key, args, start, end):
    previous, note = args["previous"], args["note"]
    try:
        check(archive.integer(previous, 0, 2**31 - 2))
        if note is not None:
            check(type(note) is dict and set(note) == {"speech_start_us", "speech_end_us", "text"})
            first, last, text = (note[name] for name in ("speech_start_us", "speech_end_us", "text"))
            check(first is None or archive.integer(first, start, end - 1))
            check(last is None or archive.integer(last, start, end))
            check(first is None or last is None or first < last)
            check(type(text) is str and 0 < len(text) <= 300 and text.strip() and
                  not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", text))
            note = dict(note, text=text.replace("\r\n", "\n").replace("\r", "\n").strip())
    except ValueError:
        raise Denied("invalid_video_scene_note", 400) from None
    return _write_scene_note(db, key, previous, note)


def _write_scene_note(db, key, previous, note):
    current = _scene_note(db, key)
    if previous != current["revision"]:
        raise Denied("stale_video_scene_note", 409)
    if note == current["note"]:
        return current
    revision = previous + 1
    content = None if note is None else json.dumps(note, separators=(",", ":"))
    if note is None:
        db.execute(f"DELETE FROM tournament_video_scene_note_history_v1 WHERE {SCENE_NOTE_SCOPE}", key)
    else:
        if current["note"] is not None:
            # Databases created before correction history have no trustworthy edit date.
            db.execute("""INSERT OR IGNORE INTO tournament_video_scene_note_history_v1
                VALUES(?,?,?,?,?,?,?,?,NULL)""",
                       (*key, previous, json.dumps(current["note"], separators=(",", ":"))))
        db.execute("""INSERT INTO tournament_video_scene_note_history_v1 VALUES(?,?,?,?,?,?,?,?,?)""",
                   (*key, revision, content, time.time_ns() // 1_000_000))
    # Keep a revision on deletion so another tab cannot replay an old write.
    db.execute("""INSERT INTO tournament_video_scene_notes_v1 VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(owner,roster,source_key,ref,version,source_us)
        DO UPDATE SET revision=excluded.revision,content=excluded.content""", (*key, revision, content))
    return dict(revision=revision, note=note)


def request_scene_note_history(registry, owner, args):
    from pvpoke_tournament_event_analysis import _selected, _read_game
    from pvpoke_tournament_registry import _keys

    deleting = args["operation"] == "delete-video-scene-note-history"
    if deleting:
        _keys(args, ("ref", "saved_ref", "version", "source_us", "previous"))
        ref, version, source_us, previous = (args[name] for name in ("saved_ref", "version", "source_us", "previous"))
        if not (type(ref) is str and re.fullmatch(r"[a-zA-Z0-9_-]{64}", ref) and
                type(version) is str and re.fullmatch(r"[0-9a-f]{64}", version) and
                archive.integer(source_us, 0, 86_400_000_000) and archive.integer(previous, 1, 2**31 - 2)):
            raise Denied("invalid_video_scene_note", 400)
    else:
        _keys(args, ("ref", "offset"))
        if not archive.integer(args["offset"], 0, 2**31 - 1):
            raise Denied("invalid_input", 400)

    with closing(registry._db()) as db, db:
        db.execute("BEGIN IMMEDIATE" if deleting else "BEGIN")
        record, = _selected(db, owner, [args["ref"]])
        if not _read_game(record):
            raise Denied("video_scene_unavailable", 404)
        identity = (owner, record.roster, record.source)
        if deleting:
            key = (*identity, ref, version, source_us)
            current = _scene_note(db, key)
            if not current["revision"]:
                raise Denied("video_scene_unavailable", 404)
            return _write_scene_note(db, key, previous, None)

        version_row = db.execute("""SELECT version FROM tournament_video_reviews_v1
            WHERE owner=? AND roster=? AND source_key=? ORDER BY rowid DESC LIMIT 1""", identity).fetchone()
        # Read saved groups only. A tombstone retains the CAS revision without retaining past text.
        rows = db.execute("""SELECT n.ref,n.version,n.source_us,n.revision,n.revision,n.content,h.edited_at_ms
            FROM tournament_video_scene_notes_v1 n
            LEFT JOIN tournament_video_scene_note_history_v1 h ON
                (h.owner,h.roster,h.source_key,h.ref,h.version,h.source_us,h.revision) =
                (n.owner,n.roster,n.source_key,n.ref,n.version,n.source_us,n.revision)
            WHERE n.owner=? AND n.roster=? AND n.source_key=? AND n.content IS NOT NULL
            UNION ALL
            SELECT n.ref,n.version,n.source_us,n.revision,h.revision,h.content,h.edited_at_ms
            FROM tournament_video_scene_notes_v1 n
            JOIN tournament_video_scene_note_history_v1 h ON
                (h.owner,h.roster,h.source_key,h.ref,h.version,h.source_us) =
                (n.owner,n.roster,n.source_key,n.ref,n.version,n.source_us)
            WHERE n.owner=? AND n.roster=? AND n.source_key=? AND n.content IS NOT NULL AND h.revision < n.revision
            ORDER BY 3,2,1,5 DESC LIMIT ? OFFSET ?""",
                          (*identity, *identity, SCENE_NOTE_HISTORY_PAGE + 1, args["offset"])).fetchall()
        return dict(entries=[
            dict(saved_ref=ref, version=version, source_us=source_us, previous=previous,
                 revision=revision, note=json.loads(content), edited_at_ms=edited,
                 current_review=ref == args["ref"] and version_row == (version,))
            for ref, version, source_us, previous, revision, content, edited in rows[:SCENE_NOTE_HISTORY_PAGE]
        ], next_offset=args["offset"] + SCENE_NOTE_HISTORY_PAGE if len(rows) > SCENE_NOTE_HISTORY_PAGE else None)



def request_scene(registry, owner, args):
    from pvpoke_tournament_event_analysis import _selected, _read_game
    from pvpoke_tournament_registry import _keys

    op = args["operation"]
    reading = op == "read-video-scene"
    read_note = op == "read-video-scene-note"
    save_note = op == "save-video-scene-note"
    missing = Denied("video_scene_unavailable", 404)
    if reading:
        _keys(args, ("id",))
        if type(args["id"]) is not str or not re.fullmatch(r"[0-9a-f]{32}", args["id"]):
            raise missing
    else:
        fields = ("ref", "version", "source_us")
        if read_note or save_note:
            fields += ("asset",)
        if save_note:
            fields += ("previous", "note")
        _keys(args, fields)
        ref, version, source_us = (args[k] for k in ("ref", "version", "source_us"))
        if (type(version) is not str or not re.fullmatch(r"[0-9a-f]{64}", version) or
                type(source_us) is not int or not 0 <= source_us <= 86_400_000_000):
            raise missing
    with closing(registry._db()) as db, db:
        db.execute("BEGIN" if reading or read_note else "BEGIN IMMEDIATE")
        now = int(time.time())
        if reading:
            link = db.execute("""SELECT ref,version,source_us,expires FROM tournament_video_scenes_v1
                                 WHERE owner=? AND id=?""", (owner, args["id"])).fetchone()
            if link is None or link[3] <= now:
                raise missing
            ref, version, source_us, expires = link
        try:
            record, = _selected(db, owner, [ref])
        except Denied as error:
            if error.status in (404, 409):
                raise missing from None
            raise
        if not _read_game(record):
            raise missing
        identity = (owner, record.roster, record.source)
        current_version, saved = _saved_review(db, identity)
        if not saved or version != current_version or source_us not in saved.get("viewer", {}).get("marks", []):
            raise missing
        review = saved["review"]
        offset = review.get("stream", {}).get("offset_us", 0)
        asset, _, start, end = _visual_interval(review)
        file_us = source_us - offset
        if not start <= file_us < end:
            raise missing
        note_key = (*identity, ref, version, source_us)
        if read_note or save_note:
            if args["asset"] != asset:
                raise missing
            if read_note:
                return _read_scene_note(db, note_key, asset)
            return _save_scene_note(db, note_key, args, start + offset, end + offset)
        if reading:
            point = min(review["points"], key=lambda row: abs(start + row[2] - file_us))
            result = dict(asset=asset, file_us=file_us, source_us=source_us,
                          observation_us=start + offset + point[2], observed=point[3:7], quality=point[7],
                          broadcast=bool(offset), expires=expires)
            note = _scene_note(db, note_key)["note"]
            if note is not None:
                result["voice_note"] = note
            return result

        key = (*identity, source_us)
        if op == "revoke-video-scene":
            db.execute("""DELETE FROM tournament_video_scenes_v1
                          WHERE owner=? AND roster=? AND source_key=? AND source_us=?""", key)
            return {"status": "revoked"}
        db.execute("""DELETE FROM tournament_video_scenes_v1 WHERE owner=? AND roster=? AND source_key=?
                      AND (ref<>? OR version<>? OR expires<=?)""", (*identity, ref, version, now))
        existing = db.execute("""SELECT id,expires FROM tournament_video_scenes_v1
                                 WHERE owner=? AND roster=? AND source_key=? AND source_us=?""", key).fetchone()
        if existing:
            return dict(id=existing[0], expires=existing[1])
        scene_id = secrets.token_hex(16)
        expires = now + SCENE_LIFETIME_SECONDS
        db.execute("INSERT INTO tournament_video_scenes_v1 VALUES(?,?,?,?,?,?,?,?)",
                   (*identity, ref, version, source_us, scene_id, expires))
        return dict(id=scene_id, expires=expires)


def request_review(registry, owner, args):
    from pvpoke_battle_video_team import history, match_record
    from pvpoke_tournament_event_analysis import _selected, _read_game
    from pvpoke_tournament_registry import _keys, Invalid
    save = args["operation"] == "save-video-review"
    _keys(args, ("ref", "previous", "review", "focus", "topic") if save else ("ref",),
          ("visual", "viewer") if save else ())
    with closing(registry._db()) as db, db:
        db.execute("BEGIN IMMEDIATE" if save else "BEGIN")
        record, = _selected(db, owner, [args["ref"]])
        # Stable across event moves, distinct across series, games, roster revisions and owners.
        identity = (owner, record.roster, record.source)
        version, current = _saved_review(db, identity)
        def response(version, saved):
            output = {"version": version, "saved": saved}
            if saved:
                scope = archive.history_scope(identity, record, saved["review"])
                output["history"] = history(db,owner,scope,"team")
                output["consultations"] = history(db,owner,scope,"consult")
            return output
        if not save:
            return response(version, current)
        try:
            review, topic = args["review"], args["topic"]
            result = validate(review)
            # An older client can resample the same clip without sending marks.
            same_clip = current and _visual_interval(current["review"]) == _visual_interval(review)
            prior_visual = current.get("visual", []) if same_clip else []
            visual = args.get("visual", prior_visual)
            validate_visual(review, visual, len(prior_visual))
            viewer = args.get("viewer")
            if "viewer" in args:
                archive.validate_viewer(review, viewer)
            if current:
                prior = current["review"]
                if prior["schema"] == archive.V2 and review["schema"] == SCHEMA:
                    raise Denied("stale_input", 409)
                if _visual_interval(prior) == _visual_interval(review) and "viewer" in current:
                    if viewer is None:
                        viewer = current["viewer"]
                    elif viewer["edits"][:len(current["viewer"]["edits"])] != current["viewer"]["edits"]:
                        raise Denied("stale_input", 409)
            focus = number(args["focus"], len(review["points"])-1)
            check(topic in ("selection", "timing", "fast", "wait") or
                  (topic in ("shield", "hold") and "practice" in review and review["practice"][0] == focus))
        except Denied:
            raise
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            raise Invalid("解析ファイルの形式・時刻・局面を確認してください。") from None
        game = _read_game(record)
        if game and game.get("outcome") and result in RESULTS[:3] and result != game["outcome"]:
            raise Invalid("映像の勝敗と選択した試合が異なります。試合を確認してください。")
        if "team" in review and not match_record(record,review):
            raise Invalid("相手の先発・控え・登録CP・技と仮定した編成が異なります。試合を確認してください。")
        snapshot = dict(review=review, topic=topic, focus=focus)
        if visual:
            snapshot["visual"] = visual
        if viewer is not None:
            snapshot["viewer"] = viewer
        if current == snapshot:
            return response(version, current)
        if args["previous"] != version:
            raise Denied("stale_input", 409)
        value = digest([*identity, version, snapshot])
        db.execute("INSERT INTO tournament_video_reviews_v1 VALUES(?,?,?,?,?)",
                   (*identity, value, json.dumps(archive.packed(db, identity, value, snapshot), separators=(",", ":"))))
        return response(value, snapshot)
