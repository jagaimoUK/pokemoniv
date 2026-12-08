"""Test the candidate verifier, including native replay and data isolation."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from time import monotonic
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pvpoke_tactical_trial_snapshot as candidate

from test_battle_service import FIXTURES
from test_rl_team_env import action_for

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

    def test_native_cp_multiplier_drift_fails_before_engine(self):
        path = self.directory / "other-Pokemon.js"
        cpms = candidate._cp_multipliers(self.raw["Pokemon.js"].decode())
        cpms[0] *= 2
        path.write_text("var cpms = " + json.dumps(cpms), encoding="utf-8")
        with (patch.object(candidate, "NATIVE_POKEMON_SOURCE", path),
              patch.object(candidate, "QuickPracticeEnvironment") as worker):
            with self.assertRaisesRegex(candidate.TrialSnapshotError, "differs from the native worker"):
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


    def _session_battle(self):
        battle = candidate.battle
        svc = battle.BattleSessions()
        self.addCleanup(lambda: [svc.operate("user", "close", {"battle_id": battle_id})
                                 for battle_id in list(svc._sessions)])
        self.enterContext(patch.dict(os.environ, {candidate.SERVER_SNAPSHOT_DIRECTORY: str(self.directory),
                                                 "PVP_TACTICAL_TRIAL_ENABLED": "1"}))
        self.enterContext(patch.object(battle.secrets, "randbits", return_value=73))
        own = [candidate._member(sid, moves) for sid, *moves in candidate.TRIAL_ROSTER]
        return svc, own

    def _finish(self, svc, state):
        battle_id = state["battle_id"]
        for _ in range(520):
            state = svc.operate("user", "step", {
                "battle_id": battle_id, "revision": state["revision"],
                "action": action_for(state["observation"]),
            })
            if state["status"] in ("terminated", "truncated"):
                return state
        self.fail("Stopped before a matched endpoint result")

    def test_session_rematch_and_fork_keep_their_pin_after_source_is_replaced(self):
        svc, own = self._session_battle()
        initial = candidate.start_candidate_session(svc, "user", own_members=own, goal="shield")
        original_id = initial["battle_id"]
        original = svc._sessions[original_id]
        staged = original.environment._gamemaster
        self.assertEqual(staged.read_bytes(), self.raw["gamemaster.json"])
        self.assertEqual(staged.stat().st_mode & 0o777, 0o400)
        self.assertEqual(initial["tactical_meta"]["dataset"], "pinned_candidate")
        # New starts must refuse mismatched inputs, but already-started trials
        # still replay exact byte-for-byte verified data.
        (self.directory / "gamemaster.json").write_bytes(b"{}")
        with self.assertRaisesRegex(candidate.battle.BattleRequestError, "12/3試験"):
            candidate.start_candidate_session(svc, "user", own_members=own, goal="shield")
        finished = self._finish(svc, initial)
        self.assertEqual(finished["status"], "terminated")
        request = {"battle_id": original_id, "revision": finished["revision"]}
        scenario = svc.operate("user", "scenario-review", {**request, "include_hypothetical": True})
        self.assertTrue(scenario["tactical_opening"])
        self.assertEqual({row["id"] for row in scenario["patterns"]}, {"current_cpu", "shield_conserving"})
        rematch = svc.operate("user", "rematch", request)
        self.assertEqual(rematch["observation"], initial["observation"])
        finished = self._finish(svc, rematch)
        request["revision"] = finished["revision"]
        with self.assertRaises(candidate.battle.BattleRequestError) as denied:
            svc.operate("other", "tactical-fork", {**request, "decision": 0})
        self.assertEqual(denied.exception.status, 404)
        fork = svc.operate("user", "tactical-fork", {**request, "decision": 0})
        branch_id = fork["battle_id"]
        branch = svc._sessions[branch_id]
        branch_source = branch.environment._gamemaster
        self.assertNotEqual(branch_source, staged)
        self.assertEqual(branch_source.read_bytes(), staged.read_bytes())
        self.assertEqual(fork["observation"], initial["observation"])
        self.assertEqual(fork["tactical_meta"], initial["tactical_meta"])
        svc.operate("user", "close", {"battle_id": original_id})
        self.assertFalse(staged.exists())
        self.assertTrue(branch_source.exists())
        branch_finished = self._finish(svc, fork)
        fork_replay = svc.operate("user", "rematch", {"battle_id": branch_id,
                                                      "revision": branch_finished["revision"]})
        self.assertEqual(fork_replay["observation"], fork["observation"])
        svc.operate("user", "close", {"battle_id": branch_id})
        self.assertFalse(branch_source.exists())

    def test_session_requires_both_flags_and_cleans_files_on_expiry_and_failed_start(self):
        svc, own = self._session_battle()
        for key, value in (("PVP_TACTICAL_TRIAL_ENABLED", "0"), (candidate.SERVER_SNAPSHOT_DIRECTORY, "")):
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                with self.assertRaises(candidate.battle.BattleRequestError) as denied:
                    candidate.start_candidate_session(svc, "user", own_members=own, goal="shield")
                self.assertEqual(denied.exception.status, 404)
                self.assertFalse(svc._sessions)
        opened = candidate.start_candidate_session(svc, "user", own_members=own, goal="banked_charge")
        battle_id = opened["battle_id"]
        session = svc._sessions[battle_id]
        staged = session.environment._gamemaster
        session.expires_at = monotonic() - 1
        with self.assertRaises(candidate.battle.BattleRequestError) as expired:
            svc.operate("user", "state", {"battle_id": battle_id})
        self.assertEqual(expired.exception.status, 404)
        self.assertFalse(staged.exists())
        observed = []
        def reject(environment, seed):
            observed.append(environment._gamemaster)
            self.assertTrue(observed[-1].is_file())
            raise candidate.FrontierUnavailable()
        with patch.object(candidate.battle, "generate_shield_frontier", side_effect=reject):
            with self.assertRaises(candidate.battle.BattleRequestError) as failed:
                candidate.start_candidate_session(svc, "user", own_members=own, goal="shield")
        self.assertEqual(failed.exception.status, 422)
        self.assertEqual(len(observed), 1)
        self.assertFalse(observed[0].exists())
        self.assertFalse(svc._sessions)


if __name__ == "__main__":
    unittest.main()
