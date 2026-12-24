"""Regression cases for paired budgets in the optional party field view."""
import time
import unittest
from itertools import product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import pvpoke_party_core as core
import pvpoke_party_field as field


class FieldComparison(unittest.TestCase):
    def setUp(self):
        self.teams = ["abcdef", "abcdeg"]
        self.foes = ["ABCDEF", "GHIJKL"]
        keys = "".join(self.teams + self.foes)
        self.cards = {k: {"roster_clause_id": k} for k in keys}
        self.public = {k: k for k in keys}
        self.matrix = {(a, b, s): 460 for a, b, s in product(keys, keys, core.ALL_SHIELDS)}
        self.builder = SimpleNamespace(_cancel=False)
        self.submitted = []

    def native(self, trials, *args, **kwargs):
        self.submitted.extend(trials)
        return ({k: dict(status="uncomputed", reason="time_budget") for k in trials},
                0, 0, "fixture", "test")

    def run_pair(self):
        with patch.object(field.dynamic, "_native", self.native):
            return field.evaluate(self.builder, self.teams, self.foes[0], self.public,
                                  self.matrix, self.cards, {}, time.monotonic()+30)

    def test_first_batch_crosses_both_teams_and_all_six_leads(self):
        match = self.run_pair()
        first = self.submitted[:96]
        self.assertEqual(len({k[1][0] for k in first}), 6)
        for p in match["plans"]:
            for row in p["results"]:
                self.assertIn((row["order"], row["policy"]), {(k[0], k[2]) for k in first})
        self.assertEqual(len(self.submitted), len(set(self.submitted)))
        self.assertEqual(match["pending"], len(self.submitted))
        self.assertEqual(field.aggregate([dict(matches=[match])])["comparison"]["status"], "incomplete")

    def test_budget_is_shared_between_opposing_rosters(self):
        panels = [(list(x), "meta") for x in self.foes]
        with patch.object(field.dynamic, "_native", self.native):
            matches, counts = field.evaluate_panels(self.builder, self.teams, panels, self.public,
                                            self.matrix, self.cards, {}, time.monotonic()+30)
        self.assertEqual(counts['pending'], len(self.submitted))
        for foe, match in zip(self.foes, matches):
            self.assertEqual(set(match["foe"]), set(foe))
            self.assertEqual({k[1][0] for k in self.submitted[:132] if k[1][0] in foe}, set(foe))
        self.assertEqual(len(self.submitted), len(set(self.submitted)))

    def test_swapping_comparison_sides_preserves_early_opponents(self):
        rng = Random(1)
        self.matrix = {key: rng.choice((450, 550)) for key in self.matrix}
        before = self.run_pair()
        self.teams.reverse()
        after = self.run_pair()
        self.assertEqual(before["panel"], after["panel"])
        self.assertEqual(len(set(before["panel"])), 60)

    def test_started_but_interrupted_is_pending_not_a_clock_finish(self):
        def partial(trials, *args, **kwargs):
            rows = {k:dict(status="completed", outcome=field.dynamic.WIN) for k in trials}
            for i,reason in enumerate(("timeout","time_budget","unsupported","decision_budget")):
                rows[trials[i]] = dict(status="uncomputed", reason=reason, decisions=8)
            return rows, len(trials)-1, 0, "fixture", "test"
        self.native = partial
        match = self.run_pair()
        self.assertEqual(match["timeouts"], 1)
        self.assertEqual(match["pending"], 1)
        self.assertEqual(match["unavailable"], 2)
        self.assertEqual(match["completed"]+4, match["unique"])
        self.assertGreater(match["executed"], match["completed"])

    def test_loss_of_last_counter_is_visible_even_if_simulations_improve(self):
        for shield in field.dynamic.search.DIAGONAL:
            self.matrix["f", "A", shield] = 501
        match = self.run_pair()
        self.assertEqual(match["lost_answers"], [dict(target="A", members=["f"], shields=[0, 1, 2])])
        for p in match["plans"]:
            p["remedies"] = ["remaining"] * 60
            for row in p["results"] + [p["extra"]]:
                row.update(uncomputed=0, outcomes="W"*60)
            if p.get("fixed"):
                p["fixed"]["difference"] = field.delta("L"*60, "W"*60)
        summary = field.aggregate([dict(matches=[match])])["comparison"]
        self.assertEqual(summary["status"], "lost_answer")
        self.assertEqual(summary["lost_answers"], 1)

    def test_unverified_matchup_is_not_evidence_of_lost_answer(self):
        self.matrix["f","A",(1,1)] = 650
        self.matrix["g","A",(1,1)] = None
        self.assertEqual(field.lost_answers(*self.teams, self.foes[0], self.matrix), [])

    def test_removing_two_answers_is_also_a_regression(self):
        for k in "ef":
            self.matrix[k,"A",(2,2)] = 600
        self.matrix["e","A",(1,1)] = 501
        self.assertEqual(field.lost_answers("abcdef","abcdgG",self.foes[0],self.matrix),
                         [dict(target="A", members=["e"], shields=[1]),
                          dict(target="A", members=["e","f"], shields=[2])])

    def test_full_three_environment_cache_is_bounded(self):
        from pvpoke_party_backend import PartyBuilder, QUALITY_CACHE_LIMIT
        with TemporaryDirectory() as tmp:
            builder = PartyBuilder(Path(tmp))
            builder.path = Path(tmp) / "test.sqlite"
            builder.save_quality_results({"old": {"status":"completed"}})
            builder.save_quality_results({str(i): {"status":"completed"} for i in range(QUALITY_CACHE_LIMIT)})
            sample = ["0", "2048", str(QUALITY_CACHE_LIMIT - 1)]
            self.assertEqual(set(builder.quality_results(["old", *sample])), set(sample))

    def test_practice_pick_cannot_abandon_a_lead_or_hide_individual_reversals(self):
        panel = list(core.role_orders("ABCDEF"))
        def line(counts):
            seen = dict.fromkeys("ABCDEF", 0)
            result = []
            for lead, *_ in panel:
                seen[lead] += 1
                result.append("W" if seen[lead] <= counts[ord(lead)-65] else "L")
            return "".join(result)
        base = line([1, 5, 5, 5, 5, 5])
        risky = line([0, 10, 10, 10, 10, 10])
        robust = line([4, 4, 5, 5, 5, 5])
        self.assertIsNone(field.practice_alternative(panel, [base, risky]))
        advice = field.practice_alternative(panel, [base, risky, robust])
        self.assertEqual(advice["index"], 2)
        self.assertEqual(len(advice["difference"]["worse"]), 1)
        self.assertEqual(len(advice["difference"]["improved"]), 3)
        for missing in "T?":
            self.assertIsNone(field.practice_alternative(panel, [base, missing+robust[1:]]))
