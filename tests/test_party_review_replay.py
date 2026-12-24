"""Compare the synthetic review replays with the approved offline game data."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from tools.party_review_replay import paired


ROOT = Path(__file__).resolve().parents[1]
REPLAY_REPO = Path(os.environ.get("PARTY_REVIEW_REPO", ROOT)).resolve()
LEGACY = os.environ.get("PARTY_REVIEW_EXPECT_LEGACY") == "1"
SNAPSHOT = REPLAY_REPO / "data" / "pvpoke_runtime"
HAS_DATA = shutil.which("node") and all((SNAPSHOT / name).is_file()
                                        for name in ("gamemaster.json", "Pokemon.js"))


def run_replay(*scenarios):
    command = [sys.executable, "-B", str(ROOT / "tools" / "party_review_replay.py"),
               "--repo", str(REPLAY_REPO)]
    for name in scenarios:
        command.extend(["--scenario", name])
    run = subprocess.run(command, cwd=REPLAY_REPO, capture_output=True, timeout=120)
    if run.returncode:
        raise AssertionError(run.stderr.decode("utf-8", errors="replace"))
    return json.loads(run.stdout)


class PairingTest(unittest.TestCase):
    def test_clock_expiry_remains_outside_the_common_completed_sample(self):
        win = dict(status="completed", outcome="self_ko_win")
        loss = dict(status="completed", outcome="opponent_ko_win")
        expiry = dict(status="uncomputed", reason="timeout", elapsed_ms=270000)
        result = paired([win, expiry, loss], [expiry, loss, win])
        self.assertEqual(result["common"], 1)
        self.assertEqual(result["losses_to_wins"], 1)
        self.assertEqual(result["transitions"], {"L/W": 1, "W/clock": 1, "clock/L": 1})
        premature = dict(expiry, elapsed_ms=240000)
        self.assertEqual(paired([win], [premature])["transitions"], {"W/timeout": 1})
        self.assertEqual(paired([win], [dict(premature, battle_clock_ms=240000)])["transitions"], {"W/clock": 1})
        unsolved = dict(status="uncomputed", reason="time_budget", elapsed_ms=270000)
        self.assertEqual(paired([win], [unsolved])["transitions"], {"W/time_budget": 1})
        with self.assertRaises(ValueError):
            paired([win], [])


@unittest.skipUnless(HAS_DATA, "requires Node and the approved local game-data snapshot")
class AdditionalSearchReplayTest(unittest.TestCase):
    def test_additional_search_preserves_fixed_conditions_and_recommendations(self):
        report = run_replay("additional_search")["additional_search"]
        off, on = report["off"], report["on"]
        self.assertEqual((len(off["plans"]), len(on["plans"])), (6, 6))
        if LEGACY:
            expected = ((off, 24, 21, 7, 7, 1, 0, "no_dominance"),
                        (on, 20, 18, 5, 6, 0, 4, "more_matched_wins"))
            for stage, fixed, common, base, other, regressed, recommended, decision in expected:
                probe = stage["plans"][4]
                paired_result = probe["paired"]
                self.assertEqual([len(p["fixed"]) for p in stage["plans"]], [fixed] * 6)
                self.assertEqual((paired_result["common"], paired_result["before"]["wins"],
                                  paired_result["after"]["wins"], paired_result["regressed"]),
                                 (common, base, other, regressed))
                self.assertEqual(stage["recommended"], recommended)
                self.assertEqual(probe["decision"], decision)
        else:
            self.assertGreater(on["requested"], off["requested"])
            self.assertEqual(off["recommended"], on["recommended"])
            self.assertEqual(off["ranking"], on["ranking"])
            self.assertEqual(off["plans"], on["plans"])


@unittest.skipUnless(HAS_DATA, "requires Node and the approved local game-data snapshot")
class PartyReviewReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run_replay("move_order", "candidate_search", "steel")

    def test_120_orders_compare_move_order_and_all_opposing_responses(self):
        report = self.report["move_order"]
        for result in [*report["moves"].values(), *report["responses"].values()]:
            self.assertEqual(sum(result["transitions"].values()), 120)
        dunsparce = report["moves"]["dunsparce"]
        if LEGACY:
            self.assertEqual((dunsparce["common"], dunsparce["wins_to_losses"],
                              dunsparce["losses_to_wins"]), (97, 20, 4))
            self.assertEqual(report["responses"]["catch"]["wins_to_losses"], 30)
        else:
            for result in report["moves"].values():
                self.assertTrue(all(a == b for a, b in (key.split("/") for key in result["transitions"])))
        self.assertEqual(set(report["responses"]), {"hold", "save_shield", "farm", "stay", "catch"})

    def test_exhaustive_search_replays_fixed_and_unused_orders_and_sableye_iv(self):
        report = self.report["candidate_search"]
        self.assertEqual((report["legal_teams"], report["evaluated_static"], report["shortlisted"]),
                         (28, 28, 6))
        self.assertEqual(report["all_orders"]["requested"], 120)
        self.assertEqual(report["other_orders"]["requested"], 114 if LEGACY else 72)
        iv = report["sableye_iv"]
        self.assertEqual((iv["before_cp"], iv["after_cp"]), (1499, 1492))
        self.assertEqual((iv["before_level"], iv["after_level"]), (49.5, 48.5))
        self.assertEqual(iv["outcomes"]["requested"], 120)
        if LEGACY:
            self.assertFalse(report["target_shortlisted"])
            self.assertEqual(report["exhaustive_recommendation"][4], "sableye")
            fixed = report["target_fixed"]
            self.assertEqual((fixed["common"], fixed["before_wins"], fixed["after_wins"],
                              fixed["wins_to_losses"]), (21, 10, 13, 0))
            orders = report["all_orders"]
            self.assertEqual((orders["before_wins"], orders["after_wins"], orders["wins_to_losses"]),
                             (49, 60, 10))
            self.assertEqual((iv["outcomes"]["before_wins"], iv["outcomes"]["after_wins"],
                              iv["outcomes"]["wins_to_losses"]), (60, 63, 0))

    def test_steel_assignments_and_branches_have_common_start_and_separate_clock_results(self):
        report = self.report["steel"]
        self.assertEqual(report["source"], "synthetic")
        self.assertEqual(sum(report["baseline"].values()), 36)
        self.assertEqual(sum(report["alternative"].values()), 36)
        self.assertEqual(report["separate_steel_assignments"],
                         {"baseline": [0, 2, 2], "alternative": [1, 2, 2]})
        self.assertEqual(set(report["clock_end_ms"]) - {240000 if LEGACY else 270000}, set())
        self.assertEqual(report["changed_tinkaton_iv"]["requested"], 36)
        for contrast in ("own_shield_vs_standard", "own_shield_vs_hold"):
            pair = report[contrast]
            self.assertEqual(pair["requested"], 36)
            self.assertEqual(sum(pair["transitions"].values()), 36)
            if not LEGACY:
                self.assertEqual(pair["common"], 36)
        if not LEGACY:
            self.assertEqual(report["own_shield_vs_standard"]["before_wins"], report["alternative"]["W"])
            self.assertEqual(report["own_shield_vs_hold"]["before_wins"], report["saved_first_shield"]["after_wins"])
        self.assertEqual(len(report["branches"]), 12)
        for group in report["branches"]:
            immediate, first_charge, second_charge, stay = group["branches"]
            self.assertEqual([branch["plan"] for branch in group["branches"]],
                             ["immediate", "charge_0", "charge_1", "stay"])
            self.assertTrue(all(branch["start"] == immediate["start"] for branch in group["branches"]))
            self.assertEqual(immediate["entry"]["species"], "dewgong")
            self.assertTrue(stay["left"] is None or stay["left"]["sableye_hp"] == 0)
            self.assertTrue(first_charge["charged"])
            self.assertTrue(second_charge["charged"])


if __name__ == "__main__":
    unittest.main()
