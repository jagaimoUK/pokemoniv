// Static hypotheses over the submitted public six. Never use hidden battle
// choices, match history, or dynamic KO outcomes to rank human selections.
function opponentPatternList(review,{sort='score',lead='',include='',exclude='',ordered=false}={}){
 const key=([a,b,c])=>JSON.stringify([a,...[b,c].sort()]);
 const estimates=new Map((review.opponent_estimates??[]).map(r=>[key(r.selection),r]));
 const rows=review.opponent_patterns.map(row=>({...row,estimate:estimates.get(key(row.selection)),
  trio:JSON.stringify(row.selection.slice().sort())}));
 const finite=Number.isFinite;
 function value(r){return sort==='danger'?(finite(r.own_relative_floor)?-r.own_relative_floor:null):r.estimate?.score;}
 const compare=(a,b)=>Number(finite(value(b)))-Number(finite(value(a)))||
  (value(b)??0)-(value(a)??0)||JSON.stringify(a.selection).localeCompare(JSON.stringify(b.selection));
 const pool=rows.filter(r=>(!lead||lead===r.selection[0])&&(!include||r.selection.includes(include))&&
  (!exclude||!r.selection.includes(exclude))).sort(compare);
 const groups=new Map();
 for(const row of pool){
  if(!groups.has(row.trio))groups.set(row.trio,[]);
  groups.get(row.trio).push(row);
 }
 const candidates=ordered?pool:Array.from(groups.values(),same=>{
  const best={...same[0]};
  if(!same.every(x=>finite(value(x))))best.incomplete=true;
  return best;
 }).sort(compare); // The best known lead remains evidence, even if another lead is missing.
 if(sort!=='spread')return candidates;
 // Keep the first rank, then prefer new members, leads and trios in that order.
 const used=new Set(),starts=new Set(),sets=new Set(),ranked=[];
 function gain(row){
  if(row.incomplete||!finite(value(row)))return -1;
  return 4*row.selection.filter(x=>!used.has(x)).length+2*!starts.has(row.selection[0])+!sets.has(row.trio);
 }
 while(candidates.length){
  let index=0;
  for(let i=1;i<candidates.length;i++)if(gain(candidates[i])>gain(candidates[index]))index=i;
  const [next]=candidates.splice(index,1);ranked.push(next);
  next.selection.forEach(x=>used.add(x));starts.add(next.selection[0]);sets.add(next.trio);
 }
 return ranked;
}

// Same canonical JSON as _canonical for these ASCII identifiers and numeric
// IVs / half levels. Never sort roster or move arrays.
async function opponentReplyMatches(build,send,reply){
 const hex=/^[a-f0-9]{64}$/;
 if(!hex.test(build)||!hex.test(reply?.condition_key)||!hex.test(reply.binding))return false;
 const body=JSON.stringify([build,reply.condition_key,send],(_,x)=>
  x&&typeof x==='object'&&!Array.isArray(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,x[k]])):x);
 const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(body));
 return Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('')===reply.binding;
}

