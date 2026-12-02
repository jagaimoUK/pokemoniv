import copy
import hashlib
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from pvpoke_battle_service import BattleService
from pvpoke_battle_store import BattleStore
from pvpoke_direct_backend import DirectMatrixClient
from pvpoke_sandbox import SandboxService
from pvpoke_sandbox_workspace import app_operation
from test_battle_service import FIXTURES, battle_spec
from tools import cloud_migration_backup as backup


def scripted_spec(*, energy=100, shield=1):
    spec = battle_spec(shields=(0, shield))
    spec['mode'] = 'sandbox'
    spec['combatants'][0]['initial']['energy'] = energy
    spec['actions'] = [
        {'id': 'a', 'actor': 0, 'turn': 1, 'kind': 'charged', 'move_id': 'AQUA_TAIL'},
        {'id': 'locked', 'actor': 0, 'turn': 2, 'kind': 'charged', 'move_id': 'AQUA_TAIL'},
        {'id': 'b', 'actor': 0, 'turn': 3, 'kind': 'charged', 'move_id': 'AQUA_TAIL'},
        {'id': 'late', 'actor': 0, 'turn': 500, 'kind': 'wait'},
    ]
    spec['shield_decisions'] = [
        {'action_id': aid, 'defender': 1, 'use_shield': True} for aid in ('a', 'locked', 'b')
    ]
    return spec


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = BattleStore(self.root / 'volume' / 'battle_analysis.sqlite3')
        client = DirectMatrixClient(gamemaster=FIXTURES / 'strategy_gamemaster.json', log_dir=self.root)
        self.addCleanup(client.close)
        self.standard = BattleService(client, store=self.store)
        self.sandbox = SandboxService(self.standard)

    def test_disguise_round_trip_from_standard_plays_and_cache(self):
        source = json.loads((FIXTURES / 'strategy_gamemaster.json').read_text(encoding='utf-8'))
        disguised = {
            'dex': 778, 'speciesName': 'Mimikyu', 'speciesId': 'mimikyu', 'originalFormId': 'mimikyu',
            'baseStats': {'atk': 177, 'def': 199, 'hp': 146}, 'types': ['ghost', 'fairy'],
            'fastMoves': ['SHADOW_CLAW', 'HEX'], 'chargedMoves': ['SHADOW_SNEAK', 'PLAY_ROUGH', 'THUNDER'],
            'nativeStatBuffs': [0, 0], 'released': True,
            'formChange': {'type': 'set', 'trigger': 'charged_move_damage', 'effect': 'protect',
                           'moveId': 'ANY', 'alternativeFormId': 'mimikyu_busted', 'resetOnSwitch': False},
        }
        source['pokemon'].extend([disguised, {
            **disguised, 'speciesName': 'Mimikyu (Busted)', 'speciesId': 'mimikyu_busted',
            'nativeStatBuffs': [0, -1], 'released': False,
            'formChange': {'type': 'set', 'trigger': 'none', 'resetOnSwitch': False},
        }])
        fixture = self.root / 'disguise_gamemaster.json'
        fixture.write_text(json.dumps(source), encoding='utf-8')
        client = DirectMatrixClient(gamemaster=fixture, log_dir=self.root)
        self.addCleanup(client.close)
        standard = BattleService(client, store=self.store)
        sandbox = SandboxService(standard)
        request = battle_spec(shields=(0, 0))
        request['mode'] = 'sandbox'
        request['combatants'][0]['initial']['energy'] = 65
        request['combatants'][1] = {
            'species_id': 'mimikyu', 'ivs': {'attack': 4, 'defense': 14, 'hp': 15}, 'level': 25,
            'moves': {'fast': 'SHADOW_CLAW', 'charged': ['SHADOW_SNEAK', 'PLAY_ROUGH']},
            'initial': {'hp': 38, 'energy': 0, 'shields': 0, 'stages': [0, 1]},
        }
        keys = []
        for disguise in ('intact', 'busted'):
            with self.subTest(disguise=disguise):
                request['combatants'][1]['initial']['disguise'] = disguise
                standard_result = app_operation(standard, {'action': 'standard', 'spec': request})
                self.assertEqual(standard_result['status'], 'complete', standard_result.get('error'))
                charges = [move for move in standard_result['executed_moves'] if move['kind'] == 'charged']
                self.assertTrue(charges)
                scripted = {**request, 'actions': [
                    {**{key: move[key] for key in ('turn', 'actor', 'kind', 'move_id')}, 'id': str(move['index'])}
                    for move in charges], 'shield_decisions': [
                    {'action_id': str(move['index']), 'defender': 1 - move['actor'], 'use_shield': move['shielded']}
                    for move in charges]}
                result = sandbox.simulate(scripted)
                self.assertEqual(result['status'], 'complete', result.get('error'))
                self.assertEqual(result['initial'][1]['disguise'], disguise)
                self.assertEqual(result['initial'][1]['buffs'], [0, int(disguise == 'intact')])
                summary = result['summary']
                for key in ('outcome', 'rating', 'terminal', 'turns', 'damage', 'shields_used', 'disguise_model'):
                    self.assertEqual(summary[key], standard_result[key])
                self.assertEqual(summary['disguise_model'], 'provisional-v1')
                keys.append(summary['battle_key'])
                with patch('pvpoke_sandbox.subprocess.run') as child:
                    self.assertEqual(sandbox.simulate(scripted), result)
                    child.assert_not_called()
        self.assertNotEqual(*keys)
        request['combatants'][0]['initial']['disguise'] = 'busted'
        self.assertEqual(sandbox.simulate(request)['status'], 'invalid')

    def test_manual_shields_and_engine_turn_lock(self):
        result = self.sandbox.simulate(scripted_spec())
        self.assertEqual(result['status'], 'complete', result.get('error'))
        battle = result['summary']
        actions = {row['action_id']: row for row in battle['action_results']}
        self.assertEqual([actions[key]['status'] for key in ('a', 'locked', 'b', 'late')],
                         ['executed', 'rejected', 'executed', 'not_reached'])
        self.assertEqual(actions['locked']['reason'], 'post_charged_lock')
        shield = {row['action_id']: row for row in result['shield_results']}
        self.assertIs(shield['a']['used'], True)
        self.assertIsNone(shield['locked']['used'])
        self.assertIs(shield['b']['used'], False)
        self.assertEqual(shield['b']['reason'], 'no_shields')
        self.assertEqual(battle['shields_used'], [0, 1])
        self.assertEqual([step['phase'] for step in result['trace'] if step.get('action_id') == 'a'],
                         ['start', 'resolve', 'effects'])
        self.assertEqual([(event['action_id'], event['turn']) for event in battle['executed_moves']
                          if 'action_id' in event], [('a', 1), ('b', 3)])

    def test_failed_request_and_fallback_are_separate_from_start_and_resolution(self):
        spec = scripted_spec(energy=0)
        spec['actions'] = spec['actions'][:1]
        spec['shield_decisions'] = spec['shield_decisions'][:1]
        result = self.sandbox.simulate(spec)
        self.assertEqual(result['status'], 'complete', result.get('error'))
        summary = result['summary']
        self.assertEqual(summary['action_results'], [{'action_id': 'a', 'requested_turn': 1,
                         'status': 'rejected', 'reason': 'insufficient_energy'}])
        self.assertTrue(any(event['turn'] == 1 and event['actor'] == 0 and
                            event['kind'] == 'fast' and 'action_id' not in event for event in result['trace']))
        self.assertFalse(any('action_id' in event for event in summary['executed_moves']))

    def test_standard_cache_and_version_remain_separate_and_restore_sandbox(self):
        baseline = self.standard.simulate(battle_spec())
        self.assertEqual(baseline['status'], 'complete')
        scripted = self.sandbox.simulate(scripted_spec())
        self.assertEqual(scripted['status'], 'complete', scripted.get('error'))
        summary = scripted['summary']
        self.assertNotEqual(summary['battle_key'], baseline['battle_key'])
        self.assertNotEqual(summary['versions']['engine'], baseline['versions']['engine'])
        self.assertEqual(summary['versions']['game_data'], baseline['versions']['game_data'])
        self.assertEqual(self.standard.simulate(battle_spec()), baseline)
        self.assertEqual(self.standard.cache_stats['engine_calls'], 1)

        bundle = self.root / 'backup'
        backup.backup({'volume': self.store.path.parent}, bundle)
        backup.verify(bundle)
        backup.restore(bundle, self.root / 'restored')
        restored = BattleStore(self.root / 'restored' / 'volume' / self.store.path.name)
        self.standard.store = restored
        replay = SandboxService(self.standard)
        reversed_actions = copy.deepcopy(summary['spec'])
        reversed_actions['actions'].reverse()
        reversed_actions['shield_decisions'].reverse()
        with patch('pvpoke_sandbox.subprocess.run') as child:
            self.assertEqual(replay.simulate(reversed_actions), scripted)
            child.assert_not_called()

    def test_invalid_requests_never_spawn_and_corruption_fails_closed(self):
        spec = scripted_spec()
        with patch('pvpoke_sandbox.subprocess.run') as child:
            self.assertEqual(self.sandbox.simulate({**spec, 'gamemaster_path': '/tmp/data'})['status'], 'invalid')
            self.assertEqual(self.sandbox.simulate({**spec, 'owner_scope': 'other'})['status'], 'invalid')
            self.assertEqual(self.sandbox.simulate({**spec, 'policies': {'shield': ['standard'] * 2}})['status'],
                             'unsupported')
            bad_move = copy.deepcopy(spec)
            bad_move['actions'][0]['move_id'] = 'BUBBLE'
            self.assertEqual(self.sandbox.simulate(bad_move)['status'], 'invalid')
            child.assert_not_called()
        result = self.sandbox.simulate(spec)
        self.assertEqual(result['status'], 'complete')
        foreign_store = BattleStore(self.store.path, owner_scope='foreign')
        self.standard.store = foreign_store
        foreign = SandboxService(self.standard)
        with patch('pvpoke_sandbox.subprocess.run', side_effect=OSError('test')) as child:
            self.assertEqual(foreign.simulate(spec)['status'], 'failed')
            child.assert_called_once()
        with closing(sqlite3.connect(self.store.path)) as db, db:
            db.execute('UPDATE sandbox_results_v1 SET digest=?', ('corrupt',))
        before = hashlib.sha256(self.store.path.read_bytes()).digest()
        with patch('pvpoke_sandbox.subprocess.run') as child:
            self.assertEqual(self.sandbox.simulate(spec)['status'], 'failed')
            child.assert_not_called()
        self.assertEqual(hashlib.sha256(self.store.path.read_bytes()).digest(), before)

    def test_rehashed_inconsistent_sandbox_records_are_rejected_without_recalculation(self):
        import json
        from pvpoke_battle_service import _canonical_json, _json_hash
        cases = (
            lambda value: value['summary'].update(outcome='timeout'),
            lambda value: value['summary']['terminal'][0].update(hp=99999),
            lambda value: value['summary']['action_results'][0].update(status='rejected', reason='test'),
            lambda value: value['summary']['shields_used'].__setitem__(1, 2),
            lambda value: value['trace'].pop(next(i for i, event in enumerate(value['trace'])
                                                   if event['phase'] == 'resolve')),
        )
        for corrupt in cases:
            with self.subTest(corrupt=corrupt):
                case_root = self.root / ('case-' + str(cases.index(corrupt)))
                case_store = BattleStore(case_root / 'analysis.sqlite3')
                self.standard.store = case_store
                sandbox = SandboxService(self.standard)
                result = sandbox.simulate(scripted_spec())
                self.assertEqual(result['status'], 'complete', result.get('error'))
                key, spec = result['summary']['battle_key'], result['summary']['spec']
                with closing(sqlite3.connect(case_store.path)) as db, db:
                    row = db.execute('SELECT body FROM sandbox_results_v1').fetchone()[0]
                    stored = json.loads(row)
                    corrupt(stored)
                    body = _canonical_json(stored)
                    db.execute('UPDATE sandbox_results_v1 SET body=?,digest=?',
                               (body, _json_hash(stored)))
                with patch('pvpoke_sandbox.subprocess.run',
                           side_effect=AssertionError('engine must not start')) as native:
                    with self.assertRaises(ValueError):
                        sandbox._get(key, spec)
                    failed = sandbox.simulate(spec)
                    self.assertEqual(failed['status'], 'failed')
                    native.assert_not_called()

    def test_rehashed_first_trace_state_must_match_initial(self):
        """A valid checksum cannot make a fabricated first state trustworthy."""
        import json
        from pvpoke_battle_service import _canonical_json, _json_hash
        from pvpoke_battle_store import BattleStoreError

        result = self.sandbox.simulate(scripted_spec())
        self.assertEqual(result['status'], 'complete', result.get('error'))
        key, spec = result['summary']['battle_key'], result['summary']['spec']
        self.assertTrue(result['trace'])
        self.assertEqual(result['trace'][0]['before'], result['initial'])
        with closing(sqlite3.connect(self.store.path)) as db, db:
            saved = json.loads(db.execute(
                'SELECT body FROM sandbox_results_v1').fetchone()[0])
            original_hp = saved['trace'][0]['before'][0]['hp']
            self.assertGreater(original_hp, 0)
            saved['trace'][0]['before'][0]['hp'] = original_hp - 1
            payload = _canonical_json(saved)
            db.execute('UPDATE sandbox_results_v1 SET body=?, digest=?',
                       (payload, _json_hash(saved)))
        with patch('pvpoke_sandbox.subprocess.run',
                   side_effect=AssertionError('corrupt cache must not invoke engine')) as native:
            with self.assertRaises(BattleStoreError):
                self.sandbox._get(key, spec)
            self.assertEqual(self.sandbox.simulate(spec)['status'], 'failed')
            native.assert_not_called()

    def test_native_complete_trace_state_chain_matches_terminal(self):
        """Oracle: snapshots come from the pinned native runner, not hand-made output."""
        for spec in (scripted_spec(), scripted_spec(energy=0)):
            with self.subTest(energy=spec['combatants'][0]['initial']['energy']):
                result = self.sandbox.simulate(spec)
                self.assertEqual(result['status'], 'complete', result.get('error'))
                steps = result['trace']
                self.assertTrue(steps)
                self.assertEqual(steps[0]['before'], result['initial'])
                self.assertEqual(steps[-1]['after'], result['summary']['terminal'])
                for previous, following in zip(steps, steps[1:]):
                    self.assertEqual(previous['after'], following['before'],
                                     'Native trace has an unrepresented state transition')
                for step in steps:
                    if step['phase'] == 'start':
                        self.assertEqual(step['before'], step['after'])

    def test_rehashed_trace_state_and_target_hp_must_fail_closed(self):
        """Rehashing an impossible timeline cannot turn it into verified evidence."""
        import json
        from pvpoke_battle_service import _canonical_json, _json_hash
        from pvpoke_battle_store import BattleStoreError

        def change_last_hp(record):
            # The scripted fixture can KO side 0; mutate a surviving side
            # without changing the outcome classification.
            survivors = [side for side in record['summary']['terminal'] if side['hp'] > 1]
            self.assertTrue(survivors, 'Fixture must contain a survivor with HP > 1')
            survivors[0]['hp'] -= 1

        def change_target_hp(record):
            event = record['summary']['executed_moves'][0]
            event['target_hp'] += 1

        def change_start_after(record):
            state = record['trace'][0]['after'][0]
            self.assertGreater(state['hp'], 0)
            state['hp'] -= 1

        def change_effects_before(record):
            effect = next(row for row in record['trace'] if row['phase'] == 'effects')
            state = effect['before'][0]
            state['energy_points'] = (state['energy_points'] + 1) % 101

        for index, corrupt in enumerate((
                change_last_hp, change_target_hp,
                change_start_after, change_effects_before)):
            with self.subTest(corruption=corrupt.__name__):
                store = BattleStore(self.root / f'trace-integrity-{index}.sqlite3')
                self.standard.store = store
                sandbox = SandboxService(self.standard)
                result = sandbox.simulate(scripted_spec())
                self.assertEqual(result['status'], 'complete', result.get('error'))
                key, spec = result['summary']['battle_key'], result['summary']['spec']
                with closing(sqlite3.connect(store.path)) as db, db:
                    record = json.loads(db.execute(
                        'SELECT body FROM sandbox_results_v1').fetchone()[0])
                    corrupt(record)
                    data = _canonical_json(record)
                    db.execute('UPDATE sandbox_results_v1 SET body=?,digest=?',
                               (data, _json_hash(record)))
                with patch('pvpoke_sandbox.subprocess.run',
                           side_effect=AssertionError('corrupt cache must not invoke engine')) as native:
                    with self.assertRaises(BattleStoreError):
                        sandbox._get(key, spec)
                    self.assertEqual(sandbox.simulate(spec)['status'], 'failed')
                    native.assert_not_called()

    def test_rehashed_missing_noop_effects_phase_is_not_native_evidence(self):
        """Even a no-op native effects phase is a required part of the trace."""
        import json
        from pvpoke_battle_service import _canonical_json, _json_hash
        from pvpoke_battle_store import BattleStoreError

        native = self.sandbox.simulate(scripted_spec())
        self.assertEqual(native['status'], 'complete', native.get('error'))
        key, spec = native['summary']['battle_key'], native['summary']['spec']
        with closing(sqlite3.connect(self.store.path)) as db, db:
            saved = json.loads(db.execute(
                'SELECT body FROM sandbox_results_v1').fetchone()[0])
            missing = next((i for i, step in enumerate(saved['trace'])
                            if step['phase'] == 'effects' and
                            step['before'] == step['after']), None)
            self.assertIsNotNone(missing, 'Native fixture needs a no-op effects step')
            saved['trace'].pop(missing)
            for i, step in enumerate(saved['trace']):
                step['sequence'] = i
            payload = _canonical_json(saved)
            db.execute('UPDATE sandbox_results_v1 SET body=?,digest=?',
                       (payload, _json_hash(saved)))
        with patch('pvpoke_sandbox.subprocess.run',
                   side_effect=AssertionError('No engine on corrupt cache')) as native_process:
            with self.assertRaises(BattleStoreError):
                self.sandbox._get(key, spec)
            native_process.assert_not_called()

    def test_cmp_draw_and_debuff_native_proofs_survive_saved_cache_validation(self):
        """Validate real complex native traces, not merely a synthetic phase list."""
        cmp_spec = battle_spec(left=2, right=0, shields=(0, 0))
        cmp_spec['mode'] = 'sandbox'
        for actor in cmp_spec['combatants']:
            actor['initial'].update(hp=1, energy=100)
        cmp_spec['actions'] = [
            {'id': 'cmp_loser', 'actor': 0, 'turn': 1,
             'kind': 'charged', 'move_id': 'ICE_BEAM'},
            {'id': 'cmp_winner', 'actor': 1, 'turn': 1,
             'kind': 'charged', 'move_id': 'AQUA_TAIL'},
        ]
        cmp_spec['shield_decisions'] = []

        draw = battle_spec(left=0, right=0, shields=(0, 0))
        draw['mode'] = 'sandbox'
        for actor in draw['combatants']:
            actor['initial'].update(hp=1, energy=100)
        draw['actions'] = [
            {'id': 'first', 'actor': 0, 'turn': 1,
             'kind': 'charged', 'move_id': 'AQUA_TAIL'},
            {'id': 'second', 'actor': 1, 'turn': 1,
             'kind': 'charged', 'move_id': 'AQUA_TAIL'},
        ]
        draw['shield_decisions'] = []

        debuff = battle_spec(left=5, right=2, shields=(0, 0))
        debuff['mode'] = 'sandbox'
        debuff['combatants'][0]['initial']['energy'] = 100
        debuff['actions'] = [
            {'id': 'debuff', 'actor': 0, 'turn': 1,
             'kind': 'charged', 'move_id': 'ICY_WIND'}
        ]
        debuff['shield_decisions'] = []

        for name, spec in (('cmp', cmp_spec), ('simultaneous_ko', draw),
                           ('debuff', debuff)):
            with self.subTest(condition=name):
                native = self.sandbox.simulate(spec)
                self.assertEqual(native['status'], 'complete', native.get('error'))
                self.assertTrue(native['trace'])
                if name == 'simultaneous_ko':
                    self.assertEqual(native['summary']['outcome'], 'simultaneous_ko')
                if name == 'debuff':
                    self.assertTrue(any(row['phase'] == 'effects' and
                                        row['before'][1]['buffs'] != row['after'][1]['buffs']
                                        for row in native['trace']))
                with patch('pvpoke_sandbox.subprocess.run',
                           side_effect=AssertionError('Must read validated cache')) as runner:
                    self.assertEqual(self.sandbox.simulate(spec), native)
                    runner.assert_not_called()

    def test_wait_only_timeout_is_partial_and_not_saved(self):
        spec = scripted_spec(energy=0)
        spec['actions'] = [
            {'id': f'wait-{side}-{turn}', 'actor': side, 'turn': turn, 'kind': 'wait'}
            for turn in range(1, 501) for side in (0, 1)
        ]
        spec['shield_decisions'] = []
        result = self.sandbox.simulate(spec)
        self.assertEqual(result['status'], 'partial', result.get('error'))
        self.assertEqual(result['summary']['outcome'], 'timeout')
        self.assertEqual(result['summary']['executed_moves'], [])
        self.assertTrue(all(step['kind'] == 'wait' and step['phase'] == 'start' for step in result['trace']))
        self.assertTrue(any(action['status'] == 'not_reached' for action in result['summary']['action_results']))
        self.assertFalse(self.store.path.exists())
