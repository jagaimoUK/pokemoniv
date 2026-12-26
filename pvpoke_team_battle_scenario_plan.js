"use strict";
// Post-match only. The fixed hypothetical simulation uses the original CPU's
// private setup, but outputs only the player's inputs and aggregate results.
const {performance} = require("node:perf_hooks");
const fs = require("node:fs");
const {createTeamSession, chooseTeamCpu} = require("./pvpoke_rl_team_native.js");
const RANK = {self_ko_win: 2, simultaneous_ko: 1, opponent_ko_win: 0};
const SCHEMA = "team-battle-scenario-plan-v1";
const MODELS = [
  ["current_cpu", "current_hp_threshold", chooseTeamCpu],
  ["shield_conserving", "spend_at_or_below_half_hp", view => {
    if (view.legal_actions.includes("shield_yes")) {
      const active = view.own.team[view.own.active_slot];
      return active.hp * 2 <= active.max_hp ? "shield_yes" : "shield_no";
    }
    return chooseTeamCpu(view);
  }],
];
const MAX_INPUT = 128 * 1024;
const MAX_STEPS = 12000;
const MAX_ROLLOUTS = 12; // Per pattern.
const MAX_DECISIONS = 900;
const MAX_CARDS = 6;
class Budget extends Error {}

function limited(n, min, max) {
  return Number.isSafeInteger(n) && n >= min && n <= max;
}

function card(view, action) {
  const active = view.own.team[view.own.active_slot];
  const row = {turn: view.turn, phase: view.phase, action, species: active.species};
  if (action === "fast") row.move_id = active.fast_move;
  if (action.startsWith("charge_")) row.move_id = active.charged_moves[Number(action.at(-1))].move_id;
  if (action.startsWith("switch_")) row.target = view.own.team[Number(action.at(-1))].species;
  return row;
}
function metrics(team, response) {
  if (!response.terminated || response.truncated || !Object.hasOwn(RANK, response.info.outcome)) return null;
  const own = team.privateReplay().state.sides[0];
  return {outcome: response.info.outcome, turns: response.info.turns, elapsed_ms: response.info.elapsed_ms,
    hp_percent: Math.round(100 * own.team.reduce((s,p) => s + p.hp, 0) /
      own.team.reduce((s,p) => s + p.max_hp, 0)), shields: own.shields};
}
function compare(a, b) {
  return RANK[a.outcome] - RANK[b.outcome] || (a.outcome === "self_ko_win" ?
    (a.hp_percent + 10 * a.shields) - (b.hp_percent + 10 * b.shields) || b.elapsed_ms - a.elapsed_ms : 0);
}

