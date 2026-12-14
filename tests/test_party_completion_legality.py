import unittest

import pvpoke_party_core as core
from pvpoke_party_backend import PartyBuilder


class PartyCompletionLegalityTests(unittest.TestCase):
    def setUp(self):
        self.roster = ["mega1", "n1", "n2", "n3", "n4", "n5"]
        self.candidates = ["mega2", "n6"]
        self.clauses = {p: p for p in self.roster + self.candidates}
        self.targets = ["target"]
        self.weights = {"target": 1}
        self.matrix = {
            (p, "target", (2, 2)): {"mega2": 850, "n6": 700}.get(p, 400)
            for p in self.roster + self.candidates
        }
        self.args = self.roster, self.candidates, self.targets, self.matrix, self.weights, self.clauses
        self.mega_opts = {"mega_ids": {"mega1", "mega2"}, "max_megas": 1}

    def test_single_and_iterative_replacements_respect_mega_cap_without_losing_legal_candidate(self):
        swaps = core.recommend_single_swaps(*self.args, locked_slots=(0,), **self.mega_opts)
        self.assertTrue(swaps["items"])
        self.assertEqual({swap["in"] for swap in swaps["items"]}, {"n6"})
        result = core.iterative_party_optimization(*self.args, locked_slots=(0,), **self.mega_opts)
        self.assertTrue(result["finalists"])
        for final in result["finalists"]:
            self.assertEqual(final["roster"][0], "mega1")
            self.assertNotIn("mega2", final["roster"])
            self.assertIn("n6", final["roster"])

    def test_lock_all_and_build_order(self):
        all_slots = range(6)
        swaps = core.recommend_single_swaps(*self.args, locked_slots=all_slots, **self.mega_opts)
        self.assertFalse(swaps["items"])
        result = core.iterative_party_optimization(*self.args, locked_slots=all_slots, **self.mega_opts)
        self.assertEqual(result["finalists"][0]["roster"], self.roster)
        self.assertEqual(PartyBuilder._restore_build_slots(sorted(self.roster), {4: "mega1", 0: "n4"}),
                         ["n4", "n1", "n2", "n3", "mega1", "n5"])
        self.assertEqual(PartyBuilder._effective_six_mega_cap({"max_megas_in_six": 6, "max_megas_in_three": 1}), 4)

    def test_directional_heatmap_uses_exact_shield_inputs_and_keeps_missing_unknown(self):
        matrix = {("n1", "target", (0, 2)): 235, ("n1", "target", (2, 0)): 746}
        by_shield = {s: core.party_matchup_heatmap(["n1"], self.targets, matrix, s)[0]["ratings"][0]
                     for s in core.ALL_SHIELDS}
        self.assertEqual(len(by_shield), 9)
        self.assertEqual((by_shield[(0, 2)], by_shield[(2, 0)], by_shield[(2, 2)]), (235, 746, None))

class PartyPartialRequestTests(unittest.TestCase):
    def test_completion_preserves_slots_for_zero_through_six_and_bounds_directional_work(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        header = ["species", "fast", "charged1", "charged2", "atk", "def", "hp"]
        names = [f"test{i:02d}" for i in range(25)]
        catalog = {n: {"fastMoves": ["NORMAL"], "chargedMoves": ["POWER"]} for n in names}
        dex = {n: {"dex": i + 1} for i, n in enumerate(names)}
        engine = SimpleNamespace(HEADER=header, CP_CAP=1500, MAX_LEVEL=50,
            DATA=None,
            optimize=lambda rows, species, cpms, label: [{**r,
                "level": r.get("level_override", 40), "cp": 1499} for r in rows])
        own = [dict(species=names[i], fast="NORMAL", charged1="POWER",
                    atk=i, **{"def": 15}, hp=12, level_override=30.5) for i in range(6)]
        order = [5, 2, 4, 0, 3, 1]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            meta_file = work / "meta.csv"
            meta_file.write_text("".join(f"{n},NORMAL,POWER,\n" for n in names))
            builder = PartyBuilder(work)
            calls = []
            def matrix(jid, pool, opponents, version, engine, work, **kwargs):
                result = dict(kwargs.get("known") or {})
                full = kwargs.get("full_conditions", False)
                calls.append((full, len(pool), len(opponents)))
                for a in pool:
                    for b in opponents:
                        for x, y in core.ALL_SHIELDS:
                            if full or x <= y:
                                result[a["id"], b["id"], (x, y)] = 500 + 10 * x - 10 * y
                return result, {"hits": 0, "computed": len(result)}
            with patch("pvpoke_party_backend.presets.snapshot", return_value=(meta_file, {"sha256": "meta"})), \
                 patch("pvpoke_party_backend.iv_modes.select_opponent_ivs", return_value=(0, 15, 15, 1)), \
                 patch("pvpoke_party_backend.calculation_version", return_value="synthetic"), patch.object(builder, "_matrix", side_effect=matrix):
                for n in range(7):
                    with self.subTest(count=n):
                        args = dict(mode="build", complete_partial=True, completion_heatmap=True,
                                    strategy_refinement=False,
                                    members=[row if i in order[:n] else {} for i, row in enumerate(own)])
                        result = builder._compute("test", args, catalog, dex, [], engine, work)
                        self.assertEqual(len(result["roster"]), 6)
                        self.assertEqual(result["search"]["filled_slots"], sorted(order[n:]))
                        if n == 6:
                            self.assertEqual(len(result["search"]["finalists"]), 1)
                        for final in result["search"]["finalists"]:
                            for i in order[:n]:
                                label = result["labels"][final["roster"][i]]
                                self.assertEqual((label["species"], label["ivs"], label["level"], label["moves"]),
                                                 (names[i], [i, 15, 12], 30.5, ["NORMAL", "POWER", ""]))
                            self.assertEqual(len(final["by_shield"]), 9)
                            self.assertEqual(final["by_shield"]["0-2"][0]["ratings"][0], 480)
                            self.assertEqual(final["by_shield"]["2-0"][0]["ratings"][0], 520)
                        full, candidate_count, target_count = calls[-1]
                        self.assertTrue(full)
                        self.assertLessEqual(candidate_count, 18)
                        self.assertEqual(target_count, 20)
                with self.assertRaisesRegex(ValueError, "空欄のため固定"):
                    builder._compute("test", {**args, "members": [{}]*6, "locked_slots": [4]},
                                     catalog, dex, [], engine, work)
                with self.assertRaisesRegex(ValueError, "候補から選択"):
                    builder._compute("test", {**args, "members": [{"raw_name": "unknown"}]+[{}]*5},
                                     catalog, dex, [], engine, work)
                with self.assertRaisesRegex(ValueError, "同種"):
                    builder._compute("test", {**args, "members": [own[0], own[0]]+[{}]*4},
                                     catalog, dex, [], engine, work)
