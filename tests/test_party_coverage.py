"""Static search and swap explanations must use the same complete evidence."""
import unittest

import pvpoke_party_core as core


class PartyCoverageTests(unittest.TestCase):
    def setUp(self):
        self.team = list("abcdef")
        self.pool = self.team + ["g", "h"]
        self.clause = {p: p for p in self.pool}
        self.locked = list(range(5))

    def swaps(self, targets, matrix, weights, candidates=("g",)):
        return core.recommend_single_swaps(
            self.team, candidates, targets, matrix, weights, self.clause,
            locked_slots=self.locked)

    def test_a_hole_promoted_to_the_visible_top_15_is_not_a_new_loss(self):
        targets = list(range(16))
        matrix = {(p, x, core.STANDARD): 400 for p in self.pool for x in targets}
        matrix["g", 0, core.STANDARD] = 600
        result = self.swaps(targets, matrix, {x: 1/16 for x in targets})
        item = result["items"][0]
        self.assertEqual(len(result["baseline"]["critical"]), 15)
        self.assertEqual(len(item["after"]["critical"]), 15)
        self.assertEqual(item["resolved"], [0])
        self.assertEqual(item["new_holes"], [])

    def test_real_gain_and_loss_below_the_cut_are_reported(self):
        targets = list(range(18))
        matrix = {(p, x, core.STANDARD): 400 for p in self.pool for x in targets}
        matrix["g", 15, core.STANDARD] = 610
        matrix["g", 16, core.STANDARD] = 610
        matrix["f", 17, core.STANDARD] = 610
        result = self.swaps(targets, matrix, {x: 1/18 for x in targets})
        item = result["items"][0]
        self.assertEqual(result["baseline"]["critical"], item["after"]["critical"])
        self.assertEqual(item["resolved"], [15, 16])
        self.assertEqual(item["new_holes"], [17])

    def test_backup_only_breaks_ties_on_the_same_known_shield_condition(self):
        targets = ["x", "y"]
        weights = {"x": .75, "y": .25}
        matrix = {(p, e, core.STANDARD): 400 for p in self.pool for e in targets}
        for e in targets:
            matrix["a", e, core.STANDARD] = 630
            matrix["f", e, core.STANDARD] = 501
            matrix["g", e, core.STANDARD] = 550 if e == "x" else 501
            matrix["h", e, core.STANDARD] = 501 if e == "x" else 680
            matrix["g", e, (0, 2)] = 0
            matrix["h", e, (0, 2)] = 900
        def build():
            return core.beam_search(self.pool, targets, matrix, weights,
                                    locks=self.team[:5], clause=self.clause)["roster"]

        # Swap candidates have only 2-2 evidence. Show the margin, don't
        # recommend a change on it alone, nor borrow data from another shield.
        self.assertEqual(self.swaps(targets, matrix, weights, ("h", "g"))["items"], [])
        self.assertEqual(build(), self.team)
        for p in self.pool:
            for e in targets:
                for sh in core.ALL_SHIELDS:
                    matrix.setdefault((p, e, sh), 400)
        self.assertEqual(build(), list("abcdeg"))
        old = core.team_summary(self.team, targets, matrix, weights)
        new = core.team_summary(build(), targets, matrix, weights)
        self.assertEqual(old["backup_coverage"], .02)
        self.assertEqual(new["backup_coverage"], .755)
        for key in ("d0", "severity0", "d1", "coverage", "unknown_weight"):
            self.assertEqual(old[key], new[key])
        # A new hole against even a low-weight opponent or an incomplete
        # directional comparison must not promote that challenger.
        for sh in core.ALL_SHIELDS:
            if sh == (2, 2):
                continue
            with self.subTest(shield=sh):
                matrix["f", "y", sh] = 600
                matrix["h", "y", sh] = 400
                self.assertEqual(build(), self.team)
                matrix["f", "y", sh] = 400
        del matrix["g", "y", (1, 1)]
        del matrix["h", "y", (0, 0)]
        self.assertEqual(build(), self.team)
        del matrix["g", "y", core.STANDARD]
        self.assertEqual(self.swaps(targets, matrix, weights)["items"], [])

    def test_other_shields_keep_their_own_holes_even_if_2_2_improves(self):
        matrix = {(p, "x", sh): 400 for p in self.pool for sh in core.ALL_SHIELDS}
        matrix["a", "x", (2, 2)] = 610
        matrix["f", "x", (2, 2)] = 501
        matrix["g", "x", (2, 2)] = 548
        matrix["f", "x", (0, 0)] = 700
        del matrix["g", "x", (0, 2)]
        result = core.compare_single_swap(self.team, 5, "g", ["x"], matrix, {"x": 1})
        cases = result["by_shield"]
        self.assertEqual(len(cases), 9)
        self.assertEqual(cases["2-2"]["benefits"][0]["after_backup"], 548)
        self.assertEqual(cases["2-2"]["after"]["backup_coverage"], .96)
        self.assertEqual(cases["0-0"]["after"]["d0"], 1)
        self.assertEqual(cases["0-0"]["cost_count"], 1)
        self.assertEqual(cases["0-2"]["after"]["unknown_weight"], 1)
        self.assertEqual(cases["0-2"]["cost_count"], 0)
        self.assertEqual(cases["2-0"]["after"]["unknown_weight"], 0)
