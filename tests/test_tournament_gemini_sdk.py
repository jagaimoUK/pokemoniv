import json
from types import SimpleNamespace as Obj
import unittest
from pvpoke_tournament_gemini_sdk import GeminiSession, ProviderFailure, sdk_session

class Types:
    Content=GenerateContentConfig=AutomaticFunctionCallingConfig=ThinkingConfig=HttpOptions=HttpRetryOptions=FunctionDeclaration=Tool=ToolConfig=FunctionCallingConfig=Obj

    class Part:
        @staticmethod
        def from_text(**data):
            return Obj(**data)
        @staticmethod
        def from_function_response(**data):
            return Obj(function_response=Obj(**data))

def response(parts, finish='STOP', usage=True):
    return Obj(candidates=[Obj(content=Obj(parts=parts,role='model'),finish_reason=finish)],
               usage_metadata=Obj(prompt_token_count=10,candidates_token_count=4,thoughts_token_count=2,total_token_count=16) if usage else None)

class Vendor:
    def __init__(self, *expected):
        self.calls=[]
        self.expected=list(expected)
        self.models=Obj(generate_content=self.generate)
    def generate(self,**data):
        self.calls.append(data)
        return self.expected.pop(0)

ARGS=dict(model='gemini-4-hydrogen',thinking='medium',output_tokens=2048,timeout_seconds=1.5,
          report={"matches":[{"id":"M001"}]},history=(),allow_functions=False,case_ids=('R001',))
ANALYSIS={"observations":["M001"],"calculation_facts":[],"hypotheses":[]}
def proposed(signature=b'opaque', ident='function-id'):
    return Obj(function_call=Obj(name='compare_registered_trio',args={'case_id':'R001','reason':'lead_pressure'},id=ident),thought_signature=signature)

class AdapterTests(unittest.TestCase):
    def test_disabled_before_sdk_import(self):
        with self.assertRaisesRegex(ProviderFailure,'provider_disabled'):
            sdk_session()
    def test_one_round_uses_no_sdk_automation_or_retries(self):
        v=Vendor(response([Obj(text=json.dumps(ANALYSIS))]))
        out=GeminiSession(v,Types).generate(**ARGS)
        self.assertEqual(out['analysis'],ANALYSIS)
        self.assertEqual(out['usage'],dict(input_tokens=10,visible_output_tokens=4,thinking_tokens=2))
        self.assertEqual(len(v.calls),1)
        c=v.calls[0]['config']
        self.assertEqual(c.thinking_config.thinking_level,'MEDIUM')
        self.assertEqual(c.max_output_tokens,2048)
        self.assertTrue(c.automatic_function_calling.disable)
        self.assertIs(c.automatic_continuation,False)
        self.assertEqual(c.http_options.retry_options.attempts,1)
        self.assertEqual(c.http_options.timeout,1500)
        self.assertFalse(hasattr(c,'tools'))
    def test_preserve_signature_and_stop_final_functions(self):
        first=response([proposed()])
        v=Vendor(first,response([Obj(text=json.dumps(ANALYSIS))]))
        session=GeminiSession(v,Types)
        calls=session.generate(**dict(ARGS,allow_functions=True))
        self.assertEqual(calls['calls'],[dict(name='compare_registered_trio',case_id='R001',reason='lead_pressure')])
        h=(dict(case_id='R001',reason='lead_pressure',result={"outcome":"uncomputed"}),)
        self.assertEqual(session.generate(**dict(ARGS,history=h,case_ids=()))['analysis'],ANALYSIS)
        contents=v.calls[-1]['contents']
        self.assertIs(contents[1],first.candidates[0].content)
        self.assertEqual(contents[1].parts[0].thought_signature,b'opaque')
        self.assertEqual(contents[2].parts[0].function_response.id,'function-id')
        self.assertEqual(v.calls[-1]['config'].tool_config.function_calling_config.mode,'NONE')
        self.assertFalse(hasattr(v.calls[-1]['config'],'response_mime_type'))
    def test_stale_result_no_second_request(self):
        v=Vendor(response([proposed()]))
        session=GeminiSession(v,Types)
        session.generate(**dict(ARGS,allow_functions=True))
        with self.assertRaises(ProviderFailure):
            session.generate(**dict(ARGS,history=(dict(case_id='R001',reason='shield_draw',result={}),)))
        self.assertEqual(len(v.calls),1)
    def test_unsupported_levels_and_model_fail_before_request(self):
        for kw in (dict(thinking='xhigh'),dict(model='gemini-4-carbon'),dict(output_tokens=999999)):
            v=Vendor()
            with self.assertRaises(ProviderFailure):
                GeminiSession(v,Types).generate(**dict(ARGS,**kw))
            self.assertEqual(v.calls,[])
    def test_continuation_missing_signature_and_bad_json_fail_closed(self):
        for res in (response([Obj(text='')],finish='CONTINUATION'),
                    response([proposed(signature=None)]),
                    response([Obj(text='{"a":1,"a":2}')]),
                    response([proposed(),proposed()])):
            v=Vendor(res)
            got=GeminiSession(v,Types).generate(**dict(ARGS,allow_functions=True))
            self.assertEqual(got['calls'],[])
            self.assertIsNone(got['analysis'])
            self.assertEqual(len(v.calls),1)
    def test_missing_usage_remains_unknown(self):
        v=Vendor(response([Obj(text=json.dumps(ANALYSIS))],usage=False))
        self.assertIsNone(GeminiSession(v,Types).generate(**ARGS)['usage'])

if __name__=='__main__':
    unittest.main()
