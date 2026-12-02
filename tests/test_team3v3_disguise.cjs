"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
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

test("equal-attack CMP tie is seeded, reproducible, diverges across seeds, and KO blocks loser charge", () => {
  const handoff = makeHandoff(
    [quagsire, azumarill, wigglytuff],
    [quagsire, clodsire, skarmory]
  );

  function runTie(seed) {
    const sess = createTeam3v3Session(handoff, {
      gamemasterPath,
      seed,
      shields: [0, 0],
      initial: [
        [{hp_points: 1, energy_points: 50}, {}, {}],
        [{hp_points: 1, energy_points: 50}, {}, {}],
      ],
    });
    const step = sess.step(["charge_0", "charge_0"]);
    return {step, replay: sess.privateReplay()};
  }

  // Same seed reproduces the exact same CMP winner and randomness log.
  const run0a = runTie(0);
  const run0b = runTie(0);
  assert.deepEqual(run0a, run0b);

  // Seed 0 gives actor 1 CMP priority; actor 0 faints before firing its charged move.
  assert.deepEqual(run0a.replay.events.filter(e => e.kind === "charged").map(e => e.actor), [1]);
  assert.deepEqual(run0a.replay.events.filter(e => e.kind === "faint").map(e => e.actor), [0]);
  assert.equal(run0a.step.observation.phase, "replace");
  assert.equal(run0a.replay.state.sides[0].team[0].hp, 0);
  assert.equal(run0a.replay.state.sides[1].team[0].hp, 1);

  // Seed 1 flips CMP priority to actor 0; actor 1 faints before firing its charged move.
  const run1 = runTie(1);
  assert.deepEqual(run1.replay.events.filter(e => e.kind === "charged").map(e => e.actor), [0]);
  assert.deepEqual(run1.replay.events.filter(e => e.kind === "faint").map(e => e.actor), [1]);
  assert.equal(run1.replay.state.sides[0].team[0].hp, 1);
  assert.equal(run1.replay.state.sides[1].team[0].hp, 0);

  // Shield prompt order on equal-attack CMP tie also follows the seeded winner.
  const shield0 = createTeam3v3Session(handoff, {
    gamemasterPath,
    seed: 0,
    shields: [1, 1],
    initial: [[{energy_points: 50}, {}, {}], [{energy_points: 50}, {}, {}]],
  });
  const s0Prompt = shield0.step(["charge_0", "charge_0"]);
  assert.equal(s0Prompt.observation.phase, "shield");
  assert.deepEqual(shield0.legalActions(0), ["shield_yes", "shield_no"]);
  assert.deepEqual(shield0.legalActions(1), ["wait"]);

  const shield1 = createTeam3v3Session(handoff, {
    gamemasterPath,
    seed: 1,
    shields: [1, 1],
    initial: [[{energy_points: 50}, {}, {}], [{energy_points: 50}, {}, {}]],
  });
  const s1Prompt = shield1.step(["charge_0", "charge_0"]);
  assert.equal(s1Prompt.observation.phase, "shield");
  assert.deepEqual(shield1.legalActions(0), ["wait"]);
  assert.deepEqual(shield1.legalActions(1), ["shield_yes", "shield_no"]);
});

