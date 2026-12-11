"""Exercise saved-party practice sessions through both HTTP servers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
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
import pvpoke_tactical_trial_snapshot as candidate
import pvpoke_tactical_farm_down as farm


def candidate_test_files(directory, gm, opposing):
    site = Path(directory)
    site.mkdir()
    source = Path("vendor/pvpoke/src/js/pokemon/Pokemon.js")
    game = {**gm, "greatLeagueIneligible": []}
    entries = [{"speciesId": row["species"], "moveset": [row[key] for key in battle.MOVE_FIELDS]}
               for row in opposing]
    files = {"gamemaster.json": json.dumps(game).encode(), "Pokemon.js": source.read_bytes(),
             "rankings-1500.json": json.dumps(entries).encode()}
    for name, content in files.items():
        (site / name).write_bytes(content)
    return {name: sha256(content).hexdigest() for name, content in files.items()}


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

    def test_fixed_farm_ui_has_no_default_markup_or_script(self):
        def page():
            connection = http.client.HTTPConnection(*self.gateway.server_address, timeout=5)
            try:
                connection.request("GET", battle.PAGE_PATH)
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                return response.getheader("Content-Security-Policy"), response.read()
            finally:
                connection.close()

        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", candidate.SERVER_SNAPSHOT_DIRECTORY: str(self.work)}
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_PROBLEMS: "0"}):
            csp, plain = page()
            self.assertNotIn(b'id="farm-down-card"', plain)
            self.assertNotIn(b'/farm-down-compare', plain)
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_PROBLEMS: "1"}):
            enabled_csp, opt_in = page()
            self.assertIn(b'id="farm-down-card"', opt_in)
            self.assertIn(b'/farm-down-compare', opt_in)
            self.assertEqual(enabled_csp.count("'sha256-"), csp.count("'sha256-") + 1)
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_PROBLEMS: "1",
                                    candidate.SERVER_SNAPSHOT_DIRECTORY: ""}):
            _, no_data = page()
            self.assertNotIn(b'id="farm-down-card"', no_data)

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

    def test_tactical_trial_is_explicitly_enabled_and_reuses_normal_authenticated_route(self):
        valid = {"tactical_problem": "low-hp-lead-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", valid)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", valid, headers={})[0], 401)
            self.assertEqual(self.request("start", {"tactical_problem": "unknown"})[0], 404)
            self.assertEqual(self.request("start", {**valid, "seed": 1})[0], 400)
            code, first = self.request("start", valid)
            self.assertEqual(code, 200, first)
            self.battles.append((first["battle_id"], None))
            self.assertTrue(first["tactical_practice"])
            self.assertEqual(first["observation"]["turn"], 19)
            self.assertIn("switch_1", first["observation"]["legal_actions"])
            self.assertNotIn("seed", first)
            self.assertNotIn("prefix", first)
            self.assertEqual(len(first["observation"]["opponent"]["revealed"]), 1)
            data = {"battle_id": first["battle_id"], "revision": first["revision"], "action": "switch_1"}
            code, switched = self.request("step", data)
            self.assertEqual(code, 200, switched)
            self.assertEqual(switched["observation"]["own"]["active_slot"], 1)
            current = switched
            for _ in range(550):
                if current["status"] != "battle":
                    break
                code, current = self.request("step", {
                    "battle_id": first["battle_id"], "revision": current["revision"],
                    "action": action_for(current["observation"]),
                })
                self.assertEqual(code, 200, current)
            self.assertEqual(current["status"], "terminated", current)
            review = {"battle_id": first["battle_id"], "revision": current["revision"],
                      "include_hypothetical": True}
            self.assertEqual(self.request("scenario-review", {**review, "decision_index": 0})[0], 400)
            code, report = self.request("scenario-review", review)
            self.assertEqual(code, 200, report)
            self.assertTrue(report["tactical_opening"], report)
            self.assertEqual(report["decision"]["turn"], 19)
            self.assertEqual(report["decision"]["played"]["action"], "switch_1")

    def test_fast_finish_gains_energy_by_legal_fast_actions_and_rematches(self):
        payload = {"tactical_problem": "fast-finish-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            code, start = self.request("start", payload)
            self.assertEqual(code, 200, start)
            self.battles.append((start["battle_id"], None))
            view = start["observation"]
            self.assertEqual(view["turn"], 78)
            self.assertEqual(view["opponent"]["active_species"], "fearow")
            self.assertTrue({"fast", "charge_0"}.issubset(view["legal_actions"]))
            self.assertEqual(len(view["opponent"]["revealed"]), 2)
            self.assertTrue(all(set(row) <= {"species", "fainted", "hp_bucket_5pct", "seen_moves"}
                                for row in view["opponent"]["revealed"]))
            slot = view["own"]["active_slot"]
            self.assertEqual(view["own"]["team"][slot]["energy_points"], 62)
            state = start
            for action in ("fast", "wait", "fast", "wait"):
                state = self.step(state, action)
            end = state["observation"]
            self.assertEqual(end["own"]["active_slot"], slot)
            self.assertEqual(end["own"]["team"][slot]["energy_points"], 80)
            self.assertTrue(any(row["species"] == "fearow" and row["fainted"]
                                for row in end["opponent"]["revealed"]))
            for _ in range(550):
                if state["status"] != "battle":
                    break
                state = self.step(state, action_for(state["observation"]))
            self.assertEqual(state["status"], "terminated")
            terminal = {"battle_id": start["battle_id"], "revision": state["revision"]}
            code, report = self.request("scenario-review", {**terminal, "include_hypothetical": True})
            self.assertEqual(code, 200, report)
            self.assertTrue(report["tactical_opening"])
            self.assertEqual(report["decision"]["turn"], 78)
            self.assertEqual(report["decision"]["played"]["action"], "fast")
            for pattern in report["patterns"]:
                self.assertTrue({"fast", "charge_0"}.issubset(
                    row["choice"]["action"] for row in pattern["first_choices"]), report)
            code, restored = self.request("rematch", terminal)
            self.assertEqual(code, 200, restored)
            self.assertEqual(restored["observation"], view)

    def test_banked_charge_returns_voluntarily_with_energy_and_uses_the_move(self):
        payload = {"tactical_problem": "banked-charge-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            code, start = self.request("start", payload)
            self.assertEqual(code, 200, start)
            self.battles.append((start["battle_id"], None))
            view = start["observation"]
            self.assertEqual((view["turn"], view["elapsed_ms"]), (9, 4000))
            self.assertEqual(view["own"]["team"][0]["energy_points"], 36)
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

    def test_generated_meta_requires_verified_league_date_revision_and_legal_distinct_rows(self):
        payload = {"tactical_generated": True, "own_members": self.rows[:3],
                   "opponent_source": "pvpoke_gl_snapshot"}
        lines = [",".join(row[key] for key in ("species", "fast", "charged1", "charged2"))
                 for row in self.rows[3:]]
        preset = {"id": "pvpoke:great", "cp": 1500, "source": "pvpoke",
                  "csv": "\n".join(["invalid,PECK,SWIFT,DRILL_RUN", lines[0], *lines])}
        snapshot = {"retrieved": "2026-10-27", "upstream_commit": "a" * 40, "items": [preset]}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            self.assertEqual(self.request("start", {**payload, "opponent_members": self.rows[3:]})[0], 400)
            self.assertEqual(self.request("start", {**payload, "opponent_source": "latest"})[0], 400)
            for invalid in (
                    {**snapshot, "retrieved": "2026-02-31"}, {**snapshot, "retrieved": None},
                    {**snapshot, "upstream_commit": "abc"},
                    {**snapshot, "items": [{**preset, "cp": 2500}]},
                    {**snapshot, "items": [{**preset, "source": "observed"}]},
                    {**snapshot, "items": [{**preset, "csv": "\n".join([lines[0]] * 3)}]}):
                with self.subTest(snapshot=invalid), patch.object(battle.meta_presets, "bundled", return_value=invalid):
                    code, out = self.request("start", payload)
                    self.assertEqual(code, 422, out)
                    self.assertNotIn("battle_id", out)
                    self.assertFalse(self.sessions._sessions)
            with patch.object(battle.meta_presets, "bundled", return_value=snapshot):
                code, start = self.request("start", payload)
                self.assertEqual(code, 200, start)
                self.battles.append((start["battle_id"], None))
                self.assertEqual(start["tactical_source"], "synthetic_meta_snapshot")
                self.assertEqual(start["tactical_meta"], {"provider": "PvPoke", "league": "great", "cp_cap": 1500,
                                                         "retrieved": "2026-10-27", "revision": "a" * 40})
                self.assertEqual(start["observation"]["phase"], "shield")
                self.assertEqual(len(start["observation"]["opponent"]["revealed"]), 1)
                self.assertNotIn("csv", start["tactical_meta"])
                self.assertNotIn("encounter_rate", start)
                self.assertEqual(self.step(start, "shield_no")["tactical_meta"], start["tactical_meta"])

    def test_fixed_farm_down_auth_opt_in_and_fail_closed(self):
        payload = {"problem_id": "wigglytuff-pangoro-v1"}
        operation = farm.COMPARE_OPERATION
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1",
                  candidate.SERVER_SNAPSHOT_DIRECTORY: str(self.work)}
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_PROBLEMS: "0"}):
            self.assertEqual(self.request(operation, payload)[0], 404)
        with patch.dict(os.environ, {**config, farm.ENABLE_FIXED_PROBLEMS: "1",
                                    candidate.SERVER_SNAPSHOT_DIRECTORY: ""}):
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
                  candidate.SERVER_SNAPSHOT_DIRECTORY: str(self.work)}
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
        directory = os.environ.get(candidate.SERVER_SNAPSHOT_DIRECTORY)
        if not directory:
            self.skipTest("Supply the exact public 12/3 fixtures for the native replay test")
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", farm.ENABLE_FIXED_PROBLEMS: "1",
                  farm.ENABLE_FIXED_REPLAY: "1", candidate.SERVER_SNAPSHOT_DIRECTORY: directory}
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
        self.assertEqual(battle._decision_signature(initial), frontier.signature)
        self.assertEqual(initial["opponent"]["active_species"], frontier.target)
        self.assertEqual(set(initial["opponent"]), {"active_species", "shields", "revealed"})
        self.assertNotIn("seed", state)
        self.assertNotIn("prefix", state)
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
        directory = os.environ.get(candidate.SERVER_SNAPSHOT_DIRECTORY)
        if not directory:
            self.skipTest("Supply the exact public 12/3 fixtures for the native replay test")
        config = {"PVP_TACTICAL_TRIAL_ENABLED": "1", farm.ENABLE_FIXED_PROBLEMS: "1",
                  farm.ENABLE_FIXED_REPLAY: "1", candidate.SERVER_SNAPSHOT_DIRECTORY: directory}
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

    def test_fixed_farm_down_only_serializes_comparison_fields(self):
        stats = {"hp": 13, "energy": 25, "turn": 11, "elapsed_ms": 8000,
                 "opponent_internal": "DO NOT RETURN"}
        raw = {"initial": stats, "fast_only": stats, "immediate_charge": stats,
               "target": "pangoro", "extra_charge_executed": "ICY_WIND",
               "cost_hp": 7, "cost_ko_turns": 2, "next_target": "DO NOT RETURN",
               "seed": 173, "opponent_clock": 20}
        with (patch.dict(os.environ, {farm.ENABLE_FIXED_PROBLEMS: "1",
                                     "PVP_TACTICAL_TRIAL_ENABLED": "1",
                                     candidate.SERVER_SNAPSHOT_DIRECTORY: str(self.work)}),
              patch.object(farm, "_run", return_value=raw) as compare):
            status, out = self.request(farm.COMPARE_OPERATION, {"problem_id": "wigglytuff-pangoro-v1"})
            self.assertEqual(status, 200, out)
            self.assertEqual(out["comparison"], "fast_only_vs_first_legal_charge")
            self.assertFalse(out["observed_usage"])
            self.assertEqual(set(out["fast_only"]), {"hp", "energy", "turn", "elapsed_ms"})
            self.assertTrue({"seed", "opponent_clock", "next_target", "battle_id"}.isdisjoint(out))
            self.assertNotIn("DO NOT RETURN", json.dumps(out))
            self.assertFalse(self.sessions._sessions)
            compare.assert_called_once()

    def test_new_meta_trial_requires_opt_in_and_never_changes_normal_responses(self):
        directory = self.work / "candidate"
        pins = candidate_test_files(directory, self.gm, self.rows[3:])
        payload = {"tactical_generated": True, "own_members": self.rows[:3],
                   "opponent_source": candidate.CANDIDATE_OPPONENT_SOURCE}
        ordinary = {"quick_three": True, "own_members": self.rows[:3]}
        code, before = self.request("start", ordinary)
        self.assertEqual(code, 200, before)
        self.assertEqual(self.request("close", self.reference(before))[0], 200)
        before.pop("battle_id")
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0", candidate.SERVER_SNAPSHOT_DIRECTORY: str(directory)}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", candidate.SERVER_SNAPSHOT_DIRECTORY: ""}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with (patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1",
                                     candidate.SERVER_SNAPSHOT_DIRECTORY: str(directory)}),
              patch.object(candidate, "PINS", pins)):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            self.assertEqual(self.request("start", payload, headers={**self.root, "Origin": "https://invalid.example"})[0], 403)
            for injected in ({"snapshot_dir": str(directory)}, {"seed": 12}, {"gamemaster_path": str(self.master)},
                             {"tactical_goal": ["bad"]}, {"tactical_generated": False}, {"quick_three": True}):
                self.assertEqual(self.request("start", {**payload, **injected})[0], 400)
            self.assertFalse(self.sessions._sessions)
        # Leave sufficient start capacity for the second phase; the fixture's
        # ordinary gateway budget remains unchanged in the actual app.
        with (patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1",
                                     candidate.SERVER_SNAPSHOT_DIRECTORY: str(directory)}),
              patch.object(candidate, "PINS", pins), patch.object(gateway, "RATE_BUDGET", RateBudget())):
            for extra, phase in (({}, "shield"), ({"tactical_goal": "banked_charge"}, "turn")):
                with self.subTest(phase=phase):
                    code, out = self.request("start", {**payload, **extra})
                    self.assertEqual(code, 200, out)
                    self.battles.append((out["battle_id"], None))
                    self.assertEqual(out["observation"]["phase"], phase)
                    self.assertEqual(out["tactical_meta"], {
                        "provider": "PvPoke", "league": "great", "cp_cap": 1500, "retrieved": "2026-12-03",
                        "revision": candidate.UPSTREAM_COMMIT, "dataset": "pinned_candidate",
                    })
                    self.assertNotIn(str(directory), json.dumps(out))
                    self.assertEqual(len(out["observation"]["opponent"]["revealed"]), 1)
                    self.assertNotIn("energy_points", out["observation"]["opponent"])
                    self.assertEqual(self.request("close", self.reference(out))[0], 200)
            (directory / "gamemaster.json").write_bytes(b"{}")
            code, error = self.request("start", payload)
            self.assertEqual(code, 422, error)
            self.assertIn("10/27同梱版は別に選べ", error["error"])
            self.assertNotIn("battle_id", error)
            self.assertFalse(self.sessions._sessions)
            code, after = self.request("start", ordinary)
            self.assertEqual(code, 200, after)
            self.battles.append((after["battle_id"], None))
            after.pop("battle_id")
            self.assertEqual(after, before)

    def test_generated_banked_charge_validates_goal_and_fails_closed(self):
        payload = {"tactical_generated": True, "own_members": self.rows[:3],
                   "opponent_source": "pvpoke_gl_snapshot", "tactical_goal": "banked_charge"}
        tokens = [",".join(row[key] for key in ("species", "fast", "charged1", "charged2"))
                  for row in self.rows[3:]]
        snapshot = {"retrieved": "2026-10-27", "upstream_commit": "a" * 40,
                    "items": [{"id": "pvpoke:great", "cp": 1500, "source": "pvpoke", "csv": "\n".join(tokens)}]}
        from pvpoke_tactical_frontier import FrontierUnavailable
        with (patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}),
              patch.object(battle.meta_presets, "bundled", return_value=snapshot)):
            self.assertEqual(self.request("start", {**payload, "tactical_goal": "uncertified"})[0], 400)
            code, banked = self.request("start", payload)
            self.assertEqual(code, 200, banked)
            self.battles.append((banked["battle_id"], None))
            self.assertEqual(banked["tactical_meta"]["retrieved"], "2026-10-27")
            legal = banked["observation"]["legal_actions"]
            self.assertIn("charge_0", legal)
            self.assertTrue(any(action.startswith("switch_") for action in legal))
            self.assertNotIn("seed", banked)
            with patch.object(battle, "generate_banked_charge_frontier", side_effect=FrontierUnavailable):
                code, missing = self.request("start", payload)
                self.assertEqual(code, 422, missing)
                self.assertNotIn("battle_id", missing)

    def test_generated_shield_practice_uses_each_explicit_roster_and_never_falls_back(self):
        payload = {"tactical_generated": True, "own_members": self.rows[:3],
                   "opponent_members": self.rows[3:]}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            self.assertEqual(self.request("start", {**payload, "seed": 71})[0], 400)
            self.assertEqual(self.request("start", {"tactical_generated": True, "own_members": self.rows[:3]})[0], 400)
            for lead, turn, hit_hp in ((0, 11, 71), (1, 21, 70)):
                rows = (self.rows[3 + lead:]+self.rows[3:3 + lead])
                body = {**payload, "opponent_members": rows}
                for action, remaining in (("shield_no", 2), ("shield_yes", 1)):
                    code, start = self.request("start", body)
                    self.assertEqual(code, 200, start)
                    self.battles.append((start["battle_id"], None))
                    self.assertEqual(start["tactical_source"], "synthetic_custom")
                    self.assertTrue(start["tactical_practice"])
                    self.assertNotIn("seed", start)
                    v = start["observation"]
                    self.assertEqual((v["phase"], v["turn"]), ("shield", turn))
                    self.assertEqual(v["opponent"]["active_species"], rows[0]["species"])
                    self.assertEqual([p["species"] for p in v["own"]["team"]], [p["species"] for p in self.rows[:3]])
                    self.assertEqual(len(v["opponent"]["revealed"]), 1)
                    self.assertNotIn("energy_points", v["opponent"])
                    state = self.step(start, action)
                    after = state["observation"]["own"]
                    self.assertEqual(after["shields"], remaining)
                    if action == "shield_no":
                        self.assertEqual(after["team"][0]["hp"], hit_hp)
                    else:
                        self.assertGreater(after["team"][0]["hp"], hit_hp)
                    self.assertEqual(self.request("close", self.reference(state))[0], 200)

            damaged = deepcopy(self.gm)
            for move in damaged["moves"]:
                if move["moveId"] in {row[key] for row in self.rows[3:] for key in ("charged1", "charged2")}:
                    move["power"] = 1
            self.master.write_text(json.dumps(damaged))
            code, unavailable = self.request("start", payload)
            self.assertEqual(code, 422, unavailable)
            self.assertNotIn("battle_id", unavailable)
            self.assertFalse(self.sessions._sessions)

    def test_forked_tactical_choices_match_the_original_and_leave_it_intact(self):
        payload = {"tactical_problem": "low-hp-lead-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            code, source = self.request("start", payload)
            self.assertEqual(code, 200, source)
            self.battles.append((source["battle_id"], None))
            ref = {**self.reference(source), "revision": source["revision"]}
            self.assertEqual(self.request("tactical-points", ref)[0], 409)
            state, choices = source, {}
            for index in range(400):
                if state["status"] != "battle":
                    break
                view = state["observation"]
                if len(view["legal_actions"]) >= 2:
                    choices[index] = view
                action = "wait" if index < 5 else action_for(view)
                state = self.step(state, action)
            self.assertIn(state["status"], ("terminated", "truncated"), state)
            ref = {**self.reference(state), "revision": state["revision"]}
            other_name = self.browser_login.COOKIE_NAME
            other_cookie = SimpleCookie(self.browser_login.issue(secure=False))[other_name].value
            other = {"Cookie": f"{other_name}={other_cookie}"}
            self.assertEqual(self.request("tactical-points", ref, other)[0], 404)
            self.assertEqual(self.request("tactical-points", ref, {})[0], 401)
            self.assertEqual(self.request("tactical-points", {**ref, "revision": -1})[0], 409)
            code, result = self.request("tactical-points", ref)
            self.assertEqual(code, 200, result)
            points = result["points"]
            self.assertEqual([p["decision"] for p in points], list(choices))
            for point in points:
                original = choices[point["decision"]]
                own = original["own"]
                active = own["team"][own["active_slot"]]
                self.assertEqual(set(point), {"decision", "turn", "elapsed_ms", "phase", "own"})
                self.assertEqual(point["own"], {"species": active["species"], "hp": active["hp"],
                    "max_hp": active["max_hp"], "energy_points": active["energy_points"],
                    "shields": own["shields"], "switch_timer_ms": own["switch_timer_ms"],
                    "can_switch": any(action.startswith("switch_") for action in original["legal_actions"])})
            same_turn = [p for p in points if p["turn"] == 23]
            self.assertTrue(same_turn[0]["own"]["can_switch"])
            self.assertFalse(same_turn[1]["own"]["can_switch"])
            self.assertEqual([p["phase"] for p in same_turn], ["turn", "shield"])
            self.assertEqual(self.request("tactical-fork", {**ref, "decision": "5"})[0], 422)
            self.assertEqual(self.request("tactical-fork", {**ref, "decision": -1})[0], 422)
            self.assertEqual(self.request("tactical-fork", {**ref, "decision": same_turn[0]["decision"]}, other)[0], 404)
            for point in same_turn:
                body = {**ref, "decision": point["decision"]}
                code, fork = self.request("tactical-fork", body)
                self.assertEqual(code, 200, fork)
                self.battles.append((fork["battle_id"], None))
                self.assertNotEqual(fork["battle_id"], state["battle_id"])
                self.assertEqual(fork["observation"], choices[point["decision"]])
                self.assertEqual(fork["revision"], 0)
                self.assertIs(fork["tactical_replay"], True)
                self.assertEqual(self.request("state", self.reference(state)), (200, state))
                self.assertEqual(self.request("close", self.reference(fork))[0], 200)
            session = self.sessions._sessions[state["battle_id"]]
            index = same_turn[1]["decision"]
            original = session.replay_points[index]
            session.replay_points[index] = (original[0], "0" * 64)
            try:
                self.assertEqual(self.request("tactical-fork", {**ref, "decision": index})[0], 422)
                self.assertEqual(list(self.sessions._sessions), [state["battle_id"]])
                self.assertEqual(self.request("state", self.reference(state)), (200, state))
            finally:
                session.replay_points[index] = original
            with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
                self.assertEqual(self.request("tactical-points", ref)[0], 404)

    def test_masked_random_draw_keeps_rematch_and_excludes_last_success_for_each_owner(self):
        payload = {"tactical_problem": battle.RANDOM_TACTICAL_PROBLEM_ID}
        ids = (battle.TACTICAL_PROBLEM_ID, battle.FAST_FINISH_PROBLEM_ID)

        def owner():
            name = self.browser_login.COOKIE_NAME
            secret = SimpleCookie(self.browser_login.issue(secure=False))[name].value
            return {"Cookie": f"{name}={secret}"}

        first, second = owner(), owner()
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}), \
                patch.object(battle, "TACTICAL_FIXED_IDS", ids), \
                patch.object(battle.secrets.SystemRandom, "shuffle", return_value=None):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            self.assertEqual(self.request("start", {**payload, "seed": 12}, first)[0], 400)
            code, start = self.request("start", payload, first)
            self.assertEqual(code, 200, start)
            self.battles.append((start["battle_id"], first))
            self.assertIs(start["masked_tactical"], True)
            self.assertIs(start["tactical_practice"], True)
            self.assertTrue({"wait", "switch_1"}.issubset(start["observation"]["legal_actions"]))
            self.assertNotIn("seed", start)
            self.assertNotIn("energy_points", start["observation"]["opponent"])
            self.assertNotIn(ids[0], json.dumps(start))
            self.assertEqual(self.request("state", self.reference(start), second)[0], 404)
            playing = {**self.reference(start), "revision": start["revision"]}
            self.assertEqual(self.request("tactical-lesson", playing, first)[0], 409)
            self.assertEqual(self.request("tactical-lesson", playing, second)[0], 404)
            self.assertEqual(self.request("tactical-lesson", playing, {})[0], 401)
            state = start
            for _ in range(380):
                if state["status"] != "battle":
                    break
                code, state = self.request("step", self.step_payload(state, action_for(state["observation"])), first)
                self.assertEqual(code, 200, state)
            self.assertIn(state["status"], ("terminated", "truncated"), state)
            reference = {**self.reference(state), "revision": state["revision"]}
            self.assertNotIn("低HPの先発を残すか", json.dumps(state, ensure_ascii=False))
            self.assertEqual(self.request("tactical-lesson", reference, second)[0], 404)
            self.assertEqual(self.request("tactical-lesson", {**reference, "revision": -1}, first)[0], 409)
            self.assertEqual(self.request("tactical-lesson", {**reference, "language": "ja"}, first)[0], 400)
            with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
                self.assertEqual(self.request("tactical-lesson", reference, first)[0], 404)
            code, lesson = self.request("tactical-lesson", reference, first)
            self.assertEqual(code, 200, lesson)
            self.assertEqual(lesson["ja"]["title"], "低HPの先発を残すか")
            self.assertEqual(lesson["en"]["title"], "Keep a low-HP lead?")
            self.assertTrue(all(set(row) == {"title", "note"} for row in lesson.values()))
            self.assertNotIn(ids[0], json.dumps(lesson))
            self.assertEqual(self.request("state", self.reference(state), first), (200, state))
            self.assertEqual(self.request("rematch", reference, second)[0], 404)
            code, replay = self.request("rematch", reference, first)
            self.assertEqual(code, 200, replay)
            self.assertEqual(replay["observation"], start["observation"])
            self.assertIs(replay["masked_tactical"], True)
            self.assertEqual(self.request("tactical-lesson",
                {**self.reference(replay), "revision": replay["revision"]}, first)[0], 409)
            self.assertEqual(self.request("close", self.reference(replay), first)[0], 200)
            code, next_problem = self.request("start", payload, first)
            self.assertEqual(code, 200, next_problem)
            self.battles.append((next_problem["battle_id"], first))
            self.assertEqual(next_problem["observation"]["turn"], 78)
            code, same_pool = self.request("start", payload, second)
            self.assertEqual(code, 200, same_pool)
            self.battles.append((same_pool["battle_id"], second))
            self.assertEqual(same_pool["observation"]["turn"], 19)

    def test_masked_random_draw_rejects_stale_candidates_then_recovers_without_a_slot_leak(self):
        payload = {"tactical_problem": battle.RANDOM_TACTICAL_PROBLEM_ID}
        ids = (battle.TACTICAL_PROBLEM_ID, battle.FAST_FINISH_PROBLEM_ID)
        setup = battle.setup_tactical_trial

        def stale(request, **data):
            from dataclasses import replace
            if request["tactical_problem"] == ids[0]:
                raise battle.BattleRequestError(400, f"Fixture cannot prepare: {ids[0]}")
            own, enemy, frontier = setup(request, **data)
            if request["tactical_problem"] in failed:
                frontier = replace(frontier, expected_turn=501)
            return own, enemy, frontier

        failed = set(ids)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}), \
                patch.object(battle, "TACTICAL_FIXED_IDS", ids), \
                patch.object(battle.secrets.SystemRandom, "shuffle", return_value=None), \
                patch.object(battle, "setup_tactical_trial", side_effect=stale):
            code, state = self.request("start", payload)
            self.assertEqual(code, 422, state)
            self.assertNotIn(ids[0], json.dumps(state))
            self.assertNotIn(ids[1], json.dumps(state))
            self.assertFalse(self.sessions._sessions)
            self.assertFalse(self.sessions._random_fixed_inflight)
            failed.remove(ids[1])
            code, state = self.request("start", payload)
            self.assertEqual(code, 200, state)
            self.battles.append((state["battle_id"], None))
            self.assertEqual(state["observation"]["turn"], 78)

    def test_tactical_charge_timing_counts_visible_moves_and_compares_three_paths(self):
        payload = {"tactical_problem": "charge-timing-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            opening = None
            for actions, hp, shields in (
                    (("charge_0",), 128, 2),
                    (("fast", "wait", "wait", "charge_0", "shield_no"), 84, 2),
                    (("fast", "wait", "wait", "charge_0", "shield_yes"), 119, 1)):
                code, state = self.request("start", payload)
                self.assertEqual(code, 200, state)
                self.battles.append((state["battle_id"], None))
                v = state["observation"]
                if opening is not None:
                    self.assertEqual(v, opening)
                opening = v
                self.assertEqual((v["turn"], v["elapsed_ms"]), (115, 171000))
                self.assertNotIn("energy_points", v["opponent"])
                self.assertTrue({"charge_0", "fast"}.issubset(v["legal_actions"]))
                for action in actions:
                    state = self.step(state, action)
                out = state["observation"]
                self.assertEqual((out["phase"], out["own"]["team"][2]["hp"], out["own"]["shields"]),
                                 ("replace", hp, shields))
                self.assertEqual(self.request("close", self.reference(state))[0], 200)

    def test_tactical_hold_lead_preserves_the_uninjured_reserve_until_later(self):
        payload = {"tactical_problem": "hold-lead-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            opening = None
            for first, winner in (("switch_0", "self_ko_win"), ("switch_2", "opponent_ko_win")):
                code, state = self.request("start", payload)
                self.assertEqual(code, 200, state)
                self.battles.append((state["battle_id"], None))
                view = state["observation"]
                if opening is not None:
                    self.assertEqual(view, opening)
                opening = view
                self.assertEqual((view["turn"], view["elapsed_ms"]), (87, 129000))
                self.assertEqual([p["hp"] for p in view["own"]["team"]], [53, 63, 164])
                self.assertEqual(sum(not p["fainted"] for p in view["opponent"]["revealed"]), 2)
                self.assertTrue({"switch_0", "switch_2"}.issubset(view["legal_actions"]))
                state = self.step(state, first)
                self.assertEqual(state["observation"]["own"]["active_slot"], int(first[-1]))
                if first == "switch_0":
                    self.assertEqual(state["observation"]["own"]["team"][2]["hp"], 164)
                for _ in range(65):
                    if state["status"] != "battle":
                        break
                    v = state["observation"]
                    legal = v["legal_actions"]
                    active = v["own"]["team"][v["own"]["active_slot"]]
                    switches = [a for a in legal if a.startswith("switch_")]
                    if "shield_yes" in legal:
                        action = "shield_yes" if active["hp"] * 4 >= active["max_hp"] else "shield_no"
                    elif v["phase"] == "replace":
                        action = switches[0] if switches else "wait"
                    else:
                        charge = next((a for a in legal if a.startswith("charge_")), None)
                        action = charge or (switches[0] if switches and active["hp"] * 4 < active["max_hp"]
                                            else "fast" if "fast" in legal else "wait")
                    state = self.step(state, action)
                self.assertEqual(state["status"], "terminated", state)
                self.assertEqual(state["result"]["outcome"], winner)
                self.assertLess(state["result"]["elapsed_ms"], 240000)

    def test_tactical_comeback_branches_reach_a_win_and_loss_not_a_timeout(self):
        payload = {"tactical_problem": "comeback-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            observed = None
            for first, expected in (("wait", "self_ko_win"), ("fast", "opponent_ko_win")):
                code, state = self.request("start", payload)
                self.assertEqual(code, 200, state)
                self.battles.append((state["battle_id"], None))
                view = state["observation"]
                self.assertEqual((view["turn"], view["elapsed_ms"]), (117, 200500))
                self.assertEqual(view["legal_actions"], ["wait", "fast"])
                self.assertEqual(sum(p["hp"] > 0 for p in view["own"]["team"]), 1)
                self.assertEqual(sum(not p["fainted"] for p in view["opponent"]["revealed"]), 2)
                self.assertNotIn("energy_points", view["opponent"])
                if observed is not None:
                    self.assertEqual(view, observed)
                observed = view
                state = self.step(state, first)
                for _ in range(30):
                    if state["status"] == "terminated":
                        break
                    view = state["observation"]
                    legal = view["legal_actions"]
                    state = self.step(state, next(a for a in ("charge_0", "fast", "wait") if a in legal))
                self.assertEqual(state["status"], "terminated", state)
                self.assertEqual(state["result"]["outcome"], expected)
                self.assertLess(state["result"]["elapsed_ms"], 240000)

    def test_tactical_faint_replacement_preserves_the_reserve_but_loses_the_lead(self):
        payload = {"tactical_problem": "faint-replacement-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)

            def start_trial():
                code, state = self.request("start", payload)
                self.assertEqual(code, 200, state)
                self.battles.append((state["battle_id"], None))
                return state

            start = start_trial()
            view = start["observation"]
            self.assertEqual(view["turn"], 23)
            self.assertEqual([p["hp"] for p in view["own"]["team"]], [41, 213, 196])
            self.assertEqual(len(view["opponent"]["revealed"]), 1)
            self.assertNotIn("energy_points", view["opponent"])
            self.assertTrue({"wait", "switch_1"}.issubset(view["legal_actions"]))
            waiting = self.step(start, "wait")
            self.assertEqual(waiting["observation"]["phase"], "shield")
            fainted = self.step(waiting, "shield_no")
            self.assertEqual(fainted["observation"]["phase"], "replace")
            self.assertEqual(fainted["observation"]["legal_actions"], ["switch_1", "switch_2"])
            replacement = self.step(fainted, "switch_1")["observation"]
            again = start_trial()
            self.assertEqual(again["observation"], view)
            voluntary = self.step(self.step(again, "switch_1"), "shield_no")["observation"]
            for out, hp, clock, forced in ((replacement, [0, 213, 196], 0, True),
                                           (voluntary, [41, 155, 196], 35500, False)):
                self.assertEqual((out["phase"], out["turn"], out["elapsed_ms"]), ("turn", 24, 30500))
                self.assertEqual([p["hp"] for p in out["own"]["team"]], hp)
                self.assertEqual((out["own"]["active_slot"], out["own"]["switch_timer_ms"]), (1, clock))
                events = [e for e in out["recent_events"] if e["actor"] == "self" and e["kind"] == "switch"]
                self.assertIs(events[-1]["forced"], forced)
            self.assertIn("switch_2", replacement["legal_actions"])
            self.assertNotIn("switch_2", voluntary["legal_actions"])

    def test_tactical_switch_window_waits_one_turn_and_never_forces_a_switch(self):
        payload = {"tactical_problem": "switch-window-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)

            def start_trial():
                code, state = self.request("start", payload)
                self.assertEqual(code, 200, state)
                self.battles.append((state["battle_id"], None))
                return state

            initial = start_trial()
            view = initial["observation"]
            self.assertEqual((view["turn"], view["own"]["switch_timer_ms"]), (40, 1000))
            self.assertNotIn("switch_0", view["legal_actions"])
            self.assertEqual(view["own"]["active_slot"], 2)
            self.assertEqual(len(view["opponent"]["revealed"]), 1)
            self.assertNotIn("energy_points", view["opponent"])
            waited = self.step(initial, "wait")
            waiting = waited["observation"]
            self.assertIn("switch_0", waiting["legal_actions"])
            self.assertEqual((waiting["phase"], waiting["turn"], waiting["own"]["switch_timer_ms"]),
                             ("turn", 41, 500))
            switched = self.step(waited, "switch_0")["observation"]
            self.assertEqual(switched["own"]["active_slot"], 0)
            self.assertTrue(any(e["kind"] == "switch" and e["actor"] == "self" and
                                e["turn"] == 41 and e["forced"] is False
                                for e in switched["recent_events"]))
            again = start_trial()
            self.assertEqual(again["observation"], view)
            fast = self.step(again, "fast")
            for after, timer in ((fast, 500), (self.step(fast, "wait"), 0)):
                attacking = after["observation"]
                self.assertEqual(attacking["phase"], "turn")
                self.assertEqual(attacking["own"]["switch_timer_ms"], timer)
                self.assertEqual(attacking["legal_actions"], ["wait"])

    def test_switch_catch_moves_same_damage_event_to_reserve_and_starts_clock(self):
        payload = {"tactical_problem": "switch-catch-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            for action, slot, hp in (("wait", 0, [71, 213, 196]), ("switch_2", 2, [134, 213, 144])):
                code, start = self.request("start", payload)
                self.assertEqual(code, 200, start)
                self.battles.append((start["battle_id"], None))
                view = start["observation"]
                self.assertEqual((view["turn"], view["elapsed_ms"], view["phase"]), (11, 5000, "turn"))
                self.assertTrue({"wait", "switch_2"}.issubset(view["legal_actions"]))
                self.assertNotIn("DRILL_PECK", view["opponent"]["revealed"][0]["seen_moves"])
                self.assertEqual(len(view["opponent"]["revealed"]), 1)
                prompt = self.step(start, action)
                self.assertEqual(prompt["observation"]["phase"], "shield")
                after = self.step(prompt, "shield_no")["observation"]
                self.assertEqual(after["own"]["active_slot"], slot)
                self.assertEqual([r["hp"] for r in after["own"]["team"]], hp)
                self.assertEqual(after["own"]["switch_timer_ms"], 35500 if slot == 2 else 0)
                self.assertEqual((after["turn"], after["elapsed_ms"]), (12, 15000))
                events = after["recent_events"]
                charge = next(e for e in events if e["kind"] == "charged" and e["actor"] == "opponent")
                self.assertEqual((charge["turn"], charge["move_id"]), (11, "DRILL_PECK"))
                if slot == 2:
                    switch = next(e for e in events if e["kind"] == "switch" and e["actor"] == "self")
                    self.assertLess(switch["seq"], charge["seq"])
                self.assertEqual(self.request("close", self.reference(start))[0], 200)
                self.battles.remove((start["battle_id"], None))

    def test_shield_trial_compares_real_hp_and_shield_cost_over_same_position(self):
        payload = {"tactical_problem": "shield-choice-v1"}
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "0"}):
            self.assertEqual(self.request("start", payload)[0], 404)
        with patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1"}):
            self.assertEqual(self.request("start", payload, headers={})[0], 401)
            code, start = self.request("start", payload)
            self.assertEqual(code, 200, start)
            self.battles.append((start["battle_id"], None))
            view = start["observation"]
            self.assertEqual((view["phase"], view["turn"]), ("shield", 11))
            self.assertEqual(view["legal_actions"], ["shield_yes", "shield_no"])
            self.assertNotIn("DRILL_PECK", view["opponent"]["revealed"][0]["seen_moves"])
            state = self.step(start, "shield_yes")
            self.assertEqual((state["observation"]["own"]["team"][0]["hp"],
                              state["observation"]["own"]["shields"]), (133, 1))
            for _ in range(550):
                if state["status"] != "battle":
                    break
                state = self.step(state, action_for(state["observation"]))
            self.assertEqual(state["status"], "terminated")
            terminal = {"battle_id": start["battle_id"], "revision": state["revision"]}
            code, report = self.request("scenario-review", {**terminal, "include_hypothetical": True})
            self.assertEqual(code, 200, report)
            self.assertEqual(report["decision"]["played"]["action"], "shield_yes")
            self.assertEqual(report["decision"]["turn"], 11)
            self.assertEqual({row["id"] for row in report["patterns"]},
                             {"current_cpu", "shield_conserving"})
            for pattern in report["patterns"]:
                self.assertTrue({"shield_yes", "shield_no"}.issubset(
                    row["choice"]["action"] for row in pattern["first_choices"]), report)
            code, again = self.request("rematch", terminal)
            self.assertEqual(code, 200, again)
            self.assertEqual(again["observation"], view)
            state = self.step(again, "shield_no")
            self.assertEqual((state["observation"]["own"]["team"][0]["hp"],
                              state["observation"]["own"]["shields"]), (71, 2))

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
