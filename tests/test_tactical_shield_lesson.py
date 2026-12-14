"""Shield comparison with missing, stale, or contradictory public evidence."""
from copy import deepcopy
import unittest

from pvpoke_tactical_fixed_lessons import shield_result


class ShieldEvidenceTests(unittest.TestCase):
    def test_only_current_public_hit_can_explain_the_resource_change(self):
        notice = {"seq": 7, "turn": 11, "actor": "opponent", "species": "enemy", "kind": "charge_announced"}
        hit = {**notice, "seq": 8, "kind": "charged", "move_id": "MOVE", "shielded": False}
        opening = {"turn": 11, "phase": "shield", "opponent": {"active_species": "enemy"},
                   "own": {"active_slot": 0, "shields": 2,
                           "team": [{"combatant_id": "lead", "hp": 100}, {"combatant_id": "bench", "hp": 55}]},
                   "recent_events": [notice]}
        after = deepcopy(opening)
        after["turn"] = 12
        after["phase"] = "turn"
        after["own"]["team"][0]["hp"] = 40
        after["recent_events"].append(hit)
        self.assertEqual(shield_result(opening, after),
                         {"choice": "saved", "move_id": "MOVE", "hp_lost": 60, "shields_used": 0})
        for change in ("gap", "old_turn", "lost_shield", "wrong_recipient"):
            with self.subTest(change=change):
                modified = deepcopy(after)
                if change == "gap":
                    modified["recent_events"][-1]["seq"] = 9
                elif change == "old_turn":
                    modified["recent_events"][-1]["turn"] = 10
                elif change == "lost_shield":
                    modified["own"]["shields"] = 1
                else:
                    modified["own"]["team"][1]["hp"] = 40
                with self.assertRaises(ValueError):
                    shield_result(opening, modified)
