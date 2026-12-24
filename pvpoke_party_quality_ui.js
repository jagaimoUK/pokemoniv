/* Paired construction comparisons. Only explicit actions may edit local slots. */
const MAX_MANUAL_IVS_PER_SLOT=/*MAX_MANUAL_IVS_PER_SLOT*/24;
function addQualityLocks(card,values={},ownedText='',slot=0){
 const controls=node('div');controls.style.gridColumn='1/-1';
 const boxes={};
 for(const [key,label] of [['species','種族固定'],['individual','個体固定'],['moves','技固定']]){
  const box=node('input'),wrap=node('label');box.type='checkbox';box.dataset.qualityLock=key;
  box.checked=values?.[key]===true;wrap.append(box,document.createTextNode(label));controls.append(wrap);
  boxes[key]=box;
 }
 const species=boxes.species,individual=boxes.individual;
 const sync=()=>{if(individual.checked)species.checked=true;species.disabled=individual.checked;};
 individual.addEventListener('input',sync);sync();
 const ivWrap=node('label');ivWrap.style.display='block';ivWrap.style.marginTop='6px';
 ivWrap.append(document.createTextNode('保有IV候補（1行1件・最大'+MAX_MANUAL_IVS_PER_SLOT+'件）'));
 const ivBox=node('textarea');ivBox.rows=2;ivBox.dataset.qualityOwnedIvs='true';
 ivBox.placeholder='例:\n0/15/14\n1/14/15';ivBox.value=ownedText||'';
 const error=node('span',null,'party-field-error');error.id='ownedIvError'+slot;
 error.setAttribute('aria-live','polite');ivBox.setAttribute('aria-describedby',error.id);
 const readSpecies=()=>{
  try{return readPartyCard(card).species||'';}catch(_){return '';}
 };
 ivBox.dataset.ownedForm=readSpecies();
 ivBox.addEventListener('input',()=>{
  const form=readSpecies();
  // If the form is not known, bind to nothing, never to a future selection.
  ivBox.dataset.ownedForm=form;
  if(!ivBox.value.trim()||error.textContent)validateOwnedIvField(ivBox,form,false);
 });
 ivBox.onblur=()=>validateOwnedIvField(ivBox,readSpecies(),false);
 ivWrap.append(ivBox,error);controls.append(ivWrap);
 card.querySelector('.fields').append(controls);
}
function qualityOwnedIvTexts(members=getMon()){
 return [...$('members').children].map((card,i)=>{
  const field=card.querySelector('[data-quality-owned-ivs]'),form=members[i]?.species;
  return form&&field?.dataset?.ownedForm===form?field.value:'';
 });
}
function retainedQualityOwnedIvText(previous,next,text){
 return previous?.species&&previous.species===next?.species?text||'':'';
}
function parseOwnedIvs(text){
 const trimmed=String(text||'').trim();
 if(!trimmed)return [];
 const entries=trimmed.split(/[\r\n;；]+/).map(s=>s.trim()).filter(Boolean);
 if(entries.length>MAX_MANUAL_IVS_PER_SLOT)throw Error('保有IV候補は最大'+MAX_MANUAL_IVS_PER_SLOT+'件までです');
 const parsed=[];
 for(const [i,line] of entries.entries()){
  const m=line.match(/^(\d{1,2})\s*[\/,、，\s-]\s*(\d{1,2})\s*[\/,、，\s-]\s*(\d{1,2})$/);
  if(!m)throw Error((i+1)+'行目は 0/15/14 の形式で入力してください');
  const [atk,def,hp]=m.slice(1).map(Number);
  if([atk,def,hp].some(v=>!Number.isInteger(v)||v<0||v>15))throw Error((i+1)+'行目のIVは0〜15の整数で入力してください');
  parsed.push({atk,def,hp});
 }
 return parsed;
}
function validateOwnedIvField(field,form,required){
 try{
  const text=field.value.trim();
  if(text&&!form)throw Error('先にこの枠のポケモンを選んでください');
  const values=parseOwnedIvs(field.dataset.ownedForm===form?text:'');
  setPartyFieldError(field,'');return values;
 }catch(e){
  const error=partyFieldFailure(field,e.message);
  if(required)throw error;
 }
}
function readQualityOwnedIvs(members){
 return Array.from({length:6},(_,i)=>{
  const field=$('members').children[i]?.querySelector('[data-quality-owned-ivs]');
  return field?validateOwnedIvField(field,members[i]?.species,true):[];
 });
}
function partyManualIvSnapshot(members){
 const rows=readQualityOwnedIvs(members);
 return {v:1,slots:Array.from({length:6},(_,i)=>{
  const form=members[i]?.species,ivs=rows[i];
  return form&&ivs.length?{form,ivs}:null;
 })};
}
function partyManualIvText(snapshot,member,index){
 if(snapshot?.v!==1||!Array.isArray(snapshot.slots)||snapshot.slots.length!==6)return '';
 const slot=snapshot.slots[index],form=member?.species;
 if(!form||slot?.form!==form||!Array.isArray(slot.ivs)||slot.ivs.length>24)return '';
 const rowValues=r=>[r?.atk,r?.def,r?.hp];
 if(!slot.ivs.every(r=>rowValues(r).every(n=>Number.isInteger(n)&&n>=0&&n<=15)))return '';
 return slot.ivs.map(r=>rowValues(r).join('/')).join('\n');
}
function qualityLocks(){
 return [...$('members').children].map(card=>Object.fromEntries([...card.querySelectorAll('[data-quality-lock]')].map(x=>[x.dataset.qualityLock,x.checked])));
}
function hasQualityLock(i){return Object.values(qualityLocks()[i]||{}).some(Boolean)}
function partyQualityOptions(intent=null){
 const field=$('qualityOrder'),rawOrder=field?.value?.trim();
 const order=rawOrder?rawOrder.split(/[,、，\s]+/).map(v=>Number(v)-1):[0,1,2];
 if(order.length!==3||new Set(order).size!==3||order.some(i=>!Number.isInteger(i)||i<0||i>5))
  throw partyFieldFailure(field,'1〜6から異なる3つの枠を入力してください');
 if(field)setPartyFieldError(field,'');
 const fine=qualityLocks(),members=getMon(),empty=members.findIndex((m,i)=>!m.species&&Object.values(fine[i]||{}).some(Boolean));
 if(empty>=0)throw partyFieldFailure($('members').children[empty].querySelector('[data-field=species]'),'固定するポケモンを選んでください');
 const ownedIvs=intent==='current'?Array.from({length:6},()=>[]):readQualityOwnedIvs(members);
 const keepSpecies=intent==='individuals';
 const useSelectionHistory=$('qualityUseSelectionHistory')?.checked===true;
 return {locks:fine,owned_ivs:ownedIvs,keep_species:keepSpecies,use_selection_history:useSelectionHistory,
  ...(intent?{intent}:{}),development:true,move_variants:$('qualityMoveVariants')?.checked===true,source:$('partyBuildSource')?.value||'confirmed_inventory',opponent_order:order,tendency:$('qualityTendency')?.value||'save_shield',
  evidence:$('qualityObserved').checked?'observed':'hypothesis',more:$('qualityExtra').checked};
}
function clearQualityResult(){
 const pane=$('partyQualityResult');if(pane){pane.replaceChildren();pane.hidden=true;delete pane.dataset.qualityPlan;delete pane.dataset.qualityShield;delete pane.dataset.qualityFilter;delete pane.dataset.qualityRunning;}
}
function qualityPane(result){
 const pane=$('partyQualityResult');
 const anchor=$((result.quality?.intent==='build'||(result.search&&(result.search.filled_slots?.length||result.kind==='owned_build_unavailable')))?'ownedBuildResult':'analysisQualityAnchor');
 anchor.before(pane);pane.hidden=false;pane.replaceChildren();return pane;
}
function previewStaticParty(result){
 const pane=qualityPane(result);
 pane.append(node('h3','静的な先頭案・3対3を計算中'));
 addLine(pane,result.roster.map(k=>partyDisplay(result.labels[k].species)).join(' / '));
 partyReadableTable(pane,'担当の有無',['相手','担当数'],Object.values(result.matchup_brief?.rows||{}).flat().slice(0,6).map(x=>[partyDisplay(result.labels[x.opponent]?.species||x.opponent),x.answers]));
}
function qualityCard(c){
 return {species:c.species,fast:c.moves[0],charged1:c.moves[1],charged2:c.moves[2]||'',atk:c.ivs[0],def:c.ivs[1],hp:c.ivs[2],level_override:c.level};
}
function canApplyPartyChanges(result,plan){
 const q=result.quality;
 if(!['individuals','replacements'].includes(q.intent))return true;
 return plan.roster.every((k,i)=>k===result.roster[i]||
  (['manual_owned','confirmed_inventory'].includes(q.provenance?.[k])&&!q.variants?.[k]?.requires_training));
}
function qualityApply(pane,result,plan,still){
 if(!canApplyPartyChanges(result,plan)){
  addLine(pane,'変更先の手持ち・育成を確認できないため、比較のみです。');return;
 }
 if(plan.roster.some((k,i)=>k!==result.roster[i]&&result.quality.provenance?.[k]==='manual_owned'))
  addLine(pane,'手入力した個体値の技とレベルは仮定です。');

 const filled=result.search?.filled_slots||[],q=result.quality;
 if(!filled.length&&plan===q.plans[0])return;
 const button=node('button',result.kind==='strategic_preview'&&result.source==='theory'?'理想案を入力に反映（未保存・保有未確認）':'この6体を入力に反映（未保存）'),msg=node('p');button.type='button';button.dataset.qualityApply='true';
 pane.append(button,msg);
 button.onclick=async()=>{
  const valid=()=>button.isConnected&&!activeJob&&(result.kind==='strategic_preview'||latest===result)&&still();
  if(!valid()){msg.textContent='入力変更または計算中です。再分析してください。';return;}
  button.disabled=true;
  try{
   if(q.inventory?.ledger_revision!=null){
    const fresh=await api('party/owned-candidates',{});
    if(fresh.ledger_revision!==q.inventory.ledger_revision)throw Error('保有台帳が更新されました。再分析してください。');
   }
   if(!valid())throw Error('条件が変わりました。再分析してください。');
   const old=getMon(),fixed=locks(),fine=qualityLocks(),ownedTexts=qualityOwnedIvTexts();
   const rows=old.map((m,i)=>{
    const id=plan.roster[i],changed=id!==result.roster[i];
    if(!changed&&!filled.includes(i))return m;
    if(fixed.includes(i)||(filled.length&&!filled.includes(i))||(filled.includes(i)&&m.species))throw Error('固定枠または入力済み枠は変更できません');
    const c=qualityCard(result.labels[id]),lock=fine[i];
    if(lock.individual||(lock.species&&c.species!==m.species)||(lock.moves&&['fast','charged1','charged2'].some(k=>c[k]!==m[k])))throw Error('固定条件が変わりました');
    return c;
   });
   const apply=members=>{
    renderMon(members.map((m,i)=>({...m,locked:fixed.includes(i),quality_lock:fine[i],
      owned_ivs_text:retainedQualityOwnedIvText(old[i],m,ownedTexts[i])})));
    inputRevision++;lastReportRevision=-1;latest=null;$('partyCurrentTable').hidden=true;updatePartyBattleLink();strategyTargets();
    for(const id of ['swapAdvice','weakResult','ownedBuildResult','partyQualityApplied','selectionResult','strategyResult'])$(id).replaceChildren();
    delete $('strategyResult').dataset.calculated;tab('compose');
   };
   apply(rows);
   const rev=inputRevision,undo=node('button','反映前の入力に戻す'),save=node('button','保存・別名保存を開く');
   const box=$('partyQualityApplied');
   addLine(box,'反映しました。未保存です。保有台帳とゲーム内の個体は変更していません。');
   undo.onclick=()=>{if(inputRevision===rev&&!activeJob){apply(old);status('入力を戻しました。保存済みの内容は変更していません。');}};
   save.onclick=()=>$('partyLibraryOpen').click();box.append(undo,save);box.scrollIntoView({block:'center'});
  }catch(e){msg.textContent=e.message;}finally{button.disabled=false;}
 };
}
function renderPolicyComparison(root,quality){
 const q=quality?.policy_comparison;
 if(quality?.running||q?.comparison!=='fixed_native_scenarios_not_probability'||
    !Array.isArray(q.policies)||q.policies.length!==2||q.policies[0]!=='standard'||q.policies[1]!=='hold')return;
 const total=q.requested_pairs,completed=q.completed_pairs,excluded=q.excluded_pairs;
 if(![total,completed,excluded].every(Number.isSafeInteger)||total<=0||completed<0||excluded<0||
    completed+excluded!==total||!q.paired_outcomes||typeof q.paired_outcomes!=='object'||
    Array.isArray(q.paired_outcomes))return;
 const pairs=Object.values(q.paired_outcomes);
 const outcomes=['own','opponent','draw'];
 if(pairs.length!==completed||pairs.some(p=>!Array.isArray(p)||p.length!==2||
    !p.every(v=>outcomes.includes(v))))return;

 const block=node('section',null,'quality-policy-comparison');
 const subject=quality.intent==='build'?'最初の6体（自動作成）':'現在の構築';
 block.append(node('h5',subject+'：ゲージを温存すると？'));
 addLine(block,'同じ選出順・相手方針で '+completed+' / '+total+' 組が比較可能。'+
  (excluded?'比較に使えない条件 '+excluded+' 組。':''));
 if(completed){
  const rows=['通常どおり','ゲージ温存'].map((label,index)=>
   [label,...outcomes.map(v=>String(pairs.filter(p=>p[index]===v).length))]);
  const scroller=node('div',null,'quality-scroll');
  scroller.tabIndex=0;scroller.setAttribute('aria-label','方針別の結果');
  partyReadableTable(scroller,'同条件の3対3結果',['方針','勝ち','負け','引分'],rows);
  scroller.querySelector('table')?.classList.add('quality-table');
  block.append(scroller);
 }else addLine(block,'両方が完走した条件がないため、勝ち負けの比較は表示しません。');
 addLine(block,'ゲージ温存：最初にゲージ技を打てる場面で、1回だけ通常技に替えます。');
 addLine(block,'再現した条件だけの結果です。実戦勝率や推薦順位には使いません。');
 root.append(block);
}
function renderPartyQuality(result,still,resume){
 const q=result.quality;if(!q){clearQualityResult();return;}
 const pane=qualityPane(result);
 pane.dataset.qualityRunning=String(q.running===true);
 pane.classList.add('quality-board');
 if(q.status!=='evaluated'){
  addLine(pane,({disabled:'対戦機能が無効です',unsupported_rules:'このルール・形態は3対3の対象外です',insufficient_opponents:'相手の選出が不足しています',stale:'計算データが変わりました'})[q.status]||'3対3を計算できませんでした');
  addLine(pane,'下に静的な相性結果を表示します。');return;
 }
 const label=k=>partyDisplay(result.labels[k].species),line=ids=>ids.map(label).join(' → ');
 if(q.intent==='build')addLine(pane,'最初の6体は入力済みの枠を残し、従来の探索で双方が盾2枚の1対1を中心に選んだ比較用の案です。別の盾配分と相手の後続は「補完と選出を比較」で検証できます。');
 const base=q.plans[0];
 const ids=[0,...q.ranking.filter(i=>i!==0)];
 const planName=i=>i===0?(q.intent==='build'?'最初の6体（自動作成）':'現在の構築'):'案 '+String.fromCharCode(64+i);
 const verdict={baseline:'比較の基準',current_reference:'育成後の参考',incomplete:'共通の完走不足',
  uncertain:'未決着次第で優劣が変化',selection_risk:'別の相手順で悪化または不確実',history_hypothesis:'保有未確認の仮案',static_risk:'担当消失・未計算あり',no_dominance:'優位を確認できず',balanced_tradeoff:'全体で改善、一部の対戦は悪化',more_matched_wins:'同条件で勝ちが増加'};
 const clockLabel=Number.isSafeInteger(q.battle_clock_ms)&&q.battle_clock_ms>0?'（'+q.battle_clock_ms/1000+'秒）':'';
 const reasons={timeout:'試合の時間切れ'+clockLabel,decision_budget:'行動判定の上限（300回）',turn_limit:'計算ターン数の上限',
  time_budget:'一度の計算予算に到達',worker_timeout:'計算プロセスの打ち切り',
  native_unavailable:'計算プロセスのエラー',unsupported:'この選出は未対応',
  opening_unverified:'開始状態を確認できず',pending:'順次計算中'};
 const policy={standard:'標準',stay:'対面維持',hold:'ゲージ温存',farm:'通常技優先',save_shield:'盾温存',catch:'交代受け',sacrifice:'犠牲'};
 const outcome=c=>({self_ko_win:'勝ち',opponent_ko_win:'負け',simultaneous_ko:'引分'})[c.outcome]||(reasons[c.reason]||'未計算');
 const section=(root,text)=>{const el=node('details',null,'quality-detail');el.append(node('summary',text));root.append(el);return el;};
 const stack=(...items)=>{const el=node('div',null,'quality-stack');el.append(...items);return el;};
 const signed=value=>value>0?'+'+value:String(value);
 const score=c=>c.wins+'勝 '+c.losses+'敗 '+c.draws+'分';
 const deltaBadge=(value,suffix='')=>node('span',value==null?'未計算':signed(value)+suffix,
  'quality-delta '+(value>0?'quality-up':value<0?'quality-down':''));
 const typeMarks={normal:['普','#dfdbcb'],fire:['炎','#ffaf97'],water:['水','#a5dcff'],electric:['雷','#ffe783'],
  grass:['草','#c3ef8c'],ice:['氷','#adf5f3'],fighting:['闘','#ffb9a3'],poison:['毒','#e8affc'],ground:['地','#f6d28a'],
  flying:['飛','#b7c8ff'],psychic:['超','#ffc0dd'],bug:['虫','#d5ea99'],rock:['岩','#ebd49b'],ghost:['霊','#d4bbfa'],
  dragon:['竜','#bdc4ff'],dark:['悪','#d4badc'],steel:['鋼','#b7d4dc'],fairy:['妖','#ffc3ef']};
 const provenance={manual_owned:'手入力の保有IV',confirmed_inventory:'確認済み台帳',selection_history:'履歴の仮案・保有未確認',
  current_input:'現在入力',development_hypothesis:'育成仮案',theory_ideal:'理想仮案'};
 const source=k=>provenance[q.provenance?.[k]]||'';
 const compact=k=>label(k)+' '+result.labels[k].ivs.join('/');
 const typeList=k=>(q.types?.[k]||[]).flatMap(type=>{
  const mark=typeMarks[type];if(!mark)return [];
  const chip=node('span',mark[0],'quality-type');chip.style.setProperty('--type-color',mark[1]);
  return [chip];
 });
 const card=k=>{
  const c=result.labels[k],id=node('strong');
  id.append(...typeList(k),document.createTextNode(label(k)));
  return stack(id,node('span','IV '+c.ivs.join('/')),node('small',c.moves.filter(Boolean).map(partyMoveLabel).join('・')),
   node('small',source(k)+(q.variants?.[k]?.requires_training?'・育成条件は未確認':q.provenance?.[k]==='manual_owned'?'・技とPLは仮定':'')));
 };
 const changes=p=>p.roster.flatMap((k,i)=>k!==base.roster[i]?[i]:[]);
 const notable=rows=>rows?.length?rows.slice(0,2).map(r=>label(r.opponent)).join('・'):'';
 const reasonText=Object.entries(q.reasons||{}).map(([k,n])=>(reasons[k]||'その他')+' '+n+'件').join(' ／ ');
 const title={current:'現在の6体：動的3対3',individuals:'個体改善：同じ6種族',replacements:'入れ替え提案：種族を含めて比較'};
 pane.append(node('h3',title[q.intent]||'パーティ改善・比較結果'));
 addLine(pane,ids.length+'構成を比較 · '+(q.target_source==='specified'?'指定相手':'メタの仮想相手')+
  ' · '+(q.running?'3対3を計算中':'シミュレーション結果'));
 const defaultPlan=q.intent==='build'||q.intent==='current'?q.recommended:q.recommended||ids[1];
 let selected=Number(pane.dataset.qualityPlan ?? defaultPlan ?? 0);
 if(!ids.includes(selected))selected=ids[1]||0;
 let shield=pane.dataset.qualityShield||'2-2',filter=pane.dataset.qualityFilter||'all';
 const detail=node('div');detail.id='qualityPlanDetails';
 const columnName=i=>i===0?'現在':planName(i);
 const columns=ids.map(columnName);
 const planRow=(title,cell)=>[title,...ids.map(i=>cell(q.plans[i],i))];
 function comparisonTable(root,title,first,rows,empty){
  const scroller=node('div',null,'quality-scroll');
  root.append(scroller);
  partyReadableTable(scroller,title,[first,...columns],rows,empty);
  const table=scroller.querySelector('table');
  if(!table)return;
  table.classList.add('quality-table');
  table.style.minWidth=(64+ids.length*46)+'px';
  scroller.tabIndex=0;scroller.setAttribute('aria-label',title);
 }
 const matchupCount=(rows,i,direction)=>{
  if(!i)return '―';
  if(!rows?.length)return '0件';
  return stack(node('strong',rows.length+'件','quality-'+direction),node('small',notable(rows)));
 };
 comparisonTable(pane,'現在の構築との相対比較','評価項目',[
  planRow('共通の完走',(p,i)=>i?stack(node('strong',p.paired.common+' / '+p.paired.total+'戦'),
   node('small','現在 '+p.paired.before.wins+'勝 → '+p.paired.after.wins+'勝')):'基準'),
  planRow('同条件の勝ち差',(p,i)=>i?(p.paired.common?stack(deltaBadge(p.paired.win_gain,'勝'),
   node('small','共通 '+p.paired.common+'戦')):'共通完走なし'):'―'),
  planRow('全員を先発にした比較',(p,i)=>!p.rotation?.total?'対象外':i?
   stack(deltaBadge(p.rotation.win_gain,'勝'),node('small','共通 '+p.rotation.common+'戦 · 悪化 '+p.rotation.regressed+'件')):'基準'),
  planRow('別の相手順',p=>p.best?.validation?stack(node('strong',score(p.best.validation)),
   node('small','未決着 '+p.best.validation.uncomputed+'戦')):'選出保留'),
  planRow('改善対面（盾2対2）',(p,i)=>matchupCount(p.static_delta?.improved,i,'up')),
  planRow('悪化対面（盾2対2）',(p,i)=>matchupCount(p.static_delta?.worsened,i,'down')),
  planRow('比較の根拠',(p,i)=>q.running&&i?'計算中':i===q.recommended&&!q.running?
   stack(node('strong',q.mandatory_incomplete||q.screen_incomplete?'推薦保留':i?'推薦':'現在を維持','quality-up'),node('small',verdict[p.decision])):verdict[p.decision])
 ]);
 pane.append(node('h4','動的3対3の比較'));
 addLine(pane,'下の帯は各案の全固定条件です。勝ち差は両案が完走した同条件だけで比べます。');
 if(q.screen_incomplete)addLine(pane,'事前対戦が途中なので、構築の変更は保留しています。');
 if(q.mandatory_incomplete&&!q.running)addLine(pane,'必須の対戦が途中なので、全案の推薦を保留しています。未計算の対戦から再開できます。');
 if(q.counts.timeouts)addLine(pane,'試合時計の終了 '+q.counts.timeouts+'件は、この比較の勝敗に含めません。');
 if(q.counts.other_uncomputed)addLine(pane,'計算打ち切り・未対応など '+q.counts.other_uncomputed+'件。');
 const battleBars=node('div',null,'quality-battle-bars');pane.append(battleBars);
 for(const i of ids){
  const c=q.plans[i].counts,row=node('div',null,'quality-battle-row');
  const bar=node('div',null,'quality-battle-bar');bar.setAttribute('aria-hidden','true');
  for(const [key,value] of [['win',c.wins],['loss',c.losses],['draw',c.draws],['missing',c.uncomputed]]){
   if(!value)continue;
   const segment=node('span',null,'quality-battle-'+key);
   segment.style.flexGrow=value;bar.append(segment);
  }
  const text=node('small',score(c)+(c.uncomputed?' · 未確定 '+c.uncomputed:''));
  row.append(node('strong',columnName(i)),bar,text);battleBars.append(row);
 }
 if(q.counts?.uncomputed)addLine(pane,q.counts.uncomputed+'件が未計算・判定なし。'+reasonText);
 renderPolicyComparison(pane,q);
 if(q.retryable&&!q.running&&resume){
  const retry=node('button','未計算 '+q.retryable+'件を続ける');retry.type='button';
  retry.onclick=()=>{if(still()){retry.disabled=true;resume();}};pane.append(retry);
 }
 const omitted=(q.manual_omitted||[]).flatMap((count,i)=>count?[(i+1)+'枠目 '+count+'件']:[]);
 if(omitted.length)addLine(pane,'探索上限'+q.pool_limit+'構成。今回の計算対象外：'+omitted.join('、')+'。入力した候補は保存できます。');
 const invalid=(q.manual_invalid||[]).flatMap((count,i)=>count?[(i+1)+'枠目 '+count+'件']:[]);
 if(invalid.length)addLine(pane,'このリーグ条件で計算できなかった手入力候補：'+invalid.join('、')+'。');
 if(q.missing_owned_slots?.length&&(q.keep_species||q.selection_history||q.manual_owned_counts?.some(Boolean))){
  addLine(pane,'保有IVが未確認の枠：'+q.missing_owned_slots.map(i=>i+1).join('・'));
 }
 const choiceRow=node('div',null,'quality-plan-choices');
 pane.append(node('h4','個体値の変更箇所'),choiceRow,detail);
 for(const i of ids){
  const button=node('button',planName(i));button.type='button';button.dataset.planChoice=i;
  button.setAttribute('aria-controls',detail.id);
  button.onclick=()=>{selected=i;pane.dataset.qualityPlan=i;showSelected();};
  choiceRow.append(button);
 }
 const candidates=Object.entries(q.variants||{});
 if(candidates.length&&!q.running){
  const variants=section(pane,'育成・技構成の比較候補（詳細）');
  const kinds={attack:'攻撃重視',defense:'防御重視',rank1:'ステータス積重視',moves:'技構成の最適化',evolve:'進化・技選択',power_up:'強化'};
  const describe=id=>compact(id)+' CP'+result.labels[id].cp+' PL'+result.labels[id].level;
  for(const [id,v] of candidates){
   const hypothesis=section(variants,kinds[v.kind]+' ／ '+label(id)+' CP'+result.labels[id].cp);
   addLine(hypothesis,describe(v.current)+' → '+describe(id));
   if(!v.requires_training){addLine(hypothesis,'理想比較用の仮案です。保有と取得条件は未確認です。');continue;}
   addLine(hypothesis,'育成費用：未確認（すな・アメ・アメXL）');
   if(v.kind==='evolve')addLine(hypothesis,'進化の条件：図鑑データの経路のみ照合。道具・アメ・時間帯などは未確認。');
   if(v.kind==='evolve'||v.kind==='moves')addLine(hypothesis,'技の取得可否：未確認。限定技・おんがえし・やつあたりの新規取得は計算対象外。');
  }
 }
 const conditions=q.running?null:section(pane,'計算条件・再利用件数');
 if(conditions){
  if(q.search?.screen?.teams){
   const s=q.search.screen;
   if(s.known_answer_losses)addLine(conditions,'現在の構築が持つ有利対面を失う '+s.known_answer_losses+'構築は、事前対戦の対象から外しました。');
   if(s.fixed_per_team)addLine(conditions,'事前対戦は各構築に共通の '+s.fixed_per_team+'条件で行います。');
   addLine(conditions,'事前対戦 '+s.teams+'構築 · 相手 '+s.opposing_orders+'順 · '+s.unique+'戦（新規実行を確認 '+s.executed+'、再利用 '+s.cached+'、上限 '+s.limit+'戦）。本比較と'+q.budget_seconds+'秒を共有します。');
  }
  if(q.search?.guarded_targets)addLine(conditions,'唯一の担当を失うか確認した相手 '+q.search.guarded_targets+'条件。');
  addLine(conditions,'相手の指定順 '+line(q.cases[0])+' ／ '+policy[q.tendency]+'（'+(q.evidence==='observed'&&q.target_source==='specified'?'本人の観測':'仮説')+'）。乱数 '+q.seed+'。');
  addLine(conditions,'本比較の要求 '+q.requested+'、再利用 '+q.reused+'（保存済み結果 '+(q.cached||0)+'）、今回実行を確認 '+q.executed+'。本比較の上限 '+q.limit+'戦。');
  for(const [label,counts] of [['事前対戦',q.search?.screen],['本比較',q]]){
   if(counts?.execution_unknown||counts?.not_submitted)
    addLine(conditions,label+'の未計算のうち、未送信 '+(counts.not_submitted||0)+'件、送信を試みたものの着手を確認できなかった対戦 '+(counts.execution_unknown||0)+'件。');
  }
  addLine(conditions,'実測 '+(q.total_seconds??q.seconds)+'秒。技・IVの別仮説 '+q.hypotheses_used+'件、対象外 '+q.hypotheses_omitted+'件。');
  if(q.variants_omitted||q.pool_omitted||q.inventory?.has_more||q.inventory?.compared_subset)addLine(conditions,'取得・探索上限のため候補の一部を比較しました。');
  if(q.selection_history)addLine(conditions,q.selection_history.status==='ok'?'厳選履歴の仮案 '+q.selection_history.loaded+'件。所持と鮮度は未照合。':'厳選履歴は取得できませんでした。');
 }
 function shieldRows(p,key,slots){
  return p.by_shield[key].map((r,j)=>{
   const before=base.by_shield[key][j],answers=row=>row.filter(v=>v!=null&&v>500).length;
   const delta=slots.map(i=>r.ratings[i]==null||before.ratings[i]==null?null:r.ratings[i]-before.ratings[i]);
   const missing=r.ratings.includes(null)||before.ratings.includes(null);
   const countBefore=answers(before.ratings),countAfter=answers(r.ratings);
   return {r,before,countBefore,countAfter,missing,delta,
    up:delta.some(v=>v>0)||(!missing&&countAfter>countBefore),
    down:delta.some(v=>v<0)||(!missing&&countAfter<countBefore)};
  });
 }
 function showSelected(){
  const keys=Object.keys(q.plans[selected].by_shield);
  if(!keys.includes(shield))shield=keys[0];
  const p=q.plans[selected],slots=changes(p),d=p.paired;
  for(const button of choiceRow.querySelectorAll('[data-plan-choice]'))
   button.setAttribute('aria-pressed',String(Number(button.dataset.planChoice)===selected));
  detail.replaceChildren();
  if(slots.length){
   const rows=node('div',null,'quality-changes');
   for(const i of slots){
    const a=card(base.roster[i]),b=card(p.roster[i]);a.classList.add('quality-card');b.classList.add('quality-card');
    const arrow=node('span','→');arrow.setAttribute('aria-label','変更後');
    const row=node('div',null,'quality-change');row.append(a,arrow,b);
    rows.append(node('strong',(i+1)+'枠目'),row);
   }
   detail.append(rows);
  }else addLine(detail,p.roster.map(compact).join(' ／ '));
  if(!q.running&&q.intent!=='current')qualityApply(detail,result,p,still);
  if(selected){
   addLine(detail,d.common?'共通の完走 '+d.common+'戦 · '+score(d.before)+' → '+score(d.after):'共通の完走なし');
   if(d.regressed||d.dropped||d.uncomputed_to_loss)addLine(detail,
    '悪化 '+d.regressed+'件、完走→未計算 '+d.dropped+'件、未計算→敗北 '+d.uncomputed_to_loss+'件。');
  }
  if(selected&&p.rotation?.total){
   const r=p.rotation;
   addLine(detail,'全員が先発・控えを同じ回数担当。共通完走 '+r.common+' / '+r.total+'戦 · '+r.before.wins+'勝 → '+r.after.wins+'勝。未決着を含む勝ち差 '+signed(r.lower)+' ～ '+signed(r.upper)+'勝。');
   if(p.decision==='balanced_tradeoff'){
    const losses=section(detail,'悪化した条件 · 固定 '+d.regressed+'件、全員先発 '+r.regressed+'件、選出検証 '+p.validated.regressed+'件');
    for(const kind of ['fixed','rotation','validation']){
     const runs=plan=>plan.runs.filter(x=>x.kind===kind);
     const prior=runs(base);
     runs(p).forEach((row,j)=>{
      const old=prior[j],a=q.cells[old?.cell],b=q.cells[row.cell];
      const value={self_ko_win:2,simultaneous_ko:1,opponent_ko_win:0};
      if(!(value[a?.outcome]>value[b?.outcome]))return;
      const own=(plan,run)=>line(run.slots.map(i=>plan.roster[i]))+'（'+policy[run.self]+'）';
      addLine(losses,'相手 '+line(q.cases[row.case])+'（'+policy[row.foe]+'）。現在 '+own(base,old)+' '+outcome(a)+' ／ 変更後 '+own(p,row)+' '+outcome(b));
     });
    }
   }
  }
  if(selected&&d.lower!=null&&d.lower!==d.upper)
   addLine(detail,'未決着を両案に最も不利・有利に置いた場合の勝ち差 '+signed(d.lower)+' ～ '+signed(d.upper)+'勝。');
  if(p.answer_risks?.length){
   const risk=section(detail,'担当を失う・確認できない条件 '+p.answer_risks.length+'件');
   for(const a of p.answer_risks)addLine(risk,label(a.foe)+' · 盾 '+a.shield.join('対')+' · '+(a.unknown?'未計算':'有利な担当がゼロ'));
  }
  if(p.conflicts?.length){
   const risks=section(detail,'構築 · 盾を分けたときの対策集中 '+p.conflicts.length+'組');
   addLine(risks,'自分の盾は合計2枚まで。別々の有利な担当を置けるか、1対1の結果で確認します。連戦の勝敗は別です。');
   for(const c of p.conflicts){
    addLine(risks,c.foes.map(label).join('＋')+(c.shared.length?' · 盾なしでは両方を '+label(c.shared[0])+' だけが担当':'')+
     (c.blocked.length?' · 相手の盾が '+c.blocked.map(x=>x.join('＋')).join('、')+' のとき分担できません。':''));
   }
  }
  for(const v of p.boundaries||[]){
   const details=section(detail,'個体 · '+label(v.candidate)+' の対面の変化');
   addLine(details,'開始時のHP '+v.hp.join(' → ')+'。能力変化前に同じ技を受け続けた場合の目安。');
   const names={cmp:'同時発動の先後',dealt:v.fast_changed?'変更した通常技のダメージ':'通常技の与ダメージ',received:'通常技の被ダメージ',
    fast_survived:'通常技を耐える回数',first_survived:'相手の技1を耐える回数',second_survived:'相手の技2を耐える回数'};
   for(const c of v.changes){
    const cmp=x=>x>0?'先':x<0?'後':'同値';
    addLine(details,label(c.opponent)+' · '+Object.entries(names).filter(([k])=>c[k]).map(([k,name])=>
     name+' '+(k==='cmp'?c[k].map(cmp):c[k]).join(' → ')).join(' ／ '));
   }
   if(!v.changes.length)addLine(details,'調べた相手では通常技のダメージ・耐える回数・同時発動の先後に差なし。');
  }
  if(p.best){
   const b=p.best;
   detail.append(node('h4','選出 · '+line(b.slots.map(i=>p.roster[i]))));
   addLine(detail,policy[b.policy]+'で選出を決めた '+score(b.counts)+'、未決着 '+b.counts.uncomputed+'件。選出を固定し、別の相手順と応手を試します。');
   if(b.validation)addLine(detail,'別順で '+score(b.validation)+' · 未決着 '+b.validation.uncomputed+'件。');
   if(b.wins?.length)addLine(detail,'勝てた相手の例　'+line(q.cases[b.wins[0]]));
   if(b.losses?.length)addLine(detail,'崩れた相手の例　'+line(q.cases[b.losses[0]]));
  }
  if(selected&&p.followup){
   addLine(detail,'同じ勝敗で最初の後続対面も同じ場合、控えを含む残HP割合・ゲージ・盾・交代待ちと相手のHP帯・盾・推定ゲージがどれも悪化せず改善 '+(p.followup.better||0)+'件、逆に悪化 '+(p.followup.worse||0)+'件。');
  }
  const stress=(p.pressure||[]).filter(x=>['opponent','opponent_variant'].includes(x.axis));
  if(stress.length){
   const count=k=>stress.filter(x=>x.outcome===k).length;
   addLine(detail,'相手の応手や個体・技を変えても勝利 '+count('retained')+'件 · 勝ちを失った条件 '+count('lost')+'件 · 未決着 '+count('unknown')+'件。');
  }
  const tactic=p.lines?.find(x=>x.result==='rescued')||p.lines?.find(x=>x.result==='lost');
  const flip=tactic?{normal:tactic.before,changed:tactic.after}:
   (p.pressure||[]).find(x=>x.outcome==='lost')||(p.pressure||[]).find(x=>x.outcome==='rescued');
  if(flip){
   const branch=p.runs.find(r=>r.cell===flip.changed),normal=p.runs.find(r=>r.cell===flip.normal);
   detail.append(node('h4','立ち回り · 勝敗が変わる条件'));
   addLine(detail,line(branch.slots.map(i=>p.roster[i]))+' 対 '+line(q.cases[branch.case]));
   for(const r of [normal,branch]){
    const c=q.cells[r.cell];
    addLine(detail,'自分 '+policy[r.self]+' ／ 相手 '+policy[r.foe]+(r===branch&&flip.axis==='opponent_variant'?'（個体・技の別仮説）':'')+' → '+outcome(c));
    const a=c.facts?.decision;
    if(a){
     const action=v=>v.startsWith('switch_')?'交代':v.startsWith('charge_')?'ゲージ技':
      ({fast:'通常技',shield_yes:'盾を使う',shield_no:'盾を残す',wait:'待つ'})[v]||'別の行動';
     addLine(detail,a.turn+'ターン目の '+partyDisplay(a.species)+' で '+action(a.available)+' → '+action(a.chosen));
    }
    const entry=c.facts?.entry;
    if(entry)addLine(detail,partyDisplay(entry.species)+' が残HP '+entry.hp+'、ゲージ '+entry.energy+' で登場。'+
     (entry.closed==='charge'&&entry.hp_spent!=null?'最初のゲージ技までに失ったHP '+entry.hp_spent+'。':''));
   }
   const win=[normal,branch].find(r=>q.cells[r.cell].outcome==='self_ko_win');
   const mine=win.slots.map(i=>p.roster[i]),enemy=q.cases[win.case];
   if(q.battle_clock_ms===270000)addLine(detail,'構築比較は270秒、通常CPUの練習は240秒です。長引く試合では結果が変わることがあります。');
   addLine(detail,'練習では初手が不利な場合の交代先と、誰に盾を残すかを先に決めます。通常CPUとの再戦で結果は変わり得ます。');
   if(!q.running&&[...mine,...enemy].every(id=>result.labels[id].moves.slice(0,2).every(Boolean))){
    const row=k=>qualityCard(result.labels[k]);
    const start=selectionPracticeLaunchPayload(detail,'勝てた選出で練習（通常CPU）',{inputsStillMatch:still},
     {quick_three:true,own_members:mine.map(row),opponent_members:enemy.map(row)},still);
    if(start)detail.append(start);
   }
  }
  if(p.unowned_slots?.length&&selected&&q.source==='confirmed_inventory')
   addLine(detail,'保有未確認の枠 '+p.unowned_slots.map(i=>i+1).join('・'));
  detail.append(node('h4','相手別の相性変化'));
  addLine(detail,planName(selected)+'で改善・悪化がある相手の数。↑ 改善、↓ 悪化、? 未計算あり。');
  const grid=node('div'),list=node('div');
  const filterLabel=node('label','対面の絞り込み'),filterInput=node('select');
  for(const [id,name] of [['all','全件'],['up','改善あり'],['down','悪化あり']])filterInput.append(new Option(name,id));
  filterInput.value=filter;filterLabel.append(filterInput);
  filterInput.onchange=()=>{filter=filterInput.value;pane.dataset.qualityFilter=filter;showShield();};
  detail.append(grid,filterLabel,list);
  const shields=Object.fromEntries(Object.keys(p.by_shield).map(key=>[key,shieldRows(p,key,slots)]));
  const buttons=new Map();
  partyReadableTable(grid,'',['自分＼相手','0枚','1枚','2枚'],[0,1,2].map(a=>[a+'枚',...[0,1,2].map(b=>{
   const key=a+'-'+b,rows=shields[key],button=node('button');
   button.type='button';button.dataset.qualityShield=key;
   const up=rows.filter(r=>r.up).length,down=rows.filter(r=>r.down).length;
   button.append(node('span','↑'+up,'quality-up'),document.createTextNode(' '),node('span','↓'+down,'quality-down'));
   if(rows.some(r=>r.missing))button.append(node('small',' · ?'));
   button.setAttribute('aria-label','自分'+a+'枚、相手'+b+'枚、改善'+up+'件、悪化'+down+'件'+(rows.some(r=>r.missing)?'、未計算あり':''));
   button.onclick=()=>{shield=key;pane.dataset.qualityShield=key;showShield();};
   buttons.set(key,button);return button;
  })]));
  grid.querySelector('table').classList.add('quality-shields');
  function showShield(){
   for(const [key,button] of buttons)button.setAttribute('aria-pressed',String(key===shield));
   list.replaceChildren();
   const rows=shields[shield].filter(row=>filter==='all'||row[filter]);
   const scores=ids.map(i=>new Map(q.plans[i].by_shield[shield].map(row=>[row.opponent,row.ratings])));
   comparisonTable(list,'盾 '+shield.replace('-','対')+'・相手別の最大BR','相手',rows.map(x=>{
    const foe=node('span');foe.append(...typeList(x.r.opponent),document.createTextNode(label(x.r.opponent)));
    const bestBefore=x.before.ratings.includes(null)?null:Math.max(...x.before.ratings);
    return [foe,...ids.map((i,j)=>{
     const ratings=scores[j].get(x.r.opponent);
     if(!ratings||ratings.includes(null))return '一部未計算';
     const max=Math.max(...ratings);
     const scoreClass=max>500?'quality-br-win':max<500?'quality-br-loss':'quality-br-tie';
     const pill=node('strong',String(max),'quality-br '+scoreClass);
     const count=node('small',ratings.filter(value=>value>500).length+'体が有利');
     return stack(pill,count,...(i&&bestBefore!=null?[deltaBadge(max-bestBefore)]:[]));
    })];
   }),'絞り込みに該当する対面はありません。');
   addLine(list,'Battle Rating（BR）は各構築で最も高い値を表示。500超を有利として集計します。');
   if(selected&&slots.length){
    partyReadableTable(list,planName(selected)+'の変更枠',['相手','勝てる担当','変更枠のBR差'],rows.map(x=>[
     label(x.r.opponent),x.missing?'一部未計算':x.countBefore+' → '+x.countAfter+'体',
     stack(...slots.map((i,j)=>stack(node('small',(i+1)+'枠目'),deltaBadge(x.delta[j]))))
    ]),'絞り込みに該当する対面はありません。');
   }
   const exact=section(list,'各枠のBattle Rating・担当の詳細');
   exact.addEventListener('toggle',()=>{
    if(!exact.open||exact.dataset.loaded)return;exact.dataset.loaded='true';
    for(const x of rows){
     partyReadableTable(exact,label(x.r.opponent),['枠・担当','変更前','変更後','差'],x.r.ratings.map((v,i)=>{
      const b=x.before.ratings[i];return [(i+1)+' '+label(p.roster[i]),b,v,deltaBadge(b==null||v==null?null:v-b)];
     }));
    }
   });
  }
  showShield();
  if(!q.running){
   const traits=section(detail,'選出の範囲');
   const s=p.selection;
   if(s?.groups)addLine(traits,'静的に調べた選出は自分 '+s.groups+'組・'+s.orders+'順、相手 '+q.opponent_groups+'組・'+q.opponent_orders+'順。3体別々の担当を置ける選出 '+s.matchable+'組。');
   const chosen=p.runs.filter(r=>r.kind==='explore');
   const trios=new Set(chosen.map(r=>r.slots.join('/'))).size;
   addLine(traits,'実際の3対3で比較した自分の選出 '+trios+'順。'+(p.best?'相手 '+p.best.counts.requested+'順で選出を決め、別の '+p.best.validation.requested+'順で検証。':'選出保留。'));
   if(p.lines?.length){
    const lines=section(detail,'戦術を変えた試合の比較');
    for(const x of p.lines){
     const r=p.runs.find(r=>r.cell===x.after);
     addLine(lines,line(r.slots.map(i=>p.roster[i]))+' 対 '+line(q.cases[r.case])+'（相手 '+policy[r.foe]+'）');
     addLine(lines,'標準 → '+policy[x.policy]+' · '+outcome(q.cells[x.before])+' → '+outcome(q.cells[x.after]));
     for(const cell of [x.before,x.after]){
      const f=q.cells[cell].facts, e=f.entry, a=f.checkpoints?.[0];
      if(a)addLine(lines,partyDisplay(a.species)+' 残HP '+a.hp+'・ゲージ '+a.energy+'、盾 '+a.shields+'、交代待ち '+a.clock/1000+'秒。'+partyDisplay(a.opponent)+' の通常技累計 '+a.observed_fast_hits+'回。');
      if(f.farm_down_finish)addLine(lines,'通常技で倒した後のゲージ '+f.farm_down_finish.retained_energy);
      if(f.switch_catch)addLine(lines,'交代受け '+partyDisplay(f.switch_catch.into));
      if(e?.closed==='charge')addLine(lines,partyDisplay(e.species)+' 登場から '+e.turns+'ターンで '+partyMoveLabel(e.charge)+'。失ったHP '+e.hp_spent+'。');
     }
    }
   }
   const trials=section(detail,'選出・方針別の経過と練習');
   trials.addEventListener('toggle',()=>{
    if(!trials.open||trials.dataset.loaded)return;trials.dataset.loaded='true';
    for(const r of p.runs){
     const c=q.cells[r.cell],mine=r.slots.map(i=>p.roster[i]),enemy=q.cases[r.case];
     const trial=section(trials,(r.kind==='fixed'?'固定':r.kind==='rotation'?'全員先発':r.kind==='optional'?'追加':r.kind==='validation'?'検証':'探索')+' '+policy[r.self]+' ／ '+outcome(c)+' ｜ '+line(mine));
     addLine(trial,'相手 '+line(enemy)+' ／ '+policy[r.foe]);
     const f=c.facts;
     for(const a of f.checkpoints||[]){
      addLine(trial,a.turn+'ターン · '+partyDisplay(a.species)+' 残HP '+a.hp+'、ゲージ '+a.energy+
       (a.fast_to_charge==null?'':'、次の技まで通常技 '+a.fast_to_charge+'回')+'。盾 '+a.shields+'、交代まで '+a.clock/1000+'秒。');
      if(a.bench.length)addLine(trial,'控え '+a.bench.map(m=>partyDisplay(m.species)+' HP '+m.hp+'・ゲージ '+m.energy).join(' ／ '));
      addLine(trial,'相手 '+partyDisplay(a.opponent)+' · 盾 '+a.opponent_shields+'、観測した通常技は累計 '+a.observed_fast_hits+'回。'+
       (a.gross_energy==null?'':'獲得ゲージ計 '+a.gross_energy+'（消費・上限超過を引く前）。')+
       (a.estimated_energy==null?'':'通常技と発動済みの技から推定した残り '+a.estimated_energy+'。'));
     }
     if(f.let_faint_then_replace)addLine(trial,'交代や盾を選ばずに倒れ、後続が登場。効果は同じ相手の標準戦と比較してください。');
     if(f.clock_end)addLine(trial,'時計終了時の自分の盾 '+f.clock_end.shields+'、残った個体 '+f.clock_end.survivors.map(m=>partyDisplay(m.species)+' HP '+m.hp+'・ゲージ '+m.energy).join(' ／ '));
     for(const [field,title] of [['first_ko','最初のKO後'],['first_replacement','後続登場時'],['first_voluntary_switch','最初の交代後']]){
      const a=f[field];if(!a)continue;
      addLine(trial,title+' '+a.turn+'ターン目 '+partyDisplay(a.own.species)+' 残HP '+a.own.hp+' ／ ゲージ '+a.own.energy+' ／ 盾 '+a.shields+' ／ 交代待ち '+a.clock/1000+'秒');
     }
     for(const [field,title] of [['shield_trade','盾を消費させた技'],['farm_down_finish','通常技で決着'],['switch_catch','交代受け'],['post_replacement_hp_drop','後続登場後のダメージ']]){
      const a=f[field];if(!a)continue;
      addLine(trial,title+' '+(a.side==='self'?'自分':a.side==='opponent'?'相手':'')+' '+(a.species?partyDisplay(a.species):'')+' '+(a.move?partyMoveLabel(a.move):''));
     }
     if(c.status==='completed'&&[...mine,...enemy].every(id=>result.labels[id].moves.slice(0,2).every(Boolean))){
      const row=k=>qualityCard(result.labels[k]);
      const start=selectionPracticeLaunchPayload(trial,'この順番で最初から練習（通常CPU）',{inputsStillMatch:still},
        {quick_three:true,own_members:mine.map(row),opponent_members:enemy.map(row)},still);
      if(start)trial.append(start);
     }
    }
   });
  }
 }
 showSelected();
 if(!q.running)pane.scrollIntoView({block:'start'});
}
