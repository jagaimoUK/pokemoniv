"""Owner-bound replay of conditional, explicitly selected video timelines."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from threading import BoundedSemaphore

from pvpoke_battle_video_review import check, number
from pvpoke_child_env import child_environment
from pvpoke_tournament_ai import digest, SPECIES
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import Invalid, _keys

ROOT = Path(__file__).resolve().parent
WORKER = ROOT / "pvpoke_battle_video_team.cjs"
ACTIONS = ("fast", "wait", "charge_0", "charge_1", "switch_0", "switch_1", "switch_2",
           "shield_yes", "shield_no")
SCHEMA = "battle_video_team_v1"
ENGINE_SLOTS = BoundedSemaphore(2)


def revision():
    from pvpoke_tactical_history import engine_revision
    return digest([engine_revision(), sha256(WORKER.read_bytes()).hexdigest()])


def is_hash(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value)


def validate_member(row):
    check(type(row) is list and len(row) == 12)
    check(type(row[0]) is str and SPECIES.fullmatch(row[0]))
    check(all(type(m) is str and re.fullmatch("[A-Z0-9_]{1,60}", m) for m in row[1:4]))
    check(len(set(row[1:4])) == 3)
    for iv in row[4:7]:
        number(iv, 15)
    number(row[7], 100, 2)
    number(row[8], 1500, 10)
    if row[9] is not None:
        number(row[9], 1000, 1)
    number(row[10], 100)
    check(type(row[11]) is list and len(row[11]) == 2)
    for stage in row[11]:
        number(stage, 4, -4)


def validate_team(doc):
    spec = doc["team"]
    check(type(spec) is dict and set(spec) == {
        "schema", "gm", "engine", "start", "teams", "shields", "steps", "reserves"})
    check(spec["schema"] == SCHEMA and is_hash(spec["gm"]) and is_hash(spec["engine"]))
    check(type(spec["teams"]) is list and len(spec["teams"]) == 2)
    for team in spec["teams"]:
        check(type(team) is list and len(team) == 3)
        for row in team:
            validate_member(row)
        check(len({row[0] for row in team}) == 3)
    reserves = spec["reserves"]
    check(type(reserves) is list and len(reserves) in (0, 3))
    for row in reserves:
        validate_member(row)
        check(row[9:] == [None, 0, [0, 0]])
    check(len({row[0] for row in spec["teams"][0]+reserves}) == 3+len(reserves))
    check(type(spec["shields"]) is list and len(spec["shields"]) == 2)
    for value in spec["shields"]:
        number(value, 2)
    check(type(spec["steps"]) is list and 1 <= len(spec["steps"]) <= 259)
    start = number(spec["start"], len(doc["points"])-1)
    previous = start
    for step in spec["steps"]:
        check(type(step) is list and len(step) == 3)
        previous = number(step[0], len(doc["points"])-1, previous+1)
        for action in step[1:]:
            if type(action) is list:
                check(1 <= len(action) <= len(ACTIONS) and all(a in ACTIONS for a in action))
                check(len(set(action)) == len(action))
            else:
                check(action is None or action in ACTIONS)
    for side, actor in enumerate(("self","opponent")):
        prior_shields = sum(i <= start and who == actor and kind == "shield"
                            for i, who, kind in doc["events"])
        check(spec["shields"][side]+prior_shields <= 2)


def pack_team(source, data, mapping, gm):
    """Convert named source PTS into indices only after the sampler has kept them."""
    check(source["source_identity"] == data["source_identity"])
    def row(member):
        return [member[k] for k in ("species","fast","charged1","charged2","atk","def","hp")] + [
            int(member["level"]*2),member["cp"],member.get("hp_points"),member["energy_points"],
            member.get("buffs",[0,0])]
    for party in [*source["teams"], source.get("reserves",[])]:
        for member in party:
            check(type(member["level"]) in (int,float) and member["level"]*2 == int(member["level"]*2))
    return dict(schema=SCHEMA, gm=digest(json.loads(gm.read_bytes())), engine=revision(),
                start=mapping[source["start_pts"]], shields=source["shields"],
                teams=[[row(m) for m in team] for team in source["teams"]],
                reserves=[row(m) for m in source.get("reserves",[])],
                steps=[[mapping[pts], left, right] for pts,left,right in source["steps"]])


def game_data():
    import pvpoke_batch_v2 as engine
    from pvpoke_data_snapshot import SEED
    path = engine.DATA / "gamemaster.json"
    if not path.is_file():
        path = SEED / "gamemaster.json"
    return path.read_bytes()


def calculate(doc, focus, candidate=None, actions=(), finish=False, *, raw=None, scope="", consult=None):
    from pvpoke_team_battle import stage_fixed_gamemaster
    spec = doc["team"]
    if not ENGINE_SLOTS.acquire(blocking=False):
        return {"status":"busy"}
    try:
        if raw is None:
            raw = game_data()
        master = json.loads(raw)
        if revision() != spec["engine"] or digest(master) != spec["gm"]:
            return {"status":"version"}
        catalog = {p["speciesId"]:p for p in master["pokemon"]}
        for team in [spec["teams"][0]+spec["reserves"], spec["teams"][1]]:
            if any(row[0] not in catalog for row in team):
                return {"status":"invalid_team"}
            clauses = {str(catalog[r[0]].get("dex") or r[0].replace("_shadow","")) for r in team}
            if len(clauses) != len(team):
                return {"status":"invalid_team"}
        with stage_fixed_gamemaster(raw, prefix="video-practice-") as pin:
            args = dict(doc=doc, master=str(pin), focus=focus, candidate=candidate, scope=scope,
                        actions=actions, finish=finish, consult=consult)
            proc = subprocess.run(["node",str(WORKER)],input=json.dumps(args,allow_nan=False).encode(),
                                  stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=8,check=True,
                                  cwd=ROOT, env=child_environment({"PVP_PVPOKE_SOURCE":str(ROOT/"vendor/pvpoke")}))
        if len(proc.stdout) > 512000:
            return {"status":"too_many"}
        return json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        return {"status":"timeout"}
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError):
        return {"status":"unavailable"}
    finally:
        ENGINE_SLOTS.release()


def selected(db, owner, ref, expected):
    from pvpoke_tournament_event_analysis import _selected
    record, = _selected(db, owner, [ref])
    identity = (owner, record.roster, record.source)
    row = db.execute("""SELECT version,content FROM tournament_video_reviews_v1
        WHERE owner=? AND roster=? AND source_key=? ORDER BY rowid DESC LIMIT 1""", identity).fetchone()
    if not row or row[0] != expected:
        raise Denied("stale_input",409)
    from pvpoke_battle_video_archive import history_scope, unpacked
    snapshot = unpacked(db, identity, *row)
    doc = snapshot["review"]
    scope = history_scope(identity, record, doc)
    return record, doc, scope, snapshot.get("visual", [])


def visual_anchor(doc, visual, args, *, team):
    """A bookmark identifies a saved source time, never a synthetic engine step."""
    if "visual_us" not in args:
        return None
    stamp = args["visual_us"]
    if type(stamp) is not int or not any(t == stamp for t, _, _ in visual):
        raise Invalid("保存した目視注記の時刻を確認してください。")
    origin = doc.get("stream", {}).get("offset_us", 0) + doc["clock"][3]
    clip = stamp - origin
    if team:
        spec = doc.get("team")
        if not spec:
            raise Invalid("この注記に対応する3対3の局面がありません。")
        indices = [spec["start"], *(s[0] for s in spec["steps"])]
        focus = next((i for i in reversed(indices) if doc["points"][i][2] <= clip), None)
    else:
        focus = min(range(len(doc["points"])), key=lambda i: abs(doc["points"][i][2] - clip))
    if focus != args["focus"]:
        raise Invalid("目視注記と選んだ局面の時刻を確認してください。")
    return stamp


def match_record(record, doc):
    from pvpoke_tournament_event_analysis import _read_game, _list_slots
    slots = _list_slots(record.slots)
    game = _read_game(record)
    if not game or not slots:
        return False
    entries = doc["team"]["teams"][1]
    opponent = [row[0] for row in entries]
    known = [slots[i]["species"] for i in [game["lead"], *game.get("observed_picks",game["bench"])]
             if i is not None and slots[i]["species"]]
    if any(species not in opponent for species in known):
        return False
    if game["lead"] is not None:
        lead = slots[game["lead"]]["species"]
        if lead and lead != opponent[0]:
            return False
    roster = {slot["species"]:slot for slot in slots}
    for member in entries:
        slot = roster.get(member[0])
        if (not slot or slot.get("cp") not in (None, member[8]) or
                slot["fast"] not in (None, member[1]) or
                any(slot[field] not in (None, *member[2:4]) for field in ("charged1","charged2"))):
            return False
    return True


def history(db, owner, scope, kind):
    rows = db.execute("""SELECT id,content FROM tournament_video_exercises_v1
        WHERE owner=? AND scope=? AND kind=? ORDER BY rowid DESC LIMIT 40""", (owner,scope,kind))
    return [dict(id=key,**json.loads(blob)) for key,blob in rows]


def persist(db, owner, scope, kind, payload):
    key = digest([scope,kind,payload])
    db.execute("""INSERT INTO tournament_video_exercises_v1(owner,scope,kind,id,content)
        VALUES(?,?,?,?,?) ON CONFLICT(owner,scope,kind,id) DO NOTHING""",
        (owner,scope,kind,key,json.dumps(payload,separators=(",",":"),allow_nan=False)))
    return key


def request_team(registry, owner, args):
    _keys(args, ("ref","version","focus","candidate","actions","finish","save"), ("visual_us",))
    with closing(registry._db()) as db, db:
        db.execute("BEGIN")
        record,doc,scope,visual = selected(db,owner,args["ref"],args["version"])
        if "team" not in doc:
            return {"status":"missing_team"}
        if not match_record(record,doc):
            return {"status":"record_conflict"}
    actions, candidate, finish = args["actions"], args["candidate"], args["finish"]
    focus = args["focus"]
    points = {doc["team"]["start"], *(step[0] for step in doc["team"]["steps"])}
    if (type(focus) is not int or focus not in points or
            type(actions) is not list or len(actions)>64 or not all(a in ACTIONS for a in actions) or
            type(finish) is not bool or type(args["save"]) is not bool or
            (candidate is not None and not is_hash(candidate)) or
            (actions and candidate is None) or ((finish or args["save"]) and not actions)):
        raise Invalid("選んだ時刻と行動を確認してください。")
    anchor = visual_anchor(doc, visual, args, team=True)
    if any(i <= focus and who == "result" for i,who,_ in doc["events"]):
        return {"status":"finished"}
    result = calculate(doc,focus,candidate,actions,finish,scope=scope)
    if result["status"] != "ok":
        return result
    # Compute outside the SQLite write lock. Recheck ownership, record revision
    # and the exact analysis again before returning or publishing a result.
    with closing(registry._db()) as db, db:
        db.execute("BEGIN IMMEDIATE" if args["save"] else "BEGIN")
        if selected(db,owner,args["ref"],args["version"])[2] != scope:
            raise Denied("stale_input",409)
        if args["save"]:
            payload = dict(focus=focus, candidate=candidate, actions=actions, finish=finish,
                           outcome=result["outcome"],turns=result["turns"],elapsed=result["elapsed"],
                           start=result["start"],state=result["state"],steps=result["steps"])
            if anchor is not None:
                payload["visual_us"] = anchor
            result["saved_id"] = persist(db,owner,scope,"team",payload)
            result["history"] = history(db,owner,scope,"team")
    return result
