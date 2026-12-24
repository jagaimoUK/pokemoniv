"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),crypto=require("node:crypto");
const path=require("node:path");
// Runtime modules may be mounted separately; fixture data still lives beside this test.
const runtimeRoot=process.env.PVP_TEST_APP_ROOT || path.resolve(__dirname,"..");
const fromRuntime=name=>require.resolve(path.join(runtimeRoot,name));
const {createSwitchCatchObserver}=require(fromRuntime("pvpoke_switch_catch_observer.js"));
const views=()=>{
 const previous={seq:10,turn:10,kind:"fast",actor:"opponent",species:"enemy"};
 const swap={seq:11,turn:11,kind:"switch",actor:"self",species:"bench",previous_species:"lead",forced:false};
 const announce={seq:12,turn:11,kind:"charge_announced",actor:"opponent",species:"enemy"};
 const hit={seq:13,turn:11,kind:"charged",actor:"opponent",species:"enemy",move_id:"DRILL_PECK",shielded:false};
 const view=(phase,turn,elapsed,slot,clock,hp,recent_events,legal_actions)=>({phase,turn,elapsed_ms:elapsed,
  opponent:{active_species:"enemy"},own:{active_slot:slot,switch_timer_ms:clock,shields:2,
    team:["lead","bench","third"].map((species,i)=>({species,combatant_id:species,max_hp:100,hp:hp[i]}))},
  recent_events,legal_actions});
 return [
  view("turn",11,5000,0,0,[100,100,100],[previous],["fast","switch_1"]),
  view("shield",11,5000,1,45000,[100,100,100],[previous,swap,announce],["shield_no","shield_yes"]),
  view("turn",12,15000,1,35500,[100,48,100],[previous,swap,announce,hit],["fast"]),
 ];
};
const expected={kind:"observed_switch_catch",turn:11,seq:13,target:"bench",move:"DRILL_PECK",own_hp_lost:52};
test("only construction can observe a late switch catch beyond the practice clock",()=>{
 const [a,b,c]=views();
 for(const v of [a,b,c]) v.elapsed_ms+=240000;
 for(const construction of [false,true]){
  const observer=construction ? createSwitchCatchObserver({maxTurn:541,maxElapsedMs:270000}) : createSwitchCatchObserver();
  assert.equal(observer.observe(a,b,"switch_1"),null);
  assert.deepEqual(observer.observe(b,c,"shield_no"),construction?expected:null);
 }
});
test("only a completed same-target, unshielded resolution of the announced charge is observed",()=>{
 const [a,b,c]=views(), observer=createSwitchCatchObserver();
 assert.equal(observer.observe(a,b,"switch_1"),null);
 assert.deepEqual(observer.observe(b,c,"shield_no"),expected);
 assert.equal(observer.observe(b,c,"shield_no"),null);
 assert.deepEqual(Object.keys(expected).sort(), ["kind","move","own_hp_lost","seq","target","turn"]);
});
const faults={
 wrong_hit_turn:([a,b,c])=>{c.recent_events[3].turn=12;},
 wrong_prompt_turn:([a,b,c])=>{b.turn=12;},
 wrong_final_turn:([a,b,c])=>{c.turn=13;},
 wrong_move_source:([a,b,c])=>{c.recent_events[3].species="not-enemy";},
 wrong_receive_slot:([a,b,c])=>{c.own.active_slot=0;},
 duplicate_own_species:([a,b,c])=>{a.own.team[2].species="bench";},
 wrong_receive_id:([a,b,c])=>{c.own.team[1].combatant_id="other";},
 wrong_hurt_slot:([a,b,c])=>{c.own.team[0].hp=99;},
 passive:([a,b,c])=>{c.recent_events.push({seq:14,turn:11,kind:"passive",actor:"opponent"});},
 next_mechanic:([a,b,c])=>{c.recent_events[3].kind="fast";},
 shield:([a,b,c])=>{c.recent_events[3].shielded=true;c.own.shields=1;},
 clock:([a,b,c])=>{c.own.switch_timer_ms=0;},
 reused_seq:([a,b,c])=>{c.recent_events[3].seq=12;},
 seq_gap:([a,b,c])=>{c.recent_events[3].seq=14;},
 missing_anchor:([a,b,c])=>{c.recent_events=c.recent_events.slice(3);},
 forced:([a,b,c])=>{b.recent_events[1]={...b.recent_events[1],forced:true};},
 fainted_old:([a,b,c])=>{a.own.team[0].hp=0;b.own.team[0].hp=0;},
 blocked_switch:([a,b,c])=>{a.legal_actions=["wait"];},
 shield_count:([a,b,c])=>{c.own.shields=1;},
 wrong_own_hp_before_prompt:([a,b,c])=>{b.own.team[1].hp=99;},
};
for(const [label,corrupt] of Object.entries(faults))test(label+" is unverified and consumes pending",()=>{
 const v=views();
 corrupt(v);
 const [a,b,c]=v, observer=createSwitchCatchObserver();
 assert.equal(observer.observe(a,b,"switch_1"),null);
 assert.equal(observer.observe(b,c,"shield_no"),null);
 assert.equal(observer.observe(...views().slice(1),"shield_no"),null);
});
test("wrong preceding prompt, explicit reset, declined event, or older state cannot be reused",()=>{
 const [a,b,c]=views(), observer=createSwitchCatchObserver();
 for(const abandon of [
  ()=>observer.observe({...b,elapsed_ms:5001},c,"shield_no"),
  ()=>observer.observe(b,c,"shield_yes"),
  ()=>observer.observe(b,null,"shield_no"),
  ()=>observer.reset(),
 ]){
  assert.equal(observer.observe(a,b,"switch_1"),null);
  abandon();
  assert.equal(observer.observe(b,c,"shield_no"),null);
 }
});
const datasets = [{
 name:"committed synthetic",
 path:path.join(__dirname,"fixtures","strategy_gamemaster.json"),
 sha:"70b35b855df04cb1b4be77ccc60580ec1488acc2d8b51e72075e78b354c39e9d",
}];
if(process.env.TASK86_APPROVED_DATA_DIR)datasets.push({
 name:"approved pinned",
 path:path.join(process.env.TASK86_APPROVED_DATA_DIR,"gamemaster.json"),
 sha:"51e2fdfa03995046f45c33211d418d24e37f9f971514cf01ce229c5592b1a776",
});
const mkRows=prefix=>require("./fixtures/strategy_rows.json").map(r=>({...r,
 combatant_id:prefix+r.species,roster_clause_id:r.species}));
