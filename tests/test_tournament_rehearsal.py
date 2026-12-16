"""Synthetic imports using the real private Registry store and read-only snapshot."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry
from pvpoke_tournament_rehearsal import list_events, read_event
from test_tournament_registry import CAT, SLOTS

HEADER = "相手名,編成ID,大会ID,セット番号,試合番号,先発,控え1,控え2,勝敗"


class TournamentRehearsalTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))
        self.catalog = deepcopy(CAT)
        self.registry = TournamentRegistry(self.path, lambda: self.catalog)
        self.owner = server_actor(private_root_key=True)
        self.other = server_actor(verified_subject="other", authorized_admin_subject="other")

    def roster(self, actor=None):
        result = self.registry.request(actor or self.owner, {"operation":"save-roster", "name":"相手",
            "slots":[{**slot, "cp":100+i} for i,slot in enumerate(SLOTS)]})
        return result["roster_id"]

    def record(self, rows, actor=None):
        csv = HEADER+"\n"+"\n".join(",".join(row) for row in rows)
        result = self.registry.request(actor or self.owner, {"operation":"import-games","preview":False,"csv":csv})
        self.assertEqual(result["errors"], [])
        return result

    def test_empty_and_other_owner_are_not_leaked(self):
        self.assertEqual(list_events(self.registry,self.owner), {"event_ids":[],"has_more":False})
        self.assertEqual(list(self.path.iterdir()), [])
        with self.assertRaises(Denied):
            list_events(self.registry,None)
        rid = self.roster(self.other)
        self.record([["相手",rid,"Private","1","1","azumarill","lanturn","registeel","勝ち"]], self.other)
        self.assertEqual(list_events(self.registry,self.owner)["event_ids"], [])
        with self.assertRaises(Denied) as missing:
            read_event(self.registry,self.owner,"Private")
        self.assertEqual(missing.exception.status,404)

    def test_multi_roster_aggregation_keeps_missing_fields_and_not_duplicate(self):
        a,b = self.roster(),self.roster()
        rows = [["相手",a,"Cup","1","1","azumarill","lanturn","registeel","負け"],
                ["相手",a,"Cup","1","2","azumarill","registeel","lanturn","引分"],
                ["相手",a,"Cup","1","3","?","registeel","lanturn","?"],
                ["相手",b,"Cup","1","1","?","?","?","負け"],
                ["相手",b,"Cup","?","1","azumarill","lanturn","registeel","勝ち"],
                ["相手",b,"Other","1","1","?","?","?","勝ち"]]
        self.assertEqual(self.record(rows),self.record(rows))
        self.registry.request(self.owner,{"operation":"save-game","roster_id":a,"lead":0,"bench":[1,2],"outcome":"win"})
        before = {p.name:p.read_bytes() for p in self.path.iterdir()}
        self.assertEqual(list_events(self.registry,self.owner)["event_ids"],["Cup","Other"])
        result=read_event(self.registry,self.owner,"Cup")
        self.assertEqual(result["sample"],dict(games=4,wins=0,losses=2,draws=1,outcome_unknown=1,
                                               result_known=3,lead_known=2,trio_known=2))
        self.assertEqual((result["unassigned_rows"],result["verified_opponents"],result["unverified"]),(1,2,0))
        first, second = result["tasks"]
        self.assertEqual((first["roster_id"],second["roster_id"]),(a,b))
        self.assertEqual(first["opponent_lead"],"azumarill")
        self.assertEqual(first["opponent_bench_unordered"],["registeel","lanturn"])
        self.assertEqual((first["pattern_sample"]["games"],first["pattern_sample"]["draws"]),(2,1))
        self.assertEqual(first["bench_order"],"unknown")
        self.assertEqual((second["opponent_lead"],second["opponent_bench_unordered"]),(None,[None,None]))
        self.assertEqual(first["dynamic_status"],"uncomputed")
        self.assertFalse(first["selection_practice_ready"])
        self.assertNotIn("cp",first["opponent_members"][0])
        self.assertEqual({p.name:p.read_bytes() for p in self.path.iterdir()},before)

    def test_maximum_three_and_catalog_drift_is_not_confirmed(self):
        ids=[self.roster() for _ in range(4)]
        self.record([["相手",rid,"Cup","1","1","azumarill","lanturn","registeel","負け"] for rid in ids])
        result=read_event(self.registry,self.owner,"Cup")
        self.assertEqual((result["sample"]["losses"],len(result["tasks"])),(4,3))
        del self.catalog["species"]["azumarill"]
        result=read_event(self.registry,self.owner,"Cup")
        self.assertEqual((result["sample"]["games"],result["unverified"],result["tasks"]),(0,4,[]))

    def test_single_move_legality_and_missing_multiple_move_are_not_confused(self):
        self.catalog["species"]["azumarill"]["chargedMoves"]=["PLAY_ROUGH"]
        slots=deepcopy(SLOTS)
        for i in range(1,6):
            self.catalog["species"][slots[i]["species"]].update(fastMoves=["BUBBLE"], chargedMoves=["PLAY_ROUGH"])
            slots[i].update(fast="BUBBLE", charged1="PLAY_ROUGH")
        rid=self.registry.request(self.owner,{"operation":"save-roster","name":"相手","slots":slots})["roster_id"]
        self.record([["相手",rid,"Cup","1","1","?","?","?","負け"]])
        self.assertTrue(read_event(self.registry,self.owner,"Cup")["tasks"][0]["selection_practice_ready"])
        self.catalog["species"]["azumarill"]["chargedMoves"].append("ICE_BEAM")
        self.assertFalse(read_event(self.registry,self.owner,"Cup")["tasks"][0]["selection_practice_ready"])

    def test_only_unassigned_does_not_fabricate_wins(self):
        rid=self.roster()
        self.record([["相手",rid,"Only","?","?","azumarill","lanturn","registeel","勝ち"]])
        self.assertEqual(list_events(self.registry,self.owner)["event_ids"],["Only"])
        result=read_event(self.registry,self.owner,"Only")
        self.assertEqual((result["unassigned_rows"],result["sample"]["wins"],result["tasks"]),(1,0,[]))
