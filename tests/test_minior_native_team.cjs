"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {test} = require("node:test");

process.env.PVP_PVPOKE_SOURCE = path.join(__dirname, "../vendor/pvpoke");
const {createMiniorStudySession, createTeamSession} = require("../pvpoke_rl_team_native.js");
const rows = require("./fixtures/strategy_rows.json");
const base = require("./fixtures/strategy_gamemaster.json");
const meteor = "minior_meteor_blue";
const core = "minior_core_blue";
const match = (slot = 0) => {
  const own = [rows[0], rows[1], rows[4]];
  own[slot] = {...rows[0], species: meteor};
  const wrap = (team, prefix) => team.map((row, i) => ({...row, combatant_id: prefix + i,
    roster_clause_id: row.species}));
  return {schema: "rl-private-3v3-handoff-v1", ruleset_id: "great-league-v1",
    own_team: wrap(own, "own"), opponent_team: wrap([rows[2], rows[3], rows[5]], "opp")};
};

function data(t, withCore = true) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "minior-study-"));
  t.after(() => { fs.unlinkSync(path.join(dir, "master.json")); fs.rmdirSync(dir); });
  const gm = structuredClone(base);
  const donor = gm.pokemon.find(p => p.speciesId === rows[0].species);
  // Synthetic combat stats/moves keep the donor's fixture IV/CP. Not live GO data.
  gm.pokemon.push({...donor, speciesId: meteor, speciesName: "Minior Meteor Blue"});
  if (withCore) {
    gm.pokemon.push({...donor, speciesId: core, speciesName: "Minior Core Blue",
      baseStats: {...donor.baseStats, atk: donor.baseStats.atk + 40, def: donor.baseStats.def - 40}});
  }
  const file = path.join(dir, "master.json");
  fs.writeFileSync(file, JSON.stringify(gm));
  return file;
}

test("only the offline entry point can run Minior; ambiguous data fails closed", t => {
  const gamemasterPath = data(t);
  const options = {gamemasterPath, seed: 8};
  assert.equal(createTeamSession(match(), options).response().info.outcome, "unsupported");
  const lead = createMiniorStudySession(match(), options);
  assert.equal(lead.response().info.minior_model, "experimental-after-turn-v1");
  assert.equal(lead.response().info.training_eligible, false);
  assert.throws(() => createMiniorStudySession(match(), {...options, gamemasterPath: data(t, false)}),
    /missing or ambiguous/);
  const bench = createMiniorStudySession(match(1), options);
  assert.equal(bench.observe(1).opponent.revealed.some(p => p.species === meteor), false);
});

test("a shield hit can cross half HP, preserving energy across a switch and replay", t => {
  const options = {gamemasterPath: data(t), seed: 8, shields: [2, 0]};
  const request = match();
  const max = createMiniorStudySession(request, options).observe().own.team[0].max_hp;
  assert.equal(max % 2, 0, "fixture must represent exactly half");
  const seedAt = hp_points => ({...options, initial: [[{hp_points, energy_points: 72}], [{energy_points: 100}]]});
  const boundary = createMiniorStudySession(request, seedAt(max / 2 + 1));
  const first = boundary.step(["wait", "charge_0"]);
  assert.equal(first.observation.phase, "shield");
  assert.equal(first.observation.own.team[0].form, meteor);
  boundary.step(["shield_yes", "wait"]);
  assert.equal(boundary.observe().own.team[0].hp, max / 2);
  assert.equal(boundary.observe().own.team[0].form, meteor);
  const seeded = seedAt(max / 2);
  const session = createMiniorStudySession(request, seeded);
  session.step(["wait", "charge_0"]);
  session.step(["shield_yes", "wait"]);
  let minior = session.observe().own.team[0];
  assert.deepEqual([minior.hp, minior.max_hp, minior.energy_points, minior.form],
    [max / 2 - 1, max, 72, core]);
  assert.equal(session.observe(1).opponent.form, core);
  const seen = session.observe(1).opponent.revealed.find(row => row.species === meteor);
  assert.equal(seen.form, core);
  assert.deepEqual(seen.seen_moves, []);
  for (const key of ["energy_points", "hp", "charged_moves", "combatant_id"]) assert.equal(key in seen, false);

  session.step(["switch_1", "wait"]);
  for (let i = 0; i < 89; i++) session.step(["wait", "wait"]);
  session.step(["switch_0", "wait"]);
  minior = session.observe().own.team[0];
  assert.deepEqual([minior.hp, minior.max_hp, minior.energy_points, minior.form],
    [max / 2 - 1, max, 72, core]);
  assert(session.observe().legal_actions.includes("charge_0"));

  const replay = session.privateReplay();
  const repeat = createMiniorStudySession(request, seeded);
  for (const decision of replay.decisions) repeat.step(decision.actions);
  assert.deepEqual(repeat.privateReplay(), replay);
  assert.equal(replay.events.filter(e => e.kind === "minior_form_changed").length, 1);
});

test("a fainted Minior does not transform", t => {
  const session = createMiniorStudySession(match(), {gamemasterPath: data(t), seed: 3, shields: [0, 0],
    initial: [[{hp_points: 1}], [{energy_points: 100}]]});
  session.step(["wait", "charge_0"]);
  const record = session.privateReplay();
  assert.equal(record.state.sides[0].team[0].hp, 0);
  assert.equal(record.state.sides[0].team[0].form, meteor);
  assert.equal(record.events.some(e => e.kind === "minior_form_changed"), false);
});
