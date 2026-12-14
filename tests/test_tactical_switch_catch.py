"""Public evidence used for a switch-catch verdict."""
from copy import deepcopy
import unittest

from pvpoke_tactical_switch_catch import SwitchCatchReplay


def _view(turn, phase, slot, clock, hp, events):
    return {"turn": turn, "phase": phase, "elapsed_ms": turn * 500,
            "own": {"active_slot": slot, "switch_timer_ms": clock, "shields": 2,
                    "team": [{"combatant_id": i, "species": sid, "hp": value}
                             for i, (sid, value) in enumerate(zip(("lead", "reserve"), hp, strict=True))]},
            "opponent": {"active_species": "opponent"}, "recent_events": events}


class CatchEvidenceTests(unittest.TestCase):
    def setUp(self):
        history = [{"seq": 5, "kind": "fast"}]
        moving = {"seq": 6, "turn": 11, "kind": "switch", "actor": "self", "species": "reserve",
                  "previous_species": "lead", "forced": False}
        announcement = {"seq": 7, "turn": 11, "kind": "charge_announced",
                        "actor": "opponent", "species": "opponent"}
        attack = {"seq": 8, "turn": 11, "kind": "charged", "actor": "opponent", "species": "opponent",
                  "move_id": "MOVE", "shielded": False}
        self.initial = _view(11, "turn", 0, 0, (100, 100), history)
        self.prompt = _view(11, "shield", 1, 45000, (100, 100), [*history, moving, announcement])
        self.hit = _view(12, "turn", 1, 35500, (100, 50), [*history, moving, announcement, attack])

    def test_only_live_public_damage_after_voluntary_switch_succeeds(self):
        self.assertIsNone(SwitchCatchReplay.observe(self.initial, self.initial, self.prompt))
        self.assertEqual(SwitchCatchReplay.observe(self.initial, self.prompt, self.hit),
                         {"status": "caught", "turn": 11, "receiver": "reserve", "move_id": "MOVE", "hp_lost": 50})

    def test_unknown_or_wrong_turn_and_target_never_score(self):
        for difference in ("missing", "wrong_turn", "wrong_target", "missing_damage", "other_damage", "forced"):
            with self.subTest(difference=difference):
                prompt, hit = deepcopy(self.prompt), deepcopy(self.hit)
                if difference == "missing":
                    prompt["recent_events"].pop(1)
                elif difference == "wrong_turn":
                    hit["recent_events"][-1]["turn"] = 12
                elif difference == "wrong_target":
                    prompt["recent_events"][1]["species"] = "lead"
                elif difference == "missing_damage":
                    hit["own"]["team"][1]["hp"] = 100
                elif difference == "other_damage":
                    hit["own"]["team"][0]["hp"] = 99
                else:
                    prompt["recent_events"][1]["forced"] = True
                self.assertEqual(SwitchCatchReplay.observe(self.initial, prompt, hit), {"status": "unverified"})

    def test_end_without_a_public_hit_is_unverified(self):
        self.assertEqual(SwitchCatchReplay.observe(self.initial, self.prompt, None), {"status": "unverified"})
