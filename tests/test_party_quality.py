import json
import subprocess
from itertools import islice, permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from pvpoke_party_variants import expand
import unittest

from pvpoke_party_dynamic import rank, tally, WIN, LOSS, DRAW, settings
from pvpoke_party_quality import (compatible, locks_for, owned_options_for, _static_delta,
    _owned_combo_seeds, MAX_MANUAL_IVS_PER_SLOT)
from pvpoke_party_backend import PartyBuilder
from pvpoke_party_dynamic import _native, _run_stage
import pvpoke_party_core as core


class QualityTest(unittest.TestCase):
    def test_saved_manual_ivs_are_form_bound_and_legacy_overwrite_preserves_them(self):
        with TemporaryDirectory() as work:
            party = PartyBuilder(Path(work))
            manual = [{"atk": 0, "def": 15, "hp": hp} for hp in (*range(7), 6)]
            draft = {"name": "IV fixture", "members": [{"species": "azumarill"}]}
            saved = party.save_party({**draft, "manual_iv_candidates": {"v": 1, "slots": [
                {"form": "azumarill", "ivs": manual}, *([None] * 5)]}})
            pid = saved["id"]
            self.assertEqual(party.get_party(pid)["manual_iv_candidates"]["slots"][0],
                             {"form": "azumarill", "ivs": manual[:-1]})
            party.save_party({**draft, "id": pid, "revision": 1})
            self.assertEqual(party.get_party(pid)["manual_iv_candidates"]["slots"][0]["ivs"], manual[:-1])
            party.save_party({**draft, "id": pid, "revision": 2, "members": [{"species": "skarmory"}]})
            self.assertEqual(party.get_party(pid)["manual_iv_candidates"]["slots"], [None]*6)

    def test_native_hard_timeout_keeps_completed_prefix(self):
        finished = json.dumps({"index": 0, "status": "completed", "outcome": WIN}).encode()
        error = subprocess.TimeoutExpired("node", 2, output=finished + b'\n{"index":1')
        with patch("pvpoke_party_dynamic.subprocess.run", side_effect=error):
            rows = _run_stage(Path("fixture"), "digest", [], [[], [], []], 2)
        self.assertEqual(rows[0]["outcome"], WIN)
        self.assertEqual([row["reason"] for row in rows[1:]], ["worker_timeout"]*2)

    def test_dynamic_resume_only_runs_missing_cells_and_invalidates_changed_conditions(self):
        own, foe = ("a", "b", "c"), ("d", "e", "f")
        keys = [(own, foe, "standard", "standard"), (own, foe, "hold", "standard"),
                (own, foe, "standard", "stay")]
        cards = {k: {"species": k} for k in (*own, *foe)}
        master = {"pokemon": [], "moves": []}
        winner = {"status": "completed", "outcome": WIN}
        timed_out = {"status": "uncomputed", "reason": "timeout"}
        pending = {"status": "uncomputed", "reason": "time_budget"}
        progress = []
        with (TemporaryDirectory() as work,
              patch("pvpoke_party_dynamic.engine_revision", return_value="fixture-engine"),
              patch("pvpoke_party_dynamic.battle.quick_gamemaster_bytes", return_value=b"{}"),
              patch("pvpoke_party_dynamic._supported", return_value=True),
              patch("pvpoke_party_dynamic.battle.prepared_card", side_effect=lambda card: card),
              patch("pvpoke_party_dynamic._run_stage", side_effect=[[winner, timed_out, pending],
                                                                  [winner], [winner]]) as worker):
            cache = PartyBuilder(Path(work))
            first, executed, cached, _, _ = _native(keys, cards, master, cache=cache,
                on_progress=lambda cells, *_: progress.append(cells))
            self.assertEqual((executed, cached), (2, 0))
            self.assertEqual(first[keys[2]]["reason"], "time_budget")
            self.assertTrue(all(row["reason"] == "pending" for row in progress[0].values()))
            cache = PartyBuilder(Path(work))
            resumed, executed, cached, _, _ = _native(keys, cards, master, cache=cache)
            self.assertEqual((executed, cached), (1, 2))
            self.assertEqual(resumed[keys[0]], first[keys[0]])
            self.assertEqual(resumed[keys[1]]["reason"], "timeout")
            self.assertEqual(resumed[keys[2]]["outcome"], WIN)
            changed = [(own, tuple(reversed(foe)), "standard", "standard")]
            self.assertEqual(_native(changed, cards, master, cache=cache)[1:3], (1, 0))
            self.assertEqual([len(call.args[3]) for call in worker.call_args_list], [3, 1, 1])

    def test_construction_resume_counts_only_the_rows_emitted_by_the_worker(self):
        own = tuple(f"own{i}" for i in range(6))
        foe = ("foe0", "foe1", "foe2")
        keys = [(order, foe, "standard", "standard") for order in islice(permutations(own, 3), 96)]
        cards = {key: {"species": key} for key in (*own, *foe)}
        master = {"pokemon": [], "moves": []}
        prefix = [dict(index=i, status="completed", outcome=WIN if i % 2 else LOSS)
                  for i in range(10)]
        remainder = [dict(index=i, status="completed", outcome=WIN) for i in range(86)]
        for reason in ("worker_timeout", "native_unavailable"):
            first_stage = prefix + [dict(status="uncomputed", reason=reason) for _ in range(86)]
            with (self.subTest(reason=reason), TemporaryDirectory() as work,
                  patch("pvpoke_party_dynamic.engine_revision", return_value="fixture-engine"),
                  patch("pvpoke_party_dynamic.battle.quick_gamemaster_bytes", return_value=b"{}"),
                  patch("pvpoke_party_dynamic._supported", return_value=True),
                  patch("pvpoke_party_dynamic.battle.prepared_card", side_effect=lambda card: card),
                  patch("pvpoke_party_dynamic._run_stage", side_effect=[first_stage, remainder]) as worker):
                first, executed, cached, _, _ = _native(
                    keys, cards, master, cache=PartyBuilder(Path(work)), construction=True)
                self.assertEqual((executed, cached), (10, 0))
                self.assertEqual([first[key]["outcome"] for key in keys[:10]],
                                 [row["outcome"] for row in prefix])
                self.assertTrue(all(first[key]["reason"] == reason for key in keys[10:]))
                resumed, executed, cached, _, _ = _native(
                    keys, cards, master, cache=PartyBuilder(Path(work)), construction=True)
                self.assertEqual((executed, cached), (86, 10))
                self.assertEqual([resumed[key] for key in keys[:10]], [first[key] for key in keys[:10]])
                self.assertTrue(all(resumed[key]["outcome"] == WIN for key in keys[10:]))
                self.assertEqual([len(call.args[3]) for call in worker.call_args_list], [96, 86])
                prepared, inputs = worker.call_args.args[2:4]
                replayed = [(tuple(prepared[i]["species"] for i in left),
                             tuple(prepared[i]["species"] for i in right), own_policy, foe_policy)
                            for left, right, own_policy, foe_policy in inputs]
                self.assertEqual(replayed, keys[10:])

    def test_construction_marks_only_the_unsent_trial_when_the_worker_is_unavailable(self):
        own = tuple(f"own{i}" for i in range(6))
        foe = ("foe0", "foe1", "foe2")
        keys = [(order, foe, "standard", "standard") for order in islice(permutations(own, 3), 97)]
        cards = {key: {"species": key} for key in (*own, *foe)}
        unavailable = dict(status="uncomputed", reason="native_unavailable")
        with (patch("pvpoke_party_dynamic.engine_revision", return_value="fixture-engine"),
              patch("pvpoke_party_dynamic.battle.quick_gamemaster_bytes", return_value=b"{}"),
              patch("pvpoke_party_dynamic._supported", return_value=True),
              patch("pvpoke_party_dynamic.battle.prepared_card", side_effect=lambda card: card),
              patch("pvpoke_party_dynamic._run_stage", return_value=[unavailable] * 96) as worker):
            results, executed, reused, _, _ = _native(
                keys, cards, {"pokemon": [], "moves": []}, construction=True)
        worker.assert_called_once()
        self.assertEqual(len(worker.call_args.args[3]), 96)
        self.assertEqual((executed, reused), (0, 0))
        self.assertEqual(len(results), 97)
        for key in keys[:96]:
            self.assertEqual(results[key]["reason"], "native_unavailable")
            self.assertNotIn("not_submitted", results[key])
        self.assertEqual(results[keys[-1]], dict(unavailable, not_submitted=True))

    def test_construction_reads_cache_in_chunks_of_no_more_than_512_sql_variables(self):
        own, foe = [tuple(f"{side}{i}" for i in range(6)) for side in ("own", "foe")]
        keys = [(left, right, "standard", "standard")
                for left, right in islice(product(permutations(own, 3), permutations(foe, 3)), 1025)]
        cards = {key: {"species": key} for key in (*own, *foe)}
        cached_row = dict(status="completed", outcome=WIN)
        cache = Mock()
        cache.quality_results.side_effect = lambda chunk: dict.fromkeys(chunk, cached_row)
        with (patch("pvpoke_party_dynamic.engine_revision", return_value="fixture-engine"),
              patch("pvpoke_party_dynamic.battle.quick_gamemaster_bytes", return_value=b"{}"),
              patch("pvpoke_party_dynamic._supported", return_value=True),
              patch("pvpoke_party_dynamic.battle.prepared_card", side_effect=lambda card: card),
              patch("pvpoke_party_dynamic._run_stage") as worker):
            results, executed, reused, _, _ = _native(
                keys, cards, {"pokemon": [], "moves": []}, cache=cache, construction=True)
        lookups = [call.args[0] for call in cache.quality_results.call_args_list]
        self.assertEqual([len(chunk) for chunk in lookups], [512, 512, 1])
        self.assertEqual(len({fingerprint for chunk in lookups for fingerprint in chunk}), len(keys))
        self.assertEqual((executed, reused), (0, len(keys)))
        self.assertEqual(results, dict.fromkeys(keys, cached_row))
        worker.assert_not_called()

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

    def test_ideal_pool_keeps_manual_rows_before_truncation(self):
        from pvpoke_party_quality import _ordered_candidate_pool, MAX_QUALITY_POOL
        base = [{"id": f"base{i}"} for i in range(6)]
        manual = [{"id": "manual", "source": "entered"}]
        extra = [{"id": f"extra{i}"} for i in range(42)]
        ledger = [{"id": "manual", "source": "ledger"}, {"id": "extra0"}]
        pool = _ordered_candidate_pool(base, manual, extra, ledger, [base[0]])
        self.assertEqual(len(pool), 49)
        self.assertEqual(pool[:7], base + manual)
        self.assertIn(extra[0], pool[:MAX_QUALITY_POOL])
        self.assertEqual(len({c["id"] for c in pool}), len(pool))
        full = manual + extra[:41]
        same = _ordered_candidate_pool(base, full, [], [{"id": "other"}], [manual[0]])
        self.assertEqual(same[:MAX_QUALITY_POOL], base + full)

    def test_owned_options_validation_and_six_species_combo_seeds(self):
        keep, hist, cleaned = owned_options_for({
            "keep_species": True, "use_selection_history": True,
            "owned_ivs": [[{"atk": 0, "def": 15, "hp": 14}, {"atk": 0, "def": 15, "hp": 14}], [], [], [], [], []]
        })
        self.assertTrue(keep and hist)
        self.assertEqual(len(cleaned[0]), 1)
        with self.assertRaises(ValueError):
            owned_options_for({"owned_ivs": [[{"atk": 16, "def": 0, "hp": 0}], [], [], [], [], []]})
        inputs = [{"atk": i % 16, "def": i // 16, "hp": 0} for i in range(MAX_MANUAL_IVS_PER_SLOT + 1)]
        self.assertEqual(owned_options_for({"owned_ivs": [inputs[:-1], [], [], [], [], []]})[2][0], inputs[:-1])
        with self.assertRaises(ValueError):
            owned_options_for({"owned_ivs": [inputs, [], [], [], [], []]})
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
