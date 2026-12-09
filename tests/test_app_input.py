import unittest
from unittest.mock import patch

from pvpoke_app_catalog import enrich_catalog
from pvpoke_app_input import app_presets, parse_import


CANDIDATE = dict(species='quagsire', fast='MUD_SHOT', charged1='AQUA_TAIL', charged2='STONE_EDGE')
SPECIES = {
    'quagsire': {'name': 'Quagsire', 'fastMoves': ['MUD_SHOT'], 'chargedMoves': ['AQUA_TAIL', 'STONE_EDGE', 'MUD_BOMB']},
    'quagsire_shadow': {'name': 'Quagsire (Shadow)', 'fastMoves': ['MUD_SHOT'], 'chargedMoves': ['AQUA_TAIL', 'STONE_EDGE']},
    'blastoise': {'name': 'Blastoise', 'fastMoves': ['BITE'], 'chargedMoves': ['HYDRO_CANNON', 'SKULL_BASH']},
}
CATALOG = {'ready': True, 'species': SPECIES, 'presets': [{**CANDIDATE, 'name': 'ヌオー'}]}


class AppInputTests(unittest.TestCase):
    def test_pasted_command_with_japanese_preset_name(self):
        result = parse_import('個体値厳選 d\nヌオー\n0,11,12\n3/13/8\n技構成:MUD_SHOT,AQUA_TAIL,STONE_EDGE', CATALOG)
        self.assertEqual(result['candidate'], CANDIDATE)
        self.assertEqual(result['ivs'], '0,11,12\n3,13,8')
        self.assertEqual(result['batch_mode'], 'detailed')

    def test_species_outside_presets_in_existing_eight_column_csv(self):
        result = parse_import('blastoise,BITE,HYDRO_CANNON,SKULL_BASH,22.5,13,9,3\nblastoise,BITE,HYDRO_CANNON,SKULL_BASH,24,0,15,15', CATALOG)
        self.assertEqual(result['candidate']['species'], 'blastoise')
        self.assertEqual(result['ivs'], '13,9,3\n0,15,15')
        self.assertTrue(any('レベル' in x for x in result['warnings']))

    def test_command_roundtrip_with_moves_and_all_ivs(self):
        result = parse_import('個体値厳選\nquagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE\n0,11,12\n3,13,8\n2,15,13', CATALOG)
        self.assertEqual(result['candidate'], CANDIDATE)
        self.assertEqual(result['candidate_count'], 3)

    def test_seven_column_csv_and_header_csv(self):
        rows = ['quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE,0,11,12',
                'species,fast,charged1,charged2,level,atk,def,hp,cp\nquagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE,25,0,11,12,1499']
        for text in rows:
            with self.subTest(text=text):
                r = parse_import(text, CATALOG)
                self.assertEqual(r['candidate'], CANDIDATE)
                self.assertEqual(r['ivs'], '0,11,12')

    def test_fullwidth_voice_input_and_duplicate_notice(self):
        r = parse_import('個体値リスト\n# Quagsire\n０，１１，１２\n0,11,12\n3,13,8 2,15,13', CATALOG)
        self.assertEqual(r['candidate_count'], 3)
        self.assertTrue(any('重複' in x for x in r['warnings']))

    def test_important_iv_only_input_keeps_explicit_current_moves(self):
        r = parse_import('重要個体値\n0,11,12\n2,15,13', CATALOG, CANDIDATE)
        self.assertEqual(r['candidate'], CANDIDATE)
        self.assertEqual(len(r['warnings']), 2)

    def test_mega_third_move_survives_current_and_registered_input(self):
        sid = 'clefable_mega'
        candidate = dict(species=sid, fast='FAIRY_WIND', charged1='MOONBLAST', charged2='METEOR_MASH')
        catalog = {'species': {sid: {'fastMoves': ['FAIRY_WIND'], 'chargedMoves': ['MOONBLAST', 'METEOR_MASH'],
                                     'tags': ['mega'], 'extraChargedMoves': ['MOONBLAST_PLUS']}}}
        for charged3 in ('MOONBLAST_PLUS', ''):
            with self.subTest(charged3=charged3):
                configured = dict(candidate, charged3=charged3)
                self.assertEqual(parse_import('0,11,12', catalog, configured)['candidate'], configured)
                named = parse_import(f'# {sid}\n0,11,12', catalog, registered_movesets={sid: [configured]})
                self.assertEqual(named['candidate'], configured)

    def test_unknown_species_still_fail(self):
        with self.assertRaises(ValueError):
            parse_import('UnknownMon\n0,11,12', CATALOG)

    def test_mixed_species_csv_are_separate_jobs(self):
        r = parse_import('quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE,0,11,12\nblastoise,BITE,HYDRO_CANNON,SKULL_BASH,0,15,15', CATALOG)
        self.assertEqual(r['group_count'], 2)
        self.assertEqual([x['ivs'] for x in r['jobs']], ['0,11,12', '0,15,15'])
        self.assertNotIn('candidate', r)

    def test_mixed_moves_and_bad_ivs_fail(self):
        for text in ['quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE\n0,16,12',
                     'blastoise,MUD_SHOT,AQUA_TAIL,STONE_EDGE\n0,11,12',
                     'quagsire,MUD_SHOT,AQUA_TAIL,AQUA_TAIL\n0,11,12']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_import(text, CATALOG)

    def test_distinct_moves_are_separate_jobs(self):
        r = parse_import('quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE,0,11,12\nquagsire,MUD_SHOT,AQUA_TAIL,MUD_BOMB,3,13,8', CATALOG)
        self.assertEqual(r['group_count'], 2)
        self.assertEqual([x['candidate']['charged2'] for x in r['jobs']], ['STONE_EDGE', 'MUD_BOMB'])

    def test_ambiguous_preset_moves_require_explicit_selection(self):
        catalog = {**CATALOG, 'app_presets': [CANDIDATE, {**CANDIDATE, 'charged2': 'MUD_BOMB'}]}
        with self.assertRaisesRegex(ValueError, '技構成を指定'):
            parse_import('quagsire\n0,11,12', catalog)

    def test_deino_uses_saved_enabled_moves_without_verified_recommendation(self):
        deino = {'name': 'Deino', 'name_ja': 'モノズ', 'aliases': ['モノズ'],
                 'fastMoves': ['DRAGON_BREATH'],
                 'chargedMoves': ['BODY_SLAM', 'DARK_PULSE', 'CRUNCH']}
        catalog = {'species': {'deino': deino}, 'presets': []}
        registered = {'deino': [
            {'species': 'deino', 'fast': 'DRAGON_BREATH',
             'charged1': 'BODY_SLAM', 'charged2': 'DARK_PULSE', 'enabled': False},
            {'species': 'deino', 'fast': 'DRAGON_BREATH',
             'charged1': 'BODY_SLAM', 'charged2': 'CRUNCH', 'enabled': True},
            {'species': 'deino', 'fast': 'DRAGON_BREATH',
             'charged1': 'DARK_PULSE', 'charged2': 'CRUNCH', 'enabled': True},
        ]}
        with self.assertRaisesRegex(ValueError, '検証済みの推奨技がありません'):
            parse_import('個体値厳選\n# モノズ\n0,11,12', catalog)
        result = parse_import('個体値厳選\n# モノズ\n0,11,12', catalog,
                              registered_movesets=registered)
        self.assertEqual(result['candidate'], {
            'species': 'deino', 'fast': 'DRAGON_BREATH',
            'charged1': 'BODY_SLAM', 'charged2': 'CRUNCH'})
        self.assertIn('ポケモンごとの厳選設定', result['moves_source'])
        self.assertEqual(result['ivs'], '0,11,12')
        self.assertEqual(result['candidate_count'], 1)
        # Even with catalog defaults, the user's selected configuration wins.
        preferred = {**catalog, 'species': {'deino': {
            **deino, 'default_moves': {'fast': 'DRAGON_BREATH',
                                      'charged1': 'BODY_SLAM', 'charged2': 'DARK_PULSE'}}}}
        selected = parse_import('# モノズ\n0,11,12', preferred,
                                registered_movesets=registered)
        self.assertEqual(selected['candidate']['charged2'], 'CRUNCH')

    def test_saved_moveset_import_keeps_explicit_choice_and_rejects_invalid(self):
        deino = {'name': 'Deino', 'name_ja': 'モノズ', 'aliases': ['モノズ'],
                 'fastMoves': ['DRAGON_BREATH'],
                 'chargedMoves': ['BODY_SLAM', 'DARK_PULSE', 'CRUNCH']}
        catalog = {'species': {'deino': deino}, 'presets': []}
        selected = {'deino': [{'species': 'deino', 'fast': 'DRAGON_BREATH',
                               'charged1': 'BODY_SLAM', 'charged2': 'CRUNCH'}]}
        explicit = parse_import('# モノズ\nDRAGON_BREATH,BODY_SLAM,DARK_PULSE\n0,11,12',
                                catalog, registered_movesets=selected)
        self.assertEqual(explicit['candidate']['charged2'], 'DARK_PULSE')
        # Disabled configurations do not bypass missing recommendations.
        with self.assertRaisesRegex(ValueError, '検証済みの推奨技がありません'):
            parse_import('# モノズ\n0,11,12', catalog,
                         registered_movesets={'deino': [{**selected['deino'][0], 'enabled': False}]})
        for invalid in (
            {'deino': [{**selected['deino'][0], 'fast': 'NOT_A_MOVE'}]},
            {'deino': [{**selected['deino'][0], 'species': 'wrong_species'}]},
            {'deino': 'not-a-list'},
        ):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, '登録技構成'):
                parse_import('# モノズ\n0,11,12', catalog, registered_movesets=invalid)
        with self.assertRaisesRegex(ValueError, '登録技構成'):
            parse_import('# モノズ\n0,11,12', catalog, registered_movesets=['bad'])

    def test_saved_movesets_preserve_mixed_species_separation(self):
        species = {'quagsire': SPECIES['quagsire'],
                   'deino': {'name': 'Deino', 'name_ja': 'モノズ', 'aliases': ['モノズ'],
                             'fastMoves': ['DRAGON_BREATH'], 'chargedMoves': ['BODY_SLAM', 'CRUNCH']}}
        chosen = {'deino': [{'species': 'deino', 'fast': 'DRAGON_BREATH',
                             'charged1': 'BODY_SLAM', 'charged2': 'CRUNCH'}]}
        result = parse_import('# モノズ\n0,11,12\n# quagsire\n2,13,14',
                              {'species': species, 'presets': [CANDIDATE]},
                              registered_movesets=chosen)
        self.assertEqual(result['group_count'], 2)
        self.assertEqual([job['candidate']['species'] for job in result['jobs']],
                         ['deino', 'quagsire'])
        self.assertEqual([job['ivs'] for job in result['jobs']], ['0,11,12', '2,13,14'])

    def test_export_shadow_suffix_preserved(self):
        r = parse_import('quagsire_shadow-shadow,MUD_SHOT,AQUA_TAIL,STONE_EDGE,25,0,11,12', CATALOG)
        self.assertEqual(r['candidate']['species'], 'quagsire_shadow')

    def test_meta_presets_include_all_valid_distinct_move_sets(self):
        meta = ('quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE\n'
                'quagsire,MUD_SHOT,AQUA_TAIL,MUD_BOMB\n'
                'quagsire_shadow-shadow,MUD_SHOT,AQUA_TAIL,STONE_EDGE\n'
                'blastoise,BITE,HYDRO_CANNON,SKULL_BASH\n'
                'blastoise,WRONG,HYDRO_CANNON,SKULL_BASH\n')
        rows = app_presets(SPECIES, CATALOG['presets'], meta)
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({r['key'] for r in rows}), 4)
        self.assertEqual(rows[0]['name'], 'ヌオー')
        self.assertEqual(sum(r['species'] == 'quagsire' for r in rows), 2)

    def test_minior_generic_japanese_name_uses_meteor_and_validated_default_moves(self):
        species = {
            'minior_meteor': {'dex': 774, 'name': 'Minior (Meteor)',
                'fastMoves': ['ROLLOUT', 'TAKE_DOWN'],
                'chargedMoves': ['POWER_GEM', 'ANCIENT_POWER', 'ACROBATICS']},
            'minior_core': {'dex': 774, 'name': 'Minior (Core)',
                'fastMoves': ['ROLLOUT', 'TAKE_DOWN'],
                'chargedMoves': ['POWER_GEM', 'ANCIENT_POWER', 'ACROBATICS']},
        }
        payload = {sid: dict(p) for sid, p in species.items()}
        with patch.dict('pvpoke_app_catalog.NAMES_JA', {774: 'メテノ'}):
            enrich_catalog(payload, species)
        self.assertIn('メテノ', payload['minior_meteor']['aliases'])
        self.assertNotIn('メテノ', payload['minior_core']['aliases'])
        self.assertEqual(payload['minior_meteor']['name_ja'], 'メテノ (流星)')
        self.assertEqual(payload['minior_core']['name_ja'], 'メテノ (コア)')

        # An ambiguously named old preset must not redirect to Core.
        payload['minior_core']['aliases'].append('メテノ')
        catalog = {'species': payload, 'presets': [
            {'species': 'minior_core', 'name': 'メテノ',
             'fast': 'ROLLOUT', 'charged1': 'POWER_GEM', 'charged2': 'ACROBATICS'}]}
        for name in ('メテノ', 'Minior', 'メテノ (流星)'):
            with self.subTest(name=name):
                result = parse_import('個体値厳選\n#' + name + '\n0,11,12', catalog)
                self.assertEqual(result['candidate']['species'], 'minior_meteor')
                self.assertEqual(result['candidate_count'], 1)
                chosen = result['candidate']
                self.assertIn(chosen['fast'], species['minior_meteor']['fastMoves'])
                self.assertIn(chosen['charged1'], species['minior_meteor']['chargedMoves'])
                self.assertIn(chosen['charged2'], species['minior_meteor']['chargedMoves'])

        explicit = parse_import('#メテノ (コア)\nROLLOUT,POWER_GEM,ACROBATICS\n0,11,12', catalog)
        self.assertEqual(explicit['candidate']['species'], 'minior_meteor')
        self.assertTrue(any('コア' in w and '流星' in w for w in explicit['warnings']))

        # GO reader exports a form-labelled *inventory* Pokémon, while PvP
        # battle always starts Minior in its Meteor form.
        for name in ('メテノ（コア）', 'メテノ (コア)', 'Minior (Core)'):
            with self.subTest(name=name):
                output = parse_import('#' + name + '\n0,11,12', catalog)
                self.assertEqual(output['candidate']['species'], 'minior_meteor')
                self.assertEqual(output['candidate']['fast'], 'ROLLOUT')
                self.assertEqual(output['candidate']['charged1'], 'POWER_GEM')
                self.assertTrue(any('流星' in w for w in output['warnings']))


    def test_other_ambiguous_forms_are_not_auto_guessed(self):
        species = {
            'zigzagoon': {'name': 'Zigzagoon', 'aliases': ['ジグザグマ'],
                'fastMoves': ['TACKLE'], 'chargedMoves': ['DIG', 'BODY_SLAM']},
            'zigzagoon_galarian': {'name': 'Zigzagoon (Galarian)', 'aliases': ['ジグザグマ'],
                'fastMoves': ['TACKLE'], 'chargedMoves': ['DIG', 'BODY_SLAM']},
        }
        with self.assertRaisesRegex(ValueError, '種名・フォルムを特定できません'):
            parse_import('#ジグザグマ\n0,11,12', {'species': species, 'presets': []})

    def test_unranked_pre_evolution_filtered_while_ranked_evolution_and_mega_stay(self):
        species = {
            'pidgey': {'name': 'Pidgey', 'name_ja': 'ポッポ', 'aliases': ['ポッポ'],
                       'fastMoves': ['QUICK_ATTACK'], 'chargedMoves': ['AERIAL_ACE', 'AIR_CUTTER'],
                       'family': {'evolutions': ['pidgeotto', 'pidgeot']}},
            'pidgeotto': {'name': 'Pidgeotto', 'name_ja': 'ピジョン', 'aliases': ['ピジョン'],
                          'fastMoves': ['WING_ATTACK'], 'chargedMoves': ['AERIAL_ACE', 'TWISTER'],
                          'family': {'evolutions': ['pidgeot']}},
            'pidgeot': {'name': 'Pidgeot', 'name_ja': 'ピジョット', 'aliases': ['ピジョット'],
                        'fastMoves': ['GUST'], 'chargedMoves': ['TWISTER', 'BRAVE_BIRD'],
                        'default_moves': {'fast': 'GUST', 'charged1': 'TWISTER', 'charged2': 'BRAVE_BIRD'}},
            'pidgeot_mega': {'name': 'Pidgeot (Mega)', 'name_ja': 'ピジョット(メガ)', 'aliases': ['ピジョット(メガ)'],
                             'tags': ['mega'], 'fastMoves': ['GUST'], 'chargedMoves': ['TWISTER', 'BRAVE_BIRD']},
            'standalone_unranked': {'name': 'Standalone', 'name_ja': '単体未掲載', 'aliases': ['単体未掲載'],
                                    'fastMoves': ['TACKLE'], 'chargedMoves': ['BODY_SLAM', 'HYPER_BEAM'],
                                    'default_moves': {'fast': 'TACKLE', 'charged1': 'BODY_SLAM', 'charged2': 'HYPER_BEAM'}},
            'low_ordinary': {'name': 'LowOrdinary', 'name_ja': '非メガ低スコア', 'aliases': ['非メガ低スコア'],
                             'fastMoves': ['TACKLE'], 'chargedMoves': ['BODY_SLAM', 'HYPER_BEAM'],
                             'default_moves': {'fast': 'TACKLE', 'charged1': 'BODY_SLAM', 'charged2': 'HYPER_BEAM'}},
        }
        rankings = ({'pidgeotto': 66.9, 'pidgeot': 82.0, 'low_ordinary': 55.0},
                    {'pidgeotto': 67.6, 'pidgeot': 82.7, 'pidgeot_mega': 69.3, 'low_ordinary': 60.0})
        catalog = {'species': species, 'presets': []}

        res = parse_import('# ポッポ\n0,15,14 CP123 | ポッポ', catalog, rankings=rankings)
        job_species = [j['candidate']['species'] for j in res['jobs']]
        self.assertEqual(job_species, ['pidgeot', 'pidgeot_mega'])
        self.assertNotIn('pidgey', job_species)
        self.assertNotIn('pidgeotto', job_species)
        self.assertEqual(res['jobs'][0]['selection_basis'], '通常GL 82点')
        self.assertEqual(res['jobs'][1]['selection_basis'], '通常形態 82点（メガGL対象）')
        self.assertEqual(res['excluded_pre_evolutions'], ['ピジョン（70点未満）', 'ポッポ（ランキング外）'])

        # Standalone unranked without evolutions still fails closed (kept).
        kept = parse_import('# 単体未掲載\n0,15,14 CP500 | 単体未掲載', catalog, rankings=rankings)
        self.assertEqual([j['candidate']['species'] for j in kept['jobs']], ['standalone_unranked'])

        # Non-Mega < 70 must be excluded even when mega_gl map has no entry for it.
        with self.assertRaisesRegex(ValueError, 'ランキング判定で計算対象がありません'):
            parse_import('# 非メガ低スコア\n0,15,14 CP500 | 非メガ低スコア', catalog, rankings=rankings)

        # All-species mode still keeps Pidgey when explicitly requested.
        all_res = parse_import('# ポッポ\n0,15,14 CP123 | ポッポ', catalog, rankings=rankings, all_species_mode=True)
        self.assertIn('pidgey', [j['candidate']['species'] for j in all_res['jobs']])


if __name__ == '__main__':
    unittest.main()
