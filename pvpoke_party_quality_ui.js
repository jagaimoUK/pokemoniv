/* Paired construction comparisons. Only explicit actions may edit local slots. */
function addQualityLocks(card,values={},ownedText=''){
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
 ivWrap.append(document.createTextNode('保有IV候補（複数可・1行1件 例: 0/15/14）'));
 const ivBox=node('textarea');ivBox.rows=2;ivBox.dataset.qualityOwnedIvs='true';
 ivBox.placeholder='例:\n0/15/14\n1/14/15';ivBox.value=ownedText||'';
 const readSpecies=()=>{
  try{return readPartyCard(card).species||'';}catch(_){return '';}
 };
 ivBox.dataset.ownedForm=readSpecies();
 ivBox.addEventListener('input',()=>{
  const form=readSpecies();
  // If the form is not known, bind to nothing, never to a future selection.
  ivBox.dataset.ownedForm=form;
 });
 ivWrap.append(ivBox);controls.append(ivWrap);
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
function parseOwnedIvs(text,slotIndex){
 const trimmed=String(text||'').trim();
 if(!trimmed)return [];
 const entries=trimmed.split(/[\r\n;；]+/).map(s=>s.trim()).filter(Boolean);
 if(entries.length>6)throw Error((slotIndex+1)+'枠目の保有IV候補は最大6件までです');
 const parsed=[],seen=new Set();
 for(const line of entries){
  const m=line.match(/^(\d{1,2})\s*[\/,、，\s-]\s*(\d{1,2})\s*[\/,、，\s-]\s*(\d{1,2})$/);
  if(!m)throw Error((slotIndex+1)+'枠目の保有IV候補「'+line+'」は 0/15/14 形式で入力してください');
  const [atk,def,hp]=m.slice(1).map(Number);
  if([atk,def,hp].some(v=>!Number.isInteger(v)||v<0||v>15))throw Error((slotIndex+1)+'枠目の保有IV候補は0〜15の整数で入力してください');
  const key=atk+'/'+def+'/'+hp;
  if(!seen.has(key)){seen.add(key);parsed.push({atk,def,hp});}
 }
 return parsed;
}
function partyManualIvSnapshot(members){
 const texts=qualityOwnedIvTexts(members);
 return {v:1,slots:Array.from({length:6},(_,i)=>{
  const form=members[i]?.species,ivs=parseOwnedIvs(texts[i],i);
  return form&&ivs.length?{form,ivs}:null;
 })};
}
function partyManualIvText(snapshot,member,index){
 if(snapshot?.v!==1||!Array.isArray(snapshot.slots)||snapshot.slots.length!==6)return '';
 const slot=snapshot.slots[index],form=member?.species;
 if(!form||slot?.form!==form||!Array.isArray(slot.ivs)||slot.ivs.length>6)return '';
 const rowValues=r=>[r?.atk,r?.def,r?.hp];
 if(!slot.ivs.every(r=>rowValues(r).every(n=>Number.isInteger(n)&&n>=0&&n<=15)))return '';
 return slot.ivs.map(r=>rowValues(r).join('/')).join('\n');
}
function qualityLocks(){
 return [...$('members').children].map(card=>Object.fromEntries([...card.querySelectorAll('[data-quality-lock]')].map(x=>[x.dataset.qualityLock,x.checked])));
}
function hasQualityLock(i){return Object.values(qualityLocks()[i]||{}).some(Boolean)}
function partyQualityOptions(intent=null){
 const rawOrder=$('qualityOrder')?.value?.trim();
 const order=rawOrder?rawOrder.split(/[,、，\s]+/).map(v=>Number(v)-1):[0,1,2];
 if(order.length!==3||new Set(order).size!==3||order.some(i=>!Number.isInteger(i)||i<0||i>5))throw Error('相手の枠順は1〜6から異なる3つを入力してください');
 const fine=qualityLocks(),members=getMon();
 if(members.some((m,i)=>!m.species&&Object.values(fine[i]||{}).some(Boolean)))throw Error('空き枠の種族・個体・技は固定できません');
 const texts=qualityOwnedIvTexts(members);
 const ownedIvs=Array.from({length:6},(_,i)=>parseOwnedIvs(texts[i],i));
 if(members.some((m,i)=>!m.species&&ownedIvs[i].length))throw Error('空き枠には保有IV候補を入力できません');
 const keepSpecies=intent==='individuals';
 const useSelectionHistory=$('qualityUseSelectionHistory')?.checked===true;
 return {locks:fine,owned_ivs:ownedIvs,keep_species:keepSpecies,use_selection_history:useSelectionHistory,
  ...(intent?{intent}:{}),development:true,move_variants:$('qualityMoveVariants')?.checked===true,source:$('partyBuildSource')?.value||'confirmed_inventory',opponent_order:order,tendency:$('qualityTendency')?.value||'save_shield',
  evidence:$('qualityObserved').checked?'observed':'hypothesis',more:$('qualityExtra').checked};
}
function clearQualityResult(){
 const pane=$('partyQualityResult');if(pane){pane.replaceChildren();pane.hidden=true;}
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
 return {species:c.species,fast:c.moves[0],charged1:c.moves[1],charged2:c.moves[2],atk:c.ivs[0],def:c.ivs[1],hp:c.ivs[2],level_override:c.level};
}
function qualitySummary(c){
 return c.wins+'勝 '+c.losses+'敗 '+c.draws+'分 ／ '+c.completed+'件完走、時間切れ'+c.timeouts+'、他の未計算'+c.other_uncomputed;
}
function qualityApply(pane,result,plan,still){
 const filled=result.search?.filled_slots||[],q=result.quality;
 if(!filled.length&&plan===q.plans[0])return;
 const button=node('button','この6体を入力に反映（未保存）'),msg=node('p');button.type='button';button.dataset.qualityApply='true';
 pane.append(button,msg);
 button.onclick=async()=>{
  const valid=()=>button.isConnected&&!activeJob&&latest===result&&still();
  if(!valid()){msg.textContent='入力変更または計算中です。再分析してください。';return;}
  button.disabled=true;
  try{
   if(q.source==='confirmed_inventory'&&q.inventory?.ledger_revision!=null){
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
function renderPartyQuality(result,still){
 clearQualityResult();
 const q=result.quality;if(!q)return;
 const pane=qualityPane(result);
 if(q.status!=='evaluated'){
  addLine(pane,({disabled:'対戦機能が無効です',unsupported_rules:'このルール・形態は3対3の対象外です',insufficient_opponents:'相手の選出が不足しています',stale:'計算データが変わりました'})[q.status]||'3対3を計算できませんでした');
  addLine(pane,'動的な推薦は未計算です。下に静的結果を表示します。');return;
 }
 const label=k=>partyDisplay(result.labels[k].species),line=ids=>ids.map(label).join(' → ');
 const provLabel={manual_owned:'手入力の保有IV（技・PLは仮定）',confirmed_inventory:'確認済み台帳',selection_history:'最新厳選履歴IVの仮案（保有未確認）',current_input:'現在入力（未所持/理想）',development_hypothesis:'育成仮案',theory_ideal:'理想仮案'};
 const fmt=k=>{const c=result.labels[k],tag=q.provenance?.[k]?(' ['+(provLabel[q.provenance[k]]||q.provenance[k])+']'):'';return label(k)+' '+c.ivs.join('/')+' CP'+c.cp+' PL'+c.level+' '+c.moves.filter(Boolean).map(partyMoveLabel).join('・')+tag;};
 const policy={standard:'標準',stay:'対面維持',hold:'ゲージ温存',farm:'通常技優先',save_shield:'盾温存',catch:'交代受け',sacrifice:'犠牲'};
 const base=q.plans[0],winner=q.plans[q.recommended];
 const kinds={attack:'攻撃重視',defense:'防御重視',rank1:'ステータス積重視',moves:'技構成の最適化',evolve:'進化・技選択',power_up:'強化'};
 const section=(root,text,open=false)=>{const el=node('details');el.open=open;el.append(node('summary',text));root.append(el);return el;};
 pane.append(node('h3',q.intent==='current'?'現在の6体：動的3対3':q.intent==='individuals'?'個体改善：同じ6種族':q.intent==='replacements'?'入れ替え提案：種族を含めて比較':q.recommended?'3対3の比較で推薦が変わりました':'3対3で比較・元の案を維持'));
 pane.append(node('strong',winner.roster.map(label).join(' / ')));
 addLine(pane,(q.keep_species?'6種族維持（同種族の保有個体比較）':q.source==='theory'?'理想の仮案（未所持を含む）':q.selection_history?'手持ちと保有未確認の履歴仮案を分けて表示':'変更・補完候補は確認済みの手持ち')+' ／ '+(q.target_source==='specified'?'指定相手':'メタの仮想相手')+' ／ '+(q.evidence==='observed'&&q.target_source==='specified'?'本人の観測':'仮説')+'・'+policy[q.tendency]);
 if(q.selection_history){
  const sh=q.selection_history;
  addLine(pane,sh.status==='ok'?'最新厳選履歴から'+sh.species_matched+'種族・'+sh.loaded+'件のIV候補を取得しました。所持と履歴の鮮度は未照合です。技・PLは仮定です。':'最新厳選履歴は取得できませんでした（手入力・台帳のみで比較）。');
 }
 if((q.keep_species||q.selection_history||q.manual_owned_counts?.some(Boolean))&&q.missing_owned_slots?.length){
  addLine(pane,'注意：枠'+q.missing_owned_slots.map(i=>i+1).join('・')+'は現在の保有IV候補が確認できません。現在入力や履歴仮案を、実用可能な保有構成とは分けて判断してください。');
 }
 addLine(pane,'相手の指定順 '+line(q.cases[0])+'。同じ条件で両方が完走した'+winner.paired.common+'戦で、勝ちが'+winner.paired.before.wins+'→'+winner.paired.after.wins+'。実戦勝率ではありません。');
 addLine(pane,'最大'+q.limit+'件中、要求'+q.requested+'、再利用'+q.reused+'、実行'+q.executed+'。追加'+q.total_seconds+'秒。技・IVの別仮説'+q.hypotheses_used+'件、対象外'+q.hypotheses_omitted+'件。');
 if(q.variants_omitted||q.inventory?.has_more||q.inventory?.compared_subset)addLine(pane,'取得または探索の上限があります。候補の一部のみを比較しました。');
 const prepared=Object.entries(q.variants||{});
 if(prepared.length){
  const detail=section(pane,'育成・技構成の比較候補（詳細）');
  for(const [id,v] of prepared){
   const card=section(detail,kinds[v.kind]+' ／ '+label(id)+' CP'+result.labels[id].cp);
   addLine(card,'出発構成 → 比較する構成：'+fmt(v.current)+' → '+fmt(id));
   if(v.requires_training){
    addLine(card,'育成費用：未確認（すな・アメ・アメXL）');
    addLine(card,v.kind==='evolve'?'進化の条件：図鑑データの経路のみ照合。道具・アメ・時間帯などは未確認。':'進化の条件：この比較では進化しない。');
    const moveChanged=v.kind==='evolve'||v.kind==='moves';
    addLine(card,moveChanged?'技の取得可否：未確認。この仮案では限定技・おんがえし・やつあたりを新たに取得する想定はしません。':'技の取得可否：出発構成と同じ技。変更を想定しません。');
   }else addLine(card,'理想比較用の仮案です。保有・取得・育成費用は未確認です。');
  }
  addLine(detail,'候補は探索の入力です。全候補の3対3を完走した意味ではありません。');
 }
 const wins=row=>row.ratings.filter(v=>v!=null&&v>500).length;
 const describe=row=>{const ids=row.ratings.flatMap((v,i)=>v!=null&&v>500?[i+1]:[]);return (ids.length?ids.length+'体（枠'+ids.join('・')+'）':'担当なし')+(row.ratings.includes(null)?' 未計算あり':'');};
 const verdict={baseline:'元の案',current_reference:'現在の6体は維持・育成後の参考',incomplete:'完走不足',history_hypothesis:'履歴の仮案（保有未確認）',static_risk:'担当消失・未計算あり',no_dominance:'改善を確認できず',more_matched_wins:'同条件で勝ちが増加'};
 const outcome=c=>({self_ko_win:'勝ち',opponent_ko_win:'負け',simultaneous_ko:'引分'})[c.outcome]||(c.reason==='timeout'?'時間切れ':'未計算');
 for(const [pos,index] of q.ranking.entries()){
  const p=q.plans[index],root=section(pane,(pos===0?(q.intent==='current'?'現在の6体':'推薦案'):'比較案 '+(pos+1))+' ｜ '+verdict[p.decision],pos===0||(q.recommended===0&&p.reason==='owned_combo'));
  addLine(root,qualitySummary(p.counts)+'（固定した順番と方針）');
  for(const id of p.roster){
   const v=q.variants?.[id];if(!v)continue;
   addLine(root,kinds[v.kind]+' ／ '+fmt(v.current)+' → '+fmt(id)+(v.requires_training?'。育成後の仮案。費用・進化条件・技の取得可否は要確認。現在の個体には変更を加えません。':'。理想の仮案。'));
  }
  const changes=p.roster.flatMap((id,i)=>id!==base.roster[i]?[[i+1,fmt(base.roster[i]),fmt(id)]]:[]);
  partyReadableTable(root,'元の案との差',['枠','変更前','変更後'],changes,'元の案と同じ6体です。');
  if(p!==base){
   const d=p.paired,sd=p.static_delta||{improved:[],worsened:[]};
   const fmtStatic=items=>items.length?items.map(x=>label(x.opponent)+'（担当'+x.answers_before+'→'+x.answers_after+'、最大BR '+x.best_before+'→'+x.best_after+'）').join(' ／ '):'大きな変動なし';
   addLine(root,'【動的3対3の増減】同条件完走'+d.common+'/'+(d.total??d.common)+'戦：改善（敗→勝）'+d.rescued+'件、悪化（勝→敗'+d.lost+'・勝→分/分→敗含む計'+(d.regressed??d.lost)+'件）、未計算→敗北'+(d.uncomputed_to_loss||0)+'件、完走→未計算'+d.dropped+'件');
   addLine(root,'【静的2-2の改善】'+fmtStatic(sd.improved));
   addLine(root,'【静的2-2の悪化】'+fmtStatic(sd.worsened));
   if(p.unowned_slots?.length&&(q.keep_species||q.selection_history||q.manual_owned_counts?.some(Boolean))){
    addLine(root,'【保有未確認の枠】枠'+p.unowned_slots.map(i=>i+1).join('・')+'（保有個体未確認）');
   }
  }
  const s=p.selection;
  if(s.groups)addLine(root,'自分は'+s.groups+'組・'+s.orders+'順、相手は'+q.opponent_groups+'組・'+q.opponent_orders+'順。最も厳しい相手にも別々の担当を3体置ける選出は'+s.matchable+'組。全順の3対3は未実施。');
  const best=p.best;
  addLine(root,best?'探索した中の最良例 '+line(best.slots.map(i=>p.roster[i]))+' ／ '+policy[best.policy]+' ／ '+qualitySummary(best.counts):'探索した別順の比較は完走不足です。');
  if(q.intent!=='current')qualityApply(root,result,p,still);
  const summary=p.by_shield['2-2'].map((r,j)=>{
   const old=base.by_shield['2-2'][j],delta=wins(r)-wins(old);
   return [label(r.opponent),describe(old),describe(r),delta>0?'改善':delta<0?'悪化':'同数'];
  });
  partyReadableTable(root,'盾2枚ずつで勝てる担当（Rating 500超）',['相手','前','後','担当数'],summary);
  const all=section(root,'全9盾条件の担当・各枠のRating差');
  for(const [key,rows] of Object.entries(p.by_shield)){
   const d=section(all,'自分–相手 '+key);
   for(const [j,r] of rows.entries()){
    const before=base.by_shield[key][j];
    partyReadableTable(d,label(r.opponent)+' '+describe(before)+' → '+describe(r),['枠・変更後','前','後','差'],r.ratings.map((v,i)=>{
     const b=before.ratings[i];return [(i+1)+' '+label(p.roster[i]),b,v,b==null||v==null?null:(v>b?'+':'')+(v-b)];
    }));
   }
  }
  const trials=section(root,'選出・方針別の経過と練習');
  for(const r of p.runs){
   const c=q.cells[r.cell],mine=r.slots.map(i=>p.roster[i]),enemy=q.cases[r.case];
   const d=section(trials,(r.kind==='fixed'?'固定':'探索')+' '+policy[r.self]+' ／ '+outcome(c)+' ｜ '+line(mine));
   addLine(d,'相手 '+line(enemy)+' ／ '+policy[r.foe]);
   const f=c.facts;
   for(const [field,title] of [['first_ko','最初のKO後'],['first_replacement','後続登場時'],['first_voluntary_switch','最初の交代後']]){
    const a=f[field];if(!a)continue;
    addLine(d,title+' '+a.turn+'ターン目 '+partyDisplay(a.own.species)+' 残HP '+a.own.hp+' ／ ゲージ '+a.own.energy+' ／ 盾 '+a.shields+' ／ 交代待ち '+a.clock/1000+'秒');
   }
   for(const [field,title] of [['shield_trade','盾を消費させた技'],['farm_down_finish','通常技で決着'],['switch_catch','交代受け'],['post_replacement_hp_drop','後続登場後のダメージ']]){
    const a=f[field];if(!a)continue;
    addLine(d,title+' '+(a.side==='self'?'自分':a.side==='opponent'?'相手':'')+' '+(a.species?partyDisplay(a.species):'')+' '+(a.move?partyMoveLabel(a.move):''));
   }
   if(c.status==='completed'&&[...mine,...enemy].every(id=>result.labels[id].moves.every(Boolean))){
    const row=k=>qualityCard(result.labels[k]);
    const start=selectionPracticeLaunchPayload(d,'この順番で最初から練習（通常CPU）',{inputsStillMatch:still},
      {quick_three:true,own_members:mine.map(row),opponent_members:enemy.map(row)},still);
    if(start)d.append(start);
   }
  }
 }
 addLine(pane,'以下は元の案の静的分析です。変更は明示的に反映してから保存してください。');
 pane.scrollIntoView({block:'start'});
}
