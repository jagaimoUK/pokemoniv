"""A zero switch clock requires public evidence of a continuing move."""
from copy import deepcopy
import unittest

from pvpoke_tactical_switch_window import SwitchWindowReplay


class SwitchWindowEvidenceTests(unittest.TestCase):
    def test_zero_clock_does_not_prove_a_fast_move_without_its_public_timing(self):
        opening = {"turn": 40, "own": {"active_slot": 2}}
        previous = {"turn": 41, "elapsed_ms": 48500, "legal_actions": ["wait"],
                    "own": {"active_slot": 2, "switch_timer_ms": 500},
                    "fast_timing": [{"actor": "self", "started_turn": 40, "left": 2}]}
        current = {"turn": 42, "elapsed_ms": 49000, "phase": "turn", "legal_actions": ["wait"],
                   "own": {"active_slot": 2, "switch_timer_ms": 0},
                   "fast_timing": [{"actor": "self", "started_turn": 40, "left": 1}]}
        self.assertEqual(SwitchWindowReplay.observe(opening, previous, current), {"status": "fast_delay"})
        for change in ("missing", "wrong_actor", "wrong_turn"):
            with self.subTest(change=change):
                modified = deepcopy(current)
                if change == "missing":
                    modified["fast_timing"] = []
                elif change == "wrong_actor":
                    modified["fast_timing"][0]["actor"] = "opponent"
                else:
                    modified["fast_timing"][0]["started_turn"] = 39
                self.assertEqual(SwitchWindowReplay.observe(opening, previous, modified), {"status": "unverified"})
