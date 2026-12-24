"""Regressions for carrying the incumbent lineup into a roster comparison."""

from pathlib import Path
from shutil import which
from unittest import TestCase, skipUnless
from unittest.mock import patch

import pvpoke_party_dynamic as dynamic
from test_party_reliability import cards, complete, missing, native_results, ratings
from tools.party_reliability_check import Replay, inputs, outcome


BASE = tuple("abcdef")
FOES = tuple("uvwxyz")
SWAP = (*BASE[:4], "g", BASE[5])
INCUMBENT = ("c", "a", "b")
CHALLENGER = ("g", "d", "f")
ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "pvpoke_runtime"


def evaluate(roster, classify, *, options=None, challengers=(CHALLENGER,), opponents=FOES):
    matrix = ratings(set(BASE + roster), opponents, lambda *_: 550)
    mapping = cards(BASE + roster + opponents)
    if "c_alt" in mapping:
        mapping["c_alt"].update(species="c", roster_clause_id="c", charged2="ALTERNATIVE_MOVE")

    def orders(team, *_args, **_kwargs):
        choices = (INCUMBENT,) if team == BASE else challengers
        return [tuple(team.index(member) for member in choice) for choice in choices], {}

    dispatches = []

    def native(refs, *_args, **_kwargs):
        dispatches.append(tuple(refs))
        return native_results(refs, classify)

    plans = [dict(roster=BASE), dict(roster=roster)]
    with patch.object(dynamic.search, "orders", side_effect=orders), patch.object(dynamic, "_native", side_effect=native):
        report = dynamic.evaluate(plans, mapping, opponents, matrix, {}, options or {})
    return report, dispatches


def explore(plan, team):
    return [run for run in plan["runs"] if run["kind"] == "explore"
            and tuple(plan["roster"][slot] for slot in run["slots"]) == team]


def selection(plan):
    best = plan["best"]
    return tuple(plan["roster"][slot] for slot in best["slots"]), best["policy"]


def trial(run):
    return tuple(run[name] for name in ("case", "self", "foe", "cell"))


def incumbent_wins(key):
    own, _, policy, _ = key
    return complete(dynamic.WIN if own == INCUMBENT and policy == "hold" else dynamic.LOSS)


class IncumbentLineupRegressionTests(TestCase):
    def test_carryover_preserves_order_and_policy_and_reuses_dispatch(self):
        reordered = ("f", "d", "a", "g", "c", "b")
        report, dispatches = evaluate(reordered, incumbent_wins)
        reference, comparison = report["plans"]
        self.assertEqual(selection(reference), (INCUMBENT, "hold"))
        self.assertEqual(selection(comparison), (INCUMBENT, "hold"))
        self.assertEqual(comparison["best"]["slots"], [4, 2, 5])
        reference_runs = [run for run in explore(reference, INCUMBENT) if run["self"] == "hold"]
        carried_runs = explore(comparison, INCUMBENT)
        self.assertEqual(len(carried_runs), 18)
        self.assertEqual(list(map(trial, carried_runs)), list(map(trial, reference_runs)))
        training, validation = dispatches
        inherited_keys = [key for key in training if key[0] == INCUMBENT and key[2] == "hold"]
        self.assertEqual((len(inherited_keys), len(set(inherited_keys))), (18, 18))
        self.assertEqual((len(validation), len(set(validation))), (6, 6))
        self.assertTrue(set(training).isdisjoint(validation))

    def test_a_stronger_challenger_or_an_existing_equal_choice_keeps_its_place(self):
        for incumbent_loses_once in (True, False):
            with self.subTest(incumbent_loses_once=incumbent_loses_once):
                def result(key):
                    own, foe, policy, _ = key
                    if own == CHALLENGER and policy == "standard":
                        return complete(dynamic.WIN)
                    if incumbent_loses_once and foe == FOES[:3]:
                        return complete(dynamic.LOSS)
                    return incumbent_wins(key)

                report, _ = evaluate(SWAP, result)
                reference, comparison = report["plans"]
                self.assertEqual(selection(reference), (INCUMBENT, "hold"))
                self.assertEqual(selection(comparison), (CHALLENGER, "standard"))
                self.assertEqual(len(explore(comparison, INCUMBENT)), 18)

    def test_exact_ids_required_and_existing_explore_rows_are_not_duplicated(self):
        replaced = ("a", "b", "c_alt", "d", "e", "f")
        report, _ = evaluate(replaced, incumbent_wins, challengers=(("e", "d", "f"),))
        comparison = report["plans"][1]
        self.assertEqual(explore(comparison, INCUMBENT), [])
        self.assertEqual(explore(comparison, ("c_alt", "a", "b")), [])

        report, _ = evaluate(SWAP, incumbent_wins, challengers=(INCUMBENT, CHALLENGER))
        reference, comparison = report["plans"]
        self.assertEqual(selection(comparison), (INCUMBENT, "hold"))
        self.assertEqual(list(map(trial, explore(comparison, INCUMBENT))),
                         list(map(trial, explore(reference, INCUMBENT))))

    def test_missing_incumbent_search_and_optional_or_validation_results_do_not_select_a_line(self):
        def interrupted(key):
            own, foe, policy, _ = key
            if own == INCUMBENT and foe == FOES[:3] and policy == "hold":
                return missing("worker_timeout")
            return incumbent_wins(key)

        incomplete, _ = evaluate(SWAP, interrupted)
        reference, comparison = incomplete["plans"]
        self.assertIsNone(reference["best"])
        self.assertEqual(explore(comparison, INCUMBENT), [])
        self.assertTrue(incomplete["mandatory_incomplete"])
        self.assertEqual(incomplete["recommended"], 0)

        control, dispatches = evaluate(SWAP, incumbent_wins)
        validation_keys = set(dispatches[1])

        def changed(key):
            if key in validation_keys:
                return complete(dynamic.LOSS)
            if key[2] in ("catch", "sacrifice", "save_shield"):
                return complete(dynamic.WIN)
            return incumbent_wins(key)

        report, _ = evaluate(SWAP, changed, options={"more": True})
        self.assertGreater(report["requested"], control["requested"])
        self.assertEqual(report["ranking"], control["ranking"])
        for previous, current in zip(control["plans"], report["plans"], strict=True):
            self.assertEqual(selection(current), selection(previous))
            self.assertEqual(current["best"]["counts"], previous["best"]["counts"])
            self.assertEqual(previous["best"]["validation"]["wins"], 6)
            self.assertEqual(current["best"]["validation"]["losses"], 6)
            self.assertEqual(list(map(trial, explore(current, INCUMBENT))),
                             list(map(trial, explore(previous, INCUMBENT))))

    def test_short_preview_carries_validation_rows_without_using_them_to_select(self):
        for size in (3, 4, 5):
            with self.subTest(size=size):
                preview = FOES[:size]
                opponents_to_select = {preview[:3], (*preview[1:3], preview[3 % size])}

                def result(key):
                    own, foe, _, _ = key
                    if own == INCUMBENT and foe not in opponents_to_select:
                        return complete(dynamic.LOSS)
                    return incumbent_wins(key)

                report, _ = evaluate(SWAP, result, opponents=preview)
                reference, comparison = report["plans"]
                self.assertEqual(selection(comparison), (INCUMBENT, "hold"))
                self.assertEqual(comparison["best"]["counts"]["wins"], 2)
                self.assertEqual(comparison["best"]["validation"]["losses"], size - 2)
                reference_runs = [run for run in explore(reference, INCUMBENT) if run["self"] == "hold"]
                self.assertEqual(list(map(trial, explore(comparison, INCUMBENT))),
                                 list(map(trial, reference_runs)))


