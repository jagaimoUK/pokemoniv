import hashlib,json,tempfile,unittest
from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry
from registry_binding import PrivateDracovizRegistry
from test_registry_binding import actor,make_snapshot,make_catalog
from private_read_gateway import read_saved,READ
from candidate_mutation import CandidatePool,save_candidate,save_request,RECEIPTS,OWN,TTL,MAX_CANDIDATES

class CandidateMutationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.registry=TournamentRegistry(Path(self.tmp.name),make_catalog)
        self.actor=actor('user1');self.now=[1000.]
        self.pool=CandidatePool(clock=lambda:self.now[0]);self.p=make_snapshot()
    def stage(self,p=None):return self.pool.stage(self.actor,self.p if p is None else p)
    def save(self,stage,own=None,*,pool=None,who=None):return save_candidate(self.registry,pool or self.pool,who or self.actor,stage['candidate_ref'],own_participant_index=own)
    def selected(self,stage,name='Same'):return next(p['snapshotParticipantIndex'] for p in stage['participants'] if p['name']==name)
    def count(self,table):
        with closing(self.registry._db()) as db:return db.execute('SELECT count(*) FROM '+table).fetchone()[0]
    def read(self,sid):return read_saved(self.registry,self.actor,dict(operation=READ,snapshot_id=sid))
    def test_stage_does_not_write_and_freezes_source(self):
        p=make_snapshot();stage=self.stage(p)
        self.assertFalse(self.registry.history.path.exists());self.assertIsNone(stage['snapshot_id'])
        i=self.selected(stage);self.assertIsNone(stage['participants'][i]['participantToken']);self.assertIsNone(stage['participants'][i]['reviewedRosterToken'])
        p['players'][0]['slots'][0]['cp']=1300
        result=self.save(stage,i);self.assertEqual(result['participants'][i]['slots'][0]['cp'],1499)
        self.assertEqual(result['own_participant_index'],i)
    def test_auth_and_cross_owner_stage_save(self):
        for a in (None,server_actor(private_root_key=True)):
            with self.assertRaises(Denied) as err:self.pool.stage(a,self.p)
            self.assertEqual(err.exception.status,403)
        stage=self.stage()
        with self.assertRaises(Denied) as err:self.save(stage,who=actor('owner2'))
        self.assertEqual(err.exception.status,404);self.assertFalse(self.registry.history.path.exists())
        with self.assertRaises(Denied) as err:save_candidate(self.registry,self.pool,server_actor(private_root_key=True),stage['candidate_ref'],own_participant_index=None)
        self.assertEqual(err.exception.status,403)
        self.assertFalse(self.registry.history.path.exists())
    def test_durable_replay_after_expiry_and_conflicting_input(self):
        stage=self.stage();i=self.selected(stage);first=self.save(stage,i)
        self.now[0]+=TTL+1;new_pool=CandidatePool(clock=lambda:self.now[0]);before=hashlib.sha256(self.registry.history.path.read_bytes()).hexdigest()
        replay=self.save(stage,i,pool=new_pool)
        self.assertEqual(replay['snapshot_id'],first['snapshot_id']);self.assertTrue(replay['replay']);self.assertEqual(replay['own_participant_index'],i)
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).hexdigest(),before)
        with self.assertRaises(Denied) as err:self.save(stage,None,pool=new_pool)
        self.assertEqual(err.exception.status,409)
        with closing(self.registry._db()) as db:
            refhash=db.execute('SELECT ref_hash FROM '+RECEIPTS).fetchone()[0]
            self.assertEqual(refhash,hashlib.sha256(stage['candidate_ref'].encode('ascii')).hexdigest());self.assertNotEqual(refhash,stage['candidate_ref'])
    def test_expired_without_receipt_no_database(self):
        stage=self.stage();self.now[0]+=TTL+1
        with self.assertRaises(Denied) as err:self.save(stage)
        self.assertEqual(err.exception.status,404);self.assertFalse(self.registry.history.path.exists())
    def test_duplicate_source_retains_own_and_conflicting_choice(self):
        stage=self.stage();i=self.selected(stage);first=self.save(stage,i)
        stage2=self.stage();second=self.save(stage2)
        self.assertEqual(first['snapshot_id'],second['snapshot_id']);self.assertTrue(second['duplicate']);self.assertEqual(second['own_participant_index'],i)
        stage3=self.stage();other=self.selected(stage3,'Other')
        with self.assertRaises(Denied) as err:self.save(stage3,other)
        self.assertEqual(err.exception.status,409);self.assertEqual(self.count(RECEIPTS),2);self.assertEqual(self.count('dracoviz_snapshots_v1'),1)
        self.assertEqual(self.read(first['snapshot_id'])['own_participant_index'],i)
    def test_correction_rejects_stale_own_and_old_receipt_retained(self):
        stage=self.stage();i=self.selected(stage);first=self.save(stage,i);sid=first['snapshot_id']
        a=PrivateDracovizRegistry(self.registry,self.actor);v=a.read_snapshot(sid);src=v['participants'][i];dst=next(x for x in v['participants'] if x['name']=='zzz')
        a.assign_roster(sid,i,dst['snapshotParticipantIndex'],source_token=src['participantToken'],target_token=dst['participantToken'])
        self.assertIsNone(self.read(sid)['own_participant_index']);old=self.save(stage,i);self.assertTrue(old['replay']);self.assertIsNone(old['own_participant_index'])
        again=self.stage()
        with self.assertRaises(Denied) as err:self.save(again,i)
        self.assertEqual(err.exception.status,409);self.assertEqual(self.count(RECEIPTS),1)
        self.assertEqual(a.read_snapshot(sid)['raw'],v['raw'])
    def test_ambiguous_duplicate_identity_rejects_but_snapshot_without_own_ok(self):
        stage=self.stage(make_snapshot(True));i=self.selected(stage)
        with self.assertRaises(Denied) as err:self.save(stage,i)
        self.assertEqual(err.exception.status,422);self.assertEqual(self.count('dracoviz_snapshots_v1'),0);self.assertEqual(self.count(RECEIPTS),0)
        result=self.save(stage);self.assertIsNone(result['own_participant_index']);self.assertEqual(self.count('dracoviz_snapshots_v1'),1)
    def test_mid_save_rollback_and_explicit_retry(self):
        stage=self.stage();i=self.selected(stage)
        with patch('candidate_mutation._confirm_own',side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(RuntimeError):self.save(stage,i)
        self.assertEqual(self.count('dracoviz_snapshots_v1'),0);self.assertEqual(self.count(OWN),0);self.assertEqual(self.count(RECEIPTS),0)
        result=self.save(stage,i);self.assertEqual(result['own_participant_index'],i)
    def test_concurrent_same_candidate_single_receipt(self):
        stage=self.stage();i=self.selected(stage)
        with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(lambda _:self.save(stage,i),range(4)))
        self.assertEqual(len({v['snapshot_id'] for v in results}),1);self.assertEqual(sum(not v['replay'] for v in results),1)
        self.assertEqual(self.count(RECEIPTS),1);self.assertEqual(self.count('dracoviz_snapshots_v1'),1);self.assertEqual(self.count(OWN),1)
    def test_pool_budget_and_expiry(self):
        for _ in range(MAX_CANDIDATES):self.stage()
        with self.assertRaises(Denied) as err:self.stage()
        self.assertEqual(err.exception.status,503)
        self.now[0]+=TTL+1;self.stage();self.assertFalse(self.registry.history.path.exists())
    def test_save_request_rejects_owner_raw_bool_and_duplicate_keys(self):
        stage=self.stage();base=dict(operation='save-dracoviz-candidate',candidate_ref=stage['candidate_ref'],own_participant_index=None)
        for x in (dict(base,owner='other'),dict(base,raw=self.p),dict(base,own_participant_index=True)):
            with self.assertRaises(Denied) as err:save_request(self.registry,self.pool,self.actor,json.dumps(x).encode())
            self.assertEqual(err.exception.status,400)
        with self.assertRaises(Denied) as err:save_request(self.registry,self.pool,self.actor,b'{"operation":"x","operation":"save-dracoviz-candidate"}')
        self.assertEqual(err.exception.status,400);self.assertFalse(self.registry.history.path.exists())
    def test_legacy_read_does_not_create_mutation_tables(self):
        a=PrivateDracovizRegistry(self.registry,self.actor)
        sid=a.import_snapshot(self.p)['snapshot_id']
        before=hashlib.sha256(self.registry.history.path.read_bytes()).hexdigest()
        self.assertIsNone(self.read(sid)['own_participant_index'])
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).hexdigest(),before)
        with closing(self.registry._db()) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (OWN,)).fetchone())
    def test_receipt_capacity_preserves_existing(self):
        first=self.stage()
        with patch('candidate_mutation.MAX_RECEIPTS_PER_OWNER',1):
            sid=self.save(first)['snapshot_id']
            second=self.stage()
            with self.assertRaises(Denied) as err:self.save(second)
            self.assertEqual(err.exception.status,503)
            self.assertEqual(self.save(first)['snapshot_id'],sid)
            self.assertEqual(self.count(RECEIPTS),1)
            self.assertEqual(self.count('dracoviz_snapshots_v1'),1)
if __name__=='__main__':unittest.main()
