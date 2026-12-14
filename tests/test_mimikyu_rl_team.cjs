"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const root = path.resolve(__dirname, "..");
process.env.PVP_PVPOKE_SOURCE = path.join(root, "vendor/pvpoke");
const {createTeamSession} = require("../pvpoke_rl_team_native.js");
const {createStatefulSession} = require("../pvpoke_rl_stateful_native.js");
const {loadMaster, strategyRunner} = require("../pvpoke_node_matrix.js");
const rows = require("./fixtures/strategy_rows.json");
const baseGmPath = path.join(root, "tests/fixtures/strategy_gamemaster.json");

const MIMIKYU_ROW = {
  species: "mimikyu",
  fast: "SHADOW_CLAW",
  charged1: "SHADOW_SNEAK",
  charged2: "PLAY_ROUGH",
  atk: 4,
  def: 14,
  hp: 15,
  level: 25,
  cp: 1495,
};

function makeMimikyuGamemaster(dir) {
  const gm = JSON.parse(fs.readFileSync(baseGmPath, "utf8"));
  const disguised = {
    dex: 778,
    speciesName: "Mimikyu",
    speciesId: "mimikyu",
    originalFormId: "mimikyu",
    baseStats: {atk: 177, def: 199, hp: 146},
    types: ["ghost", "fairy"],
    fastMoves: ["SHADOW_CLAW", "HEX"],
    chargedMoves: ["SHADOW_SNEAK", "PLAY_ROUGH"],
    defaultIVs: {cp1500: [25, 4, 14, 15]},
    nativeStatBuffs: [0, 0],
    released: true,
    formChange: {
      type: "set",
      trigger: "charged_move_damage",
      effect: "protect",
      moveId: "ANY",
      alternativeFormId: "mimikyu_busted",
      resetOnSwitch: false,
    },
  };
  gm.pokemon.push(disguised, {
    ...disguised,
    speciesName: "Mimikyu (Busted)",
    speciesId: "mimikyu_busted",
    nativeStatBuffs: [0, -1],
    released: false,
    formChange: {type: "set", trigger: "none", resetOnSwitch: false},
  });
  const gmPath = path.join(dir, "mimikyu_gamemaster.json");
  fs.writeFileSync(gmPath, JSON.stringify(gm));
  return gmPath;
}

function handoff(ownRows, oppRows) {
  const wrap = (team, prefix) => team.map((r, i) => ({
    ...r,
    combatant_id: `${prefix}_${i}`,
    roster_clause_id: r.species,
  }));
  return {
    schema: "rl-private-3v3-handoff-v1",
    ruleset_id: "great-league-v1",
    own_team: wrap(ownRows, "self"),
    opponent_team: wrap(oppRows, "enemy"),
  };
}

function teamSession(gm, match, options = {}) {
  return createTeamSession(match, {gamemasterPath: gm, seed: 0, ...options});
}

