"""Offline regression for upstream duplicate aliases in flashcard compilation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import build_flashcard_catalog as builder
from pvpoke_app_catalog import enrich_catalog


class CatalogBuilderDuplicateTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.path = Path(self.root.name)
        (self.path / 'data').mkdir()
        (self.path / 'pvpoke_meta_opponents.csv').write_text(
            'swalot,MUD_SHOT,ICE_BEAM,SLUDGE_BOMB\n')
        (self.path / 'move_names.csv').write_text('move_id,local_language_id,name\n')
        self.normal = dict(speciesId='swalot', speciesName='Swalot', dex=317,
                           fastMoves=['MUD_SHOT'], chargedMoves=['ICE_BEAM', 'SLUDGE_BOMB'])
        self.shadow = dict(self.normal, speciesId='swalot_shadow',
                           speciesName='Swalot (Shadow)', tags=['shadow'])
        self.duplicate = dict(self.normal, speciesId='swalotm',
                              tags=['duplicate', 'duplicateeuic'])
        self.clefable = dict(self.normal, speciesId='clefable', speciesName='Clefable',
                             dex=36, chargedMoves=['ICE_BEAM', 'MYSTICAL_FIRE'])
        self.moves = [dict(moveId='MUD_SHOT',name='Mud Shot',energyGain=9,turns=2)]
        self.moves += [dict(moveId=m, name=m, energy=45) for m in
                       ['ICE_BEAM', 'SLUDGE_BOMB', 'MYSTICAL_FIRE']]
        self.base = [self.normal, self.shadow, self.clefable]
        self.rank = [dict(speciesId='swalot', moveset=['MUD_SHOT','ICE_BEAM','SLUDGE_BOMB'],score=80)]

    def build(self, pokemon, ranks=None):
        (self.path / 'gamemaster.json').write_text(json.dumps(
            dict(pokemon=pokemon, moves=self.moves, timestamp='fixture')))
        for cap in (1500, 2500, 10000):
            (self.path / f'rankings-{cap}.json').write_text(json.dumps(self.rank if ranks is None else ranks))
        with patch.object(builder, 'ROOT', self.path), patch.object(
                builder, 'bundled', return_value={'items': []}):
            builder.build(self.path)
        return json.loads((self.path / 'data' / 'flashcard_catalog.json').read_text())

    def test_duplicate_exclusion_before_alias_enrichment(self):
        clean = self.build(self.base)
        duplicate = self.build(self.base + [self.duplicate])
        self.assertIn('マルノーム', clean['species']['swalot']['aliases'])
        self.assertNotIn('swalotm', duplicate['species'])
        self.assertEqual(clean['species'], duplicate['species'])
        self.assertEqual(clean['moves'], duplicate['moves'])
        self.assertEqual(clean['leagues'], duplicate['leagues'])
        self.assertEqual(clean['decks'], duplicate['decks'])
        self.assertEqual(duplicate['decks'][0]['rows'], [
            {'species': 'swalot', 'fast': ['MUD_SHOT'],
             'charged': ['ICE_BEAM', 'SLUDGE_BOMB']}])
        self.assertIn('swalot_shadow', duplicate['species'])
        self.assertIn('MYSTICAL_FIRE', duplicate['species']['clefable']['charged'])

    def test_ranked_duplicate_is_not_remapped_to_canonical(self):
        ranked = self.rank + [dict(self.rank[0], speciesId='swalotm')]
        result = self.build(self.base + [self.duplicate], ranked)
        for league in result['leagues']:
            self.assertEqual([r['species'] for r in league['rows']], ['swalot'])
            self.assertEqual(league['unavailable'], ['swalotm'])

    def test_unmarked_forms_are_not_removed(self):
        extra = dict(self.normal, speciesId='swalot_variant',
                     speciesName='Swalot (Other)', tags=['duplicateeuic'])
        result = self.build(self.base + [extra])
        self.assertIn('swalot_variant', result['species'])

    def test_null_and_empty_tags_leave_canonical_species(self):
        result = self.build([dict(self.normal, tags=None), dict(self.shadow, tags=[]), self.clefable])
        self.assertIn('swalot', result['species'])
        self.assertIn('swalot_shadow', result['species'])


class AliasBoundaryTests(unittest.TestCase):
    def setUp(self):
        species = [
            ('meganium',154,'Meganium',[]),
            ('meganium_shadow',154,'Meganium (Shadow)',['shadow']),
            ('yanmega',469,'Yanmega',[]),
            ('charizard',6,'Charizard',[]),
            ('charizard_mega_x',6,'Charizard (Mega X)',['mega']),
            ('charizard_mega_y',6,'Charizard (Mega Y)',['mega']),
            ('kyogre',382,'Kyogre',[]),
            ('kyogre_primal',382,'Kyogre (Primal)',['mega']),
        ]
        self.raw={sid:dict(dex=dex,tags=tags) for sid,dex,_,tags in species}
        self.entries={sid:dict(name=name,fastMoves=['F'],chargedMoves=['C1','C2'])
                      for sid,_,name,_ in species}
        with patch('pvpoke_app_catalog.load_pvpoke_gl_updates',
                   return_value=({}, 'fixture')):
            enrich_catalog(self.entries,self.raw)
    def test_ordinary_species_not_mega(self):
        for sid in ('meganium','meganium_shadow','yanmega'):
            aliases=self.entries[sid]['aliases']
            self.assertFalse(any(a.startswith(('Mega','メガ メガニウム','メガメガニウム','メガ メガヤンマ','メガメガヤンマ')) for a in aliases), (sid,aliases))
            self.assertNotIn('default_mega_level',self.entries[sid])
        self.assertIn('メガニウム', self.entries['meganium']['aliases'])
        self.assertIn('シャドウメガニウム', self.entries['meganium_shadow']['aliases'])
        self.assertIn('メガヤンマ', self.entries['yanmega']['aliases'])
    def test_real_mega_x_y_unchanged(self):
        for suffix in ('x','y'):
            entry=self.entries['charizard_mega_'+suffix]
            self.assertIn('メガリザードン'+suffix.upper(),entry['aliases'])
            self.assertIn('Mega Charizard '+suffix.upper(),entry['aliases'])
            self.assertEqual(entry['default_mega_level'],3)
    def test_primal_unchanged(self):
        entry=self.entries['kyogre_primal']
        self.assertIn('ゲンシカイオーガ',entry['aliases'])
        self.assertIn('Primal Kyogre',entry['aliases'])
        self.assertEqual(entry['default_mega_level'],3)


if __name__ == '__main__':
    unittest.main()
