// S02 / S05. Keep one precommitted selection per opposing six and policy.
// Summaries, detail lists and practice all use the same case indices.
const partyChoices=[0,1,3],partyChoiceLabels=['現在の選出','選出変更','選出変更＋盾温存'];
const partyOutcome={W:'勝ち',L:'負け',D:'引分',T:'時計終了','?':'未計算'};
const partyAreas={selected:'選択中',current:'現行',first:'主力対策',second:'対策の対策'};
function partyCases(field){
 return field.matches.flatMap((match,index)=>{
  const plan=match.plans[0];
  return match.panel.map((enemy,i)=>({
   match,index,plan,enemy,i,step:plan.steps?.[i]||'unknown',
   outcomes:partyChoices.map(n=>plan.results[n]?.outcomes[i]||'?')
  }));
 });
}
function partyScore(codes){
 const count=c=>Array.from(codes).filter(x=>x===c).length;
 return count('W')+'勝 '+count('L')+'敗'+['D','T','?'].map(c=>count(c)?' '+partyOutcome[c]+count(c):'').join('');
}
function partyReportView(state){
 const {data,still}=state,field=data.fields[state.field],team=data.teams[0];
 const names=ids=>ids.map(id=>partyDisplay(data.labels[id].species));
 const trio=ids=>{const [lead,...back]=names(ids);return lead+' → '+back.join('・')};
 const cases=partyCases(field);
 const group=index=>cases.filter(c=>c.index===index);
 const openMatch=index=>{
  state.match=index;state.choice=0;
  if(currentTab==='weakness'){
   partyPage('選出・対戦結果',page=>{
    const m=field.matches[index],box=partyPanel(page,'想定構築 '+(index+1));
    partyCards(box,names(m.foe));
    for(const n of [0,1])box.append(node('div',partyChoiceLabels[n]+'　'+trio(m.plans[0].results[n].order)));
    box.append(partyButton('相手・選出で練習する',()=>{tab('selection');window.scrollTo(0,0)}));
    list(box,group(index));
   });
  }else{tab('selection');window.scrollTo(0,0)}
 };
 function fieldPicker(root){
  if(data.fields.length<2)return;
  const select=node('select');select.setAttribute('aria-label','比較する環境');
  data.fields.forEach((f,i)=>select.append(new Option(partyAreas[f.id],i,false,i===state.field)));
  select.onchange=()=>{
   state.field=Number(select.value);state.match=state.choice=0;
   partyPaintReport();window.scrollTo(0,0);
  };root.append(select);
 }
 function practice(c,choice,blind=false){
  const order=c.plan.results[partyChoices[choice]].order;
  partyPage(blind?'相手の選出を隠して練習':'苦手な選出を練習',root=>{
   const panel=partyPanel(root,blind?'相手の6体':'指定した相手の3体');
   partyCards(panel,names(blind?c.match.foe:c.enemy));
   const self=partyPanel(root,'自分の選出');partyCards(self,names(order));
   const ok=()=>!activeJob&&!startPending&&still();
   const cards=ids=>ids.map(k=>qualityCard(data.labels[k]));
   if(blind){
    addLine(self,'この6体から相手の先発と控えを抽選し、選出を隠して対戦を始めます。');
    const b=selectionPracticeLaunchPayload(self,'相手の選出を隠して対戦開始',
     {inputsStillMatch:ok,onError:msg=>addLine(self,msg)},()=>{
      // Uniform draw, independent of the simulated outcomes.
      const panel=c.match.panel,draw=panel[Math.floor(Math.random()*panel.length)];
      const own=continuityCards(cards(order)),foe=continuityCards(cards(draw));
      if(!own||!foe){addLine(self,'この技構成は練習に対応していません。');return null}
      return {quick_three:true,own_members:own,opponent_members:foe};
     },ok,null,'blind-party');
    if(b)self.append(b);else addLine(self,'この環境では対戦練習を利用できません。');
   }else{
    addLine(self,'選んだ両者の技・個体値で最初から対戦します。盾の使い方と結果は再現されません。');
    const b=selectionPracticeLaunchPayload(self,'この組み合わせで対戦を練習',
     {detached:!!data.source,inputsStillMatch:ok,onError:msg=>addLine(self,msg)},()=>{
      const own=continuityCards(cards(order)),foe=continuityCards(cards(c.enemy));
      if(!own||!foe){addLine(self,'この技構成は練習に対応していません。');return null}
      return {quick_three:true,own_members:own,opponent_members:foe};
     });
    if(b)self.append(b);else addLine(self,'この環境では対戦練習を利用できません。');
   }
  });
 }
 function detail(c,choice){
  const r=c.plan.results[partyChoices[choice]],trace=r.traces?.[c.i];
  partyPage('選出・勝ち筋の詳細',root=>{
   const foe=partyPanel(root,'相手の6体');partyCards(foe,names(c.match.foe));
   foe.append(node('b','相手の3体'));partyCards(foe,names(c.enemy));
   const mine=partyPanel(root,partyChoiceLabels[choice]);partyCards(mine,names(r.order));
   const comparison=partyPanel(root,'同じ相手への選出と戦術');
   partyChoices.forEach((j,k)=>{
    const order=c.plan.results[j].order;
    comparison.append(node('b',partyChoiceLabels[k]+'　'+partyOutcome[c.outcomes[k]]),node('div',trio(order)));
   });
   const log=partyPanel(root,'交代・HP・ゲージ・盾の推移');
   log.append(node('b','想定結果　'+partyOutcome[c.outcomes[choice]]));
   if(choice===2)addLine(log,'最初に盾を使う場面で、一度だけ受ける方針。');
   if(trace?.decision)addLine(log,trace.decision.turn+'ターン目、'+partyDisplay(trace.decision.species)+'で盾を温存。');
   if(c.step==='remaining')addLine(log,'5条件すべてで敗北。初手の交代先と控えの対策役を見直してください。');
   if(c.step==='regressed')addLine(log,'変更後に悪化しました。変更前の選出・盾配分と比べてください。');
   if(!trace?.events?.length)addLine(log,'この対戦の経過記録はありません。');
   for(const e of trace?.events||[]){
    const flags={self_switch:'交代',self_faint:'ひんし',foe_faint:'相手ひんし',self_replace:'後続登場',foe_replace:'相手の後続登場'};
    const item=node('div',null,'party-work-item');
    item.append(node('b',e.turn+'ターン目　'+(e.flags||[]).map(k=>flags[k]).filter(Boolean).join('・')));
    const hp=node('progress');hp.max=e.max_hp;hp.value=e.hp;hp.setAttribute('aria-label','残りHP');
    item.append(node('div',partyDisplay(e.species)+'　HP '+e.hp+'/'+e.max_hp),hp,
     node('div','ゲージ '+e.energy+'　盾 '+e.shields+(e.clock!=null?'　交代待ち '+e.clock/1000+'秒':'')),
     node('div','相手 '+partyDisplay(e.opponent)+'　盾 '+e.opponent_shields+
      (e.opponent_hp_bucket!=null?'　HP目安 '+e.opponent_hp_bucket*5+'%':'')+
      (e.estimated_energy!=null?'　推定ゲージ '+e.estimated_energy:''),'party-work-small'));
    log.append(item);
   }
   log.append(partyButton('この組み合わせを練習',()=>practice(c,choice)));
  });
 }
 function list(root,rows,choice=null){
  if(!rows.length){addLine(root,'該当なし');return}
  for(const c of rows){
   const pick=choice??2;
   const b=partyButton('',()=>detail(c,pick));
   b.append(node('strong','相手　'+trio(c.enemy)),node('div','自分　'+trio(c.plan.results[partyChoices[pick]].order),'party-work-small'));
   if(choice==null){
    const scores=node('div',null,'party-work-row');
    c.outcomes.forEach((v,i)=>scores.append(node('span',['基本','変更','盾温存'][i]+' '+partyOutcome[v],v==='W'?'party-work-good':v==='L'?'party-work-warn':'')));
    b.append(scores);
   }else b.append(node('b',partyOutcome[c.outcomes[choice]]));
   root.append(b);
  }
 }
 function matchList(root,rows,title,choice=null){
  list(root,rows.slice(0,6),choice);
  if(rows.length>6)root.append(partyButton(title+' 全'+rows.length+'件',()=>partyPage(title,page=>list(partyPanel(page,title),rows,choice))));
 }
 function risk(root,match,full){
  const plan=match.plans[0],single=[],pairs=[];
  for(const t of plan.coverage||[]){
   const ratings=t.ratings.map(r=>r[0]),wins=team.filter((k,i)=>ratings[i]>500);
   if(ratings.some(x=>x==null))single.push(names([t.target])[0]+'　未計算あり');
   else if(wins.length<2)single.push(names([t.target])[0]+'　'+(wins.length?names(wins)[0]+'のみ':'有利な担当なし'));
  }
  for(const c of plan.conflicts||[]){
   pairs.push(names(c.foes).join('＋')+'　'+(c.shared.length?names(c.shared).join('・')+'に集中':'盾の配分で分担困難')+
    (full&&c.blocked.length?'（相手の盾 '+c.blocked.map(x=>x.join('＋')).join('、')+'）':''));
  }
  for(const [label,items] of [['単体の危険（双方盾なし）',single],['組み合わせの危険',pairs]]){
   const block=node('div',null,'party-work-item');block.append(node('b',label));
   for(const t of items.slice(0,full?items.length:2))block.append(node('div',t));
   if(!items.length)block.append(node('div',plan.coverage?.length?'該当なし':'未計算'));
   root.append(block);
  }
  if(plan.coverage?.some(t=>t.all_ratings.flat().some(v=>v==null)))addLine(root,'未計算の盾条件がある相手は組み合わせの判定外です。');
  if(full){
   addLine(root,'相手は標準個体・技の仮定。500を超えると有利です。');
   for(const t of plan.coverage||[]){
    const panel=partyPanel(root,names([t.target])[0]);
    for(let n=0;n<3;n++)partyTable(panel,['自分の盾 '+n,'相手0','相手1','相手2'],
      names(team).map((name,i)=>[name,...t.all_ratings[i].slice(n*3,n*3+3).map(v=>v??'未計算')]));
   }
  }
 }
 function overview(root){
  const layout=node('div',null,'party-report'),body=node('div'),rail=node('div',null,'party-rail');
  root.append(layout);layout.append(body,rail);
  const sections=[];
  function section(short,title){
   const panel=partyPanel(body,title);
   const b=partyButton(short,()=>panel.scrollIntoView({block:'start'}),'');
   rail.append(b);sections.push([panel,b]);return panel;
  }
  const summary=section('概要','評価の概要');fieldPicker(summary);
  summary.append(node('b','自分のパーティ'));partyCards(summary,names(team));
  const focused=cases.filter(c=>c.outcomes.every(x=>'WLD'.includes(x)));
  const wins=i=>focused.filter(c=>c.outcomes[i]==='W').length;
  const byStep=key=>cases.filter(c=>c.step===key);
  const main=node('div',null,'party-work-row');main.append(node('b','対戦結果'),
   node('b',focused.length?[0,1,2].map(wins).join(' → ')+'勝':'共通の決着なし'));summary.append(main);
  const checks=[['selection','選出変更で改善'],['tactic','選出変更後、盾温存で改善'],['remaining','対応困難'],['regressed','変更で悪化'],['unknown','未判定']];
  for(const [key,text] of checks){
   const rows=byStep(key);
   if(!rows.length&&['regressed','unknown'].includes(key))continue;
   summary.append(partyButton(text+' '+rows.length+'件',()=>partyPage(text,page=>list(partyPanel(page,text),rows))));
  }
  summary.append(node('div','基本 → 選出変更 → 盾温存。共通で決着・引分 '+focused.length+'／'+cases.length+'条件。相手は標準戦術の仮説。','party-work-small'));
  const total=k=>data.fields.reduce((a,f)=>a+(f.trials?.[k]||0),0);
  if(total('timeouts')||total('pending')||total('unavailable')||data.aggregate.complete===false)
   summary.append(node('div','総合判定は保留。全試算で時計終了 '+total('timeouts')+'戦、再開待ち '+total('pending')+'戦、その他の未計算 '+total('unavailable')+'戦。','party-work-warn'));
  if(total('pending'))summary.append(partyButton('前回の条件で続きを計算',()=>{
   if(!still()){status('入力が変わりました。再分析してください。');return}
   state.resume();
  }));
  const worst=field.matches.map((m,i)=>({m,i,losses:group(i).filter(c=>c.outcomes[0]==='L').length})).sort((a,b)=>b.losses-a.losses)[0];
  if(!worst){addLine(summary,'比較できる相手がいません。');return}
  const danger=section('相性','単体・組み合わせの危険');risk(danger,worst.m,false);
  danger.append(partyButton('相性表・ほかの組み合わせ',()=>partyPage('相性表',page=>{
   field.matches.forEach((m,i)=>risk(partyPanel(page,'想定構築 '+(i+1)),m,true));
  })));
  function teamLink(panel,m,i){
   panel.append(node('b','想定構築 '+(i+1)+'　基本で'+group(i).filter(c=>c.outcomes[0]==='L').length+'敗'));
   partyCards(panel,names(m.foe));panel.append(partyButton('このパーティの選出・対戦結果',()=>openMatch(i)));
  }
  const teams=section('構築','苦手な相手6体');teamLink(teams,worst.m,worst.i);
  teams.append(partyButton('相手構築の一覧（全'+field.matches.length+'件）',()=>partyPage('相手構築の一覧',page=>{
   field.matches.forEach((m,i)=>teamLink(partyPanel(page,m.source==='specified'?'指定した相手':'想定した相手'),m,i));
  })));
  const compare=section('選出','選出・対戦比較');
  field.matches.forEach((m,i)=>{
   const block=node('div',null,'party-work-item');compare.append(block);
   block.append(node('b','想定構築 '+(i+1)));
   for(const n of [0,1])block.append(node('div',partyChoiceLabels[n]+'　'+trio(m.plans[0].results[n].order)));
   block.append(partyComplementComparisonButton(state,i));
   matchList(block,group(i),'想定構築 '+(i+1)+' の対戦結果');
  });
  matchList(section('戦術','立ち回りの改善'),byStep('tactic'),'交代・HP・ゲージ・盾の推移');
  matchList(section('弱点','対策しきれない弱点（5条件で敗北）'),byStep('remaining'),'対応困難な選出');
  const area=section('環境','環境別の結果');
  partyTable(area,['環境','盾温存で勝ち','対応困難'],data.fields.map(f=>{
   const rows=partyCases(f),done=rows.filter(c=>c.outcomes.every(v=>'WLD'.includes(v)));
   return [partyAreas[f.id],done.filter(c=>c.outcomes[2]==='W').length+'／'+done.length,rows.filter(c=>c.step==='remaining').length+'件'];
  }));
  if(data.fields.length!==3)addLine(area,'保存した3環境は未比較です。');
  area.append(partyButton('3環境を編集・比較',()=>partyJump('compose','partyScenarios')));
  partyImprovementLinks(section('改善','構築の改善候補'));
  function follow(){
   if(!layout.isConnected||layout.closest('[hidden]'))return;
   const current=sections.filter(([s])=>s.getBoundingClientRect().top<innerHeight*.3).at(-1)||sections[0];
   for(const [,b] of sections)b.toggleAttribute('aria-current',b===current[1]);
  }
  partyViews.rail=follow;follow();
 }
 function selection(root){
  const mine=partyPanel(root,'自分の6体');partyCards(mine,names(team));
  const box=partyPanel(root,'相手の6体');fieldPicker(box);
  const select=node('select');select.setAttribute('aria-label','想定する相手の6体');
  field.matches.forEach((m,i)=>select.append(new Option((m.source==='specified'?'指定した相手':'想定構築')+' '+(i+1),i,false,i===state.match)));
  select.onchange=()=>openMatch(Number(select.value));box.append(select);
  const m=field.matches[state.match];if(!m)return;
  const p=m.plans[0],rows=group(state.match),pair=p.conflicts?.[0]?.foes||[];
  partyCards(box,names(m.foe),m.foe.map(k=>pair.includes(k)?'changed':''));
  if(pair.length)box.append(node('div','要注意　'+names(pair).join(' ＋ '),'party-work-warn'));
  box.append(partyButton('相手の6体を編集',partyEnemyEditor));
  if(still()&&typeof aiSpectatorRequest==='function'){
   const selectedField=state.field,selectedMatch=state.match;
   const cards=ids=>ids.map(k=>qualityCard(data.labels[k]));
   const watch=partyButton('この相手6体でAI対AIを観戦',()=>{
    const current=()=>partyViews.report===state&&still()&&state.field===selectedField&&state.match===selectedMatch;
    if(activeJob||startPending||!current())return;
    void wrap('spectator',false,false,null,cards(m.foe),null,null,false,
      {spectatorMembers:cards(team),selectionUnchanged:current});
   });
   box.append(watch);
   if(typeof openWinningLines==='function')box.append(partyButton('この相手と勝ち筋を比較',()=>{
    const current=()=>partyViews.report===state&&still()&&state.field===selectedField&&state.match===selectedMatch;
    if(!current())return;
    tab('selection');openWinningLines({members:cards(team),opponents:cards(m.foe),current});
   }));
  }
  const choices=partyPanel(root,'こちらの選出');
  partyChoices.forEach((n,i)=>{
   const btn=partyButton(partyChoiceLabels[i]+'　'+partyScore(p.results[n].outcomes),()=>{state.choice=i;partyPaintReport()});
   btn.setAttribute('aria-pressed',String(i===state.choice));choices.append(btn);
  });
  partyCards(choices,names(p.results[partyChoices[state.choice]].order));
  addLine(choices,'この相手6体への想定'+rows.length+'通りを同じ3体で比較。相手は標準戦術のみ。選出頻度は未確認です。');
  if(state.choice!==0){
   const drops=m.foe.map(k=>{
    const vs=rows.filter(c=>c.enemy[0]===k&&[0,state.choice].every(n=>'WLD'.includes(c.outcomes[n]))),wins=n=>vs.filter(c=>c.outcomes[n]==='W').length;
    return wins(0)>wins(state.choice)?names([k])[0]+' '+wins(0)+'→'+wins(state.choice)+'勝':'';
   }).filter(Boolean);
   if(drops.length)choices.append(node('div','相手先発別の勝数低下　'+drops.join('、'),'party-work-warn'));
  }
  choices.append(partyComplementComparisonButton(state,state.match));
  const trials=partyPanel(root,'相手の想定選出と対戦結果');
  matchList(trials,rows,'選出・勝ち筋の詳細',state.choice);
  const practiceBox=partyPanel(root,'練習');
  const losses=rows.filter(c=>c.outcomes[state.choice]==='L');
  if(losses.length)practiceBox.append(partyButton('苦手な選出を指定して練習',()=>partyPage('苦手な選出',page=>{
   const list=partyPanel(page,'相手の先発と控え');
   for(const c of losses)list.append(partyButton(trio(c.enemy),()=>practice(c,state.choice)));
  })));
  if(!data.source&&rows.length)practiceBox.append(partyButton('相手の選出を隠して練習',()=>practice(rows[0],state.choice,true)));
 }
 return {overview,selection};
}
function partyEnemyEditor(){
 tab('selection');$('enemy').closest('section').scrollIntoView({block:'start'});
}
function partyImprovementLinks(panel){
 panel.append(partyButton('同じポケモンで個体値・技を比較',()=>{
   if(!$('qualityMoveVariants').checked){
    $('qualityMoveVariants').checked=true;
    $('qualityMoveVariants').dispatchEvent(new Event('input',{bubbles:true}));
   }
   $('compareIndividuals').click();
  }),
  partyButton('ポケモンを入れ替える',()=>$('compareReplacements').click()),
  partyButton('手持ち・育成候補',partyOpenStock));
}
function partyPaintReport(){
 const state=partyViews.report,selection=currentTab==='selection';
 partyHeading.textContent=partyTitles[currentTab];
 const root=$(selection?'partyLineup':'partyOverview');root.replaceChildren();partyViews.rail=null;
 if(!selection&&partyViews.change?.still()&&['individuals','replacements'].includes(partyViews.change.request.quality.intent)){
  partyHeading.textContent='構築の改善';partyChanges(root,partyViews.change);
 }
 if(state&&state.still()&&!state.data.source){
  const view=partyReportView(state);
  if(selection)view.selection(root);else view.overview(root);
 }else if(!root.children.length){
  if(selection){
   const mine=partyPanel(root,'自分の6体');
   partyCards(mine,[...$('members').children].map(c=>c.querySelector('summary').textContent));
   const target=partyPanel(root,'相手の6体');
   target.append(partyButton('相手の6体を入力・編集',partyEnemyEditor),partyButton('大会相手から選ぶ',()=>partyJump('selection','tournamentRegistry')));
   target.append(partyButton('相手の選出を比較する',()=>{
    try{
     if(!getMon().every(m=>m.species)){partyJump('compose','members');partyTip('自分の6体を指定してください。');return}
     const n=partyRosterRows('enemy').length;
     if(n>0&&n!==6){partyEnemyEditor();const box=$('enemy').closest('section');
      const warning=node('p','相手を指定するには6体すべてを入力してください。');
      warning.setAttribute('role','status');box.querySelector('h2').after(warning);
      box.addEventListener('input',()=>warning.remove(),{once:true});return}
     $('analyze').click();
    }catch(e){if(e.partyField)revealPartyFieldError(e);else addLine(target,e.message)}
   }),partyButton('選出練習へ',()=>partyJump('selection','practiceOpen')));
  }else{
   const panel=partyPanel(root,'評価の概要');
   addLine(panel,partyViews.failure?'相手6体ごとの選出は未計算です。通常スーパーリーグ・対応する姿と技で再分析してください。':'構築で6体を決めて分析すると、苦手な組み合わせと選出ごとの結果を確認できます。');
   panel.append(partyButton('パーティを分析',()=>$('analyze').click()));partyImprovementLinks(panel);
  }
 }
}
window.addEventListener('scroll',()=>partyViews.rail?.(),{passive:true});
