import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry
from registry_binding import PrivateDracovizRegistry
from reviewed_preview import OP, preview_request
from test_registry_binding import actor, make_snapshot, make_catalog

class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.registry=TournamentRegistry(self.path,make_catalog)
        self.a=actor("user1")
        self.bridge=PrivateDracovizRegistry(self.registry,self.a)
        self.sid=self.bridge.import_snapshot(make_snapshot())["snapshot_id"]
        self.view=self.bridge.read_snapshot(self.sid)
        self.p=next(p for p in self.view["participants"] if p["name"]=="Same")
        self.db=self.registry.history.path
    def body(self,p=None,**changes):
        p=self.p if p is None else p
        args={"operation":OP,"snapshot_id":self.sid,"participant_index":p["snapshotParticipantIndex"],
              "participant_token":p["participantToken"],"reviewed_roster_token":p["reviewedRosterToken"]}
        args.update(changes)
        return json.dumps(args).encode()
    def preview(self,raw=None,*,who=None,catalog=None):
        return preview_request(self.registry,self.a if who is None else who,
            self.body() if raw is None else raw,catalog=make_catalog() if catalog is None else catalog)
    def deny(self,status,raw=None,who=None,catalog=None):
        with self.assertRaises(Denied) as raised:self.preview(raw,who=who,catalog=catalog)
        self.assertEqual(raised.exception.status,status,str(raised.exception))
    def test_valid_private_selected_only_no_writes_or_calls(self):
        before=self.db.read_bytes()
        with patch.object(self.registry,"_db",side_effect=AssertionError("must not open writable registry")), patch.object(self.registry,"load_catalog",side_effect=AssertionError("must not fetch")), patch("reviewed_preview.sqlite3.connect",wraps=sqlite3.connect) as connect:
            r=self.preview()
            addr=connect.call_args
            self.assertIn("mode=ro",addr.args[0]);self.assertTrue(addr.kwargs["uri"])
        self.assertEqual(r["status"],"catalog_validated_not_calculated")
        self.assertEqual(len(r["slots"]),6)
        self.assertEqual(r["slots"][0]["cp"],1499)
        self.assertEqual(r["observed_slots"][0]["marks"],["purified"])
        self.assertNotIn("Other",json.dumps(r));self.assertNotIn("analysis",r)
        self.assertEqual(before,self.db.read_bytes())
    def test_root_missing_and_other_owner(self):
        self.deny(403,who=server_actor(private_root_key=True))
        with self.assertRaises(Denied) as e:preview_request(self.registry,None,self.body(),catalog=make_catalog())
        self.assertEqual(e.exception.status,403)
        self.deny(404,who=actor("other"))
        self.deny(404,self.body(snapshot_id=876),who=actor("other"))
    def test_exact_request_and_size(self):
        for changes in ({"owner":"x"},{"slots":[]},{"url":"https://synthetic.invalid"},{"snapshot_id":True},
                        {"participant_index":True},{"participant_token":"x"},{"operation":"run-vertex-review"}):
            self.deny(400,self.body(**changes))
        self.deny(400,b'{"operation":"a","operation":"b"}')
        self.deny(400,b'{"operation":NaN}')
        self.deny(413,b' '*24001)
    def test_revision_and_attribution(self):
        t=next(p for p in self.view["participants"] if not p["slots"])
        self.bridge.assign_roster(self.sid,self.p["snapshotParticipantIndex"],t["snapshotParticipantIndex"],
            source_token=self.p["participantToken"],target_token=t["participantToken"])
        self.deny(409)
        v=self.bridge.read_snapshot(self.sid)
        fresh=v["participants"][t["snapshotParticipantIndex"]]
        r=self.preview(self.body(fresh))
        self.assertEqual(r["name"],"zzz");self.assertEqual(r["source_index"],self.p["snapshotParticipantIndex"])
        oldsrc=v["participants"][self.p["snapshotParticipantIndex"]]
        self.assertEqual(self.preview(self.body(oldsrc))["status"],"roster_unavailable")
        other=make_snapshot();other["players"][0]["slots"][0]["cp"]=1498
        new=self.bridge.import_snapshot(other)["snapshot_id"]
        self.deny(400,self.body(fresh,snapshot_id=new))
    def test_missing_and_symlink_no_creation(self):
        with tempfile.TemporaryDirectory() as d:
            r=TournamentRegistry(Path(d),make_catalog)
            with self.assertRaises(Denied) as e:preview_request(r,self.a,self.body(),catalog=make_catalog())
            self.assertEqual(e.exception.status,404);self.assertFalse(r.history.path.exists())
            r.history.path.symlink_to(self.db)
            with self.assertRaises(Denied) as e:preview_request(r,self.a,self.body(),catalog=make_catalog())
            self.assertEqual(e.exception.status,503)
    def test_corrupt_payload_and_rehashed_noncanonical(self):
        with closing(sqlite3.connect(self.db)) as db,db:
            old=db.execute("SELECT payload FROM dracoviz_snapshots_v1 WHERE id=?",(self.sid,)).fetchone()[0]
            changed=old.replace('"cp":1499','"cp":1498',1)
            db.execute("UPDATE dracoviz_snapshots_v1 SET payload=? WHERE id=?",(changed,self.sid))
        self.deny(503)
        dup=old.replace('"title":"Example"','"title":"Example","title":"Example"')
        self.assertNotEqual(dup,old)
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute("UPDATE dracoviz_snapshots_v1 SET payload=?,digest=? WHERE id=?",(dup,hashlib.sha256(dup.encode()).hexdigest(),self.sid))
        self.deny(503)
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute("UPDATE dracoviz_snapshots_v1 SET payload=?,digest=?,event=? WHERE id=?",(old,hashlib.sha256(old.encode()).hexdigest(),"aaaaaaaaaaaa",self.sid))
        self.deny(503)
    def test_invalid_cp_and_catalog_remain_uncalculated(self):
        self.deny(422,catalog={"ready":True,"species":{},"moves":{}})
        data=make_snapshot()
        data["players"][0]["slots"][0]["cp"]=1
        sid=self.bridge.import_snapshot(data)["snapshot_id"]
        p=next(p for p in self.bridge.read_snapshot(sid)["participants"] if p["name"]=="Same")
        r=self.preview(self.body(p,snapshot_id=sid))
        self.assertEqual(r,{"status":"invalid_observed_cp","slots":None})
if __name__=="__main__":
    unittest.main()
