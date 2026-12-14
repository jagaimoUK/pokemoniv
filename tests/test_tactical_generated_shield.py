"""Generated shield practice and in-memory replay use real native transitions."""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import pickle
import unittest
from unittest.mock import patch

import pvpoke_tactical_checkpoint_capture as capture
import pvpoke_tactical_generated_shield as generated
from pvpoke_tactical_fixed_lessons import ENABLE
from pvpoke_tactical_fixed_replay import _ROSTER
from pvpoke_team_battle_scenario_plan import analyze_practice_scenarios
import test_team_battle_http as http


def members(offset):
    return [{"species": sid, "fast": fast, "charged1": first, "charged2": second,
             "atk": 0, "def": 15, "hp": 15, "level_override": level}
            for sid, fast, first, second, level in _ROSTER[offset:offset + 3]]


class GeneratedShieldTests(unittest.TestCase):
    def setUp(self):
        self.app = http.TeamBattleHTTPTests()
        self.app.setUp()
        self.addCleanup(self.app.doCleanups)
        self.enterContext(patch.dict(os.environ, {"PVP_TACTICAL_TRIAL_ENABLED": "1", ENABLE: "1"}))
        metadata = generated.snapshot_metadata()
        data = os.environ.get("TASK86_APPROVED_DATA_DIR")
        if data:
            directory = Path(data)
            gm = json.loads((directory / "gamemaster.json").read_bytes())
            species = {row["speciesId"]: row for row in gm["pokemon"]}
            catalog = {sid: {"fastMoves": row["fastMoves"], "chargedMoves": http.web.engine.charged_move_pool(row)}
                       for sid, row in species.items()}
            self.enterContext(patch.object(http.web.engine, "DATA", directory))
            self.enterContext(patch.object(http.web.engine, "game_data", return_value=(gm, self.app.cpms, species)))
            self.enterContext(patch.object(http.web, "CATALOG", {"ready": True, "species": catalog, "presets": []}))
        else:
            # Ordinary CI uses the synthetic local GameMaster. The independent
            # approved-snapshot run uses the production code's unmodified pin.
            metadata["files"]["gamemaster.json"]["sha256"] = sha256(self.app.master.read_bytes()).hexdigest()
            self.enterContext(patch.object(generated, "snapshot_metadata", return_value=metadata))
        self.payload = {generated.SELECTOR: "shield", "own_members": members(0), "opponent_members": members(3)}

    def start(self, payload=None, seed=59):
        with patch.object(generated.secrets, "randbits", return_value=seed):
            code, state = self.app.request("start", self.payload if payload is None else payload)
        self.assertEqual(code, 200, state)
        self.app.battles.append((state["battle_id"], None))
        return state

    def test_real_start_tracks_specified_teams_and_checks_shield_use(self):
        for seed, lead in ((59, 0), (89, 1)):
            with self.subTest(seed=seed, opponent=lead):
                others = self.payload["opponent_members"]
                selected = dict(self.payload, opponent_members=[*others[lead:], *others[:lead]])
                state = self.start(selected, seed)
                view = state["observation"]
                self.assertEqual(view["phase"], "shield")
                self.assertEqual(view["opponent"]["active_species"], others[lead]["species"])
                self.assertEqual([p["species"] for p in view["own"]["team"]],
                                 [p["species"] for p in self.payload["own_members"]])
                self.assertEqual(set(view["opponent"]), {"active_species", "revealed", "shields"})
                self.assertNotIn("exercise_result", state)
                self.assertFalse({"seed", "prefix", "history", "scope"} & state.keys())
                after = self.app.step(state, "shield_no")
                self.assertEqual(after["exercise_result"]["actual"], "saved")
                self.assertEqual(after["exercise_result"]["status"], "shield_compared")
                self.assertEqual(self.app.request("close", self.app.reference(state))[0], 200)
                self.app.battles.pop()

    def test_generated_rejects_untrusted_request_and_bad_provenance(self):
        self.assertEqual(self.app.request("start", self.payload, headers={})[0], 401)
        for rejected in (dict(self.payload, seed=59), dict(self.payload, tactical_problem="shield-choice-v1"),
                         dict(self.payload, tactical_generated=True)):
            self.assertEqual(self.app.request("start", rejected)[0], 400)
        with patch.dict(os.environ, {ENABLE: "0"}):
            self.assertEqual(self.app.request("start", self.payload)[0], 404)
        forged = deepcopy(generated.snapshot_metadata())
        forged["files"]["gamemaster.json"]["sha256"] = "0" * 64
        with patch.object(generated, "snapshot_metadata", return_value=forged):
            self.assertEqual(self.app.request("start", self.payload)[0], 422)
        with patch.object(generated, "generate_shield_frontier",
                          side_effect=ValueError("No verified frontier")) as proof:
            code, rejected = self.app.request("start", self.payload)
            self.assertEqual(code, 422)
            self.assertEqual(set(rejected), {"error"})
            proof.assert_called_once()
        self.assertFalse(self.app.sessions._sessions)

    def test_second_cpu_policy_uses_only_explicit_post_match_comparison(self):
        state = self.start(seed=89)
        session = self.app.sessions._sessions[state["battle_id"]]
        replay = session.fixed_replay
        handoff = session.environment._handoff
        actions = list(replay.prefix)
        for _ in range(400):
            if state["status"] != "battle":
                break
            legal = state["observation"]["legal_actions"]
            action = next((name for name in ("shield_yes", "fast", "wait") if name in legal), legal[0])
            actions.append(action)
            state = self.app.step(state, action)
        self.assertEqual(state["status"], "terminated")
        params = {"seed": replay.seed, "own_actions": actions, "expected": state["result"],
                  "decision_index": len(replay.prefix)}
        master = http.web.engine.DATA / "gamemaster.json"
        disabled = analyze_practice_scenarios(handoff, master, **params)
        self.assertEqual(disabled["status"], "disabled")
        review = analyze_practice_scenarios(handoff, master, **params,
                                             include_had_full_setup=True, budget_ms=4500)
        self.assertEqual(review["status"], "sampled")
        self.assertEqual(review["information"], "includes_hidden_setup_for_hypothetical_only")
        self.assertEqual({item["id"] for item in review["patterns"]}, {"current_cpu", "shield_conserving"})
        self.assertFalse({"handoff", "seed", "private_replay"} & review.keys())

    def test_exact_in_memory_checkpoint_does_not_expose_or_store_the_payload(self):
        state = self.start(seed=109)
        after = self.app.step(state, "shield_yes")
        scope = hmac.new(http.gateway.API_KEY.encode(),
                         ("team-battle:bearer:" + self.app.root["Authorization"]).encode(), "sha256").hexdigest()
        ident = after["battle_id"]
        revision = os.environ.get("TASK86_ENGINE_REVISION", "f" * 40)
        with self.assertRaises(http.battle.BattleRequestError) as denied:
            capture.capture_checkpoint(self.app.sessions, "b" * 64, ident, engine_revision=revision)
        self.assertEqual(denied.exception.status, 404)
        checkpoint = capture.capture_checkpoint(self.app.sessions, scope, ident, engine_revision=revision)
        self.assertEqual(checkpoint.verify(scope, engine_revision=revision).status, "verified_native_exact")
        self.assertEqual(checkpoint.verify(scope, engine_revision="b" * 40).status, "version_mismatch")
        with self.assertRaises(TypeError):
            json.dumps(checkpoint)
        with self.assertRaises(TypeError):
            pickle.dumps(checkpoint)
        with self.assertRaises(TypeError):
            asdict(checkpoint)
        self.assertEqual(self.app.request("state", {"battle_id": ident})[1], after)
