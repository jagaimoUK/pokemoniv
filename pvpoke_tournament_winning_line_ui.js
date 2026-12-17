// Compare a single documented trio with explicit assumptions, never a real-match replay.
function mountTournamentWinningLine(host,{group,match,isCurrent,verifyEvidence,openRegisteredPractice}){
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
 const controlGroup=(title,rows,knownLead=null)=>{
  const field=node('fieldset');field.style.minWidth='0';field.append(node('legend',title));host.append(field);
  const inputs=['先発','控え1','控え2'].map((role,i)=>{
   const label=node('label',role+' '), select=node('select');
   select.style.maxWidth='100%';select.append(new Option('選択してください',''));
   rows.forEach((row,n)=>select.append(new Option(partyDisplay(row.species),String(n))));
   if(i===0&&knownLead!==null){select.value=String(rows.findIndex(r=>r.species===knownLead));select.disabled=true;}
   label.append(select);field.append(label);return select;
  });
  return ()=>inputs.some(x=>x.value==='')?null:inputs.map(x=>rows[Number(x.value)]);
 };
 const a=controlGroup('A 今回比べる自分の3体',own),b=controlGroup('B 別の自分の3体・順番',own);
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
  state.textContent='条件が変わりました。比較前の結果・練習は破棄しました。';
 };
 host.oninput=edit;host.onchange=edit;
 const names=rows=>rows.map(x=>partyDisplay(x.species)).join(' → ');
 run.onclick=async()=>{
  if(running)return;
  result.replaceChildren();
  const sent=request(), version=revision;
  if(!sent){state.textContent='A/Bの異なる3体・順番、確認済みの相手3体の順番、各IV/PLと仮定の確認を入れてください。';return;}
  const stamp=JSON.stringify(sent);
  const still=()=>active()&&revision===version&&JSON.stringify(request())===stamp;
  running=true;run.disabled=true;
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
   const th=(text,scope)=>{const cell=node('th',text);cell.scope=scope;return cell;};
   const table=node('table'), head=node('thead'),tbody=node('tbody'),header=node('tr');
   table.append(node('caption','観測 '+match.id+' の相手を固定したCPU比較'),head,tbody);
   ['自分の案','自分の順番','結果'].forEach(label=>header.append(th(label,'col')));
   head.append(header);
   sent.candidates.forEach((c,i)=>{
    const row=node('tr'), outcome=rows[i];
    row.append(th(c.id,'row'),node('td',names(c.members)),node('td',outcome.status==='completed'?
     PAIR_OUTCOMES[outcome.outcome]:'未計算'+(outcome.reason==='timeout'||outcome.reason==='time_budget'?'（時間切れ）':'')));
    tbody.append(row);
   });
   const wrap=node('div',null,'continuity-table');wrap.setAttribute('role','region');wrap.setAttribute('aria-label','仮定を固定した勝ち筋比較');wrap.tabIndex=0;wrap.append(table);
   result.append(node('p','相手の仮定した順番：'+names(sent.cases[0].members)),wrap);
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
   result.append(node('p','練習は表示した順番で通常GLの最初からです。同じ乱数や途中局面は再現しません。'));
   state.textContent=reply.counts.completed+'案計算済み・'+reply.counts.uncomputed+'案未計算。';
  }catch(error){if(active()&&revision===version)state.textContent=error?.message||'固定条件の計算は未検証です。';}
  finally{running=false;run.disabled=false;}
 };
 return true;
}
