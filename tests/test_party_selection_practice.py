import unittest
from pvpoke_party_core import ALL_SHIELDS, static_bounds
from pvpoke_party_selection_practice import review_after_choice


class SelectionPracticeTests(unittest.TestCase):
    own = tuple("abcdef")
    opponents = tuple("uvwxyz")
    choice = tuple("bca")
    matrix = {(a, b, s): 300 + 60 * i + 10 * j for i, a in enumerate('abcdef')
              for j, b in enumerate('uvwxyz') for s in ALL_SHIELDS}

    def test_submitted_order_and_statistical_boundary(self):
        out = review_after_choice(self.choice, self.own, self.opponents, self.matrix,
                                  suggested=[tuple("fed"), tuple("bcg")])
        self.assertEqual(out["selected"]["selection"], list(self.choice))
        self.assertEqual(len({tuple(x["selection"]) for x in out["opponent_patterns"]}), 120)
        self.assertFalse(out["backline_order_scored"])
        self.assertEqual(len(out["alternatives"]), 3)
        self.assertTrue(all(x["delta_from_selection"] is not None for x in out["alternatives"]))
        self.assertEqual(out["kind"], "static_relative_comparison")

    def test_missing_data_is_not_a_loss(self):
        out = review_after_choice(self.choice, self.own, self.opponents, {})
        self.assertIsNone(out["selected"]["relative_floor"])
        self.assertTrue(all(x["delta_from_selection"] is None for x in out["alternatives"]))

    def test_same_opposing_columns_for_user_and_two_other_legal_choices(self):
        # Distinct static conditions representing an axis lead, an axis saved
        # in reserve, and an opponent whose order leaves our predicted axis out.
        suggested = (tuple("dae"), tuple("fed"))
        out = review_after_choice(self.choice, self.own, self.opponents, self.matrix,
                                  suggested=suggested)
        rows = out["comparison"]
        self.assertEqual([r["selection"] for r in rows],
                         [list(self.choice), *map(list, suggested)])
        scenarios = ("uvw", "wvu", "xyz")
        for row in rows:
            actual = {tuple(cell["selection"]): cell["floor"] for cell in row["cells"]}
            for scenario in scenarios:
                lead, *backs = scenario
                ordered = (lead, *sorted(backs))
                self.assertEqual(actual[ordered], static_bounds(
                    row["selection"], ordered, self.matrix)[0])
        self.assertEqual(len({tuple(c["selection"]) for c in rows[0]["cells"]}), 60)
        self.assertEqual(len(out["opponent_patterns"]), 120)

    def test_matrix_hole_is_unknown_in_every_affected_row(self):
        matrix = dict(self.matrix)
        for shields in ALL_SHIELDS:
            del matrix["b", "u", shields]
        out = review_after_choice(self.choice, self.own, self.opponents, matrix,
                                  suggested=[tuple("fed")])
        actual = {tuple(c["selection"]): c["floor"] for c in
                  out["comparison"][0]["cells"]}
        self.assertIsNone(actual[tuple("uvw")])
        self.assertIsNotNone(actual[tuple("xyz")])

    def test_legal_constraints_apply(self):
        with self.assertRaises(ValueError):
            review_after_choice(tuple("aab"), self.own, self.opponents, self.matrix)
        with self.assertRaises(ValueError):
            review_after_choice(self.choice, self.own, self.opponents, self.matrix,
                                mega_ids={"a", "b"}, max_megas=1)


