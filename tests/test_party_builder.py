import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pvpoke_batch_v2 as engine
import pvpoke_party_core as core
from pvpoke_party_backend import PartyBuilder


class PartyEmptySpeciesTests(unittest.TestCase):
    def test_missing_species_identifies_first_slot_before_engine_call(self):
        with self.assertRaisesRegex(ValueError, "自分の候補: 1枠目のポケモンが未選択です"):
            PartyBuilder._normalize([{"fast": "BUBBLE"}], {}, {}, [], None, "自分の候補")

    def test_blank_species_is_distinct_from_unknown_nonempty_id(self):
        with self.assertRaisesRegex(ValueError, "自分の候補: 1枠目のポケモンが未選択です"):
            PartyBuilder._normalize([{"species": "  "}], {}, {}, [], None, "自分の候補")
        with self.assertRaisesRegex(ValueError, "未登録ポケモン unknown_mega"):
            PartyBuilder._normalize([{"species": "unknown_mega"}], {}, {}, [], None, "自分の候補")


class PartyMoveValidationTests(unittest.TestCase):
    def test_single_charge_slot_accepts_empty_text_but_rejects_non_text_moves(self):
        row = {"species": "singleton", "fast": " quick ", "charged1": " only ",
               "atk": 0, "def": 15, "hp": 15}
        catalog = {"singleton": {"fastMoves": ["QUICK"], "chargedMoves": ["ONLY"]}}
        species = {"singleton": {**catalog["singleton"], "baseStats": {"atk": 80, "def": 85, "hp": 90}}}

        for value in ("", " \t"):
            with self.subTest(value=value):
                prepared, = PartyBuilder._normalize(
                    [dict(row, charged2=value)], catalog, species, [0.1], engine, "対戦パーティ")
                self.assertEqual((prepared["fast"], prepared["charged1"], prepared["charged2"]),
                                 ("QUICK", "ONLY", ""))
        for field in ("fast", "charged1", "charged2"):
            for value in (False, 0, [], {}, None):
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "技の形式が不正です"):
                    PartyBuilder._normalize(
                        [{**row, field: value}], catalog, species, [0.1], engine, "対戦パーティ")


