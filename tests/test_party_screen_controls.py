"""Synthetic controls for the expanded fixed-policy construction screen."""

from collections import defaultdict
from unittest import TestCase
from unittest.mock import patch

import pvpoke_party_core as core
import pvpoke_party_dynamic as dynamic
from test_party_reliability import cards, complete, missing, native_results, ratings


BASE = tuple("abcdef")
FOES = tuple("uvwxyz")
REFERENCE = dict(roster=BASE, reason="baseline")


def exchange(member, reason="static"):
    return dict(roster=(member, *BASE[1:]), reason=reason)


def screen(plans, frontier, classify, *, matrix=None, opponents=FOES, options=None):
    pool = {p for team in frontier for p in team["roster"]}
    if matrix is None:
        matrix = ratings(pool, opponents, lambda *_: 550, core.ALL_SHIELDS)
    with patch.object(dynamic, "_native", side_effect=lambda refs, *_args, **_kwargs:
                      native_results(refs, classify)) as native:
        selected, stats = dynamic.screen(plans, frontier, cards((*pool, *opponents)),
                                         opponents, {}, options or {}, cache=None, deadline=None,
                                         cancelled=lambda: False, matrix=matrix)
    return selected, stats, set(native.call_args.args[0])


def winning_option(key):
    return complete(dynamic.WIN if key[0][0] == "option00" else dynamic.LOSS)


