"""Synthetic farm-or-spend rehearsal on real localhost gateway and native worker."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import unittest
from unittest import mock

import test_team_battle_http as real
from pvpoke_data_snapshot import snapshot_metadata

FLAGS = {"PVP_TACTICAL_FARM_ENABLED":"1","PVP_TACTICAL_TRIAL_ENABLED":"1",
         "PVP_TACTICAL_FIXED_LESSONS_ENABLED":"1"}
PROBLEM = {"tactical_problem":"farm-or-spend-v1"}


def use_pinned_data(t):
    meta = snapshot_metadata()
    assert meta["source_commit"] == "551be0ea72262a7902443c76a31bfe6677c71525"
    gm, pokemon = [Path(os.environ[k]).read_bytes() for k in ("PINNED_GM", "PINNED_POKEMON_JS")]
    for name, blob in (("gamemaster.json", gm), ("Pokemon.js", pokemon)):
        assert hashlib.sha256(blob).hexdigest() == meta["files"][name]["sha256"]
    t.master.write_bytes(gm)
    t.gm.clear()
    t.gm.update(json.loads(gm))
    t.cpms[:] = [float(v) for v in re.search(r"var cpms = \[([^\]]+)\]", pokemon.decode())[1].split(",")]
    t.species.clear()
    t.species.update({row["speciesId"]: row for row in t.gm["pokemon"]})
    t.catalog.clear()
    t.catalog.update({sid: {"fastMoves": row["fastMoves"], "chargedMoves": real.web.engine.charged_move_pool(row)}
                      for sid,row in t.species.items() if row.get("fastMoves")})
    real.web.CATALOG["moves"] = {row["moveId"]: row for row in t.gm["moves"]}



@unittest.skipUnless(os.environ.get("PINNED_GM") and os.environ.get("PINNED_POKEMON_JS"),
                     "verified operational fixture files are not copied into the repository")
class FarmHTTPTests(unittest.TestCase):
    server = real.TeamBattleHTTPTests.server
    request = real.TeamBattleHTTPTests.request
    close_battles = real.TeamBattleHTTPTests.close_battles
    reference = staticmethod(real.TeamBattleHTTPTests.reference)
    step = real.TeamBattleHTTPTests.step
    step_payload = real.TeamBattleHTTPTests.step_payload

    def setUp(self):
        real.TeamBattleHTTPTests.setUp(self)
        use_pinned_data(self)
        self.enterContext(mock.patch.dict(os.environ, FLAGS))

    def begin(self):
        code, state = self.request("start", PROBLEM)
        self.assertEqual(code, 200, state)
        self.battles.append((state["battle_id"], None))
        self.assertEqual((state["exercise_id"], state["revision"]), ("farm-or-spend-v1", 0))
        self.assertNotIn("exercise_result", state)
        self.assertFalse({"seed", "opponent_team", "candidate_turns", "comparison", "next_cpu_action"} & state.keys())
        self.assertNotIn("fearow", [row["species"] for row in state["observation"]["opponent"]["revealed"]])
        return state

    def test_both_paths_and_same_opening(self):
        start = self.begin()
        self.assertEqual(self.request("step", self.step_payload(start, "switch_0"))[0], 422)
        state = start
        for action in ("fast", "wait") * 4:
            state = self.step(state, action)
            self.assertNotIn("exercise_result", state)
        self.assertEqual(self.request("step", self.step_payload(start, "fast"))[0], 409)
        farm = self.step(state, "wait")
        self.assertEqual(farm["exercise_result"]["actual"], "farm")
        self.assertEqual(farm["observation"]["opponent"]["active_species"], "umbreon")
        self.assertEqual(self.request("close", self.reference(farm))[0], 200)
        again = self.begin()
        self.assertNotEqual(again["battle_id"], start["battle_id"])
        self.assertEqual(again["observation"], start["observation"])
        charged = self.step(again, "charge_0")
        self.assertNotIn("exercise_result", charged)
        spent = self.step(charged, "wait")
        self.assertEqual(spent["exercise_result"], {"status": "farm_or_spend_compared", "actual": "spend",
                         "farm": {"hp": 53, "energy": 70, "available_charges": 2},
                         "spend": {"hp": 65, "energy": 0, "available_charges": 0}})

    def test_off_no_seed_no_unauthenticated_no_unknown_data(self):
        with mock.patch.dict(os.environ, {"PVP_TACTICAL_FARM_ENABLED":"0"}):
            self.assertEqual(self.request("start", PROBLEM)[0], 404)
        self.assertIn(self.request("start", PROBLEM, headers={})[0], (401, 403))
        self.assertEqual(self.request("start", {**PROBLEM,"seed":31})[0], 400)
        self.master.write_bytes(self.master.read_bytes()+b"\n")
        self.assertEqual(self.request("start", PROBLEM)[0], 422)

    def test_non_demonstration_is_not_scored(self):
        state = self.begin()
        other = self.step(state, "wait")
        self.assertEqual(other["exercise_result"], {"status": "farm_or_spend_unverified"})
