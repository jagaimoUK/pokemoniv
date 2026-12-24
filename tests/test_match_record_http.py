import hashlib, http.client, json, os, socket, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric import rsa
os.environ.setdefault('PVP_API_KEY','test-'+'x'*32)
import pvpoke_mcp_remote as remote
from pvpoke_http_security import BoundedHTTPServer, RateBudget
from pvpoke_match_record_csv import export_csv, import_csv, MAX_BYTES
from pvpoke_match_record_store import MatchRecordStore
from pvpoke_app_access import AppAccess, BrowserLogin
from pvpoke_auth_store import CredentialStore

BASE='/app-api/match-record'
ISS='https://synthetic.invalid/'
AUD='https://synthetic.invalid/mcp'
SUB='synthetic-A'

def record(id, outcome='win'):
    return {'battle_id':id,'source':'manual','outcome':outcome,'played_at':'2026-12-24'}
def owner(sub):
    return 'oauth:'+hashlib.sha256(json.dumps([ISS,sub]).encode()).hexdigest()

class MatchRecordHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.badkey=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'pvpoke_archives'; self.root.mkdir()
        self.db=self.root/'match_records.sqlite3'
        authdb=CredentialStore(Path(tmp.name)/'auth.sqlite3')
        self.access=AppAccess(); self.login=BrowserLogin(remote.API_KEY,store=authdb)
        patches=[patch.dict(os.environ,{'PVP_MATCH_RECORD_ENABLED':'1','PVP_ARCHIVE_DIR':tmp.name}),
                 patch.object(remote,'AUTH0_ENABLED',True),patch.object(remote,'AUTH0_ISSUER',ISS),patch.object(remote,'JWT_AUDIENCE',AUD),patch.object(remote,'AUTH0_ALLOWED_SUB',SUB),patch.object(remote,'OAUTH_SCOPE','openid'),
                 patch.object(remote,'RATE_BUDGET',RateBudget()),patch.object(remote,'APP_ACCESS',self.access),patch.object(remote,'BROWSER_LOGIN',self.login),patch.object(remote,'APP_REQUEST_SLOTS',threading.BoundedSemaphore(4)),
                 patch.object(remote,'_JWKS_KEY_CACHE',{'fixture-kid':(SimpleNamespace(key=self.key.public_key()),time.monotonic()+120)}),patch.object(remote,'_JWKS_NEG_CACHE',{}),patch.object(remote,'_JWT_BAD_SIG_CACHE',{}),patch.object(remote,'_JWT_GOOD_SIG_CACHE',{})]
        for p in patches: p.start(); self.addCleanup(p.stop)
        self.server=BoundedHTTPServer(('127.0.0.1',0),remote.Handler,socket_timeout=2,request_timeout=3,max_workers=4)
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.02},daemon=True); self.thread.start()
        def stop(): self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=2)
        self.addCleanup(stop)
    def token(self, sub=SUB, key=None, **override):
        claims={'iss':ISS,'aud':AUD,'sub':sub,'exp':int(time.time())+120,'scope':'openid'};claims.update(override)
        return 'Bearer '+remote.jwt.encode(claims,key or self.key,algorithm='RS256',headers={'kid':'fixture-kid'})
    def req(self,path,body=None,token=None,ct='application/json',headers=None,method='POST'):
        conn=http.client.HTTPConnection(*self.server.server_address,timeout=4)
        # Browsers issue bodyless GET/OPTIONS. Sending the previous default '{}'
        # after the request headers could leave unread bytes when the HTTP/1.0
        # server closes, resetting a large response before the client reads it.
        if body is None and method=='POST':body=b'{}'
        h={'Content-Type':ct} if body is not None else {}; h.update(headers or {})
        if token: h['Authorization']=token
        try:
            conn.request(method,path,body=body,headers=h);res=conn.getresponse();return res.status,dict(res.getheaders()),res.read()
        finally: conn.close()
    def raw(self,path,body,extra):
        sock=socket.create_connection(self.server.server_address,timeout=4)
        try:
            prefix=f'POST {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nAuthorization: {self.token()}\r\nContent-Type: text/csv\r\n'.encode()
            sock.sendall(prefix+extra+b'\r\n'+body);sock.shutdown(socket.SHUT_WR)
            res=http.client.HTTPResponse(sock);res.begin();return res.status,res.read()
        finally:sock.close()
    def test_private_record_ui_fail_closed_and_flag(self):
        code,h,body=self.req('/app/match-record',method='GET')
        self.assertEqual(code,200);self.assertEqual(h['Cache-Control'],'no-store');self.assertEqual(int(h['Content-Length']),len(body))
        self.assertIn('sha256-',h['Content-Security-Policy']);self.assertIn(b'const OWNER_TRANSPORT = null;',body);self.assertIn(b'\"bulbasaur\"',body);self.assertNotIn(b'const OBSERVED_CATALOG = null;',body)
        self.assertIn('本人確認済みの接続がない'.encode(),body);self.assertNotIn(b'type="password"',body)
        self.assertNotIn(b'Bearer ',body);self.assertFalse(self.db.exists())
        self.assertIn(b'/app/match-record',self.req('/app/party',method='GET')[2])
        with patch.dict(os.environ,{'PVP_MATCH_RECORD_ENABLED':'0'}):
            self.assertEqual(self.req('/app/match-record',method='GET')[0],404)
            self.assertNotIn(b'/app/match-record',self.req('/app/party',method='GET')[2])
    def test_auth_rejected_no_storage(self):
        for tok in [None,'Bearer '+remote.API_KEY,self.token('B'),self.token(key=self.badkey),self.token(exp=int(time.time())-60),self.token(scope='wrong')]:
            self.assertEqual(self.req(BASE+'/export',token=tok)[0],401)
        cookie=self.login.issue().split(';',1)[0]
        self.assertEqual(self.req(BASE+'/import',export_csv([record('x')]),ct='text/csv',headers={'Cookie':cookie})[0],401)
        session='Bearer '+self.access.issue(remote.APP_ORIGIN)['url'].split('#access=',1)[1]
        self.assertEqual(self.req(BASE+'/export',token=session)[0],401)
        self.assertFalse(self.db.exists())
    def test_roundtrip_ownership_and_legacy_root(self):
        s=MatchRecordStore(self.db);s.save('instance',record('root-secret'));s.save(owner('B'),record('other-secret'))
        tok=self.token();data=export_csv([record('x'),record('y')]);
        a=self.req(BASE+'/import',data,tok,'text/csv');self.assertEqual((a[0],json.loads(a[2])),(200,{'inserted':2,'unchanged':0}))
        b=self.req(BASE+'/import',data,tok,'text/csv');self.assertEqual((b[0],json.loads(b[2])),(200,{'inserted':0,'unchanged':2}))
        code,h,body=self.req(BASE+'/export',token=tok);self.assertEqual(code,200);self.assertEqual(import_csv(body),import_csv(data))
        self.assertEqual(h['Cache-Control'],'no-store');self.assertEqual(h['X-Content-Type-Options'],'nosniff');self.assertTrue(h['Content-Disposition'].startswith('attachment;'));self.assertNotIn('Access-Control-Allow-Origin',h)
        self.assertEqual(self.req(BASE,json.dumps({'battle_id':'root-secret'}).encode(),tok)[0],404)
        self.assertEqual(self.req(BASE,json.dumps({'battle_id':'other-secret'}).encode(),tok)[0],404)
        self.assertEqual(self.req(BASE+'/export',b'{"start_day":"2026-12-24","end_day":"2026-12-25"}',tok)[2],body)
        self.assertEqual(import_csv(self.req(BASE+'/export',b'{"end_day":"2026-12-24"}',tok)[2]),[])
        self.assertTrue(s.get('instance','root-secret'));self.assertTrue(s.get(owner('B'),'other-secret'))
    def test_csrf_and_invalid_fields(self):
        tok=self.token();data=export_csv([record('x')]);
        self.assertEqual(self.req(BASE+'/import',data,tok,'text/csv',{'Origin':'https://evil.invalid'})[0],403)
        self.assertEqual(self.req(BASE+'/export',token=tok,method='GET')[0],405)
        self.assertNotIn('Access-Control-Allow-Origin',self.req(BASE+'/import',method='OPTIONS',headers={'Origin':'https://evil.invalid'})[1])
        for body in [b'{"owner":"instance"}',b'{"start_day":null,"start_day":null}',b'{"start_day":"2026-W01-1"}',b'{"start_day":NaN}']:
            self.assertEqual(self.req(BASE+'/export',body,tok)[0],400)
        self.assertEqual(self.req(BASE+'/import',data,tok)[0],415)
        self.assertEqual(self.req(BASE+'/import',data,tok,'text/csv',{'Content-Encoding':'gzip'})[0],400)
        self.assertFalse(self.db.exists())
    def test_framing_and_truncated_prefix(self):
        data=export_csv([record('prefix')]);
        self.assertEqual(self.raw(BASE+'/import',data,f'Content-Length: {len(data)+10}\r\n'.encode())[0],400)
        self.assertEqual(self.raw(BASE+'/import',b'',f'Content-Length: {MAX_BYTES+1}\r\n'.encode())[0],413)
        self.assertEqual(self.raw(BASE+'/import',data,f'Content-Length: {len(data)}\r\nContent-Length: {len(data)}\r\n'.encode())[0],400)
        self.assertFalse(self.db.exists())
    def test_conflict_and_disabled(self):
        s=MatchRecordStore(self.db);s.save(owner(SUB),record('x'));tok=self.token()
        self.assertEqual(self.req(BASE+'/import',export_csv([record('z'),record('x','loss')]),tok,'text/csv')[0],409)
        self.assertIsNone(s.get(owner(SUB),'z'));self.assertEqual(s.get(owner(SUB),'x')['outcome'],'win')
        with patch.dict(os.environ,{'PVP_MATCH_RECORD_ENABLED':'0'}):self.assertEqual(self.req(BASE+'/export',token=tok)[0],404)
    def test_explicit_save_and_get_same_origin(self):
        tok=self.token()
        observation=dict(record("manual"),own_lead="bulbasaur",own_roster=[{"species_id":"bulbasaur","cp":1499,"fast_move":"TACKLE","charged_move_1":"SEED_BOMB"}],opponent_roster=[None,{"cp":1500}])
        body=json.dumps({"record":observation}).encode()
        self.assertEqual(self.req(BASE,body,tok,headers={"Origin":remote.APP_ORIGIN})[0],201)
        self.assertEqual(self.req(BASE,body,tok)[0],200)
        data=self.req(BASE,b'{"battle_id":"manual"}',tok)
        self.assertEqual(data[0],200)
        row=json.loads(data[2])["record"]
        self.assertEqual(row["battle_id"],"manual")
        self.assertEqual(row["own_lead"],"bulbasaur");self.assertIsNone(row["opponent_lead"])
        self.assertEqual(row["own_roster"][0]["cp"],1499);self.assertIsNone(row["own_roster"][0]["charged_move_2"])
        self.assertIsNone(row["opponent_roster"][0]);self.assertIsNone(row["opponent_roster"][1]["species_id"])
        self.assertEqual(import_csv(self.req(BASE+'/export',token=tok)[2]),[row])
        self.assertEqual(self.req(BASE,b'{"battle_id":"manual","owner":"instance"}',tok)[0],400)
    def test_persistence_unavailable_and_unknown_paths(self):
        tok=self.token()
        for url in (BASE+"/unknown",BASE+"?owner=instance",BASE+"/import?owner=instance"):
            self.assertEqual(self.req(url,token=tok)[0],404)
        with patch.dict(os.environ,{"PVP_ARCHIVE_DIR":str(self.root/"absent"),"RAILWAY_VOLUME_MOUNT_PATH":""}):
            self.assertEqual(self.req(BASE+"/import",export_csv([record("x")]),tok,"text/csv")[0],503)
        with patch.object(remote,"AUTH0_ALLOWED_SUB",""):
            self.assertEqual(self.req(BASE+"/export",token=tok)[0],401)
        self.assertFalse(self.db.exists())
    def test_duplicate_auth_origin_and_transfer_rejected(self):
        data=export_csv([record("prefix")]); length=f"Content-Length: {len(data)}\r\n".encode()
        self.assertEqual(self.raw(BASE+"/import",data,length+f"Authorization: {self.token()}\r\n".encode())[0],401)
        self.assertEqual(self.raw(BASE+"/import",data,length+f"Origin: {remote.APP_ORIGIN}\r\nOrigin: {remote.APP_ORIGIN}\r\n".encode())[0],403)
        self.assertEqual(self.raw(BASE+"/import",data,length+b"Transfer-Encoding: chunked\r\n")[0],400)
        self.assertFalse(self.db.exists())
    def test_report_jst_and_owner_boundary(self):
        import csv, io
        s=MatchRecordStore(self.db)
        s.save(owner(SUB),dict(record('a'),played_at='2026-12-23T15:00:00Z'))
        s.save(owner(SUB),dict(record('b','loss'),played_at='2026-12-24T15:00:00Z'))
        s.save(owner(SUB),dict(record('c','draw'),played_at='2026-12-24'))
        s.save(owner(SUB),dict(record('d'),played_at=None))
        s.save('instance',record('root-secret'));s.save(owner('B'),record('other-secret'))
        before=self.db.read_bytes();tok=self.token()
        args=b'{"start_day":"2026-12-24","end_day":"2026-12-25"}'
        self.assertEqual(self.req(BASE+'/report-csv')[0],401)
        self.assertEqual(self.req(BASE+'/report-print',token='Bearer '+remote.API_KEY)[0],401)
        self.assertEqual(self.req(BASE+'/report-csv',b'{"owner":"instance"}',tok)[0],400)
        code,h,body=self.req(BASE+'/report-csv',args,tok);self.assertEqual(code,200)
        c=next(csv.DictReader(io.StringIO(body.decode())))
        self.assertEqual((c['dated_records'],c['wins'],c['draws'],c['win_rate_percent']),('2','1','1','50.0'))
        self.assertEqual(c['undated_owner_count'],'不明');self.assertEqual(h['Cache-Control'],'no-store')
        code,h,body=self.req(BASE+'/report-print',args,tok);self.assertEqual(code,200)
        self.assertIn('勝率 50.0%'.encode(),body);self.assertNotIn(b'root-secret',body);self.assertNotIn(b'other-secret',body)
        self.assertTrue(h['Content-Disposition'].startswith('attachment;'));self.assertIn('default-src',h['Content-Security-Policy'])
        self.assertEqual(self.db.read_bytes(),before)
    def test_csv_preview_no_write_and_conflict_atomic(self):
        tok=self.token();path=BASE+'/import-preview';data=export_csv([record('new')])
        self.assertEqual(self.req(path,data,ct='text/csv')[0],401)
        self.assertEqual(self.req(path,data,tok)[0],415)
        code,h,body=self.req(path,data,tok,'text/csv')
        self.assertEqual(code,200);self.assertEqual(json.loads(body)['would_insert'],1);self.assertFalse(self.db.exists())
        self.assertEqual(h['Cache-Control'],'no-store')
        s=MatchRecordStore(self.db);s.save(owner('B'),record('new','loss'));before=self.db.read_bytes()
        self.assertEqual(json.loads(self.req(path,data,tok,'text/csv')[2])['would_insert'],1)
        self.assertEqual(self.db.read_bytes(),before)
        s.save(owner(SUB),record('new','loss'));before=self.db.read_bytes()
        more=export_csv([record('other'),record('new')])
        result=json.loads(self.req(path,more,tok,'text/csv')[2])
        self.assertEqual((result['status'],result['conflicts'],result['would_insert'],result['writes']),('blocked',1,0,0))
        self.assertEqual(self.db.read_bytes(),before)
        self.assertEqual(self.req(BASE+'/import',more,tok,'text/csv')[0],409)
        self.assertIsNone(s.get(owner(SUB),'other'))
    def set_rows(self,sid=None,status='complete',positions=range(1,6)):
        sid=sid or 'gbl-set-'+'a'*32
        return [dict(record(f'{sid}:{i}','unknown' if i==2 else 'win'),
                     set_id=sid,set_position=i,set_status=status) for i in positions]
    def test_five_game_exact_repeat_and_isolation(self):
        tok=self.token();rows=self.set_rows();sid=rows[0]['set_id']
        for r in rows:r.update(league='スーパーリーグ',season='2026-12 fixture')
        rows[0]['rating']=0;rows[2]['rating']=2040;rows[0]['own_roster']=[{'species_id':'bulbasaur','cp':1499,'fast_move':'TACKLE','charged_move_1':'SEED_BOMB'}];rows[2]['opponent_roster']=[None,{'cp':1500}]
        body=json.dumps({'set_records':rows}).encode()
        self.assertEqual(self.req(BASE,body)[0],401);self.assertFalse(self.db.exists())
        self.assertEqual(json.loads(self.req(BASE,body,tok)[2]),{'inserted':5,'unchanged':0})
        before=self.db.read_bytes();self.assertEqual(json.loads(self.req(BASE,body,tok)[2]),{'inserted':0,'unchanged':5})
        self.assertEqual(self.db.read_bytes(),before)
        rows2=import_csv(self.req(BASE+'/export',token=tok)[2])
        self.assertEqual(len(rows2),5);self.assertEqual([r['set_position'] for r in rows2],list(range(1,6)))
        self.assertEqual(rows2[1]['outcome'],'unknown')
        self.assertEqual([r['rating'] for r in rows2],[0,None,2040,None,None]);self.assertIsNone(rows2[0]['own_lead']);self.assertEqual(rows2[0]['own_roster'][0]['fast_move'],'TACKLE');self.assertIsNone(rows2[1]['own_roster']);self.assertEqual(rows2[2]['opponent_roster'][1]['cp'],1500)
        self.assertTrue(all(r['league']=='スーパーリーグ' and r['season']=='2026-12 fixture' for r in rows2))
        other=MatchRecordStore(self.db);self.assertIsNone(other.get(owner('B'),sid+':1'))
    def test_five_game_invalid_and_incomplete_conflict(self):
        tok=self.token();rows=self.set_rows()
        invalid=[rows[:4],rows+[rows[0]],rows[:4]+[dict(rows[4],battle_id='external')],
                 rows[:4]+[dict(rows[4],set_status='incomplete')], rows[:4]+[dict(rows[4],outcome=None)],
                 self.set_rows(status=None), self.set_rows(positions=[1,1]),
                 rows[:4]+[dict(rows[4],rating=100000)], rows[:4]+[dict(rows[4],rating=True)]]
        for bad in invalid:
            self.assertEqual(self.req(BASE,json.dumps({'set_records':bad}).encode(),tok)[0],400)
        self.assertFalse(self.db.exists())
        partial=self.set_rows(status='incomplete',positions=(1,3))
        self.assertEqual(json.loads(self.req(BASE,json.dumps({'set_records':partial}).encode(),tok)[2]),{'inserted':2,'unchanged':0})
        before=self.db.read_bytes()
        for changed in (rows,self.set_rows(status='incomplete',positions=(1,3,5))):
            self.assertEqual(self.req(BASE,json.dumps({'set_records':changed}).encode(),tok)[0],409)
        self.assertEqual(self.db.read_bytes(),before)
    def test_five_game_legacy_alias_guard(self):
        tok=self.token();s=MatchRecordStore(self.db);rows=self.set_rows()
        s.save(owner('B'),dict(rows[0],battle_id='other-alias'))
        self.assertEqual(self.req(BASE,json.dumps({'set_records':rows}).encode(),tok)[0],200)
        second=self.set_rows(sid='gbl-set-'+'b'*32)
        s.save(owner(SUB),dict(second[0],battle_id='same-owner-alias'));before=self.db.read_bytes()
        self.assertEqual(self.req(BASE,json.dumps({'set_records':second}).encode(),tok)[0],409)
        self.assertEqual(self.db.read_bytes(),before);self.assertIsNone(s.get(owner(SUB),second[2]['battle_id']))
if __name__=="__main__":unittest.main()
