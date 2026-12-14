"""Integration tests connecting Mimikyu Disguise and public/private boundaries to PR #123."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pvpoke_rl_team_env import SixToThreeEnvironment
from pvpoke_rl_team_state import ThreeVThreeSnapshot
from pvpoke_team_battle import BattleSession
from pvpoke_team_battle_ui import HTML as TEAM_BATTLE_HTML
from test_battle_service import FIXTURES, ROWS
from test_rl_team_env import action_for
import test_team_battle_http as http_helper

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

    def test_quick_practice_marker_only_uses_visible_opponent(self):
        session = BattleSession("scope", None, {"opponent": {
            "active_species": "quagsire",
            "revealed": [{"species": "quagsire"}],
        }}, 0, None, quick=True)
        self.assertNotIn("disguise_model", session.snapshot("test"))
        session.observation["opponent"]["revealed"].append({"species": "mimikyu", "disguise": "busted"})
        self.assertEqual(session.snapshot("test")["disguise_model"], "practice-disguise-v1")

    def test_team_battle_http_and_ui_handle_mimikyu_disguise(self):
        self.assertIn("ばけのかわ未発動", TEAM_BATTLE_HTML)
        self.assertIn("ばけのかわ発動済", TEAM_BATTLE_HTML)

        helper = http_helper.TeamBattleHTTPTests()
        helper.setUp()
        try:
            _, gm = make_mimikyu_gm(helper.work)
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
                (helper.work / "gamemaster.json").write_text(json.dumps(gm), encoding="utf-8")

                code, start = helper.request("start", {"party_id": party["id"]})
                self.assertEqual(code, 200, start)
                self.assertEqual(start["disguise_model"], "practice-disguise-v1")
                helper.battles.append((start["battle_id"], None))
                code, after_sel = helper.request("step", helper.step_payload(start, "0,1,2|0"))
                self.assertEqual(code, 200, after_sel)
                own_lead = after_sel["observation"]["own"]["team"][0]
                self.assertEqual(own_lead["species"], "mimikyu")
                self.assertEqual(own_lead["disguise"], "intact")
                self.assertNotIn("buffs", after_sel["observation"]["opponent"])
                code, quick = helper.request("start", {"quick_three": True,
                                                      "own_members": party_rows[:3]})
                self.assertEqual(code, 200, quick)
                helper.battles.append((quick["battle_id"], None))
                self.assertEqual(quick["disguise_model"], "practice-disguise-v1")
                self.assertEqual(quick["observation"]["own"]["team"][0]["disguise"], "intact")
        finally:
            helper.doCleanups()


if __name__ == "__main__":
    unittest.main()
