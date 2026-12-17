import json
from pathlib import Path
import unittest

from pvpoke_party_dynamic import rank, tally, WIN, LOSS, DRAW, settings
from pvpoke_party_quality import compatible, locks_for


class QualityTest(unittest.TestCase):
    def test_no_promotion_for_missing_or_new_losses(self):
        cells = [dict(status="completed", outcome=x) for x in (WIN, LOSS, DRAW)]
        cells.append(dict(status="uncomputed", reason="timeout"))
        cells.append(dict(status="uncomputed", reason="unsupported"))
        plans = [dict(runs=[dict(kind="fixed", cell=i) for i in ids])
                 for ids in ((0, 1, 1), (1, 0, 0), (0, 0, 3), (0, 0, 2), (0, 0, 0))]
        plans[-1]["lost_answers"] = ["important"]
        self.assertEqual(rank(plans, cells)[:2], [3, 0])
        self.assertEqual(tally(cells), dict(requested=5, completed=3, wins=1, losses=1,
            draws=1, timeouts=1, uncomputed=2, other_uncomputed=1))

    def test_synthetic_matched_evidence(self):
        data = json.loads((Path(__file__).parent/"fixtures/party_quality_comparison.json").read_text())
        for r in data["sets"]:
            c = r["comparison"]
            self.assertEqual(r["trials"], c["proposals"][0]["outcomes"])
            self.assertLessEqual(c["requested"], 192)
            if r["name"] == "evaluation-a":
                winner = c["proposals"][c["recommended"]]
                self.assertGreater(winner["counts"]["wins"], r["counts"]["wins"])
                self.assertEqual(winner["paired"]["lost"], 0)
                self.assertEqual(c["matched_holdout"]["lost"], 1)

    def test_locks_and_order_validation(self):
        with self.assertRaises(ValueError):
            locks_for({"locks": [{"moves": 1}]*6})
        with self.assertRaises(ValueError):
            settings({"opponent_order": [0, 2, 0]})
        a = dict(species="x", fast="f", charged1="c", charged2="d", atk=0, **{"def": 12}, hp=13, level=20)
        self.assertFalse(compatible(a, dict(a, species="y"), {"individual": True}))
        self.assertTrue(compatible(a, dict(a, atk=1), {"moves": True}))
        self.assertFalse(compatible(a, dict(a, fast="g"), {"moves": True}))