class PartyCoreTests(unittest.TestCase):
    def test_ids_include_species_and_moves(self):
        base = dict(species="azumarill", fast="BUBBLE", charged1="ICE_BEAM",
                    charged2="PLAY_ROUGH", atk=0, def_=15, hp=15, level=50, cp=1499)
        base["def"] = base.pop("def_")
        other = dict(base, species="clodsire")
        self.assertNotEqual(core.combatant_id(base), core.combatant_id(other))
        self.assertNotEqual(core.combatant_id(base),
                            core.combatant_id(dict(base, fast="TACKLE")))

    def test_weight_per_species_and_duplicate_hypothesis(self):
        a = {"id": "a", "species": "one"}
        b = {"id": "b", "species": "one"}
        c = {"id": "c", "species": "two"}
        result = core.weight_rows([a, a, b, c], {"one": 3, "two": 1})
        self.assertAlmostEqual(result["a"], .375)
        self.assertAlmostEqual(result["b"], .375)
        self.assertAlmostEqual(result["c"], .25)
        self.assertAlmostEqual(sum(result.values()), 1)

    def test_unknown_is_not_defeat(self):
        mat = {("a", "x", (2, 2)): 620, ("b", "x", (2, 2)): 400}
        r = core.team_summary(["a", "b"], ["x", "y"], mat,
                              {"x": .5, "y": .5})
        self.assertEqual(r["d0"], 0)
        self.assertEqual(r["d1"], .5)
        self.assertEqual(r["unknown_weight"], .5)
        self.assertFalse(r["complete"])

    def test_matchup_brief_uses_only_declared_shields_and_does_not_guess(self):
        matrix = {}
        for enemy, entries in {
            "good": (630, 610, 420), "one": (520, 500, 450),
            "tie": (500, 480, 460), "bad": (490, 450, 400),
            "partial": (700, None, 400), "missing": (None, None, None),
        }.items():
            for member, score in zip("abc", entries):
                if score is not None:
                    matrix[(member, enemy, (2, 2))] = score
        matrix[("c", "bad", (0, 0))] = 900
        result = core.party_matchup_brief(list("abc"),
            ["good", "one", "tie", "bad", "partial", "missing", "good"], matrix, {})
        self.assertEqual(result["favorable"], [
            {"opponent": "good", "member": "a", "rating": 630, "answers": 2}])
        self.assertEqual(result["narrow"][0]["answers"], 1)
        self.assertEqual([x["rating"] for x in result["difficult"]], [490, 500])
        self.assertEqual({r["opponent"] for r in result["unknown"]}, {"partial", "missing"})
        self.assertTrue(all(row["member"] is None and row["rating"] is None and
                            row["answers"] is None for row in result["unknown"]))

    def test_matchup_brief_limits_each_group_and_prioritizes_weight(self):
        ratings = {("a", e, (2, 2)): 450 for e in "xyz"}
        result = core.party_matchup_brief(["a"], ["z", "y", "x"], ratings,
                                         {"y": 1}, limit=2)
        self.assertEqual([r["opponent"] for r in result["difficult"]], ["y", "x"])
        self.assertEqual(core.party_matchup_brief([], ["x"], ratings, {})["unknown"], [])

    def test_6_coverage_does_not_mean_each_triple_covers(self):
        matrix = {}
        for i in range(6):
            for j in range(6):
                matrix[(str(i), str(j), (2, 2))] = 650 if i == j else 250
        weights = {str(j): 1/6 for j in range(6)}
        team = core.team_summary([str(i) for i in range(6)],
                                  list(weights), matrix, weights)
        self.assertEqual(team["d0"], 0)
        triples = [core.team_summary(t, list(weights), matrix, weights)
                   for t in core.legal_triples([str(i) for i in range(6)])]
        self.assertEqual(len(triples), 20)
        self.assertTrue(all(x["d0"] > 0 for x in triples))

    def test_roster_orders_and_shield_budget(self):
        members = list("abcdef")
        self.assertEqual(len(list(core.legal_triples(members))), 20)
        self.assertEqual(len(list(core.role_orders(members))), 60)
        self.assertEqual(len(list(core.ALLOCATIONS)), 10)
        self.assertEqual(len(core.ALL_SHIELDS), 9)
        self.assertTrue(all(sum(x) <= 2 for x in core.ALLOCATIONS))

    def test_matching_one_answer_cannot_answer_two_separately(self):
        m = {("a", "x", (2, 2)): 700, ("a", "y", (2, 2)): 700,
             ("b", "x", (2, 2)): 100, ("b", "y", (2, 2)): 100}
        self.assertEqual(core.max_matching(["a", "b"], ["x", "y"], m), 1)
        self.assertEqual(core.assignment_report(["a", "b"], ["x", "y"], m)["deficit"], .5)

    def test_danger_pair_avoids_same_species_move_variants(self):
        own = ["a", "b", "c"]
        opp = ["x1", "x2", "y"]
        m = {(a, b, (2, 2)): 400 for a in own for b in opp}
        for enemy in opp:
            m[("a", enemy, (2, 2))] = 700
        clauses = {"x1": "x", "x2": "x", "y": "y"}
        threats = core.dangerous_pairs([own], opp, m,
                                       {a: 1 / 3 for a in opp}, clauses)
        self.assertTrue(all(set(x["opponents"]) != {"x1", "x2"} for x in threats))
        self.assertTrue(threats)

    def test_selection_bounds_do_not_claim_probability(self):
        own, enemy = list("abc"), list("xyz")
        m = {(a, b, shields): 600 for a in own for b in enemy
             for shields in core.ALL_SHIELDS}
        self.assertEqual(core.static_bounds(own, enemy, m), (.2, .2))
        m.pop(("a", "x", (1, 0)))
        self.assertIsNone(core.static_bounds(own, enemy, m))
        self.assertNotIn("probability", core.EVALUATION_VERSION)

    def test_build_respects_locks_and_clause(self):
        own = list("abcdefg")
        opponents = ["x"]
        mat = {(a, "x", (2, 2)): 550 for a in own}
        clause = {a: a for a in own}
        clause["g"] = "a"
        r = PartyBuilder._build_legal(own, opponents, mat, {"x": 1},
                                      ["a"], clause, {"beam_width": 8})
        self.assertIn("a", r["roster"])
        self.assertNotIn("g", r["roster"])
        self.assertEqual(len(set(clause[x] for x in r["roster"])), 6)



