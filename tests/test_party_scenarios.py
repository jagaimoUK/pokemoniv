import copy
import http.client
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from pvpoke_battle_store import BattleStore
from pvpoke_party_backend import PartyBuilder
from pvpoke_party_scenarios import (
    API_PATH, APP_PATH, ScenarioConflict, ScenarioStore, generate, statistics,
)


CATALOG = {name: {'fastMoves': ['FAST'], 'chargedMoves': ['CHARGE', 'OTHER']}
           for name in ('lead', 'lead_shadow', 'counter', 'response', 'extra')}
GM = 'a' * 64
PRESET = {
    'id': 'legacy', 'cp': 1500, 'sha256': 'b' * 64, 'name': 'Synthetic',
    'csv': 'lead,FAST,CHARGE,OTHER\nlead_shadow-shadow,FAST,CHARGE,OTHER\ncounter,FAST,CHARGE,OTHER\nresponse,FAST,CHARGE,OTHER\n',
}


def ref(record):
    return {key: record[key] for key in ('id', 'revision')}


def rows_by_species(record):
    return {row['species']: row for row in record['rows']}


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'battle_analysis.sqlite3'
        self.store = ScenarioStore(BattleStore(self.path, owner_scope='instance'))

    def save(self, draft, unlocked=(), store=None, gm=GM):
        return (store or self.store).save(
            {'draft': draft, 'unlocked': list(unlocked)}, CATALOG, gm, lambda key: PRESET)

    def seed(self, stage='current'):
        return self.store.seed(stage, GM, preset=PRESET if stage == 'current' else None)

    def test_observations_proposals_and_unknown_values(self):
        data = {'source':'Synthetic notes', 'period':'Dec 10–12', 'league':'Open GL',
                'adoption_denominator':20, 'selection_denominator':60,
                'csv':'lead,,,,8,5,\nlead,FAST,CHARGE,OTHER,3,4,\nlead_shadow-shadow,,,,,0,\nresponse,,,,0,,\ncounter,,,,,,3.5'}
        result = statistics(data, CATALOG)
        proposals = {row['species']: row['weight'] for row in result['proposals']}
        self.assertEqual(proposals, {'lead':2, 'response':0, 'counter':3.5})
        shadow = rows_by_species(result['statistics'])['lead_shadow']
        self.assertIsNone(shadow['adoption'])
        self.assertEqual(shadow['selection'], 0)
        self.assertEqual(result['statistics']['selection_denominator'], 60)
        self.assertEqual(len(result['statistics']['rows']), 5)
        rare = statistics(dict(data, adoption_denominator=10_000, csv='lead,,,,1,,'), CATALOG)
        self.assertEqual(rare['proposals'][0]['weight'], 0.0005)
        self.assertRaises(ValueError, statistics, dict(data, csv='lead,,,,,61,'), CATALOG)
        self.assertRaises(ValueError, statistics, dict(data, csv='lead,,,,,,\nlead,,,,8,5,'), CATALOG)
        self.assertRaises(ValueError, statistics, dict(data, adoption_denominator=None), CATALOG)
        self.assertRaises(ValueError, statistics, dict(data, csv='lead,WRONG,CHARGE,,1,1,'), CATALOG)

    def test_statistics_normalizes_move_ids_and_accepts_empty_second_for_one_move(self):
        catalog = CATALOG | {'single': {'fastMoves': ['FAST'], 'chargedMoves': ['CHARGE']}}
        data = {'source': 'Synthetic', 'period': 'Dec 10–12', 'league': 'Open GL',
                'adoption_denominator': 20, 'selection_denominator': 60,
                'csv': 'single,fast,Charge,,1,2,\nlead,Fast,cHaRgE,other,3,4,'}
        rows = statistics(data, catalog)['statistics']['rows']
        self.assertEqual([(row['fast'], row['charged1'], row['charged2']) for row in rows],
                         [('FAST', 'CHARGE', ''), ('FAST', 'CHARGE', 'OTHER')])
        for line in ('lead,fast,charge,,3,4,', 'lead,fast,charge,Charge,3,4,'):
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, '技構成'):
                statistics(dict(data, csv=line), catalog)
        with self.assertRaisesRegex(ValueError, '重複'):
            statistics(dict(data, csv='lead,fast,charge,other,3,4,\nlead,FAST,OTHER,CHARGE,1,2,'), catalog)

    def test_statistics_localizes_number_conversion_errors(self):
        data = {'source': 'Synthetic', 'period': 'Dec 10–12', 'league': 'Open GL',
                'adoption_denominator': 20, 'selection_denominator': 60}
        for line, message in (
            ('lead,,,,1.5,2,', '採用件数と選出件数には整数'),
            ('lead,,,,1,不明,', '採用件数と選出件数には整数'),
            ('lead,,,,1,2,高', '手動候補には0〜20の数値'),
        ):
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, message):
                statistics(dict(data, csv=line), CATALOG)

    def test_fixed_inheritance_protection_and_version_independence(self):
        current = self.seed()
        self.assertIn('lead_shadow', rows_by_species(current))
        self.assertEqual(self.store.list(), [])
        rows_by_species(current)['lead'].update(weight=4, locked=True)
        current = self.save(current)
        first = self.seed('first')
        self.assertEqual(first['baseline'], ref(current))
        first['reason'] = 'First hypothesis'
        first['statistics'] = {'observations': 'never copied into a prediction'}
        rows_by_species(first)['lead']['weight'] = 0
        self.assertRaisesRegex(ValueError, '解除', self.save, first)
        rows_by_species(first)['lead']['weight'] = 4
        first = self.save(first)
        self.assertIsNone(first['statistics'])
        parent_modified = copy.deepcopy(current)
        rows_by_species(parent_modified)['lead']['weight'] = 5
        newest = self.save(parent_modified, unlocked=['lead'])
        self.assertRaises(ScenarioConflict, self.save, parent_modified, unlocked=['lead'])
        self.assertEqual(rows_by_species(self.store.list()[0])['lead']['weight'], 5)
        second = self.seed('second')
        self.assertEqual(rows_by_species(second)['lead']['weight'], 4)
        self.assertEqual(second['baseline'], ref(first))
        second['reason'] = 'Second hypothesis'
        second = self.save(second)
        self.assertEqual(self.store.resolve_many([ref(current), ref(first), ref(second)]),
                         [current, first, second])
        self.assertEqual(self.store.resolve_many([ref(newest), ref(first), ref(second)])[1], first)
        foreign = ScenarioStore(BattleStore(self.path, owner_scope='oauth-foreign'))
        self.assertEqual(foreign.list(), [])
        self.assertRaises(ScenarioConflict, foreign.resolve_many, [ref(current), ref(first), ref(second)])
        own = foreign.seed('current', GM, preset=PRESET)
        own['name'] = 'Foreign'
        self.save(own, store=foreign)
        self.assertEqual(self.store.list()[0]['name'], '現行メタ')

    def test_generation_is_bounded_and_keeps_fixed_rows_and_parent_untouched(self):
        current = self.seed()
        rows_by_species(current)['lead']['weight'] = 5
        rows_by_species(current)['counter']['weight'] = 0.5
        rows_by_species(current)['response']['weight'] = 0.2
        current = self.save(current)
        first = self.seed('first')
        before = copy.deepcopy(first)
        matrix_inputs = []
        def compare(own, targets):
            matrix_inputs.append((own, targets))
            return [[651, None, 500] for row in own]
        result = generate(self.store.generation_basis('first', GM), first['rows'], CATALOG, compare)
        self.assertEqual(result['baseline'], ref(current))
        self.assertEqual(result['proposals'][0]['species'], 'response')
        self.assertEqual(result['proposals'][0]['weight'], 0.7)
        self.assertEqual(result['proposals'][0]['evidence'], [{'species':'lead','rating':651}])
        self.assertEqual(first, before)
        rows_by_species(first)['response']['locked'] = True
        self.assertEqual(generate(current, first['rows'], CATALOG, compare)['proposals'], [])
        self.assertEqual(len(matrix_inputs), 1)
        rows_by_species(first)['response'].update(weight=2, locked=False)
        first['reason'] = 'Counter development'
        first = self.save(first)
        second = self.seed('second')
        parsed = self.store.generation_basis('second', GM)
        result = generate(parsed, second['rows'], CATALOG, lambda own, targets: [[505] for _ in own])
        self.assertEqual(result['targets'], ['response'])
        self.assertEqual(result['baseline'], ref(first))

    def test_seed_preserves_limited_weight_and_game_data_updates_require_review(self):
        self.assertRaises(ValueError, self.store.seed, 'current', GM, preset=PRESET, weights={'lead': 21})
        current = self.save(self.seed())
        updated = 'c'*64
        self.assertRaises(ScenarioConflict, self.save, current, gm=updated)
        reviewed = self.store.revalidate(current, CATALOG, updated)
        second_version = self.save(reviewed, gm=updated)
        self.assertEqual(second_version['revision'], 2)
        self.assertEqual(second_version['gm_sha256'], updated)


