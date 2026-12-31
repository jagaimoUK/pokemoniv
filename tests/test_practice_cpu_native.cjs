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
  const cpu = worlds.map((_,i) => createPracticeCpu((i ? rows.slice().reverse() : rows).map(p=>p.species)));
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
  const input = commands.map(c => JSON.stringify({cpu_version, ...c})).join("\n") + "\n";
  const proc = spawnSync(process.execPath, [path.resolve(__dirname, "../pvpoke_practice_worker.js")],
    {input, encoding:"utf8", maxBuffer:8*1024*1024, timeout:15000});
  assert.ifError(proc.error);
  return {status:proc.status, replies:proc.stdout.trim().split("\n").map(line => JSON.parse(line))};
}

test("ordinary worker resets chooser history, matches native steps, and reviews the versioned episode", () => {
  const base = {gamemaster_path:master, handoff:handoff(), seed:31, web_ui:true, public_species:rows.map(r=>r.species)};
  const reset = {op:"team_reset", ...base, horizon:500};
  const team = createPracticeSession(base.handoff,
    {gamemasterPath:master, publicSpecies:base.public_species, seed:base.seed, practiceSwipe:true, practiceCramorant:true});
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
  assert.deepEqual(replay.public_species,base.public_species);
  assert.equal(runWorker([{...reset,public_species:undefined}]).status,1);
  assert.deepEqual(replay.decisions,team.privateReplay().decisions);
  assert.equal(replies.at(-2).review.status,"complete");
  assert.deepEqual(runWorker([reset],"unknown").replies,[{ok:false,error:"invalid_or_unsupported_request"}]);
  const {analyzePracticeScenarios} = require("../pvpoke_team_battle_scenario_plan.js");
  const report = analyzePracticeScenarios({handoff:base.handoff,gamemasterPath:master,seed:base.seed,
    ownActions:actions,decisionIndex:actions.findIndex(a=>a.startsWith("shield_")),expected:r.info,
    includeHadFullSetup:true,practiceCramorant:true,cpuVersion:PRACTICE_CPU_VERSION,publicSpecies:base.public_species});
  assert.equal(report.actual.outcome,r.info.outcome);
  assert.equal(report.patterns[0].shield_assumption,PRACTICE_CPU_VERSION);
});

test("shared shield buys a reachable action, not just one more HP", () => {
  // Replay the v1 prefix from full health (commit 364ef6b). Earlier v2
  // choices can change the matchup before the prompt under test.
  const actions = ["wait","fast","charge_0","charge_1","switch_0","switch_1","switch_2","shield_yes","shield_no"];
  const prefix = {
    84: "101010101017010300101010180101030510101801010101010180102001010101010101010801010204101010102",
    47: "1010101010180102061001001801001002001008010010010010",
  };
  function play(teams, seed, turn, forced) {
    const t = game({seed,practiceCramorant:true,practiceSwipe:true}, ...teams);
    const choose = createPracticeCpu(rows.map(r => r.species));
    let r = t.response(), picked, index = 0;
    while (r.observation) {
      const v = t.observe(1);
      let a = choose(v);
      if (index < prefix[turn].length) a = actions[prefix[turn][index++]];
      else if (!picked && v.turn === turn && v.legal_actions.includes("shield_yes")) {
        const active = v.own.team[v.own.active_slot];
        assert.deepEqual([active.hp, active.energy_points], turn === 84 ? [10,8] : [27,44]);
        picked = a;
        a = forced ?? picked;
      }
      r = t.step([chooseTeamCpu(r.observation), a]);
    }
    return [picked, r.info.outcome];
  }
  const spent = [[3,5,0],[0,4,1]], ready = [[3,2,0],[1,3,2]];
  assert.deepEqual(play(spent,0,84), ["shield_no","opponent_ko_win"]);
  assert.equal(play(spent,0,84,"shield_yes")[1], "self_ko_win");
  assert.deepEqual(play(ready,31,47), ["shield_yes","opponent_ko_win"]);
  assert.equal(play(ready,31,47,"shield_no")[1], "self_ko_win");
});

test("resolved, guaranteed defense drop lets the cheaper move finish", () => {
  const t = game({shields:[0,0], initial:[[{energy_points:55}],[{hp_points:38,energy_points:55}]]},
    [0,1,2],[4,3,5]);
  const cpu = createPracticeCpu();
  t.step(["wait","charge_1"]);
  cpu(t.observe());
  t.step(["wait","wait"]);
  const v = t.observe();
  assert.equal(act(v,cpu),"AQUA_TAIL");
  t.step([cpu(v),"fast"]);
  const [ours, enemy] = t.privateReplay().state.sides;
  assert.equal(ours.team[0].energy_points,20);
  assert.equal(enemy.team[0].hp,0);
});

