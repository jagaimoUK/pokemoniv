import unittest
from pvpoke_party_core import ALL_SHIELDS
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
