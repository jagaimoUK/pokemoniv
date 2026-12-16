import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from pvpoke_tournament_ai import AnalysisService, Policy, Rate, server_actor
from pvpoke_tournament_budget import Denied, Ledger
from pvpoke_tournament_document_vertex import OPERATION, REPLY, SCHEMA
from pvpoke_tournament_gateway import Gateway
from pvpoke_tournament_gemini_sdk import GeminiSession

MODEL="gemini-4-hydrogen"
RATE=Rate(1_500_000,7_500_000,1_048_576,3000,("medium",))
CAT={"ready":True,"species":{
    "altaria":{"fastMoves":["DRAGON_BREATH"],"chargedMoves":["SKY_ATTACK"]},
    "ninetales_alolan":{"fastMoves":["POWDER_SNOW"],"chargedMoves":["WEATHER_BALL_ICE"]},
}}

def request():
    return {"operation":OPERATION,"request_id":"a"*32,"consent":True,"candidates":{
        "schema":SCHEMA,"opponents":[
            {"opponent":1,"slots":[["altaria","DRAGON_BREATH","SKY_ATTACK",None],None,None,None,None,None]},
            {"opponent":2,"slots":[None,["ninetales_alolan","POWDER_SNOW","WEATHER_BALL_ICE",None],None,None,None,None]},
        ]}}

def answer(indices):
    return {"usage":{"input_tokens":300,"visible_output_tokens":100,"thinking_tokens":100},
            "review":{"review_slots":indices}}

class DocumentVertexTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ledger=Ledger(Path(temp.name)/"budget.sqlite")
        self.actor=server_actor(private_root_key=True)
        self.now=1_800_000_000
        self.model=Mock()
        self.model.review_document.return_value=answer([8])
        self.policy=Policy(True,0,{MODEL:RATE},(1_600_000,)*4,lifetime_cap=1_600_000,no_time_limit=True)
        self.service=AnalysisService(ledger=self.ledger,policy=lambda:self.policy,wall=lambda:self.now,
                                     vendor_factory=lambda:self.model)
        self.gateway=Gateway(prefs=SimpleNamespace(read=lambda actor:(MODEL,"medium")),
                             snapshots=None,service=self.service,catalog=lambda:CAT,ordinary_review=True)

    def charges(self):
        with self.ledger._write() as db:
            return db.execute("SELECT charge,settled FROM tournament_ai_call ORDER BY started").fetchall()

    def test_first_call_review_flags_only_and_settles(self):
        value=self.gateway.request(self.actor,request())
        self.assertEqual(value,{"schema":REPLY,"status":"complete","reason":None,
                                "flags":[{"opponent":2,"slot":2}],"manual_available":True})
        self.assertEqual(self.model.review_document.call_args.kwargs["payload"],request()["candidates"])
        self.assertEqual(self.charges(),[(1950,1)])
        with self.assertRaisesRegex(Denied,"duplicate_request"):
            self.gateway.request(self.actor,request())
        self.model.review_document.assert_called_once()

    def test_no_owner_consent_names_unknown_moves_or_original_files(self):
        cases=[]
        cases.append((None,request(),"admin_required"))
        a=request(); a["consent"]=False; cases.append((self.actor,a,"invalid_input"))
        a=request(); a["candidates"]["opponents"][0]["name"]="PRIVATE"; cases.append((self.actor,a,"invalid_input"))
        a=request(); a["pdf_base64"]="JVBERi0x"; cases.append((self.actor,a,"invalid_input"))
        a=request(); a["candidates"]["opponents"][0]["slots"][0][1]="UNKNOWN_PRIVATE"; cases.append((self.actor,a,"document_candidate_unverified"))
        a=request(); a["candidates"]["opponents"][0]["slots"][0][0]="nickname"; cases.append((self.actor,a,"document_candidate_unverified"))
        for actor,arg,error in cases:
            with self.subTest(error=error),self.assertRaisesRegex(Denied,error):
                self.gateway.request(actor,arg)
        self.assertEqual(self.charges(),[])
        self.model.review_document.assert_not_called()

    def test_shared_lifetime_denies_despite_new_month(self):
        owner=self.actor.owner
        self.ledger.start(owner,"b"*32,"a-different-tactical-analysis",self.now-10000000,owner_slots=1,global_slots=1,minute=(3,2))
        self.ledger.reserve(owner,"b"*32,0,self.now-10000000,10_000,self.policy.caps,lifetime_cap=1_600_000)
        self.ledger.close(owner,"b"*32)
        self.assertEqual(self.gateway.request(self.actor,request())["reason"],"budget_limit")
        self.assertEqual(self.charges(),[(10000,0)])
        self.model.review_document.assert_not_called()

    def test_attempt_retains_worst_case_on_usage_loss(self):
        self.model.review_document.return_value={"usage":None,"review":{"review_slots":[1]}}
        self.assertEqual(self.gateway.request(self.actor,request())["reason"],"usage_unavailable")
        self.assertEqual(self.charges(),[(RATE.reservation,0)])
        self.model.review_document.assert_called_once()

    def test_model_cannot_fill_unobserved_or_echo_arbitrary(self):
        self.model.review_document.return_value=answer([2])
        self.assertEqual(self.gateway.request(self.actor,request())["reason"],"document_review_unverified")
        self.assertEqual(self.charges(),[(1950,1)])

    def test_vertex_disabled_on_synthetic_grant(self):
        self.gateway.ordinary_review=False
        with self.assertRaisesRegex(Denied,"separate_review_grant_required"):
            self.gateway.request(self.actor,request())
        self.model.review_document.assert_not_called()

    def test_sdk_one_structured_text_part_no_tools_no_retries(self):
        models=Mock()
        meta=SimpleNamespace(prompt_token_count=15,candidates_token_count=3,thoughts_token_count=2,total_token_count=20)
        models.generate_content.return_value=SimpleNamespace(usage_metadata=meta,candidates=[
            SimpleNamespace(finish_reason="STOP",content=SimpleNamespace(role="model",parts=[
                SimpleNamespace(text='{"review_slots":[8]}')
            ]))
        ])
        types=SimpleNamespace(**{n:SimpleNamespace for n in ("Content","GenerateContentConfig",
             "AutomaticFunctionCallingConfig","ThinkingConfig","HttpOptions","HttpRetryOptions")})
        types.Part=SimpleNamespace(from_text=SimpleNamespace)
        session=GeminiSession(SimpleNamespace(models=models),types)
        payload=request()["candidates"]
        kwargs=dict(model=MODEL,thinking="medium",output_tokens=3000,timeout_seconds=20,payload=payload)
        self.assertEqual(session.review_document(**kwargs)["review"],{"review_slots":[8]})
        actual=models.generate_content.call_args.kwargs
        self.assertEqual(len(actual["contents"]),1)
        self.assertEqual(len(actual["contents"][0].parts),1)
        self.assertEqual(json.loads(actual["contents"][0].parts[0].text),payload)
        config=actual["config"]
        self.assertEqual(config.response_mime_type,"application/json")
        self.assertEqual(config.response_schema["type"],"OBJECT")
        self.assertEqual(config.http_options.retry_options.attempts,1)
        self.assertTrue(config.automatic_function_calling.disable)
        self.assertFalse(hasattr(config,"tools"))
        with self.assertRaisesRegex(RuntimeError,"provider_invalid_parameters"):
            session.review_document(**kwargs)
        models.generate_content.assert_called_once()

