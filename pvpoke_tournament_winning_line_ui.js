// Compare a single documented trio with explicit assumptions, never a real-match replay.
function mountTournamentWinningLine(host,{group,match,hypothesis,isCurrent,verifyEvidence,openRegisteredPractice,snapshotDigest,timelineEntry}){
 const members=group?.slots;
 const known=match?.selected;
 let baseRules,savedState,owned;
 try{baseRules=partyRulePayload();savedState=partyBattleState();owned=getMon();}
 catch(_){baseRules=null;owned=[];}
 const active=()=>{
  try{return host.isConnected&&typeof isCurrent==='function'&&isCurrent()&&partyBattleState()===savedState;}
  catch(_){return false;}
 };
 const proof=async()=>active()&&typeof verifyEvidence==='function'&&(await verifyEvidence())===true&&active();
 const title=node('h4','観測済みの対戦から勝ち筋を試す');
 const explain=node('p','保存した相手の選出・技と、ここで指定した仮定を使います。通常GLの固定CPU同士の比較で、実戦の再現や勝率予測ではありません。');
 const state=node('p');state.setAttribute('role','status');
 host.oninput=null;host.onchange=null;
 host.replaceChildren(title,explain,state);
 const digestTag=typeof snapshotDigest==='string'&&snapshotDigest.length>=12?snapshotDigest.slice(0,12):'未発行';
 const outcomeTag={win:'W 勝ち',loss:'L 負け',draw:'引分'}[match?.outcome]||'勝敗不明';
 const evidenceLine=node('p','観測 '+(match?.id||'未記録')+'（編成 '+(group?.id||'未記録')+'） ｜ 集計版 '+digestTag+' ｜ 観測結果 '+outcomeTag,'note tour-evidence-strip');
 host.append(evidenceLine);
 const focus=hypothesis?.kind||'lead_pressure';
 const question={
  lead_pressure:'自分の先発だけを変えると、最初のKOと勝敗が変わるか',
  shield_draw:'どちらの案で先に相手の盾を使わせるか',
  switch_timing:'自分の最初の任意交代はいつか'
 }[focus]||'相手を固定して自分の選出を比べる';
 host.append(node('p',(hypothesis?'AI仮説「'+hypothesis.label+'」の'+hypothesis.role:'検証する仮説')+' ｜ '+question+'。'));
 const pair=node('div');pair.style.cssText='display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;overflow-wrap:anywhere';
 const observed=node('div'),alternative=node('div');
 observed.style.minWidth='0';alternative.style.minWidth='0';
 const selectedText=Array.isArray(known)&&known.length?known.map(partyDisplay).join('・'):'未記録';
 observed.append(
  node('strong','観測した相手'),
  node('p','先発 '+(match?.lead?partyDisplay(match.lead):'不明（未観測）')),
  node('p','選出3体 '+selectedText+(match?.lead?'':'（順序未確定）')),
  node('p','途中状態 未記録（ターン・HP・エネルギー・盾・交代時計・乱数なし）')
 );
 alternative.append(
  node('strong','別の戦術を比較'),
  node('p','相手を固定し、自分の案AとBを指定'),
  node('p','控え順・IV・PLは下の仮定で固定'),
  node('p','この局面から練習：未対応（最初から対戦のみ）')
 );
 pair.append(observed,alternative);host.append(pair);
 const fallback=(label,action)=>{const button=node('button',label);button.type='button';button.onclick=()=>{if(active())action();};host.append(button);};
 const invalid=message=>{
  state.textContent=message;
  if(typeof openRegisteredPractice==='function')fallback('記録済みの相手6体で選出を練習',openRegisteredPractice);
  return false;
 };
 if(!/^R[0-9]{3}$/.test(group?.id??'')||!/^M[0-9]{3}$/.test(match?.id??'')||match?.roster!==group.id||
    !group.matches?.some(row=>JSON.stringify(row)===JSON.stringify(match))||!Array.isArray(members)||members.length!==6||
    !Array.isArray(known)||known.length!==3||new Set(known).size!==3||
    known.some(id=>members.filter(slot=>slot.species===id).length!==1)||(match.lead!==null&&!known.includes(match.lead))){
  return invalid('選出3体を確認できないため、勝ち筋は未検証です。未確認の編成・先発を補完しません。');
 }
 if(!baseRules)return invalid('自分のパーティを確認できません。構築の入力を修正し、開き直してください。');
 if(baseRules.ruleset!=='cp1500-lv50'||baseRules.mega_rules!=null){
  return invalid('通常GL以外の条件はこの比較では未検証です。大会ルールを上書きしません。');
 }
 const exactMoves=row=>{
  if(!row||row.mega_level!=null||row.charged3)return false;
  const data=catalog[row.species];
  return !!(data&&!isPartyMegaSpecies(row.species,data)&&data.fastMoves?.includes(row.fast)&&
    data.chargedMoves?.includes(row.charged1)&&data.chargedMoves?.includes(row.charged2)&&row.charged1!==row.charged2);
 };
 const exactBuild=row=>exactMoves(row)&&['atk','def','hp'].every(k=>Number.isInteger(row[k])&&row[k]>=0&&row[k]<=15)&&
   typeof row.level_override==='number'&&row.level_override>=1&&row.level_override<=50&&Number.isInteger(row.level_override*2);
 const opponents=known.map(id=>members.find(slot=>slot.species===id));
 if(!opponents.every(exactMoves))return invalid('確認済みの通常技・ゲージ技2つがそろわないため未検証です。編成の技を確認し、再度観測を開いてください。');
 const own=owned.filter(exactBuild);
 if(own.length<3){
  invalid('構築画面の自分のパーティから、技・個体値・PLを指定した3体以上が必要です。初期値では計算しません。');
  fallback('自分のパーティを確認',()=>{tab('compose');$('members').scrollIntoView({block:'nearest'});});
  return false;
 }
 const controlGroup=(title,rows,knownLead=null,recorded=[])=>{
  const field=node('fieldset');field.style.minWidth='0';field.append(node('legend',title));host.append(field);
  const inputs=['先発','控え1','控え2'].map((role,i)=>{
   const label=node('label',role+' '), select=node('select');
   select.style.maxWidth='100%';select.append(new Option('選択してください',''));
   rows.forEach((row,n)=>select.append(new Option(partyDisplay(row.species),String(n))));
   if(i===0&&knownLead!==null){select.value=String(rows.findIndex(r=>r.species===knownLead));select.disabled=true;}
   if(recorded.length===3&&recorded.every(id=>rows.some(r=>r.species===id)))select.value=String(rows.findIndex(r=>r.species===recorded[i]));
   label.append(select);field.append(label);return select;
  });
  return ()=>inputs.some(x=>x.value==='')?null:inputs.map(x=>rows[Number(x.value)]);
 };
 const a=controlGroup('A 今回比べる自分の3体',own,null,timelineEntry?.own_picks),b=controlGroup('B 別の自分の3体・順番',own);
 const foe=controlGroup(match.lead?'相手の順番（先発は観測済み、控え順は仮定）':'相手の順番（観測なし。3体をこの順で仮定）',
                       opponents,match.lead);
 const stats=node('fieldset');stats.style.minWidth='0';stats.append(node('legend','相手の耐久条件（個体値とPLは仮定）'));
 const statFields=new Map();
 for(const row of opponents){
  const box=node('div');box.append(node('strong',partyDisplay(row.species)+' '));
  const fields=[['atk','攻撃IV',0,15,1],['def','防御IV',0,15,1],['hp','HP IV',0,15,1],['level_override','PL',1,50,.5]].map(([id,caption,min,max,step])=>{
   const label=node('label',caption+' '), input=node('input');input.type='number';
   input.style.width='5em';input.min=min;input.max=max;input.step=step;input.inputMode=step===1?'numeric':'decimal';
   input.setAttribute('aria-label',partyDisplay(row.species)+' '+caption);
   label.append(input);box.append(label);return [id,input];
  });
  statFields.set(row.species,fields);stats.append(box);
 }
 host.append(stats);
 const consentLabel=node('label',' '), consent=node('input');consent.type='checkbox';
 consentLabel.prepend(consent);
 consentLabel.append(document.createTextNode(' 相手の未確認の順番・個体値・PLは、入力した仮定で固定する'));
 const run=node('button','仮定条件を固定して比較');run.type='button';
 const result=node('div');host.append(consentLabel,run,result);
 const asTrio=rows=>rows?.length===3&&new Set(rows.map(x=>x.species)).size===3?rows:null;
 function request(){
  const aa=asTrio(a()),bb=asTrio(b()),foeCards=asTrio(foe());
  if(!consent.checked||!aa||!bb||!foeCards||aa.every((x,i)=>x.species===bb[i].species))return null;
  const opp=foeCards.map(row=>({...row,...Object.fromEntries(statFields.get(row.species).map(([k,x])=>[k,x.value.trim()!==''?Number(x.value):null]))}));
  if(!opp.every(exactBuild))return null;
  const candidates=[{id:'A',members:continuityCards(aa)},{id:'B',members:continuityCards(bb)}], cases=[{id:'X',members:continuityCards(opp)}];
  if(![...candidates,...cases].every(row=>row.members))return null;
  return {quick_three:true,ruleset_id:'cp1500-lv50-v1',policy:'native-standard-both-v1',candidates,cases};
 }
 let revision=0,running=false;
 const edit=()=>{
  revision++;result.replaceChildren();
  delete state.dataset.trCalculation;
  state.textContent='条件が変わりました。比較前の結果・練習は破棄しました。';
 };
 host.oninput=edit;host.onchange=edit;
 const names=rows=>rows.map(x=>partyDisplay(x.species)).join(' → ');
 const validCount=(n,max)=>Number.isInteger(n)&&n>=0&&n<=max;
 const moveText=id=>typeof id==='string'&&id?(typeof partyMoveLabel==='function'?partyMoveLabel(id):id):'';
 const resumeLabels={data_version_ids:'版ID',turn:'ターン',hp:'HP',energy:'エネルギー',shields:'盾',switch_clock:'交代時計',seed:'乱数',legal_actions:'合法手',events:'行動履歴',owner_scope:'所有者照合'};
 const missingResumeText=()=>{
  const keys=Array.isArray(timelineEntry?.exact_resume?.missing)&&timelineEntry.exact_resume.missing.length
   ?timelineEntry.exact_resume.missing
   :['data_version_ids','turn','hp','energy','shields','switch_clock','seed','legal_actions','events'];
  return keys.map(k=>resumeLabels[k]||k).join('・');
 };
 function meterBar(ratio,color){
  const track=node('div'),fill=node('span');
  Object.assign(track.style,{width:'100%',height:'5px',background:'#243041',borderRadius:'3px',overflow:'hidden',margin:'2px 0'});
  track.setAttribute('aria-hidden','true');
  const pct=Math.max(0,Math.min(100,Math.round(ratio*100)));
  Object.assign(fill.style,{display:'block',width:pct+'%',height:'100%',background:color});
  track.append(fill);return track;
 }
 function renderResourceCard(caption,side,members,oppPublic=null){
  const box=node('div');
  box.style.cssText='min-width:0;overflow-wrap:anywhere;border-left:3px solid #657487;padding-left:6px;margin:4px 0';
  const slot=side?.slots?.[side.active_slot];
  if(!slot||!validCount(side.active_slot,2)||slot.species!==members[side.active_slot]?.species||
     !validCount(slot.max_hp,2000)||!slot.max_hp||!validCount(slot.hp,slot.max_hp)||
     !validCount(slot.energy,100)||!validCount(side.shields,2)||!validCount(side.switch_clock_ms,45000)){
   box.append(node('p',caption+' 状態未確認'));return box;
  }
  const alive=side.slots.filter(s=>validCount(s?.hp,2000)&&s.hp>0).length;
  box.append(
   node('strong',caption+' ｜ '+partyDisplay(slot.species)+'（生存 '+alive+'/3）'),
   meterBar(slot.hp/slot.max_hp,'#54d6ad'),
   meterBar(slot.energy/100,'#6fa8ff'),
   node('p','HP '+slot.hp+'/'+slot.max_hp+'・エネルギー '+slot.energy+'・盾 '+side.shields+'・交代まで '+side.switch_clock_ms/1000+'秒')
  );
  if(oppPublic&&typeof oppPublic.species==='string'&&validCount(oppPublic.hp_bucket_5pct,20)&&validCount(oppPublic.shields,2)){
   box.append(node('p','相手 '+partyDisplay(oppPublic.species)+' 公開HP帯 約'+oppPublic.hp_bucket_5pct*5+'%・盾 '+oppPublic.shields,'note'));
  }
  return box;
 }
 function buildTimelineEvents(row,members){
  const entries=[];
  const push=(turn,seq,text)=>{if(validCount(turn,501))entries.push({turn,seq,text});};
  const openOwn=row.opening?.own?.slots?.[row.opening?.own?.active_slot]?.species||members[0]?.species;
  const openOpp=row.opening?.opponent?.species;
  if(openOwn&&openOpp)push(0,0,'0T 開始：'+partyDisplay(openOwn)+' vs '+partyDisplay(openOpp)+'（盾 2-2）');
  const alt=row.alternate_action;
  if(validCount(alt?.turn,501)&&typeof alt.species==='string')
   push(alt.turn,0.5,alt.turn+'T 分岐：'+partyDisplay(alt.species)+' 温存（通常技）');
  const shield=row.evidence?.shield_trade;
  if(validCount(shield?.turn,501)&&['self','opponent'].includes(shield.side))
   push(shield.turn,Number.isFinite(shield.seq)?shield.seq:1,shield.turn+'T 盾消費：'+(shield.side==='self'?'相手':'自分')+'が盾'+(shield.move?'（'+moveText(shield.move)+'）':''));
  const unshielded=row.evidence?.first_unshielded_charge;
  if(validCount(unshielded?.turn,501)&&['self','opponent'].includes(unshielded.side)&&typeof unshielded.species==='string')
   push(unshielded.turn,Number.isFinite(unshielded.seq)?unshielded.seq:2,unshielded.turn+'T ゲージ直撃：'+(unshielded.side==='self'?'自分 ':'相手 ')+partyDisplay(unshielded.species)+(unshielded.move?'・'+moveText(unshielded.move):''));
  const swap=row.first_voluntary_switch?.event;
  if(validCount(swap?.turn,501)&&swap.side==='self'&&members.some(x=>x.species===swap.species))
   push(swap.turn,Number.isFinite(swap.seq)?swap.seq:3,swap.turn+'T 任意交代：'+partyDisplay(swap.species)+'へ');
  const caught=row.evidence?.switch_catch;
  if(validCount(caught?.turn,501)&&typeof caught.into==='string')
   push(caught.turn,Number.isFinite(caught.seq)?caught.seq:4,caught.turn+'T 交代受け：'+partyDisplay(caught.into)+'が受け止め'+(caught.move?'（'+moveText(caught.move)+'）':''));
  if(validCount(row.first_ko?.before?.turn,501)){
   const koEvents=Array.isArray(row.first_ko.events)?row.first_ko.events:[];
   const koTurn=validCount(koEvents[0]?.turn,501)?koEvents[0].turn:row.first_ko.before.turn;
   const koSeq=Number.isFinite(koEvents[0]?.seq)?koEvents[0].seq:5;
   const koNames=koEvents.map(e=>typeof e.species==='string'?partyDisplay(e.species):'').filter(Boolean).join('・');
   push(koTurn,koSeq,koTurn+'T 最初のKO：'+(koNames||'双方交代'));
  }
  const rep=row.first_replacement?.event;
  if(validCount(rep?.turn,501)&&typeof rep.species==='string')
   push(rep.turn,Number.isFinite(rep.seq)?rep.seq:6,rep.turn+'T 死に出し：'+(rep.side==='self'?'自分 ':'相手 ')+partyDisplay(rep.species));
  const farm=row.evidence?.farm_down_finish;
  if(validCount(farm?.turn,501)&&validCount(farm?.retained_energy,100))
   push(farm.turn,Number.isFinite(farm.seq)?farm.seq:7,farm.turn+'T 起点突破：通常技で突破（残エネルギー '+farm.retained_energy+'）');
  const letFaint=row.evidence?.let_faint_then_replace;
  if(validCount(letFaint?.turn,501)&&typeof letFaint.species==='string')
   push(letFaint.turn,Number.isFinite(letFaint.seq)?letFaint.seq:8,letFaint.turn+'T 倒れ待ち交代：'+partyDisplay(letFaint.species));
  const drop=row.evidence?.post_replacement_hp_drop;
  if(validCount(drop?.turn,501)&&validCount(drop?.bucket_before,20)&&validCount(drop?.bucket_after,20))
   push(drop.turn,Number.isFinite(drop.seq)?drop.seq:9,drop.turn+'T 交代後の削り：公開HP帯 '+drop.bucket_before*5+'%→'+drop.bucket_after*5+'%');
  if(validCount(row.turns,501)&&Object.hasOwn(PAIR_OUTCOMES,row.outcome))
   push(row.turns,999999,row.turns+'T 決着：'+PAIR_OUTCOMES[row.outcome]);
  entries.sort((x,y)=>(x.turn-y.turn)||(x.seq-y.seq));
  const list=node('ol',null,'tour-tactical-timeline');
  list.style.cssText='padding-inline-start:1.2em;margin:4px 0;font-size:0.9em;overflow-wrap:anywhere';
  for(const item of entries)list.append(node('li',item.text));
  return list;
 }
 run.onclick=async()=>{
  if(running)return;
  result.replaceChildren();
  const sent=request(), version=revision;
  if(!sent){state.textContent='A/Bの異なる3体・順番、確認済みの相手3体の順番、各IV/PLと仮定の確認を入れてください。';return;}
  const stamp=JSON.stringify(sent);
  const still=()=>active()&&revision===version&&JSON.stringify(request())===stamp;
  running=true;run.disabled=true;
  delete state.dataset.trCalculation;
  state.textContent='観測を確認して固定条件で比較しています。';
  try {
   if(!await proof()||!still())throw Error('観測または編成が変わりました。最新の記録から開き直してください。');
   const reply=await api('team-battle/party-continuity',sent);
   if(!still()||!await proof()||!still())throw Error('観測または編成が変わったため、結果を表示しません。');
   const verified=verifyContinuityReply(reply,sent);
   if(!verified)throw Error('計算の条件・決着を確認できませんでした。未検証です。');
   const rows=sent.candidates.map(c=>verified.get(c.id+'/X'));
   const completed=rows.every(row=>row.status==='completed');
   const wins=rows.filter(row=>row.status==='completed'&&row.outcome==='self_ko_win').length;
   const loss=rows.some(row=>row.status==='completed'&&row.outcome==='opponent_ko_win');
   const proven=completed&&wins===1&&loss;
   const meta=node('p','検証ID '+reply.condition_key.slice(0,12)+' ｜ '+reply.ruleset_id+' ｜ '+
    (PAIR_POLICY_LABELS[reply.policy]||reply.policy)+' ｜ 固定CPU比較（実戦勝率ではない）','note tour-evidence-meta');
   const gap=node('div','この局面から練習：未対応（'+missingResumeText()+'が未記録のため途中再開不可）。検証済みの案は下の「最初から対戦」から開始します。','tour-resume-gap');
   gap.setAttribute('role','note');
   gap.style.cssText='border-left:3px solid #ecc86b;padding-left:6px;margin:6px 0;font-size:0.9em;overflow-wrap:anywhere';
   const th=(text,scope)=>{const cell=node('th',text);cell.scope=scope;return cell;};
   const table=node('table'), head=node('thead'),tbody=node('tbody'),header=node('tr');
   table.append(node('caption','観測した相手を固定したCPU比較'),head,tbody);
   ['自分の案','自分の順番','結果'].forEach(label=>header.append(th(label,'col')));
   head.append(header);
   sent.candidates.forEach((c,i)=>{
    const row=node('tr'), outcome=rows[i];
    row.append(th(c.id,'row'),node('td',names(c.members)),node('td',outcome.status==='completed'?
     PAIR_OUTCOMES[outcome.outcome]:'未計算'+(outcome.reason==='timeout'||outcome.reason==='time_budget'?'（時間切れ）':'')));
    tbody.append(row);
   });
   const wrap=node('div',null,'continuity-table');wrap.setAttribute('role','region');wrap.setAttribute('aria-label','仮定を固定した勝ち筋比較');wrap.tabIndex=0;wrap.append(table);
   result.append(meta,gap,node('p','相手の仮定した順番：'+names(sent.cases[0].members)),wrap);
   const grid=pair.cloneNode(false);grid.className='tour-computed-conditions';
   const sameTrio=sent.candidates[0].members.every(a=>sent.candidates[1].members.some(b=>a.species===b.species));
   if(focus==='lead_pressure'&&(!sameTrio||sent.candidates[0].members[0].species===sent.candidates[1].members[0].species))
    result.append(node('p','この組合せでは先発変更だけの効果は未検証です。'));
   for(const [i,row] of rows.entries()){
    const own=sent.candidates[i],column=node('div');
    column.style.minWidth='0';
    column.append(node('strong',own.id+' ｜ '+partyDisplay(own.members[0].species)+' → '+(row.status==='completed'?PAIR_OUTCOMES[row.outcome]:'未計算')));
    if(row.status==='completed'){
     column.append(renderResourceCard('開始時',row.opening?.own,own.members,row.opening?.opponent));
     column.append(buildTimelineEvents(row,own.members));
     if(validCount(row.first_ko?.before?.turn,501))
      column.append(renderResourceCard('最初のKO直前（'+row.first_ko.before.turn+'T）',row.first_ko.before.own,own.members,row.first_ko.before.opponent));
     if(row.own)
      column.append(renderResourceCard('終局（'+(validCount(row.turns,501)?row.turns+'T':'決着')+'）',row.own,own.members));
    }else column.append(node('p','未計算'+(row.reason==='timeout'||row.reason==='time_budget'?'（時間切れ）':'')+'・優劣不明（勝ち扱いにしません）'));
    grid.append(column);
   }
   result.append(node('h4','条件付きの計算結果 ｜ 自分の状態'),grid);
   const compare=node('button','別の戦術を比較（最初のゲージ技を1回温存）');
   compare.type='button';
   const changed=node('div');changed.setAttribute('role','status');
   compare.onclick=async()=>{
    if(!still()||compare.disabled)return;
    compare.disabled=true;changed.replaceChildren();
    const held={...sent,policy:'native-self-hold-first-charge-once-v1'};
    try{
     if(!await proof()||!still())throw Error('記録が変わりました。');
     const other=await api('team-battle/party-continuity',held);
     if(!still()||!await proof()||!still())throw Error('条件を確認できません。');
     const tested=verifyContinuityReply(other,held);
     if(!tested)throw Error('計算条件を確認できません。');
     changed.append(node('p','温存比較ID '+other.condition_key.slice(0,12)+' ｜ 同じ開始状態からの分岐','note'));
     for(const [i,own] of sent.candidates.entries()){
      const base=rows[i],alt=tested.get(own.id+'/X'),move=alt.alternate_action;
      if(alt.status!=='completed'){
       changed.append(node('p',own.id+' ｜ 未計算'+(alt.reason==='timeout'||alt.reason==='time_budget'?'（時間切れ）':'')+'のため未検証（勝ち扱いにしません）。'));
       continue;
      }
      if(base.status!=='completed'||!base.opening||
         JSON.stringify(base.opening)!==JSON.stringify(alt.opening)||!validCount(move?.turn,501)||
         move.chosen!=='fast'||!['charge_0','charge_1'].includes(move.available)||
         !own.members.some(m=>m.species===move.species)){
       changed.append(node('p',own.id+' ｜ 同じ開始状態での温存と決着を確認できず、未検証です。'));continue;
      }
      const actions=pair.cloneNode(false);
      const stdCol=node('div'),holdCol=node('div');
      stdCol.style.minWidth='0';holdCol.style.minWidth='0';
      stdCol.append(node('p','標準 ｜ ゲージ技 → '+PAIR_OUTCOMES[base.outcome]),buildTimelineEvents(base,own.members));
      if(base.own)stdCol.append(renderResourceCard('標準 終局（'+(validCount(base.turns,501)?base.turns+'T':'決着')+'）',base.own,own.members));
      holdCol.append(node('p','温存 ｜ 通常技 → '+PAIR_OUTCOMES[alt.outcome]),buildTimelineEvents(alt,own.members));
      if(alt.own)holdCol.append(renderResourceCard('温存 終局（'+(validCount(alt.turns,501)?alt.turns+'T':'決着')+'）',alt.own,own.members));
      actions.append(stdCol,holdCol);
      changed.append(
       node('strong',own.id+' ｜ '+partyDisplay(move.species)+'・'+move.turn+'ターン目（分岐点）'),
       actions,
       node('p','この局面（'+move.turn+'ターン目）からの直接再開は未対応（保存チェックポイント・乱数・版IDの復元記録なし）。練習は下の「最初から対戦」を使用します。','note')
      );
     }
    }catch(e){if(still())changed.textContent=e.message+' 温存の比較は未検証です。';}
    finally{compare.disabled=false;}
   };
   if(completed)result.append(compare,changed);
   if(proven){
    const winning=sent.candidates[rows.findIndex(r=>r.outcome==='self_ko_win')];
    result.append(node('p','この固定条件では '+winning.id+' が勝利し、もう一方は敗北。練習候補：'+names(winning.members)+'。'));
    const button=selectionPracticeLaunchPayload(result,'この勝った順番で最初から練習',
     {inputsStillMatch:still},{quick_three:true,own_members:winning.members,opponent_members:sent.cases[0].members},
     still,{ref:null,confirm:async()=>{if(!still()||!await proof()||!still())throw Error('観測または仮定が変わりました。比較し直してください。');}});
    if(button)result.append(button);
   }else result.append(node('p',!completed?'片方以上が未計算のため、勝ち筋は未検証です。':
    wins===2?'両方が勝利。この条件では選出の優劣を決めません。':
    wins===0&&rows.every(r=>r.outcome==='opponent_ko_win')?'両方が敗北。この条件での勝ち筋は未確認です。':
    '同時KOを含むため、勝敗が分かれた勝ち筋としては扱いません。'));
   for(const [i,c] of sent.candidates.entries()){
    if(rows[i].status!=='completed'||(proven&&rows[i].outcome==='self_ko_win'))continue;
    const button=selectionPracticeLaunchPayload(result,c.id+'の条件で最初から対戦',
     {inputsStillMatch:still},{quick_three:true,own_members:c.members,opponent_members:sent.cases[0].members},
     still,{ref:null,confirm:async()=>{if(!still()||!await proof()||!still())throw Error('観測または仮定が変わりました。比較し直してください。');}});
    if(button)result.append(button);
   }
   result.append(node('p','練習は表示した順番で通常GLの最初からです。同じ乱数や途中局面は再現しません。'));
   state.dataset.trCalculation='動的 '+reply.counts.completed+'案完走・'+reply.counts.uncomputed+'案未計算';
   state.textContent=reply.counts.completed+'案計算済み・'+reply.counts.uncomputed+'案未計算。';
  }catch(error){if(active()&&revision===version)state.textContent=error?.message||'固定条件の計算は未検証です。';}
  finally{running=false;run.disabled=false;}
 };
 return true;
}
