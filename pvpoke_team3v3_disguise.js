#!/usr/bin/env node
"use strict";
/*
 * Mimikyu Disguise 3v3 Team Session (PR #123 compatible state/observation contract).
 *
 * Wraps the actual PvPoke Battle/Pokemon engine (via battle.step() + simulate mode)
 * with deterministic replay rollback across shield prompts so CMP, pending fast moves,
 * 45s switch clocks, 240s battle timer, switch-out/re-entry Disguise persistence (T-04),
 * and public/private RL observation boundaries (T-16) match native PvPoke exactly.
 */
const vm = require("node:vm");
const {createPokemon, loadMaster} = require("./pvpoke_node_matrix.js");

const TURN_MS = 500;
const SWITCH_MS = 45000;
const CHARGE_MS = 10000;
const BATTLE_MS = 240000;
const MAX_TURNS = 500;
const RECENT_EVENTS = 24;
const VERSION = "team-3v3-disguise-v1";

class UnsupportedMechanic extends Error {}
class BattleClockExpired extends Error {}
class ShieldInterrupt extends Error {
  constructor(defender, attacker, moveId) {
    super("Shield decision needed");
    this.defender = defender;
    this.attacker = attacker;
    this.moveId = moveId;
  }
}

function integer(value, min, max) {
  return Number.isSafeInteger(value) && value >= min && value <= max;
}

function makeSeededRandom(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6D2B79F5) >>> 0;
    let n = Math.imul(state ^ (state >>> 15), state | 1);
    n ^= n + Math.imul(n ^ (n >>> 7), n | 61);
    return ((n ^ (n >>> 14)) >>> 0) / 4294967296;
  };
}

function identifier(value) {
  return typeof value === "string" && /^[A-Za-z0-9_:\-]{1,100}$/.test(value);
}

function validateHandoff(handoff, seed, horizon) {
  if (handoff?.schema !== "rl-private-3v3-handoff-v1" ||
      !identifier(handoff.ruleset_id) ||
      !integer(seed, 0, 0xffffffff) || !integer(horizon, 1, MAX_TURNS)) {
    throw Error("Invalid team battle settings");
  }
  for (const team of [handoff.own_team, handoff.opponent_team]) {
    if (!Array.isArray(team) || team.length !== 3 ||
        team.some(row => !row || !identifier(row.species) ||
          !identifier(row.combatant_id) || !identifier(row.roster_clause_id) ||
          !integer(row.atk, 0, 15) || !integer(row.def, 0, 15) || !integer(row.hp, 0, 15) ||
          !integer(row.level * 2, 2, 100) || typeof row.level !== "number" ||
          !integer(row.cp, 10, 10000) || row.charged1 === row.charged2) ||
        ["combatant_id", "roster_clause_id"].some(key =>
          new Set(team.map(row => row[key])).size !== 3)) {
      throw Error("Invalid prepared team");
    }
  }
}

