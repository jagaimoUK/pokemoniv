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