test("public preview narrows 10 to 4 to 1 and counts a returning opponent only once", () => {
  const {createForecast} = require("../pvpoke_practice_forecast.js");
  const {createPublicEvaluator} = require("../pvpoke_party_cpu.js");
  const t = game();
  const roster = rows.map(r => r.species);
  const tracker = createForecast(roster,createPublicEvaluator());
  const v = t.observe();
  assert.equal(tracker.outlook(v).branches.length,10);
  const changed = t.step(["wait","switch_1"]).observation;
  tracker.observe(changed);
  const forecast = tracker.outlook(changed);
  assert.equal(forecast.lockMs,45000);
  assert.equal(forecast.response(changed.own.team[1],1000,-.2),0);
  const later = {...changed, elapsed_ms: changed.elapsed_ms + 45000};
  tracker.observe(later);
  assert.equal(tracker.outlook(later).lockMs,0);
  const response = elapsed => tracker.outlook({...changed,elapsed_ms: changed.elapsed_ms+elapsed})
    .response(changed.own.team[1],45000,-.5);
  assert.ok(response(45000) < 0);
  // The same revealed switch expires ten seconds sooner after a charge.
  assert.equal(forecast.response(changed.own.team[1],40000,-.5),0);
  assert.ok(forecast.response(changed.own.team[1],40000,-.5,10000)<0);
  assert.equal(forecast.response(changed.own.team[1],45000,-.5,10000),response(10000));
  assert.ok(response(22500) > response(45000));
  const open = tracker.outlook(later);
  const score = tempo => open.response(changed.own.team[1],45000,tempo);
  assert.ok(score(-.2) < score(0) && score(0) < score(.2));
  const forcedEntry = structuredClone(changed);
  for (const e of forcedEntry.recent_events) if (e.kind === "switch") e.forced=true;
  const other = createForecast(roster,createPublicEvaluator());
  other.observe(forcedEntry);
  assert.equal(other.outlook(forcedEntry).lockMs,0);
  const locked = forecast.branches;
  assert.equal(locked.length,4);
  assert.ok(locked.every(pair => pair.includes(rows[2].species)));
  const forced = structuredClone(changed);
  forced.opponent.revealed.push({species:rows[5].species,seen_moves:[],fainted:true,hp_bucket_5pct:0});
  assert.deepEqual(tracker.outlook(forced).branches,[[rows[2].species]]);
  assert.throws(() => createForecast([rows[1]],createPublicEvaluator()),/Invalid public/);
});

test("a charge can unlock a later pivot, never a switch on the original decision", () => {
  for (const [timer, unlocked] of [[11000,false],[10500,true]]) {
    const cpu = createPracticeCpu(rows.map(r=>r.species));
    const t = game({initial:[[{},{energy_points:100}],[]]},[1,0,4],[3,2,5]);
    let v = t.step(["switch_1","wait"]).observation;
    while (v.own.switch_timer_ms > timer) v=t.step(["wait","wait"]).observation;
    assert.equal(v.own.switch_timer_ms,timer);
    assert.ok(!v.legal_actions.some(a=>a.startsWith("switch_")));
    assert.ok(!act(v,cpu).startsWith("switch_"));
    v=t.step(["charge_0","wait"]).observation;
    assert.equal(act(v,cpu),"wait");
    v=t.step(["wait","shield_yes"]).observation;
    assert.equal(v.own.switch_timer_ms,timer-10000);
    assert.equal(v.legal_actions.includes("switch_2"),unlocked);
    act(v,cpu);
  }
  const lone=game({initial:[[{energy_points:100}],[]]}).observe();
  lone.own.team.slice(1).forEach(m=>{m.hp=0;});
  lone.legal_actions=lone.legal_actions.filter(a=>!a.startsWith("switch_"));
  assert.ok(!act(lone).startsWith("switch_"));
});

test("only guaranteed stages that survive a switch add future value", () => {
  const {createForecast} = require("../pvpoke_practice_forecast.js");
  const {createPublicEvaluator} = require("../pvpoke_party_cpu.js");
  const tracker = createForecast(rows.map(r=>r.species),createPublicEvaluator());
  const v = game().observe();
  tracker.observe(v);
  const score = tracker.outlook(v).stageValue;
  assert.ok(score("BUBBLE_BEAM",10500,1,true)>0);
  assert.equal(score("BUBBLE_BEAM",10500,0,true),0);
  assert.equal(score("MOONBLAST",10500,1,false),0);
  assert.ok(score("BRAVE_BIRD",10500,1,false)<0);
  assert.equal(score("BRAVE_BIRD",10500,1,true),0);
  v.own.team[0].buffs=[0,-4];
  assert.equal(tracker.outlook(v).stageValue("BRAVE_BIRD",10500,1,false),0);
  const event={kind:"charged",species:v.own.team[0].species,move_id:"BUBBLE_BEAM",actor:"self"};
  v.recent_events = [1,2,3,4].map(seq=>({...event,seq}));
  tracker.observe(v);
  assert.equal(tracker.outlook(v).stageValue("BUBBLE_BEAM",10500,1,false),0);
});

