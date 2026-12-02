"use strict";

const assert = require("node:assert/strict");
const {spawnSync} = require("node:child_process");
const fs = require("node:fs");
const {createHash} = require("node:crypto");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const gamemaster = process.env.MIMIKYU_PHASE1_GAMEMASTER;
assert.ok(gamemaster, "Set MIMIKYU_PHASE1_GAMEMASTER to the approved gamemaster.json");
const approvedSnapshots = [
  // origin/main and PR #123/#126 respectively.
  "d8e690f82c24d4037e3bb15ff664b63ff7a11005e8255e40c903e1b01712009b",
  "8fe95164126c6c108a0b02a68998ed68a46f597226466870e767be472f1c76e4"
];
const gamemasterHash = createHash("sha256").update(fs.readFileSync(gamemaster)).digest("hex");
assert.ok(approvedSnapshots.includes(gamemasterHash), "Expected a pinned Phase 1 GameMaster snapshot");

process.env.PVP_PVPOKE_SOURCE ||= path.resolve(__dirname, "../vendor/pvpoke");
const {loadMaster, strategyRunner} = require("../pvpoke_node_matrix.js");
const {runSandbox} = require("../pvpoke_sandbox_runner.js");
loadMaster(gamemaster);
const {Battle, Pokemon, DamageCalculator, TimelineAction} =
  vm.runInThisContext("({Battle, Pokemon, DamageCalculator, TimelineAction})");
const gm = GameMaster.getInstance();

function matchup({opponent = "quagsire", shields = 0} = {}) {
  const battle = new Battle();
  battle.setCP(1500);
  battle.setSandboxMode(true);
  const [target, attacker] = ["mimikyu", opponent].map((species, index) => {
    const poke = new Pokemon(species, index, battle);
    poke.setLevel(20, false);
    poke.initialize(false);
    battle.setNewPokemon(poke, index, false);
    poke.selectMove("fast", gm.getPokemonById(species).fastMoves[0]);
    poke.setShields(index === 0 ? shields : 0);
    poke.setStartEnergy(100);
    return poke;
  });
  battle.start();
  return {battle, target, attacker};
}

function hit(battle, attacker, defender, moveId, shield = false) {
  const move = gm.getMoveById(moveId);
  move.stab = attacker.types.includes(move.type) ? 1.2000000476837158 : 1;
  const before = defender.hp;
  battle.useMove(attacker, defender, move, shield);
  return before - defender.hp;
}

function activations(battle) {
  return battle.getTimeline().filter(event => event.type === "shieldSpecial");
}

function preparedRows() {
  const {target, attacker} = matchup();
  const row = (poke, fast, charged1, charged2) => ({
    species: poke.speciesId, fast, charged1, charged2, level: poke.level, cp: poke.cp,
    atk: poke.ivs.atk, def: poke.ivs.def, hp: poke.ivs.hp
  });
  return [
    row(target, "SHADOW_CLAW", "SHADOW_SNEAK", "PLAY_ROUGH"),
    row(attacker, "MUD_SHOT", "AQUA_TAIL", "EARTHQUAKE")
  ];
}

test("M-01/M-02/M-06: fast damage leaves Disguise intact and two ordinary charges trigger it once", () => {
  const {battle, target, attacker} = matchup();
  assert.ok(hit(battle, attacker, target, "WATER_GUN") > 1);
  assert.equal(target.activeFormId, "mimikyu");
  assert.equal(activations(battle).length, 0);

  assert.equal(hit(battle, attacker, target, "AQUA_TAIL"), 1);
  assert.equal(target.activeFormId, "mimikyu_busted");
  assert.ok(hit(battle, attacker, target, "AQUA_TAIL") > 1);
  assert.equal(activations(battle).length, 1);
});

test("M-03/T-06: two real shields preserve Disguise and a third request spends no shield", () => {
  const {battle, target, attacker} = matchup({shields: 2});
  for (const remaining of [1, 0]) {
    attacker.energy = 100;
    assert.equal(hit(battle, attacker, target, "AQUA_TAIL", true), 1);
    assert.equal(target.activeFormId, "mimikyu");
    assert.equal(target.shields, remaining);
  }
  assert.equal(activations(battle).length, 0);

  attacker.energy = 100;
  assert.equal(hit(battle, attacker, target, "AQUA_TAIL", true), 1);
  assert.equal(target.activeFormId, "mimikyu_busted");
  assert.equal(target.shields, 0);
  assert.equal(activations(battle).length, 1);
});

test("M-04/M-05: pinned engine removes one HP on activation and can faint a one-HP Mimikyu", () => {
  const {battle, target, attacker} = matchup();
  target.hp = 1;
  assert.equal(hit(battle, attacker, target, "AQUA_TAIL"), 1);
  assert.equal(target.hp, 0);
  assert.equal(target.faintSource, "charged");
  assert.equal(activations(battle).length, 1);
});

