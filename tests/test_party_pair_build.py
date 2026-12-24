import unittest

from pvpoke_party_core import ALL_SHIELDS
from pvpoke_party_pair_build import propose


def matchup(ids, opponents, scores=None):
    scores = scores or {}
    return {(x, y, s): scores.get((x, y, s), scores.get((x, y), 400))
            for x in ids for y in opponents for s in ALL_SHIELDS}


class PairBuildTests(unittest.TestCase):
    def test_fills_zero_to_five_locks_without_treating_forms_as_separate_species(self):
        ids = list("abcdefgh") + ["a-shadow"]
        clause = {x: x for x in ids}
        clause["a-shadow"] = "a"
        matrix = matchup(ids, "xy", {("a-shadow", "x"): 590, ("b", "y"): 590})
        for size in range(6):
            with self.subTest(fixed=size):
                locked = list("abcde"[:size])
                field = propose(ids, "xy", matrix, {"x": .5, "y": .5}, locked, clause)
                self.assertEqual(len(field), len({frozenset(row["roster"]) for row in field}))
                self.assertGreaterEqual(len(field), 2)
                for row in field:
                    self.assertTrue(set(locked) <= set(row["roster"]))
                    self.assertEqual(len({clause[x] for x in row["roster"]}), 6)
                    self.assertEqual(len(row["pair_profiles"]), 15)
                    self.assertTrue(all(len(x["by_shield"]) == 9 for x in row["pair_profiles"]))
                self.assertIn("a-shadow" if size == 0 else "a", field[0]["roster"])
        with self.assertRaisesRegex(ValueError, "固定枠に同種"):
            propose(ids, "xy", matrix, {"x": .5, "y": .5}, ["a", "a-shadow"], clause)
        with self.assertRaisesRegex(ValueError, "固定枠に同種"):
            propose(ids, "xy", matrix, {"x": .5, "y": .5}, ["a", "a"], clause)

    def test_fourth_slot_can_cover_the_third_attackers_weakness(self):
        ids = list("abcdef")
        matrix = matchup(ids, "xyz", {
            ("a", "x"): 580, ("b", "y"): 580,
            ("c", "z"): 580, ("d", "x"): 580, ("d", "y"): 580,
        })
        build = propose(ids, "xyz", matrix, dict.fromkeys("xyz", 1 / 3),
                        ["a", "b"], dict(zip(ids, ids)))[0]
        self.assertEqual(build["pairs"][:2], [["a", "b"], ["c", "d"]])
        self.assertEqual(build["stages"][0]["answers"], [{"opponent": "z", "conditions": 9}])
        self.assertEqual({entry["opponent"] for entry in build["stages"][1]["answers"]}, {"x", "y"})

    def test_asymmetric_shields_and_importance_can_change_the_final_slot(self):
        ids = list("abcdefg")
        matrix = matchup(ids, "xy", {("f", "x", (0, 2)): 540, ("g", "y", (2, 0)): 540})
        locked = list("abcde")
        clause = {x: x for x in ids}
        self.assertIn("f", propose(ids, "xy", matrix, {"x": .9, "y": .1}, locked, clause)[0]["roster"])
        self.assertIn("g", propose(ids, "xy", matrix, {"x": .1, "y": .9}, locked, clause)[0]["roster"])

    def test_separate_assignments_share_both_sides_shield_budget(self):
        ids = list("abcdef")
        clause = {x: x for x in ids}
        weights = {"x": .5, "y": .5}
        matrix = matchup(ids, "xy", {(x, y, (2, enemy)): 600
                           for x, y in (("a", "x"), ("b", "y")) for enemy in range(3)})

        def shared():
            return propose(ids, "xy", matrix, weights, ids, clause)[0]["shared_shields"]

        self.assertEqual(shared()["blocked"], 6)
        for enemy_shields in range(3):
            matrix["a", "y", (0, enemy_shields)] = 600
        self.assertEqual(shared()["blocked"], 6)  # a cannot fill both positions.
        matrix["b", "y", (0, 0)] = 600
        self.assertEqual(shared()["covered"], 3)
        matrix.pop(("b", "y", (0, 1)))
        report = propose(ids, "xy", matrix, weights, ids, clause)[0]
        self.assertEqual(report["shared_shields"]["unknown"], 2)
        self.assertEqual(report["shared_shields"]["blocked"], 1)
        self.assertEqual(report["missing_cells"], 1)
        self.assertFalse(report["complete"])

    def test_evaluates_all_opening_pairs_in_the_supplied_field(self):
        ids = [f"a{i:02}" for i in range(48)]
        matrix = matchup(ids, "xy", {(ids[-1], "x"): 590, (ids[-2], "y"): 590})
        weights = {"x": .5, "y": .5}
        clause = {x: x for x in ids}
        field = propose(ids, "xy", matrix, weights, [], clause)
        self.assertEqual(field[0]["search"]["opening_pairs"], 1128)
        self.assertTrue({ids[-1], ids[-2]} <= set(field[0]["roster"]))
        self.assertEqual(field, propose(reversed(ids), "xy", matrix, weights, [], clause))

    def test_shield_report_caps_only_pair_scope_and_excludes_same_species(self):
        ids = list("abcdef")
        opponents = [f"enemy{i:02}" for i in range(25)]
        weights = dict.fromkeys(opponents, 1 / len(opponents))
        clause = {x: x for x in ids + opponents}
        clause[opponents[1]] = opponents[0]
        field = propose(ids, opponents, matchup(ids, opponents), weights, ids, clause)[0]
        self.assertEqual(field["search"]["opponent_count"], 25)
        shared = field["shared_shields"]
        self.assertEqual(shared["target_count"], 24)
        self.assertEqual(shared["excluded_targets"], 1)
        self.assertEqual(shared["conditions"], (276 - 1) * 6)


if __name__ == "__main__":
    unittest.main()
