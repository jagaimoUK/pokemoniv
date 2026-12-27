"use strict";
// Holdout offline harness only. No endpoint, production policy or mechanics changes.
const assert=require("node:assert/strict"), fs=require("node:fs"), path=require("node:path"), vm=require("node:vm");
const {performance}=require("node:perf_hooks");
const root=path.join(__dirname,"..");
process.env.PVP_PVPOKE_SOURCE=path.join(root,"vendor/pvpoke");
const {createTeamSession,chooseTeamCpu}=require("../pvpoke_rl_team_native.js");
const {chooseReplacementCandidate}=require("../pvpoke_cpu_replacement_candidate.cjs");
const rows=require("./fixtures/strategy_rows.json");
const gamemasterPath=path.join(__dirname,"fixtures","strategy_gamemaster.json");
const catalog=require(gamemasterPath);
const typesPath=path.join(root,"vendor/pvpoke/src/js/battle/DamageCalculator.js");
const typeEffect=vm.runInNewContext(fs.readFileSync(typesPath,"utf8")+"\nDamageCalculator.getEffectiveness");
const species=new Map(catalog.pokemon.map(p=>[p.speciesId,p]));
const moves=new Map(catalog.moves.map(m=>[m.moveId,m]));
const bandCache=new Map();
function assess(own,fast,foe){
 const k=[own,fast,foe].join("/");
 if(bandCache.has(k))return bandCache.get(k);
 const a=species.get(own), b=species.get(foe), f=moves.get(fast);
 if(!a||!b||!f||a.formChange||b.formChange)return undefined;
 const types=p=>p.types.filter(t=>t!=="none");
 // Treat any potentially super-effective legal fast or charged type as a veto.
 // No opponent moveset, IV, energy, future move or bench is consulted.
 const possible=[...new Set([...(b.fastMoves||[]),...(b.chargedMoves||[]),...(b.eliteMoves||[])])].map(id=>moves.get(id));
 if(!possible.length||possible.some(x=>!x?.type))return undefined;
 const offense=typeEffect(f.type,types(b));
 const incoming=Math.max(...possible.map(x=>typeEffect(x.type,types(a))));
 const result=incoming>1.001||offense<.999?"unfavorable":offense>1.001?"favorable":"neutral";
 bandCache.set(k,result);
 return result;
}
const prepare=(indices,side)=>indices.map(i=>({...rows[i],combatant_id:side+i,roster_clause_id:rows[i].species}));
function run(left,right,seed,intervention,revised,metrics,forceOpening=false){
 const handoff={schema:"rl-private-3v3-handoff-v1",ruleset_id:"great-league-v1",own_team:prepare(left,"a"),opponent_team:prepare(right,"b")};
 const initial=intervention?[[{hp_points:1},{hp_points:35},{hp_points:105}],[]]:[[],[]];
 const game=createTeamSession(handoff,{gamemasterPath,seed,initial});
 let result=game.response(), decisions=0, overrides=0, hardCounterChecks=0;
 if(forceOpening){
  for(let i=0;i<10&&game.observe(0)?.phase==="turn";i++){
   const other=game.observe(1); result=game.step(["wait",other.legal_actions.includes("fast")?"fast":"wait"]);
  }
  assert.equal(result.observation?.phase,"replace","scenario must exercise actual forced replacement");
 }
 while(result.observation && decisions++<1500){
  const pub=game.observe(0), other=game.observe(1);
  const then=performance.now(), baseline=chooseTeamCpu(pub);
  const action=revised&&pub.phase==="replace"&&baseline.startsWith("switch_")?chooseReplacementCandidate(pub,assess):baseline;
  metrics.push(performance.now()-then);
  if(action!==baseline)overrides++;
  if(revised&&pub.phase==="replace"&&baseline.startsWith("switch_")&&pub.legal_actions.length===2){
   const first=pub.own.team[Number(baseline.at(-1))];
   const fallback=pub.legal_actions.find(x=>x!==baseline);
   const second=pub.own.team[Number(fallback.at(-1))];
   if(assess(first.species,first.fast_move,pub.opponent.active_species)==="favorable"&&
      assess(second.species,second.fast_move,pub.opponent.active_species)==="unfavorable"&&
      second.hp/second.max_hp>=first.hp/first.max_hp+.25){
    assert.equal(action,baseline);hardCounterChecks++;
   }
  }
  assert.ok(pub.legal_actions.includes(action));const enemy=chooseTeamCpu(other);assert.ok(other.legal_actions.includes(enemy));
  result=game.step([action,enemy]);
 }
 assert.ok(!result.observation,"Harness cap reached, not a result");
 return {outcome:result.info.outcome,turns:result.info.turns,elapsed:result.info.elapsed_ms,overrides,hardCounterChecks};
}
const holds=[12893,24937,50771,112919,122663,231569,412441,548671];
const rosters=[
 [[0,1,4],[2,3,5]],[[1,5,2],[0,4,3]],[[2,3,4],[1,0,5]],
 [[3,0,2],[4,1,5]],[[4,1,3],[5,2,0]],[[5,0,4],[3,2,1]],
];
const rank={self_ko_win:1,opponent_ko_win:-1,simultaneous_ko:0};
let counts={}, latencies={base:[],candidate:[]}, actualFlips=[];
for(const intervention of [false,true]){
 const ctx=String(intervention),summary=counts[ctx]={base:{},candidate:{},overrides:0,exercisedPairs:0,changedOutcome:0,timedOutPairs:0,baseTurns:0,candidateTurns:0,baseClock:0,candidateClock:0};
 for(let i=0;i<holds.length;i++)for(const [a,b] of rosters){
  const pair=[run(a,b,holds[i],intervention,false,latencies.base),run(a,b,holds[i],intervention,true,latencies.candidate)];
  const [x,y]=pair;
  for(const [side,res] of [["base",x],["candidate",y]])summary[side][res.outcome]=(summary[side][res.outcome]||0)+1;
  summary.baseTurns+=x.turns;summary.candidateTurns+=y.turns;summary.baseClock+=x.elapsed;summary.candidateClock+=y.elapsed;
  if(y.overrides){summary.overrides+=y.overrides;summary.exercisedPairs++;}
  else assert.deepEqual({...y,hardCounterChecks:0},x,"identical terminal state without intervention");
  if(x.outcome==="timeout"||y.outcome==="timeout")summary.timedOutPairs++;
  if(x.outcome!==y.outcome){summary.changedOutcome++;actualFlips.push({seed:holds[i],a,b,intervention,baseline:x.outcome,candidate:y.outcome,
    koDelta:(rank[y.outcome]??null)==null||(rank[x.outcome]??null)==null?null:rank[y.outcome]-rank[x.outcome]});}
 }
}
// Counterexample: an opposing Clodsire's public Ground coverage vetoes a
// healthy Fearow over the existing injured Quagsire, despite a 95pp HP gap.
const veto={phase:"replace",legal_actions:["switch_1","switch_2"],own:{team:[null,
 {species:"quagsire",fast_move:"MUD_SHOT",hp:5,max_hp:100},{species:"fearow",fast_move:"PECK",hp:100,max_hp:100}]},
 opponent:{active_species:"clodsire"}};
assert.equal(assess("quagsire","MUD_SHOT","clodsire"),"favorable");
assert.equal(assess("fearow","PECK","clodsire"),"unfavorable");
assert.equal(chooseReplacementCandidate(veto,assess),"switch_1");
const counterPairs=holds.map(seed=>[run([2,0,3],[1,4,5],seed,true,false,[],true),run([2,0,3],[1,4,5],seed,true,true,[],true)]);
assert(counterPairs.every(([a,b])=>b.hardCounterChecks>0&&a.outcome===b.outcome));
const hardCounter={pairs:counterPairs.length,vetoes:counterPairs.reduce((a,p)=>a+p[1].hardCounterChecks,0),
 outcomes:counterPairs.map(p=>[p[0].outcome,p[1].outcome])};
const quantile=(a,f)=>[...a].sort((x,y)=>x-y)[Math.floor((a.length-1)*f)];
console.log(JSON.stringify({pairsPerStratum:holds.length*rosters.length,counts,actualFlips,hardCounter,
 latenciesMs:Object.fromEntries(Object.entries(latencies).map(([k,a])=>[k,{decisions:a.length,p50:quantile(a,.50),p95:quantile(a,.95),p99:quantile(a,.99)}]))},null,2));
