"""Synthetic owned and history comparisons through the party analysis entry point."""

from contextlib import ExitStack
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import pvpoke_party_quality as quality
from pvpoke_party_backend import PartyBuilder
from test_party_reliability import complete, native_results


def card(species, attack):
    return dict(id=f"{species}{attack}", species=species, roster_clause_id=species,
                fast="QUICK", charged1="ONE", charged2="TWO", atk=attack, hp=14,
                level=20, cp=1497, **{"def": 14})


BASE, OWNED, HISTORY = ([card(s, attack) for s in "abcdef"] for attack in range(3))
ENEMY = [card(s, 0) for s in "uvwxyz"]
BASE_IDS = [member["id"] for member in BASE]
HISTORY_IDS = {member["id"] for member in HISTORY}
MATRIX = {(own["id"], enemy["id"], shield): (550, 540, 650)[own["atk"]]
          for own, enemy, shield in product(BASE + OWNED + HISTORY, ENEMY, quality.core.ALL_SHIELDS)}


def classify(key):
    trio, _, policy, _ = key
    won = not HISTORY_IDS.isdisjoint(trio) or ("a1" in trio and policy == "hold")
    return complete(quality.dynamic.WIN if won else quality.dynamic.LOSS)


def trial(use_history, *, ledger=BASE, manual=OWNED, locked=(), source=quality.OWNED, boundaries=None):
    builder = Mock(_cancel=False)
    builder._normalize.side_effect = lambda raw, *_: [card(v["species"], v["atk"]) for v in raw]
    builder._matrix.return_value = MATRIX, {}
    builder._unique = PartyBuilder._unique
    builder._labels_for.return_value = {}
    owned_ivs = [[{key: entry[key] for key in ("atk", "def", "hp")}
                  for entry in manual if entry["species"] == member["species"]] for member in BASE]
    options = dict(intent="individuals", source=source, use_selection_history=use_history, owned_ivs=owned_ivs)
    args = dict(mode="analyze", quality=options, locked_slots=list(locked))
    result = dict(roster=BASE_IDS.copy(), labels={}, calculation_version="synthetic")
    with TemporaryDirectory() as tmp, ExitStack() as harness:
        path = Path(tmp)
        (path / "gamemaster.json").write_text('{"moves":[]}', encoding="utf-8")
        harness.enter_context(patch.object(quality, "_load_selection_history_candidates",
                                          return_value=(HISTORY, {"status": "ok", "loaded": len(HISTORY)})))
        harness.enter_context(patch.object(quality, "load_candidates", return_value=(ledger, {})))
        # This matrix defines exactly three synthetic IVs per form and no
        # game stats. Exercise duplicate ideal IVs without changing their origin.
        harness.enter_context(patch("pvpoke_party_variants.select_ranked_opponent_ivs",
            return_value={"rank1": (0, 14, 14), "attack": (2, 14, 14), "defense": (1, 14, 14)}))
        harness.enter_context(patch.object(quality.battle, "enabled", return_value=True))
        harness.enter_context(patch.object(quality, "calculation_version", return_value="synthetic"))
        harness.enter_context(patch.object(quality.evidence, "boundaries", return_value=(boundaries or {}, {})))
        harness.enter_context(patch.object(quality.dynamic, "_native", side_effect=lambda refs, *_args, **_kwargs:
                                          native_results(refs, classify)))
        return quality.compare(builder, args, result, pool=BASE, enemy=ENEMY, meta=ENEMY, matrix=MATRIX,
                               weights={}, hypotheses=[], species={p["species"]: {"types": []} for p in BASE + ENEMY},
                               catalog={}, cpms=[], engine=SimpleNamespace(DATA=path, CP_CAP=1500), work=None)


def recommendation(report):
    return report["plans"][report["recommended"]]


def history_plans(report):
    return [p for p in report["plans"] if not HISTORY_IDS.isdisjoint(p["roster"])]


class HistoryComparisonTests(TestCase):
    def test_history_wins_do_not_crowd_out_the_owned_recommendation(self):
        disabled, enabled = trial(False), trial(True)
        for report in (disabled, enabled):
            winner = recommendation(report)
            self.assertEqual(winner["roster"], ["a1", *BASE_IDS[1:]])
            self.assertEqual(winner["decision"], "more_matched_wins")
            self.assertEqual(winner["unowned_slots"], [])
        self.assertEqual(history_plans(disabled), [])
        self.assertIsNone(disabled["selection_history"])
        comparison, = history_plans(enabled)
        self.assertEqual(comparison["decision"], "history_hypothesis")
        self.assertTrue(comparison["history_hypothesis_only"])
        self.assertGreater(comparison["paired"]["win_gain"], recommendation(enabled)["paired"]["win_gain"])

    def test_unconfirmed_history_remains_visible_if_it_is_the_only_alternative(self):
        report = trial(True, ledger=[], manual=[])
        self.assertEqual(report["recommended"], 0)
        alternatives = report["plans"][1:]
        self.assertTrue(alternatives)
        self.assertEqual(history_plans(report), alternatives)
        self.assertTrue(all(p["history_hypothesis_only"] and p["decision"] == "history_hypothesis"
                            for p in alternatives))
        self.assertTrue(any(p["paired"]["win_gain"] > 0 for p in alternatives))

    def test_the_inventory_takes_precedence_for_cards_also_in_history(self):
        report = trial(True, ledger=BASE + HISTORY)
        winner = recommendation(report)
        self.assertEqual(set(winner["roster"]), HISTORY_IDS)
        self.assertEqual(winner["decision"], "more_matched_wins")
        self.assertEqual(winner["unowned_slots"], [])
        self.assertFalse(winner["history_hypothesis_only"])
        self.assertTrue(all(report["provenance"][key] == "confirmed_inventory" for key in HISTORY_IDS))

    def test_history_comparison_respects_locked_slots(self):
        report = trial(True, locked=(0,))
        self.assertTrue(history_plans(report))
        self.assertTrue(all(p["roster"][0] == BASE_IDS[0] for p in report["plans"]))
        self.assertEqual(report["recommended"], 0)

    def test_ideal_mode_can_recommend_an_unowned_history_card(self):
        report = trial(True, source=quality.IDEAL)
        winner = recommendation(report)
        from_history = set(winner["roster"]) & HISTORY_IDS
        self.assertTrue(from_history)
        self.assertEqual(winner["decision"], "more_matched_wins")
        self.assertFalse(winner["history_hypothesis_only"])
        self.assertTrue(all(report["provenance"][key] == "selection_history" for key in from_history))
        self.assertTrue(all(winner["roster"].index(key) in winner["unowned_slots"] for key in from_history))

    def test_one_history_comparison_preserves_owned_boundary_and_exchange_seats(self):
        report = trial(True, ledger=[], boundaries={"b1": {"changes": [1]}})
        baseline, owned, boundary, single, double, history = report["plans"]
        self.assertEqual(baseline["roster"], BASE_IDS)
        self.assertEqual(owned["reason"], "owned_combo")
        self.assertEqual(boundary["reason"], "boundary")
        self.assertIn("b1", boundary["roster"])
        for plan, changed in ((single, 1), (double, 2)):
            self.assertEqual(sum(a != b for a, b in zip(plan["roster"], BASE_IDS, strict=True)), changed)
            self.assertTrue(HISTORY_IDS.isdisjoint(plan["roster"]))
        self.assertEqual(history_plans(report), [history])
        self.assertEqual(history["decision"], "history_hypothesis")
        self.assertEqual(recommendation(report), owned)