@skipUnless(which("node") and all((SNAPSHOT / name).is_file() for name in ("gamemaster.json", "Pokemon.js")),
            "requires Node and the approved local game-data snapshot")
class NativeSelectionRegressionTests(TestCase):
    def test_split_78_keeps_the_better_legal_line_after_two_replacements(self):
        replay = Replay(ROOT)
        pool, ids = inputs(replay, 78)
        proposals = [dict(roster=ids[:6]), dict(roster=[ids[i] for i in (0, 7, 2, 3, 6, 5)])]
        with patch.object(replay.search, "DIAGONAL", replay.core.ALL_SHIELDS):
            matrix = replay.matrix(pool[:8], pool[8:])
        report = replay.evaluate_without_wall_budget(proposals, pool, ids[8:], matrix, {})
        base, new = report["plans"]
        self.assertEqual(selection(base), ((ids[3], ids[0], ids[5]), "standard"))
        self.assertEqual(selection(new), selection(base))
        self.assertEqual(new["best"]["counts"]["wins"], 17)
        rival = explore(new, (ids[6], ids[0], ids[7]))
        rivals = [report["cells"][r["cell"]] for r in rival if r["self"] == "standard"]
        self.assertEqual((len(rivals), dynamic.tally(rivals)["wins"]), (18, 16))
        self.assertEqual(new["best"]["validation"]["requested"], 6)

    def test_split_110_three_previous_expiries_include_a_lost_win(self):
        replay = Replay(ROOT)
        pool, _ = inputs(replay, 110)
        # Original and exchanged trios against the same fixed, rotating
        # and validation opponents from the previous 240-second report.
        pairs = [((1, 3, 4), (6, 3, 4), (8, 9, 10)),
                 ((0, 4, 1), (0, 4, 6), (10, 13, 9)),
                 ((3, 4, 0), (7, 3, 4), (8, 11, 13))]
        rows = replay.native(pool, [(own, foe, "standard", "standard")
                                    for before, after, foe in pairs for own in (before, after)])
        self.assertEqual(list(map(outcome, rows)), ["L", "L", "L", "L", "W", "L"])
        self.assertEqual([row["elapsed_ms"] for row in rows[1::2]], [253000, 249500, 259000])
        self.assertEqual(dynamic._paired(rows[::2], rows[1::2])["lost"], 1)
