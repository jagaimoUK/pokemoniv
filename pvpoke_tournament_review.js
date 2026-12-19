// Original, local creature pictograms. The full species/form name is authoritative.
function tournamentPortrait(id){
 const badge=node('span',null,'tr-mon');
 if(!id){badge.textContent='?';badge.setAttribute('aria-label','未記録');return badge;}
 badge.title=partyDisplay(id);
 badge.setAttribute('role','img');badge.setAttribute('aria-label',badge.title);
 const shapes=[
  'M19 34Q15 22 26 4L42 23Q51 20 58 23L78 5L81 37Q97 55 73 67L83 87L61 82L50 96L38 81L17 88L28 66Q6 56 19 34Z',
  'M34 47Q17 40 3 12Q2 54 20 61L9 64Q18 77 34 73L29 92L52 83L71 93L65 72Q86 72 92 57L80 58Q99 42 96 13L67 44Q62 20 48 15L53 26Q36 22 34 47Z',
  'M22 44Q-2 16 32 23Q43 -9 57 20Q94 5 76 35Q104 61 74 60Q72 77 54 70L57 83Q67 71 89 76Q68 96 49 94Q27 95 12 77Q34 72 45 84L44 71Q21 78 22 62Q-5 62 22 44Z',
  'M14 50Q11 18 44 17Q81 14 75 59Q86 61 94 37Q104 84 65 85L60 94L44 87L22 93L25 77Q7 70 4 54L20 60Z',
  'M10 51Q10 15 46 13L57 3L58 14Q92 20 89 56Q88 86 51 90Q9 89 10 51Z',
  'M16 50Q3 23 16 5L37 26Q46 20 62 26L83 5Q92 26 81 46Q96 62 78 78L85 90L59 83L44 94L24 83L9 86L19 71Q5 65 16 50Z',
  'M29 36Q10 26 23 5Q40 4 40 28Q49 24 60 28Q58 3 76 5Q88 25 70 37Q92 64 74 77L84 89L54 85L42 93L19 88L27 76Q8 57 29 36Z',
  'M20 52L4 24L29 31L43 7L55 24L80 9L77 35L96 38L80 58Q88 74 72 75L59 94L51 79L35 94L30 76L8 70Z'
 ];
 const family={sableye:0,skarmory:1,fearow:1,florges:2,cradily:2,quagsire:3,clodsire:3,dewgong:3,electrode:4,malamar:7,azumarill:6,wigglytuff:5};
 const hues={sableye:264,skarmory:209,fearow:30,florges:343,cradily:98,quagsire:192,clodsire:25,dewgong:203,electrode:14,malamar:238,azumarill:202,wigglytuff:330};
 const base=id.split('_')[0],hash=Array.from(id).reduce((x,s)=>(x*31+s.charCodeAt(0))>>>0,0);
 const shape=Object.hasOwn(family,base)?family[base]:hash%shapes.length;
 badge.style.setProperty('--tone',String(Object.hasOwn(hues,base)?hues[base]:hash%360));
 const svg=(tag,attrs)=>{
  const el=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
  return el;
 };
 const art=svg('svg',{viewBox:'0 0 100 100','aria-hidden':'true'});
 art.append(svg('path',{d:shapes[shape],fill:'currentColor'}),
  svg('path',{d:'M24 49Q46 76 74 47Q66 79 48 78Q31 77 24 49',fill:'white',opacity:'.42'}));
 for(const x of [35,62]){
  art.append(svg('path',{d:'M0 -10L10 -2L6 9L-6 9L-10 -2Z',transform:'translate('+x+' 47)',fill:'#f1ffff'}),
   svg('ellipse',{cx:x,cy:48,rx:4,ry:6,fill:'#172244'}),
   svg('circle',{cx:x-1,cy:45,r:2,fill:'white'}));
 }
 badge.append(art);
 if(id.split('_').includes('shadow'))badge.append(node('i','影'));
 return badge;
}

