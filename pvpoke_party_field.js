// Registration preview. Level override is an analysis input, never proof of ownership.
let partyCpms=[],fieldComparison=null,partyScenariosApi=null;
function trainingEstimate(base,iv,level,cpms,minimum=1,maximum=50){
 if(!base||!iv.every(v=>Number.isInteger(v)&&v>=0&&v<=15))return null;
 const bottom=Math.max(1,minimum),top=Math.min(50,maximum);
 if(!Number.isInteger(bottom*2)||!Number.isInteger(top*2)||bottom>top)return null;
 const at=l=>{
  const m=cpms[l*2-2];
  if(!Number.isFinite(m)||m<=0)return null;
  const hp=base.hp+iv[2];
  const cp=Math.floor((base.atk+iv[0])*Math.sqrt(base.def+iv[1])*Math.sqrt(hp)*m**2/10);
  if(!Number.isFinite(cp))return null;
  return {cp:Math.max(10,cp),hp:Math.max(10,Math.floor(hp*m)),level:l};
 };
 if(level!==null&&(!Number.isInteger(level*2)||level<bottom||level>top))return null;
 const current=level===null?null:at(level);
 if(current&&current.cp>1500)return {over:current.cp};
 let next=null;
 for(let l=top;l>=bottom;l-=.5){
  const v=at(l);if(!v)return null;
  if(v.cp<=1500)return {...v,next:next?.cp,current};
  next=v;
 }
 return {ineligible:true};
}
function attachTrainingEstimate(card){
 const field=k=>card.querySelector('[data-field="'+k+'"]');
 const label=field('hp')?.parentElement;
 if(!label)return;
 const output=node('output',null,'party-estimate');
 output.setAttribute('aria-live','polite');label.after(output);
 function update(){
  output.replaceChildren();output.hidden=true;
  const id=field('species').dataset.species,entry=catalog[id];
  if(!entry)return;
  const inputs=['atk','def','hp'].map(field);
  if(!inputs.some(i=>i.value!==''))return;
  output.hidden=false;
  if(isPartyMegaSpecies(id,entry)||$('partyRuleset').value!=='cp1500-lv50'){
   output.textContent='育成後の試算は通常スーパーリーグ専用です。';return;
  }
  if(inputs.some(i=>!i.value||!i.validity.valid)){
   output.textContent='攻撃・防御・HPを0〜15で入力すると、育成後の数値を表示します。';return;
  }
  const level=field('level_override');
  const r=level.validity.valid&&trainingEstimate(entry.baseStats,inputs.map(x=>x.valueAsNumber),
   level.value===''?null:level.valueAsNumber,partyCpms,entry.levelFloor,entry.levelCap);
  if(!r){output.textContent='レベルまたは計算データを確認できないため未計算です。';return}
  if(r.ineligible||r.over){output.textContent=r.over?'指定レベルでCP '+r.over+'。強化で1500以下にはできません。':'この条件ではCP1500以下になりません。';return}
  output.append(node('strong','育成後の目安'));
  const stats=node('div',null,'party-work-cards');
  for(const [key,value] of [['最大CP',r.cp],['育成後HP',r.hp],['レベル',r.level]]){
   const col=node('div',key);col.append(node('b',value));stats.append(col);
  }
  output.append(stats);
  addLine(output,r.next?'次の強化でCP '+r.next+'（1500超過）':'レベル上限です。');
  addLine(output,r.current?'指定レベルの試算　CP '+r.current.cp+' ／ HP '+r.current.hp+' ／ 残り'+((r.level-r.current.level)*2)+'回':'現在のレベルは未確認です。手持ちの記録は変わりません。');
 }
 card.addEventListener('input',update);card.addEventListener('change',update);
 card.addEventListener('click',update);card.refreshTraining=update;update();
}
function setupField(catalogue){
 partyCpms=catalogue.cpms||[];
 if(!partyScenariosApi)partyScenariosApi=initPartyScenarios({root:$('partyScenarios'),api,catalog,
  meta:()=>{const m=metaItems.find(x=>x.id===$('meta').value);return {id:m?.id,sha256:m?.sha256}},label:partyDisplay,moveLabel:partyMoveLabel});
}
function fieldRequest(mode,stock=null){
 refreshFieldInputs();
 const request=partyCalculationRequest('analyze',false,false,null,'current',mode==='future');
 if(request.ruleset!=='cp1500-lv50'||request.mega_rules)throw Error('通常スーパーリーグを選択してください');
 if(mode==='future'){
  if(stock){
   request.mode='analyze';request.members=stock.own;
   for(const key of ['build_source','candidate_pool','complete_partial'])delete request[key];
   request.locked_slots=[];
  }
  if(request.mode!=='analyze')throw Error('3環境で比較する自分の6体を決めてください');
  const refs=partyScenariosApi?.savedRefs();
  if(!refs||refs.length!==3||refs.some(r=>!r?.revision))throw Error('先に3環境を保存してください');
  request.scenario_refs=refs;
  delete request.meta_preset_id;delete request.meta_sha256;
 }
 if(stock)request.comparison_members=stock.other;
 else if(fieldComparison&&request.mode==='analyze')request.comparison_members=fieldComparison;
 if(!request.opponents&&partyRosterRows('enemy').length)throw Error('相手を指定する場合は6体すべてを入力してください');
 const watch=Array.from($('fieldWatch').querySelectorAll('input:checked'),e=>Number(e.value));
 if(watch.length){
  if(!request.opponents||watch.length!==2)throw Error('後続を指定するには、相手6体を入力し、警戒する2枠を選択してください');
  request.watch_backs=watch;
 }
 request.strategic_preview=true;
 return request;
}
function referenceOpponent(ref,panel){
 const worse=[...ref.difference.worse,...ref.difference.draws_lost];
 return worse.find(k=>ref.lead_drops.some(drop=>drop.lead===panel[k][0]))
  ?? worse[0] ?? ref.difference.improved[0];
}
function fieldResult(result,still,context=null){
 const pane=$('partyFieldResult');pane.replaceChildren();pane.hidden=false;pane.dataset.future=String(result.fields.length===3);tab('compose',true);
 const show=(id)=>partyDisplay(result.labels[id].species);
 const line=ids=>ids.map(show).join('・');
 function details(parent,label){
  const d=node('details');d.append(node('summary',label));parent.append(d);return d;
 }
 const score=r=>r.wins+'勝 '+r.losses+'敗 '+r.draws+'分 ／ 時計終了 '+(r.timeouts||0)+' ／ 未計算 '+(r.other_uncomputed??r.uncomputed);
 const names={current:'現行メタ（設定値）',first:'第1段階（予測）',second:'第2段階（予測）',selected:'選択中のメタ'};
 const role={specified:'指定した後続2体',pressure:'強い2体を後続に置く',standard:'基本選出',alternative:'別の選出',XAB:'XAB',ABX:'ABX',ABB:'ABB',ACC:'ACC',reply:'強い後続2体への対策'};
 const cause={selection:'選出変更',policy:'盾温存',either:'選出変更または盾温存',both:'両方を変更',remaining:'今回の5条件では解消せず',draw:'引分に改善',unknown:'未判定',other:''};
 function counterNote(parent,c){
  if(!c)return;
  const [a,x,y]=c.order,[b,d]=c.targets;
  if(c.covered<c.tested)addLine(parent,'盾配分次第で両方には対応できない条件付きの案です。');
  addLine(parent,(c.against==='specified'?'指定した後続へのACC候補':c.against==='ABB'?'ABBに対するACC候補':'強い後続2体への対策候補（ABB未確認）')+'　先発 '+show(a)+' ／ '+show(x)+' で '+show(b)+'、'+show(y)+' で '+show(d)+' に対応。');
  addLine(parent,'相手の盾配分6通りのうち、味方の盾を合計2枚以内にして両方に勝てる配分あり '+c.covered+'通り。'+(c.lead_rescue?'先発は控え共通の苦手に対応。':'先発の補完は未確認。'));
 }
 function answerWarnings(parent,scope){
  for(const a of scope.lost_answers||[]){
   parent.append(node('p','相手 '+show(a.target)+' に対し、盾が双方 '+a.shields.join('・')+'枚の1対1で①の勝てる担当は '+line(a.members)+'。②では勝てる担当がいません。','field-alert'));
  }
  for(const a of scope.sole_answers||[]){
   parent.append(node('p','相手 '+show(a.target)+' に対し、盾が双方 '+a.shields.join('・')+'枚の1対1で①の複数の対策（'+line(a.members)+'）が②では '+show(a.sole)+' だけになります。','field-alert'));
  }
 }
 pane.append(node('h3',result.source?'最初の6体と補完案':'選出と後続対策'));
 const summary=result.aggregate,check=summary.comparison;
 const total=k=>result.fields.reduce((n,f)=>n+(f.trials?.[k]||0),0);
 if(total('unique')){
  const counts=node('div',null,'field-summary');pane.append(counts);
  counts.append(node('strong','全 '+total('unique')+'件　決着・引分 '+total('completed')+'件'));
  addLine(counts,'時計終了 '+total('timeouts')+' ／ 再開待ち '+total('pending')+' ／ その他の未計算 '+total('unavailable'));
  addLine(pane,'今回の処理　再利用 '+total('cached')+'件 ／ 新たに着手 '+total('executed')+'件（途中で止まった対戦を含む）');
  if(total('pending')){
   const retry=node('button','未計算の対戦を再開');retry.type='button';
   retry.onclick=()=>{
    if(activeJob||startPending)return;
    if(!still()){status('条件が変更されました。再計算してください。');return}
    wrap(result.fields.length===3?'future':'field',false,false,null,null,null,null,false,context);
   };
   pane.append(retry);
   addLine(pane,'同じ条件で完了済みの結果を再利用します。試合時計が終了した対戦は再開待ちに含みません。');
  }
 }
 if(check&&check.status!=='single'){
  const message=({unmapped:'複数の交換で担当の対応が決まらないため、変更は保留します。',incomplete:'未計算・未決着があるため変更の判断を保留します。',lost_answer:'②では対策をすべて失う相手がいます。変更は保留します。',regressed:'個別に悪化する相手がいるため、一律の変更は勧めません。',candidate:'今回残った弱点に対する変更候補は②です。試算範囲外は未確認です。',no_gain:'残った弱点に対する改善は確認できません。'})[check.status];
  pane.append(node('p',message,check.status==='candidate'?'field-summary':'field-alert'));
  if(check.lost_answers)addLine(pane,'同数の盾で勝てる担当をすべて失う例が延べ '+check.lost_answers+'件あります。');
  if(check.sole_answers)addLine(pane,'同数の盾で勝てる担当が1体だけになる例が延べ '+check.sole_answers+'件あります。');
 }
 addLine(pane,'試算中の方式です。相手の実際の選出を伏せ、見せ合いでは相手の技・個体値を標準と仮定。各60通りの件数は実戦勝率や選出頻度を示しません。');
 if(result.source){
  addLine(pane,(result.source==='confirmed_inventory'?'確認済み手持ちと入力枠':'理想の候補（保有未確認）')+'　候補 '+result.count+'体、うちシャドウ '+result.shadows+'体。全9盾条件で補完を探し、同種を重複させず6体に絞りました。');
  if(result.inventory)renderFieldInventory(pane,result.inventory);
 }
 addLine(pane,'通常とシャドウは別候補です。リトレーン済みは通常の姿で実際の個体値と技を使います。リトレーン前からの変換やメガはこの試算に含みません。');
 const plans=result.teams.map(roster=>({roster}));
 if(result.source){
  result.roster=result.teams[0];
  result.search={filled_slots:getMon().flatMap((m,i)=>m.species?[]:[i])};
  result.quality={plans,inventory:result.inventory};
 }
 const choices=node('div',null,'field-choice');pane.append(choices);
 result.teams.forEach((team,i)=>{
  const origin=result.origins[i],block=node('div',null,'field-team');
  block.append(node('strong',(i?'② ':'① ')+({input:context?.stock?'手持ち案':'現在の6体',comparison:context?.stock?'比較案':context?.change?'変更後の6体':'控えた6体',pairs:'ペアから作成',ACC:'後続をACCで対策',reply:'相手の強い後続2体を対策'}[origin.source])));
  addLine(block,line(team));choices.append(block);
  if(origin.search)addLine(block,'固定枠を守り、最初のペア '+origin.search.opening_pairs+'組を検討。組み合わせを絞って最後に '+origin.search.final_rosters+'案を比較しました。');
  if(origin.pairs.length)addLine(block,'組み立てた順　'+origin.pairs.map(line).join(' ／ '));
  if(origin.counter)addLine(block,'構築時に想定した相手への静的な対策です。対戦比較では相手6体ごとに選出を決め直します。');
  counterNote(block,origin.counter);
  const more=details(block,'技・個体値と採用理由');
  for(const k of team){const c=result.labels[k];addLine(more,show(k)+'　'+c.ivs.join('/')+'　CP '+c.cp+'　Lv '+c.level+'　'+c.moves.filter(Boolean).map(m=>partyMoveLabel(m)).join('・'))}
  const shared=origin.shared_shields;
  if(shared)addLine(more,'共有盾で別々の担当を割り当てられない条件 '+shared.blocked+'／'+shared.conditions+'（未確認 '+shared.unknown+'）。対策対象 '+shared.target_count+'件・範囲外 '+shared.excluded_targets+'件。');
  for(const s of origin.stages||[]){
   const reason=s.answers.length?s.answers:s.backups;
   if(reason.length)addLine(more,show(s.member)+(s.answers.length?' が穴を補う相手　':' がもう1体の対策になる相手　')+line(reason.map(x=>x.opponent)));
  }
  if(result.source){
   if(result.source==='theory')addLine(block,'理想案です。入力に反映しても所持・育成済みにはなりません。');
   qualityApply(block,result,plans[i],still);
  }
 });
 if(check&&check.status!=='single'){
  addLine(pane,'①の5条件すべてで負けた '+check.remaining+'件のうち、②の基本選出で勝ったのは '+check.resolved+'件。5条件を比べた悪化は延べ '+check.regressions+'件。');
  addLine(pane,'①の基本選出を維持した比較での悪化 '+(check.fixed_lost||0)+'件 ／ 交換先を特定できない相手6体 '+(check.unmapped||0)+'組。');
 }
 if(result.fields.length===3)addLine(pane,summary.complete?'① 基本選出の最も厳しい環境での敗北割合 '+Math.round(summary.worst*100)+'%':'時間切れや未計算があるため、3環境の総合判定を保留しました。');
 if(result.fields.length===3)fieldSensitivity(pane,result);
 result.fields.forEach((f,fi)=>{
  pane.append(node('h3',names[f.id]+(f.revision?'　保存版 '+f.revision:'')));
  addLine(pane,'① 基本選出　'+score(summary.environments[fi]));
  const compared=summary.environments[fi].compared;
  if(compared)addLine(pane,'基本選出で①→②　共通完走 '+compared.common+'件 ／ 勝ちに改善 '+compared.improved+'件 ／ 勝ちを喪失 '+compared.worse+'件 ／ 引分から負け '+compared.draws_lost+'件 ／ 未判定 '+compared.unresolved+'件');
  addLine(pane,'相手メタ '+f.meta_total+'件（シャドウ '+f.shadow_meta+'件）から静的評価 '+f.meta_used+'件。動的対応 '+f.eligible+'件。');
  if(f.lost_answers?.length||f.sole_answers?.length){
   const coverage=details(pane,'相手6体の各組に含まれないメタ候補への対策の変化');
   coverage.open=!!f.lost_answers?.length;
   answerWarnings(coverage,f);
  }
  for(const [j,m] of f.matches.entries()){
   const title=({specified:'指定した相手',meta:'メタ補完',pressure:'こちらへの対策'})[m.source];
   const group=details(pane,title+' '+(j+1)+(m.lost_answers?.length?'　対策喪失あり':'')+'　'+line(m.foe));
   if(j===0)group.open=true;
   answerWarnings(group,m);
   if(!result.source&&!context?.stock){
    const b=node('button','この相手6体で選出練習');b.type='button';
    b.onclick=()=>{if(!still()||activeJob){status('条件が変更されました。再計算してください。');return}
     if(openSelectionPractice(m.foe.map(k=>qualityCard(result.labels[k])),null,true,null,'field'))tab('selection')};
    group.append(b);
   }
   for(const [i,p] of m.plans.entries()){
    const el=node('div',null,'field-team');group.append(el);
    el.append(node('strong',(i?'②':'①')+' 自分の選出（先頭が先発）'));
    counterNote(el,p.acc);
    if(!p.acc)addLine(el,'別々の2体で相手の後続に対応できるACC候補は確認できません。');
    for(const [n,r] of p.results.entries()){
     const row=node('div',null,'field-line');el.append(row);
     row.append(node('strong',role[r.role]+(n>=2?'・盾温存':'・標準')+'　'+line(r.order)));
     addLine(row,score(r));
     if(i){const d=p.difference[n];row.append(node('p','①と同じ相手で再選出　勝ちに改善 '+d.improved.length+' ／ 勝ちを喪失 '+d.worse.length+' ／ 引分から負け '+d.draws_lost.length+' ／ 未判定 '+d.unresolved,d.worse.length||d.draws_lost.length?'field-negative':''));}
    }
    if(p.fixed){
     const d=p.fixed.difference;
     addLine(el,'①の基本選出を維持　'+line(p.fixed_order)+'　'+score(p.fixed)+' ／ 勝ちに改善 '+d.improved.length+' ／ 勝ちを喪失 '+d.worse.length+' ／ 引分から負け '+d.draws_lost.length);
    }else if(i)addLine(el,'①の選出を維持した比較は交換先を特定できず未計算です。');
    if(p.extra)addLine(el,'別の先発・標準　'+line(p.extra.order)+'　'+score(p.extra));
    const options=[p.results[0],p.results[1],p.extra].filter(Boolean);
    const practice=p.practice,changes=practice?.difference;
    const references=p.practice_references||[],referenceButtons=[];
    if(practice){
     const candidate=options[practice.index];
     const tip=node('div',null,'field-line');el.append(tip);
     tip.append(node('strong','練習で比べたい選出　'+line(candidate.order)));
     addLine(tip,'標準で基本選出から '+p.results[0].wins+'勝 → '+candidate.wins+'勝。相手先発ごとの10通りのうち最低勝数は '+practice.floor_before+'勝 → '+practice.floor_after+'勝。');
     addLine(tip,'同じ60通りで選んだ練習候補です。実戦での優位は未確認です。');
     const lost=[...changes.worse,...changes.draws_lost];
     if(lost.length){
      const risks=details(tip,'逆に悪化する相手 '+lost.length+'件を確認');
      for(const k of lost)addLine(risks,line(m.panel[k])+'　'+(changes.worse.includes(k)?'勝ちを喪失':'引分から負け'));
     }
    }
    if(references.length){
     const box=details(el,'参考（相手が標準戦術の場合）');
     addLine(box,'総勝数が増えた別選出です。相手の戦術は標準のみで、特定の相手先発への勝数が低下する場合があります。');
     for(const ref of references){
      const candidate=options[ref.index];
      const item=node('div',null,'field-line');box.append(item);
      item.append(node('strong',line(candidate.order)));
      addLine(item,'基本 '+p.results[0].wins+'勝 → '+candidate.wins+'勝');
      for(const drop of ref.lead_drops)addLine(item,'相手先発 '+show(drop.lead)+'　'+drop.before+'勝 → '+drop.after+'勝');
      if(ref.clocks.some(Boolean))addLine(item,'試合時計で未決着　基本 '+ref.clocks[0]+'件 ／ 参考 '+ref.clocks[1]+'件');
      const button=node('button','この参考選出で試す');button.type='button';
      referenceButtons.push({button,ref,item});
     }
    }
    const alternatives=Object.entries(p.structures).filter(([k])=>['ABX','XAB','ABB'].includes(k));
    if(alternatives.length){
     const box=details(el,'ほかの選出仮説（対戦は上に表示された案のみ）');
     for(const [name,teams] of alternatives)for(const t of teams)addLine(box,name+'　'+line(t));
    }
    const causes=Object.entries(cause).filter(([k,v])=>v&&p.remedies.includes(k)).map(([k,v])=>v+' '+p.remedies.filter(t=>t===k).length+'件');
    if(causes.length)addLine(el,causes.join(' ／ '));
    if(selectionPracticeTarget()){
     const comparisons=[changes,...references.map(ref=>ref.difference)].filter(Boolean);
     const trouble=m.panel.map((order,k)=>({order,k,remaining:p.remedies[k]==='remaining',
       draw:p.results[0].outcomes[k]==='D'&&comparisons.some(d=>d.improved.includes(k)),
       worse:comparisons.some(d=>d.worse.includes(k)||d.draws_lost.includes(k))}))
      .filter(x=>p.results[0].outcomes[x.k]==='L'||x.worse||x.draw).sort((a,b)=>Number(b.remaining)-Number(a.remaining));
     if(trouble.length){
      const training=details(el,'苦手な相手の3体を指定して練習');
      addLine(training,'先発と後続、技・個体値を指定して最初から練習します。試算での盾の使い方や結果は再現されません。'+(result.source||i?'仮の編成として渡します。パーティは保存されません。':'相手を伏せる練習は「この相手6体で選出練習」を使います。'));
      const pick=node('select'),foe=node('select');
      pick.setAttribute('aria-label','練習する自分の選出');foe.setAttribute('aria-label','練習する相手の選出');
      for(const [n,r] of options.entries())pick.append(new Option((practice?.index===n?'練習候補・':references.some(ref=>ref.index===n)?'参考・':'')+(role[r.role]||'別の先発')+'　'+line(r.order),n));
      for(const t of trouble)foe.append(new Option((t.worse?'別選出で悪化':t.draw?'基本で引分':t.remaining?'5条件で負け':'基本で負け')+'　'+line(t.order),t.k));
      const ownLabel=node('label','自分の3体'),foeLabel=node('label','相手の3体');
      ownLabel.append(pick);foeLabel.append(foe);training.append(ownLabel,foeLabel);
      const advice=node('p');training.append(advice);
      const refreshAdvice=()=>{
       const k=Number(foe.value),n=Number(pick.value),r=options[n];
       const label={W:'勝ち',D:'引分',L:'負け',T:'時計終了','?':'未計算'};
       const shield=n<2?' ／ 盾温存で'+label[p.results[n+2].outcomes[k]]:'';
       const diff=practice?.index===n?changes:references.find(ref=>ref.index===n)?.difference;
       advice.textContent='この選出は標準で'+label[r.outcomes[k]]+shield+'。'+
        (diff?.worse.includes(k)||diff?.draws_lost.includes(k)?'この選出だと悪化する相手です。基本選出と比べましょう。':
         p.results[0].outcomes[k]==='D'?'基本選出では引分です。':
         p.remedies[k]==='remaining'?'5条件で負けています。編成の入れ替えも比較してください。':
         '基本選出からの改善方法　'+(cause[p.remedies[k]]||'未判定'));
      };
      pick.onchange=foe.onchange=refreshAdvice;refreshAdvice();
      const launch=selectionPracticeLaunchPayload(training,'この組み合わせで対戦を練習',
       {detached:!!result.source||i!==0||!!context?.stock,inputsStillMatch:()=>!activeJob&&!startPending&&still()},()=>{
        const cards=order=>continuityCards(order.map(k=>qualityCard(result.labels[k])));
        const own=cards(options[pick.value].order),other=cards(m.panel[foe.value]);
        if(!own||!other){status('技の条件が練習に対応していません。');return null}
        return {quick_three:true,own_members:own,opponent_members:other};
       });
      if(launch)training.append(launch);
      if(launch)for(const {button,ref,item} of referenceButtons){
       button.onclick=()=>{
        pick.value=String(ref.index);
        const opponent=referenceOpponent(ref,m.panel);
        if(opponent!==undefined)foe.value=String(opponent);
        refreshAdvice();training.open=true;pick.focus();
       };
       item.append(button);
      }
     }
    }
    const log=details(el,'相手の全選出と個別の悪化を確認');
    addLine(log,'基本・別選出・盾温存・両方・別の先発の順。時計は時間切れ、？は未計算。相手の型は仮説です。');
    m.panel.forEach((order,k)=>{
     const outcomes=p.results.concat(p.extra||[]).map(r=>({W:'勝',L:'負',D:'分',T:'時計','?':'？'})[r.outcomes[k]]).join(' / ');
     const lost=i&&p.difference.some(d=>d.worse.includes(k)||d.draws_lost.includes(k));
     const fixedLoss=p.fixed&&(p.fixed.difference.worse.includes(k)||p.fixed.difference.draws_lost.includes(k));
     addLine(log,(fixedLoss?'選出維持で悪化　':'')+(lost?'悪化あり　':'')+p.tags[k].map(t=>role[t]).join('・')+'　'+line(order)+'　'+outcomes+'　'+cause[p.remedies[k]]);
    });
   }
  }
 });
 pane.scrollIntoView({block:'start'});
}
function renderFieldInventory(root,e){
 if(e.eligible_shadows!=null)addLine(root,'重複を除いたシャドウの候補 '+e.eligible_shadows+'件のうち '+e.compared_shadows+'件を比較しました。');
 if(e.skipped?.moves_unconfirmed)addLine(root,'技が未確認のため除外 '+e.skipped.moves_unconfirmed+'件。');
 if(e.skipped?.level_or_cp_conflict)addLine(root,'レベルとCPの不一致 '+e.skipped.level_or_cp_conflict+'件。');
 addLine(root,'手持ち台帳から '+e.observed_records+'件を確認、条件適合 '+e.eligible_records+'件。'+(e.has_more||e.compared_subset?'上限により未比較の個体があります。':''));
}
function refreshFieldInputs(){
 const note=$('fieldSourceNote');
 if(!note)return;
 const filled=[...$('members').querySelectorAll('[data-field=species]')].filter(x=>x.dataset.species).length;
 note.textContent=filled===6?'入力済みの6体で選出を比較します。':'空き '+(6-filled)+'枠 ／ '+($('partyBuildSource').value==='theory'?'理想の候補（未所持を含む）':'確認済みの手持ちから補完');
 let enemy=[];
 try{enemy=partyRosterRows('enemy')}catch(_){}
 for(const field of $('fieldWatch').querySelectorAll('input')){
  const i=Number(field.value),id=enemy[i]?.species||'';
  if(field.dataset.target!==id||enemy.length!==6)field.checked=false;
  field.dataset.target=id;field.disabled=enemy.length!==6;
  field.nextSibling.textContent=(i+1)+'　'+(id?partyDisplay(id):'未入力');
 }
}
function bindField(){
 for(let i=0;i<6;i++){
  const label=node('label'),field=node('input');field.type='checkbox';field.value=String(i);
  label.append(field,document.createTextNode((i+1)+'枠目'));$('fieldWatch').append(label);
 }
 $('fieldJump').onclick=()=>{refreshFieldInputs();$('fieldSection').focus();$('fieldSection').scrollIntoView({block:'start'})};
 $('fieldSettings').onclick=()=>{$('partyBuildSource').focus();$('partyBuildSource').scrollIntoView({block:'center'})};
 $('fieldEnemy').onclick=()=>{tab('selection');$('enemy').closest('section').scrollIntoView({block:'start'})};
 $('fieldWatchBox').addEventListener('toggle',refreshFieldInputs);
 $('partyBuildSource').addEventListener('change',refreshFieldInputs);
 for(const event of ['change','click','input'])$('members').addEventListener(event,refreshFieldInputs);
 $('partyScenarios').addEventListener('party-scenarios-change',()=>{
  if($('partyFieldResult').dataset.future==='true')$('partyFieldResult').replaceChildren();
 });
 $('partyRuleset').addEventListener('change',()=>{for(const card of $('members').children)card.refreshTraining?.()});
 $('fieldRun').onclick=()=>wrap('field');
 $('futureRun').onclick=()=>wrap('future');
 $('fieldRemember').onclick=()=>{
  if(activeJob||startPending)return;
  try{
   if(fieldComparison){fieldComparison=null;}else{const rows=getMon();validatePartyAnalysisMembers(rows);fieldComparison=rows}
   $('fieldRemember').textContent=fieldComparison?'控えた6体を解除':'比較用に現在の6体を控える';
   $('fieldRememberNote').textContent=fieldComparison?'比較先　'+fieldComparison.map(p=>partyDisplay(p.species)).join('・')+'。この画面内のみ保持。':'';
   $('partyFieldResult').replaceChildren();
  }catch(e){status(e.message)}
 };
}


