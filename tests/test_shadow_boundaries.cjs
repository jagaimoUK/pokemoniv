"use strict";
process.env.PVP_PVPOKE_SOURCE = require("node:path").resolve(__dirname, "../vendor/pvpoke");
const test=require("node:test"), assert=require("node:assert/strict");
const fs=require("node:fs"), path=require("node:path");
const {spawnSync}=require("node:child_process");
const {OLD,NEW,start,resolution}=require("../pvpoke_rules_shadow");
const {createPracticeCpu,PRACTICE_CPU_VERSION}=require("../pvpoke_practice_cpu");
const {intentAction}=require("../pvpoke_party_continuity");
const rows=require("./fixtures/strategy_rows.json");
const opt={gamemasterPath:require.resolve("./fixtures/strategy_gamemaster.json"),seed:31,shields:[0,0]};
const wrap=ids=>ids.map(i=>({...rows[i],combatant_id:"t"+i,roster_clause_id:rows[i].species}));
const handoff=id=>({schema:"rl-private-3v3-handoff-v1",ruleset_id:id,
  own_team:wrap([5,1,4]),opponent_team:wrap([0,2,3])});
const wait=["wait","wait"];

// Independent ordering oracle from pokemongo.com/en/news/pvp-updates2026
// §§ Damage Resolves, Swaps, Charged Attacks. HP deltas and 10s are fixture
// values, not an official animation timer or an official damage formula.
function oracle(create,defender,attackerSwap=defender) {
  const game=create(handoff(NEW),{...opt,initial:[[{energy_points:100,hp_points:3}],[]]});
  const lead=game.observe(), target=game.observe(1);
  game.step(["charge_0","fast"]);
  const first=game.observe(), attacker=game.observe(1);
  assert.equal(first.own.team[0].hp,3);
  assert.ok(attacker.own.team[0].hp<target.own.team[0].hp);
  assert.equal(attacker.own.team[0].energy_points,0);
  assert.deepEqual(first.opponent.active_buffs,[-1,0]);
  game.step([defender?"switch_1":"wait",attackerSwap?"switch_1":"wait"]);
  const end=game.observe();
  assert.equal(end.turn,first.turn);
  assert.equal(end.elapsed_ms,first.elapsed_ms);
  assert.equal(end.own.team[0].hp,defender?3:0,"swap recipient");
  assert.equal(end.own.team[1].hp,lead.own.team[1].hp-(defender?3:0));
  assert.deepEqual(game.observe(1).own.team.map(r=>r.energy_points),[9,0,0]);
  assert.equal(game.observe(1).own.active_slot,attackerSwap?1:0);
  if (!defender) {
    assert.equal(end.phase,"replace");
    game.step(["switch_1","wait"]);
    assert.equal(game.observe().elapsed_ms,end.elapsed_ms);
  }
}
test("independent recipient, same-turn fatal hit, animation, both swaps, energy",()=>{
  for(const a of [false,true]) for(const b of [false,true]) oracle(start,a,b);
  const file=require.resolve("../pvpoke_party_native");
  const source=fs.readFileSync(file,"utf8");
  const fault=source.replace('Number(b.type === "switch") - Number(a.type === "switch")',
    'Number(a.type === "switch") - Number(b.type === "switch")');
  assert.notEqual(source,fault);
  // In memory only, use the real module's own dependency resolution.
  const scratch={exports:{}};
  new Function("require","module",fault)(require("node:module").createRequire(file),scratch);
  assert.throws(()=>oracle(scratch.exports.createTeamSession,true),/swap recipient/);
});

