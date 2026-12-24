import tempfile, unittest
from pathlib import Path
from registry_binding import PrivateDracovizRegistry
from pvpoke_tournament_registry import TournamentRegistry
from snapshot_summary import summarize_view
from test_registry_binding import make_catalog, make_snapshot, actor

class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.bridge=PrivateDracovizRegistry(TournamentRegistry(Path(self.tmp.name),make_catalog),actor("summary-owner"))
    def snapshot(self,p):
        sid=self.bridge.import_snapshot(p)["snapshot_id"]
        return sid,self.bridge.read_snapshot(sid)
    def test_registration_denominator_missing_cp_and_duplicate_species(self):
        p=make_snapshot()
        p["players"][0]["slots"][0]["cp"]=1
        p["players"][1]["slots"][0]["cp"]=None
        p["players"][0]["slots"][1]["species"]=p["players"][0]["slots"][0]["species"]
        sid,v=self.snapshot(p)
        s=summarize_view(v)
        self.assertEqual((s["participants_count"],s["visible_rosters"],s["unavailable_rosters"],s["observed_slots"]),(3,2,1,12))
        self.assertEqual((s["invalid_cp_slots"],s["missing_cp_slots"]),(1,1))
        f={x["species"]:(x["count"],x["denominator"]) for x in s["frequencies"]}
        self.assertEqual(f["Species 0"],(2,2));self.assertEqual(f["Species 1"],(1,2))
        self.assertFalse(s["game_selections_available"])
    def test_correction_not_double_counted_and_source_pinned(self):
        sid,v=self.snapshot(make_snapshot())
        first=next(p for p in v["participants"] if p["name"]=="Same")
        target=next(p for p in v["participants"] if not p["slots"])
        before=summarize_view(v)
        self.bridge.assign_roster(sid,first["snapshotParticipantIndex"],target["snapshotParticipantIndex"],
            source_token=first["participantToken"],target_token=target["participantToken"])
        after=summarize_view(self.bridge.read_snapshot(sid))
        self.assertEqual(before["frequencies"],after["frequencies"])
        self.assertEqual(before["observed_slots"],after["observed_slots"])
        t=after["participants"][target["snapshotParticipantIndex"]]
        self.assertEqual(t["rosterSourceIndex"],first["snapshotParticipantIndex"])
        self.assertNotEqual(t["reviewedRosterToken"],before["participants"][target["snapshotParticipantIndex"]]["reviewedRosterToken"])
    def test_bracket_rows_not_game_counts(self):
        p=make_snapshot()
        p["rounds"]=[{"round":1,"rows":[["Player1","2–1","Player2"],["Player3","Bye"]]}]
        _,v=self.snapshot(p)
        s=summarize_view(v)
        self.assertEqual((s["bracket_coverage"],s["visible_set_rows"]),("visible_rows",2))
        self.assertFalse(s["game_selections_available"])
        self.assertNotIn("games",s);self.assertNotIn("win_rate",s)
if __name__=="__main__":unittest.main()
