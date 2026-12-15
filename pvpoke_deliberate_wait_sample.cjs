"use strict";

// Fixed sample, not a saved-replay contract. The trusted
// dependencies below must come from the existing verified local engine
// loader; a request supplies only the preset selector and explicit opt-in.
const {isDeepStrictEqual:eq}=require("node:util");
const crypto=require("node:crypto"),fs=require("node:fs");
const PRESET="quagsire-hold-or-swap-fixed-gl-v1";
const RULESET="cp1500-lv50-v1", ENGINE="d6d2004ee3c450ee2e8dfe350e7a60534c100945";
const MASTER="51e2fdfa03995046f45c33211d418d24e37f9f971514cf01ce229c5592b1a776";
const SEED=31, PREFIX=39, MAX_WAIT_TURNS=8, MAX_WINDOW_MS=15000, MAX_CPU_WALL_MS=1800;
const LEAD=0, RESERVE=1, SWITCH="switch_1";
class Unverified extends Error {}
const reject=reason=>{throw new Unverified(reason);};
const side=(species,fast,charged1,charged2,level,cp)=>({
 species,fast,charged1,charged2,atk:0,def:15,hp:15,level,cp,
 combatant_id:"exercise-"+species,roster_clause_id:species,
});
const makeHandoff=()=>({
 schema:"rl-private-3v3-handoff-v1",ruleset_id:RULESET,
 own_team:[
  side("quagsire","MUD_SHOT","AQUA_TAIL","STONE_EDGE",28.5,1476),
  side("skarmory","STEEL_WING","SKY_ATTACK","BRAVE_BIRD",27,1476),
  side("wigglytuff","CHARM","ICY_WIND","SWIFT",29.5,1481),
 ],
 opponent_team:[
  side("fearow","PECK","DRILL_PECK","DRILL_RUN",28,1476),
  side("clodsire","POISON_STING","STONE_EDGE","EARTHQUAKE",30,1496),
  side("azumarill","BUBBLE","ICE_BEAM","PLAY_ROUGH",45.5,1499),
 ],
});
function verifyData(path){
 const fd=fs.openSync(path,"r");
 try {
  const stat=fs.fstatSync(fd);
  if(!stat.isFile()||stat.size<1||stat.size>5*1024*1024) reject("version_mismatch");
  const bin=Buffer.allocUnsafe(stat.size+1);
  let cursor=0;
  while(cursor<bin.length){
   const n=fs.readSync(fd,bin,cursor,bin.length-cursor,null);
   if(!n) break;
   cursor+=n;
  }
  if(cursor!==stat.size || crypto.createHash("sha256").update(bin.subarray(0,cursor)).digest("hex")!==MASTER)
   reject("version_mismatch");
 } finally{fs.closeSync(fd);}
}
function compareDeliberateWaitSample(request,{makeNative,chooseNativeCpu,gamemasterPath,verifiedEngineRevision}={}){
 const base={sample_id:PRESET,source:"fixed_synthetic_example"};
 if(!request||Object.keys(request).length!==2||!Object.hasOwn(request,"sample_id")||
    !Object.hasOwn(request,"compare")||request.sample_id!==PRESET||request.compare!==true)
  return {...base,status:"not_requested"};
 try{
  if(verifiedEngineRevision!==ENGINE) reject("version_mismatch");
  verifyData(gamemasterPath);
  const deadline=performance.now()+MAX_CPU_WALL_MS;
  const checkWall=()=>{if(performance.now()>=deadline) reject("time_budget");};
  const spec=makeHandoff(), ownIDs=spec.own_team.map(r=>r.combatant_id);
  const identity=v=>{
   if(!v||v.ruleset_id!==RULESET||!eq(v.own.team.map(r=>r.combatant_id),ownIDs))
    reject("identity_mismatch");
  };
  const compact=(view,slot)=>{const row=view.own.team[slot];return {species:row.species,hp:row.hp,energy:row.energy_points};};
  const point=view=>({turn:view.turn,elapsed_ms:view.elapsed_ms,lead:compact(view,LEAD),bench:compact(view,RESERVE),
   shields:view.own.shields,switch_clock_ms:view.own.switch_timer_ms});
  function clone(){
   checkWall();
   const native=makeNative(structuredClone(spec),{gamemasterPath,seed:SEED,practiceCramorant:true,practiceSwipe:true});
   let view=native.observe(0),cursor=0; identity(view);
   const step=action=>{
    checkWall();
    if(!view.legal_actions.includes(action)) reject("illegal_action");
    const cpuView=native.observe(1),cpu=chooseNativeCpu(cpuView);
    if(!cpuView.legal_actions.includes(cpu)) reject("illegal_action");
    const prior=view,out=native.step([action,cpu]);
    if(out.info?.outcome==="timeout") reject("native_timeout");
    view=out.observation;identity(view);
    if(view.turn<prior.turn||view.turn>prior.turn+1||view.elapsed_ms<prior.elapsed_ms)
     reject("history_discontinuity");
    const events=view.recent_events.filter(e=>e.seq>cursor);
    if(events.some((e,i)=>e.seq!==cursor+i+1)) reject("history_discontinuity");
    if(events.length)cursor=events.at(-1).seq;
    return {prior,events,cpu};
   };
   for(let i=0;i<PREFIX;i++)step(chooseNativeCpu(view));
   const history=native.privateReplay();
   if(history.game_data_sha256!==MASTER||history.ruleset_id!==RULESET||history.seed!==SEED)
    reject("version_mismatch");
   if(history.result!==null||history.decisions.length!==PREFIX||!eq(history.handoff,spec)||
      !eq(history.initial_conditions,[[],[]])||!eq(history.starting_shields,[2,2])||history.state.turn!==view.turn)
    reject("paired_history_mismatch");
   if(view.phase!=="turn"||view.turn!==36||view.elapsed_ms!==74500||view.own.active_slot!==LEAD||
      view.own.team[LEAD].hp!==9||view.own.team[LEAD].energy_points!==21||view.own.shields!==0||
      view.opponent.active_species!=="fearow"||view.own.switch_timer_ms!==0||
      !view.legal_actions.includes("wait")||!view.legal_actions.includes(SWITCH))
    reject("opening_not_verified");
   return {step,history,get view(){return view;}};
  }
  const wait=clone(),move=clone();
  // The full native histories are used here only for equality between two
  // pinned synthetic replays. They are never exposed or used to select a move.
  if(!eq(wait.history,move.history)||!eq(wait.view,move.view))reject("paired_history_mismatch");
  const opening=point(wait.view);
  let waited=0,firstOpponentAction,ko=null;
  while(waited<MAX_WAIT_TURNS&&wait.view.elapsed_ms-opening.elapsed_ms<=MAX_WINDOW_MS){
   if(wait.view.phase!=="turn"||wait.view.own.active_slot!==LEAD||!wait.view.legal_actions.includes("wait"))break;
   const x=wait.step("wait");waited++;
   if(waited===1)firstOpponentAction=x.cpu;
   if(wait.view.own.active_slot!==LEAD)reject("target_mismatch");
   const eligible=x.events.filter(e=>e.kind==="faint"&&e.actor==="self"&&
    e.species==="quagsire"&&e.turn===wait.view.turn);
   if(eligible.length===1&&x.prior.own.team[LEAD].hp>0&&wait.view.own.team[LEAD].hp===0){
    ko=eligible[0];break;
   }
  }
  if(!ko||wait.view.elapsed_ms-opening.elapsed_ms>MAX_WINDOW_MS)reject("no_confirmed_ko");
  if(wait.view.phase!=="replace"||!wait.view.legal_actions.includes(SWITCH))reject("replacement_phase_mismatch");
  const forced=wait.step(SWITCH).events.filter(e=>e.kind==="switch"&&e.actor==="self");
  if(forced.length!==1||forced[0].forced!==true||forced[0].previous_species!=="quagsire"||
     forced[0].species!=="skarmory"||forced[0].seq<=ko.seq||forced[0].turn!==ko.turn||
     wait.view.turn!==ko.turn||wait.view.phase!=="turn"||wait.view.own.active_slot!==RESERVE)
   reject("replacement_target_mismatch");
  const stayEnd=point(wait.view);
  const first=move.step(SWITCH);
  const normal=first.events.filter(e=>e.actor==="self"&&e.kind==="switch");
  if(normal.length!==1||normal[0].turn!==opening.turn||normal[0].forced!==false||
    normal[0].previous_species!=="quagsire"||normal[0].species!=="skarmory"||
    move.view.own.active_slot!==RESERVE||first.cpu!==firstOpponentAction)reject("control_mismatch");
  for(let i=0;i<18&&move.view.turn<stayEnd.turn&&move.view.elapsed_ms<=stayEnd.elapsed_ms;i++)
   move.step(chooseNativeCpu(move.view));
  if(move.view.turn!==stayEnd.turn||move.view.elapsed_ms!==stayEnd.elapsed_ms||
    move.view.phase!=="turn"||move.view.own.active_slot!==RESERVE||move.view.own.team[LEAD].hp<=0)
   reject("control_mismatch");
  return {...base,status:"verified_comparison",opening,wait:{decisions:waited,ko_turn:ko.turn,
   confirmed_forced_replacement:true,at_comparison:stayEnd},switch:{confirmed_voluntary_switch:true,
   at_comparison:point(move.view)},limits:"one_synthetic_position_no_result_or_advice"};
 }catch(error){
  return {...base,status:"uncomputed",reason:error instanceof Unverified?error.message:"native_unavailable"};
 }
}
module.exports={compareDeliberateWaitSample,PRESET};

if(require.main===module){
 const {createTeamSession,chooseTeamCpu}=require("./pvpoke_rl_team_native.js");
 const input=JSON.parse(fs.readFileSync(0,"utf8"));
 process.stdout.write(JSON.stringify(compareDeliberateWaitSample(input.request,{
  makeNative:createTeamSession,chooseNativeCpu:chooseTeamCpu,
  gamemasterPath:input.master,verifiedEngineRevision:input.revision,
 })));
}
