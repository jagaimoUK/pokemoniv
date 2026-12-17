"""Saved native replay against the authorized HTTP entry and isolated records."""
from contextlib import closing
from hashlib import sha256
import http.client
import json
import os
import sqlite3
import stat
import unittest
from unittest.mock import patch

import pvpoke_tactical_history as history
from pvpoke_archive import archive_dir
import test_tactical_generated_shield as generated_tests
from test_team_battle_http import battle, gateway


class SavedHistoryTests(unittest.TestCase):
    def setUp(self):
        self.generated = generated_tests.GeneratedShieldTests()
        self.generated.setUp()
        self.addCleanup(self.generated.doCleanups)
        self.app = self.generated.app
        self.enterContext(patch.dict("os.environ", {"PVP_ARCHIVE_DIR": str(self.app.work)}))
        self.root = archive_dir(self.app.work)
        self.root.mkdir()
        self.store = history.HistoryStore(self.root)

    def test_shield_opt_in_without_flags_does_not_grant_saved_history(self):
        with patch.dict("os.environ", clear=True):
            self.assertTrue(generated_tests.generated.enabled())
            self.assertFalse(history.history_enabled())
            with self.assertRaises(battle.BattleRequestError) as raised:
                history.request(None, "scope", "instance", {"action": "save"}, None)
            self.assertEqual(raised.exception.status, 404)
        self.assertFalse(self.store.path.exists())
        for flag in ("PVP_TACTICAL_TRIAL_ENABLED", generated_tests.ENABLE):
            with patch.dict("os.environ", {flag: "0"}):
                self.assertFalse(generated_tests.generated.enabled())
                self.assertFalse(history.history_enabled())

    def test_party_saved_positions_navigation_preserves_existing_feature_gates(self):
        def get(path):
            conn = http.client.HTTPConnection(*self.app.gateway.server_address, timeout=10)
            try:
                conn.request("GET", path)
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                return response.read().decode()
            finally:
                conn.close()
        party = get("/app/party")
        self.assertIn('href="/app/team-battle#saved-practice-positions"', party)
        self.assertIn('href="/app/team-battle"', party)
        self.assertNotIn("action:'replay'", party)
        self.assertIn('id="practice-history">', get("/app/team-battle"))
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertNotIn('href="/app/team-battle#saved-practice-positions"', get("/app/party"))
            disabled = get("/app/team-battle")
            self.assertIn('id="practice-history" hidden>', disabled)
            self.assertIn("この環境では保存した対戦局面を開けません。", disabled)
        self.assertFalse(self.app.sessions._sessions)
        self.assertFalse(self.store.path.exists())

    def add_legacy(self, owner, ident):
        with closing(sqlite3.connect(self.store.legacy)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS match_records_v1 (
                owner TEXT NOT NULL, battle_id TEXT NOT NULL, record_json TEXT NOT NULL,
                PRIMARY KEY(owner,battle_id))""")
            db.execute("INSERT INTO match_records_v1 VALUES (?,?,?)",
                       (owner, ident, json.dumps({"source": "manual", "notes": "private test marker"})))

    def save_native(self):
        opened = self.generated.start()
        state = self.app.step(opened, "shield_yes")
        payload = {"action": "save", "battle_id": state["battle_id"], "revision": state["revision"]}
        status, result = self.app.request("history", payload)
        self.assertEqual(status, 200, result)
        self.assertEqual(self.app.request("history", payload), (status, result))
        self.assertEqual(self.app.request("history", {**payload, "revision": state["revision"] - 1})[0], 409)
        self.assertEqual(self.app.request("close", self.app.reference(state))[0], 200)
        self.app.battles.pop()
        return state, result["saved"]

    def test_owner_lists_and_replays_exactly_the_public_position(self):
        self.add_legacy("instance", "manual-mine")
        self.add_legacy("oauth:" + "a" * 64, "manual-other")
        legacy_before = self.store.legacy.read_bytes()
        original, record = self.save_native()
        with patch.object(generated_tests.http.web, "TEAM_BATTLES", battle.BattleSessions()) as restarted:
            status, rows = self.app.request("history", {"action": "list"})
            self.assertEqual(status, 200, rows)
            self.assertEqual({row["battle_id"] for row in rows["items"]}, {record["battle_id"], "manual-mine"})
            self.assertNotIn("private test marker", json.dumps(rows))
            status, result = self.app.request("history", {"action": "replay", **record})
            self.assertEqual(status, 200, result)
            self.assertEqual(result["status"], "verified_native_exact")
            replay = result["session"]
            self.assertEqual(replay["mode"], history.MODE)
            self.assertNotEqual(replay["battle_id"], original["battle_id"])
            self.assertEqual(replay["observation"], original["observation"])
            self.assertFalse({"history", "seed", "opponent_team", "checkpoint", "scope"} & result.keys())
            continued = self.app.step(replay, "wait")
            self.assertEqual(continued["revision"], 1)
            self.assertEqual(self.app.request("close", self.app.reference(replay))[0], 200)
            self.assertFalse(restarted._sessions)
        self.assertEqual(self.store.legacy.read_bytes(), legacy_before)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.store.path.stat().st_mode), 0o600)

    def test_quick_pinned_practice_explicit_save_resume_and_continue(self):
        code, opened = self.app.request("start", {"quick_three": True,
            "own_members": self.app.rows[:3], "opponent_members": self.app.enemy[:3]})
        self.assertEqual(code, 200, opened)
        self.app.battles.append((opened["battle_id"], None))
        request = {"action": "save", "battle_id": opened["battle_id"], "revision": 0}
        self.assertNotIn("native_position_saveable", opened)
        self.assertEqual(self.app.request("history", request)[0], 422)
        state = self.app.step(opened, "fast")
        for _ in range(12):
            if state.get("native_position_saveable"):
                break
            state = self.app.step(state, state["observation"]["legal_actions"][0])
        self.assertTrue(state["native_position_saveable"])
        self.assertGreater(state["observation"]["turn"], opened["observation"]["turn"])
        self.assertFalse(self.store.path.exists())
        self.assertEqual(self.app.request("history", request)[0], 409)
        request["revision"] = state["revision"]
        self.assertEqual(self.app.request("history", {**request,"seed":12})[0], 400)
        code, saved = self.app.request("history", request)
        self.assertEqual(code, 200, saved)
        code, replay = self.app.request("history", {"action": "replay", **saved["saved"]})
        self.assertEqual(code, 200, replay)
        self.assertEqual(replay["status"], "verified_native_exact")
        reopened = replay["session"]
        self.app.battles.append((reopened["battle_id"], None))
        self.assertEqual(reopened["observation"], state["observation"])
        self.assertNotIn("native_position_saveable", reopened)
        self.assertFalse({"history", "seed", "opponent_team", "checkpoint", "scope"} & replay.keys())
        next_step = state["observation"]["legal_actions"][0]
        self.assertEqual(self.app.step(reopened, next_step)["observation"],
                         self.app.step(state, next_step)["observation"])
        self.assertEqual(self.app.request("close", self.app.reference(state))[0], 200)
        self.assertEqual(self.app.request("history", request)[0], 404)
        with patch.object(history, "engine_revision", return_value="b"*40):
            status, stale = self.app.request("history", {"action":"replay", **saved["saved"]})
            self.assertEqual(status, 200)
            self.assertEqual(stale["status"], "version_mismatch")
            self.assertNotIn("session", stale)

    def test_auth_and_owner_boundaries_hide_existing_record_ids(self):
        _, record = self.save_native()
        self.add_legacy("oauth:" + "a" * 64, record["battle_id"])
        self.assertEqual(self.app.request("history", {"action": "list"}, headers={})[0], 401)
        cookie = self.app.browser_login.issue(secure=False).split(";", 1)[0]
        self.assertEqual(self.app.request("history", {"action": "list"}, headers={"Cookie": cookie})[0], 401)
        alternate = {"Authorization": "Bearer synthetic-oauth-owner",
                     history.OWNER_HEADER: "instance"}
        with (patch.object(gateway, "AUTH0_ENABLED", True),
              patch.object(gateway, "AUTH0_ISSUER", "https://sandbox.invalid/"),
              patch.object(gateway, "AUTH0_ALLOWED_SUB", "other-owner"),
              patch.object(gateway, "oauth_token_valid", return_value=True)):
            self.add_legacy(history.owner_for("https://sandbox.invalid/", "other-owner"), "oauth-owned")
            items = self.app.request("history", {"action": "list"}, headers=alternate)
            self.assertEqual(items, (200, {"items": [{"kind": "legacy", "battle_id": "oauth-owned"}]}))
            foreign = self.app.request("history", {"action": "replay", **record}, headers=alternate)
            absent = self.app.request("history", {"action": "replay", **record, "battle_id": "sim:absent"}, headers=alternate)
            self.assertEqual(foreign, absent)
            self.assertEqual(foreign[0], 404)
        self.assertFalse(self.app.sessions._sessions)

    def test_missing_legacy_changed_version_and_damaged_events_do_not_start_sessions(self):
        self.add_legacy("instance", "manual-mine")
        _, record = self.save_native()
        request = {"action": "replay", **record}
        with patch.object(self.app.sessions, "start", wraps=self.app.sessions.start) as start:
            self.assertEqual(self.app.request("history", {"action": "replay", "kind": "legacy",
                                                          "battle_id": "manual-mine"})[1]["status"], "not_native_source")
            with patch.object(history, "engine_revision", return_value="b" * 40):
                self.assertEqual(self.app.request("history", request)[1]["status"], "version_mismatch")
            with patch.object(generated_tests.http.web.engine, "DATA", self.root):
                self.assertEqual(self.app.request("history", request)[1]["status"], "verification_unavailable")
            with closing(sqlite3.connect(self.store.path)) as db, db:
                archive = db.execute("SELECT checkpoint FROM native_checkpoints").fetchone()[0]
                changed = json.loads(archive)
                del changed["history"]["events"]
                data = json.dumps(changed).encode()
                db.execute("UPDATE native_checkpoints SET checkpoint=?, checksum=?", (data, sha256(data).hexdigest()))
            self.assertEqual(self.app.request("history", request)[1]["missing"], ["events"])
            with closing(sqlite3.connect(self.store.path)) as db, db:
                db.execute("UPDATE native_checkpoints SET checksum=?", ("x",))
            self.assertEqual(self.app.request("history", request)[1]["status"], "invalid_checkpoint")
            start.assert_not_called()
        self.assertFalse(self.app.sessions._sessions)

    def test_empty_private_store_can_be_read_and_retried_after_interrupted_creation(self):
        self.store.path.touch(mode=0o600)
        self.assertEqual(self.app.request("history", {"action": "list"}), (200, {"items": []}))
        self.assertEqual(self.app.request("history", {"action": "replay", "kind": "native",
                                                     "battle_id": "sim:absent"})[0], 404)
        self.save_native()

    def test_contiguous_but_changed_snapshot_never_creates_a_playable_session(self):
        _, record = self.save_native()
        with closing(sqlite3.connect(self.store.path)) as db, db:
            data = json.loads(db.execute("SELECT checkpoint FROM native_checkpoints").fetchone()[0])
            data["history"]["state"]["sides"][1]["team"][0]["hp"] -= 1
            archived = json.dumps(data).encode()
            db.execute("UPDATE native_checkpoints SET checkpoint=?, checksum=?",
                       (archived, sha256(archived).hexdigest()))
        answer = self.app.request("history", {"action": "replay", **record})
        self.assertEqual(answer[1]["status"], "replay_mismatch")
        self.assertNotIn("session", answer[1])
        self.assertFalse(self.app.sessions._sessions)
