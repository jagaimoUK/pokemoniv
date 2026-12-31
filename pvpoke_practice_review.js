"use strict";
const {createTeamSession, chooseTeamCpu} = require("./pvpoke_rl_team_native.js");

// Keep review sampling and swipe handling in sync with the fingerprinted
// pvpoke_team_practice_review.js. Each branch must count events from turn 1.
const {createPracticeCpu} = require("./pvpoke_practice_cpu.js");
function createPracticeSession(handoff, options) {
  // Internal comparison only. Web transport never sets this flag.
  if (options.compareRules === true) {
    const profiles = require("./pvpoke_rules_shadow.js");
    const preview = options.publicSpecies ?? [];
    return {...profiles.start(handoff, {...options,policy:"practice"}), preview,
      decide:createPracticeCpu(preview, profiles.rules(handoff.ruleset_id).clock)};
  }
  const team = createTeamSession(handoff, options);
  const preview = options.publicSpecies ?? [];
  return {...team, preview, decide: createPracticeCpu(preview)};
}

const swipeAction = /^(charge_[0-2]):(0|[1-9]|1[0-9]|2[0-4])$/;
function decisionAction(action) {
  return swipeAction.exec(action)?.[1] ?? action;
}
function advance(team, action) {
  const swipe = swipeAction.exec(action);
  let result = team.step([swipe?.[1] ?? action, team.decide(team.observe(1))],
    swipe ? Number(swipe[2]) : null);
  while (result.observation?.phase === "shield" && result.observation.legal_actions[0] === "wait") {
    result = team.step(["wait", team.decide(team.observe(1))]);
  }
  return result;
}

function metrics(team, result) {
  if (!result.terminated || result.truncated) return null;
  const own = team.privateReplay().state.sides[0];
  const total = own.team.reduce((sum, row) => sum + row.max_hp, 0);
  return {outcome: result.info.outcome, turns: result.info.turns, elapsed_ms: result.info.elapsed_ms,
    hp_percent: Math.round(100 * own.team.reduce((sum, row) => sum + row.hp, 0) / total),
    shields: own.shields};
}

function compare(a, b) {
  if (!a || !b) return 0;
  const rank = {self_ko_win: 2, simultaneous_ko: 1, opponent_ko_win: 0};
  const outcome = rank[a.outcome] - rank[b.outcome];
  if (outcome) return outcome;
  if (a.outcome !== "self_ko_win") return 0;
  // Prefer material margin, then a faster win if HP and shields are tied.
  return (a.hp_percent + 10 * a.shields) - (b.hp_percent + 10 * b.shields)
    || b.elapsed_ms - a.elapsed_ms;
}

