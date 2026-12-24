"""Real existing Handler methods + signed synthetic OAuth, no live route."""
import copy,hashlib,http.client,json,os,socket,sys,tempfile,threading,time,types,unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric import rsa
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
os.environ.setdefault('PVP_API_KEY','test-'+'x'*32)
import pvpoke_mcp_remote as remote
from pvpoke_http_security import BoundedHTTPServer,RateBudget,safe_equal
from pvpoke_tournament_registry import TournamentRegistry
from registry_binding import PrivateDracovizRegistry
from test_registry_binding import actor,make_snapshot,make_catalog
from private_read_gateway import handle,PATH,LIST,READ
from reviewed_preview import OP as P
from pvpoke_tournament_gateway import BODY_LIMIT
from candidate_commands import CandidateCommands,STAGE_OP
from candidate_mutation import CandidatePool,SAVE_OP,TTL
from snapshot_store import MAX_JSON_BYTES

ORIGIN='https://example.invalid';ISSUER='https://issuer.invalid/';SUB='user1';AUD=ORIGIN+'/mcp'

class NoJwks:
    def get_signing_keys(self,*a,**kw):raise AssertionError('unexpected external JWKS')

class HttpReadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.wrong=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    def sign(self,**changes):
        key=changes.pop('key',self.private)
        claims=dict(iss=ISSUER,aud=AUD,sub=SUB,scope='openid',exp=int(time.time())+300)
        claims.update(changes)
        return 'Bearer '+remote.jwt.encode(claims,key,algorithm='RS256',headers={'kid':'fixture'})
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.registry=TournamentRegistry(Path(self.tmp.name),make_catalog)
        self.adapter=PrivateDracovizRegistry(self.registry,actor(SUB))
        p=make_snapshot();self.sid=self.adapter.import_snapshot(p)['snapshot_id']
        self.view=self.adapter.read_snapshot(self.sid)
        p2=copy.deepcopy(p);p2['players'][0]['slots'][0]['cp']=1498
        self.new=self.adapter.import_snapshot(p2)['snapshot_id']
        other=PrivateDracovizRegistry(self.registry,actor('other-user'))
        self.other=other.import_snapshot(p)['snapshot_id']
        patches=dict(AUTH0_ENABLED=True,AUTH0_ISSUER=ISSUER,AUTH0_ALLOWED_SUB=SUB,JWT_AUDIENCE=AUD,OAUTH_SCOPE='openid',
          RATE_BUDGET=RateBudget(),_JWKS_KEY_CACHE={'fixture':(types.SimpleNamespace(key=self.private.public_key()),time.monotonic()+300)},
          _JWKS_NEG_CACHE={},_JWT_BAD_SIG_CACHE={},_JWT_GOOD_SIG_CACHE={},_JWKS_FULL_SET_FRESH_UNTIL=time.monotonic()+300,JWKS=NoJwks())
        for key,value in patches.items():
            p=patch.object(remote,key,value,create=(key=="JWKS"));p.start();self.addCleanup(p.stop)
        self.slots=threading.BoundedSemaphore(4)
        self.calls={'registry':0,'catalog':0};self.enabled=True;self.oauth_enabled=True
        self.bearer=self.sign();outer=self
        def registry_factory():outer.calls['registry']+=1;return TournamentRegistry(Path(outer.tmp.name),None)
        def catalog_factory():outer.calls['catalog']+=1;return make_catalog()
        self.worker_calls=[];self.mutations_enabled=False;self.worker_fail=False
        self.now=[1000.];self.candidate_pool=CandidatePool(clock=lambda:self.now[0])
        p=make_snapshot();p['nativeTournamentId']='abcdef123456';self.worker_payload=json.dumps(p).encode()
        def acquire(url):
            outer.worker_calls.append(url)
            if outer.worker_fail:raise RuntimeError('synthetic worker error')
            return outer.worker_payload
        self.commands=CandidateCommands(self.candidate_pool,trusted_acquire=acquire)
        class Local(remote.Handler):
            def log_message(self,*a):pass
            def do_POST(self):
                return handle(self,enabled=outer.enabled,origin=ORIGIN,oauth_enabled=outer.oauth_enabled,
                    allowed_subject=SUB,verify_oauth=lambda raw:remote._evaluate_oauth_token(raw,rate_checker=remote.RATE_BUDGET.allow),
                    is_root_bearer=lambda raw:safe_equal(raw,'Bearer '+remote.API_KEY),slots=outer.slots,
                    registry_factory=registry_factory,catalog_factory=catalog_factory,
                    mutations_enabled=outer.mutations_enabled,mutation_service=outer.commands)
            do_GET=do_POST
        self.server=BoundedHTTPServer(('127.0.0.1',0),Local,max_workers=4,socket_timeout=2,request_timeout=5)
        self.port=self.server.server_address[1]
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.02},daemon=True);self.thread.start()
        def stop():self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)
        self.addCleanup(stop)
    def send(self,args=None,*,raw=None,auth=None,origin=ORIGIN,method='POST',path=PATH,extra=(),length=None):
        body=raw if raw is not None else json.dumps(args or {'operation':LIST}).encode()
        conn=http.client.HTTPConnection('127.0.0.1',self.port,timeout=3)
        try:
            conn.putrequest(method,path);conn.putheader('Content-Type','application/json')
            if origin is not None:conn.putheader('Origin',origin)
            a=self.bearer if auth is None else auth
            if a is not False:conn.putheader('Authorization',a)
            conn.putheader('Content-Length',str(len(body) if length is None else length))
            for k,v in extra:conn.putheader(k,v)
            conn.endheaders(body);r=conn.getresponse();data=r.read();headers=dict(r.getheaders())
            return r.status,json.loads(data) if data else None,headers
        finally:conn.close()
    def preview_args(self,p=None,sid=None):
        p=p or self.view['participants'][0]
        return {'operation':P,'snapshot_id':sid or self.sid,'participant_index':p['snapshotParticipantIndex'],'participant_token':p['participantToken'],'reviewed_roster_token':p['reviewedRosterToken']}
    def test_real_signed_reads_pagination_and_no_write(self):
        before=hashlib.sha256(self.registry.history.path.read_bytes()).digest()
        code,one,headers=self.send({'operation':LIST,'page_size':1});self.assertEqual(code,200);self.assertEqual(headers.get('Cache-Control'),'no-store')
        self.assertEqual([e['snapshot_id'] for e in one['entries']],[self.new]);self.assertEqual(one['next_before'],self.new)
        code,two,_=self.send({'operation':LIST,'page_size':1,'before_snapshot_id':one['next_before']});self.assertEqual(code,200);self.assertEqual([e['snapshot_id'] for e in two['entries']],[self.sid]);self.assertIsNone(two['next_before'])
        code,v,_=self.send({'operation':READ,'snapshot_id':self.sid});self.assertEqual(code,200);self.assertEqual(v['snapshot_id'],self.sid);self.assertFalse(v['game_selections_available']);self.assertNotIn('players',v['raw']);self.assertIsNone(v['own_participant_index'])
        self.assertEqual(self.calls['catalog'],0)
        code,pr,_=self.send(self.preview_args());self.assertEqual(code,200);self.assertEqual(pr['status'],'catalog_validated_not_calculated');self.assertEqual(len(pr['slots']),6);self.assertNotIn('report',pr);self.assertEqual(self.calls['catalog'],1)
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).digest(),before)
    def test_auth_scope_and_invalid_signature(self):
        access=remote.AppAccess();session='Bearer '+access.issue(ORIGIN)['url'].split('#access=',1)[1]
        for a in (False,'Bearer '+remote.API_KEY,session,self.sign(sub='other-user'),self.sign(aud='wrong'),self.sign(iss='https://wrong.invalid/'),self.sign(scope='wrong'),self.sign(key=self.wrong),self.sign(exp=int(time.time())-120)):
            with self.subTest():self.assertEqual(self.send(auth=a,extra=(('Cookie','synthetic=session'),))[0],401)
        self.assertEqual(self.calls,{'registry':0,'catalog':0})
        self.assertEqual(self.send({'operation':READ,'snapshot_id':self.other})[0],404)
    def test_disabled_get_duplicate_headers_and_bad_payload(self):
        self.enabled=False;self.assertEqual(self.send()[0],404);self.enabled=True
        self.assertEqual(self.send(method='GET')[0],404);self.assertEqual(self.send(path=PATH+'/')[0],404)
        self.assertEqual(self.send(origin='https://evil.invalid')[0],403)
        self.assertEqual(self.send(extra=(('Origin',ORIGIN),))[0],403)
        self.assertEqual(self.send(extra=(('Authorization',self.bearer),))[0],401)
        self.assertEqual(self.send(extra=(('Content-Length','1'),))[0],400)
        self.assertEqual(self.send(extra=(('Transfer-Encoding','chunked'),))[0],400)
        self.assertEqual(self.send(raw=b'x'*(BODY_LIMIT+1))[0],413)
        self.assertEqual(self.send(raw=b'{"operation":"x","operation":"list-dracoviz-saved"}')[0],400)
        self.assertEqual(self.send(raw=b'{"operation":"list-dracoviz-saved","page_size":NaN}')[0],400)
        self.assertEqual(self.send({'operation':LIST,'owner':SUB})[0],400)
        self.assertEqual(self.send({'operation':LIST,'page_size':9})[0],400)
        self.assertEqual(self.send({'operation':'save-dracoviz'})[0],400)
        self.assertEqual(self.calls,{'registry':0,'catalog':0})
    def test_short_body_and_busy_slot(self):
        s=socket.create_connection(('127.0.0.1',self.port),timeout=3)
        with s:
            s.sendall((f'POST {PATH} HTTP/1.0\r\nOrigin: {ORIGIN}\r\nAuthorization: {self.bearer}\r\nContent-Type: application/json\r\nContent-Length: 20\r\n\r\n{{}}').encode());s.shutdown(socket.SHUT_WR)
            data=b''
            while True:
                b=s.recv(4096)
                if not b:break
                data+=b
            self.assertIn(b' 400 ',data.split(b'\r\n',1)[0])
        for _ in range(4):self.assertTrue(self.slots.acquire(blocking=False))
        try:self.assertEqual(self.send()[0],503)
        finally:
            for _ in range(4):self.slots.release()
        self.assertEqual(self.calls,{'registry':0,'catalog':0})
    def test_stale_review_and_malformed_preview(self):
        ps=self.view['participants'];source=next(p for p in ps if p['name']=='Same');target=next(p for p in ps if p['name']=='zzz')
        self.adapter.assign_roster(self.sid,source['snapshotParticipantIndex'],target['snapshotParticipantIndex'],source_token=source['participantToken'],target_token=target['participantToken'])
        self.assertEqual(self.send(self.preview_args(target))[0],409)
        calls=self.calls['catalog'];a=self.preview_args();a['participant_index']=True
        self.assertEqual(self.send(a)[0],400);self.assertEqual(self.calls['catalog'],calls)
    def stage_args(self):return {'operation':STAGE_OP,'url':'https://www.dracoviz.gg/en/tournament/abcdef123456'}
    def test_mutation_disabled_and_strong_owner_only(self):
        before=hashlib.sha256(self.registry.history.path.read_bytes()).digest()
        self.assertEqual(self.send(self.stage_args())[0],400)
        self.mutations_enabled=True
        for a in (False,'Bearer '+remote.API_KEY,self.sign(sub='other-user'),self.sign(key=self.wrong)):
            self.assertEqual(self.send(self.stage_args(),auth=a,extra=(('Cookie','synthetic=remembered'),))[0],401)
        self.assertEqual(self.send(self.stage_args(),origin='https://evil.invalid')[0],403)
        self.assertEqual(self.send(self.stage_args(),extra=(('Authorization',self.bearer),))[0],401)
        self.assertEqual(self.send(self.stage_args(),extra=(('Origin',ORIGIN),))[0],403)
        self.assertEqual(self.worker_calls,[]);self.assertEqual(self.calls,{'registry':0,'catalog':0})
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).digest(),before)
    def test_stage_then_explicit_save_and_replay_read(self):
        self.mutations_enabled=True
        before=hashlib.sha256(self.registry.history.path.read_bytes()).digest()
        code,stage,_=self.send(self.stage_args());self.assertEqual(code,200);self.assertIsNone(stage['snapshot_id'])
        self.assertEqual(self.worker_calls,[self.stage_args()['url']]);self.assertEqual(self.calls,{'registry':0,'catalog':0})
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).digest(),before)
        i=next(p['snapshotParticipantIndex'] for p in stage['participants'] if p['name']=='Same')
        save={'operation':SAVE_OP,'candidate_ref':stage['candidate_ref'],'own_participant_index':i}
        code,result,_=self.send(save);self.assertEqual(code,200);self.assertEqual(result['own_participant_index'],i);self.assertFalse(result['replay'])
        sid=result['snapshot_id'];after=hashlib.sha256(self.registry.history.path.read_bytes()).digest();self.now[0]+=TTL+1
        self.commands=CandidateCommands(CandidatePool(clock=lambda:self.now[0]),trusted_acquire=lambda _:None)
        code,replay,_=self.send(save);self.assertEqual(code,200);self.assertEqual(replay['snapshot_id'],sid);self.assertTrue(replay['replay'])
        self.assertEqual(self.send(dict(save,own_participant_index=None))[0],409)
        code,read,_=self.send({'operation':READ,'snapshot_id':sid});self.assertEqual(code,200);self.assertEqual(read['own_participant_index'],i)
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).digest(),after);self.assertEqual(self.calls['catalog'],0)
    def test_stage_rejects_client_inputs_and_invalid_urls(self):
        self.mutations_enabled=True;base=self.stage_args();before=hashlib.sha256(self.registry.history.path.read_bytes()).digest()
        for x in (dict(base,owner=SUB),dict(base,raw=make_snapshot()),dict(base,url='https://evil.invalid/en/tournament/abcdef123456'),dict(base,url=base['url']+'/'),dict(base,url=base['url']+'?x=1'),dict(base,url='https://user@www.dracoviz.gg/en/tournament/abcdef123456')):
            self.assertEqual(self.send(x)[0],400)
        self.assertEqual(self.send(raw=b'{"operation":"stage-dracoviz-public","url":"x","url":"y"}')[0],400)
        self.assertEqual(self.worker_calls,[]);self.assertEqual(self.calls,{'registry':0,'catalog':0})
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).digest(),before)
    def test_worker_invalid_and_failure_preserve_verified_candidate(self):
        self.mutations_enabled=True;good=self.worker_payload
        code,stage,_=self.send(self.stage_args());self.assertEqual(code,200)
        before=hashlib.sha256(self.registry.history.path.read_bytes()).digest()
        malformed=make_snapshot();malformed['nativeTournamentId']='abcdef123456';malformed['players'][0]['slots']=malformed['players'][0]['slots'][:5]
        for payload in (json.dumps(make_snapshot()).encode(),b'{"provider":"dracoviz","provider":"dracoviz"}',b'{"x":NaN}',b'x'*(MAX_JSON_BYTES+1),json.dumps(malformed).encode(),good.decode()):
            self.worker_payload=payload;self.assertEqual(self.send(self.stage_args())[0],502)
        self.worker_fail=True;self.assertEqual(self.send(self.stage_args())[0],503)
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).digest(),before)
        code,saved,_=self.send({'operation':SAVE_OP,'candidate_ref':stage['candidate_ref'],'own_participant_index':None});self.assertEqual(code,200);self.assertEqual(saved['raw']['nativeTournamentId'],'abcdef123456')
        self.assertEqual(self.calls['catalog'],0)
    def test_staged_candidate_is_owner_scoped(self):
        self.mutations_enabled=True
        stage=self.candidate_pool.stage(actor('other-user'),make_snapshot())
        before=hashlib.sha256(self.registry.history.path.read_bytes()).digest()
        self.assertEqual(self.send({'operation':SAVE_OP,'candidate_ref':stage['candidate_ref'],'own_participant_index':None})[0],404)
        self.assertEqual(hashlib.sha256(self.registry.history.path.read_bytes()).digest(),before);self.assertEqual(self.worker_calls,[])
    def test_stage_semaphore_rejects_without_worker(self):
        self.mutations_enabled=True
        self.assertTrue(self.commands._slot.acquire(blocking=False))
        try:self.assertEqual(self.send(self.stage_args())[:2],(503,{'error':'acquisition_busy'}))
        finally:self.commands._slot.release()
        self.assertEqual(self.worker_calls,[])
        self.assertEqual(self.send(self.stage_args())[0],200)
if __name__=='__main__':unittest.main()
