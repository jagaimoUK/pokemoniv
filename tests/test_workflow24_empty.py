import json
import tempfile
import unittest
from pathlib import Path
from pvpoke_24_workflow import input_config
class ExplicitEmpty(unittest.TestCase):
    def test_only_explicit_string_fields(self):
        base=dict(species='pyukumuku',fast='COUNTER',charged1='MIRROR_COAT',charged2='')
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'config.json'
            def parse(candidate):
                p.write_text(json.dumps(dict(candidate=candidate,ivs='12,15,15')))
                return input_config(p)
            self.assertEqual(parse(base)[0],base)
            ordinary=dict(species='quagsire',fast='MUD_SHOT',charged1='AQUA_TAIL',charged2='STONE_EDGE')
            self.assertEqual(parse(ordinary)[0],ordinary)
            for bad in [None,[],42,True]:
                with self.assertRaises(ValueError):parse(dict(base,charged2=bad))
            with self.assertRaises(ValueError):parse({k:v for k,v in base.items() if k!='charged2'})
            for k in ('species','fast','charged1'):
                with self.assertRaises(ValueError):parse(dict(base,**{k:''}))
if __name__=='__main__': unittest.main()
