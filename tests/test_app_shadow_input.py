"""Pasted shadow headings preserve species, forms and every supplied IV."""
import unittest

from pvpoke_app_catalog import enrich_catalog
from pvpoke_app_defaults import GL_MOVES
from pvpoke_app_input import parse_import


IVS = ('15,11,11\n7,11,14\n15,13,10\n14,11,10\n8,14,8\n7,13,8\n'
       '2,10,10\n3,4,14\n5,4,11\n6,5,6\n5,0,5\n3,0,6')
MOVES = 'BITE,CRUNCH,POISON_FANG'


def catalog():
    raw, payload = {}, {}
    for base, dex in (('carvanha', 318), ('sharpedo', 319), ('muk', 89)):
        for form in ('', '_shadow') if base != 'muk' else ('', '_alolan', '_alolan_shadow'):
            sid = base + form
            moves = GL_MOVES.get(sid, ['BITE', 'CRUNCH', 'POISON_FANG'])
            raw[sid] = {'dex': dex}
            suffix = ' (Alolan)' if 'alolan' in form else ''
            suffix += ' (Shadow)' if 'shadow' in form else ''
            payload[sid] = {'name': base.capitalize() + suffix,
                            'fastMoves': [moves[0]], 'chargedMoves': list(moves[1:])}
    enrich_catalog(payload, raw)
    return {'species': payload}


class ShadowInputTests(unittest.TestCase):
    def test_user_heading_all_12_ivs_go_to_both_shadow_species(self):
        for heading in ('キバニア (シャドウ) サメハダー (シャドウ)',
                        'シャドウキバニア シャドウサメハダー',
                        'キバニア(シャドウ) サメハダー(シャドウ)',
                        'キバニア （シャドウ） サメハダー（シャドウ）',
                        'キバニア　（シャドウ）　シャドウサメハダー'):
            with self.subTest(heading=heading):
                result = parse_import('個体値厳選\n\n# ' + heading + '\n' + MOVES + '\n\n' + IVS, catalog())
                self.assertEqual([j['candidate']['species'] for j in result['jobs']],
                                 ['carvanha_shadow', 'sharpedo_shadow'])
                self.assertEqual(result['total_candidate_count'], 24)
                self.assertTrue(all(j['candidate_count'] == 12 and j['ivs'] == IVS
                                    for j in result['jobs']))

    def test_plain_and_shadow_do_not_merge(self):
        result = parse_import('# キバニア キバニア (シャドウ)\n' + MOVES + '\n1,2,3', catalog())
        self.assertEqual([j['candidate']['species'] for j in result['jobs']],
                         ['carvanha', 'carvanha_shadow'])

    def test_bare_japanese_and_existing_english_or_id_forms(self):
        for name in ('キバニア (シャドウ)', 'キバニア（シャドウ）',
                     'シャドウキバニア', 'shadow キバニア', 'キバニア shadow',
                     'Carvanha (Shadow)', 'carvanha_shadow', 'carvanha_shadow-shadow'):
            with self.subTest(name=name):
                result = parse_import(name + '\n' + MOVES + '\n1,2,3', catalog())
                self.assertEqual(result['candidate']['species'], 'carvanha_shadow')

    def test_regional_shadow_keeps_region(self):
        for name in ('アローラベトベトン (シャドウ)', 'ベトベトン(アローラ)(シャドウ)',
                     'シャドウアローラベトベトン'):
            with self.subTest(name=name):
                result = parse_import('# ' + name + '\n1,2,3', catalog())
                self.assertEqual(result['candidate']['species'], 'muk_alolan_shadow')

    def test_mixed_statuses_with_identical_cp_and_ivs_stay_distinct(self):
        result = parse_import('# キバニア\n1,2,3 CP100 | carvanha | normal\n'
                              '1,2,3 CP100 | carvanha | purified\n'
                              '# シャドウキバニア\n1,2,3 CP100 | carvanha_shadow | shadow',
                              catalog(), all_species_mode=True)
        by_species = {j['candidate']['species']: j for j in result['jobs']}
        normal = by_species['carvanha']
        self.assertEqual(normal['candidate_count'], 1)
        self.assertEqual([r['pokemon_status'] for r in normal['source_records']], ['normal', 'purified'])
        self.assertTrue(normal['source_records'][0]['search_string'].endswith('&cp100&!shadow&!purified'))
        self.assertTrue(normal['source_records'][1]['search_string'].endswith('&cp100&purified'))
        shadow, = by_species['carvanha_shadow']['source_records']
        self.assertEqual(shadow['pokemon_status'], 'shadow')
        self.assertIn('&shadow&cp100', shadow['search_string'])

    def test_contradictory_or_unknown_explicit_status_is_rejected(self):
        for annotation in ('carvanha | shadow', 'carvanha_shadow | purified', 'carvanha | unknown', 'carvanha |'):
            with self.subTest(annotation=annotation), self.assertRaisesRegex(ValueError, '区分'):
                parse_import('# キバニア\n1,2,3 CP100 | ' + annotation, catalog(), all_species_mode=True)

    def test_tallest_metadata_survives_duplicates_and_legacy_status(self):
        text = ('# Carvanha\n1/2/3 CP1500 | carvanha | normal\n'
                '1/2/3 CP1501 | carvanha | | tallest\n'
                '1/2/3 CP1501 | carvanha')
        data = parse_import(text, catalog(), all_species_mode=True)
        original = next(job for job in data['jobs'] if job['candidate']['species'] == 'carvanha')
        by_cp = {row['cp']: row for row in original['source_records']}
        self.assertEqual(original['candidate_count'], 1)
        self.assertEqual(by_cp[1500]['pokemon_status'], 'normal')
        self.assertNotIn('tallest', by_cp[1500])
        self.assertNotIn('pokemon_status', by_cp[1501])
        self.assertEqual(data['tallest_records'], [by_cp[1501]])
        self.assertTrue(by_cp[1501]['tallest'])
        self.assertIn('&cp1501', by_cp[1501]['search_string'])

    def test_tallest_is_returned_when_ranking_excludes_all_jobs(self):
        data = parse_import('# Carvanha\n1,2,3 CP1501 | carvanha | normal | tallest',
                            catalog(), rankings=({'carvanha': 40}, {'carvanha': 45}))
        self.assertEqual(data['jobs'], [])
        self.assertEqual([record['cp'] for record in data['tallest_records']], [1501])

    def test_unrecognized_shadow_annotation_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_import('# キバニア (シャドウ不明)\n1,2,3', catalog())

    def test_missing_recommended_moves_asks_for_moves_after_resolving_name(self):
        for name in ('キバニア (シャドウ)', 'シャドウキバニア'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, '推奨技がありません'):
                parse_import('# ' + name + '\n' + IVS, catalog())


if __name__ == '__main__':
    unittest.main()
