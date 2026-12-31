"""Bounded R01 review details. All parts and their index are written in one transaction."""
import json
import re
from pvpoke_tournament_ai import digest
from pvpoke_tournament_budget import Denied

V2 = "battle_video_review_v2"
MAX_POINTS = 4096
MAX_DOCUMENT = 240_000
BLOCK = 128
SIDES = ("self", "opponent")


def require(ok):
    if not ok:
        raise ValueError("invalid video detail")


def integer(n, low, high):
    return type(n) is int and low <= n <= high


def pair(v, upper):
    return type(v) is list and len(v) == 2 and integer(v[0], 0, upper) and integer(v[1], v[0], upper)


def move(v):
    return type(v) is str and re.fullmatch(r"[A-Z0-9_]{1,60}", v)


def validate_reconstruction(doc):
    data = doc["reconstruction"]
    require(type(data) is dict and set(data) == {"anchors", "spans"})
    anchors = data["anchors"]
    require(type(anchors) is list and 2 <= len(anchors) <= len(doc["points"]))
    times = {}
    last_i = last_t = -1
    for row in anchors:
        require(type(row) is list and len(row) == 2)
        i, t = row
        require(integer(i, last_i + 1, len(doc["points"]) - 1) and integer(t, last_t + 1, MAX_POINTS))
        if last_i >= 0:
            elapsed = doc["points"][i][2] - doc["points"][last_i][2]
            require(t - last_t <= (elapsed + 499_999)//500_000 + 3)
        times[i] = t
        last_i, last_t = i, t
    require(type(data["spans"]) is list and 1 <= len(data["spans"]) <= 240)
    previous = 0
    for span in data["spans"]:
        require(type(span) is dict and set(span) == {"a", "b", "result", "actions"})
        a, b, result = span["a"], span["b"], span["result"]
        require(integer(a, previous, last_i) and integer(b, a+1, last_i) and a in times and b in times)
        previous = b
        require(type(result) is dict)
        length = result["turns"]
        require(integer(length, 1, 60) and times[b] - times[a] == length)
        ok = result["status"] == "ok"
        require(result["rules"] in ("current", "legacy", "unknown"))
        require(result["status"] in ("ok", "truncated", "unsupported", "conflict", "unknown_rules", "unverified"))
        require(set(result) == {"status", "rules", "turns"} | (set(SIDES) if ok else set()))
        require(type(span["actions"]) is list and len(span["actions"]) <= 4 * length)
        used = set()
        for action in span["actions"]:
            require(type(action) is dict and {"turn", "side", "type"} <= set(action)
                    <= {"turn", "side", "type", "move", "shielded"})
            require(integer(action["turn"], 1, length) and action["side"] in SIDES)
            require(action["type"] in ("fast", "charge", "wait", "switch", "replace", "post_switch"))
            entry = (action["turn"], action["side"], action["type"] in ("replace","post_switch"))
            require(entry not in used)
            used.add(entry)
            if "move" in action:
                require(action["type"] in ("fast", "charge") and move(action["move"]))
            if "shielded" in action:
                require(action["type"] == "charge" and type(action["shielded"]) is bool)
        if not ok:
            continue
        require(result["rules"] == "current" and doc["engine"] and doc["engine"][2] is True)
        require(all(p[7] != "excluded" for p in doc["points"][a:b+1]))
        for side in SIDES:
            s = result[side]
            require(type(s) is dict and set(s) == {"fast", "count", "energy", "startTurns", "hitTurns", "cancelTurns"})
            f = s["fast"]
            require(f is None or (type(f) is list and len(f) == 2 and move(f[0]) and integer(f[1], 1, 5)))
            require(pair(s["energy"], 100) and pair(s["count"], length))
            for key in ("startTurns", "hitTurns", "cancelTurns"):
                ts = s[key]
                require(type(ts) is list and len(ts) <= length and all(integer(t, 1, length) for t in ts))
                require(ts == sorted(set(ts)))
            require(len(s["hitTurns"]) <= s["count"][0] and not set(s["hitTurns"]).intersection(s["cancelTurns"]))


def validate_viewer(review, viewer):
    """Source times, never DOM indices. Null in the append-only edit list explicitly clears a correction."""
    require(type(viewer) is dict and set(viewer) == {"marks", "edits", "position"})
    stream = review.get("stream", {})
    offset = stream.get("offset_us", 0)
    start = review["clock"][3]
    end = stream.get("end_us", start + review["points"][-1][2] + 1)

    def inside(t):
        return integer(t, start+offset, end+offset-1)

    require(viewer["position"] is None or inside(viewer["position"]))
    marks = viewer["marks"]
    require(type(marks) is list and len(marks) <= 256 and all(inside(t) for t in marks))
    require(marks == sorted(set(marks)))
    edits = viewer["edits"]
    require(type(edits) is list and len(edits) <= 512)
    for row in edits:
        require(type(row) is list and len(row) == 3)
        t, side, energy = row
        require(inside(t) and side in SIDES and (energy is None or integer(energy, 0, 100)))


def history_scope(identity, record, review):
    # A bookmark upgrades storage without changing the observed game or
    # practice assumptions. Keep the original consultation/exercise keys.
    # Caption candidates are visible notes only; not calculation/history inputs.
    calculation = {k:v for k,v in review.items() if k != "caption_candidates"}
    if review["schema"] == V2 and "reconstruction" not in review and len(review["points"]) <= 260:
        calculation = dict(calculation, schema="battle_video_review_v1")
    return digest([*identity, record.raw, record.slots, calculation])


def packed(db, identity, version, snapshot):
    review = snapshot["review"]
    if review["schema"] != V2:
        return snapshot
    head = dict(review)
    points = head.pop("points")
    manifest = []
    for start in range(0, len(points), BLOCK):
        part = points[start:start+BLOCK]
        index = len(manifest)
        checksum = digest([version, index, part])
        db.execute("INSERT INTO tournament_video_parts_v2 VALUES(?,?,?,?,?,?)",
                   (*identity, version, index, json.dumps(part, separators=(",", ":"))))
        manifest.append([len(part), checksum])
    return dict(snapshot, review=head, parts=manifest, point_count=len(points))


def unpacked(db, identity, version, content):
    try:
        snap = json.loads(content)
        review = snap["review"]
        schema = review["schema"]
        if schema == "battle_video_review_v1":
            require(type(review["points"]) is list and 1 <= len(review["points"]) <= 260)
            return snap
        require(schema == V2)
        manifest = snap.pop("parts", None)
        count = snap.pop("point_count", None)
        require(integer(count, 1, MAX_POINTS) and type(manifest) is list and len(manifest) == (count+BLOCK-1)//BLOCK)
        rows = db.execute("""SELECT part,content FROM tournament_video_parts_v2
            WHERE owner=? AND roster=? AND source_key=? AND version=? ORDER BY part""", (*identity, version))
        points = []
        for index, raw in rows:
            require(index == len(points)//BLOCK and index < len(manifest))
            part = json.loads(raw)
            require(type(part) is list and len(part) == min(BLOCK, count-len(points))
                    and manifest[index] == [len(part), digest([version,index,part])])
            points.extend(part)
        require(len(points) == count)
        snap["review"]["points"] = points
    except (TypeError, ValueError, IndexError, KeyError, RecursionError):
        raise Denied("incomplete_video_review", 409) from None
    return snap
