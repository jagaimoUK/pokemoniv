"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
process.env.PVP_PVPOKE_SOURCE = path.resolve(__dirname, "../vendor/pvpoke");
const {chooseTeamCpu} = require("../pvpoke_rl_team_native.js");
const {createPartyCpu} = require("../pvpoke_party_cpu.js");
const rows = require("./fixtures/strategy_rows.json");
const master = path.resolve(__dirname, "fixtures/strategy_gamemaster.json");
const wait = ["wait", "wait"];
const wrap = team => team.map(i => {
  const p = typeof i === "number" ? rows[i] : i;
  return {...p, combatant_id: "test-" + p.species, roster_clause_id: p.species};
});
const swap = r => ({...r, charged1: r.charged2, charged2: r.charged1});
function game(options = {}, own = [0,1,4], opponent = [2,3,5]) {
  const {createTeamSession} = options.partyComparison === false ?
    require("../pvpoke_rl_team_native.js") : require("../pvpoke_party_native.js");
  return createTeamSession({schema:"rl-private-3v3-handoff-v1", ruleset_id:"cp1500-lv50-v1",
    own_team: wrap(own), opponent_team: wrap(opponent)},
    {gamemasterPath: master, seed:31, partyComparison:true, ...options});
}
function act(view, cpu = createPartyCpu()) {
  const a = cpu(view);
  assert.ok(view.legal_actions.includes(a));
  const p = view.own.team[view.own.active_slot];
  if (a.startsWith("charge_")) return p.charged_moves[Number(a.at(-1))].move_id;
  if (a.startsWith("switch_")) return view.own.team[Number(a.at(-1))].species;
  return a;
}
const loaded = {energy_points:100};
const noShields = {shields:[0,0]};

test("power, typing, guaranteed KO, danger, waiting for coverage and farming ignore charged slots", () => {
  for (const lead of [rows[0], swap(rows[0])]) {
    const pick = (ours, theirs = {}, enemy = 3) => act(game({
      ...noShields, initial:[[ours], [theirs]]}, [lead,1,4], [enemy,2,5]).observe());
    assert.equal(pick(loaded), "STONE_EDGE");
    assert.equal(pick(loaded, {hp_points:20}), "AQUA_TAIL");
    assert.equal(pick({energy_points:40}), "fast");
    assert.equal(pick({energy_points:40,hp_points:2}), "AQUA_TAIL");
    assert.equal(pick({energy_points:95}, {hp_points:1}, 1), "fast");
    assert.equal(pick(loaded, {}, 1), "AQUA_TAIL");
  }
});

test("two private worlds with the same public state give the same action before reveal", () => {
  const other = {...swap(rows[2]),level:43,atk:4,def:15,hp:13,cp:1499};
  const worlds = [[2,3,5],[other,1,4]].map((enemy, i) =>
    game({initial:[[],[{energy_points:i ? 63 : 100}]]}, [0,1,4], enemy));
  const cpu = [createPartyCpu(), createPartyCpu()];
  for (const action of [null, ["wait","charge_0"]]) {
    if (action) worlds.forEach(s => s.step(action));
    const views = worlds.map(s => s.observe());
    assert.deepEqual(views[0],views[1]);
    assert.equal(act(views[0],cpu[0]),act(views[1],cpu[1]));
    assert.deepEqual(Object.keys(views[0].opponent).sort(), ["active_buffs","active_species","revealed","shields"]);
    assert.deepEqual(views[0].opponent.revealed[0].seen_moves,[]);
  }
  const revealed = worlds.map(s => s.step(["shield_no","wait"]).observation.opponent.revealed[0].seen_moves);
  assert.deepEqual(revealed,[["ICE_BEAM"],["PLAY_ROUGH"]]);
});

