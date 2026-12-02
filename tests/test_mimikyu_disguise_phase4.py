"""Phase 4 tests for Mimikyu party role evaluation, switch tactics, 3v3 execution, 6->3 selection, and future meta alignment."""
import json
from pathlib import Path
import tempfile
import unittest

from pvpoke_battle_service import BattleService
from pvpoke_battle_store import BattleStore
from pvpoke_direct_backend import DirectMatrixClient
from pvpoke_mimikyu_party import (
    choose_three_with_disguise,
    evaluate_future_meta_with_mimikyu,
    evaluate_mimikyu_switch_tactics,
    evaluate_party_mimikyu_roles,
    is_species_eligible_for_rules,
    run_team3v3_script,
)
from pvpoke_party_core import ALL_SHIELDS
from test_mimikyu_disguise_phase3 import _mimikyu_gamemaster


class MimikyuPhase4Tests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.gm = _mimikyu_gamemaster(self.root)
        self.store = BattleStore(self.root / 'battle_analysis.sqlite3')
        self.client = DirectMatrixClient(gamemaster=self.gm, log_dir=self.root)
        self.addCleanup(self.client.close)
        self.service = BattleService(self.client, store=self.store)
        self.pvpoke_source = self.client.source

    def _prepared(self, species_id, *, fast, charged, ivs=None, level=25):
        iv_dict = ivs or {'attack': 4, 'defense': 14, 'hp': 15}
        _, combatant_row = self.service._combatant({
            'species_id': species_id,
            'ivs': iv_dict,
            'level': level,
            'moves': {'fast': fast, 'charged': charged},
            'initial': {'hp': 'full', 'energy': 0, 'shields': 2, 'stages': [0, 0]},
        })
        return combatant_row

    def test_catch_switch_success_vs_fail_and_busted_reentry_in_3v3(self):
        quag = self._prepared('quagsire', fast='MUD_SHOT', charged=['EARTHQUAKE', 'SLUDGE_BOMB'],
                              ivs={'attack': 4, 'defense': 15, 'hp': 10}, level=28.5)
        mim = self._prepared('mimikyu', fast='SHADOW_CLAW', charged=['SHADOW_SNEAK', 'PLAY_ROUGH'], level=25)
        azu = self._prepared('azumarill', fast='BUBBLE', charged=['HYDRO_PUMP', 'ICE_BEAM'],
                             ivs={'attack': 4, 'defense': 15, 'hp': 13}, level=43)
        clod = self._prepared('clodsire', fast='POISON_STING', charged=['SLUDGE_BOMB', 'EARTHQUAKE'],
                              ivs={'attack': 4, 'defense': 14, 'hp': 10}, level=29.5)
        skarm = self._prepared('skarmory', fast='AIR_SLASH', charged=['BRAVE_BIRD', 'FLASH_CANNON'],
                               ivs={'attack': 4, 'defense': 14, 'hp': 12}, level=27)
        wigg = self._prepared('wigglytuff', fast='FEINT_ATTACK', charged=['DAZZLING_GLEAM', 'HYPER_BEAM'],
                              ivs={'attack': 4, 'defense': 15, 'hp': 15}, level=29)

        sw = evaluate_mimikyu_switch_tactics(
            lead_row=quag,
            safe_switch_row=wigg,
            opponent_lead_row=clod,
            chaser_row=skarm,
            mimikyu_role_row=mim,
            backline_row=azu,
            gamemaster_path=self.gm,
            pvpoke_source=self.pvpoke_source,
        )
        self.assertEqual(sw['disguise_model'], 'provisional-v1')
        self.assertFalse(sw['assume_catch_always_succeeds'])
        self.assertEqual(sw['switch_timer_ms_rule'], 45000)

        # Catch switch success triggers Disguise once on landing, drops opponent energy, starts switch clock.
        cs = sw['catch_switch_success']
        self.assertTrue(cs['realized'])
        self.assertEqual(len(cs['disguise_events']), 1)
        self.assertEqual(cs['mimikyu_disguise_after'], 'busted')
        self.assertEqual(cs['mimikyu_buffs_after'], [0, -1])
        self.assertLess(cs['opponent_energy_after'], 65)
        self.assertGreater(cs['own_switch_timer_ms'], 0)

        # Catch switch failure leaves opponent energy intact & Disguise unpopped against fast/switch.
        cf = sw['catch_switch_failure']
        self.assertFalse(cf['realized_catch'])
        self.assertTrue(cf['opponent_counter_switched'])
        self.assertEqual(cf['mimikyu_disguise_after'], 'intact')
        self.assertGreaterEqual(cf['opponent_held_energy'], 65)

        # T-04: Busted Mimikyu starts busted with normal [0, -2], switches out, clears normal buffs,
        # and re-enters with ONLY the single native -1 defense penalty ([0, -1]), never double-debuffed.
        reentry = sw['busted_reentry']
        self.assertEqual(reentry['mimikyu_disguise_after'], 'busted')
        self.assertEqual(reentry['mimikyu_buffs_after'], [0, -1])
        self.assertTrue(reentry['native_penalty_preserved_once'])
        self.assertEqual(len(reentry['events']), 2)

    def test_3v3_rl_observation_isolation_and_battle_policy_switch_support(self):
        quag = self._prepared('quagsire', fast='MUD_SHOT', charged=['EARTHQUAKE', 'SLUDGE_BOMB'],
                              ivs={'attack': 4, 'defense': 15, 'hp': 10}, level=28.5)
        mim = self._prepared('mimikyu', fast='SHADOW_CLAW', charged=['SHADOW_SNEAK', 'PLAY_ROUGH'], level=25)
        azu = self._prepared('azumarill', fast='BUBBLE', charged=['HYDRO_PUMP', 'ICE_BEAM'],
                             ivs={'attack': 4, 'defense': 15, 'hp': 13}, level=43)
        clod = self._prepared('clodsire', fast='POISON_STING', charged=['SLUDGE_BOMB', 'EARTHQUAKE'],
                              ivs={'attack': 4, 'defense': 14, 'hp': 10}, level=29.5)
        skarm = self._prepared('skarmory', fast='AIR_SLASH', charged=['BRAVE_BIRD', 'FLASH_CANNON'],
                               ivs={'attack': 4, 'defense': 14, 'hp': 12}, level=27)
        wigg = self._prepared('wigglytuff', fast='FEINT_ATTACK', charged=['DAZZLING_GLEAM', 'HYPER_BEAM'],
                              ivs={'attack': 4, 'defense': 15, 'hp': 15}, level=29)

        def team(rows, tag):
            return [{**r, 'combatant_id': f'{tag}_{i}', 'roster_clause_id': r['species']} for i, r in enumerate(rows)]

        handoff = {
            'schema': 'rl-private-3v3-handoff-v1',
            'ruleset_id': 'great-open-1500',
            'own_team': team([quag, mim, azu], 'own'),
            'opponent_team': team([clod, mim, skarm], 'opp'),
        }
        # Test 1: Public observation exposes only revealed opponent slot 0, hiding unseen slot 1 Mimikyu.
        out = run_team3v3_script(
            handoff,
            [['fast', 'fast'], ['wait', 'wait']],
            gamemaster_path=self.gm,
            pvpoke_source=self.pvpoke_source,
        )
        obs = out['final']['observation']
        self.assertEqual(obs['opponent']['active_species'], 'clodsire')
        self.assertEqual(len(obs['opponent']['revealed']), 1)
        self.assertNotIn('mimikyu', [m['species'] for m in obs['opponent']['revealed']])

        # Test 2: Switch clock prevents illegal voluntary switch before 45s has elapsed.
        out_clock = run_team3v3_script(
            handoff,
            [['switch_1', 'wait']],
            gamemaster_path=self.gm,
            pvpoke_source=self.pvpoke_source,
        )
        obs_clock = out_clock['final']['observation']
        self.assertEqual(obs_clock['own']['active_slot'], 1)
        self.assertEqual(obs_clock['own']['team'][1]['disguise'], 'intact')
        self.assertFalse(any(a.startswith('switch_') for a in obs_clock['legal_actions']))

        # Test 2b (T-07 / T-16): Explicit wait must not execute a fallback fast move.
        wait_own = run_team3v3_script(
            handoff,
            [['wait', 'fast'], ['wait', 'wait'], ['wait', 'wait']],
            gamemaster_path=self.gm,
            pvpoke_source=self.pvpoke_source,
        )
        wait_own_replay = wait_own['replay']
        self.assertEqual([e for e in wait_own_replay['events'] if e['actor'] == 0 and e['kind'] == 'fast'], [])
        self.assertEqual(wait_own_replay['state']['sides'][0]['team'][0]['energy_points'], 0)
        opp_lead = wait_own_replay['state']['sides'][1]['team'][0]
        self.assertEqual(opp_lead['hp'], opp_lead['max_hp'])
        self.assertGreater(opp_lead['energy_points'], 0)
        self.assertEqual(len([e for e in wait_own_replay['events'] if e['actor'] == 1 and e['kind'] == 'fast']), 1)

        wait_opp = run_team3v3_script(
            handoff,
            [['fast', 'wait'], ['wait', 'wait'], ['wait', 'wait']],
            gamemaster_path=self.gm,
            pvpoke_source=self.pvpoke_source,
        )
        wait_opp_replay = wait_opp['replay']
        self.assertEqual([e for e in wait_opp_replay['events'] if e['actor'] == 1 and e['kind'] == 'fast'], [])
        self.assertEqual(wait_opp_replay['state']['sides'][1]['team'][0]['energy_points'], 0)
        own_lead = wait_opp_replay['state']['sides'][0]['team'][0]
        self.assertEqual(own_lead['hp'], own_lead['max_hp'])
        self.assertGreater(own_lead['energy_points'], 0)
        self.assertEqual(len([e for e in wait_opp_replay['events'] if e['actor'] == 0 and e['kind'] == 'fast']), 1)

        # Test 3: pvpoke_battle_policy.js switchPrefix / branch allows Mimikyu (with provisional-v1).
        branch_res = self.client.strategy('switch_branch', {
            'lead': quag,
            'safe': mim,
            'opponent_lead': clod,
            'chaser': wigg,
            'shields': [2, 2],
            'bait': [True, True],
            'lead_turns': 2,
            'chase_delay_turns': 2,
        })
        self.assertEqual(branch_res['status'], 'calculated')
        self.assertEqual(branch_res['disguise_model'], 'provisional-v1')
        self.assertIn(branch_res['realized']['safe_disguise'], ('intact', 'busted'))

        # Verify role evaluation refuses unconditional shield-save bonus without 3v3 backline proof.
        role_unverified = evaluate_party_mimikyu_roles(None, None)
        self.assertFalse(role_unverified['unconditional_shield_bonus_applied'])
        self.assertFalse(role_unverified['verified_backline_benefit'])

        base_run = run_team3v3_script(
            handoff, [['fast', 'fast'], ['wait', 'wait']],
            gamemaster_path=self.gm, pvpoke_source=self.pvpoke_source,
            options={'horizon': 6},
        )
        win_sim = {
            'replay': {
                'result': {'outcome': 'self_ko_win'},
                'state': {'sides': [{'team': [{'hp': 120}, {'hp': 110}, {'hp': 150}]}]},
            }
        }
        role_verified = evaluate_party_mimikyu_roles(base_run, win_sim)
        self.assertFalse(role_verified['unconditional_shield_bonus_applied'])
        self.assertTrue(role_verified['verified_backline_benefit'])
        self.assertGreater(role_verified['role_scores']['lead'], role_unverified['role_scores']['lead'])

    def test_6_to_3_eligibility_1v1_vs_3v3_separation_and_future_meta_alignment(self):
        # 1) Competitors Cup 2026 rejects Mimikyu instead of assuming universal legality.
        ok_open, _ = is_species_eligible_for_rules('mimikyu', {'cup_id': 'all'})
        self.assertTrue(ok_open)
        ok_comp, reason = is_species_eligible_for_rules('mimikyu', {'cup_id': 'competitors_cup_2026'})
        self.assertFalse(ok_comp)
        self.assertIn('competitors_cup_2026', reason)

        own_6 = ['quag', 'mim', 'azu', 'clod', 'wigg', 'skarm']
        enemy_6 = ['clod', 'mim', 'azu', 'skarm', 'quag', 'wigg']
        species_map = {
            'quag': 'quagsire', 'mim': 'mimikyu', 'azu': 'azumarill',
            'clod': 'clodsire', 'wigg': 'wigglytuff', 'skarm': 'skarmory',
        }
        matrix = {}
        for o in own_6:
            for e in enemy_6:
                for s in ALL_SHIELDS:
                    matrix[(o, e, s)] = 560 if o == 'mim' else 515

        blocked = choose_three_with_disguise(
            own_6, enemy_6, matrix, species_by_id=species_map,
            rules={'cup_id': 'competitors_cup_2026'},
        )
        self.assertEqual(len(blocked['ineligible_members']), 1)
        self.assertEqual(blocked['ineligible_members'][0]['species'], 'mimikyu')
        for rec in blocked['from_1v1_estimate']['recommendations']:
            self.assertNotIn('mim', rec['selection'])

        # Open Great League allows Mimikyu and separates 1v1 estimate vs actual 3v3 simulations.
        open_sel = choose_three_with_disguise(
            own_6, enemy_6, matrix, species_by_id=species_map,
            rules={'cup_id': 'all'},
            actual_3v3_evaluations={('quag', 'mim', 'azu'): {'outcome': 'self_ko_win', 'turns': 38, 'training_eligible': True}},
        )
        self.assertEqual(open_sel['ineligible_members'], [])
        self.assertTrue(open_sel['distinct_from_1v1_estimate'])
        self.assertFalse(open_sel['assumes_hidden_opponent_selection'])
        self.assertTrue(open_sel['from_3v3_simulation']['based_on_real_3v3'])
        self.assertEqual(open_sel['from_3v3_simulation']['evaluated_triples'][0]['outcome'], 'self_ko_win')

        # 2) Future meta scenario alignment keeps +1-shield approximation strictly comparison-only (§5.5).
        meta_rows = [{'id': e, 'species': species_map[e]} for e in enemy_6]
        scenario = {
            'id': 'builtin:mimikyu_rise',
            'name': 'ミミッキュ普及',
            'weights': {'mimikyu': 5.0, 'clodsire': 3.0, 'azumarill': 2.0},
        }
        fm = evaluate_future_meta_with_mimikyu(['quag', 'mim', 'azu'], meta_rows, matrix, scenario)
        self.assertEqual(fm['disguise_model'], 'provisional-v1')
        self.assertFalse(fm['cleanup_eligible'])
        self.assertFalse(fm['plus_one_shield_as_primary_rank'])
        self.assertIsNotNone(fm['direct_summary_1_1'])
        self.assertIsNotNone(fm['comparison_only_plus_one_shield'])

    def test_3v3_seeded_cmp_tie_and_buff_persistence_across_wait_turns(self):
        gm_data = json.loads(self.gm.read_text(encoding='utf-8'))
        gm_data['moves'].append({
            'moveId': 'NIGHT_SLASH',
            'name': 'Night Slash',
            'type': 'dark',
            'power': 50,
            'energy': 35,
            'energyGain': 0,
            'cooldown': 500,
            'turns': 1,
            'buffs': [2, 0],
            'buffTarget': 'self',
            'buffApplyChance': 0.125,
        })
        for entry in gm_data['pokemon']:
            if entry['speciesId'] == 'quagsire':
                entry['chargedMoves'].append('NIGHT_SLASH')
        custom_gm = self.root / 'gm_night_slash.json'
        custom_gm.write_text(json.dumps(gm_data), encoding='utf-8')

        quag_base = self._prepared(
            'quagsire', fast='MUD_SHOT', charged=['EARTHQUAKE', 'SLUDGE_BOMB'],
            ivs={'attack': 4, 'defense': 15, 'hp': 10}, level=28.5,
        )
        quag_ns = {**quag_base, 'charged1': 'NIGHT_SLASH'}
        mim = self._prepared('mimikyu', fast='SHADOW_CLAW', charged=['SHADOW_SNEAK', 'PLAY_ROUGH'], level=25)
        azu = self._prepared('azumarill', fast='BUBBLE', charged=['HYDRO_PUMP', 'ICE_BEAM'],
                             ivs={'attack': 4, 'defense': 15, 'hp': 13}, level=43)
        clod = self._prepared('clodsire', fast='POISON_STING', charged=['SLUDGE_BOMB', 'EARTHQUAKE'],
                              ivs={'attack': 4, 'defense': 14, 'hp': 10}, level=29.5)

        def team(rows, tag):
            return [{**r, 'combatant_id': f'{tag}_{i}', 'roster_clause_id': f'{r["species"]}_{i}'} for i, r in enumerate(rows)]

        handoff = {
            'schema': 'rl-private-3v3-handoff-v1',
            'ruleset_id': 'great-open-1500',
            'own_team': team([quag_ns, mim, azu], 'own'),
            'opponent_team': team([quag_ns, clod, azu], 'opp'),
        }

        # 1) Equal-attack CMP tie: same seed reproduces, different seeds branch.
        cmp_opts_0 = {
            'seed': 0, 'shields': [0, 0],
            'initial': [[{'hp_points': 1, 'energy_points': 50}, {}, {}],
                        [{'hp_points': 1, 'energy_points': 50}, {}, {}]],
        }
        cmp0_a = run_team3v3_script(handoff, [['charge_0', 'charge_0']], gamemaster_path=custom_gm, pvpoke_source=self.pvpoke_source, options=cmp_opts_0)
        cmp0_b = run_team3v3_script(handoff, [['charge_0', 'charge_0']], gamemaster_path=custom_gm, pvpoke_source=self.pvpoke_source, options=cmp_opts_0)
        self.assertEqual(cmp0_a, cmp0_b)
        self.assertEqual([e['actor'] for e in cmp0_a['replay']['events'] if e['kind'] == 'charged'], [1])
        self.assertEqual([e['actor'] for e in cmp0_a['replay']['events'] if e['kind'] == 'faint'], [0])

        cmp1 = run_team3v3_script(
            handoff, [['charge_0', 'charge_0']],
            gamemaster_path=custom_gm, pvpoke_source=self.pvpoke_source,
            options={**cmp_opts_0, 'seed': 1},
        )
        self.assertEqual([e['actor'] for e in cmp1['replay']['events'] if e['kind'] == 'charged'], [0])
        self.assertEqual([e['actor'] for e in cmp1['replay']['events'] if e['kind'] == 'faint'], [1])

        # 2) Probabilistic buff persists across subsequent wait turns with no new charged move.
        buff_opts_4 = {'seed': 4, 'shields': [0, 0], 'initial': [[{'energy_points': 50}, {}, {}], [{}, {}, {}]]}
        ns_t1 = run_team3v3_script(handoff, [['charge_0', 'wait']], gamemaster_path=custom_gm, pvpoke_source=self.pvpoke_source, options=buff_opts_4)
        ns_t3 = run_team3v3_script(handoff, [['charge_0', 'wait'], ['wait', 'wait'], ['wait', 'wait']], gamemaster_path=custom_gm, pvpoke_source=self.pvpoke_source, options=buff_opts_4)
        self.assertEqual(ns_t1['final']['observation']['own']['team'][0]['buffs'], [2, 0])
        self.assertEqual(ns_t3['final']['observation']['own']['team'][0]['buffs'], [2, 0])

        ns_42 = run_team3v3_script(
            handoff, [['charge_0', 'wait'], ['wait', 'wait'], ['wait', 'wait']],
            gamemaster_path=custom_gm, pvpoke_source=self.pvpoke_source,
            options={**buff_opts_4, 'seed': 42},
        )
        self.assertEqual(ns_42['final']['observation']['own']['team'][0]['buffs'], [0, 0])


if __name__ == '__main__':
    unittest.main()
