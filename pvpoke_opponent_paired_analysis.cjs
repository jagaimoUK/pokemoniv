"use strict";

// Bounded, single-comparison Native worker. The gateway only permits a
// vetted fixed example or one pair of existing normalized Quick GL trios.
const {isDeepStrictEqual:eq}=require("node:util");
const crypto=require("node:crypto"),fs=require("node:fs");
const MODE="second-opponent-charge-once-v1", RULES="cp1500-lv50-v1", SEED=31;
const ENGINE="d6d2004ee3c450ee2e8dfe350e7a60534c100945";
const MASTER="51e2fdfa03995046f45c33211d418d24e37f9f971514cf01ce229c5592b1a776";
const LIMIT=200, PREFIX=145, MAX_MS=1800, MAX_BYTES=5*1024*1024;
const KO=new Set(["self_ko_win","opponent_ko_win","simultaneous_ko"]);
class Unknown extends Error {}
const unknown=reason=>{throw new Unknown(reason);};
const card=(species,fast,charged1,charged2,level,cp)=>({
 species,fast,charged1,charged2,atk:0,def:15,hp:15,level,cp,
 combatant_id:"opponent-policy-demo-"+species,roster_clause_id:species,
});
function roster(sample){
 const clodsire=()=>card("clodsire","POISON_STING","STONE_EDGE","EARTHQUAKE",30,1496);
 return {schema:"rl-private-3v3-handoff-v1",ruleset_id:RULES,
  own_team:[sample==="fixed-A/Y"?card("quagsire","MUD_SHOT","AQUA_TAIL","STONE_EDGE",28.5,1476):clodsire(),
   card("skarmory","STEEL_WING","SKY_ATTACK","BRAVE_BIRD",27,1476),
   card("wigglytuff","CHARM","ICY_WIND","SWIFT",29.5,1481)],
  opponent_team:[card("fearow","PECK","DRILL_PECK","DRILL_RUN",28,1476),clodsire(),
   card("azumarill","BUBBLE","ICE_BEAM","PLAY_ROUGH",45.5,1499)],
 };
}
function checkMaster(path){
 const fd=fs.openSync(path,"r");
 try{
  const stat=fs.fstatSync(fd);
  if(!stat.isFile()||stat.size<1||stat.size>MAX_BYTES)unknown("version_mismatch");
  const buf=Buffer.allocUnsafe(stat.size+1);
  let i=0;
  while(i<buf.length){const got=fs.readSync(fd,buf,i,buf.length-i,null);if(!got)break;i+=got;}
  if(i!==stat.size||crypto.createHash("sha256").update(buf.subarray(0,i)).digest("hex")!==MASTER)
   unknown("version_mismatch");
 }finally{fs.closeSync(fd);}
}
const own=(view)=>{const r=view.own.team[view.own.active_slot];return {
 turn:view.turn,elapsed_ms:view.elapsed_ms,species:r.species,hp:r.hp,energy:r.energy_points,
 shields:view.own.shields,switch_clock_ms:view.own.switch_timer_ms,
};};
function compareOpponentSingleChoice(request,{makeNative,chooseNativeCpu,gamemasterPath,verifiedEngineRevision,prepared}={}){
 const base={source:request?.sample==="selected"?"selected_rehearsal":"fixed_synthetic_example",mode:MODE};
 if(!request||Object.keys(request).length!==2||!Object.hasOwn(request,"sample")||!Object.hasOwn(request,"mode")||
    !["fixed-A/Y","held-out-B/Y","selected"].includes(request.sample)||request.mode!==MODE)
  return {...base,status:"not_requested"};
 base.sample=request.sample;
 try{
  if(verifiedEngineRevision!==ENGINE)unknown("version_mismatch");
  checkMaster(gamemasterPath);
  function verifiedPrepared(){
   if(!prepared||Object.keys(prepared).sort().join(',')!=="opponent,own"||
      ![prepared.own,prepared.opponent].every(items=>Array.isArray(items)&&items.length===3&&
          items.every(x=>x&&typeof x.combatant_id==="string"&&typeof x.roster_clause_id==="string")&&
          new Set(items.map(x=>x.combatant_id)).size===3&&new Set(items.map(x=>x.roster_clause_id)).size===3))
    unknown("invalid_prepared_roster");
   return {schema:"rl-private-3v3-handoff-v1",ruleset_id:RULES,
     own_team:structuredClone(prepared.own),opponent_team:structuredClone(prepared.opponent)};
  }
  const spec=request.sample==="selected"?verifiedPrepared():roster(request.sample);
  const ids=spec.own_team.map(x=>x.combatant_id), end=performance.now()+MAX_MS;
  function checkTime(){if(performance.now()>=end)unknown("time_budget");}
  const valid=v=>v&&v.ruleset_id===RULES&&eq(v.own.team.map(x=>x.combatant_id),ids);
  function cell(){
   checkTime();
   const engine=makeNative(structuredClone(spec),{gamemasterPath,seed:SEED,practiceCramorant:true,practiceSwipe:true});
   let view=engine.observe(0),cursor=0,count=0;
   if(!valid(view))unknown("invalid_public_view");
   function step(override=null){
    checkTime();
    if(count>=LIMIT)unknown("decision_budget");
    const opposingView=engine.observe(1), ourAction=chooseNativeCpu(view);
    const theirAction=override??chooseNativeCpu(opposingView);
    if(!view.legal_actions.includes(ourAction)||!opposingView.legal_actions.includes(theirAction))unknown("illegal_action");
    const result=engine.step([ourAction,theirAction]);count++;
    const before=view;view=result.observation;
    if(result.info?.outcome==="timeout")unknown("native_timeout");
    if(!view&&(!result.terminated||result.truncated||!KO.has(result.info?.outcome)))unknown("incomplete_match");
    if(view&&(!valid(view)||view.turn<before.turn||view.turn>before.turn+1||view.elapsed_ms<before.elapsed_ms))
     unknown("invalid_public_view");
    const events=(view?.recent_events??[]).filter(e=>e.seq>cursor);
    if(events.some((e,i)=>e.seq!==cursor+i+1))unknown("event_history_gap");
    if(events.length)cursor=events.at(-1).seq;
    return {ourAction,theirAction,events,result};
   }
   return {engine,step,get view(){return view;}};
  }
  const standard=cell(),alternate=cell();
  let fork=null;
  for(let i=0;i<PREFIX&&standard.view&&alternate.view;i++){
   if(!eq(standard.view,alternate.view))unknown("divergent_prefix");
   // Only this side's ordinary observation, and of it only its phase, own
   // legal buttons, and the other side's already-public shield count.
   const view=alternate.engine.observe(1), charges=view.legal_actions.filter(a=>a.startsWith("charge_"));
   if(view.phase==="turn"&&view.opponent.shields===0&&charges.length===2){
    const baseline=chooseNativeCpu(view),change=charges.find(a=>a!==baseline);
    if(charges.includes(baseline)&&change){
     fork={turn:standard.view.turn,elapsed_ms:standard.view.elapsed_ms,decisions_before:i,
      active_opponent:standard.view.opponent.active_species,before:own(standard.view),baseline,change};
     break;
    }
   }
   const a=standard.step(),b=alternate.step();
   if(!eq([a.ourAction,a.theirAction,a.events],[b.ourAction,b.theirAction,b.events]))unknown("divergent_prefix");
  }
  if(!fork)unknown("no_legal_alternate");
  // Verify internal synthetic ancestry and pin only, never projecting this
  // native replay beyond the function or feeding it to either policy.
  const a=standard.engine.privateReplay(),b=alternate.engine.privateReplay();
  for(const replay of [a,b]){
   if(replay.game_data_sha256!==MASTER||replay.ruleset_id!==RULES||replay.seed!==SEED)unknown("version_mismatch");
   if(replay.result!==null||!eq(replay.handoff,spec)||!eq(replay.starting_shields,[2,2])||
      !eq(replay.initial_conditions,[[],[]])||replay.decisions.length!==fork.decisions_before)
    unknown("divergent_prefix");
  }
  if(!eq(a,b))unknown("divergent_prefix");
  function finish(cell,override,expected){
   let step=cell.step(override),resolved=[],post=null,firstKo=null;
   const ownAction=step.ourAction;
   if(step.theirAction!==expected)unknown("divergent_choice");
   for(;;){
    if(!post&&cell.view?.turn>fork.turn)post=own(cell.view);
    resolved.push(...step.events.filter(e=>e.kind==="charged"&&e.actor==="opponent"&&e.turn===fork.turn&&
      e.species===fork.active_opponent&&e.shielded===false&&typeof e.move_id==="string"));
    if(!firstKo){
     const e=step.events.find(e=>e.kind==="faint");
     if(e)firstKo={turn:e.turn,side:e.actor,species:e.species};
    }
    if(!cell.view)break; // step() rejects timeouts, unsupported/incomplete terminals, and budgets.
    step=cell.step();
   }
   if(resolved.length!==1||!post)unknown("no_resolved_public_move");
   const terminal=cell.engine.privateReplay();
   if(terminal.game_data_sha256!==MASTER||terminal.ruleset_id!==RULES||terminal.seed!==SEED||
      terminal.result?.outcome!==step.result.info.outcome||!eq(terminal.handoff,spec)||
      !Array.isArray(terminal.state?.sides)||terminal.state.sides.length!==2)
    unknown("terminal_unverified");
   const [us,foe]=terminal.state.sides.map(side=>side.team.some(row=>row.hp>0));
   if((us&&foe?null:us?"self_ko_win":foe?"opponent_ko_win":"simultaneous_ko")!==step.result.info.outcome)
    unknown("terminal_unverified");
   return {ownAction,post,firstKo,resolved_move:resolved[0].move_id,terminal_ko:step.result.info.outcome};
  }
  const original=finish(standard,null,fork.baseline),variant=finish(alternate,fork.change,fork.change);
  if(original.ownAction!==variant.ownAction||original.post.turn!==variant.post.turn||
    original.post.elapsed_ms!==variant.post.elapsed_ms||original.post.species!==variant.post.species||
    original.post.species!==fork.before.species)
   unknown("not_comparable");
  if(original.resolved_move===variant.resolved_move)unknown("no_confirmed_move_difference");
  const {baseline,change,...publicFork}=fork;
  return {...base,status:"verified_comparison",fork:publicFork,original,variant,
    limit:"one_rehearsal_not_probability_or_recommendation"};
 }catch(error){
  return {...base,status:"uncomputed",reason:error instanceof Unknown?error.message:"native_unavailable"};
 }
}
if(require.main===module){
 // Parent already imposes a 12KiB input limit and strictly constructs this
 // message. The worker receives no service tokens or caller-controlled path.
 const raw=fs.readFileSync(0,"utf8");
 if(Buffer.byteLength(raw)>12288)process.exitCode=2;
 else{
  const {request,master,revision,prepared}=JSON.parse(raw);
  const {createTeamSession,chooseTeamCpu}=require("./pvpoke_rl_team_native.js");
  process.stdout.write(JSON.stringify(compareOpponentSingleChoice(request,
    {makeNative:createTeamSession,chooseNativeCpu:chooseTeamCpu,gamemasterPath:master,
      verifiedEngineRevision:revision,prepared})));
 }
}
module.exports={compareOpponentSingleChoice,MODE};