test("only public fast counts make Stone Edge a credible threat, not the selected attack", () => {
  for (const count of [4,6,7]) {
    const s = game({shields:[1,1]},[3,2,5],[0,1,4]);
    const choose = createPartyCpu();
    for (let n=0;n<count;n++) {
      choose(s.observe());
      s.step(["wait","fast"]);
      choose(s.observe());
      s.step(wait);
    }
    const view = s.step(["wait","charge_0"]).observation;
    assert.deepEqual(view.opponent.revealed[0].seen_moves,["MUD_SHOT"]);
    // 6 * 9 = 54 < 55, so the seventh Mud Shot is the first eligible one.
    assert.equal(act(view, choose), count < 7 ? "shield_no" : "shield_yes");
  }
});

test("shield by public threat, including a low HP charged attacker and an unwinnable last HP", () => {
  function prompt(ours) {
    const s = game({shields:[1,1], initial:[[ours],[loaded]]});
    return act(s.step(["wait","charge_0"]).observation);
  }
  assert.equal(prompt({}),"shield_no");
  assert.equal(prompt({...loaded,hp_points:20}),"shield_yes");
  assert.equal(prompt({...loaded,hp_points:1}),"shield_no");
});

test("#266 guards a useful counter from replacement purely by higher HP or earlier slot", () => {
  for (const lead of [[2,0,3],[2,3,0]]) {
    const s = game({initial:[lead.map(i => ({hp_points:i===2 ? 1 : i===0 ? 5 : 100})),[]]},
      lead, [1,4,5]);
    s.step(["wait","fast"]);
    const v = s.step(wait).observation;
    assert.equal(v.phase,"replace");
    assert.equal(act(v),"quagsire");
    const replaced = s.step(["switch_" + lead.indexOf(0), "wait"]).observation;
    assert.equal(replaced.turn,v.turn);
    assert.equal(replaced.elapsed_ms,v.elapsed_ms);
    assert.equal(replaced.own.switch_timer_ms,0);
  }
  for (const own of [[5,0,1],[5,1,0]]) {
    const s = game({}, own, [1,4,3]);
    assert.equal(act(s.observe()),"quagsire");
  }
});

test("only resolved fast damage awards energy, with simultaneous one-turn KO and shared cap", () => {
  const s = game({initial:[[{energy_points:94}],[]]});
  const hp = s.observe(1).own.team[0].hp;
  s.step(["fast","wait"]);
  assert.equal(s.observe().own.team[0].energy_points,94);
  assert.equal(s.observe(1).own.team[0].hp,hp);
  assert.deepEqual(s.observe().legal_actions,["wait"]);
  s.step(wait);
  assert.equal(s.observe().own.team[0].energy_points,100);
  // floor(3 * STAB * (108.40 / 136.57) * 0.5 * 1.3) + 1
  assert.equal(s.observe(1).own.team[0].hp,hp-2);
  const team = [{...rows[0],fast:"WATER_GUN"},1,4];
  const tie = game({initial:[[{hp_points:1}],[{hp_points:1}]]},team,team);
  tie.step(["fast","fast"]);
  assert.equal(tie.observe().phase,"replace");
  for (const side of [0,1]) {
    assert.equal(tie.observe(side).own.team[0].hp,0);
    assert.equal(act(tie.observe(side)),"clodsire");
  }
});

test("voluntary switch receives completing fast damage, banks energy and clears stages", () => {
  const s = game({initial:[[{hp_points:70,energy_points:67,buffs:[2,-1]}],[]]});
  s.step(["wait","fast"]);
  s.step(wait);
  const before = s.observe();
  const after = s.step(["switch_2","wait"]).observation;
  assert.equal(after.turn,before.turn+1);
  assert.equal(after.elapsed_ms,before.elapsed_ms+500);
  assert.equal(after.own.switch_timer_ms,45000);
  assert.equal(after.own.team[0].hp,70);
  assert.deepEqual(after.own.team[0].buffs,[0,0]);
  assert.equal(after.own.team[0].energy_points,67);
  assert.ok(after.own.team[2].hp < before.own.team[2].hp);
});