class PartyMetaShadowIdTests(unittest.TestCase):
    """PvPoke export spellings must become valid internal battle IDs."""

    def setUp(self):
        self.catalog = {
            "feraligatr": {"fastMoves": ["SHADOW_CLAW"],
                           "chargedMoves": ["HYDRO_CANNON", "ICE_BEAM"]},
            "feraligatr_shadow": {"fastMoves": ["SHADOW_CLAW"],
                                  "chargedMoves": ["HYDRO_CANNON", "ICE_BEAM"]},
            "corsola_galarian": {"fastMoves": ["ASTONISH"],
                                 "chargedMoves": ["NIGHT_SHADE", "POWER_GEM"]},
        }
        self.species = {
            "feraligatr": {"dex": 160},
            "feraligatr_shadow": {"dex": 160},
            "corsola_galarian": {"dex": 222},
        }
        self.engine = SimpleNamespace(
            HEADER=["species", "fast", "charged1", "charged2", "atk", "def", "hp"],
            CP_CAP=1500, MAX_LEVEL=50,
            optimize=lambda rows, species, cpms, label: [
                {**row, "level": 20.0, "cp": 1481} for row in rows],
        )

    def normalize(self, sid, fast="SHADOW_CLAW",
                  charged1="HYDRO_CANNON", charged2="ICE_BEAM"):
        return PartyBuilder._normalize(
            [{"species": sid, "fast": fast, "charged1": charged1,
              "charged2": charged2}],
            self.catalog, self.species, [], self.engine, "メタ")[0]

    def test_pvpoke_export_shadow_suffix_uses_internal_species_id(self):
        with patch("pvpoke_party_backend.iv_modes.select_opponent_ivs",
                   return_value=(0, 15, 15, 1)):
            exported = self.normalize("FERALIGATR_SHADOW-shadow")
            native = self.normalize("feraligatr_shadow")
            normal = self.normalize("feraligatr")

        self.assertEqual(exported["species"], "feraligatr_shadow")
        self.assertEqual(exported["meta_group_id"], "feraligatr_shadow")
        self.assertEqual(exported["roster_clause_id"], "160")
        self.assertEqual(exported["id"], native["id"])
        self.assertNotEqual(exported["id"], normal["id"])

    def test_other_forms_and_unknown_ids_remain_strictly_validated(self):
        with patch("pvpoke_party_backend.iv_modes.select_opponent_ivs",
                   return_value=(0, 15, 15, 1)):
            galar = self.normalize("corsola_galarian", "ASTONISH",
                                   "NIGHT_SHADE", "POWER_GEM")
            self.assertEqual(galar["species"], "corsola_galarian")
            for bad in ("feraligatr-shadow",
                        "feraligatr_shadow-shadow-shadow",
                        "unknown_shadow-shadow"):
                with self.subTest(species=bad), self.assertRaisesRegex(
                        ValueError, "未登録ポケモン"):
                    self.normalize(bad)



    def test_recommendations_respect_locks_and_species_and_improvement(self):
        roster = list("abcdef")
        meta = ["x", "y"]
        matrix = {(a, x, (2, 2)): 420 for a in roster + ["g", "h"] for x in meta}
        matrix[("a", "x", (2, 2))] = 600
        matrix[("b", "y", (2, 2))] = 600
        matrix[("g", "x", (2, 2))] = 630
        matrix[("g", "y", (2, 2))] = 630
        # h is the same species as a, so it can only replace a, not another slot.
        matrix[("h", "x", (2, 2))] = 610
        matrix[("h", "y", (2, 2))] = 610
        clause = {a: a for a in roster + ["g"]}
        clause["h"] = "a"
        result = core.recommend_single_swaps(roster, ["g", "h"], meta, matrix,
                    {"x": .5, "y": .5}, clause, locked_slots=[2])
        self.assertEqual(result["status"], "improved")
        self.assertTrue(result["items"])
        self.assertTrue(all(x["slot"] != 2 for x in result["items"]))
        self.assertTrue(all(x["in"] != "h" or x["out"] == "a" for x in result["items"]))
        self.assertTrue(all(x["after"]["d1"] <= result["baseline"]["d1"]
                            for x in result["items"]))

    def test_recommendations_do_not_promote_missing_cells_or_worse_teams(self):
        roster = list("abcdef")
        meta = ["x"]
        matrix = {(a, "x", (2, 2)): 600 for a in roster}
        matrix[("g", "x", (2, 2))] = 100
        clause = {a: a for a in roster + ["g", "h"]}
        no_change = core.recommend_single_swaps(roster, ["g"], meta, matrix,
                                                 {"x": 1}, clause)
        self.assertEqual(no_change["status"], "no_improvement")
        self.assertEqual(no_change["items"], [])
        # h's missing cell is unknown, not treated as a defeat or a success.
        missing = core.recommend_single_swaps(roster, ["h"], meta, matrix,
                                               {"x": 1}, clause)
        self.assertEqual(missing["items"], [])
        incomplete = core.recommend_single_swaps(roster, ["h"], meta, {},
                                                  {"x": 1}, clause)
        self.assertEqual(incomplete["status"], "unknown")


    def test_iterative_optimizer_reaches_second_step_and_keeps_locked_slots(self):
        own = list("abcdef")
        alternatives = ["g", "h"]
        enemies = ["x", "y", "z"]
        matrix = {(a, e, (2, 2)): 250 for a in own + alternatives for e in enemies}
        for a, e in (("a", "x"), ("b", "y"), ("c", "z"),
                     ("g", "x"), ("g", "y"), ("h", "z")):
            matrix[(a, e, (2, 2))] = 650
        result = core.iterative_party_optimization(
            own, alternatives, enemies, matrix,
            {e: 1/3 for e in enemies},
            {a: a for a in own + alternatives},
            locked_slots=[0, 1, 2], max_steps=10, beam_width=8)
        self.assertEqual(result["status"], "improved")
        self.assertGreaterEqual(len(result["finalists"]), 1)
        self.assertLessEqual(len(result["finalists"]), 3)
        best = result["finalists"][0]
        self.assertEqual(best["roster"][:3], own[:3])
        self.assertGreaterEqual(len(best["steps"]), 2)
        self.assertEqual(best["summary"]["d1"], 0)
        self.assertEqual(best["stop"], "no_further_improvement")
        self.assertEqual(len(set(best["roster"])), 6)
        for step in best["steps"]:
            self.assertNotIn(step["slot"], [0, 1, 2])
        self.assertEqual(len({tuple(sorted(p["roster"]))
                              for p in result["finalists"]}),
                         len(result["finalists"]))

    def test_iterative_optimizer_unknown_and_no_improvement(self):
        own = list("abcdef")
        matrix = {(x, "enemy", (2, 2)): 600 for x in own}
        clauses = {x: x for x in own + ["new"]}
        none = core.iterative_party_optimization(
            own, [], ["enemy"], matrix, {"enemy": 1}, clauses)
        self.assertEqual(none["status"], "no_improvement")
        self.assertEqual(none["finalists"][0]["steps"], [])
        self.assertEqual(none["finalists"][0]["roster"], own)
        unknown = core.iterative_party_optimization(
            own, ["new"], ["enemy"], {}, {"enemy": 1}, clauses)
        self.assertEqual(unknown["status"], "unknown")
        self.assertEqual(unknown["finalists"], [])
        # A missing candidate matchup must never count as a beneficial swap.
        missing = core.iterative_party_optimization(
            own, ["new"], ["enemy"], matrix, {"enemy": 1}, clauses)
        self.assertEqual(missing["status"], "no_improvement")
        self.assertEqual(core.party_matchup_heatmap(
            ["a", "new"], ["enemy"], matrix),
            [{"opponent": "enemy", "ratings": [600, None]}])

    def test_iterative_optimizer_species_clause_and_limits(self):
        own = list("abcdef")
        matrix = {(x, "enemy", (2, 2)): 400 for x in own+["g", "h"]}
        matrix[("g", "enemy", (2, 2))] = 650
        matrix[("h", "enemy", (2, 2))] = 700
        clauses = {x: x for x in own+["g"]}
        clauses["h"] = "a"
        result = core.iterative_party_optimization(
            own, ["g", "h"], ["enemy"], matrix,
            {"enemy": 1}, clauses, locked_slots=[0])
        self.assertEqual(result["status"], "improved")
        self.assertTrue(all(p["roster"][0] == "a" for p in result["finalists"]))
        self.assertTrue(all("h" not in p["roster"] for p in result["finalists"]))
        with self.assertRaises(ValueError):
            core.iterative_party_optimization(
                own, ["g"], ["enemy"], matrix, {"enemy": 1},
                clauses, max_steps=11)


