"""Saved native replay against the authorized HTTP entry and isolated records."""
from contextlib import closing
from hashlib import sha256
import json
import os
import sqlite3
import stat
import subprocess
import sys
import unittest
from unittest.mock import patch

import pvpoke_tactical_history as history
from pvpoke_archive import archive_dir
import test_tactical_generated_shield as generated_tests
from test_team_battle_http import action_for, battle, gateway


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

    def test_favorites_and_verified_results_survive_restart_without_double_counting(self):
        _, record = self.save_native()
        ident = record["battle_id"]
        replay_request = {"action": "replay", **record}
        favorite_request = {"action": "favorite", "battle_id": ident, "favorite": True}
        empty = {"wins": 0, "losses": 0, "draws": 0}
        self.assertEqual(self.store.list("instance")[0]["results"], empty)
        self.assertEqual(self.app.request("history", {**favorite_request, "favorite": 1})[0], 400)
        with closing(sqlite3.connect(self.store.path)) as db:
            self.assertFalse(self.store._table(db, "native_favorites"))
            self.assertFalse(self.store._table(db, "native_results"))
        for _ in range(2):
            self.assertEqual(self.app.request("history", favorite_request), (200, {"favorite": True}))
        opening = self.app.request("history", replay_request)[1]["session"]
        state = opening
        for _ in range(400):
            if state["status"] != "battle":
                break
            previous = state
            action = action_for(state["observation"])
            with patch.object(history.HistoryStore, "save_result", side_effect=sqlite3.OperationalError):
                state = self.app.step(state, action)
        self.assertEqual(state["status"], "terminated")
        self.assertEqual(state["practice_save"], "unavailable")
        self.assertEqual(self.store.list("instance")[0]["results"], empty)
        for _ in range(2):
            status, settled = self.app.request("state", self.app.reference(state))
            self.assertEqual(status, 200, settled)
            self.assertEqual(settled["practice_save"], "saved")
        self.assertEqual(self.app.request("step", self.app.step_payload(previous, action))[0], 409)
        _, rematch = self.app.request("rematch", {**self.app.reference(state), "revision": state["revision"]})
        self.assertEqual(rematch["observation"], opening["observation"])
        self.assertNotIn("practice_save", rematch)
        session = self.app.sessions._sessions[rematch["battle_id"]]
        timeout = (None, None, False, True, {"outcome": "timeout", "turns": 5, "elapsed_ms": 2500})
        with patch.object(session.environment, "step", return_value=timeout):
            truncated = self.app.step(rematch, action_for(rematch["observation"]))
        self.assertEqual(truncated["status"], "truncated")
        self.assertNotIn("practice_save", truncated)
        status, interrupted = self.app.request(
            "rematch", {**self.app.reference(truncated), "revision": truncated["revision"]})
        self.assertEqual(status, 200, interrupted)
        self.assertEqual(self.app.request("close", self.app.reference(interrupted))[0], 200)

        def after_restart():
            output = subprocess.check_output([
                sys.executable, "-c",
                "import json,sys; from pathlib import Path; from pvpoke_tactical_history import HistoryStore; "
                "print(json.dumps(HistoryStore(Path(sys.argv[1])).list('instance')))", str(self.root),
            ], text=True)
            return json.loads(output)[0]

        stored = after_restart()
        self.assertEqual(stored["battle_id"], ident)
        self.assertTrue(stored["favorite"])
        self.assertEqual(stored["results"], {**empty, history._OUTCOMES[state["result"]["outcome"]]: 1})
        self.assertEqual(self.app.request("history", {**favorite_request, "favorite": False}),
                         (200, {"favorite": False}))
        self.assertEqual(after_restart(), {**stored, "favorite": False})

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

    def test_auth_and_owner_boundaries_hide_existing_record_ids(self):
        _, record = self.save_native()
        self.add_legacy("oauth:" + "a" * 64, record["battle_id"])
        self.assertEqual(self.app.request("history", {"action": "list"}, headers={})[0], 401)
        favorite = {"action": "favorite", "battle_id": record["battle_id"], "favorite": True}
        self.assertEqual(self.app.request("history", favorite, headers={})[0], 401)
        self.assertEqual(self.app.request("history", favorite), (200, {"favorite": True}))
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
            self.assertEqual(self.app.request("history", favorite, headers=alternate),
                             self.app.request("history", {**favorite, "battle_id": "sim:absent"}, headers=alternate))
            self.assertEqual(self.app.request("history", favorite, headers=alternate)[0], 404)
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
