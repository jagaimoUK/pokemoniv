import unittest
from unittest.mock import patch

from pvpoke_app_selection import recommend
from pvpoke_iv_workflow import build_pool_diff
from pvpoke_selection_quota import quota_for_target, validate_quota
from test_app_selection import matrix

GL = {"cp_cap": 1500, "cup_id": "all"}
MEGA = {"cp_cap": 1500, "cup_id": "great_mega"}


class SelectionQuotaTests(unittest.TestCase):
    def test_boundaries_and_fractional_scores(self):
        expected = [(0, 0), (69.99, 0), (70, 1), (79.99, 1), (80, 2),
                    (89.99, 2), (90, 3), (94.99, 3), (95, 4), (100, 4)]
        for score, count in expected:
            with self.subTest(score=score):
                q = quota_for_target("a", validate_quota({}), GL,
                                     snapshot={"normal_gl": {"a": score}})
                self.assertEqual((q["score"], q["limit"], q["source"]),
                                 (score, count, "ranking"))

    def test_cup_and_exact_form(self):
        data = {"normal_gl": {"base": 72, "base_shadow": 96},
                "mega_gl": {"base": 91, "base_mega": 88}}
        s = validate_quota({})
        for name, rule, expected in [("base", GL, 72), ("base", MEGA, 91),
                                     ("base_shadow", GL, 96), ("base_shadow", MEGA, None),
                                     ("base_mega", GL, None), ("base_mega", MEGA, 88),
                                     ("base", {"cp_cap": 2500}, None),
                                     ("base", {"cp_cap": 1500, "cup_id": "other"}, None)]:
            self.assertEqual(quota_for_target(name, s, rule, snapshot=data)["score"], expected)

    def test_missing_and_snapshot_updates_and_override(self):
        s = validate_quota({"overrides": {"missing": 0}})
        self.assertEqual(quota_for_target("missing", s, GL, snapshot={})["source"], "override")
        self.assertEqual(quota_for_target("missing", s, GL, snapshot={})["limit"], 0)
        self.assertEqual(quota_for_target("other", s, GL, snapshot={})["source"], "unavailable")
        self.assertEqual(quota_for_target("other", s, GL, snapshot={})["limit"], 4)
        for score, revision, limit in [(72, "one", 1), (92, "two", 3)]:
            q = quota_for_target("other", s, GL, snapshot={"normal_gl": {"other": score},
                                                          "source_commit": revision})
            self.assertEqual((q["snapshot"], q["limit"]), (revision, limit))
        self.assertEqual(quota_for_target("other", s, GL, snapshot={"normal_gl":{"other":False}})["limit"],4)

    def test_bad_settings_do_not_mean_zero(self):
        for value in [{"bands": [[90, 2]]}, {"bands": [[0, True]]},
                      {"bands": [[90, 1], [0, 2]]}, {"overrides": {"test": -1}},
                      {"overrides": {"test": False}}, {"overrides": {"test": "2"}}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_quota(value)

    def test_recommendations_reuse_specialist_win_conditions(self):
        candidate = {"species": "quagsire"}
        m = matrix({"0/11/12": [506,350,200], "3/13/8": [490,600,499], "2/15/13": [480,490,510]})
        baseline = recommend({"default": m}, candidate, "Quagsire", ["Corviknight"])
        self.assertEqual(len(baseline["recommendations"]), 3)
        self.assertNotIn("ranking_quota", baseline)
        for n in (0, 1, 2):
            result = recommend({"default": m}, candidate, "Quagsire", ["Corviknight"],
                               {"ranking_quota": {"overrides": {"quagsire": n}}}, battle_rules=GL)
            self.assertEqual(len(result["recommendations"]), n)
            self.assertEqual(result["candidate_ivs"], baseline["candidate_ivs"])
            self.assertEqual(result["moveset_summary"], baseline["moveset_summary"])
            self.assertFalse(result["cleanup_eligible"])
            if n == 2:
                self.assertEqual([r["ivs"] for r in result["recommendations"]], ["3/13/8", "0/11/12"])
        diff = build_pool_diff(result, {"saved_pool_ivs": ["2/15/13"], "incoming_ivs": []})
        self.assertIn("ranking_quota_is_not_discard_evidence", diff["cleanup_blocked_reasons"])
        self.assertFalse(diff["cleanup_eligible"])


if __name__ == "__main__":
    unittest.main()
