"use strict";

// Bounded, single-comparison Native worker. The gateway only permits a
// vetted fixed example or one pair of existing normalized Quick GL trios.
const {isDeepStrictEqual:eq}=require("node:util");
const crypto=require("node:crypto"),fs=require("node:fs");
const TACTICS="opponent-tactics-once-v1";
const MODE="second-opponent-charge-once-v1", RULES="cp1500-lv50-v1", SEED=31;
const ENGINE="232ec3678a7a56ef8115dfaf589b2caca4c98942";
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
function proposal(v,normal,kind){
 if(kind!=="charge")return require("./pvpoke_party_continuity.js").intentAction(v,kind,false,normal);
 const legal=v.legal_actions.filter(a=>a.startsWith("charge_"));
 const costs=v.own.team[v.own.active_slot].charged_moves.map(m=>m.energy_cost);
 if(legal.length!==2||!legal.includes(normal)||costs[0]===costs[1])return normal;
 return legal.find(a=>a!==normal);
}

// Restore the first legal fork in the existing unsaved #86 lesson worker.
// Never accept a client action, editable HP, seed or private replay.
function openPattern(team,{kind,turn,decisions_before}){
 const {chooseTeamCpu}=require("./pvpoke_rl_team_native.js");
 const end=performance.now()+MAX_MS;
 if(!["save_shield","charge","catch","farm"].includes(kind))unknown("illegal_action");
 for(let i=0;i<LIMIT&&i<=decisions_before;i++){
  if(performance.now()>=end)unknown("time_budget");
  const v=team.observe(1),self=team.observe(0);
  if(!self||!v)unknown("incomplete_match");
  const normal=chooseTeamCpu(v),other=proposal(v,normal,kind),ours=chooseTeamCpu(self);
  if(!self.legal_actions.includes(ours)||!v.legal_actions.includes(other))unknown("illegal_action");
  if(other===normal){team.step([ours,normal]);continue}
  if(i!==decisions_before||v.turn!==turn)unknown("divergent_prefix");
  const previous=team.privateReplay().events.length;
  let result=team.step([ours,other]);
  // Resolve the charge (including simultaneous charges) with the same
  // per-side CPU decisions as the comparison. Never skip a playable turn.
  for(let j=i+1;result.observation?.phase==="shield";j++){
   if(j>=LIMIT||performance.now()>=end)unknown("decision_budget");
   result=team.step([chooseTeamCpu(team.observe(0)),chooseTeamCpu(team.observe(1))]);
  }
  if(!result.observation||result.terminated||result.truncated)unknown("incomplete_match");
  const replay=team.privateReplay();
  if(replay.seed!==SEED||replay.game_data_sha256!==MASTER||
     !eq(replay.decisions[i]?.actions,[ours,other]))unknown("divergent_choice");
  const events=replay.events.slice(previous).filter(e=>e.turn===turn);
  const row=v.own.team[v.own.active_slot];
  if(kind==="save_shield"&&!events.some(e=>e.actor===0&&e.kind==="charged"&&e.shielded===false))
   unknown("no_resolved_public_move");
  if(kind==="charge"&&!events.some(e=>e.actor===1&&e.kind==="charged"&&
       e.move_id===row.charged_moves[Number(other.at(-1))].move_id))unknown("no_resolved_public_move");
  if(kind==="catch"&&!events.some(e=>e.actor===1&&e.kind==="switch"&&!e.forced&&
       e.species===v.own.team[Number(other.at(-1))].species))unknown("no_resolved_public_move");
  if(kind==="farm"&&other!=="fast")unknown("illegal_action");
  return result;
 }
 unknown("no_legal_alternate");
}

