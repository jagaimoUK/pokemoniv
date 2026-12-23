"use strict";
// Headless 3v3 coordinator. The pinned Battle still queues, orders and
// resolves moves. This session supplies team resources and policy decisions.
const vm = require("node:vm");
const {createPokemon, loadMaster} = require("./pvpoke_node_matrix.js");

const TURN_MS = 500;
const SWITCH_MS = 45000;
const CHARGE_MS = 10000;
const BATTLE_MS = 240000;
const MAX_TURNS = 500;
const RECENT_EVENTS = 24;
const VERSION = "rl-native-3v3-v1";
// Only Web practice exposes this capability for the user's own charged moves.
const SWIPE_TYPES = new Set(["normal", "fire", "water", "grass", "electric", "ice",
  "fighting", "poison", "ground", "flying", "psychic", "bug", "rock", "ghost",
  "dragon", "dark", "steel", "fairy"]);
function swipeProfile(move) {
  return move?.energy > 0 && !move.formChange && SWIPE_TYPES.has(move.type) &&
    !move.hasTag("instant") && !move.hasTag("ignoresFaint") ? move.type : undefined;
}

class UnsupportedMechanic extends Error {}
const GULP_MOVES = Object.freeze({
  cramorant_gulping: "GULP_MISSILE_ARROKUDA",
  cramorant_gorging: "GULP_MISSILE_PIKACHU",
});
function gulpForm(poke) {
  return Object.hasOwn(GULP_MOVES, poke.activeFormId) ? poke.activeFormId : undefined;
}
function isGulpMissile(actor, move) {
  return actor.speciesId === "cramorant" &&
    Object.values(GULP_MOVES).includes(move?.moveId) &&
    move.energy === 0 && move.hasTag("instant") && move.hasTag("ignoresFaint");
}

class BattleClockExpired extends Error {}

function integer(value, min, max) {
  return Number.isSafeInteger(value) && value >= min && value <= max;
}

function makeSeededRandom(seed) {
  let state = seed;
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
          !integer(row.cp, 10, 1500) || row.charged1 === row.charged2) ||
        ["species", "combatant_id", "roster_clause_id"].some(key =>
          new Set(team.map(row => row[key])).size !== 3)) {
      throw Error("Invalid prepared team");
    }
  }
}