test("M-07/M-08/M-09: number, order and cap of defense stages in the pinned engine", () => {
  const {battle, target, attacker} = matchup();
  const before = target.getEffectiveStat(1, false);
  let stagesAtDamage;
  battle.onMoveResolved = (_attacker, defender) => { stagesAtDamage = defender.statBuffs[1]; };

  assert.equal(hit(battle, attacker, target, "ACID_SPRAY"), 1);
  assert.equal(stagesAtDamage, 0);
  assert.deepEqual(target.nativeStatBuffs, [0, -1]);
  assert.deepEqual(target.statBuffs, [0, -3]);
  assert.equal(target.getEffectiveStat(1, false), before * (4 / 7));
  hit(battle, attacker, target, "ACID_SPRAY");
  assert.equal(target.statBuffs[1], -4);
});

test("M-14: a fresh battle restores intact Disguise and clears the old defense penalty", () => {
  const {battle, target, attacker} = matchup({shields: 1});
  hit(battle, attacker, target, "ACID_SPRAY");
  assert.equal(target.getDisguiseState(), "busted");
  assert.deepEqual(target.statBuffs, [0, -3]);
  battle.start();
  assert.equal(target.activeFormId, "mimikyu");
  assert.deepEqual(target.statBuffs, [0, 0]);
  assert.equal(activations(battle).length, 0);
  assert.equal(hit(battle, attacker, target, "AQUA_TAIL"), 1);
  assert.equal(activations(battle).length, 1);
});

test("M-11/M-12: native charged priority and pending fast-hit order", () => {
  const {battle, target, attacker} = matchup();
  target.selectMove("charged", "SHADOW_SNEAK", 0);
  attacker.selectMove("charged", "AQUA_TAIL", 0);
  const first = new TimelineAction("charged", 0, 1, 0, {shielded: false, priority: 0});
  const second = new TimelineAction("charged", 1, 1, 0, {shielded: false, priority: 0});
  battle.setActions([first, second]);
  const events = [];
  battle.onMoveResolved = (source, _defender, move) => events.push([source.index, move.category]);
  battle.start();
  assert.ok(target.stats.atk > attacker.stats.atk);
  battle.step();
  assert.deepEqual(events, [[0, "charged"], [1, "charged"]]);
  assert.equal(activations(battle).length, 1);

  events.length = 0;
  const fast = new TimelineAction("fast", 0, 1, 0, {priority: 0});
  battle.setActions([fast, second]);
  battle.start();
  battle.step();
  battle.step();
  assert.deepEqual(events, [[1, "charged"], [0, "fast"]]);
  assert.equal(activations(battle).length, 1);
});

test("M-13: mirror match consumes each Pokémon's Disguise independently", () => {
  const {battle, target, attacker} = matchup({opponent: "mimikyu"});
  assert.equal(hit(battle, target, attacker, "SHADOW_SNEAK"), 1);
  assert.equal(target.activeFormId, "mimikyu");
  assert.equal(attacker.activeFormId, "mimikyu_busted");
  assert.equal(hit(battle, attacker, target, "SHADOW_SNEAK"), 1);
  assert.equal(target.activeFormId, "mimikyu_busted");
  assert.deepEqual(activations(battle).map(event => event.actor), [1, 0]);
});

test("M-15: the pinned engine excludes the instant Gulp Missile pseudo-move", () => {
  const {battle, target, attacker} = matchup({shields: 1});
  assert.ok(hit(battle, attacker, target, "GULP_MISSILE_ARROKUDA", true) > 1);
  assert.equal(target.shields, 1);
  assert.equal(target.activeFormId, "mimikyu");
  assert.equal(activations(battle).length, 0);
});

for (const {move, opponent, defenseOnHit} of [
  {move: "AQUA_TAIL", opponent: "quagsire", defenseOnHit: -1},
  {move: "PSYCHIC_FANGS", opponent: "morpeko_full_belly", defenseOnHit: -2}
]) {
  test(`M-08/M-10: ${move} leaves defense at ${defenseOnHit} on hit and -1 after re-entry`, () => {
    const {battle, target, attacker} = matchup({opponent});
    const bench = new Pokemon("azumarill", 0, battle);
    bench.setLevel(20, false);
    bench.initialize(false);
    battle.setPlayers([{
      getTeam: () => [target, bench], reset() {}, startSwitchTimer() {}
    }, {reset() {}}]);
    hit(battle, attacker, target, move);
    assert.equal(target.getDisguiseState(), "busted");
    assert.deepEqual(target.statBuffs, [0, defenseOnHit]);

    target.energy = 55;
    const hp = target.hp;
    const switchAction = (pokemon, slot) => {
      const action = new TimelineAction("switch", 0, battle.getTurns(), slot, {priority: 0});
      action.valid = true;
      battle.processAction(action, pokemon, attacker);
    };
    switchAction(target, 1);
    assert.deepEqual(target.statBuffs, [0, -1]);
    switchAction(bench, 0);
    // Bypass the decision and clock layers to isolate the engine's switch-in state.
    assert.deepEqual([target.hp, target.energy], [hp, 55]);
    assert.equal(target.getDisguiseState(), "busted");
    assert.deepEqual(target.statBuffs, [0, -1]);
    assert.ok(hit(battle, attacker, target, move) > 1);
    assert.equal(activations(battle).length, 1);
  });
}

