"use strict";

// Local scripted study only. The generated page never receives private replay,
// unseen opponent loadouts, or a connection to the regular practice API.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const vm = require("node:vm");

const gamemasterPath = process.argv[2];
assert(gamemasterPath && process.argv.length === 3, "Provide the pinned GameMaster path");
const digest = crypto.createHash("sha256").update(fs.readFileSync(gamemasterPath)).digest("hex");
assert.equal(digest, "d8e690f82c24d4037e3bb15ff664b63ff7a11005e8255e40c903e1b01712009b",
  "Unrecognized GameMaster: study stopped");
process.env.PVP_PVPOKE_SOURCE = path.join(__dirname, "../vendor/pvpoke");
require("../pvpoke_node_matrix.js").loadMaster(gamemasterPath);
const {data} = globalThis.GameMaster.getInstance();
const {createMiniorStudySession} = require("../pvpoke_rl_team_native.js");
const {Battle, Pokemon} = vm.runInThisContext("({Battle,Pokemon})");
function mon(species, fast, charged1, charged2) {
  const battle = new Battle();
  battle.setCP(1500);
  const poke = new Pokemon(species, 0, battle);
  poke.isCustom = true;
  poke.setLevel(20, false);
  poke.initialize(false);
  return {species, fast, charged1, charged2, cp: poke.cp, atk: 0, def: 0, hp: 0, level: 20,
    combatant_id: species, roster_clause_id: species};
}
const handoff = {
  schema: "rl-private-3v3-handoff-v1", ruleset_id: "great-league-v1",
  own_team: [
    mon("azumarill", "BUBBLE", "PLAY_ROUGH", "ICE_BEAM"),
    mon("quagsire", "MUD_SHOT", "AQUA_TAIL", "STONE_EDGE"),
    mon("clodsire", "POISON_STING", "STONE_EDGE", "EARTHQUAKE"),
  ],
  opponent_team: [
    mon("minior_meteor", "ROLLOUT", "POWER_GEM", "ANCIENT_POWER"),
    mon("wigglytuff", "CHARM", "ICY_WIND", "SWIFT"),
    mon("skarmory", "STEEL_WING", "SKY_ATTACK", "BRAVE_BIRD"),
  ],
};
const options = {gamemasterPath, seed: 8, shields: [0, 1]};
const maxHp = createMiniorStudySession({...handoff,
  own_team: handoff.opponent_team, opponent_team: handoff.own_team}, options).observe().own.team[0].max_hp;
const session = createMiniorStudySession(handoff, {...options,
  initial: [[{energy_points: 100}], [{hp_points: Math.floor(maxHp / 2)}]]});
const snapshots = [{label: "開始：流星フォルム", ...session.response()}];
function step(label, own, enemy) {
  assert(session.observe().legal_actions.includes(own), "Unexpected own action");
  assert(session.observe(1).legal_actions.includes(enemy), "Unexpected opposing action");
  snapshots.push({label, ...session.step([own, enemy])});
}
step("ゲージ技を選択・相手のシールド待ち", "charge_0", "wait");
step("シールド解決後：コアフォルム", "wait", "shield_yes");
assert.deepEqual(snapshots.map(row => row.observation.opponent.form),
  ["minior_meteor", "minior_meteor", "minior_core"]);
for (let i = 0; i < 32 && session.observe().phase === "turn"; i++) {
  const legal = session.observe(1).legal_actions;
  if (legal.includes("charge_0")) {
    step("相手がゲージ技を使う", "wait", "charge_0");
    if (session.observe().phase === "shield") step("ゲージ技の処理後", "shield_no", "wait");
    break;
  }
  step("相手の通常技の進行", "wait", legal.includes("fast") ? "fast" : "wait");
}
assert(snapshots.some(({observation}) => observation.opponent.revealed[0].seen_moves.includes("POWER_GEM")));
assert(snapshots.some(({observation}) => observation.opponent.revealed[0].seen_moves.includes("ROLLOUT")));
for (const {observation, info} of snapshots) {
  assert.equal(info.minior_model, "experimental-after-turn-v1");
  assert.equal(info.training_eligible, false);
  assert.deepEqual(observation.opponent.revealed.map(row => row.species), ["minior_meteor"]);
  for (const k of ["charged_moves", "energy_points", "hp", "combatant_id"]) {
    assert(!(k in observation.opponent.revealed[0]));
  }
}
const observations = snapshots.map(({label, observation, info}) => ({label, observation, info}));
const ids = new Set(observations.flatMap(({observation: v}) => [
  ...v.own.team.flatMap(row => [row.fast_move, ...row.charged_moves.map(m => m.move_id)]),
  ...v.opponent.revealed.flatMap(row => row.seen_moves)]));
const moves = Object.fromEntries(data.moves.filter(m => ids.has(m.moveId)).map(m => [m.moveId, m]));
const pokemon = Object.fromEntries(data.pokemon.filter(p => handoff.own_team.some(r => r.species === p.speciesId)
  || p.speciesId === "minior_meteor" || p.speciesId === "minior_core").map(p => [p.speciesId, {name: p.speciesName}]));
console.log(JSON.stringify({observations, moves, pokemon}));