class ScenarioJobTests(unittest.TestCase):
    def test_saved_job_and_cancellation_require_original_owner(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {'PVP_ARCHIVE_DIR': directory}):
            party = PartyBuilder(Path(directory))
            owner = 'oauth:' + 'a'*64
            foreign = 'oauth:' + 'b'*64
            party._active = 'simulation'
            party._active_run_owner = owner
            party._record('simulation', 'queued', {'subject':'scenario'})
            party._record('simulation', 'running', {'subject':'scenario'})
            for caller in (None, 'instance', foreign):
                self.assertRaises(ValueError, party.run_status, 'simulation', run_owner=caller)
                self.assertEqual(party.cancel('simulation', run_owner=caller), {'cancel_requested':False})
            self.assertFalse(party._cancel)
            self.assertEqual(party.cancel('simulation', run_owner=owner), {'cancel_requested':True})
            restarted = PartyBuilder(Path(directory))
            self.assertEqual(restarted.run_status('simulation', run_owner=owner)['subject'], 'scenario')
            self.assertRaises(ValueError, restarted.run_status, 'simulation')
            restarted._record('legacy', 'done', {'subject':'legacy'})
            self.assertEqual(restarted.run_status('legacy')['subject'], 'legacy')
            self.assertEqual(restarted.run_status('legacy', run_owner='instance')['subject'], 'legacy')
            self.assertRaises(ValueError, restarted.run_status, 'legacy', run_owner=owner)


