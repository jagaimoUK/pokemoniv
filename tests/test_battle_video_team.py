"""Synthetic turn clocks and the private saved-record boundary, with the native engine."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from pvpoke_battle_video_review import validate
from pvpoke_battle_video_team import calculate, pack_team
from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry

FIX = Path(__file__).resolve().parent / "fixtures"
MASTER = FIX / "strategy_gamemaster.json"
ROWS = json.loads((FIX / "strategy_rows.json").read_text())[:6]
RAW = MASTER.read_bytes()


def document(*moves, times=None):
    times = times or [i*500 for i in range(1,len(moves)+1)]
    source = {"source_identity":{"sha256":"0"*64}}
    entries = [dict(r,energy_points=0) for r in ROWS]
    entries[0]["fast"] = "WATER_GUN"
    spec = dict(**source, start_pts=7, shields=[2,2],
                teams=[[entries[i] for i in side] for side in ([0,1,4],[2,3,5])],
                reserves=[entries[i] for i in (2,3,5)],
                steps=[[7+t,a,b] for t,(a,b) in zip(times,moves,strict=True)])
    points = [[i,7+t,1000*t,None,None,None,None,"partial"] for i,t in enumerate([0,*times])]
    team = pack_team(spec,source,{p[1]:p[0] for p in points},MASTER)
    doc = dict(schema="battle_video_review_v1",asset="a"*64,method="profile",sampled=False,
               clock=[1,1000,7,0],engine=None,points=points,windows=[],events=[],team=team)
    validate(doc)
    return doc


def solve(doc, focus=None, *args, **options):
    validate(doc)
    return calculate(doc,len(doc["points"])-1 if focus is None else focus,*args,raw=RAW,**options)


@skipUnless(shutil.which("node"), "native engine requires Node")
class TeamTests(TestCase):
    def test_both_benches_keep_damage_energy_and_reenter_after_timer(self):
        doc = document(("fast","fast"),("fast","wait"),("fast","wait"),
                       ("switch_1","switch_1"), *([("wait","wait")]*90),("switch_0","switch_0"))
        doc["events"] = [[t,w,"switch"] for t in (4,95) for w in ("self","opponent")]
        for side in doc["team"]["teams"]:
            side[1][9:11] = [40,38]
        result = solve(doc,4)
        left,right = result["options"][0]["sides"]
        for side,hp,energy in [(left,158,9),(right,190,11)]:
            self.assertEqual((side["active"],side["switch_ms"]),(1,45000))
            self.assertEqual(side["team"][0][1:4:2],[hp,energy])
            self.assertEqual(side["team"][1][1:4:2],[40,38])
        only, = solve(doc)["options"]
        for i in range(2):
            self.assertEqual(only["sides"][i]["active"],0)
            self.assertEqual(only["sides"][i]["team"],result["options"][0]["sides"][i]["team"])
        doc["team"]["steps"][4][1] = "switch_0"
        self.assertEqual(solve(doc,5)["status"],"illegal")

    def test_simultaneous_charges_keep_both_orders_after_one_path_is_filtered(self):
        doc = document(("charge_0",["wait","charge_0"]),("wait","shield_yes"),times=[500,10000])
        teams = doc["team"]["teams"]
        teams[0][0][10] = 60
        teams[1][0] = deepcopy(teams[0][0])
        variants = solve(doc,1)["options"]
        self.assertEqual({v["first_cmp"] for v in variants},{"self","opponent",None})
        doc["events"] = [[2,"opponent","shield"]]
        paths = solve(doc)["options"]
        self.assertEqual({p["phase"] for p in paths},{"turn","shield"})
        self.assertTrue(all(p["sides"][1]["shields"]==1 for p in paths))
        own_prompt, = [p for p in paths if p["phase"]=="shield"]
        replay = solve(doc,2,own_prompt["id"],["shield_yes"])
        self.assertEqual(replay["start"]["legal"],["shield_yes","shield_no"])
        self.assertEqual(replay["state"]["shields"],1)
        self.assertEqual(replay["state"]["opponent_shields"],1)
        doc["points"][2][1:3] = [607,600000]
        self.assertEqual(solve(doc)["status"],"clock_conflict")

    def test_hidden_action_missing_frames_and_invalid_guesses_do_not_confirm(self):
        doc = document((None,None))
        paths = solve(doc)["options"]
        self.assertEqual(len(paths),16)
        doc["events"] = [[1,"self","fast_hit"],[1,"opponent","fast_start"]]
        only, = solve(doc)["options"]
        self.assertEqual(only["actions"],[["fast","fast"]])
        self.assertEqual(only["initial"],solve(doc,1,only["id"])["state"])
        self.assertEqual(only["hits"],[1,0])
        self.assertTrue(only["queued"])
        self.assertEqual(solve(doc,1,only["id"],["charge_0"])["status"],"illegal")
        self.assertEqual(solve(doc,1,only["id"],scope="elsewhere")["status"],"stale")
        doc["points"][0][-1] = "gap"
        self.assertEqual(solve(doc)["status"],"gap")
        doc["points"][0][-1] = "partial"
        doc["points"][1][3] = 150
        self.assertEqual(solve(doc)["status"],"hp_conflict")
        self.assertEqual(solve(document((None,None),(None,None)))["status"],"too_many")

    def test_unaligned_evidence_drift_and_double_credit(self):
        doc = document(("fast","wait"),("fast","wait"))
        doc["team"]["steps"] = [[2,"fast","wait"]]
        doc["points"][1][1:3] = [257,250000]
        doc["points"][2][1:3] = [507,500000]
        doc["events"] = [[i,"self","fast_hit"] for i in (1,2)]
        self.assertEqual(solve(doc)["status"],"event_conflict")
        doc["events"] = []
        doc["points"][1][3] = 100
        self.assertEqual(solve(doc)["status"],"hp_conflict")
        doc["points"][1][3] = None
        doc["points"][1][-1] = "gap"
        self.assertEqual(solve(doc)["status"],"gap")
        doc["points"][1][-1] = "partial"
        side = ["unresolved",[0],None,[["WATER_GUN",1,3,None]]]
        doc.update(engine=["0"*64,"1"*64,False],windows=[[0,1,[0,1],side,side]])
        self.assertEqual(solve(doc)["status"],"window_conflict")
        self.assertEqual(solve(document(("wait","wait"),("wait","wait"),times=[640,1280]))["status"],
                         "clock_conflict")

    def test_start_cannot_reset_pending_moves_and_switch_timer(self):
        doc = document(("wait","fast"),("wait","fast"))
        doc["team"]["start"] = 1
        doc["team"]["steps"].pop(0)
        for kind in ("fast_start","switch"):
            doc["events"] = [[1,"opponent",kind],[2,"opponent",kind]]
            self.assertEqual(solve(doc)["status"],"origin_unknown")

    def test_queued_move_interruption_and_forced_replacement(self):
        doc = document(("fast","fast"),("fast","wait"),("wait","switch_1"))
        doc["team"]["teams"][1][0][9] = 4
        doc["events"] = [[2,"opponent","fast_cancel"],[3,"opponent","switch"]]
        self.assertEqual(solve(doc,2)["options"][0]["phase"],"replace")
        only, = solve(doc)["options"]
        self.assertEqual(only["hits"],[2,0])
        self.assertEqual(only["sides"][1]["team"][0][1],0)
        self.assertEqual(only["sides"][1]["switch_ms"],0)
        doc["events"][0][2] = "fast_hit"
        self.assertEqual(solve(doc)["status"],"event_conflict")

    def test_no_cross_version_or_noncanonical_payload(self):
        for mutate in (lambda t:t.update(extra=1), lambda t:t.update(start=True),
                       lambda t:t.update(shields=[1,3]), lambda t:t.update(steps=[[1,[],None]]),
                       lambda t:t["teams"][0][0].append("anything"),
                       lambda t:t["reserves"][1].__setitem__(10,3)):
            doc = document(("wait","wait"))
            mutate(doc["team"])
            with self.assertRaises(ValueError):
                validate(doc)
        doc = document(("wait","wait"))
        doc["team"]["engine"] = "0"*64
        self.assertEqual(solve(doc)["status"],"version")
        doc = document(("wait","wait"))
        doc["team"]["teams"][0][0][8] += 5
        self.assertEqual(solve(doc)["status"],"invalid_team")
        doc = document(("wait","wait"))
        doc["events"] = [[1,"result","unknown"]]
        self.assertEqual(solve(doc)["status"],"finished")


class SavedGame:
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory()))
        catalog = dict(ready=True,species={row["speciesId"]:row for row in json.loads(RAW)["pokemon"]})
        self.store = TournamentRegistry(path,lambda:catalog)
        self.actor = server_actor(private_root_key=True)
        self.other = server_actor(verified_subject="other",authorized_admin_subject="other")
        self.enterContext(patch("pvpoke_battle_video_team.game_data",return_value=RAW))
        slots = [{k:v for k,v in r.items() if k in {"species","fast","charged1","charged2","cp"}}
                 for r in ROWS]
        del slots[-1]["cp"]
        roster = self.call("save-roster",name="Synthetic",slots=slots)["roster_id"]
        for i in range(2):
            self.call("save-game",roster_id=roster,lead=2,bench=[3,5],outcome="loss")
        self.records = self.call("list-records")
        self.refs = [row["ref"] for row in self.records["records"]]

    def call(self,operation,actor=None,**args):
        result = self.store.request(actor or self.actor,dict(operation=operation,**args))
        self.assertFalse(result.get("errors"),result)
        return result

    def save(self,doc,index=0,previous=None,**options):
        value = self.call("save-video-review",ref=self.refs[index],review=doc,focus=1,
                          previous=previous,topic="timing",**options)
        return dict(ref=self.refs[index],version=value["version"],focus=1)


@skipUnless(shutil.which("node"), "native engine requires Node")
class PrivateRematch(SavedGame,TestCase):
    def visual_document(self):
        doc = document(("fast","fast"),("wait","wait"),("wait","wait"),times=[500,750,1000])
        del doc["team"]["steps"][1]
        doc["clock"][2:] = [-243, 250_000]
        doc["stream"] = dict(schema="battle_video_stream_position_v1",boundary="manual",
                             offset_us=60_000_000,end_us=2_000_000)
        return doc, [[60_750_000,"self","switch"], [61_000_000,"opponent","shield"]]

    def team_request(self, ref):
        preview = dict(candidate=None,actions=[],finish=False,save=False)
        option, = self.call("video-team",**ref,**preview)["options"]
        return dict(ref,candidate=option["id"],actions=["switch_1"],finish=True,save=True)

    def test_saved_visual_times_keep_native_result_and_history(self):
        doc, marks = self.visual_document()
        ref = self.save(doc,visual=marks)
        args = self.team_request(ref)
        preview = self.call("video-team",**dict(args,save=False),visual_us=marks[0][0])
        self.assertEqual(preview["status"],"ok")
        self.assertNotIn("saved_id",preview)
        self.assertEqual(self.call("read-video-review",ref=ref["ref"])["history"],[])
        with patch("pvpoke_battle_video_team.calculate", wraps=calculate) as engine:
            legacy = self.call("video-team",**args)
            self.assertEqual(legacy["status"],"ok")
            legacy_call = engine.call_args
            self.assertNotIn("visual_us",legacy["history"][0])
            for stamp, _, _ in marks:
                with self.subTest(stamp=stamp):
                    linked = self.call("video-team",**args,visual_us=stamp)
                    self.assertEqual(engine.call_args,legacy_call)
                    self.assertEqual({k:v for k,v in linked.items() if k not in {"saved_id","history"}},
                                     {k:v for k,v in legacy.items() if k not in {"saved_id","history"}})
                    self.assertEqual(linked,self.call("video-team",**args,visual_us=stamp))
        read = self.call("read-video-review",ref=ref["ref"])
        self.assertEqual(read["saved"]["visual"],marks)
        self.assertEqual(read["history"],linked["history"])
        self.assertCountEqual([(item["focus"],item.get("visual_us")) for item in read["history"]],
                              [(1,None),(1,60_750_000),(1,61_000_000)])
        self.assertEqual(self.call("list-records"),self.records)

    def test_visual_time_requires_saved_mark_and_its_latest_team_step(self):
        doc, marks = self.visual_document()
        first = self.save(doc,visual=marks)
        second = self.save(doc,1,visual=[[61_250_000,"opponent","switch"]])
        args = self.team_request(first)
        other_args = self.team_request(second)

        for case, request in {
            "unrecorded source time": dict(args,visual_us=60_750_001),
            "elapsed time": dict(args,visual_us=500_000),
            "boolean": dict(args,visual_us=True),
            "earlier focus": dict(args,visual_us=60_750_000,focus=0),
            "later focus": dict(args,visual_us=61_000_000,focus=3),
            "other game's mark": dict(other_args,visual_us=60_750_000),
        }.items():
            with self.subTest(case=case):
                result = self.store.request(self.actor,dict(operation="video-team",**request))
                self.assertTrue(result.get("errors"),result)
        for ref in (first, second):
            self.assertEqual(self.call("read-video-review",ref=ref["ref"])["history"],[])

    def test_separate_game_owner_version_and_idempotent_history(self):
        self.assertEqual(len(self.records["rosters"][0]["slots"]),6)
        self.assertTrue(all(r["outcome"]=="loss" and not r["unverified"] for r in self.records["records"]))
        doc = document(("fast","fast"))
        first,second = self.save(doc), self.save(doc,1)
        args = dict(candidate=None,actions=[],finish=False,save=False)
        only, = self.call("video-team",**first,**args)["options"]
        args.update(candidate=only["id"],actions=["switch_1"],finish=True,save=True)
        with self.assertRaises(Denied):
            self.call("video-team",self.other,**first,**args)
        self.assertEqual(self.call("video-team",**second,**args)["status"],"stale")
        a = self.call("video-team",**first,**args)
        b = self.call("video-team",**first,**args)
        self.assertEqual(a,b)
        self.assertEqual(len(a["history"]),1)
        self.assertEqual(a["state"]["own"][0]["energy"],3)
        self.assertNotIn("opponent_energy",a["state"])
        self.assertEqual(self.call("list-records"),self.records)
        self.assertEqual(self.call("read-video-review",ref=self.refs[0])["history"],a["history"])
        self.assertFalse(self.call("read-video-review",ref=self.refs[1])["history"])
        doc["asset"] = "b"*64
        updated = self.save(doc,previous=first["version"])
        with self.assertRaises(Denied):
            self.call("video-team",**first,**args)
        self.assertEqual(self.call("video-team",**updated,**args)["status"],"stale")
        self.assertFalse(self.call("read-video-review",ref=self.refs[0])["history"])

    def test_conflicting_roster_and_client_supplied_outcome(self):
        doc = document(("fast","fast"))
        ref = self.save(doc)
        doc["team"]["teams"][1][0][8] = 1480
        invalid = dict(operation="save-video-review",ref=self.refs[0],review=doc,
                       focus=1,previous=ref["version"],topic="timing")
        self.assertTrue(self.store.request(self.actor,invalid)["errors"])
        self.assertEqual(self.call("read-video-review",ref=self.refs[0])["version"],ref["version"])
        doc["team"]["teams"][1][0][8] = 1499
        doc["team"]["teams"][1][0][1] = "ROCK_SMASH"
        self.assertTrue(self.store.request(self.actor,invalid)["errors"])
        args = dict(candidate=None,actions=[],finish=False,save=False)
        bad = dict(operation="video-team",**ref,**args,outcome="self_ko_win")
        self.assertTrue(self.store.request(self.actor,bad)["errors"])