class PartyStoreTests(unittest.TestCase):
    def test_save_on_deployed_six_column_schema_preserves_older_rows_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PartyBuilder(Path(tmp))
            original = store.save_party({"name": "既存", "members": [{"species": "azumarill"}]})
            with store._db() as db:
                for table in ("parties", "runs"):
                    db.execute(f"ALTER TABLE {table} ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'owner'")
                db.execute("INSERT INTO parties VALUES ('elsewhere',1,'other','{}',1,'other')")
                db.execute("INSERT INTO runs VALUES ('other-run','done','{}',1,'other')")
            new = store.save_party({"name": "新規", "members": [{"species": "cramorant", "atk": 0}]})
            self.assertEqual(store.get_party(new["id"])["members"], [{"species": "cramorant", "atk": 0}])
            self.assertEqual(store.get_party(original["id"])["revision"], 1)
            updated = store.save_party({"id": new["id"], "revision": 1, "name": "更新", "members": []})
            self.assertEqual(updated["revision"], 2)
            self.assertEqual({row["id"] for row in store.list_parties()["items"]}, {new["id"],original["id"]})
            with self.assertRaises(ValueError):
                store.get_party("elsewhere")
            with self.assertRaises(ValueError):
                store.save_party({"id": "elsewhere", "revision": 0, "name": "must not write", "members": []})
            with self.assertRaises(RuntimeError):
                store.save_party({"id": new["id"], "revision": 1, "name": "stale", "members": []})
            with self.assertRaises(ValueError):
                store.run_status("other-run")
            store._record("other-run", "running", {"overwritten": True})
            store._record("own-run", "done", {"ok": True})
            self.assertTrue(store.run_status("own-run")["ok"])
            with store._db() as db:
                self.assertEqual(db.execute("SELECT owner_scope FROM parties WHERE id=?", (new["id"],)).fetchone(), ("owner",))
                self.assertEqual(db.execute("SELECT name FROM parties WHERE id='elsewhere'").fetchone(), ("other",))
                self.assertEqual(db.execute("SELECT status FROM runs WHERE id='other-run'").fetchone(), ("done",))

    def test_private_manual_iv_candidates_are_form_bound_and_revisioned(self):
        with tempfile.TemporaryDirectory() as tmp:
            builder = PartyBuilder(Path(tmp))
            ordinary = {"species": "quagsire", "atk": 7, "def": 15, "hp": 14}
            old = builder.save_party({"name": "Old", "members": [ordinary]})
            self.assertNotIn("manual_iv_candidates", builder.get_party(old["id"]))
            selected = {"atk": 7, "def": 15, "hp": 14}
            alternate = {"atk": 1, "def": 14, "hp": 15}
            saved_edits = {"v": 1, "slots": [
                {"form": "quagsire", "ivs": [selected, alternate, alternate]}, *([None] * 5)]}
            payload = {"name": "New", "members": [ordinary], "locked_slots": [0],
                       "manual_iv_candidates": saved_edits}
            saved = builder.save_party(payload)
            get = builder.get_party(saved["id"])
            clean = {"v": 1, "slots": [
                {"form": "quagsire", "ivs": [selected, alternate]}, *([None] * 5)]}
            self.assertEqual(get["manual_iv_candidates"], clean)
            self.assertEqual(get["locked_slots"], [0])
            self.assertEqual(get["members"], [ordinary])
            self.assertNotIn("manual_iv_candidates", builder.list_parties()["items"][0])
            with self.assertRaises(RuntimeError):
                builder.save_party({**payload, "id": saved["id"], "revision": 0})
            self.assertEqual(builder.get_party(saved["id"])["manual_iv_candidates"], clean)
            with builder._db() as db:
                db.execute("ALTER TABLE parties ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'owner'")
                db.execute("INSERT INTO parties VALUES ('private_foreign',1,'other',?,1,'other')",
                           (json.dumps({"manual_iv_candidates": clean}),))
            with self.assertRaises(ValueError):
                builder.get_party("private_foreign")
            with self.assertRaises(ValueError):
                builder.save_party({**payload, "id": "private_foreign", "revision": 1})
            previous = {"id": saved["id"], "revision": 1, "name": "Legacy update",
                        "members": [ordinary], "locked_slots": [0]}
            builder.save_party(previous)
            self.assertEqual(builder.get_party(saved["id"])["manual_iv_candidates"], clean)
            saved_as = builder.save_party({**payload, "name": "Another"})
            self.assertNotEqual(saved["id"], saved_as["id"])
            builder.save_party({**previous, "revision": 2, "members": [{"species": "quagsire_shadow"}]})
            self.assertEqual(builder.get_party(saved["id"])["manual_iv_candidates"],
                             {"v": 1, "slots": [None] * 6})
            self.assertEqual(builder.get_party(saved_as["id"])["manual_iv_candidates"], clean)
            # An empty, explicit update must not be confused with a legacy omission.
            builder.save_party({**payload, "id": saved_as["id"], "revision": 1,
                                "manual_iv_candidates": {"v": 1, "slots": [None] * 6}})
            self.assertEqual(builder.get_party(saved_as["id"])["manual_iv_candidates"]["slots"], [None] * 6)

    def test_manual_iv_snapshot_rejects_unbounded_or_wrong_form_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            builder = PartyBuilder(Path(tmp))
            valid = {"atk": 0, "def": 15, "hp": 14}
            def snapshot(row, version=1):
                return {"v": version, "slots": [row, *([None] * 5)]}
            candidate = lambda ivs, form="quagsire": {"form": form, "ivs": ivs}
            for invalid in (
                snapshot(candidate([valid]), True), snapshot(candidate([valid]), 2),
                {"v": 1, "slots": [None] * 7},
                snapshot(candidate([valid], "quagsire_shadow")), snapshot(candidate([valid] * 25)),
                snapshot(candidate([{**valid, "hp": 16}])), snapshot(candidate([{**valid, "atk": True}])),
                snapshot(candidate([{**valid, "source": "confirmed_inventory"}])),
            ):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    builder.save_party({"name": "Invalid", "members": [{"species": "quagsire"}],
                                        "manual_iv_candidates": invalid})
            with self.assertRaises(ValueError):
                builder.save_party({"name": "Empty slot", "members": [{}],
                                    "manual_iv_candidates": snapshot(candidate([valid]))})
            self.assertEqual(builder.list_parties(), {"items": []})

    def test_saved_parties_keep_own_enemy_and_strategy_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PartyBuilder(Path(tmp))
            own_a = [{"species": "azumarill", "fast": "BUBBLE",
                      "charged1": "ICE_BEAM", "charged2": "PLAY_ROUGH",
                      "atk": 0, "def": 15, "hp": 15}]
            own_b = [{"species": "clodsire", "fast": "POISON_STING",
                      "charged1": "STONE_EDGE", "charged2": "EARTHQUAKE",
                      "atk": 2, "def": 15, "hp": 12}]
            opp_a = [{"species": "corsola_galarian", "fast": "ASTONISH",
                      "charged1": "NIGHT_SHADE", "charged2": "POWER_GEM",
                      "atk": 5, "def": 10, "hp": 11}]
            opp_b = [{"species": "quagsire", "fast": "MUD_SHOT",
                      "charged1": "AQUA_TAIL", "charged2": "STONE_EDGE",
                      "atk": 3, "def": 14, "hp": 14}]
            a = store.save_party({"name": "大会A", "members": own_a,
                "opponents": opp_a, "strategy": {"enemy_csv": "corsola_galarian,ASTONISH,NIGHT_SHADE,POWER_GEM", "lead_index": 1}})
            b = store.save_party({"name": "大会B", "members": own_b,
                "opponents": opp_b, "strategy": {"enemy_csv": "quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE", "lead_index": 2}})
            self.assertNotEqual(a["id"], b["id"])
            self.assertEqual(len(store.list_parties()["items"]), 2)
            for id_, own, opp, lead in ((a["id"], own_a, opp_a, 1),
                                         (b["id"], own_b, opp_b, 2)):
                with self.subTest(party=id_):
                    saved = PartyBuilder(Path(tmp)).get_party(id_)
                    self.assertEqual(saved["members"], own)
                    self.assertEqual(saved["opponents"], opp)
                    self.assertEqual(saved["strategy"]["lead_index"], lead)
            updated = store.save_party({"id": b["id"], "revision": 1,
                "name": "大会B改", "members": own_b, "opponents": opp_a})
            self.assertEqual(updated["revision"], 2)
            self.assertEqual(store.get_party(a["id"])["opponents"], opp_a)
            self.assertEqual(store.get_party(b["id"])["opponents"], opp_a)

    def test_legacy_party_without_opponents_is_still_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PartyBuilder(Path(tmp))
            created = store.save_party({"name": "旧保存", "members": []})
            party = store.get_party(created["id"])
            self.assertIsNone(party["opponents"])
            self.assertIsNone(party["strategy"])

    def test_shared_weights_survive_restart_and_merge_species_patches(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PartyBuilder(Path(tmp))
            self.assertEqual(store.meta_weights(), {"weights": {}})
            store.meta_weights({"quagsire": 4, "corsola_galarian": 0})
            reopened = PartyBuilder(Path(tmp))
            reopened.meta_weights({"azumarill": 2})
            self.assertEqual(reopened.meta_weights()["weights"],
                {"quagsire": 4, "corsola_galarian": 0, "azumarill": 2})
            reopened.meta_weights({"quagsire": 1})
            self.assertEqual(reopened.meta_weights()["weights"]["quagsire"], 1)
            for value in (True, -1, float("inf"), float("nan"), "4"):
                with self.assertRaises(ValueError):
                    reopened.meta_weights({"quagsire": value, "azumarill": 9})
            self.assertEqual(reopened.meta_weights()["weights"]["azumarill"], 2)
            for bad in ({"../invalid": 1}, [], {str(i): 1 for i in range(501)}):
                with self.assertRaises(ValueError):
                    reopened.meta_weights(bad)

    def test_revision_and_separate_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PartyBuilder(Path(tmp))
            result = store.save_party({"name": "Sample", "members": []})
            self.assertEqual(result["revision"], 1)
            saved = store.get_party(result["id"])
            self.assertEqual(saved["name"], "Sample")
            self.assertEqual(len(store.list_parties()["items"]), 1)
            with self.assertRaisesRegex(RuntimeError, "保存競合"):
                store.save_party({"id": result["id"], "revision": 0,
                                  "name": "Older", "members": []})
            result2 = store.save_party({"id": result["id"], "revision": 1,
                                        "name": "Updated", "members": []})
            self.assertEqual(result2["revision"], 2)
            self.assertEqual(store.get_party(result["id"])["name"], "Updated")


if __name__ == "__main__":
    unittest.main()
