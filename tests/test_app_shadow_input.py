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

    def test_tallest_is_advisory_not_a_regular_candidate_and_protects_overlapping_cp(self):
        result = parse_import(
            "# キバニア\n1,2,3 CP100 | carvanha | normal | TALLEST\n"
            "7,8,9 CP100 | carvanha | purified\n"
            "4,5,6 CP101 | carvanha | normal\n"
            "# ベトベトン\n1,2,3 CP100 | muk | normal\n"
            "# キバニア\n9,9,9",
            catalog(), all_species_mode=True)
        self.assertEqual(result["tallest_records"], [
            {"ivs": "1/2/3", "cp": 100, "species": "carvanha",
             "pokemon_status": "normal", "tallest": True}])
        self.assertEqual({j["candidate"]["species"]: j["ivs"] for j in result["jobs"]},
                         {"carvanha": "4,5,6", "muk": "1,2,3"})
        self.assertEqual({j["candidate"]["species"]: [r["cp"] for r in j["source_records"]]
                          for j in result["jobs"]}, {"carvanha": [101], "muk": [100]})
        self.assertTrue(any("元の種とCPがない" in warning for warning in result["warnings"]))
        self.assertTrue(any("通常の読み取り1件を保留" in warning for warning in result["warnings"]))
        self.assertEqual(result["tallest_review_records"], [
            {"ivs": "7/8/9", "cp": 100, "species": "carvanha", "pokemon_status": "purified"}])

    def test_only_tallest_never_enters_generic_automation_and_bad_status_still_fails(self):
        result = parse_import("# キバニア\n1,2,3 CP1501 | carvanha | TALLEST",
                              catalog(), all_species_mode=True)
        self.assertEqual(result["jobs"], [])
        self.assertEqual(result["tallest_records"][0]["cp"], 1501)
        with self.assertRaisesRegex(ValueError, "区分"):
            parse_import("# キバニア\n1,2,3 CP100 | carvanha | unknown | tallest",
                         catalog(), all_species_mode=True)

    def test_contradictory_or_unknown_explicit_status_is_rejected(self):
        for annotation in ('carvanha | shadow', 'carvanha_shadow | purified', 'carvanha | unknown', 'carvanha |'):
            with self.subTest(annotation=annotation), self.assertRaisesRegex(ValueError, '区分'):
                parse_import('# キバニア\n1,2,3 CP100 | ' + annotation, catalog(), all_species_mode=True)

    def test_unrecognized_shadow_annotation_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_import('# キバニア (シャドウ不明)\n1,2,3', catalog())

    def test_missing_recommended_moves_asks_for_moves_after_resolving_name(self):
        for name in ('キバニア (シャドウ)', 'シャドウキバニア'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, '推奨技がありません'):
                parse_import('# ' + name + '\n' + IVS, catalog())


if __name__ == '__main__':
    unittest.main()
