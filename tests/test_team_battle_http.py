"""Exercise saved-party practice sessions through both HTTP servers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from copy import deepcopy
import http.client
from http.cookies import SimpleCookie
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from random import Random
import re
import tempfile
from threading import Barrier, Event, Thread
import unittest
from unittest.mock import patch

from test_battle_api import gateway, web
from test_battle_service import FIXTURES, ROWS
from test_rl_team_env import action_for
from pvpoke_app_access import AppAccess, BrowserLogin
from pvpoke_auth_store import CredentialStore
from pvpoke_http_security import RateBudget
from pvpoke_rl_step_client import NativeStepError
import pvpoke_team_battle as battle


class TeamBattleHTTPTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.master = self.work / "gamemaster.json"
        self.gm = json.loads((FIXTURES / "strategy_gamemaster.json").read_bytes())
        self.master.write_text(json.dumps(self.gm))
        pokemon_js = Path("vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text()
        self.cpms = [float(x) for x in re.search(r"var cpms = \[([^\]]+)\]", pokemon_js)[1].split(",")]
        self.species = {row["speciesId"]: row for row in self.gm["pokemon"]}
        self.catalog = {sid: {"fastMoves": row["fastMoves"], "chargedMoves": web.engine.charged_move_pool(row)}
                        for sid, row in self.species.items()}
        self.store = web.PartyBuilder(self.work)
        self.rows = [{**row, "level_override": row["level"]} for row in ROWS]
        for row in self.rows:
            row.pop("level")
            row.pop("cp")
        self.enemy = list(reversed(deepcopy(self.rows)))
        self.party = self.store.save_party({
            "name": "Practice", "members": self.rows, "opponents": self.enemy,
        })
        self.sessions = battle.BattleSessions()
        self.battles = []
        local = self.server(web.Handler)
        self.gateway = self.server(gateway.Handler)
        self.root = {"Authorization": "Bearer " + gateway.API_KEY}
        self.browser_login = BrowserLogin(gateway.API_KEY, store=CredentialStore(self.work / "auth.sqlite3"))

        patches = self.enterContext(ExitStack())
        patches.enter_context(patch.dict(os.environ, {"PVP_TEAM_BATTLE_ENABLED": "1"}))
        patches.enter_context(patch.object(web, "PARTY", self.store))
        patches.enter_context(patch.object(web, "TEAM_BATTLES", self.sessions))
        patches.enter_context(patch.object(web, "CATALOG", {"ready": True, "species": self.catalog, "presets": []}))
        patches.enter_context(patch.object(web.engine, "DATA", self.work))
        patches.enter_context(patch.object(web.engine, "game_data", return_value=(self.gm, self.cpms, self.species)))
        patches.enter_context(patch.object(gateway.backend, "BASE", "http://127.0.0.1:%d" % local.server_port))
        patches.enter_context(patch.object(gateway, "RATE_BUDGET", RateBudget()))
        patches.enter_context(patch.object(gateway, "BROWSER_LOGIN", self.browser_login))
        patches.enter_context(patch.object(gateway, "APP_ACCESS", AppAccess()))
        patches.enter_context(patch.object(battle.secrets.SystemRandom, "sample", return_value=[2, 3, 5]))
        patches.enter_context(patch.object(battle.secrets, "randbits", return_value=12))
        self.addCleanup(self.close_battles)

    def server(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join()

        self.addCleanup(stop)
        return server

    def request(self, operation, payload, headers=None, *, headers_only=False, prefix=battle.APP_PATH):
        connection = http.client.HTTPConnection(*self.gateway.server_address, timeout=20)
        try:
            body = json.dumps(payload).encode()
            # Send just the headers for pre-body rejections on Windows. Sending
            # unread bytes can reset the connection before we receive the status.
            connection.request("POST", prefix + operation,
                               None if headers_only and os.name == "nt" else body,
                               {"Content-Type": "application/json", "Content-Length": str(len(body)),
                                **(self.root if headers is None else headers)})
            response = connection.getresponse()
            body = response.read()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, json.loads(body) if body else {}
        finally:
            connection.close()

    def start(self, headers=None, **extra):
        code, state = self.request("start", {"party_id": self.party["id"], **extra}, headers)
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], headers))
        return state

    def close_battles(self):
        for battle_id, headers in self.battles:
            self.request("close", {"battle_id": battle_id}, headers)

    @staticmethod
    def reference(state):
        return {"battle_id": state["battle_id"]}

    def step_payload(self, state, action):
        return {**self.reference(state), "revision": state["revision"], "action": action}

    def step(self, state, action):
        code, next_state = self.request("step", self.step_payload(state, action))
        self.assertEqual(code, 200, next_state)
        return next_state

    @staticmethod
    def _snapshot_revision(state):
        return {"battle_id": state["battle_id"], "revision": state["revision"]}

    @staticmethod
    def _snapshot_lead(state):
        return state["observation"]["opponent"]["active_species"]

    def _snapshot_synthetic_saved(self):
        return self.store.save_party({"name": "Probe old private three", "members": self.enemy[:3]})

    def _paired(self):
        return {"quick_three": True, "ruleset_id": battle.RULESET,
                "policy": "native-standard-both-v1",
                "candidates": [{"id": "A", "members": [self.rows[i] for i in (0, 4, 5)]},
                               {"id": "B", "members": [self.rows[i] for i in (1, 4, 5)]}],
                "cases": [{"id": "X", "members": [self.rows[i] for i in (1, 3, 2)]},
                          {"id": "Y", "members": [self.rows[i] for i in (3, 1, 2)]}]}

    def test_same_authenticated_path_contrast_rejects_expansion_and_uncertified_data(self):
        from pvpoke_party_opponent_contrast import MODE
        op = battle.CONTINUITY_OPERATION
        request = {"quick_three": True, "ruleset_id": battle.RULESET, "mode": MODE,"contrast":"built_in"}
        self.assertEqual(self.request(op, request, headers={}, headers_only=True)[0], 401)
        self.assertEqual(self.request(op, request, headers={**self.root, "Origin":"https://evil.example"}, headers_only=True)[0],403)
        self.assertEqual(self.request(op, {**request,"seed":31})[0],400)
        self.assertEqual(self.request(op, {**request,"own_members":self.rows[:3]})[0],400)
        self.assertEqual(self.request(op, {**request,"contrast":"selected","own_members":self.rows,
                                           "opponent_members":self.rows[:3]})[0],400)
        self.assertEqual(self.request(op, {**request,"ruleset_id":"mega-cup"})[0],422)
        with patch.object(web,"try_reserve_compute",return_value=None):
            self.assertEqual(self.request(op,request)[0],409)
        code,out = self.request(op,request)
        self.assertEqual(code,200)
        self.assertEqual(out,{"comparison":"same_prefix_one_opponent_move","contrast":"built_in",
                              "mode":MODE,"ruleset_id":battle.RULESET,
                              "status":"uncomputed","reason":"version_mismatch"})
        self.assertIsNone(web.COMPUTE_OWNER)

    def test_fixed_wait_comparison_existing_scope_and_uncomputed(self):
        from pvpoke_party_deliberate_wait import PRESET
        op = battle.CONTINUITY_OPERATION
        payload = {"quick_three": True, "ruleset_id": battle.RULESET, "wait_comparison": PRESET}
        self.assertEqual(self.request(op,payload,headers={})[0],401)
        self.assertEqual(self.request(op,{**payload,"seed":31})[0],400)
        self.assertEqual(self.request(op,{**payload,"ruleset_id":"mega-cup"})[0],422)
        with patch.object(web,"try_reserve_compute",return_value=None):
            self.assertEqual(self.request(op,payload)[0],409)
        self.assertEqual(self.request(op,payload),(200,{"sample_id":PRESET,
            "source":"fixed_synthetic_example","status":"uncomputed","reason":"version_mismatch"}))
        self.assertIsNone(web.COMPUTE_OWNER)

    @unittest.skipUnless(os.environ.get("TASK54_APPROVED_DATA_DIR"), "opt-in exact pinned GameMaster")
    def test_fixed_wait_through_gateway_compares_same_turn_without_saving(self):
        from pvpoke_party_deliberate_wait import PRESET
        pin = Path(os.environ["TASK54_APPROVED_DATA_DIR"]).resolve()
        gm = json.loads((pin/"gamemaster.json").read_bytes())
        files_before = sorted(path.name for path in self.work.iterdir())
        payload = {"quick_three": True, "ruleset_id": battle.RULESET, "wait_comparison": PRESET}
        with patch.object(web.engine,"DATA",pin), patch.object(web.engine,"game_data",
                return_value=(gm,self.cpms,self.species)):
            status, result = self.request(battle.CONTINUITY_OPERATION,payload)
        self.assertEqual(status,200)
        self.assertEqual(result["status"],"verified_comparison",result)
        stayed, moved = result["wait"]["at_comparison"], result["switch"]["at_comparison"]
        self.assertEqual((stayed["turn"],moved["turn"],stayed["elapsed_ms"],moved["elapsed_ms"]),
                         (41,41,77000,77000))
        self.assertEqual((stayed["lead"]["hp"],moved["lead"]["hp"]),(0,9))
        self.assertEqual((stayed["switch_clock_ms"],moved["switch_clock_ms"]),(0,43000))
        self.assertEqual(set(result),{"sample_id","source","status","opening","wait","switch","limits"})
        # Bounded subprocess timeout is uncomputed, not a loss or a stale result.
        from subprocess import TimeoutExpired
        with patch.object(web.engine,"DATA",pin), patch.object(web.engine,"game_data",
                return_value=(gm,self.cpms,self.species)), patch(
                "pvpoke_party_deliberate_wait.subprocess.run", side_effect=TimeoutExpired("node",5)):
            code, timed_out = self.request(battle.CONTINUITY_OPERATION,payload)
        self.assertEqual((code,timed_out),(200,{"sample_id":PRESET,"source":"fixed_synthetic_example",
                                             "status":"uncomputed","reason":"time_budget"}))

        self.assertEqual(sorted(path.name for path in self.work.iterdir()),files_before)
        self.assertIsNone(web.COMPUTE_OWNER)

    @unittest.skipUnless(os.environ.get("TASK34_APPROVED_DATA_DIR"),"opt-in exact pinned GameMaster")
    def test_opponent_move_contrast_from_selected_and_fixed_and_real_timeout(self):
        from pvpoke_party_opponent_contrast import MODE
        from pvpoke_mega import load_cpms
        pin=Path(os.environ["TASK34_APPROVED_DATA_DIR"]).resolve()
        gm=json.loads((pin/"gamemaster.json").read_bytes())
        species={row["speciesId"]:row for row in gm["pokemon"]}
        catalog={sid:{"fastMoves":row["fastMoves"],"chargedMoves":web.engine.charged_move_pool(row)}
                 for sid,row in species.items()}
        cpms=load_cpms(str(pin/"Pokemon.js"))
        def card(s,f,m,n,lv):
            return dict(species=s,fast=f,charged1=m,charged2=n,atk=0,hp=15,level_override=lv,**{"def":15})
        own=[card("quagsire","MUD_SHOT","AQUA_TAIL","STONE_EDGE",28.5),
             card("skarmory","STEEL_WING","SKY_ATTACK","BRAVE_BIRD",27),
             card("wigglytuff","CHARM","ICY_WIND","SWIFT",29.5)]
        foe=[card("fearow","PECK","DRILL_PECK","DRILL_RUN",28),
             card("clodsire","POISON_STING","STONE_EDGE","EARTHQUAKE",30),
             card("azumarill","BUBBLE","ICE_BEAM","PLAY_ROUGH",45.5)]
        before=self.store.get_party(self.party["id"])
        fixed={"quick_three":True,"ruleset_id":battle.RULESET,"mode":MODE,"contrast":"built_in"}
        selected={**fixed,"contrast":"selected","own_members":own,"opponent_members":foe}
        op=battle.CONTINUITY_OPERATION
        with patch.object(web.engine,"DATA",pin), \
             patch.object(web.engine,"game_data",return_value=(gm,cpms,species)), \
             patch.object(web,"CATALOG",{"ready":True,"species":catalog}):
            a,example=self.request(op,fixed,headers=self.root)
            b,current=self.request(op,selected,headers=self.root)
            cc,timed=self.request(op,{**selected,"own_members":[foe[1],*own[1:]]},headers=self.root)
            invalid,unused=self.request(op,{**selected,"own_members":[own[0]]*3},headers=self.root)
        self.assertEqual((a,b,cc,invalid),(200,200,200,422))
        self.assertEqual(self.store.get_party(self.party["id"]),before)
        self.assertNotEqual(example["condition_key"],current["condition_key"])
        self.assertNotEqual(timed["condition_key"],current["condition_key"])
        for reply in (example,current):
            self.assertEqual(reply["status"],"verified_comparison")
            self.assertEqual((reply["fork"]["turn"],reply["fork"]["decisions_before"],reply["fork"]["before"]["hp"]),(35,38,72))
            self.assertEqual(reply["original"]["resolved_move"],"DRILL_PECK")
            self.assertEqual(reply["variant"]["resolved_move"],"DRILL_RUN")
            self.assertEqual((reply["original"]["own_after"]["hp"],reply["variant"]["own_after"]["hp"]),(9,20))
            self.assertEqual((reply["original"]["outcome"],reply["variant"]["outcome"]),("opponent_ko_win",)*2)
            for hidden in ("opponent_team","opponent_hp","opponent_energy","seed","privateReplay","win_probability","rank"):
                self.assertNotIn(json.dumps(hidden)+":",json.dumps(reply))
        self.assertEqual((timed["status"],timed["reason"]),("uncomputed","native_timeout"))
        for key in ("result","outcome","original","variant","rank","fork"):
            self.assertNotIn(key,timed)
        self.assertIsNone(web.COMPUTE_OWNER)

    def test_paired_switch_catch_ordinary_ci_runs_native_observer(self):
        import subprocess
        from pvpoke_child_env import child_environment
        # The container mounts test files at /tests but imports the runtime from /app.
        tests = Path(__file__).resolve().parent
        root = Path(battle.__file__).resolve().parent
        result = subprocess.run(
            ["node", "--test", str(tests / "switch_catch_observer.test.cjs")],
            cwd=root, env=child_environment({"PVP_PVPOKE_SOURCE": str(root / "vendor/pvpoke"),
                                             "PVP_TEST_APP_ROOT": str(root)}),
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertRegex(result.stdout, r"(?m)^.*pass 26$")
        self.assertRegex(result.stdout, r"(?m)^.*skipped 0$")

    def test_paired_native_same_conditions_one_member_difference_and_policy(self):
        request = self._paired()
        with patch.dict(os.environ, {"PVP_TEAM_BATTLE_ENABLED": "1"}):
            status, result = self.request(battle.CONTINUITY_OPERATION, request)
            self.assertEqual(status, 200, result)
            self.assertEqual(result["counts"], {"requested": 4, "completed": 3, "uncomputed": 1})
            r = result["rows"]
            self.assertEqual([(x["candidate_id"], x["case_id"]) for x in r],
                             [("A", "X"), ("A", "Y"), ("B", "X"), ("B", "Y")])
            for row in r:
                if row["candidate_id"] == "B" and row["case_id"] == "X":
                    self.assertEqual((row["status"], row["reason"]), ("uncomputed", "timeout"))
                    self.assertNotIn("outcome", row)
                    self.assertEqual(row["elapsed_ms"], 240000)
                else:
                    self.assertEqual(row["status"], "completed")
                    self.assertIn(row["outcome"], ("self_ko_win", "opponent_ko_win", "simultaneous_ko"))
                initial = row["opening"]
                self.assertTrue(all(m["hp"] == m["max_hp"] and m["energy"] == 0
                                    for m in initial["own"]["slots"]))
                self.assertEqual(initial["own"]["shields"], 2)
                self.assertEqual(initial["own"]["switch_clock_ms"], 0)
                self.assertIsNone(row["alternate_action"])
                ko = row["first_ko"]
                self.assertTrue(ko["events"])
                self.assertTrue(any(k["side"] == "opponent" and ko["after"]["opponent"]["fainted"] or
                                    k["side"] == "self" and any(m["species"] == k["species"] and m["hp"] == 0
                                                               for m in ko["after"]["own"]["slots"])
                                    for k in ko["events"]))
                replacement = row["first_replacement"]
                self.assertGreater(replacement["event"]["seq"], ko["events"][0]["seq"])
                # A forced replacement is not a new match: no Pokémon regains life,
                # no shield/energy falls back to a fabricated fresh opening.
                before, after = replacement["before"]["own"], replacement["after"]["own"]
                self.assertEqual(before["shields"], after["shields"])
                self.assertEqual([(m["hp"],m["energy"],m["buffs"]) for m in before["slots"]],
                                 [(m["hp"],m["energy"],m["buffs"]) for m in after["slots"]])
                self.assertEqual(replacement["before"]["elapsed_ms"], replacement["after"]["elapsed_ms"])
                switch = row["first_voluntary_switch"]
                if switch:
                    self.assertNotEqual(switch["before"]["own"]["active_slot"], switch["after"]["own"]["active_slot"])
                    self.assertGreater(switch["after"]["own"]["switch_clock_ms"], 0)
                self.assertIn("shield_trade", row["evidence"])
                self.assertIn("first_unshielded_charge", row["evidence"])
                progress = row["evidence"].get("post_replacement_hp_drop")
                if progress:
                    self.assertGreater(progress["seq"], replacement["event"]["seq"])
                    self.assertGreater(progress["bucket_before"], progress["bucket_after"])
                    self.assertEqual(progress["target"], replacement["after"]["opponent"]["species"])
                    self.assertNotIn("exact_damage", progress)
                for known in (initial, ko["before"], ko["after"], replacement["before"], replacement["after"]):
                    self.assertEqual(set(known["opponent"]), {"species", "hp_bucket_5pct", "fainted", "shields"})
            self.assertTrue(any(row["evidence"].get("post_replacement_hp_drop", {}).get("target_kind") ==
                                "next_opponent" for row in r))
            farm = r[2]["evidence"]["farm_down_finish"]
            self.assertEqual((farm["species"],farm["target"],farm["move"],farm["turn"],farm["faint_turn"],
                              farm["retained_energy"]), ("skarmory","fearow","STEEL_WING",112,113,10))
            self.assertTrue(all("switch_catch" not in row["evidence"] and
                                "let_faint_then_replace" not in row["evidence"] for row in r))
            self.assertEqual(r[0]["opening"]["opponent"], r[2]["opening"]["opponent"])
            self.assertEqual(r[1]["opening"]["opponent"], r[3]["opening"]["opponent"])
            self.assertNotEqual(r[0]["opening"]["own"]["slots"][0], r[2]["opening"]["own"]["slots"][0])
            self.assertEqual(r[0]["opening"]["own"]["slots"][1:], r[2]["opening"]["own"]["slots"][1:])
            cookie_name = self.browser_login.COOKIE_NAME
            cookie = SimpleCookie(self.browser_login.issue(secure=False))[cookie_name].value
            self.assertEqual(self.request(battle.CONTINUITY_OPERATION, request,
                                          {"Cookie": f"{cookie_name}={cookie}"}), (200, result))
            changed = {**request, "policy": "native-self-hold-first-charge-once-v1"}
            status, alternative = self.request(battle.CONTINUITY_OPERATION, changed)
            self.assertEqual(status, 200, alternative)
            self.assertEqual(alternative["counts"]["requested"], 4)
            self.assertGreaterEqual(alternative["counts"]["completed"], 1)
            self.assertEqual(alternative["counts"]["completed"] + alternative["counts"]["uncomputed"], 4)
            self.assertNotEqual(alternative["condition_key"], result["condition_key"])
            self.assertEqual([x["opening"] for x in alternative["rows"]], [x["opening"] for x in r])
            for row in alternative["rows"]:
                self.assertTrue(row["alternate_action"]["available"].startswith("charge_"))
                self.assertEqual(row["alternate_action"]["chosen"], "fast")
            for bad_key in ("opponent_team", "seed", "combatant_id", "gamemasterPath", "battle_id",
                            "scope", "record_owner", "privateReplay", "advantaged", "probability_value"):
                self.assertNotIn(f'"{bad_key}":', json.dumps(result, separators=(",", ":")))
        self.assertEqual(self.sessions._sessions, {})
        self.assertEqual(self.store.get_party(self.party["id"])["revision"], self.party["revision"])

    def test_selection_roles_requires_authenticated_origin_and_bound_reference(self):
        op = "selection-roles"
        request = {"quick_three": True, "role_ref": "unissued"}
        self.assertEqual(self.request(op, request, headers={}, headers_only=True)[0], 401)
        self.assertEqual(self.request(op, request, headers={**self.root, "Origin": "https://evil.example"},
                                      headers_only=True)[0], 403)
        self.assertEqual(self.request(op, request)[0], 409)
        self.assertEqual(self.request("start", request)[0], 409)
        self.assertEqual(self.request(op, {"seed": 1})[0], 422)
        self.assertIsNone(web.COMPUTE_OWNER)

    def test_selection_roles_same_cookie_only_and_worker_restart(self):
        import pvpoke_tournament_roles as roles
        op = "selection-roles"
        def login():
            return {"Cookie": self.browser_login.issue(secure=False).split(";", 1)[0]}
        first, second = login(), login()
        payload = dict(own=self.rows, enemy=[{k:r[k] for k in roles.MOVE_KEYS} for r in self.enemy],
                       side="own", base=[0,1,2], observed=[0,1], lead=0, ruleset=battle.RULESET)
        with patch.object(roles, "_OPENINGS", {}):
            code, result = self.request(op, payload, first)
            self.assertEqual(code, 200, result.get("error"))
            self.assertEqual(result["info"]["consistent"], 4)
            packet = next(c["practice"] for row in result["rows"] for c in row["cells"] if "practice" in c)
            self.assertEqual(self.request(op, packet, first)[0], 200)
            for operation in (op, "start"):
                self.assertEqual(self.request(operation, packet, second)[0], 409)
                self.assertEqual(self.request(operation, packet, self.root)[0], 409)
                self.assertEqual(self.request(operation, dict(packet, seed=17), first)[0], 409)
            self.assertFalse(self.sessions._sessions)
            code, state = self.request("start", packet, first)
            self.assertEqual(code, 200, state.get("error"))
            self.battles.append((state["battle_id"], first))
            self.assertEqual(self.sessions._sessions[state["battle_id"]].seed, roles.dynamic.paired.SEED)
            roles._OPENINGS.clear()
            self.assertEqual(self.request(op, packet, first)[0], 409)
            self.assertEqual(self.request("start", packet, first)[0], 409)
            self.assertEqual(len(self.sessions._sessions), 1)
            self.assertIsNone(web.COMPUTE_OWNER)

    def test_selection_roles_switch_uses_only_the_private_verified_lineups(self):
        import pvpoke_tournament_roles as roles
        owner = {"Cookie": self.browser_login.issue(secure=False).split(";", 1)[0]}
        other = {"Cookie": self.browser_login.issue(secure=False).split(";", 1)[0]}
        self.enterContext(patch.object(roles, "_OPENINGS", {}))
        self.enterContext(patch.dict(os.environ, {web.b05.ENABLE: "1", "PVP_TACTICAL_B06_ENABLED": "1"}))
        code, comparison = self.request("selection-roles", dict(
            own=self.rows, enemy=[{k:r[k] for k in roles.MOVE_KEYS} for r in self.enemy],
            side="own", base=[0,1,2], observed=[0,1], lead=0, ruleset=battle.RULESET), owner)
        self.assertEqual(code, 200, comparison.get("error"))
        packet = next(c["practice"] for row in comparison["rows"] if row["kind"] == "replace"
                      for c in row["cells"] if "practice" in c)
        payload = {k:v for k,v in packet.items() if k != "quick_three"}
        payload["stage"] = web.b05.STAGES[1]
        start = dict(payload, tactical_problem=web.b05.SELECTED_STAGE)
        for op, data in (("start", start), (web.b06.OPERATION, payload)):
            self.assertEqual(self.request(op, data, other)[0], 409)
            self.assertEqual(self.request(op, dict(data, seed=1), owner)[0], 400)
            tampered = deepcopy(data)
            tampered["opponent_members"].reverse()
            self.assertEqual(self.request(op, tampered, owner)[0], 409)
            with patch.dict(os.environ, {web.b05.ENABLE:"0"}):
                self.assertEqual(self.request(op, data, owner)[0], 404)
        with patch.object(web.b06, "compare", return_value={"status":"test"}) as compare:
            self.assertEqual(self.request(web.b06.OPERATION, payload, owner)[0], 200)
            actual = compare.call_args.kwargs["selected"]
            self.assertNotIn("role_ref", actual)
            for side in ("own_members", "opponent_members"):
                self.assertEqual([{k:r[k] for k in roles.MOVE_KEYS} for r in actual[side]], packet[side])
                for public, private in zip(packet[side], actual[side]):
                    self.assertEqual(set(public), set(roles.MOVE_KEYS))
                    self.assertEqual(set(private), set(roles.MOVE_KEYS) | {"atk","def","hp","level_override"})
        with patch.object(web.b05, "start", return_value={"status":"test"}) as begin:
            self.assertEqual(self.request("start", start, owner)[0], 200)
            self.assertEqual(begin.call_args.args[2], dict(actual, tactical_problem=web.b05.SELECTED_STAGE))
            roles._OPENINGS.clear()
            self.assertEqual(self.request("start", start, owner)[0], 409)
            self.assertEqual(begin.call_count, 1)
        self.assertFalse(self.sessions._sessions)
        self.assertIsNone(web.COMPUTE_OWNER)

    def test_paired_gateway_auth_origin_limits_disabled_and_fail_closed(self):
        request = self._paired()
        op = battle.CONTINUITY_OPERATION
        with patch.dict(os.environ, {"PVP_TEAM_BATTLE_ENABLED": "0"}):
            self.assertEqual(self.request(op, request)[0], 503)
        with patch.dict(os.environ, {"PVP_TEAM_BATTLE_ENABLED": "1"}):
            self.assertEqual(self.request(op, request, headers={}, headers_only=True)[0], 401)
            self.assertEqual(self.request(op, request, headers={**self.root, "Origin":"https://evil.example"}, headers_only=True)[0], 403)
            self.assertEqual(self.request(op, {**request, "seed": 1})[0], 400)
            self.assertEqual(self.request(op, {**request, "oversize": "a"*16385}, headers_only=True)[0], 413)
            self.assertEqual(self.request(op, {**request, "ruleset_id": "mega-cup"})[0], 422)
            self.assertEqual(self.request(op, {**request, "candidates":[{
                **request["candidates"][0], "members": [request["candidates"][0]["members"][0]]*3
            }, request["candidates"][1]]})[0], 422)
            with patch.object(web, "try_reserve_compute", return_value=None):
                self.assertEqual(self.request(op, request)[0], 409)
            from subprocess import TimeoutExpired
            import pvpoke_party_continuity as continuity
            staged = []
            def time_out(*args, **kwargs):
                data = json.loads(kwargs["input"])
                filename = Path(data["gamemasterPath"])
                self.assertEqual(sha256(filename.read_bytes()).hexdigest(), data["expectedSha256"])
                self.assertEqual(len(data["candidates"]), 2)
                self.assertEqual(kwargs["timeout"], continuity.MAX_RUN_SECONDS)
                self.assertNotIn("PVP_MCP_API_KEY", kwargs["env"])
                staged.append(filename)
                raise TimeoutExpired(args[0], kwargs["timeout"])
            with patch.object(continuity.subprocess, "run", side_effect=time_out):
                status, result = self.request(op, request)
            self.assertEqual(status, 200, result)
            self.assertEqual(result["counts"], {"requested": 4, "completed": 0, "uncomputed": 4}, result)
            self.assertTrue(all(row["reason"] == "time_budget" and "outcome" not in row for row in result["rows"]))
            self.assertEqual(len(staged), 1)
            self.assertFalse(staged[0].parent.exists())
            self.assertIsNone(web.COMPUTE_OWNER)
            with patch.object(gateway, "RATE_BUDGET", RateBudget()):
                for _ in range(12):
                    self.assertEqual(self.request(op, {**request, "seed": 1})[0], 400)
                self.assertEqual(self.request(op, request)[0], 429)
            self.assertEqual(self.sessions._sessions, {})

    def _snapshot_start_quick(self, saved):
        code, result = self.request("start", {"quick_three": True, "own_members": self.rows[:3],
             "opponent_saved": {k: saved[k] for k in ("id", "revision")}})
        if code == 200:
            self.battles.append((result["battle_id"], None))
        return code, result

    def _snapshot_close_quick(self, state):
        self.assertEqual(self.request("close", self.reference(state))[0], 200)
        self.battles.remove((state["battle_id"], None))

    def _snapshot_private_mask(self, state, saved):
        line=json.dumps(state)
        for field in ("opponent_team", "seed", "handoff", "gamemaster_path", "opponent_public_six",
                      "game_data_sha256", "master_files", "quick_game_master"):
            self.assertNotIn('"'+field+'"', line)
        self.assertNotIn("Probe old private three", line)
        self.assertNotIn("Probe edited private three", line)
        self.assertNotIn(saved["id"], line)
        if state.get("revision",3) < 3 and state.get("observation"):
            self.assertEqual(len(state["observation"]["opponent"]["revealed"]), 1)

    def _snapshot_native_rollout(self, start):
        state=start
        actions=[]
        for _ in range(180):
            if state["status"]!="battle": break
            move=action_for(state["observation"])
            state=self.step(state,move)
            actions.append(move)
        self.assertEqual(state["status"],"terminated",state)
        return state, actions

    def _snapshot_alter_fixture(self):
        old_bytes=self.master.read_bytes()
        new = deepcopy(self.gm)
        row = next(x for x in new["moves"] if x["moveId"]=="CHARM")
        original=row["power"]; row["power"]=120
        self.assertNotEqual(original,120)
        staged=self.master.with_suffix(".next")
        staged.write_text(json.dumps(new))
        staged.replace(self.master)
        return old_bytes, self.master.read_bytes()

    def _snapshot_follow_opening(self,state, steps=6):
        states=[]
        for _ in range(steps):
            if state["status"]!="battle": break
            action="fast" if "fast" in state["observation"]["legal_actions"] else action_for(state["observation"])
            state=self.step(state,action)
            states.append(state)
        return states

    def test_quick_snapshot_saved_change_old_session_restarts_old_version(self):
        saved=self._snapshot_synthetic_saved()
        code, initial=self._snapshot_start_quick(saved)
        self.assertEqual(code,200,initial)
        self.assertEqual(self._snapshot_lead(initial),"wigglytuff")
        first=self.step(initial,"wait")
        new=self.store.save_party({**saved,"name":"Probe edited private three","members":self.rows[:3]})
        self.assertEqual(new["revision"],saved["revision"]+1)
        before=self.store.path.read_bytes()
        with patch.object(self.store, "get_party", side_effect=AssertionError("restart re-read opponent party")):
            code, restarted=self.request("restart",self._snapshot_revision(first))
        self.assertEqual(code,200,restarted)
        self.assertEqual(restarted["observation"],initial["observation"])
        self.assertEqual(self._snapshot_lead(restarted),"wigglytuff")
        self.assertEqual(self.step(restarted,"wait")["observation"],first["observation"])
        self.assertEqual(self.request("step",self.step_payload(first,"wait"))[0],409)
        self._snapshot_private_mask(initial,saved)
        self._snapshot_private_mask(restarted,saved)
        self.assertEqual(self._snapshot_start_quick(saved)[0],409)
        code, opened=self._snapshot_start_quick(new)
        self.assertEqual(code,200,opened)
        self.assertEqual(self._snapshot_lead(opened),"quagsire")
        self._snapshot_private_mask(opened,new)
        self.assertEqual(self.store.path.read_bytes(),before)

    def test_quick_snapshot_pinned_restart_rematch_and_review(self):
        saved=self._snapshot_synthetic_saved()
        before=self.store.path.read_bytes()
        code, opening=self._snapshot_start_quick(saved)
        self.assertEqual(code,200,opening)
        session=self.sessions._sessions[opening["battle_id"]]
        path=session.environment._gamemaster
        self.assertNotEqual(path,self.master)
        self.assertEqual(json.loads(path.read_bytes()),self.gm)
        if os.name == "nt":
            self.assertEqual(path.stat().st_mode & 0o222, 0)  # Windows read-only attribute
        else:
            self.assertEqual(path.stat().st_mode & 0o777,0o400)
            self.assertEqual(path.parent.stat().st_mode & 0o777,0o700)
        first=self._snapshot_follow_opening(opening)
        self.assertTrue(first)
        self._snapshot_alter_fixture()
        self.assertNotEqual(json.loads(path.read_bytes()),json.loads(self.master.read_bytes()))
        result, restarted=self.request("restart",self._snapshot_revision(first[-1]))
        self.assertEqual(result,200,restarted)
        self.assertEqual(restarted["observation"],opening["observation"])
        self.assertEqual(self._snapshot_follow_opening(restarted)[-1]["observation"],first[-1]["observation"])
        result, restarted=self.request("restart",self._snapshot_revision(
            self.request("state",self.reference(opening))[1]))
        self.assertEqual(result,200,restarted)
        terminal,actions=self._snapshot_native_rollout(restarted)
        status, reviewed=self.request("review",self._snapshot_revision(terminal))
        self.assertEqual(status,200,reviewed)
        self.assertEqual(reviewed["status"],"complete",reviewed)
        self._snapshot_private_mask(reviewed,saved)
        self._snapshot_private_mask(opening,saved)
        result, rematched=self.request("rematch",self._snapshot_revision(terminal))
        self.assertEqual(result,200,rematched)
        self.assertEqual(rematched["observation"],opening["observation"])
        pin_digest = sha256(path.read_bytes()).hexdigest()
        self.assertEqual(session.environment.private_replay()["game_data_sha256"], pin_digest)
        repeated,again=self._snapshot_native_rollout(rematched)
        self.assertEqual(again,actions)
        self.assertEqual(repeated["result"],terminal["result"])
        review_code, replay_review = self.request("review", self._snapshot_revision(repeated))
        self.assertEqual((review_code, replay_review), (200, reviewed))
        for public in (opening, *first, restarted, terminal, reviewed, rematched, repeated, replay_review):
            with self.subTest(status=public.get("status"), revision=public.get("revision")):
                self._snapshot_private_mask(public, saved)
                wire = json.dumps(public)
                self.assertNotIn(str(path), wire)
                self.assertNotIn(pin_digest, wire)
        self.assertEqual(self.store.path.read_bytes(),before)
        self.assertTrue(path.is_file())
        self._snapshot_close_quick(repeated)
        self.assertFalse(path.parent.exists())

    def test_quick_snapshot_capacity_then_expiry_and_no_private_file_in_response(self):
        self.sessions._capacity=1
        saved=self._snapshot_synthetic_saved()
        with patch.object(battle,"stage_fixed_gamemaster",wraps=battle.stage_fixed_gamemaster) as stage:
            code, state=self._snapshot_start_quick(saved)
            self.assertEqual(code,200,state)
            sess=self.sessions._sessions[state["battle_id"]]
            pinned=sess.environment._gamemaster
            self.assertEqual(stage.call_count,1)
            self.assertLessEqual(pinned.stat().st_size,battle.MAX_QUICK_GAMEMASTER_BYTES)
            self.assertNotIn(str(pinned),json.dumps(state))
            self.assertEqual(self._snapshot_start_quick(saved)[0],503)
            self.assertEqual(stage.call_count,1)
            self.assertEqual(len(self.sessions._sessions),1)
            # Credential differs from initial bearer and cannot close the old session.
            cookie=self.browser_login.issue().split(";",1)[0]
            self.assertEqual(self.request("close",self.reference(state),{"Cookie":cookie})[0],404)
            self.assertTrue(pinned.is_file())
            sess.expires_at=0
            self.sessions._expire(state["battle_id"],sess)
            self.battles.remove((state["battle_id"],None))
            self.assertFalse(pinned.parent.exists())
            self.assertEqual(self.request("state",self.reference(state))[0],404)

    def test_quick_snapshot_max_size_rejection_before_staging(self):
        saved=self._snapshot_synthetic_saved()
        with patch.object(battle,"stage_fixed_gamemaster",wraps=battle.stage_fixed_gamemaster) as stage:
            with patch.object(battle,"MAX_QUICK_GAMEMASTER_BYTES",1024):
                self.assertGreater(len(json.dumps(self.gm).encode()),1024)
                self.assertEqual(self._snapshot_start_quick(saved)[0],503)
            stage.assert_not_called()
            self.assertEqual(len(self.sessions._sessions),0)
        cap=battle.MAX_QUICK_GAMEMASTER_BYTES
        # Prove exact cap with valid JSON representation, and one extra UTF-8 byte.
        allowance=cap-len(battle.quick_gamemaster_bytes({"fill":""}))
        self.assertEqual(len(battle.quick_gamemaster_bytes({"fill":"a"*allowance})),cap)
        with self.assertRaises(battle.BattleRequestError):
            battle.quick_gamemaster_bytes({"fill":"a"*(allowance+1)})

    def test_quick_snapshot_initial_worker_failure_releases_only_staged_file(self):
        saved=self._snapshot_synthetic_saved()
        stages=[]
        real=battle.stage_fixed_gamemaster
        @contextmanager
        def observe_stage(*args,**kw):
            with real(*args,**kw) as path:
                stages.append(path)
                yield path
        with patch.object(battle,"stage_fixed_gamemaster",observe_stage), \
             patch.object(battle.QuickPracticeEnvironment,"reset",side_effect=RuntimeError("synthetic start failure")), \
             patch.object(battle.QuickPracticeEnvironment,"close",autospec=True) as closed:
            self.assertEqual(self._snapshot_start_quick(saved)[0],503)
            self.assertEqual(closed.call_count,1)
        self.assertEqual(len(stages),1)
        self.assertFalse(stages[0].parent.exists())
        self.assertFalse(self.sessions._sessions)

    def test_quick_snapshot_fresh_worker_restart_failure_keeps_old_pin_and_battle(self):
        saved=self._snapshot_synthetic_saved()
        code, first=self._snapshot_start_quick(saved)
        self.assertEqual(code,200,first)
        old=self.sessions._sessions[first["battle_id"]].environment
        pinned=old._gamemaster
        running=self.step(first,"wait")
        actual_close=battle.QuickPracticeEnvironment.close
        closed=[]
        def tracked_close(worker):
            closed.append(worker)
            return actual_close(worker)
        with patch.object(battle.QuickPracticeEnvironment,"reset",side_effect=RuntimeError("synthetic restart failure")), \
             patch.object(battle.QuickPracticeEnvironment,"close",new=tracked_close):
            result, report=self.request("restart",self._snapshot_revision(running))
        self.assertEqual(result,503,report)
        self.assertEqual(len(closed),1)
        self.assertIsNot(closed[0],old)
        self.assertEqual(closed[0]._gamemaster,pinned)
        self.assertTrue(pinned.is_file())
        self.assertIs(self.sessions._sessions[first["battle_id"]].environment,old)
        self.assertEqual(self.request("state",self.reference(running)),(200,running))
        next_state=self.step(running,action_for(running["observation"]))
        self.assertEqual(next_state["revision"],running["revision"]+1)
        self._snapshot_close_quick(next_state)
        self.assertFalse(pinned.parent.exists())

    def test_quick_snapshot_roster_and_first_native_start_use_one_snapshot_during_source_swap(self):
        saved=self._snapshot_synthetic_saved()
        initial=deepcopy(self.gm)
        seen=[]
        setup=battle.setup_quick_rosters
        def change_source_after_old_roster_accepted(*args,**kw):
            result=setup(*args,**kw)
            self.assertEqual(kw["species"]["wigglytuff"],next(
                row for row in initial["pokemon"] if row["speciesId"]=="wigglytuff"))
            seen.append(self._snapshot_alter_fixture())
            return result
        with patch.object(battle,"setup_quick_rosters",side_effect=change_source_after_old_roster_accepted):
            code, state=self._snapshot_start_quick(saved)
        self.assertEqual(code,200,state)
        self.assertEqual(len(seen),1)
        self.assertNotEqual(*seen[0])
        session=self.sessions._sessions[state["battle_id"]]
        raw=session.environment._gamemaster.read_bytes()
        pinned=json.loads(raw)
        self.assertEqual(pinned,initial)
        self.assertEqual(list(pinned),list(initial))
        self.assertEqual([r["moveId"] for r in pinned["moves"]],[r["moveId"] for r in initial["moves"]])
        self.assertEqual([r["speciesId"] for r in pinned["pokemon"]],[r["speciesId"] for r in initial["pokemon"]])
        self.assertNotEqual(raw,seen[0][0])  # Compact trusted serialization, not raw-file identity.
        native=session.environment.private_replay()
        self.assertEqual(native["game_data_sha256"],sha256(raw).hexdigest())
        self.assertNotIn(native["game_data_sha256"],json.dumps(state))

    def test_quick_snapshot_serializer_retains_order_and_number_semantics(self):
        import subprocess
        gm={"second":[0.1,-0.0,1.0,9007199254740991],"first":{"finite":1.005}}
        raw=battle.quick_gamemaster_bytes(gm)
        verified=subprocess.check_output(["node","-e", """
          const g=JSON.parse(require('node:fs').readFileSync(0,'utf8')); if(Object.keys(g).join()!=='second,first'||
          g.second[0]!==0.1||!Object.is(g.second[1],-0)||g.second[2]!==1.0||
          g.second[3]!==Number.MAX_SAFE_INTEGER||g.first.finite!==1.005)process.exit(1);"""],input=raw)
        self.assertEqual(verified,b"")

    def test_quick_snapshot_global_two_session_bound(self):
        saved=self._snapshot_synthetic_saved()
        self.assertEqual(self.sessions._capacity,2)
        pins=[]
        for _ in range(2):
            code,state=self._snapshot_start_quick(saved)
            self.assertEqual(code,200,state)
            pins.append(self.sessions._sessions[state["battle_id"]].environment._gamemaster)
        self.assertEqual(len(set(pins)),2)
        self.assertLessEqual(sum(p.stat().st_size for p in pins),2*battle.MAX_QUICK_GAMEMASTER_BYTES)
        with patch.object(battle,"stage_fixed_gamemaster",side_effect=AssertionError("capacity attempted to stage")), \
             patch.object(battle,"quick_gamemaster_bytes",side_effect=AssertionError("capacity attempted to encode")):
            self.assertEqual(self._snapshot_start_quick(saved)[0],503)

    def test_quick_snapshot_temporary_write_failure_releases_directory_and_no_session(self):
        saved=self._snapshot_synthetic_saved()
        write=Path.write_bytes
        attempted=[]
        def fault(path,content):
            if path.parent.name.startswith("pokemoniv-quick-three-") and path.name=="gamemaster.json":
                attempted.append(path)
                write(path,content[:11])  # partial disk write, before completing snapshot
                raise OSError("synthetic snapshot disk error")
            return write(path,content)
        with patch.object(Path,"write_bytes",fault):
            self.assertEqual(self._snapshot_start_quick(saved)[0],503)
        self.assertEqual(len(attempted),1)
        self.assertFalse(attempted[0].parent.exists())
        self.assertFalse(self.sessions._sessions)

    def test_quick_snapshot_missing_staged_path_cannot_fall_back_to_live_on_start(self):
        saved=self._snapshot_synthetic_saved()
        before=self.store.path.read_bytes()
        recorded=[]
        real=battle.stage_fixed_gamemaster
        @contextmanager
        def stage_but_lose_path(*args,**kw):
            with real(*args,**kw) as path:
                if os.name == "nt":
                    path.chmod(0o600)
                path.unlink()
                recorded.append(path)
                self.assertTrue(self.master.is_file())
                yield path
        with patch.object(battle,"stage_fixed_gamemaster",stage_but_lose_path):
            self.assertEqual(self._snapshot_start_quick(saved)[0],503)
        self.assertEqual(len(recorded),1)
        self.assertFalse(recorded[0].parent.exists())
        self.assertEqual(len(self.sessions._sessions),0)
        self.assertEqual(self.store.path.read_bytes(),before)

    def test_quick_snapshot_lost_pin_in_live_session_blocks_restart_without_fallback(self):
        saved=self._snapshot_synthetic_saved()
        code,state=self._snapshot_start_quick(saved)
        self.assertEqual(code,200,state)
        session=self.sessions._sessions[state["battle_id"]]
        old_worker=session.environment
        path=old_worker._gamemaster
        if os.name == "nt":
            path.chmod(0o600)
        path.unlink()
        self.assertTrue(self.master.is_file())
        self.assertEqual(self.request("restart",self._snapshot_revision(state))[0],503)
        self.assertIs(session.environment,old_worker)
        self.assertEqual(self.request("state", self.reference(state)),(200,state))
        active=self.step(state,"wait")  # Already loaded native worker still has its old data.
        self._snapshot_close_quick(active)
        self.assertFalse(path.parent.exists())

    def test_practice_page_and_navigation_follow_the_api_flag(self):
        def get(path):
            connection = http.client.HTTPConnection(*self.gateway.server_address, timeout=5)
            try:
                connection.request("GET", path)
                response = connection.getresponse()
                return response.status, response.getheader("Content-Security-Policy"), response.read()
            finally:
                connection.close()

        status, csp, document = get(battle.PAGE_PATH)
        self.assertEqual(status, 200)
        self.assertIn("script-src 'sha256-", csp)
        self.assertIn(b'id="select-three"', document)
        self.assertIn(b'href="/app/team-battle"', get("/app/party")[2])
        saved_link = b'href="/app/team-battle#saved-practice-positions"'
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", "PVP_TACTICAL_FIXED_LESSONS_ENABLED": "1"}):
            self.assertIn(saved_link, get("/app/party")[2])
            with patch.dict(os.environ, {"PVP_TEAM_BATTLE_ENABLED": "0"}):
                self.assertEqual(get(battle.PAGE_PATH)[0], 404)
                party_html = get("/app/party")[2]
                self.assertNotIn(b'href="/app/team-battle"', party_html)
                self.assertNotIn(saved_link, party_html)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertNotIn(saved_link, get("/app/party")[2])

    def test_cpu_modes_publish_six_movesets_and_keep_three_private(self):
        ranks = {row["species"]: 95 - i for i, row in enumerate(ROWS)}
        for row in ROWS:
            self.catalog[row["species"]]["default_moves"] = {key: row[key] for key in battle.MOVE_FIELDS}

        with (patch.object(battle, "load_gl_import_rankings", return_value=(ranks, {})),
              patch.object(battle.secrets, "SystemRandom", side_effect=lambda: Random(81))):
            for mode in battle.CPU_MODES:
                with self.subTest(mode=mode):
                    state = self.start(cpu_mode=mode)
                    view = state["observation"]
                    self.assertEqual(len(view["legal_actions"]), 120)
                    self.assertFalse(view["opponent_selected_three_known"])
                    self.assertEqual(len(view["opponent_public_six"]), 6)
                    for row in view["opponent_public_six"]:
                        self.assertEqual(set(row), {"species", "known_moves", "roster_clause_id"})
                        self.assertEqual(len(row["known_moves"]), 3)
                    if mode == "mirror":
                        self.assertEqual(
                            [(r["species"], r["known_moves"]) for r in view["opponent_public_six"]],
                            [(r["species"], [r[key] for key in battle.MOVE_FIELDS]) for r in view["own_six"]])
                    active = self.step(state, "4,2,0|4")["observation"]
                    self.assertEqual([row["species"] for row in active["own"]["team"]],
                                     [view["own_six"][i]["species"] for i in (4, 2, 0)])
                    self.assertEqual(len(active["opponent"]["revealed"]), 1)
                    self.assertEqual(self.request("close", self.reference(state))[0], 200)

    def test_counter_uses_public_moves_and_default_ivs_before_player_selects(self):
        ranks = {row["species"]: 95 - i for i, row in enumerate(ROWS)}
        for row in ROWS:
            self.catalog[row["species"]]["default_moves"] = {key: row[key] for key in battle.MOVE_FIELDS}
        other_rows = deepcopy(self.rows)
        other_rows[0].update(atk=15 if self.rows[0]["atk"] == 0 else 0, level_override=None)
        other = self.store.save_party({"name": "Different IV", "members": other_rows})

        def fake_simulate(_client, own_rows, opp_rows, _shield):
            return [[0] * (len(opp_rows) + 1)] + [
                [0] + [i * 100] * len(opp_rows) for i in range(len(own_rows))
            ]

        with (patch.object(battle, "load_gl_import_rankings", return_value=(ranks, {})),
              patch.object(battle.secrets, "SystemRandom", side_effect=lambda: Random(81)),
              patch.object(web.DirectMatrixClient, "simulate", autospec=True,
                           side_effect=fake_simulate) as matrix):
            previews = []
            calls_per_party = []
            for party_id, action in ((self.party["id"], "0,1,2|0"), (other["id"], "5,4,3|5")):
                before_calls = len(matrix.call_args_list)
                status, state = self.request("start", {"party_id": party_id, "cpu_mode": "counter"})
                self.assertEqual(status, 200, state)
                calls_per_party.append([c.args[1:] for c in matrix.call_args_list[before_calls:]])
                previews.append(state["observation"])
                self.assertEqual(self.step(state, action)["status"], "battle")
                self.assertEqual(self.request("close", self.reference(state))[0], 200)
            self.assertNotEqual(previews[0]["own_six"][0]["atk"], previews[1]["own_six"][0]["atk"])
            self.assertEqual(previews[0]["opponent_public_six"], previews[1]["opponent_public_six"])
            self.assertGreaterEqual(len(calls_per_party[0]), 1)
            self.assertEqual(calls_per_party[0], calls_per_party[1])
            self.assertTrue(any(c[2] in battle.EVAL_SHIELDS for c in calls_per_party[0]))
        for invalid in ("impossible", None, ["counter"]):
            self.assertEqual(self.request("start", {"party_id": self.party["id"], "cpu_mode": invalid})[0], 400)

    def test_free_rosters_work_without_saved_parties_or_mutating_storage(self):
        before = self.store.path.read_bytes()
        own_free = [
            {"species": row["species"], **{k: row[k] for k in battle.MOVE_FIELDS}}
            for row in self.rows
        ]
        opp_free = [
            {"species": row["species"], **{k: row[k] for k in battle.MOVE_FIELDS}}
            for row in self.enemy
        ]
        status, state = self.request("start", {
            "own_members": own_free,
            "opponent_members": opp_free,
            "cpu_mode": "manual",
        })
        self.assertEqual(status, 200, state)
        self.battles.append((state["battle_id"], None))
        view = state["observation"]
        self.assertEqual([r["species"] for r in view["own_six"]], [r["species"] for r in own_free])
        self.assertEqual([r["species"] for r in view["opponent_public_six"]], [r["species"] for r in opp_free])
        active = self.step(state, "0,1,2|0")
        self.assertEqual(active["status"], "battle")
        self.assertEqual(self.request("close", self.reference(state))[0], 200)
        self.battles.clear()
        self.assertEqual(self.store.path.read_bytes(), before)

        # Reject ambiguous or invalid setups.
        for bad in (
            {"party_id": self.party["id"], "own_members": own_free, "cpu_mode": "manual"},
            {"own_members": own_free[:5], "cpu_mode": "mirror"},
            {"party_id": self.party["id"], "cpu_mode": "manual", "cpu_fixed": own_free[:1]},
            {"party_id": self.party["id"], "cpu_mode": "mirror", "cpu_fixed": own_free[:1]},
            {"party_id": self.party["id"], "cpu_mode": "random", "cpu_fixed": [{"species": row["species"]} for row in self.rows] + [{"species": "extra"}]},
        ):
            self.assertEqual(self.request("start", bad)[0], 400)

    def test_single_charged_fixed_cpu_uses_exact_only_move(self):
        fixture = json.loads((FIXTURES / "strategy_pyukumuku.json").read_bytes())
        pokemon = fixture["pokemon"]
        sid = pokemon["speciesId"]
        self.gm["pokemon"].append(pokemon)
        self.gm["moves"].append(fixture["extra_move"])
        self.species[sid] = pokemon
        self.catalog[sid] = dict(fastMoves=pokemon["fastMoves"],
                                 chargedMoves=pokemon["chargedMoves"])
        # The human lead waits to observe the CPU charge, then has time to KO
        # the opposing team before the practice clock expires.
        lead_fast = next(move for move in self.gm["moves"] if move["moveId"] == ROWS[0]["fast"])
        lead_fast["power"] = 75
        self.master.write_text(json.dumps(self.gm))
        ranks = {row["species"]: 95 - i for i, row in enumerate(ROWS)}
        for row in ROWS:
            self.catalog[row["species"]]["default_moves"] = {key: row[key] for key in battle.MOVE_FIELDS}
        fixed = dict(species=sid, fast="COUNTER", charged1="MIRROR_COAT", charged2="")
        self.catalog[sid]["default_moves"] = {**fixed, "fast": "SOAK"}

        def choose_singleton_lead(scores, _rng):
            lead = next(i for i,row in enumerate(scores["cpu_six"]) if row["species"] == sid)
            return [lead, *[i for i in range(6) if i != lead][:2]]

        with (patch.object(battle, "load_gl_import_rankings", return_value=(ranks, {})),
              patch.object(battle.secrets, "SystemRandom", side_effect=lambda: Random(19)),
              patch.object(battle, "choose_cpu_three", side_effect=choose_singleton_lead)):
            for current in (fixed, dict(fixed, charged2=" \t "), {"species": sid},
                            {k:v for k,v in fixed.items() if k!="charged2"},
                            dict(species=sid,fast="",charged1="",charged2="")):
                with self.subTest(current=current):
                    payload = {"party_id": self.party["id"], "cpu_mode": "random", "cpu_fixed": [current]}
                    status, state = self.request("start", payload)
                    self.assertEqual(status, 200, state)
                    public = state["observation"]["opponent_public_six"]
                    matched = next(row for row in public if row["species"] == sid)
                    expected_fast = current.get("fast") or "SOAK"
                    self.assertEqual(matched["known_moves"], [expected_fast, "MIRROR_COAT"])
                    self.assertEqual(len(public), 6)
                    state = self.step(state, "0,1,2|0")
                    self.assertEqual(state["status"], "battle")
                    self.assertEqual(state["observation"]["opponent"]["active_species"], sid)
                    if current is fixed:
                        # Inspect only the trusted synthetic server replay; never
                        # expose opponent energy or legal actions in HTTP output.
                        session = self.sessions._sessions[state["battle_id"]]
                        for _ in range(40):
                            legal = state["observation"]["legal_actions"]
                            state = self.step(state, "shield_no" if "shield_no" in legal else
                                              "wait" if "wait" in legal else legal[0])
                            replay = session.environment.private_replay()["battle"]
                            if any(e["kind"] == "charged" and e["actor"] == 1
                                   for e in replay["events"]):
                                break
                        else:
                            self.fail("CPU singleton did not use its only charged move")
                        cpu_actions = [d["actions"][1] for d in replay["decisions"]]
                        self.assertIn("charge_0", cpu_actions)
                        self.assertNotIn("charge_1", cpu_actions)
                        self.assertEqual(replay["handoff"]["opponent_team"][0]["charged2"], "")
                        cpu_events = [e for e in replay["events"] if e["actor"] == 1]
                        self.assertEqual([e["move_id"] for e in cpu_events if e["kind"] == "charged"],
                                         ["MIRROR_COAT"])
                        fast_count = sum(e["kind"] == "fast" and e["move_id"] == "COUNTER" for e in cpu_events)
                        self.assertGreater(fast_count, 0)
                        gains = next(m["energyGain"] for m in self.gm["moves"] if m["moveId"] == "COUNTER")
                        cost = next(m["energy"] for m in self.gm["moves"] if m["moveId"] == "MIRROR_COAT")
                        cpu = replay["state"]["sides"][1]
                        self.assertEqual(cpu["team"][cpu["active_slot"]]["energy_points"], fast_count*gains-cost)
                        state, _ = self._snapshot_native_rollout(state)
                        self.assertIn(state["result"]["outcome"], battle.OUTCOME_REWARD)
                    self.assertEqual(self.request("close", self.reference(state))[0], 200)
            for bad in (dict(fixed, charged2="MIRROR_COAT"), dict(fixed, charged2="AQUA_TAIL"),
                        dict(fixed, charged2=None), dict(fixed, charged2=7),
                        dict(fixed, fast=False), dict(fixed, fast=[]), dict(fixed, charged1=None)):
                self.assertEqual(self.request("start", {"party_id": self.party["id"],
                    "cpu_mode":"random","cpu_fixed":[bad]})[0], 422)

    def test_fixed_cpu_single_move_without_recommendation_and_stale_catalog(self):
        sid = "kakuna"
        pokemon = {
            "speciesId": sid, "speciesName": "Kakuna", "dex": 14, "released": True,
            "baseStats": {"atk": 46, "def": 75, "hp": 128},
            "types": ["bug", "poison"], "fastMoves": ["POISON_STING", "BUG_BITE"],
            "chargedMoves": ["STRUGGLE"], "defaultIVs": {"cp1500": [50, 15, 15, 15]},
        }
        self.gm["pokemon"].append(pokemon)
        self.species[sid] = pokemon
        self.catalog[sid] = {"fastMoves": pokemon["fastMoves"], "chargedMoves": ["STRUGGLE"]}
        self.master.write_text(json.dumps(self.gm))
        ranks = {row["species"]: 95 - i for i, row in enumerate(ROWS)}
        for row in ROWS:
            self.catalog[row["species"]]["default_moves"] = {key: row[key] for key in battle.MOVE_FIELDS}
        normal = ROWS[0]
        fixed = [{"species": sid}, {"species": normal["species"]}]

        def choose_kakuna_lead(scores, _rng):
            lead = next(i for i, row in enumerate(scores["cpu_six"]) if row["species"] == sid)
            return [lead, *[i for i in range(6) if i != lead][:2]]

        with (patch.object(battle, "load_gl_import_rankings", return_value=(ranks, {})),
              patch.object(battle.secrets, "SystemRandom", side_effect=lambda: Random(19)),
              patch.object(battle, "choose_cpu_three", side_effect=choose_kakuna_lead)):
            state = self.start(cpu_mode="random", cpu_fixed=fixed)
            known = {row["species"]: row["known_moves"] for row in state["observation"]["opponent_public_six"]}
            self.assertEqual(known[sid], ["POISON_STING", "STRUGGLE"])
            self.assertEqual(known[normal["species"]], [normal[key] for key in battle.MOVE_FIELDS])
            state = self.step(state, "0,1,2|0")
            self.assertEqual(state["observation"]["opponent"]["active_species"], sid)
            for _ in range(40):
                revealed = state["observation"]["opponent"]["revealed"][0]["seen_moves"]
                if "STRUGGLE" in revealed:
                    break
                legal = state["observation"]["legal_actions"]
                state = self.step(state, "shield_no" if "shield_no" in legal else
                                  "wait" if "wait" in legal else legal[0])
            else:
                self.fail("The second singleton did not reveal its only charged move")
            self.assertEqual(self.request("close", self.reference(state))[0], 200)
            self.battles.pop()

            # The game data exposes a second legal move before the display catalog refreshes.
            pokemon.update(tags=["shadoweligible"], level25CP=300)
            data = {"catalog": self.catalog, "species": self.species, "cpms": self.cpms, "engine": web.engine}
            for row in (fixed[0], {**fixed[0], "charged2": " \t "}):
                with self.subTest(row=row):
                    payload = {"party_id": self.party["id"], "cpu_mode": "random", "cpu_fixed": [row, fixed[1]]}
                    self.assertEqual(self.request("start", payload)[0], 422)
                with self.subTest(row=row), self.assertRaises(battle.BattleRequestError) as caught:
                    battle.prepare_fixed_cpu([row], **data)
                self.assertEqual(caught.exception.status, 422)
                self.assertEqual(caught.exception.diagnostic, f"single_charged:{sid}")

    def test_cpu_fixed_slots_preserve_exact_forms_and_moves_and_fill_remainder(self):
        ranks = {row["species"]: 95 - i for i, row in enumerate(ROWS)}
        for row in ROWS:
            self.catalog[row["species"]]["default_moves"] = {key: row[key] for key in battle.MOVE_FIELDS}
        # Pick non-default moves for fixed slot 0 to verify moves are never overwritten.
        fixed_row = self.rows[0]
        alt_fast = next((m for m in self.catalog[fixed_row["species"]]["fastMoves"] if m != fixed_row["fast"]), fixed_row["fast"])
        fixed_spec = {
            "species": fixed_row["species"],
            "fast": alt_fast,
            "charged1": fixed_row["charged2"],
            "charged2": fixed_row["charged1"],
        }
        with (patch.object(battle, "load_gl_import_rankings", return_value=(ranks, {})),
              patch.object(battle.secrets, "SystemRandom", side_effect=lambda: Random(19))):
            for count, mode in ((1, "random"), (3, "meta"), (6, "counter")):
                fixed_inputs = [fixed_spec] + [
                    {"species": r["species"], **{k: r[k] for k in battle.MOVE_FIELDS}}
                    for r in self.rows[1:count]
                ]
                status, state = self.request("start", {
                    "party_id": self.party["id"],
                    "cpu_mode": mode,
                    "cpu_fixed": fixed_inputs,
                })
                self.assertEqual(status, 200, state)
                pub = state["observation"]["opponent_public_six"]
                self.assertEqual(len(pub), 6)
                self.assertEqual(len({r["roster_clause_id"] for r in pub}), 6)
                matched = next((r for r in pub if r["species"] == fixed_spec["species"]), None)
                self.assertIsNotNone(matched)
                self.assertEqual(matched["known_moves"], [fixed_spec["fast"], fixed_spec["charged1"], fixed_spec["charged2"]])
                self.assertEqual(self.request("close", self.reference(state))[0], 200)

        # Duplicate species clause in fixed slots is rejected cleanly.
        dup_spec = [{"species": fixed_row["species"]}, {"species": fixed_row["species"]}]
        self.assertEqual(self.request("start", {
            "party_id": self.party["id"], "cpu_mode": "random", "cpu_fixed": dup_spec,
        })[0], 422)

        # Extreme 6 fixed slots that cannot cover meta emit roster_notice without mutating fixed slots.
        with (patch.object(battle, "load_gl_import_rankings", return_value=(ranks, {})),
              patch.object(battle.secrets, "SystemRandom", side_effect=lambda: Random(19)),
              patch.object(web.DirectMatrixClient, "simulate", autospec=True,
                           side_effect=lambda _c, own_rows, opp_rows, _s: (
                               [[0] * (len(opp_rows) + 1)]
                               + [[0] + [200] * len(opp_rows) for _ in range(len(own_rows))]
                           ))):
            six_fixed = [
                {"species": r["species"], **{k: r[k] for k in battle.MOVE_FIELDS}}
                for r in self.rows
            ]
            status, state = self.request("start", {
                "party_id": self.party["id"],
                "cpu_mode": "meta",
                "cpu_fixed": six_fixed,
            })
            self.assertEqual(status, 200, state)
            self.assertIn("roster_notice", state)
            self.assertIn("固定枠の制約", state["roster_notice"])
            self.assertEqual(
                {r["species"] for r in state["observation"]["opponent_public_six"]},
                {r["species"] for r in six_fixed},
            )
            self.assertEqual(self.request("close", self.reference(state))[0], 200)

    def test_complementary_builder_beats_naive_single_sum_and_random_is_diverse(self):
        # Construct 7 candidate species: candidate 0..5 all lose to enemy[0] (rating 200),
        # while candidate 6 beats enemy[0] (rating 750) and covers holes cleanly.
        ids = [f"c{i}" for i in range(7)]
        fake_species = {
            cid: {"dex": 100 + i, "types": [["water", "fire", "grass", "electric", "ground", "steel", "fairy"][i]]}
            for i, cid in enumerate(ids)
        }
        pool = [
            {"species": cid, "fast": "F", "charged1": "C1", "charged2": "C2",
             "atk": 0, "def": 15, "hp": 15, "level": 50, "cp": 1500,
             "combatant_id": cid, "roster_clause_id": f"d{i}"}
            for i, cid in enumerate(ids)
        ]
        meta_rows = pool[:6]
        weights = {cid: 1 / 6 for cid in ids[:6]}
        matrix = {}
        for sh in battle.EVAL_SHIELDS:
            for c in ids:
                for m in ids[:6]:
                    if c == "c6":
                        matrix[(c, m, sh)] = 760 if m == "c0" else 560
                    else:
                        matrix[(c, m, sh)] = 200 if m == "c0" else 640
        id_to_row = {r["combatant_id"]: r for r in pool}
        rosters, metrics, _ = battle._build_complementary_teams(
            "counter", pool, [], meta_rows, weights, matrix,
            species=fake_species, rng=Random(42), focus_rows=meta_rows,
        )
        # Naive individual sum would exclude c6; complementary builder MUST include c6 so c0 is covered!
        self.assertIn("c6", rosters[0])
        self.assertEqual(metrics["d0"], 0.0)

        # Verify random mode returns multiple distinct completed teams across seeds when pool is larger.
        ids10 = [f"m{i}" for i in range(10)]
        sp10 = {cid: {"dex": 200 + i, "types": [_t := ["water", "fire", "grass", "electric", "ground", "steel", "fairy", "ghost", "dark", "ice"][i]]} for i, cid in enumerate(ids10)}
        pool10 = [
            {"species": cid, "fast": "F", "charged1": "C1", "charged2": "C2",
             "atk": 0, "def": 15, "hp": 15, "level": 50, "cp": 1500,
             "combatant_id": cid, "roster_clause_id": f"x{i}"}
            for i, cid in enumerate(ids10)
        ]
        mat10 = {(c, m, sh): (640 if (int(c[1:]) + int(m[1:])) % 3 != 0 else 420)
                 for c in ids10 for m in ids10[:6] for sh in battle.EVAL_SHIELDS}
        seen_teams = set()
        for s in range(1, 12):
            chosen_rosters, _, _ = battle._build_complementary_teams(
                "random", pool10, [], pool10[:6], {cid: 1/6 for cid in ids10[:6]},
                mat10, species=sp10, rng=Random(s),
            )
            seen_teams.add(frozenset(chosen_rosters[0]))
        self.assertGreaterEqual(len(seen_teams), 2)

    def test_manual_opponent_save_preserves_cp_and_owner(self):
        own = [{**row, "cp": raw["cp"]} for row, raw in zip(self.rows, ROWS, strict=True)]
        enemy = [dict(row, cp=raw["cp"]) for row, raw in zip(self.enemy, reversed(ROWS), strict=True)]
        for row in enemy:
            for field in ("atk", "def", "hp", "level_override"):
                del row[field]
        original = self.store.get_party(self.party["id"])
        payload = {"id": "1" * 32, "revision": 0, "name": "Synthetic opponent",
                   "practice_opponent": True, "members": enemy, "ruleset": "cp1500-lv50"}

        def party(operation, body, headers=None):
            return self.request(operation, body, headers, prefix="/app-api/party/")

        self.assertEqual(party("save", payload, {})[0], 401)
        self.assertEqual(party("save", payload, {**self.root, "Origin": "https://other.example"})[0], 403)
        self.assertEqual(party("save", payload)[0], 403)
        code, party_list = party("list", {"include_practice_owner": True})
        self.assertEqual(code, 200, party_list)
        root_ref = party_list["practice_owner"]
        self.assertRegex(root_ref, r"^[a-f0-9]{64}$")
        cookie = {"Cookie": self.browser_login.issue(secure=False).split(";", 1)[0]}
        self.assertEqual(party("list", {"include_practice_owner": True}, cookie)[1]["practice_owner"], root_ref)
        payload["practice_owner"] = root_ref
        bad = {**payload, "members": [{**enemy[0], "cp": 1501}, *enemy[1:]]}
        self.assertEqual(party("save", bad)[0], 422)
        code, saved = party("save", payload)
        self.assertEqual(code, 200, saved)
        self.assertEqual(party("save", payload), (200, saved))
        self.assertEqual(party("save", {**payload, "id": "2" * 32})[0], 409)
        self.assertEqual(self.store.get_party(self.party["id"]), original)
        # The previous release queries the default owner_scope only.
        self.assertNotIn(saved["id"], {p["id"] for p in self.store.list_parties()["items"]})
        with self.store._db() as db:
            self.assertEqual(db.execute("SELECT owner_scope FROM parties WHERE id=?", (saved["id"],)).fetchone(),
                             ("practice:instance",))

        code, read = party("get", {"id": saved["id"]})
        self.assertEqual(code, 200, read)
        self.assertEqual(read["members"], [battle.observed_cp_row(row) for row in enemy])
        setup = {"own_members": own, "cpu_mode": "manual", "opponent_party_id": saved["id"]}
        token = "Bearer synthetic-other-owner"
        with (patch.object(gateway, "AUTH0_ENABLED", True),
              patch.object(gateway, "oauth_token_valid", side_effect=lambda bearer, **_: bearer == token)):
            for other_owner in ({"Authorization": token}, {**cookie, "Authorization": token}):
                self.assertEqual(party("get", {"id": saved["id"]}, other_owner)[0], 400)
                code, other_list = party("list", {"include_practice_owner": True}, other_owner)
                self.assertEqual(code, 200, other_list)
                self.assertNotEqual(other_list["practice_owner"], root_ref)
                self.assertNotIn(saved["id"], json.dumps(other_list))
                self.assertEqual(party("list", {"include_practice_owner": True,
                                               "practice_owner": root_ref}, other_owner)[0], 403)
                changed = {k: v for k, v in payload.items() if k not in ("practice_opponent", "practice_owner")}
                self.assertEqual(party("save", {**changed, "revision": 1}, other_owner)[0], 400)
                self.assertEqual(party("save", {**payload, "id": "3" * 32}, other_owner)[0], 403)
                self.assertEqual(self.request("start", setup, other_owner)[0], 404)

            unverified = {**cookie, "Authorization": "Bearer invalid-credential"}
            self.assertEqual(party("list", {"include_practice_owner": True}, unverified)[0], 401)
            self.assertEqual(party("save", payload, unverified)[0], 401)
            self.assertEqual(party("get", {"id": saved["id"]}, unverified)[0], 401)
            self.assertEqual(self.request("start", setup, unverified)[0], 401)

        impossible = [{**own[0], "cp": own[0]["cp"] + 1}, *own[1:]]
        code, invalid = self.request("start", {**setup, "own_members": impossible})
        self.assertEqual(code, 422, invalid)
        self.assertIn("指定CP", invalid["error"])
        code, state = self.request("start", setup)
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], None))
        self.assertEqual((state["observation"]["own_six"][0]["atk"], state["observation"]["own_six"][0]["cp"]),
                         (0, ROWS[0]["cp"]))
        self.assertEqual([row["species"] for row in state["observation"]["opponent_public_six"]],
                         [row["species"] for row in enemy])
        self.assertEqual([row["cp"] for row in self.sessions._sessions[state["battle_id"]].environment._rosters[2]],
                         [row["cp"] for row in enemy])

    def test_bo3_scores_native_results_once_and_keeps_the_same_six(self):
        # Drive both sides of a split series through the default practice CPU.
        win, loss = "0,4,5|0", "0,1,4|0"
        self._assert_native_series([
            ([win, win], (2, 0)),
            ([loss, loss], (0, 2)),
            ([win, loss, win], (2, 1)),
            # This lead won under the legacy policy. After a split, require game three.
            (["0,1,3|0", win, loss], (1, 2)),
        ])

    def test_bo3_legacy_native_results(self):
        # The original seed and selections belong to the legacy CPU.
        cases = [
            (["0,1,3|0", "0,4,5|0"], (2, 0)),
            (["0,1,4|0", "0,1,5|0"], (0, 2)),
            (["0,1,3|0", "0,1,4|0", "0,4,5|0"], (2, 1)),
            (["0,1,2|0", "0,1,3|0", "0,4,5|0"], (2, 0)),
        ]
        with patch.object(battle, "PracticeSelection", battle.SixToThreeEnvironment):
            self._assert_native_series(cases)

    def _assert_native_series(self, cases):
        scope = "synthetic-owner"
        kwargs = dict(catalog=self.catalog, species=self.species, cpms=self.cpms, engine=web.engine)
        own = battle.prepare_free_roster(self.rows, **kwargs)
        enemy = battle.prepare_free_roster(self.enemy, **kwargs)
        for selections, score in cases:
            with self.subTest(selections=selections):
                start = self.sessions.start(scope, self.master, own, enemy, [2, 3, 5],
                                            ordered_selection=True, best_of_three=True)
                state = start
                outcomes = []
                try:
                    for selection in selections:
                        state = self.sessions.operate(scope, "step", self.step_payload(state, selection))
                        view = state["observation"]
                        self.assertEqual(view["own"]["shields"], 2)
                        self.assertEqual(view["opponent"]["shields"], 2)
                        self.assertEqual(len(view["opponent"]["revealed"]), 1)
                        self.assertTrue(all(member["hp"]==member["max_hp"] and member["energy_points"]==0
                                            for member in view["own"]["team"]))
                        for _ in range(500):
                            if state["status"] != "battle":
                                break
                            last = self.step_payload(state, action_for(state["observation"]))
                            state = self.sessions.operate(scope, "step", last)
                        with self.assertRaises(battle.BattleRequestError) as replay:
                            self.sessions.operate(scope, "step", last)
                        self.assertEqual(replay.exception.status, 409)
                        series = state["best_of_three"]
                        outcome = state["result"]["outcome"]
                        self.assertIn(outcome, ("self_ko_win", "opponent_ko_win", "timeout"))
                        if outcome != "timeout":
                            outcomes.append(outcome)
                        self.assertEqual([game["outcome"] for game in series["games"]], outcomes)
                        wins = outcomes.count("self_ko_win")
                        losses = outcomes.count("opponent_ko_win")
                        self.assertEqual((series["wins"], series["losses"]), (wins, losses))
                        self.assertEqual(series["complete"], max(wins, losses) == 2)
                        if state["status"] == "truncated":
                            self.assertEqual((series["game"], series["games"]), (1, []))
                        reference = self._snapshot_revision(state)
                        with self.assertRaises(battle.BattleRequestError):
                            self.sessions.operate(scope, "rematch", {**reference, "same_selection": True})
                        if series["complete"]:
                            break
                        state = self.sessions.operate(scope, "rematch", reference)
                        self.assertEqual(state["observation"], start["observation"])
                        self.assertEqual(state["best_of_three"]["game"], len(series["games"])+1)
                        with self.assertRaises(battle.BattleRequestError):
                            self.sessions.operate(scope, "rematch", reference)
                    self.assertTrue(series["complete"])
                    self.assertEqual((series["wins"], series["losses"]), score)
                    self.assertEqual(len(series["games"]), sum(score))
                    with self.assertRaises(battle.BattleRequestError):
                        self.sessions.operate(scope, "rematch", self._snapshot_revision(state))
                    self.assertEqual(self.sessions.operate(scope, "state", self.reference(state)), state)
                finally:
                    self.sessions.operate(scope, "close", self.reference(start))

    def test_saved_party_to_native_ko_without_private_fields_or_writes(self):
        before = self.store.path.read_bytes()
        state = self.start()
        view = state["observation"]
        self.assertEqual(state["status"], "select_three")
        self.assertEqual(len(view["legal_actions"]), 60)
        self.assertFalse(view["opponent_selected_three_known"])
        for row, raw in zip(view["own_six"], ROWS, strict=True):
            self.assertEqual({key: row[key] for key in raw}, raw)
        self.assertEqual([row["species"] for row in view["opponent_public_six"]],
                         [row["species"] for row in self.enemy])
        for row in view["opponent_public_six"]:
            self.assertEqual(set(row), {"species", "known_moves", "roster_clause_id"})
            self.assertEqual(row["known_moves"], [])
        self.assertEqual(self.request("step", self.step_payload(state, "0,1,2|4"))[0], 422)
        for operation in ("review", "rematch"):
            payload = {**self.reference(state), "revision": state["revision"]}
            self.assertEqual(self.request(operation, payload)[0], 409)
        self.assertEqual(self.request("state", self.reference(state)), (200, state))

        first = state
        state = self.step(state, "0,1,4|4")
        view = state["observation"]
        self.assertEqual(view["own"]["team"][0]["species"], ROWS[4]["species"])
        enemy = view["opponent"]
        self.assertEqual(enemy["active_species"], self.enemy[2]["species"])
        self.assertEqual(set(enemy), {"active_species", "shields", "revealed"})
        self.assertEqual(len(enemy["revealed"]), 1)
        self.assertEqual(set(enemy["revealed"][0]), {"species", "fainted", "hp_bucket_5pct", "seen_moves"})
        self.assertEqual(self.request("step", self.step_payload(first, "0,1,4|4"))[0], 409)
        for _ in range(500):
            if state["status"] != "battle":
                break
            state = self.step(state, action_for(state["observation"]))
        self.assertEqual(state["status"], "terminated", state)
        self.assertIn(state["result"]["outcome"], battle.OUTCOME_REWARD)
        self.assertEqual(set(state["result"]), {"outcome", "turns", "elapsed_ms"})
        self.assertIsNone(state["observation"])
        self.assertEqual(self.request("state", self.reference(state)), (200, state))
        self.assertEqual(self.request("step", self.step_payload(state, "wait"))[0], 409)
        payload = {**self.reference(state), "revision": state["revision"]}
        self.assertEqual(self.request("review", payload, {})[0], 401)
        self.assertEqual(self.request("review", {**payload, "revision": True})[0], 400)
        code, report = self.request("review", payload)
        self.assertEqual(code, 200, report)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["actual"]["outcome"], state["result"]["outcome"])
        self.assertGreater(report["tested"], 0)
        self.assertLessEqual(report["proposed"], 10)
        self.assertEqual(set(report), {"status", "actual", "tested", "proposed", "recommendation", "model_timeline"})
        self.assertNotIn("handoff", json.dumps(report))
        # The new optional public projection is present for this deterministic
        # completed battle. Keep exact allowlists and reject private fields.
        timeline = report["model_timeline"]
        self.assertEqual(set(timeline), {"schema", "turns", "matchups", "actions", "terminalBoundary"})
        self.assertEqual(timeline["schema"], "battle-model-public-timeline-v1")
        turns = state["result"]["turns"]
        self.assertEqual([row["turn"] for row in timeline["turns"]], list(range(1, turns + 1)))
        self.assertTrue(all(set(row) == {"turn", "sourceUs", "modelUs", "matchupId"} and row["sourceUs"] is None
                            for row in timeline["turns"]))
        self.assertTrue(all(set(row) == {"id", "self", "opponent"} for row in timeline["matchups"]))
        self.assertTrue(timeline["actions"])
        self.assertTrue(all(set(row) == {"id", "eventId", "side", "kind", "moveId", "startTurn", "endTurn", "note", "points"}
                            and 1 <= row["startTurn"] <= row["endTurn"] <= turns
                            and (row["side"] != "opponent" or not row["points"]) for row in timeline["actions"]))
        self.assertTrue(all(set(point) <= {"turn", "hpPercent", "energy", "energyStatus"}
                            for row in timeline["actions"] for point in row["points"]))
        self.assertTrue(all(set(row) == {"eventId", "rawTurn", "side", "kind"} and row["kind"] == "faint"
                            and row["rawTurn"] == turns + 1 for row in timeline["terminalBoundary"]))
        for private_key in ("handoff", "seed", "opponent_team", "own_team", "energy_points", "combatant_id", "randomness"):
            self.assertNotIn(f'"{private_key}":', json.dumps(timeline))
        cookie_name = self.browser_login.COOKIE_NAME
        other_cookie = SimpleCookie(self.browser_login.issue(secure=False))[cookie_name].value
        self.assertEqual(self.request("review", payload, {"Cookie": f"{cookie_name}={other_cookie}"})[0], 404)
        with patch.object(battle.SixToThreeEnvironment, "practice_review", side_effect=AssertionError):
            self.assertEqual(self.request("review", payload), (200, report))
        consent = {**payload, "include_hypothetical": True}
        self.assertEqual(self.request("scenario-review", payload)[0], 400)
        self.assertEqual(self.request("scenario-review", {**payload, "include_hypothetical": False})[0], 400)
        self.assertEqual(self.request("scenario-review", consent, {})[0], 401)
        code, scenario = self.request("scenario-review", consent)
        self.assertEqual(code, 200, scenario)
        self.assertIn(scenario["status"], ("sampled", "budget_exhausted"), scenario)
        self.assertEqual(scenario["actual"]["outcome"], state["result"]["outcome"])
        self.assertEqual([row["id"] for row in scenario["patterns"]],
                         ["current_cpu", "shield_conserving"])
        for private_key in ("handoff", "seed", "opponent_team", "own_team", "energy_points"):
            self.assertNotIn(f'"{private_key}":', json.dumps(scenario))
        with patch.object(battle.SixToThreeEnvironment, "practice_scenarios", side_effect=AssertionError):
            self.assertEqual(self.request("scenario-review", consent), (200, scenario))
        code, restarted = self.request("rematch", payload)
        self.assertEqual(code, 200, restarted)
        self.assertEqual(restarted["status"], "select_three")
        self.assertEqual(restarted["revision"], state["revision"] + 1)
        self.assertEqual(restarted["observation"], first["observation"])
        self.assertEqual(self.request("rematch", payload)[0], 409)
        self.assertEqual(self.request("review", payload)[0], 409)
        self.assertEqual(self.request("scenario-review", consent)[0], 409)
        self.assertEqual(self.store.path.read_bytes(), before)

    def _open_mimikyu_cost_match(self):
        from test_mimikyu_disguise_phase3 import _mimikyu_gamemaster

        self.gm.update(json.loads(_mimikyu_gamemaster(self.work).read_bytes()))
        mimi = next(row for row in self.gm["pokemon"] if row["speciesId"] == "mimikyu")
        self.species["mimikyu"] = mimi
        self.catalog["mimikyu"] = {key: mimi[key] for key in ("fastMoves", "chargedMoves")}
        player = self.rows[:3]
        cpu = [{"species": "mimikyu", "fast": "SHADOW_CLAW", "charged1": "SHADOW_SNEAK",
                "charged2": "PLAY_ROUGH", "atk": 4, "def": 14, "hp": 15, "level_override": 25},
               *self.rows[3:5]]
        with patch.object(battle.secrets, "randbits", return_value=0):
            code, initial = self.request("start", {"quick_three": True, "own_members": player,
                                                   "opponent_members": cpu})
        self.assertEqual(code, 200, initial)
        self.battles.append((initial["battle_id"], None))
        self.assertEqual(initial["observation"]["opponent"]["active_disguise"], "intact")
        self.assertEqual(initial["observation"]["opponent"]["shields"], 2)
        self.assertEqual(initial["observation"]["own"]["team"][0]["energy_points"], 0)
        self.assertNotIn("disguise_advice", initial)
        self.assertEqual(self.request("review", self._snapshot_revision(initial))[0], 409)
        return initial

    def _finish_mimikyu_cost_match(self, state, final_charge):
        hit = None
        for _ in range(200):
            if state["status"] != "battle":
                break
            view = state["observation"]
            legal, enemy = view["legal_actions"], view["opponent"]
            before_seq = view["recent_events"][-1]["seq"] if view["recent_events"] else 0
            exact_decision = (hit is None and enemy.get("active_disguise") == "intact"
                and enemy["shields"] == 0 and {"charge_0", "charge_1"} <= set(legal))
            if exact_decision:
                action = final_charge
            elif enemy["shields"] > 0 and "charge_0" in legal:
                action = "charge_0"
            else:
                action = next((key for key in ("shield_yes", "shield_no", "fast", "wait")
                               if key in legal), legal[0])
            state = self.step(state, action)
            self.assertNotIn("disguise_advice", state)
            if exact_decision and state["observation"]:
                events = [event for event in state["observation"]["recent_events"] if event["seq"] > before_seq]
                if [event["kind"] for event in events] == ["charge_announced", "charged", "disguise_busted"]:
                    hit = (view["turn"], events[1]["move_id"])
                    self.assertIs(events[1]["shielded"], False)
                    self.assertEqual(events[2]["actor"], "opponent")
        self.assertEqual(state["status"], "terminated", state)
        self.assertIsNotNone(hit)
        return state, hit

    def test_completed_mimikyu_review_cost_note_and_rematch_scope(self):
        initial = self._open_mimikyu_cost_match()
        terminal, (turn, used) = self._finish_mimikyu_cost_match(initial, "charge_1")
        self.assertEqual(used, "STONE_EDGE")
        ref = self._snapshot_revision(terminal)
        session = self.sessions._sessions[terminal["battle_id"]]
        published_after_match = deepcopy(self.gm)
        stone_edge = next(move for move in published_after_match["moves"] if move["moveId"] == "STONE_EDGE")
        stone_edge["energy"] = 60
        self.master.write_text(json.dumps(published_after_match))
        self.assertNotEqual(session.environment._gamemaster.read_bytes(), self.master.read_bytes())
        self.assertEqual(self.request("review", ref, headers={})[0], 401)
        code, report = self.request("review", ref)
        self.assertEqual(code, 200, report)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["disguise_advice"], {
            "turn": turn, "used_move_id": "STONE_EDGE", "used_energy": 55,
            "alternative_move_id": "AQUA_TAIL", "alternative_energy": 35,
        })
        self.assertEqual(self.request("review", ref), (200, report))
        self.assertNotIn("seed", report)
        self.assertNotIn("opponent_team", report)
        timeline = report["model_timeline"]
        self.assertEqual(set(timeline), {"schema", "turns", "matchups", "actions", "terminalBoundary"})
        self.assertEqual(timeline["schema"], "battle-model-public-timeline-v1")
        self.assertEqual([row["turn"] for row in timeline["turns"]], list(range(1, report["actual"]["turns"] + 1)))
        self.assertTrue(all(set(row) == {"turn", "sourceUs", "modelUs", "matchupId"} and row["sourceUs"] is None for row in timeline["turns"]))
        self.assertTrue(all(set(row) == {"id", "self", "opponent"} for row in timeline["matchups"]))
        self.assertTrue(all(set(row) == {"id", "eventId", "side", "kind", "moveId", "startTurn", "endTurn", "note", "points"}
                            and (row["side"] != "opponent" or not row["points"]) for row in timeline["actions"]))
        self.assertTrue(all(set(point) <= {"turn", "hpPercent", "energy", "energyStatus"}
                            for row in timeline["actions"] for point in row["points"]))
        self.assertTrue(all(set(row) == {"eventId", "rawTurn", "side", "kind"} and row["kind"] == "faint"
                            and row["rawTurn"] == report["actual"]["turns"] + 1 for row in timeline["terminalBoundary"]))
        # A different authenticated browser session cannot read the new projection.
        cookie_name = self.browser_login.COOKIE_NAME
        other_cookie = SimpleCookie(self.browser_login.issue(secure=False))[cookie_name].value
        self.assertEqual(self.request("review", ref, {"Cookie": f"{cookie_name}={other_cookie}"})[0], 404)
        ordinary = {key: value for key, value in report.items() if key != "disguise_advice"}
        # The same cached worker response must not leak the new note to a 6-to-3
        # review or to a quick-scope review without a retained match snapshot.
        with patch.object(session, "quick", False):
            self.assertEqual(self.request("review", ref), (200, ordinary))
        with patch.object(session, "master_files", None):
            self.assertEqual(self.request("review", ref), (200, ordinary))
        with patch.object(session, "review_result", ordinary):
            self.assertEqual(self.request("review", ref), (200, ordinary))
        self.assertEqual(self.request("review", ref), (200, report))

        code, rematch = self.request("rematch", ref)
        self.assertEqual(code, 200, rematch)
        self.assertEqual(rematch["battle_id"], terminal["battle_id"])
        self.assertGreater(rematch["revision"], terminal["revision"])
        self.assertEqual(self.request("review", ref)[0], 409)
        self.assertEqual(self.request("review", self._snapshot_revision(rematch))[0], 409)
        terminal, (_, cheaper) = self._finish_mimikyu_cost_match(rematch, "charge_0")
        self.assertEqual(cheaper, "AQUA_TAIL")
        code, other = self.request("review", self._snapshot_revision(terminal))
        self.assertEqual(code, 200, other)
        self.assertEqual(other["status"], "complete")
        self.assertNotIn("disguise_advice", other)
        self.assertEqual(len(other["model_timeline"]["turns"]), other["actual"]["turns"])
        self.assertNotEqual(other["model_timeline"], timeline)

    def test_completed_mimikyu_review_accepts_recorded_swipe_extremes(self):
        next_run = self._open_mimikyu_cost_match()
        for hits in (0, 24):
            # Reproduce both extremes of recorded swipe execution, not hypothetical
            # swipe outcomes. Both accepted actual attacks break Disguise here.
            if hits == 24:
                code, next_run = self.request("rematch", self._snapshot_revision(terminal))
                self.assertEqual(code, 200, next_run)
            terminal, (turn, used) = self._finish_mimikyu_cost_match(next_run, f"charge_1:{hits}")
            self.assertEqual(used, "STONE_EDGE")
            code, swipe_review = self.request("review", self._snapshot_revision(terminal))
            self.assertEqual(code, 200, swipe_review)
            self.assertEqual(swipe_review["status"], "complete")
            self.assertEqual(swipe_review["disguise_advice"], {
                "turn": turn, "used_move_id": "STONE_EDGE", "used_energy": 55,
                "alternative_move_id": "AQUA_TAIL", "alternative_energy": 35,
            })

    def test_cramorant_can_prepare_saved_six_and_start_native_quick_battle(self):
        fixture = json.loads((FIXTURES / "cramorant_snapshot.json").read_bytes())
        for key in ("pokemon", "moves"):
            id_key = "speciesId" if key == "pokemon" else "moveId"
            ids = {row[id_key] for row in fixture[key]}
            self.gm[key] = [row for row in self.gm[key] if row[id_key] not in ids] + fixture[key]
        self.master.write_text(json.dumps(self.gm))
        for form in fixture["pokemon"]:
            self.species[form["speciesId"]] = form
            self.catalog[form["speciesId"]] = {
                "fastMoves": form["fastMoves"], "chargedMoves": form["chargedMoves"],
            }
        cram = {"species": "cramorant", "fast": "WATER_GUN", "charged1": "DIVE", "charged2": "SURF",
                "atk": 5, "def": 15, "hp": 13, "level_override": 26}
        party = self.store.save_party({"name": "Cramorant", "members": [cram, *self.rows[1:]],
                                       "opponents": self.enemy})
        status, preview = self.request("start", {"party_id": party["id"], "party_revision": party["revision"]})
        self.assertEqual(status, 200, preview)
        self.battles.append((preview["battle_id"], None))
        self.assertEqual(preview["observation"]["own_six"][0]["species"], "cramorant")
        active = self.step(preview, "0,1,2|0")
        self.assertEqual(active["status"], "battle", active)
        status, quick = self.request("start", {"quick_three": True,
            "own_members": [cram, *self.rows[1:3]], "opponent_members": self.enemy[:3]})
        self.assertEqual(status, 200, quick)
        self.battles.append((quick["battle_id"], None))
        self.assertEqual(quick["observation"]["own"]["team"][0]["species"], "cramorant")
        self.assertFalse(battle._is_legal_cpu_species("cramorant", self.species["cramorant"]))
        invalid = {**cram, "species": "cramorant_gulping"}
        self.assertEqual(self.request("start", {"quick_three": True,
            "own_members": [invalid, *self.rows[1:3]], "opponent_members": self.enemy[:3]})[0], 422)

    def test_quick_cramorant_review_uses_the_retained_snapshot_and_compares_both_pivots(self):
        fixture = json.loads((FIXTURES / "cramorant_snapshot.json").read_bytes())
        for key, id_key in (("pokemon", "speciesId"), ("moves", "moveId")):
            ids = {row[id_key] for row in fixture[key]}
            self.gm[key] = [row for row in self.gm[key] if row[id_key] not in ids] + fixture[key]
        self.master.write_text(json.dumps(self.gm))
        for form in fixture["pokemon"]:
            self.species[form["speciesId"]] = form
            self.catalog[form["speciesId"]] = {key: form[key] for key in ("fastMoves", "chargedMoves")}
        cram = {"species": "cramorant", "fast": "WATER_GUN", "charged1": "SURF", "charged2": "DIVE",
                "atk": 5, "def": 15, "hp": 13, "level_override": 26}
        with patch.object(battle.secrets, "randbits", return_value=3):
            code, state = self.request("start", {"quick_three": True,
                "own_members": [self.rows[i] for i in (0, 4, 5)],
                "opponent_members": [cram, self.rows[3], self.rows[2]]})
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], None))
        captured = None
        for _ in range(220):
            if state["status"] != "battle":
                break
            view = state["observation"]
            legal = view["legal_actions"]
            active = view["own"]["team"][view["own"]["active_slot"]]
            low_hp = 4 * active["hp"] < active["max_hp"]
            switches = [key for key in legal if key.startswith("switch_")]
            charge = next((key for key in legal if key.startswith("charge_")), None)
            if "shield_yes" in legal:
                action = "shield_no" if low_hp else "shield_yes"
            elif view["phase"] == "replace":
                action = switches[0] if switches else "wait"
            elif charge:
                action = charge
            elif low_hp and switches:
                action = switches[0]
            else:
                action = "fast" if "fast" in legal else "wait"
            if view["turn"] == 20 and action == "charge_0":
                captured = (view["opponent"].get("active_gulp_form"), switches)
            state = self.step(state, action)
        self.assertEqual(state["status"], "terminated", state)
        self.assertEqual(captured, ("cramorant_gulping", ["switch_1", "switch_2"]))
        ref = self._snapshot_revision(state)
        session = self.sessions._sessions[state["battle_id"]]
        # The shared original file changes; only the retained finished-match
        # snapshot supplies replay data.
        self.master.write_text("{}")
        self.assertNotEqual(session.environment._gamemaster.read_bytes(), self.master.read_bytes())
        self.assertEqual(self.request("review", ref, headers={})[0], 401)
        code, report = self.request("review", ref)
        self.assertEqual(code, 200, report)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["actual"]["outcome"], "opponent_ko_win")
        self.assertLessEqual(report["proposed"], 10)
        self.assertEqual(report["recommendation"]["target"], "wigglytuff")
        self.assertEqual(report["recommendation"]["turn"], 20)
        self.assertEqual(report["recommendation"]["result"]["outcome"], "simultaneous_ko")
        self.assertEqual(report["recommendation"]["opponent_gulp_form"], "cramorant_gulping")
        self.assertTrue({"seed", "actions", "opponent_team", "action", "index"}.isdisjoint(report))
        self.assertTrue({"seed", "actions", "opponent_team", "action", "index"}.isdisjoint(report["recommendation"]))
        with patch.object(session, "master_files", None), patch.object(session, "review_result", None):
            code, unpinned = self.request("review", ref)
        self.assertEqual(code, 200, unpinned)
        self.assertIsNone((unpinned["recommendation"] or {}).get("opponent_gulp_form"))

    def test_quick_saved_roster_requires_revisions_for_all_candidates(self):
        a = self.store.save_party({"name": "private-one", "members": self.enemy[:3]})
        b = self.store.save_party({"name": "private-two", "members": self.rows[:3]})
        own = {"quick_three": True, "own_members": self.rows[:3]}

        def start(**extra):
            with patch.object(gateway, "RATE_BUDGET", RateBudget()):
                return self.request("start", {**own, **extra})

        refs = [{k: party[k] for k in ("id", "revision")} for party in (a, b)]
        before = self.store.path.read_bytes()
        selected = []
        for order in (refs, list(reversed(refs))):
            code, state = start(opponent_saved_draw={"candidates": order, "seed": 123})
            self.assertEqual(code, 200, state)
            self.battles.append((state["battle_id"], None))
            view = state["observation"]
            selected.append(view["opponent"]["active_species"])
            self.assertEqual(len(view["opponent"]["revealed"]), 1)
            self.assertNotIn("opponent_public_six", view)
            packed = json.dumps(state)
            for secret in (a["id"], b["id"], "private-one", "private-two"):
                self.assertNotIn(secret, packed)
            self.request("close", self.reference(state))
            self.battles.pop()
        self.assertEqual(*selected)
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(start(opponent_saved={"id": a["id"]})[0], 400)
        self.assertEqual(start(opponent_saved=refs[0], opponent_saved_draw={"candidates": refs, "seed": 0})[0], 400)
        stale = {**refs[1], "revision": refs[1]["revision"] + 1}
        self.assertEqual(start(opponent_saved=stale)[0], 409)
        self.assertEqual(start(opponent_saved_draw={"candidates": [refs[0], stale], "seed": 123})[0], 409)
        self.assertEqual(start(opponent_saved_draw={"candidates": [refs[0], {**refs[1], "id": "removed"}],
                                                   "seed": 123})[0], 409)

    def test_quick_three_uses_lead_first_and_does_not_export_cpu_bench(self):
        payload = {"quick_three": True, "own_members": self.rows[:3],
                   "opponent_members": self.enemy[:3]}
        self.assertEqual(self.request("start", {**payload, "own_members": self.rows})[0], 400)
        self.assertEqual(self.request("start", {**payload, "own_members": [self.rows[0]] * 3})[0], 422)
        self.assertEqual(self.request("start", {**payload, "party_id": self.party["id"]})[0], 400)
        code, state = self.request("start", payload)
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], None))
        self.assertEqual((state["status"], state["mode"], state["revision"]), ("battle", "quick_three", 0))
        view = state["observation"]
        self.assertEqual([row["species"] for row in view["own"]["team"]],
                         [row["species"] for row in self.rows[:3]])
        self.assertEqual(view["opponent"]["active_species"], self.enemy[0]["species"])
        self.assertEqual(len(view["opponent"]["revealed"]), 1)
        self.assertNotIn("opponent_public_six", view)
        self.assertEqual(self.step(state, "fast")["revision"], 1)

    def test_swift_practice_score_validates_and_changes_real_native_damage(self):
        self.assert_swipe_native_damage("SWIFT", "normal")

    def test_steel_practice_score_changes_real_native_damage(self):
        # Use a synthetic learnset with real move data, not a generated production roster.
        self.allow_swipe_move_fixture()
        self.assert_swipe_native_damage("DOUBLE_IRON_BASH", "steel")

    def test_different_normal_moves_offer_same_swipe_profile(self):
        self.allow_swipe_move_fixture("BODY_SLAM")
        lead = {**self.rows[5], "charged1": "BODY_SLAM"}
        code, state = self.request("start", {"quick_three": True,
            "own_members": [lead, self.rows[1], self.rows[3]],
            "opponent_members": [self.rows[i] for i in (2, 0, 4)]})
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], None))
        moves = state["observation"]["own"]["team"][0]["charged_moves"]
        self.assertEqual([(m["move_id"], m["swipe_profile"]) for m in moves],
                         [("BODY_SLAM", "normal"), ("SWIFT", "normal")])

    def test_dragon_profile_and_score_use_type_not_move_name(self):
        self.allow_swipe_move_fixture("DRAGON_PULSE")
        # Equalize the synthetic energy cost so the same fixed battle reaches the score comparison.
        next(m for m in self.gm["moves"] if m["moveId"] == "DRAGON_PULSE")["energy"] = 35
        self.master.write_text(json.dumps(self.gm))
        self.assert_swipe_native_damage("DRAGON_PULSE", "dragon")

    def test_public_type_feedback_uses_hit_target_and_suppresses_shields(self):
        code, state = self.request("start", {
            "quick_three": True,
            "own_members": [self.rows[i] for i in (1, 0, 3)],
            "opponent_members": [self.rows[i] for i in (2, 4, 5)],
        })
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], None))
        for _ in range(40):
            legal = state["observation"]["legal_actions"]
            if "shield_yes" in legal:
                state = self.step(state, "shield_yes")
                break
            state = self.step(state, "fast" if "fast" in legal else "wait")
        else:
            self.fail("Expected the charged move at the shield frontier")
        events = state["observation"]["recent_events"]
        self_hit = next(e for e in events if e["kind"] == "fast" and e["actor"] == "self")
        foe_hit = next(e for e in events if e["kind"] == "fast" and e["actor"] == "opponent")
        self.assertEqual(self_hit["ui_hit_effect"], {"kind": "super", "target_species": "azumarill"})
        self.assertEqual(foe_hit["ui_hit_effect"], {"kind": "super", "target_species": "clodsire"})
        charged = next(e for e in reversed(events) if e["kind"] == "charged")
        self.assertEqual(charged["move_id"], "ICE_BEAM")
        self.assertIs(charged["shielded"], True)
        self.assertNotIn("ui_hit_effect", charged)
        self.assertNotIn("ui_hit_effect", next(e for e in reversed(events) if e["kind"] == "charge_announced"))
        native = self.sessions._sessions[state["battle_id"]].environment.observe()
        self.assertNotIn("ui_hit_effect", next(e for e in native["recent_events"] if e["seq"] == self_hit["seq"]))
        rejected = battle.public_observation(native, hit_effects=[
            {"seq": self_hit["seq"], "target_species": "skarmory", "effect": "super"},
            {"seq": charged["seq"], "target_species": "clodsire", "effect": "super"},
        ])
        self.assertTrue(all("ui_hit_effect" not in e for e in rejected["recent_events"]))

    def allow_swipe_move_fixture(self, move="DOUBLE_IRON_BASH"):
        self.species["wigglytuff"]["chargedMoves"].append(move)
        self.catalog["wigglytuff"]["chargedMoves"] = web.engine.charged_move_pool(self.species["wigglytuff"])
        self.master.write_text(json.dumps(self.gm))

    def assert_swipe_native_damage(self, move, kind):
        def ready():
            payload = {"quick_three": True, "own_members": [{**self.rows[5], "charged2": move}, self.rows[1], self.rows[3]],
                       "opponent_members": [self.rows[i] for i in (2, 0, 4)]}
            code, state = self.request("start", payload)
            self.assertEqual(code, 200, state)
            for _ in range(90):
                view = state["observation"]
                legal = view["legal_actions"]
                if "charge_1" in legal and view["own"]["active_slot"] == 0:
                    if view["opponent"]["shields"] == 0:
                        return state
                    state = self.step(state, "charge_1")
                    continue
                self.assertEqual(view["own"]["active_slot"], 0)
                state = self.step(state, "shield_yes" if "shield_yes" in legal else "fast" if "fast" in legal else "wait")
            self.fail(f"Test lead never gained enough energy for {move}")

        results = {}
        for swipe in (0, 12, 24, None):
            state = ready()
            try:
                before = deepcopy(state)
                learned = state["observation"]["own"]["team"][0]["charged_moves"]
                self.assertEqual(learned[1]["swipe_profile"], kind)
                self.assertEqual(learned[0]["swipe_profile"], "ice")
                if swipe == 0:
                    for bad in ("charge_1:25", "charge_1:-1", "charge_1:01", "charge_2:24", "fast:12"):
                        self.assertEqual(self.request("step", self.step_payload(state, bad))[0], 422)
                    self.assertEqual(self.request("state", self.reference(state)), (200, before))
                scored = "charge_1" if swipe is None else f"charge_1:{swipe}"
                state = self.step(state, scored)
                self.assertEqual(state["revision"], before["revision"] + 1)
                self.assertEqual(self.request("step", self.step_payload(before, scored))[0], 409)
                session = self.sessions._sessions[state["battle_id"]]
                replay = session.environment.private_replay()
                self.assertEqual(
                    [(e["move_id"], e["shielded"]) for e in replay["events"] if e["kind"] == "charged" and e["actor"] == 0][-1],
                    (move, False),
                )
                hp = replay["state"]["sides"][1]["team"][0]["hp"]
                cost = replay["state"]["sides"][0]["team"][0]["energy_points"]
                results[swipe] = (hp, cost, state["observation"]["elapsed_ms"])
            finally:
                self.request("close", self.reference(state))
        self.assertGreater(results[0][0], results[12][0])
        self.assertGreater(results[12][0], results[24][0])
        self.assertEqual(results[24], results[None])
        self.assertEqual(len({(energy, elapsed) for _, energy, elapsed in results.values()}), 1)

    def test_saved_party_handoff_preserves_stats_and_blocks_stale_or_unsupported_data(self):
        own = deepcopy(self.rows)
        own[0].update(atk=0, hp=15, level_override=10.5, **{"def": 14})
        data = {"catalog": self.catalog, "species": self.species, "cpms": self.cpms, "engine": web.engine}
        party = self.store.save_party({"name": "Handoff", "members": own})
        config = {"party_id": party["id"], "party_revision": party["revision"], "cpu_mode": "mirror"}
        prepared, _, _, _ = battle.setup_rosters(config, self.store.get_party, **data)
        self.assertEqual([prepared[0][k] for k in ("species", "fast", "charged1", "charged2")],
                         [own[0][k] for k in ("species", "fast", "charged1", "charged2")])
        self.assertEqual([prepared[0][k] for k in ("atk", "def", "hp", "level")], [0, 14, 15, 10.5])
        current = self.store.save_party({**party, "name": "Updated", "members": own})
        with self.assertRaises(battle.BattleRequestError) as caught:
            battle.setup_rosters(config, self.store.get_party, **data)
        self.assertEqual(caught.exception.status, 409)
        with self.assertRaises(battle.BattleRequestError) as caught:
            battle.setup_rosters({**config, "party_revision": current["revision"], "cpu_mode": "manual",
                                  "opponent_party_id": party["id"], "opponent_party_revision": party["revision"]},
                                 self.store.get_party, **data)
        self.assertEqual(caught.exception.status, 409)
        for extra in ({"ruleset": "ultra"}, {"mega_rules": {"cup_id": "custom", "max_megas_in_three": 0}}):
            with self.subTest(extra=extra), self.assertRaises(battle.BattleRequestError) as caught:
                battle.saved_party(lambda ident: {**current, **extra}, party["id"], current["revision"])
            self.assertEqual(caught.exception.status, 422)
        for extra in ({"mega_level": 4}, {"charged3": "WATER_GUN"}):
            with self.subTest(extra=extra), self.assertRaises(battle.BattleRequestError) as caught:
                battle.prepare_roster([dict(own[0], **extra), *own[1:]], **data)
            self.assertEqual(caught.exception.status, 422)

    def test_party_single_charged_move_is_not_replaced_for_battle(self):
        cards = deepcopy(self.rows)
        sid, first = cards[0]["species"], cards[0]["charged1"]
        data = {"catalog": {**self.catalog, sid: {**self.catalog[sid], "chargedMoves": [first]}},
                "species": self.species, "cpms": self.cpms, "engine": web.engine}
        singleton = {**self.species[sid], "chargedMoves": [first],
                     "tags": [tag for tag in self.species[sid].get("tags", ()) if tag != "shadoweligible"]}
        matching = {**data, "species": {**self.species, sid: singleton}}
        for prepare in (battle.prepare_roster, battle.prepare_free_roster):
            for value in ("", " \t "):
                with self.subTest(prepare=prepare.__name__, value=value):
                    cards[0]["charged2"] = value
                    self.assertEqual(prepare(cards, **matching)[0]["charged2"], "")
                    with self.assertRaises(battle.BattleRequestError) as caught:
                        prepare(cards, **data)
                    self.assertEqual(caught.exception.status, 422)
                    self.assertEqual(caught.exception.diagnostic, f"single_charged:{sid}")
                    self.assertEqual(cards[0]["charged2"], value)
            for value in (False, 0, [], {}, None):
                with self.subTest(prepare=prepare.__name__, value=value):
                    cards[0]["charged2"] = value
                    with self.assertRaisesRegex(battle.BattleRequestError, "技の形式が不正です") as caught:
                        prepare(cards, **matching)
                    self.assertEqual(caught.exception.status, 422)

    def test_roster_move_types_take_precedence_over_stale_single_charge_diagnostic(self):
        cards = deepcopy(self.rows)
        sid, first = cards[0]["species"], cards[0]["charged1"]
        data = {"catalog": {**self.catalog, sid: {**self.catalog[sid], "chargedMoves": [first]}},
                "species": self.species, "cpms": self.cpms, "engine": web.engine}
        cards[0]["charged2"] = ""
        for prepare in (battle.prepare_roster, battle.prepare_free_roster, battle.prepare_fixed_cpu):
            for field in battle.MOVE_FIELDS:
                for value in (False, 0, [], {}, None):
                    with self.subTest(prepare=prepare.__name__, field=field, value=value):
                        row = dict(cards[0], **{field: value})
                        if prepare is battle.prepare_fixed_cpu:
                            rows = [{key: row[key] for key in ("species", *battle.MOVE_FIELDS)}]
                        else:
                            rows = [row, *cards[1:]]
                        with self.assertRaisesRegex(battle.BattleRequestError, "技の形式が不正です") as caught:
                            prepare(rows, **data)
                        self.assertEqual(caught.exception.status, 422)
                        self.assertIsNone(caught.exception.diagnostic)

    def test_adapter_handles_default_ivs_and_distinct_species_clause(self):
        own = deepcopy(self.rows)
        own[0].update(atk=None, hp=None, **{"def": None})
        data = {"catalog": self.catalog, "species": self.species, "cpms": self.cpms, "engine": web.engine}
        roster = battle.prepare_roster(own, **data)
        self.assertEqual([roster[0][key] for key in ("atk", "def", "hp")],
                         self.species[own[0]["species"]]["defaultIVs"]["cp1500"][1:])
        self.assertIsNone(own[0]["atk"])
        own[0]["atk"] = 1
        with self.assertRaises(ValueError):
            battle.prepare_roster(own, **data)
        own[0] = dict(self.rows[0], level_override=str(self.rows[0]["level_override"]))
        self.assertEqual(battle.prepare_roster(own, **data)[0]["cp"], ROWS[0]["cp"])
        own[0] = dict(self.rows[0], level_override=True)
        with self.assertRaises(ValueError):
            battle.prepare_roster(own, **data)
        own[0] = dict(self.rows[0])
        sid, other = (row["species"] for row in own[:2])
        self.species[other] = dict(self.species[other], dex=self.species[sid]["dex"])
        with self.assertRaisesRegex(ValueError, "Duplicate roster clause"):
            battle.prepare_roster(own, **data)

    def test_gateway_auth_origin_scope_and_session_isolation(self):
        party_id = {"party_id": self.party["id"]}
        for operation in battle.OPERATIONS:
            self.assertEqual(self.request(operation, {}, {})[0], 401)
        self.assertEqual(self.request("start", party_id, {**self.root, "Origin": "https://unrelated.example"})[0], 403)
        self.assertEqual(self.request("start", {**party_id, "seed": 0})[0], 400)
        with patch.dict(os.environ, {"PVP_TEAM_BATTLE_ENABLED": "0"}):
            self.assertEqual(self.request("start", party_id)[0], 503)
        cookie_name = self.browser_login.COOKIE_NAME

        def cookie_headers():
            value = SimpleCookie(self.browser_login.issue(secure=False))[cookie_name].value
            return {"Cookie": f"{cookie_name}={value}"}

        first, second = cookie_headers(), cookie_headers()
        other_party = self.store.save_party({"name": "Opponent", "members": self.rows})
        state = self.start(first, opponent_party_id=other_party["id"])
        reference = self.reference(state)
        self.assertEqual(state["observation"]["opponent_public_six"][0]["species"], ROWS[0]["species"])
        scope = self.sessions._sessions[state["battle_id"]].scope
        forged_headers = {**second, battle.SCOPE_HEADER: scope}
        self.assertEqual(self.request("state", reference, forged_headers)[0], 404)
        self.assertEqual(self.request("step", self.step_payload(state, "0,1,2|0"), forged_headers)[0], 404)
        self.assertEqual(self.request("close", reference, forged_headers)[0], 404)
        scenario = {**reference, "revision": state["revision"], "include_hypothetical": True}
        self.assertEqual(self.request("scenario-review", scenario, forged_headers)[0], 404)
        self.assertEqual(self.request("scenario-review", scenario, first)[0], 409)
        self.assertEqual(self.request("state", reference, self.root)[0], 404)
        self.assertEqual(self.request("state", reference, {**first, "Cookie": first["Cookie"] + "; test=one"}), (200, state))
        other = self.start(second)
        self.assertNotEqual(other["battle_id"], state["battle_id"])
        self.assertEqual(self.request("state", reference, first), (200, state))
        self.assertEqual(self.request("start", party_id)[0], 503)
        self.assertEqual(self.request("close", reference, first)[0], 200)
        self.assertEqual(self.request("state", reference, first)[0], 404)
        self.start()

    def test_concurrent_same_revision_only_applies_once(self):
        state = self.start()
        pending = self.step_payload(state, "0,1,4|0")
        barrier = Barrier(2)

        def send():
            barrier.wait(timeout=5)
            return self.request("step", pending)

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = executor.submit(send), executor.submit(send)
            responses = [first.result(), second.result()]
        self.assertEqual(sorted(status for status, _ in responses), [200, 409])
        code, current = self.request("state", self.reference(state))
        self.assertEqual(code, 200)
        self.assertEqual(current["revision"], 1)
        self.assertEqual(current, next(body for status, body in responses if status == 200))

    def test_timeout_and_unsupported_stop_without_a_win_or_loss(self):
        original_reset = battle.SixToThreeEnvironment.reset

        def reset_short(environment, *, seed):
            return original_reset(environment, seed=seed, horizon=1)

        with patch.object(battle.SixToThreeEnvironment, "reset", reset_short):
            start = self.start()
        state = self.step(self.step(start, "0,1,4|0"), "wait")
        self.assertEqual((state["status"], state["result"]["outcome"]), ("truncated", "timeout"))
        self.assertIsNone(state["observation"])
        self.assertNotIn("reward", state["result"])

        self.species["fearow"]["formChange"] = {"trigger": "activate_charged", "alternativeFormId": "fearow"}
        self.master.write_text(json.dumps(self.gm))
        with patch.object(battle, "_require_battle_members"):
            state = self.step(self.start(), "0,1,3|0")
        self.assertEqual((state["status"], state["result"]["outcome"]), ("truncated", "unsupported"))
        self.assertIsNone(state["observation"])
        self.assertNotIn("reward", state["result"])

    def test_saved_unsupported_form_and_explicit_move_are_rejected_before_start(self):
        supported = self.start()
        self.assertEqual(supported["status"], "select_three")

        self.species["fearow"]["formChange"] = {
            "trigger": "activate_charged", "alternativeFormId": "fearow"}
        self.master.write_text(json.dumps(self.gm))
        status, rejected = self.request("start", {"party_id": self.party["id"]})
        self.assertEqual(status, 422, rejected)
        self.assertIn("fearow", rejected["error"])
        self.assertNotIn("battle_id", rejected)

        del self.species["fearow"]["formChange"]
        drill_peck = next(move for move in self.gm["moves"] if move["moveId"] == "DRILL_PECK")
        drill_peck["tags"] = ["instant"]
        self.master.write_text(json.dumps(self.gm))
        status, rejected = self.request("start", {"quick_three": True, "own_members": self.rows[1:4]})
        self.assertEqual(status, 422, rejected)
        self.assertIn("fearow: DRILL_PECK", rejected["error"])
        self.assertNotIn("battle_id", rejected)

    def test_active_restart_restores_same_three_and_rejects_old_actions(self):
        quick_payload = {"quick_three": True, "own_members": self.rows[:3]}
        status, quick = self.request("start", quick_payload)
        self.assertEqual(status, 200, quick)
        self.battles.append((quick["battle_id"], None))
        six = self.step(self.start(), "0,1,4|0")
        for initial in (quick, six):
            advanced = self.step(initial, "wait")
            self.assertGreater(advanced["observation"]["elapsed_ms"], initial["observation"]["elapsed_ms"])
            stale_status, _ = self.request("restart", {**self.reference(initial), "revision": initial["revision"]})
            self.assertEqual(stale_status, 409)
            restarted_status, restarted = self.request("restart", {**self.reference(advanced), "revision": advanced["revision"]})
            self.assertEqual(restarted_status, 200, restarted)
            self.assertEqual(restarted["battle_id"], initial["battle_id"])
            self.assertEqual(restarted["revision"], advanced["revision"] + 1)
            self.assertEqual(restarted["observation"], initial["observation"])
            rejected_status, _ = self.request("step", self.step_payload(advanced, "wait"))
            self.assertEqual(rejected_status, 409)
            self.assertEqual(self.step(restarted, "wait")["observation"], advanced["observation"])

    def test_idle_expiry_releases_the_session_without_another_request(self):
        sessions = battle.BattleSessions(capacity=1, idle_seconds=0.2)
        removed = Event()
        remove = sessions._remove

        def close_expired(*args):
            remove(*args)
            removed.set()

        with patch.object(web, "TEAM_BATTLES", sessions), patch.object(sessions, "_remove", close_expired):
            state = self.start()
            self.assertTrue(removed.wait(5), "idle session was not released")
            self.assertEqual(self.request("state", self.reference(state))[0], 404)
            self.assertEqual(self.request("close", self.reference(self.start()))[0], 200)

    def test_worker_failure_invalidates_the_revision_without_claiming_timeout(self):
        state = self.start()
        with patch.object(battle.SixToThreeEnvironment, "step", side_effect=NativeStepError("private path")):
            code, error = self.request("step", self.step_payload(state, "0,1,2|0"))
        self.assertEqual(code, 503)
        self.assertNotIn("private path", json.dumps(error))
        code, failed = self.request("state", self.reference(state))
        self.assertEqual((code, failed["status"], failed["revision"]), (200, "unavailable", 1))
        self.assertIsNone(failed["result"])
        self.assertEqual(self.request("step", self.step_payload(state, "0,1,2|0"))[0], 409)