test("T-16: 3v3 shield preserves Disguise, unshielded charge busts once, and re-entry preserves -1 Def without doubling", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "mimikyu-rl-3v3-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  const gm = makeMimikyuGamemaster(dir);
  const match = handoff([MIMIKYU_ROW, rows[0], rows[1]], [rows[0], rows[2], rows[3]]);

  // 1) Shield preserves Disguise intact without consuming it or lowering Defense.
  const shielded = teamSession(gm, match, {
    shields: [1, 0],
    initial: [[{}], [{energy_points: 100}]],
  });
  const prompt = shielded.step(["wait", "charge_0"]);
  assert.equal(prompt.observation.phase, "shield");
  const afterShield = shielded.step(["shield_yes", "wait"]);
  assert.equal(afterShield.observation.own.shields, 0);
  assert.equal(afterShield.observation.own.team[0].disguise, "intact");
  assert.deepEqual(afterShield.observation.own.team[0].buffs, [0, 0]);
  assert.equal(afterShield.observation.own.team[0].hp, afterShield.observation.own.team[0].max_hp - 1);
  assert.equal(afterShield.info.disguise_model, "provisional-v1");
  assert.equal(shielded.privateReplay().disguise_events.length, 0);

  // 2) Second unshielded charge busts Disguise once (-1 HP, no shield used, -1 Def); third hits normally.
  shielded.step(["wait", "wait"]);
  shielded.step(["wait", "charge_0"]);
  assert.equal(shielded.observe().own.team[0].disguise, "busted");
  assert.deepEqual(shielded.observe().own.team[0].buffs, [0, -1]);
  assert.equal(shielded.observe().own.team[0].hp, shielded.observe().own.team[0].max_hp - 2);
  assert.equal(shielded.privateReplay().disguise_events.length, 1);

  const third = teamSession(gm, match, {
    shields: [0, 0],
    initial: [[{}], [{energy_points: 100}]],
  });
  third.step(["wait", "charge_0"]);
  const hpAfterBust = third.observe().own.team[0].hp;
  assert.equal(third.observe().own.team[0].disguise, "busted");
  third.step(["wait", "wait"]);
  third.step(["wait", "charge_0"]);
  assert.ok(hpAfterBust - third.observe().own.team[0].hp > 1);
  assert.equal(third.privateReplay().disguise_events.length, 1);

  // 3) Switch-out with busted Disguise and extra normal buff [0, -1] clears normal buff and keeps -1 Def once on re-entry.
  const reentry = teamSession(gm, match, {
    shields: [0, 0],
    initial: [[{disguise: "busted", buffs: [0, -1]}], []],
  });
  assert.deepEqual(reentry.observe().own.team[0].buffs, [0, -2]);
  reentry.step(["switch_1", "wait"]);
  for (let i = 0; i < 89; i++) reentry.step(["wait", "wait"]);
  reentry.step(["switch_0", "wait"]);
  assert.equal(reentry.observe().own.team[0].disguise, "busted");
  assert.deepEqual(reentry.observe().own.team[0].buffs, [0, -1]);
});

test("At one HP, a charge absorbed by Disguise still KOs Mimikyu", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "mimikyu-1hp-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  const gm = makeMimikyuGamemaster(dir);
  const match = handoff([MIMIKYU_ROW, rows[0], rows[1]], [rows[0], rows[2], rows[3]]);
  for (const hp of [1, 2]) {
    const session = teamSession(gm, match, {
      shields: [1, 0], initial: [[{hp_points: hp}], [{energy_points: 100}]],
    });
    assert.equal(session.step(["wait", "charge_0"]).observation.phase, "shield");
    const result = session.step(["shield_no", "wait"]);
    const view = result.observation;
    assert.equal(view.own.team[0].hp, hp - 1);
    assert.equal(view.own.team[0].disguise, "busted");
    assert.equal(view.own.shields, 1);
    assert.equal(session.privateReplay().disguise_events.length, 1);
    assert.equal(view.recent_events.filter(e => e.kind === "faint").length, hp === 1 ? 1 : 0);
    assert.equal(view.phase, hp === 1 ? "replace" : "turn");
    assert.equal(result.terminated, false);
    if (hp === 1) {
      assert(!view.legal_actions.includes("fast"));
      const next = session.step(["switch_1", "wait"]).observation;
      assert.equal(next.own.active_slot, 1);
      assert.equal(next.own.team[0].hp, 0);
    }
  }
});

test("T-16: Hidden bench opponent Mimikyu stays secret until revealed, then shows only public Disguise state", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "mimikyu-rl-obs-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  const gm = makeMimikyuGamemaster(dir);
  const match = handoff([rows[0], rows[1], rows[2]], [rows[0], MIMIKYU_ROW, rows[3]]);

  const intactBench = teamSession(gm, match, {
    shields: [1, 1],
    initial: [[{energy_points: 50}], [{}, {disguise: "intact"}]],
  });
  const bustedBench = teamSession(gm, match, {
    shields: [1, 1],
    initial: [[{energy_points: 50}], [{}, {disguise: "busted"}]],
  });
  assert.deepEqual(intactBench.observe(0), bustedBench.observe(0));
  const initView = intactBench.observe(0);
  assert.equal(initView.opponent.active_disguise, undefined);
  assert.equal(initView.opponent.revealed.length, 1);
  assert.equal(initView.opponent.revealed[0].species, rows[0].species);

  // Opponent switches Mimikyu in: public active_disguise and revealed disguise appear without leaking buffs/energy/IVs.
  intactBench.step(["wait", "switch_1"]);
  const switchedView = intactBench.observe(0);
  assert.equal(switchedView.opponent.active_species, "mimikyu");
  assert.equal(switchedView.opponent.active_disguise, "intact");
  const mimRev = switchedView.opponent.revealed.find(r => r.species === "mimikyu");
  assert.equal(mimRev.disguise, "intact");
  assert.equal(mimRev.buffs, undefined);
  assert.equal(mimRev.energy_points, undefined);
  assert.equal(mimRev.atk, undefined);

  // Unshielded charge busts opponent Mimikyu publicly.
  intactBench.step(["charge_0", "wait"]);
  const bustedView = intactBench.step(["wait", "shield_no"]).observation;
  assert.equal(bustedView.opponent.active_disguise, "busted");
  assert.equal(bustedView.opponent.revealed.find(r => r.species === "mimikyu").disguise, "busted");
});

