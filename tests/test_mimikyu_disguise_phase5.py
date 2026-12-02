"""Phase 5 tests for Disguise cache invalidation, freshness/history protection, collapsible UI/Sandbox handoff, Android contract, and +1-shield retirement."""
import json
from pathlib import Path
import io
import tempfile
import unittest
from zipfile import ZipFile

from pvpoke_app_selection import recommendations_from_zip
from pvpoke_selection_matrix import SHIELDS
from pvpoke_battle_store import BattleStore
from pvpoke_matchup_cache import cache_namespace
from pvpoke_mega import evaluate_selection_freshness
from pvpoke_mimikyu_party import (
    evaluate_future_meta_with_mimikyu,
    plus_one_shield_transition_status,
)
from pvpoke_party_core import ALL_SHIELDS
from pvpoke_selection_history import app_operation


class MimikyuPhase5Tests(unittest.TestCase):
    def test_cache_namespace_separates_disguise_versions_without_affecting_other_species(self):
        base = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1',
        )
        empty_explicit = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1', disguise_model='',
        )
        prov = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1', disguise_model='provisional-v1',
        )
        verified = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1', disguise_model='verified-v1',
        )
        # T-15: non-Disguise namespace hash is strictly unchanged (including Mega & Cup modes).
        self.assertEqual(base, empty_explicit)
        import hashlib
        mega_new = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1', mega_level=3, downscaling_mode='allow_cp_downscaling',
            cup_id='great_mega', disguise_model='',
        )
        mega_legacy = hashlib.sha256(json.dumps(
            [2, 'gm1', 'pk1', 1500, 50, 'e1', 'eng1', 3, 'allow_cp_downscaling', '', 'great_mega'],
            separators=(',', ':'),
        ).encode()).hexdigest()
        self.assertEqual(mega_new, mega_legacy)
        # T-11: Disguise versions never collide with non-Disguise or older Disguise namespaces.
        self.assertNotEqual(base, prov)
        self.assertNotEqual(prov, verified)
        self.assertNotEqual(mega_new, cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1', mega_level=3, downscaling_mode='allow_cp_downscaling',
            cup_id='great_mega', disguise_model='provisional-v1',
        ))

    def test_batch_cache_namespace_and_web_selection_context_wire_disguise_model(self):
        from contextlib import ExitStack
        from unittest.mock import Mock, patch
        import pvpoke_batch_v2 as batch_mod
        import pvpoke_web as web

        # T-11: pvpoke_batch_v2 passes disguise_model='provisional-v1' iff Mimikyu is in candidates or opponents.
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            data_dir = home / 'game_data'
            data_dir.mkdir()
            (data_dir / 'gamemaster.json').write_text('{}', encoding='utf-8')
            (data_dir / 'Pokemon.js').write_text('var cpms=[];', encoding='utf-8')
            for fname in ('candidates.csv', 'opponents.csv', 'prepared_candidates.csv', 'prepared_opponents.csv'):
                (home / fname).write_text('x\n', encoding='utf-8')

            class FakeClient:
                memory_samples = []
                def __init__(self, *a, **kw): pass
                def simulate(self, c, o, pair, **kw):
                    return [['', *[r['species'] for r in o], 'Wins', 'Losses', 'Draws', 'Average'],
                            *[ [f"{r['species']} {r['atk']}/{r['def']}/{r['hp']}", *([520] * len(o)), len(o), 0, 0, 520] for r in c ]]
                def close(self): pass

            quag = [{'species': 'quagsire', 'fast': 'MUD_SHOT', 'charged1': 'AQUA_TAIL', 'charged2': 'STONE_EDGE', 'atk': 0, 'def': 11, 'hp': 12}]
            mim = [{'species': 'mimikyu', 'fast': 'SHADOW_CLAW', 'charged1': 'SHADOW_SNEAK', 'charged2': 'PLAY_ROUGH', 'atk': 4, 'def': 14, 'hp': 15}]
            for label, c_rows, o_rows, expected_disguise in (
                ('non_mimikyu', quag, quag, ''),
                ('mimikyu_opp', quag, mim, 'provisional-v1'),
                ('mimikyu_cand', mim, quag, 'provisional-v1'),
            ):
                with self.subTest(case=label), ExitStack() as stack:
                    stack.enter_context(patch.dict(batch_mod.os.environ, {'PVP_ENGINE': 'direct', 'PVP_FORCE_RECALCULATE': '0'}))
                    stack.enter_context(patch.object(batch_mod, 'DIR', home))
                    stack.enter_context(patch.object(batch_mod, 'OUT', home / f'results_{label}'))
                    stack.enter_context(patch.object(batch_mod, 'DATA', data_dir))
                    stack.enter_context(patch.object(batch_mod, 'CAND', home / 'candidates.csv'))
                    stack.enter_context(patch.object(batch_mod, 'OPPS', home / 'opponents.csv'))
                    stack.enter_context(patch.object(batch_mod, 'calculation_version', return_value='a' * 64))
                    stack.enter_context(patch.object(batch_mod, 'prepare', return_value=({'timestamp': 't'}, c_rows, o_rows)))
                    stack.enter_context(patch.object(batch_mod.direct_backend, 'DirectMatrixClient', FakeClient))
                    stack.enter_context(patch.object(batch_mod.pvpoke_archive, 'archive_dir', return_value=home))
                    ns_spy = stack.enter_context(patch.object(batch_mod.matchup_cache, 'cache_namespace', wraps=batch_mod.matchup_cache.cache_namespace))
                    batch_mod.run(shield_set='equal')
                    self.assertEqual(ns_spy.call_args.kwargs['disguise_model'], expected_disguise)
                    run_manifest_path, = (home / f'results_{label}').glob('run_*/manifest.json')
                    run_manifest = json.loads(run_manifest_path.read_text(encoding='utf-8'))
                    if expected_disguise:
                        self.assertEqual(run_manifest.get('disguise_model'), expected_disguise)
                    else:
                        self.assertNotIn('disguise_model', run_manifest)

        # T-14 / T-15: _active_selection_context carries disguise_model without marking non-Mimikyu stale.
        ctx = web._active_selection_context()
        self.assertEqual(ctx['disguise_model'], 'provisional-v1')
        with tempfile.TemporaryDirectory() as d:
            store = BattleStore(Path(d) / 'hist.sqlite3')
            species_ids = {'mimikyu', 'quagsire'}
            app_operation(store, {
                'action': 'selection_save', 'species_id': 'quagsire', 'request_id': 'req_quag_legacy',
                'meta_sha256': ctx['meta_sha256'] or ('a' * 64),
                'calculation_version': ctx['calculation_version'] or ('b' * 64),
                'policy_version': ctx['policy_version'], 'rules_digest': ctx['rules_digest'],
                'ranking_source_date': ctx['ranking_source_date'],
                'candidates': [{'ivs': '0/11/12', 'role': 'important', 'moves': ['MUD_SHOT', 'AQUA_TAIL', 'STONE_EDGE'], 'evidence': []}],
            }, species_ids=species_ids)
            app_operation(store, {
                'action': 'selection_save', 'species_id': 'mimikyu', 'request_id': 'req_mim_legacy',
                'meta_sha256': ctx['meta_sha256'] or ('a' * 64),
                'calculation_version': ctx['calculation_version'] or ('b' * 64),
                'policy_version': ctx['policy_version'], 'rules_digest': ctx['rules_digest'],
                'ranking_source_date': ctx['ranking_source_date'],
                'candidates': [{'ivs': '4/14/15', 'role': 'important', 'moves': ['SHADOW_CLAW', 'SHADOW_SNEAK', 'PLAY_ROUGH'], 'evidence': []}],
            }, species_ids=species_ids)
            ctx_full = {**ctx, 'meta_sha256': ctx['meta_sha256'] or ('a' * 64), 'calculation_version': ctx['calculation_version'] or ('b' * 64)}
            quag_snap = app_operation(store, {'action': 'selection_latest', 'species_id': 'quagsire'}, species_ids=species_ids, current_context=ctx_full)['snapshot']
            mim_snap = app_operation(store, {'action': 'selection_latest', 'species_id': 'mimikyu'}, species_ids=species_ids, current_context=ctx_full)['snapshot']
            self.assertFalse(quag_snap['needs_reevaluation'])
            self.assertTrue(mim_snap['needs_reevaluation'])
            self.assertIn('disguise_spec_unverified', mim_snap['freshness']['reasons'])

    def test_selection_history_detects_disguise_spec_updates_and_preserves_old_records(self):
        with tempfile.TemporaryDirectory() as d:
            store = BattleStore(Path(d) / 'history.sqlite3')
            species_ids = {'mimikyu', 'quagsire'}
            saved = app_operation(store, {
                'action': 'selection_save',
                'species_id': 'mimikyu',
                'request_id': 'req_mim_save_01',
                'meta_sha256': 'a' * 64,
                'calculation_version': 'b' * 64,
                'policy_version': 'box-first-v3',
                'disguise_model': 'provisional-v1',
                'candidates': [{
                    'ivs': '4/14/15',
                    'role': 'important',
                    'moves': ['SHADOW_CLAW', 'SHADOW_SNEAK', 'PLAY_ROUGH'],
                    'evidence': ['1-1 Clodsire 勝ち'],
                }],
            }, species_ids=species_ids)
            self.assertEqual(saved['revision'], 1)

            # Same version -> fresh
            latest_fresh = app_operation(store, {'action': 'selection_latest', 'species_id': 'mimikyu'},
                                         species_ids=species_ids,
                                         current_context={
                                             'species_id': 'mimikyu',
                                             'calculation_version': 'b' * 64,
                                             'meta_sha256': 'a' * 64,
                                             'policy_version': 'box-first-v3',
                                             'disguise_model': 'provisional-v1',
                                         })
            snap_fresh = latest_fresh['snapshot']
            self.assertFalse(snap_fresh['needs_reevaluation'])
            self.assertTrue(snap_fresh['freshness']['fresh'])

            # Updated Disguise spec -> needs_reevaluation=True while preserving old snapshot read-only.
            latest_stale = app_operation(store, {'action': 'selection_latest', 'species_id': 'mimikyu'},
                                         species_ids=species_ids,
                                         current_context={
                                             'species_id': 'mimikyu',
                                             'calculation_version': 'b' * 64,
                                             'meta_sha256': 'a' * 64,
                                             'policy_version': 'box-first-v3',
                                             'disguise_model': 'verified-v1',
                                         })
            snap_stale = latest_stale['snapshot']
            self.assertTrue(snap_stale['needs_reevaluation'])
            self.assertIn('disguise_spec_changed', snap_stale['freshness']['reasons'])
            self.assertTrue(snap_stale['freshness']['old_result_preserved'])
            self.assertEqual(snap_stale['candidates'][0]['ivs'], '4/14/15')

            # Non-Mimikyu freshness without disguise_model remains unaffected (T-15).
            non_mim = evaluate_selection_freshness(
                {'species_id': 'quagsire', 'calculation_version': 'b' * 64, 'meta_sha256': 'a' * 64},
                {'species_id': 'quagsire', 'calculation_version': 'b' * 64, 'meta_sha256': 'a' * 64},
            )
            self.assertTrue(non_mim['fresh'])
            self.assertNotIn('disguise_spec', non_mim['checked_axes'])

    def test_sandbox_handoff_uses_exact_matrix_column_and_shield_condition(self):
        candidate = dict(species='quagsire', fast='MUD_SHOT', charged1='AQUA_TAIL', charged2='STONE_EDGE')
        for has_levels, species_id in ((True, 'mimikyu'), (False, 'mimikyu'), (True, 'mimikyu_busted')):
            with self.subTest(has_levels=has_levels, species_id=species_id), ZipFile(io.BytesIO(), 'w') as archive:
                manifest = dict(cp_cap=1500, max_level=50)
                if has_levels:
                    manifest['candidate_battle_levels'] = {'4/15/10': 28.5}
                archive.writestr('manifest.json', json.dumps(manifest))
                archive.writestr('opponent_modes_report.csv',
                    'mode,species,fast,charged1,charged2,atk,def,hp,level\n'
                    f'default,{species_id},ASTONISH,PLAY_ROUGH,SHADOW_SNEAK,0,15,14,25\n'
                    f'default,{species_id},SHADOW_CLAW,SHADOW_SNEAK,PLAY_ROUGH,3,12,11,25.5\n')
                for shield in SHIELDS:
                    rating = 580 if shield == 'i0y2' else 400
                    archive.writestr(f'default_{shield}.csv',
                        'candidate,Mimikyu,Mimikyu,rating_gt500,rating_lt500,rating_eq500,mean_rating\n'
                        f'Quagsire 4/15/10,400,{rating},0,0,0,400\n')
                result = recommendations_from_zip(archive, candidate, 'Quagsire', 'simple')
                row = result['recommendations'][0]
                if not has_levels or species_id == 'mimikyu_busted':
                    self.assertNotIn('sandbox_matchups', row)
                    continue
                matchup, = row['sandbox_matchups']
                self.assertEqual(matchup['shield'], 'i0y2')
                own, other = matchup['spec']['combatants']
                self.assertEqual(own['ivs'], {'attack': 4, 'defense': 15, 'hp': 10})
                self.assertEqual(own['level'], 28.5)
                self.assertEqual(own['initial']['shields'], 0)
                self.assertEqual(other, {
                    'species_id': 'mimikyu', 'ivs': {'attack': 3, 'defense': 12, 'hp': 11}, 'level': 25.5,
                    'moves': {'fast': 'SHADOW_CLAW', 'charged': ['SHADOW_SNEAK', 'PLAY_ROUGH']},
                    'initial': {'hp': 'full', 'energy': 0, 'stages': [0, 0], 'shields': 2, 'disguise': 'intact'},
                })

    def test_plus_one_shield_retirement_gate(self):
        # Transitional provisional-v1 keeps comparison-only +1-shield value (never primary rank).
        t_prov = plus_one_shield_transition_status('provisional-v1', m04_m05_m07_verified=False)
        self.assertFalse(t_prov['plus_one_shield_retired'])
        self.assertTrue(t_prov['keep_comparison_only'])
        self.assertFalse(t_prov['plus_one_shield_as_primary_rank'])

        # Once M-04/M-05/M-07 live specs are verified (or retired), +1-shield approximation is retired completely.
        t_ret = plus_one_shield_transition_status('provisional-v1', m04_m05_m07_verified=True)
        self.assertTrue(t_ret['plus_one_shield_retired'])
        self.assertFalse(t_ret['keep_comparison_only'])

        enemy_6 = ['clod', 'mim', 'azu']
        species_map = {'clod': 'clodsire', 'mim': 'mimikyu', 'azu': 'azumarill'}
        matrix = {(o, e, s): 520 for o in ('quag', 'mim', 'azu') for e in enemy_6 for s in ALL_SHIELDS}
        meta_rows = [{'id': e, 'species': species_map[e]} for e in enemy_6]
        scenario = {'id': 'builtin:mimikyu_rise', 'name': 'ミミッキュ普及', 'weights': {'mimikyu': 5.0, 'clodsire': 3.0, 'azumarill': 2.0}}

        retired_eval = evaluate_future_meta_with_mimikyu(
            ['quag', 'mim', 'azu'], meta_rows, matrix, scenario, m04_m05_m07_verified=True,
        )
        self.assertTrue(retired_eval['plus_one_shield_retired'])
        self.assertIsNone(retired_eval['comparison_only_plus_one_shield'])
        self.assertFalse(retired_eval['plus_one_shield_as_primary_rank'])

    def test_result_cache_workflow_manifest_and_fixed_81_non_mimikyu_invariance(self):
        from contextlib import ExitStack
        from unittest.mock import patch
        import pvpoke_batch_v2 as batch_mod
        import pvpoke_24_workflow as wf
        import pvpoke_result_cache as rc
        from pvpoke_direct_backend import DirectMatrixClient
        from test_battle_service import FIXTURES, GOLDEN, ROWS
        from test_iv_workflow import CANDIDATE
        from test_result_cache import make_archive

        # T-11 / T-15: ResultCache key and _validate separate Disguise without changing non-Mimikyu keys.
        cand = dict(CANDIDATE)
        ivs = [[0, 11, 12], [2, 15, 13]]
        ctx_default = rc.context(cand, ivs, 'simple', 'm' * 64, 'c' * 64, 1500, 50)
        ctx_empty = rc.context(cand, ivs, 'simple', 'm' * 64, 'c' * 64, 1500, 50, disguise_model='')
        ctx_mim = rc.context(
            {**cand, 'species': 'mimikyu'}, [[4, 14, 15]], 'simple', 'm' * 64, 'c' * 64, 1500, 50,
            disguise_model='provisional-v1',
        )
        self.assertEqual(ctx_default, ctx_empty)
        self.assertNotIn('disguise_model', ctx_default['request'])
        self.assertEqual(ctx_mim['request']['disguise_model'], 'provisional-v1')

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            zpath = home / 'cached.zip'
            make_archive(zpath, ctx_default)
            rc._validate(zpath, ctx_default['request'])
            with self.assertRaises(ValueError):
                rc._validate(zpath, {**ctx_default['request'], 'disguise_model': 'provisional-v1'})

            # batch manifest writes disguise_model only when Disguise species participate, and record_cache_stats keeps it.
            eng_m = home / 'engine_manifest.json'
            bat_m = home / 'batch_manifest.json'
            eng_m.write_text(json.dumps({
                'matchup_cache': {'enabled': True},
                'engine': {'selected': 'direct'},
                'calculation_version': 'c' * 64,
                'disguise_model': 'provisional-v1',
            }), encoding='utf-8')
            bat_m.write_text(json.dumps({'batch_mode': 'simple'}), encoding='utf-8')
            wf.record_cache_stats(eng_m, bat_m)
            self.assertEqual(json.loads(bat_m.read_text(encoding='utf-8'))['disguise_model'], 'provisional-v1')

        # T-15: After Disguise wiring, non-Mimikyu Matrix baseline (first 3x3x9=81 and full 6x6x9=324) remains identical.
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            master = work / 'gamemaster.json'
            master.write_text((FIXTURES / 'strategy_gamemaster.json').read_text(encoding='utf-8'), encoding='utf-8')
            client = DirectMatrixClient(gamemaster=master, log_dir=work)
            try:
                seen_81 = 0
                seen_324 = 0
                for a in range(3):
                    for b in range(3):
                        table = client.simulate(ROWS, ROWS, (a, b))
                        actual = [[float(row[1 + j]) for j in range(len(ROWS))] for row in table[1:]]
                        self.assertEqual(actual, GOLDEN[3 * a + b], f'pair {(a, b)} mismatch')
                        seen_81 += sum(len(r[:3]) for r in actual[:3])
                        seen_324 += sum(len(r) for r in actual)
                self.assertEqual(seen_81, 81)
                self.assertEqual(seen_324, 324)
            finally:
                client.close()


if __name__ == '__main__':
    unittest.main()
