"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const path = require("node:path");
const {spawnSync} = require("node:child_process");
process.env.PVP_PVPOKE_SOURCE = path.resolve(__dirname, "../vendor/pvpoke");
const {createTeamSession, chooseTeamCpu} = require("../pvpoke_rl_team_native.js");
const {createPracticeCpu, PRACTICE_CPU_VERSION} = require("../pvpoke_practice_cpu.js");
const {createPracticeSession, advance} = require("../pvpoke_practice_review.js");
const rows = require("./fixtures/strategy_rows.json");
const master = path.resolve(__dirname, "fixtures/strategy_gamemaster.json");
const wrap = team => team.map(i => {
  const p = typeof i === "number" ? rows[i] : i;
  return {...p, combatant_id: "test-" + p.species, roster_clause_id: p.species};
});
const swap = r => ({...r, charged1: r.charged2, charged2: r.charged1});
function handoff(own = [0,1,4], opponent = [2,3,5]) {
  return {schema:"rl-private-3v3-handoff-v1", ruleset_id:"cp1500-lv50-v1",
    own_team: wrap(own), opponent_team: wrap(opponent)};
}
function game(options = {}, own, opponent) {
  return createTeamSession(handoff(own, opponent), {gamemasterPath: master, seed:31, ...options});
}
function act(v, cpu = createPracticeCpu()) {
  const action = cpu(v);
  assert.ok(v.legal_actions.includes(action));
  const own = v.own.team[v.own.active_slot];
  return action.startsWith("charge_") ? own.charged_moves[Number(action.at(-1))].move_id : action;
}

test("native choices are legal, slot independent, and include banking, coverage and switching", () => {
  for (const lead of [rows[0], swap(rows[0])]) {
    const pick = (energy_points, hp_points, target = {}) => act(game({
      shields:[0,0], initial:[[{energy_points,hp_points}], [target]]}, [lead,1,4], [3,2,5]).observe());
    assert.equal(pick(100,65), "STONE_EDGE");
    assert.equal(pick(100,65,{hp_points:20}), "AQUA_TAIL");
    assert.equal(pick(40,80), "fast");
    assert.equal(pick(40,2), "AQUA_TAIL");
    assert.equal(pick(0,100), "switch_2");
  }
});

test("same active HP and public prompt, different shield value for different successors", () => {
  for (const [bench, expected] of [[[1,4],"shield_no"], [[3,5],"shield_yes"]]) {
    const t = game({shields:[1,0],initial:[[{hp_points:55}],[{energy_points:100}]]},
      [0,...bench], [3,2,5]);
    const v = t.step(["fast","charge_0"]).observation;
    assert.equal(v.phase,"shield");
    assert.equal(chooseTeamCpu(v),"shield_yes");
    assert.equal(act(v), expected);
    assert.deepEqual(v.opponent.revealed[0].seen_moves, []);
  }
});

test("hidden energy, IVs, moves, bench, and actual incoming choice cannot steer the observer", () => {
  const other = {...swap(rows[2]),level:43,atk:4,def:15,hp:13,cp:1499};
  const worlds = [[2,3,5],[other,1,4]].map((enemy, i) =>
    game({initial:[[],[{energy_points:i ? 63 : 100}]]}, [0,1,4], enemy));
  const cpu = worlds.map(() => createPracticeCpu());
  for (let i = 0; i < 2; i++) {
    const views = worlds.map(s => s.observe());
    assert.deepEqual(views[0],views[1]);
    assert.equal(act(views[0],cpu[0]),act(views[1],cpu[1]));
    if (!i) for (const t of worlds) t.step(["fast", "charge_0"]);
  }
  assert.deepEqual(worlds.map(t => t.step(["shield_no","wait"]).observation.opponent.revealed[0].seen_moves),
    [["ICE_BEAM"], ["PLAY_ROUGH"]]);
});

test("both native sides obey lock, cooldown, replacement, simultaneous charges and truncation", () => {
  const t = game({initial:[[{energy_points:100}],[{energy_points:100}]]});
  const cpus = [createPracticeCpu(), createPracticeCpu()];
  let r = t.step(["charge_0", "charge_0"]);
  const phases = new Set();
  while (r.observation) {
    phases.add(r.observation.phase);
    const actions = cpus.map((cpu,i) => {
      const v = t.observe(i), a = cpu(v);
      assert.ok(v.legal_actions.includes(a));
      if (v.phase === "turn" && v.own.switch_timer_ms > 500) assert.ok(!a.startsWith("switch_"));
      return a;
    });
    r = t.step(actions);
  }
  assert.ok(phases.has("shield") && phases.has("replace"));
  assert.ok(r.terminated || r.truncated);
  const short = game({horizon:1});
  assert.equal(advance({...short,decide:createPracticeCpu()}, "fast").truncated,true);
});

function runWorker(commands, cpu_version = PRACTICE_CPU_VERSION) {
  const input = commands.map(c => JSON.stringify({...c, cpu_version})).join("\n") + "\n";
  const proc = spawnSync(process.execPath, [path.resolve(__dirname, "../pvpoke_practice_worker.js")],
    {input, encoding:"utf8", maxBuffer:8*1024*1024, timeout:15000});
  assert.ifError(proc.error);
  return {status:proc.status, replies:proc.stdout.trim().split("\n").map(line => JSON.parse(line))};
}

test("ordinary worker resets chooser history, matches native steps, and reviews the versioned episode", () => {
  const base = {gamemaster_path:master, handoff:handoff(), seed:31, web_ui:true};
  const reset = {op:"team_reset", ...base, horizon:500};
  const team = createPracticeSession(base.handoff,
    {gamemasterPath:master, seed:base.seed, practiceSwipe:true, practiceCramorant:true});
  const actions = [], views = [];
  let r = team.response();
  while (r.observation) {
    views.push(r.observation);
    const action = chooseTeamCpu(r.observation);
    actions.push(action);
    r = advance(team,action);
  }
  assert.equal(r.terminated,true);
  const sequence = [reset,...actions.map(action => ({op:"team_step",action})),{op:"team_replay"}];
  const {status,replies} = runWorker([...sequence,...sequence,
    {...base,op:"team_review",actions,expected:r.info},{op:"close"}]);
  assert.equal(status,0);
  assert.deepEqual(replies.slice(0,sequence.length),replies.slice(sequence.length,-2));
  assert.deepEqual(replies.slice(0,views.length).map(x=>x.result.observation),views);
  const replay = replies[sequence.length-1].replay;
  assert.equal(replay.cpu_version,PRACTICE_CPU_VERSION);
  assert.deepEqual(replay.decisions,team.privateReplay().decisions);
  assert.equal(replies.at(-2).review.status,"complete");
  assert.deepEqual(runWorker([reset],"unknown").replies,[{ok:false,error:"invalid_or_unsupported_request"}]);
  const {analyzePracticeScenarios} = require("../pvpoke_team_battle_scenario_plan.js");
  const report = analyzePracticeScenarios({handoff:base.handoff,gamemasterPath:master,seed:base.seed,
    ownActions:actions,decisionIndex:actions.findIndex(a=>a.startsWith("shield_")),expected:r.info,
    includeHadFullSetup:true,practiceCramorant:true,cpuVersion:PRACTICE_CPU_VERSION});
  assert.equal(report.actual.outcome,r.info.outcome);
  assert.equal(report.patterns[0].shield_assumption,PRACTICE_CPU_VERSION);
});