// Compare two legal costs in the original replay only. The unchosen move's
// damage, timing, CPU response and outcome are deliberately not predicted.
function disguiseReplayAdvice(before, action, after) {
  const decision = decisionAction(action);
  if (!/^charge_[01]$/.test(decision) || before?.phase !== "turn" || after?.phase !== "turn" ||
      before.ruleset_id !== "cp1500-lv50-v1" || after.ruleset_id !== before.ruleset_id ||
      after.turn !== before.turn + 1 || !["charge_0", "charge_1"].every(key => before.legal_actions.includes(key))) return null;
  const knownDisguise = (view, state) => {
    const foe = view.opponent;
    const rows = foe.revealed.filter(row => row.species === "mimikyu");
    return foe.active_species === "mimikyu" && foe.active_disguise === state && foe.shields === 0 &&
      rows.length === 1 && rows[0].fainted === false && rows[0].disguise === state;
  };
  if (!knownDisguise(before, "intact") || !knownDisguise(after, "busted") ||
      before.own.active_slot !== after.own.active_slot) return null;
  const own = before.own.team[before.own.active_slot];
  const next = after.own.team[after.own.active_slot];
  if (next.combatant_id !== own.combatant_id || next.hp <= 0 || own.charged_moves.length !== 2) return null;
  const usedSlot = Number(decision.at(-1));
  const used = own.charged_moves[usedSlot], cheaper = own.charged_moves[1 - usedSlot];
  // The recorded swipe count is already replayed by advance(); never estimate
  // an alternative swipe result from it.
  if (swipeAction.test(action) && !used.swipe_profile) return null;
  const ordinary = move => {
    const data = GameMaster.getInstance().getMoveDataById(move.move_id);
    return data?.moveId === move.move_id && Number.isSafeInteger(move.energy_cost) &&
      move.energy_cost > 0 && move.energy_cost <= own.energy_points && data.energy === move.energy_cost &&
      data.energyGain === 0 && Number.isSafeInteger(data.power) && data.power > 0 &&
      (!data.damageMethod || data.damageMethod === "default") &&
      !["buffs", "buffsSelf", "buffsOpponent", "buffTarget", "buffApplyChance", "formChange", "isMegaMove", "tags"]
        .some(key => Object.hasOwn(data, key));
  };
  if (!ordinary(used) || !ordinary(cheaper) || used.move_id === cheaper.move_id ||
      cheaper.energy_cost >= used.energy_cost || own.energy_points - next.energy_points !== used.energy_cost) return null;

  const last = before.recent_events.at(-1)?.seq ?? 0;
  const [notice, hit, change] = after.recent_events.slice(-3);
  if ((after.recent_events.at(-4)?.seq ?? 0) !== last ||
      ![notice, hit, change].every((event, i) => event?.seq === last + i + 1 && event.turn === before.turn) ||
      notice.kind !== "charge_announced" || notice.actor !== "self" || notice.species !== own.species ||
      hit.kind !== "charged" || hit.actor !== "self" || hit.species !== own.species ||
      hit.move_id !== used.move_id || hit.shielded !== false ||
      change.kind !== "disguise_busted" || change.actor !== "opponent" ||
      change.by_move !== used.move_id || change.disguise !== "busted") return null;
  return {turn: before.turn, used_move_id: used.move_id, used_energy: used.energy_cost,
    alternative_move_id: cheaper.move_id, alternative_energy: cheaper.energy_cost};
}

function armedCramorantSwitches(view, decision) {
  // Only use the active form and actions already visible to the player.
  if (view.phase !== "turn" || !/^charge_[0-2]$/.test(decision) ||
      view.opponent.active_species !== "cramorant" ||
      !["cramorant_gulping", "cramorant_gorging"].includes(view.opponent.active_gulp_form)) return [];
  return view.legal_actions.filter(action => /^switch_[0-2]$/.test(action));
}

