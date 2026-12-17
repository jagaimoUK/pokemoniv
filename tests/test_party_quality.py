import json
from pathlib import Path
from unittest.mock import patch
from pvpoke_party_variants import expand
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
        plans[1]["current_reference_only"] = True
        self.assertEqual(rank(plans, cells)[0], 0)
        self.assertEqual(plans[1]["decision"], "current_reference")
        plans[1]["current_reference_only"] = False
        self.assertEqual(rank(plans, cells)[0], 1)

    def test_standard_variants_stay_bounded_when_existing_pool_is_full(self):
        cards = [dict(id=f"card{i}", species=f"s{i}", fast="F", charged1="C", charged2="D",
                      atk=0, **{"def": 15}, hp=15, level=10) for i in range(48)]
        base = cards[:6]
        meta = [dict(cards[0], species="s1", fast="E"), dict(cards[0], fast="F2")]
        species = {f"s{i}": {} for i in range(48)}
        def normalize(rows):
            raw, = rows
            target = dict(raw, id=f"{raw['species']}-{raw['fast']}-target", level=12, cp=1499)
            return [target]
        owned = {"card0"}
        with patch("pvpoke_party_variants.can_evolve_to", side_effect=lambda old,new,*_: old=="s0" and new=="s1"):
            legacy, old_evidence, _ = expand(cards,base,meta,species,(),normalize,
                theory=False,development=True,owned_ids=owned)
            current, evidence, omitted = expand(cards,base,meta,species,(),normalize,
                theory=False,development=True,owned_ids=owned,variant_limit=8,move_variants=False)
            own, scoped, _ = expand(cards,base,meta,species,(),normalize,
                theory=False,development=True,owned_ids=owned,variant_limit=8,allow_evolution=False,move_variants=True)
        self.assertEqual(len(legacy),48)
        self.assertEqual(old_evidence,{})
        self.assertEqual(len(current),48)
        self.assertEqual({x['kind'] for x in evidence.values()},{"power_up","evolve"})
        self.assertEqual({x['kind'] for x in scoped.values()},{"power_up","moves"})
        self.assertTrue(omitted >= 2)
        self.assertTrue(all(c in current for c in base))
        self.assertTrue(all(x["current"]=="card0" and x["requires_training"] for x in evidence.values()))

    def test_reachable_noncatalog_meta_evolution_and_caps(self):
        origin = dict(id="a",species="a",fast="F",charged1="C",charged2="D",
                      atk=0,**{"def":15},hp=15,level=20,cp=1200)
        species = {"a": {"family": {"evolutions":["b","c","d"]}},
                   "b": {"family": {"parent":"a"}}, "c": {"family":{"parent":"a"}},
                   "d":{"family":{"parent":"a"}}}
        catalog = {sid: {"fastMoves": ["F"],"chargedMoves":["C","D"]} for sid in species}
        def normalize(rows):
            raw, = rows
            level,cp = {"a": (21,1300),"b": (21,1500),"c": (20,1501),"d": (19.5,1500)}[raw["species"]]
            return [dict(raw, id=raw["species"]+"-target",level=level,cp=cp)]
        pool,evidence,_ = expand([origin],[origin],[],species,(),normalize,
            theory=False,development=True,owned_ids={"a"},variant_limit=8,
            move_variants=False,catalog=catalog)
        self.assertEqual(set(evidence),{"a-target","b-target"})
        self.assertEqual(evidence["b-target"],dict(kind="evolve",current="a",requires_training=True))
        self.assertTrue(all(p["cp"]<=1500 for p in pool))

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