// Exploratory only. Ranges include all unresolved primary battles and never
// affect the stored importance, ranking or the per-match regression guard.
function fieldRisk(bounds,weights,penalty){
 if(bounds.length!==3||weights.length!==3||weights.some(w=>!Number.isFinite(w)||w<0)||
    !Number.isFinite(penalty)||penalty<0||penalty>1)return null;
 const total=weights.reduce((a,b)=>a+b,0);
 if(!total||!Number.isFinite(total)||bounds.some(x=>!Number.isFinite(x.low)||!Number.isFinite(x.high)||
   x.low<0||x.high>1||x.low>x.high))return null;
 return ['low','high'].map(key=>{
  const values=bounds.map(x=>x[key]);
  const average=values.reduce((s,v,i)=>s+v*(weights[i]/total),0);
  const worst=Math.max(...values);
  return {average,worst,risk:average*(1-penalty)+penalty*worst};
 });
}
function fieldSensitivity(parent,result){
 const panel=node('details');panel.id='fieldSensitivity';parent.append(panel);
 panel.append(node('summary','3環境の重みを変えて確かめる（試算）'));
 addLine(panel,'基本選出で相手の全選出を同じ回数試したときの敗北割合を比較します。重み付き平均に、最も厳しい環境の割合を指定した比率で混ぜます。重みが0の環境も最悪値の対象です。');
 addLine(panel,'未決着・未計算があれば、全件負けを免れた場合から全件負けた場合までの幅で表示します。初期値は試算例で、推薦には使いません。');
 const inputs=['現行の重み','第1段階の重み','第2段階の重み','最悪環境を混ぜる割合（%）'].map((s,i)=>{
  const label=node('label',s),e=node('input');e.type='number';e.step='any';e.min='0';e.value=i===3?'50':'1';if(i===3)e.max='100';
  label.append(e);panel.append(label);return e;
 });
 const out=node('div');out.setAttribute('aria-live','polite');panel.append(out);
 const trials=result.teams.map((_,i)=>result.fields.map(f=>{
  const rows=f.matches.map(m=>m.plans[i].results[0]);
  const sum=k=>rows.reduce((s,r)=>s+r[k],0),n=sum('requested');
  return {low:sum('losses')/n,high:(sum('losses')+sum('uncomputed'))/n};
 }));
 function display(){
  out.replaceChildren();
  for(const [i,bounds] of trials.entries()){
   const x=fieldRisk(bounds,inputs.slice(0,3).map(e=>e.valueAsNumber),inputs[3].valueAsNumber/100);
   if(!x){addLine(out,'重みは0以上で少なくとも1つを正の数に、割合は0〜100で入力してください。');return}
   const range=k=>[...new Set(x.map(v=>(100*v[k]).toFixed(1)+'%'))].join('〜');
   addLine(out,(i?'②':'①')+' 加重平均 '+range('average')+' ／ 最悪環境 '+range('worst')+' ／ 補正後 '+range('risk'));
  }
 }
 panel.addEventListener('input',display);display();
}
