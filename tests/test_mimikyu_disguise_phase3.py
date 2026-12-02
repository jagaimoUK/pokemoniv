"""Phase 3 tests for Mimikyu Disguise IV boundary comparison, observable shield decisions, and cleanup guards."""
import json
from pathlib import Path
import tempfile
import unittest

from pvpoke_app_batch import DurableSelectionBatch
from pvpoke_app_selection import recommendations_from_zip
from pvpoke_battle_service import BattleService
from pvpoke_battle_store import BattleStore
from pvpoke_direct_backend import DirectMatrixClient
from pvpoke_iv_search import IVSearch
from pvpoke_iv_workflow import build_pool_diff
from pvpoke_observed_observation import Context, ObservationV2
from pvpoke_observed_search import ObservedSearch
from pvpoke_reader_cleanup import reader_cleanup_payload
from pvpoke_sandbox import SandboxService
from pvpoke_score_search import search_low_scores
from pvpoke_tactic_search import TacticSearch
from test_battle_service import FIXTURES, battle_spec
import test_observed_native_runner as obs_fixtures
from test_selection_diff_pool import SHIELDS, _build_zip


def _mimikyu_gamemaster(target_dir: Path) -> Path:
    source = json.loads((FIXTURES / 'strategy_gamemaster.json').read_text(encoding='utf-8'))
    source['moves'].extend([
        {'moveId': 'SHADOW_SNEAK', 'name': 'Shadow Sneak', 'type': 'ghost',
         'power': 50, 'energy': 45, 'energyGain': 0, 'cooldown': 500, 'turns': 1},
        {'moveId': 'PLAY_ROUGH', 'name': 'Play Rough', 'type': 'fairy',
         'power': 90, 'energy': 60, 'energyGain': 0, 'cooldown': 500, 'turns': 1},
    ])
    disguised = {
        'dex': 778, 'speciesName': 'Mimikyu', 'speciesId': 'mimikyu', 'originalFormId': 'mimikyu',
        'baseStats': {'atk': 177, 'def': 199, 'hp': 146}, 'types': ['ghost', 'fairy'],
        'fastMoves': ['SHADOW_CLAW', 'HEX'], 'chargedMoves': ['SHADOW_SNEAK', 'PLAY_ROUGH'],
        'nativeStatBuffs': [0, 0], 'released': True,
        'formChange': {'type': 'set', 'trigger': 'charged_move_damage', 'effect': 'protect',
                       'moveId': 'ANY', 'alternativeFormId': 'mimikyu_busted', 'resetOnSwitch': False},
    }
    source['pokemon'].extend([disguised, {
        **disguised, 'speciesName': 'Mimikyu (Busted)', 'speciesId': 'mimikyu_busted',
        'nativeStatBuffs': [0, -1], 'released': False,
        'formChange': {'type': 'set', 'trigger': 'none', 'resetOnSwitch': False},
    }])
    gm_path = target_dir / 'mimikyu_gamemaster.json'
    gm_path.write_text(json.dumps(source), encoding='utf-8')
    return gm_path


def _mimikyu_combatant(*, disguise='intact', hp='full', energy=0, shields=1, ivs=None, level=25):
    return {
        'species_id': 'mimikyu',
        'ivs': ivs or {'attack': 4, 'defense': 14, 'hp': 15},
        'level': level,
        'moves': {'fast': 'SHADOW_CLAW', 'charged': ['SHADOW_SNEAK', 'PLAY_ROUGH']},
        'initial': {'hp': hp, 'energy': energy, 'shields': shields, 'stages': [0, 0], 'disguise': disguise},
    }


