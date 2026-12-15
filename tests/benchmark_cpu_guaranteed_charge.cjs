"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const {performance}=require("node:perf_hooks");
const {publicStatEnvelope,chargedDamageBounds,chooseGuaranteedCharge}=require("../pvpoke_cpu_guaranteed_charge_candidate.cjs");
const root=path.join(__dirname,"..");
process.env.PVP_PVPOKE_SOURCE=path.join(root,"vendor/pvpoke");
const {createTeamSession,chooseTeamCpu}=require("../pvpoke_rl_team_native.js");
const rows=require("./fixtures/strategy_rows.json"),gmPath=path.join(__dirname,"fixtures/strategy_gamemaster.json"),gm=require(gmPath);
const pokemonJs=fs.readFileSync(path.join(root,"vendor/pvpoke/src/js/pokemon/Pokemon.js"),"utf8");
const cpms=JSON.parse(pokemonJs.match(/var cpms\s*=\s*(\[[^\]]+\])/)[1]).slice(0,101);
const dcSource=fs.readFileSync(path.join(root,"vendor/pvpoke/src/js/battle/DamageCalculator.js"),"utf8");
const effect=vm.runInNewContext(dcSource+"\nDamageCalculator.getEffectiveness");
const data=new Map(gm.pokemon.map(x=>[x.speciesId,x])),moves=new Map(gm.moves.map(x=>[x.moveId,x]));
const publicEnvelope=new Map(rows.map(row=>{
 const d=data.get(row.species);return [row.species,publicStatEnvelope(d.baseStats.hp,d.baseStats.def,cpms)];
}));
const prep=(slots,side)=>slots.map(i=>({...rows[i],combatant_id:side+i,roster_clause_id:rows[i].species}));
const seeds=[409303,600781,753467,881099,1108913,1548641,2015531,2454097];
const rosters=[[[0,5,1],[3,4,2]],[[1,4,2],[5,0,3]],[[2,5,4],[1,0,3]],
  [[3,4,1],[2,5,0]],[[4,5,0],[1,3,2]],[[5,3,0],[4,1,2]]];
function simulate(a,b,seed,special,experiment){
 const ownTeam=prep(a,"a"),otherTeam=prep(b,"b"),ownBySpecies=new Map(ownTeam.map(x=>[x.species,x]));
 const game=createTeamSession({schema:"rl-private-3v3-handoff-v1",ruleset_id:"great-league-v1",
   own_team:ownTeam,opponent_team:otherTeam},{gamemasterPath:gmPath,seed,
   ...(special?{shields:[2,0],initial:[[{energy_points:100}],[{hp_points:60}]]}:{})});
 let state=game.response(),count=0,overrides=0,eligible=0,maxDecision=0;
 while(state.observation&&count++<1500){
  const pub=game.observe(0),opp=game.observe(1),before=performance.now();
  const baseline=chooseTeamCpu(pub);
  let action=baseline;
  if(experiment&&baseline.startsWith("charge_")&&pub.legal_actions.filter(x=>x.startsWith("charge_")).length>1&&pub.opponent.shields===0){
   eligible++;
   const env=publicEnvelope.get(pub.opponent.active_species);
   action=chooseGuaranteedCharge(pub,{possibleMaxHp:env?.possibleMaxHp,assessDamage:({ownSpecies,attackStage,candidateMove,opponentSpecies})=>{
    const own=ownBySpecies.get(ownSpecies),atk=data.get(ownSpecies),def=data.get(opponentSpecies),m=moves.get(candidateMove);
    if(!env||!own||!atk||!def||!m||m.damageMethod||atk.formChange||def.formChange||
       /_(shadow|mega|primal)/.test(ownSpecies+" "+opponentSpecies))return null;
    return chargedDamageBounds({attack:(atk.baseStats.atk+own.atk)*cpms[(own.level-1)*2],ownAttackStage:attackStage,
     defense:env.baseDefense,power:m.power,stab:atk.types.includes(m.type)?1.2000000476837158203125:1,
     effectiveness:effect(m.type,def.types.filter(x=>x!=="none")),divisor:gm.settings.buffDivisor});
   }})??baseline;
  }
  maxDecision=Math.max(maxDecision,performance.now()-before);
  if(action!==baseline)overrides++;
  assert(pub.legal_actions.includes(action));const other=chooseTeamCpu(opp);assert(opp.legal_actions.includes(other));
  state=game.step([action,other]);
 }
 assert.equal(state.observation,null);
 return {terminal:state.info.outcome,turns:state.info.turns,elapsed:state.info.elapsed_ms,overrides,eligible,maxDecision};
}
const summary={};
for(const special of [false,true]){
 const s=summary[special]={baseline:{},candidate:{},eligible:0,overrides:0,flips:0,peakDecisionMs:[0,0]};
 for(const seed of seeds)for(const [a,b] of rosters){
  const x=simulate(a,b,seed,special,false),y=simulate(a,b,seed,special,true);
  s.baseline[x.terminal]=(s.baseline[x.terminal]||0)+1;s.candidate[y.terminal]=(s.candidate[y.terminal]||0)+1;
  s.eligible+=y.eligible;s.overrides+=y.overrides;s.flips+=+(x.terminal!==y.terminal);
  s.peakDecisionMs=[Math.max(s.peakDecisionMs[0],x.maxDecision),Math.max(s.peakDecisionMs[1],y.maxDecision)];
  if(!y.overrides)assert.deepEqual([x.terminal,x.turns,x.elapsed],[y.terminal,y.turns,y.elapsed]);
 }
}
console.log(JSON.stringify(summary,null,2));
