// S01 and shared navigation. All editors and dialogs keep their original DOM
// nodes, including invalid drafts and unsaved manual IV rows.
const partyViews={stack:[],report:null,change:null,saved:null,cycle:null,seen:new Set()};
const partyTitles={compose:'パーティ構築',weakness:'パーティ分析',selection:'相手・選出',settings:'共通設定',strategy:'詳細戦略'};
const partyHeading=document.querySelector('.party-page-heading h1');
const partyTabs=document.querySelector('#workspace>.tabs');
const partyTools=document.querySelector('footer .tools');
function partyButton(label,action,cls='party-work-entry'){
 const b=node('button',label,cls);b.type='button';b.onclick=action;return b;
}
function partyPanel(root,title){
 const el=node('section',null,'party-work-panel'),heading=node('h3',title);
 const refs={'評価の概要':9,'単体・組み合わせの危険':12,'苦手な相手6体':17,'選出・対戦比較':18,
  '立ち回りの改善':20,'対策しきれない弱点（5条件で敗北）':21,'環境別の結果':22,'構築の改善候補':24,
  '交代・HP・ゲージ・盾の推移':'20b','改善候補':9,'変更前と変更後':10,'入れ替えだけの効果':12,
  '3環境で比較':17,'保存前の変更':19,'今持っているポケモンで組む':9,'理想の構築と比較':10,
  '比較で見つかったポケモン':11,'手持ちの確認':16,'自分の6体':9,'相手の6体':10,
  'こちらの選出':11,'相手の想定選出と対戦結果':12,'練習':15};
 if(Object.hasOwn(refs,title))partyReference(heading,refs[title]);
 el.append(heading);root.append(el);return el;
}
function partyCards(root,labels,marks=[]){
 const row=node('div',null,'party-work-cards');
 labels.forEach((label,i)=>{
  const cell=node('div',null,marks[i]);
  if(labels.length===3)cell.append(node('small',i?'控え'+i:'先発'));
  cell.append(document.createTextNode(label));row.append(cell);
 });
 root.append(row);return row;
}
function partyTable(root,head,rows){
 const table=node('table',null,'party-work-table');
 for(const [i,values] of [head,...rows].entries()){
  const tr=node('tr');for(const v of values)tr.append(node(i?'td':'th',v));table.append(tr);
 }
 root.append(table);return table;
}
function partyJump(target,id){
 tab(target);const el=$(id);if(el)el.scrollIntoView({block:'start'});
}
function partyShowTab(target){
 partyViews.completedTab=null;partyViews.stack.length=0;$('partyPages').replaceChildren();$('partyPages').hidden=true;
 partyTabs.hidden=false;partyHeading.textContent=partyTitles[target];
 if(target==='compose')$('primaryAnalyze').append($('analyze'));
 else partyTools.insertBefore($('analyze'),$('cancel'));
 partySyncBuilder();
 if(target==='selection'||target==='weakness')partyPaintReport();
}
function partyPage(title,build){
 const pages=$('partyPages'),previous=pages.lastElementChild,focus=document.activeElement;
 const record={y:window.scrollY,heading:partyHeading.textContent,focus};
 const root=node('div'),back=partyButton('‹ 戻る',()=>{
  if(root!==pages.lastElementChild)return;
  root.remove();partyViews.stack.pop();partyHeading.textContent=record.heading;
  if(previous)previous.hidden=false;
  else{
   pages.hidden=true;partyTabs.hidden=false;$(currentTab).hidden=false;
   if(partyViews.completedTab){
    tab(partyViews.completedTab);
    window.scrollTo(0,0);return;
   }
  }
  record.focus?.focus({preventScroll:true});window.scrollTo(0,record.y);
 },'party-back');
 root.append(back);partyViews.stack.push(record);
 if(previous)previous.hidden=true;
 $(currentTab).hidden=true;partyTabs.hidden=true;pages.hidden=false;pages.append(root);
 partyHeading.textContent=title;window.scrollTo(0,0);back.focus({preventScroll:true});
 build(root);
}
function partyStoredDraft(){
 // Do not parse or validate unfinished drafts while updating the caption.
 const inputs='#members input,#members select,#members textarea,#settings input:not([type=search],#partyReviewNumbers),#settings select,#strategyConfig input,#strategyConfig select,#strategyConfig textarea,#partyName,#strategyRefinement,#opponentUncertainty,#enemy,#pool,#hypotheses,#compose .mon:not(#members .mon) input,#selection .mon input';
 return JSON.stringify([...document.querySelectorAll(inputs)].map(x=>[x.value,x.checked,x.dataset.species]));
}
function partyMarkSaved(ok){
 partyViews.saved=ok?partyStoredDraft():null;partySyncBuilder();
}
function partySyncBuilder(){
 $('partyCaption').textContent=$('partyName').value.trim()||'新しいパーティ';
 $('partySavedState').textContent=partyId&&partyViews.saved&&partyViews.saved===partyStoredDraft()?'保存済み':'未保存';
 $('partyCup').value=$('partyRuleset').value;
 const owned=$('partyBuildSource').value==='confirmed_inventory';
 $('ownedOnly').checked=owned;
 $('partySourceHelp').textContent=owned?'理想個体は比較の基準にします。':'理想の候補を含めます。手持ちの確認が必要です。';
 let count=0,fixed=0;
 [...$('members').children].forEach((card,i)=>{
  const s=card.querySelector('summary');s.dataset.slot=i+1;
  const chosen=card.querySelector('[data-field=species]').dataset.species;
  if(chosen)count++;
  const locked=card.querySelector('[data-field=locked]').checked;
  const fine=card.querySelector('[data-quality-lock]:checked');
  if(locked||fine)fixed++;
  card.toggleAttribute('data-fixed',!!(locked||fine));
  s.setAttribute('aria-label',(i+1)+'枠目 '+s.textContent+(locked?'・固定':fine?'・一部固定':''));
 });
 $('partyCount').textContent=count+'/6体';$('lockSummary').textContent='固定 '+fixed+'枠';
 $('partyActionHelp').textContent=count===6?'現在の構築と改善案を比較':count?'入力した'+count+'体を残し、空き'+(6-count)+'枠を補完':'候補から最初の6体を提案';
}
function partyResetView(){
 partyViews.report=partyViews.change=partyViews.cycle=null;
 $('partyTip').replaceChildren();$('partyOverview').replaceChildren();$('partyLineup').replaceChildren();
 if(partyViews.stack.length&&$('partyPages').querySelector('form')){partySyncBuilder();return}
 if(partyViews.stack.length)tab(currentTab);
 partySyncBuilder();
 if(currentTab==='selection'||currentTab==='weakness')partyPaintReport();
}
function partyTip(text,undo=null){
 const root=$('partyTip');
 root.replaceChildren(document.createTextNode(text+' '),partyButton(undo?'元に戻す':'閉じる',()=>{
  root.replaceChildren();undo?.();
 },''));
}
function partyHint(i,text){
 if(!partyViews.seen.has(i)){
  partyViews.seen.add(i);
  if(!$('partyTip').firstChild)partyTip(text);
 }
}
function partyClearCards(index){
 const cards=[...$('members').children];
 if(index==null&&!window.confirm('入力した全枠を空にしますか？ 保存済みのパーティは変わりません。'))return;
 const targets=cards.map((card,i)=>({card,i})).filter(x=>index==null||x.i===index);
 const cycle=partyViews.cycle;
 for(const {card,i} of targets)card.replaceWith(createOwnPartySlot({},i));
 const notify=()=>$('members').dispatchEvent(new Event('input',{bubbles:true}));
 notify();const stamp=partyLoadDraftStamp();
 partyTip(index==null?'全枠を空にしました。':(index+1)+'枠目を空にしました。',()=>{
  if(stamp!==partyLoadDraftStamp()){status('新しい入力は変更しません。');return}
  for(const {card,i} of targets)$('members').children[i].replaceWith(card);
  notify();partyViews.cycle=cycle;status('リセット前の入力に戻しました。');
 });
}
function partyLockCard(card){
 const cards=[...$('members').children],i=cards.indexOf(card);
 const used=cards.map(c=>!!c.querySelector('[data-field=species]').dataset.species);
 if(!used[i]){partyTip('ポケモンを選ぶと固定できます。');return}
 const fields=cards.map(c=>c.querySelector('[data-field=locked]'));
 const cycle=partyViews.cycle?.card===card?partyViews.cycle:{card,step:0,old:fields.map(x=>x.checked)};
 if(!cycle.step)fields[i].checked=true;
 else fields.forEach((f,j)=>f.checked=cycle.step===1?used[j]&&i!==j:cycle.old[j]);
 fields[i].dispatchEvent(new Event('input',{bubbles:true}));
 if(cycle.step===0)partyHint(1,'もう一度長押しすると、この1体以外を固定できます。');
 if(cycle.step===1)partyHint(2,'もう一度長押しすると、元の固定状態に戻ります。');
 if(++cycle.step<3)partyViews.cycle=cycle;
}
function bindPartyGestures(){
 const root=$('members'),summary=e=>e.target.closest('#members>.mon>summary');
 let start=null,skip=null;
 root.addEventListener('pointerdown',e=>{
  skip=null;const el=summary(e);start=null;
  if(!el||!e.isPrimary||e.button!==0)return;
  start={el,id:e.pointerId,x:e.clientX,y:e.clientY,time:performance.now()};
  el.setPointerCapture?.(e.pointerId);
  partyHint(0,'長押しすると、このポケモンを固定できます。');
 });
 root.addEventListener('pointermove',e=>{
  if(start?.id!==e.pointerId||start.moved)return;
  const dx=e.clientX-start.x,dy=e.clientY-start.y;
  if(Math.hypot(dx,dy)>10){start.moved=true;start.vertical=Math.abs(dy)>Math.abs(dx)}
 });
 root.addEventListener('pointercancel',()=>{start=null});
 root.addEventListener('contextmenu',e=>{if(summary(e))e.preventDefault()});
 root.addEventListener('pointerup',e=>{
  if(start?.id!==e.pointerId)return;
  const a=start;start=null;
  const dx=e.clientX-a.x,dy=e.clientY-a.y,card=a.el.parentNode;
  if(!a.moved&&Math.hypot(dx,dy)<=10){
   if(performance.now()-a.time<500)return;
   skip=a.el;partyLockCard(card);return;
  }
  skip=a.el;
  if(!a.vertical&&Math.abs(dx)>=65&&Math.abs(dx)>Math.abs(dy)*1.6)
   partyClearCards(dx>0?null:[...root.children].indexOf(card));
 });
 root.addEventListener('click',e=>{
  if(skip&&skip===summary(e)&&e.detail){e.preventDefault();skip=null;}
  queueMicrotask(partySyncBuilder);
 },true);
}
function partyBegin(request){
 if(request.workspace_analysis||request.strategic_preview){
  partyViews.report=null;
  $('partyOverview').replaceChildren();$('partyLineup').replaceChildren();
 }
 partyViews.change=null;
}
function partyReceive(result,request,still,context,job){
 const report=result.workspace||(result.kind==='strategic_preview'?result:null);
 if(context?.stock)return;
 if(report?.fields?.length){
  if(!job&&still()){
   const saved=[...partyStockReports.values()].find(entry=>entry.result===result&&entry.still());
   job=saved?.job;
  }
  partyViews.report={data:report,job,still,field:0,match:0,choice:0,resume:()=>{
   if(request.workspace_analysis)wrap('analyze',false,false,null,null,null,'current',true);
   else wrap(report.fields.length===3?'future':'field',false,false,null,null,null,null,false,context);
  }};
 }
 if(request.workspace_analysis&&!report)partyViews.failure=true;
 else if(report)partyViews.failure=false;
 if(result.quality?.plans?.length)partyViews.change={result,request,still};
}
function partyShowResult(result,request,still){
 if(partyViews.stack.length)return;
 if(request.mode==='build'){
  const box=$('ownedBuildResult');
  if(result.kind==='owned_build_unavailable'){
   box.prepend(partyButton('手持ちを確認・追加する',partyOpenStock));
  }
  if(!box.hidden)(!$('partyQualityResult').hidden?$('partyQualityResult'):box).scrollIntoView({block:'start'});
  return;
 }
 if(request.auto_complete||request.auto_replacements){
  $('swapAdvice').scrollIntoView({block:'start'});
 }else if(request.workspace_analysis){
  partyPaintReport();window.scrollTo(0,0);
 }else if(['individuals','replacements'].includes(request.quality?.intent)&&result.quality?.plans?.length){
  partyPaintReport();
  window.scrollTo(0,0);
 }
}
function partyFieldReady(result){
 if(result.source||!partyViews.report)return;
 const b=partyButton('分析の概要・勝ち筋を見る',()=>{tab('weakness');window.scrollTo(0,0)});
 $('partyFieldResult').prepend(b);
}
function partyOpenStock(){partyPage('手持ち・育成候補',renderPartyStock)}
function partyBindWorkspace(){
 document.querySelector('main').append(document.querySelector('main>nav'));
 const select=$('partyCup'),rules=$('partyRuleset');
 for(const [i,o] of [...rules.options].entries())
  select.append(new Option(['スーパーリーグ','スーパー・メガ','メガエディション','カスタム大会'][i],o.value));
 function setValue(el,value){
  el.value=value;
  for(const type of ['input','change'])el.dispatchEvent(new Event(type,{bubbles:true}));
 }
 select.onchange=()=>{
  setValue(rules,select.value);
  if(rules.value==='custom')partyJump('settings','megaRuleSettings');
 };
 $('ownedOnly').onchange=()=>setValue($('partyBuildSource'),$('ownedOnly').checked?'confirmed_inventory':'theory');
 for(const id of ['partyBuildSource','partyRuleset','partyName'])$(id).addEventListener('change',partySyncBuilder);
 $('partyName').addEventListener('input',partySyncBuilder);
 $('partyScenarios').addEventListener('party-scenarios-change',()=>{
  if(partyViews.report?.data.fields.length===3)partyResetView();
 });
 $('partyTournament').onclick=()=>partyJump('selection','tournamentRegistry');
 $('partyTraining').onclick=()=>{
  if(partyViews.report?.still()&&!partyViews.report.data.source)partyJump('selection','partyLineup');
  else if(selectionPracticeTarget())selectionPracticeTarget().click();
  else partyJump('selection','practiceOpen');
 };
 $('partyHome').onclick=()=>window.scrollTo(0,0);
 $('openStock').onclick=partyOpenStock;
 $('partyReviewNumbers').onchange=e=>document.body.classList.toggle('party-numbered',e.target.checked);
 $('partyShowGuide').onclick=()=>$('partyGestures').showModal();
 $('gestureOpen').onclick=()=>$('partyGestures').showModal();
 $('gestureClose').onclick=()=>$('partyGestures').close();
 $('partyGestures').append(partyButton('全枠をリセット',()=>{$('partyGestures').close();partyClearCards(null)}));
 bindPartyGestures();
 for(const type of ['change','keydown'])$('members').addEventListener(type,e=>{
  if(type!=='keydown'||e.key==='Enter')queueMicrotask(partySyncBuilder);
 });
 partyTabs.querySelector('[data-tab=settings]').title='共通設定';
 document.querySelectorAll('.tabs [data-tab]').forEach(b=>b.addEventListener('click',()=>window.scrollTo(0,0)));
}
partyBindWorkspace();