function showOpponentPatterns(pane,result,handoff,caption){
 const {review,labels}=result;
 if(!review?.opponent_patterns?.length)return;
 const el=(tag,text,cls)=>node(tag,text,cls);
 const source=review.pattern_source,build=source?.tactics;
 const fingerprint=JSON.stringify([handoff?.request,source]);
 let expired=false;
 function expire(message){
  if(expired||!root.isConnected)return false;
  expired=true;
  root.replaceChildren(el('p',message));
  delete root.checkPatterns;
  if($('status').textContent.startsWith('計算完了'))status(message);
  return false;
 }
 function current(){
  if(!handoff)return true;
  if(expired||!root.isConnected)return false;
  if(source?.schema==='patterns-v2'&&handoff.inputsStillMatch()&&
     fingerprint===JSON.stringify([handoff.request,review.pattern_source]))return true;
  return expire('編成または計算版が変わりました。選出を比較し直してください。');
 }
 // Only the match verifier can retire the entire panel. A failed store
 // request (including a 409) says nothing about the match revision.
 if(handoff?.verifyReview){
  const verify=handoff.verifyReview;
  handoff={...handoff,verifyReview:async()=>{
   try{return await verify()}
   catch(error){
    if([404,409].includes(error.status)&&current()){
     expire('試合が更新されたか、見つかりません。大会の試合一覧から振り返りを開き直してください。');
     root.scrollIntoView({block:'center'});
    }
    throw error;
   }
  }};
 }
 const button=(text,act)=>winningButton(text,()=>{if(current())return act()});
 const root=el('div',null,'opp-plans');root.setAttribute('role','region');root.setAttribute('aria-label','相手の選出候補');
 root.onchange=root.oninput=e=>e.stopPropagation();
 const name=id=>lineName(labels[id]), names=ids=>ids.map(name).join('・');
 const score=x=>Number.isFinite(x)?(x>0?'+':'')+x.toFixed(1):'未計算';
 const floor=r=>Number.isFinite(r.own_relative_floor)?r.own_relative_floor.toFixed(3):'未計算';
 const ids=[...new Set(review.opponent_patterns.flatMap(r=>r.selection))];
 const rows=opponentPatternList(review), danger=opponentPatternList(review,{sort:'danger'});
 const missing=danger.filter(row=>row.incomplete).length;
 const estimatesMissing=rows.some(r=>r.incomplete);
 const worst=danger.find(r=>Number.isFinite(r.own_relative_floor)&&r.own_relative_floor<0);
 const top=el('div'),sortBar=el('div',null,'opp-sort'),detail=el('div'),pictures={},picked=new Map();
 let sort='score',busy=false,waiting=null;
 const headline=el('h3','相手の選出候補');
 const note=el('p','左端が先発。推定スコアは自分の6体への相性。実戦の選出率・勝率は不明です。');
 root.append(headline,note,sortBar,top);
 const warning=el('div',null,'opp-watch');
 if(missing){
  const byLead=new Map();
  for(const row of review.opponent_patterns){
   const [lead,...bench]=row.selection;
   byLead.set(JSON.stringify([lead,...bench.sort()]),row.own_relative_floor);
  }
  const known=[...byLead.values()].filter(Number.isFinite);
  warning.append(el('p',known.length?
   '控えの逆順をまとめた'+byLead.size+'通りのうち、不利を確認したのは'+known.filter(x=>x<0).length+'通り、未計算は'+
   (byLead.size-known.length)+'通り。'+missing+'組の最も不利な先発は未確定です。警戒順は計算済みの範囲です。':
   'すべての順で比較値が未計算です。危険度は判定できません。'));
 }
 if(estimatesMissing)warning.append(el('p','推定に未計算があるため、全体の推定順位は未確定です。'));
 if(worst){
  const index=rows.findIndex(x=>x.trio===worst.trio)+1;
  warning.append(el('strong','要警戒　'+caption+'に対して'),
   button(name(worst.selection[0])+'先発・'+names(worst.selection.slice(1))+'　›',()=>inspect(worst)),
   el('p',(estimatesMissing?'推定順位は未確定':'推定順 '+index+'位の組')+' ｜ 自分の比較値 '+floor(worst)+'（低いほど不利）'));
 }
 const outsider=!estimatesMissing&&danger.find(r=>Number.isFinite(r.own_relative_floor)&&r.own_relative_floor<0&&r.trio!==worst?.trio&&
  Number.isFinite(r.estimate?.score)&&!rows.slice(0,3).some(top=>top.trio===r.trio));
 if(outsider){
  const rank=rows.findIndex(r=>r.trio===outsider.trio)+1;
  warning.append(el('strong','推定上位3組の外にも注意'),
   button(name(outsider.selection[0])+'先発・'+names(outsider.selection.slice(1))+'　›',()=>inspect(outsider)),
   el('p','推定順 '+rank+'位の組 ｜ 自分の比較値 '+floor(outsider)));
 }
 if(warning.childNodes.length)root.append(warning);
 const list=el('details'),filters=el('div',null,'opp-fields'),entries=el('div'),count=el('p');
 list.append(el('summary','全候補から選ぶ　'+rows.length+'組・'+review.opponent_patterns.length+'順'),filters,count,entries);
 function choose(title,options){
  const field=el('label',title),sel=el('select');
  for(const [value,text] of options)sel.append(new Option(text,value));
  field.append(sel);filters.append(field);sel.onchange=drawList;return sel;
 }
 const choices=[['','指定なし'],...ids.map(id=>[id,name(id)])];
 const format=choose('表示',[['group','組み合わせ'],['order','選出順']]);
 const lead=choose('先発',choices),include=choose('含める',choices),exclude=choose('除く',choices);
 const compared=el('div',null,'opp-pins');
 const help=el('details');
 help.append(el('summary','推定と警戒の見方'),
  el('p','先発は左端。全6体との対面で、相手の先発の平均点と、相手3体で最も有利な対面を選べる場合の平均点を半分ずつ使います。各対面は同じ枚数の盾0・1・2で、自分のRatingを500から引いた平均です。'),
  el('p','組ごとに並べ替えの基準で最上位の先発を表示。控えの逆順は同点です。多様性順は新しい顔ぶれ、先発、組の順に優先します。警戒順は自分の選出に対する静的比較値の低い順です。'),
  el('p','根拠は今回の編成と対面計算のみ。大会の選出実績・過去の傾向・BO3補正は使っていません。実戦での的中精度は未検証です。'));
 if(source)help.append(el('p','対面データ ｜ PvPoke・'+(source.updated_at?'更新 '+source.updated_at.slice(0,10):'更新日不明')+
  ' ／ 計算版 '+source.calculation+' ／ 相性推定 v1'));
 const favorites=el('details',null,'opp-favorites'),saved=el('div'),notice=el('p');
 let storing=false;
 async function favorite(op,args={},origin=null){
  if(storing||!current()||(origin&&!origin.isConnected))return;
  const shown=detail.firstElementChild;
  storing=true;notice.textContent='確認しています…';
  try{
   if(handoff.verifyReview)await handoff.verifyReview();
   if(!current())return;
   if(origin&&!origin.isConnected){notice.textContent='';return}
   if(op==='apply'){
    notice.textContent='';
    if(favorites.open&&shown===detail.firstElementChild){favorites.open=false;inspect(args)}
    return;
   }
   const data=await api('party/pattern-favorites',{op,job_id:handoff.job,...args});
   if(!current())return;
   saved.replaceChildren();
   const all=opponentPatternList(review,{ordered:true});
   for(const [group,title] of [['current','今回の条件'],['stale','以前の条件・再適用不可']]){
    saved.append(el('h4',title+'　'+data[group].length+'件'));
    for(const item of data[group]){
     const row=group==='current'&&all.find(r=>JSON.stringify(r.selection)===JSON.stringify(item.order));
     const line=el('div');
     if(row){
      const apply=button(names(row.selection),()=>favorite('apply',row,apply));
      line.append(apply);
     }
     else line.append(el('span',(item.species?.map(lineName).join('・')||'旧形式')+'　'+item.changes.join('、')+'が異なります'));
     line.append(button('削除',()=>favorite('remove',{id:item.id})));
     saved.append(line);
    }
   }
   notice.textContent=op==='save'?names(args.order)+' の順を保存しました。':op==='remove'?'削除しました。':'';
  }catch(error){
   if(current())notice.textContent=op==='save'&&error.status===409
    ?'保存条件と件数を確認してください。お気に入りは64件までです。'
    :'確認できませんでした。通信状態を確認して、もう一度お試しください。';
  }
  finally{storing=false}
 }
 favorites.append(el('summary','選出のお気に入り'),button('再読込',()=>favorite('list')),notice,saved);
 favorites.ontoggle=()=>{if(favorites.open&&!saved.childNodes.length)favorite('list')};
 root.append(list,compared,detail);
 if(handoff?.job)root.append(favorites);
 root.append(help);pane.append(root);
 if(handoff){
  root.checkPatterns=current;
  if(!current())return;
 }
 function reading(row){
  const value=sort==='danger'?floor(row):score(row.estimate?.score);
  return row.incomplete&&value!=='未計算'?'一部 '+value:value;
 }
 function trio(card,selection){
  for(const id of selection){
   const box=el('span',null,'opp-mon'),img=el('img');
   img.alt='';img.width=46;img.height=46;img.dataset.art=lineArtId(labels[id]);
   img.hidden=!pictures[img.dataset.art];if(!img.hidden)img.src=pictures[img.dataset.art];
   box.append(img,el('span',name(id)));card.append(box);
  }
 }
 function drawList(){
  if(!current()||!list.open)return;
  const ordered=format.value==='order';
  const filtered=opponentPatternList(review,{sort,ordered,lead:lead.value,include:include.value,exclude:exclude.value});
  count.textContent='該当 '+filtered.length+(ordered?'順':'組')+' ｜ 先頭が先発。控え逆順は同点。';
  entries.replaceChildren();
  for(const row of filtered){
   const label=reading(row);
   entries.append(button(names(row.selection)+'　'+label,()=>inspect(row)));
  }
 }
 list.ontoggle=drawList;
 function draw(){
  top.replaceChildren();
  for(const b of sortBar.children)b.setAttribute('aria-pressed',String(b.value===sort));
  for(const [i,r] of opponentPatternList(review,{sort}).slice(0,3).entries()){
   const b=button('',()=>inspect(r));b.className='opp-rank';
   b.append(el('b',(sort==='danger'?missing:estimatesMissing)?'・':String(i+1)));trio(b,r.selection);
   const side=el('span',null,'opp-value');
   side.append(el('small',sort==='danger'?'自分':'推定'),el('b',reading(r)));
   b.append(side);top.append(b);
  }
  drawList();
 }
 for(const [id,title] of [['score','推定順'],['danger','警戒順'],['spread','多様性順']]){
  const b=button(title,()=>{sort=id;draw()});b.value=id;sortBar.append(b);
 }
 function drawPins(){
  compared.replaceChildren();
  if(!picked.size)return;
  compared.append(el('h4','比較中 ｜ 推定スコア ／ 自分の比較値'));
  for(const row of picked.values()){
   const b=button(names(row.selection)+'　'+score(row.estimate?.score)+' ／ '+floor(row),()=>inspect(row));
   compared.append(b);
  }
  compared.append(button('比較をクリア',()=>{picked.clear();drawPins();detail.replaceChildren()}));
 }
 function inspect(row){
  list.open=false;
  const e=row.estimate,key=JSON.stringify(row.selection),s=row.selection;
  const card=el('div',null,'opp-trio');trio(card,s);
  detail.replaceChildren(el('h4','先発 '+name(s[0])+' の場合'),card);
  if(Number.isFinite(e?.score)){
   detail.append(el('p','推定 '+score(e.score)+' ｜ 先発 '+score(e.lead)+'・3体の補完 '+score(e.coverage)),
    el('p','相手が有利な対面を作れるのは自分の6体中'+e.covered+'体。最も高いのは対'+name(e.strongest)+'（'+score(e.high)+'）、低いのは対'+name(e.weakest)+'（'+score(e.low)+'）。'));
  }else detail.append(el('p','対面が不足し、推定スコアは未計算です。'));
  detail.append(el('p',caption+'の比較値 '+floor(row)+' ｜ 先発 '+name(review.selected.selection[0])+'の盾2対2 Rating '+(row.own_lead_rating_2_2??'未計算')));
  const same=([a,b,c])=>a===s[0]&&s.includes(b)&&s.includes(c);
  for(const alt of review.comparison.slice(1)){
   const cell=alt.cells.find(c=>same(c.selection));
   if(cell)detail.append(el('p',names(alt.selection)+'　'+floor({own_relative_floor:cell.floor})));
  }
  const related=rows.filter(r=>r.trio!==row.trio&&r.selection.filter(id=>s.includes(id)).length===2);
  if(related.length){
   const similar=el('details');similar.append(el('summary','2体が共通する候補　'+related.length+'組'));
   for(const other of related)similar.append(button(names(other.selection)+'　'+score(other.estimate?.score),()=>inspect(other)));
   detail.append(similar);
  }
  const pin=button(picked.has(key)?'比較から外す':'比較に加える（最大3順）',()=>{
   if(picked.has(key))picked.delete(key);else if(picked.size<3)picked.set(key,row);
   drawPins();inspect(row);
  });
  pin.disabled=!picked.has(key)&&picked.size>=3;detail.append(pin);
  if(handoff?.job){
   const save=button('この順をお気に入りに保存',()=>{
    if(storing||!save.isConnected)return;
    favorites.open=true;favorite('save',{order:s},save);favorites.scrollIntoView({block:'center'});
   });
   detail.append(save);
  }
  const payload=handoff&&selectionPracticeQuickRequest(handoff.request,result,review.selected.selection,s);
  if(payload&&selectionPracticeTarget()){
   const output=el('div');output.setAttribute('role','status');
   const run=button('相手の戦術を4通り比べる',async()=>{
    if(busy){waiting=output;output.textContent='先に選んだ条件を計算中です。';return}
    busy=true;run.disabled=true;output.textContent='同じ条件で分岐を確認しています。';
    try{
     if(handoff.verifyReview)await handoff.verifyReview();
     if(!run.isConnected||!current())return;
     const send={...payload,contrast:'selected',ruleset_id:'cp1500-lv50-v1',mode:'opponent-tactics-once-v1'};
     const reply=await api('team-battle/party-continuity',send);
     if(!run.isConnected||!current())return;
     if(!await opponentReplyMatches(build,send,reply))throw Error();
     if(!run.isConnected||!current())return;
     renderOpponentTactics(output,reply,(label,turn,item)=>{
      const fixed=document.querySelector('nav a[data-b05-selection="1"]');
      const intent=fixed?{kind:item.kind,turn,decisions_before:item.decisions_before,
        condition_key:reply.condition_key,binding:reply.binding}:null;
      const launch=selectionPracticeLaunchPayload(detail,label+(fixed?'の直後から練習':'を想定して練習'),handoff,payload,current,null,intent);
      if(launch)launch.title=turn+'ターン目の例を'+(fixed?'再現し、その後を自分で操作します':'意識して、同じ3体で最初から練習します');
      return launch;
     });
    }catch{if(run.isConnected&&current())output.textContent='未計算。条件や接続を確認し、選出を比較し直してください。'}
    finally{
     busy=false;run.disabled=false;
     if(waiting?.isConnected&&current())waiting.textContent='';
     waiting=null;
    }
   });
   detail.append(run,output);
   const play=selectionPracticeLaunchPayload(detail,'この想定で3対3を練習',handoff,payload,current);
   if(play)detail.append(play,el('p','仮の3体で最初から練習します。途中の局面や相手の行動は固定しません。'));
  }else detail.append(el('p','通常GLで、3体の計算条件がそろうと戦術比較と練習を開けます。'));
  detail.scrollIntoView({block:'start'});
 }
 draw();
 const art=[...new Set(ids.map(id=>lineArtId(labels[id])).filter(Number.isInteger))];
 if(art.length)api('party/portraits',{ids:art}).then(data=>{
  if(!root.isConnected||!current())return;
  for(const id of art)if(data.pictures?.[id])pictures[id]=data.pictures[id];
  for(const img of root.querySelectorAll('img[data-art]')){
   const src=pictures[img.dataset.art];if(src){img.src=src;img.hidden=false}
  }
 }).catch(()=>{});
}

