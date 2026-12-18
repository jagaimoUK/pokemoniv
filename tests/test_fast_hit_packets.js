"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const source=fs.readFileSync(path.join(__dirname,"..","pvpoke_team_battle_ui.py"),"utf8");
const section=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
const profile=fs.readFileSync(path.join(__dirname,"..","practice","fast-count","fast-hit-visual.mjs"),"utf8")
  .replace("export function selectFastHitVisual(","function selectFastHitVisual(");
const count=fs.readFileSync(path.join(__dirname,"..","practice","fast-count","battle-count.mjs"),"utf8")
  .replace("export function createBattleCount(","function createBattleCount(");
const impl=[profile,count,section("function clearImpact(id)","function drawCenter()"),
  section("function packetFastImpacts(","function localPrompt("),
  section("function chargeRounds(","function chargeReadiness("),
  section("function renderFastCount(","function resetFastCount(")].join("\n");
const fixture=`
let now=0,id=0,reduced=false,fastCountExercise=null;
const timed=new Map(),fx=[],sounds=[],launches=[],activity=[],nodes={},impacts=new Map();
function setTimeout(fn,delay){timed.set(++id,{fn,at:now+delay});return id;}
function clearTimeout(token){timed.delete(token);}
function tick(ms){
  const end=now+ms;
  while(timed.size){
    const [token,job]=[...timed.entries()].sort((a,b)=>a[1].at-b[1].at)[0];
    if(job.at>end)break;
    now=job.at;timed.delete(token);job.fn();
  }
  now=end;
}
const $=id=>nodes[id]??={style:{},dataset:{},animate(){fx.push([id,this.dataset.seq,now]);return {cancel(){}};}};
const matchMedia=()=>({matches:reduced}),t=ja=>ja;
const moves={WATER_GUN:{cooldown:500},LICK:{cooldown:500},BUBBLE:{cooldown:1500}};
const playAttack=(...args)=>sounds.push([...args,now]),pendingSounds=new Map(),openingAudioCycle=4;
let current={battle_id:'b',revision:0},lastVisual=null,fastSyncBoundary=null,pausedAt=null;
let document={hidden:false};
const fighterIdentity=()=>{},showFighterEffect=(...args)=>activity.push(args);
const showCenterMoves=()=>{},playBattleCue=(kind,...args)=>{if(kind==='windup')launches.push([...args,now]);};
const e=(seq,turn,actor='self',kind='fast',move_id=actor==='self'?'WATER_GUN':'LICK')=>
  ({seq,turn,actor,kind,move_id,species:actor==='self'?'own':'foe',shielded:false});
function v(revision,turn,events,{foe='foe',hp=100,fast_timing=[]}={}){
   current.revision=revision;
   return updateFighters({turn,recent_events:events,fast_timing,opponent:{active_species:foe}},{species:'own',hp},{hp_bucket_5pct:100});
}
v(0,1,[]);
const a={...e(1,1),ui_hit_effect:{kind:'super',target_species:'foe'}};
const b={...e(2,1,'opponent'),ui_hit_effect:{kind:'resisted',target_species:'own'}};
const first=v(1,2,[a,b,a]);
assert.deepEqual(launches.map(x=>x[0]),['self','opponent']);
assert.deepEqual(activity.filter(x=>x[1]==='fast').map(x=>x[0]),['own','enemy']);
tick(FAST_WINDUP_MS-1);
assert.equal(fx.length+sounds.length+first.size,0);
assert($('own-hit-label').hidden&&$('enemy-hit-label').hidden);
v(1,2,[a,b]);v(0,1,[]);v(30,1,[a,b]);
tick(1);
assert.deepEqual([...first],[1,2]);
assert.deepEqual(fx.map(x=>x.slice(0,2)),[['hit-spark','1'],['hit-own','2']]);
assert.deepEqual(sounds.map(x=>x[0]),['self','opponent']);
assert.equal($('hit-spark').dataset.fastStyle,'shot');
assert.equal($('hit-own').dataset.fastStyle,'sweep');
assert.equal($('own-hit-label').textContent,'いまひとつ…');
assert.equal($('enemy-hit-label').textContent,'効果ばつぐん！');
tick(330);assert($('own-hit-label').hidden&&$('enemy-hit-label').hidden);
// A delayed packet, an overlapping revision and a burst must remain countable.
const three=[e(5,4),e(3,2),e(4,3),e(4,3)];
const shown=v(2,4,[a,b,...three]);tick(30);
v(3,5,[...three,e(6,5,'opponent')]);tick(1100);
assert.deepEqual([...shown],[3,4,5]);
assert.deepEqual(fx.map(x=>x[1]),['1','2','3','6','4','5']);
assert.equal(launches.length,6);assert.equal(sounds.length,6);
assert.equal(new Set(sounds.map(x=>x[3])).size,6);
assert.equal(new Set(launches.map(x=>x[1])).size,6);
assert(fx[4][2]-fx[2][2]>=180&&fx[5][2]-fx[4][2]>=180);
v(4,10,[e(7,5),e(8,9,'observer'),e(9,9,'self','passive'),
  e(10,9,'self','fast',''),e(11,9),e(11,9,'opponent'),e(12,11),e(13,9,'self','charge_announced')],{hp:55});
tick(500);assert.equal(launches.length,6);assert.equal(fx.length,6);
assert(!activity.some(([side,kind,rev])=>kind==='hit'&&rev===4));
const pending=v(5,11,[e(14,10)]);tick(20);
fastSyncBoundary={battle:'b',revision:6};
assert.deepEqual([...v(6,12,[e(14,10),e(15,11)])],[]);
tick(500);assert.equal(pending.size,0);assert.equal(fx.length,6);
v(7,13,[e(15,11),e(16,12)]);tick(500);assert.equal(fx.length,7);
document.hidden=true;v(8,14,[e(17,13)]);document.hidden=false;
pausedAt=1;v(9,15,[e(18,14)]);pausedAt=null;
reduced=true;v(10,16,[e(18,14),e(19,15)]);tick(FAST_WINDUP_MS);
assert.equal(fx.length,7);assert.equal($('hit-spark').dataset.visible,'true');
assert.equal(sounds.length,8);clearFastImpact();assert.equal(timed.size,0);reduced=false;
// KO with the same defender is visible. Never attach the old hit to a replacement.
v(11,17,[e(20,16),e(21,17,'opponent','faint')]);tick(500);
assert.equal(fx.length,8);assert.match(sounds.at(-1)[3],/:20$/);
v(12,18,[e(22,17)]);tick(35);
v(13,19,[e(23,18),e(24,19,'opponent','switch')],{foe:'replacement'});tick(500);
v(14,20,[e(25,19)],{foe:'unknown replacement'});tick(500);
assert.equal(fx.length,8);assert.equal(sounds.length,9);
// Existing public start, held in two observations, is a single launch.
const start={actor:'opponent',turns:3,left:2,started_turn:20};
v(15,21,[],{fast_timing:[start]});tick(500);
v(16,22,[],{fast_timing:[{...start,left:1}]});tick(500);
assert.equal(fx.length,8);assert.equal(launches.at(-1)[2].move,null);
const n=launches.length;
v(17,23,[e(26,22,'opponent','fast','BUBBLE')]);
assert.equal(launches.length,n);assert.equal(fx.length,9);
clearFastImpact();assert.equal(timed.size,0);
const ko=e(27,23),lastHit=v(18,24,[ko]);
tick(20);
v(19,24,[ko,e(28,24,'opponent','faint')]);
tick(500);
assert.deepEqual([...lastHit],[27]);
assert.equal(fx.filter(x=>x[1]==='27').length,1);
assert.equal(sounds.filter(x=>x[3].endsWith(':27')).length,1);
for(const cancel of [false,true]){
  const own={team:[{species:'own'}],active_slot:0},opponent={active_species:'foe'};
  const opening={schema:'rl-native-3v3-v1',phase:'turn',turn:1,recent_events:[],own,opponent};
  current={battle_id:'count'+cancel,revision:0,status:'battle',observation:opening};
  const collector=createBattleCount(current,{side:'self',species:'own',moveId:'WATER_GUN',
    oneTurnMoveIds:['WATER_GUN'],requirePresentedHits:true});
  fastCountExercise={battleId:current.battle_id,side:'self',collector};
  updateFighters(opening,own.team[0]);
  const events=[a,b],view={...opening,turn:2,recent_events:events};
  current={...current,revision:1,observation:view};
  renderFastCount(updateFighters(view,own.team[0]));renderFastCount();
  if(cancel)clearFastImpact();else tick(400);
  assert.equal(fastCountExercise.frames.length,0,'no extra render needed to ingest the last hit');
  assert.equal(collector.current().state,cancel?'unverified':'observing');
  current={...current,revision:2,observation:{...view,recent_events:[...events,e(3,2,'self','switch')]}};
  renderFastCount();
  collector.ingest({...current,status:'terminated',observation:null,revision:3});
  if(cancel)assert.equal(collector.current().state,'unverified');
  else assert.equal(collector.answer(1).correct,true);
}
for(const cost of [20,30,35,40,45,60]){
  for(const energy of [-1,0,cost-1,cost,cost+1,2*cost,3*cost,99,100,101]){
    const E=Math.max(0,Math.min(100,energy)),{rounds,nextPercent}=chargeRounds(energy,cost);
    assert.equal(rounds,Math.floor(E/cost));
    assert(Math.abs(nextPercent/100-(E-rounds*cost)/cost)<1e-8);
    assert.equal(chargeFill(rounds,nextPercent).startsWith('linear-gradient(to top,'),nextPercent>0);
  }
}
assert.equal(chargeFill(0,0),'transparent');
assert.equal(new Set([1,2,3,4,5].map(i=>chargeFill(i,0))).size,5);
for(const invalid of [0,-1,NaN,undefined])assert.deepEqual(chargeRounds(90,invalid),{rounds:0,nextPercent:0});
console.log('presented-only grading, charge cost boundaries, five layers and energy cap: PASS');
console.log('confirmed launches, timed impacts, bursts, recovery, cancellation, reduced motion and KO: PASS');
`;
vm.runInNewContext(impl+fixture,{assert,console});
