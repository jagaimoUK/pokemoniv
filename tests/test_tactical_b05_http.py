"""Local gateway/native integration for fixed synthetic B05 positions."""
import hashlib
import http.client
import os
import unittest
from unittest import mock

import pvpoke_tactical_b05 as b05
import pvpoke_tactical_history as history
from pvpoke_tactical_fixed_replay import _ROSTER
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
        self.assertEqual(self.request("start", payload, headers={}, headers_only=True)[0], 401)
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


    @staticmethod
    def selected():
        rows = [dict(species=s, fast=f, charged1=c1, charged2=c2, atk=0, def_=15, hp=15,
                     level_override=level) for s, f, c1, c2, level in _ROSTER]
        for row in rows:
            row["def"] = row.pop("def_")
        # Both lead and switch target differ from the original fixed fixture.
        return {"tactical_problem": b05.SELECTED_STAGE,
                "own_members": [rows[2], rows[0], rows[1]],
                "opponent_members": [rows[4], rows[5], rows[3]]}

    def test_selected_legacy_and_explicit_opening_match_through_first_step(self):
        original = b05.B05Environment.open_fixture
        calls, observations = [], []

        def record(env, stage, *, selected=False):
            calls.append((stage, selected))
            return original(env, stage, selected=selected)

        with mock.patch.object(b05.B05Environment, "open_fixture", record):
            for extra in ({}, {"stage": b05.STAGES[0]}):
                code, state = self.request("start", {**self.selected(), **extra})
                self.assertEqual(code, 200)
                bid = state["battle_id"]
                self.battles.append((bid, None))
                code, step = self.request("step", dict(battle_id=bid, revision=state["revision"], action="wait"))
                self.assertEqual(code, 200)
                observations.append((state["observation"], step["observation"]))
                self.assertEqual(self.request("close", {"battle_id": bid})[0], 200)
                self.battles.pop()
        self.assertEqual(calls, [(b05.STAGES[0], True)] * 2)
        self.assertEqual(observations[0], observations[1])

    def test_selected_opening_uses_ordered_exact_rosters_and_is_unsaved(self):
        payload = self.selected()
        code, state = self.request("start", payload)
        self.assertEqual(code, 200, state)
        bid = state["battle_id"]
        self.battles.append((bid, None))
        self.assertEqual(state["exercise_id"], b05.SELECTED_STAGE)
        self.assertEqual(state["tactical_source"], "synthetic_fixed")
        own = state["observation"]["own"]
        self.assertEqual([row["species"] for row in own["team"]], ["azumarill", "quagsire", "clodsire"])
        self.assertEqual(state["observation"]["opponent"]["active_species"], "wigglytuff")
        event, = [e for e in state["observation"]["recent_events"] if e["kind"] == "switch"]
        self.assertEqual((event["actor"], event["turn"], event["forced"]), ("opponent", 1, False))
        self.assertEqual(self.request("history", {"action": "save", "battle_id": bid, "revision": 0})[0], 422)
        self.assertEqual(self.request("review", {"battle_id": bid, "revision": 0})[0], 409)
        self.assertFalse(history.HistoryStore(self.work).path.exists())

    def test_selected_refuses_partial_invalid_or_illegal_rosters_without_start(self):
        valid = self.selected()
        self.assertEqual(self.request("start", valid, headers={}, headers_only=True)[0], 401)
        with mock.patch.dict(os.environ, {b05.ENABLE: "0"}):
            self.assertNotIn(b'id="b05-selected-start"', self.page())
            self.assertEqual(self.request("start", valid)[0], 404)
        for invalid, status in [
            ({"atk": None}, 400), ({"def": True}, 400), ({"hp": 16}, 400),
            ({"level_override": 0}, 400), ({"level_override": 20.25}, 400),
            ({"level_override": 50}, 422), ({"extra": True}, 400),
        ]:
            payload = self.selected()
            payload["own_members"][0].update(invalid)
            self.assertEqual(self.request("start", payload)[0], status, invalid)
        self.assertEqual(self.request("start", {**valid, "actions": ["switch_2"]})[0], 400)
        self.assertFalse(self.sessions._sessions)
