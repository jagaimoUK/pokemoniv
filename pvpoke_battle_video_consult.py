"""Saved, source-bound practice questions. Only local native simulations are used."""
from bisect import bisect_left
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path

from pvpoke_battle_video_team import calculate, history, is_hash, match_record, persist, selected, visual_anchor
from pvpoke_tournament_ai import digest
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_event_analysis import _read_game
from pvpoke_tournament_registry import Invalid, _keys

TOPICS = ("review","selection","timing","switch","shield","energy","intent","practice")
SCHEMA = "battle_video_consult_v1"


def moment(doc, i):
    p = doc["points"][i]
    offset = doc.get("stream",{}).get("offset_us",0)
    return dict(focus=i, pts=p[1], clip_us=p[2], source_us=offset+doc["clock"][3]+p[2],
                hp=p[3:5], quality=p[7],
                labels=[[who,k] for n,who,k in doc["events"] if n == i])


def landmarks(doc, focus, visual=()):
    """Visible events and drops, without attributing a cause or crossing gaps."""
    found = {}
    result = [i for i,who,_ in doc["events"] if who=="result"]
    end = result[0] if result else len(doc["points"])-1
    if focus > end:
        raise Invalid("試合終了後の時刻です。終了までの局面を選んでください。")
    for i,who,k in doc["events"]:
        if who == "result" or k in ("shield","switch","fast_cancel"):
            found[i] = moment(doc,i)
    origin = doc.get("stream", {}).get("offset_us", 0) + doc["clock"][3]
    switches = [[t-origin for t,who,k in visual if who == actor and k == "switch"]
                for actor in ("self", "opponent")]
    finish = next((t-origin for t,who,_ in visual if who == "result"), None)
    drops = []
    for i,p in enumerate(doc["points"][1:end+1],1):
        if finish is not None and p[2] > finish:
            break
        prev = doc["points"][i-1]
        if (p[-1] in ("gap","excluded") or prev[-1] in ("gap","excluded") or
                p[2]-prev[2]>2000000 or
                any(j in (i-1,i) and k=="switch" for j,_,k in doc["events"])):
            continue
        for side in (0,1):
            # A replacement's HP bar cannot measure damage to the outgoing Pokémon.
            times = switches[side]
            j = bisect_left(times, prev[2])
            if j < len(times) and times[j] <= p[2]:
                continue
            a,b = prev[3+side],p[3+side]
            if a is not None and b is not None and a-b>=30:
                drops.append((a-b,i,side))
    for diff,i,side in sorted(drops,reverse=True)[:4]:
        found.setdefault(i,moment(doc,i)).setdefault("drops",[]).append([side,diff,i-1])
    # Preserve the selected point and result even when many events overlap.
    keep = {focus,*result}
    for i in sorted(found,key=lambda j:(abs(doc["points"][j][2]-doc["points"][focus][2]),j)):
        if len(keep) >= 10:
            break
        keep.add(i)
    return [found.get(i) or moment(doc,i) for i in sorted(keep)]


def consultation(record, doc, scope, focus, candidate, exercise, visual=(), anchor=None):
    game = _read_game(record)
    if not game:
        return {"status":"record_conflict"}
    markers = landmarks(doc,focus,visual)
    if candidate is None:
        calculation = {"status":"choose_candidate" if "team" in doc else "missing_team"}
    else:
        if "team" not in doc or not match_record(record,doc):
            return {"status":"record_conflict"}
        if focus not in {doc["team"]["start"],*(s[0] for s in doc["team"]["steps"])}:
            return {"status":"stale"}
        trial = ({k:exercise[k] for k in ("actions","outcome","turns","finish")}
                 if exercise else {"actions":[]})
        calculation = calculate(doc,focus,candidate,scope=scope,consult=trial)
        if calculation["status"]!="ok":
            return calculation
    report = dict(schema=SCHEMA,focus=focus,candidate=candidate,
                  exercise=exercise.get("id") if exercise else None,
                  result=game.get("outcome"),clock=doc["clock"][:2],
                  evidence=markers,calculation=calculation,
                  engine=doc.get("team",{}).get("engine"),
                  analysis=sha256(Path(__file__).with_suffix(".cjs").read_bytes()).hexdigest())
    if visual:
        # Keep the saved discussion compact. Never turn manual times into PTS.
        at = anchor if anchor is not None else moment(doc, focus)["source_us"]
        keep = {i for i,(_,who,_) in enumerate(visual) if who == "result"}
        prior = next((i for i in reversed(range(len(visual)))
                      if visual[i][1] == "opponent" and visual[i][0] <= at), None)
        if prior is not None:
            keep.add(prior)
        for i in sorted(range(len(visual)), key=lambda i: abs(visual[i][0]-at)):
            if len(keep) >= 10:
                break
            keep.add(i)
        report["visual"] = [visual[i] for i in sorted(keep)]
        if anchor is not None:
            report["visual_us"] = anchor
    # An edit outside the displayed ten rows must also invalidate a stale save.
    report["calculation_id"] = digest([scope,report,visual] if visual else [scope,report])
    return {"status":"ok","report":report}


def request_consultation(registry, owner, args):
    _keys(args,("ref","version","focus","candidate","exercise","questions","confirm"),("lineup","visual_us"))
    lineup = args.get("lineup")
    candidate, key, confirm = args["candidate"],args["exercise"],args["confirm"]
    questions, focus = args["questions"], args["focus"]
    if (any(v is not None and not is_hash(v) for v in (candidate,key,confirm)) or
            type(focus) is not int or (key is not None and candidate is None) or
            (lineup is not None and (type(lineup) is not int or not 0<=lineup<60)) or
            type(questions) is not list or not 1<=len(questions)<=len(TOPICS) or
            not all(q in TOPICS for q in questions) or len(set(questions))!=len(questions)):
        raise Invalid("相談する局面と質問を確認してください。")
    with closing(registry._db()) as db, db:
        db.execute("BEGIN")
        record,doc,scope,visual = selected(db,owner,args["ref"],args["version"])
        if not 0<=focus<len(doc["points"]):
            raise Invalid("該当する映像時刻がありません。")
        anchor = visual_anchor(doc, visual, args, team=candidate is not None)
        exercise = None
        if key is not None:
            row = db.execute("""SELECT content FROM tournament_video_exercises_v1
                WHERE owner=? AND scope=? AND kind='team' AND id=?""",(owner,scope,key)).fetchone()
            if row is None:
                raise Denied("stale_input",409)
            exercise = dict(id=key,**json.loads(row[0]))
            if exercise["candidate"]!=candidate or exercise["focus"]!=focus:
                raise Denied("stale_input",409)
    result = consultation(record,doc,scope,focus,candidate,exercise,visual,anchor)
    if result["status"]!="ok":
        return result
    report = result["report"]
    if lineup is not None and ("selection" not in questions or
            report["calculation"].get("selection",{}).get("status")!="ok"):
        raise Invalid("比較する選出を確認してください。")
    if confirm is not None and confirm!=report["calculation_id"]:
        raise Denied("stale_input",409)
    with closing(registry._db()) as db, db:
        db.execute("BEGIN IMMEDIATE" if confirm else "BEGIN")
        if selected(db,owner,args["ref"],args["version"])[2]!=scope:
            raise Denied("stale_input",409)
        if confirm:
            payload = dict(focus=focus,questions=questions,report=report,lineup=lineup)
            result["saved_id"] = persist(db,owner,scope,"consult",payload)
            result["consultations"] = history(db,owner,scope,"consult")
    return result