function mountTournamentReview({group,series,timeline,own,start,remember,onSave,onPractice,onCalculate,onVertex,onParty,calculation}){
 const dialog=node('dialog');dialog.id='tourReview';dialog.setAttribute('aria-label','大会の振り返り');
 document.body.append(dialog);
 const div=(cls,...children)=>{const el=node('div',null,cls);el.append(...children);return el;};
 const button=(text,action,cls='tr-link')=>{
  const el=node('button',text,cls);el.type='button';el.onclick=action;return el;
 };
 const leave=action=>()=>{dialog.close();action();};
 const status=node('div',null,'tr-status');status.setAttribute('role','status');
 const label=m=>m.game?m.game+'戦目':'セット未確定';
 const outcome=m=>node('span',({win:'勝ち',loss:'負け',draw:'引分'})[m.outcome]||'未記録','tr-result '+(m.outcome||''));
 const names=ids=>ids.map(id=>partyDisplay(id)).join('・');
 const team=ids=>div('tr-six',...Array.from({length:6},(_,i)=>tournamentPortrait(ids[i])));
 const unknownOrder=m=>!m.lead&&m.selected.length===3;
 const trio=m=>unknownOrder(m)?m.selected:[m.lead,...m.bench];
 const trioCells=(m,head=false)=>trio(m).map((id,i)=>div('tr-cell',
  ...(head?[node('small',unknownOrder(m)?'順序不明':i?'控え':'相手の先発')]:[]),
  tournamentPortrait(id),node('span',id?partyDisplay(id):'未記録')));
 const enemy=group.slots.map(slot=>slot.species);
 let current=start,busy=false;
 const meta=()=>timeline.get(current.id);
 const title=()=>[group.id,meta().round_label||'',meta().set_number?'セット '+meta().set_number:''].filter(Boolean).join('  ');
 const ownText=()=>meta().own_picks?.length?names(meta().own_picks):'未記録';
 const calculationText=()=>calculation(current);
 const back=(text,action)=>{const b=button('‹',action,'tr-back');b.setAttribute('aria-label',text);return b;};
 const heading=(text,action)=>div('tr-heading',back('戻る',action),node('h2',text));
 const show=(hero,content,foot)=>{
  status.textContent='';delete status.dataset.saved;
  const scroll=div('tr-scroll',hero,content,status);
  dialog.replaceChildren(scroll,...(foot?[div('tr-foot',foot)]:[]));
  if(!dialog.open)dialog.showModal();
  scroll.scrollTop=0;
  hero.querySelector('button')?.focus({preventScroll:true});
 };
 function details(ai=false){
  const data=div('tr-data',button('',()=>edit(),'tr-line'),button('',leave(()=>onCalculate(current)),'tr-line'));
  data.children[0].append(node('b','自分の選出'),node('span',ownText()),node('strong',ai?'対戦記録  ›':'›'));
  data.children[1].append(node('b','静的・動的計算'),node('span',calculationText()),node('strong',ai?'計算の根拠  ›':'›'));
  return data;
 }
 function review(){
  const wins=series.filter(m=>m.outcome==='win').length,losses=series.filter(m=>m.outcome==='loss').length;
  const decided=wins>=2||losses>=2;
  const score=div('tr-score',node('strong',wins+losses? wins+' – '+losses:'—'),node('b',decided?(wins>losses?'WIN':'LOSE'):series.every(m=>m.outcome==='draw')?'引分':'未確定'));
  const hero=div('tr-hero tr-main',heading('大会の振り返り',()=>dialog.close()),
   div('tr-title',node('b',title()+(current.series?'  ｜ BO3':''))),score,tournamentPortrait(own[0]));
  const party=button('',leave(onParty),'tr-card tr-team');
  party.append(div('tr-flex',node('b','自分のパーティ'),node('small',own.filter(Boolean).length===6?'✓ 適用中':'構築で設定'),node('strong','›')),team(own));
  const roster=node('details',null,'tr-roster');
  roster.append(node('summary','登録6体を見る  ›'),team(enemy),node('p',names(enemy)));
  const header=div('tr-flex tr-caption',node('h3','相手の選出'),roster);
  const orderMissing=series.some(unknownOrder);
  const grid=div('tr-card tr-table',div('tr-grid tr-head',node('span','自分の結果'),
   ...(orderMissing?[node('span','相手の選出','tr-unordered')]:[node('span','⚑ 先発'),node('span','控え')])));
  const focus=div('tr-current'),cta=button('',consult,'tr-primary');
  function select(m){
   current=m;remember(m);
   for(const row of grid.querySelectorAll('button'))row.setAttribute('aria-pressed',String(row.dataset.match===m.id));
   focus.replaceChildren(div('tr-flex tr-caption',node('h3',label(m)+'の振り返り'),button('✎  試合を編集',()=>edit())),
    div('tr-card',details(),...(meta().note?[node('p',meta().note,'tr-saved')]:[])));
   cta.textContent='✦  '+label(m)+'を詳しくAI相談   →';
  }
  for(const m of series){
   const row=button('',()=>select(m),'tr-grid tr-game');row.dataset.match=m.id;
   row.append(div('tr-cell',node('b',label(m)),outcome(m)));
   if(unknownOrder(m))row.append(div('tr-unordered',node('small','先発・控えの順序不明'),div('tr-three',...trioCells(m))));
   else row.append(...trioCells(m,orderMissing));
   grid.append(row);
  }
  select(current);
  const repeats=series.filter(m=>m.lead&&m.bench.every(Boolean)&&m.lead===series[0].lead&&m.bench.join()===series[0].bench.join());
  const body=div('tr-body',party,header,grid);
  if(series.length<3&&!decided)body.append(node('small','表示中の'+series.length+'試合のみ。セット結果は未確定です。','tr-note'));
  if(repeats.length>1)body.append(node('small',repeats.map(m=>m.game).join('・')+'戦目は同じ先発・控え','tr-note'));
  body.append(focus);
  show(hero,body,cta);
 }
 function observation(){
  const previous=series.find(m=>m.game===current.game-1);
  if(unknownOrder(current))return '相手の選出は'+names(current.selected)+'。先発と控えの順序は未記録です。';
  if(!current.lead)return '先発は未記録です。確認できた選出は'+(names(current.selected)||'ありません')+'。';
  const lead=partyDisplay(current.lead);
  if(previous?.bench.includes(current.lead))return '前の試合で控えだった'+lead+'が先発です。';
  if(previous?.lead)return previous.lead===current.lead?'前の試合と同じ先発です。':'前の試合の先発は'+partyDisplay(previous.lead)+'、今回は'+lead+'です。';
  return 'この試合で記録された相手の先発は'+lead+'です。';
 }
 function consult(){
  const hero=div('tr-hero',heading('詳しいAI相談',review));
  const summary=div('tr-card tr-brief',div('tr-flex',node('small',title()),node('b',label(current)),outcome(current)),
   div('tr-three',...trioCells(current,true)),details(true));
  const hypothesis=current.lead?'先発の変更で初手の相性が改善するかもしれません。相手の選出を固定して比較できます。':'先発が未記録のため、初手の意図は判断できません。';
  const body=div('tr-body',summary,div('tr-flex tr-caption',node('h3','✦  相談の下書き'),node('small','外部送信なし')));
  const note=node('textarea');note.maxLength=2000;note.rows=3;note.value=meta().note||'';
  note.setAttribute('aria-label','振り返りメモ');note.placeholder='次に試すことをメモ';
  const save=button('振り返りに残す',()=>persist({note:note.value},save),'tr-soft');
  save.disabled=note.value===(meta().note||'');
  note.oninput=()=>{save.disabled=note.value===(meta().note||'');};
  const findings=div('tr-card tr-findings',node('small','対戦記録から'),
   node('h3',current.lead?partyDisplay(current.lead)+'を先発に':'先発は未記録'),node('p',observation()),
   div('tr-hypothesis',node('b','♧  未検証の仮説'),node('p',hypothesis)),note,save);
  const question=node('input');question.placeholder='この試合について質問を作成';question.maxLength=500;
  question.setAttribute('aria-label','この試合について質問を作成');
  const draft=node('textarea');draft.readOnly=true;draft.rows=5;draft.hidden=true;draft.setAttribute('aria-label','APIなしの相談文');
  const compose=()=>{
   // Only normalized game facts. Private notes, names, identifiers and IVs stay out.
   draft.value=[group.id+' '+label(current)+' '+outcome(current).textContent,observation(),
    '相手の選出：'+(names(current.selected)||'未記録'),question.value.trim()||'次の試合では何を確認すべきですか？'].join('\n');
   draft.hidden=false;draft.focus();draft.select();draft.scrollIntoView({block:'nearest'});
  };
  const chips=div('tr-chips',...['選出の共通点は？','仮説を確かめるには？'].map(q=>button(q,()=>{question.value=q;compose();})));
  body.append(findings,chips,node('small','質問はAPIなしの相談文に入ります。コピー前に個人情報を確認してください。','tr-note'),draft,
   button('この試合から6→3の選出練習へ',leave(()=>onPractice(current)),'tr-soft'),
   button('この試合のVertex送信設定へ',leave(()=>onVertex(current)),'tr-link'));
  const build=button('↑',compose,'tr-send');build.setAttribute('aria-label','相談文を作る');
  question.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)compose();};
  show(hero,body,div('tr-question',question,build));
 }
 async function persist(changes,save){
  if(busy)return;
  busy=true;save.disabled=true;dialog.inert=true;status.textContent='保存中…';
  const slot=id=>id?enemy.indexOf(id):null;
  try{
   await onSave(current,{ref:meta().ref,lead:slot(current.lead),bench:current.bench.map(slot),outcome:current.outcome,...changes});
  }catch(e){
   delete status.dataset.saved;
   status.textContent=e.status===409||e.status===404?'試合が更新されています。一覧を再読込して確認してください。':
    e.status===429?'操作が集中しています。しばらく待ってください。':
    e.status===422||e.status===400?'入力を確認してください。':'保存結果は未確認です。入力を残しました。再読込で確認してください。自動再送はしません。';
   status.scrollIntoView({block:'nearest'});
  }finally{busy=false;dialog.inert=false;save.disabled=false;}
 }
 function edit(){
  const body=div('tr-body'),form=div('tr-card tr-edit',node('h3',label(current)+'の対戦記録'));
  function field(text,options,value){
   const el=node('select');el.append(new Option('未記録',''));
   for(const [id,name] of options)el.append(new Option(name,id));
   el.value=value??'';
   const label=node('label',text);label.append(el);form.append(label);return el;
  }
  const result=field('自分の結果',[['win','勝ち'],['loss','負け'],['draw','引分']],current.outcome);
  const roles=['先発','控え1','控え2'];
  if(unknownOrder(current))form.append(node('p','順序不明の3体は全欄空白で保持します。'));
  const foes=[current.lead,...current.bench].map((id,i)=>field('相手の'+roles[i],enemy.map((s,n)=>[n,partyDisplay(s)]),id?enemy.indexOf(id):''));
  const pool=[...new Set([...own,...meta().own_picks].filter(Boolean))].map(id=>[id,partyDisplay(id)]);
  const picked=roles.map((role,i)=>field('自分の'+role,pool,meta().own_picks[i]));
  const save=button('この試合を保存',()=>{
   const ids=picked.map(el=>el.value).filter(Boolean),slots=foes.map(el=>el.value===''?null:Number(el.value));
   if((ids.length&&new Set(ids).size!==3)||new Set(slots.filter(v=>v!=null)).size!==slots.filter(v=>v!=null).length){
    status.textContent='自分の選出は異なる3体か未記録、相手は重複なしで指定してください。';status.scrollIntoView();return;
   }
   persist({lead:slots[0],bench:slots.slice(1),outcome:result.value||null,own_picks:ids},save);
  },'tr-primary');
  body.append(form);show(div('tr-hero',heading('試合を編集',review)),body,save);
 }
 dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
 dialog.onclose=()=>dialog.remove();
 review();
 return dialog;
}