for(const [id,clock] of [[OLD,240000],[NEW,270000]]) {
  test("boundary "+id,()=>{
    for(const offset of [-500,0,500]){
      const elapsed_ms=clock+offset;
      assert.deepEqual(resolution({elapsed_ms,outcome:"timeout"},id),
        {kind:offset<0?"unclassified":"clock_unresolved",score:null});
      assert.equal(resolution({elapsed_ms,outcome:"turn_limit"},id).kind,
        offset>0?"unclassified":"search_cutoff");
    }
    for (const outcome of ["turn_limit","self_ko_win","opponent_ko_win","simultaneous_ko"]) {
      for (const elapsed_ms of [undefined,-500,clock+500])
        assert.deepEqual(resolution({outcome,elapsed_ms},id),{kind:"unclassified",score:null});
    }
    assert.equal(resolution({outcome:"timeout"},id).kind,"unclassified");
    assert.equal(resolution({outcome:"self_ko_win",elapsed_ms:clock+500},id).score,null);
    for(const delta of [0,500]){
      const h=handoff(id);
      h.own_team=wrap([0,1,4]); h.opponent_team=wrap([2,3,5]);
      const s=start(h,{...opt,initial:[[{energy_points:100}],Array(3).fill({hp_points:1})]});
      for(const i of [1,2]){
        s.step(["fast","wait"]); s.step(wait); s.step(["wait","switch_"+i]);
      }
      while(s.observe().elapsed_ms<clock-10000+delta) s.step(wait);
      const end=s.step(["charge_0","wait"]);
      assert.equal(end.info.elapsed_ms,clock);
      assert.equal(resolution(end.info,id).kind,delta?"clock_unresolved":"ko");
      assert.equal(s.privateReplay().state.sides[1].team[2].hp,delta?1:0);
    }
    const idle=start(handoff(id),{...opt,horizon:clock/500});
    while(idle.observe().elapsed_ms<clock-500)idle.step(wait);
    assert.equal(idle.observe().elapsed_ms,clock-500);
    assert.equal(resolution(idle.step(wait).info,id).kind,"clock_unresolved");
  });
  test("legal reply invariant under hidden changes "+id,()=>{
    const games=[false,true].map(hidden=>{
      const h=handoff(id);
      if(hidden){
        const [r,b,c]=h.opponent_team;
        h.opponent_team=[{...r,charged1:r.charged2,charged2:r.charged1},c,b];
      }
      return start(h,{...opt,initial:[[],[{energy_points:hidden?80:100}]],shields:[2,2]});
    });
    const actors=games.map(()=>createPracticeCpu(rows.map(r=>r.species),clock));
    for(const phase of ["turn","shield"]){
      const views=games.map(g=>g.observe());
      assert.deepEqual(views[0],views[1]); assert.equal(views[0].phase,phase);
      const normal=views.map((v,i)=>actors[i](v));
      for(const reply of ["hold","farm","catch","save_shield","standard"]){
        const choices=views.map((v,i)=>intentAction(v,reply,false,normal[i]));
        assert.equal(choices[0],choices[1]);
        assert.ok(views[0].legal_actions.includes(choices[0]));
      }
      if(phase==="turn") for(const g of games)g.step(["fast","charge_0"]);
    }
  });
}
test("clock validation, worker refuses shadow inputs, historical replay fingerprints",()=>{
  start(handoff(OLD),opt);
  for(const ms of [0,NaN,240500,"240000"]) assert.throws(()=>createPracticeCpu([],ms),/clock/);
  const req={op:"team_reset",cpu_version:PRACTICE_CPU_VERSION,web_ui:true,handoff:handoff(OLD),
    gamemaster_path:opt.gamemasterPath,seed:31,public_species:rows.map(r=>r.species)};
  for(const extra of [{},{compareRules:true}]){
    const result=spawnSync(process.execPath,[require.resolve("../pvpoke_practice_worker")],
      {input:JSON.stringify({...req,...extra})+"\n",encoding:"utf8"});
    assert.equal(JSON.parse(result.stdout).ok,!extra.compareRules);
  }
  const golden={31:"63213bbf60e1d176a323b2d75db4831e24e6441157cfb39d88e7d1cd474202cc",
    7:"c444f2291fc585cbeeacddf30555d95d461b23b5ccd58f9db0506342434f683d"};
  for(const order of [[31,7,31],[7,31,7]]){
    const result=spawnSync(process.execPath,[path.join(__dirname,"probe_legacy_shadow.cjs"),...order],{encoding:"utf8"});
    assert.equal(result.status,0);
    assert.equal(result.stdout,order.map(seed=>seed+" "+golden[seed]+"\n").join(""));
  }
});

test("catch at charge start and same-turn charge before fatal fast resolution",()=>{
  const first=start(handoff(NEW),{...opt,initial:[[{hp_points:3}],[{energy_points:100}]]});
  const caught=first.step(["switch_1","charge_0"]).observation;
  assert.deepEqual(caught.own.team.slice(0,2).map(p=>p.hp),[3,151]);
  assert.deepEqual(first.privateReplay().events.map(e=>e.kind),["switch","charge_announced","charged"]);
  const s=start(handoff(NEW),{...opt,initial:[[{hp_points:3,energy_points:100}],[]]});
  s.step(["wait","fast"]); // Mud Shot finishes on the next turn
  assert.equal(s.observe(1).own.team[0].energy_points,0);
  const end=s.step(["charge_0","wait"]).observation;
  const events=s.privateReplay().events;
  assert.deepEqual(events.filter(e=>e.turn===2).map(e=>e.kind),["charge_announced","charged","fast"]);
  assert.deepEqual([end.own.team[0].hp,end.own.team[0].energy_points],[0,55]);
  assert.deepEqual([s.observe(1).own.team[0].hp,s.observe(1).own.team[0].energy_points],[124,9]);
});
