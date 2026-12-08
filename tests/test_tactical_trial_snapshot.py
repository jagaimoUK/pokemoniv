"""Test the candidate verifier, including native replay and data isolation."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pvpoke_tactical_trial_snapshot as candidate

from test_battle_service import FIXTURES

VENDOR_POKEMON_JS = Path(candidate.__file__).with_name("vendor") / "pvpoke/src/js/pokemon/Pokemon.js"


class TacticalTrialSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        master = json.loads((FIXTURES / "strategy_gamemaster.json").read_bytes())
        original = next(row for row in master["pokemon"] if row["speciesId"] == "fearow")
        # Prohibited variants lead the ranking, ahead of otherwise valid entries.
        for species, override in (
                ("fearow_unreleased", {}), ("cramorant", {"formChange": {"test": True}}),
                ("minior", {}), ("fearow_duplicate", {})):
            master["pokemon"].append({**deepcopy(original), **override, "speciesId": species})
        master["greatLeagueIneligible"] = ["fearow_unreleased"]
        rows = [(sid, ["PECK", "DRILL_PECK", "DRILL_RUN"]) for sid in
                ("fearow_unreleased", "cramorant", "minior", "fearow", "fearow_duplicate")]
        rows += [("skarmory", ["STEEL_WING", "SKY_ATTACK", "BRAVE_BIRD"]),
                 ("wigglytuff", ["CHARM", "ICY_WIND", "SWIFT"])]
        ranking = [{"speciesId": sid, "moveset": moves} for sid, moves in rows]
        self.raw = {"gamemaster.json": json.dumps(master).encode(),
                    "rankings-1500.json": json.dumps(ranking).encode(),
                    "Pokemon.js": VENDOR_POKEMON_JS.read_bytes()}
        for name, data in self.raw.items():
            (self.directory / name).write_bytes(data)
        self.enterContext(patch.object(candidate, "PINS",
                                       {name: sha256(data).hexdigest() for name, data in self.raw.items()}))

    def test_each_missing_tampered_or_oversize_file_fails_before_engine(self):
        with patch.object(candidate, "QuickPracticeEnvironment") as worker:
            for name, data in self.raw.items():
                with self.subTest(name=name):
                    path = self.directory / name
                    path.unlink()
                    with self.assertRaisesRegex(candidate.TrialSnapshotError, "Missing verified"):
                        candidate.run_trial(self.directory, goal="shield", seed=73)
                    path.write_bytes(data + b" ")
                    with self.assertRaisesRegex(candidate.TrialSnapshotError, "checksum mismatch"):
                        candidate.run_trial(self.directory, goal="shield", seed=73)
                    path.write_bytes(data)
            with patch.object(candidate, "MAX_FILE_BYTES", 1):
                with self.assertRaisesRegex(candidate.TrialSnapshotError, "checksum mismatch"):
                    candidate.run_trial(self.directory, goal="shield", seed=73)
            worker.assert_not_called()

    def test_ranked_roster_excludes_out_of_league_and_unsupported_and_duplicate(self):
        completed = []
        real = candidate.QuickPracticeEnvironment
        def inspect(path, own, cpu, **kwargs):
            completed.append([row["species"] for row in cpu])
            return real(path, own, cpu, **kwargs)
        with patch.object(candidate, "QuickPracticeEnvironment", side_effect=inspect):
            result = candidate.run_trial(self.directory, goal="shield", seed=73)
        self.assertEqual(completed, [["fearow", "skarmory", "wigglytuff"]])
        self.assertEqual(result["phase"], "shield")
        self.assertEqual(result["opponent_active"], "fearow")
        self.assertIn("shield_yes", result["legal_actions"])
        self.assertNotIn("opponent_roster", result)
        self.assertFalse(result["observed_usage"])

    def test_banked_trial_and_replay_are_independent_of_changes_to_input_directory(self):
        master = self.directory / "gamemaster.json"
        with candidate._snapshot_environment(self.directory, lead=0) as worker:
            staged_source = worker._gamemaster
            first, view = candidate.generate_banked_charge_frontier(worker, 73)
            master.write_bytes(b"{}")
            self.assertEqual(staged_source.read_bytes(), self.raw["gamemaster.json"])
            self.assertEqual(first.restore(worker), view)
            self.assertIn("charge_0", view["legal_actions"])
            self.assertTrue(any(action.startswith("switch_") for action in view["legal_actions"]))
        self.assertFalse(staged_source.exists())
        self.assertEqual(master.read_bytes(), b"{}")
        with self.assertRaisesRegex(candidate.TrialSnapshotError, "checksum mismatch"):
            candidate.run_trial(self.directory, goal="banked_charge", seed=73)


if __name__ == "__main__":
    unittest.main()
