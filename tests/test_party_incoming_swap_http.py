"""Incoming-first comparison through the existing authenticated browser endpoint."""
import copy
import http.client
import json
import subprocess
import sys
import unittest
from urllib.parse import urlsplit
from pathlib import Path


class IncomingSwapHTTPTests(unittest.TestCase):
    def test_all_slots_matches_manual_and_respects_locks(self):
        fixture = subprocess.Popen([sys.executable, 'tests/party_strategy_fixture_server.py'],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(fixture.stdout.close)
        self.addCleanup(fixture.wait, 10)
        self.addCleanup(fixture.terminate)
        cfg = json.loads(fixture.stdout.readline())
        url = urlsplit(cfg['url'])
        def post(path, data, auth=True):
            con = http.client.HTTPConnection(url.hostname, url.port, timeout=45)
            headers = {'Content-Type':'application/json'}
            if auth:
                headers['Authorization'] = 'Bearer ' + cfg['key']
            try:
                con.request('POST', '/app-api/party/' + path, json.dumps(data), headers)
                res = con.getresponse()
                raw = res.read()
                return res.status, json.loads(raw) if raw.startswith(b"{") else raw
            finally:
                con.close()
        rows = json.loads(Path('tests/fixtures/strategy_rows.json').read_text())
        selected = [{k:v for k,v in row.items() if k not in ('cp','level')} for row in rows]
        gm = json.loads(Path('tests/fixtures/strategy_gamemaster.json').read_text())
        p = next(x for x in gm['pokemon'] if x['speciesId']=='primeape')
        incoming = {'species':'primeape','fast':p['fastMoves'][0],
                    'charged1':p['chargedMoves'][0],'charged2':p['chargedMoves'][1],
                    'atk':0,'def':15,'hp':15}
        payload = {'members':selected,'opponents':list(reversed(selected)),
                   'slot':'all','replacement':incoming,'locked_slots':[1],
                   'quality_locks':[{'species':True},{},{},{},{},{}]}
        before = copy.deepcopy(payload)
        self.assertEqual(post('compare-swap',payload,False)[0],401)
        code, result = post('compare-swap',payload)
        self.assertEqual(code,200,result)
        self.assertEqual(payload,before)
        self.assertEqual(result['kind'],'swap_rank')
        scope = result['comparison_scope']
        self.assertEqual(scope['specified_opponent_rows'],6)
        self.assertEqual(scope['display_cap'],20)
        self.assertEqual(scope['display_omitted_rows'],scope['distinct_target_rows']-scope['display_rows'])
        self.assertLessEqual(scope['display_rows'],scope['display_cap'])
        self.assertEqual(sorted(x['slot'] for x in result['rows']),list(range(6)))
        self.assertEqual({x['slot']:x['reason'] for x in result['rows'] if x['status']=='excluded'},
                         {0:'locked',1:'locked'})
        for row in result['rows']:
            if 'comparison' not in row:
                continue
            cmp = row['comparison']
            self.assertEqual(len(cmp['by_shield']),9)
            self.assertEqual(sum(a!=b for a,b in zip(cmp['before_roster'],cmp['after_roster'])),1)
            code, manual = post('compare-swap',{**payload,'slot':row['slot']})
            self.assertEqual(code,200,manual)
            self.assertEqual(cmp,manual['comparison'])
            self.assertEqual(result['replacement'],manual['replacement'])
        duplicate = {**payload,'replacement':selected[2]}
        code, result = post('compare-swap',duplicate)
        self.assertEqual(code,200,result)
        self.assertEqual([r['slot'] for r in result['rows'] if r.get('reason')=='identical'],[2])
        self.assertEqual({r['slot'] for r in result['rows'] if r.get('reason')=='duplicate'},{3,4,5})
        self.assertEqual(post('compare-swap',{**payload,'locked_slots':[True]})[0],400)

if __name__ == '__main__':
    unittest.main()
