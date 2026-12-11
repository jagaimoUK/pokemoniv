import unittest

from pvpoke_pve_species import evaluate, preview


CATALOG = {"rows": [[1,None,85,True], [2,69,65,True], [3,None,None,True],
                    [4,None,None,True], [5,None,None,False]], "edges": [[4,[2]]]}
META = {"kind":"synthetic", "source":"synthetic test", "rights":"authored test data",
        "version":"1", "source_updated_at":"2026-12-01T00:00:00Z",
        "collected_at":"2026-12-02T00:00:00Z"}


def row(dex, value, form="", **changes):
    return dict({"dex":dex, "eligible":True, "species_form":f"{dex}{form}", "mode":"raid",
                 "role":"attacker", "group":"type", "target":"fire", "scenario":"PL40",
                 "performance":value, "coverage":50, "scarcity":30}, **changes)


class PhaseOneTests(unittest.TestCase):
    def test_relative_tiers_and_weighted_score(self):
        by_id = {r["species_form"]:r for r in evaluate(
            {**META,"rows":[row(1,90), row(2,81), row(3,63)]}, CATALOG)["rankings"]}
        self.assertEqual(by_id["2"]["relative_performance"], 90)
        self.assertEqual(by_id["2"]["tier"], "A")
        self.assertEqual(by_id["3"]["tier"], "C")
        self.assertEqual(by_id["1"]["score"], 83)

    def test_split_modes_roles_scenarios_and_preserve_forms(self):
        rs = [row(1,90), row(1,81,"-shadow"), row(2,20,mode="max",role="tank",group="boss",target="Boss-A"),
              row(3,80,scenario="PL50")]
        values = {r["species_form"]:r["relative_performance"] for r in evaluate({**META,"rows":rs}, CATALOG)["rankings"]}
        self.assertEqual(values, {"1":100,"1-shadow":90,"2":None,"3":None})

    def test_protected_union_with_ancestors_and_no_synthetic_live_search(self):
        args = {**META,"rows":[row(2,90), row(3,60)]}
        result = preview(CATALOG, args)
        self.assertEqual(result["synthetic_preview_query"], "1-2,4&!#curr")
        self.assertEqual(result["keep_candidate_query"], "")
        self.assertEqual(result["cleanup_query"], "")
        self.assertEqual(result["cleanup_status"], "未評価")

    def test_absent_evidence_is_not_zero_and_pvp_keep_stays(self):
        result = preview(CATALOG, None)
        self.assertEqual(result["status"], "missing")
        self.assertEqual(result["rankings"], [])
        self.assertEqual(result["keep_candidate_query"], "1&!#curr")
        self.assertEqual(result["cleanup_query"], "")

    def test_duplicate_ineligible_and_invalid_inputs_fail_closed(self):
        for rows in ([row(1,80),row(1,81)], [row(5,90)], [row(2,20,eligible=False)],
                     [row(1,float("nan"))]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                evaluate({**META,"rows":rows}, CATALOG)
        with self.assertRaises(ValueError):
            evaluate({**META,"rows":[]}, CATALOG, (60,20,10))

    def test_zero_comparison_never_manufactures_best_candidate(self):
        result = preview(CATALOG, {**META,"rows":[row(2,0),row(3,0)]})
        self.assertTrue(all(r["score"] is None for r in result["rankings"]))
        self.assertEqual(result["synthetic_preview_query"], "1&!#curr")

    def test_custom_weights_affect_score_not_relative_tier(self):
        data = {**META, "rows":[row(1,90),row(2,81)]}
        result = evaluate(data, CATALOG, (0,100,0))["rankings"]
        self.assertEqual([r["score"] for r in result], [50,50])
        self.assertEqual([r["tier"] for r in result], ["S","A"])