test("probabilistic buff effects are seeded, branch across seeds, and persist on wait turns", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "team3v3-buff-seed-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  const gmData = JSON.parse(fs.readFileSync(gamemasterPath, "utf8"));
  gmData.moves.push(
    {
      moveId: "NIGHT_SLASH",
      name: "Night Slash",
      type: "dark",
      power: 50,
      energy: 35,
      energyGain: 0,
      cooldown: 500,
      turns: 1,
      buffs: [2, 0],
      buffTarget: "self",
      buffApplyChance: 0.125,
    },
    {
      moveId: "SCALD_TEST",
      name: "Scald Test",
      type: "water",
      power: 50,
      energy: 35,
      energyGain: 0,
      cooldown: 500,
      turns: 1,
      buffs: [-1, 0],
      buffTarget: "opponent",
      buffApplyChance: 0.5,
    }
  );
  gmData.pokemon.find(p => p.speciesId === "quagsire").chargedMoves.push("NIGHT_SLASH", "SCALD_TEST");
  const customGm = path.join(dir, "gm.json");
  fs.writeFileSync(customGm, JSON.stringify(gmData));

  const quagBuff = {...quagsire, charged1: "NIGHT_SLASH", charged2: "SCALD_TEST"};
  const handoff = makeHandoff(
    [quagBuff, azumarill, wigglytuff],
    [clodsire, azumarill, skarmory]
  );
  const originalRandom = Math.random;

  function runScript(seed, chargedSlot) {
    const sess = createTeam3v3Session(handoff, {
      gamemasterPath: customGm,
      seed,
      shields: [0, 1],
      initial: [[{energy_points: 100}, {}, {}], [{energy_points: 0}, {}, {}]],
    });
    const t1 = sess.step([chargedSlot, "wait"]);
    assert.equal(t1.observation.phase, "shield");
    const t1Resolved = sess.step(["wait", "shield_no"]);
    const t2 = sess.step(["wait", "wait"]);
    const t3 = sess.step(["wait", "wait"]);
    // Also trigger another ShieldInterrupt on turn 4 to confirm rollback never drops turn 1 buffs.
    const t4Prompt = sess.step([chargedSlot, "wait"]);
    assert.equal(t4Prompt.observation.phase, "shield");
    return {t1Resolved, t2, t3, t4Prompt, replay: sess.privateReplay()};
  }

  // Seed 42 with 50% SCALD_TEST triggers [-1, 0] on turn 1 and preserves it across subsequent turns & ShieldInterrupt.
  const scald42a = runScript(42, "charge_1");
  const scald42b = runScript(42, "charge_1");
  assert.equal(Math.random, originalRandom);
  assert.deepEqual(scald42a, scald42b);
  assert.deepEqual(scald42a.t1Resolved.observation.opponent.revealed[0] !== undefined, true);
  assert.deepEqual(scald42a.replay.state.sides[1].team[0].buffs, [-1, 0]);
  assert.deepEqual(scald42a.t4Prompt.observation.own.team[0].buffs, [0, 0]);
  // Check turn-by-turn state stability: turn 1 -> turn 2 -> turn 3 via privateReplay on a clean wait sequence.
  const sess42 = createTeam3v3Session(handoff, {
    gamemasterPath: customGm,
    seed: 42,
    shields: [0, 0],
    initial: [[{energy_points: 50}, {}, {}], [{}, {}, {}]],
  });
  sess42.step(["charge_1", "wait"]);
  assert.deepEqual(sess42.privateReplay().state.sides[1].team[0].buffs, [-1, 0]);
  sess42.step(["wait", "wait"]);
  assert.deepEqual(sess42.privateReplay().state.sides[1].team[0].buffs, [-1, 0]);
  sess42.step(["wait", "wait"]);
  assert.deepEqual(sess42.privateReplay().state.sides[1].team[0].buffs, [-1, 0]);

  // Seed 0 with 50% SCALD_TEST does not trigger the debuff (different seed -> different branch).
  const scald0 = runScript(0, "charge_1");
  assert.deepEqual(scald0.replay.state.sides[1].team[0].buffs, [0, 0]);

  // Seed 4 with 12.5% NIGHT_SLASH triggers [+2, 0] on turn 1 and keeps it across wait turns without vanishing.
  const ns4a = runScript(4, "charge_0");
  const ns4b = runScript(4, "charge_0");
  assert.deepEqual(ns4a, ns4b);
  assert.deepEqual(ns4a.t1Resolved.observation.own.team[0].buffs, [2, 0]);
  assert.deepEqual(ns4a.t2.observation.own.team[0].buffs, [2, 0]);
  assert.deepEqual(ns4a.t3.observation.own.team[0].buffs, [2, 0]);
  assert.deepEqual(ns4a.t4Prompt.observation.own.team[0].buffs, [2, 0]);

  // Seed 42 with 12.5% NIGHT_SLASH does not trigger [+2, 0] on turn 1 and stays [0, 0] across wait turns.
  const ns42 = runScript(42, "charge_0");
  assert.deepEqual(ns42.t1Resolved.observation.own.team[0].buffs, [0, 0]);
  assert.deepEqual(ns42.t2.observation.own.team[0].buffs, [0, 0]);
  assert.deepEqual(ns42.t3.observation.own.team[0].buffs, [0, 0]);
  assert.equal(Math.random, originalRandom);
});