test("T-10: Lead 1v1 Mimikyu Disguise calculation matches between strategyRunner and 3v3 team simulator", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "mimikyu-t10-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  const gm = makeMimikyuGamemaster(dir);
  loadMaster(gm);

  const policyOut = strategyRunner().run({
    self: MIMIKYU_ROW,
    opponent: rows[0],
    shields: [0, 0],
    initial: [{energy_points: 0}, {energy_points: 50}],
    bait: [false, false],
    attack_policies: ["fast_only", "standard"],
    shield_policies: [{kind: "manual", decisions: []}, {kind: "standard"}],
    public_moves: false,
  });

  const match = handoff([MIMIKYU_ROW, rows[1], rows[2]], [rows[0], rows[1], rows[2]]);
  const team = teamSession(gm, match, {
    shields: [0, 0],
    initial: [[{energy_points: 0}], [{energy_points: 50}]],
  });
  // Replay the same single-turn fast + charged exchange in 3v3.
  team.step(["fast", "charge_0"]);
  team.step(["wait", "wait"]);
  const teamMim = team.privateReplay().state.sides[0].team[0];
  const teamOpp = team.privateReplay().state.sides[1].team[0];

  // Compare first charged-move bust turn from a clean single-turn boundary too.
  const policy1 = strategyRunner().run({
    self: MIMIKYU_ROW,
    opponent: rows[0],
    shields: [0, 0],
    initial: [{energy_points: 0}, {energy_points: 50}],
    bait: [false, false],
    attack_policies: ["fast_only", "standard"],
    shield_policies: [{kind: "manual", decisions: []}, {kind: "standard"}],
    public_moves: false,
    boundary_after_turns: 2,
  });
  assert.equal(teamMim.disguise, "busted");
  assert.equal(policy1.terminal[0].disguise, "busted");
  assert.equal(teamMim.hp, policy1.terminal[0].hp);
  assert.equal(teamMim.energy_points, policy1.terminal[0].energy_points);
  assert.deepEqual(teamMim.buffs, policy1.terminal[0].buffs);
  assert.equal(teamOpp.hp, policy1.terminal[1].hp);
  assert.equal(teamOpp.energy_points, policy1.terminal[1].energy_points);
  assert.ok(policyOut.turns >= 2);
});

test("1v1 stateful RL adapter supports Mimikyu and exposes public disguise state", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "mimikyu-stateful-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  const gm = makeMimikyuGamemaster(dir);
  let audit = null;
  const sess = createStatefulSession({
    gamemaster_path: gm,
    self: MIMIKYU_ROW,
    opponent: rows[0],
    shields: [0, 0],
    initial: [{energy_points: 0}, {energy_points: 50}],
  }, {_testTerminalAudit: r => { audit = r; }, horizon: 40});
  assert.equal(sess.observe().own.disguise, "intact");
  let res;
  for (let i = 0; i < 40; i++) {
    const view = sess.observe();
    if (!view) break;
    res = sess.step(view.legal_actions.includes("fast") ? "fast" : "wait");
    if (res.terminated || res.truncated) break;
  }
  assert.ok(audit !== null);
  assert.equal(audit.terminal[0].disguise, "busted");
});
