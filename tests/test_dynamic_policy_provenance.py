import unittest

from pvpoke_dynamic_policy_provenance import compare_native


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.own = tuple("abc")
        self.foe = tuple("def")
        self.cards = {k: {"species": k, "level": 20} for k in "abcdef"}
        self.scope = ("a" * 64, "engine-v1", "b" * 64, "GL", 31)
        self.plan = {"case": (self.own, self.foe)}
        self.left = (self.own, self.foe, "L", "F")
        self.right = (self.own, self.foe, "R", "F")

    def compare(self, results):
        return compare_native(self.plan, results, self.cards, self.scope,
                              left="L", right="R", foe_policy="F")

    def test_result_order_does_not_matter_and_timeout_is_censored(self):
        win = {"status": "completed", "outcome": "self_ko_win"}
        timeout = {"status": "uncomputed", "reason": "worker_timeout"}
        self.assertEqual(self.compare({self.right: timeout, self.left: win})
                         ["excluded_cases"], {"case": "uncomputed"})
        self.assertEqual(self.compare({self.right: win, self.left: win})
                         ["paired_outcomes"], {"case": ["own", "own"]})
        self.assertEqual(self.compare({self.left: win})["excluded_pairs"], 1)
        with self.assertRaises(ValueError):
            self.compare({self.right: {**timeout, "outcome": "self_ko_win"}})

    def test_mismatched_foe_policy_and_reordered_roster_rejected(self):
        for key in (self.right[:-1] + ("other",),
                    (self.own[::-1],) + self.right[1:]):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.compare({key: {"status": "uncomputed"}})

    def test_duplicate_normalized_rosters_under_aliases_rejected(self):
        self.cards["x"] = dict(self.cards["a"])
        self.plan["alias"] = (tuple("xbc"), self.foe)
        with self.assertRaisesRegex(ValueError, "Duplicate normalized"):
            self.compare({})
