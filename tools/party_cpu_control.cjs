"use strict";

// Compare the two CPU policies on one Native engine and one approved snapshot.
// Run from this checkout with: node tools/party_cpu_control.cjs
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const {createHash} = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const {performance} = require("node:perf_hooks");

const root = path.resolve(__dirname, "..");
process.env.PVP_PVPOKE_SOURCE = path.join(root, "vendor", "pvpoke");
const {chooseTeamCpu} = require("../pvpoke_rl_team_native.js");
const {createTeamSession} = require("../pvpoke_party_native.js");
const {createPartyCpu, PARTY_CPU_VERSION} = require("../pvpoke_party_cpu.js");
const {intentAction} = require("../pvpoke_party_continuity.js");

const SEEDS = [17, 73, 131];
const PAIRS_PER_SEED = 12;
const DECISION_LIMIT = 300;
const BATTLE_CLOCK_MS = 240000;
const CONFIGURATIONS = {
  legacy_legacy: [false, false],
  legacy_new: [false, true],
  new_legacy: [true, false],
  new_new: [true, true],
};
const RESPONSE_POLICIES = ["hold", "save_shield", "farm", "stay", "catch"];
const CONDITIONS = {
  standard: {intents: ["standard", "standard"], reverse: [false, false]},
  own_bench_reversed: {intents: ["standard", "standard"], reverse: [true, false]},
  foe_bench_reversed: {intents: ["standard", "standard"], reverse: [false, true]},
  both_benches_reversed: {intents: ["standard", "standard"], reverse: [true, true]},
};
for (const policy of RESPONSE_POLICIES) {
  CONDITIONS["own_" + policy] = {intents: [policy, "standard"], reverse: [false, false]};
  CONDITIONS["foe_" + policy] = {intents: ["standard", policy], reverse: [false, false]};
}
const TERMINAL = {self_ko_win: "win", opponent_ko_win: "loss", simultaneous_ko: "draw"};
const SCORE = {win: 2, draw: 1, loss: 0};

function fixtures() {
  const code = [
    "from pathlib import Path",
    "import json, sys",
    "sys.path.insert(0, str(Path('tools').resolve()))",
    "from party_reliability_check import SPLITS",
    "from tools import party_quality_experiment as fixture",
    "from pvpoke_team_battle import prepared_card, RULESET",
    "master, species, catalog, cpms = fixture.load_game()",
    "rows = fixture.PartyBuilder._normalize(fixture.cards()[:20], catalog, species, cpms, fixture.engine, 'synthetic_cpu_control')",
    "assert len(rows) == 20",
    "print(json.dumps(dict(cards=[prepared_card(row) for row in rows],",
    "  game=str(fixture.SEED / 'gamemaster.json'), ruleset=RULESET,",
    "  exclusions=[(list(own), list(foe)) for own, foe in SPLITS])))",
  ].join("\n");
  return JSON.parse(execFileSync("python", ["-B", "-c", code], {cwd: root, encoding: "utf8"}));
}

function scenarios(exclusions, cards) {
  const result = [];
  const memberships = new Set();
  const prohibited = exclusions.map(pair => pair.map(team => new Set(team)));
  const within = (team, pool) => team.every(i => pool.has(i));
  const overlapsReview = (own, foe) => prohibited.some(([a, b]) =>
    (within(own, a) && within(foe, b)) || (within(foe, a) && within(own, b)));
  for (const seed of SEEDS) {
    let sampleState = seed;
    function next(max) {
      sampleState = (Math.imul(1664525, sampleState) + 1013904223) >>> 0;
      return Math.floor(sampleState * max / 0x100000000);
    }
    let selected = 0;
    for (let attempt = 0; selected < PAIRS_PER_SEED && attempt < 1000; attempt++) {
      const deck = cards.map((_, i) => i);
      for (let n = deck.length - 1; n > 0; n--) {
        const i = next(n + 1);
        [deck[n], deck[i]] = [deck[i], deck[n]];
      }
      const a = deck.slice(0, 3), b = deck.slice(3, 6);
      if (new Set(deck.slice(0, 6).map(i => cards[i].roster_clause_id)).size !== 6 ||
          overlapsReview(a, b)) continue;
      // Neither team membership pairing, nor any of its bench permutations, is reused.
      const key = [a, b].map(team => team.slice().sort((x, y) => x - y).join(",")).sort().join("/");
      if (memberships.has(key)) continue;
      memberships.add(key);
      result.push({seed, own: a, foe: b}, {seed, own: b, foe: a});
      selected++;
    }
    assert.equal(selected, PAIRS_PER_SEED);
  }
  return result;
}