function createTeamSession(handoff, {gamemasterPath, seed, horizon = MAX_TURNS,
  initial = [[], []], shields = [2, 2], entryStudy = null, practiceCramorant = false,
  practiceSwipe = false, partyComparison = false} = {}) {
  validateHandoff(handoff, seed, horizon);
  handoff = structuredClone(handoff);
  initial = structuredClone(initial);
  shields = structuredClone(shields);
  if (entryStudy !== null) {
    if (!integer(entryStudy.slot, 1, 2) || !integer(entryStudy.energyBonus, 0, 16)) {
      throw Error("Invalid entry study settings");
    }
    entryStudy = {slot: entryStudy.slot, energyBonus: entryStudy.energyBonus};
  }
  let studiedEntry = null;
  if (!Array.isArray(shields) || shields.length !== 2 ||
      shields.some(count => !integer(count, 0, 2))) {
    throw Error("Invalid starting team shields");
  }
  const dataHash = loadMaster(gamemasterPath);
  const comparisonMaster = partyComparison ? globalThis.GameMaster.getInstance() : null;
  const {Battle, TimelineAction} = vm.runInThisContext("({Battle, TimelineAction})");
  const battle = new Battle();
  battle.setCP(1500);
  battle.setBuffChanceModifier(0);
  const unsupportedForms = new WeakSet();
  const sides = [handoff.own_team, handoff.opponent_team].map((rows, index) => ({
    team: rows.map((row, slot) => {
      const poke = createPokemon(row, index, battle, {prepareSpecialForms: false, strictPreparation: true});
      const isMimikyu = poke.originalFormId === "mimikyu";
      const isCramorant = practiceCramorant && row.species === "cramorant" &&
        poke.formChange?.alternativeFormId === "variable" &&
        poke.formChange?.trigger === "charged_move" &&
        poke.formChange?.resetOnSwitch === true &&
        ["DIVE", "SURF"].every(move => poke.formChange?.moveIDs?.includes(move)) &&
        Object.values(GULP_MOVES).every(id =>
          isGulpMissile(poke, poke.extraChargedMovePool.find(move => move.moveId === id)));
      if ((!isMimikyu && !isCramorant && poke.formChange) || poke.hasTag("mega") || /^minior(?:$|[_-])/i.test(poke.speciesId)) {
        unsupportedForms.add(poke);
        // Avoid running a form reset before it becomes an active matchup.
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
  const hasMimikyu = sides.some(side => side.team.some(poke => poke.originalFormId === "mimikyu"));
  // https://pokemongo.com/ja/news/pvp-updates2026
  // Battle.step needs a separate queue pass after a charge. The end-of-animation
  // switch window costs zero turns. Keep Battle's internal turn index for its
  // queue, and the existing training/replay clock unless explicitly opted in.
  let elapsed = 0, chargesThisTurn = 0, lastCharged = false, freeWindows = 0;
  const freeWindow = () => partyComparison && lastCharged;
  const currentTurn = () => battle.getTurns() - freeWindows;
  const players = sides.map(side => ({
    getTeam: () => side.team,
    getSwitchTimer: () => side.switchTimer,
    startSwitchTimer: () => { side.switchTimer = SWITCH_MS; },
    decrementSwitchTimer: ms => {
      if (!freeWindow()) side.switchTimer = Math.max(0, side.switchTimer - ms);
    },
    useShield: () => { side.shields--; },
    reset: () => {}, // Each team is already initialized once for this session.
  }));
  battle.setPlayers(players);
  sides.forEach((side, index) => battle.setNewPokemon(side.team[0], index, false, false));

  const random = makeSeededRandom(seed);
  const chargeHp = new Map();
  const events = [], decisions = [], randomness = [], disguiseEvents = [];
  const uiHitEffects = [];
  let shieldPrompt = null, selected = null, result = null, userCharge = 1;
  function draw(kind) {
    const roll = random();
    randomness.push({turn: currentTurn(), kind, roll});
    return roll;
  }
  function emit(kind, actor, fields = {}) {
    events.push({seq: events.length + 1, turn: currentTurn(), kind, actor, ...fields});
  }
  function requireSupported(poke) {
    if (unsupportedForms.has(poke)) throw new UnsupportedMechanic();
  }
  function supportsMove(move) {
    return !move.formChange && !["instant", "ignoresFaint"].some(tag => move.hasTag(tag)) &&
      (!move.buffs || (Number.isFinite(move.buffApplyChance) &&
        move.buffApplyChance >= 0 && move.buffApplyChance <= 1));
  }

  // Keep PvPoke's fast queue and damage calculation. A pending fast move is
  // owned by the Pokemon that started it, even when both trainers swap.
  const pendingFast = new WeakMap();
  battle.teamStepRules = {
    orderActions(actions) {
      if (freeWindow()) {
        // Battle.js normally puts these swaps *after* pending fast damage.
        // Apply the public swap-before-damage rule only in construction.
        for (const action of actions) {
          if (action.type !== "fast") continue;
          const owner = pokemon[action.actor];
          pendingFast.set(action, {owner, stages: owner.statBuffs.slice()});
        }
        actions.sort((a,b) => Number(b.type === "switch") - Number(a.type === "switch"));
      }
      const first = actions.findIndex(action => action.type === "charged");
      const second = actions.findIndex((action, i) => i > first && action.type === "charged");
      if (first >= 0 && second >= 0 && pokemon[0].stats.atk === pokemon[1].stats.atk &&
          draw("cmp_tie") < 0.5) {
        [actions[first], actions[second]] = [actions[second], actions[first]];
      }
    },
    beforeAction(action, actor, defender) {
      if (!action.valid || action.processed) return true;
      if (action.type === "switch" && actor.hp === 0) {
        // A pending fast hit can KO a voluntary switch in the post-charge
        // window. Require a separate forced-replacement decision after the KO.
        action.valid = false;
      }
      if (action.type === "fast" && !supportsMove((pendingFast.get(action)?.owner ?? actor).fastMove)) {
        throw new UnsupportedMechanic();
      }
      if (action.type !== "charged") return true;
      // Battle.js inserts this response after a real unshielded charged hit.
      // It never opens a second shield prompt or consumes the charged clock.
      if (typeof action.value === "string") {
        const passive = actor.extraChargedMovePool.find(m => m.moveId === action.value);
        if (practiceCramorant && GULP_MOVES[gulpForm(actor)] === action.value &&
            isGulpMissile(actor, passive)) return true;
        throw new UnsupportedMechanic();
      }
      if (elapsed + CHARGE_MS > BATTLE_MS) throw new BattleClockExpired();
      const move = actor.chargedMoves[action.value];
      // Pokemon.resetMoves marks Focus Blast as a self-debuff solely for
      // ranking it against Zap Cannon. It is not a battle effect or RNG draw.
      if (comparisonMaster && move?.moveId === "FOCUS_BLAST" &&
          move.selfDebuffing && move.buffTarget === "self" && move.buffApplyChance === undefined &&
          move.buffs?.length === 2 && move.buffs.every(stage => stage === 0) &&
          comparisonMaster.getMoveDataById(move.moveId).buffs === undefined) {
        delete move.buffs;
        delete move.buffTarget;
        delete move.selfDebuffing;
      }
      if (!move || !supportsMove(move)) throw new UnsupportedMechanic();
      if (shieldPrompt?.action === action) return shieldPrompt.useShield !== undefined;
      emit("charge_announced", actor.index, {species: actor.speciesId});
      if (sides[defender.index].shields === 0) return true;
      shieldPrompt = {action, defender: defender.index, useShield: undefined};
      return false;
    },
    rollBuff(move) {
      return move.buffApplyChance === 1 ? 0 : draw("move_buff");
    },
  };
  battle.actionPolicy = (native, actor) => {
    const action = selected[actor.index];
    const [kind, value] = action.split("_");
    return new TimelineAction(kind === "charge" ? "charged" : kind, actor.index,
      native.getTurns(), Number(value ?? 0), {priority: actor.priority, charge: kind === "charge" && actor.index === 0 ? userCharge : 1});
  };
  battle.shieldPolicy = index =>
    shieldPrompt?.defender === index && shieldPrompt.useShield === true;
  battle.onMoveResolved = (actor, defender, move, damage, shielded) => {
    if (practiceCramorant && isGulpMissile(actor, move)) {
      emit("passive", actor.index, {species: actor.speciesId, move_id: move.moveId});
      return;
    }
    if (move.category === "charged") {
      // Public only to this actor. A later CMP hit can change their HP
      // before the next observation, even at the same turn number.
      if (partyComparison) chargeHp.set(events.length + 1, actor.hp);
      const extra = chargesThisTurn++ === 0 ? CHARGE_MS - TURN_MS : CHARGE_MS;
      elapsed += CHARGE_MS;
      players.forEach(player => player.decrementSwitchTimer(extra));
    }
    const side = sides[actor.index];
    side.seenMoves[side.team.indexOf(actor)].add(move.moveId);
    emit(move.category, actor.index, {species: actor.speciesId,
      move_id: move.moveId, shielded: Boolean(shielded)});
    // Web presentation only. Use the same target's multiplier at resolution,
    // not the later target after a switch or an unpinned browser catalogue.
    if (practiceSwipe && !shielded && damage > 0 && !(move.category === "charged" &&
        defender.getDisguiseState?.() === "intact")) {
      const scale = defender.typeEffectiveness?.[move.type];
      if (Number.isFinite(scale) && scale > 0 && Math.abs(scale - 1) > 1e-6) {
        uiHitEffects.push({seq: events.length, target_species: defender.speciesId,
          effect: scale > 1 ? "super" : "resisted"});
        if (uiHitEffects.length > RECENT_EVENTS) uiHitEffects.shift();
      }
    }
  };

  const nativeProcess = battle.processAction.bind(battle);
  battle.processAction = (action, actor, defender) => {
    const pending = pendingFast.get(action);
    if (pending && pending.owner !== actor) {
      // The resolver selected the new active Pokemon by side index. Finish
      // the original fast attack using its post-charge stages, give its
      // owner the energy on re-entry, and keep the switch's stage reset.
      const {owner, stages} = pending;
      const reset = owner.statBuffs;
      owner.statBuffs = stages;
      try {
        nativeProcess(action, owner, defender);
        owner.setStartEnergy(owner.energy);
      } finally {
        owner.statBuffs = reset;
      }
      return;
    }
    const switched = action.type === "switch" && action.valid && !action.processed;
    const forced = switched && actor.hp === 0;
    if (switched) requireSupported(sides[actor.index].team[action.value]);
    const defDisguiseBefore = defender?.getDisguiseState?.();
    const chargedMoveId = action.type === "charged" ? actor.chargedMoves[action.value]?.moveId : null;
    nativeProcess(action, actor, defender);
    if (shieldPrompt?.action === action) shieldPrompt = null;
    if (action.type === "charged" && defDisguiseBefore === "intact" &&
        defender?.getDisguiseState?.() === "busted") {
      disguiseEvents.push({
        turn: currentTurn(),
        actor: actor.index,
        target: defender.index,
        move_id: chargedMoveId,
        before_form: "mimikyu",
        after_form: defender.activeFormId,
      });
      emit("disguise_busted", defender.index, {
        by_move: chargedMoveId,
        form: defender.activeFormId,
        disguise: "busted",
      });
    }
    if (!switched) return;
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
    const incomingDisguise = incoming.getDisguiseState?.();
    emit("switch", index, {species: incoming.speciesId,
      ...(incomingDisguise !== undefined ? {disguise: incomingDisguise} : {}),
      previous_species: actor.speciesId, forced});
    // A returning Pokemon's move metadata must refer to its current target.
    pokemon.forEach(poke => poke.resetMoves());
    // Offline-only intervention. Capture the resolved entry before any later
    // move in this step and before adding energy to the incoming Pokémon.
    if (entryStudy && index === 0 && action.value === entryStudy.slot && !studiedEntry) {
      const energyAdded = Math.min(entryStudy.energyBonus, 100 - incoming.energy);
      studiedEntry = {action_turn: currentTurn(), elapsed_ms: elapsed, forced,
        state: snapshot(), event_count: events.length, decision_count: decisions.length,
        randomness_count: randomness.length, energy_added: energyAdded};
      incoming.energy += energyAdded;
    }
  };

  battle.start();
  const initialState = snapshot();
  try {
    pokemon.forEach(requireSupported);
  } catch (error) {
    if (!(error instanceof UnsupportedMechanic)) throw error;
    finish("unsupported");
  }

  function member(poke) {
    const disguise = poke.getDisguiseState?.();
    return {species: poke.speciesId, hp: poke.hp, max_hp: poke.stats.hp,
      energy_points: poke.energy, buffs: poke.statBuffs.slice(), cooldown_ms: poke.cooldown,
      ...(disguise !== undefined ? {disguise} : {})};
  }
  function sideState(index) {
    const side = sides[index];
    return {team: side.team.map(member), active_slot: side.activeSlot,
      shields: side.shields, switch_timer_ms: side.switchTimer};
  }
  function snapshot() {
    return {turn: currentTurn(), sides: [sideState(0), sideState(1)]};
  }
  function phase() {
    if (result) return "done";
    if (shieldPrompt) return "shield";
    return pokemon.some(poke => poke.hp === 0) ? "replace" : "turn";
  }
  function legalActions(index) {
    const own = pokemon[index];
    const side = sides[index];
    const currentPhase = phase();
    if (currentPhase === "done") return [];
    if (currentPhase === "shield") {
      return shieldPrompt.defender === index ? ["shield_yes", "shield_no"] : ["wait"];
    }
    const switches = side.team.flatMap((poke, slot) =>
      slot !== side.activeSlot && poke.hp > 0 ? ["switch_" + slot] : []);
    if (currentPhase === "replace") return own.hp === 0 ? switches : ["wait"];
    if (own.cooldown > TURN_MS) return ["wait"];
    const available = ["wait"];
    if (side.switchTimer <= (freeWindow() ? 0 : TURN_MS)) available.push(...switches);
    if (!lastCharged) {
      available.push("fast");
      own.chargedMoves.forEach((move, slot) => {
        if (own.energy >= move.energy) available.push("charge_" + slot);
      });
    }
    return available;
  }
  function observe(index = 0) {
    if (result) return null;
    if (index !== 0 && index !== 1) throw Error("Invalid side");
    const own = sideState(index);
    own.team.forEach((entry, slot) => {
      const poke = sides[index].team[slot];
      const row = sides[index].rows[slot];
      entry.combatant_id = row.combatant_id;
      entry.fast_move = poke.fastMove.moveId;
      if (partyComparison) {
        entry.effective_attack = poke.getEffectiveStat(0);
        entry.effective_defense = poke.getEffectiveStat(1);
      }
      if (practiceCramorant && gulpForm(poke)) entry.gulp_form = gulpForm(poke);
      entry.charged_moves = poke.chargedMoves.map(
        move => ({
          move_id: move.moveId, energy_cost: move.energy,
          ...(practiceSwipe && index === 0 && swipeProfile(move) ? {swipe_profile: swipeProfile(move)} : {}),
        }));
    });
    const enemy = sides[1 - index];
    const observed = Array.from(enemy.revealed).map(slot => {
      const poke = enemy.team[slot];
      const disguise = poke.getDisguiseState?.();
      return {species: poke.speciesId, fainted: poke.hp === 0,
        hp_bucket_5pct: Math.round(poke.hp / poke.stats.hp * 20),
        seen_moves: Array.from(enemy.seenMoves[slot]),
        ...(disguise !== undefined ? {disguise} : {})};
    });
    const activeEnemyDisguise = pokemon[1 - index].getDisguiseState?.();
    return {schema: VERSION, phase: phase(), ruleset_id: handoff.ruleset_id,
      turn: currentTurn(), elapsed_ms: elapsed, own,
      opponent: {active_species: pokemon[1 - index].speciesId,
        ...(partyComparison ? {active_buffs: pokemon[1 - index].statBuffs.slice()} : {}),
        ...(activeEnemyDisguise !== undefined ? {active_disguise: activeEnemyDisguise} : {}),
        ...(practiceCramorant && gulpForm(pokemon[1 - index]) ?
          {active_gulp_form: gulpForm(pokemon[1 - index])} : {}),
        shields: enemy.shields, revealed: observed},
      legal_actions: legalActions(index),
      recent_events: events.slice(-RECENT_EVENTS).map(event =>
        ({...event, actor: event.actor === index ? "self" : "opponent",
          ...(event.actor === index && chargeHp.has(event.seq) ? {own_hp_at_charge:chargeHp.get(event.seq)} : {})}))};
  }
  // Web UI telemetry stays outside the exact versioned policy/replay observation.
  function fastTiming() {
    return phase() === "turn" ? battle.getQueuedActions().flatMap(action => {
        if (action.type !== "fast") return [];
        const poke = pokemon[action.actor], total = poke.fastMove.cooldown / TURN_MS;
        if (!Number.isInteger(total) || total < 1 || total > 5) return [];
        return [{actor: action.actor === 0 ? "self" : "opponent",
          turns: total, left: Math.min(total, Math.max(1, total - (battle.getTurns() - action.turn))),
          started_turn: action.turn - freeWindows}];
      }) : [];
  }
  function hitEffects() {
    const first = Math.max(1, events.length - RECENT_EVENTS + 1);
    return uiHitEffects.filter(x => x.seq >= first).map(x => ({...x}));
  }
  function response() {
    return {observation: observe(), reward: result?.reward ?? null,
      terminated: Boolean(result?.terminated), truncated: Boolean(result?.truncated),
      info: {schema: VERSION, outcome: result?.outcome ?? null,
        turns: currentTurn() - 1, elapsed_ms: elapsed,
        training_eligible: !partyComparison && Boolean(result?.terminated), live_reproducibility: "not_verified",
        ...(hasMimikyu ? {disguise_model: "provisional-v1"} : {})}};
  }
  function finish(outcome, reward = null) {
    result = {outcome, reward, terminated: reward !== null, truncated: reward === null};
    return response();
  }
  function concludeTurn() {
    if (freeWindow()) freeWindows++;
    else if (chargesThisTurn === 0) elapsed += TURN_MS;
    lastCharged = chargesThisTurn > 0;
    const remaining = sides.map(side => side.team.some(poke => poke.hp > 0));
    pokemon.forEach(poke => {
      if (poke.hp === 0) emit("faint", poke.index, {species: poke.speciesId});
    });
    // Only a resolved KO can award a result; ending on the clock by itself
    // cannot supply a training label.
    if (!remaining[0] || !remaining[1]) {
      if (!remaining[0] && !remaining[1]) return finish("simultaneous_ko", 0);
      return remaining[0] ? finish("self_ko_win", 1) : finish("opponent_ko_win", -1);
    }
    if (elapsed === BATTLE_MS || currentTurn() - 1 >= horizon) return finish("timeout");
    if (pokemon.some(poke => poke.hp === 0)) {
      battle.getQueuedActions().length = 0;
      pokemon.forEach(poke => { poke.cooldown = 0; });
    }
    return response();
  }
  function step(actions, swipe = null) {
    const currentPhase = phase();
    if (result || !Array.isArray(actions) || actions.length !== 2 ||
        ![0, 1].every(index => legalActions(index).includes(actions[index]))) {
      throw Error("Illegal action for current team decision");
    }
    if (swipe !== null && (!practiceSwipe || currentPhase !== "turn" ||
        !integer(swipe, 0, 24) || !actions[0].startsWith("charge_") ||
        !swipeProfile(pokemon[0].chargedMoves[Number(actions[0].at(-1))]))) {
      throw Error("Invalid swipe result");
    }
    decisions.push({turn: currentTurn(), phase: currentPhase, actions: actions.slice(),
      ...(swipe !== null ? {swipe_hits: swipe} : {})});
    try {
      if (currentPhase === "replace") {
        actions.forEach((action, index) => {
          if (action === "wait") return;
          const native = new TimelineAction("switch", index, battle.getTurns(),
            Number(action.at(-1)), {priority: 0});
          native.valid = true;
          battle.processAction(native, pokemon[index], pokemon[1 - index]);
        });
        pokemon.forEach(poke => { poke.cooldown = 0; });
        return response();
      }
      if (currentPhase === "shield") {
        shieldPrompt.useShield = actions[shieldPrompt.defender] === "shield_yes";
      } else {
        selected = actions.slice();
        // Training calibration, not a claim about GO's hidden damage thresholds.
        userCharge = swipe === null ? 1 : 0.25 + 0.75 * swipe / 24;
        chargesThisTurn = 0;
      }
      battle.step();
      return shieldPrompt ? response() : concludeTurn();
    } catch (error) {
      if (error instanceof BattleClockExpired) {
        elapsed = BATTLE_MS;
        return finish("timeout");
      }
      if (error instanceof UnsupportedMechanic) return finish("unsupported");
      throw error;
    }
  }
  // Trusted replay/audit output includes both sides. Never pass this to a
  // selector, tactical policy or public step response.
  function privateReplay() {
    return structuredClone({schema: VERSION, ruleset_id: handoff.ruleset_id,
      game_data_sha256: dataHash, seed, horizon,
      handoff, initial_conditions: initial, starting_shields: shields, initial: initialState,
      decisions, randomness, events, state: snapshot(), result,
      ...(partyComparison ? {partyComparison: true} : {}),
      ...(hasMimikyu ? {disguise_model: "provisional-v1", disguise_events: disguiseEvents} : {}),
      ...(entryStudy === null ? {} : {studied_entry: studiedEntry})});
  }
  return Object.freeze({observe, step, response, privateReplay, fastTiming, hitEffects});
}

function chooseTeamCpu(view) {
  const legal = view.legal_actions;
  if (legal.includes("shield_yes")) {
    const active = view.own.team[view.own.active_slot];
    return active.hp / active.max_hp >= 0.25 ? "shield_yes" : "shield_no";
  }
  const switches = legal.filter(action => action.startsWith("switch_"));
  if (view.phase === "replace") return switches[0] ?? "wait";
  const charge = legal.find(action => action.startsWith("charge_"));
  if (charge) return charge;
  const active = view.own.team[view.own.active_slot];
  if (active.hp / active.max_hp < 0.25 && switches.length) return switches[0];
  return legal.includes("fast") ? "fast" : "wait";
}

module.exports = {createTeamSession, chooseTeamCpu};
