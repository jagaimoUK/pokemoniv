"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");

const adapter = import("../practice/fast-count/battle-count.mjs");
const battle_id = "count-practice-test";
const observation = (recent_events = [], phase = "turn", species = "kingdra") => ({
  schema: "team-3v3-disguise-v1", phase, recent_events,
  own: {active_slot: 0, team: [{species: "altaria"}]},
  opponent: {active_species: species},
});
const frame = (revision, view = observation(), status = "battle") =>
  ({schema: "team-battle-v1", battle_id, revision, status, observation: view});
const choose = {side: "opponent", species: "kingdra", moveId: "DRAGON_BREATH",
  oneTurnMoveIds: ["DRAGON_BREATH", "LICK"]};
const hit = (seq, actor = "opponent", species = "kingdra", move_id = "DRAGON_BREATH") =>
  ({seq, kind: "fast", actor, species, move_id});
const edge = (seq, kind) => ({seq, kind, actor: "self"});
const terminated = rev => frame(rev, null, "terminated");

test("counts selected side only, omits pre-window/replayed hits, and reveals once after KO", async () => {
  const {createBattleCount} = await adapter;
  const oldHit = hit(3);
  const begin = frame(10, observation([oldHit]));
  const run = createBattleCount(begin, choose);
  assert.deepEqual(run.answer(1), {state: "observing"});
  const follow = [oldHit, hit(4), hit(5, "self", "altaria")];
  const observed = frame(11, observation(follow));
  assert.deepEqual(run.ingest(observed), {state: "observing"});
  assert.deepEqual(run.ingest(observed), {state: "observing"});
  assert.deepEqual(run.ingest(begin), {state: "observing"});
  const boundary = [...follow, hit(6), edge(7, "switch"), hit(8)];
  assert.deepEqual(run.ingest(frame(12, observation(boundary, "turn", "charizard"))), {state: "observing"});
  assert.deepEqual(run.answer(2), {state: "observing"});
  assert.deepEqual(run.ingest(terminated(13)), {state: "answer"});
  assert.deepEqual(run.answer(2.5), {state: "answer"});
  assert.deepEqual(run.answer(3), {state: "graded", actual: 2, error: 1, correct: false});
  assert.deepEqual(run.answer(2), {state: "graded"});
});

test("selected self with same move and species on both sides is still unambiguous", async () => {
  const {createBattleCount} = await adapter;
  const run = createBattleCount(frame(0, observation([], "turn", "altaria")),
    {...choose, side: "self", species: "altaria"});
  run.ingest(frame(1, observation([hit(1, "self", "altaria"), hit(2,"opponent","altaria"),
    edge(3, "faint")], "replace", "altaria")));
  run.ingest(terminated(2));
  assert.deepEqual(run.answer(0), {state: "graded", actual: 1, error: -1, correct: false});
});

test("a confirmed zero before shield is not unknown, and a provisional sequence is not a hit", async () => {
  const {createBattleCount} = await adapter;
  const run = createBattleCount(frame(0), choose);
  run.ingest(frame(1, observation([edge(1,"charge_announced")], "shield")));
  run.ingest(frame(2, observation([edge(1,"charged"), hit(2)])));
  run.ingest(terminated(3));
  assert.deepEqual(run.answer(0), {state: "graded", actual: 0, error: 0, correct: true});
});

test("missing snapshot or evicted event makes count unknown, not zero", async () => {
  const {createBattleCount} = await adapter;
  const gap = createBattleCount(frame(0), choose);
  assert.deepEqual(gap.ingest(frame(1, observation([hit(2)]))), {state: "unverified"});
  const skipped = createBattleCount(frame(0), choose);
  assert.deepEqual(skipped.ingest(frame(2)), {state: "unverified"});
  const terminalGap = createBattleCount(frame(0), choose);
  assert.deepEqual(terminalGap.ingest(terminated(1)), {state: "unverified"});
  assert.deepEqual(terminalGap.answer(0), {state: "unverified"});
});

test("same-sequence alteration, unexpected fast move and reselection without switch cannot grade", async () => {
  const {createBattleCount} = await adapter;
  const cases = [
    [frame(1, observation([hit(1)])), frame(2, observation([hit(1, "self", "altaria")]))],
    [frame(1, observation([hit(1, "opponent", "kingdra", "LICK")]))],
    [frame(1, observation([], "turn", "altaria"))],
    [frame(0, observation([hit(1)]))],
  ];
  for (const updates of cases) {
    const run = createBattleCount(frame(0), choose);
    updates.forEach(run.ingest);
    assert.deepEqual(run.current(), {state: "unverified"});
  }
});