function review({handoff, publicSpecies, gamemasterPath, seed, actions, expected, practiceCramorant = false, practiceSwipe = false, allowLoadedCramorantSwitches = false}) {
  if (!Array.isArray(actions) || actions.length < 1 || actions.length > 900) throw Error("Invalid review transcript");
  const start = () => createPracticeSession(handoff, {publicSpecies, gamemasterPath, seed, practiceCramorant, practiceSwipe});
  const original = start();
  const points = new Map(), loadedSwitches = [], counts = new Map();
  let view = original.observe(), result = original.response(), seen = 0, disguiseAdvice = null;
  for (const [index, action] of actions.entries()) {
    const decision = decisionAction(action);
    if (!view?.legal_actions.includes(decision)) return {status: "unverified"};
    for (const event of view.recent_events) {
      if (event.seq <= seen) continue;
      seen = event.seq;
      if (event.actor !== "self") continue;
      if (event.kind === "switch") counts.set(event.species, 0);
      if (event.kind === "fast") counts.set(event.species, (counts.get(event.species) || 0) + 1);
    }
    const active = view.own.team[view.own.active_slot];
    const point = (type, alternative, extra = {}) => {
      const group = points.get(type) || [];
      group.push({type, action: alternative, index, turn: view.turn, species: active.species,
        fast_count: counts.get(active.species) || 0, ...extra});
      points.set(type, group);
    };
    // Spend the bounded special budget at one shared, reproducible decision.
    if (practiceCramorant && allowLoadedCramorantSwitches === true && loadedSwitches.length === 0) {
      for (const alternative of armedCramorantSwitches(view, decision)) {
        const target = view.own.team[Number(alternative.at(-1))]?.species;
        if (typeof target !== "string") continue;
        loadedSwitches.push({type: "switch", action: alternative, index, turn: view.turn,
          species: active.species, fast_count: counts.get(active.species) || 0, target,
          opponent_gulp_form: view.opponent.active_gulp_form});
      }
    }
    if (action.startsWith("shield_")) {
      const alternative = action === "shield_yes" ? "shield_no" : "shield_yes";
      if (view.legal_actions.includes(alternative)) point("shield", alternative);
    } else if (view.phase === "turn" && action.startsWith("charge_")) {
      if (view.legal_actions.includes("fast")) {
        point("charge_later", "fast", {then: action, move_id: active.charged_moves[Number(decision.at(-1))].move_id});
      }
      const other = view.legal_actions.find(key => key.startsWith("charge_") && key !== decision);
      if (other && !swipeAction.test(action)) point("other_charge", other, {move_id: active.charged_moves[Number(other.at(-1))].move_id});
    } else if (view.phase === "turn" && action === "fast") {
      const charge = view.legal_actions.find(key => key.startsWith("charge_"));
      if (charge) point("charge_now", charge, {move_id: active.charged_moves[Number(charge.at(-1))].move_id});
      const swap = view.legal_actions.find(key => key.startsWith("switch_"));
      if (swap) point("switch", swap, {target: view.own.team[Number(swap.at(-1))].species});
    }
    result = advance(original, action);
    if (!disguiseAdvice && result.info.disguise_model === "provisional-v1") {
      disguiseAdvice = disguiseReplayAdvice(view, action, result.observation);
    }
    view = result.observation;
  }
  const actual = metrics(original, result);
  if (!actual || actual.outcome !== expected.outcome || actual.turns !== expected.turns ||
      actual.elapsed_ms !== expected.elapsed_ms) return {status: "unverified"};

  // Sample early and late decisions per category; never call the bounded result an optimum.
  const entries = [...points.values()];
  const candidates = [...entries.map(list => list[0]), ...loadedSwitches,
    ...entries.filter(list => list.length > 1).map(list => list.at(-1))].slice(0, 10);

  function rollout(point, intervene) {
    const team = start();
    let output = team.response(), delay = intervene ? point.then : null;
    let checkedCharge = !delay;
    for (let i = 0; i < 900 && output.observation; i++) {
      const obs = output.observation, legal = obs.legal_actions;
      const current = obs.own.team[obs.own.active_slot];
      let next;
      if (i < point.index) next = actions[i];
      else if (i === point.index) next = intervene ? point.action : actions[i];
      else if (delay) {
        if (i - point.index > 6 || current.species !== point.species || obs.phase !== "turn") return null;
        if (legal.includes(decisionAction(delay))) { next = delay; delay = null; checkedCharge = true; }
        else if (legal.length === 1 && legal[0] === "wait") next = "wait";
        else return null;
      } else next = chooseTeamCpu(obs);
      if (!legal.includes(decisionAction(next))) return null;
      output = advance(team, next);
    }
    return checkedCharge ? metrics(team, output) : null;
  }

  let best = null, completed = 0;
  const references = new Map();
  for (const point of candidates) {
    const test = rollout(point, true);
    if (!test) continue;
    if (!references.has(point.index)) references.set(point.index, rollout(point, false));
    const reference = references.get(point.index);
    if (!reference) continue;
    completed++;
    if (compare(test, reference) > 0 && compare(test, actual) > 0
        && (!best || compare(test, best.result) > 0)) {
      const {index, then, action, ...publicPoint} = point;
      best = {...publicPoint, result: test, ...(point.type === "shield" ? {use_shield: action === "shield_yes"} : {})};
    }
  }
  return {status: "complete", actual, tested: completed, proposed: candidates.length, recommendation: best,
    ...(disguiseAdvice ? {disguise_advice: disguiseAdvice} : {})};
}

module.exports = {createPracticeSession, advance, review};
