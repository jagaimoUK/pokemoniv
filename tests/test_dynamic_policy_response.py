import unittest
from unittest.mock import patch

import pvpoke_party_dynamic as dynamic


class PolicyResponseTests(unittest.TestCase):
    def run_evaluate(self, *, censored=False, invalidate=False):
        keys = tuple("abcdefghijklmnopqr")
        plans = [{"roster": list(keys[:6])}, {"roster": list(keys[6:12])}]
        cards = {key: {"species": key} for key in keys}
        opponents = list(keys[12:18])
        progress, stages = [], []

        def stage(_source, _digest, _cards, trials, _seconds):
            stages.extend(trials)
            return [
                ({"status": "uncomputed", "reason": "timeout"}
                 if left == "hold" and censored else
                 {"status": "completed", "outcome": dynamic.LOSS if left == "hold" else dynamic.WIN})
                for _, _, left, _ in trials]

        def prepared(card):
            return {"species": "same"} if invalidate else card

        with (patch.object(dynamic.search, "orders", return_value=([(0, 2, 4)], {})),
              patch.object(dynamic.battle, "quick_gamemaster_bytes", return_value=b"{}"),
              patch.object(dynamic, "_supported", return_value=True),
              patch.object(dynamic.battle, "prepared_card", side_effect=prepared),
              patch.object(dynamic, "_run_stage", side_effect=stage)):
            final = dynamic.evaluate(plans, cards, opponents, {}, {"pokemon": [], "moves": []}, {},
                                     on_progress=progress.append)
        self.assertTrue(progress)
        self.assertTrue(all("policy_comparison" not in row for row in progress))
        self.assertEqual(len(stages), len(final["cells"]))
        return final

    def test_publishes_only_four_existing_baseline_fixed_pairs(self):
        final = self.run_evaluate()
        s = final["policy_comparison"]
        self.assertEqual(s["policies"], ["standard", "hold"])
        self.assertEqual((s["requested_pairs"], s["completed_pairs"], s["excluded_pairs"]), (4, 4, 0))
        self.assertEqual(set(s["paired_outcomes"]),
                         {f"order-{order}-case-{case}" for order in (1, 2) for case in (1, 2)})
        self.assertTrue(all(x == ["own", "opponent"] for x in s["paired_outcomes"].values()))
        self.assertEqual(s["comparison"], "fixed_native_scenarios_not_probability")

    def test_no_common_completion_is_not_a_loss_or_rate(self):
        s = self.run_evaluate(censored=True)["policy_comparison"]
        self.assertEqual((s["requested_pairs"], s["completed_pairs"], s["excluded_pairs"]), (4, 0, 4))
        self.assertEqual(s["paired_outcomes"], {})
        self.assertEqual(set(s["excluded_cases"].values()), {"uncomputed"})

    def test_invalid_pair_provenance_does_not_change_existing_ranking(self):
        baseline = self.run_evaluate()
        result = self.run_evaluate(invalidate=True)
        self.assertNotIn("policy_comparison", result)
        self.assertEqual(result["ranking"], baseline["ranking"])
        self.assertEqual(result["recommended"], baseline["recommended"])
