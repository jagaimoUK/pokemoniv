"""Shared reader-export/import contract, without running battles or guessing moves."""
import csv
import os
from pathlib import Path
import unittest

from pvpoke_app_catalog import enrich_catalog
from pvpoke_app_input import parse_import

FIXTURE = Path(__file__).resolve().parents[1] / 'contracts' / 'iv-text-v1.tsv'


def sample_catalog():
    raw, payload = {}, {}
    # Moves are test-only inputs. They deliberately do not claim PvPoke defaults
    # for Carvanha, which has no default in the current production snapshot.
    for base, dex, name in [('carvanha', 318, 'Carvanha'), ('sharpedo', 319, 'Sharpedo'),
                            ('raticate', 20, 'Raticate'),
                            ('raticate_alolan', 20, 'Raticate (Alolan)')]:
        for suffix in ('', '_shadow'):
            sid = base + suffix
            raw[sid] = {'dex': dex}
            payload[sid] = {'name': name + (' (Shadow)' if suffix else ''),
                            'fastMoves': ['BITE'], 'chargedMoves': ['CRUNCH', 'POISON_FANG'],
                            'default_moves': {'fast': 'BITE', 'charged1': 'CRUNCH', 'charged2': 'POISON_FANG'}}
    for sid, name in [('minior_meteor', 'Minior (Meteor)'),
                      ('minior_core', 'Minior (Core)')]:
        raw[sid] = {'dex': 774}
        payload[sid] = {
            'name': name, 'fastMoves': ['ROLLOUT'],
            'chargedMoves': ['POWER_GEM', 'ACROBATICS'],
            'default_moves': {'fast': 'ROLLOUT', 'charged1': 'POWER_GEM',
                              'charged2': 'ACROBATICS'},
        }
    for sid, name in [('oinkologne', 'Oinkologne'), ('oinkologne_female', 'Oinkologne (Female)')]:
        raw[sid] = {'dex': 916}
        payload[sid] = {'name': name, 'fastMoves': ['TAKE_DOWN'],
                        'chargedMoves': ['BODY_SLAM', 'TRAILBLAZE']}
    enrich_catalog(payload, raw)
    return {'species': payload}


