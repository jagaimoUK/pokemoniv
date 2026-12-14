"use strict";
const {createTeamSession, chooseTeamCpu} = require("./pvpoke_rl_team_native.js");

const swipeAction = /^(charge_[0-2]):(0|[1-9]|1[0-9]|2[0-4])$/;
function decisionAction(action) {
  return swipeAction.exec(action)?.[1] ?? action;
}
function advance(team, action) {
  const swipe = swipeAction.exec(action);
  let result = team.step([swipe?.[1] ?? action, chooseTeamCpu(team.observe(1))],
    swipe ? Number(swipe[2]) : null);
  while (result.observation?.phase === "shield" && result.observation.legal_actions[0] === "wait") {
    result = team.step(["wait", chooseTeamCpu(team.observe(1))]);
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

function betterRecommendation(point, test, reference, actual, best) {
  if (compare(test, reference) <= 0 || compare(test, actual) <= 0 ||
      (best && compare(test, best.result) <= 0)) return best;
  const {index, then, action, ...publicPoint} = point;
  return {...publicPoint, result: test, ...(point.type === "shield" ? {use_shield: action === "shield_yes"} : {})};
}

function armedCramorantSwitches(view, decision) {
  // Choose only from actions the player actually saw as legal. A loaded
  // Cramorant is public; abilities, unrevealed bench and next moves are not.
  if (view.phase !== "turn" || !/^charge_[0-2]$/.test(decision) ||
      !view.legal_actions.includes(decision) ||
      view.opponent?.active_species !== "cramorant" ||
      !["cramorant_gulping", "cramorant_gorging"].includes(view.opponent.active_gulp_form)) return [];
  return view.legal_actions.filter(action => /^switch_[0-2]$/.test(action))
    .map(action => ({action, target: view.own.team[Number(action.at(-1))]?.species}))
    .filter(candidate => typeof candidate.target === "string");
}

function review({handoff, gamemasterPath, seed, actions, expected, practiceCramorant = false, practiceSwipe = false}) {
  if (!Array.isArray(actions) || actions.length < 1 || actions.length > 900) throw Error("Invalid review transcript");
  const start = () => createTeamSession(handoff, {gamemasterPath, seed, practiceCramorant, practiceSwipe});
  const original = start();
  const points = new Map(), counts = new Map();
  let view = original.observe(), result = original.response(), seen = 0;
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
    const point = (type, alternative, extra = {}, groupKey = type) => {
      const group = points.get(groupKey) || [];
      group.push({type, action: alternative, index, turn: view.turn, species: active.species,
        fast_count: counts.get(active.species) || 0, ...extra});
      points.set(groupKey, group);
    };
    if (practiceCramorant) {
      for (const {action: alternative, target} of armedCramorantSwitches(view, decision)) {
        point("switch", alternative, {target, opponent_gulp_form: view.opponent.active_gulp_form},
          "armed_cramorant_switch");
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
    view = result.observation;
  }
  const actual = metrics(original, result);
  if (!actual || actual.outcome !== expected.outcome || actual.turns !== expected.turns ||
      actual.elapsed_ms !== expected.elapsed_ms) return {status: "unverified"};

  // Sample early and late decisions per category; never call the bounded result an optimum.
  const entries = [...points.entries()];
  const candidates = [...entries.map(([, list]) => list[0]),
    ...entries.filter(([key, list]) => key !== "armed_cramorant_switch" && list.length > 1)
      .map(([, list]) => list.at(-1))].slice(0, 10);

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
  for (const point of candidates) {
    const test = rollout(point, true);
    if (!test) continue;
    const reference = rollout(point, false);
    if (!reference) continue;
    completed++;
    best = betterRecommendation(point, test, reference, actual, best);
  }
  return {status: "complete", actual, tested: completed, proposed: candidates.length, recommendation: best};
}

module.exports = {advance, review, armedCramorantSwitches, betterRecommendation};