// Element references are opt-in and do not replace accessible control names.
function partyReference(el,number){
 if(el)el.dataset.partyRef=number;
}
function partyNumberScreens(){
 for(const [selector,ref] of Object.entries({
  '.party-page-heading h1':1,'[data-tab=settings]':2,'#partyEnvironment':3,'#partyCaption':5,
  '#partySavedState':6,'#partyLibraryOpen':7,'[data-tab=compose]':'8a','[data-tab=weakness]':'8b',
  '[data-tab=selection]':'8c','#partyBuilder strong':'9a','#partyCount':'9b','#gestureTitle':'10a',
  '#gestureClose':'10b','#gestureOpen':'10i','#lockSummary':17,'#partySourceHelp':20,
  '#analyze':21,'#partyActionHelp':22,'#partyHome':'23a','#partyTournament':'23b',
  '#partyTraining':'23c','#partyShowGuide':'26b','#partyLibraryTitle':27,'#save':'27b','#saveAs':'27c'
 }))partyReference(document.querySelector(selector),ref);
 partyReference($('ownedOnly').parentNode,19);
}
function partyEditor(card,slot){
 const fields=card.querySelector('.fields'),summary=card.querySelector('summary');
 card.addEventListener('toggle',()=>{
  card.classList.toggle('party-editing',card.open);
  if(!card.open||!card.isConnected)return;
  for(const other of $('members').children)if(other!==card)other.classList.remove('party-editing');
  if(summary===document.activeElement&&card.getBoundingClientRect().top<0)
   card.scrollIntoView({block:'start'});
 });
 partyReference(summary,11+slot);
 const field=id=>fields.querySelector('[data-field='+id+']');
 for(const [id,ref] of Object.entries({species:'25a',fast:'25b',charged1:'25c',charged2:'25d',
  atk:'25f',def:'25f',hp:'25f',level_override:'25g',locked:'25k'}))
  partyReference(field(id).parentNode,ref);
 partyReference(fields.querySelector('.party-estimate'),'25q');
 const reset=partyButton('推奨技に戻す',()=>{
  const sid=field('species').dataset.species,entry=catalog[sid],moves=catalogDefaultMoves(entry);
  if(!moves){notice.textContent='この姿の推奨技は未登録です。';return}
  for(const k of ['fast','charged1','charged2'])field(k).value=moves[k];
  field('charged2').dispatchEvent(new Event('change',{bubbles:true}));
  field('charged2').dispatchEvent(new Event('input',{bubbles:true}));
  notice.textContent='スーパーリーグの推奨技に戻しました。';
 },'');
 const notice=node('div',null,'party-work-small');
 partyReference(reset,'25e');
 const close=partyButton('編集を閉じる',()=>{card.open=false;summary.focus()},'');
 partyReference(close,'25h');
 fields.append(reset,notice,close);
}
partyNumberScreens();