test("public counters deduplicate events, reset on switch and ignore chance-only stages", () => {
  const {createForecast} = require("../pvpoke_practice_forecast.js");
  const {createPublicEvaluator} = require("../pvpoke_party_cpu.js");
  const t = game({},[0,1,2],[4,3,5]);
  const tracker = createForecast([],createPublicEvaluator());
  const v = t.observe(), initial = tracker.observe(v);
  const event = {seq:1,actor:"opponent",species:"skarmory",kind:"charged",move_id:"BRAVE_BIRD"};
  v.recent_events.push(event);
  const reduced = tracker.observe(v);
  assert.ok(reduced.defense < initial.defense);
  assert.equal(tracker.observe(v).defense,reduced.defense);
  v.recent_events.push({...event,seq:2,kind:"switch",species:"fearow"},
    {...event,seq:3,kind:"switch"},{...event,seq:4,move_id:"NIGHT_SLASH"});
  const restored = tracker.observe(v);
  assert.equal(restored.defense,initial.defense);
  assert.equal(restored.attack,initial.attack);
  v.recent_events.push({...event,seq:5,kind:"fast",move_id:"STEEL_WING"});
  const counted = tracker.observe(v).energy;
  assert.ok(counted > 0);
  assert.equal(tracker.observe(v).energy,counted);
});

test("energy count stays pre-spend until the native charge resolves, then pays once", () => {
  const {createForecast} = require("../pvpoke_practice_forecast.js");
  const {createPublicEvaluator} = require("../pvpoke_party_cpu.js");
  const t = game({},[2,1,4],[0,3,5]);
  const tracker = createForecast([],createPublicEvaluator());
  const read = () => tracker.observe(t.observe()).energy;
  assert.equal(read(),0);
  for (let i=0; i<20 && !t.observe(1).legal_actions.includes("charge_0"); i++) {
    t.step(["wait", t.observe(1).legal_actions.includes("fast") ? "fast" : "wait"]);
    read();
  }
  const before = read();
  const cost = t.observe(1).own.team[0].charged_moves[0].energy_cost;
  assert.ok(before >= cost);
  t.step(["wait","charge_0"]);
  assert.equal(t.observe().phase,"shield");
  assert.equal(read(),before);
  t.step(["shield_yes","wait"]);
  assert.equal(read(),before-cost);
  assert.equal(read(),before-cost);
});

test("v2 remains replayable, and an active worker cannot relabel a v2 episode", () => {
  const old = "practice-public-v2";
  assert.equal(PRACTICE_CPU_VERSION, "practice-public-v3");
  const reset = {op:"team_reset",gamemaster_path:master,handoff:handoff(),seed:31,
    public_species:rows.map(r=>r.species),web_ui:true};
  const {status,replies} = runWorker([reset,{op:"team_step",action:"fast"},{op:"team_replay"}],old);
  assert.equal(status,0);
  assert.equal(replies[2].replay.cpu_version,old);
  const mixed = runWorker([reset, {op:"team_replay",cpu_version:PRACTICE_CPU_VERSION}],old);
  assert.equal(mixed.status,1);
  assert.deepEqual(mixed.replies.map(r=>r.ok),[true,false]);
  assert.throws(()=>createPracticeCpu([], "unknown"),/Invalid CPU version/);
});

test("same public race, preserving the last shield differs from spending a spare", () => {
  for (const count of [1,2]) {
    const t = game({shields:[count,1], initial:[[{energy_points:50}],[]]}, [2,1,5], [3,0,1]);
    const preview = rows.map(r=>r.species);
    const old = createPracticeCpu(preview,"practice-public-v2");
    const current = createPracticeCpu(preview);
    for (let turn=1; turn<=10; turn++) {
      const v = t.observe();
      old(v);
      current(v);
      t.step(["wait",t.observe(1).legal_actions.includes("fast") ? "fast" : "wait"]);
    }
    const v = t.observe();
    old(v);
    current(v);
    const prompt = t.step(["wait","charge_0"]).observation;
    assert.deepEqual([prompt.turn,prompt.phase,prompt.own.team[0].hp],[11,"shield",171]);
    assert.equal(old(prompt),"shield_yes");
    assert.equal(current(prompt),count===1 ? "shield_no" : "shield_yes");
  }
});

