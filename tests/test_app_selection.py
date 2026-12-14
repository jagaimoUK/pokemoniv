"""Rule regressions: preserve specialist roles, refuse loss-only improvements,
compare all modes and keep the established GPT path compatible.
"""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from pvpoke_app_selection import recommend, search_string, validate_policy
from pvpoke_selection_matrix import SelectionMatrix, SHIELDS, MODES
from pvpoke_iv_workflow import IVWorkflow
from test_iv_workflow import CANDIDATE, IVS, FakeBackend


def matrix(rows, opponents=None):
    opponents = opponents or ['Corviknight', 'Quagsire', 'Feraligatr'][:len(next(iter(rows.values())))]
    return SelectionMatrix(opponents, list(rows),
                           {s: {iv: list(r) for iv, r in rows.items()} for s in SHIELDS}, {})


class AppSelectionTests(unittest.TestCase):
    def test_three_specialists_survive_with_low_average(self):
        data = matrix({'0/11/12': [506, 350, 200], '3/13/8': [490, 600, 499],
                       '2/15/13': [480, 490, 510]})
        result = recommend({'default': data}, CANDIDATE, 'Quagsire', ['Corviknight'])
        rows = {r['ivs']: r for r in result['recommendations']}
        self.assertEqual(set(rows), set(data.candidates))
        self.assertEqual(rows['3/13/8']['grade'], 'Sランク')
        self.assertEqual(rows['0/11/12']['grade'], 'Aランク')
        self.assertEqual(rows['0/11/12']['search_string'], 'Quagsire&0attack&3defense&3hp')
        self.assertEqual(result['total_ratings_checked'], 54)

    def test_gourgeist_emits_comparable_default_axis_for_normal_and_detailed(self):
        a, b = '0/11/12', '3/13/8'
        data = matrix({a: [550, 500, 480], b: [550, 500, 480]})
        alternate = matrix({a: [600, 490, 480], b: [600, 490, 480]})
        detailed = {'default': data, **{mode: alternate for mode in MODES[1:]}}
        normal_result = recommend({'default': data}, {**CANDIDATE, 'species': 'gourgeist_small'},
                                  'Gourgeist (Small)', ['Quagsire'])
        detailed_result = recommend(detailed, {**CANDIDATE, 'species': 'gourgeist_super'},
                                    'Gourgeist (Super)', ['Quagsire'])
        summary = normal_result['size_comparison']
        other = detailed_result['size_comparison']
        self.assertEqual((summary['axis'], summary['focus']), (other['axis'], other['focus']))
        self.assertEqual(summary['focus'], '010' * 6)
        self.assertEqual(summary['rows'][a]['outcomes'], '210' * 6)
        self.assertEqual(summary['rows'][a]['outcomes'], summary['rows'][b]['outcomes'])
        self.assertEqual(summary['rows'][a]['mean'], other['rows'][a]['mean'])
        self.assertIn('&xs', summary['rows'][a]['search_string'])
        self.assertIn('&xxl', other['rows'][a]['search_string'])
        self.assertNotIn('size_comparison', recommend({'default': data}, CANDIDATE, 'Quagsire'))

    def test_gourgeist_keeps_viable_roles_beyond_the_local_save_limit(self):
        rows = {f'{i}/15/15': [600 if i == j else 300 for j in range(6)] for i in range(6)}
        rows['15/15/15'] = [100] * 6
        data = matrix(rows, ['Opponent ' + str(i) for i in range(6)])
        result = recommend({'default': data}, {**CANDIDATE, 'species': 'gourgeist_average'}, 'Gourgeist')
        self.assertEqual(len(result['recommendations']), 4)
        self.assertEqual(set(result['size_comparison']['rows']), set(rows) - {'15/15/15'})
        self.assertTrue(all('&!xxs&!xs&!xl&!xxl' in row['search_string']
                            for row in result['size_comparison']['rows'].values()))

    def test_loss_only_rating_lead_is_reviewed_not_recommended(self):
        data = matrix({'0/11/12': [480, 450], '3/13/8': [450, 480]})
        result = recommend({'default': data}, CANDIDATE, 'Quagsire')
        self.assertFalse(result['recommendations'])
        self.assertEqual(len(result['review_candidates']), 2)

    def test_strict500_boundary_and_exact_draw(self):
        data = matrix({'0/11/12': [500, 450], '3/13/8': [499, 510]})
        result = recommend({'default': data}, CANDIDATE, 'Quagsire')
        events = {r['ivs']: r['evidence'] for r in result['recommendations']}
        self.assertEqual(events['0/11/12'][0]['kind'], 'unique_eq500')
        self.assertEqual(events['3/13/8'][0]['kind'], 'unique_gt500')

    def test_dominance_requires_same_rival_across_all24_conditions(self):
        a, b = '0/11/12', '3/13/8'
        simple = matrix({a: [550], b: [500]})
        reverse = matrix({a: [480], b: [510]})
        detailed = {'default': simple, **{m: reverse for m in MODES[1:]}}
        result = recommend(detailed, CANDIDATE, 'Quagsire')
        self.assertFalse(result['dominated_by'])
        self.assertEqual(len(result['recommendations']), 2)
        self.assertEqual(result['condition_count'], 24)
        self.assertEqual(result['total_ratings_checked'], 48)

    def test_equivalent_alternatives_and_strict_dominance(self):
        data = matrix({'0/11/12': [510, 520], '3/13/8': [510, 520], '2/15/13': [500, 520]})
        result = recommend({'default': data}, CANDIDATE, 'Quagsire')
        self.assertEqual(len(result['recommendations']), 1)
        self.assertEqual(result['recommendations'][0]['equivalent_candidates'][0]['ivs'], '3/13/8')
        self.assertIn('2/15/13', result['dominated_by'])

    def test_unique_win_must_include_dominated_rivals(self):
        data = matrix({'0/11/12': [550], '3/13/8': [540]})
        result = recommend({'default': data}, CANDIDATE, 'Quagsire', ['Corviknight'])
        row = result['recommendations'][0]
        self.assertEqual(row['grade'], 'Sランク')
        self.assertEqual(row['evidence'][0]['kind'], 'available_matchup')
        self.assertEqual(row['evidence'][0]['next_best'], 540)

    def test_box_first_cap_and_every_candidate_accounted_for(self):
        rows = {f'{i}/10/8': [510 if i == j else 490 for j in range(15)] for i in range(15)}
        result = recommend({'default': matrix(rows, [f'Opponent {i}' for i in range(15)])}, CANDIDATE, 'Quagsire')
        self.assertEqual(len(result['recommendations']), 4)
        self.assertEqual(len(result['additional_candidates']), 11)
        self.assertEqual(result['recommendations'][0]['grade'], 'Sランク')
        self.assertEqual(result['total_ratings_checked'], 15 * 15 * 6)

    def test_win_subset_is_covered_despite_higher_rating_on_shared_win(self):
        a, b = '0/11/12', '3/13/8'
        data = matrix({a: [550, 550], b: [700, 490]})
        result = recommend({'default': data}, CANDIDATE, 'Quagsire')
        self.assertEqual([r['ivs'] for r in result['recommendations']], [a])
        self.assertEqual(result['covered_candidates'][0]['covered_by'], a)
        self.assertEqual(result['covered_candidates'][0]['ivs'], b)
        self.assertFalse(result['dominated_by'])  # Outcome coverage != Rating dominance.
        self.assertEqual(result['policy']['version'], 'box-first-v3')
        self.assertEqual(result['total_ratings_checked'], 24)

    def test_same_outcomes_have_one_representative_and_preserve_alternatives(self):
        a, b, c = '0/11/12', '3/13/8', '2/15/13'
        result = recommend({'default': matrix({a: [550, 520], b: [520, 550], c: [520, 550]})},
                           CANDIDATE, 'Quagsire')
        self.assertEqual(len(result['recommendations']), 1)
        self.assertEqual(len(result['covered_candidates']), 1)
        seen = set()
        for row in result['recommendations'] + result['covered_candidates']:
            seen.add(row['ivs'])
            seen.update(e['ivs'] for e in row['equivalent_candidates'])
        self.assertEqual(seen, {a, b, c})

    def test_repeated_kingdra_wins_show_real_difference_and_remove_covered_iv(self):
        # Both retained IVs beat Kingdra at 0/1 with an identical Rating.
        # A third IV has a HIGHER Kingdra Rating but no additional wins.
        # The summary of the second IV must explain its actual distinct role.
        a, b, redundant = '5/13/4', '4/10/6', '0/10/0'
        data = matrix({a: [511, 530], b: [511, 490],
                       redundant: [510, 480]}, ['Kingdra', 'Other'])
        data.ratings['s0'][redundant] = [560, 480]
        data.ratings['i0y1'][a] = [511, 450]
        data.ratings['i0y1'][b] = [511, 550]
        result = recommend({'default': data}, CANDIDATE, 'Annihilape')
        kept = {r['ivs']: r for r in result['recommendations']}
        self.assertEqual(set(kept), {a, b})
        self.assertEqual(result['explanation_version'], 'pairwise-v1')
        self.assertEqual({r['ivs'] for r in result['covered_candidates']}, {redundant})
        self.assertIn(result['covered_candidates'][0]['covered_by'], {a, b})
        latter = next(r for r in result['recommendations'] if r['rank'] == 2)
        self.assertEqual(latter['comparison_peer'], result['recommendations'][0]['ivs'])
        self.assertTrue(latter['comparison_differences'])
        for event in latter['comparison_differences']:
            self.assertGreater(event['rating'] > 500, event['peer_rating'] > 500)
            self.assertEqual(event['opponent'], 'Other')
        self.assertEqual(result['total_ratings_checked'], 3 * 2 * 6)

    def test_draw_on_other_matchup_is_not_discarded(self):
        a, b = '0/11/12', '3/13/8'
        result = recommend({'default': matrix({a: [550, 550, 490], b: [700, 490, 500]})},
                           CANDIDATE, 'Quagsire')
        self.assertEqual(len(result['recommendations']), 2)
        self.assertFalse(result['covered_candidates'])

    def test_same_opponent_different_shield_role_survives(self):
        a, b = '0/11/12', '3/13/8'
        data = matrix({a: [550], b: [490]})
        data.ratings['i0y1'][a] = [490]
        data.ratings['i0y1'][b] = [550]
        result = recommend({'default': data}, CANDIDATE, 'Quagsire')
        self.assertEqual(len(result['recommendations']), 2)
        self.assertFalse(result['covered_candidates'])

    def test_covering_candidate_must_itself_be_retained(self):
        a, b, c = '0/11/12', '3/13/8', '2/15/13'
        result = recommend({'default': matrix({a: [530, 530, 530], b: [600, 600, 490],
                                              c: [700, 490, 490]})}, CANDIDATE, 'Quagsire')
        self.assertEqual([r['ivs'] for r in result['recommendations']], [a])
        self.assertEqual({r['ivs']: r['covered_by'] for r in result['covered_candidates']}, {b: a, c: a})

    def test_multiple_retained_candidates_cannot_jointly_cover_another(self):
        a, b, c = '0/11/12', '3/13/8', '2/15/13'
        data = matrix({a: [550, 550, 490, 490], b: [490, 490, 550, 550],
                       c: [650, 490, 650, 490]}, ['X1', 'X2', 'Y1', 'Y2'])
        result = recommend({'default': data}, CANDIDATE, 'Quagsire')
        self.assertEqual(len(result['recommendations']), 3)
        self.assertFalse(result['covered_candidates'])

    def test_invalid_policy_and_missing_mode_fail_before_battle(self):
        for v in [0, float('nan'), float('inf'), True, '20']:
            with self.assertRaises(ValueError):
                validate_policy({'meaningful_win_lead': v})
        with self.assertRaises(ValueError):
            recommend({'rank1': matrix({'0/11/12': [510]})}, CANDIDATE, 'Quagsire')
        backend = FakeBackend()
        with self.assertRaises(ValueError):
            IVWorkflow(backend).run(CANDIDATE, IVS, report_format='app', selection_policy={'meaningful_win_lead': 0})
        self.assertEqual(backend.run_count, 0)

    def test_threshold_controls_winning_margins_only(self):
        data = matrix({'0/11/12': [550, 530], '3/13/8': [520, 550]})
        result = recommend({'default': data}, CANDIDATE, 'Quagsire', policy={'meaningful_win_lead': 50})
        self.assertEqual(len(result['recommendations']), 1)
        self.assertEqual(result['recommendations'][0]['grade'], 'Sランク')
        self.assertEqual(len(result['review_candidates']), 1)

    def test_missing_focus_is_visible(self):
        result = recommend({'default': matrix({'0/11/12': [510]})}, CANDIDATE, 'Quagsire', ['missing'])
        self.assertEqual(result['unmatched_focus'], ['missing'])

    def test_shadow_and_iv_buckets(self):
        self.assertEqual(search_string('Blastoise', '0/5/15', True), 'Blastoise&0attack&1defense&4hp&shadow')
        self.assertEqual(search_string('Quagsire', '6/11/14'), 'Quagsire&2attack&3defense&3hp')

    def test_all_regional_forms_use_go_region_keyword_without_parentheses(self):
        cases = [
            ("Wooper (Paldean)", "wooper_paldean", "Wooper&paldea"),
            ("Raichu (Alolan)", "raichu_alolan", "Raichu&alola"),
            ("Zigzagoon (Galarian)", "zigzagoon_galarian", "Zigzagoon&galar"),
            ("Growlithe (Hisuian)", "growlithe_hisuian", "Growlithe&hisui"),
            ("Paldean Wooper", None, "Wooper&paldea"),
            ("Alolan Raichu", None, "Raichu&alola"),
            ("Zigzagoon", "zigzagoon_galarian", "Zigzagoon&galar"),
            ("Wooper (Paldean)", None, "Wooper&paldea"),
        ]
        for name, sid, expected_prefix in cases:
            with self.subTest(name=name, sid=sid):
                result = search_string(name, "13/8/11", species_id=sid)
                self.assertEqual(
                    result, expected_prefix + "&3attack&2defense&3hp")

    def test_pvpoke_parenthetical_form_labels_are_not_go_search_names(self):
        cases = [
            ("Minior (Core)", "minior_core", "Minior"),
            ("Minior (Meteor)", "minior_meteor", "Minior"),
            ("Minior（Core）", "minior_core", "Minior"),
            ("Rotom (Wash)", "rotom_wash", "Rotom"),
            ("Dialga (Origin)", "dialga_origin", "Dialga"),
            ("Deoxys (Defense)", "deoxys_defense", "Deoxys"),
        ]
        for name, sid, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(
                    search_string(name, "0/11/12", species_id=sid),
                    expected + "&0attack&3defense&3hp")

    def test_shadow_regional_and_unrelated_forms_remain_distinct(self):
        self.assertEqual(
            search_string("Wooper (Paldean) (Shadow)", "13/8/11",
                          True, "wooper_paldean_shadow"),
            "Wooper&paldea&3attack&2defense&3hp&shadow")
        self.assertEqual(
            search_string("Wooper", "13/8/11", species_id="wooper"),
            "Wooper&3attack&2defense&3hp")
        self.assertEqual(
            search_string("Dialga (Origin)", "13/8/11", species_id="dialga_origin"),
            "Dialga&3attack&2defense&3hp")
        self.assertEqual(
            search_string("Paldean Wooper", "13/8/11", True,
                          "wooper_paldean_shadow"),
            "Wooper&paldea&3attack&2defense&3hp&shadow")

    def test_verified_workflow_and_cached_app_results(self):
        backend = FakeBackend()
        backend.candidate_name = lambda sid: 'Quagsire'
        runner = IVWorkflow(backend)
        ref = runner.run(CANDIDATE, IVS, report_format='app', wait_seconds=0)['run_ref']
        backend.state = 'done'
        with patch.object(backend, '_zip', wraps=backend._zip) as download:
            first = runner.result(ref)
            self.assertEqual(first['selection']['format'], 'app-recommendations-v1')
            self.assertEqual(first['total_ratings_checked'], 24)
            first['selection']['recommendations'].clear()
            self.assertTrue(runner.result(ref)['selection']['recommendations'])
            self.assertEqual(download.call_count, 1)
        backend.time = 'changed'
        with self.assertRaisesRegex(ValueError, 'identity changed'):
            runner.result(ref)

    def test_real_saved_production_ratings_used_without_recalculation(self):
        fixture = json.loads((Path(__file__).parent / 'phase3_full_production_baseline.json').read_text())
        ivs = fixture['metadata']['candidate_ivs']
        conditions = fixture['conditions']
        names = conditions['s0'][0]['opponents']
        data = SelectionMatrix(names, ivs, {
            s: {iv: row['ratings'] for iv, row in zip(ivs, conditions[s])} for s in SHIELDS
        }, {})
        result = recommend({'default': data}, CANDIDATE, 'Quagsire')
        self.assertEqual(result['total_ratings_checked'], 3 * 87 * 6)
        seen = set(result['dominated_by']) | {r['ivs'] for r in result['review_candidates']}
        for row in result['additional_candidates']:
            seen.add(row['ivs'])
            seen.update(e['ivs'] for e in row.get('equivalent_candidates', []))
        for row in result['covered_candidates']:
            seen.add(row['ivs'])
            seen.update(e['ivs'] for e in row['equivalent_candidates'])
        for row in result['recommendations']:
            seen.add(row['ivs'])
            seen.update(e['ivs'] for e in row['equivalent_candidates'])
            for e in row['evidence']:
                self.assertEqual(e['rating'], data.ratings[e['shield']][row['ivs']][names.index(e['opponent'])])
        self.assertEqual(seen, set(ivs))

    def test_mainstay_champion_keeps_opponent_index_for_disguise_sandbox_matchups(self):
        from pvpoke_app_selection import _attach_sandbox_matchups

        # `b` wins both matchups (2 wins = champion) without ever being single-cell `best`
        # or having a 20-pt lead margin (held -> "mainstay"), while `a` and `c` each win one.
        a, b, c = '0/11/12', '3/13/8', '2/15/13'
        data = SelectionMatrix(
            ['Mimikyu', 'Quagsire'], [a, b, c],
            {s: {a: [518, 490], b: [510, 510], c: [490, 518]} for s in SHIELDS},
            {'cp_cap': 1500, 'max_level': 50, 'rules': {'league': 'great', 'cup_id': 'all'},
             'candidate_battle_levels': {a: 25.0, b: 24.5, c: 24.0}},
        )
        sel = recommend({'default': data}, {'species': 'rattata_alolan', 'fast': 'QUICK_ATTACK',
                                          'charged1': 'CRUNCH', 'charged2': 'HYPER_FANG'}, 'Rattata (Alolan)')
        ev = sel['recommendations'][0]['evidence'][0]
        self.assertEqual(ev['kind'], 'mainstay')
        self.assertIn('opponent_index', ev)
        report = [
            {'mode': 'default', 'species': 'mimikyu', 'fast': 'SHADOW_CLAW', 'charged1': 'PLAY_ROUGH',
             'charged2': 'SHADOW_BALL', 'atk': 0, 'def': 15, 'hp': 15, 'level': 35.0},
            {'mode': 'default', 'species': 'quagsire', 'fast': 'MUD_SHOT', 'charged1': 'AQUA_TAIL',
             'charged2': 'STONE_EDGE', 'atk': 0, 'def': 15, 'hp': 15, 'level': 28.5},
            {'mode': 'default', 'species': 'swampert', 'fast': 'MUD_SHOT', 'charged1': 'HYDRO_CANNON',
             'charged2': 'EARTHQUAKE', 'atk': 0, 'def': 14, 'hp': 14, 'level': 19.0},
            {'mode': 'default', 'species': 'azumarill', 'fast': 'BUBBLE', 'charged1': 'ICE_BEAM',
             'charged2': 'PLAY_ROUGH', 'atk': 0, 'def': 15, 'hp': 15, 'level': 45.5},
        ]
        _attach_sandbox_matchups(sel, {'species': 'rattata_alolan', 'fast': 'QUICK_ATTACK',
                                       'charged1': 'CRUNCH', 'charged2': 'HYPER_FANG'}, {'default': data}, report)
        # Also verify legacy evidence lacking opponent_index does not raise KeyError.
        sel['recommendations'][0]['evidence'][0].pop('opponent_index', None)
        _attach_sandbox_matchups(sel, {'species': 'rattata_alolan', 'fast': 'QUICK_ATTACK',
                                       'charged1': 'CRUNCH', 'charged2': 'HYPER_FANG'}, {'default': data}, report)


if __name__ == '__main__':
    unittest.main()

