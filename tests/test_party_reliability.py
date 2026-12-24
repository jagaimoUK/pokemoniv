"""Regression tests for construction comparison using only synthetic results."""

from collections import Counter
from itertools import combinations, product
from unittest import TestCase
from unittest.mock import Mock, patch

import pvpoke_party_core as core
import pvpoke_party_dynamic as dynamic
import pvpoke_party_evidence as evidence
import pvpoke_party_search as search

BASE = ("quagsire", "clodsire", "azumarill", "fearow", "skarmory", "wigglytuff")
POOL = (*BASE, "primeape", "sableye")
FOES = ("malamar", "lanturn", "talonflame", "jumpluff", "dunsparce", "feraligatr")
SWAP = (*BASE[:4], "sableye", BASE[5])


def cards(ids):
    return {key: dict(id=key, species=key, roster_clause_id=key) for key in ids}


def ratings(own, opponents, score, shields=search.DIAGONAL):
    return {(x, q, s): score(x, q, s) for x, q, s in product(own, opponents, shields)}


def complete(outcome, **fields):
    return dict(status="completed", outcome=outcome, **fields)


def missing(reason, **fields):
    return dict(status="uncomputed", reason=reason, **fields)


def native_results(refs, classify):
    return {key: classify(key) for key in refs}, len(refs), 0, "synthetic", "synthetic"


def evaluated(plans, classify, options=None, *, extra_cases=(), opponents=FOES):
    matrix = ratings(POOL, opponents, lambda *_: 550)
    extra_cards = tuple(key for case in extra_cases for key in case)
    with patch.object(dynamic, "_native", side_effect=lambda refs, *_a, **_k:
                      native_results(refs, classify)) as native:
        report = dynamic.evaluate(plans, cards((*POOL, *opponents, *extra_cards)), opponents, matrix, {}, options or {},
                                  extra_cases=extra_cases)
        return report, tuple(key for call in native.call_args_list for key in call.args[0])


def scenarios(report, plan, kind):
    return [(tuple(plan["roster"][i] for i in run["slots"]),
             tuple(report["cases"][run["case"]]), run["self"], run["foe"])
            for run in plan["runs"] if run["kind"] == kind]


