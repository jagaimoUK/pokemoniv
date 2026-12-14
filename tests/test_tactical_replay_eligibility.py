"""Legacy record compatibility and exact native decision replay on synthetic data."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pvpoke_tactical_replay_eligibility as replay
from pvpoke_rl_team_env import ThreeVThreeEnvironment
from test_rl_team_env import GAME_DATA, action_for, rosters

REVISION = "a" * 40
RECORD = {"battle_id": "demo", "source": "simulation", "outcome": "win"}


class EligibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        own, _, cpu, _, _ = rosters()
        handoff = {"schema": "rl-private-3v3-handoff-v1", "ruleset_id": "cp1500-lv50-v1",
                   "own_team": own[:3], "opponent_team": cpu[3:]}
        with ThreeVThreeEnvironment(GAME_DATA, web_ui=True) as env:
            view, _ = env.reset(handoff, seed=73)
            actions = []
            cls.opening = cls.checkpoint(env, view, actions)
            for _ in range(17):
                actions.append(action_for(view))
                view, _, end, stop, _ = env.step(actions[-1])
                assert not end and not stop
            cls.mid_battle = cls.checkpoint(env, view, actions)
            assert len(cls.mid_battle["history"]["decisions"]) > len(actions)
            while view is not None:
                actions.append(action_for(view))
                view, _, end, stop, info = env.step(actions[-1])
            cls.terminal = cls.checkpoint(env, {"elapsed_ms": info["elapsed_ms"]}, actions)

    @staticmethod
    def checkpoint(env, view, actions):
        return {"schema": replay.CHECKPOINT_SCHEMA, "battle_id": "demo", "engine_revision": REVISION,
                "elapsed_ms": view["elapsed_ms"], "player_actions": actions.copy(), "history": env.private_replay()}

    def assess(self, checkpoint, **kwargs):
        return replay.assess_past_replay(RECORD, trusted_checkpoint=checkpoint,
                                         **{"gamemaster": GAME_DATA, "engine_revision": REVISION, **kwargs})

    def test_csv_shapes_reveal_missing_details_and_never_launch_worker(self):
        with patch.object(replay, "ThreeVThreeEnvironment") as worker:
            for source in ("manual", "video", "public", "simulation"):
                legacy = {"battle_id": "demo", "source": source, "played_at": "2026-12-07",
                          "own_roster": [{"species_id": "marill", "cp": 1448, "fast_move": "BUBBLE"}],
                          "notes": '{"turn":19,"hp":48,"energy":30}', "outcome": "win"}
                result = replay.assess_past_replay(legacy).summary()
                self.assertEqual(result, {"schema": replay.RESULT_SCHEMA, "status": "missing_data",
                                          "missing": ["turn", "actions", "hp", "energy", "clock",
                                                      "engine_provenance", "events"]})
                with_checkpoint = replay.assess_past_replay(legacy, trusted_checkpoint=self.mid_battle)
                self.assertEqual(with_checkpoint.status, "verification_unavailable" if source == "simulation"
                                 else "not_native_source")
            worker.assert_not_called()

    def test_missing_is_distinct_for_turn_actions_hp_energy_and_clock(self):
        removals = [
            ("turn", ("history", "state", "turn")),
            ("actions", ("history", "decisions", 0, "actions")),
            ("actions", ("player_actions",)),
            ("hp", ("history", "state", "sides", 1, "team", 0, "hp")),
            ("energy", ("history", "state", "sides", 1, "team", 2, "energy_points")),
            ("clock", ("elapsed_ms",)),
            ("clock", ("history", "state", "sides", 1, "switch_timer_ms")),
            ("engine_provenance", ("history", "game_data_sha256")),
            ("events", ("history", "events")),
        ]
        with patch.object(replay, "ThreeVThreeEnvironment") as worker:
            for missing, path in removals:
                with self.subTest(missing=missing, path=path):
                    closeup = deepcopy(self.mid_battle)
                    item = closeup
                    for key in path[:-1]:
                        item = item[key]
                    item[path[-1]] = None
                    self.assertEqual(self.assess(closeup), replay.ReplayEligibility("missing_data", (missing,)))
            worker.assert_not_called()

    def test_exact_end_to_end_replay_never_outputs_private_payload(self):
        self.assertEqual(self.opening["elapsed_ms"], 0)
        self.assertEqual(self.opening["history"]["decisions"], [])
        for checkpoint in (self.opening, self.mid_battle):
            with self.subTest(clock=checkpoint["elapsed_ms"]):
                result = self.assess(checkpoint).summary()
                self.assertEqual(result, {"schema": replay.RESULT_SCHEMA, "status": "verified_native_exact",
                                          "missing": []})
        self.assertEqual(self.assess(self.terminal).status, "terminal_checkpoint")

    def test_drift_of_either_side_action_clock_or_resources_never_passes(self):
        checks = [
            (("player_actions", 0), "charge_1"),
            (("history", "decisions", 0, "actions", 1), "wait"),
            (("history", "state", "sides", 1, "team", 0, "energy_points"), 99),
            (("history", "state", "sides", 1, "team", 0, "hp"), 1),
            (("elapsed_ms",), self.mid_battle["elapsed_ms"] + 1),
            (("history", "state", "sides", 1, "switch_timer_ms"), 499),
        ]
        for path, replacement in checks:
            with self.subTest(path=path):
                checkpoint = deepcopy(self.mid_battle)
                item = checkpoint
                for key in path[:-1]:
                    item = item[key]
                self.assertNotEqual(item[path[-1]], replacement)
                item[path[-1]] = replacement
                self.assertEqual(self.assess(checkpoint).status, "replay_mismatch")

    def test_gapped_events_cannot_start_reconstruction(self):
        broken = deepcopy(self.mid_battle)
        del broken["history"]["events"][1]
        with patch.object(replay, "ThreeVThreeEnvironment") as worker:
            self.assertEqual(self.assess(broken).status, "invalid_checkpoint")
            worker.assert_not_called()

    def test_invalid_oversize_or_unmatched_checkpoint_and_unavailable_engine_are_distinct(self):
        wrong_id = {**self.mid_battle, "battle_id": "other-match"}
        bool_clock = {**self.opening, "elapsed_ms": False}
        oversize = deepcopy(self.mid_battle)
        oversize["history"]["decisions"] *= 901
        self.assertEqual(self.assess(wrong_id).status, "invalid_checkpoint")
        self.assertEqual(self.assess(bool_clock).status, "invalid_checkpoint")
        self.assertEqual(self.assess(oversize).status, "invalid_checkpoint")
        self.assertEqual(self.assess(self.opening, engine_revision="b" * 40).status, "version_mismatch")
        self.assertEqual(self.assess(self.opening, gamemaster="/no/test-GM.json").status,
                         "verification_unavailable")
        with TemporaryDirectory() as temp:
            variant = Path(temp) / "gamemaster.json"
            variant.write_bytes(GAME_DATA.read_bytes() + b"\n")
            self.assertEqual(self.assess(self.opening, gamemaster=variant).status, "version_mismatch")


if __name__ == "__main__":
    unittest.main()
