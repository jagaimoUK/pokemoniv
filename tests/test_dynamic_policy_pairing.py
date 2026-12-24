import copy
from dataclasses import replace
import unittest

from pvpoke_dynamic_policy_pairing import Sample, paired_outcomes


CONDITION = dict(own=[{"species": x} for x in "abc"],
                 opponent=[{"species": x} for x in "def"], ruleset="GL",
                 seed=31, game_data_sha256="data-v1", engine_revision="engine-v1")
LEFT = Sample("one", "a", CONDITION, "completed", "own")
RIGHT = Sample("one", "b", CONDITION, "completed", "draw")


class TestPolicyPairing(unittest.TestCase):
    def pair(self, *samples):
        return paired_outcomes({key: CONDITION for key in ("one", "two", "three")}, samples, "a", "b")

    def test_complete_only_and_planned_denominator(self):
        result = self.pair(RIGHT, LEFT, replace(LEFT, case="two"),
                           replace(RIGHT, case="two", status="uncomputed", winner=None),
                           replace(LEFT, case="three"))
        self.assertEqual(result["paired_outcomes"], {"one": ["own", "draw"]})
        self.assertEqual((result["requested_pairs"], result["completed_pairs"], result["excluded_pairs"]),
                         (3, 1, 2))
        self.assertEqual(result["excluded_cases"], {"two": "uncomputed", "three": "missing_result"})
        self.assertEqual(result["comparison"], "fixed_native_scenarios_not_probability")

    def test_changed_seed_rosters_rules_data_engine_rejected(self):
        for name in CONDITION:
            mismatch = copy.deepcopy(CONDITION)
            mismatch[name] = (list(reversed(mismatch[name])) if isinstance(mismatch[name], list)
                              else 32 if name == "seed" else "different")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.pair(LEFT, replace(RIGHT, condition=mismatch))

    def test_invalid_status_malformed_or_duplicates_rejected(self):
        for right in (LEFT, replace(RIGHT, case="unknown"),
                      replace(RIGHT, policy="c"), replace(RIGHT, winner=None),
                      replace(RIGHT, status="uncomputed"),
                      replace(RIGHT, condition={"seed": 31})):
            with self.subTest(right=right), self.assertRaises(ValueError):
                self.pair(LEFT, right)

    def test_empty_common_sample_is_not_a_rate(self):
        result = self.pair(LEFT)
        self.assertEqual(result["completed_pairs"], 0)
        self.assertEqual(result["paired_outcomes"], {})


if __name__ == "__main__":
    unittest.main()