class PracticeOpponentTests(unittest.TestCase):
    from pvpoke_team_battle import EVAL_SHIELDS
    own = tuple('abcdef')
    enemy = tuple('uvwxyz')

    def matrix(self, value):
        return {(a, b, s): value(a, b, s) for a in self.own for b in self.enemy
                for s in self.EVAL_SHIELDS}

    def test_classification_conservative_and_from_player_view(self):
        from pvpoke_party_selection_practice import coverage_band
        cases = [(lambda a,b,s: 590, 'easy'), (lambda a,b,s: 410, 'hard'),
                 (lambda a,b,s: 500, 'even'),
                 (lambda a,b,s: 590 if s == (2,2) else 410, None)]
        for fn, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(coverage_band(self.own, self.enemy, self.matrix(fn),
                                               self.EVAL_SHIELDS), expected)
        incomplete = self.matrix(lambda *x: 590)
        incomplete.pop(next(iter(incomplete)))
        self.assertIsNone(coverage_band(self.own,self.enemy,incomplete,self.EVAL_SHIELDS))

    def test_draw_does_not_silently_return_wrong_band_or_use_unneeded_matrix(self):
        from random import Random
        from pvpoke_party_selection_practice import choose_practice_opponent
        from unittest.mock import Mock
        roster = [{'combatant_id': k} for k in self.enemy]
        own = [{'combatant_id': k} for k in self.own]
        simulate = Mock(return_value=self.matrix(lambda *x: 400))
        self.assertEqual(choose_practice_opponent('random',[roster],own,simulate,Random(2),self.EVAL_SHIELDS),(roster,None))
        simulate.assert_not_called()
        self.assertEqual(choose_practice_opponent('hard',[roster],own,simulate,Random(2),self.EVAL_SHIELDS),(roster,'hard'))
        with self.assertRaisesRegex(ValueError,'見つかりません'):
            choose_practice_opponent('easy',[roster],own,simulate,Random(2),self.EVAL_SHIELDS)
        with self.assertRaisesRegex(ValueError,'相性補完'):
            choose_practice_opponent('random',[],own,simulate,Random(2),self.EVAL_SHIELDS)

    def test_bounded_recovery_preserves_mode_and_quality(self):
        from random import Random
        from pvpoke_party_selection_practice import FALLBACK_EXACT_LIMIT, recover_practice_opponent
        from unittest.mock import Mock
        roster = [{'combatant_id': k, 'roster_clause_id': k} for k in 'uvwxyz123']
        own = [{'combatant_id': k} for k in self.own]
        matrix = {(a,b['combatant_id'],sh):500 for a in self.own for b in roster for sh in self.EVAL_SHIELDS}
        simulate = Mock(return_value=matrix)
        verify = Mock(side_effect=lambda r: tuple(r))
        result = recover_practice_opponent('even',own,roster,simulate,self.EVAL_SHIELDS,verify,Random(90))
        self.assertEqual(len(result),6)
        self.assertEqual(len({tuple(x.args[0]) for x in verify.call_args_list}),FALLBACK_EXACT_LIMIT)
        verify.reset_mock()
        self.assertEqual(recover_practice_opponent('even',own,list(reversed(roster)),simulate,
                           self.EVAL_SHIELDS,verify,Random(90)),result)
        verify.assert_called()
        verify.reset_mock()
        self.assertIsNone(recover_practice_opponent('easy',own,roster,simulate,self.EVAL_SHIELDS,verify,Random(90)))
        verify.assert_not_called()
        simulate.reset_mock()
        for mode in ('random','hard'):
            self.assertIsNone(recover_practice_opponent(mode,own,roster,simulate,self.EVAL_SHIELDS,verify,Random(90)))
        simulate.assert_not_called()
        verify.side_effect=lambda r: None
        self.assertIsNone(recover_practice_opponent('even',own,roster,simulate,self.EVAL_SHIELDS,verify,Random(90)))

    def test_empty_band_is_distinct_from_unusable_inputs(self):
        from random import Random
        from pvpoke_party_selection_practice import MissingPracticeBand, choose_practice_opponent
        own = [{'combatant_id': k} for k in self.own]
        roster = [{'combatant_id': k} for k in self.enemy]
        with self.assertRaises(MissingPracticeBand):
            choose_practice_opponent('easy',[roster],own,lambda *a:self.matrix(lambda *x:None),Random(2),self.EVAL_SHIELDS)
        with self.assertRaises(ValueError) as ctx:
            choose_practice_opponent('easy',[],own,lambda *a:{},Random(2),self.EVAL_SHIELDS)
        self.assertNotIsInstance(ctx.exception,MissingPracticeBand)

    def test_search_runs_only_on_missing_band_and_rechecks_top_quality(self):
        from random import Random
        from unittest.mock import Mock, patch
        import pvpoke_team_battle as battle
        from pvpoke_party_selection_practice import MissingPracticeBand

        base = list('abcdef')
        pool = [{'species': k, 'combatant_id': k, 'roster_clause_id': k} for k in 'abcdefghijk']
        meta = [{'combatant_id':k} for k in 'mnopqr']
        matrix = {(p['combatant_id'],m['combatant_id'],sh):600 for p in pool for m in meta
                  for sh in self.EVAL_SHIELDS}
        matrix.pop(('k','m',(2,2)))
        beam = {'finalists':[{'roster':base}]}
        rows = [{'d0':0,'max_shared_weak':2} for _ in range(5)]

        def score(roster, **kwargs):
            tail=roster[-1]
            if tail=='g':
                return 1.141, rows[0]  # just outside existing relative loss tolerance
            if tail=='h':
                return 1.10, {**rows[1], 'd0':.081}
            if tail=='i':
                return 1.10, {**rows[2], 'max_shared_weak':3}
            if tail=='j':
                return 1.10, rows[3]
            if tail=='k':
                self.fail('missing matrix evidence must not be scored')
            return 1.0, rows[4]

        def recover(candidates, verify):
            for tail in 'ghik':
                self.assertIsNone(verify([*base[:5],tail]))
            return verify([*base[:5],'j'])

        weights={r['combatant_id']:1/6 for r in meta}
        attempt=Mock(side_effect=recover)
        kwargs=dict(species={},rng=Random(31),practice_recover=attempt)
        with patch.object(battle,'_member_role_profiles',return_value={}),                 patch.object(battle.core,'beam_search',return_value=beam),                 patch.object(battle,'evaluate_cpu_team',side_effect=score):
            got=battle._build_complementary_teams('random',pool,[],meta,weights,matrix,
                       practice_pick=lambda *args: args[2][0],**kwargs)
            self.assertEqual(got[0],[base])
            attempt.assert_not_called()
            missed=Mock(side_effect=MissingPracticeBand('unavailable'))
            got=battle._build_complementary_teams('random',pool,[],meta,weights,matrix,
                       practice_pick=missed,**kwargs)
            self.assertEqual(got[0],[[*base[:5],'j']])
            attempt.assert_called_once()
            with self.assertRaisesRegex(MissingPracticeBand,'unavailable'):
                battle._build_complementary_teams('random',pool,[],meta,weights,matrix,
                    practice_pick=missed,species={},rng=Random(31),practice_recover=lambda *a:None)

    def test_unavailable_fixed_probe_count_no_unbounded_retry(self):
        from random import Random
        from unittest.mock import Mock, patch
        from pvpoke_party_selection_practice import recover_practice_opponent
        roster = [{'combatant_id':k,'roster_clause_id':k} for k in 'uvwxyz123']
        own = [{'combatant_id':k} for k in self.own]
        simulate, never_verify = Mock(return_value={}), Mock()
        sample=Random.sample
        with patch.object(Random,'sample',autospec=True,side_effect=sample) as bounded:
            self.assertIsNone(recover_practice_opponent('even',own,roster,simulate,
                              self.EVAL_SHIELDS,never_verify,Random(1)))
            self.assertEqual(bounded.call_count,512)
        simulate.assert_called_once()
        never_verify.assert_not_called()