function compareOpponentSingleChoice(request,{makeNative,chooseNativeCpu,gamemasterPath,verifiedEngineRevision,prepared}={}){
 const mode=request?.mode===TACTICS?TACTICS:MODE;
 const base={source:request?.sample==="selected"?"selected_rehearsal":"fixed_synthetic_example",mode};
 if(!request||Object.keys(request).length!==2||!Object.hasOwn(request,"sample")||!Object.hasOwn(request,"mode")||
    !["fixed-A/Y","held-out-B/Y","selected"].includes(request.sample)||request.mode!==mode)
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
  // One standard trajectory. Decisions use only this player's observation.
  // The trusted auditor can verify prefixes, never direct either CPU.
  if(mode===TACTICS){
   const kinds=["save_shield","charge","catch","farm"], forks=new Map();
   function verify(c,last){
    const replay=c.engine.privateReplay(),outcome=last.result.info.outcome;
    if(replay.game_data_sha256!==MASTER||replay.ruleset_id!==RULES||replay.seed!==SEED||
       !eq(replay.handoff,spec)||!eq(replay.starting_shields,[2,2])||
       !eq(replay.initial_conditions,[[],[]])||replay.result?.outcome!==outcome||
       !last.result.terminated||last.result.truncated||!KO.has(outcome))unknown("terminal_unverified");
    const [us,them]=replay.state.sides.map(s=>s.team.some(m=>m.hp>0));
    if((us&&them?null:us?"self_ko_win":them?"opponent_ko_win":"simultaneous_ko")!==outcome)
     unknown("terminal_unverified");
    return {outcome,events:replay.events};
   }
   const ref=cell();
   let last;
   for(let i=0;ref.view;i++){
    // Scan every decision of the verified control. step() still enforces
    // LIMIT and the shared deadline. PREFIX belongs only to the legacy pair.
    if(forks.size<kinds.length){
     const v=ref.engine.observe(1),normal=chooseNativeCpu(v);
     for(const kind of kinds){
      if(forks.has(kind))continue;
      const change=proposal(v,normal,kind);
      if(change===normal||!v.legal_actions.includes(change))continue;
      forks.set(kind,{i,normal,change,prefix:ref.engine.privateReplay(),view:v,ours:ref.view});
     }
    }
    last=ref.step();
   }
   const baseline=verify(ref,last);
   function probe(kind){
    const f=forks.get(kind);
    if(!f)unknown("no_legal_alternate");
    const alt=cell();
    for(let j=0;j<f.i;j++)alt.step();
    const v=alt.engine.observe(1);
    if(!eq(v,f.view)||!eq(alt.view,f.ours)||!eq(alt.engine.privateReplay(),f.prefix)||
       chooseNativeCpu(v)!==f.normal||proposal(v,f.normal,kind)!==f.change)unknown("divergent_prefix");
    let step=alt.step(f.change);
    if(step.ourAction!==chooseNativeCpu(f.ours))unknown("divergent_choice");
    while(alt.view)step=alt.step();
    const other=verify(alt,step), row=v.own.team[v.own.active_slot];
    const info={kind,status:"verified_comparison",turn:v.turn,decisions_before:f.i,
     actor:v.own.team[v.own.active_slot].species,target:v.opponent.active_species,
     original:baseline.outcome,variant:other.outcome};
    const atFork=run=>run.events.slice(f.prefix.events.length).filter(e=>e.turn===v.turn);
    if(kind==="charge"){
     for(const [key,run,a] of [["normal_move",baseline,f.normal],["other_move",other,f.change]]){
      const move=row.charged_moves[Number(a.at(-1))];
      if(!atFork(run).some(e=>e.kind==="charged"&&e.actor===1&&e.move_id===move.move_id))
       unknown("no_resolved_public_move");
      info[key]=move.move_id;
     }
     info.cheaper=row.charged_moves[Number(f.change.at(-1))].energy_cost<
       row.charged_moves[Number(f.normal.at(-1))].energy_cost;
    }
    if(kind==="catch"){
     const entry=atFork(other).find(e=>e.actor===1&&e.kind==="switch"&&!e.forced);
     if(!entry||entry.species!==v.own.team[Number(f.change.at(-1))].species)unknown("no_resolved_public_move");
     info.entry=entry.species;
    }
    if(kind==="save_shield"&&![baseline,other].every((run,i)=>
      atFork(run).some(e=>e.actor===0&&e.kind==="charged"&&e.shielded===(i===0))))unknown("no_resolved_public_move");
    return info;
   }
   const rows=kinds.map(kind=>{
    try{return probe(kind);}
    catch(error){return {kind,status:"uncomputed",reason:error instanceof Unknown?error.message:"native_unavailable"};}
   });
   return {...base,status:"comparison_set",rows};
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
module.exports={compareOpponentSingleChoice,MODE,TACTICS,openPattern};