class ReliabilityTests(TestCase):
    def test_beam_ties_use_species_before_slot_specific_replay_ids(self):
        def search_for(key):
            labels = {k:k for k in "bcdefgh"}
            labels[key] = "a"
            scores = ratings(labels, FOES, lambda *_:550, core.ALL_SHIELDS)
            r = core.beam_search(labels,FOES,scores,dict.fromkeys(FOES,1/len(FOES)),clause=labels)
            return [labels[x] for x in r["roster"]]
        self.assertEqual(search_for("01"),search_for("ff"))

    def test_continuation_is_comparable_only_for_same_matchup_and_known_energy(self):
        def result(hp,energy,opponent,bench="remaining",outcome=dynamic.WIN):
            return complete(outcome, facts={"first_replacement":dict(
                own=dict(hp=hp,max_hp=150,energy=energy,species="incoming",buffs=[0,0]),
                opponent=dict(hp_bucket_5pct=8,shields=1,species="target",fainted=False),
                shields=1,clock=4000,opponent_estimate=opponent,
                bench=[dict(species=bench,hp=90,max_hp=120,energy=20)])})
        a=result(80,40,65)
        for b,verdict in [(result(81,40,40),"better"),(result(79,39,70),"worse"),
                         (result(100,20,65),"tradeoff"),(result(120,40,None),"incomparable"),
                         (result(120,40,0,"other"),"incomparable"),
                         (result(140,45,0,outcome=dynamic.LOSS),"different")]:
            self.assertEqual(dynamic._followup(a,b),verdict)

    def test_five_wins_one_clock_finish_still_dominate_six_losses(self):
        cells = [complete(dynamic.WIN),complete(dynamic.LOSS),missing("timeout")]
        trials = [dict(slots=slots,case=i,cell=cell,self="standard",kind="explore")
                  for slots,ids in (((0,1,2),[1]*6),((5,4,0),[2]+[0]*5))
                  for i,cell in enumerate(ids)]
        best = dynamic._best(trials,cells,separate=True)
        self.assertEqual(best["slots"],[5,4,0])
        self.assertEqual((best["counts"]["wins"],best["counts"]["timeouts"]),(5,1))
        cells[2] = missing("worker_timeout")
        self.assertIsNone(dynamic._best(trials,cells,separate=True))

    def test_validation_cannot_change_the_order_used_to_select_a_line(self):
        plans = [dict(roster=BASE)]
        first, _ = evaluated(plans, lambda _: complete(dynamic.WIN))
        initial = first["plans"][0]
        training_by_line = {}
        for own, foe, policy, response in scenarios(first, initial, "explore"):
            training_by_line.setdefault((own, policy), []).append((foe, response))
        training = {case for cases in training_by_line.values() for case in cases}
        validation = {foe for _, foe, _, _ in scenarios(first, initial, "validation")}
        training_orders = {foe for foe, _ in training}
        self.assertEqual(first["discovery_cases"], 18)
        self.assertEqual(len(training), 18)
        self.assertEqual(len(training_orders), 18)
        for cases in training_by_line.values():
            self.assertEqual(len(cases), 18)
            self.assertEqual(set(cases), training)
        self.assertEqual(len(validation), 6)
        self.assertTrue({tuple(foe) for foe in first["cases"][:6]}.issubset(training_orders))
        self.assertEqual(Counter(foe[0] for foe in training_orders), dict.fromkeys(FOES, 3))
        self.assertEqual(Counter(member for foe in training_orders for member in foe), dict.fromkeys(FOES, 9))
        self.assertEqual(Counter(foe[0] for foe in validation), dict.fromkeys(FOES, 1))
        for lead in FOES:
            self.assertEqual(Counter(response for foe, response in training if foe[0] == lead),
                             {"standard": 1, "save_shield": 1, "catch": 1})
        all_orders = [*training_orders, *validation]
        self.assertEqual(len({(foe[0], frozenset(foe[1:])) for foe in all_orders}), 24)

        second, _ = evaluated(plans, lambda key: complete(dynamic.LOSS if key[1] in validation else dynamic.WIN))
        a, b = initial["best"], second["plans"][0]["best"]
        self.assertEqual((a["slots"], a["policy"], a["counts"]), (b["slots"], b["policy"], b["counts"]))
        self.assertEqual((a["counts"]["wins"], a["validation"]["wins"], b["validation"]["losses"]),
                         (18, 6, 6))

    def test_move_hypotheses_remain_fixed_and_do_not_influence_lineup_selection(self):
        plans = [dict(roster=BASE)]
        hypotheses = ((FOES[0], "lanturn_other_moves", FOES[2]),
                      (FOES[3], FOES[4], "feraligatr_other_moves"))
        control, _ = evaluated(plans, lambda _: complete(dynamic.WIN))
        before = control["plans"][0]
        validation = {foe for _, foe, _, _ in scenarios(control, before, "validation")}
        losses = {*hypotheses, *validation}
        changed, _ = evaluated(plans, lambda key: complete(dynamic.LOSS if key[1] in losses else dynamic.WIN),
                               extra_cases=hypotheses)
        after = changed["plans"][0]
        fixed = scenarios(changed, after, "fixed")
        self.assertEqual({foe for _, foe, _, _ in fixed if foe in hypotheses}, set(hypotheses))
        self.assertEqual([case for case in fixed if case[1] not in hypotheses],
                         scenarios(control, before, "fixed"))
        self.assertEqual(changed["hypotheses_used"], 2)
        self.assertEqual(changed["fixed_cases"], control["fixed_cases"] + 2)
        self.assertEqual(changed["discovery_cases"], control["discovery_cases"])
        self.assertEqual(set(changed["variant_controls"].values()), {0, 1})
        for kind in ("explore", "validation"):
            cases = scenarios(changed, after, kind)
            self.assertEqual(cases, scenarios(control, before, kind))
            self.assertFalse({foe for _, foe, _, _ in cases}.intersection(hypotheses))
        for key in ("slots", "policy", "counts"):
            self.assertEqual(before["best"][key], after["best"][key])
        self.assertEqual(after["best"]["counts"]["wins"], 18)
        self.assertEqual(after["best"]["validation"]["losses"], 6)

    def test_short_previews_cannot_use_validation_as_a_screening_result(self):
        for size in (3,4,5):
            foes=FOES[:size]
            plans=[dict(roster=BASE,reason="baseline")]
            frontier=plans+[dict(roster=SWAP)]
            with patch.object(dynamic,"_native",side_effect=lambda refs,*_a,**_k:
                              native_results(refs,lambda _:complete(dynamic.WIN))) as native:
                dynamic.screen(plans,frontier,cards((*POOL,*foes)),foes,{}, {},
                               cache=None,deadline=None,cancelled=lambda:False)
            self.assertEqual({key[1] for key in native.call_args.args[0]},
                             set(dynamic._opposing(foes,[0,1,2])[:2]))

    def test_rotation_balances_all_roles_and_opposing_leads_in_24_battles(self):
        plans = [dict(roster=BASE), dict(roster=SWAP)]
        permutation = (4, 1, 5, 0, 3, 2)
        reordered = [dict(roster=tuple(p["roster"][i] for i in permutation)) for p in plans]
        win = complete(dynamic.WIN)
        observed = {"evidence": "observed"}
        standard, _ = evaluated(plans, lambda _: win, observed)
        more, _ = evaluated(plans, lambda _: win, {**observed, "more": True})
        permuted, _ = evaluated(reordered, lambda _: win, observed)
        self.assertGreater(more["requested"], standard["requested"])
        for reference, optional, permuted_plan in zip(
                standard["plans"], more["plans"], permuted["plans"], strict=True):
            rotation = scenarios(standard, reference, "rotation")
            self.assertEqual(len(set(rotation)), 24)
            self.assertEqual(reference["rotation"]["total"], 24)
            for i in range(3):
                self.assertEqual(Counter(own[i] for own, _, _, _ in rotation),
                                 dict.fromkeys(reference["roster"], 4))
            self.assertEqual(Counter(foe[0] for _, foe, _, _ in rotation), dict.fromkeys(FOES, 4))
            self.assertTrue(all(left == right == "standard" for _, _, left, right in rotation))
            self.assertEqual(rotation, scenarios(more, optional, "rotation"))
            self.assertEqual(rotation, scenarios(permuted, permuted_plan, "rotation"))
            self.assertEqual(reference["rotation"], optional["rotation"])
            self.assertEqual(reference["rotation"], permuted_plan["rotation"])
            fixed = [r for r in reference["runs"] if r["kind"] == "fixed"]
            self.assertGreater(len(fixed), 0)
            self.assertTrue(all(r["protected"] == (r["case"] == 0) for r in fixed))
        self.assertEqual(standard["ranking"], more["ranking"])

    def test_rotation_is_omitted_for_three_to_five_opponents(self):
        for size in (3, 4, 5):
            with self.subTest(size=size):
                report, _ = evaluated([dict(roster=BASE), dict(roster=SWAP)],
                                      lambda _: complete(dynamic.WIN), opponents=FOES[:size])
                self.assertEqual(report["status"], "evaluated")
                for plan in report["plans"]:
                    self.assertEqual(scenarios(report, plan, "rotation"), [])
                    self.assertEqual(plan["rotation"]["total"], 0)
                    self.assertFalse(plan["pending_rotation"])

    def test_rotation_and_validation_gate_tradeoffs_without_hiding_protected_losses(self):
        win, loss = complete(dynamic.WIN), complete(dynamic.LOSS)
        timeout = missing("worker_timeout")
        baseline = (win, loss, loss, loss)
        tradeoff = (loss, win, win, loss)
        validation = dynamic._paired([win, loss], [loss, win])

        def compare(*, fixed_result=tradeoff, rotation=tradeoff, rotation_reference=baseline,
                    verified=validation, fixed_run=None, rotation_run=None, **conditions):
            cells = []
            plans = []
            for i, (fixed, roles) in enumerate(((baseline, rotation_reference), (fixed_result, rotation))):
                runs = []
                for kind, rows in (("fixed", fixed), ("rotation", roles)):
                    for j, cell in enumerate(rows):
                        run = dict(cell=len(cells), kind=kind, case=j)
                        if kind == "fixed" and j == 0 and fixed_run:
                            run.update(fixed_run)
                        if kind == "rotation" and j == 0 and rotation_run:
                            run.update(rotation_run)
                        runs.append(run)
                        cells.append(cell)
                plans.append(dict(runs=runs, **(dict(validated=verified, **conditions) if i else {})))
            ranking = dynamic.rank(plans, cells)
            return ranking[0], plans[1]

        winner, promotion = compare()
        self.assertEqual(winner, 1)
        self.assertEqual(promotion["decision"], "balanced_tradeoff")
        self.assertEqual((promotion["paired"]["lower"], promotion["rotation"]["lower"],
                          promotion["validated"]["lower"]), (1, 1, 0))
        self.assertEqual((promotion["paired"]["lost"], promotion["rotation"]["lost"]), (1, 1))
        for label, changes, reason, fixed_lower in (
            ("worker interruption", dict(rotation=(loss, win, timeout, win), pending_rotation=True),
             "incomplete", 1),
            ("both sides share a pending rotation cell",
             dict(rotation=(loss, win, win, timeout), rotation_reference=(win, loss, loss, timeout),
                  pending_rotation=True), "incomplete", 1),
            ("rotation net loss", dict(rotation=(loss, loss, loss, loss)), "no_dominance", 1),
            ("rotation no gain", dict(rotation=baseline), "no_dominance", 1),
            ("fixed no gain", dict(fixed_result=(loss, win, loss, loss)), "no_dominance", 0),
            ("selection net loss", dict(verified=dynamic._paired([win, win], [loss, win])),
             "selection_risk", 1),
            ("observed opening", dict(fixed_run={"protected": True}), "no_dominance", 1),
            ("protected rotation loss", dict(rotation_run={"protected": True}), "no_dominance", 1),
            ("forced stay", dict(fixed_run={"self": "stay"}), "no_dominance", 1),
            ("sole counter lost", dict(lost_answers=[FOES[0]]), "static_risk", 1),
        ):
            with self.subTest(label=label):
                winner, rejected = compare(**changes)
                self.assertEqual(winner, 0)
                self.assertEqual(rejected["decision"], reason)
                self.assertEqual(rejected["paired"]["lower"], fixed_lower)

    def test_optional_search_cannot_drop_fixed_stay_loss_or_change_ranking(self):
        # This reverse preview order triggered the old fixed-condition omission.
        rosters = [BASE, SWAP, ("primeape", *BASE[1:]), (*BASE[:3], "primeape", *BASE[4:]),
                   (*BASE[:2], "sableye", *BASE[3:]), (*BASE[:-1], "primeape")]
        plans = [dict(roster=roster) for roster in rosters]

        def result(key):
            own, foe, policy, opposing = key
            if "sableye" in own and policy == "stay" and opposing == "save_shield":
                return complete(dynamic.LOSS)
            if "skarmory" in own and foe[0] in FOES[:3] and policy == opposing == "standard":
                return complete(dynamic.LOSS)
            return complete(dynamic.WIN)

        off, off_keys = evaluated(plans, result)
        on, on_keys = evaluated(plans, result, {"more": True})
        self.assertEqual(on_keys[:len(off_keys)], off_keys)
        self.assertEqual(off["ranking"], on["ranking"])
        self.assertEqual(off["fixed_unique"], on["fixed_unique"])
        self.assertEqual(off["recommended"], 0)
        self.assertEqual(on["plans"][1]["decision"], "no_dominance")
        self.assertGreater(on["plans"][1]["paired"]["win_gain"], 0)
        self.assertGreater(on["plans"][1]["paired"]["lost"], 0)
        for base, expanded in zip(off["plans"], on["plans"], strict=True):
            self.assertEqual(scenarios(off, base, "fixed"), scenarios(on, expanded, "fixed"))
            self.assertEqual(base["paired"], expanded["paired"])
        self.assertTrue(any(plan["runs"][-1]["kind"] == "optional" for plan in on["plans"]))

    def test_mandatory_interruption_holds_all_recommendations_but_optional_interruption_does_not(self):
        competitor = (*BASE[:4], "primeape", BASE[5])
        plans = [dict(roster=team) for team in (BASE, SWAP, competitor)]
        move_hypothesis = (FOES[0], "lanturn_other_moves", FOES[2])

        def result(key, interruption=None):
            own, foe, own_policy, foe_policy = key
            if interruption == "hypothesis" and foe == move_hypothesis:
                return missing("time_budget")
            if interruption == "competitor" and "primeape" in own:
                return missing("worker_timeout")
            if (interruption == "optional" and foe_policy == "standard"
                    and own_policy in ("catch", "stay", "sacrifice", "save_shield")):
                return missing("time_budget")
            return complete(dynamic.WIN if "sableye" in own else dynamic.LOSS)

        options = {"more": True}
        extra_cases = (move_hypothesis,)
        control, _ = evaluated(plans, result, options, extra_cases=extra_cases)
        self.assertEqual(control["recommended"], 1)
        self.assertFalse(control["mandatory_incomplete"])
        self.assertEqual(control["plans"][1]["decision"], "more_matched_wins")

        for interruption in ("hypothesis", "competitor", "optional"):
            with self.subTest(interruption=interruption):
                report, _ = evaluated(plans, lambda key: result(key, interruption), options,
                                      extra_cases=extra_cases)
                proposal = report["plans"][1]
                affected = [
                    (i, run) for i, plan in enumerate(report["plans"]) for run in plan["runs"]
                    if report["cells"][run["cell"]]["status"] == "uncomputed"
                ]
                self.assertTrue(affected)
                if interruption == "hypothesis":
                    self.assertEqual({i for i, _ in affected}, {0, 1, 2})
                    self.assertEqual({run["kind"] for _, run in affected}, {"fixed"})
                    self.assertEqual({tuple(report["cases"][run["case"]]) for _, run in affected},
                                     {move_hypothesis})
                    self.assertGreater(report["reasons"]["time_budget"], 0)
                elif interruption == "competitor":
                    self.assertEqual({i for i, _ in affected}, {2})
                    self.assertGreater(report["reasons"]["worker_timeout"], 0)
                    self.assertEqual(proposal["paired"], control["plans"][1]["paired"])
                else:
                    self.assertEqual({run["kind"] for _, run in affected}, {"optional"})
                    self.assertGreater(report["reasons"]["time_budget"], 0)
                    self.assertFalse(report["mandatory_incomplete"])
                    self.assertEqual(report["recommended"], 1)
                    self.assertEqual(proposal["decision"], control["plans"][1]["decision"])
                    self.assertEqual(proposal["paired"], control["plans"][1]["paired"])
                    continue
                self.assertTrue(report["mandatory_incomplete"])
                self.assertEqual(report["recommended"], 0)
                self.assertEqual(proposal["decision"], "incomplete")
                self.assertGreater(proposal["paired"]["lower"], 0)
                self.assertTrue(all(p["decision"] not in ("more_matched_wins", "balanced_tradeoff")
                                    for p in report["plans"]))

    def test_common_completed_bounds_and_clock_and_worker_are_separate(self):
        w, l = complete(dynamic.WIN), complete(dynamic.LOSS)
        clock = missing("timeout", elapsed_ms=270000)
        worker = missing("worker_timeout")
        shared = missing("time_budget")
        diff = dynamic._paired([l, w, clock, shared, clock, clock],
                               [w, worker, worker, shared, w, l])
        self.assertEqual((diff["total"], diff["common"], diff["before"]["wins"], diff["after"]["wins"]),
                         (6, 1, 0, 1))
        self.assertEqual((diff["lower"], diff["upper"], diff["dropped"]), (-2, 3, 1))
        self.assertEqual(diff["before_all"]["timeouts"], 3)
        self.assertEqual(diff["before_all"]["other_uncomputed"], 1)
        self.assertEqual(diff["after_all"]["timeouts"], 0)
        self.assertEqual(diff["after_all"]["other_uncomputed"], 3)
        # An exact shared cell cancels; equal-valued but independent unknowns do not.
        self.assertEqual((dynamic._paired([clock], [clock])["lower"],
                          dynamic._paired([clock], [dict(clock)])["lower"]), (0, -1))

        def result(key):
            if key[1] == FOES[:3]:
                return clock
            if key[1] == FOES[3:]:
                return worker
            return w

        report, _ = evaluated([dict(roster=BASE)], result)
        self.assertGreater(report["reasons"]["timeout"], 0)
        self.assertGreater(report["reasons"]["worker_timeout"], 0)
        self.assertEqual(report["retryable"], report["reasons"]["worker_timeout"])
        self.assertEqual(report["counts"]["timeouts"], report["reasons"]["timeout"])

        cells = [l, worker, complete(dynamic.DRAW), w, l]
        plans = [dict(runs=[dict(cell=i, kind="fixed") for i in indices])
                 for indices in ((0, 1, 2), (3, 4, 2))]
        self.assertEqual(dynamic.rank(plans, cells), [0, 1])
        self.assertEqual(plans[1]["paired"]["win_gain"], 1)
        self.assertEqual(plans[1]["paired"]["lower"], 0)
        self.assertEqual(plans[1]["decision"], "uncertain")

    def test_slot_permutation_preserves_the_simulated_teams_and_optimized_lineups(self):
        permutation = (4, 1, 5, 0, 3, 2)
        original = [dict(roster=BASE), dict(roster=SWAP)]
        reordered = [dict(roster=tuple(p["roster"][i] for i in permutation)) for p in original]
        result = lambda _: complete(dynamic.WIN)
        left, left_keys = evaluated(original, result)
        right, right_keys = evaluated(reordered, result)
        self.assertEqual(left_keys, right_keys)
        self.assertEqual(left["cases"], right["cases"])
        for a, b in zip(left["plans"], right["plans"], strict=True):
            self.assertEqual(a["selection"], b["selection"])
            self.assertEqual(a["selection"]["orders"], 120)
            for kind in ("fixed", "explore"):
                self.assertEqual(scenarios(left, a, kind), scenarios(right, b, kind))
            self.assertEqual(tuple(a["roster"][i] for i in a["best"]["slots"]),
                             tuple(b["roster"][i] for i in b["best"]["slots"]))

    def test_tied_lineups_keep_species_order_when_charged_slots_change_the_card_id(self):
        rows = [dict(species=x, fast="QUICK", charged1="CHARGE_A", charged2="CHARGE_B") for x in BASE]
        swapped = [*rows[:-1], dict(rows[-1], charged1="CHARGE_B", charged2="CHARGE_A")]

        def lineups(entries):
            team = tuple(map(core.combatant_id, entries))
            public_cards = dict(zip(team, entries, strict=True))
            matrix = ratings(team, FOES, lambda *_: 550)
            selected, proof = search.orders(team, FOES, matrix, cards=public_cards)
            self.assertEqual(proof["orders"], 120)
            self.assertEqual(len(selected), 2)
            return team, [tuple(public_cards[team[i]]["species"] for i in trio) for trio in selected]

        original_ids, original = lineups(rows)
        changed_ids, changed = lineups(swapped)
        self.assertEqual(original_ids[:-1], changed_ids[:-1])
        self.assertNotEqual(original_ids[-1], changed_ids[-1])
        self.assertEqual(original, changed)

    def test_incomplete_other_lineup_verification_cannot_promote_a_fixed_win_gain(self):
        late_orders = {(FOES[2], FOES[5], FOES[1]), (FOES[5], FOES[0], FOES[4])}
        plans = [dict(roster=BASE), dict(roster=SWAP)]

        def simulate(key, *, timeouts):
            own, foe, policy, _ = key
            if timeouts and policy == "hold" and foe in late_orders:
                return missing("worker_timeout")
            return complete(dynamic.LOSS if "skarmory" in own else dynamic.WIN)

        complete_report, _ = evaluated(plans, lambda key: simulate(key, timeouts=False))
        self.assertEqual(complete_report["recommended"], 1)
        report, _ = evaluated(plans, lambda key: simulate(key, timeouts=True))
        self.assertEqual({tuple(order) for order in report["cases"][4:6]}, late_orders)
        proposal = report["plans"][1]
        self.assertEqual(proposal["paired"], complete_report["plans"][1]["paired"])
        self.assertGreater(proposal["paired"]["win_gain"], 0)
        self.assertEqual(proposal["counts"]["uncomputed"], 0)
        self.assertTrue(proposal["pending_selection"])
        self.assertGreater(report["reasons"]["worker_timeout"], 0)
        self.assertEqual(proposal["decision"], "incomplete")
        self.assertEqual(report["recommended"], 0)

    def test_screen_skips_an_out_of_range_order_for_a_three_member_preview(self):
        plans = [dict(roster=BASE)]
        frontier = [*plans, dict(roster=SWAP)]
        with patch.object(dynamic, "_native") as native:
            result, stats = dynamic.screen(plans, frontier, cards((*POOL, *FOES[:3])), FOES[:3],
                                           {}, {"opponent_order": [0, 1, 5]}, cache=None, deadline=None,
                                           cancelled=lambda: False)
        self.assertEqual(result, plans)
        self.assertEqual(stats, {})
        native.assert_not_called()

    def test_screen_uses_all_28_legal_rosters_including_skarmory_to_sableye(self):
        all_cards = cards((*POOL, *FOES))
        matrix = ratings(POOL, FOES, lambda x, *_: {"primeape": 710, "sableye": 260}.get(x, 550))
        frontier = []
        plans, stats = search.shortlist(BASE, POOL, FOES, matrix, core.weight_rows(
            [all_cards[x] for x in FOES]), {x: x for x in POOL}, frontier=frontier)
        self.assertEqual(stats["evaluated"], 28)
        self.assertEqual({frozenset(p["roster"]) for p in frontier},
                         {frozenset(team) for team in combinations(POOL, 6)})
        self.assertIn(SWAP, [tuple(p["roster"]) for p in frontier])
        self.assertEqual(len(plans), 6)

        def result(key):
            own = key[0]
            return complete(dynamic.WIN if "sableye" in own else dynamic.LOSS)

        with patch.object(dynamic, "_native", side_effect=lambda refs, *_a, **_k:
                          native_results(refs, result)) as native:
            screened, summary = dynamic.screen(plans, frontier, all_cards, FOES, {}, {},
                                               cache=None, deadline=None, cancelled=lambda: False)
        requests = set(native.call_args.args[0])
        self.assertEqual((summary["teams"], summary["omitted"], summary["unique"]),
                         (28, 0, len(requests)))
        self.assertLessEqual(len(requests), dynamic.SCREEN_LIMIT)
        self.assertEqual(screened[0], plans[0])
        self.assertEqual(len(screened), len(plans))
        # These fixtures place the reference trio jobs in alphabetical species order.
        axis = tuple(sorted(range(6), key=BASE.__getitem__))
        for plan in frontier:
            for slots, foe in product((axis[:3], axis[3:]), (FOES[:3], FOES[3:])):
                own = tuple(plan["roster"][i] for i in slots)
                self.assertIn((own, foe, "standard", "standard"), requests)

    def test_signed_margin_prefers_safer_winner_without_hiding_a_hole(self):
        opponents = ("first", "second")
        weights = dict.fromkeys(opponents, 0.5)
        scores = {"A": (550, 550), "B": (900, 550), "C": (900, 490),
                  "close_loss": (550, 490), "heavy_loss": (550, 100)}
        matrix = {(x, q, core.STANDARD): s for x, row in scores.items()
                  for q, s in zip(opponents, row, strict=True)}
        ranks = {name: core.rank_partial([name], opponents, matrix, weights) for name in scores}
        a, b = [core.team_summary([name], opponents, matrix, weights) for name in ("A", "B")]
        self.assertEqual((a["coverage"], a["d0"], a["d1"]), (b["coverage"], b["d0"], b["d1"]))
        self.assertGreater(b["margin"], a["margin"])
        self.assertLess(ranks["B"], ranks["A"])
        self.assertLess(ranks["A"], ranks["C"])
        self.assertLess(ranks["close_loss"], ranks["heavy_loss"])

    def test_guard_checks_the_seventh_opponent_and_handles_uncomputed_separately(self):
        opponents = (*FOES, "seventh")
        all_cards = cards((*POOL, *opponents))
        metadata = [all_cards[q] for q in opponents]
        matrix = ratings(BASE, opponents, lambda x, q, _: 550 if q != "seventh" or x == BASE[0] else 480)
        substitute = (POOL[-1], *BASE[1:])

        def run(score):
            builder = Mock()

            def calculate(_, own, enemy, _versions, _engine, _work, *, known, shields_list, **_kw):
                self.assertEqual([q["id"] for q in enemy], ["seventh"])
                self.assertEqual([x["id"] for x in own], ["sableye"])
                new = ratings([own[0]["id"]], [enemy[0]["id"]], lambda *_: score, shields_list)
                return {**known, **{key: v for key, v in new.items() if v is not None}}, {}

            builder._matrix.side_effect = calculate
            plans = [dict(roster=BASE), dict(roster=substitute)]
            count = evidence.answer_guard(builder, BASE, plans, all_cards, metadata[:6], metadata,
                                          matrix, None, None, None)
            self.assertEqual(count, 7)
            self.assertEqual(builder._matrix.call_count, 3)
            return plans[1]

        lost = run(480)
        self.assertEqual(lost["lost_answers"], ["seventh"])
        self.assertEqual(len(lost["answer_risks"]), 3)
        self.assertFalse(lost["missing"])
        unknown = run(None)
        self.assertEqual(unknown["lost_answers"], [])
        self.assertTrue(unknown["missing"])
        self.assertTrue(all(row["unknown"] for row in unknown["answer_risks"]))
        rescued = run(520)
        self.assertEqual(rescued["answer_risks"], [])

    def test_guard_checks_an_uneven_shield_answer_against_the_seventh_opponent(self):
        foes = (*FOES, "seventh")
        all_cards = cards((*POOL, *foes))
        opponents = [all_cards[q] for q in foes]
        matrix = ratings(BASE, foes, lambda x, q, sh: 550
                         if q == "seventh" and x == BASE[0] and sh == (0, 1) else 480,
                         core.ALL_SHIELDS)
        for rating in (480, None):
            with self.subTest(rating=rating):
                replacement = "sableye"
                completed = {} if rating is None else {(replacement, "seventh", (0, 1)): rating}
                builder = Mock()
                builder._matrix.return_value = ({**matrix, **completed}, {})
                plans = [dict(roster=BASE), dict(roster=(replacement, *BASE[1:]))]
                evidence.answer_guard(builder, BASE, plans, all_cards, opponents[:6], opponents,
                                      matrix, None, None, None)
                builder._matrix.assert_called_once()
                call = builder._matrix.call_args
                self.assertEqual(call.args[1:3], ([all_cards[replacement]], [all_cards["seventh"]]))
                self.assertEqual(call.kwargs["shields_list"], [(0, 1)])
                unknown = rating is None
                self.assertEqual(plans[1]["answer_risks"],
                                 [dict(foe="seventh", shield=[0, 1], unknown=unknown)])
                self.assertEqual(plans[1]["missing"], unknown)
                self.assertEqual(plans[1]["lost_answers"], [] if unknown else ["seventh"])

    def test_two_distinct_answers_must_share_the_same_two_shields(self):
        own = ("first", "second")
        foes = ("steel_a", "steel_b")

        def matrix(cost):
            return ratings(own, foes, lambda x, q, sh: 650
                           if own.index(x) == foes.index(q) and sh[0] >= cost else 450,
                           core.ALL_SHIELDS)

        self.assertEqual(core.max_matching(own, foes, matrix(2)), 2)
        self.assertEqual(evidence.role_conflicts(own, foes, matrix(2)), [
            dict(foes=list(foes), shared=[], blocked=[[0, 0], [1, 0], [0, 1], [1, 1], [2, 0], [0, 2]])
        ])
        self.assertEqual(evidence.role_conflicts(own, foes, matrix(1)), [])
        one_answer = ratings(own, foes, lambda x, *_: 600 if x == own[0] else 490, core.ALL_SHIELDS)
        self.assertEqual(evidence.role_conflicts(own, foes, one_answer)[0]["shared"], [own[0]])

    def test_unused_end_resources_do_not_promote_but_opposing_choices_change_robustness(self):
        cells = [complete(dynamic.WIN, facts={"end": {"hp": 10, "shields": 0, "energy": 0}}),
                 complete(dynamic.WIN, facts={"end": {"hp": 100, "shields": 2, "energy": 90}})]
        plans = [dict(roster=roster, runs=[dict(cell=i, kind="fixed")])
                 for i, roster in enumerate((BASE, SWAP))]
        self.assertEqual(dynamic.rank(plans, cells), [0, 1])
        self.assertEqual(plans[1]["decision"], "no_dominance")

        def result(key):
            if key[3] == "catch":
                return complete(dynamic.LOSS)
            return complete(dynamic.WIN)

        report, _ = evaluated([dict(roster=BASE)], result, {"tendency": "catch"})
        plan = report["plans"][0]
        opponent_changes = [row for row in plan["pressure"] if row["axis"] == "opponent"]
        self.assertTrue(opponent_changes)
        self.assertTrue(all(row["outcome"] == "lost" for row in opponent_changes))
        self.assertEqual(plan["robust_wins"], 0)
        control, _ = evaluated([dict(roster=BASE)], lambda _: complete(dynamic.WIN), {"tendency": "catch"})
        self.assertEqual(control["plans"][0]["robust_wins"], len(opponent_changes))

    def test_pressure_counts_only_opposing_policy_changes_that_took_effect(self):
        def result(key):
            _, foe, _, opposing = key
            changed = opposing == "catch" and foe == FOES[:3]
            return complete(dynamic.WIN, facts={"foe_policy_changed": changed})

        report, _ = evaluated([dict(roster=BASE)], result, {"tendency": "catch"})
        plan = report["plans"][0]
        changes = [entry for entry in plan["pressure"] if entry["axis"] == "opponent"]
        self.assertEqual(len(changes), 2)
        self.assertEqual({entry["case"] for entry in changes}, {0})
        self.assertEqual(plan["robust_wins"], 2)
        self.assertTrue(all(report["cells"][entry["changed"]]["facts"]["foe_policy_changed"]
                            for entry in changes))
