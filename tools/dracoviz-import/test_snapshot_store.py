import copy
import pathlib
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from snapshot_store import SnapshotStore, Invalid, canonical_snapshot, selected_roster_preview


def move(raw,kind):
    return dict(raw=raw,type=kind,label=None if raw in ("","None") else raw)


def fixture(n=3,empty=2):
    slots=[dict(species=f"Species {j}",cp=1500,marks=[],moves=[move("Low Kick","fighting"),move("Weather Ball","fire"),move("None",None)]) for j in range(6)]
    return dict(provider="dracoviz",nativeTournamentId="123456789abc",title="Example",declaredPlayers=n,
      players=[dict(snapshotParticipantIndex=i,name=f"Player {i:03}",slots=copy.deepcopy(slots) if i<empty else []) for i in range(n)],
      rounds=[],bracketCoverage="not_observed")


class FakeCatalog:
    def __init__(self): self.calls=[]
    def roster(self,slots): self.calls.append(slots); return slots


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=pathlib.Path(self.tmp.name)/"synthetic.sqlite"
        self.store=SnapshotStore(self.path)
    def tearDown(self): self.tmp.cleanup()
    def load(self,p=None,owner="one"):
        return self.store.import_snapshot(owner,p or fixture())["snapshot_id"]
    def assign(self,sid,source,target,owner="one"):
        v=self.store.read_snapshot(owner,sid)["participants"]
        return self.store.assign_roster(owner,sid,source,target,source_token=v[source]["participantToken"],target_token=v[target]["participantToken"])
    def preview(self,v,index,c):
        return selected_roster_preview(v,index,c,participant_token=v["participants"][index]["participantToken"],roster_token=v["participants"][index]["reviewedRosterToken"])
    def test_large_snapshot_idempotent_and_reopen(self):
        p=fixture(113,110)
        sid=self.load(p)
        self.assertEqual(self.store.import_snapshot("one",p),dict(snapshot_id=sid,duplicate=True))
        self.store=SnapshotStore(self.path)
        r=self.store.read_snapshot("one",sid)
        self.assertEqual(len(r["participants"]),113)
        self.assertEqual(sum(len(x["slots"]) for x in r["participants"]),660)
    def test_reordering_not_new_revision(self):
        p=fixture();sid=self.load(p)
        p["players"].reverse()
        for i,x in enumerate(p["players"]): x["snapshotParticipantIndex"]=i
        self.assertEqual(self.store.import_snapshot("one",p),dict(snapshot_id=sid,duplicate=True))
    def test_same_names_are_not_merged(self):
        p=fixture();p["players"][1]["name"]=p["players"][0]["name"]
        sid=self.load(p)
        r=self.store.read_snapshot("one",sid)
        self.assertEqual(len(r["participants"]),3)
        self.assertEqual(sum(x["name"]=="Player 000" for x in r["participants"]),2)
        with self.assertRaisesRegex(Invalid,"ambiguous"):
            self.assign(sid,0,2)
    def test_explicit_correction_repeat_and_source_preserved(self):
        p=fixture();sid=self.load(p)
        self.assertTrue(self.assign(sid,0,2))
        self.assertFalse(self.assign(sid,0,2))
        self.assertEqual(self.store.import_snapshot("one",p)["snapshot_id"],sid)
        self.store=SnapshotStore(self.path)
        r=self.store.read_snapshot("one",sid)
        self.assertEqual([len(x["slots"]) for x in r["raw"]["players"]],[6,6,0])
        self.assertEqual([len(x["slots"]) for x in r["participants"]],[0,6,6])
        self.assertEqual(r["participants"][2]["rosterSourceIndex"],0)
        with self.assertRaisesRegex(Invalid,"target already assigned"):
            self.assign(sid,1,2)
    def test_older_reimport_does_not_replace_latest_revision(self):
        p=fixture();sid=self.load(p)
        self.assign(sid,0,2)
        new=copy.deepcopy(p);new["players"][0]["slots"][0]["cp"]=1499
        newer=self.load(new)
        self.assertNotEqual(sid,newer)
        self.assertEqual(self.store.import_snapshot("one",p)["snapshot_id"],sid)
        self.assertEqual(self.store.last_imported_snapshot_id("one",p["nativeTournamentId"]),newer)
        self.assertEqual(self.store.read_snapshot("one",newer)["attribution"],[])
        self.assertEqual(self.store.read_snapshot("one",sid)["attribution"],[dict(source=0,target=2)])
    def test_owner_isolation(self):
        sid=self.load()
        self.assertIsNone(self.store.last_imported_snapshot_id("other","123456789abc"))
        with self.assertRaisesRegex(Invalid,"snapshot not found"): self.store.read_snapshot("other",sid)
        with self.assertRaisesRegex(Invalid,"snapshot not found"): self.store.assign_roster("other",sid,0,2,source_token="x",target_token="y")
        other=self.load(owner="other")
        self.assertNotEqual(sid,other)
        self.assertEqual(self.store.read_snapshot("other",other)["attribution"],[])
    def test_cp_one_preserved_but_not_projected(self):
        p=fixture();p["players"][0]["slots"][0]["cp"]=1
        sid=self.load(p);v=self.store.read_snapshot("one",sid);c=FakeCatalog()
        self.assertEqual(v["raw"]["players"][0]["slots"][0]["cp"],1)
        self.assertEqual(self.preview(v,0,c)["status"],"invalid_observed_cp")
        self.assertEqual(c.calls,[])
    def test_projection_only_selected_roster_uses_catalog(self):
        p=fixture();p["players"][0]["slots"][0]["cp"]=None
        p["players"][0]["slots"][0]["marks"]=["purified"]
        p["players"][0]["slots"][0]["moves"][1]=move("UNTYPED_MOVE",None)
        sid=self.load(p);v=self.store.read_snapshot("one",sid);c=FakeCatalog()
        result=self.preview(v,0,c)
        self.assertEqual(result["status"],"catalog_validated_not_calculated")
        self.assertEqual(result["slots"][0]["charged1"],"UNTYPED_MOVE")
        self.assertIsNone(result["slots"][0]["charged2"])
        self.assertIsNone(result["slots"][0]["cp"])
        self.assertEqual(result["slots"][1]["charged1"],"WEATHER_BALL_FIRE")
        self.assertEqual(len(c.calls),1)
        self.assertEqual(self.preview(v,2,c)["status"],"roster_unavailable")
    def test_unsupported_weather_ball_type_not_inferred(self):
        p=fixture();p["players"][0]["slots"][0]["moves"][1]=move("Weather Ball","electric")
        c=FakeCatalog();v=self.store.read_snapshot("one",self.load(p))
        self.assertEqual(self.preview(v,0,c)["status"],"invalid_observed_move_type")
        self.assertEqual(c.calls,[])
    def test_sets_and_missing_coverage(self):
        p=fixture();p["rounds"]=[dict(round=1,rows=[["1","Player 000","2","Player 001","1"],["2","Player 002","1","Bye","0","*Host has edited this outcome"]])]
        p["bracketCoverage"]="visible_rows"
        r=self.store.read_snapshot("one",self.load(p))["raw"]
        self.assertEqual(r["rounds"],p["rounds"])
        self.assertNotIn("games",r)
        old=fixture();del old["bracketCoverage"]
        self.assertEqual(canonical_snapshot(old)[0]["bracketCoverage"],"not_observed")
        p["bracketCoverage"]="explicit_no_bracket"
        with self.assertRaises(Invalid): self.load(p)
    def test_concurrent_reimport_one_revision(self):
        p=fixture(12,10)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _: self.store.import_snapshot("one",p),range(8)))
        self.assertEqual(len({r["snapshot_id"] for r in results}),1)
        self.assertEqual(sum(not r["duplicate"] for r in results),1)
    def test_invalid_unicode_rejected_before_commit(self):
        p=fixture();p["title"]="bad\ud800"
        with self.assertRaises(Invalid): self.load(p)
        self.assertIsNone(self.store.last_imported_snapshot_id("one",p["nativeTournamentId"]))
    def test_captured_index_cannot_override_canonical_selection(self):
        p=fixture()
        p["players"][0]["name"]="Zulu"
        p["players"][0]["slots"][0]["cp"]=1401
        p["players"][1]["name"]="Alpha"
        p["players"][1]["slots"][0]["cp"]=1402
        p["players"][2]["name"]="zzz"
        sid=self.load(p);v=self.store.read_snapshot("one",sid)["participants"]
        self.assertEqual([x["name"] for x in v],["Alpha","Zulu","zzz"])
        with self.assertRaisesRegex(Invalid,"participant reference"):
            self.store.assign_roster("one",sid,0,2,source_token=v[1]["participantToken"],target_token=v[2]["participantToken"])
        self.assertTrue(self.store.assign_roster("one",sid,1,2,source_token=v[1]["participantToken"],target_token=v[2]["participantToken"]))
        self.assertEqual(self.store.read_snapshot("one",sid)["participants"][2]["slots"][0]["cp"],1401)
    def test_conflicting_purified_shadow_never_projected(self):
        p=fixture();p["players"][0]["slots"][0]["species"]="Species 0 (Shadow)"
        p["players"][0]["slots"][0]["marks"]=["purified"]
        c=FakeCatalog();v=self.store.read_snapshot("one",self.load(p))
        self.assertEqual(self.preview(v,0,c)["status"],"ambiguous_form")
        self.assertEqual(c.calls,[])
    def test_heading_without_rows_is_not_observed(self):
        p=fixture();p["rounds"]=[dict(round=1,rows=[])]
        self.assertEqual(canonical_snapshot(p)[0]["bracketCoverage"],"not_observed")
        p["bracketCoverage"]="visible_rows"
        with self.assertRaises(Invalid): self.load(p)
    def test_late_unseen_snapshot_is_last_imported_not_official_latest(self):
        p=fixture();first=self.load(p)
        late=copy.deepcopy(p);late["players"][0]["slots"][0]["cp"]=1401
        second=self.load(late)
        self.assertNotEqual(first,second)
        self.assertEqual(self.store.last_imported_snapshot_id("one",p["nativeTournamentId"]),second)
        r=self.store.read_snapshot("one",second)
        self.assertIsNone(r["observed_at"])
        self.assertIsNotNone(r["imported_at"])
        self.assertEqual(self.store.read_snapshot("one",first)["raw"]["players"][0]["slots"][0]["cp"],1500)
    def test_mud_slap_provider_label_maps_without_changing_raw(self):
        p=fixture();p["players"][0]["slots"][0]["moves"][0]=move("Mud-Slap","ground")
        v=self.store.read_snapshot("one",self.load(p));c=FakeCatalog()
        result=self.preview(v,0,c)
        self.assertEqual(result["slots"][0]["fast"],"MUD_SLAP")
        self.assertEqual(v["raw"]["players"][0]["slots"][0]["moves"][0]["raw"],"Mud-Slap")
    def test_mud_slap_conflicting_type_not_inferred(self):
        p=fixture();p["players"][0]["slots"][0]["moves"][0]=move("Mud-Slap","fire")
        v=self.store.read_snapshot("one",self.load(p));c=FakeCatalog()
        self.assertEqual(self.preview(v,0,c)["status"],"invalid_observed_move_type")
        self.assertEqual(c.calls,[])
    def test_known_catalog_type_conflict_rejected(self):
        p=fixture();v=self.store.read_snapshot("one",self.load(p));c=FakeCatalog()
        c.moves={"Low Kick":{"type":"fire"}}
        self.assertEqual(self.preview(v,0,c)["status"],"invalid_observed_move_type")
    def test_stale_roster_token_after_attribution_requires_review(self):
        p=fixture();sid=self.load(p);old=self.store.read_snapshot("one",sid)
        oldsource=old["participants"][0];oldtarget=old["participants"][2]
        self.assign(sid,0,2)
        new=self.store.read_snapshot("one",sid);c=FakeCatalog()
        self.assertEqual(new["participants"][2]["participantToken"],oldtarget["participantToken"])
        self.assertNotEqual(new["participants"][2]["reviewedRosterToken"],oldtarget["reviewedRosterToken"])
        self.assertNotEqual(new["participants"][0]["reviewedRosterToken"],oldsource["reviewedRosterToken"])
        self.assertEqual(selected_roster_preview(new,2,c,participant_token=oldtarget["participantToken"],roster_token=oldtarget["reviewedRosterToken"])["status"],"stale_reviewed_roster")
        self.assertEqual(selected_roster_preview(new,0,c,participant_token=oldsource["participantToken"],roster_token=oldsource["reviewedRosterToken"])["status"],"stale_reviewed_roster")
        self.assertEqual(c.calls,[])
        self.assertEqual(self.preview(new,2,c)["status"],"catalog_validated_not_calculated")
    def test_invalid_import_no_partial_snapshot(self):
        p=fixture();p["players"][1]["slots"].pop()
        with self.assertRaises(Invalid): self.load(p)
        self.assertIsNone(self.store.last_imported_snapshot_id("one",p["nativeTournamentId"]))
        p=fixture();p["players"][0]["slots"][0]["moves"][1]["label"]="Not observed"
        with self.assertRaises(Invalid): self.load(p)
        p=fixture();p["nativeTournamentId"]="00000000-0000-0000-0000-000000000000"
        with self.assertRaises(Invalid): self.load(p)


if __name__=="__main__": unittest.main()