class FixedPolicyScreenTests(TestCase):
    def test_screen_budget_adds_opposing_orders_in_complete_pairs(self):
        for trios, orders in ((25, 4), (36, 4), (37, 2)):
            with self.subTest(trios=trios):
                candidates = [exchange(f"option{i:02}") for i in range(trios - 2)]
                plans = [REFERENCE, candidates[-1]]
                _, stats, requests = screen(plans, [REFERENCE, *candidates], winning_option)
                self.assertEqual(len({own for own, *_ in requests}), trios)
                self.assertEqual((stats["omitted"], stats["opposing_orders"], len(requests)),
                                 (0, orders, trios * orders))
                self.assertEqual({(policy, response) for _, _, policy, response in requests},
                                 {("standard", "standard")})

    def test_known_answer_loss_is_removed_before_sizing_opposing_orders(self):
        candidates = [exchange(f"option{i:02}") for i in range(22)]
        lost_answer = exchange("known_loss")
        plans = [REFERENCE, candidates[-1]]
        frontier = [REFERENCE, *candidates, lost_answer]
        pool = {p for team in frontier for p in team["roster"]}
        matrix = ratings(pool, FOES, lambda *_: 550, core.ALL_SHIELDS)
        for member in (*BASE[1:], "known_loss"):
            matrix[member, FOES[0], (0, 2)] = 450
        _, stats, requests = screen(plans, frontier, winning_option, matrix=matrix)
        self.assertEqual(stats["known_answer_losses"], 1)
        self.assertEqual((len({own for own, *_ in requests}), len(requests)), (24, 144))
        self.assertEqual({foe[0] for _, foe, _, _ in requests}, set(FOES))
        self.assertFalse(any("known_loss" in own for own, *_ in requests))

    def test_screen_stops_when_next_two_trios_do_not_fit(self):
        candidates = [exchange(f"option{i:02}") for i in range(69)]
        two_new_trios = dict(roster=("first_new", "b", "c", "second_new", "e", "f"), reason="static")
        one_new_trio = exchange("later")
        plans = [REFERENCE, candidates[0]]
        frontier = [REFERENCE, *candidates, two_new_trios, one_new_trio]
        _, stats, requests = screen(plans, frontier, winning_option)
        self.assertEqual((stats["teams"], stats["omitted"], stats["opposing_orders"], len(requests)),
                         (70, 2, 2, 142))
        self.assertTrue(all({"first_new", "second_new", "later"}.isdisjoint(own)
                            for own, *_ in requests))

    def test_whole_identical_rounds_use_at_most_144_trials_and_try_all_six_leads(self):
        candidates = [exchange(f"option{i:02}") for i in range(10)]
        plans = [REFERENCE, *candidates[-2:]]
        frontier = [REFERENCE, *candidates]
        selected, stats, requests = screen(plans, frontier, winning_option)
        probes = defaultdict(set)
        for own, foe, policy, response in requests:
            probes[own].add((foe, policy, response))
        self.assertEqual((stats["teams"], stats["omitted"], stats["unique"]), (11, 0, 144))
        self.assertEqual((len(probes), len(requests), stats["fixed_per_team"]), (12, 144, 24))
        first_trio = probes[BASE[:3]]
        for scenarios in probes.values():
            self.assertEqual(scenarios, first_trio)
        self.assertCountEqual([foe[0] for foe, policy, response in first_trio
                               if (policy, response) == ("standard", "standard")], FOES)
        self.assertCountEqual([(policy, response) for _, policy, response in first_trio],
                              [("standard", "standard")] * 6 + [("stay", "save_shield")] * 2
                              + [("hold", "standard")] * 2 + [("farm", "save_shield")] * 2)
        self.assertEqual(selected[1]["roster"], candidates[0]["roster"])
        for order, options in ((frontier, {"more": True}),
                               ([REFERENCE, *reversed(candidates)], {})):
            self.assertEqual(screen(plans, order, winning_option, options=options),
                             (selected, stats, requests))

    def test_only_measured_answer_losses_are_skipped_and_reserved_seats_remain(self):
        owned = exchange("owned", "owned_combo")
        boundary = exchange("boundary", "boundary")
        static = exchange("static_seed")
        known_loss = exchange("known_loss")
        missing_rating = exchange("missing_rating")
        plans = [REFERENCE, owned, boundary, static]
        frontier = [*plans, known_loss, missing_rating, exchange("another")]
        pool = {p for team in frontier for p in team["roster"]}
        matrix = ratings(pool, FOES, lambda *_: 550, core.ALL_SHIELDS)
        shield = (0, 2)
        for member in (*BASE[1:], "known_loss", "owned"):
            matrix[member, FOES[0], shield] = 450
        del matrix["missing_rating", FOES[0], shield]

        def classify(key):
            return complete(dynamic.WIN if key[0][0] == "missing_rating" else dynamic.LOSS)

        selected, stats, requests = screen(plans, frontier, classify, matrix=matrix)
        self.assertEqual(stats["known_answer_losses"], 2)
        self.assertTrue({key[0][0] for key in requests}.isdisjoint({"owned", "known_loss"}))
        self.assertEqual(selected[:3], plans[:3])
        self.assertEqual(selected[3]["roster"], missing_rating["roster"])

    def test_time_budget_in_one_stay_trial_keeps_the_original_candidates(self):
        preferred = exchange("option00")
        plans = [REFERENCE, exchange("static_seed")]
        frontier = [*plans, preferred]
        selected, _, _ = screen(plans, frontier, winning_option)
        self.assertEqual(selected[1]["roster"], preferred["roster"])

        def interrupted(key):
            if key[0][0] == "option00" and key[1][0] == FOES[1] and key[2] == "stay":
                return missing("time_budget")
            return winning_option(key)

        selected, stats, _ = screen(plans, frontier, interrupted)
        self.assertEqual(stats["retryable"], 1)
        self.assertEqual(selected, plans)

    def test_guarded_regressions_outweigh_other_screen_wins(self):
        plans = [REFERENCE, exchange("static_seed")]
        mild, risky = exchange("mild"), exchange("risky")
        frontier = [*plans, risky, mild]
        for evidence, guarded_policy in (("hypothesis", "stay"), ("observed", "standard")):
            with self.subTest(evidence=evidence):
                def classify(key):
                    own, foe, policy, _ = key
                    guarded = policy == guarded_policy and (policy == "stay" or foe == FOES[:3])
                    if own[0] == "risky":
                        return complete(dynamic.LOSS if guarded else dynamic.WIN)
                    wins_one_more = own[0] == "mild" and foe == FOES[3:] and policy == "standard"
                    return complete(dynamic.WIN if guarded or wins_one_more else dynamic.LOSS)

                selected, _, _ = screen(plans, frontier, classify, options={"evidence": evidence})
                self.assertEqual(selected[1]["roster"], mild["roster"])

    def test_observed_loss_cannot_claim_a_static_or_change_size_seat_in_a_short_screen(self):
        risky = exchange("risky")
        clean = [dict(roster=(f"clean{i:02}", "b", "c", "changed", "e", "f"), reason="static")
                 for i in range(21)]
        plans = [REFERENCE, risky, *clean[:2]]

        def classify(key):
            own, foe, _, _ = key
            is_observed = foe == FOES[:3]
            if "risky" in own:
                return complete(dynamic.LOSS if is_observed else dynamic.WIN)
            return complete(dynamic.WIN if is_observed else dynamic.LOSS)

        for opponents, orders in ((FOES[:4], 2), (FOES, 4)):
            with self.subTest(orders=orders):
                selected, stats, _ = screen(plans, [*plans, *clean[2:]], classify,
                                            opponents=opponents, options={"evidence": "observed"})
                self.assertEqual([p["roster"] for p in selected],
                                 [p["roster"] for p in [REFERENCE, *clean[:3]]])
                self.assertEqual(stats["opposing_orders"], orders)

    def test_reserved_comparisons_leave_seats_for_one_and_two_changes(self):
        owned = exchange("owned", "owned_combo")
        boundary = exchange("boundary", "boundary")
        singles = [exchange(f"single{i}") for i in range(3)]
        double = dict(roster=("double_first", "b", "c", "double_second", "e", "f"), reason="static")
        plans = [REFERENCE, owned, boundary, *singles]
        frontier = [*plans, double]

        def classify(key):
            own, _, policy, _ = key
            wins = own[0].startswith("single") or (own[0].startswith("double") and policy == "stay")
            return complete(dynamic.WIN if wins else dynamic.LOSS)

        selected, stats, _ = screen(plans, frontier, classify)
        self.assertEqual(stats["opposing_orders"], 6)
        self.assertEqual(selected[:3], plans[:3])
        self.assertCountEqual([p["roster"] for p in selected[3:]],
                              [singles[0]["roster"], singles[1]["roster"], double["roster"]])

    def test_short_previews_do_not_expand_beyond_the_two_standard_orders_with_a_matrix(self):
        plans = [REFERENCE, exchange("static_seed")]
        frontier = [*plans, exchange("option00")]
        for size in (3, 4, 5):
            with self.subTest(size=size):
                preview = FOES[:size]
                _, stats, requests = screen(plans, frontier, winning_option, opponents=preview)
                self.assertEqual((stats["opposing_orders"], stats["fixed_per_team"]), (2, 4))
                self.assertEqual({(foe, policy, response) for _, foe, policy, response in requests},
                                 {(preview[:3], "standard", "standard"),
                                  ((*preview[1:3], preview[3 % size]), "standard", "standard")})
