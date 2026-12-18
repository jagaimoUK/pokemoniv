"""Local gateway/native integration for fixed synthetic B05 positions."""
import hashlib
import http.client
import os
import unittest
from unittest import mock

import pvpoke_tactical_b05 as b05
import pvpoke_tactical_history as history
import test_team_battle_http as real
from test_switch_clock_http import use_pinned_data


class B05HTTPTests(unittest.TestCase):
    server = real.TeamBattleHTTPTests.server
    request = real.TeamBattleHTTPTests.request
    close_battles = real.TeamBattleHTTPTests.close_battles

    def setUp(self):
        real.TeamBattleHTTPTests.setUp(self)
        use_pinned_data(self)
        if not os.environ.get("PINNED_GM"):
            sha = hashlib.sha256(self.master.read_bytes()).hexdigest()
            self.enterContext(mock.patch.object(b05, "snapshot_metadata", return_value={
                "files": {"gamemaster.json": {"sha256": sha}},
            }))
        self.enterContext(mock.patch.dict(os.environ, {
            b05.ENABLE: "1", "PVP_ARCHIVE_DIR": str(self.work),
            "PVP_TACTICAL_TRIAL_ENABLED": "1", "PVP_TACTICAL_FIXED_LESSONS_ENABLED": "1",
            "PVP_QUICK_POSITION_HISTORY_ENABLED": "1",
        }))

    def page(self):
        with_connection = http.client.HTTPConnection(*self.gateway.server_address, timeout=5)
        try:
            with_connection.request("GET", "/app/team-battle")
            response = with_connection.getresponse()
            self.assertEqual(response.status, 200)
            return response.read()
        finally:
            with_connection.close()

    def test_flags_auth_and_extra_input(self):
        payload = {"tactical_problem": b05.STAGES[0]}
        self.assertIn(b'data-b05-start=', self.page())
        self.assertEqual(self.request("start", payload, headers={})[0], 401)
        self.assertEqual(self.request("start", {**payload, "actions": ["switch_1"]})[0], 400)
        with mock.patch.dict(os.environ, {b05.ENABLE: "0"}):
            self.assertNotIn(b'data-b05-start=', self.page())
            self.assertEqual(self.request("start", payload)[0], 404)
        with mock.patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        self.assertFalse(self.sessions._sessions)

    def test_all_three_do_not_write_history_and_can_continue(self):
        self.assertEqual(self.request("history", {"action": "list"}), (200, {"items": []}))
        for stage, turn in zip(b05.STAGES, (1, 6, 11), strict=True):
            code, state = self.request("start", {"tactical_problem": stage})
            self.assertEqual(code, 200, state)
            bid = state["battle_id"]
            self.battles.append((bid, None))
            payload = {"battle_id": bid, "revision": state["revision"]}
            self.assertEqual(state["tactical_source"], "synthetic_fixed")
            self.assertTrue(any(x["actor"] == "opponent" and x["turn"] == turn and x["kind"] == "switch"
                                for x in state["observation"]["recent_events"]))
            if turn == 1:
                self.assertEqual(self.request("history", {"action": "save", **payload})[0], 422)
                self.assertEqual(self.request("history", {"action": "list"}), (200, {"items": []}))
                self.assertFalse(history.HistoryStore(self.work).path.exists())
            for operation in (("restart", "rematch", "review", "scenario-review") if turn == 1 else ("restart", "rematch")):
                self.assertEqual(self.request(operation, {**payload, "include_hypothetical": True} if operation == "scenario-review" else payload)[0], 409, operation)
            self.assertEqual(self.request("state", {"battle_id": bid}), (200, state))
            advanced, snapshot = self.request("step", {**payload, "action": "wait"})
            self.assertEqual(advanced, 200, snapshot)
            self.assertGreater(snapshot["revision"], state["revision"])
            self.assertEqual(self.request("close", {"battle_id": bid})[0], 200)
            self.battles.pop()

    def test_normal_quick_still_starts(self):
        status, state = self.request("start", {
            "quick_three": True, "own_members": self.rows[:3], "opponent_members": self.rows[3:6],
        })
        self.assertEqual(status, 200, state)
        self.assertEqual(state["mode"], "quick_three")
        self.assertNotIn("exercise_id", state)
        self.battles.append((state["battle_id"], None))
