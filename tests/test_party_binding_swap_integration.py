"""Cross-feature integration of physical-identity evidence and incoming-first comparison."""
import copy
import http.client
import json
import os
import subprocess
import sys
import unittest
from urllib.parse import urlsplit
from pathlib import Path

class BindingSwapIntegrationTests(unittest.TestCase):
    def test_compare_is_read_only_then_save_without_binding_never_reassigns(self):
        fixture = subprocess.Popen([sys.executable,'tests/party_strategy_fixture_server.py'],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,
            env={**os.environ,'PARTY_TEST_INSTANCE_BINDING':'1'})
        self.addCleanup(fixture.stdout.close)
        self.addCleanup(fixture.wait,10)
        self.addCleanup(fixture.terminate)
        cfg=json.loads(fixture.stdout.readline())
        url=urlsplit(cfg['url'])
        def post(path,data):
            con=http.client.HTTPConnection(url.hostname,url.port,timeout=45)
            try:
                con.request('POST','/app-api/party/'+path,json.dumps(data),
                    {'Content-Type':'application/json','Authorization':'Bearer '+cfg['key']})
                res=con.getresponse()
                raw=res.read()
                return res.status,json.loads(raw) if raw.startswith(b'{') else raw
            finally:con.close()
        def ok(path,data):
            code,out=post(path,data)
            self.assertEqual(code,200,out)
            return out
        rows=json.loads(Path('tests/fixtures/strategy_rows.json').read_text())
        members=[{k:v for k,v in row.items() if k not in ('cp','level')} for row in rows]
        azu=next(i for i,m in enumerate(members) if m['species']=='azumarill')
        lookup={'species':'azumarill','atk':0,'def':15,'hp':15}
        ledger=ok('owned-candidates',{'identity_lookup':lookup})
        self.assertEqual(len(ledger['items']),4)
        a,b=[next(x for x in ledger['items'] if x['instance_id']==k) for k in ('copy-a','copy-b')]
        link={'instance_id':a['instance_id'],'revision':a['instance_revision'],'current_cp':a['current_cp']}
        old={'name':'Synthetic integration','members':members,
             'owned_bindings':{'ledger_revision':ledger['ledger_revision'],'slots':[link if i==azu else None for i in range(6)]}}
        saved=ok('save',old)
        query={'id':saved['id'],'include_owned_bindings':True}
        read=ok('get',query)
        self.assertEqual(read['owned_binding_status']['slots'][azu],{'status':'verified',**link})
        self.assertNotIn('instance_id',json.dumps(ok('get',{'id':saved['id']})))
        gm=json.loads(Path('tests/fixtures/strategy_gamemaster.json').read_text())
        p=next(x for x in gm['pokemon'] if x['speciesId']=='primeape')
        incoming={'species':'primeape','fast':p['fastMoves'][0],'charged1':p['chargedMoves'][0],'charged2':p['chargedMoves'][1],
                  'atk':0,'def':15,'hp':15,'instance_id':b['instance_id']}
        # Request a swap that is legal but not a verified physical identity.
        rank=ok('compare-swap',{'members':members,'opponents':members,'slot':'all','replacement':incoming})
        self.assertNotIn('copy-a',json.dumps(rank));self.assertNotIn('copy-b',json.dumps(rank))
        self.assertEqual(ok('get',query),read)
        row=next(x for x in rank['rows'] if x['slot']==azu)
        self.assertIn('comparison',row)
        edited=copy.deepcopy(members)
        edited[azu]=rank['replacement']
        self.assertEqual(sum(a!=b for a,b in zip(members,edited)),1)
        self.assertNotIn('instance_id',json.dumps(edited))
        # Old physical identity is not legally reusable on a different form.
        stale={**old,'id':saved['id'],'revision':saved['revision'],'members':edited}
        self.assertNotEqual(post('save',stale)[0],200)
        self.assertEqual(ok('get',query),read)
        # Explicit user save of edited roster with no inferred identity:
        # prior evidence becomes unresolved, never silently unprotected.
        changed=ok('save',{'id':saved['id'],'revision':saved['revision'],
                           'name':old['name'],'members':edited})
        fresh=ok('get',query)
        self.assertEqual(fresh['revision'],changed['revision'])
        self.assertEqual(fresh['owned_binding_status']['slots'][azu],{'status':'unknown'})
        self.assertTrue(fresh['owned_binding_status']['protection_enabled'])
        self.assertEqual(fresh['owned_binding_status']['unresolved_count'],1)
        self.assertEqual(ok('owned-candidates',{'identity_lookup':lookup}),ledger)
        self.assertNotIn('instance_id',json.dumps(ok('get',{'id':saved['id']})))