test("a later plausible reply keeps a shield-dependent fast KO in play", () => {
  const t = game({shields:[1,1],initial:[[{hp_points:24}],[{hp_points:10}]]},
    [0,3,4],[1,2,5]);
  const cpu = createPracticeCpu(rows.map(r=>r.species));
  // A controlled prefix with no hidden starting energy. Clodsire's seven
  // resolved Poison Stings are visible; the incoming move is not.
  for (let i=0; i<14; i++) {
    cpu(t.observe());
    t.step(["wait",t.observe(1).legal_actions.includes("fast") ? "fast" : "wait"]);
  }
  cpu(t.observe());
  const v = t.step(["wait","charge_0"]).observation;
  assert.deepEqual([v.phase,v.turn,v.own.team[0].hp],["shield",15,10]);
  assert.deepEqual(v.opponent.revealed[0].seen_moves,["POISON_STING"]);
  assert.equal(cpu(v),"shield_yes");
});

test("a charged KO cancels a simultaneous lethal fast hit in either seat", () => {
  for (const side of [0,1]) for (const offset of [-1,0,1]) for (const hp of [12,130]) {
    const pair = (a,b) => side ? [b,a] : [a,b];
    const t = game({shields:pair(1,0), initial:pair([{hp_points:hp}],
      [{hp_points:1,energy_points:61}])}, ...pair([2,1,4],[0,3,5]));
    const step = (a,b) => {
      assert.ok(t.observe(side).legal_actions.includes(a));
      assert.ok(t.observe(1-side).legal_actions.includes(b));
      t.step(pair(a,b));
    };
    step("wait","charge_0");
    step("shield_yes","wait");
    assert.ok(!t.observe(side).legal_actions.includes("fast"));
    step("wait","wait");
    // 61 - 35 + 9. A fresh two-turn Mud Shot allows Aqua Tail on
    // the third free turn. Offset is relative to Bubble's hit.
    for (let turn=3; turn<=7 && t.observe(side).phase==="turn"; turn++) {
      const ready = t.observe(1-side).legal_actions.includes("charge_0");
      step(turn===3+Math.max(0,-offset) ? "fast" : "wait",
        turn===3+Math.max(0,offset) ? "fast" : ready ? "charge_0" : "wait");
    }
    const {events,state} = t.privateReplay();
    const hits = events.filter(e => e.turn>1 && ["AQUA_TAIL","BUBBLE"].includes(e.move_id)
      && ["fast","charged"].includes(e.kind)).map(e => [e.turn,e.move_id]);
    const expected = offset>0 ? [] : [[5,"AQUA_TAIL"]];
    if (hp===130 || offset>0) expected.push([offset<0 ? 6 : 5,"BUBBLE"]);
    assert.deepEqual(hits,expected);
    assert.equal(state.sides[side].team[0].hp===0,hp===12 && offset<=0);
    assert.equal(state.sides[1-side].team[0].hp,Number(hp===12 && offset<=0));
  }
});

test("last shield accounts for a possible immediate double without seeing the incoming move", () => {
  for (const [own,enemy,steps,hp,remaining,expected] of [
    [[3,1,2],[0,4,5],16,18,17,"shield_no"],
    [[4,1,2],[0,3,5],14,18,6,"shield_yes"],
    // Nine visible Mud Shots allow a double. The shield can still
    // buy a fast KO, depending on our HP and the public target bucket.
    [[4,1,2],[0,3,5],18,36,6,"shield_yes"],
    [[4,1,2],[0,3,5],18,18,6,"shield_no"],
    [[4,1,2],[0,3,5],18,36,26,"shield_no"],
    [[2,0,3],[1,4,5],24,60,2,"shield_no"]
  ]) {
    let first;
    for (const attack of ["charge_0","charge_1"]) {
      const t = game({shields:[1,1],initial:[[{hp_points:hp}],[{hp_points:remaining}]]},own,enemy);
      const cpu = createPracticeCpu(rows.map(r=>r.species));
      for (let i=0; i<steps; i++) {
        act(t.observe(),cpu);
        t.step(["wait",t.observe(1).legal_actions.includes("fast") ? "fast" : "wait"]);
      }
      act(t.observe(),cpu);
      assert.ok(t.observe(1).legal_actions.includes(attack));
      const prompt = t.step(["wait",attack]).observation;
      assert.equal(prompt.phase,"shield");
      if (first) assert.deepEqual(prompt,first);
      first = prompt;
      assert.equal(act(prompt,cpu),expected);
    }
  }
});
