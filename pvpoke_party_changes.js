// S03. A row is a pair of runs, not a win selected after seeing the foe.
function partyChangePairs(q,plan,optimized){
 const runs=p=>p.runs.filter(r=>{
  if(!optimized)return r.kind==='fixed';
  const best=p.best;
  if(!best||best.policy!==r.self||String(best.slots)!==String(r.slots))return false;
  return p.runs.some(x=>x.kind==='validation')?r.kind==='validation':
   r.kind==='explore'&&r.case>=best.counts.requested;
 });
 const key=r=>JSON.stringify([r.case,r.foe,...optimized?[]:[r.self,r.slots]]);
 const baseline=new Map(runs(q.plans[0]).map(r=>[key(r),r]));
 const score=cell=>({self_ko_win:'W',opponent_ko_win:'L',simultaneous_ko:'D'})[cell?.outcome]||
  (cell?.reason==='timeout'?'T':'?');
 return runs(plan).flatMap(b=>{
  const a=baseline.get(key(b));if(!a)return [];
  const before=score(q.cells[a.cell]),after=score(q.cells[b.cell]);
  return [{a,b,before,after,known:'WLD'.includes(before)&&'WLD'.includes(after)}];
 });
}
function partyChangeScore(rows){
 const pairs=rows.filter(r=>r.known);
 const wins=k=>pairs.filter(r=>r[k]==='W').length;
 return pairs.length?wins('before')+' → '+wins('after')+'勝（共通 '+pairs.length+'／'+rows.length+'戦）':'共通で決着した試合なし';
}
function partyChanges(root,context){
 const {result,still}=context,q=result.quality,base=q.plans[0];
 const title=partyPanel(root,'改善候補');
 const labels=ids=>ids.map(id=>partyDisplay(result.labels[id].species));
 const line=ids=>labels(ids).join('・');
 const diff=plan=>plan.roster.flatMap((k,i)=>{
  const from=base.roster[i];if(k===from)return [];
  const card=id=>{
   const c=result.labels[id];
   return line([id])+' '+c.ivs.join('/')+' Lv'+c.level+' '+c.moves.filter(Boolean).map(m=>partyMoveLabel(m)).join('・');
  };
  return [{i,k,same:result.labels[k].species===result.labels[from].species,text:card(from)+' → '+card(k)}];
 });
 const plans=q.ranking.filter(i=>i!==0&&diff(q.plans[i]).length);
 const name=changes=>{
  const n=changes.filter(c=>!c.same).length;
  return [n?'ポケモン'+n+'体を入れ替える':'',changes.length>n?'同じポケモンの個体値・技を変更':''].filter(Boolean).join(' ＋ ');
 };
 function summary(x){
  const from=base.roster[x.i],a=result.labels[from],b=result.labels[x.k];
  if(!x.same)return line([from])+' → '+line([x.k]);
  const delta=[];
  if(String(a.ivs)!==String(b.ivs))delta.push(a.ivs.join('/')+' → '+b.ivs.join('/'));
  if(a.level!==b.level)delta.push('Lv'+a.level+' → '+b.level);
  if(String(a.moves)!==String(b.moves)){
   const moves=c=>c.moves.filter(Boolean).map(k=>partyMoveLabel(k)).join('・');
   delta.push(moves(a)+' → '+moves(b));
  }
  return line([x.k])+' '+delta.join('、');
 }
 if(!plans.length){
  addLine(title,'今回の条件で変更候補はありません。固定や手持ちを確認してください。');
  partyImprovementLinks(title);return;
 }
 const detail=node('div');root.append(detail);
 const buttons=new Map();
 for(const i of plans){
  const p=q.plans[i],changes=diff(p),fixed=partyChangePairs(q,p,false);
  const b=partyButton('',()=>draw(i));
  b.append(node('b',name(changes)),node('div',changes.map(summary).join('、')),
   node('div',partyChangeScore(fixed),'party-work-small'),node('div',canApplyPartyChanges(result,p)?'変更先は保有候補':'手持ち・育成の確認が必要','party-work-small'));
  buttons.set(i,b);title.append(b);
 }
 function draw(i){
  context.selected=i;
  for(const [j,b] of buttons)b.setAttribute('aria-pressed',String(i===j));
  detail.replaceChildren();
  const p=q.plans[i],changes=diff(p);
  const roster=partyPanel(detail,'変更前と変更後');
  const marks=base.roster.map((k,j)=>locks().includes(j)||hasQualityLock(j)?'fixed':'');
  roster.append(node('b','現在の6体'));partyCards(roster,labels(base.roster),marks);
  roster.append(node('b','変更後の6体'));partyCards(roster,labels(p.roster),p.roster.map((k,j)=>k===base.roster[j]?marks[j]:'changed'));
  changes.forEach(c=>addLine(roster,c.text));
  if(p.answer_risks?.length)roster.append(node('div','対策を失う・未計算の相手　'+line([...new Set(p.answer_risks.map(a=>a.foe))]),'party-work-warn'));
  const policy={standard:'標準',save_shield:'盾温存',hold:'ゲージ温存',catch:'交代受け',farm:'通常技優先',stay:'対面維持',sacrifice:'犠牲'};
  for(const optimized of [false,true]){
   const title=optimized?'選出・立ち回りを見直す':'入れ替えだけの効果';
   const panel=partyPanel(detail,title),rows=partyChangePairs(q,p,optimized);
   panel.append(node('b',partyChangeScore(rows)));
   addLine(panel,optimized?'各構築で選んだ3体を別の条件で検証。':'同じ枠の順番・戦術と同じ相手で比較。');
   if(!rows.length)continue;
   const value={W:2,D:1,L:0};
   for(const [label,subset] of [['対戦結果',rows],['改善した相手',rows.filter(x=>value[x.before]<value[x.after])],['悪化した相手',rows.filter(x=>value[x.before]>value[x.after])]]){
    panel.append(partyButton(label+' '+subset.length+'件',()=>partyPage(label,page=>{
     const box=partyPanel(page,title+'（先頭が先発）');
     if(!subset.length)addLine(box,'該当なし');
     for(const {a,b,before,after} of subset){
      const item=node('div',null,'party-work-item');
      item.append(node('b','相手　'+line(q.cases[a.case])+'・'+policy[a.foe]));
      for(const [tag,plan,run,code] of [['現在',base,a,before],['変更後',p,b,after]])
       item.append(node('div',tag+'　'+line(run.slots.map(slot=>plan.roster[slot]))+'（'+policy[run.self]+'） '+partyOutcome[code]));
      box.append(item);
     }
    })));
   }
  }
  const area=partyPanel(detail,'3環境で比較');
  const pairing=context.scenario;
  if(pairing?.plan===p&&pairing.still()){
   const rows=partyStockPairedRows(pairing.result,0,1);
   partyTable(area,['環境','現在','変更後','共通'],rows.map(r=>[partyAreas[r.id],r.common?r.ownWins+'勝':'未計算',r.common?r.idealWins+'勝':'未計算',r.common+'／'+r.requested]));
   if(!pairing.result.aggregate.complete)addLine(area,'時計終了や未計算を含むため判定保留です。');
   if(pairing.result.aggregate.comparison?.lost_answers)addLine(area,'勝てる担当を失う相手があります。補完比較で確認してください。');
  }else addLine(area,'同じ環境の同じ相手に対する、両案の基本選出を比較します。');
  area.append(partyButton('保存した3環境でこの案を比較',()=>{
   if(!still()||activeJob||startPending)return;
   if(!partyScenariosApi?.savedRefs()?.every(x=>x?.revision)||partyScenariosApi.savedRefs().length!==3){
    partyJump('compose','partyScenarios');return;
   }
   wrap('future',false,false,null,null,null,null,false,{change:context,plan:p,selectionUnchanged:still});
  }),partyButton('手持ち・育成候補',partyOpenStock));
  const actions=partyPanel(detail,'保存前の変更');
  if(canApplyPartyChanges(result,p))qualityApply(actions,result,p,still);
  else addLine(actions,'未確認・未所持または要育成の候補は、この画面から反映できません。');
  actions.append(partyButton('相性表と詳しい比較',()=>{
   $('partyQualityResult').querySelector('[data-plan-choice="'+i+'"]')?.click();
   $('partyQualityResult').scrollIntoView({block:'start'});
  }));
 }
 draw(plans.includes(context.selected)?context.selected:plans[0]);
}