test("same-turn charged catch uses incoming shield and zero-turn window consumes no switch clock", () => {
  const s = game({initial:[[],[loaded]]});
  const prompt = s.step(["switch_1","charge_0"]).observation;
  assert.equal(prompt.phase,"shield");
  assert.equal(prompt.own.active_slot,1);
  const after = s.step(["shield_yes","wait"]).observation;
  assert.equal(after.own.shields,1);
  assert.equal(after.own.team[1].hp,after.own.team[1].max_hp-1);
  assert.equal(after.own.team[0].hp,after.own.team[0].max_hp);
  const switched = s.step(["wait","switch_1"]).observation;
  assert.equal(switched.turn,after.turn);
  assert.equal(switched.elapsed_ms,10000);
  assert.equal(switched.own.switch_timer_ms,after.own.switch_timer_ms);
  assert.equal(s.observe(1).own.switch_timer_ms,45000);
  for (let n=after.own.switch_timer_ms;n>1000;n-=500) s.step(wait);
  assert.equal(s.observe().own.switch_timer_ms,1000);
  assert.ok(!s.observe().legal_actions.includes("switch_0"));
  s.step(wait);
  assert.ok(s.observe().legal_actions.includes("switch_0"));
  s.step(["switch_0","wait"]);
  assert.equal(s.observe().own.shields,1);
});

test("queued fast hits after the stat change, exactly once in the free window", () => {
  const s = game({...noShields, initial:[[loaded],[]]}, [5,1,4], [0,2,4]);
  const startHp = s.observe().own.team[0].hp;
  const first = s.step(["charge_0","fast"]).observation;
  assert.deepEqual(first.opponent.active_buffs,[-1,0]);
  assert.equal(first.own.team[0].hp,startHp);
  const second = s.step(wait).observation;
  assert.equal(second.turn,first.turn);
  assert.equal(second.elapsed_ms,first.elapsed_ms);
  assert.equal(second.own.team[0].hp,startHp-3);
  assert.equal(s.observe(1).own.team[0].energy_points,9);
  assert.ok(second.legal_actions.includes("fast"));
  s.step(wait);
  assert.equal(s.observe(1).own.team[0].energy_points,9);
});

test("post-charge swaps precede pending damage, but the move and energy stay with the original attacker", () => {
  for (const hp_points of [3,50]) for (const attackSwap of [false,true]) {
    const s = game({...noShields, initial:[[{...loaded,hp_points}],[]]}, [5,1,4], [0,2,4]);
    const before = s.step(["charge_0","fast"]).observation;
    const after = s.step(["switch_1",attackSwap ? "switch_1" : "wait"]).observation;
    assert.equal(after.turn,before.turn);
    assert.equal(after.elapsed_ms,10000);
    assert.equal(after.phase,"turn");
    assert.equal(after.own.active_slot,1);
    assert.equal(after.own.team[0].hp,hp_points);
    assert.equal(after.own.team[1].hp,before.own.team[1].hp-3);
    assert.equal(after.own.switch_timer_ms,45000);
    assert.equal(after.recent_events.at(-1).move_id,"MUD_SHOT");
    assert.equal(after.recent_events.filter(e=>e.kind==="fast").length,1);
    assert.deepEqual(after.opponent.revealed[0].seen_moves,["MUD_SHOT"]);
    assert.deepEqual(s.observe(1).own.team.map(m=>m.energy_points),[9,0,0]);
    if (attackSwap) {
      assert.deepEqual(after.opponent.revealed[1].seen_moves,[]);
      assert.deepEqual(s.observe(1).own.team[0].buffs,[0,0]);
      for (let n=0;n<89;n++) s.step(wait);
      s.step(["wait","switch_0"]);
      assert.equal(s.observe(1).own.team[0].energy_points,9);
    }
  }
  const s = game({...noShields,initial:[[loaded],[]]}, [5,1,4], [0,2,4]);
  const before = s.step(["charge_0","fast"]).observation;
  const after = s.step(["wait","switch_1"]).observation;
  assert.equal(after.own.team[0].hp,before.own.team[0].hp-3);
  assert.deepEqual(s.observe(1).own.team.map(m=>m.energy_points),[9,0,0]);
});