function simulate(input, scenario, policies, condition) {
  const start = performance.now();
  const pick = (order, reverse) =>
    (reverse ? [order[0], order[2], order[1]] : order).map(i => input.cards[i]);
  const own = pick(scenario.own, condition.reverse[0]);
  const foe = pick(scenario.foe, condition.reverse[1]);

  let outcome = "decision_limit", decisions = 0, actionsChecked = 0, illegal = 0;
  let elapsedMs = 0;
  const responseUsed = [false, false];
  const cpuMs = [0, 0];
  let error;
  try {
    const match = createTeamSession({
      schema: "rl-private-3v3-handoff-v1", ruleset_id: input.ruleset, own_team: own, opponent_team: foe,
    }, {
      gamemasterPath: input.game, seed: scenario.seed, partyComparison: true,
      practiceCramorant: true, practiceSwipe: true, shields: [2, 2],
    });
    const cpu = policies.map(improved => improved ? createPartyCpu() : chooseTeamCpu);
    let state = match.response();
    function actionFor(view, side) {
      const before = performance.now();
      const standard = cpu[side](view);
      const policy = condition.intents[side];
      const action = policy === "standard" ? standard : intentAction(view, policy, responseUsed[side], standard);
      cpuMs[side] += performance.now() - before;
      if (action !== standard) responseUsed[side] = true;
      actionsChecked++;
      if (!view.legal_actions.includes(action)) {
        illegal++;
        throw new Error("CPU selected an unavailable action");
      }
      return action;
    }
    while (!state.info.outcome && decisions < DECISION_LIMIT) {
      const actions = [actionFor(state.observation, 0), actionFor(match.observe(1), 1)];
      state = match.step(actions);
      decisions++;
    }
    elapsedMs = state.info.elapsed_ms;
    if (state.info.outcome === "timeout") {
      outcome = elapsedMs === BATTLE_CLOCK_MS ? "battle_clock" : "turn_limit";
    } else if (state.info.outcome) {
      outcome = TERMINAL[state.info.outcome] ?? state.info.outcome;
    }
  } catch (err) {
    outcome = illegal ? "illegal_action" : "engine_error";
    error = err.message;
  }
  return {outcome, decisions, actionsChecked, illegal, elapsedMs, responseUsed,
          cpuMs, wallMs: performance.now() - start, ...(error ? {error} : {})};
}

function histogram(values) {
  const counts = {};
  for (const value of values) counts[value] = (counts[value] ?? 0) + 1;
  return counts;
}

const rounded = n => Math.round(n * 1000) / 1000;
const completed = row => Object.hasOwn(SCORE, row.outcome);
function summarize(rows) {
  const wall = rows.map(row => row.wallMs).sort((a, b) => a - b);
  const rank = percentile => wall[Math.ceil(rows.length * percentile) - 1];
  return {
    requested: rows.length,
    completed: rows.filter(completed).length,
    outcomes: histogram(rows.map(row => row.outcome)),
    errors: histogram(rows.filter(row => row.error).map(row => row.error)),
    decisions: rows.reduce((n, row) => n + row.decisions, 0),
    actions_checked: rows.reduce((n, row) => n + row.actionsChecked, 0),
    illegal_actions: rows.reduce((n, row) => n + row.illegal, 0),
    opponent_responses_used: rows.filter(row => row.responseUsed[1]).length,
    own_responses_used: rows.filter(row => row.responseUsed[0]).length,
    policy_cpu_ms: [0, 1].map(i => rounded(rows.reduce((n, row) => n + row.cpuMs[i], 0))),
    median_ms: rounded(rank(0.5)),
    p95_ms: rounded(rank(0.95)),
    total_ms: rounded(wall.reduce((a, b) => a + b, 0)),
  };
}