function partyLoginLink(){
 const link=node('a','別のタブで再ログイン');
 link.href='/app';link.target='_blank';link.rel='noopener';
 return link;
}
function partyReconnectStart(){
 const message='接続の有効期限が切れました。同じアカウントで再ログイン後、この画面から計算してください。';
 status(message);dockFinish(false,'再接続が必要です',message);
 $('calcDockMsg').append(partyLoginLink());
}
async function partyReadStatus(job){
 // Never repeat a start or write after an ambiguous connection failure.
 for(;;){
  try{return await api('party/status',{job_id:job})}
  catch(e){
   if(e.status&&e.status!==401&&e.status<500)throw e;
   const expired=e.status===401;
   const text=expired?'同じアカウントで再ログイン後、結果を再取得してください。':'通信が途切れました。入力と計算の受付番号を保持しています。';
   const resume=await new Promise(resolve=>{
    const message=$('calcDockMsg');
    message.replaceChildren(node('div',text));
    if(expired)message.append(partyLoginLink());
    message.append(partyButton('結果を再取得',()=>resolve(true),''),
     partyButton('入力に戻る',()=>resolve(false),''));
    $('calcDockCancel').hidden=true;
   });
   if(!resume)throw Error('結果の取得を中断しました。サーバーで計算が続いている場合があります。');
   if(expired)key='';
   $('calcDockMsg').replaceChildren(node('div','計算状況を確認中…'));
   $('calcDockCancel').hidden=false;
  }
 }
}
