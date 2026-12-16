"""Vertex runtime admission through the actual application HTTP handler; no Google I/O."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import MagicMock, patch

import pvpoke_tournament_gateway as g
from test_tournament_gateway import TournamentGatewayTests as ExistingGateway


class VertexRuntimeTests(ExistingGateway):
    # Use the inherited real HTTP harness, but exercise uncached live_gateway.
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ,{},clear=True))
        self.storage=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(g,"release_sdk_available",return_value=True))
        self.vertex=self.enterContext(patch.object(g,"metadata_vertex_session",side_effect=lambda **kw:self.fixture.factory_vendor()))
        self.developer=self.enterContext(patch.object(g,"sdk_session",side_effect=AssertionError("no Developer fallback")))
        backend=MagicMock()
        backend._request.return_value={"ready":True,"species":dict.fromkeys(self.fixture.report["rosters"]["own"],{})}
        self.enterContext(patch.multiple(__import__("pvpoke_mcp_remote"),_TOURNAMENT_GATEWAY=None,backend=backend))
        now=int(time.time())
        self.synthetic={"report":self.fixture.observation_packet(),"action":"commentary","fixed_case":None}
        self.identity="vertex-runtime@approved-project.iam.gserviceaccount.com"
        self.grant=dict(service_account=self.identity,mode="vertex-synthetic-hydrogen-v1",project_id="approved-project",
                        confirmed_until=now+180,payload_sha256=self.fixture_hash(self.synthetic))
        self.env=dict(PVP_TOURNAMENT_AI_ENABLED="1",PVP_TOURNAMENT_AI_PROVIDER_ENABLED="1",
                      PVP_TOURNAMENT_AI_PROVIDER="vertex",PVP_TOURNAMENT_AI_VERTEX_PROJECT="approved-project",
                      PVP_TOURNAMENT_AI_VERTEX_IDENTITY=self.identity,
                      PVP_TOURNAMENT_AI_VERTEX_SMOKE=json.dumps(self.grant),
                      PVP_TOURNAMENT_AI_SYNTHETIC_PAYLOAD=json.dumps(self.synthetic),
                      PVP_TOURNAMENT_AI_STORAGE_DIR=self.storage,
                      # Test-only integer rates: no changes to production minimums.
                      PVP_TOURNAMENT_AI_VERIFIED_POLICY=json.dumps({"confirmed_until":now+180,
                          "prices":{"gemini-4-hydrogen":{"input_microusd_per_million":10_000,
                              "output_microusd_per_million":20_000,"input_token_upper_bound":1_048_576,
                              "output_tokens":300,"thinking":["medium","high"]}},
                          "caps":[30_000,30_000,90_000,90_000]}))
        os.environ.update(self.env)
        self.body=dict(operation="run-synthetic",request_id="1"*32,consent=True)

    def fixture_hash(self, packet):
        return hashlib.sha256(json.dumps(packet,sort_keys=True,separators=(",",":")).encode()).hexdigest()

    def test_vertex_default_off_and_no_request_spoofing(self):
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_ENABLED":"0"}):
            self.assertEqual(self._post(self.body)[0],503)
        self.assertEqual(self._post(self.body,Authorization="",Cookie="pvp_session=anything")[0],401)
        self.assertEqual(self._post(self.body,Origin="https://elsewhere.invalid")[0],403)
        self.assertEqual(self._post({**self.body,"project":"other-project"})[0],400)
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_VERTEX_PROJECT":"other-project"}):
            self.assertEqual(self._post(self.body)[1]["error"],"vertex_smoke_not_configured")
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_VERTEX_IDENTITY":"default"}):
            self.assertEqual(self._post(self.body)[1]["error"],"vertex_smoke_not_configured")
        with patch.dict(os.environ,{"PVP_TOURNAMENT_GEMINI_KEY":"legacy-key"}):
            self.assertEqual(self._post(self.body)[1]["error"],"conflicting_provider_configuration")
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_PROVIDER":"developer"}):
            self.assertEqual(self._post(self.body)[1]["error"],"invalid_provider_configuration")
        self.vertex.assert_not_called()
        self.developer.assert_not_called()

    def test_vertex_actual_http_uses_only_trusted_project_and_one_durable_attempt(self):
        self.assertTrue(g.synthetic_menu_available(os.environ))
        self.assertEqual(self._post({"operation":"get-settings"})[1]["choices"],{"gemini-4-hydrogen":["medium"]})
        self.vertex.assert_not_called()
        code,result=self._post(self.body)
        self.assertEqual((code,result["status"]),(200,"complete"),result)
        self.vertex.assert_called_once_with(trusted_enable=True,project="approved-project",service_account=self.identity)
        self.assertEqual(len(self.fixture.queries),1)
        self.assertEqual(self.fixture.queries[0]["thinking"],"medium")
        self.assertFalse(self.fixture.queries[0]["allow_functions"])
        self.assertEqual(self._post({**self.body,"request_id":"2"*32})[1]["error"],"synthetic_smoke_consumed")
        self.developer.assert_not_called()

    def test_vertex_budget_and_durable_emergency_stop_make_no_transport(self):
        env=json.loads(self.env["PVP_TOURNAMENT_AI_VERIFIED_POLICY"])
        env["caps"]=[100,100,100,100]
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_VERIFIED_POLICY":json.dumps(env)}):
            code,result=self._post(self.body)
            self.assertEqual((code,result["status"],result["reason"]),(200,"partial","budget_limit"),result)
        self.assertEqual(self._post({"operation":"stop"})[1]["status"],"stopped")
        self.assertEqual(self._post({**self.body,"request_id":"2"*32})[1]["error"],"disabled")
        self.vertex.assert_not_called()

    def test_vertex_transport_error_never_retries_or_falls_back(self):
        self.fixture.vendor_should_timeout=True
        code,result=self._post(self.body)
        self.assertEqual((code,result["reason"]),(200,"vendor_unavailable"),result)
        self.assertEqual(len(self.fixture.queries),1)
        self.assertEqual(self._post({**self.body,"request_id":"2"*32})[1]["error"],"synthetic_smoke_consumed")
        self.vertex.assert_called_once()
        self.developer.assert_not_called()


# The superclass is a test harness; do not duplicate its cases here.
for _name in vars(ExistingGateway):
    if _name.startswith("test_"):
        setattr(VertexRuntimeTests,_name,None)
del ExistingGateway
