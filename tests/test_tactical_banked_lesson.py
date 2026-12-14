"""Public observations alone must prove the bank-and-return exercise."""
from copy import deepcopy
import unittest

from pvpoke_tactical_fixed_lessons import BankedReplay, BANKED_ID


def board(active=0, energy=36, clock=0, legal=None, events=(), tick=9):
    return {"phase": "turn", "turn": tick, "elapsed_ms": tick * 500,
            "legal_actions": list(legal or ["wait"]),
            "recent_events": [dict(x) for x in events],
            "own": {"active_slot": active, "switch_timer_ms": clock, "team": [
                {"combatant_id": "lead", "species": "lead", "hp": 100, "energy_points": energy,
                 "charged_moves": [{"move_id": "MOVE", "energy_cost": 35}]},
                {"combatant_id": "reserve", "species": "reserve", "hp": 80, "energy_points": 0},
            ]}}


def event(seq, kind, species, **data):
    return {"seq": seq, "kind": kind, "actor": "self", "species": species, **data}


class BankedEvidence(unittest.TestCase):
    def states(self):
        opening = board(legal=["charge_0", "switch_1"])
        out = event(1, "switch", "reserve", previous_species="lead", forced=False)
        back = event(2, "switch", "lead", previous_species="reserve", forced=False)
        hit = event(3, "charged", "lead", move_id="MOVE")
        bench = board(active=1, clock=45000, events=[out], tick=10)
        ready = board(active=1, clock=500, legal=["switch_0"], events=[out], tick=11)
        returned = board(clock=45000, legal=["charge_0"], events=[out, back], tick=12)
        spent = board(energy=1, events=[out, back, hit], tick=13)
        return opening, bench, ready, returned, spent

    def test_positive_preserves_identity_energy_and_public_cost(self):
        o, b, r, q, s = self.states()
        replay = BankedReplay(b"fixture", BANKED_ID)
        for prev, current in [(o, b), (b, r), (r, q)]:
            self.assertIsNone(replay.observe(o, prev, current))
        self.assertEqual(replay.observe(o, q, s), {
            "status": "banked_charge_verified", "move_id": "MOVE",
            "energy_before": 36, "energy_cost": 35, "energy_after": 1,
        })

    def test_missing_force_clock_identity_or_resource_do_not_grade(self):
        for defect in ("forced", "timeout", "hole", "wrong_id", "early", "energy", "interruption"):
            with self.subTest(defect=defect):
                o, b, r, q, s = self.states()
                replay = BankedReplay(b"fixture", BANKED_ID)
                self.assertIsNone(replay.observe(o, o, b))
                self.assertIsNone(replay.observe(o, b, r))
                if defect == "forced":
                    q["recent_events"][-1]["forced"] = True
                elif defect == "timeout":
                    q["elapsed_ms"] = o["elapsed_ms"] + 120001
                elif defect == "hole":
                    q["recent_events"][-1]["seq"] = 3
                elif defect == "wrong_id":
                    q["own"]["team"][0]["combatant_id"] = "another"
                elif defect == "early":
                    r["own"]["switch_timer_ms"] = 1000
                elif defect == "energy":
                    q["own"]["team"][0]["energy_points"] = 37
                elif defect == "interruption":
                    q = None
                self.assertEqual(replay.observe(o, r, q), {"status": "banked_charge_unverified"})

    def test_direct_charge_not_labeled_banked_and_missing_hit_rejected(self):
        o, *_ = self.states()
        replay = BankedReplay(b"fixture", BANKED_ID)
        spent = board(energy=1, events=[event(1, "charged", "lead", move_id="MOVE")], tick=10)
        self.assertEqual(replay.observe(o, o, spent)["status"], "banked_charge_spent")
        missing = deepcopy(spent)
        missing["recent_events"] = []
        self.assertEqual(replay.observe(o, o, missing)["status"], "banked_charge_unverified")