function analyzePracticeScenarios({handoff, gamemasterPath, seed, ownActions, expected, decisionIndex,
  includeHadFullSetup = false, budgetMs = 2400, practiceCramorant = false, cpuVersion = null, publicSpecies = []}) {
  const head = {schema: SCHEMA, mode: "retrospective", global_optimum: false,
    assumptions: "fixed_actual_simulation_setup_and_seed", information: "includes_hidden_setup_for_hypothetical_only"};
  if (includeHadFullSetup !== true) return {schema: SCHEMA, status: "disabled"};
  if (!limited(budgetMs, 1, 4500)) throw Error("Invalid analysis budget");
  if (!Array.isArray(ownActions) || !limited(ownActions.length, 1, MAX_DECISIONS) ||
      !limited(decisionIndex, 0, ownActions.length - 1) || !limited(seed, 0, 0xffffffff) ||
      !expected || !Object.hasOwn(RANK, expected.outcome) ||
      !limited(expected.turns, 0, 500) || !limited(expected.elapsed_ms, 0, 240000)) {
    throw Error("Invalid completed practice transcript");
  }
  const deadline = performance.now() + budgetMs;
  let steps = 0;
  const check = () => { if (steps >= MAX_STEPS || performance.now() >= deadline) throw new Budget(); };
  function start() {
    check();
    const team = createTeamSession(handoff, {gamemasterPath, seed, practiceCramorant: practiceCramorant === true});
    if (cpuVersion === null) return {...team, current: chooseTeamCpu};
    const {PRACTICE_CPU_VERSION, createPracticeCpu} = require("./pvpoke_practice_cpu.js");
    if (cpuVersion !== PRACTICE_CPU_VERSION) throw Error("Unsupported practice CPU");
    return {...team, current: createPracticeCpu(publicSpecies)};
  }
  function advance(team, action, decide) {
    function step(input) {
      check();
      const foe = team.observe(1), reply = decide(foe);
      if (!foe.legal_actions.includes(reply)) throw Error("Illegal modeled response");
      steps++;
      return team.step([input, reply]);
    }
    let out = step(action);
    // Same opponent-only shield handling as the original practice replay.
    while (out.observation?.phase === "shield" &&
        out.observation.legal_actions.length === 1 && out.observation.legal_actions[0] === "wait") out = step("wait");
    return out;
  }

  let view, actual;
  try {
    const baseline = start();
    let response = baseline.response();
    for (const [i, input] of ownActions.entries()) {
      if (!response.observation?.legal_actions.includes(input)) return {...head, status: "unverified"};
      if (i === decisionIndex) view = response.observation;
      response = advance(baseline, input, baseline.current);
    }
    actual = metrics(baseline, response);
  } catch (e) {
    if (e instanceof Budget) return {...head, status: "budget_exhausted", native_steps: steps};
    throw e;
  }
  if (!actual || ["outcome", "turns", "elapsed_ms"].some(key => actual[key] !== expected[key])) {
    return {...head, status: "unverified"};
  }
  const decision = {turn: view.turn, phase: view.phase};
  const initial = ownActions[decisionIndex];
  const choices = [initial, ...view.legal_actions.filter(a => a !== initial)];
  if (choices.length < 2) return {...head, status: "no_choice", decision, actual};
  const jobs = MODELS.map(([id, assumption, decide]) => ({id, assumption, decide,
    queue: choices.map(first => ({first})), attempted: 0, evaluated: 0, timedOut: 0,
    unresolved: 0, best: null, reference: null}));

  function rollout(model, branch) {
    const team = start();
    let result = team.response(), alternative, total = 0;
    for (const input of ownActions.slice(0, decisionIndex)) result = advance(team, input, team.current);
    const timeline = [];
    for (let i = 0; i < MAX_DECISIONS && result.observation; i++) {
      const observation = result.observation, legal = observation.legal_actions;
      const action = i === 0 ? branch.first : branch.second?.index === i ? branch.second.action
        : chooseTeamCpu(observation);
      if (!legal.includes(action)) return {};
      if (!branch.second && !alternative && i > 0 && i < 10) {
        const alternate = legal.find(a => a !== action && a !== "wait");
        if (alternate) alternative = {index: i, action: alternate};
      }
      total++;
      if (timeline.length < MAX_CARDS) timeline.push(card(observation, action));
      result = advance(team, action, foe => {
        // Keep the comparison to a shield change, not an unrelated move policy.
        const current = team.current(foe);
        return model.id === "shield_conserving" && foe.legal_actions.includes("shield_yes")
          ? model.decide(foe) : current;
      });
    }
    return {alternative, result: metrics(team, result), timeline, total,
      timeout: result.info.outcome === "timeout"};
  }

  let bounded = false;
  try {
    // Round robin: compare patterns under the same shared overall budget.
    while (jobs.some(m => m.queue.length && m.attempted < MAX_ROLLOUTS)) {
      for (const m of jobs) {
        if (!m.queue.length || m.attempted === MAX_ROLLOUTS) continue;
        check();
        const branch = m.queue.shift();
        m.attempted++;
        const out = rollout(m, branch);
        if (out.alternative) m.queue.push({first: branch.first, second: out.alternative});
        if (!out.result) {
          if (out.timeout) m.timedOut++;
          else m.unresolved++;
          continue;
        }
        m.evaluated++;
        if (branch.first === initial && !branch.second) m.reference = out.result;
        if (!m.best || compare(out.result, m.best.result) > 0) {
          m.best = {result: out.result, timeline: out.timeline, shown_inputs: out.timeline.length, total_inputs: out.total};
        }
      }
    }
  } catch (e) {
    if (!(e instanceof Budget)) throw e;
    bounded = true;
  }
  return {...head, status: bounded ? "budget_exhausted" : "sampled", actual, decision, native_steps: steps,
    timeline_kind: "own_requested_inputs", ranking: "ko_result_then_own_win_margin_then_time",
    patterns: jobs.map(m => ({id: m.id, shield_assumption: m.id === "current_cpu" && cpuVersion ? cpuVersion : m.assumption, attempted: m.attempted,
      evaluated: m.evaluated, timed_out: m.timedOut, unresolved: m.unresolved,
      not_completed: m.attempted - m.evaluated - m.timedOut - m.unresolved,
      not_evaluated: m.queue.length, best_tested: m.best, same_policy_reference: m.reference,
      comparison_to_reference: !m.best || !m.reference ? "unknown" :
        compare(m.best.result, m.reference) > 0 ? "better" : "same"}))};
}

// Optional standalone subprocess, never exposed as an HTTP route.
if (require.main === module) {
  try {
    const buf = Buffer.alloc(MAX_INPUT + 1);
    let size = 0;
    while (size < buf.length) {
      const count = fs.readSync(0, buf, size, buf.length - size, null);
      if (!count) break;
      size += count;
    }
    if (size > MAX_INPUT) throw Error("Too much input");
    console.log(JSON.stringify(analyzePracticeScenarios(JSON.parse(buf.toString("utf8", 0, size)))));
  } catch {
    console.log(JSON.stringify({schema: SCHEMA, status: "unavailable"}));
    process.exitCode = 1; // Do not print state, paths or stack traces.
  }
}
module.exports = {analyzePracticeScenarios};
