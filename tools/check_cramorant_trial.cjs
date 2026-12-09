"use strict";

// Manual, offline model characterization. This never changes the real 3v3
// guard or module on disk. An upstream file with this exact digest is required.
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const Module = require("node:module");
const path = require("node:path");
const vm = require("node:vm");
const root = path.resolve(__dirname, "..");
process.env.PVP_PVPOKE_SOURCE = path.join(root, "vendor/pvpoke");

const input = process.argv[2];
assert.ok(input, "Usage: node tools/check_cramorant_trial.cjs /path/to/pinned/gamemaster.json");
const gamemasterPath = path.resolve(input);
assert.equal(crypto.createHash("sha256").update(fs.readFileSync(gamemasterPath)).digest("hex"),
  "d8e690f82c24d4037e3bb15ff664b63ff7a11005e8255e40c903e1b01712009b");
require("../pvpoke_node_matrix.js").loadMaster(gamemasterPath);
const {Pokemon, Battle} = vm.runInThisContext("({Pokemon,Battle})");
const nativePath = path.join(root, "pvpoke_rl_team_native.js");
const native = fs.readFileSync(nativePath, "utf8");

function replaceOnce(source, needle, replacement) {
  const parts = source.split(needle);
  assert.equal(parts.length, 2, "Characterization anchor drifted; review using the new source");
  return parts.join(replacement);
}

const allow = replaceOnce(native, "(!isMimikyu && poke.formChange)",
  '(!isMimikyu && poke.originalFormId !== "cramorant" && poke.formChange)');
const beforeCharge = '      if (action.type !== "charged") return true;';
const simplySkip = replaceOnce(allow, beforeCharge,
  beforeCharge + '\n      if (typeof action.value === "string") return true;');
const adaptedBefore = replaceOnce(allow, beforeCharge, beforeCharge + `
      if (typeof action.value === "string") {
        const expected = {cramorant_gulping: "GULP_MISSILE_ARROKUDA",
          cramorant_gorging: "GULP_MISSILE_PIKACHU"}[actor.activeFormId];
        const move = actor.extraChargedMovePool.find(entry => entry.moveId === action.value);
        if (action.value !== expected || !move || move.energy !== 0 ||
            !move.hasTag("instant") || !move.hasTag("ignoresFaint")) throw new UnsupportedMechanic();
        return true;
      }`);
// Preserve the exact reviewed callback on either base. Do not remove
// the single-anchor check or accept an arbitrary future callback shape.
const resolveVariants = [
  "  battle.onMoveResolved = (actor, defender, move, _damage, shielded) => {",
  "  battle.onMoveResolved = (actor, defender, move, damage, shielded) => {",
];
const reviewed = resolveVariants.filter(anchor => adaptedBefore.includes(anchor));
assert.equal(reviewed.length, 1, "Review the native move-resolved callback before running this trial.");
const [resolve] = reviewed;
const adapted = replaceOnce(adaptedBefore, resolve, resolve + `
    if (move.hasTag("instant") && actor.originalFormId === "cramorant" &&
        ["GULP_MISSILE_ARROKUDA", "GULP_MISSILE_PIKACHU"].includes(move.moveId)) {
      emit("gulp_missile", actor.index, {species: actor.speciesId, move_id: move.moveId});
      return;
    }`);

function moduleSession(source) {
  const isolated = new Module(nativePath, module);
  isolated.filename = nativePath;
  isolated.paths = module.paths;
  isolated._compile(source, nativePath);
  return isolated.exports.createTeamSession;
}

function mon(species, fast, charged1, charged2) {
  const b = new Battle();
  b.setCP(1500);
  const p = new Pokemon(species, 0, b);
  p.isCustom = true;
  p.setLevel(20, false);
  p.initialize(false);
  return {species, fast, charged1, charged2, cp: p.cp, atk: 0, def: 0, hp: 0,
    level: 20, combatant_id: species, roster_clause_id: species};
}
const azumarill = mon("azumarill", "BUBBLE", "PLAY_ROUGH", "ICE_BEAM");
const handoff = {
  schema: "rl-private-3v3-handoff-v1", ruleset_id: "great-league-v1",
  own_team: [mon("cramorant", "PECK", "SURF", "FLY"), azumarill,
    mon("clodsire", "POISON_STING", "STONE_EDGE", "EARTHQUAKE")],
  opponent_team: [mon("quagsire", "WATER_GUN", "AQUA_TAIL", "STONE_EDGE"),
    mon("wigglytuff", "CHARM", "ICY_WIND", "SWIFT"), azumarill],
};
const seed = 123;
const fresh = build => moduleSession(build)(handoff, {
  gamemasterPath, seed, shields: [0, 0], initial: [[{energy_points: 100}], [{energy_points: 100}]],
});
const scenario = session => {
  for (const actions of [["charge_0", "wait"], ["wait", "wait"], ["wait", "charge_0"]]) {
    session.step(actions);
  }
  return session;
};
const guarded = fresh(native);
assert.equal(guarded.response().info.outcome, "unsupported");
assert.throws(() => scenario(fresh(allow)), error =>
  error instanceof TypeError && /formChange/.test(error.message));
const incorrect = scenario(fresh(simplySkip));
assert.equal(incorrect.response().info.elapsed_ms, 30500);
const trial = scenario(fresh(adapted));
assert.equal(trial.response().info.elapsed_ms, 20500);
assert.deepEqual(trial.observe(1).opponent.revealed[0].seen_moves, ["SURF"]);
const events = trial.privateReplay().events;
assert.equal(events.filter(e => e.kind === "charge_announced").length, 2);
assert.equal(events.filter(e => e.kind === "gulp_missile").length, 1);
console.log("Cramorant model trial: guard, crash, extra time, and isolated handling verified.");
