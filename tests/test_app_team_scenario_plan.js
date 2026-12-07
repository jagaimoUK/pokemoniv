"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const {test} = require("node:test");
process.env.PVP_PVPOKE_SOURCE = path.resolve(__dirname, "../vendor/pvpoke");
const {createTeamSession, chooseTeamCpu} = require("../pvpoke_rl_team_native.js");
const {advance} = require("../pvpoke_team_practice_review.js");
const {analyzePracticeScenarios} = require("../pvpoke_team_battle_scenario_plan.js");
const rows = require("./fixtures/strategy_rows.json");
const gamemasterPath = path.join(__dirname, "fixtures", "strategy_gamemaster.json");

function completedFight() {
  const pick = (slots, side) => slots.map(i => ({...rows[i], combatant_id: side + i, roster_clause_id: rows[i].species}));
  const handoff = {schema: "rl-private-3v3-handoff-v1", ruleset_id: "great-league-v1",
    own_team: pick([0, 1, 4], "own"), opponent_team: pick([2, 3, 5], "synthetic-confidential-opponent")};
  const seed = 0, session = createTeamSession(handoff, {seed, gamemasterPath});
  const ownActions = [], views = [];
  let out = session.response();
  while (ownActions.length < 900 && out.observation) {
    views.push(out.observation);
    const a = chooseTeamCpu(out.observation);
    ownActions.push(a);
    out = advance(session, a);
  }
  assert.equal(out.terminated, true);
  return {views, settings: {handoff, seed, gamemasterPath, ownActions, expected: out.info,
    decisionIndex: 0, includeHadFullSetup: true, budgetMs: 4500}};
}

test("native replay derives separate bounded timelines for modeled responses", () => {
  const {views, settings} = completedFight();
  const r = analyzePracticeScenarios(settings);
  assert.equal(r.status, "sampled");
  assert.equal(r.global_optimum, false);
  assert.equal(r.information, "includes_hidden_setup_for_hypothetical_only");
  assert.equal(r.actual.outcome, settings.expected.outcome);
  assert.deepEqual(r.patterns.map(m => m.id), ["current_cpu", "shield_conserving"]);
  assert.notEqual(r.patterns[0].best_tested.timeline[0].action, r.patterns[1].best_tested.timeline[0].action);
  for (const m of r.patterns) {
    assert(m.evaluated > 0 && m.attempted <= 12);
    assert(m.best_tested.timeline.length <= 6 && m.best_tested.timeline.length > 1);
    assert(m.best_tested.total_inputs >= m.best_tested.shown_inputs);
    assert(views[0].legal_actions.includes(m.best_tested.timeline[0].action));
    assert(m.best_tested.timeline.every((step, n, all) => !n || step.turn >= all[n - 1].turn));
    assert(m.same_policy_reference);
  }
  assert(r.native_steps <= 12000);
  const txt = JSON.stringify(r);
  assert(!txt.includes("synthetic-confidential-opponent"));
  for (const row of settings.handoff.opponent_team) assert(!txt.includes(row.species));
});
test("optional private study is off by default and requires reproducible KO", () => {
  assert.equal(analyzePracticeScenarios({}).status, "disabled");
  const {views, settings} = completedFight();
  assert.equal(analyzePracticeScenarios({...settings,
    expected: {...settings.expected, turns: settings.expected.turns + 1}}).status, "unverified");
  assert.equal(analyzePracticeScenarios({...settings, ownActions: ["not_legal"]}).status, "unverified");
  const forced = views.findIndex(v => v.legal_actions.length === 1);
  assert(forced >= 0);
  assert.equal(analyzePracticeScenarios({...settings, decisionIndex: forced}).status, "no_choice");
  assert.throws(() => analyzePracticeScenarios({...settings, budgetMs: 4501}), /budget/);
});
test("shield response analysis starts at the historical prompt with legal own inputs", () => {
  const {views, settings} = completedFight();
  const decisionIndex = views.findIndex(v => v.phase === "shield" && v.legal_actions.includes("shield_yes"));
  assert(decisionIndex > 0);
  const r = analyzePracticeScenarios({...settings, decisionIndex});
  assert.equal(r.decision.phase, "shield");
  assert.equal(r.decision.index, decisionIndex);
  for (const m of r.patterns) {
    assert(views[decisionIndex].legal_actions.includes(m.best_tested.timeline[0].action));
    assert.equal(m.best_tested.timeline[0].turn, views[decisionIndex].turn);
  }
});
