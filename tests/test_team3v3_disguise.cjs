"use strict";

const assert = require("node:assert/strict");
const path = require("node:path");
const test = require("node:test");

const root = path.resolve(__dirname, "..");
process.env.PVP_PVPOKE_SOURCE = path.join(root, "vendor/pvpoke");
const {createTeam3v3Session} = require("../pvpoke_team3v3_disguise.js");
const [quagsire, clodsire, azumarill, fearow, skarmory, wigglytuff] = require("./fixtures/strategy_rows.json");
const gamemasterPath = path.join(root, "tests/fixtures/strategy_gamemaster.json");

function makeHandoff(ownRows = [quagsire, azumarill, wigglytuff], oppRows = [azumarill, clodsire, skarmory]) {
  const wrap = (rows, prefix) => rows.map((row, idx) => ({
    ...row,
    combatant_id: `${prefix}_${idx}`,
    roster_clause_id: `${row.species}_${idx}`,
  }));
  return {
    schema: "rl-private-3v3-handoff-v1",
    ruleset_id: "great-open-1500",
    own_team: wrap(ownRows, "own"),
    opponent_team: wrap(oppRows, "opp"),
  };
}

test("explicit wait produces no fast move damage or energy gain while opponent uses fast", () => {
  const session = createTeam3v3Session(makeHandoff(), {gamemasterPath});
  session.step(["wait", "fast"]);
  session.step(["wait", "wait"]);
  session.step(["wait", "wait"]);

  const replay = session.privateReplay();
  const own = replay.state.sides[0].team[0];
  const opp = replay.state.sides[1].team[0];

  assert.equal(replay.events.filter(e => e.actor === 0 && e.kind === "fast").length, 0);
  assert.equal(opp.hp, opp.max_hp);
  assert.equal(own.energy_points, 0);
  assert.equal(own.cooldown_ms, 0);
  assert.ok(session.legalActions(0).includes("fast"));

  const oppFastEvents = replay.events.filter(e => e.actor === 1 && e.kind === "fast");
  assert.equal(oppFastEvents.length, 1);
  assert.equal(oppFastEvents[0].move_id, "BUBBLE");
  assert.ok(own.hp < own.max_hp);
  assert.ok(opp.energy_points > 0);
});

test("both sides waiting deals zero fast damage, grants zero energy, and advances clocks", () => {
  const session = createTeam3v3Session(makeHandoff([quagsire, clodsire, wigglytuff], [fearow, azumarill, skarmory]), {
    gamemasterPath,
  });
  session.step(["switch_1", "wait"]);
  for (let i = 0; i < 4; i++) {
    session.step(["wait", "wait"]);
  }

  const replay = session.privateReplay();
  const ownSwitched = replay.state.sides[0].team[1];
  const oppLead = replay.state.sides[1].team[0];

  assert.equal(replay.events.filter(e => e.kind === "fast").length, 0);
  assert.equal(ownSwitched.hp, ownSwitched.max_hp);
  assert.equal(ownSwitched.energy_points, 0);
  assert.equal(oppLead.hp, oppLead.max_hp);
  assert.equal(oppLead.energy_points, 0);
  assert.equal(replay.state.turn, 6);
  assert.equal(session.response().info.elapsed_ms, 2500);
  assert.equal(replay.state.sides[0].switch_timer_ms, 43000);
});

test("waiting before, during, and after a charged move never triggers a fallback fast move", () => {
  const session = createTeam3v3Session(makeHandoff(), {
    gamemasterPath,
    shields: [1, 1],
    initial: [[{energy_points: 50}, {}, {}], [{}, {}, {}]],
  });

  session.step(["charge_0", "wait"]);
  assert.equal(session.response().observation.phase, "shield");
  session.step(["wait", "shield_no"]);
  session.step(["wait", "wait"]);
  session.step(["wait", "wait"]);

  const replay = session.privateReplay();
  const own = replay.state.sides[0].team[0];
  const opp = replay.state.sides[1].team[0];

  assert.equal(replay.events.filter(e => e.kind === "fast").length, 0);
  assert.equal(replay.events.filter(e => e.actor === 0 && e.kind === "charged").length, 1);
  assert.equal(own.hp, own.max_hp);
  assert.equal(opp.energy_points, 0);
  assert.ok(opp.hp < opp.max_hp);
});
