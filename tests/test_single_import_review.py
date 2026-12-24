import unittest
from pvpoke_app_input import parse_import
from test_app_input import CANDIDATE,CATALOG,SPECIES
SINGLE=dict(species='pyukumuku',fast='COUNTER',charged1='MIRROR_COAT',charged2='')
CAT={**CATALOG,'species':{**SPECIES,'pyukumuku':{'name':'Pyukumuku','fastMoves':['COUNTER'],'chargedMoves':['MIRROR_COAT']}},'presets':CATALOG['presets']+[dict(SINGLE,name='Pyukumuku')]}
class Review(unittest.TestCase):
 def test_standalone_move_line(self):
  r=parse_import('Pyukumuku\n12,15,15\n技構成:COUNTER,MIRROR_COAT,',CAT)
  self.assertEqual(r['candidate'],SINGLE)
 def test_invalid_current_not_silently_substituted(self):
  for bad in ('','AQUA_TAIL','UNKNOWN'):
   with self.subTest(bad=bad),self.assertRaisesRegex(ValueError,'技構成'):
    parse_import('12,15,15',CAT,current={**CANDIDATE,'charged2':bad})
 def test_malformed_current_is_not_missing_moves(self):
  for source in (CANDIDATE, SINGLE):
   cases = [{**source, 'charged2': bad} for bad in (None, 7)]
   cases += [{k: v for k, v in source.items() if k != 'charged2'},
             {**source, 'charged1': ''}, {**source, 'fast': None}]
   for current in cases:
    with self.subTest(current=current), self.assertRaisesRegex(ValueError, '技構成'):
     parse_import('12,15,15', CAT, current=current)
 def test_species_only_current_keeps_fallback(self):
  for candidate in (CANDIDATE, SINGLE):
   with self.subTest(candidate=candidate):
    self.assertEqual(parse_import('12,15,15', CAT,
        current={'species': candidate['species']})['candidate'], candidate)
 def test_explicit_moves_override_malformed_current(self):
  for candidate in (CANDIDATE, SINGLE):
   text = '技構成:' + ','.join(candidate[k] for k in ('fast', 'charged1', 'charged2')) + '\n12,15,15'
   self.assertEqual(parse_import(text, CAT,
       current={**candidate, 'charged2': None})['candidate'], candidate)
 def test_named_species_ignores_current_form(self):
  for candidate in (CANDIDATE, SINGLE):
   for other in (CANDIDATE, SINGLE):
    with self.subTest(candidate=candidate, other=other):
     self.assertEqual(parse_import(candidate['species'] + '\n12,15,15', CAT,
         current={**other, 'charged2': None})['candidate'], candidate)
 def test_no_change_normal(self):
  for candidate in (CANDIDATE, SINGLE):
   self.assertEqual(parse_import('12,15,15', CAT,current=candidate)['candidate'],candidate)
if __name__=='__main__':unittest.main()
