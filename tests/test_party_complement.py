"""Group diagnostics must not change tactics, simulation counts or saved weights."""
import copy
import unittest
from itertools import combinations, permutations, product
from random import Random
from unittest.mock import patch

import pvpoke_party_complement as comp
import pvpoke_party_core as core
import pvpoke_party_field as field


class ComplementTests(unittest.TestCase):
    def setUp(self):
        self.team = tuple("abcdef")
        self.preview = {q: q.lower() + "0" for q in "ABCDEF"}
        self.species = {q: {"dex": i + 1} for i, q in enumerate(self.preview)}
        self.matrix = {(p,q,s): 520 for p,q,s in
                       product(self.team, self.preview.values(), core.ALL_SHIELDS)}
        self.panel = list(core.role_orders(self.preview))
        self.orders = [tuple("abc"), tuple("cde"), tuple("efd")]
        self.lines = ["W" * 60, "D" * 60, "L" * 60]

    def run_report(self, rows=None, **kwargs):
        return comp.analyze(self.team, self.preview, self.matrix, self.panel,
                            self.orders, self.lines, inputs=comp.group_inputs(rows or [], self.species),
                            **kwargs)

    def test_all_pairs_and_triples_do_not_multiply_a_battle(self):
        result = self.run_report()
        pairs = [g for g in result["groups"] if len(g["members"]) == 2]
        trios = [g for g in result["groups"] if len(g["members"]) == 3]
        self.assertEqual((len(pairs), len(trios)), (15, 20))
        self.assertTrue(all(g["results"][0]["total"] == 12 and
                            g["both_in_back"][0]["total"] == 4 for g in pairs))
        self.assertTrue(all(g["results"][0]["total"] == 3 for g in trios))
        self.assertEqual(result["total_weight"], 60)
        self.assertEqual(result["comparison_index"], 0)
        self.assertIsNone(pairs[0]["registered"])

    def test_joint_budget_even_when_every_pair_works(self):
        for p, q, s in self.matrix:
            self.matrix[p,q,s] = 600 if s[0] >= 1 else 450
        rows = self.run_report()["groups"]
        for group in rows:
            cost = group["burden"][0]
            self.assertEqual(cost["uncovered"], 0)
            self.assertEqual(cost["joint_only"], 10 if len(group["members"]) == 3 else 0)
        self.assertEqual(rows[0]["suggested"], 1)
        self.assertEqual(rows[-1]["suggested"], 2)

    def test_single_defender_and_reciprocal_rescue_are_distinct(self):
        for p,q,s in self.matrix:
            self.matrix[p,q,s] = 600 if p == "a" or (p,q) in {("d","a0"),("e","b0")} else 400
        g = self.run_report()["groups"][0]
        self.assertEqual(g["cover"], dict(rescues=[3,3],common_answers=3,tested=18))
        self.assertEqual(g["burden"][0]["joint_only"], 6)
        self.assertEqual(g["burden"][1]["joint_only"], 0)
        self.assertEqual(g["burden"][0]["uncovered"], 0)

    def test_reference_exhaustive_allocation(self):
        rng = Random(41)
        trio = self.orders[0]
        for key in self.matrix:
            self.matrix[key] = rng.choice([380, 500, 580])
        for n in (2, 3):
            alloc = [v for v in product(range(3),repeat=n) if sum(v)<=2]
            for targets in combinations(self.preview.values(), n):
                exact = sum(not any(all(self.matrix[p,q,(a,b)] > 500
                            for p,q,a,b in zip(order,targets,ours,theirs))
                            for order in permutations(trio,n) for ours in alloc)
                            for theirs in alloc)
                found = comp._burden(trio, targets, self.matrix)
                self.assertEqual(found["uncovered"]+found["joint_only"], exact)

    def test_registration_needs_structural_support_and_selection_stays_separate(self):
        sample = dict(members=["A", "B"], registered=[1, 4], selected=[2, 2])
        self.assertEqual(self.run_report([sample])["groups"][0]["suggested"], 1)
        for p, q, s in self.matrix:
            self.matrix[p,q,s] = 600 if p == "a" else 400
        group = self.run_report([sample])["groups"][0]
        self.assertEqual((group["structural"], group["suggested"]), (1, 2.25))
        self.assertEqual(group["selected"], [2, 2])
        sample.update(weight=0.1, locked=True)
        report = self.run_report([sample])
        self.assertEqual([report["weights"][i] for i,r in enumerate(self.panel)
                          if set("AB") <= set(r)], [0.1] * 12)

    def test_more_wins_can_erase_the_last_answer_to_a_pair(self):
        self.lines[0] = "W"+"L"*59
        self.lines[1] = "".join("L" if set("AB") <= set(o) else "W" for o in self.panel)
        report = self.run_report()
        self.assertEqual(report["comparison_index"], 1)
        self.assertEqual(len(report["groups"][0]["all_standard_lost"]), 11)
        diagnostic = field._protected_lines(self.panel, self.lines, report)
        self.assertEqual(diagnostic["index"], 0)
        option = diagnostic["alternatives"][0]
        self.assertTrue(option["practice_improves"])
        self.assertIn(("A","B"), option["lost_last_win"])
        self.assertEqual(option["difference"]["worse"], [0])
        self.lines[1] = "".join("L" if set("ABC") == set(o) else "W" for o in self.panel)
        diagnostic = field._protected_lines(self.panel, self.lines, self.run_report())
        self.assertEqual(diagnostic["index"], 1)
        self.assertEqual(diagnostic["alternatives"][0]["lost_last_win"], [("A","B","C")])

    def test_zero_weight_rows_do_not_break_ties_or_mask_a_live_clock(self):
        self.lines = ["".join(c if "A" in o else "D" for o in self.panel) for c in "LWT"]
        report = self.run_report(excluded={"A"})
        self.assertTrue(report["complete"])
        self.assertEqual(report["comparison_index"], 0)
        self.assertEqual(field._protected_lines(self.panel,self.lines,report)["index"], 0)
        visible = self.run_report()
        self.assertIsNone(field._protected_lines(self.panel,self.lines,visible)["index"])

    def test_explicit_overrides_allowed_without_replaying_or_counting_twice(self):
        key = set("AB")
        self.lines[0] = "".join("L" if key<=set(x) else "W" for x in self.panel)
        self.lines[1] = "".join("W" if key<=set(x) else "L" for x in self.panel)
        manual = [dict(members=list("BA"),weight=20,locked=True,registered=[1,100],selected=[0,4]),
                  dict(members=list("ABC"),weight=10)]
        original = copy.deepcopy(manual)
        with patch.object(field.dynamic, "_native", side_effect=AssertionError):
            self.assertEqual(self.run_report()["comparison_index"],0)
            answer = self.run_report(manual)
        self.assertEqual(answer["comparison_index"],1)
        self.assertEqual(answer["total_weight"], 12*20+48)
        self.assertEqual(answer["groups"][0]["registered"], [1,100])
        self.assertEqual(answer["groups"][0]["selected"], [0,4])
        self.assertTrue(answer["groups"][0]["locked"])
        self.assertEqual(manual,original)
        excluded = self.run_report(manual,excluded={"B"})
        self.assertEqual(excluded["total_weight"],30)
        self.assertTrue(excluded["groups"][0]["excluded"])
        self.assertEqual(excluded["groups"][0]["results"][0]["losses"],12)
        self.assertIsNone(self.run_report(manual,excluded=set("ABCDEF"))["comparison_index"])

    def test_roster_review_preserves_winning_pair_and_handles_clock(self):
        before = ["W" + "L"*59]
        after = ["".join("L" if set("AB") <= set(o) else "W" for o in self.panel)]
        def compare():
            pairs = [(comp.analyze(self.team, self.preview, self.matrix, self.panel,
                                   self.orders[:1], lines),lines) for lines in (before,after)]
            comp.align(pairs)
            for report, lines in pairs:
                report["protected"] = field._protected_lines(self.panel, lines, report)
            return field._roster_change(self.panel, pairs)
        saved = copy.deepcopy(before)
        result = compare()
        self.assertEqual(result["index"], 0)
        self.assertIn(("A", "B"), result["alternatives"][0]["lost_last_win"])
        after[:] = ["W"*60]
        self.assertEqual(compare()["index"], 1)
        after[:] = ["T" + "W"*59]
        self.assertIsNone(compare()["index"])
        self.assertEqual(before, saved)

    def test_missing_evidence_and_lost_wins(self):
        del self.matrix["a","a0",(0,1)]
        self.lines[0] = "TL?D"+"W"*56
        result = self.run_report(previous="W"*60,remaining=[1])
        self.assertIsNone(result["comparison_index"])
        self.assertLess(result["exposure"][0]["low"], result["exposure"][0]["high"])
        row = result["groups"][0]
        self.assertIsNone(row["burden"][0])
        self.assertIsNone(row["suggested"])
        self.assertEqual(row["lost"], [1,3])
        self.assertEqual(row["remaining"], [1])
        self.assertEqual(row["results"][0]["timeouts"], 1)
        self.assertEqual(row["results"][0]["pending"], 1)
        self.assertEqual(row["results"][0]["losses"], 1)

    def test_invalid_rows_and_duplicate_bench_orders(self):
        self.species["A_shadow"] = {"dex": 1}
        valid = dict(members=["A","B"])
        for rows in ([valid, dict(members=["B","A"])], [dict(members=["A","A_shadow"])],
                     [dict(valid,locked=True)], [dict(valid,weight=float("nan"))],
                     [dict(valid,weight=True)], [dict(valid,weight=-1)],
                     [dict(valid,registered=[2,1])], [dict(valid,selected=[1,0])],
                     [dict(valid,registered=[True,2])], [dict(valid,hidden="ignored")]):
            with self.assertRaises(ValueError):
                self.run_report(rows)
        a, b, c = self.panel[0]
        self.panel[-1] = a,c,b
        with self.assertRaises(ValueError):
            self.run_report()

    def test_dynamic_gap_for_unregistered_pair_without_static_pressure(self):
        self.lines = ["L" * 60] * 3
        report = self.run_report([dict(members=["A", "B"], registered=[0, 110])])
        self.assertEqual((report["tested_orders"], report["possible_orders"]), (3, 60))
        pair, unknown = report["groups"][:2]
        self.assertEqual(pair["registered"], [0, 110])
        self.assertIsNone(unknown["registered"])
        self.assertEqual((pair["structural"], pair["suggested"]), (0, 1))
        self.assertEqual(pair["review"]["reason"], "all_tested_lost")
        self.assertEqual((pair["review"]["all_lost_min"], pair["review"]["all_lost_max"]), (12, 12))
        self.assertEqual(pair["both_in_back"][0]["losses"], 4)
        self.assertFalse(unknown["excluded"])

    def test_incomplete_static_only_blocks_an_active_protected_comparison(self):
        del self.matrix["f", "a0", (0, 1)]
        self.lines = ["L" * 60, "W" * 60, "D" * 60]
        evidence = self.run_report()
        self.assertEqual(evidence["comparison_index"], 1)
        self.assertTrue(evidence["complete"])
        self.assertEqual(len(evidence["missing_static"]), 15)
        self.assertIsNone(field._protected_lines(self.panel, self.lines, evidence)["index"])
        active = self.run_report(excluded={"A"})
        self.assertEqual(active["missing_static"], [])
        self.assertEqual(field._protected_lines(self.panel, self.lines, active)["index"], 1)

    def test_clocks_and_uncomputed_bound_the_number_of_all_losses(self):
        self.lines = ["L" * 60, "T?D" + "W" * 57, "LL?" + "L" * 57]
        report = self.run_report()
        row = report["groups"][0]
        self.assertEqual(row["members"], ("A", "B"))
        self.assertEqual(row["review"], dict(reason="incomplete", active=12, unresolved=3,
                         all_lost_min=0, all_lost_max=2, rescued=9, static_known=True))
        self.assertIsNone(report["comparison_index"])
        self.assertEqual(row["all_standard_lost"], [])
        self.lines = ["L" * 60, "LT" + "W" * 58, "L?" + "W" * 58]
        review = self.run_report()["groups"][0]["review"]
        self.assertEqual(review["reason"], "all_tested_lost")
        self.assertEqual((review["all_lost_min"], review["all_lost_max"]), (1, 2))

    def test_exclusion_keeps_absolute_indices_without_inactive_differences(self):
        active = [i for i, row in enumerate(self.panel) if "A" not in row]
        self.lines = ["W" * 60, "".join("L" if i == active[0] else "W" if i in active else "T"
                                       for i in range(60)), "L" * 60]
        report = self.run_report(excluded={"A"})
        self.assertTrue(report["complete"])
        self.assertEqual(report["active_count"], 30)
        self.assertEqual(report["groups"][0]["review"]["reason"], "excluded")
        self.assertGreater(report["groups"][0]["results"][1]["timeouts"], 0)
        info = field._protected_lines(self.panel, self.lines, report)
        self.assertEqual(info["alternatives"][0]["difference"], dict(
            common=30, improved=[], worse=[active[0]], draws_lost=[], unresolved=0))
        self.assertEqual(info["alternatives"][1]["difference"]["worse"], active)

    def test_same_weight_replay_never_needs_matrix_or_native_and_preserves_locks(self):
        self.lines = ["".join("L" if set("AB") <= set(r) else "W" for r in self.panel),
                      "".join("W" if set("AB") <= set(r) else "L" for r in self.panel),
                      "L" * 60]
        base = self.run_report([dict(members=["C", "D"], weight=0.1, locked=True)])
        expected = self.run_report([dict(members=["C", "D"], weight=0.1, locked=True),
                                    dict(members=["B", "A"], weight=20)])
        saved = copy.deepcopy(base)
        self.assertEqual(base["comparison_index"], 0)
        with patch.object(field.dynamic, "_native", side_effect=AssertionError), \
                patch.object(core, "lookup", side_effect=AssertionError):
            changed = comp.reweight(base, [dict(members=["B", "A"], weight=20)])
            self.assertEqual(changed, expected)
            self.assertEqual(changed["comparison_index"], 1)
            cleared = comp.reweight(changed, [dict(members=["A", "B"], weight=None)])
            self.assertEqual(cleared, base)
            for invalid in [[dict(members=["D", "C"], weight=None)],
                            [dict(members=["A", "B"], registered=[2, 3])],
                            [dict(members=["A", "B"], weight=21)]]:
                with self.assertRaises(ValueError):
                    comp.reweight(changed, invalid)
        self.assertEqual(base, saved)

    def test_shared_row_manual_max_and_explicit_species_exclusion(self):
        overrides = [dict(members=["A", "B"], weight=0), dict(members=["A", "C"], weight=20)]
        out = self.run_report(overrides)
        indices = [i for i, row in enumerate(self.panel) if set("ABC") == set(row)]
        self.assertEqual([out["weights"][i] for i in indices], [20] * 3)
        self.assertEqual(out["groups"][0]["review"]["active"], 0)
        excluded = self.run_report(overrides, excluded={"B"})
        self.assertEqual([excluded["weights"][i] for i in indices], [0] * 3)
        self.assertEqual(excluded["groups"][1]["review"]["active"], 9)
        self.assertEqual(excluded["groups"][1]["results"][0]["total"], 12)

    def test_two_rosters_replay_together_and_reject_misalignment(self):
        left = self.run_report()
        self.lines = ["L" * 60, "D" * 60, "W" * 60]
        right = self.run_report()
        match = dict(plans=[dict(complements=left), dict(complements=right)])
        before = copy.deepcopy(match)
        result = field.reweight_complements(match, [dict(members=["A", "B"], weight=0)])
        a, b = result["complements"]
        self.assertEqual(a["weights"], b["weights"])
        self.assertEqual((a["active_count"], b["active_count"]), (48, 48))
        self.assertEqual(result["complement_change"]["indices"], [0, 2])
        self.assertEqual(match, before)
        for key in ("panel", "lines"):
            wrong = copy.deepcopy(right)
            wrong[key] = tuple(reversed(wrong[key]))
            with self.assertRaises(ValueError):
                comp.align([(left, left["lines"]), (wrong, right["lines"])])
        other = self.run_report(excluded={"B"})
        with self.assertRaises(ValueError):
            comp.align([(left, left["lines"]), (other, other["lines"])])

    def test_symmetric_exposure_and_preview_only(self):
        first = self.run_report()
        for p,q,s in self.matrix:
            if p in self.orders[0] and not s[0]:
                self.matrix[p,q,s] = 350
        second = self.run_report()
        self.assertNotEqual(first["weights"],second["weights"])
        comp.align([(first,self.lines),(second,self.lines)])
        self.assertEqual(first["weights"],second["weights"])
        self.assertEqual(first["exposure"],second["exposure"])
        cards = {k:dict(species=k) for k in self.preview}
        plan = dict(results=[dict(order=o,outcomes=line) for o,line in zip(self.orders[:2],self.lines)],
                    extra=dict(order=self.orders[2],outcomes=self.lines[2]),remedies=["other"]*60)
        match = dict(foe=list(self.preview),panel=self.panel,plans=[plan])
        before = copy.deepcopy(plan)
        field._complements(match,[self.team],cards,self.preview,self.matrix,{},set())
        self.assertEqual(plan.pop("complements")["weights"],second["weights"])
        self.assertEqual(plan,before)


if __name__ == "__main__":
    unittest.main()