import test_tournament_vertex_runtime as fixtures
import pvpoke_tournament_gateway as gateway
import pvpoke_mcp_remote as remote


class DocumentVertexHttpTests(fixtures.VertexRuntimeTests):
    def test_document_review_http_exact_auth_origin_consent_and_existing_cap(self):
        vendor=Mock()
        vendor.review_document.return_value=answer([8])
        self.vertex.side_effect=lambda **kwargs:vendor
        remote.backend._request.return_value=CAT
        cap=1_600_000
        policy={"prices":{MODEL:{"input_microusd_per_million":1_500_000,
            "output_microusd_per_million":7_500_000, "input_token_upper_bound":1_048_576,
            "output_tokens":3000, "thinking":["medium"]}},"caps":[cap]*4}
        grant={"mode":gateway.PAID_CAP_MODE,"project_id":"approved-project",
               "service_account":self.identity,"operator_approved_total_microusd":cap}
        for key in (gateway.VERTEX_GRANT,"PVP_TOURNAMENT_AI_SYNTHETIC_PAYLOAD"):
            os.environ.pop(key,None)
        with patch.dict(os.environ,{gateway.VERTEX_REVIEW_GRANT:json.dumps(grant),
                                    "PVP_TOURNAMENT_AI_VERIFIED_POLICY":json.dumps(policy)}):
            a=request()
            self.assertEqual(self._post(a,Authorization="",Cookie="pvp_session=anything")[0],401)
            self.assertEqual(self._post(a,Origin="https://not-the-app.invalid")[0],403)
            self.assertEqual(self._post(a)[1]["error"],"budget_unavailable")
            Ledger(Path(self.storage)/"tournament_ai_budget.sqlite3")
            self.assertEqual(self._post({**a,"consent":False})[0],400)
            self.assertEqual(self._post({**a,"source_filename":"private.pdf"})[0],400)
            self.vertex.assert_not_called()
            code, res=self._post(a)
            self.assertEqual((code,res["status"],res["flags"]),(200,"complete",[{"opponent":2,"slot":2}]))
            self.assertEqual(self._post({"operation":"stop"})[1]["status"],"stopped")
            self.assertEqual(self._post({**a,"request_id":"b"*32})[0],503)
        self.assertEqual(vendor.review_document.call_args.kwargs["payload"],a["candidates"])
        vendor.review_document.assert_called_once()
        self.developer.assert_not_called()


# Use base setup and HTTP helper without repeating the runtime suite.
for _name in vars(fixtures.VertexRuntimeTests):
    if _name.startswith("test_"):
        setattr(DocumentVertexHttpTests,_name,None)


if __name__=="__main__":
    unittest.main()
