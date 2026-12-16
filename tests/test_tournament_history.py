"""Saved history HTTP and owner boundaries; provider replaced by the existing fixture."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pvpoke_tournament_ai as ai
import test_tournament_vertex_admin_review as review
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_history import TournamentHistory


class HistoryHTTP(review.VertexAdminReviewTests):
    def test_completed_review_is_saved_and_readable_without_vertex(self):
        status, result = self._post({**self.body,"private_opponent_alias":"対戦相手A"})
        self.assertEqual((status, result["status"], result["history_saved"]), (200, "complete", True))
        with patch.dict(os.environ, {"PVP_TOURNAMENT_AI_ENABLED":"0",
                                     "PVP_TOURNAMENT_AI_PROVIDER_ENABLED":"0"}):
            self.assertEqual(self._post({"operation":"list-history","page":0}, Authorization="")[0], 401)
            status, listing = self._post({"operation":"list-history","page":0})
            self.assertEqual(status,200)
            self.assertEqual(len(listing["entries"]),1)
            key=listing["entries"][0]["id"]
            status, saved=self._post({"operation":"read-history","id":key})
            self.assertEqual(status,200)
            self.assertEqual(saved["analysis_record"]["analysis"],result["analysis"])
            self.assertEqual(saved["private_alias"],"対戦相手A")
            self.assertNotIn("対戦相手A",str(self.fixture.queries))
            self.assertEqual(self._post({"operation":"read-history","id":"8"*32})[0],404)
            self.assertEqual(self._post({"operation":"list-history","page":0,"private_alias":"別の相手"})[1]["entries"],[])
            self.assertEqual(len(self._post({"operation":"list-history","page":0,"private_alias":"対戦相手A"})[1]["entries"]),1)
        self.vertex.assert_called_once()
        self.developer.assert_not_called()

    def test_partial_result_never_stored(self):
        self.vertex.side_effect=RuntimeError("synthetic provider failure")
        status, result=self._post(self.body)
        self.assertEqual(status,200)
        self.assertNotEqual(result["status"],"complete")
        self.assertEqual(self._post({"operation":"list-history","page":0})[1]["entries"],[])


for _name in vars(review.VertexAdminReviewTests):
    if _name.startswith("test_"):
        setattr(HistoryHTTP,_name,None)


class HistoryIsolation(TestCase):
    def test_another_owner_cannot_read_saved_result(self):
        import test_tournament_ai as base
        fixture=base.TournamentTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        report=fixture.observation_packet()
        key="a"*32
        result=dict(status="complete",analysis=fixture.analysis(),calculations=[])
        owner=ai.server_actor(private_root_key=True)
        other=ai.server_actor(verified_subject="other",authorized_admin_subject="other")
        with TemporaryDirectory() as temp:
            store=TournamentHistory(Path(temp))
            self.assertEqual(store.save_completed(owner,key,report,result),key)
            self.assertEqual(store.save_completed(owner,key,report,result),key)
            self.assertEqual(len(store.list(owner,0)["entries"]),1)
            self.assertEqual(store.list(other,0)["entries"],[])
            with self.assertRaises(Denied) as denied:
                store.read(other,key)
            self.assertEqual(denied.exception.status,404)
            self.assertEqual(store.read(owner,key)["analysis_record"]["sample"]["matches"],len(report["observations"]["matches"]))
