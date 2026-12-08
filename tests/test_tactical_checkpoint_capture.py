"""In-memory proof with synthetic credentials, real app gateway, and native worker."""
from dataclasses import asdict
import hmac
from http.cookies import SimpleCookie
import json
import os
import pickle
from time import monotonic
import unittest
from unittest.mock import patch

import pvpoke_tactical_checkpoint_capture as capture
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_frontier import PinnedTrialMaster
from pvpoke_tactical_replay_eligibility import RECORD_ID, assess_past_replay
import test_team_battle_http as http_fixture
from test_team_battle_http import battle, candidate, candidate_test_files, gateway

VERSION = "a" * 40


class CaptureProofTests(unittest.TestCase):
    def setUp(self):
        self.app = http_fixture.TeamBattleHTTPTests()
        self.app.setUp()
        self.addCleanup(self.app.doCleanups)
        self.directory = self.app.work / "candidate"
        pins = candidate_test_files(self.directory, self.app.gm, self.app.rows[3:])
        self.enterContext(patch.dict(os.environ, {candidate.SERVER_SNAPSHOT_DIRECTORY: str(self.directory),
                                                 "PVP_TACTICAL_TRIAL_ENABLED": "1"}))
        self.enterContext(patch.object(candidate, "PINS", pins))
        self.owner, self.regenerated_scope = self.credential(), self.credential()
        self.assertNotEqual(self.owner[0], self.regenerated_scope[0])

    def credential(self):
        name = self.app.browser_login.COOKIE_NAME
        cookie = SimpleCookie(self.app.browser_login.issue(secure=False))[name].value
        scope = hmac.new(gateway.API_KEY.encode(), f"team-battle:cookie:{cookie}".encode(), "sha256").hexdigest()
        return scope, {"Cookie": f"{name}={cookie}"}

    def start(self, *, candidate_mode=True):
        own = self.app.rows[:3]
        payload = ({"tactical_generated": True, "own_members": own,
                    "opponent_source": candidate.CANDIDATE_OPPONENT_SOURCE}
                   if candidate_mode else {"quick_three": True, "own_members": own})
        code, state = self.app.request("start", payload, self.owner[1])
        self.assertEqual(code, 200, state)
        self.app.battles.append((state["battle_id"], self.owner[1]))
        self.assertEqual(self.app.sessions._sessions[state["battle_id"]].scope, self.owner[0])
        return state

    def capture(self, state, scope=None):
        return capture.capture_checkpoint(self.app.sessions, self.owner[0] if scope is None else scope,
                                          state["battle_id"], engine_revision=VERSION)

    def test_live_native_decision_replays_with_fixed_revision_without_serialization(self):
        with patch.object(battle.secrets, "token_urlsafe", return_value="_" + "x" * 31):
            state = self.start()
        battle_id = state["battle_id"]
        self.assertTrue(battle_id.startswith("_"))
        code, after = self.app.request("step", {"battle_id": battle_id, "revision": state["revision"],
                                                "action": "shield_no"}, self.owner[1])
        self.assertEqual(code, 200, after)
        session = self.app.sessions._sessions[battle_id]
        before_capture = (session.expires_at, session.revision, session.review_actions.copy())
        with self.assertNoLogs():
            checkpoint = self.capture(after)
        self.assertEqual(before_capture, (session.expires_at, session.revision, session.review_actions))
        self.assertEqual(repr(checkpoint), "<ServerCheckpoint internal only>")
        with self.assertRaises(TypeError):
            json.dumps(checkpoint)
        with self.assertRaises(TypeError):
            asdict(checkpoint)
        with self.assertRaises(TypeError):
            pickle.dumps(checkpoint)
        for field in ("history", "seed", "handoff", "decisions", "scope", "player_actions"):
            self.assertNotIn(field, after)
        self.assertEqual(self.app.request("state", {"battle_id": battle_id}, self.owner[1])[1], after)
        with patch.object(PinnedTrialMaster, "staged") as stage:
            self.assertEqual(checkpoint.verify(self.owner[0], engine_revision="b" * 40).status,
                             "version_mismatch")
            stage.assert_not_called()
        (self.directory / "gamemaster.json").write_bytes(b"{}")
        with self.assertNoLogs():
            safe = checkpoint.verify(self.owner[0], engine_revision=VERSION).summary()
        self.assertEqual(safe, {"schema": "tactical-replay-eligibility-v1", "status": "verified_native_exact",
                                "missing": []})

    def test_internal_namespacing_preserves_dash_public_id_and_does_not_admit_imported_rows(self):
        with patch.object(battle.secrets, "token_urlsafe", return_value="-" + "y" * 31):
            state = self.start()
        self.assertEqual(state["battle_id"], "-" + "y" * 31)
        checkpoint = self.capture(state)
        archived_id = json.loads(checkpoint._archive)["battle_id"]
        self.assertEqual(archived_id, "sim:" + state["battle_id"])
        self.assertLessEqual(len(archived_id), 80)
        self.assertIsNotNone(RECORD_ID.fullmatch(archived_id))
        self.assertEqual(checkpoint.verify(self.owner[0], engine_revision=VERSION).status,
                         "verified_native_exact")
        # The CSV permits the same textual ID. Its text or selected source is
        # insufficient; only the separately captured trusted object can verify.
        for source in ("manual", "simulation"):
            self.assertEqual(assess_past_replay({"battle_id": archived_id, "source": source}).status,
                             "missing_data")

    def test_wrong_rotated_or_missing_credential_never_reads_the_transcript(self):
        state = self.start()
        battle_id = state["battle_id"]
        scope_change = self.regenerated_scope
        self.assertEqual(self.app.request("state", {"battle_id": battle_id}, scope_change[1])[0], 404)
        session = self.app.sessions._sessions[battle_id]
        with patch.object(session.environment, "private_replay") as private:
            for scope in ("", "z" * 64, scope_change[0]):
                with self.assertRaisesRegex(battle.BattleRequestError, "^Battle session not found$") as denied:
                    self.capture(state, scope)
                self.assertEqual(denied.exception.status, 404)
            private.assert_not_called()
        checkpoint = self.capture(state)
        with patch.object(PinnedTrialMaster, "staged") as stage:
            with self.assertRaisesRegex(battle.BattleRequestError, "^Battle session not found$") as denied:
                checkpoint.verify(scope_change[0], engine_revision=VERSION)
            self.assertEqual(denied.exception.status, 404)
            stage.assert_not_called()

    def test_busy_stale_ordinary_and_oversize_cases_fail_without_leak(self):
        state = self.start()
        session = self.app.sessions._sessions[state["battle_id"]]
        with session.lock, patch.object(session.environment, "private_replay") as private:
            with self.assertRaises(battle.BattleRequestError) as busy:
                self.capture(state)
            self.assertEqual(busy.exception.status, 409)
            private.assert_not_called()
        with patch.object(capture, "MAX_ACTIONS", 0), patch.object(session.environment, "private_replay") as private:
            with self.assertRaisesRegex(battle.BattleRequestError, "^Checkpoint exceeds replay limits$"):
                self.capture(state)
            private.assert_not_called()
        with patch.object(capture, "MAX_CHECKPOINT_BYTES", 1):
            with self.assertRaisesRegex(battle.BattleRequestError, "^Checkpoint exceeds replay limits$"):
                self.capture(state)
        with (self.assertNoLogs(),
              patch.object(session.environment, "private_replay", side_effect=NativeStepError("PRIVATE_SENTINEL"))):
            with self.assertRaisesRegex(battle.BattleRequestError, "^Checkpoint could not be verified$") as clean:
                self.capture(state)
            self.assertTrue(clean.exception.__suppress_context__)
        altered = session.environment.private_replay()
        altered["game_data_sha256"] = "b" * 64
        with patch.object(session.environment, "private_replay", return_value=altered):
            with self.assertRaisesRegex(battle.BattleRequestError, "^Checkpoint could not be verified$"):
                self.capture(state)
        session.expires_at = monotonic() - 1
        with patch.object(session.environment, "private_replay") as private:
            with self.assertRaisesRegex(battle.BattleRequestError, "^Battle session not found$"):
                self.capture(state)
            private.assert_not_called()
        ordinary = self.start(candidate_mode=False)
        with self.assertRaisesRegex(battle.BattleRequestError, "^Active pinned tactical practice required$"):
            self.capture(ordinary)


if __name__ == "__main__":
    unittest.main()
