"""Optional test: run with the pinned SDK. No real API calls or credentials."""
import json
import unittest

try:
    from google import genai
    from google.genai import types
    import httpx2
except ImportError:
    genai = None

from pvpoke_tournament_gemini_sdk import GeminiSession

@unittest.skipIf(genai is None,"optional SDK transport test")
class SDKTransportTests(unittest.TestCase):
    def test_signed_two_round_trip_no_network(self):
        sent=[]
        def intercept(req):
            self.assertEqual(req.url.host,"generativelanguage.googleapis.com")
            self.assertTrue(req.url.path.endswith("/models/gemini-4-hydrogen:generateContent"))
            data=json.loads(req.content);sent.append(data)
            thinking=data['generationConfig']['thinkingConfig']
            self.assertEqual(thinking.get('thinkingLevel',thinking.get('thinking_level')),'MEDIUM')
            self.assertEqual(data['generationConfig']['maxOutputTokens'],2048)
            if len(sent)==1:
                parts=[{"functionCall":{"name":"compare_registered_trio","args":{"case_id":"R001","reason":"lead_pressure"},"id":"f1"},
                        "thoughtSignature":"c2lnbmVk"}]
            elif len(sent)==2:
                self.assertEqual(data['contents'][1]['parts'][0]['thoughtSignature'],'c2lnbmVk')
                self.assertEqual(data['contents'][2]['parts'][0]['functionResponse']['id'],'f1')
                self.assertEqual(data['toolConfig']['functionCallingConfig']['mode'],'NONE')
                parts=[{"text":'{"observations":["M001"],"calculation_facts":[],"hypotheses":[]}'}]
            else:
                self.fail('unexpected provider call')
            return httpx2.Response(200,json={"candidates":[{"content":{"role":"model","parts":parts},"finishReason":"STOP"}],
               "usageMetadata":{"promptTokenCount":12,"candidatesTokenCount":7,"thoughtsTokenCount":3,"totalTokenCount":22}})
        transport=httpx2.MockTransport(intercept)
        with httpx2.Client(transport=transport,trust_env=False) as fake, genai.Client(api_key="fixture-not-a-key",vertexai=False,
                http_options=types.HttpOptions(httpx_client=fake,client_args={"trust_env":False},async_client_args={"trust_env":False},api_version="v1beta",retry_options=types.HttpRetryOptions(attempts=1))) as client:
            session=GeminiSession(client,types)
            args=dict(model="gemini-4-hydrogen",thinking="medium",output_tokens=2048,timeout_seconds=45.0,
                      report={"matches":[{"id":"M001"}]})
            first=session.generate(**args,history=(),allow_functions=True,case_ids=("R001",))
            self.assertEqual(first['calls'][0]['case_id'],"R001")
            final=session.generate(**args,history=({"case_id":"R001","reason":"lead_pressure","result":{"status":"uncomputed"}},),
                                   allow_functions=False,case_ids=())
            self.assertEqual(final["analysis"]["observations"],["M001"])
            self.assertEqual(final["usage"]["input_tokens"],12)
        self.assertEqual(len(sent),2)

    def test_vertex_pinned_sdk_project_route_and_adc_no_network(self):
        from unittest.mock import patch
        from google.oauth2.credentials import Credentials
        from pvpoke_tournament_vertex_sdk import vertex_session

        project="synthetic-vertex-ci"
        token="offline-synthetic-bearer"
        requests=[]
        def intercept(req):
            requests.append((req.url.host, req.url.path, req.headers.get("authorization"),
                             req.headers.get("x-goog-api-key"), json.loads(req.content)))
            return httpx2.Response(200,json={
                "candidates":[{"content":{"role":"model","parts":[{"text":
                    '{"observations":["M001"],"calculation_facts":[],"hypotheses":[]}'}]},
                    "finishReason":"STOP"}],
                "usageMetadata":{"promptTokenCount":12,"candidatesTokenCount":7,
                    "thoughtsTokenCount":3,"totalTokenCount":22}})
        real=genai.Client
        with httpx2.Client(transport=httpx2.MockTransport(intercept),trust_env=False) as fake:
            def with_mock(**kwargs):
                kwargs["http_options"].httpx_client=fake
                return real(**kwargs)
            with patch.object(genai,"Client",side_effect=with_mock):
                session=vertex_session(trusted_enable=True,project=project,
                    credentials=Credentials(token=token,quota_project_id=project))
                result=session.generate(model="gemini-4-hydrogen",thinking="medium",
                    output_tokens=2048,timeout_seconds=20.0,report={"matches":[{"id":"M001"}]},
                    history=(),allow_functions=False,case_ids=())
        self.assertEqual(result["analysis"]["observations"],["M001"])
        self.assertEqual(len(requests),1)
        host,path,bearer,key,data=requests[0]
        self.assertEqual(host,"aiplatform.googleapis.com")
        self.assertEqual(path,"/v1beta1/projects/"+project+
            "/locations/global/publishers/google/models/gemini-4-hydrogen:generateContent")
        self.assertEqual(bearer,"Bearer "+token)
        self.assertIsNone(key)
        config=data["generationConfig"]
        # The SDK's backend-specific mapping permits protobuf JSON field
        # spellings. Still require one explicit MEDIUM value, never a default.
        thinking=config["thinkingConfig"]
        levels=[thinking[k] for k in ("thinkingLevel","thinking_level") if k in thinking]
        self.assertEqual(levels,["MEDIUM"],f"thinking keys: {sorted(thinking)}")
        self.assertEqual(config["maxOutputTokens"],2048)