test("T-03: a Busted starting form carries precisely one native defense stage", () => {
  const {battle, target, attacker} = matchup();
  const move = gm.getMoveById("AQUA_TAIL");
  move.stab = 1.2000000476837158;
  hit(battle, attacker, target, "AQUA_TAIL");
  const spentDamage = DamageCalculator.damage(attacker, target, move);
  assert.equal(spentDamage, 41);
  target.setStartDisguise("busted");
  for (let run = 0; run < 2; run++) {
    battle.start();
    assert.equal(target.getDisguiseState(), "busted");
    assert.equal(target.nativeStatBuffs[1], -1);
    assert.deepEqual(
      [target.statBuffs[1], DamageCalculator.damage(attacker, target, move)],
      [-1, spentDamage]
    );
  }
});

test("T-10 check: the standard Matrix accepts Mimikyu on either side", () => {
  const [mimikyu, quagsire] = preparedRows();
  const requests = [[mimikyu, quagsire], [quagsire, mimikyu]].map(([self, opponent]) => ({
    gamemaster_path: gamemaster, candidates: [self], opponents: [opponent], shields: [0, 0]
  }));
  const result = spawnSync(process.execPath, [path.resolve(__dirname, "../pvpoke_node_matrix.js")], {
    input: requests.map(request => JSON.stringify(request)).join("\n"), encoding: "utf8", timeout: 10_000
  });
  assert.equal(result.status, 0, result.error?.message || result.stderr);
  const responses = result.stdout.trim().split("\n").map(line => JSON.parse(line));
  assert.equal(responses.length, requests.length);
  for (const response of responses) {
    assert.equal(response.ok, true, response.error);
    const [candidate] = response.result.candidates;
    assert.equal(candidate.ratings.length, 1);
    assert.ok(Number.isInteger(candidate.ratings[0]));
  }
});

for (const disguise of ["intact", "busted"]) {
  for (const shieldCount of [0, 1]) {
    test(`T-10: standard/Sandbox replay parity, ${disguise} with ${shieldCount} shield(s)`, () => {
      const [self, opponent] = preparedRows();
      opponent.charged2 = "ACID_SPRAY";
      const setup = {
        gamemaster_path: gamemaster, self, opponent, shields: [shieldCount, 0],
        initial: [{hp_points: 70, energy_points: 17, buffs: [0, -1], disguise},
          {hp_points: 105, energy_points: 100}]
      };
      const standard = strategyRunner().run(setup);
      const charges = standard.events.filter(event => event.kind === "charged");
      assert.ok(charges.length >= 2, "The replay must exercise multiple charged moves");
      // Omitted Sandbox actions follow its native fast fallback. Each charge
      // and shield choice is specified from the actual standard battle.
      const actions = charges.map(({index, turn, actor, kind, move_id}) =>
        ({id: String(index), turn, actor, kind, move_id}));
      const shield_decisions = charges.map(({index, actor, shielded}) =>
        ({action_id: String(index), defender: 1 - actor, use_shield: shielded}));
      const replay = runSandbox({...setup, actions, shield_decisions});
      const snapshots = states => states.map(({species, form, cooldown_ms, move_buff_meters, ...state}) => state);
      assert.deepEqual(replay.initial, snapshots(standard.initial));
      assert.deepEqual(replay.terminal, snapshots(standard.terminal));
      assert.deepEqual(replay.events.map(({action_id, ...event}) => event), standard.events);
      assert.deepEqual([replay.rating, replay.turns, replay.damage, replay.shields_used],
        [standard.rating, standard.turns, standard.damage, standard.shields_used]);
      assert.equal(replay.outcome, {self_ko_win: "self_win", opponent_ko_win: "opponent_win"}[standard.outcome]);
      assert.deepEqual(replay.initial[0].buffs, [0, disguise === "busted" ? -2 : -1]);
      const trigger = replay.trace.filter(step => step.before[0].disguise === "intact" &&
        step.after[0].disguise === "busted");
      assert.equal(trigger.length, disguise === "intact" ? 1 : 0);
    });
  }
}
