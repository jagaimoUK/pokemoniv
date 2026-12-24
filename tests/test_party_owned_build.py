import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pvpoke_batch_v2 as engine
import pvpoke_party_core as core
from pvpoke_party_backend import PartyBuilder
from pvpoke_party_owned_build import OWNED, IDEAL, load_candidates
from pvpoke_battle_store import BattleStore
from pvpoke_ownership import Ownership
from pvpoke_mega import compute_cp, load_cpms


class OwnedPartyBuildTests(unittest.TestCase):
    def setUp(self):
        self.work=Path(self.enterContext(tempfile.TemporaryDirectory()))
        gamemaster=Path(__file__).parent/'fixtures'/'strategy_gamemaster.json'
        self.species={row['speciesId']:row for row in json.loads(gamemaster.read_bytes())['pokemon']}
        self.cpms=load_cpms(str(Path(engine.__file__).parent/'vendor/pvpoke/src/js/pokemon/Pokemon.js'))
        self.catalog={sid:{'fastMoves':row['fastMoves'],'chargedMoves':row['chargedMoves']}
                      for sid,row in self.species.items()}
        self.rows=json.loads((gamemaster.parent/'strategy_rows.json').read_bytes())
        self.store=BattleStore(self.work/'inventory.sqlite3')
        self.inventory=Ownership(self.store,species_ids=self.catalog)
        self.party=PartyBuilder(self.work)
        self.base={key:v for key,v in dict(mode='build',ruleset='cp1500-lv50',
                   build_source=OWNED,complete_partial=True,completion_heatmap=True,
                   strategy_refinement=False).items()}
        self.matrix_calls=[]
        self.meta_file=self.work/'meta.csv'
        self.meta_file.write_text('\n'.join(','.join(row[k] for k in ('species','fast','charged1','charged2'))
                                            for row in self.rows)+'\n')
        self.enterContext(patch.object(BattleStore,'from_volume',return_value=self.store))
        self.enterContext(patch('pvpoke_party_backend.presets.snapshot',
                                return_value=(self.meta_file,{'sha256':'test-meta','name':'test'})))
        self.enterContext(patch('pvpoke_party_backend.calculation_version',return_value='test-v1'))
        self.enterContext(patch.object(self.party,'_matrix',side_effect=self.matrix))

    def matrix(self,jid,pool,opponents,version,engine,work,**kwargs):
        self.matrix_calls.append((pool,opponents))
        cells={(a['id'],b['id'],s):500 for a in pool for b in opponents for s in core.ALL_SHIELDS}
        return cells,{'hits':0,'computed':len(cells),'memory_hits':0,'new_battles':len(cells)}

    def raw(self,row):
        return {k:row[k] for k in engine.HEADER}|{'level_override':row['level']}

    def capture(self,key,row,*,state='confirmed_owned', cp=None, level=None, omit_level=False, moves=True):
        ivs={'attack':row['atk'],'defense':row['def'],'hp':row['hp']}
        lv=row['level'] if level is None else level
        if cp is None:
            cp=compute_cp(self.species[row['species']]['baseStats'],ivs,lv,self.cpms)
        self.inventory.confirm('event-'+key,key,expected_revision=0,state=state,register_if_missing=True,
            observation={'species_id':row['species'],'ivs':ivs,'current_cp':cp,'current_level':None if omit_level else lv,
                         'current_moves':{'fast':row['fast'],'charged':[x for x in (row['charged1'],row['charged2']) if x]}
                         if moves else None})
        return cp

    def compute(self,args):
        return self.party._compute(None,args,self.catalog,self.species,self.cpms,engine,self.work)

    def test_shadow_competes_before_more_ivs_of_same_form(self):
        row=self.rows[0]
        sid=row["species"]
        shadow=sid+"_shadow"
        self.species[shadow]=dict(self.species[sid],speciesId=shadow)
        self.catalog[shadow]=self.catalog[sid]
        self.inventory=Ownership(self.store,species_ids=self.catalog)
        self.capture("normal",row)
        self.capture("another",row,level=row["level"]-.5)
        self.capture("shadow",dict(row,species=shadow),level=row["level"]-2)
        def norm(rows):
            return self.party._normalize(rows,self.catalog,self.species,self.cpms,engine,"test")
        cards,evidence=load_candidates(catalog=self.catalog,species=self.species,cpms=self.cpms,
            engine=engine,fixed=[],capacity=2,normalize=norm,inventory=self.inventory,
            pages=4,diversify_forms=True)
        self.assertEqual({c["species"] for c in cards},{sid,shadow})
        self.assertEqual(evidence["compared_shadows"],1)
        self.assertEqual(evidence["unique_additional_species"],1)
        self.assertTrue(evidence["compared_subset"])

    def test_zero_partial_six_observed_cp_and_no_database_mutation(self):
        observed={self.rows[i]['species']:self.capture('p'+str(i),self.rows[i],omit_level=i==1)
                  for i in range(6)}
        self.capture('same-actual-build',self.rows[0])
        before=self.store.path.read_bytes()
        order=[4,2,5,0,3,1]
        given=[self.raw(row) for row in self.rows]
        for n in range(7):
            initial=[r if i in order[:n] else {} for i,r in enumerate(given)]
            result=self.compute({**self.base,'members':initial,'locked_slots':order[:n]})
            self.assertEqual(result['search']['filled_slots'],sorted(order[n:]))
            self.assertEqual(result['search']['source'],OWNED)
            self.assertEqual(result['search']['inventory']['fixed_count'],n)
            for i,card in enumerate(result['roster']):
                label=result['labels'][card]
                self.assertEqual(label['cp'],observed[label['species']])
                if i in order[:n]: self.assertEqual(label['species'],given[i]['species'])
            self.assertEqual(len(result['search']['finalists'][0]['by_shield']),9)
            self.assertNotIn('same-actual-build',json.dumps(result))
            self.assertNotIn('instance_id',json.dumps(result))
        self.assertEqual(self.store.path.read_bytes(),before)

    def test_insufficient_does_not_fallback_ideal_is_explicit(self):
        self.capture('valid',self.rows[0])
        self.capture('above-cap',self.rows[1],cp=1501)
        self.capture('unknown-move',self.rows[2],moves=False)
        self.capture('conflicting-level',self.rows[3],cp=999)
        self.capture('absent-652',self.rows[4])
        self.inventory.confirm('positive-absent','absent-652',expected_revision=1,state='confirmed_absent')
        req={**self.base,'members':[{}]*6}
        read_before=self.store.path.read_bytes()
        result=self.compute(req)
        self.assertEqual(result['kind'],'owned_build_unavailable')
        self.assertEqual(result['inventory']['status'],'insufficient')
        self.assertEqual(result['inventory']['unique_additional_species'],1)
        self.assertEqual(result['inventory']['skipped'],{'cp_over_limit':1,'level_or_cp_conflict':1,'moves_unconfirmed':1})
        self.assertFalse(self.matrix_calls)
        with self.assertRaisesRegex(ValueError,'台帳'):
            self.compute({**req,'candidate_pool':[self.raw(self.rows[-1])]})
        ideal=self.compute({**req,'build_source':IDEAL})
        self.assertTrue(ideal['search']['reference_only'])
        self.assertEqual(ideal['search']['source'],'meta_provisional')
        self.assertEqual(self.store.path.read_bytes(),read_before)

    def test_unavailable_volume_is_not_no_owned_and_nonnormal_declines_without_compute(self):
        from pvpoke_battle_store import BattleStoreError
        with patch.object(BattleStore,'from_volume',side_effect=BattleStoreError('paths must stay private')):
            unavailable=self.compute({**self.base,'members':[{}]*6})
        self.assertEqual(unavailable['inventory']['status'],'inventory_unavailable')
        self.assertNotIn('paths',json.dumps(unavailable))
        other=self.compute({**self.base,'members':[{}]*6,'ruleset':'great_mega'})
        self.assertEqual(other['inventory']['status'],'unsupported_rules')
        self.assertFalse(self.matrix_calls)
