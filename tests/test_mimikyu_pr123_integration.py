"""Integration tests connecting Mimikyu Disguise and public/private boundaries to PR #123."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from pvpoke_observed_observation import Context, ObservationV2, digest
from pvpoke_rl_mc_train import LearningError, PublicMonteCarloPolicy, public_state
from pvpoke_rl_replay_env import ReplayStepEnv
from pvpoke_rl_team_env import SixToThreeEnvironment
from pvpoke_rl_team_state import ThreeVThreeSnapshot
import pvpoke_team_battle as battle
from pvpoke_team_battle_ui import HTML as TEAM_BATTLE_HTML
from test_battle_service import FIXTURES, ROWS
from test_rl_mc_train import public_tactics
from test_rl_team_env import action_for
import test_team_battle_http as http_helper
from tools.rl_tournament_rules import (
    evaluate_simulator_analyzability,
    evaluate_tournament_eligibility,
)

MIMIKYU_ROW = {
    "species": "mimikyu",
    "fast": "SHADOW_CLAW",
    "charged1": "SHADOW_SNEAK",
    "charged2": "PLAY_ROUGH",
    "atk": 4,
    "def": 14,
    "hp": 15,
    "level": 25,
    "cp": 1495,
}


def make_mimikyu_gm(work: Path) -> tuple[Path, dict]:
    gm = json.loads((FIXTURES / "strategy_gamemaster.json").read_text(encoding="utf-8"))
    disguised = {
        "dex": 778,
        "speciesName": "Mimikyu",
        "speciesId": "mimikyu",
        "originalFormId": "mimikyu",
        "baseStats": {"atk": 177, "def": 199, "hp": 146},
        "types": ["ghost", "fairy"],
        "fastMoves": ["SHADOW_CLAW", "HEX"],
        "chargedMoves": ["SHADOW_SNEAK", "PLAY_ROUGH"],
        "defaultIVs": {"cp1500": [25, 4, 14, 15]},
        "nativeStatBuffs": [0, 0],
        "released": True,
        "formChange": {
            "type": "set",
            "trigger": "charged_move_damage",
            "effect": "protect",
            "moveId": "ANY",
            "alternativeFormId": "mimikyu_busted",
            "resetOnSwitch": False,
        },
    }
    gm["pokemon"].extend([
        disguised,
        {
            **disguised,
            "speciesName": "Mimikyu (Busted)",
            "speciesId": "mimikyu_busted",
            "nativeStatBuffs": [0, -1],
            "released": False,
            "formChange": {"type": "set", "trigger": "none", "resetOnSwitch": False},
        },
    ])
    path = work / "mimikyu_gm.json"
    path.write_text(json.dumps(gm), encoding="utf-8")
    return path, gm


class MimikyuPR123IntegrationTests(unittest.TestCase):
    def test_six_to_three_env_supports_mimikyu_without_leaking_hidden_bench(self):
        with tempfile.TemporaryDirectory() as tmp:
            gm_path, _ = make_mimikyu_gm(Path(tmp))
            base_six = list(ROWS[:5]) + [MIMIKYU_ROW]

            def six(prefix):
                return [
                    {**r, "combatant_id": f"{prefix}{i}", "roster_clause_id": r["species"]}
                    for i, r in enumerate(base_six)
                ]

            own, enemy = six("own"), six("opp")
            public = [{k: r[k] for k in ("species", "roster_clause_id")} for r in enemy]

            with SixToThreeEnvironment(
                gm_path, own, public, enemy, (3, 4, 5), 3, ruleset_id="great-league-v1"
            ) as with_bench, SixToThreeEnvironment(
                gm_path, own, public, enemy, (3, 4, 2), 3, ruleset_id="great-league-v1"
            ) as without_bench:
                self.assertEqual(with_bench.reset(seed=7), without_bench.reset(seed=7))
                obs_a, *_ = with_bench.step("3,4,5|5")
                obs_b, *_ = without_bench.step("3,4,5|5")
                # Hidden opposing bench Mimikyu (slot 5 vs slot 2) does not leak at opening.
                self.assertEqual(obs_a, obs_b)
                self.assertEqual(obs_a["own"]["team"][0]["species"], "mimikyu")
                self.assertEqual(obs_a["own"]["team"][0]["disguise"], "intact")
                self.assertNotIn("active_disguise", obs_a["opponent"])
                self.assertNotIn("mimikyu", [m["species"] for m in obs_a["opponent"]["revealed"]])

                info = {}
                view = obs_a
                trunc = term = False
                for step in range(800):
                    view, reward, term, trunc, info = with_bench.step(action_for(view))
                    if term or trunc:
                        break
                self.assertTrue(term, (step, trunc, info))
                self.assertFalse(trunc)
                self.assertEqual(info["disguise_model"], "provisional-v1")
                self.assertTrue(info["training_eligible"])

    def test_three_v_three_snapshot_isolates_disguise_to_revealed_slots(self):
        snap = {
            "turn": 4,
            "sides": [
                {
                    "active_slot": 0,
                    "shields": 1,
                    "switch_timer_ms": 0,
                    "team": [
                        {"species": "mimikyu", "hp": 110, "max_hp": 111, "energy_points": 30,
                         "buffs": [0, -1], "cooldown_ms": 0, "disguise": "busted"},
                        {"species": "quagsire", "hp": 120, "max_hp": 120, "energy_points": 0,
                         "buffs": [0, 0], "cooldown_ms": 0},
                        {"species": "azumarill", "hp": 150, "max_hp": 150, "energy_points": 0,
                         "buffs": [0, 0], "cooldown_ms": 0},
                    ],
                },
                {
                    "active_slot": 0,
                    "shields": 2,
                    "switch_timer_ms": 0,
                    "team": [
                        {"species": "clodsire", "hp": 140, "max_hp": 140, "energy_points": 0,
                         "buffs": [0, 0], "cooldown_ms": 0},
                        {"species": "mimikyu", "hp": 111, "max_hp": 111, "energy_points": 45,
                         "buffs": [0, 0], "cooldown_ms": 0, "disguise": "intact"},
                        {"species": "skarmory", "hp": 130, "max_hp": 130, "energy_points": 0,
                         "buffs": [0, 0], "cooldown_ms": 0},
                    ],
                },
            ],
        }
        state = ThreeVThreeSnapshot(snap)
        hidden_view = state.observe(own_side=0)
        self.assertEqual(hidden_view["own"]["team"][0]["disguise"], "busted")
        self.assertNotIn("active_disguise", hidden_view["opponent"])
        self.assertNotIn("revealed_disguise", hidden_view["opponent"])

        revealed_view = state.observe(own_side=0, revealed_opponent_slots=(1,))
        self.assertEqual(revealed_view["opponent"]["revealed_disguise"], {"mimikyu": "intact"})

        bad = deepcopy(snap)
        bad["sides"][0]["team"][0]["disguise"] = "invalid"
        with self.assertRaises(ValueError):
            ThreeVThreeSnapshot(bad)

    def test_mc_public_state_distinguishes_disguise_without_leaking_private_fields(self):
        intact = public_tactics()
        intact["own"]["team"][0]["species"] = "mimikyu"
        intact["own"]["team"][0]["disguise"] = "intact"
        intact["opponent"]["active_species"] = "mimikyu"
        intact["opponent"]["active_disguise"] = "intact"
        intact["opponent"]["revealed"][0]["species"] = "mimikyu"
        intact["opponent"]["revealed"][0]["disguise"] = "intact"

        busted_enemy = deepcopy(intact)
        busted_enemy["opponent"]["active_disguise"] = "busted"
        busted_enemy["opponent"]["revealed"][0]["disguise"] = "busted"

        with_secret = deepcopy(intact)
        with_secret["opponent"]["hidden_buffs"] = [0, -1]

        self.assertEqual(public_state(intact), public_state(with_secret))
        self.assertNotEqual(public_state(intact), public_state(busted_enemy))

        bad = deepcopy(intact)
        bad["opponent"]["active_disguise"] = "unknown"
        with self.assertRaises(LearningError):
            public_state(bad)

    def test_tournament_analyzability_accepts_gamemaster_mimikyu_and_respects_bans(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, gm = make_mimikyu_gm(Path(tmp))
            by_id = {p["speciesId"]: p for p in gm["pokemon"]}
            res = evaluate_simulator_analyzability("mimikyu", by_id)
            self.assertEqual(
                res, {"species": "mimikyu", "simulator_analyzable": True, "reason": "supported"}
            )
            self.assertFalse(
                evaluate_tournament_eligibility("mimikyu", "play-pokemon-worlds-2026-gl")["tournament_eligible"]
            )
            self.assertTrue(
                evaluate_tournament_eligibility("mimikyu", "play-pokemon-cs-2026-11-16-gl")["tournament_eligible"]
            )

    def test_replay_env_validates_context_initial_disguise(self):
        request = {
            "self": MIMIKYU_ROW,
            "opponent": ROWS[0],
            "initial": [{"energy_points": 0, "disguise": "intact"}, {}],
            "shields": [1, 1],
            "policy": {
                "own_charged_moves": [
                    {"move_id": "SHADOW_SNEAK", "energy_cost": 45},
                    {"move_id": "PLAY_ROUGH", "energy_cost": 60},
                ]
            },
        }
        good_ctx = Context(digest(MIMIKYU_ROW), (45, 60), 0, (1, 1), 8, ROWS[0]["species"], ("intact", None))
        ReplayStepEnv(request, good_ctx, lambda r: {"schema": "observed-native-v2"})

        bad_ctx = Context(digest(MIMIKYU_ROW), (45, 60), 0, (1, 1), 8, ROWS[0]["species"], ("busted", None))
        with self.assertRaises(ValueError):
            ReplayStepEnv(request, bad_ctx, lambda r: {"schema": "observed-native-v2"})

    def test_team_battle_http_and_ui_handle_mimikyu_disguise(self):
        self.assertIn("ばけのかわ未発動", TEAM_BATTLE_HTML)
        self.assertIn("ばけのかわ発動済", TEAM_BATTLE_HTML)

        helper = http_helper.TeamBattleHTTPTests()
        helper.setUp()
        try:
            gm_path, gm = make_mimikyu_gm(helper.work)
            species = {row["speciesId"]: row for row in gm["pokemon"]}
            catalog = {
                sid: {"fastMoves": row["fastMoves"], "chargedMoves": http_helper.web.engine.charged_move_pool(row)}
                for sid, row in species.items()
            }
            mim_member = {
                **MIMIKYU_ROW,
                "level_override": MIMIKYU_ROW["level"],
            }
            mim_member.pop("level")
            mim_member.pop("cp")
            party_rows = [mim_member, *helper.rows[:5]]
            party = helper.store.save_party({
                "name": "MimikyuPractice",
                "members": party_rows,
                "opponents": list(reversed(party_rows)),
            })
            with ExitStack() as stack:
                stack.enter_context(patch.object(http_helper.web, "CATALOG", {"ready": True, "species": catalog}))
                stack.enter_context(patch.object(http_helper.web.engine, "game_data", return_value=(gm, helper.cpms, species)))
                gm_path.write_text(json.dumps(gm), encoding="utf-8")
                (helper.work / "gamemaster.json").write_text(json.dumps(gm), encoding="utf-8")

                code, start = helper.request("start", {"party_id": party["id"]})
                self.assertEqual(code, 200, start)
                helper.battles.append((start["battle_id"], None))
                code, after_sel = helper.request("step", helper.step_payload(start, "0,1,2|0"))
                self.assertEqual(code, 200, after_sel)
                own_lead = after_sel["observation"]["own"]["team"][0]
                self.assertEqual(own_lead["species"], "mimikyu")
                self.assertEqual(own_lead["disguise"], "intact")
                self.assertNotIn("buffs", after_sel["observation"]["opponent"])
        finally:
            helper.doCleanups()


if __name__ == "__main__":
    unittest.main()
