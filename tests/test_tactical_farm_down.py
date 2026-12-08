"""Bounded offline trial rejects misleading branches before any drill is offered."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pvpoke_tactical_farm_down as farm


def frame(turn, target="enemy_a", *, hp=100, energy=60,
          actions=("fast", "charge_0", "wait"), phase="turn", events=()):
    return {"turn":turn, "elapsed_ms":turn * 500, "phase":phase, "legal_actions":list(actions),
            "own":{"active_slot":0, "team":[{"hp":hp, "energy_points":energy}], "shields":2},
            "opponent":{"active_species":target, "revealed":[{"species":target,"fainted":False,
                                                             "hp_bucket_5pct":8}]},
            "recent_events":list(events)}


def event(kind, actor="opponent", *, seq=1, turn=3, **kwargs):
    return {"kind":kind, "actor":actor, "seq":seq, "turn":turn, **kwargs}


class MockTrial:
    def __init__(self, initial, responses):
        self.initial = initial
        self.responses = tuple(responses)
        self.private_reads = 0
        self.reset()

    def reset(self, *, seed=0):
        self.next = iter(self.responses)
        return self.initial, {}

    def step(self, action):
        return next(self.next), 0, False, False, {}

    def private_replay(self):
        self.private_reads += 1
        raise AssertionError("Public discovery must not read internal clocks")


class FarmDownTests(unittest.TestCase):
    def test_discovery_requires_observed_voluntary_switch_and_is_bounded(self):
        forced = event("switch", species="enemy_b", forced=True)
        voluntary = event("switch", seq=2, turn=4, species="enemy_c", forced=False)
        views = [frame(3, "enemy_b", events=[forced]), frame(4,"enemy_c",events=[forced,voluntary]),
                 frame(5,"enemy_c",events=[forced,voluntary])]
        env = MockTrial(frame(2), views)
        with (patch.object(farm, "MAX_FRONTIERS", 1), patch.object(farm, "_public_signature", return_value="sig")):
            candidates = farm.discover_public_frontiers(env, 7)
        self.assertEqual(candidates, (farm.PublicFrontier(("fast","fast"), "sig", "enemy_c", 4),))
        self.assertEqual(env.private_reads, 0)

    def test_public_switch_still_cannot_bypass_actual_clock_or_signature(self):
        frontier = farm.PublicFrontier((), "initial", "enemy_a", 1)
        first = frame(2)
        for event_info, signature, real_clock in ((None, "initial", True),
                (("enemy_a",1,500), "wrong", True), (("enemy_a",1,500), "initial", False)):
            with self.subTest(event_info=event_info, signature=signature, real_clock=real_clock), (
                    patch.object(farm, "_replay_switch", return_value=(first,event_info))):
                with (patch.object(farm, "_public_signature", return_value=signature),
                      patch.object(farm, "_clock_closed", return_value=real_clock),
                      patch.object(farm, "_branch") as branch):
                    with self.assertRaisesRegex(farm.FarmTrialUnavailable, "real voluntary switch"):
                        farm.prove_frontier(object(), 7, frontier)
                    branch.assert_not_called()

    def test_farm_rejects_enemy_charge_switch_and_unattributed_ko(self):
        for reason, update in [
            ("counter-charge", event("charge_announced")),
            ("switched", event("switch", species="enemy_b", forced=False)),
            ("does not match", event("faint", species="enemy_a")),
        ]:
            initial = frame(2)
            env = MockTrial(initial, [frame(3,events=[update])])
            with self.subTest(reason=reason), self.assertRaisesRegex(farm.FarmTrialUnavailable, reason):
                farm._branch(env, initial, "enemy_a")

    def test_comparison_rejects_changed_next_opponent_no_extra_charge_or_no_hp_cost(self):
        frontier = farm.PublicFrontier((), "initial", "enemy_a", 1)
        initial, farm_after = frame(2), frame(5,"enemy_next",hp=90,energy=80)
        for early in (frame(3,"different",actions=("wait",),hp=100,energy=20),
                      frame(3,"enemy_next",actions=("charge_0",),hp=100,energy=20),
                      frame(3,"enemy_next",actions=("wait",),hp=90,energy=20)):
            with self.subTest(early=early), (
                 patch.object(farm, "_replay_switch", return_value=(initial,("enemy_a",1,500)))):
                with (patch.object(farm, "_public_signature", return_value="initial"),
                      patch.object(farm, "_clock_closed", return_value=True),
                      patch.object(farm, "_replay", return_value=initial),
                      patch.object(farm, "_branch", side_effect=[(farm_after,4),(early,3)]),
                      patch.object(farm, "_prove_charge_execution") as execute):
                    with self.assertRaisesRegex(farm.FarmTrialUnavailable, "meaningful HP-for-charge"):
                        farm.prove_frontier(object(), 7, frontier)
                    execute.assert_not_called()

    def test_charge_must_actually_execute_and_only_its_public_move_is_returned(self):
        start = frame(2)
        direct = event("charged","self",move_id="ICY_WIND",shielded=False)
        env = MockTrial(start,[frame(3,events=[direct])])
        self.assertEqual(farm._prove_charge_execution(env,start,"charge_0"), "ICY_WIND")
        silent = MockTrial(start,[frame(i,actions=("wait",)) for i in range(3,7)])
        with self.assertRaisesRegex(farm.FarmTrialUnavailable, "did not actually execute"):
            farm._prove_charge_execution(silent,start,"charge_0")

    def test_missing_snapshot_fails_before_running_the_simulator(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(farm, "QuickPracticeEnvironment") as engine:
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as result:
                farm.main(["--snapshot-dir",str(Path(folder)), "--matchup", "wigglytuff-pangoro"])
            self.assertEqual(result.exception.code, 2)
            self.assertIn("Missing verified trial file", stderr.getvalue())
            self.assertNotIn(folder,stderr.getvalue())
            engine.assert_not_called()


if __name__ == "__main__":
    unittest.main()
