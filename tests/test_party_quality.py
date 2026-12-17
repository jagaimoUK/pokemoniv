import json
from pathlib import Path
import unittest

from pvpoke_party_dynamic import rank, tally, WIN, LOSS, DRAW, settings
from pvpoke_party_quality import compatible, locks_for, owned_options_for, _static_delta, _owned_combo_seeds
import pvpoke_party_core as core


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

    def test_timeout_bias_and_draw_regression_do_not_promote(self):
        # 0=WIN, 1=LOSS, 2=DRAW, 3=timeout
        cells = [dict(status="completed", outcome=x) for x in (WIN, LOSS, DRAW)]
        cells.append(dict(status="uncomputed", reason="timeout"))
        # Majority timeouts (only 1 of 4 mutually completed) must be treated as incomplete.
        plans_low_cov = [
            dict(runs=[dict(kind="fixed", cell=i) for i in (1, 3, 3, 3)]),
            dict(runs=[dict(kind="fixed", cell=i) for i in (0, 3, 3, 3)]),
        ]
        self.assertEqual(rank(plans_low_cov, cells)[0], 0)
        self.assertEqual(plans_low_cov[1]["decision"], "incomplete")
        # Baseline timeout flipping to LOSS must not promote even if another cell flips LOSS->WIN.
        plans_timeout_loss = [
            dict(runs=[dict(kind="fixed", cell=i) for i in (1, 1, 3)]),
            dict(runs=[dict(kind="fixed", cell=i) for i in (0, 1, 1)]),
        ]
        self.assertEqual(rank(plans_timeout_loss, cells)[0], 0)
        self.assertEqual(plans_timeout_loss[1]["paired"]["uncomputed_to_loss"], 1)
        # DRAW->LOSS regression must not promote even when net win_gain > 0 and loss_gain == 0.
        plans_draw_reg = [
            dict(runs=[dict(kind="fixed", cell=i) for i in (1, 2, 0)]),
            dict(runs=[dict(kind="fixed", cell=i) for i in (0, 1, 0)]),
        ]
        self.assertEqual(rank(plans_draw_reg, cells)[0], 0)
        self.assertEqual(plans_draw_reg[1]["paired"]["regressed"], 1)

    def test_unconfirmed_history_is_comparison_only_in_owned_mode(self):
        cells = [dict(status="completed", outcome=x) for x in (WIN, LOSS)]
        plans = [dict(runs=[dict(kind="fixed", cell=i)]) for i in (1, 0)]
        plans[1]["history_hypothesis_only"] = True
        self.assertEqual(rank(plans, cells)[0], 0)
        self.assertEqual(plans[1]["decision"], "history_hypothesis")
        plans[1]["history_hypothesis_only"] = False
        self.assertEqual(rank(plans, cells)[0], 1)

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

    def test_owned_options_validation_and_six_species_combo_seeds(self):
        keep, hist, cleaned = owned_options_for({
            "keep_species": True, "use_selection_history": True,
            "owned_ivs": [[{"atk": 0, "def": 15, "hp": 14}, {"atk": 0, "def": 15, "hp": 14}], [], [], [], [], []]
        })
        self.assertTrue(keep and hist)
        self.assertEqual(len(cleaned[0]), 1)
        with self.assertRaises(ValueError):
            owned_options_for({"owned_ivs": [[{"atk": 16, "def": 0, "hp": 0}], [], [], [], [], []]})
        with self.assertRaises(ValueError):
            owned_options_for({"owned_ivs": [[{"atk": i, "def": 0, "hp": 0} for i in range(7)], [], [], [], [], []]})
        # 6-species owned combo seed replaces all 3 slots that have better owned IVs simultaneously.
        base = [f"s{i}_ideal" for i in range(6)]
        per_slot = [[f"s{i}_owned_bad", f"s{i}_owned_good"] if i < 3 else [] for i in range(6)]
        opponents = ["foe1", "foe2", "foe3"]
        weights = {f: 1/3 for f in opponents}
        matrix = {}
        for p in base + [x for grp in per_slot for x in grp]:
            score = 620 if p.endswith("good") else (420 if p.endswith("bad") else 520)
            for f in opponents:
                for s in core.ALL_SHIELDS:
                    matrix[(p, f, s)] = score
        seeds = _owned_combo_seeds(base, per_slot, opponents, matrix, weights, set(), lambda i, k: True)
        self.assertIn(["s0_owned_good", "s1_owned_good", "s2_owned_good", "s3_ideal", "s4_ideal", "s5_ideal"], seeds)
        # Static delta reports both improved and worsened opponents explicitly.
        matrix[("s0_owned_good", "foe1", (2, 2))] = 640
        matrix[("s0_owned_good", "foe2", (2, 2))] = 410
        for p in base[1:]:
            matrix[(p, "foe2", (2, 2))] = 410
        matrix[("s0_ideal", "foe2", (2, 2))] = 550
        delta = _static_delta(base, ["s0_owned_good", *base[1:]], opponents, matrix)
        self.assertTrue(any(r["opponent"] == "foe1" for r in delta["improved"]))
        self.assertTrue(any(r["opponent"] == "foe2" for r in delta["worsened"]))