function compare(before, after) {
  assert.equal(before.length, after.length);
  const pairs = before.map((row, i) => [row, after[i]]);
  const common = pairs.filter(([a, b]) => completed(a) && completed(b));
  function winDifference(upper) {
    const wins = (row, fallback) => completed(row) ? Number(row.outcome === "win") : fallback;
    return pairs.reduce((n, [a, b]) => n + (a === b ? 0 : wins(b, upper) - wins(a, 1 - upper)), 0);
  }
  return {
    requested: pairs.length,
    common_completed: common.length,
    common_before_wins: common.filter(([a]) => a.outcome === "win").length,
    common_after_wins: common.filter(([, b]) => b.outcome === "win").length,
    improved: common.filter(([a, b]) => SCORE[b.outcome] > SCORE[a.outcome]).length,
    worsened: common.filter(([a, b]) => SCORE[b.outcome] < SCORE[a.outcome]).length,
    changed_including_uncomputed: pairs.filter(([a, b]) => a.outcome !== b.outcome).length,
    win_difference_bounds: [winDifference(0), winDifference(1)],
    transitions: histogram(pairs.map(([a, b]) => a.outcome + "/" + b.outcome)),
  };
}

const hash = file => createHash("sha256").update(fs.readFileSync(file)).digest("hex");
function main() {
  const sources = ["pvpoke_rl_team_native.js", "pvpoke_party_native.js", "pvpoke_party_cpu.js", "pvpoke_party_continuity.js",
    "tools/party_quality_experiment.py", "tools/party_reliability_check.py", "tests/fixtures/strategy_rows.json"];
  const sourceHashes = () => Object.fromEntries(sources.map(name => [name, hash(path.join(root, name))]));
  const fingerprint = sourceHashes();
  const input = fixtures();
  const orders = scenarios(input.exclusions, input.cards);
  const iterations = {};
  const started = performance.now();
  for (const [conditionName, condition] of Object.entries(CONDITIONS)) {
    iterations[conditionName] = Object.fromEntries(Object.entries(CONFIGURATIONS).map(([name, policies]) =>
      [name, orders.map(scenario => simulate(input, scenario, policies, condition))]));
  }
  const comparisons = Object.fromEntries(Object.entries(iterations).map(([condition, rows]) =>
    [condition, {
      configurations: Object.fromEntries(Object.entries(rows).map(([name, values]) => [name, summarize(values)])),
      changing_own_against_legacy: compare(rows.legacy_legacy, rows.new_legacy),
      changing_own_against_new: compare(rows.legacy_new, rows.new_new),
      changing_foe_against_legacy: compare(rows.legacy_legacy, rows.legacy_new),
      changing_foe_against_new: compare(rows.new_legacy, rows.new_new),
      changing_both: compare(rows.legacy_legacy, rows.new_new),
    }]));
  const changes_from_standard = {};
  for (const [condition, rows] of Object.entries(iterations)) {
    if (condition === "standard") continue;
    changes_from_standard[condition] = Object.fromEntries(Object.entries(rows).map(
      ([name, values]) => [name, compare(iterations.standard[name], values)]));
  }
  const standard_by_seed = {};
  for (const seed of SEEDS) {
    const standard = Object.fromEntries(Object.entries(iterations.standard).map(([name, rows]) =>
      [name, rows.filter((_, i) => orders[i].seed === seed)]));
    standard_by_seed[seed] = {
      changing_own_against_legacy: compare(standard.legacy_legacy, standard.new_legacy),
      changing_own_against_new: compare(standard.legacy_new, standard.new_new),
    };
  }
  assert.deepEqual(sourceHashes(), fingerprint, "CPU, engine, or fixture source changed during the run");
  const counts = Object.values(iterations).flatMap(row => Object.values(row).flat());
  const report = {
    seed_list: SEEDS,
    fixture_indices: "0-19",
    plan: "36 distinct membership pairings with both side orientations, disjoint from the held-out lineup pools",
    party_comparison: true,
    decision_limit: DECISION_LIMIT,
    cpu_version: PARTY_CPU_VERSION,
    node_version: process.version,
    games: counts.length,
    total_ms: rounded(performance.now() - started),
    overall: summarize(counts),
    snapshot: hash(input.game),
    sources: fingerprint,
    orders, comparisons, changes_from_standard, standard_by_seed,
  };
  console.log(JSON.stringify(report, null, 2));
  if (counts.some(row => row.illegal || row.error || row.outcome === "unsupported")) process.exitCode = 1;
}

main();