const nativeFile=fromRuntime("pvpoke_rl_team_native.js");
const runnerFile=fromRuntime("pvpoke_party_continuity.js");

function checkFile(data){
 assert.equal(crypto.createHash("sha256").update(fs.readFileSync(data.path)).digest("hex"),data.sha);
}

for(const data of datasets)test(data.name+": integrated #54 native cell emits #284 catch only on matching unshielded resolution",()=>{
 checkFile(data);
 const native=require(nativeFile), oldCache=require.cache[runnerFile];
 const rows=mkRows("oracle-");
 function trial(action,shield){
  let ownDecision=0;
  const prefix=Array.from({length:5},()=>["fast","wait"]).flat().concat(action,shield);
  // Unit harness chooses the player's existing #284 actions only. The real
  // Native receives/executes them and the original CPU chooser handles the
  // opponent. This fixture-only hook is not in the worker or HTTP contract.
  require.cache[nativeFile].exports={
   ...native,
   chooseTeamCpu(view){
    return view.own.team[0].species==="quagsire"&&ownDecision<prefix.length?
      prefix[ownDecision++]:native.chooseTeamCpu(view);
   }
  };
  delete require.cache[runnerFile];
  const {evaluatePartyContinuity}=require(runnerFile);
  return evaluatePartyContinuity({
   gamemasterPath:data.path, expectedSha256:data.sha, rulesetId:"cp1500-lv50-v1",seed:13,
   maxDecisions:12, candidates:[{id:"own",roster:rows.slice(0,3)}],
   cases:[{id:"enemy",roster:rows.slice(3)}],
  }).rows[0];
 }
 try{
  const caught=trial("switch_2","shield_no");
  assert.deepEqual(caught.evidence.switch_catch,{
   seq:13,turn:11,side:"opponent",species:"fearow",move:"DRILL_PECK",into:"azumarill"});
  assert.equal(trial("wait","shield_no").evidence.switch_catch,undefined);
  assert.equal(trial("switch_2","shield_yes").evidence.switch_catch,undefined);
 }finally{
  require.cache[nativeFile].exports=native;
  if(oldCache)require.cache[runnerFile]=oldCache;
  else delete require.cache[runnerFile];
 }
});