test("CMP uses attack before stages, tie is seeded, two charges cost one free window", () => {
  const s = game({...noShields, initial:[[loaded],[{...loaded,hp_points:1,buffs:[4,0]}]]});
  s.step(["charge_0","charge_0"]);
  assert.equal(s.observe().phase,"replace");
  assert.equal(s.observe(1).own.team[0].energy_points,100);
  assert.deepEqual(s.privateReplay().randomness,[]);
  const first = seed => {
    const g = game({initial:[[loaded],[loaded]],seed},[0,1,4],[0,2,3]);
    g.step(["charge_0","charge_0"]);
    for (let i=0;i<2;i++) g.step([0,1].map(side =>
      g.observe(side).legal_actions.includes("shield_yes") ? "shield_yes" : "wait"));
    const after = g.step(wait).observation;
    assert.equal(after.turn,2);
    assert.equal(after.elapsed_ms,20000);
    assert.deepEqual(g.privateReplay().randomness.map(x=>x.kind),["cmp_tie"]);
    return g.privateReplay().events.find(e=>e.kind==="charged").actor;
  };
  assert.equal(first(31),first(31));
  assert.deepEqual(new Set([0,1,2,3].map(first)),new Set([0,1]));
});

test("construction CPU can attack beyond 240 seconds and a KO at 270 seconds stands", () => {
  const s = game({...noShields,initial:[[loaded],[{hp_points:1},{hp_points:1},{hp_points:1}]]});
  for (const slot of [1,2]) {
    s.step(["fast","wait"]);
    s.step(wait);
    s.step(["wait","switch_"+slot]);
  }
  for (const target of [240500, 260000]) {
    while (s.observe().elapsed_ms < target) assert.equal(s.step(wait).info.outcome, null);
    assert.equal(act(s.observe()),"AQUA_TAIL");
  }
  const result = s.step(["charge_0","wait"]);
  assert.equal(result.info.elapsed_ms,270000);
  assert.equal(result.info.outcome,"self_ko_win");
  assert.equal(result.reward,1);
  assert.equal(result.truncated,false);
  assert.equal(result.info.training_eligible,false);
  assert.equal(s.privateReplay().state.sides[1].team[2].hp,0);
});

test("a construction charge crossing the clock is discarded without a result", () => {
  const late = game({...noShields,initial:[[loaded],[]]});
  for (let turn = 0; turn < 521; turn++) assert.equal(late.step(wait).info.outcome, null);
  assert.equal(late.observe().elapsed_ms,260500);
  assert.equal(act(late.observe()),"fast");
  const timeout = late.step(["charge_0","wait"]);
  assert.equal(timeout.info.outcome,"timeout");
  assert.equal(timeout.info.elapsed_ms,270000);
  assert.equal(timeout.reward,null);
  assert.equal(timeout.truncated,true);
  assert.equal(late.privateReplay().events.length,0);
});

test("construction and practice end at their own exact idle clock", () => {
  for (const [partyComparison, turns, milliseconds] of [[true, 540, 270000], [false, 480, 240000]]) {
    const s = game({partyComparison});
    for (let turn = 1; turn < turns; turn++) assert.equal(s.step(wait).info.outcome, null);
    assert.equal(s.observe().elapsed_ms, milliseconds - 500);
    const result = s.step(wait);
    assert.equal(result.info.outcome, "timeout");
    assert.equal(result.info.turns, turns);
    assert.equal(result.info.elapsed_ms, milliseconds);
    assert.equal(result.reward, null);
    assert.equal(result.truncated, true);
  }
});

test("a construction turn horizon ends separately from the battle clock", () => {
  const s = game({horizon: 7});
  for (let turn = 1; turn < 7; turn++) assert.equal(s.step(wait).info.outcome, null);
  const result = s.step(wait);
  assert.equal(result.info.outcome, "turn_limit");
  assert.equal(result.info.turns, 7);
  assert.equal(result.info.elapsed_ms, 3500);
  assert.equal(result.reward, null);
  assert.equal(result.truncated, true);
});

