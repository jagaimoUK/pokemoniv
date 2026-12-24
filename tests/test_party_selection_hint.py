from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import pvpoke_batch_v2 as engine
from pvpoke_battle_store import BattleStore
from pvpoke_mega import compute_cp, load_cpms
from pvpoke_ownership import Ownership
from pvpoke_party_backend import PartyBuilder, owned_candidates_for_party
from pvpoke_party_selection_hint import latest_selection_hints
from pvpoke_selection_history import app_operation


class PartySelectionHintTests(unittest.TestCase):
    def test_single_charge_in_defaults_shared_and_confirmed_inventory(self):
        from types import SimpleNamespace
        default = dict(fast="ALT", charged1="ONLY", charged2="")
        catalog = {"solo": dict(fastMoves=["FAST", "ALT"], chargedMoves=["ONLY"], default_moves=default)}
        row = PartyBuilder._default_member_row("solo", catalog)
        self.assertEqual(row, dict(species="solo", **default))
        shared = dict(default, fast="FAST")
        for invalid in ([], {}, None, 0):
            for field in ("charged1", "charged2"):
                self.assertEqual(PartyBuilder._default_member_row(
                    "solo", catalog, shared_moves={**shared, field: invalid}), row)
        self.assertEqual(PartyBuilder._default_member_row("solo", catalog, shared_moves=shared),
                         dict(species="solo", **shared))
        del catalog["solo"]["default_moves"]
        self.assertEqual(PartyBuilder._default_member_row("solo", catalog)["charged2"], "")
        item = dict(species_id="solo", ivs=dict(attack=1, defense=2, hp=3),
                    current_moves=dict(fast="ALT", charged=["ONLY"]))
        store = SimpleNamespace(list_snapshot=lambda **kw: dict(items=[item, dict(item, current_moves={})]))
        result = owned_candidates_for_party(store, catalog)
        self.assertEqual(result["skipped_count"], 1)
        self.assertEqual(result["items"][0]["charged2"], "")
        self.assertEqual(result["items"][0]["fast"], "ALT")

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        fixtures = Path(__file__).parent / 'fixtures'
        self.species = {p['speciesId']: p for p in
                        json.loads((fixtures / 'strategy_gamemaster.json').read_bytes())['pokemon']}
        self.catalog = {sid: {k: p[k] for k in ('fastMoves', 'chargedMoves')}
                        for sid, p in self.species.items()}
        self.row, self.other = json.loads((fixtures / 'strategy_rows.json').read_bytes())[:2]
        self.sid = self.row['species']
        self.cpms = load_cpms(str(Path(engine.__file__).parent / 'vendor/pvpoke/src/js/pokemon/Pokemon.js'))
        self.store = BattleStore(self.work / 'inventory.sqlite3')
        self.inventory = Ownership(self.store, species_ids=self.catalog)
        self.party = PartyBuilder(self.work)
        self.party.path = self.work / 'party.sqlite3'
        self.context = {
            'calculation_version': 'a' * 64, 'meta_sha256': 'b' * 64,
            'rules_digest': 'c' * 64, 'policy_version': 'fixture-policy',
            'ranking_source_date': '2026-01-01',
        }
        self.meta = {'fixture-preset': self.context['meta_sha256']}
        self.n = 0

    def next_id(self):
        self.n += 1
        return 'synthetic-event-' + str(self.n)

    def moves(self, row=None):
        row = row or self.row
        return [row[k] for k in ('fast', 'charged1', 'charged2')]

    def ivs(self):
        return {out: self.row[src] for out, src in
                [('attack', 'atk'), ('defense', 'def'), ('hp', 'hp')]}

    def capture(self, identity, *, sid=None, cp_offset=0, observed_moves=True, level=None):
        sid = sid or self.sid
        if observed_moves is True:
            observed_moves = self.moves(self.row if sid == self.sid else self.other)
        lv = self.row['level'] if level is None else level
        cp = compute_cp(self.species[sid]['baseStats'], self.ivs(), lv, self.cpms) + cp_offset
        self.inventory.confirm(self.next_id(), identity, expected_revision=0,
                               state='confirmed_owned', register_if_missing=True,
                               observation={'species_id': sid, 'ivs': self.ivs(),
                                            'current_cp': cp, 'current_level': lv,
                                            'current_moves': ({'fast': observed_moves[0], 'charged': observed_moves[1:]}
                                                              if observed_moves else None)})

    def save_selection(self, links, *, preserve=False, **extra):
        candidates = [{'ivs': '/'.join(map(str, self.ivs().values())), 'moves': self.moves(),
                       'role': 'important', 'evidence': ['synthetic-fixture-only'],
                       **(link if isinstance(link, dict) else {'instance_id': link})}
                      for link in links]
        payload = {'action': 'selection_save', 'request_id': self.next_id(), 'species_id': self.sid,
                   **self.context, 'candidates': candidates, 'preserve_existing': preserve, **extra}
        return app_operation(self.store, payload, self.catalog)['revision']

    def save_party(self, members=None, **extra):
        return self.party.save_party({
            'name': 'Synthetic Party', 'members': members or [self.row], 'locked_slots': [0],
            'ruleset': 'cp1500-lv50', 'meta_preset_id': 'fixture-preset',
            'meta_sha256': self.context['meta_sha256'], **extra})

    def run_hint(self, revision, **overrides):
        return latest_selection_hints(**{
            'store': self.store, 'party_path': self.party.path, 'species_id': self.sid,
            'selection_revision': revision, 'current_context': self.context, 'current_presets': self.meta,
            'catalog': self.catalog, 'species': self.species, 'cpms': self.cpms, 'engine': engine,
            **overrides})

    def test_bound_physical_overlap_only_for_verified_copy(self):
        self.capture("matched-copy")
        self.capture("other-copy")
        saved_revision=self.save_selection(["matched-copy"])
        record=self.inventory.get("matched-copy")
        def save(ident):
            return self.party.save_party({
                "name":"Synthetic","members":[self.row],"ruleset":"cp1500-lv50",
                "meta_preset_id":"fixture-preset","meta_sha256":self.context["meta_sha256"],
                "owned_bindings":{"ledger_revision":self.inventory.revision(),"slots":[
                    {"instance_id":ident,"revision":1,"current_cp":record["current_cp"]}]}
            },inventory=self.inventory)
        matched=save("matched-copy")
        other=save("other-copy")
        hints=self.run_hint(saved_revision)
        hits={x["party_id"]:x for x in hints["affected_parties"]}
        self.assertEqual(hits[matched["id"]]["same_verified_slots"],[0])
        self.assertNotIn("same_verified_slots",hits[other["id"]])
        self.assertNotIn("matched-copy",json.dumps(hints))

    def test_latest_two_distinct_same_iv_records_are_bounded_overlap_only_no_writes(self):
        for identity in ('same-build-one', 'same-build-two'):
            self.capture(identity)
        rev = self.save_selection(['same-build-one', 'same-build-two'])
        a = self.save_party([self.other, self.row])
        b = self.save_party([self.row, self.other])
        with closing(sqlite3.connect(self.party.path)) as db, db:
            db.execute("ALTER TABLE parties ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'owner'")
            db.execute("INSERT INTO parties SELECT 'other-party',revision,name,content,updated,'external-owner'"
                       " FROM parties WHERE id=?", (a['id'],))
        before = [path.read_bytes() for path in (self.store.path, self.party.path)]
        hints = self.run_hint(rev)
        self.assertEqual(hints['status'], 'overlap_only')
        self.assertEqual(hints['confirmed_candidates'], 2)
        self.assertEqual(hints['selection_revision'], rev)
        self.assertEqual(hints['ledger_revision'], self.inventory.revision())
        self.assertCountEqual(hints['affected_parties'], [
            {'party_id': a['id'], 'party_revision': a['revision'], 'slots': [1]},
            {'party_id': b['id'], 'party_revision': b['revision'], 'slots': [0]},
        ])
        for omitted in ('same-build-one', 'same-build-two', 'synthetic-fixture-only', 'instance_id',
                        'other-party', self.moves()[0], 'Synthetic Party'):
            self.assertNotIn(omitted, json.dumps(hints))
        self.assertEqual([path.read_bytes() for path in (self.store.path, self.party.path)], before)
        saved = self.party.get_party(b['id'])
        self.assertEqual(saved['locked_slots'], [0])
        self.assertEqual(saved['revision'], b['revision'])

    def test_single_charged_snapshot_produces_confirmed_candidate_hint(self):
        fast, charged, _ = self.moves()
        self.catalog[self.sid]['chargedMoves'] = [charged]
        self.species[self.sid]['chargedMoves'] = [charged]
        self.capture('single-charged', observed_moves=[fast, charged])
        self.save_party([self.other, dict(self.row, charged2='')])
        candidate = dict(ivs='/'.join(map(str, self.ivs().values())), role='important',
                         moves=[fast, charged, ''], evidence=[], instance_id='single-charged')
        payload = dict(action='selection_save', request_id=self.next_id(),
                       species_id=self.sid, **self.context, candidates=[candidate])
        rev = app_operation(self.store, payload, self.catalog,
                            species_catalog=self.catalog)['revision']
        self.assertEqual(self.run_hint(rev)['confirmed_candidates'], 1)
        self.inventory.confirm(self.next_id(), 'single-charged', expected_revision=1,
                               state='confirmed_absent')
        self.assertEqual(self.run_hint(rev)['status'], 'no_confirmed_links')

    def test_no_link_no_hint_and_does_not_open_party_storage(self):
        self.save_party()
        rev = self.save_selection([None])
        with patch('pvpoke_party_selection_hint._party_slots', side_effect=AssertionError('No Party read')):
            self.assertEqual(self.run_hint(rev), {'status': 'no_confirmed_links', 'affected_parties': []})

    def test_species_absence_bad_cp_unknown_moves_and_different_evaluated_moves_are_held(self):
        self.save_party()
        self.capture('wrong-form-same-ivs', sid=self.other['species'])
        self.capture('withdrawn')
        self.capture('conflicting-cp', cp_offset=1)
        self.capture('unknown-moves', observed_moves=False)
        self.capture('needs-technical-machine')
        self.capture('declared-other-form')
        alternative = next(move for move in self.catalog[self.sid]['chargedMoves'] if move not in self.moves())
        rev = self.save_selection([
            'wrong-form-same-ivs', 'withdrawn', 'conflicting-cp', 'unknown-moves',
            {'instance_id': 'needs-technical-machine', 'moves': [self.moves()[0], self.moves()[1], alternative]},
            {'instance_id': 'declared-other-form', 'owned_species_id': self.other['species']},
        ])
        self.inventory.confirm(self.next_id(), 'withdrawn', expected_revision=1, state='confirmed_absent')
        self.assertEqual(self.run_hint(rev)['status'], 'no_confirmed_links')

    def test_no_retry_using_older_or_protected_candidate_after_next_save(self):
        self.save_party()
        self.capture('old-confirmed')
        older = self.save_selection(['old-confirmed'])
        newer = self.save_selection([None], preserve=True)
        self.assertEqual(self.run_hint(older)['status'], 'not_latest')
        self.assertEqual(self.run_hint(newer)['status'], 'no_confirmed_links')
        saved = app_operation(self.store, {'action': 'selection_latest', 'species_id': self.sid})
        self.assertEqual(saved['snapshot']['protected_candidates'][0]['instance_id'], 'old-confirmed')
        self.assertIsNone(saved['snapshot']['candidates'][0]['instance_id'])

    def test_stale_calculation_ranking_meta_and_missing_signatures_fail_closed(self):
        self.save_party()
        self.capture('genuine-link')
        rev = self.save_selection(['genuine-link'])
        for field, changed in [('calculation_version', 'd'*64), ('meta_sha256', 'd'*64),
                               ('rules_digest', None), ('ranking_source_date', '2025-01-01'),
                               ('policy_version', '')]:
            with self.subTest(field=field), patch(
                    'pvpoke_party_selection_hint._party_slots', side_effect=AssertionError('No Party read')):
                self.assertEqual(self.run_hint(rev, current_context={**self.context, field: changed})['status'],
                                 'unverified_or_stale')

    def test_unmatched_forms_alternate_stale_preset_and_unknown_league_are_not_affected(self):
        self.capture('confirmed-id')
        rev = self.save_selection(['confirmed-id'])
        self.save_party([{'species': self.sid+'_shadow'}])
        self.save_party([self.row], meta_preset_id='stale-preset')
        self.save_party([self.row], meta_sha256='e'*64)
        self.save_party([self.row], ruleset=None)
        self.save_party([self.row], ruleset='great_mega', mega_rules={'cup_id': 'great_mega'})
        self.assertEqual(self.run_hint(rev, current_presets={**self.meta, 'stale-preset': 'e'*64})['status'],
                         'no_matching_current_parties')
        self.assertEqual(self.run_hint(rev, store=BattleStore(self.store.path, owner_scope='different-owner'))['status'],
                         'unsupported_context')

    def test_discard_excessive_link_scope_no_partial_counts(self):
        self.save_party()
        self.capture('link-one')
        self.capture('link-two')
        rev = self.save_selection(['link-one', 'link-two'])
        with patch('pvpoke_party_selection_hint.MAX_LINKS', 1):
            self.assertEqual(self.run_hint(rev), {'status': 'link_scope_unverified', 'affected_parties': []})

    def test_no_file_or_schema_creation_and_no_writable_recovery_retry(self):
        self.assertEqual(self.run_hint(1)['status'], 'evidence_unavailable')
        self.assertFalse(self.store.path.exists())
        self.assertFalse(self.party.path.exists())
        with patch('pvpoke_party_selection_hint.sqlite3.connect', side_effect=sqlite3.OperationalError) as connect:
            self.assertEqual(self.run_hint(1)['status'], 'evidence_unavailable')
            connect.assert_called_once()
            self.assertTrue(connect.call_args.args[0].endswith('?mode=ro'))
            self.assertTrue(connect.call_args.kwargs['uri'])


    def test_existing_workspace_endpoint_only_exposes_counts_and_rejects_client_context(self):
        from hashlib import sha256
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        from threading import Thread
        import pvpoke_web as web

        self.capture('party-hint-known')
        rev = self.save_selection(['party-hint-known'])
        self.save_party()
        fixtures = Path(__file__).parent / 'fixtures'
        gm = (fixtures / 'strategy_gamemaster.json').read_bytes()
        js = (Path(engine.__file__).parent / 'vendor/pvpoke/src/js/pokemon/Pokemon.js').read_bytes()
        for name, content in [('gamemaster.json', gm), ('Pokemon.js', js)]:
            (self.work / name).write_bytes(content)
        meta = {'files': {name: {'sha256': sha256(content).hexdigest()}
                          for name, content in [('gamemaster.json', gm), ('Pokemon.js', js)]}}
        catalog = {'ready': True, 'species': self.catalog, 'cpms': self.cpms}
        self.enterContext(patch.multiple(web, CATALOG=catalog, PARTY=self.party))
        self.enterContext(patch.object(web.engine, 'DATA', self.work))
        self.enterContext(patch.object(web, 'missing_enabled', return_value=True))
        self.enterContext(patch.object(web, 'snapshot_metadata', return_value=meta))
        self.enterContext(patch.object(web, '_active_selection_context', return_value=self.context))
        self.enterContext(patch.object(web.BattleStore, 'from_volume', return_value=self.store))
        self.enterContext(patch.object(web.meta_presets, 'listing', return_value={'items': [
            {'id': 'fixture-preset', 'sha256': self.context['meta_sha256']}]}))
        class FixtureHandler(web.Handler):
            def do_GET(self):
                if self.path == '/q11-fixture':
                    return self.respond(200, '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">', 'text/html; charset=utf-8')
                return super().do_GET()

        server = ThreadingHTTPServer(('127.0.0.1', 0), FixtureHandler)
        self.enterContext(patch.object(web, 'PORT', server.server_port))
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)

        def post(payload, token=None):
            c = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            headers = {'Content-Type':'application/json'}
            if token is not None:
                headers['X-PvPoke-Token'] = token
            try:
                c.request('POST', '/api/missing-analysis', json.dumps(payload), headers)
                result = c.getresponse()
                return result.status, json.loads(result.read())
            finally:
                c.close()

        request = {'action':'selection_party_hint', 'species_id':self.sid, 'revision':rev}
        before = [path.read_bytes() for path in (self.store.path, self.party.path)]
        self.assertEqual(post(request)[0], 403)
        self.assertEqual(post({**request, 'owner_scope':'invented'}, web.TOKEN)[0], 400)
        self.assertEqual(post(request, web.TOKEN), (200, {'status':'overlap_only',
            'affected_count':1, 'confirmed_candidates':1, 'revision':rev}))
        self.assertEqual(before, [path.read_bytes() for path in (self.store.path, self.party.path)])
        import os
        import subprocess
        if os.environ.get('Q11_REAL_HTTP_BROWSER') == '1':
            fixture = {'instance':'party-hint-known', 'context':self.context,
                       'result':{'candidate':self.row,'complete':True,
                                 'meta_sha256':self.context['meta_sha256'],
                                 'calculation_version':self.context['calculation_version'],
                                 'selection':{'policy':{'version':self.context['policy_version']},
                                              'recommendations':[{'ivs':'/'.join(map(str,self.ivs().values()))}]}}}
            env = os.environ | {'Q11_BROWSER_FIXTURE':json.dumps(fixture), 'Q11_TEST_TOKEN':web.TOKEN,
                                'Q11_TEST_ORIGIN':f'http://127.0.0.1:{server.server_port}'}
            subprocess.run(['node','tests/browser_selection_party_hint.cjs'],env=env,check=True,timeout=40)
            self.assertEqual(self.party.path.read_bytes(), before[1])
        # Explicit same-copy evidence is counted only as a snapshot, no IDs.
        observed=self.inventory.get('party-hint-known')
        self.party.save_party({'name':'Bound synthetic','members':[self.row],
            'ruleset':'cp1500-lv50','meta_preset_id':'fixture-preset','meta_sha256':self.context['meta_sha256'],
            'owned_bindings':{'ledger_revision':self.inventory.revision(),'slots':[{'instance_id':'party-hint-known',
              'revision':observed['revision'],'current_cp':observed['current_cp']}]}},inventory=self.inventory)
        status,body=post(request,web.TOKEN)
        self.assertEqual(status,200)
        self.assertEqual(body['same_verified_slot_count'],1)
        self.assertEqual(body['binding_evidence_scope'],'snapshot')
        self.assertEqual(body['binding_ledger_revision'],self.inventory.revision())
        self.assertNotIn('party-hint-known',json.dumps(body))
        self.save_selection([])
        self.assertEqual(post(request, web.TOKEN), (200, {'status':'not_latest'}))


if __name__ == '__main__':
    unittest.main()
