"""Synthetic private registry. No provider or application credentials."""
from copy import deepcopy
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase

from pvpoke_rl_team_env import ThreeVThreeEnvironment
from pvpoke_tactical_replay_eligibility import CHECKPOINT_SCHEMA
from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_event_analysis import (
    EXACT_RESUME_REQUIRED,
    EXACT_RESUME_SCHEMA,
    assess_exact_resume,
    prepare,
    valid_report,
)
from pvpoke_tournament_registry import TournamentRegistry
from test_rl_team_env import GAME_DATA, action_for, rosters
from test_tournament_registry import CAT, SLOTS


class RecordSelection(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))
        self.catalog = deepcopy(CAT)
        self.store = TournamentRegistry(self.path, lambda: self.catalog)
        self.owner = server_actor(private_root_key=True)
        self.other = server_actor(verified_subject="second", authorized_admin_subject="second")
        self.own = [None]*6

    def call(self, op, actor=None, **args):
        data = self.store.request(actor or self.owner, dict(operation=op, **args))
        self.assertFalse(data.get("errors"), data)
        return data

    def roster(self, name="合成同名", actor=None, **extra):
        return self.call("save-roster", actor, name=name, slots=extra.pop("slots", SLOTS), **extra)

    def game(self, roster, outcome="loss", actor=None, **kwargs):
        return self.call("save-game", actor, roster_id=roster["roster_id"], outcome=outcome,
                         lead=0, bench=[1,2], **kwargs)

    def refs(self, actor=None):
        return [r["ref"] for r in self.call("list-records", actor)["records"]]

    def analyze(self, refs, actor=None):
        return self.call("prepare-record-analysis", actor, refs=refs, own=self.own)

    def test_review_requires_current_authorized_record_and_exact_observations(self):
        from pvpoke_tournament_event_analysis import verify_role_records
        self.game(self.roster())
        ref, = self.refs()
        packet = self.call("read-match-review", ref=ref)
        enemy = [{k:v or "" for k,v in s.items()} for s in packet["slots"]]
        args = dict(review_ref=ref, enemy=enemy, side="own", observed=[0,1,2], lead=0)
        verify_role_records(self.store,self.owner,args)
        for actor,change in ((self.other,{}),(self.owner,dict(review_ref="a"*64)),
                             (self.owner,dict(observed=[1,0,2])),(self.owner,dict(lead=None)),
                             (self.owner,dict(enemy=list(reversed(enemy))))):
            with self.assertRaises(Denied):
                verify_role_records(self.store,actor,{**args,**change})
        self.call("correct-match-review",ref=ref,lead=0,bench=[1,2],outcome="win",own=None)
        with self.assertRaises(Denied):
            verify_role_records(self.store,self.owner,args)

    def link(self, refs, event):
        return self.call("link-records", refs=refs, event_id=event)

    def original(self):
        with closing(sqlite3.connect(self.store.history.path.as_uri()+"?mode=ro",uri=True)) as db:
            tables = [t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                      if t not in ("tournament_record_events_v1","tournament_record_materials_v1","tournament_materials_v1")]
            return {t: db.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall() for t in tables}

    def test_self_reported_selection_reflection_is_explicit_scoped_and_idempotent(self):
        fields = ("species","fast","charged1","charged2")
        own = [{k: row[k] for k in fields} for row in SLOTS]
        context = dict(own=own, ruleset="cp1500-lv50", stats=[[None]*4 for _ in own])
        self.assertEqual(self.call("list-selection-reflections",**context)["counts"],{})
        value = dict(**context,id="a"*32,reason="lured",picks=[0,2,1],opponents=own[::-1])
        for _ in range(2):
            self.assertEqual(self.call("save-selection-reflection",**value)["counts"],{"lured":1})
        self.assertEqual(self.call("list-selection-reflections",self.other,**context)["counts"],{})
        self.assertEqual(self.call("list-selection-reflections",**dict(context,ruleset="cp2500"))["counts"],{})
        with self.assertRaises(Denied):
            self.call("save-selection-reflection",**dict(value,reason="overcommitted"))

    def test_correction_replay_requires_the_applied_revision_to_be_current(self):
        for supersession in ("correction", "event_link"):
            with self.subTest(supersession=supersession):
                roster = self.roster(name=supersession)
                recorded = self.game(roster)
                ref = next(r["ref"] for r in self.call("list-records")["records"]
                           if r["series_id"] == recorded["series_id"])
                original = self.original()["tournament_games_v1"]
                first = dict(ref=ref, lead=1, bench=[2, 0], outcome="win", own=None)
                applied = self.call("correct-match-review", **first)["ref"]
                count = len(self.original()["tournament_match_edits_v1"])
                self.assertEqual(self.call("correct-match-review", **first)["ref"], applied)
                self.assertEqual(self.call("correct-match-review", **dict(first, ref=applied))["ref"], applied)
                self.assertEqual(len(self.original()["tournament_match_edits_v1"]), count)
                if supersession == "correction":
                    current = self.call("correct-match-review", **dict(first, ref=applied, outcome="draw"))["ref"]
                else:
                    event = self.call("save-event", name="Synthetic Cup")["event"]["event_id"]
                    current, = self.link([applied], event)["refs"]
                with self.assertRaises(Denied) as conflict:
                    self.call("correct-match-review", **first)
                self.assertEqual((conflict.exception.status, conflict.exception.reason), (409, "stale_input"))
                with self.assertRaises(Denied):
                    self.call("correct-match-review", self.other, **first)
                latest = self.call("read-match-review", ref=current)["matches"][0]
                self.assertEqual(latest["observation"]["outcome"], "draw" if supersession == "correction" else "win")
                self.assertEqual(self.original()["tournament_games_v1"], original)

    def test_match_review_correction_conflict_and_restored_reflection(self):
        roster = self.roster()
        first = self.game(roster)
        self.game(roster, "win", series_id=first["series_id"])
        self.game(roster, "win", series_id=first["series_id"])
        refs = self.refs()
        before = self.original()["tournament_games_v1"]
        review = self.call("read-match-review", ref=refs[1])
        self.assertEqual([m["ref"] for m in review["matches"]], refs)
        self.assertEqual([m["observation"]["outcome"] for m in review["matches"]], ["loss","win","win"])
        self.assertIsNone(review["matches"][1]["own"])
        packet = self.analyze(refs)
        history_id = "a"*32
        hypothesis = {"observations":["M002"],"calculation_facts":[],"hypotheses":[
            {"kind":"lead_pressure","confidence":"limited","evidence":["M002"],"counterexamples":[]}]}
        self.store.history.save_completed(self.owner,history_id,packet["report"],
            {"status":"complete","analysis":hypothesis},record_selection=True,
            verified_record_refs=[t["ref"] for t in packet["timeline"]])
        with self.assertRaises(Denied):
            self.call("save-match-reflection",ref=refs[1],refs=[refs[1]],analysis_id=history_id)
        self.call("save-match-reflection", ref=refs[1], refs=refs, analysis_id=history_id)
        self.call("save-match-reflection", ref=refs[1], refs=refs, analysis_id=history_id)
        self.assertEqual(len(self.original()["tournament_match_reflections_v1"]), 1)
        edit = dict(ref=refs[1], lead=1, bench=[0,2], outcome="draw", own=None)
        revised = self.call("correct-match-review", **edit)["ref"]
        self.assertEqual(self.call("correct-match-review", **edit)["ref"], revised)
        self.assertEqual(self.refs(), [refs[0], revised, refs[2]])
        self.assertEqual(self.original()["tournament_games_v1"], before)
        self.assertEqual(self.call("list-series", roster_id=roster["roster_id"])["series"][0]["games"][1]["outcome"], "draw")
        self.assertEqual(self.analyze([revised])["summary"]["draws"], 1)
        self.assertNotIn(revised, json.dumps(self.analyze([revised])["report"]))
        for args in [{"actor": self.other, "ref": revised}, {"ref": refs[1]}]:
            with self.assertRaises(Denied):
                self.call("read-match-review", **args)
        with self.assertRaises(Denied) as conflict:
            self.call("correct-match-review", **dict(edit, outcome="loss"))
        self.assertEqual(conflict.exception.status, 409)
        with closing(sqlite3.connect(self.store.history.path)) as current, closing(sqlite3.connect(self.path/"backup.sqlite")) as backup:
            current.backup(backup)
        restored = TournamentRegistry(self.path,lambda:self.catalog)
        with closing(sqlite3.connect(self.path/"backup.sqlite")) as backup, closing(sqlite3.connect(restored.history.path)) as dest:
            backup.backup(dest)
        saved = restored.request(self.owner, dict(operation="read-match-review",ref=revised))["matches"][1]["saved"]
        self.assertFalse(saved["current"])
        self.assertEqual(saved["result"]["match_numbers"]["M002"],2)
        self.assertEqual(saved["matches"][1]["observation"]["outcome"], "win")

    def test_later_unordered_import_cannot_hide_an_explicit_correction(self):
        rid = self.roster()["roster_id"]
        header = "opponent,roster_id,event,series,game,lead,bench1,bench2,outcome"
        game = f"合成同名,{rid},demo,1,1,?,?,?,loss"
        self.call("import-games", csv=header+"\n"+game, preview=False)
        ref = self.call("correct-match-review", ref=self.refs()[0], lead=0, bench=[1, 2],
                        outcome="win", own=None)["ref"]
        csv = header+",observed1,observed2,observed3\n"+game+",skarmory,lanturn,altaria"
        before = self.original()
        for preview in (True, False):
            result = self.store.request(self.owner, dict(operation="import-games", csv=csv, preview=preview))
            self.assertIn("既存記録は変更しません", result["errors"][0]["message"])
        self.assertEqual(self.refs(), [ref])
        self.assertEqual(self.original(), before)

    def test_own_pgtm_snapshot_is_unordered_owner_scoped_and_replayable(self):
        rid = self.roster()["roster_id"]
        header = "opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3,source_match,PGTM表示順"
        line = (f"合成同名,{rid},aa000000-0000-4000-8000-000000000001,1,2,?,?,?,loss,"
                "skarmory,lanturn,altaria,bb000000-0000-4000-8000-000000000002,1")
        legacy = header+"\n"+line
        extra = ",自分枠1,自分枠2,自分枠3,自分枠4,自分枠5,自分枠6,自分表示1,自分表示2,自分表示3"
        raw = header+extra+"\n"+line+",azumarill|BUBBLE|PLAY_ROUGH||1480,registeel,lanturn,skarmory,altaria,medicham,5,1,3"
        self.call("import-games", csv=legacy, preview=False)
        old, = self.refs()
        self.call("import-games", csv=raw[:-5]+"?,?,?", preview=False)
        self.call("import-games", csv=raw, preview=False)
        ref, = self.refs()
        self.assertNotEqual(old, ref)
        for actor, key in [(self.other, ref), (self.owner, old)]:
            with self.assertRaises(Denied):
                self.call("read-match-review", actor, ref=key)
        item = self.call("read-match-review", ref=ref)["matches"][0]
        self.assertIsNone(item["own"])
        own = item["observation"]["own_pgtm"]
        self.assertEqual(own["display_order"], [4,0,2])
        self.assertEqual(own["picks"], [0,2,4])
        self.assertEqual(own["slots"][0], dict(SLOTS[0],cp=1480))
        self.assertNotIn("own_pgtm", json.dumps(self.analyze([ref])["report"]))
        manual = [SLOTS[i] for i in (2,0,4)]
        ref = self.call("correct-match-review", ref=ref, lead=None, bench=[None,None],
                        outcome="win", own=manual)["ref"]
        for csv in (raw, legacy, raw):
            self.call("import-games", csv=csv, preview=False)
        for csv in (raw[:-1]+"5",raw[:-1]+"4",raw.replace("1480","1481"),raw[:-1]+"7"):
            for preview in (True,False):
                self.assertTrue(self.store.request(self.owner,dict(operation="import-games",csv=csv,preview=preview))["errors"])
        self.assertEqual(self.refs(),[ref])
        item = self.call("read-match-review",ref=ref)["matches"][0]
        self.assertEqual(item["own"],manual)
        self.assertEqual(item["observation"]["own_pgtm"],own)
        self.assertEqual(item["observation"]["outcome"],"win")

    def test_later_pgtm_order_keeps_correction_and_invalidates_stale_ref(self):
        rid = self.roster()["roster_id"]
        event, match = "aa000000-0000-4000-8000-000000000001", "bb000000-0000-4000-8000-000000000002"
        raw = ("opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3,source_match,PGTM表示順\n"
               f"合成同名,{rid},{event},1,2,?,?,?,loss,skarmory,lanturn,altaria,{match},1")
        legacy = raw.replace(",PGTM表示順", "")[:-2]
        self.assertEqual(self.call("import-games", csv=legacy, preview=False)["errors"], [])
        ref = self.call("correct-match-review", ref=self.refs()[0], lead=None,
                        bench=[None, None], outcome="win", own=None)["ref"]
        self.assertEqual(self.call("import-games", csv=raw, preview=False)["errors"], [])
        new = self.refs()[0]
        self.assertNotEqual(ref, new)
        observation = self.call("read-match-review", ref=new)["matches"][0]["observation"]
        self.assertEqual(observation["outcome"], "win")
        self.assertIsNone(observation["lead"])
        self.assertEqual(self.analyze([new])["timeline"][0]["display_order"], ["skarmory", "lanturn", "altaria"])
        game = self.call("list-series", roster_id=rid)["series"][0]["games"][0]
        self.assertEqual(game["display_order"], observation["display_order"])
        self.assertEqual(game["outcome"], "win")
        self.assertEqual(self.call("import-games", csv=legacy, preview=False)["errors"], [])
        self.assertEqual(self.refs(), [new])

    def test_display_order_forced_entry_reentry_claims_and_roles_are_separate(self):
        rid = self.roster()["roster_id"]
        event,match = "aa000000-0000-4000-8000-000000000001","bb000000-0000-4000-8000-000000000002"
        raw = ("opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3,source_match,PGTM表示順\n"
               f"合成同名,{rid},{event},1,2,?,?,?,loss,skarmory,lanturn,altaria,{match},1")
        legacy = raw.replace(",PGTM表示順", "")[:-2]
        self.assertEqual(self.call("import-games",csv=legacy,preview=False)["errors"], [])
        self.assertEqual(self.analyze(self.refs())["timeline"][0]["display_order"], [])
        self.assertEqual(self.call("import-games",csv=raw,preview=False)["errors"], [])
        before=self.original()
        self.assertEqual(self.call("import-games",csv=legacy,preview=False)["errors"], [])
        changed = raw.replace("skarmory,lanturn,altaria", "altaria,lanturn,skarmory")
        conflict = self.store.request(self.owner, dict(operation="import-games", csv=changed, preview=True))
        self.assertIn("既存記録は変更しません", conflict["errors"][0]["message"])
        refs=self.refs()
        packet=self.analyze(refs)
        self.assertEqual(packet["timeline"][0]["display_order"],["skarmory","lanturn","altaria"])
        observed=packet["report"]["observations"]["matches"][0]
        self.assertIsNone(observed["lead"])
        self.assertEqual(observed["bench"],[None,None])
        material=dict(video=[["lanturn","lead"],["skarmory","forced"],["altaria","switch"],["lanturn","switch"]],
                      reported=["altaria",None,"altaria"],side="enemy",
                      own=[s["species"] for s in SLOTS],plan=["lanturn","altaria","skarmory"],notes="private memo")
        with self.assertRaises(Denied):
            self.call("link-record-material",self.other,refs=refs,kind="roles",material=material)
        reply=self.call("link-record-material",refs=refs,kind="roles",material=material)
        with self.assertRaises(Denied):
            self.analyze(refs)
        after=self.analyze(reply["refs"])
        reopened=self.call("read-match-review",ref=reply["refs"][0])["matches"][0]
        self.assertEqual(reopened["roles"],material)
        self.assertIsNone(reopened["observation"]["lead"])
        with self.assertRaises(Denied):
            self.call("read-match-review",self.other,ref=reply["refs"][0])
        entry=after["timeline"][0]["materials"][0]
        for k,v in material.items():
            self.assertEqual(entry[k],v)
        self.assertEqual(before,self.original())
        self.assertEqual(packet["report"],after["report"])
        self.assertNotIn("private memo",json.dumps(after["report"]))

        with self.assertRaises(Denied):
            self.call("link-record-material",self.other,refs=reply["refs"],kind="roles",material=None)
        deleted=self.call("link-record-material",refs=reply["refs"],kind="roles",material=None)
        self.assertEqual(deleted["materials"],[])
        replay=self.call("link-record-material",refs=reply["refs"],kind="roles",material=None)
        self.assertEqual(replay["changed"],0)
        self.assertEqual(replay["refs"],deleted["refs"])
        self.assertEqual(self.analyze(deleted["refs"])["timeline"][0]["materials"],[])
        self.assertEqual(before,self.original())
        self.assertEqual(packet["report"],self.analyze(deleted["refs"])["report"])

        fresh=self.call("read-match-review",ref=deleted["refs"][0])["matches"][0]
        self.assertIsNone(fresh["roles"])
        corrected=self.call("correct-match-review",ref=fresh["ref"],lead=None,bench=[None,None],outcome="win",own=None)
        observation=self.call("read-match-review",ref=corrected["ref"])["matches"][0]["observation"]
        self.assertEqual(observation["display_order"],fresh["observation"]["display_order"])
        self.assertIsNone(observation["lead"])
        self.assertEqual(observation["bench"],[None,None])

    def test_shared_role_note_only_removed_on_final_unlink(self):
        r=self.roster()
        self.game(r)
        self.game(r, "win")
        slots=[s["species"] for s in SLOTS]
        note=dict(side="own",own=slots,plan=slots[:3],video=[],reported=[None]*3,notes="shared")
        def update(refs,content):
            return self.call("link-record-material",refs=refs,kind="roles",material=content)
        a,b=self.refs()
        for bad in (dict(note,plan=[slots[0]]*3), dict(note,own=slots[:5]+slots[:1])):
            with self.assertRaises(Denied):
                update([a],bad)
        first=update([a],note)
        second=update([b],note)
        with self.assertRaises(Denied):
            update(first["refs"]+second["refs"],None)
        self.assertEqual(len(update(first["refs"],None)["materials"]),1)
        self.assertEqual(self.analyze(second["refs"])["timeline"][0]["materials"][0]["notes"],"shared")
        self.assertEqual(update(second["refs"],None)["materials"],[])

    def test_video_review_is_private_versioned_and_never_part_of_analysis(self):
        roster = self.roster()
        self.game(roster)
        self.game(roster)
        first, second = self.refs()
        original = self.analyze([first, second])["report"]
        doc = dict(schema="battle_video_review_v1", asset="a"*64, clock=[1,1000,41,1000],
                   engine=None, sampled=False, method="portrait", points=[[1,42,0,990,990,None,None,"partial"]],
                   windows=[], events=[[0,"self","shield"]])
        data = dict(ref=first, previous=None, review=doc, focus=0, topic="selection")
        saved = self.call("save-video-review", **data)
        self.assertEqual(saved, self.call("save-video-review", **data))
        with self.assertRaises(Denied):
            self.call("read-video-review", self.other, ref=first)
        with self.assertRaises(Denied):
            self.call("save-video-review", self.other, **data)
        self.assertIsNone(self.call("read-video-review", ref=second)["saved"])
        with self.assertRaises(Denied):
            self.call("save-video-review", **{**data, "topic":"timing"})
        for bad in ({"url":"https://example.invalid"}, {"clock":[1,1000,42,1000]},
                    {"events":[[0,"result","win"]]}, {"events":[[0,"self","shield"]]*2},
                    {"points":[[1,42,0,True,990,None,None,"partial"]]}):
            args = dict(data, operation="save-video-review", previous=saved["version"], review={**doc, **bad})
            self.assertTrue(self.store.request(self.owner,args)["errors"])
        self.assertEqual(self.call("read-video-review", ref=first), saved)
        self.assertEqual(original, self.analyze([first, second])["report"])

    def video_review_fixture(self, *, stream=False):
        review = dict(
            schema="battle_video_review_v1", asset="b" * 64, clock=[1, 1000, 41, 123_000],
            engine=None, sampled=False, method="portrait", windows=[], events=[[1, "result", "loss"]],
            points=[[0, 164, 0, 990, 990, None, None, "partial"],
                    [1, 664, 500_000, 900, 950, None, None, "partial"]],
        )
        if stream:
            review["stream"] = dict(schema="battle_video_stream_position_v1", boundary="manual",
                                    offset_us=60_000_000, end_us=800_000)
        return review

    def test_video_review_manual_annotations_are_versioned_and_isolated(self):
        roster = self.roster()
        self.game(roster)
        self.game(roster)
        records = self.call("list-records")["records"]
        self.assertEqual([r["outcome"] for r in records], ["loss", "loss"])
        first, second = [r["ref"] for r in records]
        report = self.analyze([first, second])["report"]
        review = self.video_review_fixture(stream=True)
        data = dict(ref=first, previous=None, review=review, focus=0, topic="selection")
        visual = [[60_123_000, "self", "switch"], [60_124_001, "self", "shield"],
                  [60_799_999, "result", "win"], [60_799_999, "opponent", "switch"]]

        saved = self.call("save-video-review", **data, visual=visual)
        self.assertEqual(saved["saved"], dict(review=review, focus=0, topic="selection", visual=visual))
        self.assertEqual(self.call("read-video-review", ref=first), saved)
        self.assertEqual(self.call("save-video-review", **data, visual=visual), saved)
        self.assertEqual(self.call("list-records")["records"], records)
        self.assertEqual(self.analyze([first, second])["report"], report)
        with self.assertRaises(Denied):
            self.call("read-video-review", self.other, ref=first)
        self.assertIsNone(self.call("read-video-review", ref=second)["saved"])
        second_visual = [[60_200_000, "opponent", "shield"]]
        second_saved = self.call("save-video-review", **dict(data, ref=second), visual=second_visual)
        self.assertEqual(second_saved["saved"]["visual"], second_visual)
        self.assertEqual(self.call("read-video-review", ref=first), saved)

        legacy_update = dict(data, previous=saved["version"], focus=1, topic="timing")
        kept = self.call("save-video-review", **legacy_update)
        self.assertEqual(kept["saved"], dict(review=review, focus=1, topic="timing", visual=visual))
        self.assertNotEqual(kept["version"], saved["version"])
        self.assertEqual(self.call("read-video-review", ref=first), kept)
        with self.assertRaises(Denied):
            self.call("save-video-review", **legacy_update, visual=[])
        self.assertEqual(self.call("read-video-review", ref=first), kept)

        cleared = self.call("save-video-review", **dict(legacy_update, previous=kept["version"]), visual=[])
        self.assertEqual(cleared["saved"], dict(review=review, focus=1, topic="timing"))
        self.assertNotEqual(cleared["version"], kept["version"])
        self.assertEqual(self.call("read-video-review", ref=first), cleared)
        self.assertEqual(self.call("read-video-review", ref=second), second_saved)

    def test_legacy_video_review_reanalysis_inherits_marks_only_for_same_interval(self):
        roster = self.roster()
        self.game(roster)
        ref, = self.refs()
        review = self.video_review_fixture(stream=True)
        mark = [60_145_000, "self", "switch"]
        data = dict(ref=ref, previous=None, review=review, focus=0, topic="selection")
        saved = self.call("save-video-review", **data, visual=[mark])

        reanalyzed = deepcopy(review)
        reanalyzed["points"][0][3] -= 1
        kept = self.call("save-video-review", **dict(data, previous=saved["version"], review=reanalyzed))
        self.assertNotEqual(kept["version"], saved["version"])
        self.assertEqual(kept["saved"]["review"], reanalyzed)
        self.assertEqual(kept["saved"]["visual"], [mark])
        self.assertEqual(self.call("read-video-review", ref=ref), kept)

        later_start = deepcopy(review)
        later_start["clock"][3] += 1_000
        for point in later_start["points"]:
            point[1] += 1
        variants = {
            "asset": dict(review, asset="c" * 64),
            "start": later_start,
            "end": dict(review, stream=dict(review["stream"], end_us=801_000)),
            "offset": dict(review, stream=dict(review["stream"], offset_us=60_001_000)),
        }
        latest = kept
        for name, changed in variants.items():
            with self.subTest(interval_part=name):
                args = dict(data, previous=latest["version"])
                baseline = self.call("save-video-review", **args, visual=[mark])
                latest = self.call("save-video-review", **dict(args, previous=baseline["version"], review=changed))
                self.assertNotIn("visual", latest["saved"])
                self.assertEqual(self.call("read-video-review", ref=ref), latest)

        local = self.video_review_fixture()
        zero_offset_stream = dict(local, stream=dict(review["stream"], offset_us=0, end_us=623_001))
        args = dict(data, previous=latest["version"], review=local)
        baseline = self.call("save-video-review", **args, visual=[[145_000, "self", "switch"]])
        streamed = self.call("save-video-review",
                             **dict(args, previous=baseline["version"], review=zero_offset_stream))
        self.assertNotIn("visual", streamed["saved"])
        self.assertEqual(self.call("read-video-review", ref=ref), streamed)

    def test_video_review_manual_annotations_reject_invalid_rows_without_writing(self):
        roster = self.roster()
        self.game(roster)
        self.game(roster)
        local, streamed = self.refs()
        # A local review includes its final observation at 623,000 µs.
        for ref, stream, start, end in ((local, False, 123_000, 623_001),
                                        (streamed, True, 60_123_000, 60_800_000)):
            with self.subTest(stream=stream):
                review = self.video_review_fixture(stream=stream)
                data = dict(ref=ref, previous=None, review=review, focus=0, topic="selection")
                first = [start, "self", "shield"]
                last = [end - 1, "opponent", "switch"]
                valid = [first, [start + 1, "self", "shield"], [start + 2, "opponent", "shield"],
                         [start + 3, "opponent", "shield"], last]
                saved = self.call("save-video-review", **data, visual=valid)
                self.assertEqual(saved["saved"]["visual"], valid)

                invalid_rows = {
                    "null": None,
                    "object": {"visual": [first]},
                    "row shape": [[start, "self"]],
                    "before start": [[start - 1, "self", "switch"]],
                    "end is exclusive": [[end, "self", "switch"]],
                    "fractional time": [[start + 0.5, "self", "switch"]],
                    "wrong actor": [[start, "team", "switch"]],
                    "wrong action": [[start, "opponent", "win"]],
                    "wrong result": [[start, "result", "switch"]],
                    "engine action": [[start, "self", "fast_hit"]],
                    "out of order": [last, first],
                    "duplicate": [first, first],
                    "third own shield": [first, [start + 1, "self", "shield"], [start + 2, "self", "shield"]],
                    "second result": [[start, "result", "draw"], [start, "result", "interrupt"]],
                    "action after result": [[start, "result", "unknown"], last],
                }
                for case, visual in invalid_rows.items():
                    with self.subTest(case=case):
                        args = dict(data, operation="save-video-review", previous=saved["version"], visual=visual)
                        self.assertTrue(self.store.request(self.owner, args)["errors"])
                        self.assertEqual(self.call("read-video-review", ref=ref), saved)

    def test_no_event_same_name_multiple_versions_and_readonly_snapshot(self):
        self.assertEqual(self.refs(), [])
        self.assertEqual(list(self.path.iterdir()), [])
        old, other = self.roster(), self.roster()
        new = self.roster(opponent_id=old["opponent_id"], slots=[dict(SLOTS[0], cp=1497), *SLOTS[1:]])
        self.game(old)
        self.game(old, "win")
        self.game(new, "draw")
        self.game(other, None)
        before = self.store.history.path.read_bytes()
        refs = self.refs()
        self.assertEqual(len(set(refs)), 4)
        data = self.analyze([refs[3],refs[0],refs[2]])
        self.assertEqual(data, self.analyze([refs[0],refs[2],refs[3]]))
        self.assertTrue(data["vertex_eligible"])
        self.assertTrue(valid_report(data["report"],self.catalog["species"]))
        self.assertEqual([data["summary"][k] for k in ("games","opponents","roster_versions","wins","losses","draws","outcome_unknown")],
                         [3,2,3,0,1,1,1])
        self.assertEqual({g["roster_id"] for g in data["groups"]},{r["roster_id"] for r in (old,new,other)})
        exported = json.dumps(data["report"],ensure_ascii=False)
        for private in ["合成同名","1497",*refs,*old.values(),*other.values(),*new.values()]:
            self.assertNotIn(private,exported)
        self.assertEqual(self.store.history.path.read_bytes(), before)
        self.assertTrue(all(not task["selection_practice_ready"] for task in data["practice"]))

    def test_identical_unknown_rows_distinct_and_reimport_idempotent(self):
        self.roster("Synthetic")
        args=dict(csv="Synthetic,?,?,?,registeel,?,?\n"*2, preview=False)
        self.call("import-games", **args)
        refs = self.refs()
        self.assertEqual(len(set(refs)),2)
        one, two = [self.analyze([ref]) for ref in refs]
        self.assertEqual(one["report"], two["report"])
        self.assertNotEqual(one["digest"], two["digest"])
        self.assertEqual(self.analyze(refs)["summary"]["lead_known"],0)
        event = self.call("save-event", name="杯")["event"]["event_id"]
        self.link(refs[1:],event)
        self.call("import-games", **args)
        self.assertEqual(len(self.refs()),2)
        self.assertEqual(self.analyze(refs[:1]),one)
        self.assertEqual(prepare(self.store,self.owner,event_id=event,own=self.own)["summary"]["unassigned"],1)
        self.assertEqual(self.call("rehearsal-read",event_id=event)["unassigned_rows"],1)

    def test_move_one_in_bo3_replay_detach_old_digest_and_no_mutation(self):
        a,b = [self.call("save-event", name=name)["event"]["event_id"] for name in ("First","Next")]
        r = self.roster()
        series = self.game(r,event_id=a,round_label="予選",played_on="2026-12-17")
        self.game(r,"win",series_id=series["series_id"],game=2)
        before = self.original()
        refs = self.refs()
        prior = self.analyze(refs)
        moved = self.link(refs[:1],b)
        self.assertEqual(moved["changed"],1)
        self.assertEqual(self.link(refs[:1],b),dict(moved,changed=0))
        self.assertEqual(self.link(moved["refs"],b),dict(moved,changed=0))
        self.assertEqual(self.analyze(self.refs())["report"],prior["report"])
        self.assertNotEqual(self.analyze(self.refs())["digest"],prior["digest"])
        choices = self.call("rehearsal-events")
        self.assertEqual(choices["event_ids"], sorted([a,b]))
        self.assertEqual({row["event_id"]: row["name"] for row in choices["events"]}, {a:"First",b:"Next"})
        for event, outcome in ((a,"win"),(b,"loss")):
            snap = prepare(self.store,self.owner,event_id=event,own=self.own)
            self.assertEqual([m["outcome"] for m in snap["report"]["observations"]["matches"]],[outcome])
            self.assertEqual(self.call("rehearsal-read",event_id=event)["sample"]["games"],1)
        self.link(moved["refs"],None)
        self.assertEqual(self.call("rehearsal-events")["event_ids"],[a])
        self.assertEqual([r["event_id"] for r in self.call("list-records")["records"]],[None,a])
        with self.assertRaises(Denied):
            prepare(self.store,self.owner,event_id=b,own=self.own)
        self.link(self.refs(),a)
        with self.assertRaises(Denied):
            self.link(refs,b)  # ABA
        self.assertEqual(self.original(),before)

    def test_scoped_paging_all_unassigned_and_foreign_is_read_only(self):
        a,b = [self.call("save-event", name=name, date=date)["event"]["event_id"]
               for name,date in (("Cup alpha","2026-12-11"),("Cup beta","2026-12-12"))]
        same = self.roster(slots=[dict(slot,cp=1499) for slot in SLOTS])
        reordered = self.roster(opponent_id=same["opponent_id"],
                                slots=[dict(slot,cp=1499) for slot in reversed(SLOTS)])
        revised = self.roster(opponent_id=same["opponent_id"],slots=[dict(SLOTS[0],cp=1498),
                               *[dict(slot,cp=1499) for slot in SLOTS[1:]]])
        distinct = self.roster()
        for roster,event in ((same,a),(same,a),(reordered,b),(revised,b),(distinct,None)):
            self.game(roster, event_id=event)
        self.game(self.roster(actor=self.other),actor=self.other)
        before = self.store.history.path.read_bytes()
        one=self.call("list-records",event_id=a,page_size=1)
        self.assertTrue(one["more"])
        two=self.call("list-records",event_id=a,page_size=1,offset=1)
        self.assertFalse(two["more"])
        self.assertEqual(len({x["ref"] for x in one["records"]+two["records"]}),2)
        selected=self.call("list-records",opponent_id=same["opponent_id"])
        self.assertEqual(len(selected["records"]),4)
        self.assertEqual({r["roster_id"] for r in selected["rosters"]},
                         {r["roster_id"] for r in (same,reordered,revised)})
        self.assertEqual({r["event_id"] for r in selected["records"]},{a,b})
        self.assertEqual(len(self.call("list-records",event_id=None)["records"]),1)
        self.assertEqual(self.call("list-records",self.other,event_id=a)["records"],[])
        self.assertEqual(self.call("list-records",self.other,opponent_id=same["opponent_id"])["records"],[])
        for bad in (dict(page_size=257),dict(page_size=True),dict(opponent_id="someone"),dict(event_id=[])):
            with self.assertRaises(Denied) as err:
                self.call("list-records", **bad)
            self.assertEqual(err.exception.status,400)
        self.assertEqual(self.store.history.path.read_bytes(), before)

    def test_scope_over_cap_never_reads_extra_as_selection(self):
        event=self.call("save-event",name="Over cap")["event"]["event_id"]
        for j, count in enumerate((52,52,52,52,49)):
            r=self.roster("Cap fixture "+str(j))
            for i in range(count):
                self.game(r,"loss" if i % 2 else "win",event_id=event)
        before=self.store.history.path.read_bytes()
        first=self.call("list-records",page_size=256,event_id=event)
        self.assertTrue(first["more"])
        self.assertEqual(len(first["records"]),256)
        rest=self.call("list-records",page_size=256,offset=256,event_id=event)
        self.assertFalse(rest["more"])
        self.assertEqual(len(rest["records"]),1)
        self.assertNotIn(rest["records"][0]["ref"],{m["ref"] for m in first["records"]})
        with self.assertRaises(Denied) as error:
            self.analyze([m["ref"] for m in first["records"]+rest["records"]])
        self.assertEqual(error.exception.status,400)
        self.assertEqual(self.store.history.path.read_bytes(),before)

    def test_rank_prioritizes_supported_observations_not_missing_or_conflicting(self):
        from pvpoke_tournament_event_analysis import prioritized_reviews
        saved=self.roster("Synthetic priority")
        for outcome in ("loss","win","draw"):
            self.game(saved,outcome)
        self.call("save-game",roster_id=saved["roster_id"],lead=None,bench=[None,None],outcome=None)
        p=self.analyze(self.refs())
        analysis={"hypotheses":[
          dict(kind="lead_pressure",evidence=["M001","M002","M004","M999","C004"],counterexamples=["M002"]),
          dict(kind="shield_draw",evidence=["M001","M002","M003"],counterexamples=[]),
          dict(kind="limited_evidence",evidence=["M003"],counterexamples=[])]}
        result=prioritized_reviews(p,analysis)
        self.assertEqual([c["match_id"] for c in result],["M001","M003"])
        self.assertEqual(result[0]["issues"],["lead_pressure","shield_draw"])
        self.assertEqual(result[1]["issues"],["shield_draw"])
        self.assertNotIn("C004",json.dumps(result))
        self.assertTrue(all(c["opponent"]=="Synthetic priority" for c in result))
        self.assertEqual(prioritized_reviews(p,dict(hypotheses=[
            dict(kind="shield_draw",evidence=["M002"],counterexamples=["M002"])])),[])

    def test_foreign_stale_duplicates_and_atomic_rollback(self):
        self.game(self.roster())
        self.game(self.roster())
        self.game(self.roster(actor=self.other),actor=self.other)
        a = self.call("save-event",name="owner")["event"]["event_id"]
        b = self.call("save-event",self.other,name="other")["event"]["event_id"]
        mine, foreign = self.refs(), self.refs(self.other)
        for bad in ([], mine*2, [None], ["Synthetic"], mine+foreign, [mine[0][:-1]+"!"], [mine[0]]*257):
            with self.assertRaises(Denied):
                self.analyze(bad)
            with self.assertRaises(Denied):
                self.link(bad,a)
        with self.assertRaises(Denied):
            self.link(mine,b)
        with self.assertRaises(Denied):
            self.analyze(mine,self.other)
        self.link(mine[1:],a)
        for operation in (lambda:self.analyze(mine),lambda:self.link(mine,None)):
            with self.assertRaises(Denied) as err:
                operation()
            self.assertEqual(err.exception.status,409)
        self.assertEqual(self.refs()[0],mine[0])
        self.assertEqual(self.refs(self.other),foreign)
        self.assertEqual(self.call("rehearsal-events",self.other)["event_ids"],[])

    def test_confirmed_moves_and_partial_selection_do_not_fill_unknowns(self):
        slots=deepcopy(SLOTS)
        for s in slots:
            self.catalog["species"][s["species"]].update(fastMoves=["BUBBLE"],chargedMoves=["PLAY_ROUGH"])
            s.update(fast="BUBBLE",charged1="PLAY_ROUGH")
        r=self.roster(slots=slots)
        self.call("save-game",roster_id=r["roster_id"],lead=None,bench=[None,2],outcome="draw")
        data=self.analyze(self.refs())
        self.assertTrue(data["practice"][0]["selection_practice_ready"])
        self.assertEqual(data["practice"][0]["opponent_selected_unordered"],["lanturn"])
        self.assertIsNone(data["practice"][0]["opponent_lead"])
        self.assertEqual(data["practice"][0]["dynamic_status"],"uncomputed")
        self.catalog["species"]["azumarill"]["chargedMoves"].append("ICE_BEAM")
        self.assertFalse(self.analyze(self.refs())["practice"][0]["selection_practice_ready"])

    def test_private_material_copy_replay_release_and_anonymous_projection(self):
        for _ in range(3):
            self.game(self.roster())
        event=self.call("save-event",name="Private cup")["event"]["event_id"]
        self.link(self.refs(),event)
        source=self.original()
        a,b,c=self.refs()
        untouched=self.analyze([c])
        before=self.analyze([a,b])
        def attach(refs,kind,value):
            return self.call("link-record-material",refs=refs,kind=kind,material=value)
        bookmark=dict(label="Private recording",seconds=73,nonce="a"*32)
        linked=attach([b,a],"video",bookmark)
        self.assertEqual(linked["refs"],self.refs()[1::-1])
        self.assertEqual(attach([b,a],"video",bookmark),dict(linked,changed=0))
        with self.assertRaises(Denied):
            attach([a,c],"video",bookmark)
        key=linked["material_id"]
        selection=self.refs()[:2]
        party=attach(selection,"party",dict(own=SLOTS))
        with self.assertRaises(Denied):
            attach(selection,"video",None)
        after=self.analyze(party["refs"])
        self.assertEqual(after["report"],before["report"])
        self.assertNotEqual(after["digest"],before["digest"])
        self.assertEqual(after["timeline"][0]["materials"][0]["seconds"],73)
        self.assertEqual(after["timeline"][1]["materials"][1]["own"],SLOTS)
        with self.assertRaises(Denied):
            attach(party["refs"],"analysis",dict(digest=before["digest"],own=self.own))
        saved=dict(digest=after["digest"],own=self.own)
        result=attach(party["refs"],"analysis",saved)
        self.assertEqual(self.call("read-record-analysis",id=result["material_id"])["report"],after["report"])
        with self.assertRaises(Denied):
            self.call("read-record-analysis",self.other,id=result["material_id"])
        with self.assertRaises(Denied):
            self.call("read-record-analysis",id=key)
        self.assertEqual(attach(party["refs"],"analysis",saved),dict(result,changed=0))
        self.assertEqual(self.analyze(result["refs"])["report"],before["report"])
        detached=attach(result["refs"],"video",None)
        restored=attach(detached["refs"],"video",dict(id=key))
        with self.assertRaises(Denied):
            attach(result["refs"],"party",None)
        for kind in ("analysis","video","party"):
            restored=attach(restored["refs"],kind,None)
        self.assertEqual(self.call("read-record-analysis",id=result["material_id"])["report"],after["report"])
        self.assertEqual(self.analyze([c]),untouched)
        self.assertEqual(self.original(),source)
        self.assertEqual([r["event_id"] for r in self.call("list-records")["records"]],[event]*3)
        self.assertEqual(prepare(self.store,self.owner,event_id=event,own=self.own)["summary"]["games"],3)

    def test_material_rejects_foreign_ids_and_malformed_claims(self):
        self.game(self.roster())
        self.game(self.roster(actor=self.other),actor=self.other)
        refs=self.refs()
        link="link-record-material"
        foreign=self.call(link,self.other,refs=self.refs(self.other),kind="party",material=dict(own=SLOTS))
        for kind,material in [
                ("party",dict(id=foreign["material_id"])),("party",dict(own=SLOTS,party_id="x")),
                ("video",dict(label="x/y",seconds=0,nonce="0"*32)),
                ("video",dict(label="Test",seconds=True,nonce="0"*32)),
                ("video",dict(label="Test",seconds=2,nonce="0"*32,seed=1)),
                ("analysis",{"report":{}}),("battle",None)]:
            with self.assertRaises(Denied):
                self.call(link,refs=refs,kind=kind,material=material)
        self.assertEqual(self.call("list-records")["materials"],[])
        self.assertEqual(self.refs(),refs)

    def test_analysis_material_replay_is_order_independent(self):
        for _ in range(2):
            self.game(self.roster())
        a, b = self.refs()
        snap = self.analyze([a, b])
        saved = dict(digest=snap["digest"], own=self.own)
        first = self.call("link-record-material", refs=[a, b], kind="analysis", material=saved)
        replayed = self.call(
            "link-record-material",
            refs=[b, a],
            kind="analysis",
            material=saved,
        )
        self.assertEqual(replayed["changed"], 0)
        self.assertEqual(replayed["material_id"], first["material_id"])
        self.assertEqual(replayed["refs"], list(reversed(first["refs"])))
        self.assertEqual(len(self.call("list-records")["materials"]), 1)

    def test_exact_resume_gap_on_records_and_verified_native_reuse(self):
        event = self.call("save-event", name="Resume gap cup")["event"]["event_id"]
        roster = self.roster()
        self.game(roster, event_id=event)
        refs = self.refs()
        for snap in (self.analyze(refs), prepare(self.store, self.owner, event_id=event, own=self.own)):
            self.assertNotIn("exact_resume", snap["report"])
            self.assertTrue(snap["timeline"])
            self.assertTrue(snap["practice"])
            for entry in (*snap["timeline"], *snap["practice"]):
                gap = entry["exact_resume"]
                self.assertEqual(gap["schema"], EXACT_RESUME_SCHEMA)
                self.assertFalse(gap["eligible"])
                self.assertEqual(gap["status"], "missing_data")
                self.assertEqual(gap["fallback"], "from_start_practice_only")
                self.assertIsNone(gap["reusable_replay_id"])
                self.assertEqual(gap["missing"], list(EXACT_RESUME_REQUIRED[1:]))

        own, _, cpu, _, _ = rosters()
        handoff = {
            "schema": "rl-private-3v3-handoff-v1",
            "ruleset_id": "cp1500-lv50-v1",
            "own_team": own[:3],
            "opponent_team": cpu[3:],
        }
        revision = "b" * 40
        with ThreeVThreeEnvironment(GAME_DATA, web_ui=True) as env:
            view, _ = env.reset(handoff, seed=73)
            actions = []
            for _ in range(12):
                actions.append(action_for(view))
                view, _, end, stop, _ = env.step(actions[-1])
                self.assertFalse(end or stop)
            checkpoint = {
                "schema": CHECKPOINT_SCHEMA,
                "battle_id": "demo",
                "engine_revision": revision,
                "elapsed_ms": view["elapsed_ms"],
                "player_actions": actions,
                "history": env.private_replay(),
            }
        record = {"battle_id": "demo", "source": "simulation"}
        owner_id = self.owner.owner
        other_id = self.other.owner
        data_hash = checkpoint["history"]["game_data_sha256"]

        reused = assess_exact_resume(
            owner_id,
            record,
            trusted_checkpoint=checkpoint,
            checkpoint_owner=owner_id,
            engine_revision=revision,
            game_data_sha256=data_hash,
            gamemaster=GAME_DATA,
        )
        self.assertEqual(
            reused,
            {
                "schema": EXACT_RESUME_SCHEMA,
                "eligible": True,
                "status": "verified_native_exact",
                "missing": [],
                "fallback": "exact_resume_available",
                "reusable_replay_id": "demo",
            },
        )
        self.assertNotIn("73", json.dumps(reused))

        mismatch_owner = assess_exact_resume(
            owner_id,
            record,
            trusted_checkpoint=checkpoint,
            checkpoint_owner=other_id,
            engine_revision=revision,
            game_data_sha256=data_hash,
            gamemaster=GAME_DATA,
        )
        self.assertFalse(mismatch_owner["eligible"])
        self.assertEqual(mismatch_owner["status"], "owner_mismatch")
        self.assertEqual(mismatch_owner["missing"], ["owner_scope"])
        self.assertEqual(mismatch_owner["fallback"], "from_start_practice_only")
        self.assertIsNone(mismatch_owner["reusable_replay_id"])

        for kwargs, expected_status, expected_key in (
            ({"engine_revision": "c" * 40}, "version_mismatch", "data_version_ids"),
            ({"game_data_sha256": "0" * 64}, "version_mismatch", "data_version_ids"),
            ({"gamemaster": None}, "verification_unavailable", "legal_actions"),
        ):
            res = assess_exact_resume(
                owner_id,
                record,
                trusted_checkpoint=checkpoint,
                checkpoint_owner=owner_id,
                **{"engine_revision": revision, "game_data_sha256": data_hash, "gamemaster": GAME_DATA, **kwargs},
            )
            self.assertFalse(res["eligible"])
            self.assertEqual(res["status"], expected_status)
            self.assertIn(expected_key, res["missing"])
            self.assertEqual(res["fallback"], "from_start_practice_only")

        for missing_key, mutator in (
            ("seed", lambda c: c["history"].__setitem__("seed", None)),
            ("shields", lambda c: c["history"]["state"]["sides"][0].__setitem__("shields", None)),
            ("switch_clock", lambda c: c["history"]["state"]["sides"][0].__setitem__("switch_timer_ms", None)),
            ("hp", lambda c: c["history"]["state"]["sides"][1]["team"][0].__setitem__("hp", None)),
            ("energy", lambda c: c["history"]["state"]["sides"][1]["team"][0].__setitem__("energy_points", None)),
        ):
            broken = deepcopy(checkpoint)
            mutator(broken)
            res = assess_exact_resume(
                owner_id,
                record,
                trusted_checkpoint=broken,
                checkpoint_owner=owner_id,
                engine_revision=revision,
                game_data_sha256=data_hash,
                gamemaster=GAME_DATA,
            )
            self.assertFalse(res["eligible"])
            self.assertEqual(res["status"], "missing_data")
            self.assertIn(missing_key, res["missing"])
            self.assertEqual(res["fallback"], "from_start_practice_only")
