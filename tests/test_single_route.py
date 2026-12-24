import unittest
from pvpoke_app_catalog import legal_moves
from pvpoke_app_input import app_presets,parse_import
from pvpoke_iv_workflow import _canonical
from pvpoke_bridge_core import validate_24
from pvpoke_batch_v2 import valid_charged_pair
from pvpoke_web import normalize_pokemon
S={'pyukumuku':{'fastMoves':['COUNTER'],'chargedMoves':['MIRROR_COAT']},'quagsire':{'fastMoves':['MUD_SHOT'],'chargedMoves':['AQUA_TAIL','STONE_EDGE']}}
C={'species':'pyukumuku','fast':'COUNTER','charged1':'MIRROR_COAT','charged2':''}
M={'species':'quagsire','fast':'MUD_SHOT','charged1':'AQUA_TAIL','charged2':'STONE_EDGE'}
class TestRoute(unittest.TestCase):
 def test_valid(self):
  for c in [C,M]:
   self.assertTrue(legal_moves(tuple(c[k] for k in ('fast','charged1','charged2')),S[c['species']]))
   self.assertEqual(normalize_pokemon(c,S,'x'),list(c.values()))
   self.assertEqual(_canonical(c,'12,15,15','simple')[0],c)
   self.assertEqual(validate_24(c,'12,15,15')['candidate'],c)
  self.assertEqual(len(app_presets(S,[C,M],'')),2)
 def test_bad(self):
  for c in [{**M,'charged2':''},{**M,'charged2':'AQUA_TAIL'},{**C,'charged2':'MIRROR_COAT'},{**C,'charged2':'OTHER'},{**C,'charged1':'OTHER'}]:
   self.assertFalse(legal_moves(tuple(c[k] for k in ('fast','charged1','charged2')),S[c['species']]))
   with self.assertRaises(ValueError):normalize_pokemon(c,S,'x')
   self.assertEqual(app_presets(S,[c],''),[])
  for c in [{k:v for k,v in C.items() if k!='charged2'},{**C,'charged2':None}]:
   with self.assertRaises(ValueError):_canonical(c,'12,15,15','simple')
   with self.assertRaises(ValueError):normalize_pokemon(c,S,'x')
 def test_engine_pair(self):
  self.assertTrue(valid_charged_pair('MIRROR_COAT','',['MIRROR_COAT']))
  self.assertFalse(valid_charged_pair('MIRROR_COAT','MIRROR_COAT',['MIRROR_COAT']))
  self.assertFalse(valid_charged_pair('AQUA_TAIL','',['AQUA_TAIL','STONE_EDGE']))


class CatalogRecommendationsTests(unittest.TestCase):
    def test_current_single_charged_recommendation_precedes_legacy_default(self):
        from unittest.mock import patch
        from pvpoke_app_catalog import enrich_catalog

        species = {'pyukumuku': {'dex': 771}}
        entry = {'name': 'Pyukumuku', 'fastMoves': ['COUNTER', 'SOAK'],
                 'chargedMoves': ['MIRROR_COAT']}
        with (patch('pvpoke_app_catalog.load_pvpoke_gl_updates',
                    return_value=({'pyukumuku': ['SOAK', 'MIRROR_COAT']}, 'update-384')),
              patch('pvpoke_app_catalog.GL_MOVES', {'pyukumuku': ('COUNTER', 'MIRROR_COAT')})):
            enrich_catalog({'pyukumuku': entry}, species)

        self.assertEqual(entry['default_moves'],
                         {'fast': 'SOAK', 'charged1': 'MIRROR_COAT', 'charged2': ''})
        self.assertEqual(entry['default_moves_source'], 'PvPoke GL overall / update-384')

if __name__=='__main__':unittest.main()
