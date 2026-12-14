"""Reject misleading evidence when verifying the fixed banked-charge exercise."""
import unittest
from unittest.mock import Mock

import pvpoke_tactical_banked_charge as banked


class BankedChargeVerificationTests(unittest.TestCase):
    def test_forced_replacement_does_not_count_as_voluntary_return(self):
        env = Mock()
        env.step.return_value = ({"phase": "replace"}, None, False, False, {})
        with self.assertRaisesRegex(ValueError, "voluntary switching"):
            banked._advance(env, {"legal_actions": ["wait"]}, "wait")

    def test_energy_spent_without_a_new_charged_event_is_unverified(self):
        env = Mock()
        old_charge = {"seq": 8, "actor": "self", "kind": "charged", "move_id": "AQUA_TAIL"}
        before = {"legal_actions": ["charge_0"], "recent_events": [old_charge],
                  "own": {"team": [{"energy_points": 36,
                                    "charged_moves": [{"energy_cost": 35, "move_id": "AQUA_TAIL"}]}]}}
        after = {"phase": "turn", "recent_events": [old_charge],
                 "own": {"team": [{"energy_points": 1}]}}
        env.step.return_value = (after, None, False, False, {})
        with self.assertRaisesRegex(ValueError, "did not execute"):
            banked._cast(env, before)

    def test_energy_change_while_benched_invalidates_the_witness(self):
        env = Mock()
        initial = {"legal_actions": ["switch_1"], "own": {"team": [{"energy_points": 36}]}}
        switched = {"phase": "turn", "own": {"active_slot": 1, "switch_timer_ms": 45000,
                                             "team": [{"energy_points": 35}]}}
        env.step.return_value = (switched, None, False, False, {})
        with self.assertRaisesRegex(ValueError, "did not retain energy"):
            banked._bank_and_cast(env, initial)
