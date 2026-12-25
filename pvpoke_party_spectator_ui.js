/* Explicit hypothetical AI-vs-AI replay. Uses the existing party job and practice handoff. */
const AI_SPECTATOR_INPUT_FIELDS=['species','fast','charged1','charged2','atk','def','hp','level_override','cp'];
function aiSpectatorRosterSnapshot(rows){
 return rows.map(r=>Object.fromEntries(AI_SPECTATOR_INPUT_FIELDS.filter(k=>k==='charged2'||r[k]!=null).map(k=>[k,r[k]??''])));
}
function aiSpectatorRosterStamp(rows){return JSON.stringify(aiSpectatorRosterSnapshot(rows));}
function aiSpectatorRegisteredRows(source,validated){
 if(typeof source.spectatorStillCurrent==='function'&&!source.spectatorStillCurrent())
  throw Error('登録編成のCP・技が更新されました。相手を選び直してください。');
 const rows=source.spectatorOpponent??validated;
 const moves=r=>[r.species,r.fast||'',r.charged1||'',r.charged2||''];
 if(!Array.isArray(rows)||rows.length!==validated.length||rows.some((r,i)=>JSON.stringify(moves(r))!==JSON.stringify(moves(validated[i]))))
  throw Error('登録編成が変わりました。相手を選び直してください。');
 return aiSpectatorRosterSnapshot(rows);
}
function aiSpectatorRequest(members,opponents,rules){
 if(rules?.ruleset!=='cp1500-lv50'||rules.mega_rules!=null)throw Error('AI観戦は通常スーパーリーグ（CP1500・PL50）で利用できます。');
 function roster(rows,label){
  if(!Array.isArray(rows)||rows.length!==6)throw Error(label+'6体を入力してください。');
  if(rows.some(r=>!r||typeof r.species!=='string'||!r.species||r.mega_level!=null||r.charged3))
   throw Error(label+'の通常スーパーリーグ用ポケモンを6体指定してください。');
  return aiSpectatorRosterSnapshot(rows);
 }
 return {mode:'select',spectator:true,members:roster(members,'自分'),opponents:roster(opponents,'相手'),ruleset:'cp1500-lv50'};
}
const AI_SPECTATOR_OUTCOMES={self_ko_win:'自分側AIの勝ち（KO）',opponent_ko_win:'相手側AIの勝ち（KO）',simultaneous_ko:'同時KO',timeout:'時間切れ・勝敗未確定',turn_limit:'ターン上限・未確定',unsupported:'未対応・勝敗未確定',decision_budget:'計算上限・未確定',decision_limit:'計算上限・未確定',output_limit:'記録上限・未確定',uncomputed:'未計算・勝敗未確定'};
function validateAiSpectatorResult(r){
 const num=(v,min,max)=>Number.isInteger(v)&&v>=min&&v<=max;
 if(!r||r.kind!=='ai_spectator'||!Object.hasOwn(AI_SPECTATOR_OUTCOMES,r.outcome)
    ||!Array.isArray(r.frames)||r.frames.length<1||r.frames.length>2001)throw Error('観戦の試合記録を確認できません。');
 let prior=-1,lastTurn=0,seq=0,eventCount=0,teams=null;
 for(const [i,f] of r.frames.entries()){
  if(f.step!==i||!num(f.turn,1,10000)||f.turn<lastTurn||!num(f.elapsed_ms,0,360000)||f.elapsed_ms<prior||
     !Array.isArray(f.state?.sides)||f.state.sides.length!==2||!Array.isArray(f.events))
   throw Error('観戦の時系列を確認できません。');
  for(const [sideIndex,side] of f.state.sides.entries()){
   if(!Array.isArray(side.team)||side.team.length!==3||!num(side.shields,0,2)||
      !num(side.active_slot,0,2)||!num(side.switch_timer_ms,0,360000)||
      side.team.some((m,j)=>typeof m.species!=='string'||!m.species||m.species.length>100||
       !num(m.max_hp,1,10000)||!num(m.hp,0,m.max_hp)||!num(m.energy_points,0,100)||
       (teams&&teams[sideIndex][j]!==m.species)))
     throw Error('観戦の対戦状態を確認できません。');
  }
  if(!teams)teams=f.state.sides.map(side=>side.team.map(m=>m.species));
  for(const e of f.events){
   if(!Number.isInteger(e?.seq)||e.seq!==seq+1||!num(e.turn,1,10000)||!num(e.actor,0,1)||typeof e.kind!=='string')
    throw Error('観戦のイベントが欠けています。');
   seq=e.seq;eventCount++;
   if(eventCount>10000)throw Error('観戦のイベントが多すぎます。');
  }
  lastTurn=f.turn;prior=f.elapsed_ms;
 }
 const terminal=r.frames.at(-1).state.sides.map(side=>side.team.every(m=>m.hp===0));
 if(r.outcome==='self_ko_win'&&(terminal[0]||!terminal[1])||
    r.outcome==='opponent_ko_win'&&(!terminal[0]||terminal[1])||
    r.outcome==='simultaneous_ko'&&!terminal.every(Boolean))throw Error('観戦の勝敗と終了状態が一致しません。');
 return teams;
}
function aiSpectatorPractice(r,teams){
 const p=r.practice;
 if(!p||p.quick_three!==true||!Array.isArray(p.own_members)||!Array.isArray(p.opponent_members)||
    ![p.own_members,p.opponent_members].every((side,i)=>side.length===3&&side.every((row,j)=>
       row.species===teams[i][j]&&typeof row.fast==='string'&&typeof row.charged1==='string'&&typeof row.charged2==='string'&&
       ['atk','def','hp'].every(k=>Number.isInteger(row[k])&&row[k]>=0&&row[k]<=15)&&
       Number.isFinite(row.level_override)&&row.level_override>=1&&row.level_override<=50&&Number.isInteger(row.level_override*2))))return null;
 const pick=row=>Object.fromEntries(['species','fast','charged1','charged2','atk','def','hp','level_override'].map(k=>[k,row[k]]));
 return {quick_three:true,own_members:p.own_members.map(pick),opponent_members:p.opponent_members.map(pick)};
}
function aiSpectatorEvent(e,name,move){
 const side=e.actor===0?'自分':'相手',pokemon=e.species?name(e.species):'';
 const text={fast:()=>move(e.move_id),charged:()=>move(e.move_id)+(e.shielded?'（シールド）':''),charge_announced:()=>'ゲージ技準備',switch:()=>e.forced?'交代（ひんし後）':'交代',faint:()=>'ひんし',passive:()=>move(e.move_id)+'（固有效果）',disguise_busted:()=>'ばけのかわ解除'}[e.kind];
 return 'T'+e.turn+' '+side+' '+pokemon+' '+(text?text():String(e.kind).slice(0,40));
}
function createAiSpectatorPlayback(frames,paint,valid=()=>true,clock={setTimeout:(fn,ms)=>setTimeout(fn,ms),clearTimeout:id=>clearTimeout(id)}){
 let index=0,speed=1,playing=false,timer=null;
 function stop(){if(timer!==null)clock.clearTimeout(timer);timer=null;playing=false;}
 function update(){paint(index,playing,speed);}
 function schedule(){
  if(!playing||index>=frames.length-1||!valid()){stop();update();return;}
  // Keep the native wall clock spacing; simultaneous states get a short viewing interval.
  const delay=Math.max(60,(frames[index+1].elapsed_ms-frames[index].elapsed_ms)/speed);
  timer=clock.setTimeout(()=>{timer=null;if(!playing||!valid()){stop();update();return;}index++;if(index>=frames.length-1)stop();update();if(playing)schedule();},delay);
 }
 return {play(){if(!valid()){update();return;}if(playing)return;if(index===frames.length-1)index=0;playing=true;update();schedule();},
  pause(){stop();update();},seek(n){stop();index=Math.max(0,Math.min(frames.length-1,Math.trunc(Number(n)||0)));update();},
  speed(n){if(![1,1.5,2,4,8].includes(n))return;const resume=playing;stop();speed=n;if(resume&&valid()){playing=true;update();schedule();}else update();},
  dispose:stop,paint:update};
}
let aiSpectatorController=null;
function showAiSpectator(r,handoff){
 const teams=validateAiSpectatorResult(r),root=$('aiSpectator');
 aiSpectatorController?.dispose();
 root.replaceChildren();root.hidden=false;
 root.oninput=root.onchange=e=>e.stopPropagation();
 const title=node('h3','AI対AIの観戦'),intro=node('p','双方が公開6体だけから独立に3体を選び、既存対戦エンジンで対戦します。仮の選出・個体条件です。実際の大会選出や勝率ではありません。');
 const selection=node('div',null,'think-modes');
 for(const [i,side] of teams.entries()){
  const card=node('div',null,'think-slot');
  card.append(node('small',i===0?'自分側AI':'相手側AI'),node('strong','先発：'+partyDisplay(side[0])),node('small','控え：'+side.slice(1).map(id=>partyDisplay(id)).join('・')));
  selection.append(card);
 }
 // No role is inferred from an ordered bench. The computation is a static scoring hypothesis.
 const reasoning=node('details'),reason=r.selection?.reason;
 reasoning.append(node('summary','AIの選出条件'),node('p','各公開6体と全9シールド条件の静的対面から先発・後続2体を選びます。後続の順だけで交代役・フィニッシャーとは断定しません。双方の選出確定後に3対3を計算します。'));
 if(reason&&typeof reason==='object')for(const [k,label] of [['own','自分側'],['opponent','相手側']]){
  const value=reason[k];
  if(value&&Number.isFinite(value.worst)){
   reasoning.append(node('p',label+' 保守的な比較値：'+String(value.worst)+'（勝率ではない）'));
   if(Array.isArray(value.worst_opponent)&&value.worst_opponent.length===3&&value.worst_opponent.every(v=>typeof v==='string'))
    reasoning.append(node('p','最も厳しい静的相手候補：'+value.worst_opponent.map(id=>partyDisplay(id)).join('・')));
  }
 }
 for(const [side,key] of [['自分側','own'],['相手側','opponent']]){
  if(Array.isArray(r.selection?.[key]))for(const p of r.selection[key].slice(0,3)){
   if(typeof p?.species!=='string'||!Number.isInteger(p.cp)||!Number.isFinite(p.level))continue;
   const assumption={supplied:'入力IV',supplied_iv_cp_matching_level:'入力IV・CP一致PL',cp_compatible_representative:'CP一致の代表IV',default:'IV未指定・既定値'}[p.iv_assumption]||'仮定個体';
   const count=Number.isInteger(p.cp_candidate_count)?'／候補 '+p.cp_candidate_count+'件':'';
   reasoning.append(node('p',side+' '+partyDisplay(p.species)+' CP'+p.cp+' PL'+p.level+'（'+assumption+count+'）'));
  }
 }
 if(Array.isArray(r.assumptions))for(const v of r.assumptions.slice(0,12))if(typeof v==='string')reasoning.append(node('p',v.slice(0,300)));
 const board=node('div',null,'ai-spectator-board'),when=node('p'),outcome=node('strong'),events=node('ol',null,'ai-spectator-events');
 when.setAttribute('aria-live','off');
 const bar=node('div',null,'think-modes ai-spectator-controls'),play=node('button','再生'),prev=node('button','前へ'),next=node('button','次へ');
 for(const b of [play,prev,next])b.type='button';
 const speed=node('select');speed.setAttribute('aria-label','再生速度');for(const v of [1,1.5,2,4,8])speed.append(new Option(v+'倍',String(v)));
 const seek=node('input');seek.type='range';seek.min='0';seek.max=String(r.frames.length-1);seek.step='1';seek.value='0';seek.className='ai-spectator-seek';seek.setAttribute('aria-label','対戦の再生位置');
 const pos=node('small'),alert=node('p');alert.setAttribute('role','status');
 let btn=null;
 bar.append(play,prev,next,speed);
 if(handoff.fixed){
  title.textContent='選んだ手順の再生';
  root.append(title,when,outcome,board,bar,seek,pos,node('h4','直近の実イベント'),events,alert);
 }else{
  const practice=aiSpectatorPractice(r,teams);
  const footer=node('div',null,'tools');
  btn=practice?selectionPracticeLaunchPayload(footer,'この選出・個体条件で練習',handoff,practice,()=>root.contains(footer)&&!stale()):null;
  if(btn)footer.append(btn);else footer.append(node('p','同じ個体条件への練習引き継ぎは未確認です。'));
  root.append(title,intro,selection,reasoning,when,outcome,board,bar,seek,pos,node('h4','直近の実イベント'),events,alert,footer);
 }
 function stale(){try{return !root.contains(when)||!handoff.inputsStillMatch()}catch(_){return true}}
 function valid(){return !stale()&&!root.hidden&&!$('selection').hidden}
 let current=0,playing=false;
 function paint(index,running,rate){
  current=index;playing=running;
  if(!root.contains(when))return;
  const f=r.frames[index],isStale=stale();
  when.textContent='状態ターン '+f.turn+' ／ '+(f.elapsed_ms/1000).toFixed(1)+' 秒';
  outcome.textContent=index===r.frames.length-1?AI_SPECTATOR_OUTCOMES[r.outcome]:'';
  board.replaceChildren();
  for(const [i,s] of f.state.sides.entries()){
   const col=node('div',null,'ai-spectator-side');col.append(node('h4',i===0?'自分側':'相手側'),node('p','盾 '+s.shields+'/2・交代 '+(s.switch_timer_ms/1000).toFixed(1)+'秒'));
   for(const [j,m] of s.team.entries()){
    const card=node('div',null,'ai-spectator-pokemon');
    if(s.active_slot===j)card.setAttribute('data-active','');
    card.append(node('strong',(s.active_slot===j?'対面：':'')+partyDisplay(m.species)));
    for(const [label,value,max] of [['HP',m.hp,m.max_hp],['ゲージ',m.energy_points,100]]){
     const p=node('progress');p.max=max;p.value=value;p.setAttribute('aria-label',(i?'相手':'自分')+'の'+partyDisplay(m.species)+' '+label);
     card.append(node('small',label+' '+value+'/'+max),p);
    }
    col.append(card);
   }
   board.append(col);
  }
  const recent=[];for(let k=index;k>=0&&recent.length<8;k--)recent.unshift(...r.frames[k].events);
  events.replaceChildren(...recent.slice(-8).map(e=>node('li',aiSpectatorEvent(e,partyDisplay,partyMoveLabel))));
  if(!recent.length)events.append(node('li','まだ対戦イベントはありません。'));
  pos.textContent=(index+1)+' / '+r.frames.length+' 局面';
  seek.value=String(index);speed.value=String(rate);play.textContent=playing?'一時停止':index===r.frames.length-1?'最初から再生':'再生';
  play.disabled=isStale;prev.disabled=isStale||index===0;next.disabled=isStale||index===r.frames.length-1;seek.disabled=speed.disabled=isStale;
  if(btn)btn.disabled=isStale;
  alert.textContent=isStale?'編成が変更されました。新しい条件で観戦を計算してください。':'';
 }
 const controller=createAiSpectatorPlayback(r.frames,paint,valid);
 aiSpectatorController=controller;
 play.onclick=()=>playing?controller.pause():controller.play();
 prev.onclick=()=>controller.seek(current-1);next.onclick=()=>controller.seek(current+1);
 seek.oninput=()=>controller.seek(seek.value);speed.onchange=()=>controller.speed(Number(speed.value));
 if(handoff.fixed)controller.seek(handoff.at);
 else{controller.paint();root.scrollIntoView({block:'start'})}
}
if(typeof module!=='undefined')module.exports={aiSpectatorRosterSnapshot,aiSpectatorRosterStamp,aiSpectatorRegisteredRows,aiSpectatorRequest,validateAiSpectatorResult,aiSpectatorPractice,aiSpectatorEvent,createAiSpectatorPlayback};
