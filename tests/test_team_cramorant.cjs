"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs"), os = require("node:os"), path = require("node:path");
process.env.PVP_PVPOKE_SOURCE = path.resolve(__dirname, "../vendor/pvpoke");
const {createTeamSession} = require("../pvpoke_rl_team_native.js");
const master = require("./fixtures/strategy_gamemaster.json");
const fixture = require("./fixtures/cramorant_snapshot.json"); // approved GameMaster 551be0e
const rows = require("./fixtures/strategy_rows.json");
const work = fs.mkdtempSync(path.join(os.tmpdir(), "battle-cramorant-"));
const gamemasterPath = path.join(work,"gamemaster.json");
for(const key of ["moves","pokemon"]){
  const id=key==="moves"?"moveId":"speciesId", ids=new Set(fixture[key].map(r=>r[id]));
  master[key]=[...master[key].filter(r=>!ids.has(r[id])),...fixture[key]];
}
fs.writeFileSync(gamemasterPath,JSON.stringify(master));
const cramorant={species:"cramorant",fast:"WATER_GUN",charged1:"DIVE",charged2:"SURF",atk:5,def:15,hp:13,level:26,cp:1498};
function game(hp, practiceCramorant=true, flipped=false){
  const rosterA=[cramorant,rows[1],rows[4]], rosterB=[rows[0],rows[3],rows[5]];
  const prep=(side,label)=>side.map(row=>({...row,combatant_id:label+row.species,roster_clause_id:row.species}));
  const left=prep(rosterA,"a"),right=prep(rosterB,"b");
  const a=[{...(hp ? {hp_points:hp} : {}),energy_points:100}],b=[{energy_points:100}];
  return createTeamSession({schema:"rl-private-3v3-handoff-v1",ruleset_id:"great-league-v1",
    own_team:flipped?right:left,opponent_team:flipped?left:right},{
      gamemasterPath,seed:10,practiceCramorant,initial:flipped?[b,a]:[a,b],
    });
}
function arm(s,charge="charge_1"){
  s.step([charge,"wait"]);
  assert.equal(s.observe(1).phase,"shield");
  s.step(["wait","shield_no"]);
  s.step(["wait","wait"]);
  return s.observe();
}
function passive(s){return s.privateReplay().events.filter(e=>e.kind==="passive");}
try{
  for(const [hp,form,move,stage,armMove] of [
    [undefined,"cramorant_gulping","GULP_MISSILE_ARROKUDA",1,"charge_1"],
    [63,"cramorant_gorging","GULP_MISSILE_PIKACHU",0,"charge_0"],
  ]){
    const s=game(hp);
    assert.deepEqual(s.observe().own.team[0].charged_moves.map(x=>x.move_id),["DIVE","SURF"]);
    assert.equal(arm(s,armMove).own.team[0].gulp_form,form);
    assert.equal(s.observe(1).opponent.active_gulp_form,form);
    let step=s.step(["wait","charge_0"]);
    assert.equal(step.observation.phase,"shield");
    assert.equal(passive(s).length,0);
    step=s.step(["shield_yes","wait"]);
    assert.equal(passive(s).length,0);
    assert.equal(step.observation.own.team[0].gulp_form,form);
    s.step(["wait","wait"]);
    step=s.step(["wait","charge_0"]);
    const clock=step.observation.elapsed_ms;
    const bank=step.observation.own.team[0].energy_points;
    step=s.step(["shield_no","wait"]);
    assert.equal(step.observation.phase,"turn");
    assert.equal(step.observation.own.team[0].gulp_form,undefined);
    assert.equal(step.observation.elapsed_ms-clock,10000);
    assert.equal(step.observation.own.team[0].energy_points,bank);
    assert.equal(passive(s)[0].move_id,move);
    assert.equal(passive(s).length,1);
    assert.equal(s.observe(1).own.team[0].buffs[stage],stage===1?-1:-2);
    assert(!s.observe(1).opponent.revealed[0].seen_moves.includes(move));
  }
  const fainting=game(1);
  arm(fainting);
  fainting.step(["wait","charge_0"]);
  const afterFaint=fainting.step(["shield_no","wait"]);
  assert.equal(afterFaint.observation.phase,"replace");
  assert.equal(passive(fainting)[0].move_id,"GULP_MISSILE_PIKACHU");
  const switcher=game();
  arm(switcher);
  switcher.step(["switch_1","wait"]);
  assert.equal(switcher.observe().own.team[0].gulp_form,undefined);
  const {armedCramorantSwitches,betterRecommendation}=require("../pvpoke_team_practice_review.js");
  const unmoved=game(undefined,true,true).observe();
  assert.deepEqual(armedCramorantSwitches(unmoved,"charge_0"),[]);
  const visible=game(undefined,true,true);
  visible.step(["wait","charge_1"]);visible.step(["shield_no","wait"]);
  visible.step(["wait","wait"]); // Clear the existing post-charge lock before checking legal choices.
  const observed=visible.observe();
  const charge=observed.legal_actions.find(x=>x.startsWith("charge_"));
  assert(charge, "fixture must allow the player to fire a charged move");
  assert.equal(observed.opponent.active_gulp_form,"cramorant_gulping");
  const alternatives=armedCramorantSwitches(observed,charge);
  assert(alternatives.length);
  assert(alternatives.every(({action,target})=>
    observed.legal_actions.includes(action) && observed.own.team.some(row=>row.species===target)));
  assert.deepEqual(armedCramorantSwitches({...observed, phase:"shield"},charge),[]);
  assert.deepEqual(armedCramorantSwitches({...observed, legal_actions:[charge]},charge),[]);
  assert.deepEqual(armedCramorantSwitches(observed,"fast"),[]);
  // The native fixture supplies the actual legal switch and public species.
  // Synthetic rollout scores then exercise the same production release gate.
  const point={type:"switch",index:17,turn:observed.turn,fast_count:2,
    species:observed.own.team[observed.own.active_slot].species,
    opponent_gulp_form:observed.opponent.active_gulp_form,...alternatives[0]};
  const lost={outcome:"opponent_ko_win",hp_percent:0,shields:0,elapsed_ms:23000};
  const won={outcome:"self_ko_win",hp_percent:20,shields:0,elapsed_ms:22000};
  const suggested=betterRecommendation(point,won,lost,lost,null);
  assert.equal(suggested.type,"switch");
  assert.equal(suggested.target,alternatives[0].target);
  assert(!("action" in suggested) && !("index" in suggested));
  assert.equal(betterRecommendation(point,won,won,lost,null),null);
  assert.equal(betterRecommendation(point,won,lost,won,null),null);
  assert.equal(betterRecommendation(point,won,null,lost,null),null);

  const mirrored=game(undefined,true,true);
  mirrored.step(["wait","charge_1"]);mirrored.step(["shield_no","wait"]);
  assert.equal(mirrored.observe().opponent.active_gulp_form,"cramorant_gulping");
  assert.equal(mirrored.observe().own.team.some(p=>p.gulp_form),false);
  assert.equal(game(undefined,false).response().info.outcome,"unsupported","Offline/RL policy unchanged");
  console.log("Cramorant native practice: two forms, shield/no shield, effect, instant clock, no energy cost, switch reset, public scope, RL boundary PASS");
}finally{fs.rmSync(work,{recursive:true,force:true});}
