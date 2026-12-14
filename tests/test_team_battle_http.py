"""Exercise saved-party practice sessions through both HTTP servers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from copy import deepcopy
import http.client
from http.cookies import SimpleCookie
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
import pvpoke_tactical_farm_down as farm
import pvpoke_tactical_banked_charge as banked
import pvpoke_tactical_switch_catch as catch
import pvpoke_tactical_switch_window as window
import pvpoke_tactical_fixed_lessons as lessons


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

    def request(self, operation, payload, headers=None):
        connection = http.client.HTTPConnection(*self.gateway.server_address, timeout=20)
        try:
            connection.request("POST", battle.APP_PATH + operation, json.dumps(payload),
                               {"Content-Type": "application/json", **(self.root if headers is None else headers)})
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
        with patch.dict(os.environ, {"PVP_TEAM_BATTLE_ENABLED": "0"}):
            self.assertEqual(get(battle.PAGE_PATH)[0], 404)
            self.assertNotIn(b'href="/app/team-battle"', get("/app/party")[2])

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
        self.assertEqual(set(report), {"status", "actual", "tested", "proposed", "recommendation"})
        self.assertNotIn("handoff", json.dumps(report))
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

    def test_fixed_farm_down_auth_opt_in_and_fail_closed(self):
        payload = {"problem_id": "wigglytuff-pangoro-v1"}
        operation = farm.COMPARE_OPERATION
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1",
                  farm.SERVER_SNAPSHOT_DIRECTORY: str(self.work)}
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_PROBLEMS: "0"}):
            self.assertEqual(self.request(operation, payload)[0], 404)
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_PROBLEMS: "1",
                                    farm.SERVER_SNAPSHOT_DIRECTORY: ""}):
            self.assertEqual(self.request(operation, payload)[0], 404)
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_PROBLEMS: "1"}):
            self.assertEqual(self.request(operation, payload, headers={})[0], 401)
            self.assertEqual(self.request(operation, payload,
                                         headers={**self.root, "Origin": "https://invalid.example"})[0], 403)
            for rejected in ({"problem_id": "unknown"}, {"problem_id": []}, {},
                             {**payload, "seed": 173}, {**payload, "snapshot_dir": "ignored"},
                             {**payload, "own_members": self.rows[:3]}, {**payload, "prefix": []}):
                self.assertEqual(self.request(operation, rejected)[0], 400)
            code, output = self.request(operation, payload)
            self.assertEqual(code, 422, output)
            self.assertEqual(set(output), {"error"})
            self.assertNotIn(str(self.work), json.dumps(output))
            self.assertFalse(self.sessions._sessions)

    def test_fixed_farm_replay_only_accepts_a_pinned_named_case(self):
        payload = {farm.REPLAY_SELECTOR: "wigglytuff-pangoro-v1"}
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", farm.ENABLE_FIXED_PROBLEMS: "1",
                  farm.SERVER_SNAPSHOT_DIRECTORY: str(self.work)}
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_REPLAY: "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_REPLAY: "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            for invalid in ({farm.REPLAY_SELECTOR: []}, {farm.REPLAY_SELECTOR: "unknown"},
                            {**payload, "seed": 173}, {**payload, "prefix": []},
                            {**payload, "opponent_members": self.rows[:3]}):
                self.assertEqual(self.request("start", invalid)[0], 400)
            code, result = self.request("start", payload)
            self.assertEqual(code, 422, result)
            self.assertEqual(set(result), {"error"})
            self.assertFalse(self.sessions._sessions)

    def test_pinned_farm_replay_allows_both_actions_and_repeats_same_decision(self):
        directory = os.environ.get(farm.SERVER_SNAPSHOT_DIRECTORY)
        if not directory:
            self.skipTest("Supply the exact public 12/3 fixtures for the native replay test")
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", farm.ENABLE_FIXED_PROBLEMS: "1",
                  farm.ENABLE_FIXED_REPLAY: "1", farm.SERVER_SNAPSHOT_DIRECTORY: directory}
        with patch.dict(os.environ, config):
            for problem, (_, frontier) in farm.FIXED_PROBLEMS.items():
                for first in ("fast", "charge"):
                    # A fresh fixture budget keeps the fast-forward matches independent.
                    with patch.object(gateway, "RATE_BUDGET", RateBudget()):
                        self._assert_farm_replay_branch(problem, frontier, first)

    def _assert_farm_replay_branch(self, problem, frontier, first):
        code, state = self.request("start", {farm.REPLAY_SELECTOR: problem})
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], None))
        initial = state["observation"]
        self.assertEqual(initial["opponent"]["active_species"], frontier.target)
        self.assertEqual(set(initial["opponent"]), {"active_species", "shields", "revealed"})
        self.assertNotIn("seed", state)
        self.assertNotIn("prefix", state)
        self.assertEqual(state["mode"], "fixed_farm")
        for row in initial["opponent"]["revealed"]:
            self.assertLessEqual(set(row), {"species", "fainted", "hp_bucket_5pct", "seen_moves"})
        self.assertNotIn("toxapex", [row["species"] for row in initial["opponent"]["revealed"]])
        action = first if first == "fast" else next(
            a for a in initial["legal_actions"] if a.startswith("charge_"))
        chosen = action
        state = self.step(state, action)
        self.assertIsNone(state["result"])
        self.assertEqual(state["revision"], 1)
        self.assertNotEqual(state["observation"], initial)
        for _ in range(500):
            if state["status"] != "battle":
                break
            legal = state["observation"]["legal_actions"]
            action = next((a for a in ("shield_yes", "fast", "wait") if a in legal), legal[0])
            state = self.step(state, action)
        self.assertEqual(state["status"], "terminated", state)
        review = state["result"]["farm_review"]
        self.assertEqual(set(review), {"status", "first_action", "target", "target_ko_turn", "turns", "own_active"})
        self.assertEqual((review["status"], review["first_action"], review["target"]),
                         ("observed", chosen, frontier.target))
        self.assertEqual(review["turns"], state["result"]["turns"])
        self.assertEqual(set(review["own_active"]), {"species", "hp", "max_hp", "energy_points"})
        self.assertIn(review["own_active"]["energy_points"], range(101))
        self.assertIsInstance(review["target_ko_turn"], int)
        self.assertGreaterEqual(review["target_ko_turn"], initial["turn"])
        code, refreshed = self.request("state", self.reference(state))
        self.assertEqual(code, 200, refreshed)
        self.assertEqual(refreshed["result"]["farm_review"], review)
        code, replay = self.request("rematch", {**self.reference(state), "revision": state["revision"]})
        self.assertEqual(code, 200, replay)
        self.assertEqual(replay["observation"], initial)
        self.assertIsNone(replay["result"])
        self.assertEqual(self.request("close", self.reference(replay))[0], 200)
        self.battles.pop()

    def test_farm_review_missing_timeout_and_close_never_supply_observed_values(self):
        directory = os.environ.get(farm.SERVER_SNAPSHOT_DIRECTORY)
        if not directory:
            self.skipTest("Supply the exact public 12/3 fixtures for the native replay test")
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", farm.ENABLE_FIXED_PROBLEMS: "1",
                  farm.ENABLE_FIXED_REPLAY: "1", farm.SERVER_SNAPSHOT_DIRECTORY: directory}
        with patch.dict(os.environ, config):
            for outcome in ("self_ko_win", "timeout", "close"):
                with self.subTest(outcome=outcome):
                    code, state = self.request("start", {farm.REPLAY_SELECTOR: "wigglytuff-pangoro-v1"})
                    self.assertEqual(code, 200, state)
                    self.assertIsNone(state["result"])
                    if outcome != "close":
                        session = self.sessions._sessions[state["battle_id"]]
                        ended = outcome == "self_ko_win"
                        info = {"outcome": outcome, "turns": 40, "elapsed_ms": 20000}
                        with (patch.object(session.environment, "step",
                                           return_value=(None, 1 if ended else None, ended, not ended, info)),
                              patch.object(session.environment, "private_replay", return_value={}) as record):
                            terminal = self.step(state, "fast")
                        self.assertEqual(record.call_count, int(ended))
                        self.assertEqual(terminal["result"]["farm_review"], {"status": "unavailable"})
                    code, closed = self.request("close", self.reference(state))
                    self.assertEqual(code, 200, closed)
                    self.assertNotIn("farm_review", closed)

    def test_banked_charge_returns_voluntarily_with_energy_and_uses_the_move(self):
        payload = {"tactical_problem": "banked-charge-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", banked.ENABLE: "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            code, start = self.request("start", payload)
            self.assertEqual(code, 200, start)
            self.battles.append((start["battle_id"], None))
            self.assertEqual(start["mode"], banked.MODE)
            self.assertFalse({"seed", "prefix"} & start.keys())
            view = start["observation"]
            self.assertEqual((view["turn"], view["elapsed_ms"]), (9, 4000))
            self.assertEqual(view["own"]["team"][0]["energy_points"], 36)
            self.assertEqual(set(view["opponent"]), {"active_species", "revealed", "shields"})
            self.assertEqual(len(view["opponent"]["revealed"]), 1)
            self.assertTrue({"switch_1", "charge_0"}.issubset(view["legal_actions"]))
            state = self.step(start, "switch_1")
            self.assertGreater(state["observation"]["own"]["switch_timer_ms"], 0)
            self.assertNotIn("switch_0", state["observation"]["legal_actions"])
            for _ in range(100):
                view = state["observation"]
                self.assertEqual(view["own"]["active_slot"], 1)
                self.assertEqual(view["own"]["team"][0]["energy_points"], 36)
                self.assertNotEqual(view["phase"], "replace")
                if "switch_0" in view["legal_actions"]:
                    break
                action = next(a for a in ("shield_yes", "shield_no", "fast", "wait")
                              if a in view["legal_actions"])
                state = self.step(state, action)
            self.assertEqual((view["turn"], view["elapsed_ms"], view["own"]["switch_timer_ms"]),
                             (43, 49500, 0))
            state = self.step(state, "switch_0")
            view = state["observation"]
            self.assertEqual(view["own"]["active_slot"], 0)
            self.assertEqual(view["own"]["team"][0]["energy_points"], 36)
            self.assertIn("charge_0", view["legal_actions"])
            after = self.step(state, "charge_0")["observation"]
            self.assertEqual(after["own"]["team"][0]["energy_points"], 1)
            self.assertTrue(any(e["kind"] == "charged" and e["actor"] == "self" and
                                e["move_id"] == "AQUA_TAIL" for e in after["recent_events"]))

    def test_banked_charge_rejects_selectors_and_unverified_positions(self):
        payload = {banked.SELECTOR: banked.PROBLEM_ID}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", banked.ENABLE: "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", banked.ENABLE: "1"}):
            for invalid in ({**payload, "seed": 31}, {banked.SELECTOR: []},
                            {**payload, "own_members": self.rows[:3]}):
                self.assertEqual(self.request("start", invalid)[0], 400)
            with patch.object(banked, "_bank_and_cast", side_effect=ValueError("Unverified")):
                status, result = self.request("start", payload)
                self.assertEqual(status, 422)
                self.assertEqual(set(result), {"error"})
                self.assertFalse(self.sessions._sessions)

    def test_switch_catch_uses_live_public_events_to_grade_both_receivers_and_shields(self):
        payload = {catch.SELECTOR: catch.PROBLEM_ID}
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", catch.ENABLE: "1"}
        with patch.dict(os.environ, {**config, catch.ENABLE: "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, config):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            self.assertEqual(self.request("start", {**payload, "prefix": []})[0], 400)
            for action, shield, expected in (
                ("switch_2", "shield_no", {"status": "caught", "turn": 11, "receiver": "azumarill",
                                           "move_id": "DRILL_PECK", "hp_lost": 52}),
                ("wait", "shield_no", {"status": "lead_hit", "turn": 11, "receiver": "quagsire",
                                       "move_id": "DRILL_PECK", "hp_lost": 63}),
                ("switch_2", "shield_yes", {"status": "shielded"}),
            ):
                with self.subTest(action=action, shield=shield):
                    code, initial = self.request("start", payload)
                    self.assertEqual(code, 200, initial)
                    self.battles.append((initial["battle_id"], None))
                    self.assertEqual(initial["mode"], catch.MODE)
                    self.assertEqual(set(initial["observation"]["opponent"]), {"active_species", "revealed", "shields"})
                    self.assertNotIn("DRILL_PECK", initial["observation"]["opponent"]["revealed"][0]["seen_moves"])
                    self.assertNotIn("exercise_result", initial)
                    prompt = self.step(initial, action)
                    self.assertEqual(prompt["observation"]["phase"], "shield")
                    self.assertNotIn("exercise_result", prompt)
                    after = self.step(prompt, shield)
                    self.assertEqual(after["exercise_result"], expected)
                    self.assertEqual(self.request("state", self.reference(initial))[1]["exercise_result"], expected)
                    self.assertEqual(self.request("close", self.reference(initial))[0], 200)
                    self.assertEqual(self.request("state", self.reference(initial))[0], 404)
                    self.battles.pop()

    def test_switch_catch_refuses_unverified_scenario_and_can_cancel_in_the_shield_prompt(self):
        payload = {catch.SELECTOR: catch.PROBLEM_ID}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", catch.ENABLE: "1"}):
            with patch.object(catch, "_branch", side_effect=ValueError("Missing public event")):
                self.assertEqual(self.request("start", payload)[0], 422)
                self.assertFalse(self.sessions._sessions)
            code, start = self.request("start", payload)
            self.assertEqual(code, 200, start)
            pending = self.step(start, "switch_2")
            self.assertEqual(pending["observation"]["phase"], "shield")
            self.assertEqual(self.request("close", self.reference(pending))[1],
                             {"battle_id": start["battle_id"], "closed": True})
            self.assertEqual(self.request("state", self.reference(pending))[0], 404)

    def test_switch_window_compares_legal_switch_with_fast_move_still_in_progress(self):
        payload = {window.SELECTOR: window.PROBLEM_ID}
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", window.ENABLE: "1"}
        with patch.dict(os.environ, {**config, window.ENABLE: "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, config):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            self.assertEqual(self.request("start", {**payload, "seed": 131})[0], 400)
            for first, follow, timer, status in (("wait", "switch_0", 45000, "switched"),
                                                ("fast", "wait", 0, "fast_delay")):
                with self.subTest(first=first):
                    code, initial = self.request("start", payload)
                    self.assertEqual(code, 200, initial)
                    self.battles.append((initial["battle_id"], None))
                    self.assertEqual(initial["mode"], window.MODE)
                    self.assertEqual(initial["observation"]["own"]["switch_timer_ms"], 1000)
                    self.assertNotIn("switch_0", initial["observation"]["legal_actions"])
                    intermediate = self.step(initial, first)
                    self.assertEqual(intermediate["observation"]["own"]["switch_timer_ms"], 500)
                    self.assertNotIn("exercise_result", intermediate)
                    if first == "fast":
                        self.assertEqual(self.request("step", self.step_payload(intermediate, "switch_0"))[0], 422)
                    after = self.step(intermediate, follow)
                    self.assertEqual(after["observation"]["own"]["switch_timer_ms"], timer)
                    self.assertEqual(after["exercise_result"], {"status": status})
                    self.assertEqual(self.request("close", self.reference(after))[0], 200)
                    self.battles.pop()

    def test_fixed_lesson_roster_is_opt_in_and_all_openings_are_verified(self):
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", lessons.ENABLE: "1"}
        sample = {"tactical_problem": "shield-choice-v1"}
        with patch.dict(os.environ, {**config, lessons.ENABLE: "0"}):
            self.assertEqual(self.request("start", sample)[0], 404)
        with patch.dict(os.environ, config):
            self.assertEqual(self.request("start", sample, headers={})[0], 401)
            self.assertEqual(self.request("start", dict(sample, prefix=[]))[0], 400)
            for problem, fixture in lessons.PROBLEMS.items():
                with self.subTest(problem=problem):
                    status, opened = self.request("start", {"tactical_problem": problem})
                    self.assertEqual(status, 200, opened)
                    self.battles.append((opened["battle_id"], None))
                    view = opened["observation"]
                    self.assertEqual((opened["exercise_id"], view["turn"], view["phase"]),
                                     (problem, fixture.turn, fixture.phase))
                    self.assertTrue(set(fixture.choices) <= set(view["legal_actions"]))
                    self.assertFalse({"seed", "prefix", "exercise_result"} & opened.keys())
                    self.assertNotIn("energy_points", view["opponent"])
                    self.assertEqual(self.request("close", self.reference(opened))[0], 200)
                    self.battles.pop()

    def test_shield_lesson_compares_one_public_attack_and_preserves_the_actual_choice(self):
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", lessons.ENABLE: "1"}):
            for action, choice in (("shield_yes", "used"), ("shield_no", "saved")):
                with self.subTest(choice=choice):
                    status, opened = self.request("start", {"tactical_problem": "shield-choice-v1"})
                    self.assertEqual(status, 200, opened)
                    self.battles.append((opened["battle_id"], None))
                    self.assertNotIn("DRILL_PECK", opened["observation"]["opponent"]["revealed"][0]["seen_moves"])
                    after = self.step(opened, action)
                    report = after["exercise_result"]
                    self.assertEqual((report["status"], report["actual"]), ("shield_compared", choice))
                    self.assertEqual(report["used"], {"choice": "used", "move_id": "DRILL_PECK",
                                                       "hp_lost": 1, "shields_used": 1})
                    self.assertEqual(report["saved"], {"choice": "saved", "move_id": "DRILL_PECK",
                                                        "hp_lost": 63, "shields_used": 0})
                    self.assertEqual(self.request("close", self.reference(after))[0], 200)
                    self.battles.pop()

    def test_unproved_lesson_opens_no_session(self):
        with (patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", lessons.ENABLE: "1"}),
              patch.object(lessons.LessonReplay, "_prove_hold_lead", side_effect=ValueError("Changed witness"))):
            status, rejected = self.request("start", {"tactical_problem": "hold-lead-v1"})
            self.assertEqual(status, 422)
            self.assertNotIn("battle_id", rejected)
            self.assertFalse(self.sessions._sessions)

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
        state = self.step(self.start(), "0,1,3|0")
        self.assertEqual((state["status"], state["result"]["outcome"]), ("truncated", "unsupported"))
        self.assertIsNone(state["observation"])
        self.assertNotIn("reward", state["result"])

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