function renderOpponentTactics(out,r,practice){
 const kinds=['save_shield','charge','catch','farm'];
 if(r?.comparison!=='same_prefix_opponent_tactics'||r.mode!=='opponent-tactics-once-v1'||r.contrast!=='selected'||
    r.ruleset_id!=='cp1500-lv50-v1')throw Error();
 if(r.status==='uncomputed'){
  const reason=['decision_budget','time_budget'].includes(r.reason)?'標準の探索上限に達しました。':
    r.reason==='native_timeout'?'標準の対戦が時間切れです。':
    r.reason==='version_mismatch'?'計算データの版が一致しません。':'標準の対戦を確認できません。';
  out.textContent=reason+'4通りとも未計算です。勝敗には含めません。';return;
 }
 if(r.status!=='comparison_set'||r.rows?.length!==4||!/^[a-f0-9]{64}$/.test(r.condition_key))throw Error();
 const cards=[];
 for(const [i,x] of r.rows.entries()){
  if(x.kind!==kinds[i])throw Error();
  const label=['盾を温存','軽い技と重い技','交代','起点づくり'][i];
  const box=node('div',null,'opp-fork');box.append(node('strong',label));
  if(x.status==='uncomputed'){
   const why=['decision_budget','time_budget'].includes(x.reason)?'探索上限に達しました':
    x.reason==='no_legal_alternate'?'比較条件を満たす手なし':x.reason==='native_timeout'?'対戦時間切れ':'完走または分岐を確認できず';
   box.append(node('p','未計算 ｜ '+why));
  }else{
   if(x.status!=='verified_comparison'||!Object.hasOwn(PAIR_OUTCOMES,x.original)||
      !Object.hasOwn(PAIR_OUTCOMES,x.variant)||!Number.isInteger(x.turn))throw Error();
   const detail=i===0?'盾を使わず受ける':i===1?partyMoveLabel(x.normal_move)+' → '+partyMoveLabel(x.other_move)+(x.cheaper?'（軽い）':'（重い）'):
    i===2?partyDisplay(x.entry)+'へ交代':'ゲージ技の代わりに通常技を選ぶ';
   box.append(node('p',x.turn+'ターン目・'+partyDisplay(x.actor)+'が'+detail),
    node('b',PAIR_OUTCOMES[x.original]+' → '+PAIR_OUTCOMES[x.variant]));
   const launch=practice(['盾温存','技の変更','交代','起点づくり'][i],x.turn,x);
   if(launch)box.append(launch);
  }
  cards.push(box);
 }
 const note=document.querySelector('nav a[data-b05-selection="1"]')?
  '戦術練習はその一手まで自動再現。対戦が終了する場合は開始できません。':'練習は初手からで、相手の行動は固定しません。';
 out.replaceChildren(node('p','自分の結果 ｜ 標準 → 相手の一手だけ変更。編成と乱数は共通。'+note),...cards);
}