for(const data of datasets)test(data.name+": held-out full-health t10 switch without a charge is not a catch",()=>{
 checkFile(data);
 const {createTeamSession,chooseTeamCpu}=require(nativeFile);
 const rows=mkRows("held-");
 const handoff={schema:"rl-private-3v3-handoff-v1",ruleset_id:"cp1500-lv50-v1",
  own_team:[rows[2],rows[5],rows[1]],opponent_team:[rows[4],rows[3],rows[0]]};
 const b=createTeamSession(handoff,{gamemasterPath:data.path,seed:137,practiceSwipe:true,practiceCramorant:true});
 let v=b.observe(0), mark=0, enemyFast=0, intervened=false;
 const observer=createSwitchCatchObserver();
 for(let n=0;n<160&&v;n++){
  const prior=v, base=chooseTeamCpu(prior);
  let action=base;
  if(!intervened&&prior.phase==="turn"&&prior.legal_actions.includes("switch_1")&&
     !base.startsWith("switch_")&&enemyFast>=4){
   assert.equal(prior.turn,10); action="switch_1"; intervened=true;
  }
  const info=b.step([action,chooseTeamCpu(b.observe(1))]); v=info.observation;
  assert.equal(observer.observe(prior,v,action),null);
  for(const e of (v?.recent_events||[]).filter(e=>e.seq>mark)){
   mark=e.seq;
   if(e.actor==="opponent"&&["switch","charged","faint"].includes(e.kind))enemyFast=0;
   if(e.actor==="opponent"&&e.kind==="fast")enemyFast++;
  }
 }
 assert(intervened);
});

test("single observer per Native cell; calls contain ordinary public views only",()=>{
 const data=datasets[0];
 checkFile(data);
 const observerFile=fromRuntime("pvpoke_switch_catch_observer.js"),
  real=require(observerFile), previous=require.cache[runnerFile], callCounts=[];
 require.cache[observerFile].exports={
  createSwitchCatchObserver(){
   const observer=real.createSwitchCatchObserver(),i=callCounts.push(0)-1;
   return {
    observe(before,after,action){
     callCounts[i]++;
     for(const view of [before,after]){
      assert(view?.own?.team); assert(view?.opponent?.revealed);
      for(const key of ["seed","decisions","randomness","state","handoff","privateReplay"])
       assert(!Object.hasOwn(view,key));
      for(const key of ["team","energy_points","switch_timer_ms","combatant_id"])
       assert(!Object.hasOwn(view.opponent,key));
     }
     return observer.observe(before,after,action);
    }
   };
  }
 };
 delete require.cache[runnerFile];
 try{
  const {evaluatePartyContinuity}=require(runnerFile),rows=mkRows("isolated-");
  const members=(...order)=>order.map(i=>rows[i]);
  const r=evaluatePartyContinuity({gamemasterPath:data.path,expectedSha256:data.sha,rulesetId:"cp1500-lv50-v1",
   seed:31,maxDecisions:2,
   candidates:[{id:"A",roster:members(0,4,5)},{id:"B",roster:members(1,4,5)}],
   cases:[{id:"X",roster:members(1,3,2)},{id:"Y",roster:members(3,1,2)}]});
  assert.deepEqual(callCounts,[2,2,2,2]);
  assert.deepEqual(r.rows.map(row=>row.reason),Array(4).fill("decision_budget"));
  assert(r.rows.every(row=>row.evidence.switch_catch===undefined));
 }finally{
  require.cache[observerFile].exports=real;
  if(previous)require.cache[runnerFile]=previous;
  else delete require.cache[runnerFile];
 }
});