test("Focus Blast's ranking hint is not a real stat effect or a random draw", t => {
  const gm = structuredClone(require("./fixtures/strategy_gamemaster.json"));
  gm.pokemon.push({dex:379,speciesId:"registeel",speciesName:"Registeel",
    baseStats:{atk:143,def:285,hp:190},types:["steel","none"],
    fastMoves:["METAL_CLAW","ROCK_SMASH","LOCK_ON"],
    chargedMoves:["FLASH_CANNON","FOCUS_BLAST","HYPER_BEAM","ZAP_CANNON"],
    eliteMoves:["ZAP_CANNON"],tags:["legendary","shadoweligible"],
    defaultIVs:{cp1500:[22.5,8,15,14]},released:true,level25CP:1484});
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),"party-cpu-registeel-"));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const gamemasterPath = path.join(dir,"synthetic.json");
  fs.writeFileSync(gamemasterPath,JSON.stringify(gm));
  const reg = {species:"registeel",fast:"LOCK_ON",charged1:"ZAP_CANNON",
    charged2:"FOCUS_BLAST",atk:0,def:15,hp:15,level:23.5,cp:1487};
  for (const lead of [reg,swap(reg)]) {
    const s = game({gamemasterPath},[lead,1,2],[1,2,3]);
    const cpus = [createPartyCpu(),createPartyCpu()];
    for (let n=1;n<=19;n++) {
      const actions = cpus.map((choose,i)=>choose(s.observe(i)));
      if (n===18) {
        assert.equal(s.observe().elapsed_ms,17000);
        assert.equal(act(s.observe(),cpus[0]),"FOCUS_BLAST");
      }
      const result = s.step(actions);
      assert.equal(result.info.outcome,null);
    }
    assert.equal(s.observe().elapsed_ms,27000);
    assert.equal(s.observe().recent_events.at(-1).move_id,"FOCUS_BLAST");
    assert.deepEqual(s.observe().own.team[0].buffs,[0,0]);
    assert.deepEqual(s.privateReplay().randomness,[]);
  }
  const zap = game({gamemasterPath,...noShields,initial:[[loaded],[]]},[reg,1,2],[1,2,3]);
  zap.step(["charge_0","wait"]);
  assert.deepEqual(zap.privateReplay().randomness.map(x=>x.kind),["move_buff"]);
});

test("full CPU encounter is reproducible across move and reserve permutations, without training", () => {
  function run(own, enemy) {
    const s = game({},own,enemy);
    const cpus = [createPartyCpu(),createPartyCpu()];
    for (let n=0;n<300 && s.observe();n++) {
      const views = [s.observe(),s.observe(1)];
      const actions = views.map((view,i)=>cpus[i](view));
      assert.ok(actions.every((a,i)=>views[i].legal_actions.includes(a)));
      s.step(actions);
    }
    const result = s.response();
    assert.equal(result.observation,null);
    assert.equal(result.info.training_eligible,false);
    return [result.info,s.privateReplay().events];
  }
  const reference = run([0,1,4],[2,3,5]);
  assert.deepEqual(run([0,1,4],[2,3,5]),reference);
  assert.deepEqual(run([0,4,1].map(i=>swap(rows[i])),[2,5,3].map(i=>swap(rows[i]))),reference);
});

test("legacy training and practice observation, priority and clock are unchanged", () => {
  const s = game({partyComparison:false,...noShields,initial:[[loaded],[]]}, [0,1,4], [3,5,2]);
  assert.equal(chooseTeamCpu(s.observe()),"charge_0");
  assert.equal(s.observe().own.team[0].effective_attack,undefined);
  assert.equal(s.observe().opponent.active_buffs,undefined);
  s.step(["charge_0","wait"]);
  const after = s.step(wait).observation;
  assert.equal(after.turn,3);
  assert.equal(after.elapsed_ms,10500);
  assert.equal(s.privateReplay().partyComparison,undefined);
});

