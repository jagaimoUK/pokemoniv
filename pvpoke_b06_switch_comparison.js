"use strict";
// Server-only B06 comparison core. A stage selects an immutable B05 fixture,
// not client-provided actions or hidden engine state.
const {isDeepStrictEqual} = require("node:util");
const {performance} = require("node:perf_hooks");
const {createTeamSession, chooseTeamCpu} = require("./pvpoke_rl_team_native.js");
const STAGES = new Map([
  ["opponent-switch-opening-v1", 0],
  ["opponent-switch-one-fast-v1", 1],
  ["opponent-switch-two-fast-v1", 2],
]);
function switchRounds(stage, selected) {
  if (selected === true && typeof stage === "string") {
    const match = /^opponent-switch-fast-([3-9]|1[0-2])-v1$/.exec(stage);
    if (match) return Number(match[1]);
  }
  return STAGES.get(stage);
}
const ESTIMATED_ASSUMPTIONS = "fixed_fixture_same_seed_same_cpu_policy";
const KO = new Map([["self_ko_win", "wins"], ["simultaneous_ko", "draws"], ["opponent_ko_win", "losses"]]);
const APPROVED_MASTER = "51e2fdfa03995046f45c33211d418d24e37f9f971514cf01ce229c5592b1a776";
const MAX_DECISIONS = 500;
const MAX_TIME_MS = 4000;
const FIXED_SEEDS = [0, 1, 2, 3];
class Uncomputed extends Error {}
function checkedStep(team, left, right) {
  if (!team.observe(0)?.legal_actions.includes(left) || !team.observe(1)?.legal_actions.includes(right)) {
    throw new Uncomputed("illegal_prefix_or_policy");
  }
  return team.step([left, right]);
}

function advanceSwitchPrefix(team, rounds, checkBudget, selected = false) {
  // With the reference fixture both moves take five turns. A selected pair
  // instead advances to a verified common turn with both fast moves available.
  for (let i = 0; i < rounds; i++) {
    checkBudget();
    const step = checkedStep(team, "fast", "fast");
    if (step.terminated || step.truncated) throw new Uncomputed("no_shared_turn");
    if (!selected) {
      for (let j = 0; j < 4; j++) checkedStep(team, "wait", "wait");
      continue;
    }
    let deferred = 0;
    while (![0, 1].every(side => team.observe(side)?.legal_actions.includes("fast"))) {
      if (++deferred > 8) throw new Uncomputed("no_shared_turn");
      checkBudget();
      const wait = checkedStep(team, "wait", "wait");
      if (wait.terminated || wait.truncated) throw new Uncomputed("no_shared_turn");
    }
  }
  const before = team.observe(0);
  if ((!selected || rounds === 0) && before?.turn !== 1 + rounds * 5) throw new Uncomputed("fixture_unavailable");
  return before;
}

function publicPosition(view) {
  const active = view.own.team[view.own.active_slot];
  const known = view.opponent.revealed.find(member => member.species === view.opponent.active_species);
  return {turn:view.turn, hp:active.hp, max_hp:active.max_hp, energy:active.energy_points,
          shields:view.own.shields, opponent_shields:view.opponent.shields,
          opponent_hp_pct:known ? known.hp_bucket_5pct*5 : null};
}

function applySwitch(team, rounds, checkBudget, selected = false, remember = () => {}) {
  const before = advanceSwitchPrefix(team, rounds, checkBudget, selected);
  remember(publicPosition(before));
  const result = checkedStep(team, "wait", "switch_1");
  if (result.terminated || result.truncated || !result.observation?.recent_events.some(
    e => e.kind === "switch" && e.actor === "opponent" && e.turn === before.turn && e.forced === false &&
      e.species === team.observe(1)?.own.team[1].species && team.observe(1)?.own.active_slot === 1
  )) throw new Uncomputed("fixture_unavailable");
  return result;
}

function verifyOpening(team, rounds, checkBudget, selected) {
  let before;
  applySwitch(team, rounds, checkBudget, selected, state => { before = state; });
  const observed = team.observe(0);
  const switches = observed.legal_actions.filter(action => /^switch_[0-2]$/.test(action));
  if (observed.phase !== "turn" || !observed.legal_actions.includes("fast") || !switches.length) {
    throw new Uncomputed("no_legal_choice");
  }
  return {actions: ["fast", ...switches], slot: observed.own.active_slot, turn: observed.turn,
          preview:{before,after:publicPosition(observed)}};
}

