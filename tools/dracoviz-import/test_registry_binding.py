import unittest,copy,tempfile,sys
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from pvpoke_tournament_ai import server_actor, _owner
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry, Invalid as RegistryInvalid
from registry_binding import PrivateDracovizRegistry
from snapshot_store import Invalid

def actor(subject):
    return server_actor(verified_subject=subject,authorized_admin_subject=subject)
def move(raw,kind):
    return dict(raw=raw,type=kind,label=None if raw=="None" else raw)
def make_snapshot(duplicate=False):
    slots=[dict(species=f"Species {i}",cp=1499,marks=["purified"] if i==0 else [],moves=[move("Counter","fighting"),move("Iron Head","steel"),move("None",None)]) for i in range(6)]
    return dict(provider="dracoviz",nativeTournamentId="123456789abc",title="Example",declaredPlayers=3,rounds=[],players=[
        dict(snapshotParticipantIndex=0,name="Same",slots=copy.deepcopy(slots)),
        dict(snapshotParticipantIndex=1,name="Same" if duplicate else "Other",slots=copy.deepcopy(slots)),
        dict(snapshotParticipantIndex=2,name="zzz",slots=[])])
def make_catalog():
    return dict(ready=True,species={f"species_{i}":dict(name=f"Species {i}",fastMoves=["COUNTER"],chargedMoves=["IRON_HEAD"]) for i in range(6)},moves={"COUNTER":dict(name="Counter",type="fighting"),"IRON_HEAD":dict(name="Iron Head",type="steel")})
def refs(p):
    return dict(participant_token=p["participantToken"],reviewed_roster_token=p["reviewedRosterToken"])
def save(adapter,sid,p,alias=None,**kw):
    return adapter.save_reviewed_roster(sid,p["snapshotParticipantIndex"],
                         alias=alias or p["name"],**refs(p),**kw)
class BindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.r=TournamentRegistry(Path(self.tmp.name),make_catalog)
        self.a=PrivateDracovizRegistry(self.r,actor("user1"))
    def roster(self,snapshot,pname="Same"):
        sid=self.a.import_snapshot(snapshot)["snapshot_id"]
        ps=self.a.read_snapshot(sid)["participants"]
        return sid, [p for p in ps if p["name"]==pname]
    def count(self,table):
        with closing(self.r._db()) as db:return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    def test_same_token_idempotent_and_same_name_distinct(self):
        sid,ps=self.roster(make_snapshot(True))
        a=save(self.a,sid,ps[0]);b=save(self.a,sid,ps[0]);c=save(self.a,sid,ps[1])
        self.assertEqual(a["roster_id"],b["roster_id"])
        self.assertTrue(b["duplicate"]);self.assertNotEqual(a["opponent_id"],c["opponent_id"])
        self.assertEqual(self.count("tournament_opponents_v1"),2)
    def test_atomic_midwrite_error(self):
        sid,ps=self.roster(make_snapshot())
        with patch.object(self.r,"_link_event_roster", side_effect=RuntimeError("fail")):
            with self.assertRaises(RuntimeError):save(self.a,sid,ps[0])
        self.assertEqual(self.count("tournament_opponents_v1"),0)
        self.assertEqual(self.count("tournament_rosters_v1"),0)
        self.assertEqual(self.count("dracoviz_registry_bindings_v1"),0)
    def test_corrected_token_rejected_and_old_binding_fixed(self):
        sid,ps=self.roster(make_snapshot())
        p=ps[0];a=save(self.a,sid,p)
        old=self.a.read_snapshot(sid)
        t=next(p for p in old["participants"] if p["name"]=="zzz")
        self.a.assign_roster(sid,p["snapshotParticipantIndex"],t["snapshotParticipantIndex"],source_token=p["participantToken"],target_token=t["participantToken"])
        with self.assertRaisesRegex(Invalid,"stale_reviewed"):save(self.a,sid,p)
        self.assertEqual(self.a.read_snapshot(sid)["raw"],old["raw"])
        with closing(self.r._db()) as db:
            raw,mapped=db.execute("SELECT raw_slots,mapped_slots FROM dracoviz_registry_bindings_v1 WHERE roster=?",(a["roster_id"],)).fetchone()
            self.assertIn('"purified"',raw);self.assertIn('"cp":1499',mapped)
    def test_new_revision_no_implicit_migrate(self):
        p=make_snapshot();sid,ps=self.roster(p);a=save(self.a,sid,ps[0])
        p["players"][0]["slots"][0]["cp"]=1498
        new,ns=self.roster(p)
        self.assertNotEqual(new,sid)
        with self.assertRaises(Invalid):save(self.a,new,ps[0])
        self.assertEqual(save(self.a,sid,ps[0])["roster_id"],a["roster_id"])
        self.assertNotEqual(save(self.a,new,ns[0])["roster_id"],a["roster_id"])
    def test_auth_and_alias(self):
        sid,ps=self.roster(make_snapshot())
        with self.assertRaises(Denied):PrivateDracovizRegistry(self.r,server_actor(private_root_key=True))
        with self.assertRaises(Denied):PrivateDracovizRegistry(self.r,None)
        other=PrivateDracovizRegistry(self.r,actor("user2"))
        with self.assertRaises(Invalid):save(other,sid,ps[0])
        with self.assertRaises(RegistryInvalid):save(self.a,sid,ps[0],alias="a"*41)
        self.assertEqual(self.count("tournament_opponents_v1"),0)
        save(self.a,sid,ps[0],alias="confirmed")
        with self.assertRaisesRegex(Invalid,"saved binding differs"):save(self.a,sid,ps[0],alias="different")
    def test_reopen_and_missing_target(self):
        sid,ps=self.roster(make_snapshot());first=save(self.a,sid,ps[0])
        a=PrivateDracovizRegistry(TournamentRegistry(Path(self.tmp.name),make_catalog),actor("user1"))
        self.assertEqual(save(a,sid,ps[0])["roster_id"],first["roster_id"])
        with closing(self.r._db()) as db, db:db.execute("DELETE FROM tournament_rosters_v1 WHERE id=?",(first["roster_id"],))
        with self.assertRaisesRegex(Invalid,"target unavailable"):save(a,sid,ps[0])
    def test_cp1_invalid_no_registry_write(self):
        p=make_snapshot();p["players"][0]["slots"][0]["cp"]=1
        sid,ps=self.roster(p)
        with self.assertRaisesRegex(Invalid,"invalid_observed_cp"):save(self.a,sid,ps[0])
        self.assertEqual(self.count("tournament_opponents_v1"),0)
    def test_concurrent_same_reference_one_roster(self):
        sid,ps=self.roster(make_snapshot())
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:save(self.a,sid,ps[0]),range(2)))
        self.assertEqual(results[0]["roster_id"],results[1]["roster_id"])
        self.assertEqual(sorted(x["duplicate"] for x in results),[False,True])
        self.assertEqual(self.count("tournament_opponents_v1"),1)
    def test_event_fixed_and_missing_link_rejected(self):
        sid,ps=self.roster(make_snapshot())
        owner=_owner(actor("user1"))
        eid=self.r.request(actor("user1"),{"operation":"save-event","name":"Example Event"})["event"]["event_id"]
        other=self.r.request(actor("user2"),{"operation":"save-event","name":"Other Owner Event"})["event"]["event_id"]
        with self.assertRaises(Denied):save(self.a,sid,ps[0],event_id=other)
        first=save(self.a,sid,ps[0],event_id=eid)
        self.assertEqual(save(self.a,sid,ps[0],event_id=eid)["roster_id"],first["roster_id"])
        with self.assertRaisesRegex(Invalid,"saved binding differs"):save(self.a,sid,ps[0])
        with closing(self.r._db()) as db,db:
            db.execute("DELETE FROM tournament_workflow_event_rosters_v1 WHERE owner=? AND event_id=?", (owner,eid))
        with self.assertRaisesRegex(Invalid,"event link unavailable"):save(self.a,sid,ps[0],event_id=eid)
if __name__=="__main__":unittest.main()