class IvTextContractTests(unittest.TestCase):
    def setUp(self):
        self.catalog = sample_catalog()

    def test_shared_export_examples_and_legacy_input_produce_identical_jobs(self):
        with FIXTURE.open(encoding='utf-8', newline='') as stream:
            for case in csv.DictReader(stream, delimiter='\t'):
                ivs = case['ivs'].replace('|', '\n')
                heading = case['canonical_heading']
                modern = '# ' + heading + '\n' + ivs
                export_dir = os.environ.get('IV_READER_EXPORT_DIR')
                if export_dir:
                    modern = (Path(export_dir) / (case['case'] + '.txt')).read_text(encoding='utf-8')
                self.assertTrue(modern.startswith('# ' + heading + '\n'))
                legacy = '個体値厳選\n\n# ' + case['stored_targets'].replace('|', ' ') + '\n' + ivs
                for text in (modern, legacy):
                    with self.subTest(case=case['case'], text=text):
                        result = parse_import(text, self.catalog)
                        self.assertEqual([j['candidate']['species'] for j in result['jobs']],
                                         case['species_ids'].split('|'))
                        self.assertEqual(result['batch_mode'], 'simple' if text == legacy else None)
                        self.assertTrue(all(j['ivs'] == ivs for j in result['jobs']))

    def test_reader_source_expands_to_reachable_mega_and_keeps_observation(self):
        ids = ['cleffa', 'clefairy', 'clefable', 'clefable_mega', 'clefable_shadow']
        species = {}
        for sid, parent in zip(ids, (None, 'cleffa', 'clefairy', None, None)):
            species[sid] = {'name': sid, 'family': {'parent': parent},
                            'fastMoves': ['CHARM'], 'chargedMoves': ['METEOR_MASH', 'MOONBLAST']}
        catalog = {'species': species}
        rankings = ({'cleffa': 21, 'clefairy': 40, 'clefable': 67},
                    {'cleffa': 32, 'clefairy': 70, 'clefable': 69})
        observed = '# cleffa\n0,14,15 CP350 | cleffa'
        ranked = parse_import(observed, catalog, rankings=rankings)
        self.assertEqual([j['candidate']['species'] for j in ranked['jobs']], ['clefairy', 'clefable_mega'])
        mega = ranked['jobs'][1]
        self.assertTrue(mega['reader_mega'])
        self.assertEqual((mega['source_records'][0]['species'], mega['source_records'][0]['cp']), ('cleffa', 350))
        self.assertIsNone(ranked['batch_mode'])
        all_species = parse_import('個体値厳選\n' + observed, catalog, rankings=rankings, all_species_mode=True)
        self.assertEqual([j['candidate']['species'] for j in all_species['jobs']], ids[:-1])
        shadow = parse_import('# clefable_shadow\n0,14,15 CP350 | clefable_shadow', catalog, rankings=rankings)
        self.assertEqual([j['candidate']['species'] for j in shadow['jobs']], ['clefable_shadow'])
        with self.assertRaisesRegex(ValueError, '指定メガ形態へ進化できません'):
            parse_import('# clefable_mega\n0,14,15 CP350 | clefable_shadow', catalog, rankings=rankings)

    def test_quota_import_allows_sub70_override_without_allowing_unrelated_low_forms(self):
        observed = '# carvanha\n1,12,13 CP300 | carvanha'
        self.catalog['species']['sharpedo']['family'] = {'parent':'carvanha'}
        rankings = ({'carvanha': 44, 'sharpedo': 61}, {'carvanha': 49, 'sharpedo': 64})
        with self.assertRaises(ValueError):
            parse_import(observed, self.catalog, rankings=rankings)
        parsed = parse_import(observed, self.catalog, rankings=rankings,
                              ranking_quota={'overrides': {'sharpedo': 2}})
        self.assertEqual([j['candidate']['species'] for j in parsed['jobs']], ['sharpedo'])
        parsed = parse_import(observed, self.catalog, rankings=rankings,
                              ranking_quota={'bands': [[0, 1]]})
        self.assertEqual([j['candidate']['species'] for j in parsed['jobs']], ['carvanha','sharpedo'])

    def test_pinned_rankings_keep_mega_clefable_even_without_mega_score(self):
        from pvpoke_app_input import load_gl_import_rankings
        normal, mega = load_gl_import_rankings()
        self.assertGreaterEqual(normal['clefable'], 70)
        self.assertGreaterEqual(mega['clefable'], 70)
        self.assertNotIn('clefable_mega', mega)

    def test_mega_level_catalog_defaults_use_upstream_tags_and_official_override(self):
        tags = {
            'clefable': [],
            'clefable_mega': ['mega', 'supermega'],
            'manectric_mega': ['mega'],
            'altaria_mega': ['mega'],
        }
        raw = {sid: {'tags': values} for sid, values in tags.items()}
        payload = {sid: {'tags': values.copy()} for sid, values in tags.items()}
        enrich_catalog(payload, raw)
        self.assertNotIn('default_mega_level', payload['clefable'])
        self.assertEqual(payload['clefable_mega']['default_mega_level'], 4)
        self.assertEqual(payload['manectric_mega']['default_mega_level'], 4)
        self.assertEqual(payload['altaria_mega']['default_mega_level'], 3)
        self.assertEqual(payload['manectric_mega']['tags'], ['mega'])

    def test_oinkologne_reader_source_cp_and_gender_are_preserved(self):
        parsed = parse_import(
            '# パフュートン(メス)\n0,11,12 CP451 | パフュートン(メス)\n'
            '# パフュートン（オス）\n0,11,12 CP452 | パフュートン（オス）',
            self.catalog)
        self.assertEqual([j['candidate']['species'] for j in parsed['jobs']],
                         ['oinkologne_female', 'oinkologne'])
        self.assertEqual([j['source_records'][0]['search_string'] for j in parsed['jobs']], [
            'Oinkologne&female&0attack&3defense&3hp&cp451',
            'Oinkologne&male&0attack&3defense&3hp&cp452',
        ])

    def test_all_shadow_spellings_are_bound_to_the_exact_form(self):
        for sid, entry in self.catalog['species'].items():
            if not sid.endswith('_shadow'):
                continue
            for alias in entry['aliases']:
                with self.subTest(sid=sid, alias=alias):
                    result = parse_import('# ' + alias + '\n1,2,3', self.catalog)
                    self.assertEqual(result['candidate']['species'], sid)

    def test_normal_and_shadow_sections_never_merge(self):
        result = parse_import('# キバニア\n1,2,3\n# キバニア (シャドウ)\n1,2,3', self.catalog)
        self.assertEqual([j['candidate']['species'] for j in result['jobs']], ['carvanha', 'carvanha_shadow'])
        self.assertEqual(result['total_candidate_count'], 2)

    def test_unsupported_or_unknown_shadow_never_becomes_normal(self):
        self.catalog['species'].pop('carvanha_shadow')
        for heading in ('シャドウキバニア', 'キバニア (シャドウ)', '未知 (シャドウ)',
                        'シャドウサメハダー 未知', 'シャドウラッタ(ヒスイ)'):
            with self.subTest(heading=heading), self.assertRaises(ValueError):
                parse_import('# ' + heading + '\n1,2,3', self.catalog)

    def test_unknown_middle_text_and_invalid_iv_are_rejected(self):
        for body in ('1,16,3', '-1,2,3', '1,2,3\nこれは未知の命令'):
            with self.subTest(body=body), self.assertRaises(ValueError):
                parse_import('# シャドウサメハダー\n' + body, self.catalog)

    def test_missing_moves_is_distinguished_from_unrecognized_shadow_name(self):
        entry = self.catalog['species']['carvanha_shadow']
        entry.pop('default_moves')
        with self.assertRaisesRegex(ValueError, '技構成を指定'):
            parse_import('# キバニア (シャドウ)\n1,2,3', self.catalog)


if __name__ == '__main__':
    unittest.main()
