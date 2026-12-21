import json
import os
import re
from pathlib import Path
import unittest
from unittest.mock import patch

import pvpoke_tactical_b05 as opening
from pvpoke_tactical_history import engine_revision
from pvpoke_team_battle import BattleRequestError

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def worker():
    rows = json.loads((FIXTURES / "strategy_rows.json").read_text())
    def pick(indices, side):
        return [dict(rows[i], combatant_id=side + str(i), roster_clause_id=rows[i]["species"]) for i in indices]
    return opening.B05Environment(FIXTURES / "strategy_gamemaster.json", pick((0, 1, 4), "self"),
                                    pick((2, 3, 5), "enemy"), ruleset_id="great-league-v1")


class B05StartTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            opening.ENABLE: "1", "PVP_TACTICAL_TRIAL_ENABLED": "1",
            "PVP_TACTICAL_FIXED_LESSONS_ENABLED": "1",
        }))

    def test_disabled_direct_start_never_enters_fixed_session(self):
        for flag in (opening.ENABLE, "PVP_TACTICAL_TRIAL_ENABLED", "PVP_TACTICAL_FIXED_LESSONS_ENABLED"):
            with self.subTest(flag=flag), patch.dict(os.environ, {flag: "0"}):
                with patch.object(opening, "start_fixed") as fixed:
                    with self.assertRaises(BattleRequestError) as err:
                        opening.start(None, None, {"tactical_problem": opening.STAGES[0]}, None)
                    self.assertEqual(err.exception.status, 404)
                    fixed.assert_not_called()

    def test_legacy_engine_pin_does_not_change(self):
        # The deployed fingerprint uses native Path sorting. Preserve both
        # legacy orders so saved positions on each platform stay replayable.
        expected = ("3f62f92bc7b8ac7f7e84c4853b9bc476f269061f" if os.name == "nt"
                    else "232ec3678a7a56ef8115dfaf589b2caca4c98942")
        self.assertEqual(engine_revision(), expected)

    def test_public_before_normal_continuation(self):
        for stage, turn in zip(opening.STAGES, (1, 6, 11), strict=True):
            with self.subTest(stage=stage), worker() as environment:
                view = opening.SwitchTimingReplay(b"fixture", stage).restore(environment)
                self.assertTrue(any(e["kind"] == "switch" and e["actor"] == "opponent" and
                                    e["turn"] == turn and e["forced"] is False for e in view["recent_events"]))
                self.assertNotIn("state", view)
                self.assertNotIn("energy_points", view["opponent"])
                self.assertIsNotNone(environment.step("wait")[0])

    def test_bad_selector_is_rejected_before_session_access(self):
        for payload in (None, {}, {"tactical_problem": []},
                        {"tactical_problem": opening.STAGES[0], "actions": ["switch_1"]}):
            with self.subTest(payload=payload), self.assertRaises(BattleRequestError):
                opening.start(None, None, payload, None)

    def test_changed_snapshot_is_rejected_before_battle_worker(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            source = Path(folder) / "gamemaster.json"
            source.write_bytes(b"modified snapshot")
            with patch.object(opening.battle, "prepare_free_roster", return_value=()):
                with self.assertRaises(BattleRequestError) as error:
                    opening.start(None, None, {"tactical_problem": opening.STAGES[0]}, source)
            self.assertEqual(error.exception.status, 422)

    @unittest.skipUnless(os.environ.get("TASK86_APPROVED_DATA_DIR"), "requires pinned offline GameMaster")
    def test_pinned_shared_rosters_keep_scope_and_normal_actions(self):
        import pvpoke_batch_v2 as engine
        from pvpoke_team_battle import BattleSessions

        gm_path = Path(os.environ["TASK86_APPROVED_DATA_DIR"]) / "gamemaster.json"
        gm = json.loads(gm_path.read_bytes())
        species = {r["speciesId"]: r for r in gm["pokemon"]}
        catalog = {sid: {"fastMoves": r["fastMoves"], "chargedMoves": engine.charged_move_pool(r)}
                   for sid, r in species.items()}
        js = (FIXTURES.parents[1] / "vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text(encoding="utf-8")
        cpms = [float(x) for x in re.search(r"var cpms = \[([^\]]+)\]", js)[1].split(",")]
        sessions = BattleSessions(capacity=1)
        owner = "a" * 64
        with patch.object(engine, "game_data", return_value=(gm, cpms, species)):
            for stage, turn in zip(opening.STAGES, (1, 6, 11), strict=True):
                state = opening.start(sessions, owner, {"tactical_problem": stage}, gm_path,
                                      catalog=catalog, species=species, cpms=cpms, engine=engine)
                bid = state["battle_id"]
                try:
                    self.assertEqual(state["tactical_source"], "synthetic_fixed")
                    self.assertEqual(state["exercise_id"], stage)
                    self.assertTrue(any(x["kind"] == "switch" and x["actor"] == "opponent" and x["turn"] == turn
                                        for x in state["observation"]["recent_events"]))
                    with self.assertRaises(BattleRequestError) as denied:
                        sessions.operate("b" * 64, "state", {"battle_id": bid})
                    self.assertEqual(denied.exception.status, 404)
                    payload = {"battle_id": bid, "revision": state["revision"]}
                    with self.assertRaises(BattleRequestError) as restart:
                        sessions.operate(owner, "restart", payload)
                    self.assertEqual(restart.exception.status, 409)
                    self.assertEqual(sessions.operate(owner, "state", {"battle_id": bid}), state)
                    advanced = sessions.operate(owner, "step", {**payload, "action": "wait"})
                    self.assertGreater(advanced["revision"], state["revision"])
                finally:
                    sessions.operate(owner, "close", {"battle_id": bid})
