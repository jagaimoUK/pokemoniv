"""Synthetic fixture for the shared party analysis and opponent views."""
from itertools import product
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pvpoke_party_core as core
import pvpoke_party_field as field
import pvpoke_party_strategy_report as report


class StrategyReport(unittest.TestCase):
    def test_three_columns_are_not_an_oracle_or_a_five_line_claim(self):
        # Order is primary, alternative, primary+hold, alternative+hold, reserve.
        examples = {
            "LWLWL": "selection", "LLLWL": "tactic", "LLWWL": "tactic",
            "LLLLL": "remaining", "LLWLL": "other", "LLLLW": "other",
            "LLLLD": "other", "LLLLT": "unknown", "LL?LL": "unknown",
            "WTLWL": "unknown", "LLL?L": "unknown", "TWLWL": "unknown",
            "WLLDL": "regressed", "LWLLL": "regressed",
            "DDLLL": "regressed", "LLLDL": "other", "WWWWL": "other",
        }
        rows = [dict(outcomes="".join(col)) for col in zip(*examples, strict=True)]
        self.assertEqual(report.steps(rows[:4], rows[4]), list(examples.values()))
        self.assertEqual(report.steps([dict(outcomes="L")] * 4, None), ["unknown"])

    def test_public_matchup_columns_and_shared_shields(self):
        own, real, preview = "abcdef", "ABCDEF", "UVWXYZ"
        public = dict(zip(real, preview, strict=True))
        matrix = {(p, q, s): (700 if q in real else 450)
                  for p, q, s in product(own, real + preview, core.ALL_SHIELDS)}
        matrix["a", "U", (0, 0)] = matrix["a", "V", (0, 0)] = 600
        matrix["a", "U", (2, 1)] = matrix["b", "V", (2, 1)] = 610
        matrix["c", "U", (1, 2)] = 500
        matrix["a", "W", (2, 2)] = None
        rows, pairs = report.coverage(own, real, public, matrix)
        self.assertEqual([row["target"] for row in rows], list(real))
        self.assertEqual(rows[0]["preview"], "U")
        self.assertEqual(rows[0]["ratings"][0], [600, 450, 450])
        self.assertEqual(rows[0]["all_ratings"][0][7], 610)
        self.assertEqual(rows[0]["all_ratings"][2][5], 500)
        self.assertIsNone(rows[2]["ratings"][0][2])
        self.assertFalse(any("C" in pair["foes"] for pair in pairs))
        pair = next(pair for pair in pairs if pair["foes"] == ["A", "B"])
        self.assertEqual(pair["shared"], ["a"])
        self.assertIn([1, 1], pair["blocked"])  # Four own shields would be required.
        self.assertNotIn([0, 1], pair["blocked"])

    def test_trace_preserves_same_turn_replacement_but_no_private_state(self):
        common = dict(turn=32, hp=0, max_hp=109, energy=31, shields=1, species="a",
                      opponent="D", opponent_shields=0, opponent_hp_bucket=8,
                      opponent_hp="private", opponent_energy="private", bench=["private"])
        cell = dict(status="completed", outcome=field.dynamic.WIN, facts=dict(
            checkpoints=[common, dict(common, species="b", hp=103, energy=0)] * 3,
            first_ko=dict(own=dict(private="private")), opponent_prompt="private",
            decision=dict(turn=17, species="a", available="shield_yes", chosen="shield_no",
                          observation="private")))
        summary = report.trace(cell)
        self.assertNotIn("private", json.dumps(summary))
        self.assertEqual(len(summary["events"]), 5)
        self.assertEqual([e["hp"] for e in summary["events"][:2]], [0, 103])
        self.assertEqual(summary["decision"]["turn"], 17)
        self.assertEqual(report.trace(dict(status="uncomputed", reason="timeout")),
                         dict(events=[], decision=None, reason="timeout"))
        self.assertEqual(report.trace(dict(status="completed", outcome=field.dynamic.WIN)),
                         dict(events=[], decision=None, reason=None))

    def test_switch_markers_follow_states_even_on_the_same_turn(self):
        common = dict(turn=24, species="a", hp=10, max_hp=120, energy=5,
                      opponent="A", opponent_shields=0, shields=1)
        next_foe = dict(common, opponent="B")
        switched = dict(next_foe, species="c", hp=100, energy=0)

        def after(point, side):
            return dict(turn=point["turn"], own=point, shields=point["shields"],
                        opponent=dict(species=point["opponent"]), events=[dict(side=side)])

        facts = dict(checkpoints=[common, next_foe, switched], first_ko=after(common, "opponent"),
                     first_replacement=after(next_foe, "opponent"),
                     first_voluntary_switch=after(switched, "self"))
        events = report.trace(dict(facts=facts))["events"]
        self.assertEqual([e["flags"] for e in events], [["foe_faint"], ["foe_replace"], ["self_switch"]])
        facts["checkpoints"].append(switched)
        self.assertFalse(any("flags" in e for e in report.trace(dict(facts=facts))["events"][2:]))

    def test_each_result_reuses_its_exact_battle_and_opponent_index(self):
        keys = "abcdefABCDEF"
        cards = {k: {"roster_clause_id": k} for k in keys}
        matrix = {(p, q, s): 470 for p, q, s in product(keys, keys, core.ALL_SHIELDS)}
        submissions = []

        def native(trials, *_args, **_kwargs):
            submissions.extend(trials)
            cells = {}
            for key in trials:
                own, foe, policy, _ = key
                if foe[0] == "A":
                    cells[key] = dict(status="uncomputed", reason="time_budget")
                elif foe[0] == "B":
                    cells[key] = dict(status="uncomputed", reason="timeout")
                else:
                    event = dict(turn=42, species=own[0], hp=76, max_hp=115, energy=29,
                                 shields=int(policy == "save_shield"), opponent=foe[0],
                                 opponent_shields=0)
                    cells[key] = dict(status="completed", outcome=field.dynamic.LOSS,
                                      facts=dict(checkpoints=[event]))
            return cells, len(trials), 0, "digest", "revision"

        with patch.object(field.dynamic, "_native", native):
            match = field.evaluate(SimpleNamespace(_cancel=False), ["abcdef"], "ABCDEF",
                                   {k: k for k in keys}, matrix, cards, {}, None)
        self.assertEqual(len(submissions), 5 * 60)
        self.assertEqual(len(set(submissions)), len(submissions))
        plan, = match["plans"]
        self.assertEqual(plan["steps"].count("remaining"), 40)
        self.assertEqual(plan["steps"].count("unknown"), 20)
        self.assertEqual(plan["results"][1]["order"], plan["results"][3]["order"])
        for row in plan["results"]:
            for foe, code, trace in zip(match["panel"], row["outcomes"], row["traces"], strict=True):
                if foe[0] in "AB":
                    self.assertEqual((code, trace["reason"]),
                                     ("?", "time_budget") if foe[0] == "A" else ("T", "timeout"))
                else:
                    event, = trace["events"]
                    self.assertEqual(event["opponent"], foe[0])
                    self.assertEqual(event["species"], row["order"][0])
                    self.assertEqual(event["shields"], int(row["policy"] == "save_shield"))

    def test_progress_counts_unique_battles_across_chunks_and_cache_hits(self):
        keys = "abcdefABCDEF"
        matrix = {(p, q, s): 470 for p, q, s in product(keys, keys, core.ALL_SHIELDS)}
        observed = []

        def native(trials, *_args, on_progress, **_kwargs):
            batch = {key: dict(status="uncomputed", reason="pending") for key in trials}
            on_progress(batch)
            for key in trials[:-1]:
                batch[key] = dict(status="completed", outcome=field.dynamic.WIN)
            batch[trials[-1]] = dict(status="uncomputed", reason="timeout")
            on_progress(batch)
            return batch, len(trials)-1, 1, "digest", "revision"

        def progress(counts, total):
            observed.append((counts["completed"], counts["timeouts"], total))

        with (patch.object(field.dynamic, "_native", native),
              patch.object(field.dynamic, "CONSTRUCTION_LIMIT", 160)):
            field.evaluate_panels(SimpleNamespace(_cancel=False), ["abcdef"],
                                  [("ABCDEF", "specified"), ("ABCDEF", "meta")],
                                  {k:k for k in keys}, matrix, {}, {}, None, progress=progress)
        self.assertEqual(observed, [(0, 0, 300), (159, 1, 300), (159, 1, 300), (298, 2, 300)])