test("native public schema is supported without accepting a mid-battle schema change", async () => {
  const {createBattleCount} = await adapter;
  const native = (events = []) => ({...observation(events), schema: "rl-native-3v3-v1"});
  const nativeRun = createBattleCount(frame(0, native()), choose);
  nativeRun.ingest(frame(1, native([hit(1), edge(2, "switch")])));
  nativeRun.ingest(terminated(2));
  assert.deepEqual(nativeRun.answer(1), {state: "graded", actual: 1, error: 0, correct: true});
  const changed = createBattleCount(frame(0, native()), choose);
  assert.deepEqual(changed.ingest(frame(1, observation([hit(1)]))), {state: "unverified"});
});

test("rejects unknown duration and unavailable combatants before starting", async () => {
  const {createBattleCount} = await adapter;
  assert.throws(() => createBattleCount(frame(0), {...choose, moveId: "BUBBLE"}), RangeError);
  assert.throws(() => createBattleCount(frame(0), {...choose, species: "unrevealed"}), RangeError);
  assert.throws(() => createBattleCount(frame(0, observation([], "shield")), choose), RangeError);
});

test("ignores another battle and withholds a result after cancellation or timeout", async () => {
  const {createBattleCount} = await adapter;
  const run = createBattleCount(frame(0), choose);
  assert.deepEqual(run.ingest({...terminated(1), battle_id: "other"}), {state: "observing"});
  run.ingest(frame(1, observation([hit(1),edge(2,"switch")])));
  run.ingest(terminated(2));
  assert.deepEqual(run.cancel(), {state: "cancelled"});
  assert.deepEqual(run.answer(1), {state: "cancelled"});
  const timeout = createBattleCount(frame(0), choose);
  timeout.ingest(frame(1, observation([edge(1,"switch")])));
  assert.deepEqual(timeout.ingest(frame(2,null,"truncated")), {state: "unverified"});
});

test("consumes the real engine's public fast-hit events through boundary and KO", async () => {
  const {createBattleCount} = await adapter;
  const path = require("node:path");
  const [quagsire, clodsire, azumarill, , skarmory, wigglytuff] = require("./fixtures/strategy_rows.json");
  const root = path.resolve(__dirname, "..");
  process.env.PVP_PVPOKE_SOURCE = path.join(root, "vendor/pvpoke");
  const gamemasterPath = path.join(root, "tests/fixtures/strategy_gamemaster.json");
  const {createTeam3v3Session} = require("../pvpoke_team3v3_disguise.js");
  const team = (rows, prefix) => rows.map((row, i) => ({...row,
    combatant_id: prefix + i, roster_clause_id: row.species + i}));
  const engine = createTeam3v3Session({
    schema: "rl-private-3v3-handoff-v1", ruleset_id: "great-open-1500",
    own_team: team([{...quagsire, fast: "WATER_GUN"}, azumarill, wigglytuff], "o"),
    opponent_team: team([azumarill, clodsire, skarmory], "e"),
  }, {gamemasterPath, seed: 45, initial: [[{},{},{}],
    [{hp_points: 20}, {hp_points: 1}, {hp_points: 1}]]});
  const envelope = (revision, response) => frame(revision, response.observation,
    response.terminated ? "terminated" : response.truncated ? "truncated" : "battle");
  const run = createBattleCount(envelope(0, engine.response()), {
    side: "self", species: "quagsire", moveId: "WATER_GUN",
    oneTurnMoveIds: require(gamemasterPath).moves.filter(m => m.turns === 1).map(m => m.moveId),
  });
  let revision = 1;
  const first = engine.step(["fast", "wait"]);
  assert.equal(first.observation.recent_events.filter(e => e.kind === "fast" && e.actor === "self").length, 1);
  run.ingest(envelope(revision, first));
  const second = engine.step(["wait", "switch_1"]);
  assert.ok(second.observation.recent_events.some(e => e.kind === "switch"));
  run.ingest(envelope(++revision, second));
  while (run.current().state === "observing" && revision < 65) {
    const view = engine.response().observation;
    const user = view.legal_actions.includes("fast") ? "fast" : "wait";
    const legal = engine.legalActions(1);
    const other = view.phase === "replace" ? legal.find(a => a.startsWith("switch_")) ?? "wait" : "wait";
    run.ingest(envelope(++revision, engine.step([user, other])));
  }
  assert.equal(engine.response().terminated, true);
  assert.deepEqual(run.answer(1), {state: "graded", actual: 1, error: 0, correct: true});
});