// Revealed only after the user's own order is committed. Never infer an
// opponent build from its name, nor write hypothetical stats to the record.
function tournamentSwitchPractice(pane,source,handoff,result){
 const observed=source?.reviewMatch;
 if(!observed||!document.querySelector('nav a[data-b05-selection="1"]'))return;
 const box=node('details');box.id='tourSwitchAssumptions';
 box.append(node('summary',source.reviewLabel+' ｜ 記録した相手の交代直後を練習'));
 pane.append(box);
 const {lead,bench}=observed;
 if(!lead||!bench.every(Boolean)){
  box.append(node('p','相手の先発と控え2体が未確認です。試合を編集し、確認できた選出だけを記録してください。'));return;
 }
 const order=[lead,...bench],key=order.slice().sort().join(',');
 const pattern=result.review.opponent_patterns.find(p=>result.labels[p.selection[0]]===lead&&
  p.selection.map(id=>result.labels[id]).sort().join(',')===key&&Number.isFinite(p.own_relative_floor));
 const selected=pattern&&selectionPracticeQuickRequest(handoff.request,result,result.review.selected.selection,pattern.selection);
 if(!selected||!selectionPracticeHasExactStats({...selected,opponent_members:[]})){
  box.append(node('p','通常GL・自分の3体の個体値とPL・両者の技2つが必要です。構築と試合記録を確認してください。'));return;
 }
 box.append(node('p','仮想局面です。相手の先発から指定の控えへ交代した直後を練習します。相手のIV・PLと交代先は仮定で、試合記録には保存しません。'));
 const target=node('select'),label=node('label','仮定する交代先');
 for(const id of bench)target.append(new Option(partyDisplay(id),id));
 label.append(target);box.append(label);
 const fields=new Map();
 for(const id of order){
  const card=node('fieldset');card.style.minWidth='0';card.dataset.species=id;
  card.append(node('legend',(id===lead?'先発 ':'控え ')+partyDisplay(id)));
  const controls={};
  for(const [k,text] of [['atk','攻撃IV'],['def','防御IV'],['hp','HP IV'],['level_override','PL']]){
   const field=node('label',text),input=node('input'),level=k==='level_override';
   input.type='number';input.min=level?1:0;input.max=level?50:15;input.step=level ? 0.5 : 1;input.required=true;
   input.inputMode=level?'decimal':'numeric';input.dataset.stat=k;
   field.append(input);card.append(field);controls[k]=input;
  }
  fields.set(id,controls);box.append(card);
 }
 const launch=node('div');box.append(launch);
 const refresh=()=>{
  launch.replaceChildren();
  const ids=[lead,target.value,bench.find(id=>id!==target.value)];
  const rows=ids.map(id=>{
   const row={...selected.opponent_members.find(r=>r.species===id)};
   for(const [k,field] of Object.entries(fields.get(id)))row[k]=field.valueAsNumber;
   return row;
  });
  const payload={...selected,opponent_members:rows};
  if(!selectionPracticeHasExactStats(payload)){launch.append(node('p','各IVは0〜15、PLは1〜50の0.5刻みで指定してください。'));return;}
  const enter=selectionPracticeLaunchPayload(pane,'仮定を確認して交代練習へ',handoff,payload,()=>launch.contains(enter),null,'switch-opening');
  if(enter)launch.append(node('p',ids.map(id=>partyDisplay(id)).join(' → ')+' ｜ 通常GL・開始は次の画面です。'),enter);
 };
 // These assumptions change only the next launch, never the submitted six.
 box.oninput=e=>{e.stopPropagation();refresh();};refresh();
}
