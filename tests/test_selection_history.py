"""Verify selection snapshots on a pre-feature database and its portable backup."""
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from pvpoke_battle_store import BattleStore
from pvpoke_ownership import Ownership, OwnershipConflict
from pvpoke_selection_history import app_operation
import pvpoke_web as web
from tools import cloud_migration_backup as backup


class SelectionHistoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = BattleStore(self.root / 'old-volume' / 'battle_analysis.sqlite3')
        self.species = {'quagsire', 'wooper_paldean'}
        self.observation = dict(species_id='quagsire', ivs=dict(attack=0, defense=11, hp=12))
        self.inventory = Ownership(self.store, species_ids=self.species)
        self.inventory.register('confirmed-individual', self.observation)
        self.inventory.confirm('old-event', 'confirmed-individual', expected_revision=0,
                               state='confirmed_owned')
        self.previous = backup.sqlite_inventory(self.store.path)

    def payload(self, request='save-1', species='quagsire', goal='PL 29, add second move'):
        return dict(action='selection_save', request_id=request, species_id=species,
                    meta_sha256='a' * 64, calculation_version='b' * 64,
                    policy_version='box-first-v3', candidates=[
                        dict(ivs='0/11/12', role='important', instance_id='confirmed-individual',
                             goal=goal, moves=['MUD_SHOT', 'STONE_EDGE', 'MUD_BOMB'],
                             evidence=['Synthetic shield matchup']),
                        dict(ivs='0/12/11', role='alternative',
                             moves=['MUD_SHOT', 'STONE_EDGE', 'MUD_BOMB'], evidence=[]),
                    ])

    def operation(self, payload, store=None):
        return app_operation(store or self.store, payload, self.species)

    def latest(self, species, store=None):
        return self.operation(dict(action='selection_latest', species_id=species), store)['snapshot']

    def history(self, store=None, **cursor):
        return self.operation(dict(action='selection_history', instance_id='confirmed-individual', **cursor), store)

    def test_legacy_history_reopen_and_isolated_restore(self):
        self.assertIsNone(self.latest('quagsire'))
        self.assertEqual(self.history()['items'], [])
        self.assertEqual(backup.sqlite_inventory(self.store.path), self.previous)

        first = self.operation(self.payload())
        self.assertEqual(self.operation(self.payload()), first)
        with self.assertRaises(OwnershipConflict):
            self.operation(self.payload(goal='different data with same request ID'))
        second = self.operation(self.payload('save-2', goal='PL 29.5'))
        regional = self.payload('save-3', species='wooper_paldean')
        regional['candidates'] = regional['candidates'][1:]
        self.operation(regional)

        reopened = BattleStore(self.store.path)
        self.assertEqual(self.latest('quagsire', reopened)['revision'], second['revision'])
        self.assertEqual(self.latest('quagsire', reopened)['candidates'][1]['role'], 'alternative')
        self.assertEqual(len(self.latest('wooper_paldean', reopened)['candidates']), 1)
        history = self.history(reopened)['items']
        self.assertEqual([item['evaluation']['goal'] for item in history], ['PL 29.5', 'PL 29, add second move'])
        self.assertEqual(history[0]['evaluation']['evidence'], ['Synthetic shield matchup'])
        self.assertEqual(history[0]['meta_sha256'], 'a' * 64)
        self.assertEqual(history[0]['calculation_version'], 'b' * 64)
        restarted = subprocess.check_output([sys.executable, '-B', '-c',
            'import json, sys; from pathlib import Path; '
            'from pvpoke_battle_store import BattleStore; '
            'from pvpoke_selection_history import app_operation; '
            'print(json.dumps(app_operation(BattleStore(Path(sys.argv[1])), '
            '{"action":"selection_history","instance_id":"confirmed-individual"})))',
            str(reopened.path)], timeout=10)
        self.assertEqual(json.loads(restarted)['items'], history)

        before_backup = backup.sqlite_inventory(reopened.path)
        for name, entry in self.previous['tables'].items():
            self.assertEqual(before_backup['tables'][name], entry)
        self.assertEqual(before_backup['user_version'], self.previous['user_version'])
        bundle, restore = self.root / 'bundle', self.root / 'restore'
        self.assertTrue(backup.backup({'volume': reopened.path.parent}, bundle)['verified'])
        backup.verify(bundle)
        backup.restore(bundle, restore)
        restored = BattleStore(restore / 'volume' / reopened.path.name)
        self.assertEqual(backup.sqlite_inventory(restored.path), before_backup)
        self.assertEqual(self.latest('quagsire', restored), self.latest('quagsire'))
        self.assertEqual(self.history(restored), self.history())
        foreign = BattleStore(restored.path, owner_scope='another-owner')
        self.assertIsNone(self.latest('quagsire', foreign))
        self.assertEqual(self.history(foreign)['items'], [])

    def test_quota_append_keeps_existing_confirmed_individual_and_history(self):
        first = self.operation(self.payload())
        quota = self.payload('quota')
        quota['preserve_existing'] = True
        quota['candidates'] = [dict(ivs='1/15/14', role='important', instance_id=None,
                                    moves=['MUD_SHOT','MUD_BOMB','STONE_EDGE'], evidence=[])]
        second = self.operation(quota)
        self.assertEqual(self.operation(quota), second)
        latest = self.latest('quagsire')
        self.assertEqual([r['ivs'] for r in latest['candidates']], ['1/15/14'])
        self.assertEqual([r['ivs'] for r in latest['protected_candidates']], ['0/11/12','0/12/11'])
        self.assertEqual([r['revision'] for r in self.history()['items']], [first['revision']])
        pool = self.operation({'action':'selection_pool','species_ids':['quagsire']})['snapshots']['quagsire']
        self.assertEqual(set(pool['ivs']), {'1/15/14','0/11/12','0/12/11'})
        self.assertEqual(pool['links'][0]['instance_id'], 'confirmed-individual')

    def test_saved_nickname_flags_and_grade_survive_reopen_without_legacy_mutation(self):
        old_revision = self.operation(self.payload())['revision']
        payload = self.payload('save-2')
        nickname = dict(grade='A', nickname='Quag0BC', nickname_options=dict(grade=False, opponent=False))
        payload['candidates'][0].update(nickname)
        self.assertEqual(self.operation(payload), self.operation(payload))
        reopened = BattleStore(self.store.path)
        latest = self.latest('quagsire', reopened)['candidates'][0]
        self.assertEqual({key: latest[key] for key in nickname}, nickname)
        history = self.history(reopened)['items']
        self.assertEqual(history[0]['evaluation']['evidence'], ['Synthetic shield matchup'])
        self.assertEqual(history[1]['revision'], old_revision)
        self.assertNotIn('nickname', history[1]['evaluation'])
        links = self.operation(dict(action='selection_pool', species_ids=['quagsire']))['snapshots']['quagsire']['links']
        self.assertEqual(links[0]['nickname'], nickname['nickname'])
        self.assertEqual(links[0]['nickname_options'], nickname['nickname_options'])
        foreign = BattleStore(self.store.path, owner_scope='another-owner')
        self.assertIsNone(self.latest('quagsire', foreign))
        for invalid in ('bad nick', 'X' * 13, 'ASS1'):
            bad = self.payload('bad-nickname')
            bad['candidates'][0].update(nickname, nickname=invalid)
            with self.assertRaises(ValueError):
                self.operation(bad)
        bad = self.payload('bad-flags')
        bad['candidates'][0].update(nickname, nickname_options={'grade': 'true', 'opponent': True})
        with self.assertRaises(ValueError):
            self.operation(bad)

    def test_species_versions_are_paginated_and_exact_revision_is_scoped(self):
        versions = dict(action='selection_versions', species_id='quagsire')
        self.assertEqual(self.operation(versions), {'items': [], 'next_before': None})
        revisions = [self.operation(self.payload(f'v-{i}'))['revision'] for i in range(12)]
        regional = self.payload('regional', 'wooper_paldean')
        regional['candidates'] = regional['candidates'][1:]
        other_form = self.operation(regional)['revision']
        foreign = BattleStore(self.store.path, owner_scope='another-owner')
        foreign_payload = self.payload('foreign')
        foreign_payload['candidates'] = foreign_payload['candidates'][1:]
        foreign_rev = self.operation(foreign_payload, foreign)['revision']
        first = self.operation(versions)
        self.assertEqual([item['revision'] for item in first['items']], revisions[::-1][:10])
        self.assertEqual(set(first['items'][0]), {'revision', 'saved_at'})
        rest = self.operation(dict(versions, before=first['next_before']))
        self.assertEqual([item['revision'] for item in rest['items']], revisions[::-1][10:])
        self.assertIsNone(rest['next_before'])
        self.assertEqual([item['revision'] for item in self.operation(versions, foreign)['items']],
                         [foreign_rev])
        read = dict(action='selection_latest', species_id='quagsire')
        self.assertEqual(self.operation(dict(read, revision=revisions[0]))['snapshot']['revision'], revisions[0])
        for revision in (foreign_rev, other_form):
            self.assertIsNone(self.operation(dict(read, revision=revision))['snapshot'])
        with self.assertRaises(ValueError):
            self.operation(dict(read, revision=True))
        with self.assertRaises(ValueError):
            self.operation(dict(versions, before=0))

    def test_backend_route_saves_and_reads_without_computation(self):
        def post(payload, token):
            handler = Mock()
            handler.path = web.MISSING_API_PATH
            handler._trusted_local_host.return_value = True
            raw = json.dumps(payload).encode()
            handler.rfile = io.BytesIO(raw)
            handler.headers = {'Content-Type': 'application/json', 'Content-Length': str(len(raw)),
                               'X-PvPoke-Token': token}
            web.Handler.do_POST(handler)
            return handler.respond.call_args.args

        with (patch.dict('os.environ', {'PVP_MISSING_ANALYSIS_ENABLED': '1'}),
              patch.object(web, 'CATALOG', {'species': {'quagsire': {
                  'fastMoves': ['MUD_SHOT'], 'chargedMoves': ['STONE_EDGE', 'MUD_BOMB']}}}),
              patch.object(web.BattleStore, 'from_volume', return_value=self.store),
              patch.object(web, 'try_reserve_compute') as reserve):
            self.assertEqual(post(self.payload(), 'invalid-token')[0], 403)
            status, written = post(self.payload(), web.TOKEN)
            self.assertEqual(status, 200)
            status, response = post(dict(action='selection_latest', species_id='quagsire'), web.TOKEN)
            self.assertEqual(status, 200)
            self.assertEqual(response['snapshot']['revision'], written['revision'])
            reserve.assert_not_called()

    def test_single_charged_replay_and_fresh_request_after_catalog_change(self):
        payload = self.payload()
        for row in payload['candidates']:
            row['moves'][2] = ''
        catalog = {'quagsire': {'fastMoves': ['MUD_SHOT'], 'chargedMoves': ['STONE_EDGE']}}
        save = lambda body, cat: app_operation(self.store, body, self.species, species_catalog=cat)
        first = save(payload, catalog)
        self.assertEqual(self.latest('quagsire')['candidates'][0]['moves'],
                         ['MUD_SHOT', 'STONE_EDGE', ''])
        new_catalog = copy.deepcopy(catalog)
        new_catalog['quagsire']['chargedMoves'].append('MUD_BOMB')
        before = backup.sqlite_inventory(self.store.path)
        for cat in (catalog, new_catalog, None):
            self.assertEqual(save(payload, cat), first)
        with self.assertRaises(OwnershipConflict):
            save(dict(payload, policy_version='different'), new_catalog)
        with self.assertRaises(ValueError):
            save(dict(payload, request_id='new-invalid'), new_catalog)
        self.assertEqual(backup.sqlite_inventory(self.store.path), before)

        newer = self.payload('new-valid')
        newer['preserve_existing'] = True
        newer['candidates'] = [newer['candidates'][1]]
        save(newer, new_catalog)
        self.assertEqual(self.latest('quagsire')['protected_candidates'][0]['moves'],
                         ['MUD_SHOT', 'STONE_EDGE', ''])
        self.assertEqual(self.history()['items'][0]['evaluation']['moves'][2], '')
        foreign = BattleStore(self.store.path, owner_scope='other')
        self.assertIsNone(self.latest('quagsire', foreign))

    def test_single_charged_new_write_requires_exact_evaluated_catalog(self):
        old = self.operation(self.payload())
        payload = self.payload('single')
        payload['candidates'][0]['moves'][2] = ''
        cat = {'fastMoves': ['MUD_SHOT'], 'chargedMoves': ['STONE_EDGE']}
        bad = [None, {}, {'fastMoves': None, 'chargedMoves': ['STONE_EDGE']},
               {'fastMoves': 'MUD_SHOT', 'chargedMoves': ['STONE_EDGE']},
               {'fastMoves': {'MUD_SHOT': 1}, 'chargedMoves': ['STONE_EDGE']},
               {'fastMoves': [[]], 'chargedMoves': ['STONE_EDGE']},
               {'fastMoves': ['OTHER'], 'chargedMoves': ['STONE_EDGE']},
               {'fastMoves': ['MUD_SHOT'], 'chargedMoves': None},
               {'fastMoves': ['MUD_SHOT'], 'chargedMoves': 'STONE_EDGE'},
               {'fastMoves': ['MUD_SHOT'], 'chargedMoves': {'STONE_EDGE': 1}},
               {'fastMoves': ['MUD_SHOT'], 'chargedMoves': [[]]},
               {'fastMoves': ['MUD_SHOT'], 'chargedMoves': []},
               {'fastMoves': ['MUD_SHOT'], 'chargedMoves': ['OTHER']},
               {'fastMoves': ['MUD_SHOT'], 'chargedMoves': ['STONE_EDGE', 'MUD_BOMB']},
               {'fastMoves': ['MUD_SHOT'], 'chargedMoves': ['STONE_EDGE', 'STONE_EDGE']}]
        before = backup.sqlite_inventory(self.store.path)
        for entry in bad:
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                app_operation(self.store, payload, self.species,
                              species_catalog={'quagsire': entry, 'wooper_paldean': cat})
        for moves in (['', 'STONE_EDGE', ''], ['MUD_SHOT', '', ''],
                      ['MUD_SHOT', 'STONE_EDGE', None], ['MUD_SHOT', 'STONE_EDGE']):
            invalid = copy.deepcopy(payload)
            invalid['candidates'][0]['moves'] = moves
            with self.subTest(moves=moves), self.assertRaises(ValueError):
                app_operation(self.store, invalid, self.species,
                              species_catalog={'quagsire': cat})
        self.assertEqual(backup.sqlite_inventory(self.store.path), before)
        self.assertEqual(self.latest('quagsire')['revision'], old['revision'])

    def test_new_snapshot_rejects_duplicate_or_unknown_moves_without_changing_history(self):
        valid = self.payload()
        original = self.operation(valid)
        catalog = {'quagsire': {'fastMoves': ['MUD_SHOT'],
                               'chargedMoves': ['STONE_EDGE', 'MUD_BOMB']}}
        before = backup.sqlite_inventory(self.store.path)
        invalid_builds = (['MUD_SHOT', 'STONE_EDGE', 'STONE_EDGE'],
                          ['OTHER', 'STONE_EDGE', 'MUD_BOMB'],
                          ['MUD_SHOT', 'OTHER', 'MUD_BOMB'],
                          ['MUD_SHOT', 'STONE_EDGE', 'OTHER'])
        for i, moves in enumerate(invalid_builds):
            payload = self.payload(f'invalid-moves-{i}')
            payload['candidates'][0]['moves'] = moves
            with self.subTest(moves=moves), self.assertRaises(ValueError):
                app_operation(self.store, payload, self.species, species_catalog=catalog)
        self.assertEqual(backup.sqlite_inventory(self.store.path), before)
        self.assertEqual(self.latest('quagsire')['revision'], original['revision'])
        self.assertEqual(app_operation(self.store, valid, self.species, species_catalog={}), original)

    def test_single_charged_http_entry_and_conflicting_replay(self):
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        from threading import Thread
        payload = self.payload()
        for row in payload['candidates']:
            row['moves'][2] = ''
        catalog = {'species': {'quagsire': {'fastMoves': ['MUD_SHOT'],
                                              'chargedMoves': ['STONE_EDGE']}}}
        server = ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        def post(body, token=web.TOKEN):
            con = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            try:
                con.request('POST', web.MISSING_API_PATH, json.dumps(body),
                            {'Content-Type':'application/json','X-PvPoke-Token':token})
                r = con.getresponse()
                return r.status, json.loads(r.read())
            finally:
                con.close()
        try:
            with (patch.dict('os.environ', {'PVP_MISSING_ANALYSIS_ENABLED': '1'}),
                  patch.object(web, 'CATALOG', catalog),
                  patch.object(web.BattleStore, 'from_volume', return_value=self.store),
                  patch.object(web, 'try_reserve_compute') as reserve):
                self.assertEqual(post(payload, 'invalid')[0], 403)
                status, result = post(payload)
                self.assertEqual(status, 200)
                catalog['species']['quagsire']['chargedMoves'].append('MUD_BOMB')
                self.assertEqual(post(payload), (200, result))
                self.assertEqual(post(dict(payload, policy_version='other'))[0], 409)
                self.assertEqual(post(dict(payload, request_id='new'))[0], 400)
                status, r = post(dict(action='selection_latest', species_id='quagsire'))
                self.assertEqual(status, 200)
                self.assertEqual(r['snapshot']['revision'], result['revision'])
                self.assertEqual(r['snapshot']['candidates'][0]['moves'][2], '')
                reserve.assert_not_called()
        finally:
            server.shutdown()
            server.server_close()
            worker.join(5)

    def test_pool_uses_only_latest_requested_forms_in_owner_scope(self):
        query = dict(action='selection_pool', species_ids=['quagsire', 'wooper', 'wooper_paldean', 'quagsire'])
        self.assertEqual(self.operation(query), {'snapshots': {}})
        self.operation(self.payload())
        latest = self.payload('new', goal='Current goal')
        latest['candidates'][1]['ivs'] = '1/15/14'
        latest['candidates'].append(dict(latest['candidates'][1]))
        revision = self.operation(latest)['revision']
        regional = self.payload('regional', species='wooper_paldean')
        regional['candidates'] = regional['candidates'][1:]
        self.operation(regional)

        before = backup.sqlite_inventory(self.store.path)
        pool = self.operation(query)['snapshots']
        self.assertEqual(set(pool), {'quagsire', 'wooper_paldean'})
        self.assertEqual(pool['quagsire'], {
            'revision': revision, 'ivs': ['0/11/12', '1/15/14'],
            'links': [{'ivs': '0/11/12', 'instance_id': 'confirmed-individual', 'goal': 'Current goal'}],
        })
        self.assertEqual(pool['wooper_paldean']['ivs'], ['0/12/11'])
        foreign = BattleStore(self.store.path, owner_scope='another-owner')
        self.assertEqual(self.operation(query, foreign), {'snapshots': {}})
        self.assertEqual(backup.sqlite_inventory(self.store.path), before)

    def test_invalid_link_does_not_replace_latest_or_create_partial_history(self):
        first = self.operation(self.payload())
        for edits in ({'ivs': '15/15/15'}, {'instance_id': 'unknown'}, {'instance_id': None}):
            attempt = copy.deepcopy(self.payload('save-2'))
            attempt['candidates'][0].update(edits)
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                self.operation(attempt)
            self.assertEqual(self.latest('quagsire')['revision'], first['revision'])
            self.assertEqual(len(self.history()['items']), 1)

    def test_empty_latest_keeps_old_history_and_cursor(self):
        for i in range(21):
            self.operation(self.payload(f'save-{i}'))
        empty = self.payload('empty')
        empty['candidates'] = []
        self.operation(empty)
        self.assertEqual(self.latest('quagsire')['candidates'], [])
        first = self.history()
        second = self.history(before=first['next_before'])
        self.assertEqual(len(first['items']), 20)
        self.assertEqual(len(second['items']), 1)
        self.assertLess(second['items'][0]['revision'], first['next_before'])
        self.assertIsNone(second['next_before'])
