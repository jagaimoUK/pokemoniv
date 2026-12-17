"""Counterexamples established on 69d6620c, independent of Native outcomes."""
from itertools import combinations
import unittest

import pvpoke_party_core as core
from tools.party_quality_experiment import counts, exact_reference


def two_swap():
    # Four locked neutral slots, plus A and B. Losing either unique answer
    # costs more than covering the low-weight fifth opponent.
    pool = list("AB1234CD")
    foes = list("uvwxy")
    answers = {"A": "uv", "B": "wx", "C": "uwy", "D": "vx"}
    ratings = {(p, q, s): 620 if q in answers.get(p, "") else 430
               for p in pool for q in foes for s in core.ALL_SHIELDS}
    return pool, foes, ratings, dict(zip(foes, [.23, .23, .23, .23, .08]))


class QualityReference(unittest.TestCase):
    def test_one_slot_descent_stops_at_a_strict_local_minimum(self):
        pool, foes, cells, weights = two_swap()
        clause = {p: p for p in pool}
        cards = [{"id": p, "roster_clause_id": p} for p in pool]
        fixed = pool[2:6]
        before = core.rank_partial(pool[:6], foes, cells, weights)
        for incumbent in "AB":
            for swap in "CD":
                self.assertGreater(core.rank_partial([incumbent, swap, *fixed], foes, cells, weights), before)
        original = core.iterative_party_optimization(pool[:6], pool, foes, cells, weights,
                                                      clause, locked_slots=[2, 3, 4, 5])
        self.assertEqual(original["status"], "no_improvement")
        best, tied, size = exact_reference(cards, foes, cells, weights, fixed)
        self.assertEqual(size, len(list(combinations("ABCD", 2))))
        self.assertEqual(tied, [tuple("1234CD")])
        self.assertLess(best, before)

    def test_concentration_is_not_three_independent_answers(self):
        own, foes = list("ABC"), list("xyz")
        cells = {(p, q, s): 650 if p == "A" else 450
                 for p in own for q in foes for s in core.ALL_SHIELDS}
        weights = {e: 1/3 for e in foes}
        profile = core.team_summary(own, foes, cells, weights)
        self.assertEqual((profile["d0"], profile["d1"]), (0, 1))
        self.assertEqual(core.max_matching(own, foes, cells), 1)
        del cells["C", "y", (2, 2)]
        self.assertFalse(core.team_summary(own, foes, cells, weights)["complete"])
        self.assertNotIn("matching", core.assignment_report(own, foes, cells))

    def test_weak_two_shield_candidate_and_distinct_hypotheses(self):
        base = dict(species="azumarill", fast="BUBBLE", charged1="ICE_BEAM",
                    charged2="PLAY_ROUGH", atk=0, **{"def": 15}, hp=15)
        variants = [base, {**base, "atk": 1}, {**base, "charged1": "HYDRO_PUMP"}]
        entries = [dict(p, id=core.combatant_id(p)) for p in variants]
        weights = core.weight_rows(entries + [entries[0]])
        self.assertEqual(len(weights), 3)
        self.assertAlmostEqual(sum(weights.values()), 1)
        cells = {(p, q, s): 610 if (p == "A") == (s == (2, 2)) else 430
                 for p in "AB" for q in weights for s in core.ALL_SHIELDS}
        self.assertLess(core.rank_partial(["A"], weights, cells, weights),
                        core.rank_partial(["B"], weights, cells, weights))
        for shield in [(0, 0), (1, 1)]:
            self.assertEqual(core.team_summary(["B"], weights, cells, weights, shield)["d0"], 0)
            self.assertEqual(core.team_summary(["A"], weights, cells, weights, shield)["d0"], 1)

    def test_no_credit_or_loss_for_incomplete_trials(self):
        rows = [[s] for s in ("timeout", "time_budget", "unsupported", "simultaneous_ko",
                              "opponent_ko_win", "self_ko_win")]
        self.assertEqual(counts(rows), dict(requested=6, completed=3, wins=1, losses=1,
                                             draws=1, timeouts=1, other_uncomputed=2))
