"""Synthetic switch-clock rehearsal on real localhost gateway and native worker."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import unittest
from unittest import mock

import pvpoke_tactical_switch_clock as clock
import test_team_battle_http as real
from pvpoke_data_snapshot import snapshot_metadata

FLAGS = {"PVP_TACTICAL_SWITCH_CLOCK_ENABLED":"1","PVP_TACTICAL_TRIAL_ENABLED":"1",
         "PVP_TACTICAL_FIXED_LESSONS_ENABLED":"1"}
PROBLEM = {"tactical_problem":"switch-window-v1"}


SYNTHETIC_GM_SHA256 = "70b35b855df04cb1b4be77ccc60580ec1488acc2d8b51e72075e78b354c39e9d"
PIN_ENV = ("PINNED_GM", "PINNED_POKEMON_JS")


def use_pinned_data(t):
    paths = [os.environ.get(key) for key in PIN_ENV]
    if all(path is None for path in paths):
        # Mandatory CI exercises the real native trace with the committed fixture.
        # The test-only pin does not change the published snapshot or engine.
        gm = (real.FIXTURES / "strategy_gamemaster.json").read_bytes()
        t.assertEqual(hashlib.sha256(gm).hexdigest(), SYNTHETIC_GM_SHA256)
        t.enterContext(mock.patch.object(clock, "snapshot_metadata", return_value={
            "files": {"gamemaster.json": {"sha256": SYNTHETIC_GM_SHA256}},
        }))
        pokemon = Path("vendor/pvpoke/src/js/pokemon/Pokemon.js").read_bytes()
    else:
        # An explicit approved-snapshot run must use both original, verified files.
        if any(not path for path in paths):
            raise ValueError("PINNED_GM and PINNED_POKEMON_JS must both be provided")
        meta = snapshot_metadata()
        t.assertEqual(meta["source_commit"], "551be0ea72262a7902443c76a31bfe6677c71525")
        gm, pokemon = [Path(path).read_bytes() for path in paths]
        for name, blob in (("gamemaster.json", gm), ("Pokemon.js", pokemon)):
            t.assertEqual(hashlib.sha256(blob).hexdigest(), meta["files"][name]["sha256"])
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


class SwitchClockHTTPTests(unittest.TestCase):
    server=real.TeamBattleHTTPTests.server
    request=real.TeamBattleHTTPTests.request
    close_battles=real.TeamBattleHTTPTests.close_battles
    reference=staticmethod(real.TeamBattleHTTPTests.reference)
    step=real.TeamBattleHTTPTests.step
    step_payload=real.TeamBattleHTTPTests.step_payload

    def setUp(self):
        real.TeamBattleHTTPTests.setUp(self)
        use_pinned_data(self)
        self.enterContext(mock.patch.dict(os.environ,FLAGS))

    def begin_clock(self):
        code, snapshot=self.request("start",PROBLEM)
        self.assertEqual(code,200,snapshot)
        self.battles.append((snapshot["battle_id"],None))
        self.assertEqual(snapshot["exercise_id"],"switch-window-v1")
        self.assertEqual(snapshot["revision"],0)
        self.assertNotIn("exercise_result",snapshot)
        self.assertFalse({"seed","opponent_team","candidate_turns","comparison","exercise_opening","next_cpu_action"} & snapshot.keys())
        enemy=snapshot["observation"]["opponent"]
        self.assertEqual(len(enemy["revealed"]),1)
        self.assertEqual(len(enemy["revealed"][0]["seen_moves"]),2)
        return snapshot

    def raw_page(self):
        conn=http.client.HTTPConnection(*self.gateway.server_address,timeout=5)
        try:
            conn.request("GET","/app/team-battle")
            r=conn.getresponse()
            self.assertEqual(r.status,200)
            self.assertIn("script-src 'sha256-",r.getheader("Content-Security-Policy"))
            return r.read()
        finally:
            conn.close()

    def state(self,s):
        return self.request("state",self.reference(s))

    def test_clock_opt_in_ownership_and_input(self):
        self.assertIn(b'id="switch-clock-start"',self.raw_page())
        self.assertIn(self.request("start",PROBLEM,headers={})[0],(401,403))
        self.assertEqual(self.request("start",{**PROBLEM,"seed":131})[0],400)
        self.assertEqual(self.request("start",{**PROBLEM,"party_id":"other"})[0],400)
        with mock.patch.dict(os.environ,{"PVP_TACTICAL_SWITCH_CLOCK_ENABLED":"0"}):
            self.assertNotIn(b'id="switch-clock-start"',self.raw_page())
            self.assertEqual(self.request("start",PROBLEM)[0],404)
        with mock.patch.dict(os.environ,{"PVP_TACTICAL_TRIAL_ENABLED":"0"}):
            self.assertEqual(self.request("start",PROBLEM)[0],404)
        with mock.patch.dict(os.environ,{"PVP_TACTICAL_FIXED_LESSONS_ENABLED":"0"}):
            self.assertEqual(self.request("start",PROBLEM)[0],404)

    def test_clock_wait_and_retry(self):
        s=self.begin_clock()
        self.assertEqual(self.request("step",self.step_payload(s,"switch_0"))[0],422)
        self.assertEqual(self.state(s),(200,s))
        a=self.step(s,"wait")
        self.assertEqual(a["observation"]["own"]["switch_timer_ms"],500)
        self.assertIn("switch_0",a["observation"]["legal_actions"])
        self.assertNotIn("exercise_result",a)
        self.assertEqual(self.request("step",self.step_payload(s,"wait"))[0],409)
        self.assertEqual(self.state(s),(200,a))
        b=self.step(a,"switch_0")
        self.assertEqual(b["exercise_result"],{"status":"switch_clock_wait_verified"})
        self.assertEqual(b["observation"]["own"]["switch_timer_ms"],45000)
        self.assertEqual(self.request("restart",{**self.reference(b),"revision":b["revision"]})[0],409)
        self.assertEqual(self.state(s),(200,b))
        self.assertEqual(self.request("close",self.reference(b))[0],200)
        self.assertEqual(self.state(b)[0],404)
        new=self.begin_clock()
        self.assertNotEqual(new["battle_id"],s["battle_id"])
        self.assertEqual(new["observation"],s["observation"])
        self.assertEqual(self.request("step",self.step_payload(a,"switch_0"))[0],404)

    def test_clock_zero_then_unlock_then_switch(self):
        s=self.begin_clock()
        a=self.step(s,"fast")
        self.assertEqual(a["observation"]["own"]["switch_timer_ms"],500)
        self.assertEqual(a["observation"]["legal_actions"],["wait"])
        b=self.step(a,"wait")
        self.assertEqual(b["observation"]["own"]["switch_timer_ms"],0)
        self.assertEqual(b["observation"]["legal_actions"],["wait"])
        self.assertNotIn("exercise_result",b)
        self.assertEqual(self.request("step",self.step_payload(b,"switch_0"))[0],422)
        self.assertEqual(self.state(s),(200,b))
        c=self.step(b,"wait")
        self.assertEqual(c["observation"]["own"]["switch_timer_ms"],0)
        self.assertIn("switch_0",c["observation"]["legal_actions"])
        self.assertNotIn("exercise_result",c)
        d=self.step(c,"switch_0")
        self.assertEqual(d["exercise_result"],{"status":"switch_clock_bubble_verified"})
        self.assertEqual((d["observation"]["turn"],d["observation"]["elapsed_ms"]),(44,50000))
        self.assertEqual(d["observation"]["own"]["switch_timer_ms"],45000)

    def test_clock_non_demonstration_cannot_grade(self):
        s=self.begin_clock()
        a=self.step(s,"wait")
        after=self.step(a,"wait")
        self.assertEqual(after["exercise_result"],{"status":"switch_clock_unverified"})

    def test_clock_changed_master_is_rejected(self):
        self.master.write_bytes(self.master.read_bytes()+b"\n")
        self.assertEqual(self.request("start",PROBLEM)[0],422)


    def test_clock_approved_pin_rejects_committed_synthetic_master(self):
        self.master.write_bytes((real.FIXTURES / "strategy_gamemaster.json").read_bytes())
        # This exercises the unmodified approval pin even in ordinary CI.
        with mock.patch.object(clock, "snapshot_metadata", snapshot_metadata):
            self.assertEqual(self.request("start", PROBLEM)[0], 422)
        self.assertFalse(self.sessions._sessions)