class ScenarioGatewayTests(unittest.TestCase):
    def test_inventory_revision_reaches_the_actual_web_handler(self):
        import pvpoke_web as web
        with TemporaryDirectory() as folder, patch.object(
                BattleStore, "from_volume", return_value=BattleStore(Path(folder)/"owned.sqlite3")), patch.object(
                web, "CATALOG", dict(ready=True, species=CATALOG)):
            server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for token, expected in (("", 403), (web.TOKEN, 200)):
                    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
                    try:
                        conn.request("POST", "/api/party/owned-candidates", "{}",
                                     {"Content-Type":"application/json", "X-PvPoke-Token":token})
                        response = conn.getresponse()
                        self.assertEqual(response.status, expected)
                        result = json.loads(response.read())
                        if expected == 200:
                            self.assertEqual(result["ledger_revision"], 0)
                            self.assertEqual(result["items"], [])
                    finally:
                        conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_requests_are_authenticated_and_gateway_overwrites_owner_headers(self):
        os.environ.setdefault('PVP_API_KEY','test-'+'p'*32)
        import pvpoke_mcp_remote as gateway
        from pvpoke_tactical_history import OWNER_HEADER
        server = ThreadingHTTPServer(('127.0.0.1', 0), gateway.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def post(path, payload, auth=True):
                headers = {'Content-Type':'application/json', OWNER_HEADER:'oauth:'+'f'*64}
                if auth:
                    headers['Authorization'] = 'Bearer '+(gateway.API_KEY if auth is True else auth)
                conn = http.client.HTTPConnection(*server.server_address)
                try:
                    conn.request('POST',path,json.dumps(payload),headers)
                    res = conn.getresponse()
                    return res.status, res.read()
                finally:
                    conn.close()
            with patch.object(gateway.backend,'_token',return_value='local-token'), patch.object(
                    gateway.backend,'_request',return_value={'items':[]}) as upstream:
                self.assertEqual(post(APP_PATH, {'op':'list'}, auth=False)[0], 401)
                upstream.assert_not_called()
                self.assertEqual(post(APP_PATH, {'op':'list'})[0], 200)
                upstream.assert_called_once_with(API_PATH, {'op':'list'},
                    headers={'X-PvPoke-Token':'local-token', OWNER_HEADER:'instance'}, timeout=75)
                upstream.reset_mock()
                self.assertEqual(post('/app-api/party/start', {'mode':'analyze'})[0], 200)
                self.assertEqual(upstream.call_args.kwargs['headers'][OWNER_HEADER],'instance')
                self.assertEqual(post('/app-api/party/start', {'scenario_refs':[]})[0], 200)
                self.assertEqual(upstream.call_args.kwargs['headers'][OWNER_HEADER],'instance')
                for action in ('status','cancel'):
                    self.assertEqual(post('/app-api/party/'+action, {'job_id':'synthetic'})[0], 200)
                    self.assertEqual(upstream.call_args.kwargs['headers'][OWNER_HEADER],'instance')
                with patch.object(gateway.BROWSER_LOGIN,'valid',return_value=True), patch.object(
                        gateway,'AUTH0_ENABLED',True), patch.object(gateway,'oauth_token_valid',return_value=True) as oauth:
                    for path in (APP_PATH, '/app-api/party/start', '/app-api/party/status', '/app-api/party/cancel'):
                        self.assertEqual(post(path, {}, 'explicit-owner')[0], 200)
                        self.assertTrue(upstream.call_args.kwargs['headers'][OWNER_HEADER].startswith('oauth:'))
                    oauth.return_value = False
                    upstream.reset_mock()
                    self.assertEqual(post(APP_PATH, {}, 'expired-owner')[0], 401)
                    upstream.assert_not_called()
                    self.assertEqual(post(APP_PATH, {}, False)[0], 200)
                    self.assertEqual(upstream.call_args.kwargs['headers'][OWNER_HEADER], 'instance')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
