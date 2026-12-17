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

    def test_standing_review_retains_admin_consent_pricing_and_fixed_credit_ceiling(self):
        from pathlib import Path
        from pvpoke_tournament_budget import Ledger

        grant=dict(mode="vertex-admin-review-allocated-v2",project_id="approved-project",
                   service_account=self.identity,existing_credit_allocation_microusd=2_000_000,
                   existing_credit_expires_at=int(time.time())+90*24*3600,
                   exclusive_eligible_credit_allocation_verified=True)
        envkey=gateway.VERTEX_REVIEW_GRANT
        for unsafe in ({**grant,"existing_credit_allocation_microusd":True},
                       {k:v for k,v in grant.items() if k!="existing_credit_allocation_microusd"},
                       {**grant,"existing_credit_expires_at":1},
                       {**grant,"exclusive_eligible_credit_allocation_verified":False},
                       {**grant,"confirmed_until":int(time.time())+10}):
            with patch.dict(os.environ,{envkey:json.dumps(unsafe)}):
                self.assertEqual(self._post(self.body)[1]["error"],"vertex_review_not_configured")
        ledger=Ledger(Path(self.storage)/"tournament_ai_budget.sqlite3")
        with patch.dict(os.environ,{envkey:json.dumps(grant)}):
            self.assertTrue(gateway.vertex_review_menu_available(os.environ))
            self.assertEqual(self._post(self.body,Authorization="")[0],401)
            self.assertEqual(self._post({**self.body,"consent":False})[0],400)
            self.assertEqual(self._post({**self.body,"operation":"run"})[0],403)
            with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_VERIFIED_POLICY":
                         json.dumps({**self.policy,"confirmed_until":1})}):
                self.assertEqual(self._post(self.body)[1]["error"],"budget_unavailable")
            self.vertex.assert_not_called()
            # An unsettled charge from a prior month and different owner still
            # consumes the lifetime allocation. Monthly rollover is not renewal.
            old=int(time.time())-100*24*3600
            ledger.start("old-owner","old-request","old-fp",old,owner_slots=1,global_slots=1,minute=(3,2))
            ledger.reserve("old-owner","old-request",0,old,1_000_000,(4_000_000,4_000_000,10_000_000,10_000_000))
            ledger.close("old-owner","old-request")
            status,result=self._post(self.body)
            self.assertEqual((status,result["reason"]),(200,"budget_limit"),result)
            self.vertex.assert_not_called()
        # An independently attested, larger ceiling covers the entire reservation.
        with patch.dict(os.environ,{envkey:json.dumps({**grant,"existing_credit_allocation_microusd":4_000_000})}):
            status,result=self._post({**self.body,"request_id":"4"*32})
            # The active worker cannot accept a larger replacement grant.
            self.assertEqual((status,result["error"]),(503,"provider_configuration_changed"))
        self.vertex.assert_not_called()

    def test_standing_explicit_consent_still_reaches_only_mocked_vertex(self):
        from pathlib import Path
        from pvpoke_tournament_budget import Ledger
        grant=dict(mode="vertex-admin-review-allocated-v2",project_id="approved-project",
                   service_account=self.identity,existing_credit_allocation_microusd=5_000_000,
                   existing_credit_expires_at=int(time.time())+90*24*3600,
                   exclusive_eligible_credit_allocation_verified=True)
        with patch.dict(os.environ,{gateway.VERTEX_REVIEW_GRANT:json.dumps(grant)}):
            self.assertEqual(self._post(self.body)[1]["error"],"budget_unavailable")
            path=Path(self.storage)/"tournament_ai_budget.sqlite3"
            path.touch()
            self.assertEqual(self._post(self.body)[1]["error"],"budget_unavailable")
            Ledger(path)
            status,result=self._post(self.body)
            self.assertEqual((status,result["status"]),(200,"complete"),result)
            self.assertEqual(self._post({"operation":"stop"})[1]["status"],"stopped")
            self.assertEqual(self._post({**self.body,"request_id":"4"*32})[0],503)
        self.vertex.assert_called_once()
        self.developer.assert_not_called()

    def test_paid_cap_has_no_clock_expiry_but_requires_existing_ledger_and_consent(self):
        from pathlib import Path
        from pvpoke_tournament_budget import Ledger
        cap=1_600_000
        grant=dict(mode=gateway.PAID_CAP_MODE,project_id="approved-project",
                   service_account=self.identity,operator_approved_total_microusd=cap)
        policy={"prices":deepcopy(self.policy["prices"]),"caps":[cap]*4}
        policy["prices"]["gemini-4-hydrogen"]["output_tokens"]=3000
        envkey=gateway.VERTEX_REVIEW_GRANT
        pkey="PVP_TOURNAMENT_AI_VERIFIED_POLICY"
        for invalid in ({**grant,"operator_approved_total_microusd":cap+1},
                        {**grant,"operator_approved_total_microusd":True},
                        {**grant,"exclusive_eligible_credit_allocation_verified":True}):
            with patch.dict(os.environ,{envkey:json.dumps(invalid),pkey:json.dumps(policy)}):
                self.assertEqual(self._post(self.body)[1]["error"],"vertex_review_not_configured")
        with patch.dict(os.environ,{envkey:json.dumps(grant),pkey:json.dumps(policy)}):
            class NotStopped:
                def blocked(self): return False
            verified=gateway._parse_policy(os.environ,NotStopped())
            self.assertTrue(verified.no_time_limit)
            self.assertEqual(verified.validate(int(time.time())+365*24*3600).lifetime_cap,cap)
            with patch.dict(os.environ,{pkey:json.dumps({**policy,"caps":[cap+1]*4})}):
                self.assertEqual(self._post(self.body)[1]["error"],"budget_unavailable")
            self.assertEqual(self._post(self.body,Authorization="")[0],401)
            self.assertEqual(self._post(self.body)[1]["error"],"budget_unavailable")
            path=Path(self.storage)/"tournament_ai_budget.sqlite3"
            path.touch()
            self.assertEqual(self._post(self.body)[1]["error"],"budget_unavailable")
            Ledger(path)
            self.assertEqual(self._post({**self.body,"consent":False})[0],400)
            status,result=self._post(self.body)
            self.assertEqual((status,result["status"]),(200,"complete"),result)
            self.assertEqual(self._post({"operation":"stop"})[1]["status"],"stopped")
            self.assertEqual(self._post({**self.body,"request_id":"4"*32})[0],503)
        self.vertex.assert_called_once()
        self.developer.assert_not_called()

    def test_paid_cap_preserves_historical_pending_usage_across_months_and_owners(self):
        from pathlib import Path
        from pvpoke_tournament_budget import Ledger
        path=Path(self.storage)/"tournament_ai_budget.sqlite3"
        ledger=Ledger(path)
        old=int(time.time())-100*24*3600
        ledger.start("old-owner","old-request","old-fp",old,owner_slots=1,global_slots=1,minute=(3,2))
        ledger.reserve("old-owner","old-request",0,old,100_000,(4_000_000,4_000_000,4_000_000,4_000_000))
        ledger.close("old-owner","old-request")
        cap=1_600_000
        grant=dict(mode=gateway.PAID_CAP_MODE,project_id="approved-project",
                   service_account=self.identity,operator_approved_total_microusd=cap)
        policy={"prices":deepcopy(self.policy["prices"]),"caps":[cap]*4}
        policy["prices"]["gemini-4-hydrogen"]["output_tokens"]=3000
        with patch.dict(os.environ,{gateway.VERTEX_REVIEW_GRANT:json.dumps(grant),
                        "PVP_TOURNAMENT_AI_VERIFIED_POLICY":json.dumps(policy)}):
            status,result=self._post(self.body)
            self.assertEqual((status,result["reason"]),(200,"budget_limit"),result)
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