test("provisional Disguise absorbs the first hit, Cramorant does not consume a second charge window", t => {
  const gm = structuredClone(require("./fixtures/strategy_gamemaster.json"));
  const cram = require("./fixtures/cramorant_snapshot.json");
  for (const [field, id] of [["moves","moveId"],["pokemon","speciesId"]]) {
    const existing = new Set(cram[field].map(m => m[id]));
    gm[field] = gm[field].filter(m => !existing.has(m[id])).concat(cram[field]);
  }
  const mon = {dex:778,speciesId:"mimikyu",speciesName:"Mimikyu", originalFormId:"mimikyu",
    baseStats:{atk:177,def:199,hp:146},types:["ghost","fairy"],fastMoves:["SHADOW_CLAW","HEX"],
    chargedMoves:["SHADOW_SNEAK","PLAY_ROUGH"],defaultIVs:{cp1500:[25,4,14,15]},
    nativeStatBuffs:[0,0], released:true, formChange:{type:"set",trigger:"charged_move_damage",
      effect:"protect", moveId:"ANY",alternativeFormId:"mimikyu_busted",resetOnSwitch:false}};
  gm.pokemon.push(mon,{...mon,speciesId:"mimikyu_busted",nativeStatBuffs:[0,-1],
    formChange:{type:"set",trigger:"none",resetOnSwitch:false}});
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),"party-cpu-special-"));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const gamemasterPath = path.join(dir,"synthetic.json");
  fs.writeFileSync(gamemasterPath,JSON.stringify(gm));
  const mimikyu = {species:"mimikyu",fast:"SHADOW_CLAW",charged1:"SHADOW_SNEAK",
    charged2:"PLAY_ROUGH",atk:4,def:14,hp:15,level:25,cp:1495};
  const m = game({gamemasterPath, initial:[[],[loaded]]},[mimikyu,2,4],[0,1,3]);
  const prompt = m.step(["wait","charge_0"]).observation;
  assert.equal(act(prompt),"shield_no");
  const after = m.step(["shield_no","wait"]).observation.own;
  assert.equal(after.team[0].hp,after.team[0].max_hp-1);
  assert.equal(after.team[0].disguise,"busted");
  assert.deepEqual(after.team[0].buffs,[0,-1]);
  assert.equal(after.shields,2);
  const cramorant = {species:"cramorant",fast:"WATER_GUN",charged1:"DIVE",charged2:"SURF",
    atk:5,def:15,hp:13,level:26,cp:1498};
  const options = {gamemasterPath, initial:[[loaded],[loaded]], ...noShields};
  const c = game({...options,practiceCramorant:true},[cramorant,1,4],[0,2,3]);
  c.step(["charge_1","wait"]);
  c.step(wait);
  assert.equal(c.observe(1).opponent.active_gulp_form,"cramorant_gulping");
  const energy = c.observe().own.team[0].energy_points;
  const resolved = c.step(["wait","charge_0"]).observation;
  assert.equal(resolved.elapsed_ms,20000);
  assert.equal(resolved.own.team[0].energy_points,energy);
  assert.equal(resolved.recent_events.filter(e=>e.kind==="passive").length,1);
  assert.deepEqual(resolved.opponent.active_buffs,[0,-1]);
  const unsupported = game(options,[cramorant,1,4],[0,2,3]).response();
  assert.equal(unsupported.info.outcome,"unsupported");
  assert.equal(unsupported.reward,null);
});

test("the first charge is measured before an opponent's same-step reply", () => {
  const {evaluateConstruction} = require("../pvpoke_party_continuity.js");
  const reports = evaluateConstruction({
    gamemasterPath:master, expectedSha256:require("node:crypto").createHash("sha256")
      .update(fs.readFileSync(master)).digest("hex"),
    seed:31,rulesetId:"cp1500-lv50-v1",cards:wrap(rows),
    trials:[[[0,1,2],[1,2,3],"standard","standard"], [[0,2,4],[5,0,1],"standard","standard"]]
  });
  assert.deepEqual(reports.map(row=>[row.evidence.entry.charge,row.evidence.entry.hp_spent]),
    [["ICE_BEAM",15],["SKY_ATTACK",51]]);
  const cmp=game({...noShields,initial:[[loaded],[loaded]]});
  const actions = ["charge_0","charge_0"];
  cmp.step(actions);
  for (const index of [0,1]) {
    const view=cmp.observe(index);
    for(const event of view.recent_events.filter(e=>e.kind==="charged")){
      assert.equal("own_hp_at_charge" in event,event.actor==="self");
    }
  }
});

