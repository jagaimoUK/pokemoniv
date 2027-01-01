// Separate candidate. Existing HP detector untouched. Native relative us.
const {detectVideoSegments}=require('../pvpoke_battle_video_stream.js');
const RESULTS=new Set(['loss','win','timeout']);
function classifyText(raw){
 const lines=raw.toUpperCase().split(/\n/).map(t=>t.trim().replace(/[!！.]+$/,'').replace(/\s+/g,' '));
 if(lines.length===2&&['GOOD EFFORT','YOU WIN','YOU WON','TIME IS UP'].includes(lines.join(' ')))lines.splice(0,2,lines.join(' '));
 let a=lines.flatMap(x=>['VS','BATTLE STARTING'].includes(x)?['intro']:x==='GO'?['go']:['3','2','1'].includes(x)?['count_'+x]:x==='GOOD EFFORT'?['loss']:['YOU WIN','YOU WON'].includes(x)?['win']:['TIME IS UP','TIME OUT','TIME\'S UP','TIME LIMIT REACHED'].includes(x)?['timeout']:[]);
 a=[...new Set(a)];return a.length===1?a[0]:null;
}
function fuse(samples,start,end,extra={}){
 const legacy=detectVideoSegments(samples,start,end);
 const annotations=extra.annotations||[];
 const byTime=new Map();
 for(const a of annotations){
  if(byTime.has(a.us)||!samples.some(x=>x[0]===a.us))throw Error('anchor alignment');
  byTime.set(a.us,a);
 }
 const observations=samples.map(([us,h1,h2,gap])=>{
  const a=byTime.get(us)||{};
  return {us,hp:h1!==null&&h2!==null&&!gap,gap,kind:a.kind||null,scene:a.scene||null};
 });
 const states=[];let active=null;let intro=null;let seq=[];let lastResult=null;let previous=null;
 let priorNonBattle=false;
 function close(reason,at){
  if(!active)return;
  states.push({...active,reason,observed_until_us:at,auto_cut:false});active=null;
 }
 for(let i=0;i<observations.length;i++){
  const o=observations[i],t=o.us;
  if(previous!==null&&t-previous>1500000){
   close('missing_source_clock',previous);intro=null;seq=[];lastResult=null;priorNonBattle=false;
  }
  if(o.gap){if(active)active.source_gap=true;intro=null;seq=[];lastResult=null;}
  previous=t;
  if(o.scene==='non_battle'){
   close(active?.result_observed?'result_then_nonbattle':'explicit_nonbattle_no_result',t);
   priorNonBattle=true;intro=null;seq=[];lastResult=null;continue;
  }
  if(o.kind==='intro' && !o.hp){
   // An isolated VS in other UI is not a confirmed new game.
   if(intro===null||t-intro.us>15000000)intro={us:t,last:t,n:1,preceded_nonbattle:priorNonBattle};
   else if(t-intro.last<=1500000){intro.last=t;intro.n++;}
   seq=[];
  }
  if(/^count_[123]$/.test(o.kind||'')&&intro&&t-intro.us<=15000000){
   if(!seq.length||Number(seq.at(-1).kind.slice(-1))>=Number(o.kind.slice(-1)))seq.push(o);
   else seq=[];
  }
  if(o.kind==='go'&&intro&&seq.length>=2&&t-intro.us<=15000000&&new Set(seq.map(x=>x.kind)).size>=2&&
      observations.slice(i+1,i+9).filter(x=>x.hp).length>=3){
   close(active?.result_observed?'result_then_next_start':'next_confirmed_start_without_result',intro.us);
   active={intro_observed_us:intro.us,intro_confirmations:intro.n,begin_candidate_us:intro.us,go_observed_us:t,start_state:intro.preceded_nonbattle?'start_candidate':'left_boundary_unconfirmed',result_observed:null,first_hp_us:null,last_hp_us:null,source_gap:false};
   intro=null;seq=[];lastResult=null;priorNonBattle=false;
  }
  if(o.hp){
   if(!active)active={intro_observed_us:intro&&t-intro.us<=15000000&&intro.n>=2?intro.us:null,intro_confirmations:intro?.n||0,begin_candidate_us:null,go_observed_us:null,start_state:'left_boundary_unconfirmed',result_observed:null,first_hp_us:t,last_hp_us:t,source_gap:false};
   if(active.result_observed){close('hp_after_result_without_new_start',t);active={begin_candidate_us:null,go_observed_us:null,start_state:'left_boundary_unconfirmed',result_observed:null,first_hp_us:t,last_hp_us:t,source_gap:false};}
   active.first_hp_us??=t;active.last_hp_us=t;lastResult=null;
  }
  if(RESULTS.has(o.kind)&&active&&active.first_hp_us!==null&&!o.hp){
   if(lastResult&&lastResult.kind===o.kind&&t-lastResult.last<=1500000){
    if(!active.result_observed)active.result_observed={kind:o.kind,first_us:lastResult.first,last_us:t,confirmations:2};
    else if(active.result_observed.kind===o.kind){active.result_observed.last_us=t;active.result_observed.confirmations++;}
   }else if(active.result_observed&&active.result_observed.kind!==o.kind){active.result_observed=null;close('conflicting_result',t);}
   lastResult={kind:o.kind,first:lastResult&&lastResult.kind===o.kind&&t-lastResult.last<=1500000?lastResult.first:t,last:t};
  }
 }
 close(active?.result_observed?'source_end_after_result_next_scene_unobserved':'source_end_result_unobserved',end);
 // Only an independently bracketed start and result+next scene may enter candidate edit UI.
 // Never turn HP-only gaps into automatic non-battle labels. Existing ranges maintained separately.
 for(const x of states){
  x.boundary_status=!x.source_gap&&x.start_state==='start_candidate'&&x.result_observed&&['result_then_nonbattle','result_then_next_start'].includes(x.reason)?'bracketed_candidate_requires_review':'unknown_or_partial';
  // Even bracketed result word is a display anchor, not exact end PTS.
  x.match_end_exact_us=null;x.result_outcome_confirmed=null;
  const introStart=x.begin_candidate_us??x.intro_observed_us??null;
  const strongStart=x.go_observed_us!==null||x.intro_confirmations>=2;
  const strongEnd=x.result_observed?.confirmations>=2;
  const sceneSafe=['result_then_nonbattle','result_then_next_start','source_end_after_result_next_scene_unobserved'].includes(x.reason);
  const idx=states.indexOf(x);const floor=idx?states[idx-1].observed_until_us:start;
  const a=Math.max(start,floor,(introStart??start)-500000);
  const b=Math.min(end,x.observed_until_us,(x.result_observed?.last_us??0)+1000000);
  x.review_proposal=strongStart&&strongEnd&&sceneSafe&&introStart!==null&&b>a&&b-a<=300000000?
    {from_us:a,to_us:b,confidence:'review_candidate_not_confirmed',
     left_truncated:x.start_state!=='start_candidate'||a===start,
     right_truncated:x.reason==='source_end_after_result_next_scene_unobserved'&&b===end,
     clock_gap:x.source_gap,manual_edit_required_on_ambiguity:true}:null;
 }
 return {legacy_ranges:legacy,phase_candidates:states,automatic_confirmed_matches:0,api_calls:0};
}
module.exports={classifyText,fuse};
