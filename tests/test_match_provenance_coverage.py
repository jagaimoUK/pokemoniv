import unittest
from pvpoke_match_provenance_coverage import coverage


def row(i, src='manual', ref=None, when='2026-12-15', result='win', league=None, season=None):
    return {"record":{"battle_id":i,"source":src,"played_at":when,"outcome":result,
        "league":league,"season":season},"source_ref":ref}

def proof(source, basis, state='approved', scope='match_research'):
    return dict(source=source,basis=basis,state=state,scope=scope)

def run(rows,proofs):
    # Fixed shape produced by the separate observation window contract.
    snapshot = {'schema':'match-observation-window-v1','period':{'time_zone':'Asia/Tokyo','start':'2026-12-15','end':'2026-12-16'},
                'observed':{'records':[],'undated':[]},'simulated':{'records':[],'undated':[]}}
    seen = {}
    for entry in rows:
        r = entry['record']; key = r['battle_id']
        if key in seen:
            if seen[key] != entry: raise ValueError('normalized observation ID conflict')
            continue
        seen[key] = entry
        if r['played_at'] == '2026-12-16': continue
        snapshot['simulated' if r['source']=='simulation' else 'observed']['undated' if r['played_at'] is None else 'records'].append(entry)
    return coverage(snapshot,proofs)

class ProvenanceCoverage(unittest.TestCase):
    def test_public_enum_and_ref_do_not_imply_permission(self):
        r=run([row('p','public','opaque-one'),row('q','public')],{})
        self.assertEqual(r['observed']['unreviewed_source'],1)
        self.assertEqual(r['observed']['missing_source_reference'],1)
        self.assertNotIn('eligible_descriptive_outcome',r['observed'])
        self.assertNotIn('opaque-one',repr(r))

    def test_scope_type_and_revocation_fail_closed(self):
        rows=[row('s','video','same'),row('r','video','revoked'),row('t','video','scope'),row('u','video','state')]
        proofs={'same':proof('public','reuse_permission'),
                'revoked':proof('video','recording_permission','revoked'),
                'scope':proof('video','recording_permission',scope='personal_review'),
                'state':proof('video','recording_permission',[])}
        report=run(rows,proofs)['observed']
        self.assertEqual(report['scope_or_basis_mismatch'],3)
        self.assertEqual(report['revoked_source'],1)
        self.assertNotIn('source_approved',report)

    def test_approved_source_still_has_missing_observations(self):
        rows=[row('v','video','r'),row('u','video','r',when=None),
              row('p','video','r',result='interrupted'),row('outside','video','r',when='2026-12-16'),
              row('s','simulation','r')]
        report=run(rows,{'r':proof('video','recording_permission')})
        self.assertEqual(report['observed']['source_approved'],3)
        self.assertEqual(report['observed']['approved_undated'],1)
        self.assertEqual(report['observed']['approved_without_completed_outcome'],1)
        self.assertEqual(report['observed']['eligible_missing_league_or_season'],1)
        self.assertEqual(report['observed']['eligible_descriptive_outcome'],1)
        self.assertEqual(report['simulated']['excluded_simulation'],1)

    def test_duplicate_conflict_and_idempotence(self):
        row1=row('a','manual','m')
        proofs={'m':proof('manual','owner_attestation')}
        self.assertEqual(run([row1],proofs),run([row1,row1],proofs))
        with self.assertRaises(ValueError):run([row1,row('a','manual','q')],proofs)

    def test_rejects_raw_request_and_simulation_group_spoof(self):
        with self.assertRaisesRegex(ValueError, 'normalized observation window'):
            coverage({'rows':[row('a','video','r')]},{})
        snapshot={'schema':'match-observation-window-v1','period':{},
                  'observed':{'records':[row('x','simulation','r')],'undated':[]},
                  'simulated':{'records':[],'undated':[]}}
        with self.assertRaisesRegex(ValueError, 'group conflict'):
            coverage(snapshot,{})