test("only construction creates the construction CPU for both sides", t => {
  const cpu = require("../pvpoke_party_cpu.js");
  const factory = t.mock.method(cpu, "createPartyCpu");
  const {evaluateConstruction, evaluatePartyContinuity} = require("../pvpoke_party_continuity.js");
  const cards = wrap(rows);
  const setup = {
    gamemasterPath: master,
    expectedSha256: require("node:crypto").createHash("sha256").update(fs.readFileSync(master)).digest("hex"),
    seed: 31,
    rulesetId: "cp1500-lv50-v1",
  };
  const [own, opponent] = [[0, 1, 2], [3, 4, 5]];
  const quick = evaluatePartyContinuity({
    ...setup,
    candidates: [{id: "self", roster: own.map(index => cards[index])}],
    cases: [{id: "opponent", roster: opponent.map(index => cards[index])}],
  }).rows[0];
  assert.ok(quick.status === "completed" || quick.reason === "timeout", JSON.stringify(quick));
  assert.equal(factory.mock.callCount(), 0, "Quick");

  function simulate(policy) {
    const [row] = evaluateConstruction({...setup, cards, trials: [[own, opponent, policy, "standard"]]});
    assert.ok(row.status === "completed" || row.reason === "timeout", JSON.stringify(row));
  }
  for (const mode of ["standard", "pivot", "reserve", "both"]) {
    simulate([mode, cards[1].combatant_id, cards[2].combatant_id]);
    assert.equal(factory.mock.callCount(), 0, mode);
  }
  simulate("standard");
  assert.equal(factory.mock.callCount(), 2, "construction");
});

test("spectator probes require a visible difference and a reachable, matching decision", () => {
  const {simulate} = require("../pvpoke_party_spectator.js");
  const input = {gamemasterPath:master, seed:1225, handoff:{
    schema:"rl-private-3v3-handoff-v1", ruleset_id:"cp1500-lv50-v1",
    own_team:wrap([0,1,4]), opponent_team:wrap([2,3,5])}};
  const standard = {intents:["standard","standard"], edits:[]};
  const original = simulate(input, standard, true, 1);
  const edit = original.options[0];
  const branch = change => simulate(input, {...standard, edits:[change]}, false);
  assert.ok(branch(edit));
  assert.equal(branch({...edit, before:edit.action}), null);
  assert.equal(branch({...edit, turn:edit.turn+1}), null);
  assert.equal(branch({...edit, step:original.frames.length}), null);
  // Identical public histories provide no signal, even when legal alternatives exist.
  const reply = prior => simulate(input, standard, false, 1, edit.step, {observations:prior}).options;
  assert.deepEqual(reply(original.observations), []);
  assert.deepEqual(reply([]), []);
  const visibleAt = original.options.find(e=>e.step>edit.step+3).step;
  const prior = original.observations.slice();
  const view = JSON.parse(prior[visibleAt]);
  view.opponent.shields = view.opponent.shields === 2 ? 1 : 2;
  prior[visibleAt] = JSON.stringify(view);
  assert.deepEqual(reply(prior), original.options.filter(e=>e.step>=visibleAt));
  assert.deepEqual(simulate(input, standard, false, 1, visibleAt, {observations:prior}).options, []);
  assert.equal(simulate(input, standard, false).signature, original.signature);
});

