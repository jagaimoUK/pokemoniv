"""Saved native replay against the authorized HTTP entry and isolated records."""
from contextlib import closing
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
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


class ReplayAccountingEligibilityTests(unittest.TestCase):
    def test_only_native_terminal_ko_may_persist(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        for mode, status, outcome, expected in (
            ("saved_tactical_replay", "terminated", "self_ko_win", 1),
            ("saved_tactical_replay", "truncated", "timeout", 0),
            ("saved_tactical_replay", "terminated", "cancelled", 0),
            ("fixed_tactical_lesson", "terminated", "self_ko_win", 0),
            ("generated_shield", "terminated", "self_ko_win", 0),
            ("verified_switch_comparison", "terminated", "self_ko_win", 0),
            ("verified_tournament_observation", "terminated", "self_ko_win", 0),
            (None, "terminated", "self_ko_win", 0),
        ):
            with self.subTest(mode=mode, status=status, outcome=outcome):
                save = Mock(return_value="saved")
                replay = SimpleNamespace(mode=mode, save_completion=save) if mode else None
                session = SimpleNamespace(
                    fixed_replay=replay, status=status, practice_save=None,
                    result={"outcome": outcome}, revision=1,
                )
                battle.BattleSession.save_practice_result(session, "synthetic-session")
                battle.BattleSession.save_practice_result(session, "synthetic-session")
                self.assertEqual(save.call_count, expected)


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
        self.assertIn('id="practice-history" data-quick-history="0" data-generated-history="1">', get("/app/team-battle"))
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0", "PVP_QUICK_POSITION_HISTORY_ENABLED": "0"}):
            self.assertNotIn('href="/app/team-battle#saved-practice-positions"', get("/app/party"))
            disabled = get("/app/team-battle")
            self.assertIn('id="practice-history" hidden data-quick-history="0" data-generated-history="0">', disabled)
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
        with patch.object(history.HistoryStore, "save_result", side_effect=sqlite3.OperationalError):
            reference = self.app.reference(state)
            self.assertEqual(self.app.request("rematch", {**reference, "revision": state["revision"]})[0], 409)
            self.assertEqual(self.app.request("close", reference)[0], 409)
            status, pending = self.app.request("state", reference)
            self.assertEqual(status, 200)
            self.assertEqual((pending["status"], pending["revision"], pending["practice_save"]),
                             ("terminated", state["revision"], "unavailable"))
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

    def test_full_favorite_window_does_not_hide_recent_positions(self):
        with patch.object(history, "_LIST_LIMIT", 2), patch.object(history, "time", side_effect=[1,2,3]):
            for ident in ("a", "b", "c"):
                self.store.save_native("instance", json.dumps({"battle_id": "sim:"+ident}).encode())
            for ident in ("a", "b"):
                self.store.set_favorite("instance", "sim:"+ident, True)
            rows = self.store.list_native("instance")
            self.assertEqual([r["battle_id"] for r in rows], ["sim:b", "sim:a", "sim:c"])
            self.assertEqual(self.store.list_native("oauth:"+"a"*64), [])

    def test_conflicting_completed_result_protects_first_row(self):
        _, record = self.save_native()
        ident = record["battle_id"]
        self.assertEqual(self.app.request("history", {"action":"favorite","battle_id":ident,"favorite":True}), (200,{"favorite":True}))
        status, opened = self.app.request("history", {"action":"replay",**record})
        self.assertEqual(status,200)
        state=opened["session"]
        for _ in range(400):
            if state["status"]!="battle": break
            with patch.object(history.HistoryStore,"save_result",side_effect=sqlite3.OperationalError):
                state=self.app.step(state,action_for(state["observation"]))
        self.assertEqual((state["status"],state["practice_save"]),("terminated","unavailable"))
        saved_outcome="opponent_ko_win" if state["result"]["outcome"]=="self_ko_win" else "self_ko_win"
        self.store.save_result("instance",ident,state["battle_id"],state["revision"],saved_outcome)
        before=self.store.list("instance")
        for _ in range(2):
            status, conflict=self.app.request("state",self.app.reference(state))
            self.assertEqual(status,200)
            self.assertEqual((conflict["status"],conflict["revision"],conflict["practice_save"]),("terminated",state["revision"],"conflict"))
            self.assertEqual(conflict["result"],state["result"])
        self.assertEqual(self.app.request("rematch",{**self.app.reference(state),"revision":state["revision"]})[0],409)
        self.assertEqual(self.app.request("close",self.app.reference(state))[0],409)
        self.assertEqual(self.app.request("state",self.app.reference(state))[1]["practice_save"],"conflict")
        with closing(sqlite3.connect(self.store.path)) as db:
            actual=db.execute("SELECT owner,battle_id,session_id,revision,outcome FROM native_results").fetchall()
        self.assertEqual(actual,[("instance",ident,state["battle_id"],state["revision"],saved_outcome)])
        self.assertEqual(history.HistoryStore(self.root).list("instance"),before)
        self.assertTrue(before[0]["favorite"])
        self.assertEqual(history.HistoryStore(self.root).list("oauth:"+"b"*64),[])

    def test_two_completed_replays_of_same_position_count_once_each(self):
        _, record = self.save_native()
        ident = record["battle_id"]
        opening = self.app.request("history", {"action": "replay", **record})[1]["session"]
        state = opening
        expected = {"wins": 0, "losses": 0, "draws": 0}
        terminal_revisions = []
        for attempt in range(2):
            self.assertEqual(state["observation"], opening["observation"])
            for _ in range(400):
                if state["status"] != "battle":
                    break
                state = self.app.step(state, action_for(state["observation"]))
            self.assertEqual((state["status"], state.get("practice_save")), ("terminated", "saved"))
            expected[history._OUTCOMES[state["result"]["outcome"]]] += 1
            terminal_revisions.append(state["revision"])
            for _ in range(2):
                status, repeated = self.app.request("state", self.app.reference(state))
                self.assertEqual(status, 200)
                self.assertEqual(repeated["practice_save"], "saved")
                self.assertEqual(repeated["revision"], state["revision"])
            self.assertEqual(history.HistoryStore(self.root).list("instance")[0]["results"], expected)
            if attempt == 0:
                status, state = self.app.request("rematch", {
                    **self.app.reference(state), "revision": state["revision"]})
                self.assertEqual(status, 200)
                self.assertNotIn("practice_save", state)
        self.assertGreater(terminal_revisions[1], terminal_revisions[0])
        self.assertEqual(sum(expected.values()), 2)
        self.assertEqual(self.app.request("close", self.app.reference(state))[0], 200)
        self.assertEqual(history.HistoryStore(self.root).list("instance")[0]["results"], expected)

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

    def test_narrow_quick_history_keeps_legacy_and_other_owners_off(self):
        self.add_legacy("instance", "manual-mine")
        args = {"action":"list"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED":"0",
                                     "PVP_TACTICAL_FIXED_LESSONS_ENABLED":"0",
                                     "PVP_QUICK_POSITION_HISTORY_ENABLED":"0"}):
            self.assertEqual(self.app.request("history", args)[0],404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED":"0",
                                     "PVP_TACTICAL_FIXED_LESSONS_ENABLED":"0",
                                     "PVP_QUICK_POSITION_HISTORY_ENABLED":"1"}):
            self.assertEqual(self.app.request("history", args), (200, {"items":[]}))
            self.assertFalse(generated_tests.generated.enabled())
            self.assertEqual(self.app.request("history", {"action":"replay","kind":"legacy",
                                                          "battle_id":"manual-mine"})[0],400)
            self.assertEqual(self.app.request("history", args, headers={})[0],401)
            with self.assertRaises(battle.BattleRequestError) as denied:
                history.request(self.app.sessions, "b"*64, "oauth:"+"c"*64, args, self.app.master)
            self.assertEqual(denied.exception.status,404)

    def test_narrow_gate_does_not_make_default_generated_drill_writable(self):
        env = {**os.environ, "PVP_QUICK_POSITION_HISTORY_ENABLED":"1"}
        env.pop("PVP_TACTICAL_TRIAL_ENABLED",None)
        env.pop("PVP_TACTICAL_FIXED_LESSONS_ENABLED",None)
        with patch.dict(os.environ,env,clear=True):
            self.assertTrue(generated_tests.generated.enabled())  # Existing opt-in behavior unchanged.
            self.assertFalse(history.history_enabled())
            result=self.generated.start()
            code,_=self.app.request("history", {"action":"save","battle_id":result["battle_id"],
                                                 "revision":result["revision"]})
            self.assertEqual(code,422)
            self.assertFalse(self.store.path.exists())
            self.assertEqual(self.app.request("close",self.app.reference(result))[0],200)
            self.app.battles.pop()

    def test_single_charged_quick_history_keeps_the_only_legal_move(self):
        # Use the same legal one-move species with the compact and pinned masters.
        fixture = json.loads((Path(__file__).parent / "fixtures/strategy_pyukumuku.json").read_bytes())
        pokemon = fixture["pokemon"]
        sid = pokemon["speciesId"]
        row = dict(species=sid, fast="COUNTER", charged1="MIRROR_COAT", charged2="")
        directory = os.environ.get("TASK86_APPROVED_DATA_DIR")
        if directory:
            from pvpoke_data_snapshot import FILES
            raw = (Path(directory) / "gamemaster.json").read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), FILES["gamemaster.json"][1])
            self.assertEqual(next(p for p in json.loads(raw)["pokemon"] if p["speciesId"] == sid), pokemon)
        else:
            self.app.gm["pokemon"].append(pokemon)
            self.app.gm["moves"].append(fixture["extra_move"])
            self.app.species[sid] = pokemon
            self.app.catalog[sid] = dict(fastMoves=pokemon["fastMoves"], chargedMoves=pokemon["chargedMoves"])
            self.app.master.write_text(json.dumps(self.app.gm))
        with patch.dict(os.environ, {"PVP_QUICK_POSITION_HISTORY_ENABLED":"1"}):
            payload = dict(quick_three=True, own_members=[row,self.app.rows[0],self.app.rows[2]],
                           opponent_members=self.app.rows[3:6])
            for invalid in (dict(row,charged2=row["charged1"]), dict(self.app.rows[0],charged2="")):
                bad = {**payload, "own_members":[invalid,self.app.rows[1 if invalid["species"]!=sid else 0],self.app.rows[2]]}
                self.assertEqual(self.app.request("start",bad)[0],422)
            code,state = self.app.request("start",payload)
            self.assertEqual(code,200,state)
            self.app.battles.append((state["battle_id"],None))
            for _ in range(26):
                view = state["observation"]
                legal = view["legal_actions"]
                self.assertNotIn("charge_1",legal)
                if "charge_0" in legal:
                    break
                state = self.app.step(state,next(a for a in ("shield_yes","fast","wait") if a in legal))
            self.assertIn("charge_0",legal)
            self.assertEqual([m["move_id"] for m in view["own"]["team"][0]["charged_moves"]],[row["charged1"]])
            code,result = self.app.request("history",dict(action="save",revision=state["revision"],**self.app.reference(state)))
            self.assertEqual(code,200,result)
            self.assertEqual(self.app.request("close",self.app.reference(state))[0],200)
            self.app.battles.pop()
            code,replay = self.app.request("history",dict(action="replay",**result["saved"]))
            self.assertEqual(code,200,replay)
            self.assertEqual(replay["session"]["observation"],view)
            self.assertEqual(self.app.request("close",self.app.reference(replay["session"]))[0],200)

    def test_quick_saved_replay_preserves_supplied_swipe_damage(self):
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED":"0","PVP_TACTICAL_FIXED_LESSONS_ENABLED":"0",
                                     "PVP_QUICK_POSITION_HISTORY_ENABLED":"1"}):
            status, state = self.app.request("start", {"quick_three":True, "own_members":self.app.rows[:3],
                                                        "opponent_members":self.app.rows[3:6]})
            self.assertEqual(status,200,state)
            self.app.battles.append((state["battle_id"],None))
            for _ in range(25):
                view=state["observation"]
                legal=view["legal_actions"]
                actor=view["own"]["team"][view["own"]["active_slot"]]
                move = next((f"charge_{i}" for i,m in enumerate(actor["charged_moves"])
                             if m.get("swipe_profile") and f"charge_{i}" in legal),None)
                if move:
                    state=self.app.step(state,move+":17")
                    break
                action = next((a for a in ("shield_no","fast","wait") if a in legal),legal[0])
                state=self.app.step(state,action)
            else:
                self.fail("No swipe-capable charge reached in the synthetic battle")
            saved_status, result = self.app.request("history", {"action":"save", "battle_id":state["battle_id"],
                                                                 "revision":state["revision"]})
            self.assertEqual(saved_status,200,result)
            saved=result["saved"]
            _, checkpoint=self.store.get("instance","native",saved["battle_id"])
            self.assertTrue(checkpoint["player_actions"][-1].endswith(":17"))
            self.assertTrue(any(d.get("swipe_hits")==17 for d in checkpoint["history"]["decisions"]))
            self.assertEqual(self.app.request("close",self.app.reference(state))[0],200)
            self.app.battles.pop()
            code, reply=self.app.request("history",{"action":"replay",**saved})
            self.assertEqual(code,200,reply)
            self.assertEqual(reply["status"],"verified_native_exact")
            continued=reply["session"]
            self.assertEqual(continued["observation"],state["observation"])
            self.assertEqual(self.app.request("close",self.app.reference(continued))[0],200)

    def test_tournament_link_keeps_exact_saved_practice_separate_from_observations(self):
        from pvpoke_tournament_ai import server_actor
        from pvpoke_tournament_budget import Denied
        from pvpoke_tournament_registry import TournamentRegistry
        from test_tournament_registry import CAT, SLOTS

        owner = server_actor(private_root_key=True)
        other = server_actor(verified_subject="other", authorized_admin_subject="other")
        registry = TournamentRegistry(self.app.work, lambda: CAT)
        def call(op, **args):
            return registry.request(owner, dict(operation=op, **args))
        before, record = self.save_native()
        self.assertEqual(call("list-practice-positions")["positions"][0]["battle_id"], record["battle_id"])
        self.assertEqual(self.app.request("history", {"action":"inspect","battle_id":record["battle_id"]})[1],
                         {"items":[record]})
        _, checkpoint = self.store.get("instance", "native", record["battle_id"])
        self.store.save_native("oauth:" + "a"*64, json.dumps({**checkpoint,"battle_id":"foreign-scene"}).encode())
        self.store.save_native("instance", json.dumps({**checkpoint,"battle_id":"old-scene","engine_revision":"a"*40}).encode())
        damaged = {**checkpoint, "battle_id":"bad-scene", "history":{**checkpoint["history"],"events":[{"seq":999}]}}
        self.store.save_native("instance", json.dumps(damaged).encode())
        roster = call("save-roster", name="Synthetic", slots=SLOTS)
        call("save-game", roster_id=roster["roster_id"], lead=0, bench=[1,2], outcome="loss")
        ref, = [row["ref"] for row in call("list-records")["records"]]
        base = call("prepare-record-analysis", refs=[ref], own=[None]*6)
        raw = registry.history.path.read_bytes()
        for ident, code in (("missing-scene",404),("foreign-scene",404),("old-scene",422),("bad-scene",422)):
            with self.subTest(ident=ident):
                with self.assertRaises(Denied) as error:
                    call("link-record-material", refs=[ref], kind="practice", material={"battle_id":ident})
                self.assertEqual(error.exception.status,code)
        with self.assertRaises(Denied) as error:
            registry.request(other, {"operation":"list-practice-positions"})
        self.assertEqual(error.exception.status,403)
        with patch.dict("os.environ", {"PVP_TACTICAL_TRIAL_ENABLED": "0", "PVP_QUICK_POSITION_HISTORY_ENABLED": "0"}):
            with self.assertRaises(Denied) as error:
                call("link-record-material", refs=[ref], kind="practice", material={"battle_id":record["battle_id"]})
            self.assertEqual(error.exception.status,503)
        self.assertEqual(registry.history.path.read_bytes(),raw)
        linked = call("link-record-material", refs=[ref], kind="practice", material={"battle_id":record["battle_id"]})
        self.assertEqual(linked["changed"],1)
        again = call("link-record-material", refs=linked["refs"], kind="practice", material={"battle_id":record["battle_id"]})
        self.assertEqual(again["changed"],0)
        data = call("prepare-record-analysis", refs=linked["refs"], own=[None]*6)
        self.assertEqual(data["report"],base["report"])
        self.assertNotIn(record["battle_id"],json.dumps(data["report"]))
        self.assertFalse(data["timeline"][0]["exact_resume"]["eligible"])
        self.assertEqual(data["timeline"][0]["materials"][0]["battle_id"],record["battle_id"])
        status, replay = self.app.request("history", {"action":"replay",**record})
        self.assertEqual(status,200)
        self.assertEqual(replay["session"]["observation"],before["observation"])
        self.assertEqual(self.app.request("close", self.app.reference(replay["session"]))[0], 200)
        detached = call("link-record-material", refs=linked["refs"], kind="practice", material=None)
        data = call("prepare-record-analysis", refs=detached["refs"], own=[None]*6)
        self.assertEqual(data["timeline"][0]["materials"],[])
        self.assertEqual(data["report"],base["report"])
        self.assertEqual(self.store.get("instance","native",record["battle_id"])[0],"native")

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
