"""Vertex ordinary admin review through the real local HTTP boundary; no provider I/O."""
from copy import deepcopy
import json
import os
import time
from unittest.mock import patch

import pvpoke_mcp_remote as remote
import pvpoke_tournament_gateway as gateway
import test_tournament_vertex_runtime as fixtures


class VertexAdminReviewTests(fixtures.VertexRuntimeTests):
    def setUp(self):
        super().setUp()
        for key in (gateway.VERTEX_GRANT,"PVP_TOURNAMENT_AI_SYNTHETIC_PAYLOAD"):
            os.environ.pop(key,None)
        self.approved=dict(mode="vertex-admin-review-v1",project_id="approved-project",service_account=self.identity,
                           confirmed_until=int(time.time())+180)
        os.environ[gateway.VERTEX_REVIEW_GRANT]=json.dumps(self.approved)
        self.policy=json.loads(os.environ["PVP_TOURNAMENT_AI_VERIFIED_POLICY"])
        self.policy["prices"]["gemini-4-hydrogen"].update(input_microusd_per_million=1_500_000,
                                                           output_microusd_per_million=7_500_000)
        self.policy["caps"]=[4_000_000,4_000_000,10_000_000,10_000_000]
        os.environ["PVP_TOURNAMENT_AI_VERIFIED_POLICY"]=json.dumps(self.policy)
        self.body=dict(operation=gateway.REVIEW_OP,request_id="3"*32,consent=True,action="commentary",
                       report=self.fixture.observation_packet(),fixed_case=None)

    def test_ordinary_requires_exact_admin_and_separate_explicit_grant(self):
        self.assertTrue(gateway.vertex_review_menu_available(os.environ))
        self.assertFalse(gateway.synthetic_menu_available(os.environ))
        with patch.dict(os.environ,{gateway.VERTEX_REVIEW_GRANT:""}):
            self.assertFalse(gateway.vertex_review_menu_available(os.environ))
            self.assertEqual(self._post(self.body)[0],503)
        with patch.dict(os.environ,{gateway.VERTEX_GRANT:json.dumps(self.grant)}):
            self.assertEqual(self._post(self.body)[1]["error"],"conflicting_provider_configuration")
        with patch.dict(os.environ,{gateway.VERTEX_REVIEW_GRANT:json.dumps(dict(self.approved,confirmed_until=1))}):
            self.assertEqual(self._post(self.body)[1]["error"],"vertex_review_not_configured")
        self.assertEqual(self._post(self.body,Authorization="",Cookie="pvp_session=anything")[0],401)
        self.assertEqual(self._post(self.body,Origin="https://invalid.example")[0],403)
        self.assertEqual(self._post({**self.body,"project":"spoofed-project"})[0],400)
        self.assertEqual(self._post({**self.body,"provider_key":"spoofed-key"})[0],400)
        self.assertEqual(self._post({**self.body,"consent":False})[0],400)
        self.assertEqual(self._post({**self.body,"operation":"run"})[0],403)
        self.assertEqual(self._post({"operation":"run-synthetic","request_id":"4"*32,"consent":True})[0],403)
        self.vertex.assert_not_called()
        self.developer.assert_not_called()

    def test_ordinary_uses_only_normalized_data_and_deduplicates(self):
        changed=deepcopy(self.body)
        changed["report"]["private_notes"]="not allowed"
        self.assertEqual(self._post(changed)[0],400)
        changed=deepcopy(self.body)
        changed["report"]["observations"]["sample"]["lead_known"]=0
        self.assertEqual(self._post(changed)[0],400)
        changed=deepcopy(self.body)
        changed["report"]["analysis"]["dynamic"]={"winner":"forged"}
        self.assertIn(self._post(changed)[0],(400,422))
        self.vertex.assert_not_called()
        code,result=self._post(self.body)
        self.assertEqual((code,result["status"]),(200,"complete"),result)
        self.vertex.assert_called_once_with(trusted_enable=True,project="approved-project",service_account=self.identity)
        self.assertEqual(len(self.fixture.queries),1)
        self.assertFalse(self.fixture.queries[0]["allow_functions"])
        self.assertEqual(self._post({**self.body,"request_id":"4"*32})[1]["error"],"duplicate_request")
        self.assertEqual(self._post({"operation":"stop"})[1]["status"],"stopped")
        self.assertEqual(self._post({**self.body,"request_id":"5"*32})[0],503)
        self.developer.assert_not_called()

    def test_explicit_budget_below_full_provider_bound_never_opens_transport(self):
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_VERIFIED_POLICY":
                       json.dumps({**self.policy,"caps":[100_000]*4})}):
            status,result=self._post(self.body)
        self.assertEqual((status,result["reason"]),(200,"budget_limit"),result)
        under=deepcopy(self.policy)
        under["prices"]["gemini-4-hydrogen"]["input_microusd_per_million"]=1_499_999
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_VERIFIED_POLICY":json.dumps(under)}):
            self.assertEqual(self._post({**self.body,"request_id":"5"*32})[1]["error"],"budget_unavailable")
        self.vertex.assert_not_called()

    def test_hypotheses_accepts_only_existing_approved_native_case(self):
        policy=self.fixture.case()
        fixed={"own_a":policy["candidates"][0]["members"],"own_b":policy["candidates"][1]["members"],
               "opponent":policy["cases"][0]["members"]}
        species=dict.fromkeys(self.fixture.report["rosters"]["own"],{"fastMoves":["MOVE"],"chargedMoves":["ONE","TWO"]})
        def backend(path,payload=None,**_):
            if path=="/api/catalog":
                return {"ready":True,"species":species}
            return self.fixture.compare(payload)
        remote.backend._token.return_value="test-backend-private-token"
        remote.backend._request.side_effect=backend
        final=self.fixture.analysis()
        final["calculation_facts"]=["C003"]
        self.fixture.proposals=[self.fixture.proposal(),dict(usage=self.fixture.usage(),calls=[],analysis=final)]
        req={**self.body,"action":"hypotheses","fixed_case":fixed}
        malformed=deepcopy(req)
        malformed["fixed_case"]["opponent"][0]["fast"]="unknown"
        self.assertEqual(self._post(malformed)[0],422)
        self.vertex.assert_not_called()
        status,result=self._post(req)
        self.assertEqual((status,result["status"]),(200,"complete"),result)
        self.assertEqual(len(self.fixture.compute),1)
        self.assertEqual(len(self.fixture.queries),2)
        self.assertTrue(self.fixture.queries[0]["allow_functions"])
        self.assertFalse(self.fixture.queries[1]["allow_functions"])
        self.assertNotIn("test-backend-private-token",str(result))
        self.assertNotIn("private",str(result))
        self.developer.assert_not_called()


for _name in vars(fixtures.VertexRuntimeTests):
    if _name.startswith("test_"):
        setattr(VertexAdminReviewTests,_name,None)