test("spectator probes a surviving line after the parent's final KO, but not after a cutoff", () => {
  const {createHash} = require("node:crypto");
  const {runInThisContext} = require("node:vm");
  const file = path.join(__dirname, "../pvpoke_party_spectator.js");
  const load = runInThisContext("(function(require, module) {" + fs.readFileSync(file, "utf8") + "\n})", {filename:file});
  const worker = {exports:{}};

  // Start at the last two active Pokémon. At step 2 the charge kills
  // unless shielded. If play continues, the opponent can win by charging.
  function createEndgame({cutoff, oversized}) {
    const initial = {turn:1, sides:[0,1].map(side => ({
      team:[{species:"active-"+side, hp:1, energy_points:50}, {hp:0}, {hp:0}], active_slot:0, shields:1,
    }))};
    const state = structuredClone(initial);
    let outcome = null;
    function observe(side) {
      if (outcome) return null;
      const legal = state.turn === 2 && side === 0 ? ["shield_no","shield_yes"] :
        state.turn === 1 || side === 0 ? ["fast"] : state.turn === 2 ? ["wait"] : ["fast","charge_0"];
      return {own:state.sides[side], opponent:{active_species:state.sides[1-side].team[0].species},
        turn:state.turn, phase:legal[0] === "shield_no" ? "shield" : "turn", legal_actions:legal};
    }
    function response() {
      return {observation:observe(0), terminated:outcome?.endsWith("_ko_win") ?? false,
        info:{outcome, elapsed_ms:(state.turn-1)*500}};
    }
    return {observe,response,privateReplay:()=>({initial,state,events:[]}),
      step(actions) {
        if (state.turn === 2 && actions[0] === "shield_no" && cutoff !== "decision_limit") {
          outcome = cutoff ?? "opponent_ko_win";
          if (!cutoff) state.sides[0].team[0].hp = 0;
        } else if (state.turn === 3 && (!cutoff || actions[1] === "charge_0")) {
          const loser = actions[1] === "charge_0" ? 0 : 1;
          state.sides[loser].team[0].hp = 0;
          outcome = loser ? "self_ko_win" : "opponent_ko_win";
        }
        if (oversized) state.padding = "a".repeat(4*1024*1024);
        state.turn++;
        return response();
      }};
  }

  load(id => ({
    "./pvpoke_party_native.js": {createTeamSession:createEndgame},
    "./pvpoke_party_cpu.js": {createPartyCpu:() => view => view.legal_actions[0]},
    "./pvpoke_party_continuity.js": {intentAction:(_view,_intent,_used,action) => action},
  })[id] ?? require(id), worker);
  const {run, simulate} = worker.exports;
  const input = {gamemasterPath:master, expectedSha256:createHash("sha256").update(fs.readFileSync(master)).digest("hex"),
    seed:1225, fixed:true, handoff:{}};
  const standard = {intents:["standard","standard"], edits:[]};
  const parent = simulate(input, standard, false, 1, 2);
  assert.equal(parent.outcome, "opponent_ko_win");
  assert.equal(parent.observations.length, 0);
  const saved = {side:0, step:2, turn:2, before:"shield_no", action:"shield_yes"};
  const survive = {...standard, edits:[saved]};
  const reply = prior => simulate(input, survive, false, 1, 2, prior).options;
  assert.deepEqual(reply(parent), [{side:1, step:3, turn:3, before:"fast", action:"charge_0"}]);
  for (const cutoff of ["timeout","turn_limit","unsupported","decision_limit","output_limit"]) {
    const limited = simulate({...input, handoff:{cutoff, oversized:cutoff === "output_limit"}},
      standard, cutoff === "output_limit", 1, 2);
    assert.equal(limited.outcome, cutoff);
    assert.deepEqual(reply(limited), [], cutoff);
  }
  assert.deepEqual(reply({observations:[]}), []);
  const result = run(input);
  assert.equal(result.comparison.total.tested, 49);
  assert.deepEqual(result.comparison.branches.map(b => [b.kind,b.change.step,b.outcome]), [
    ["alternative",2,"self_ko_win"], ["counter",3,"opponent_ko_win"],
  ]);
  assert.equal(result.comparison.probes.find(p => p.kind === "counter").counts.tested, 1);
});
