"""Tests for public_observation() post-charge fast_timing projection using real Native telemetry."""
import json
from pathlib import Path
import subprocess
import unittest

import pvpoke_team_battle as battle

ROOT = Path(__file__).resolve().parent.parent


def _run_native_script(js_body: str):
    proc = subprocess.run(
        ["node", "-e", js_body],
        cwd=ROOT,
        env={"PVP_PVPOKE_SOURCE": str(ROOT / "vendor/pvpoke"), **__import__("os").environ},
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(f"node failed ({proc.returncode}): {proc.stderr}")
    return json.loads(proc.stdout)


class PublicObservationPostChargeFastTimingTests(unittest.TestCase):
    def test_native_post_charge_shield_switch_and_no_carryover(self):
        telemetry = _run_native_script(r"""
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {createTeamSession} = require("./pvpoke_rl_team_native.js");
const rows = require("./tests/fixtures/strategy_rows.json");
const bySpecies = Object.fromEntries(rows.map(r => [r.species, r]));
const gmRaw = JSON.parse(fs.readFileSync("./tests/fixtures/strategy_gamemaster.json", "utf8"));
const baseFearow = gmRaw.pokemon.find(p => p.speciesId === "fearow");
gmRaw.pokemon.push(
  {...structuredClone(baseFearow), speciesId: "test_4t", speciesName: "Test4T", fastMoves: ["CONFUSION"]},
  {...structuredClone(baseFearow), speciesId: "test_5t", speciesName: "Test5T", fastMoves: ["INCINERATE"]}
);
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "pub-obs-"));
const gmPath = path.join(dir, "gm.json");
fs.writeFileSync(gmPath, JSON.stringify(gmRaw));
const mkHandoff = (p0, p1) => ({
  schema: "rl-private-3v3-handoff-v1",
  ruleset_id: "cp1500-lv50-v1",
  own_team: [
    {...p0, combatant_id: "own_0", roster_clause_id: p0.species},
    {...bySpecies.skarmory, fast: "AIR_SLASH", combatant_id: "own_1", roster_clause_id: "skarmory"},
    {...bySpecies.clodsire, combatant_id: "own_2", roster_clause_id: "clodsire"},
  ],
  opponent_team: [
    {...p1, combatant_id: "opp_0", roster_clause_id: p1.species},
    {...bySpecies.wigglytuff, combatant_id: "opp_1", roster_clause_id: "wigglytuff"},
    {...bySpecies.azumarill, combatant_id: "opp_2", roster_clause_id: "azumarill"},
  ],
});
const out = {};

// 1. 5T Incinerate floating on unshielded & shielded charged turn, plus T4 no-carryover
for (const shield of ["shield_no", "shield_yes"]) {
  const s = createTeamSession(mkHandoff({...bySpecies.fearow, species: "test_5t", fast: "INCINERATE"}, bySpecies.quagsire), {
    gamemasterPath: gmPath, seed: 1, shields: [2, 2], initial: [[], [{energy_points: 35}]],
  });
  s.step(["fast", "charge_0"]);
  const atShield = {view: s.observe(0), ft: s.fastTiming()};
  s.step([shield, "wait"]);
  const postCharge = {view: s.observe(0), ft: s.fastTiming()};
  s.step(["wait", "wait"]); // resolves floating 5T fast on T2
  const afterResolve = {view: s.observe(0), ft: s.fastTiming()};
  s.step(["fast", "wait"]); // T3 starts fresh 5T Incinerate -> T4 must report left=4 (no carryover!)
  const nextFast = {view: s.observe(0), ft: s.fastTiming()};
  out["incinerate_" + shield] = {atShield, postCharge, afterResolve, nextFast};
}

// 2. Voluntary switch on charged turn clears switching actor's queue; no false fast_timing
{
  const s = createTeamSession(mkHandoff({...bySpecies.fearow, species: "test_5t", fast: "INCINERATE"}, bySpecies.quagsire), {
    gamemasterPath: gmPath, seed: 1, shields: [2, 2], initial: [[], [{energy_points: 35}]],
  });
  s.step(["switch_1", "charge_0"]);
  s.step(["shield_no", "wait"]);
  out.voluntary_switch_on_charge = {view: s.observe(0), ft: s.fastTiming()};
}

// 3. Opponent floating 5T fast when P0 throws charged move, followed by P0 zero-turn switch on T2
{
  const s = createTeamSession(mkHandoff(bySpecies.quagsire, {...bySpecies.fearow, species: "test_5t", fast: "INCINERATE"}), {
    gamemasterPath: gmPath, seed: 1, shields: [2, 2], initial: [[{energy_points: 35}], []],
  });
  s.step(["charge_0", "fast"]);
  s.step(["wait", "shield_no"]);
  const postCharge = {view: s.observe(0), ft: s.fastTiming()};
  s.step(["switch_1", "wait"]); // Battle.js resolves opponent's floating 5T fast before zero-turn swap
  const afterSwap = {view: s.observe(0), ft: s.fastTiming()};
  out.opponent_float_before_swap = {postCharge, afterSwap};
}

// 4. Forced replacement after KO charged move clears queue; fresh 5T fast after replacement has no carryover
{
  const s = createTeamSession(mkHandoff({...bySpecies.fearow, species: "test_5t", fast: "INCINERATE"}, bySpecies.quagsire), {
    gamemasterPath: gmPath, seed: 1, shields: [0, 0], initial: [[{hp_points: 1}], [{energy_points: 35}]],
  });
  s.step(["fast", "charge_0"]); // P0 faints -> phase=replace, queue cleared
  const atReplace = {view: s.observe(0), ft: s.fastTiming()};
  s.step(["switch_1", "wait"]); // Skarmory enters on T2 (post-charge turn)
  const afterReplace = {view: s.observe(0), ft: s.fastTiming()};
  s.step(["wait", "wait"]); // T2 post-charge lock completes -> T3
  s.step(["fast", "wait"]); // Skarmory (3T Air Slash) starts on T3 -> T4 must report left=2 (no carryover from T1 charge)
  const afterFreshFast = {view: s.observe(0), ft: s.fastTiming()};
  out.forced_replace_no_carryover = {atReplace, afterReplace, afterFreshFast};
}

fs.rmSync(dir, {recursive: true, force: true});
console.log(JSON.stringify(out));
""")

        for shield in ("shield_no", "shield_yes"):
            case = telemetry[f"incinerate_{shield}"]
            # Shield phase exposes no fast_timing
            pub_shield = battle.public_observation(case["atShield"]["view"], case["atShield"]["ft"])
            self.assertEqual(pub_shield["phase"], "shield")
            self.assertEqual(pub_shield["fast_timing"], [])

            # Post-charge turn (T=2): raw native left=4, public_observation corrects to left=1
            self.assertEqual(case["postCharge"]["ft"][0]["left"], 4)
            pub_post = battle.public_observation(case["postCharge"]["view"], case["postCharge"]["ft"])
            self.assertEqual(pub_post["turn"], 2)
            self.assertEqual(pub_post["fast_timing"], [{"actor": "self", "turns": 5, "left": 1, "started_turn": 1}])

            # After T2 resolves floating fast, queue is empty
            pub_resolved = battle.public_observation(case["afterResolve"]["view"], case["afterResolve"]["ft"])
            self.assertEqual(pub_resolved["fast_timing"], [])

            # T3 starts fresh 5T Incinerate -> T4 MUST NOT inherit T1 charged event (left stays 4)
            pub_next = battle.public_observation(case["nextFast"]["view"], case["nextFast"]["ft"])
            self.assertEqual(pub_next["turn"], 4)
            self.assertEqual(pub_next["fast_timing"], [{"actor": "self", "turns": 5, "left": 4, "started_turn": 3}])

        # Voluntary switch on charged turn -> no fast_timing
        pub_sw = battle.public_observation(
            telemetry["voluntary_switch_on_charge"]["view"],
            telemetry["voluntary_switch_on_charge"]["ft"],
        )
        self.assertEqual(pub_sw["fast_timing"], [])

        # Opponent floating 5T fast before post-charge swap -> left=1 on T2, resolved on swap
        opp_case = telemetry["opponent_float_before_swap"]
        self.assertEqual(opp_case["postCharge"]["ft"][0]["left"], 4)
        pub_opp = battle.public_observation(opp_case["postCharge"]["view"], opp_case["postCharge"]["ft"])
        self.assertEqual(pub_opp["fast_timing"], [{"actor": "opponent", "turns": 5, "left": 1, "started_turn": 1}])
        pub_after_swap = battle.public_observation(opp_case["afterSwap"]["view"], opp_case["afterSwap"]["ft"])
        self.assertEqual(pub_after_swap["fast_timing"], [])
        self.assertTrue(any(e["kind"] == "fast" and e["actor"] == "opponent" and e["turn"] == 2
                            for e in pub_after_swap["recent_events"]))

        # Forced replacement after KO charged move -> no carryover to fresh fast move
        rep_case = telemetry["forced_replace_no_carryover"]
        self.assertEqual(battle.public_observation(rep_case["atReplace"]["view"], rep_case["atReplace"]["ft"])["fast_timing"], [])
        self.assertEqual(battle.public_observation(rep_case["afterReplace"]["view"], rep_case["afterReplace"]["ft"])["fast_timing"], [])
        pub_fresh = battle.public_observation(rep_case["afterFreshFast"]["view"], rep_case["afterFreshFast"]["ft"])
        self.assertEqual(pub_fresh["turn"], 4)
        self.assertEqual(pub_fresh["fast_timing"], [{"actor": "self", "turns": 3, "left": 2, "started_turn": 3}])

    def test_synthetic_same_turn_started_fast_not_clamped(self):
        # Defensive check: even on a post-charge turn (T=5, charged at T=4),
        # only an earlier queued fast move (started_turn < 5) is clamped to left=1.
        view = {
            "schema": battle.SCHEMA,
            "phase": "turn",
            "ruleset_id": "cp1500-lv50-v1",
            "legal_actions": ["wait"],
            "turn": 5,
            "elapsed_ms": 11500,
            "own": {
                "active_slot": 0, "shields": 2, "switch_timer_ms": 0,
                "team": [{
                    "species": "fearow", "hp": 100, "max_hp": 100, "energy_points": 0,
                    "buffs": [0, 0], "cooldown_ms": 1500, "combatant_id": "own_0",
                    "fast_move": "INCINERATE",
                    "charged_moves": [{"move_id": "DRILL_PECK", "energy_cost": 40}],
                }],
            },
            "opponent": {
                "active_species": "quagsire", "shields": 2,
                "revealed": [{"species": "quagsire", "fainted": False, "hp_bucket_5pct": 20, "seen_moves": ["AQUA_TAIL"]}],
            },
            "recent_events": [
                {"seq": 10, "turn": 4, "kind": "charged", "actor": "opponent", "species": "quagsire", "move_id": "AQUA_TAIL", "shielded": False},
            ],
        }
        ft = [
            {"actor": "self", "turns": 5, "left": 4, "started_turn": 4},
            {"actor": "opponent", "turns": 5, "left": 5, "started_turn": 5},
        ]
        pub = battle.public_observation(view, ft)
        self.assertEqual(pub["fast_timing"], [
            {"actor": "self", "turns": 5, "left": 1, "started_turn": 4},
            {"actor": "opponent", "turns": 5, "left": 5, "started_turn": 5},
        ])


if __name__ == "__main__":
    unittest.main()
