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

    def test_finalist_limit_is_for_display_not_for_breaking_a_tie(self):
        pool = self.pool + ["i"]
        matrix = {(p, "x", sh): 400 for p in pool for sh in core.ALL_SHIELDS}
        for p, rating in zip("afghi", (620, 501, 510, 520, 550)):
            matrix[p, "x", core.STANDARD] = rating

        def build(limit, **kwargs):
            return core.beam_search(pool, ["x"], matrix, {"x": 1},
                                    locks=self.team[:5], max_finalists=limit, **kwargs)

        for limit in (0, 1, 3, 4):
            with self.subTest(limit=limit):
                result = build(limit)
                self.assertEqual(result["roster"], list("abcdei"))
                self.assertEqual(result["summary"]["backup_coverage"], 1)
                self.assertEqual(len(result["finalists"]), limit)
                if limit:
                    self.assertEqual(result["finalists"][0]["roster"], result["roster"])
        # No search widening, and no change to the battle builder's custom rank.
        self.assertEqual(build(3, width=3)["roster"], list("abcdeh"))
        self.assertEqual(build(0, rank_fn=lambda roster: (0,))["roster"], self.team)
        # A new hole disqualifies #4, but not the next best safe candidate.
        matrix["f", "x", (0, 0)] = matrix["h", "x", (0, 0)] = 510
        self.assertEqual(build(3)["roster"], list("abcdeh"))

    def test_zero_weight_does_not_turn_missing_evidence_into_a_resolved_hole(self):
        targets = ["x", "y"]
        weights = {"x": 1, "y": 0}
        matrix = {(p, e, core.STANDARD): 400 for p in self.pool for e in targets}
        matrix["g", "x", core.STANDARD] = 600
        del matrix["g", "y", core.STANDARD]
        missing = core.team_summary(list("abcdeg"), targets, matrix, weights)
        self.assertEqual(missing["unknown_weight"], 0)
        self.assertEqual(missing["missing"], ["y"])
        self.assertFalse(missing["complete"])
        self.assertEqual(self.swaps(targets, matrix, weights)["items"], [])
        matrix["g", "y", core.STANDARD] = 400
        self.assertEqual(self.swaps(targets, matrix, weights)["items"][0]["resolved"], ["x"])

    def test_empty_roster_has_no_known_coverage_or_losses(self):
        summary = core.team_summary([], ["x"], {}, {"x": 1})
        self.assertEqual(summary["missing"], ["x"])
        self.assertEqual(summary["unknown_weight"], 1)
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["critical"], [])
        self.assertEqual(summary["d0"], 0)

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
