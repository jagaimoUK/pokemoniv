"""The actual HTTP handler, with a local ledger and no Gemini network."""
from dataclasses import replace
import http.client
import hashlib
import time
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

with patch.dict(os.environ, {"PVP_API_KEY":"test-only-tournament-configuration-"+("z"*32)}):
    import pvpoke_mcp_remote as remote
from pvpoke_tournament_gateway import Gateway, PATH, Preferences
from pvpoke_tournament_snapshots import TournamentSnapshots
import test_tournament_ai as core


class TournamentGatewayTests(TestCase):
    def setUp(self):
        self.fixture = fixture = core.TournamentTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.origin = 'https://practice.example.invalid'
        self.key = 'test-only-tournament-root-' + ('x'*32)
        self.prefpath = Path(fixture.path).with_name("prefs.sqlite")
        prefs = Preferences(self.prefpath)
        service = fixture.service(policy=lambda: replace(fixture.policy, enabled=not prefs.blocked()))
        self.app = Gateway(prefs=prefs, snapshots=TournamentSnapshots(), service=service,
                           catalog=lambda: {"ready":True,"species":dict.fromkeys(fixture.report["rosters"]["own"],{"fastMoves":["MOVE"],"chargedMoves":["ONE","TWO"]})})
        self.enterContext(patch.multiple(remote, API_KEY=self.key, APP_ORIGIN=self.origin, _TOURNAMENT_GATEWAY=self.app))
        self.enterContext(patch.dict(os.environ, {"PVP_TOURNAMENT_AI_ENABLED":"1"}))
        self.enterContext(patch.object(remote.Handler,"rate_allowed",return_value=True))
        self.server = ThreadingHTTPServer(("127.0.0.1",0),remote.Handler)
        self.worker = Thread(target=self.server.serve_forever,daemon=True)
        self.worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.worker.join,2)
        self.addCleanup(self.server.shutdown)

    def approval(self,body):
        obj={k:body[k] for k in ("report","action","fixed_case") if k in body}
        digest=hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        return {"PVP_TOURNAMENT_AI_FREE_SMOKE":json.dumps(dict(mode="synthetic-hydrogen-v1",project_id="synthetic-project",
                  confirmed_until=int(time.time())+60,payload_sha256=digest))}
    def post(self, body, *, pin=None, **h):
        approved={} if pin is False else self.approval(pin if pin is not None else (body if isinstance(body,dict) else {}))
        with patch.dict(os.environ,approved):
            return self._post(body,**h)
    def _post(self, body, **h):
        headers={"Content-Type":"application/json","Origin":self.origin,"Authorization":"Bearer "+self.key}
        headers.update(h)
        with_client=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=4)
        try:
            with_client.request("POST",PATH,body if isinstance(body,str) else json.dumps(body),headers)
            r=with_client.getresponse()
            raw=r.read()
            return r.status,json.loads(raw) if raw else None
        finally:
            with_client.close()

    def test_default_off_and_no_cookies_or_cross_origin_escalation(self):
        body={"operation":"get-settings"}
        self.assertEqual(self.post(body,Authorization="",Cookie="pvp_session=arbitrary")[0],401)
        self.assertEqual(self.post(body,Authorization="Bearer app-access")[0],401)
        self.assertEqual(self.post(body,Origin="https://outside.example")[0],403)
        self.assertEqual(self.post(body,**{"Content-Type":"text/plain"})[0],415)
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_ENABLED":"0"}):
            self.assertEqual(self.post(body),(503,{"error":"disabled","manual_available":True}))
        self.assertEqual(self.fixture.factory,0)

    def test_store_before_use_and_deny_after_stop(self):
        settings={"operation":"get-settings"}
        self.assertEqual(self.post(settings)[1]["thinking"],"medium")
        bad={"operation":"save-settings","model":"gemini-4-hydrogen","thinking":"xhigh"}
        self.assertEqual(self.post(bad)[0],422)
        self.assertEqual(self.post({**bad,"thinking":"high"})[0],200)
        self.app.prefs=Preferences(self.prefpath)
        self.assertEqual(self.post(settings)[1]["thinking"],"high")
        self.assertEqual(self.fixture.factory,0)
        req={"operation":"run","report":self.fixture.observation_packet(),"action":"commentary",
             "request_id":"1"*32,"consent":False,"fixed_case":None}
        self.assertEqual(self.post(req)[0],400)
        code,out=self.post({**req,"consent":True})
        self.assertEqual(code,200,out)
        self.assertEqual(out["analysis"]["observations"],["M001"])
        self.assertEqual(self.fixture.factory,1)
        self.assertEqual(self.post({"operation":"stop"})[1]["status"],"stopped")
        self.assertTrue(Preferences(self.prefpath).blocked())
        self.assertEqual(self.post({**req,"consent":True,"request_id":"2"*32})[0],503)
        self.assertEqual(self.fixture.factory,1)

    def test_hypothesis_executes_only_confirmed_comparison(self):
        policy=self.fixture.case()
        fixed={"own_a":policy["candidates"][0]["members"],"own_b":policy["candidates"][1]["members"],
               "opponent":policy["cases"][0]["members"]}
        fixed["own_a"][0]["level_override"]=None
        answer=self.fixture.analysis()
        answer["calculation_facts"]=["C003"]
        self.fixture.proposals=[self.fixture.proposal(),
                                {"usage":self.fixture.usage(),"calls":[],"analysis":answer}]
        req={"operation":"run","action":"hypotheses","request_id":"b"*32,"consent":True,
             "report":self.fixture.observation_packet(),"fixed_case":fixed}
        code,out=self.post(req)
        self.assertEqual(code,200,out)
        self.assertEqual(out["status"],"complete",out)
        self.assertEqual(out["calculations"][0]["result"]["rows"][0]["outcome"],"self_ko_win")
        self.assertEqual(len(self.fixture.compute),1)
        self.assertEqual(len(self.fixture.queries),2)
        self.assertNotIn("private",str(out))

    def test_reject_ambiguous_or_nonfinite_json_without_calls(self):
        self.assertEqual(self.post('{"operation":"stop","operation":"get-settings"}')[0],400)
        self.assertEqual(self.post('{"operation":"stop","value":NaN}')[0],400)
        self.assertEqual(self.post('{"operation":"get-settings","actor":"admin"}')[0],400)
        self.assertEqual(self.fixture.factory,0)


    def test_release_boundary_http_denies_old_flags_and_changed_report(self):
        self.assertEqual(self.post({"operation":"get-settings"},pin=False)[1]["error"],"free_smoke_not_configured")
        good={"operation":"run","report":self.fixture.observation_packet(),"action":"commentary",
              "request_id":"a"*32,"consent":True,"fixed_case":None}
        self.assertEqual(self.post(dict(good,report={"private":"out of scope"}),pin=good)[0],403)
        self.assertEqual(self.fixture.factory,0)
        self.assertEqual(self.post(good,pin=good)[0],200)
        self.assertEqual(self.fixture.factory,1)