function createTeam3v3Session(handoff, {
  gamemasterPath, seed = 0, horizon = MAX_TURNS,
  initial = [[], []], shields = [2, 2], cpCap = 1500
} = {}) {
  validateHandoff(handoff, seed, horizon);
  handoff = structuredClone(handoff);
  initial = structuredClone(initial);
  shields = structuredClone(shields);
  if (!Array.isArray(shields) || shields.length !== 2 ||
      shields.some(count => !integer(count, 0, 2))) {
    throw Error("Invalid starting team shields");
  }
  const dataHash = loadMaster(gamemasterPath);
  const {Battle, TimelineAction} = vm.runInThisContext("({Battle, TimelineAction})");

  // Authoritative committed log so rolling back a partially executed turn on
  // ShieldInterrupt always leaves the underlying PvPoke engine 100% consistent.
  const history = []; // entries: {kind: 'turn'|'replace', actions: [a0, a1], shieldChoices: [bool, ...]}
  const decisionLog = [];
  let pendingShield = null; // {actions: [a0, a1], shieldChoices: [], defender, attacker, moveId, eventsSnapshot}

  function instantiateEngine() {
    const battle = new Battle();
    if (typeof battle.setMode === "function") battle.setMode("simulate");
    battle.setCP(cpCap);
    battle.setBuffChanceModifier(0);
    const unsupportedForms = new WeakSet();
    const sides = [handoff.own_team, handoff.opponent_team].map((rows, index) => ({
      team: rows.map((row, slot) => {
        const poke = createPokemon(row, index, battle);
        const isMimikyu = poke.originalFormId === "mimikyu";
        if ((!isMimikyu && poke.formChange) || poke.hasTag("mega") || /^minior(?:$|[_-])/i.test(poke.speciesId)) {
          unsupportedForms.add(poke);
          poke.formChange = null;
        }
        const state = initial[index]?.[slot] ?? {};
        const hp = state.hp_points ?? poke.stats.hp;
        const energy = state.energy_points ?? 0;
        const buffs = state.buffs ?? [0, 0];
        if (!integer(hp, 1, poke.stats.hp) || !integer(energy, 0, 100) ||
            !Array.isArray(buffs) || buffs.length !== 2 ||
            buffs.some(stage => !integer(stage, -4, 4))) {
          throw Error("Invalid initial Pokemon state");
        }
        if (state.disguise !== undefined) {
          if (!isMimikyu) throw Error("Disguise initial state requires Mimikyu");
          poke.setStartDisguise(state.disguise);
        } else if (isMimikyu) {
          poke.setStartDisguise("intact");
        }
        poke.setStartHp(hp);
        poke.setStartEnergy(energy);
        poke.setStartBuffs(buffs.slice());
        poke.setShields(shields[index]);
        poke.priority = 0;
        poke.reset(false);
        return poke;
      }),
      rows, activeSlot: 0, switchTimer: 0, shields: shields[index],
      revealed: new Set([0]), seenMoves: Array.from({length: 3}, () => new Set()),
    }));

    const pokemon = battle.getPokemon();
    const players = sides.map(side => ({
      getTeam: () => side.team,
      getSwitchTimer: () => side.switchTimer,
      getShields: () => side.shields,
      getPriority: () => 0,
      getAI: () => null,
      startSwitchTimer: () => { side.switchTimer = SWITCH_MS; },
      decrementSwitchTimer: ms => { side.switchTimer = Math.max(0, side.switchTimer - ms); },
      useShield: () => { side.shields--; },
      reset: () => {},
    }));
    battle.setPlayers(players);
    sides.forEach((side, index) => battle.setNewPokemon(side.team[0], index, false, false));

    const events = [], disguiseEvents = [], randomness = [];
    const random = makeSeededRandom(seed);
    let elapsed = 0, chargesThisTurn = 0, lastCharged = false;
    let turnActions = ["wait", "wait"];
    let cmpPriorityBoost = [0, 0];
    let shieldQueue = [];
    let shieldCursor = 0;
    let result = null;

    function draw(kind) {
      const roll = random();
      randomness.push({turn: battle.getTurns(), kind, roll});
      return roll;
    }
    function emit(kind, actor, fields = {}) {
      events.push({seq: events.length + 1, turn: battle.getTurns(), kind, actor, ...fields});
    }
    function requireSupported(poke) {
      if (unsupportedForms.has(poke)) throw new UnsupportedMechanic();
    }
    function supportsMove(move) {
      return !move.formChange && !["instant", "ignoresFaint"].some(tag => move.hasTag(tag));
    }

    battle.actionPolicy = (native, actor) => {
      const a = turnActions[actor.index];
      if (!a || a === "wait") {
        return new TimelineAction("wait", actor.index, native.getTurns(), 0, {priority: actor.priority});
      }
      const [kind, value] = a.split("_");
      const priority = actor.priority + (kind === "charge" ? cmpPriorityBoost[actor.index] : 0);
      return new TimelineAction(kind === "charge" ? "charged" : kind, actor.index,
        native.getTurns(), Number(value ?? 0), {priority, charge: 1});
    };

    battle.shieldPolicy = defIndex => {
      if (shieldCursor < shieldQueue.length) {
        return Boolean(shieldQueue[shieldCursor++]);
      }
      throw new ShieldInterrupt(defIndex, 1 - defIndex, null);
    };

    const nativeProcess = battle.processAction.bind(battle);
    battle.processAction = (action, actor, defender) => {
      if (action.type === "fast" && action.valid && !action.processed && !supportsMove(actor.fastMove)) {
        throw new UnsupportedMechanic();
      }
      if (action.type === "charged" && action.valid && !action.processed) {
        const move = actor.chargedMoves[action.value];
        if (actor.hp <= 0 && actor.faintSource === "charged" && !move?.hasTag("ignoresFaint")) {
          action.valid = false;
        } else {
          if (elapsed + CHARGE_MS > BATTLE_MS) throw new BattleClockExpired();
          if (!supportsMove(move)) throw new UnsupportedMechanic();
        }
      }
      const switched = action.type === "switch" && action.valid && !action.processed;
      const forced = switched && actor.hp === 0;
      if (switched) requireSupported(sides[actor.index].team[action.value]);

      const defDisguiseBefore = defender?.getDisguiseState?.();
      nativeProcess(action, actor, defender);

      if (switched) {
        const index = actor.index;
        const side = sides[index];
        const incoming = pokemon[index];
        side.activeSlot = action.value;
        side.revealed.add(action.value);
        incoming.shields = side.shields;
        actor.cooldown = 0;
        if (forced) actor.statBuffs = [0, 0];
        const queue = battle.getQueuedActions();
        for (let i = queue.length - 1; i >= 0; i--) {
          if (queue[i].actor === index) queue.splice(i, 1);
        }
        emit("switch", index, {
          species: incoming.speciesId,
          form: incoming.activeFormId,
          ...(incoming.getDisguiseState() !== undefined ? {disguise: incoming.getDisguiseState()} : {}),
          previous_species: actor.speciesId,
          forced,
        });
        pokemon.forEach(poke => poke.resetMoves());
      } else if (action.type === "charged" && defDisguiseBefore === "intact" && defender.getDisguiseState() === "busted") {
        const move = actor.chargedMoves[action.value];
        disguiseEvents.push({
          turn: battle.getTurns(),
          actor: actor.index,
          target: defender.index,
          move_id: move.moveId,
          before_form: "mimikyu",
          after_form: defender.activeFormId,
        });
        emit("disguise_busted", defender.index, {by_move: move.moveId, form: defender.activeFormId});
      }
    };

    battle.onMoveResolved = (attacker, defender, move, damage, shielded) => {
      const side = sides[attacker.index];
      side.seenMoves[side.activeSlot].add(move.moveId);
      if (move.category === "charged") {
        const extra = chargesThisTurn++ === 0 ? CHARGE_MS - TURN_MS : CHARGE_MS;
        elapsed += CHARGE_MS;
        players.forEach(player => player.decrementSwitchTimer(extra));
        emit("charged", attacker.index, {
          species: attacker.speciesId, move_id: move.moveId, damage, shielded: Boolean(shielded),
        });
      } else {
        emit("fast", attacker.index, {
          species: attacker.speciesId, move_id: move.moveId, damage,
        });
      }
    };

    battle.start();
    try {
      pokemon.forEach(requireSupported);
    } catch (error) {
      if (!(error instanceof UnsupportedMechanic)) throw error;
      result = {outcome: "unsupported", reward: null, terminated: false, truncated: true};
    }

    function applyEntry(entry) {
      if (result) return;
      if (entry.kind === "replace") {
        entry.actions.forEach((action, index) => {
          if (action === "wait") return;
          const native = new TimelineAction("switch", index, battle.getTurns(),
            Number(action.split("_")[1]), {priority: 0});
          native.valid = true;
          battle.processAction(native, pokemon[index], pokemon[1 - index]);
        });
        pokemon.forEach(poke => { poke.cooldown = 0; });
        return;
      }
      turnActions = entry.actions.slice();
      cmpPriorityBoost = [0, 0];
      if (turnActions[0]?.startsWith("charge_") && turnActions[1]?.startsWith("charge_") &&
          pokemon[0].stats.atk === pokemon[1].stats.atk) {
        const cmpWinner = draw("cmp_tie") < 0.5 ? 1 : 0;
        cmpPriorityBoost[cmpWinner] = 1;
      }
      shieldQueue = entry.shieldChoices.slice();
      shieldCursor = 0;
      chargesThisTurn = 0;
      const nativeRandom = Math.random;
      Math.random = () => draw("move_buff");
      try {
        battle.step();
      } catch (error) {
        if (error instanceof BattleClockExpired) {
          elapsed = BATTLE_MS;
          result = {outcome: "timeout", reward: null, terminated: false, truncated: true};
          return;
        }
        if (error instanceof UnsupportedMechanic) {
          result = {outcome: "unsupported", reward: null, terminated: false, truncated: true};
          return;
        }
        throw error;
      } finally {
        Math.random = nativeRandom;
      }
      if (chargesThisTurn === 0) elapsed += TURN_MS;
      lastCharged = chargesThisTurn > 0;
      const remaining = sides.map(side => side.team.some(poke => poke.hp > 0));
      pokemon.forEach(poke => {
        if (poke.hp === 0) emit("faint", poke.index, {species: poke.speciesId});
      });
      if (!remaining[0] || !remaining[1]) {
        if (!remaining[0] && !remaining[1]) {
          result = {outcome: "simultaneous_ko", reward: 0, terminated: true, truncated: false};
        } else if (remaining[0]) {
          result = {outcome: "self_ko_win", reward: 1, terminated: true, truncated: false};
        } else {
          result = {outcome: "opponent_ko_win", reward: -1, terminated: true, truncated: false};
        }
      } else if (elapsed >= BATTLE_MS || battle.getTurns() - 1 >= horizon) {
        result = {outcome: "timeout", reward: null, terminated: false, truncated: true};
      } else if (pokemon.some(poke => poke.hp === 0)) {
        battle.getQueuedActions().length = 0;
        pokemon.forEach(poke => { poke.cooldown = 0; });
      }
    }

    return {battle, pokemon, sides, events, disguiseEvents, randomness, applyEntry,
      getElapsed: () => elapsed, getResult: () => result, getLastCharged: () => lastCharged};
  }

  let runtime = instantiateEngine();
  const initialState = snapshotFrom(runtime);

  function member(poke) {
    const disguise = poke.getDisguiseState();
    return {
      species: poke.speciesId,
      form: poke.activeFormId,
      hp: poke.hp,
      max_hp: poke.stats.hp,
      energy_points: poke.energy,
      buffs: poke.statBuffs.slice(),
      cooldown_ms: poke.cooldown,
      ...(disguise !== undefined ? {disguise} : {}),
    };
  }
  function sideStateFrom(rt, index) {
    const side = rt.sides[index];
    return {
      team: side.team.map(member),
      active_slot: side.activeSlot,
      shields: side.shields,
      switch_timer_ms: side.switchTimer,
    };
  }
  function snapshotFrom(rt) {
    return {turn: rt.battle.getTurns(), sides: [sideStateFrom(rt, 0), sideStateFrom(rt, 1)]};
  }
  function phase() {
    if (runtime.getResult()) return "done";
    if (pendingShield) return "shield";
    return runtime.pokemon.some(poke => poke.hp === 0) ? "replace" : "turn";
  }
  function legalActions(index) {
    const own = runtime.pokemon[index];
    const side = runtime.sides[index];
    const currentPhase = phase();
    if (currentPhase === "done") return [];
    if (currentPhase === "shield") {
      return pendingShield.defender === index ? ["shield_yes", "shield_no"] : ["wait"];
    }
    const switches = side.team.flatMap((poke, slot) =>
      slot !== side.activeSlot && poke.hp > 0 ? ["switch_" + slot] : []);
    if (currentPhase === "replace") return own.hp === 0 ? switches : ["wait"];
    if (own.cooldown > TURN_MS) return ["wait"];
    const available = ["wait"];
    if (side.switchTimer <= TURN_MS) available.push(...switches);
    if (!runtime.getLastCharged()) {
      available.push("fast");
      own.chargedMoves.forEach((move, slot) => {
        if (own.energy >= move.energy) available.push("charge_" + slot);
      });
    }
    return available;
  }
  function observe(index = 0) {
    if (runtime.getResult()) return null;
    if (index !== 0 && index !== 1) throw Error("Invalid side");
    const own = sideStateFrom(runtime, index);
    own.team.forEach((entry, slot) => {
      const poke = runtime.sides[index].team[slot];
      const row = runtime.sides[index].rows[slot];
      entry.combatant_id = row.combatant_id;
      entry.fast_move = poke.fastMove.moveId;
      entry.charged_moves = poke.chargedMoves.map(
        move => ({move_id: move.moveId, energy_cost: move.energy}));
    });
    const enemy = runtime.sides[1 - index];
    const observed = Array.from(enemy.revealed).map(slot => {
      const poke = enemy.team[slot];
      const d = poke.getDisguiseState();
      return {
        species: poke.speciesId,
        form: poke.activeFormId,
        fainted: poke.hp === 0,
        hp_bucket_5pct: Math.round(poke.hp / poke.stats.hp * 20),
        seen_moves: Array.from(enemy.seenMoves[slot]),
        ...(d !== undefined ? {disguise: d} : {}),
      };
    });
    const activeEnemyDisguise = runtime.pokemon[1 - index].getDisguiseState();
    const visibleEvents = pendingShield ? pendingShield.eventsSnapshot : runtime.events;
    return {
      schema: VERSION,
      phase: phase(),
      ruleset_id: handoff.ruleset_id,
      turn: runtime.battle.getTurns(),
      elapsed_ms: runtime.getElapsed(),
      own,
      opponent: {
        active_species: runtime.pokemon[1 - index].speciesId,
        active_form: runtime.pokemon[1 - index].activeFormId,
        ...(activeEnemyDisguise !== undefined ? {active_disguise: activeEnemyDisguise} : {}),
        shields: enemy.shields,
        revealed: observed,
      },
      // Report only an attack already queued by the simulator, not the CPU's next choice.
      fast_timing: phase() === "turn" ? runtime.battle.getQueuedActions().flatMap(action => {
        if (action.type !== "fast") return [];
        const poke = runtime.pokemon[action.actor], total = poke.fastMove.cooldown / TURN_MS;
        if (!Number.isInteger(total) || total < 1 || total > 5) return [];
        return [{actor: action.actor === index ? "self" : "opponent",
          turns: total, left: Math.min(total, Math.max(1, total - (runtime.battle.getTurns() - action.turn))),
          started_turn: action.turn}];
      }) : [],
      legal_actions: legalActions(index),
      recent_events: visibleEvents.slice(-RECENT_EVENTS).map(event =>
        ({...event, actor: event.actor === index ? "self" : "opponent"})),
    };
  }
  function response() {
    const res = runtime.getResult();
    return {
      observation: observe(),
      reward: res?.reward ?? null,
      terminated: Boolean(res?.terminated),
      truncated: Boolean(res?.truncated),
      info: {
        schema: VERSION,
        disguise_model: "provisional-v1",
        outcome: res?.outcome ?? null,
        turns: runtime.battle.getTurns() - 1,
        elapsed_ms: runtime.getElapsed(),
        training_eligible: Boolean(res?.terminated),
        live_reproducibility: "not_verified",
      },
    };
  }
  function rebuildAndApply(candidateEntry) {
    const fresh = instantiateEngine();
    for (const h of history) fresh.applyEntry(h);
    const eventsBefore = fresh.events.map(e => ({...e}));
    try {
      fresh.applyEntry(candidateEntry);
    } catch (error) {
      if (error instanceof ShieldInterrupt) {
        // Restore pre-shield runtime so active state and public observation stay clean.
        const clean = instantiateEngine();
        for (const h of history) clean.applyEntry(h);
        runtime = clean;
        pendingShield = {
          actions: candidateEntry.actions.slice(),
          shieldChoices: candidateEntry.shieldChoices.slice(),
          defender: error.defender,
          attacker: error.attacker,
          eventsSnapshot: eventsBefore.concat({
            seq: eventsBefore.length + 1,
            turn: runtime.battle.getTurns(),
            kind: "charge_announced",
            actor: error.attacker,
            species: runtime.pokemon[error.attacker].speciesId,
          }),
        };
        return response();
      }
      throw error;
    }
    pendingShield = null;
    history.push(candidateEntry);
    runtime = fresh;
    return response();
  }
  function step(actions) {
    const currentPhase = phase();
    if (runtime.getResult() || !Array.isArray(actions) || actions.length !== 2 ||
        ![0, 1].every(index => legalActions(index).includes(actions[index]))) {
      throw Error("Illegal action for current team decision");
    }
    decisionLog.push({turn: runtime.battle.getTurns(), phase: currentPhase, actions: actions.slice()});
    if (currentPhase === "replace") {
      return rebuildAndApply({kind: "replace", actions: actions.slice(), shieldChoices: []});
    }
    if (currentPhase === "shield") {
      const choice = actions[pendingShield.defender] === "shield_yes";
      return rebuildAndApply({
        kind: "turn",
        actions: pendingShield.actions.slice(),
        shieldChoices: [...pendingShield.shieldChoices, choice],
      });
    }
    return rebuildAndApply({kind: "turn", actions: actions.slice(), shieldChoices: []});
  }
  function privateReplay() {
    return structuredClone({
      schema: VERSION,
      disguise_model: "provisional-v1",
      ruleset_id: handoff.ruleset_id,
      game_data_sha256: dataHash,
      seed,
      horizon,
      initial_conditions: initial,
      starting_shields: shields,
      initial: initialState,
      decisions: decisionLog,
      randomness: runtime.randomness,
      events: runtime.events,
      disguise_events: runtime.disguiseEvents,
      state: snapshotFrom(runtime),
      result: runtime.getResult(),
    });
  }
  return Object.freeze({observe, step, response, privateReplay, legalActions});
}

if (require.main === module) {
  const fs = require("node:fs");
  const req = JSON.parse(fs.readFileSync(0, "utf8"));
  const session = createTeam3v3Session(req.handoff, req.options || {});
  const trace = [];
  for (const actions of req.script || []) {
    const res = session.step(actions);
    trace.push(res);
    if (res.terminated || res.truncated) break;
  }
  process.stdout.write(JSON.stringify({
    final: trace[trace.length - 1] || session.response(),
    replay: session.privateReplay(),
    steps: trace.length,
  }) + "\n");
}

module.exports = {createTeam3v3Session};