function compareFixedSwitch({handoff, gamemasterPath, stage, seeds = FIXED_SEEDS,
  decisionLimit = MAX_DECISIONS, timeLimitMs = MAX_TIME_MS, selected = false} = {}) {
  const rounds = switchRounds(stage, selected);
  if (rounds === undefined || !Array.isArray(seeds) || !seeds.length ||
    seeds.length > 4 || new Set(seeds).size !== seeds.length ||
    !seeds.every(n => Number.isSafeInteger(n) && n >= 0 && n <= 0xffffffff) ||
    !Number.isSafeInteger(decisionLimit) || decisionLimit < 1 || decisionLimit > MAX_DECISIONS ||
    !Number.isSafeInteger(timeLimitMs) || timeLimitMs < 1 || timeLimitMs > MAX_TIME_MS) {
    throw new TypeError("Invalid fixed switch comparison bounds");
  }
  const until = performance.now() + timeLimitMs;
  let options, rows, pairedCompleted = 0;
  const reasons = {};
  const checkBudget = () => {
    if (performance.now() >= until) throw new Uncomputed("time_budget");
  };
  const rollout = (team, first) => {
    let result;
    for (let k = 0; k < decisionLimit; k++) {
      checkBudget();
      const own = team.observe(0), opponent = team.observe(1);
      const left = k === 0 ? first : chooseTeamCpu(own);
      result = checkedStep(team, left, chooseTeamCpu(opponent));
      if (result.terminated || result.truncated) break;
    }
    return result?.terminated && !result.truncated ? KO.get(result.info?.outcome) : undefined;
  };
  for (let i = 0; i < seeds.length; i++) {
    let baseline;
    const start = () => {
      checkBudget();
      const session = createTeamSession(handoff, {gamemasterPath, seed: seeds[i],
        practiceCramorant: true, practiceSwipe: true});
      const fork = verifyOpening(session, rounds, checkBudget, selected);
      if (options && (fork.turn !== options.turn || fork.slot !== options.slot || !isDeepStrictEqual(fork.actions, options.actions))) throw new Uncomputed("different_actions");
      options ??= fork;
      rows ??= options.actions.map(action => ({action, wins: 0, draws: 0, losses: 0}));
      const prefix = session.privateReplay();
      if (prefix.game_data_sha256 !== APPROVED_MASTER || prefix.ruleset_id !== "cp1500-lv50-v1") {
        throw new Uncomputed("version_mismatch");
      }
      if (baseline && !isDeepStrictEqual(prefix, baseline)) throw new Uncomputed("different_prefix");
      baseline ??= prefix;
      return session;
    };
    try {
      const session = start();
      const results = options.actions.map((action, index) => rollout(index === 0 ? session : start(), action));
      if (results.some(result => !result)) throw new Uncomputed("branch_uncomputed");
      pairedCompleted++;
      for (const [i, result] of results.entries()) rows[i][result]++;
    } catch (error) {
      if (!(error instanceof Uncomputed)) throw error;
      const count = error.message === "time_budget" ? seeds.length - i : 1;
      reasons[error.message] = (reasons[error.message] ?? 0) + count;
      if (error.message === "time_budget") break;
    }
  }
  return {status: pairedCompleted ? (pairedCompleted === seeds.length ? "complete" : "partial") : "uncomputed",
    stage, assumptions: selected ? "selected_rosters_same_seed_same_cpu_policy" : ESTIMATED_ASSUMPTIONS, simulated_not_win_probability: true,
    turn: options?.turn ?? null, public_preview:options?.preview ?? null, requested_pairs: seeds.length, completed_pairs: pairedCompleted,
    uncomputed_pairs: seeds.length - pairedCompleted, uncomputed_reasons: reasons,
    // No matchups, private replay, opponent IDs, IVs, moves, or individual seed results leave the core.
    choices: (rows ?? []).map(({action, ...counts}) => ({
      choice: action === "fast" ? "stay_and_fast" : "switch", slot: action === "fast" ? options.slot : Number(action.at(-1)),
      ...(pairedCompleted ? counts : {wins: null, draws: null, losses: null}),
    })),
  };
}
module.exports = {compareFixedSwitch, applySwitch, switchRounds};
