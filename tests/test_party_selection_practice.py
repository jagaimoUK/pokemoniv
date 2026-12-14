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