def _indices(bits: str) -> set[int]:
    raw = bytes.fromhex(bits)
    return {i for i in range(4096) if raw[i // 8] & (1 << (i % 8))}


class MimikyuPhase3Tests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.gm = _mimikyu_gamemaster(self.root)
        self.store = BattleStore(self.root / 'battle_analysis.sqlite3')
        self.client = DirectMatrixClient(gamemaster=self.gm, log_dir=self.root)
        self.addCleanup(self.client.close)
        self.service = BattleService(self.client, store=self.store)
        self.sandbox = SandboxService(self.service)
        self.iv_search = IVSearch(self.service)

    def test_iv_boundaries_compare_before_and_after_disguise_activation(self):
        base = battle_spec(left=0, right=1, shields=(1, 0))
        self_mimikyu = {
            **base,
            'combatants': [_mimikyu_combatant(disguise='intact', shields=1), base['combatants'][1]],
        }
        report = self.iv_search.compare_disguise_boundaries(self_mimikyu, budget=6)
        self.assertEqual(report['target_side'], 'self')
        self.assertEqual(report['disguise_model'], 'provisional-v1')
        self.assertFalse(report['cleanup_eligible'])
        self.assertEqual(report['eligible_iv_count'], 4096)
        self.assertTrue(report['hp_unchanged'])
        self.assertTrue(report['cmp_unchanged'])
        self.assertGreater(report['shifted_iv_count'], 0)
        self.assertIn('bulkpoint', report['changed_metrics'])
        self.assertIn('incoming_charged_1', report['changed_metrics'])
        self.assertIn('incoming_charged_2', report['changed_metrics'])
        self.assertEqual(report['boundary_diff']['hp']['gained_count'], 0)
        self.assertEqual(report['boundary_diff']['hp']['lost_count'], 0)
        self.assertEqual(report['boundary_diff']['cmp']['gained_count'], 0)
        self.assertEqual(report['boundary_diff']['cmp']['lost_count'], 0)
        self.assertTrue(report['battle_outcomes_verified'])
        self.assertEqual(report['native_battles_run'], 6)
        self.assertEqual(len(report['battle_comparisons']), 3)
        for pair in report['battle_comparisons']:
            self.assertEqual(pair['intact']['disguise_model'], 'provisional-v1')
            self.assertEqual(pair['busted']['disguise_model'], 'provisional-v1')
            # Intact starts with Disguise, busted starts already spent (-1 Def), so busted takes worse damage/rating.
            self.assertLessEqual(pair['rating_delta'], 0)

        # Also compare opponent-side Mimikyu IV boundaries across intact vs busted.
        opp_mimikyu = {
            **base,
            'combatants': [base['combatants'][0], _mimikyu_combatant(disguise='intact', shields=0)],
        }
        opp_report = self.iv_search.compare_disguise_boundaries(opp_mimikyu, iv_floors=(14, 14, 14), budget=2)
        self.assertEqual(opp_report['target_side'], 'opponent')
        self.assertFalse(opp_report['cleanup_eligible'])
        self.assertTrue(opp_report['hp_unchanged'])
        self.assertTrue(opp_report['cmp_unchanged'])
        self.assertIn('incoming_charged_1', opp_report['changed_metrics'])
        self.assertIn('incoming_charged_2', opp_report['changed_metrics'])

        opp_intact = self.iv_search.opponent_boundaries(opp_mimikyu, iv_floors=(14, 14, 14))
        opp_busted = self.iv_search.opponent_boundaries({
            **base,
            'combatants': [base['combatants'][0], _mimikyu_combatant(disguise='busted', shields=0)],
        }, iv_floors=(14, 14, 14))
        self.assertEqual(opp_intact['disguise_model'], 'provisional-v1')
        self.assertFalse(opp_intact['cleanup_eligible'])
        self.assertNotEqual(opp_intact['boundary_ivs']['incoming_charged_1'],
                            opp_busted['boundary_ivs']['incoming_charged_1'])

        # Full IVSearch across both intact and busted conditions stays non-cleanup-eligible even when complete.
        busted_mimikyu = {
            **base,
            'combatants': [_mimikyu_combatant(disguise='busted', shields=1), base['combatants'][1]],
        }
        sid = self.iv_search.start([self_mimikyu, busted_mimikyu], iv_floors=(0, 0, 0))
        done = self.iv_search.step(sid, budget=4)
        self.assertEqual(done['state'], 'partial')
        self.assertEqual(done['disguise_model'], 'provisional-v1')
        self.assertFalse(done['cleanup_eligible'])
        self.assertEqual(len(done['coverage']['conditions']), 2)
        self.assertNotEqual(
            done['coverage']['conditions'][0]['boundaries']['bulkpoint'],
            done['coverage']['conditions'][1]['boundaries']['bulkpoint'],
        )
        self.assertNotEqual(
            done['coverage']['conditions'][0]['boundaries']['incoming_charged_1'],
            done['coverage']['conditions'][1]['boundaries']['incoming_charged_1'],
        )
        sid_small = self.iv_search.start([self_mimikyu, busted_mimikyu], iv_floors=(15, 15, 14))
        done_small = self.iv_search.step(sid_small, budget=4)
        self.assertEqual(done_small['state'], 'complete')
        self.assertEqual(done_small['disguise_model'], 'provisional-v1')
        self.assertFalse(done_small['cleanup_eligible'])

    def test_observable_shield_decision_invariance_and_disguise_event_timing_in_v2(self):
        # Compare two hidden opponent worlds (different hidden move slot & IVs/level, same public species/disguise).
        base = battle_spec(shields=(1, 0))
        opp_a = {**base['combatants'][1], 'initial': {**base['combatants'][1]['initial'], 'energy': 100}}
        opp_b = {
            **opp_a,
            'ivs': {'attack': 15, 'defense': 0, 'hp': 0},
            'level': 28.5,
            'moves': {'fast': opp_a['moves']['fast'], 'charged': list(reversed(opp_a['moves']['charged']))},
        }
        world_a = {
            'schema': 'battle-spec-v1', 'mode': 'sandbox', 'rules': base['rules'],
            'combatants': [_mimikyu_combatant(disguise='intact', hp=70, energy=45, shields=1), opp_a],
        }
        world_b = {**world_a, 'combatants': [world_a['combatants'][0], opp_b]}

        # 1) Direct native runner V2: prompt before reveal must match byte-for-byte across hidden worlds.
        _, payload_a = self.sandbox.prepare(world_a)
        _, payload_b = self.sandbox.prepare(world_b)
        for p in (payload_a, payload_b):
            p.pop('actions', None)
            p.pop('shield_decisions', None)
        context = Context(
            'a' * 64, (45, 60), 45, (1, 0), 8, opp_a['species_id'], ('intact', None)
        )

        def run_v2(payload, table, *, attack_rule='charge_if_ready'):
            req = {
                **payload,
                'gamemaster_path': str(self.gm),
                'policy': {
                    'own_charged_moves': [
                        {'move_id': 'SHADOW_SNEAK', 'energy_cost': 45},
                        {'move_id': 'PLAY_ROUGH', 'energy_cost': 60},
                    ],
                    'energy_reserve': 0,
                    'shield_rule': 'never',
                },
                'opponent_attack_rule': attack_rule,
                'opponent_shield_rule': 'never',
                'observed_v2': {
                    'context_hash': context.key,
                    'table': table,
                    'horizon': 6,
                    'branch': {'fast_delay': 0, 'miss_first_fast': False, 'reverse_fast_batch': False},
                    'seed': 0,
                },
            }
            return obs_fixtures.NativeObservedMultiTurnTests.native(self, req)

        # Wait at opening so opponent announces a charge on turn 1.
        open_a = run_v2(payload_a, {})
        open_b = run_v2(payload_b, {})
        self.assertEqual(open_a['status'], 'frontier')
        self.assertEqual(open_a, open_b)

        table = {open_a['key']: 'wait_one_window'}
        prompt_a = run_v2(payload_a, table)
        prompt_b = run_v2(payload_b, table)
        self.assertEqual(prompt_a['status'], 'frontier')
        self.assertEqual(prompt_a, prompt_b)
        self.assertEqual(prompt_a['events'][-1]['kind'], 'charge_announced')
        self.assertNotIn('disguise_busted', [ev['kind'] for ev in prompt_a['events']])

        # Decline shield -> Disguise activates AFTER charge_revealed, revealing disguise_busted only post-resolution.
        decline_table = {**table, prompt_a['key']: 'shield_no'}
        after_decline_a = run_v2(payload_a, decline_table)
        after_decline_b = run_v2(payload_b, decline_table)
        for res in (after_decline_a, after_decline_b):
            kinds = [ev['kind'] for ev in res['events']]
            self.assertIn('charge_revealed', kinds)
            self.assertIn('disguise_busted', kinds)
            self.assertLess(kinds.index('charge_revealed'), kinds.index('disguise_busted'))
            # Next decision (frontier or complete) observes the busted Disguise; observation validates cleanly.
            if res['status'] == 'frontier':
                view = ObservationV2.read(context, res['events'])
                self.assertEqual(view.key, res['key'])
        # Because the two hidden moves differed, their post-reveal observation keys differ.
        self.assertNotEqual(after_decline_a['key'], after_decline_b['key'])

        # Use real shield -> Disguise stays intact and no disguise_busted event is emitted.
        shield_table = {**table, prompt_a['key']: 'shield_yes'}
        after_shield = run_v2(payload_a, shield_table)
        self.assertNotIn('disguise_busted', [ev['kind'] for ev in after_shield['events']])

        # 2) ObservedSearch end-to-end across both hidden worlds with Disguise intact.
        observed = ObservedSearch(self.sandbox)
        controllers = [{'attack': 'charge_if_ready', 'shield': 'never'}]
        branches = [{'fast_delay': 0, 'miss_first_fast': False, 'reverse_fast_batch': False}]
        roles = [{'id': 'survive', 'priority': 1, 'outcomes': ['self_ko_win', 'timeout'], 'minimum': {'hp': 1}}]
        started = observed.start([world_a, world_b], controllers, branches, horizon=4, roles=roles)
        self.assertEqual(started['disguise_model'], 'provisional-v1')
        self.assertFalse(started['cleanup_eligible'])
        stepped = observed.step(started['search_id'], 0, 8)
        self.assertEqual(stepped['disguise_model'], 'provisional-v1')
        self.assertFalse(stepped['cleanup_eligible'])
        self.assertGreater(stepped['work'], 0)

        # 3) ObservationV2 rejects premature or duplicate disguise_busted events.
        premature = [
            {'seq': 1, 'observed_time_range': [1, 1], 'kind': 'window'},
            {'seq': 2, 'observed_time_range': [1, 1], 'kind': 'intent', 'action': 'wait_one_window'},
            {'seq': 3, 'observed_time_range': [1, 1], 'kind': 'charge_announced'},
            {'seq': 4, 'observed_time_range': [1, 1], 'kind': 'intent', 'action': 'shield_no'},
            {'seq': 5, 'observed_time_range': [1, 1], 'kind': 'disguise_busted', 'side': 0, 'move_id': 'AQUA_TAIL'},
            {'seq': 6, 'observed_time_range': [2, 2], 'kind': 'window'},
        ]
        with self.assertRaises(ValueError):
            ObservationV2.read(context, premature)

        # 4) TacticSearch supports Mimikyu and stays non-cleanup-eligible.
        tactics = TacticSearch(self.service)
        tactic_id = tactics.start(world_a)
        tactic_res = tactics.step(tactic_id, budget=4)
        self.assertEqual(tactic_res['disguise_model'], 'provisional-v1')
        self.assertFalse(tactic_res['cleanup_eligible'])
        self.assertGreaterEqual(tactic_res['coverage']['complete_scripts'], 1)

    def test_provisional_and_unexplored_results_are_excluded_from_cleanup_candidates(self):
        # 1) Low-score search & reader cleanup exclude dynamic formChange species (e.g. Mimikyu) even if scored <70.
        from unittest.mock import patch
        gm_catalog = {row['speciesId']: row for row in json.loads(self.gm.read_text(encoding='utf-8'))['pokemon']}
        gm_catalog['unown'] = {'dex': 201, 'name': 'Unown'}
        gm_catalog['mimikyu']['name'] = 'Mimikyu'
        gm_catalog['mimikyu_busted']['name'] = 'Mimikyu'
        synthetic_rows = [
            {'name': 'アンノーン', 'dex': 201, **{r: 30 for r in ('overall', 'leads', 'closers', 'switches', 'chargers', 'attackers', 'consistency')}},
            {'name': 'ミミッキュ', 'dex': 778, **{r: 50 for r in ('overall', 'leads', 'closers', 'switches', 'chargers', 'attackers', 'consistency')}},
        ]
        with patch('pvpoke_score_search.load_snapshot', return_value=('synthetic', synthetic_rows)):
            low = search_low_scores({'threshold': 70, 'exclude_favorites': False}, species_catalog=gm_catalog)
            self.assertFalse(any('Mimikyu' in q['query'] for q in low['queries']))
            self.assertTrue(any('ミミッキュ' in row['name'] and '仮仕様' in row['reason'] for row in low['manual_review']))
            cleanup = reader_cleanup_payload(gm_catalog)
            self.assertFalse(any('Mimikyu' in item['search'] for item in cleanup['items']))

        # 2) App selection & pool_diff block cleanup on provisional specs and unexplored/stale/excluded conditions.
        ratings = {
            (0, 15, 15): {s: [560, 560] for s in SHIELDS},
            (15, 0, 0): {s: [410, 410] for s in SHIELDS},
        }
        cand = {'species': 'mimikyu', 'fast': 'SHADOW_CLAW', 'charged1': 'SHADOW_SNEAK', 'charged2': 'PLAY_ROUGH'}
        with _build_zip(cand, ratings) as archive:
            sel = recommendations_from_zip(archive, cand, 'Mimikyu', 'simple')
        self.assertEqual(sel['disguise_model'], 'provisional-v1')
        self.assertFalse(sel['cleanup_eligible'])

        diff_mimikyu = build_pool_diff(sel, {
            'target_species_id': 'mimikyu', 'incoming_ivs': ['15/0/0'], 'saved_pool_ivs': ['0/15/15'],
            'needs_reevaluation': False, 'rules': {},
        })
        self.assertFalse(diff_mimikyu['cleanup_eligible'])
        self.assertIn('provisional_disguise_model', diff_mimikyu['cleanup_blocked_reasons'])

        normal_sel = {'complete': True, 'recommendations': [], 'covered_candidates': [],
                      'dominated_by': {'15/0/0': ['0/15/15']}, 'review_candidates': [],
                      'additional_candidates': [], 'excluded': 0}
        for label, extra_sel, extra_ctx, expected_reason in [
            ('super_max', normal_sel, {'rules': {'super_max_mode': 'hypothesis_1_pl52'}}, 'provisional_super_max_hypothesis'),
            ('stale', normal_sel, {'needs_reevaluation': True}, 'stale_reevaluation_needed'),
            ('excluded', {**normal_sel, 'excluded': 3}, {}, 'excluded_opponents'),
            ('incomplete', {**normal_sel, 'complete': False}, {}, 'incomplete_selection'),
            ('minior', {**normal_sel, 'minior_experimental': {'version': 'v1'}}, {'target_species_id': 'minior_meteor'}, 'provisional_minior_oracle'),
        ]:
            with self.subTest(case=label):
                diff = build_pool_diff(extra_sel, {
                    'target_species_id': extra_ctx.get('target_species_id', 'quagsire'),
                    'incoming_ivs': ['15/0/0'], 'saved_pool_ivs': ['0/15/15'],
                    'needs_reevaluation': extra_ctx.get('needs_reevaluation', False),
                    'rules': extra_ctx.get('rules', {}),
                })
                self.assertFalse(diff['cleanup_eligible'])
                self.assertIn(expected_reason, diff['cleanup_blocked_reasons'])

        clean_diff = build_pool_diff(normal_sel, {
            'target_species_id': 'quagsire', 'incoming_ivs': ['15/0/0'], 'saved_pool_ivs': ['0/15/15'],
            'needs_reevaluation': False, 'rules': {},
        })
        self.assertTrue(clean_diff['cleanup_eligible'])
        self.assertEqual(clean_diff['cleanup_blocked_reasons'], [])

        # 3) DurableSelectionBatch marks discard_safe=False when provisional Mimikyu or Super MAX hypothesis is queued.
        batch = DurableSelectionBatch(lambda *a, **kw: {}, self.root / 'batches.sqlite3')
        status = batch.start({
            'request_id': 'req_mimikyu_provisional_01',
            'meta_sha256': 'a' * 64,
            'jobs': [{
                'candidate': {'species': 'mimikyu', 'fast': 'SHADOW_CLAW', 'charged1': 'SHADOW_SNEAK', 'charged2': 'PLAY_ROUGH'},
                'ivs': '4,14,15',
            }],
        })
        self.assertFalse(status['discard_safe'])
        batch.cancel(status['batch_id'])
        worker = batch._workers.get(status['batch_id'])
        if worker is not None:
            worker.join(timeout=2)
        self.assertFalse(sel['plus_one_shield_as_primary_rank'])
        for rec in sel['recommendations']:
            apt = rec['tactical_aptitudes']
            self.assertTrue(apt['for_explanation_only'])
            self.assertFalse(apt['split_storage_by_label'])
            self.assertFalse(apt['ranked_by_mean_only'])
            self.assertFalse(apt['shield_order_verified'])
            self.assertNotIn('disguise_preserve', apt['labels'])
            self.assertNotIn('early_consume', apt['labels'])
            self.assertGreaterEqual(len(apt['labels']), 1)

    def test_tactical_evaluation_aptitude_labels_and_staged_counter_search(self):
        from pvpoke_mimikyu_tactics import classify_tactical_aptitudes

        base = battle_spec(left=0, right=1, shields=(2, 2))
        self_mim = {
            **base,
            'combatants': [_mimikyu_combatant(disguise='intact', shields=2), base['combatants'][1]],
        }
        eval_2 = self.iv_search.evaluate_disguise_tactics(self_mim, backline_shield_value=0.8)
        self.assertEqual(eval_2['target_side'], 'self')
        self.assertEqual(eval_2['disguise_model'], 'provisional-v1')
        self.assertFalse(eval_2['cleanup_eligible'])
        self.assertFalse(eval_2['plus_one_shield_used'])
        self.assertFalse(eval_2['plus_one_shield_as_primary_rank'])
        self.assertTrue(eval_2['public_observation_only'])
        self.assertFalse(eval_2['naive_average_is_live_winrate'])
        self.assertFalse(eval_2['mathematically_guaranteed_worst'])
        self.assertIn('preserve_1', eval_2['by_tactic'])
        self.assertIn('preserve_2', eval_2['by_tactic'])
        self.assertIn('conserve_backline', eval_2['by_tactic'])
        self.assertIn('dynamic', eval_2['by_tactic'])
        self.assertIn('consume_first', eval_2['by_tactic'])
        self.assertEqual(eval_2['excluded_illegal_tactics'], [])

        # Zero shields -> preserve_1, preserve_2, and conserve_backline are illegal & excluded.
        no_shield_mim = {
            **base,
            'combatants': [_mimikyu_combatant(disguise='intact', shields=0), base['combatants'][1]],
        }
        eval_0 = self.iv_search.evaluate_disguise_tactics(no_shield_mim)
        self.assertNotIn('preserve_1', eval_0['by_tactic'])
        self.assertNotIn('preserve_2', eval_0['by_tactic'])
        self.assertNotIn('conserve_backline', eval_0['by_tactic'])
        excluded_ids = {item['id'] for item in eval_0['excluded_illegal_tactics']}
        self.assertEqual(excluded_ids, {'preserve_1', 'preserve_2', 'conserve_backline'})

        # Opponent Mimikyu is evaluated with the same legal tactic comparison.
        opp_mim = {
            **base,
            'combatants': [base['combatants'][0], _mimikyu_combatant(disguise='intact', shields=1)],
        }
        opp_eval = self.iv_search.evaluate_disguise_tactics(opp_mim, target_side='opponent')
        self.assertEqual(opp_eval['target_side'], 'opponent')
        self.assertIn('preserve_1', opp_eval['by_tactic'])
        self.assertNotIn('preserve_2', opp_eval['by_tactic'])

        # Aptitude classification supports multiple non-exclusive explanatory labels.
        apt = classify_tactical_aptitudes({
            'ivs': '4/14/15',
            'by_tactic': {
                'standard': {'win': False, 'rating': 470, 'shields_used': [2, 2]},
                'consume_first': {'win': True, 'rating': 515, 'shields_used': [0, 2]},
                'preserve_1': {'win': True, 'rating': 550, 'shields_used': [1, 2]},
            },
            'focus_win': True,
            'opponent_action_dependent_wins': [{'condition': 'opponent_no_bait', 'rating': 540}],
        }, owned_ivs=('4/14/15',))
        self.assertTrue(apt['for_explanation_only'])
        self.assertFalse(apt['split_storage_by_label'])
        self.assertFalse(apt['ranked_by_mean_only'])
        self.assertTrue(apt['matches_owned_iv'])
        for expected_label in ('disguise_preserve', 'early_consume', 'matchup_specialist', 'conditional_tactic'):
            self.assertIn(expected_label, apt['labels'])

        # Staged counter search is bounded, records unexplored scope, and resumes cleanly.
        mim_lead = {
            **battle_spec(left=0, right=1, shields=(1, 1)),
            'combatants': [_mimikyu_combatant(disguise='intact', shields=1), base['combatants'][1]],
        }
        meta_targets = [
            {'combatant': {**base['combatants'][0], 'initial': {**base['combatants'][0]['initial'], 'shields': 1}}},
            {'combatant': {**base['combatants'][1], 'initial': {**base['combatants'][1]['initial'], 'shields': 1}},
             'irreplaceable_role': True},
        ]
        step1 = self.iv_search.staged_counter_search(mim_lead, meta_targets, budget=1, resume_after=0)
        self.assertFalse(step1['exhaustive'])
        self.assertTrue(step1['resumable'])
        self.assertFalse(step1['cleanup_eligible'])
        self.assertFalse(step1['overall_importance_denied_by_mimikyu_loss'])
        self.assertEqual(step1['explored_target_count'], 1)
        self.assertEqual(step1['unexplored_target_count'], 1)
        self.assertEqual(step1['next_cursor'], 1)

        self.assertIn('low_cost_disguise_breaker', step1['candidates'][0]['counter_tags'])
        step2 = self.iv_search.staged_counter_search(
            mim_lead, meta_targets, budget=1, resume_after=step1['next_cursor'],
        )
        self.assertFalse(step2['resumable'])
        self.assertEqual(step2['explored_target_count'], 1)
        self.assertEqual(step2['unexplored_target_count'], 0)
        self.assertIn('irreplaceable_role', step2['candidates'][0]['counter_tags'])

    def test_tactical_evaluation_distinguishes_timeout_and_opponent_perspective(self):
        from unittest.mock import patch
        from pvpoke_mimikyu_tactics import classify_tactical_aptitudes, evaluate_mimikyu_tactics

        base = battle_spec(left=0, right=1, shields=(1, 1))
        # 1) Mirrored real engine evaluation: self Mimikyu vs opponent Mimikyu
        self_spec = {
            **base,
            'combatants': [_mimikyu_combatant(disguise='intact', shields=1), base['combatants'][1]],
        }
        opp_spec = {
            **base,
            'combatants': [base['combatants'][1], _mimikyu_combatant(disguise='intact', shields=1)],
        }
        self_eval = evaluate_mimikyu_tactics(self.service, self_spec, target_side='self')
        opp_eval = evaluate_mimikyu_tactics(self.service, opp_spec, target_side='opponent')

        for tactic_id in ('standard', 'consume_first', 'preserve_1', 'dynamic', 'conserve_backline'):
            s_row = self_eval['by_tactic'][tactic_id]
            o_row = opp_eval['by_tactic'][tactic_id]
            self.assertEqual(s_row['target_side'], 'self')
            self.assertEqual(o_row['target_side'], 'opponent')
            self.assertEqual(s_row['win'], o_row['win'], tactic_id)
            self.assertEqual(s_row['loss'], o_row['loss'], tactic_id)
            self.assertLessEqual(abs(s_row['rating'] - o_row['rating']), 1, tactic_id)
            if o_row['win']:
                self.assertGreater(o_row['rating'], 500)
                self.assertLess(o_row['self_rating'], 500)

        self.assertEqual(
            self_eval['worst_explored_case']['tactic_id'],
            opp_eval['worst_explored_case']['tactic_id'],
        )
        self.assertEqual(
            self_eval['worst_explored_case']['win'],
            opp_eval['worst_explored_case']['win'],
        )

        # Opponent-action-dependent wins for opponent Mimikyu must only list opponent_ko_win.
        for item in opp_eval['opponent_action_dependent_wins']:
            self.assertEqual(item['outcome'], 'opponent_ko_win')
            self.assertGreater(item['rating'], 500)
            self.assertLess(item['self_rating'], 500)

        # 2) Timeout outcome with >500 HP rating must NOT count as a win on either side.
        def fake_timeout(service, payload, *, self_policy, opp_policy, bait=(True, True),
                         public_moves=True, backline_shield_value=0.0):
            # Side 0 ahead on HP (rating 620, side-1 rating 380) when testing self;
            # flipped (side-0 rating 380, side-1 rating 620) when Mimikyu is on side 1.
            mim_on_opp = payload['opponent']['species'] == 'mimikyu'
            if mim_on_opp:
                t0, t1, r = {'hp': 60, 'max_hp': 100}, {'hp': 84, 'max_hp': 100}, 380
            else:
                t0, t1, r = {'hp': 84, 'max_hp': 100}, {'hp': 60, 'max_hp': 100}, 620
            return {
                'outcome': 'timeout',
                'rating': r,
                'turns': 480,
                'shields_used': [0, 0],
                'terminal': [
                    {**t0, 'energy_points': 0, 'shields': payload['shields'][0], 'buffs': [0, 0]},
                    {**t1, 'energy_points': 0, 'shields': payload['shields'][1], 'buffs': [0, 0]},
                ],
            }

        with patch('pvpoke_mimikyu_tactics._run_policy', side_effect=fake_timeout):
            to_self = evaluate_mimikyu_tactics(self.service, self_spec, target_side='self')
            to_opp = evaluate_mimikyu_tactics(self.service, opp_spec, target_side='opponent')

        for ev in (to_self, to_opp):
            self.assertFalse(ev['standard_eval']['win'])
            self.assertFalse(ev['standard_eval']['loss'])
            self.assertTrue(ev['standard_eval']['timed_out'])
            self.assertGreater(ev['standard_eval']['rating'], 500)
            self.assertEqual(ev['opponent_action_dependent_wins'], [])
            self.assertEqual(ev['complete_info_theoretical_wins'], [])
            apt_to = classify_tactical_aptitudes(ev)
            self.assertEqual(apt_to['labels'], [])

    def test_public_moves_rule_separation_between_blind_and_open_teamsheet(self):
        from unittest.mock import patch
        from pvpoke_mimikyu_tactics import evaluate_mimikyu_tactics

        base = battle_spec(left=0, right=1, shields=(2, 2))
        self_mim = {
            **base,
            'combatants': [_mimikyu_combatant(disguise='intact', shields=2), base['combatants'][1]],
        }
        seen_public_flags = []
        orig_strategy = self.client.strategy

        def recording_strategy(kind, req):
            seen_public_flags.append((req.get('shield_policies'), req.get('public_moves')))
            return orig_strategy(kind, req)

        with patch.object(self.client, 'strategy', side_effect=recording_strategy):
            blind_eval = evaluate_mimikyu_tactics(self.service, self_mim)
            self.assertEqual(blind_eval['information_regime'], 'blind_public_observation')
            self.assertFalse(blind_eval['public_moves_used'])
            live_flags = [pm for pols, pm in seen_public_flags if pols[0].get('kind') != 'standard']
            # All live-observable tactics use public_moves=False; only theoretical_open_info uses True.
            self.assertIn(False, live_flags)
            self.assertEqual(live_flags.count(True), 1)

            seen_public_flags.clear()
            ots_eval = self.iv_search.evaluate_disguise_tactics(self_mim, open_teamsheet=True)
            self.assertEqual(ots_eval['information_regime'], 'open_teamsheet')
            self.assertTrue(ots_eval['public_moves_used'])
            self.assertTrue(all(pm for pols, pm in seen_public_flags if pols[0].get('kind') != 'standard'))

            with self.assertRaises(ValueError):
                evaluate_mimikyu_tactics(self.service, self_mim, open_teamsheet='yes')

    def test_tactical_evaluation_observation_invariance_when_unrevealed_moves_hidden(self):
        from pvpoke_mimikyu_tactics import evaluate_mimikyu_tactics

        base = battle_spec(left=0, right=1, shields=(1, 1))
        opp_with_eq = dict(base['combatants'][1])
        opp_with_sludge = {
            **opp_with_eq,
            'moves': {'fast': opp_with_eq['moves']['fast'], 'charged': [opp_with_eq['moves']['charged'][0], 'SLUDGE_BOMB']},
        }
        spec_eq = {
            **base,
            'combatants': [_mimikyu_combatant(disguise='intact', shields=1), opp_with_eq],
        }
        spec_sludge = {
            **base,
            'combatants': [_mimikyu_combatant(disguise='intact', shields=1), opp_with_sludge],
        }

        # Pre-revelation observation from self perspective must ignore secret charged moves unless public_moves=True.
        _, payload_eq = self.service._prepare(spec_eq)
        _, payload_sludge = self.service._prepare(spec_sludge)
        for public_flag, expect_equal in ((False, True), (True, False)):
            res_eq = self.client.strategy('detail', {
                'self': {**payload_eq['self']},
                'opponent': {**payload_eq['opponent']},
                'shields': [1, 1],
                'initial': [{'disguise': 'intact', 'energy_points': 80}, {'energy_points': 80}],
                'shield_policies': [{'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 0, 'disguise_mode': 'dynamic'}, {'kind': 'standard'}],
                'public_moves': public_flag,
            })
            res_sludge = self.client.strategy('detail', {
                'self': {**payload_sludge['self']},
                'opponent': {**payload_sludge['opponent']},
                'shields': [1, 1],
                'initial': [{'disguise': 'intact', 'energy_points': 80}, {'energy_points': 80}],
                'shield_policies': [{'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 0, 'disguise_mode': 'dynamic'}, {'kind': 'standard'}],
                'public_moves': public_flag,
            })
            obs_eq = res_eq['decisions'][0]['observation']
            obs_sludge = res_sludge['decisions'][0]['observation']
            self.assertEqual(obs_eq['public_moves'], public_flag)
            if expect_equal:
                self.assertEqual(obs_eq['possible_charged'], obs_sludge['possible_charged'])
            else:
                self.assertNotEqual(obs_eq['possible_charged'], obs_sludge['possible_charged'])

        # rules.open_team_sheets=True explicitly enables public_moves in evaluate_mimikyu_tactics.
        ots_spec = {**spec_eq, 'rules': {**spec_eq['rules'], 'open_team_sheets': True}}
        ev_ots = evaluate_mimikyu_tactics(self.service, ots_spec)
        self.assertEqual(ev_ots['information_regime'], 'open_teamsheet')
        self.assertTrue(ev_ots['public_moves_used'])
        self.assertTrue(ev_ots['by_tactic']['dynamic']['live_observable'])
        self.assertEqual(ev_ots['complete_info_theoretical_wins'], [])

    def test_normal_selection_integrates_disguise_iv_boundaries_when_iv_search_provided(self):
        import io
        from zipfile import ZipFile

        cand = {'species': 'mimikyu', 'fast': 'SHADOW_CLAW', 'charged1': 'SHADOW_SNEAK', 'charged2': 'PLAY_ROUGH'}
        buf = io.BytesIO()
        with ZipFile(buf, 'w') as zf:
            zf.writestr('manifest.json', json.dumps({
                'cp_cap': 1500, 'max_level': 50,
                'candidate_battle_levels': {'4/14/15': 25.0},
            }))
            zf.writestr('opponent_modes_report.csv',
                'mode,species,fast,charged1,charged2,atk,def,hp,level\n'
                'default,clodsire,POISON_STING,STONE_EDGE,EARTHQUAKE,0,15,15,30.0\n'
                'default,azumarill,BUBBLE,ICE_BEAM,PLAY_ROUGH,0,15,15,45.5\n')
            for shield in SHIELDS:
                r0 = 620 if shield == 's1' else 540
                zf.writestr(f'default_{shield}.csv',
                    'candidate,Clodsire,Azumarill,rating_gt500,rating_lt500,rating_eq500,mean_rating\n'
                    f'Mimikyu 4/14/15,{r0},450,1,1,0,500\n')
        buf.seek(0)
        with ZipFile(buf) as archive:
            # Without iv_search, normal selection must not fake verified Disguise IV boundaries.
            sel_unverified = recommendations_from_zip(archive, cand, 'Mimikyu', 'simple')
            self.assertFalse(sel_unverified['disguise_boundaries_verified'])
            self.assertEqual(sel_unverified['recommendations'][0]['disguise_boundaries']['status'], 'unavailable')
            self.assertNotIn('disguise_comparison', sel_unverified['recommendations'][0])

            # With iv_search, normal selection integrates real intact-vs-busted IV boundaries & ratings.
            sel_verified = recommendations_from_zip(archive, cand, 'Mimikyu', 'simple', iv_search=self.iv_search)
            self.assertTrue(sel_verified['disguise_boundaries_verified'])
            rec = sel_verified['recommendations'][0]
            self.assertEqual(rec['disguise_boundaries']['status'], 'complete')
            self.assertTrue(rec['disguise_boundaries']['verified'])
            self.assertIn('intact_boundary_counts', rec['disguise_boundaries'])
            self.assertIn('busted_boundary_counts', rec['disguise_boundaries'])
            self.assertIn('boundary_diff', rec['disguise_boundaries'])
            comp = rec['disguise_comparison']
            self.assertIsInstance(comp['intact_rating'], int)
            self.assertIsInstance(comp['busted_rating'], int)
            self.assertEqual(comp['rating_delta'], comp['busted_rating'] - comp['intact_rating'])
            self.assertIn('変動IV', comp['boundary_notes'])

        # Non-Mimikyu recommendations remain completely unchanged.
        quag = {'species': 'quagsire', 'fast': 'MUD_SHOT', 'charged1': 'AQUA_TAIL', 'charged2': 'STONE_EDGE'}
        with _build_zip(quag, {(0, 15, 15): {s: [560, 440] for s in SHIELDS}}) as q_arch:
            q_sel = recommendations_from_zip(q_arch, quag, 'Quagsire', 'simple', iv_search=self.iv_search)
        self.assertNotIn('disguise_boundaries_verified', q_sel)
        self.assertNotIn('disguise_comparison', q_sel['recommendations'][0])


if __name__ == '__main__':
    unittest.main()
