import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pvpoke_battle_store import BattleStore
from pvpoke_mega import compute_cp
from pvpoke_meta_investment import SHIELDS, evaluate, observation_weights, personal_requirements, summarize
from pvpoke_meta_investment_source import reference_entry
from pvpoke_ownership import Ownership
from pvpoke_party_backend import PartyBuilder


class MetaInvestmentTests(unittest.TestCase):
    def summarize(self, values):
        weights = {key: 1 / len(values) for key in values}
        matrix = {(cid, enemy, shield): rating for enemy, ratings in values.items()
                  for cid, rating in zip(("new", "before", "alt"), ratings)
                  for shield in SHIELDS}
        return summarize("new", "before", ["before", "alt"], weights, matrix, weights)

    def test_independent_components_and_full_denominator(self):
        result = self.summarize({
            "a": (550, 499, 499),
            "b": (525, 550, 550),
            "c": (550, 499, 501),
            "d": (499, 500, 499),
        })
        self.assertAlmostEqual(result["coverage"], .625)
        self.assertAlmostEqual(result["points"]["coverage"], 31.25)
        self.assertAlmostEqual(result["points"]["unique"], 7.5)
        self.assertAlmostEqual(result["points"]["improvement"], 7.5)
        self.assertAlmostEqual(result["unfavorable_improvement"], 1)
        self.assertAlmostEqual(result["win_rate_delta"], .5)
        self.assertEqual(result["need_percent"], 46.3)

    def test_missing_zero_and_full_scores_are_distinct(self):
        missing = self.summarize({"a": (550, 499, None)})
        self.assertIsNone(missing["need_percent"])
        self.assertEqual(len(missing["missing"]), 3)
        self.assertEqual(self.summarize({"a": (499, 600, 600)})["need_percent"], 0)
        self.assertIsNone(self.summarize({"a": (499, 600, 600)})["unfavorable_improvement"])
        self.assertEqual(self.summarize({"a": (550, 499, 499)})["need_percent"], 100)

    def test_species_weights_must_cover_selected_groups_and_split_variants(self):
        rows = [{"id": "a1", "species": "a", "meta_group_id": "a"},
                {"id": "a2", "species": "a", "meta_group_id": "a"},
                {"id": "b", "species": "b", "meta_group_id": "b"}]
        weights, proof = observation_weights(None, rows)
        self.assertEqual(weights, {"a1": .25, "a2": .25, "b": .5})
        self.assertEqual(proof["kind"], "equal")
        evidence = {"source": "https://example.com/usage", "from": "2025-01-01",
                    "to": "2025-01-07", "opponent_slots": 100,
                    "counts": {"a": 40, "b": 10}}
        weights, proof = observation_weights(evidence, rows)
        self.assertEqual(weights, {"a1": .4, "a2": .4, "b": .2})
        self.assertEqual(proof["represented_share"], .5)
        with self.assertRaises(ValueError):
            observation_weights({**evidence, "counts": {"a": 40}}, rows)

    def test_mega_and_independent_new_species_use_same_matrix_and_report_unavailable(self):
        with tempfile.TemporaryDirectory() as root:
            work = Path(root)
            party = PartyBuilder(work)
            ids = ("sableye", "sableye_mega", "newcomer", "substitute", "opponent")
            catalog = {sid: {"fastMoves": ["FAST"], "chargedMoves": ["A", "B"]} for sid in ids}
            entry = {"id": "custom", "name": "test", "sha256": "x", "cp": 1500,
                     "source": "custom", "csv": "opponent,FAST,A,B\n"}

            def normalize(rows, *_, **kwargs):
                return [{**row, "id": row["species"], "meta_group_id": row["species"],
                         "atk": row.get("atk", 1), "def": row.get("def", 2),
                         "hp": row.get("hp", 3), "cp": 1500, "level": 25}
                        for row in rows]

            def simulate(jid, pool, opponents, *args, **kwargs):
                self.assertEqual(kwargs["shields_list"], SHIELDS)
                self.assertEqual({row["id"] for row in pool}, set(ids[:-1]))
                ratings = {"sableye": 480, "sableye_mega": 550, "newcomer": 525, "substitute": 500}
                matrix = {(row["id"], "opponent", shield): ratings[row["id"]]
                          for row in pool for shield in SHIELDS}
                return matrix, {"hits": 0, "computed": len(matrix)}

            with (patch("pvpoke_meta_investment.presets.resolve", return_value=entry),
                  patch("pvpoke_meta_investment.calculation_version", return_value="version"),
                  patch.object(party, "_normalize", side_effect=normalize),
                  patch.object(party, "_matrix", side_effect=simulate)):
                result = evaluate({
                    "league": "great_mega", "meta_preset_id": "custom", "targets": [
                        {"species": "sableye_mega", "kind": "mega"},
                        {"species": "newcomer", "kind": "new_species", "baseline": {"species": "substitute"}},
                        {"species": "sableye", "kind": "new_move"},
                    ]}, party, None, catalog=catalog, species={}, cpms=[],
                    engine=SimpleNamespace(HEADER=["species", "fast", "charged1", "charged2"], DATA=work),
                    work=work)
        mega, new, unsupported = result["items"]
        self.assertEqual(mega["baseline"], "sableye")
        self.assertEqual(mega["need_percent"], 100)
        self.assertEqual(new["need_percent"], 50)
        self.assertEqual(new["comparisons"], ["substitute"])
        self.assertIsNone(unsupported["need_percent"])
        self.assertEqual(result["weighting"]["kind"], "equal")

    def test_reference_lists_preserve_cup_data_and_third_moves(self):
        standard = reference_entry("great")
        mega = reference_entry("great_mega")
        self.assertNotEqual(standard["sha256"], mega["sha256"])
        self.assertTrue(standard["opponents"])
        self.assertTrue(any(row.get("charged3") for row in mega["opponents"]))
        self.assertFalse(any(row.get("charged3") for row in standard["opponents"]))

    def test_personal_requires_whole_box_and_uses_only_the_owner_ledger(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "inventory.sqlite3"
            stats = {"atk": 180, "def": 140, "hp": 100}
            catalog = {"testmon": {"baseStats": stats}}
            cpms = [.65] * 100
            ivs = {"attack": 1, "defense": 2, "hp": 3}
            cp = compute_cp(stats, ivs, 25, cpms)
            owner = Ownership(BattleStore(path), species_ids=catalog)
            other = Ownership(BattleStore(path, owner_scope="other"), species_ids=catalog)
            build = {"species": "testmon", "id": "build", "atk": 1, "def": 2, "hp": 3,
                     "level": 25, "cp": cp, "fast": "FAST", "charged1": "FIRST", "charged2": "SECOND"}
            result = {"items": [{"status": "evaluated", "build": build, "need_percent": 44.5}]}
            observation = {"species_id": "testmon", "ivs": ivs, "current_cp": cp,
                           "current_level": 25, "current_moves": {"fast": "FAST", "charged": ["FIRST", "SECOND"]}}

            def check(expected_state, acquire=None, train=None):
                item = personal_requirements(result, owner, catalog, cpms)["items"][0]
                self.assertEqual((item["state"], item["acquire_percent"], item["train_percent"]),
                                 (expected_state, acquire, train))

            other.confirm("other-event", "other-instance", expected_revision=0, state="confirmed_owned",
                          observation=observation, register_if_missing=True)
            check("unverified")
            owner.confirm_scope("partial", expected_ledger_revision=owner.revision(),
                                species_id="testmon", search="", box_range=[1, 100],
                                complete=True, absence_confirmed=True)
            check("unverified")
            owner.confirm_scope("whole", expected_ledger_revision=owner.revision(),
                                species_id="testmon", search="", box_range=[1, 100000],
                                complete=True, absence_confirmed=True)
            check("absent", 44.5)
            owner.confirm("owner-first", "owner-instance", expected_revision=0, state="confirmed_owned",
                          observation={**observation, "current_moves": {"fast": "FAST", "charged": ["FIRST"]}},
                          register_if_missing=True)
            check("training_required", 0, 44.5)
            owner.confirm("owner-second", "owner-instance", expected_revision=1, state="confirmed_owned",
                          observation=observation, preserve_identity=True)
            check("ready", 0, 0)

    def test_scope_truncation_stale_ledger_and_missing_form_never_mean_absent(self):
        build = {"species": "testmon"}
        result = {"items": [{"status": "evaluated", "build": build, "need_percent": 44.5}]}
        scope = {"current": True, "complete": True, "absence_confirmed": True,
                 "scope": {"search": "", "box_range": [1, 100000]}}
        catalog = {"testmon": {}}
        for name, data, overrides, current, expected in [
            ("whole", catalog, {}, 4, "absent"),
            ("pages", catalog, {"has_more": True}, 4, "unverified"),
            ("scopes", catalog, {"scopes_truncated": True}, 4, "unverified"),
            ("stale snapshot", catalog, {"ledger_revision": 3}, 4, "unverified"),
            ("changed midway", catalog, {}, 5, None),
            ("missing parent", {"testmon": {"family": {"parent": "missing"}}}, {}, 4, "unverified"),
            ("missing target", {}, {}, 4, "unverified"),
            ("known parent missing scope", {"testmon": {"family": {"parent": "baby"}}, "baby": {}}, {}, 4, "unverified"),
        ]:
            with self.subTest(name=name):
                revisions = iter((4, current))
                def snapshot(*, species_id, limit, scope_limit):
                    self.assertIn(species_id, data)
                    return {"ledger_revision": 4, "items": [], "has_more": False,
                            "scopes_truncated": False,
                            "scopes": [scope] if species_id == "testmon" else [], **overrides}
                inventory = SimpleNamespace(revision=lambda: next(revisions), list_snapshot=snapshot)
                actual = personal_requirements(result, inventory, data, [])
                if expected is None:
                    self.assertEqual(actual, {"items": []})
                else:
                    self.assertEqual(actual["items"][0]["state"], expected)
                    self.assertEqual(actual["items"][0]["acquire_percent"], 44.5 if expected == "absent" else None)
