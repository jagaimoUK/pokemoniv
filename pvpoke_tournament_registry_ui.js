let tournamentRegistryUseRoster=()=>false;
let getTournamentRegisteredInput=()=>null;
let launchTournamentRehearsalRoster=async()=>false;
let resolvePgtmRegisteredRoster=async()=>null;
let preparePgtmNewRoster=()=>null;
let guardPgtmNewRosterDraft=()=>false;
// Candidate details live only on the authenticated response, outside the report.
function tournamentCpPreview(host,row,local,reason){
 const detail=local?.find(r=>r.roster===row.roster&&r.opponent_slot===row.opponent_slot);
 const count=row.candidate_count;
 host.append(node('p',(count?'相手のCP一致 '+count+'候補。':'')+'対面は未計算（'+reason+'）'));
 if(!detail?.builds?.length)return;
 const format=([a,d,h,level])=>a+'/'+d+'/'+h+'　PL'+level;
 const list=node('details');
 list.append(node('summary','CP'+detail.cp+'　試算例 '+format(detail.builds[0])+'　全'+count+'件'));
 list.append(node('p','本人用の候補一覧です（攻撃 / 防御 / HP・レベル）。実際の個体値は不明です。勝ち筋の比較では、CPだけが分かる場合、先頭の代表個体（能力値の積が最大）1件を使い、全候補は試しません。','note'));
 const lines=node('ol');
 lines.style.cssText='max-height:16rem;overflow:auto;font-variant-numeric:tabular-nums';
 list.addEventListener('toggle',()=>{
  if(list.open&&!lines.childElementCount){
   for(const build of detail.builds)lines.append(node('li',format(build)));
  }
 });
 list.append(lines);
 host.append(list);
}
function tournamentPriorityCards(host,cards,openMatch){
 const section=node('section');section.className='tour-priority-reviews';
 section.append(node('h4','優先して見返す試合'));
 const labels={lead_pressure:'先発への圧力',shield_draw:'シールド消費',switch_timing:'交代のタイミング'};
 let rank=0;
 for(const card of Array.isArray(cards)?cards.slice(0,3):[]){
  if(!card||!/^M[0-9]{3}$/.test(card.match_id)||typeof card.opponent!=='string'||!Array.isArray(card.issues))continue;
  const open=openMatch(card.match_id);const issues=card.issues.map(k=>labels[k]).filter(Boolean);
  if(!open||!issues.length)continue;
  const item=node('article',null,'tour-priority-card'),badge=node('strong',String(++rank),'tour-priority-number');
  const heading=node('div',null,'tour-priority-heading');
  const stage=[card.played_on,card.round_label,Number.isInteger(card.set_number)?'セット '+card.set_number:'',
    Number.isInteger(card.game)?'第'+card.game+'試合':'試合番号未記録'].filter(Boolean).join(' ｜ ');
  heading.append(badge,node('h5',card.opponent+' ｜ '+stage));
  item.append(heading,node('p','分析で'+(issues.length>1?'複数の根拠に挙がった：':'根拠に挙がった：')+issues.join('・')));
  const link=node('button',open.label);link.type='button';link.onclick=open.action;item.append(link);section.append(item);
 }
 section.append(node('p',rank?'根拠に挙がった観点の数で優先表示しています。勝敗を左右したとは確認できていません。':'根拠の試合を照合できないか、反例にも挙がったため、優先順位を付けていません。','note'));
 host.append(section);
}
function mountTournamentConsultation(host, options) {
 const el=node;
 const makeButton=(label,action,name)=>{
  const button=el('button',label);button.type='button';button.dataset.consultation=name;
  button.onclick=action;return button;
 };
 const controls=()=>el('div',null,'tour-controls');
 const details=el('details',null,'tour-consultation');
 details.append(el('summary','ChatGPTに相談'));
 const status=el('p');status.setAttribute('role','status');
 const choices=el('fieldset');
 choices.append(el('legend','コピーする項目'));
 const fields=new Map();
 for(const [key,label] of [['teams','登録編成と現在の自分の編成'],['games','記録した選出・先発・勝敗'],
   ['summary','観測集計'],['cp','照合できたCP対面の計算'],['roles','照合できた3役の試算']]){
  const caption=el('label',label),input=el('input');
  input.type='checkbox';input.autocomplete='off';input.dataset.consultItem=key;
  caption.prepend(input);choices.append(caption);fields.set(key,input);
 }
 choices.append(el('p','3役の試算は最大3編成・各3試合を照合します。上限外の試算は未計算として表示します。','note'));
 const nameLabel=el('label','名前を含める範囲'),display=el('select');
 display.append(new Option('匿名（共有用）','anonymous'),new Option('大会名・相手の表示名付き（本人用）','named'));
 nameLabel.append(display);
 const packetLabel=el('label','ChatGPTに貼り付ける相談内容'),packetText=el('textarea');
 packetText.readOnly=true;packetText.rows=5;packetLabel.append(packetText);packetLabel.hidden=true;
 const savedList=el('div'),response=el('section');response.hidden=true;
 const rawLabel=el('label','回答原文'),raw=el('textarea');raw.rows=5;rawLabel.append(raw);
 raw.dataset.consultation='raw';
 const structured=el('details');structured.append(el('summary','根拠付きの仮説も保存する（任意）'));
 const structuredLabel=el('label','仮説のJSON配列'),structuredText=el('textarea');
 structuredText.rows=4;structuredText.dataset.consultation='structure';structuredLabel.append(structuredText);
 structured.append(structuredLabel);
 const results=el('div'),revisionLabel=el('label','保存済みの回答'),revisions=el('select');
 revisionLabel.append(revisions);revisionLabel.hidden=true;
 const matchLabel=el('label','練習する試合'),matches=el('select');matchLabel.append(matches);
 let current=null, working=false, generation=0, listOffset=0, priorText, former;
 const scope=()=>options.scope?.()||JSON.stringify(options.plan());
 let openScope;
 const currentDraft=()=>options.drafts.get(current.packet.consultation_id);
 const closeScope=()=>{
  generation++;working=false;details.open=false;response.hidden=true;packetLabel.hidden=true;
  raw.value=structuredText.value=packetText.value=status.textContent='';savedList.replaceChildren();top.after(status);
  matches.replaceChildren();revisions.replaceChildren();results.replaceChildren();
  more.hidden=recover.hidden=true;current=null;actions.disabled=false;
  if(priorText)priorText.value='';
  if(former)former.open=false;
 };
 const syncScope=(force=false)=>{
  const next=scope();
  const changed=force||(openScope!==undefined&&openScope!==next);
  if(changed)closeScope();
  openScope=next;
  return changed;
 };
 const reset=()=>{
  closeScope();openScope=undefined;
  display.value='anonymous';for(const box of fields.values())box.checked=false;
 };
 const message={
  stale_consultation:'試合や計算の版が更新されています。履歴を確認し、新しい相談を作ってください。',
  consultation_revoked:'この相談の受付は終了しました。保存済みの回答は引き続き読めます。',
  consultation_answer_conflict:'別の画面で先に保存されました。入力を残しました。保存結果を確認してください。',
  consultation_request_conflict:'同じ保存操作に別の入力が使われました。保存結果を確認してください。',
  invalid_consultation_evidence:'試合・計算の根拠を照合できません。入力を確認してください。',
  invalid_consultation_input:'相談内容または回答の形式を確認してください。',
  consultation_verification_unavailable:'試算の版を確認できません。保存済みの回答は閲覧できます。',
  stale_prior_consultation:'以前の相談と保存した試合・計算が一致しません。登録していません。',
 };
 const run=async(task,{mutation=false,saving=false,locate=false}={})=>{
  if(syncScope()||working||!options.current())return;
  working=true;actions.disabled=true;
  const stamp=generation, target=openScope;
  const valid=()=>stamp===generation&&target===scope()&&host.isConnected&&options.current();
  status.textContent=saving?'回答を保存しています。':'読み込み中…';
  try{await task(valid);}
  catch(error){
   if(!valid())return;
   const code=error.code;
   const ambiguous=mutation&&(!error.status||error.status>=500);
   if(ambiguous&&locate)recover.hidden=false;
   status.textContent=message[code]|| (error.status===429?'操作が集中しています。入力を残しました。時間をおいて保存結果を確認できます。':
    error.status===413?'送信できる上限は24,000バイトです。入力を残しています。':
    error.status===401||error.status===403?'大会記録の接続を確認してください。':
    ambiguous?'保存結果を確認できません。入力を残しています。':'相談を読み込めませんでした。接続と対象の試合を確認してください。');
  }finally{
   if(stamp===generation){
    syncScope();
    if(stamp===generation){working=false;actions.disabled=false;}
   }
  }
 };
 const saveDraft=()=>{
  if(!current)return;
  const draft=currentDraft();
  draft.raw=raw.value;draft.structure=structuredText.value;
 };
 raw.oninput=structuredText.oninput=saveDraft;
 const showAnswer=data=>{
  results.replaceChildren();
  if(!data.answer)return;
  const answer=data.answer;
  results.append(el('h4','外部AIの回答 '+data.answer_version),
   el('p',answer.structure?'外部AIの仮説。引用元を照合済み。':'外部AIの仮説。根拠未確認。'),
   el('pre',answer.raw,'tour-consult-raw'));
  for(const hypothesis of answer.structure||[]){
   const part=el('section');
   part.append(el('h5',hypothesis.hypothesis),
    el('p','根拠 '+hypothesis.evidence.map(e=>e.match+(e.calc?' '+e.calc:' '+({
     selected:'記録した選出',lead:'先発',outcome:'勝敗',own_selected:'自分の選出',own_lead:'自分の先発'
    }[e.field]))).join('、')));
   if(hypothesis.counterexample)part.append(el('p','反例 '+hypothesis.counterexample));
   if(hypothesis.next)part.append(el('p','次に試すこと '+hypothesis.next));
   results.append(part);
  }
 };
 const show=data=>{
  current=data;recover.hidden=true;const id=data.packet.consultation_id;
  if(!options.drafts.has(id))options.drafts.set(id,{raw:'',structure:'',pending:null});
  const draft=currentDraft(),oldMatch=matches.value;
  raw.value=draft.raw;structuredText.value=draft.structure;structured.open=!!draft.structure;
  response.hidden=false;reply.after(status);
  const writable=data.state==='current';
  rawLabel.hidden=structured.hidden=save.hidden=revoke.hidden=!writable;
  matches.replaceChildren(...data.packet.matches.map(m=>{
   const name=data.packet.names?.[m.id];
   return new Option([m.id,name?.trainer,m.game?m.game+'戦目':null].filter(Boolean).join('　'),m.id);
  }));
  if(Array.from(matches.options).some(o=>o.value===oldMatch))matches.value=oldMatch;
  revisions.replaceChildren(...data.answers.map(a=>new Option('回答 '+a.version,String(a.version))));
  if(data.answer_version)revisions.value=String(data.answer_version);
  revisionLabel.hidden=!data.answers.length;
  showAnswer(data);
 };
 const read=(id,valid,version)=>options.request('read-consultation',{id,display:display.value,
  ...(version?{answer_version:version}:{})}).then(data=>{if(valid())show(data);return data;});
 const returnPrompt=packet=>{
  const {consultation_id,version}=packet;
  return '保存するときは回答原文をそのまま使います。任意で、確認に使った根拠付きの仮説を別のJSON配列で返してください。'
   +'各要素に kind（selection / roles / matchup / battle_decision / practice / uncertainty）、matches、evidence、hypothesis を含めてください。'
   +'必要なら counterexample、next、practice（selection）を追加できます。'
   +'evidence は {"match":"M001","field":"selected"} または {"match":"M001","calc":"C001"} のように、実際に含まれている参照だけを使ってください。'
   +'field は selected、lead、outcome、own_selected、own_lead のうち記録がある項目を使ってください。'
   +'時間切れや未計算を敗戦にせず、記録・試算の条件と仮説を区別してください。相談ID '+consultation_id+'、版 '+version+'。';
 };
 const copyPacket=async(packet,valid,rolesOverLimit=0)=>{
  const text=JSON.stringify(packet,null,2)+'\n\n'+returnPrompt(packet);
  packetText.value=text;packetLabel.hidden=false;
  try{
   await navigator.clipboard.writeText(text);
   if(valid()){
    packetLabel.hidden=true;
    status.textContent='相談内容をコピーしました。使いたいAIに貼り付けてください。';
   }
  }catch{
   if(valid()){packetText.focus();packetText.select();status.textContent='表示した相談内容をコピーして、使いたいAIに貼り付けてください。';}
  }
  if(valid()&&packet.uncomputed.length){
   const roles=packet.calculations.filter(c=>c.kind==='roles').length;
   const pending=packet.uncomputed.filter(c=>c.kind==='roles').length;
   status.textContent+=pending?' 3役の照合済み '+roles+'試合・未計算または一部未計算 '+pending+'試合。':
    ' 照合できない試算は未計算と記載しました。';
  }
  if(valid()&&rolesOverLimit)status.textContent+=' うち上限外 '+rolesOverLimit+'試合。';
 };
 const issue=makeButton('相談を保存してコピー',()=>{
  if(syncScope())return;
  top.after(status);
  const plan=options.plan(),items=[...fields].filter(([,box])=>box.checked).map(([item])=>item);
  if(!plan||!items.length){status.textContent='対象の大会か試合と、コピーする項目を選んでください。';return;}
  const stamp=JSON.stringify(plan);
  const {rolesOverLimit,...receipts}=options.receipts?.(items)||{};
  void run(async valid=>{
   const result=await options.request('issue-consultation',{...plan,...receipts,items,display:display.value});
   if(!valid()||stamp!==JSON.stringify(options.plan()))return;
   show(result);
   await copyPacket(result.packet,valid,rolesOverLimit);
  },{mutation:true,locate:true});
 },'issue');
 display.onchange=()=>{
  if(syncScope())return;
  packetLabel.hidden=true;packetText.value='';
  if(!current)return;
  const packet={...current.packet};
  delete packet.names;delete packet.display;
  show({...current,packet});
  if(display.value==='named')void run(async valid=>{
   await read(packet.consultation_id,valid,current.answer_version);
   if(valid())status.textContent='';
  });
 };
 const refresh=makeButton('保存結果を確認',()=>void run(async valid=>{
  const data=await read(current.packet.consultation_id,valid);
  if(valid())status.textContent=data.state==='current'?'保存済みの回答を読み込みました。':message[data.state];
 }),'refresh');
 revisions.onchange=()=>void run(async valid=>{
  await read(current.packet.consultation_id,valid,Number(revisions.value));
  if(valid())status.textContent='';
 });
 const save=makeButton('回答を保存',()=>{
  if(syncScope())return;
  if(!current||current.state!=='current'||!raw.value.trim()){
   status.textContent='回答原文を貼り付けてください。';return;
  }
  let structure;
  if(structuredText.value.trim()){
   try{structure=JSON.parse(structuredText.value);}
   catch{status.textContent='仮説のJSONの形式を確認してください。入力を残しています。';return;}
  }
  saveDraft();
  const draft=currentDraft(),body={id:current.packet.consultation_id,version:current.packet.version,raw:draft.raw,
   ...(structure!==undefined?{structure}:{})};
  const content=JSON.stringify(body);
  if(draft.pending?.content!==content)draft.pending={content,id:crypto.randomUUID().replaceAll('-','')};
  void run(async valid=>{
   const saved=await options.request('save-consultation-answer',{...body,request_id:draft.pending.id,
    previous_version:current.answers[0]?.version||0});
   if(!valid())return;
   show({...current,...saved});
   status.textContent=saved.duplicate?'同じ回答は保存済みです。':'回答を保存しました。';
  },{mutation:true,saving:true});
 },'save');
 const revoke=makeButton('相談の受付を終了',()=>void run(async valid=>{
  const id=current.packet.consultation_id;
  const result=await options.request('revoke-consultation',{id});
  if(valid()){show({...current,state:result.state});status.textContent=message.consultation_revoked;}
 },{mutation:true}),'revoke');
 const copyAgain=makeButton('同じ相談をコピー',()=>void run(async valid=>{
  const data=await read(current.packet.consultation_id,valid);
  if(!valid())return;
  if(data.state==='current')await copyPacket(data.packet,valid);
  else status.textContent=message[data.state];
 }),'copy-again');
 const practice=makeButton('この試合で練習',()=>void run(async valid=>{
  const value=await options.request('consultation-practice',{id:current.packet.consultation_id,match:matches.value});
  if(valid())await options.practice(value.ref,status,valid);
 }),'practice');
 const renderList=async(valid,offset)=>{
  const data=await options.request('list-consultations',{...options.history(),offset});
  if(!valid())return;
  listOffset=offset;
  const list=el('div',null,'tour-controls');
  for(const item of data.items){
   const time=new Date(item.created*1000).toLocaleString();
   list.append(makeButton(time+'・'+item.match_count+'試合・回答'+item.answer_count+'件'+(item.revoked?'・受付終了':''),
    ()=>void run(async check=>{
     const data=await read(item.id,check);
     if(check()){status.textContent=message[data.state]||'相談を読み込みました。';response.scrollIntoView({block:'nearest'});}
    }),'read'));
  }
  if(!offset)savedList.replaceChildren();
  savedList.append(list);
  status.textContent=offset||data.items.length?'相談履歴を読み込みました。':'保存済みの相談はありません。';
  more.hidden=!data.more;
 };
 const history=makeButton('保存済みの相談を読む',()=>{top.after(status);void run(v=>renderList(v,0));},'history');
 const recover=makeButton('保存結果を履歴で確認',()=>{top.after(status);void run(v=>renderList(v,0));},'recover');
 recover.hidden=true;
 const more=makeButton('さらに読む',()=>void run(v=>renderList(v,listOffset+30)),'more');
 more.hidden=true;
 const actions=el('fieldset',null,'tour-consult-controls'),top=controls(),reply=controls();
 top.append(issue,history);
 reply.append(save,refresh,copyAgain,revoke);
 response.append(el('h4','ChatGPTの回答を保存する'),rawLabel,structured,reply,revisionLabel,results,matchLabel,practice);
 actions.append(choices,nameLabel,top,status,recover,packetLabel,savedList,more,response);
 if(options.allowPrior){
  former=el('details');
  const label=el('label','以前の相談の照合用データ（JSON）'),text=el('textarea');
  priorText=text;text.rows=4;label.append(text);former.append(el('summary','以前の相談を照合'),label);
  former.append(makeButton('保存大会と照合する',()=>{
   former.before(status,recover);
   const plan=options.plan();
   const items=[...fields].filter(([,box])=>box.checked).map(([item])=>item);
   let prior;
   try{prior=JSON.parse(text.value);}catch{status.textContent='照合用データの形式を確認してください。';return;}
   if(!plan?.event_id||!items.length){status.textContent='保存大会とコピーする項目を選んでください。';return;}
   const {rolesOverLimit,...receipts}=options.receipts?.(items)||{};
   void run(async valid=>{
    const value=await options.request('register-prior-consultation',{...plan,...receipts,
     prior,items,display:display.value});
    if(valid()){
     show(value);status.textContent='以前の相談を登録しました。'+(rolesOverLimit?' 3役の照合上限外 '+rolesOverLimit+'試合。':'');
    }
   },{mutation:true,locate:true});
  },'prior'));
  actions.append(former);
 }
 details.append(actions);host.append(details);
 return {details,reset,syncScope};
}

function setupTournamentRegistry(){
 const root=$('tournamentRegistry');
 if(!root||typeof root.querySelector!=='function')return;
 const load=$('tourLoad'),who=$('tourOpponent'),rosterSelect=$('tourRoster'),seriesSelect=$('tourSeries');
 const editor=$('tourEditor'),slotsEl=$('tourSlots'),name=$('tourName'),notice=$('tourNotice');
 const rosterError=$('tourRosterError'),gameError=$('tourGameError'),csvError=$('tourCsvError');
 const record=$('tourRecords'),pickBox=$('tourPicks'),csv=$('tourCsvText'),csvKind=$('tourCsvKind'),commitCsv=$('tourSaveCsv');
 let opponents=[],sets=[],unassigned=[],rosterDraft=[],editOpponent=null,seriesVersion=0,approvedCsv=null,registered=null;
 let busy=false,lead=null,bench=[],role='lead',seriesReady=false;
 let scopeKey,rejectedRegistryKey,autoStarted=false,listVersion=0,matchEditVersion=0;
 const selection=$('selection'),workspace=$('workspace'),auth=$('auth');
 const registryKey=()=>key===rejectedRegistryKey?'':key;
 const scopeValid=credential=>registryKey()===credential&&!workspace?.hidden&&auth?.hidden===true;
 const selectable=()=>!selection?.hidden&&!workspace?.hidden&&auth?.hidden===true;
 const nav=$('tourManualLink').closest('nav');
 const consultationDrafts=new Map(),consultationRoleSources=new Map();
 const selectionStore='tour-registry-selection-v1';
 const eventSelectionStore='tour-workflow-event-v1';
 const memoryId=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value)?value:'';
 function readSelection(){
  try{
   const saved=JSON.parse(sessionStorage.getItem(selectionStore)||'null');
   return {who:memoryId(saved?.who),roster:memoryId(saved?.roster),series:memoryId(saved?.series)};
  }catch{return {};}
 }
 function rememberSelection(){
  if(!seriesReady||!scopeValid(registryKey()))return;
  try{
   if(memoryId(who.value)&&memoryId(rosterSelect.value))sessionStorage.setItem(selectionStore,JSON.stringify({
    who:who.value,roster:rosterSelect.value,series:memoryId(seriesSelect.value)
   }));
  }catch{}
 }
 const addStep=(id,title)=>{
  const section=node('section',null,'tour-workflow-step');section.id=id;
  const h=node('h3',title);h.id=id+'Title';h.tabIndex=-1;
  section.setAttribute('aria-labelledby',h.id);section.append(h);root.append(section);return section;
 };
 const go=el=>{el?.scrollIntoView({block:'start'});el?.focus({preventScroll:true});};
 const makeButton=(id,label)=>{
  const b=node('button',label);b.id=id;b.type='button';return b;
 };
 const stageEvent=addStep('tourStepEvent','1. 大会と自分のパーティ');
 const stageRoster=addStep('tourStepRoster','2. 相手の編成を登録');
 const stageRecord=addStep('tourStepRecord','3. 選出と勝敗を記録');
 const stageAnalysis=addStep('tourStepAnalysis','4. 大会・相手を分析');
 const stageImprove=addStep('tourStepImprove','5. 次に変えること');
 const stagePractice=addStep('tourStepPractice','6. 相手を選んで練習');
 const ownLine=node('p');ownLine.id='tourOwnParty';
 const editOwn=makeButton('tourEditOwn','構築で自分の6体を編集');
 const eventLabel=node('label','分析・新規記録の対象大会');
 const eventSelect=node('select');eventSelect.id='tourWorkflowEvent';eventLabel.htmlFor=eventSelect.id;eventLabel.append(eventSelect);
 const eventRead=makeButton('tourReadEvents','保存済み大会を読み込む');
 const eventDetails=node('details');eventDetails.append(node('summary','大会を新しく指定'));
 const eventNewLabel=node('label','大会名'),eventNew=node('input');
 eventNew.id='tourWorkflowEventNew';eventNew.maxLength=80;eventNew.autocomplete='off';eventNewLabel.htmlFor=eventNew.id;eventNewLabel.append(eventNew);
 const dateLabel=node('label','大会の日付（任意）'),eventDate=node('input');eventDate.type='date';eventDate.id='tourWorkflowDate';dateLabel.htmlFor=eventDate.id;dateLabel.append(eventDate);
 const eventUse=makeButton('tourUseEventNew','大会を登録して選択'),eventStatus=node('p');eventStatus.id='tourWorkflowEventStatus';eventStatus.setAttribute('role','status');
 eventDetails.append(eventNewLabel,dateLabel,eventUse);
 const jumpRoster=makeButton('tourContinueRoster','相手の編成登録へ');
 stageEvent.append(eventLabel,eventRead,eventDetails,eventStatus,ownLine,editOwn,jumpRoster);
 eventSelect.append(new Option('大会を指定しない（試合記録は大会未設定）',''));
 const slotsStatus=node('p');slotsStatus.id='tourBo3Slots';
 const rosterControls=node('div');rosterControls.className='tour-controls';rosterControls.hidden=true;
 const changeRoster=node('details');changeRoster.append(node('summary','相手の編成を変更'),$('tourNewVersion'));
 rosterControls.append(rosterSelect.closest('label'),changeRoster);
 const mainRosterControls=who.closest('.tour-controls');
 const rosterImports=node('div');rosterImports.id='tourSupplementalImports';
 const setupCsv=makeButton('tourOpenRosterCsv','相手と6体をまとめて登録（CSV）');
 const gamesCsv=makeButton('tourOpenGameCsv','複数相手の試合をまとめて登録（CSV）');
 const nextOpponent=makeButton('tourNextOpponent','次の相手の6体を登録');
 const rosterCsvDock=node('div'), gameCsvDock=node('div');
 rosterCsvDock.id='tourRosterCsvDock';gameCsvDock.id='tourGameCsvDock';
 const jumpAnalysis=makeButton('tourContinueAnalysis','大会・相手の分析へ');
 const recovery=makeButton('tourVerifySave','保存済み一覧と試合を確認');recovery.hidden=true;
 const recoveryHint=node('p');recoveryHint.id='tourSaveRecoveryHint';recoveryHint.setAttribute('role','status');
 const globalCsv=$('tourCsv');rosterCsvDock.append(globalCsv);
 stageRoster.append(mainRosterControls,notice,rosterControls,editor,setupCsv,rosterCsvDock,rosterImports);
 stageRecord.append(record,gamesCsv,gameCsvDock,recovery,recoveryHint,nextOpponent,jumpAnalysis);
 $('tourPastGames').before(slotsStatus);
 const analysisHint=node('p','大会を登録しなくても、保存済みの試合を選んで集計・Vertex分析ができます。');
 const historyTitle=node('h4','保存済みの分析を見る');
 const history=$('tournamentAnalysisHistory');history?.prepend(historyTitle);
 const historyLink=$('tourHistoryLink');
 const manualPanel=$('tournamentExport'),vertexPanel=$('tournamentVertexReview');
 const legacy=node('div');legacy.id='tourOldSingleAnalysis';legacy.append(node('h4','個別・手入力の分析'),nav);
 if(manualPanel)legacy.append(manualPanel);if(vertexPanel)legacy.append(vertexPanel);
 stageAnalysis.append(analysisHint,historyLink,legacy);
 if(history)stageAnalysis.append(history);
 if($('tour3v3Settings'))legacy.append($('tour3v3Settings'));
 legacy.append($('tourUseAnalysis'),$('tourAnalysisSource'),$('tourClearAnalysis'));
 $('tourUseAnalysis').disabled=true;
 stagePractice.append($('tourPracticeRegistered'));
 const practiceAdvice=node('div','相手・試合を集計すると、ここに練習への入口が出ます。');
 const jumpPractice=makeButton('tourContinuePractice','下の練習課題へ');jumpPractice.hidden=true;
 jumpPractice.onclick=()=>go($('tourStepPracticeTitle'));stageImprove.append(practiceAdvice,jumpPractice);
 function selectedEvent(){return eventSelect.value;}
 function paintOwn(){const ids=getMon().map(m=>m.species).filter(Boolean);ownLine.textContent='現在の自分のパーティ（'+ids.length+'/6）：'+(ids.length?ids.map(partyDisplay).join('、'):'未設定');}
 editOwn.onclick=()=>{tab('compose');go($('members'));};
 jumpRoster.onclick=()=>go($('tourStepRosterTitle'));jumpAnalysis.onclick=()=>go($('tourStepAnalysisTitle'));
 const csvModeDock=()=>((csvKind.value==='rosters'?rosterCsvDock:gameCsvDock).append(globalCsv));
 let mainBatchStep=false;
 function openCsvKind(kind){
  if(csv.value.trim()&&csvKind.value!==kind){
   globalCsv.open=true;go(csv);
   $('tourCsvStatus').textContent='入力中のCSVがあります。保存するか欄を空にしてから、登録する内容を切り替えてください。';
   return;
  }
  mainBatchStep=true;
  if(csvKind.value!==kind){csvKind.value=kind;showExample();}
  csvModeDock();globalCsv.open=true;go(csv);
 }
 setupCsv.onclick=()=>openCsvKind('rosters');gamesCsv.onclick=()=>openCsvKind('games-multi');
 nextOpponent.onclick=()=>{
  if(!editor.hidden){go($('tourName'));return;}
  stageRecord.insertBefore(editor,nextOpponent.nextSibling);openEditor();
 };
 function addEvent(id,label='大会名未記録'){const prior=[...eventSelect.options].find(x=>x.value===id);if(prior)prior.text=label;else eventSelect.append(new Option(label,id));}
 let eventListVersion=0;
 async function restoreVerifiedEvent(credential){
  let wanted='';try{wanted=memoryId(sessionStorage.getItem(eventSelectionStore));}catch{}
  if(!wanted||selectedEvent()||!scopeValid(credential))return;
  const version=++eventListVersion;
  try{
   const data=await request('list-events',{},credential);
   if(!scopeValid(credential)||version!==eventListVersion||selectedEvent())return;
   const event=(data.events||[]).find(ev=>ev.event_id===wanted);
   if(!event)return;
   addEvent(wanted,(event.name||'大会名未記録')+'｜'+(event.date||'日付未記録'));
   eventSelect.value=wanted;
   eventSelect.dispatchEvent(new Event('change'));
  }catch{}
 }
 eventRead.onclick=()=>work(async()=>{
  const credential=registryKey(),version=++eventListVersion;
  eventStatus.textContent='保存済み大会を読み込み中…';
  try{
   const known=await request('list-events',{},credential);if(!scopeValid(credential)||version!==eventListVersion)return;
   const savedIds=new Set();
   for(const ev of known.events||[]){
    if(typeof ev?.event_id!=='string')continue;
    savedIds.add(ev.event_id);addEvent(ev.event_id,(ev.name||'大会名未記録')+'｜'+(ev.date||'日付未記録'));
   }
   try{
    const old=await request('rehearsal-events',{},credential);if(!scopeValid(credential)||version!==eventListVersion)return;
    const unnamed=(old.event_ids||[]).filter(id=>typeof id==='string'&&!savedIds.has(id));
    unnamed.forEach((id,i)=>addEvent(id,'旧大会 '+(i+1)+'（大会名未記録）'));
   }catch(e){if(!scopeValid(credential)||version!==eventListVersion)return;eventStatus.textContent='登録済み大会を表示しました。一部の旧大会は読み込めませんでした。';return;}
   eventStatus.textContent=eventSelect.options.length>1?'対象大会を選んでください。':'名前付きの大会記録がまだありません。';
  }catch(e){if(scopeValid(credential))eventStatus.textContent=e.message;}
 });
 eventUse.onclick=()=>work(async()=>{
  const name=eventNew.value.trim(),date=eventDate.value,credential=registryKey();
  if(!name){eventStatus.textContent='大会名を入力してください。';eventNew.focus();return;}
  try{
   const {event}=await request('save-event',{name,...(date?{date}:{})},credential);
   if(!scopeValid(credential)||eventNew.value.trim()!==name||eventDate.value!==date)return;
   if(typeof event?.event_id!=='string')throw Error('大会の保存を確認できませんでした。');
   addEvent(event.event_id,(event.name||name)+'｜'+(event.date||'日付未記録'));eventSelect.value=event.event_id;eventNew.value='';eventDate.value='';eventDetails.open=false;eventSelect.dispatchEvent(new Event('change'));
  }catch(e){if(scopeValid(credential))eventStatus.textContent=e.message;}
 });
 const explainEvent=()=>{eventStatus.textContent=selectedEvent()?'対象大会：'+eventSelect.selectedOptions[0].text+'。CSVに大会指定がある行はその指定を優先します。':'大会未設定の記録は、大会集計に自動で含めません。';};
 eventSelect.addEventListener('change',()=>{
  const id=memoryId(selectedEvent());
  try{if(scopeValid(registryKey())&&id)sessionStorage.setItem(eventSelectionStore,id);else if(scopeValid(registryKey()))sessionStorage.removeItem(eventSelectionStore);}catch{}
  explainEvent();invalidateCsv();
 });
 explainEvent();paintOwn();
 selection?.addEventListener('change',paintOwn);
 const roundDetails=node('details');roundDetails.id='tourRoundDetails';roundDetails.hidden=true;roundDetails.append(node('summary','新しいセットのラウンド・対戦日（任意）'));
 const roundLabel=node('label','ラウンド'),roundInput=node('input');roundInput.id='tourNewRound';roundInput.maxLength=40;roundLabel.htmlFor=roundInput.id;roundLabel.append(roundInput);
 const playedLabel=node('label','対戦日'),playedInput=node('input');playedInput.id='tourNewPlayedOn';playedInput.type='date';playedLabel.htmlFor=playedInput.id;playedLabel.append(playedInput);
 roundDetails.append(roundLabel,playedLabel);$('tourSeries').parentElement.after(roundDetails);
 function paintNewSeriesFields(){roundDetails.hidden=!selectedEvent()||!!seriesSelect.value;}
 eventSelect.addEventListener('change',paintNewSeriesFields);
 const batch=node('div');batch.id='tourEventAnalysis';
 const modeLabel=node('label','比較する範囲'),mode=node('select');mode.id='tourEventAnalysisScope';modeLabel.htmlFor=mode.id;modeLabel.append(mode);
 mode.append(new Option('大会全体','event'),new Option('大会内の選択中の相手だけ','opponent'),new Option('自分で選んだ試合（大会不要）','records'));
 const review=makeButton('tourPrepareEventAnalysis','試合の概要を見る（送信しない）');
 const eventAnalysisStatus=node('p');eventAnalysisStatus.id='tourEventAnalysisStatus';eventAnalysisStatus.setAttribute('role','status');
 const facts=node('div');facts.id='tourEventSummary';
 const raw=node('details');raw.id='tourEventExport';raw.hidden=true;raw.append(node('summary','APIなし版：匿名の分析データを確認・コピー'));
 const rawLabel=node('label','コピーする匿名データ'),rawArea=node('textarea');rawArea.id='tourEventReport';rawArea.rows=4;rawArea.readOnly=true;rawLabel.htmlFor=rawArea.id;
 const copy=makeButton('tourCopyEventAnalysis','分析データをコピー（保存なし）');raw.append(rawLabel,rawArea);
 const results=node('div');results.id='tourEventAnalysisResults';results.setAttribute('aria-live','polite');
 const optGroup=node('div');optGroup.className='tour-controls';
 const ai=makeButton('tourRunEventAnalysis','VertexでAI分析（アプリ内）');
 const consentLabel=node('label','匿名の大会データをVertexに送ることに同意'),consent=node('input');consent.id='tourEventVertexConsent';consent.type='checkbox';consentLabel.htmlFor=consent.id;consentLabel.prepend(consent);
 const budgetStatus=node('p');budgetStatus.id='tourEventVertexBudget';budgetStatus.setAttribute('role','status');
 const methods=node('div');methods.id='tourEventMethods';
 const cpPanel=node('section');cpPanel.id='tourCpEvidence';
 const cpStart=makeButton('tourPrepareCpEvidence','CPに合う個体を使って対面を計算');
 const cpStatus=node('p');cpStatus.id='tourCpEvidenceStatus';cpStatus.setAttribute('role','status');
 const cpDetail=node('details');cpDetail.hidden=true;
 const cpSummary=node('summary');cpDetail.append(cpSummary);
 const cpRows=node('div');cpRows.id='tourCpEvidenceRows';cpDetail.append(cpRows);
 cpPanel.append(cpStart,cpStatus,cpDetail);
 const methodsInfo=node('p','コピーは、外部AIへの手動貼り付け用です。このボタンから外部への送信は行いません。','note');
 methods.append(node('h4','分析方法を選ぶ'),methodsInfo,copy,consentLabel,ai,budgetStatus);
 const evidencePanel=node('div');evidencePanel.append(raw,cpPanel,results);cpPanel.hidden=true;
 optGroup.append(modeLabel,review);
 const readRecords=makeButton('tourReadRecords','保存した相手・試合から選ぶ（大会不要）');
 const recordingEntry=$('partyVideoOpen');
 const recordingPicker=node('dialog');recordingPicker.id='partyVideoPicker';
 recordingPicker.setAttribute('aria-labelledby','partyVideoTitle');
 const recordingTitle=node('h2','録画を分析');recordingTitle.id='partyVideoTitle';
 const recordingClose=makeButton('partyVideoClose','閉じる');recordingClose.autofocus=true;
 recordingClose.onclick=()=>recordingPicker.close();
 const recordingStatus=node('p');recordingStatus.id='partyVideoPickStatus';recordingStatus.setAttribute('role','status');
 const recordingMatches=node('div');recordingMatches.id='partyVideoMatches';
 const recordingMore=makeButton('partyVideoMore','次の試合を読み込む');
 const recordingRetry=makeButton('partyVideoRetry','試合一覧を再読込');
 const recordingConnect=node('form');recordingConnect.id='partyVideoConnect';recordingConnect.hidden=true;
 const recordingKey=node('input');recordingKey.id='partyVideoConnectKey';recordingKey.type='password';
 recordingKey.autocomplete='off';recordingKey.required=true;
 const recordingLabel=node('label','大会記録の接続キー');recordingLabel.append(recordingKey);
 const recordingSubmit=makeButton('partyVideoConnectSubmit','接続して試合一覧を読む');recordingSubmit.type='submit';
 recordingConnect.append(recordingLabel,recordingSubmit);
 let recordingAttempt=0,recordingWaitingForApp=false,openedSceneHash='',retrySceneHash='',sceneDialog=false;
 const sceneViewer=battleVideoSceneViewer();
 const recordingAll=makeButton('partyVideoAll','すべての試合を見る');
 const recordingAdd=makeButton('partyVideoAdd','試合を記録する');
 recordingAdd.onclick=()=>{recordingPicker.close();tab('selection');go($('tourStepRecordTitle'));};
 const recordingHead=node('div',null,'party-library-heading');recordingHead.append(recordingTitle,recordingClose);
 recordingPicker.append(recordingHead,recordingStatus,recordingConnect,recordingMatches,recordingRetry,recordingMore,recordingAll,recordingAdd,sceneViewer.panel);
 recordingPicker.addEventListener('close',()=>{
  if(!recordingPicker.open){recordingKey.value='';recordingWaitingForApp=false;sceneDialog=false;sceneViewer.reset();}
 });
 window.addEventListener('pagehide',()=>{recordingKey.value='';});
 recordingEntry.after(recordingPicker);

 const picker=node('div');picker.id='tourRecordPicker';picker.hidden=true;
 const recordStatus=node('p');recordStatus.setAttribute('role','status');recordStatus.id='tourRecordStatus';
 const recordList=node('div');recordList.id='tourRecordList';
 Object.assign(recordList.style,{maxHeight:'48vh',overflowY:'auto',overflowWrap:'anywhere'});
 const more=makeButton('tourMoreRecords','続きの試合を読み込む');more.hidden=true;
 const recordEvent=node('select'),recordOpponent=node('select');
 recordEvent.id='tourRecordEventScope';recordOpponent.id='tourRecordOpponentScope';
 recordEvent.append(new Option('すべての大会と未設定の試合','all'),new Option('大会未設定だけ','unassigned'));
 recordOpponent.append(new Option('すべての相手',''));
 const filterEvent=node('label','大会・開催日'),filterOpponent=node('label','相手の大会横断履歴');
 filterEvent.append(recordEvent);filterOpponent.append(recordOpponent);
 const recordFilters=node('div',null,'tour-controls');recordFilters.append(filterEvent,filterOpponent);
 const allRecords=makeButton('tourSelectAllRecords','この範囲をすべて選択');
 const noneRecords=makeButton('tourDeselectAllRecords','選択を解除');
 const bulkSections=node('div',null,'tour-controls');bulkSections.append(allRecords,noneRecords);
 const count=node('p');count.id='tourRecordCount';count.setAttribute('aria-live','polite');
 const links=node('details');links.append(node('summary','選択した試合を大会に紐づけ・移動・解除'));
 const destination=node('select'),destinationLabel=node('label','紐づけ先の大会');destination.id='tourRecordDestination';destinationLabel.append(destination);
 const attach=makeButton('tourLinkRecords','この大会に紐づけ・移動');
 const detach=makeButton('tourUnlinkRecords','大会との紐づけを解除');
 const createEvent=makeButton('tourAddRecordEvent','新しい大会を登録する');
 const linkTools=node('div',null,'tour-controls');linkTools.append(destinationLabel,attach,detach,createEvent);
 links.append(node('p','選んだ試合の所属だけを変更します。元のセット、編成、試合内容はそのまま残ります。'),linkTools);
 const sources=node('details');sources.append(node('summary','動画メモ・パーティ・分析・練習局面を紐づける'));
 const sourceTools=node('div',null,'tour-controls');
 const sourceKind=node('select'),sourceSelect=node('select'),videoName=node('input'),videoTime=node('input');
 const kinds={video:'動画メモ',party:'パーティの控え',analysis:'分析の控え',practice:'保存した練習局面'};
 const practiceLinksAvailable=!!$('savedPracticePartyLink');
 const readPractice=makeButton('tourReadSavedPositions','保存局面を読み込む');
 let practiceChoices=[],practiceLoaded=false,practiceLoading=false,practiceChoiceStatus='',practiceLoadVersion=0;
 for(const [value,label] of Object.entries(kinds))if(value!=='practice'||practiceLinksAvailable)sourceKind.append(new Option(label,value));
 function sourceField(id,label,input){
  const wrapper=node('label',label);input.id=id;wrapper.append(input);sourceTools.append(wrapper);return wrapper;
 }
 sourceField('tourMaterialKind','資料の種類',sourceKind);
 sourceField('tourMaterialChoice','保存済みの資料',sourceSelect);
 videoName.maxLength=40;videoName.autocomplete='off';videoTime.type='number';videoTime.min='0';videoTime.max='86400';
 const videoLabel=sourceField('tourVideoLabel','動画の呼び名（URL不可）',videoName);
 const timeLabel=sourceField('tourVideoSecond','開始秒（任意）',videoTime);
 const materialHint=node('p'),saveMaterial=makeButton('tourLinkMaterial','保存して紐づける');
 const detachMaterial=makeButton('tourUnlinkMaterial','この種類の紐づけを解除');
 sourceTools.append(readPractice,materialHint,saveMaterial,detachMaterial);
 sources.append(node('p','同じ種類の紐づけだけを差し替えます。解除しても元の資料や練習局面は残ります。匿名出力には含めません。'),sourceTools);
 const runRecords=makeButton('tourAnalyzeRecords','試合の概要を見る（送信しない）');
 const editRecords=makeButton('tourEditRecords','選択・紐づけに戻る');
 editRecords.onclick=()=>go(readRecords);
 const byRef=ref=>savedRecords.find(r=>r.ref===ref);
 const bo3=tournamentBo3({
  run:runBo3,display:s=>display(s),review:openMatchReview,video:(ref,note)=>openRecording(byRef(ref),note),
  caption:ref=>{
   const row=byRef(ref);
   return [recordRosters.get(row.roster_id)?.name,recordEventText(row),row.played_on,row.round_label,
    row.set_number?'セット '+row.set_number:''].filter(Boolean).join(' ｜ ');
  },
  practice:async(ref,button)=>{
   const credential=registryKey(),valid=()=>button.isConnected&&scopeValid(credential)&&selectedRefs.has(ref);
   const status=node('p');status.setAttribute('role','status');button.after(status);
   button.disabled=true;
   try{await practiceConsultationMatch(ref,status,valid,credential);}
   catch(e){if(valid())recordError(e);}
   finally{button.disabled=false;}
  }
 });
 async function runBo3(edit){
  if(recordWorking||eventWorking||cpWorking||!selectedRefs.size||!picking())return;
  const start=bo3.start.value||null,end=bo3.end.value||null;
  if(start&&end&&start>end){recordStatus.textContent='開始日と終了日の順序を確認してください。';return;}
  const credential=registryKey(),version=++recordVersion;
  const current=()=>scopeValid(credential)&&recordVersion===version;
  let saved=false;
  recordWorking=true;recordStatus.textContent=edit?'この試合に保存中…':'選出を集計中…';paintButtons();
  try{
   if(edit){
    if(!selectedRefs.has(edit.ref))return;
    const source={kind:'bo3',material:edit.material},refs=[edit.ref];
    const data=await request('link-record-material',{refs,...source},credential);
    if(!current())return;
    if(data.refs?.length!==1)throw Error();
    applyRecordLinks(refs,data,source);saved=true;
    dropPrepared();paintRecords();
   }
   const refs=[...selectedRefs],region=bo3.region.value||null;
   const data=await request('bo3-report',{refs,region,start,end},credential);
   if(!current()||!picking()||refs.length!==selectedRefs.size||!refs.every(r=>selectedRefs.has(r)))return;
   bo3.render(data,saved);recordStatus.textContent='';go(bo3.panel);
  }catch(e){
   if(current()){
    bo3.clear();recordError(e,edit&&!saved);
    if(saved&&scopeValid(credential))recordStatus.textContent='保存済みです。'+recordStatus.textContent;
   }
  }finally{if(current()){recordWorking=false;paintButtons();}}
 }
 picker.append(recordFilters,count,bulkSections,recordList,more,runRecords,bo3.scope,recordStatus,bo3.panel,links,sources);
 const showVideo=battleVideoReview({host:picker,call:(operation,args)=>request(operation,args),
  valid:()=>scopeValid(scopeKey),fail:e=>recordError(e),
  caption:r=>[recordRosters.get(r.roster_id)?.name,recordEventText(r),r.played_on,r.round_label,
    r.set_number?'セット '+r.set_number:'',
    r.game?'第'+r.game+'試合':'セット未確定',resultLabel(r.outcome)].filter(Boolean).join(' ｜ ')});
 const navigation=node('nav',null,'tour-controls');navigation.id='tourAnalysisNav';batch.tabIndex=-1;navigation.setAttribute('aria-label','大会相手分析の画面移動');
 const tabs=[['相手・試合登録',stageRoster],['分析対象',batch],['分析結果',facts]];
 for(const [label,to] of tabs){
  const button=makeButton('tourNav'+navigation.children.length,label);
  button.onclick=()=>{for(const other of navigation.children)other.removeAttribute('aria-current');button.setAttribute('aria-current','location');go(to);};
  navigation.append(button);
 }
 facts.tabIndex=-1;
 facts.append(node('h4','分析結果'),node('p','対象を選び、表示または分析方法を押すと、ここに結果が出ます。'));
 batch.append(navigation,readRecords,optGroup,picker,methods,eventAnalysisStatus,facts,evidencePanel);stageAnalysis.insertBefore(batch,historyLink);
 const practiceCards=node('div');practiceCards.id='tourEventPracticeCards';stagePractice.append(practiceCards);
 let prepared=null,eventRunVersion=0,eventWorking=false;
 let cpWorking=false,cpVersion=0;
 const selectedRefs=new Set(),recordRosters=new Map();
 let savedRecords=[],materials=[],videoNonce='',recordVersion=0,recordWorking=false,recordMore=false,recordOffset=0;
 const recordEvents=new Map(),knownRecordPeople=new Map();
 const listScope=()=>({...recordEvent.value.startsWith('event:')?{event_id:recordEvent.value.slice(6)}:
  recordEvent.value==='unassigned'?{event_id:null}:{},...(recordOpponent.value?{opponent_id:recordOpponent.value}:{})});
 const uncertainRecord=row=>row.unverified||row.outcome==null||row.lead==null||!(row.picks?.length===3||row.picks?.length===2&&row.lead!=null);
 const verifiedSignature=roster=>roster?.slots?.length===6&&roster.slots.every(m=>m.species&&m.fast&&m.charged1&&m.charged2&&Number.isInteger(m.cp))?
  JSON.stringify(roster.slots.map(m=>JSON.stringify([m.species,m.fast,m.charged1,m.charged2,m.cp])).sort()):null;
 const displayGroupKey=(roster,id)=>JSON.stringify([roster?.opponent_id||id,verifiedSignature(roster)||id]);
 const recordEventText=row=>row.event_id?(recordEvents.get(row.event_id)||'大会名・開催日未記録'):'大会未設定（未紐づけ）';
 const rosterDisplay=roster=>roster?.slots?.map(m=>partyDisplay(m.species)).join('・')||'編成未照合';
 const methodHasSelection=()=>picking()?selectedRefs.size>0&&selectedRefs.size<=256:!!selectedEvent()&&(mode.value!=='opponent'||!!who.value);
 const picking=()=>mode.value==='records';
 const wholePlan=()=>({...(picking()?{refs:[...selectedRefs].sort()}:
  {event_id:selectedEvent(),...(mode.value==='opponent'&&who.value?{opponent_id:who.value}:{})}),
  own:Array.from({length:6},(_,i)=>{const m=getMon()[i];return m?.species?{species:m.species,fast:m.fast||null,charged1:m.charged1||null,charged2:m.charged2||null}:null;})});
 const preparePlan=(plan,credential)=>request(plan.refs?'prepare-record-analysis':'prepare-event-analysis',plan,credential);
 const eventConsultation=mountTournamentConsultation(methods,{
  plan:()=>methodHasSelection()?wholePlan():null,
  history:()=>picking()&&selectedRefs.size?{refs:[...selectedRefs]}:picking()?listScope():
   {...(selectedEvent()?{event_id:selectedEvent()}:{}),...(mode.value==='opponent'&&who.value?{opponent_id:who.value}:{})},
  scope:()=>JSON.stringify([mode.value,selectedEvent(),who.value,recordEvent.value,recordOpponent.value,wholePlan()]),
  current:()=>scopeValid(scopeKey),
  request:(op,args)=>request(op,args,scopeKey),
  receipts:items=>{
   const receipts={};
   if(items.includes('cp')&&prepared?.cp?.token&&eqPlan(prepared.stamp)&&prepared.cp.stamp===cpStamp())
    receipts.cp_receipt={token:prepared.cp.token,own_builds:cpOwn(),ruleset:cpRule()};
   if(items.includes('roles')){
    const selected=wholePlan(),groups=new Map();
    let rolesOverLimit=0;
    const refs=new Set(selected.refs||[
     ...(prepared&&eqPlan(prepared.stamp)?prepared.payload.timeline.map(m=>m.ref):[]),
     ...savedRecords.filter(r=>r.event_id===selected.event_id&&
      (!selected.opponent_id||recordRosters.get(r.roster_id)?.opponent_id===selected.opponent_id)).map(r=>r.ref),
    ]);
    for(const ref of refs){
     const source=consultationRoleSources.get(ref)?.();
     if(!source)continue;
     const {plan,...inputs}=source, stamp=JSON.stringify(inputs);
     if(!groups.has(stamp)){
      if(groups.size===3){rolesOverLimit++;continue;}
      groups.set(stamp,{...inputs,review_refs:[],plans:[]});
     }
     const group=groups.get(stamp);
     if(group.plans.length<3){group.review_refs.push(ref);group.plans.push(plan);}
     else rolesOverLimit++;
    }
    if(groups.size)receipts.role_receipts=[...groups.values()];
    if(rolesOverLimit)receipts.rolesOverLimit=rolesOverLimit;
   }
   return receipts;
  },
  practice:(ref,status,valid)=>practiceConsultationMatch(ref,status,valid,scopeKey),
  drafts:consultationDrafts,allowPrior:true,
 });
 const revisit=makeButton('tourChatGptHistory','ChatGPTの回答を見る');
 revisit.onclick=()=>{eventConsultation.syncScope();eventConsultation.details.open=true;go(eventConsultation.details.querySelector('[data-consultation="history"]'));};
 stageImprove.append(revisit);
 const eqPlan=state=>state===JSON.stringify(wholePlan());
 const cpOwn=()=>getMon().map(m=>{
  if(!m?.species||!m.fast||!m.charged1||m.charged3||m.mega_level!=null||
     ![m.atk,m.def,m.hp].every(n=>Number.isInteger(n)&&n>=0&&n<=15)||
     typeof m.level_override!=='number'||m.level_override<1||m.level_override>50||!Number.isInteger(m.level_override*2))return null;
  return {species:m.species,fast:m.fast,charged1:m.charged1,charged2:m.charged2||null,
          atk:m.atk,def:m.def,hp:m.hp,level:m.level_override};
 });
 const cpRule=()=>$('partyRuleset')?.value||'cp1500-lv50';
 const cpStamp=()=>JSON.stringify([cpRule(),cpOwn()]);
 const cpCopy=()=>prepared?.cp?.report??prepared?.payload.report;
 function clearCp(message=''){
  cpVersion++;cpWorking=false;if(prepared)delete prepared.cp;
  cpDetail.hidden=true;cpDetail.open=false;cpRows.replaceChildren();cpStatus.textContent=message;
  consent.checked=false;rawArea.value=prepared?JSON.stringify(prepared.payload.report,null,2):'';
 }
 function renderCp(fact,sendable,local){
  const evaluated=fact.rows.filter(r=>r.conditions.length).length;
  cpStatus.textContent='自分の入力済み '+cpOwn().filter(Boolean).length+'/6枠。'+fact.total_pairs+'対面中 '+evaluated+'対面を計算。対面の検証は各組み合わせで最大5件。'+
    (sendable?(prepared.payload.vertex_eligible?'匿名コピーと、同意後のVertex分析に計算根拠が入ります。':'匿名コピーに計算根拠が入ります。'):
     '送信・匿名コピーには計算根拠を含めません。元の集計は引き続き使えます。');
  cpRows.replaceChildren(node('p','通常GL・PL50まで、相棒ブーストなし。技を固定した1対1です。評価500を基準に比較し、実戦勝率ではありません。'));
  const reason={missing_own_build:'自分の個体値・PLが未確認',missing_cp:'相手のCPが未記録',
   cp_outside_league:'CPが対象外',unsupported_form:'この形態の対面計算は未対応',missing_moves:'技構成が未確認',
   own_level_outside_rules:'自分のPLが対象外',no_cp_match:'条件内に一致する候補なし',compute_unavailable:'一部または全部の計算を確認できませんでした',unsupported_stats:'対面計算の条件が対象外'};
  for(const row of fact.rows){
   const me=prepared.payload.report.own[row.own_slot]?.species;
   const them=prepared.payload.report.opponents.find(r=>r.id===row.roster)?.slots[row.opponent_slot]?.species;
   if(!me||!them)continue;
   const box=node('article');box.append(node('h5',partyDisplay(me)+' 対 '+partyDisplay(them)));
   if(!row.conditions.length)tournamentCpPreview(box,row,local,reason[row.reason]||'条件外');
   else{
    box.append(node('p',row.candidate_count+'候補のうち '+row.sampled_count+'件を検証'+(row.status==='partial'?'（一部の盾条件のみ）':'')));
    for(const c of row.conditions)box.append(node('p','盾 '+c.own_shields+'対'+c.opponent_shields+'：有利側 '+c.above_500+'・同値 '+c.equal_500+'・不利側 '+c.below_500));
    if(row.sampled_count<row.candidate_count)box.append(node('p','未検証の候補では結論が変わる場合があります。','note'));
   }
   cpRows.append(box);
  }
  cpSummary.textContent=local?.length?'個体値候補と対面の結果を見る':'対面の結果を見る';
  cpDetail.hidden=false;
 }

 const paintButtons=()=>{
  const enabled=methodHasSelection(),eligibility=!prepared||prepared.payload.vertex_eligible===true;
  const working=eventWorking||cpWorking||recordWorking;
  consent.disabled=working||!enabled||!eligibility;
  ai.disabled=working||!enabled||!eligibility||!consent.checked;
  copy.disabled=review.disabled=working||!enabled;
  if(!working&&!enabled)budgetStatus.textContent=picking()?'先に分析する試合を選んでください（最大256試合）。':'先に大会、または保存した相手・試合を選んでください。';
  else if(!working&&enabled&&budgetStatus.textContent.startsWith('先に'))budgetStatus.textContent='送信していません。';
  cpStart.disabled=eventWorking||cpWorking||!prepared||cpRule()!=='cp1500-lv50'||!cpOwn().some(Boolean);
  if(prepared&&!prepared.cp&&!cpWorking&&!cpStatus.textContent){
   if(cpRule()!=='cp1500-lv50')cpStatus.textContent='対面の候補計算は通常GLのみです。試合の集計は使えます。';
   else if(!cpOwn().some(Boolean))cpStatus.textContent='自分の個体値・PL・技が入力された枠が必要です。';
  }
  const subject=picking()?'選んだ'+selectedRefs.size+'試合の匿名データ':'匿名の大会データ';
  consentLabel.lastChild.textContent=subject+(prepared?.cp?.token?'と対面の計算結果':'')+'をVertexに送ることに同意';
  const n=selectedRefs.size,invalid=n===0||n>256;
  bo3.run.disabled=working||invalid;bo3.region.disabled=bo3.start.disabled=bo3.end.disabled=working;
  for(const input of bo3.panel.querySelectorAll('button,input,select'))input.disabled=working;
  runRecords.textContent='選択した'+n+'試合の概要を見る（送信しない）';runRecords.disabled=working||invalid;
  recordEvent.disabled=recordOpponent.disabled=allRecords.disabled=working;
  for(const input of recordList.querySelectorAll('input'))input.disabled=working;
  noneRecords.disabled=working||n===0;
  more.hidden=!recordMore;
  attach.disabled=recordWorking||invalid||!destination.value;
  detach.disabled=recordWorking||invalid||!savedRecords.some(r=>selectedRefs.has(r.ref)&&r.event_id);
  saveMaterial.disabled=recordWorking||invalid||(sourceKind.value==='practice'&&(n!==1||!sourceSelect.value||practiceLoading));
  readPractice.disabled=practiceLoading;
  detachMaterial.disabled=recordWorking||invalid||!savedRecords.some(r=>selectedRefs.has(r.ref)&&r.materials?.[sourceKind.value]);
  readRecords.disabled=more.disabled=recordWorking;
  const chosen=savedRecords.filter(r=>selectedRefs.has(r.ref));
  showVideo(n===1&&chosen.length===1?chosen[0]:null);
  const people=new Set(chosen.map(r=>recordRosters.get(r.roster_id)?.opponent_id||r.roster_id));
  count.textContent=people.size+'人・'+n+'試合を選択中 ｜ 不明あり '+chosen.filter(uncertainRecord).length+'試合'+
   (recordMore?' ｜ 表示 '+savedRecords.length+'試合（続きあり）':' ｜ 表示 '+savedRecords.length+'試合')+
   (n>256?'。一度に扱えるのは256試合までです。':'');
 };
 function dropPrepared(message=''){
  bo3.clear();
  eventConsultation.syncScope();
  if(registered?.recordSnapshot)clearRegistered();
  ++eventRunVersion;prepared=null;clearCp();cpPanel.hidden=true;raw.hidden=true;rawArea.value='';
  consent.checked=false;results.replaceChildren();evidencePanel.append(results);facts.replaceChildren(node('h4','分析結果'),node('p','対象を選び、表示または分析方法を押すと、ここに結果が出ます。'));practiceCards.replaceChildren();
  budgetStatus.textContent='送信していません。';
  practiceAdvice.textContent='相手・試合を集計すると、ここに練習への入口が出ます。';
  jumpPractice.hidden=true;eventAnalysisStatus.textContent=message;paintButtons();
 }
 eventSelect.addEventListener('change',()=>{
  eventConsultation.syncScope();
  if(picking()){paintDestinations(selectedEvent());return;}
  dropPrepared('対象大会を変更しました。必要なときに集計してください。');
 });
 mode.addEventListener('change',()=>{
  picker.hidden=!picking();review.hidden=picking();
  if(!picking()){notice.after(connect);readRecords.textContent='保存した相手・試合から選ぶ（大会不要）';}
  dropPrepared('集計範囲を変更しました。');
  if(picking()&&!savedRecords.length)void loadRecords();
 });
 who.addEventListener('change',()=>{eventConsultation.syncScope();if(mode.value==='opponent')dropPrepared('集計する相手を変更しました。');});
 consent.addEventListener('change',paintButtons);
 const numeric=n=>Number.isFinite(n)?String(n):'未記録';
 function eventTable(title,columns,rows){
  const t=node('table',null,'event-table'),head=node('thead'),tr=node('tr'),body=node('tbody');
  t.append(node('caption',title),head,body);head.append(tr);
  for(const label of columns){const th=node('th',label);th.scope='col';tr.append(th);}
  for(const values of rows){const row=node('tr');const th=node('th',values[0]);th.scope='row';row.append(th);for(const value of values.slice(1))row.append(node('td',value));body.append(row);}
  return t;
 }
 const outcomeText=(s={})=>numeric(s.wins)+'勝 '+numeric(s.losses)+'敗 '+numeric(s.draws)+'分';
 const resultLabel=value=>({win:'W 勝ち',loss:'L 負け',draw:'引分'})[value]||'勝敗不明';
 function resultBar(rows){
  const bar=node('div'),line=node('div');
  Object.assign(line.style,{display:'flex',height:'9px',borderRadius:'5px',overflow:'hidden'});
  line.setAttribute('aria-hidden','true');
  const labels=[];
  for(const [value,color] of [['win','#54d6ad'],['loss','#fc897c'],['draw','#ecc86b'],[null,'#92a4c1']]){
   const n=rows.filter(m=>m.outcome===value).length;
   const segment=node('span');segment.style.flex=String(n);segment.style.background=color;
   line.append(segment);labels.push(resultLabel(value)+' '+n);
  }
  bar.append(line,node('p',labels.join(' ｜ '),'note'));return bar;
 }
 const rateNotice='大会記録の操作が集中しています（HTTP 429）。利用枠は1分間に18回のペースで回復します。時間をおいてもう一度操作してください。自動再送はしません。';
 function materialCaption(m){
  if(m.kind==='roles')return '選出の仮説と振り返り';
  if(m.kind==='practice')return kinds.practice;
  if(m.kind==='video')return '動画メモ '+m.label+(m.seconds==null?'':'（'+m.seconds+'秒）');
  if(m.kind==='party')return 'パーティの控え '+rosterCaption({slots:m.own});
  return '分析の控え '+m.games+'試合・'+outcomeText(m);
 }
 function paintMaterialChoice(){
  const kind=sourceKind.value,existing=!!sourceSelect.value;
  videoLabel.hidden=timeLabel.hidden=existing||kind!=='video';
  saveMaterial.textContent=existing?'この資料を紐づける':'保存して紐づける';
  readPractice.hidden=kind!=='practice';sourceSelect.disabled=kind==='practice'&&practiceLoading;
  if(kind==='practice'){
   materialHint.textContent=(practiceChoiceStatus?practiceChoiceStatus+' ':'')+'試合を1件選んで紐づけます。再現するのは保存したアプリ内練習で、実戦そのものではありません。';
   paintButtons();return;
  }
  const selected=materials.find(m=>m.id===sourceSelect.value);
  materialHint.textContent=selected?materialCaption(selected):{
   video:'録画の目印だけを手入力します。動画は取得・送信しません。',
   party:'構築中の自分の6体と技を固定します。実際の選出は未確認です。',
   analysis:'選択した試合を集計してから、今回の匿名分析を保存できます。'
  }[kind];
  paintButtons();
 }
 function paintMaterials(wanted=sourceSelect.value){
  if(sourceKind.value==='practice'){
   sourceSelect.replaceChildren(new Option('保存した局面を選択',''));
   if(practiceLoaded)for(const [i,row] of practiceChoices.entries()){
    const date=Number.isInteger(row.saved_at)?new Date(row.saved_at*1000).toLocaleString():'';
    sourceSelect.append(new Option('練習局面 '+(i+1)+(date?' ｜ '+date:''),row.battle_id));
   }
   if(practiceChoices.some(row=>row.battle_id===wanted))sourceSelect.value=wanted;
   paintMaterialChoice();return;
  }
  sourceSelect.replaceChildren(new Option('新しい資料を登録',''));
  materials.forEach((m,i)=>{if(m.kind===sourceKind.value)sourceSelect.append(new Option((i+1)+'. '+materialCaption(m),m.id));});
  if(materials.some(m=>m.kind===sourceKind.value&&m.id===wanted))sourceSelect.value=wanted;
  paintMaterialChoice();
 }
 readPractice.onclick=async()=>{
  if(practiceLoading)return;
  const credential=registryKey(),version=++practiceLoadVersion;
  const current=()=>scopeValid(credential)&&version===practiceLoadVersion;
  practiceLoading=true;practiceChoiceStatus='読み込み中…';paintMaterialChoice();
  try{
   const data=await request('list-practice-positions',{},credential);
   if(!current())return;
   practiceChoices=Array.isArray(data.positions)?data.positions.filter(row=>row?.kind==='native'&&typeof row.battle_id==='string'):[];
   practiceLoaded=true;practiceChoiceStatus=practiceChoices.length?'':'保存した練習局面がありません。';
  }catch(e){if(current()){
   if([401,403].includes(e.status)){recordError(e);return;}
   practiceLoaded=false;practiceChoices=[];
   practiceChoiceStatus=e.status===429?rateNotice:'保存局面を読み込めません。元の試合記録は変更していません。';
  }}finally{if(current()){practiceLoading=false;paintMaterials('');}}
 };
 sourceKind.onchange=()=>paintMaterials('');sourceSelect.onchange=paintMaterialChoice;
 videoName.oninput=videoTime.oninput=()=>{videoNonce='';};
 saveMaterial.onclick=()=>{
  const kind=sourceKind.value;
  let material;
  if(kind==='practice'){
   if(practiceLoading||selectedRefs.size!==1||!practiceChoices.some(row=>row.battle_id===sourceSelect.value))return;
   material={battle_id:sourceSelect.value};
  }else if(sourceSelect.value)material={id:sourceSelect.value};
  else if(kind==='video'){
   if(!videoName.value.trim()||!videoTime.validity.valid){recordStatus.textContent='動画の呼び名と開始秒を確認してください。';return;}
   videoNonce||=crypto.randomUUID().replaceAll('-','');
   material={label:videoName.value.trim(),seconds:videoTime.value===''?null:videoTime.valueAsNumber,nonce:videoNonce};
  }else if(kind==='party'){
   const {own}=wholePlan();
   if(!own.every(Boolean)){recordStatus.textContent='構築で自分の6体を指定してください。';return;}
   material={own};
  }else{
   if(!prepared||!eqPlan(prepared.stamp)){recordStatus.textContent='先に「試合の概要を見る」または分析方法を選んでください。';return;}
   material={own:wholePlan().own,digest:prepared.payload.digest};
  }
  void linkSelection(null,{kind,material});
 };
 detachMaterial.onclick=()=>void linkSelection(null,{kind:sourceKind.value,material:null});
 function paintDestinations(wanted){
  destination.replaceChildren(new Option('大会を選択',''));
  for(const option of eventSelect.options)if(option.value)destination.append(new Option(option.text,option.value));
  destination.value=wanted||'';paintButtons();
 }
 function clearRecordScope(keepRecording=false){
  recordingAttempt++;
  if(recordingPicker.open&&!keepRecording)recordingPicker.close();
  sceneViewer.reset();
  recordingMatches.replaceChildren();
  showVideo.reset?.();
  showVideo(null);
  recordVersion++;recordWorking=false;savedRecords=[];selectedRefs.clear();recordRosters.clear();
  recordOffset=0;recordMore=false;recordEvents.clear();knownRecordPeople.clear();
  recordEvent.options.length=2;recordEvent.value='all';recordOpponent.options.length=1;recordOpponent.value='';
  destination.replaceChildren();recordList.replaceChildren();recordStatus.textContent='';more.hidden=true;
  practiceLoadVersion++;practiceChoices=[];practiceLoaded=practiceLoading=false;practiceChoiceStatus='';
  materials=[];videoName.value=videoTime.value=videoNonce='';sourceSelect.replaceChildren();materialHint.textContent='';
  dropPrepared();
 }
 function recordError(e,writing=false){
  if([401,403].includes(e?.status)){
   if(recordingPicker.open){
    hideRegistryScope(true);
    showRecordingConnect('大会記録の接続キーを確認できません。入力して接続し直してください。');
    return;
   }
   hideRegistryScope();connect.hidden=false;connectKey.value='';
   recordStatus.textContent='再接続すると試合一覧だけを復元します。変更・分析・練習は再実行しません。';
   if(picking()){recordStatus.after(connect);go(connectKey);}
   else{notice.after(connect);notice.textContent='大会記録を復元するには再接続してください。';}
   return;
  }
  if(e?.status===429){recordStatus.textContent=rateNotice;return;}
  if(e?.code==='source_review_required'){
   dropPrepared();recordStatus.textContent='出典の再確認が必要です。試合を再読込し、録画の有無・紐づけ・時刻・登場順・勝敗を確認してください。';return;
  }
  if([404,409].includes(e?.status)){
   dropPrepared();recordStatus.textContent='選んだ試合または大会に変更があります。「保存した相手・試合を再読込」で現在の状態を確認してください。';return;
  }
  recordStatus.textContent=writing?'紐づけの変更結果は未確認です。選択を残しました。再読込で確認できます。自動再送はしません。':
   '試合を読み込めませんでした。接続を確認し、保存した相手・試合を読み直してください。';
 }
 let matchReview=null, reviewInputs=null;
 function closeMatchReview(){
  matchReview?.close();
  matchReview?.remove();
  matchReview=reviewInputs=null;
 }
 async function practiceReviewedMatch(packet,chosen,switching,status,current,credential){
    const state=JSON.stringify([wholePlan().own,cpStamp()]);
    const still=()=>scopeValid(credential)&&state===JSON.stringify([wholePlan().own,cpStamp()]);
    const observation=chosen.observation;
    if(switching&&(!observation||observation.lead==null||observation.bench.some(x=>x==null))){
     status.textContent='相手の先発・控えが未確定です。6→3の練習では別の想定を選べます。';return;
    }
    try{
     await request('read-match-review',{ref:chosen.ref},credential);
     if(!current()||!still())return;
     if(!moveKnown(packet.slots)){
      status.textContent='登録した相手の技構成に未記録があります。編成を確認してください。';return;
     }
     const fields=r=>({species:r.species,fast:r.fast,charged1:r.charged1,charged2:r.charged2});
     const observed=observation?.lead!=null&&observation.bench.every(x=>x!=null)
      ?[observation.lead,...observation.bench].map(i=>packet.slots[i].species):null;
     clearRegistered();
     registered={identity:packet.roster_id,privateAlias:packet.name,opponent:packet.slots.map(fields),
      spectatorOpponent:aiSpectatorRosterSnapshot(packet.slots),
      spectatorStillCurrent:()=>{const latest=recordRosters.get(packet.roster_id);return !latest||aiSpectatorRosterStamp(latest.slots)===aiSpectatorRosterStamp(packet.slots);},
      rehearsalStillCurrent:still,recordSnapshot:true,history:'',outcomes:[],
      reviewedMatch:{verify:()=>request('read-match-review',{ref:chosen.ref},credential),title:chosen.game?chosen.game+'戦目':'セット未確定の試合',observed,switching}};
     $('tourAnalysisSource').textContent=registered.reviewedMatch.title+'の相手で選出を練習します。';
     $('tourClearAnalysis').hidden=false;$('tourLegacyHistory').hidden=true;
     if(openRegisteredSelectionPractice(registered)){closeMatchReview();go($('practicePick'));}
     else status.textContent='自分の6体と計算状態を確認してください。';
    }catch(e){
     if(current())status.textContent=e.status===409?'試合が更新されています。一覧を再読み込みしてください。':
      '選出練習を開けませんでした。接続とパーティを確認してください。';
    }
 }
 async function practiceConsultationMatch(ref,status,valid,credential){
  const current=()=>valid()&&scopeValid(credential);
  const packet=await request('read-match-review',{ref},credential);
  const chosen=packet.matches.find(match=>match.ref===ref);
  if(!chosen)throw Object.assign(Error(),{status:409,code:'stale_consultation'});
  if(current())await practiceReviewedMatch(packet,chosen,false,status,current,credential);
 }
 function openMatchReview(ref,trigger,compareRoles=false){
  closeMatchReview();
  const credential=registryKey(), focus=trigger||document.activeElement;
  const host=node('dialog',null,'tour-match-review');
  host.setAttribute('aria-label','大会の振り返り');
  matchReview=host;
  root.append(host);
  host.addEventListener('cancel',e=>{e.preventDefault();closeMatchReview();go(focus?.isConnected?focus:readRecords);});
  host.showModal();
  const current=()=>matchReview===host&&scopeValid(credential);
  reviewInputs=mountTournamentMatchReview(host,{
   ref,current,compareRoles,request:(op,args)=>request(op,args,credential),
   own:()=>wholePlan().own,builds:cpOwn,rule:cpRule,practiceLinks:practiceLinksAvailable,
   close:()=>{closeMatchReview();go(focus?.isConnected?focus:readRecords);},
   consultationInvalidated:prior=>{
    consultationRoleSources.delete(prior);
    eventConsultation.syncScope(true);
   },
   rolesSaved:(prior,data)=>{
    applyRecordLinks([prior],data,{kind:'roles'});
    dropPrepared();
    paintRecords();
   },
   corrected:(prior,match,packet)=>{
    const o=match.observation;
    const previous=savedRecords.find(row=>row.ref===prior);
    if(previous){
     Object.assign(previous,{ref:match.ref,outcome:o.outcome,lead:o.lead,picks:o.observed_picks||o.bench});
     if(selectedRefs.delete(prior))selectedRefs.add(match.ref);
    }
    // The event timeline can edit a match without the record picker loaded.
    if(roster()?.id===packet.roster_id){
     const existing=sets.find(s=>s.id===packet.series_id)?.games.find(g=>g.game===match.game);
     if(existing){Object.assign(existing,o);paintGame();}
    }
    dropPrepared();
    paintRecords();
   },
   consultationDrafts,
   consultationRoleSource:(ref,read)=>consultationRoleSources.set(ref,read),
   consultationPractice:(ref,status,valid)=>practiceConsultationMatch(ref,status,valid,credential),
   practice:(packet,chosen,switching,status)=>practiceReviewedMatch(packet,chosen,switching,status,current,credential),
  });
 }
 function paintRecords(){
  const scroll=recordList.scrollTop,people=new Map(),sets=new Map();
  recordList.replaceChildren();
  for(const r of savedRecords){
   const id=recordRosters.get(r.roster_id)?.opponent_id||r.roster_id;
   if(!people.has(id))people.set(id,[]);
   people.get(id).push(r);
   if(r.series_id&&!sets.has(r.series_id))sets.set(r.series_id,sets.size+1);
  }
  const checkbox=(title,host)=>{
   const label=node('label'),input=node('input');input.type='checkbox';
   Object.assign(label.style,{display:'flex',alignItems:'center',gap:'8px',minHeight:'44px'});
   input.style.flex='none';label.append(input,node('span',title));host.append(label);return input;
  };
  const toggle=(row,yes)=>yes?selectedRefs.add(row.ref):selectedRefs.delete(row.ref);
  for(const rows of people.values()){
   const card=node('article'),first=recordRosters.get(rows[0].roster_id);
   card.style.borderTop='1px solid #657487';
   const dates=[...new Set(rows.map(recordEventText))].join('、');
   const nameLabel=first?.name||'相手名未記録';
   const sameName=[...people.values()].filter(list=>recordRosters.get(list[0].roster_id)?.name===nameLabel).length>1;
   const master=checkbox(nameLabel+(sameName?' ｜ '+recordEventText(rows[0])+' ｜ '+rosterDisplay(first):'')+'（'+rows.length+'試合）をまとめて選択',card);
   card.append(node('p',dates,'note'));
   const versions=new Map(),checks=[];
   for(const row of rows){
    const identity=displayGroupKey(recordRosters.get(row.roster_id),row.roster_id);
    if(!versions.has(identity))versions.set(identity,[]);
    versions.get(identity).push(row);
   }
   const sync=()=>{
    const n=rows.filter(r=>selectedRefs.has(r.ref)).length;
    master.checked=n===rows.length;master.indeterminate=n>0&&n<rows.length;
    checks.forEach(([box,row])=>box.checked=selectedRefs.has(row.ref));
   };
   const changed=()=>{sync();recordStatus.textContent='';dropPrepared();};
   master.disabled=recordWorking||eventWorking||cpWorking;
   master.onchange=()=>{
    if(master.checked&&recordMore&&first?.opponent_id){sync();void loadRecords(false,'',true,first.opponent_id);return;}
    rows.forEach(r=>toggle(r,master.checked));changed();
   };
   for(const sameRoster of versions.values()){
    const version=recordRosters.get(sameRoster[0].roster_id),detail=node('details');
    const contexts=[...new Set(sameRoster.map(recordEventText))].join('、');
    detail.append(node('summary','編成と個別試合（'+sameRoster.length+'試合）'+(versions.size>1?' ｜ '+rosterDisplay(version)+' ｜ '+contexts:'')));
    if(version?.slots?.length===6)detail.append(node('p',rosterCaption(version)));
    card.append(detail);
    for(const row of sameRoster){
     const ev=recordEventText(row),original=recordRosters.get(row.roster_id);
     const position=row.series_id?(row.set_number?'セット '+row.set_number:'セット番号不明・表示順 '+sets.get(row.series_id))+' 第'+row.game+'試合':'セット未確定';
     const species=i=>display(original?.slots?.[i]?.species);
     const lead=row.lead==null?'先発不明':'先発 '+species(row.lead);
     const picks=row.picks.filter(i=>i!=null).map(species).join('・');
     const linked=Object.keys(row.materials||{}).map(k=>k==='roles'?'選出の振り返り':k==='bo3'?'BO3記録':kinds[k]).join('・');
     const title=[resultLabel(row.outcome),ev,row.played_on,row.round_label,position,lead,picks,linked,row.unverified?'未照合':''].filter(Boolean).join(' ｜ ');
     const line=node('div',null,'tour-record-review-entry');
     detail.append(line);
     const box=checkbox(title,line);checks.push([box,row]);
     const reviewButton=node('button','振り返りを開く');
     reviewButton.type='button';
     reviewButton.setAttribute('aria-label',position+'の振り返りを開く');
     reviewButton.onclick=()=>openMatchReview(row.ref,reviewButton);
     const videoButton=node('button',row.video_saved?'保存済みの録画分析を開く':'録画を分析する');
     videoButton.type='button';videoButton.dataset.videoRef=row.ref;
     videoButton.onclick=()=>openRecording(row);
     line.append(reviewButton,videoButton);
     box.disabled=recordWorking||eventWorking||cpWorking;box.onchange=()=>{toggle(row,box.checked);changed();};
    }
   }
   sync();recordList.append(card);
  }
  recordList.scrollTop=scroll;paintButtons();
 }
 async function loadRecords(append=false,entered='',everything=false,personId=null,accept=()=>true,afterSwitch=()=>{}){
  if(everything&&(!picking()||eventWorking||cpWorking))return;
  if(recordWorking)return;
  let credential=registryKey();
  let version=++recordVersion;
  const switching=!!entered&&entered!==credential;
  const current=()=>scopeValid(credential)&&recordVersion===version;
  recordWorking=true;recordStatus.textContent='保存した試合を読み込み中…';paintButtons();
  try{
   const data=await request('list-records',{video_status:true,...(switching?{}:listScope()),...(personId?{opponent_id:personId}:{}),offset:append?recordOffset:0,page_size:everything?256:48},entered||credential);
   if(!current()||!accept())return;
   if(!Array.isArray(data.records)||!Array.isArray(data.rosters))throw Error();
   if(entered){
    if(switching){
     adoptRegistryKey(entered);
     credential=entered;version=++recordVersion;recordWorking=true;afterSwitch();
    }
    connect.hidden=true;notice.after(connect);
    notice.textContent='接続しました。登録済みの相手は必要に応じて読み込めます。';
   }
   for(const ev of data.events){
    const label=ev.name+'｜'+(ev.date||'開催日未記録');addEvent(ev.event_id,label);recordEvents.set(ev.event_id,label);
    if(![...recordEvent.options].some(x=>x.value==='event:'+ev.event_id))recordEvent.append(new Option(label,'event:'+ev.event_id));
   }
   if(everything&&(data.more||personId&&new Set([...selectedRefs,...data.records.map(row=>row.ref)]).size>256)){
    recordStatus.textContent='この範囲は256試合を超えます。全選択していません。大会や相手で絞るか、試合を個別に選んでください。';return;
   }
   bo3.clear();
   if(!append&&!personId)recordRosters.clear();
   for(const r of data.rosters){
    recordRosters.set(r.roster_id,r);
    if(!knownRecordPeople.has(r.opponent_id)){
     knownRecordPeople.set(r.opponent_id,r);
     const first=data.records.find(row=>row.roster_id===r.roster_id);
     const context=first?recordEventText(first):'大会・開催日未記録';
     recordOpponent.append(new Option(r.name+' ｜ '+context+' ｜ '+rosterDisplay(r),r.opponent_id));
    }
   }
   const old=[...selectedRefs];
   savedRecords=append||personId?[...new Map([...savedRecords,...data.records].map(row=>[row.record_id,row])).values()]:data.records;
   const known=new Set(savedRecords.map(r=>r.ref));
   for(const ref of old)if(!known.has(ref))selectedRefs.delete(ref);
   if(everything){
    if(!personId)selectedRefs.clear();
    for(const row of data.records)selectedRefs.add(row.ref);
    for(const ref of [...selectedRefs])if(!known.has(ref))selectedRefs.delete(ref);
    dropPrepared();
   }else if(selectedRefs.size!==old.length)dropPrepared('変更された試合や未読の試合は選択から外しました。');
   materials=data.materials||[];paintMaterials();
   if(!personId){recordMore=data.more===true;recordOffset=(append?recordOffset:0)+data.records.length;}
   paintDestinations(destination.value||selectedEvent());paintRecords();
   readRecords.textContent='保存した相手・試合を再読込';
   recordStatus.textContent=!savedRecords.length?'保存された試合はまだありません。「選出と勝敗を記録」から登録できます。':
    everything?(personId?'この相手の全'+data.records.length+'試合を選びました。':'この範囲の全'+selectedRefs.size+'試合を選びました。'):
     data.more?'続きの試合があります。「すべて選択」は表示中だけでなく、この範囲の全試合を確認します。':entered?'保存した試合を復元しました。':'';
   if(entered&&picking()&&!recordingPicker.open)go(readRecords);
   return true;
  }catch(e){if(current()&&accept()){
   recordError(e);
   if(entered&&[401,403].includes(e.status))recordStatus.textContent='接続キーを確認できません。もう一度入力してください。';
  }}
  finally{if(current()){recordWorking=false;paintButtons();}}
 }
 function applyRecordLinks(refs,data,source,event_id){
  bo3.clear();
  const updated=new Map(refs.map((ref,i)=>[ref,data.refs[i]]));
  for(const [prior,next] of updated){
   if(prior===next)continue;
   consultationRoleSources.delete(prior);
   if(selectedRefs.delete(prior))selectedRefs.add(next);
  }
  for(const row of savedRecords){
   const next=updated.get(row.ref);if(!next)continue;
   row.ref=next;
   if(!source)row.event_id=event_id;
   else if(data.material_id)row.materials[source.kind]=data.material_id;
   else delete row.materials[source.kind];
  }
  eventConsultation.syncScope();
  if(source){
   materials=data.materials;
   if(source.material?.nonce===videoNonce)videoName.value=videoTime.value=videoNonce='';
   paintMaterials(sourceKind.value===source.kind?data.material_id:sourceSelect.value);
  }
 }
 async function linkSelection(event_id,source=null,only=null){
  if(recordWorking||(!only&&!selectedRefs.size))return;
  const credential=registryKey(),version=++recordVersion,refs=only?[only]:[...selectedRefs];
  const current=()=>scopeValid(credential)&&recordVersion===version;
  recordWorking=true;recordStatus.textContent='紐づけを更新中…';paintButtons();
  try{
   const data=source?await request('link-record-material',{refs,...source},credential):
    await request('link-records',{refs,event_id},credential);
   if(!current())return;
   if(data.errors?.length){recordStatus.textContent='資料の内容を確認してください。';return;}
   if(data.refs?.length!==refs.length||new Set(data.refs).size!==refs.length)throw Error();
   applyRecordLinks(refs,data,source,event_id);
   if(only){
    paintRecords();
    dropPrepared();
    const refreshed=await evaluateSelection(true);
    const active=refreshed?.payload.timeline.find(t=>t.ref===data.refs[0]);
    if(active)refreshed.drills.get(active.match_id)?.roles();
    recordStatus.textContent=(source.material?'選出の振り返りを保存しました。':'この試合の選出の振り返りを削除しました。')+'元の試合は変更していません。';
    return;
   }
   if((prepared&&!eqPlan(prepared.stamp))||!picking())dropPrepared();
   const result=source?(kinds[source.kind]+(data.material_id?'を設定しました。':'を解除しました。')):
    (event_id?'大会を設定しました。':'紐づけを解除しました。');
   paintRecords();recordStatus.textContent=refs.length+'試合の'+result+'元の記録は変わりません。';
  }catch(e){if(current()){
   if(source?.kind==='practice'&&[400,404,422,503].includes(e.status))
    recordStatus.textContent='保存局面を照合できませんでした。版が違う局面・未保存の局面は紐づけできません。元の試合記録は変更していません。';
   else if(source&&e.status===400)recordStatus.textContent='資料名・開始秒・自分の6体と技を確認してください。URLは登録できません。';
   else recordError(e,true);
  }}
  finally{if(current()){recordWorking=false;paintButtons();}}
 }
 function enterRecordPicker(){
  batch.dataset.workflowActive='1';
  if(!picking()){mode.value='records';picker.hidden=false;review.hidden=true;dropPrepared();}
 }
 function openRecording(row,note){
  if(recordWorking||eventWorking||cpWorking)return;
  selectedRefs.clear();selectedRefs.add(row.ref);recordStatus.textContent='';dropPrepared();paintRecords();
  showVideo.open?.(note);
 }
 function recordingFailure(message){
  recordingMatches.replaceChildren();
  recordingConnect.hidden=true;
  recordingMore.hidden=recordingAll.hidden=recordingAdd.hidden=true;
  recordingStatus.textContent=message;
  recordingRetry.hidden=false;
 }
 function showRecordingConnect(message){
  recordingFailure(message);
  recordingRetry.hidden=true;recordingConnect.hidden=false;recordingKey.value='';
  recordingKey.focus();
 }
 function sceneAuthenticationRejected(credential){
  if(credential&&credential===registryKey()){
   rejectedRegistryKey=credential;
   scopeKey='';
   resetRegistryIdentity(true,true);
   forgetRegistrySelection();
   connect.hidden=false;
   notice.textContent='大会記録を復元するには再接続してください。';
  }
  retrySceneHash=location.hash;
  showRecordingConnect('大会記録の接続キーを確認できません。入力して接続し直してください。');
 }
 function recordingAppUnconfirmed(){
  recordingWaitingForApp=true;
  recordingFailure('アプリの接続を確認できません。「閉じる」で接続画面に戻れます。');
  recordingRetry.hidden=true;
 }
 function recordingConnectionChanged(){
  recordingWaitingForApp=false;
  if(registryKey())recordingFailure(sceneDialog?'接続が切り替わりました。同じ場面を再読込してください。':
   '接続が切り替わりました。試合一覧を再読込してください。');
  else showRecordingConnect('大会記録の接続キーを入力してください。');
 }
 function paintRecordingPicker(confirmed){
  recordingMatches.replaceChildren();
  for(const row of savedRecords){
   const roster=recordRosters.get(row.roster_id);
   const detail=[roster?.name,recordEventText(row),row.played_on,row.set_number?'セット '+row.set_number:'',
    row.game?'第'+row.game+'試合':'',resultLabel(row.outcome)].filter(Boolean).join(' ｜ ');
   const button=node('button',detail+(row.video_saved?' ｜ 録画分析あり':''));
   button.type='button';
   button.onclick=()=>{
    if(!confirmed()||recordWorking||eventWorking||cpWorking){
     recordingFailure('試合一覧の状態が変わりました。再読込して確認してください。');
     return;
    }
    recordingPicker.close();tab('selection');enterRecordPicker();openRecording(row);
   };
   recordingMatches.append(button);
  }
  recordingStatus.textContent=savedRecords.length?'録画を紐づける試合を1つ選んでください。':
   recordStatus.textContent;
  recordingMore.hidden=!recordMore;
  recordingAll.hidden=recordEvent.value==='all'&&!recordOpponent.value;
  recordingAdd.hidden=!!savedRecords.length||!recordingAll.hidden||
   !recordStatus.textContent.startsWith('保存された試合はまだありません');
 }
 async function readForRecording(append=false,entered=''){
  recordingRetry.textContent='試合一覧を再読込';
  let attempt=++recordingAttempt;
  const open=()=>recordingPicker.open&&attempt===recordingAttempt;
  recordingMatches.replaceChildren();
  recordingMore.hidden=recordingAll.hidden=recordingAdd.hidden=recordingRetry.hidden=recordingConnect.hidden=true;
  if(!scopeValid(registryKey())){recordingAppUnconfirmed();return;}
  if(!registryKey()&&!entered){
   showRecordingConnect('保存済みの試合を見るには、大会記録の接続キーを入力してください。');
   return;
  }
  if(recordWorking||eventWorking||cpWorking){
   recordingFailure('別の試合処理が進行中です。終わってから試合一覧を再読込してください。');
   return;
  }
  recordingStatus.textContent='保存した試合を読み込み中…';
  let credential=registryKey();
  let scope=JSON.stringify(listScope()),version=recordVersion+1;
  const confirmed=()=>open()&&scopeValid(credential)&&version===recordVersion&&scope===JSON.stringify(listScope());
  const ok=await loadRecords(append,entered,false,null,open,()=>{
   attempt=recordingAttempt;credential=registryKey();scope=JSON.stringify(listScope());version=recordVersion;
  });
  if(ok&&entered)credential=entered;
  if(!open())return;
  if(!confirmed()){
   recordingFailure('試合一覧の条件が変わりました。再読込して確認してください。');
   return;
  }
  if(!ok){
   recordingFailure(recordStatus.textContent||'試合一覧を読み込めませんでした。再読込してください。');
   return;
  }
  paintRecordingPicker(confirmed);
 }
 async function openSceneLink(force=false,entered=''){
  const hash=location.hash;
  if(!hash.startsWith('#scene=')||(!force&&hash===openedSceneHash)||!scopeValid(scopeKey)||
     (recordingPicker.open&&(!force||!sceneDialog)))return false;
  openedSceneHash=hash;retrySceneHash='';
  let attempt=++recordingAttempt;
  let credential=scopeKey;
  const current=()=>recordingPicker.open&&attempt===recordingAttempt&&scopeValid(credential)&&location.hash===hash;
  recordingMatches.replaceChildren();sceneViewer.reset();
  recordingMore.hidden=recordingAll.hidden=recordingAdd.hidden=recordingRetry.hidden=recordingConnect.hidden=true;
  recordingRetry.textContent='同じ場面を再読込';
  sceneDialog=true;if(!recordingPicker.open)recordingPicker.showModal();
  const unavailable='この場面のリンクは開けません。';
  const match=/^#scene=([0-9a-f]{32})$/.exec(hash);
  if(!match){recordingStatus.textContent=unavailable;return true;}
  retrySceneHash=hash;
  if(!credential&&!entered){
   showRecordingConnect('保存した場面を見るには、大会記録の接続キーを入力してください。');return true;
  }
  const read=async()=>{
   try{return await request('read-video-scene',{id:match[1]},credential);}
   catch(e){
    if(current()&&[401,403].includes(e.status))sceneAuthenticationRejected(credential);
    throw e;
   }
  };
  recordingStatus.textContent='保存した場面を照合中…';
  try{
   const data=await request('read-video-scene',{id:match[1]},entered||credential);
   if(!current())return true;
   if(!data.asset)throw Error();
   if(entered){
    adoptRegistryKey(entered);
    credential=entered;attempt=recordingAttempt;connect.hidden=true;
   }
   retrySceneHash='';
   recordingStatus.textContent='';
   sceneViewer.show(data,read,current);
  }catch(e){
   if(!current())return true;
   if([401,403].includes(e.status)){
    sceneAuthenticationRejected(entered||credential);
   }else if([400,404,409].includes(e.status)){
    retrySceneHash='';
    recordingStatus.textContent=unavailable;
   }else{
    recordingFailure('場面を読み込めませんでした。同じ場面を再読込してください。');
   }
  }
  return true;
 }
 recordingConnect.onsubmit=e=>{
  e.preventDefault();
  const entered=recordingKey.value.trim();
  recordingKey.value='';
  if(!entered||!recordingPicker.open)return;
  if(sceneDialog)void openSceneLink(true,entered);
  else void readForRecording(false,entered);
 };
 recordingEntry.onclick=async()=>{
  if(recordingPicker.open)return;
  if(await openSceneLink(retrySceneHash===location.hash)||recordingPicker.open)return;
  sceneDialog=false;sceneViewer.reset();
  recordingMatches.replaceChildren();recordingPicker.showModal();
  void readForRecording();
 };
 recordingRetry.onclick=()=>sceneDialog?void openSceneLink(true):void readForRecording();
 recordingMore.onclick=()=>void readForRecording(true);
 recordingAll.onclick=()=>{
  recordEvent.value='all';recordOpponent.value='';void readForRecording();
 };
 readRecords.onclick=()=>{enterRecordPicker();void loadRecords();};
 jumpAnalysis.onclick=()=>{
  if(selectedEvent()){
   const value='event:'+selectedEvent();
   if(![...recordEvent.options].some(o=>o.value===value))recordEvent.append(new Option(eventSelect.selectedOptions[0].text,value));
   if(!picking()||recordEvent.value!==value||recordOpponent.value){
    selectedRefs.clear();dropPrepared();recordEvent.value=value;recordOpponent.value='';
   }
  }
  readRecords.click();go($('tourStepAnalysisTitle'));
 };
 more.onclick=()=>void loadRecords(true);
 allRecords.onclick=()=>void loadRecords(false,'',true);
 noneRecords.onclick=()=>{selectedRefs.clear();dropPrepared();paintRecords();};
 for(const control of [recordEvent,recordOpponent])control.onchange=()=>{
  selectedRefs.clear();savedRecords=[];recordRosters.clear();recordMore=false;recordOffset=0;
  dropPrepared('分析対象の範囲を変更しました。');paintRecords();void loadRecords();
 };
 destination.onchange=paintButtons;
 attach.onclick=()=>void linkSelection(destination.value);
 detach.onclick=()=>void linkSelection(null);
 createEvent.onclick=()=>{eventDetails.open=true;go(eventNew);};
 const moveKnown=(rows)=>Array.isArray(rows)&&rows.length===6&&rows.every(x=>!!x?.fast&&!!x?.charged1);
 const resumeGapLabel={data_version_ids:'版ID',turn:'ターン',hp:'HP',energy:'エネルギー',shields:'盾',switch_clock:'交代時計',seed:'乱数',legal_actions:'合法手',events:'行動履歴',owner_scope:'所有者照合'};
 const exactResumeNote=info=>{
  if(info?.eligible)return '';
  const missing=Array.isArray(info?.missing)&&info.missing.length?info.missing:['turn','hp','energy','shields','switch_clock','seed','legal_actions'];
  return 'この局面から練習：未対応（'+missing.map(k=>resumeGapLabel[k]||k).join('・')+'なし・最初から対戦または選出練習のみ）';
 };
 const renderFacts=(payload)=>{
  const snapshot=prepared;
  snapshot.drills=new Map();
  const data=payload.summary||{},groups=Array.isArray(payload.groups)?payload.groups:[],tasks=Array.isArray(payload.practice)?payload.practice:[];
  const scopeLabel=picking()?'選択した試合のみ':(payload.event?.name||'大会記録')+(payload.event?.date?'｜'+payload.event.date:'｜開催日未記録');
  const evidenceStrip=node('p','対象：'+scopeLabel+' ｜ 先発判明 '+numeric(data.lead_known)+'/'+numeric(data.games)+'・3体判明 '+numeric(data.trio_known)+'/'+numeric(data.games)+'・勝敗不明 '+numeric(data.outcome_unknown)+' ｜ 実戦勝率の予測ではない','note tour-evidence-strip');
  facts.replaceChildren(node('p',numeric(data.opponents)+'人・'+numeric(data.roster_versions)+'編成・'+numeric(data.games)+'試合。結果不明 '+numeric(data.outcome_unknown)+'、観測できた先発 '+numeric(data.lead_known)+'。'),evidenceStrip);
  const matches=groups.flatMap(g=>g.matches||[]),timelineIndex=new Map((payload.timeline||[]).map(t=>[t.match_id,t]));
  const visiblePeople=new Map(),canonicalGroups=new Map();
  for(const g of groups){
   const pid=g.opponent_id||g.roster_id;
   if(!visiblePeople.has(pid))visiblePeople.set(pid,[]);
   visiblePeople.get(pid).push(g);
   const tag=displayGroupKey(g,g.roster_id);
   if(!canonicalGroups.has(tag))canonicalGroups.set(tag,[]);
   canonicalGroups.get(tag).push(g);
  }
  if(canonicalGroups.size!==data.roster_versions){
   facts.firstChild.textContent=numeric(data.opponents)+'人・'+canonicalGroups.size+'編成・'+numeric(data.games)+'試合。結果不明 '+numeric(data.outcome_unknown)+'、観測できた先発 '+numeric(data.lead_known)+'。';
  }
  function contextOf(list){
   const dates=[...new Set(list.flatMap(g=>g.matches.map(m=>timelineIndex.get(m.id)?.played_on).filter(Boolean)))];
   const eventDates=picking()?[...new Set(savedRecords.filter(r=>selectedRefs.has(r.ref)&&list.some(g=>g.roster_id===r.roster_id)).map(recordEventText))]:[scopeLabel];
   return [...new Set([...eventDates,...dates])].join('、')||'大会・対戦日未記録';
  }
  const identityOf=list=>(list[0].name||'相手名未記録')+
   ([...visiblePeople.values()].filter(x=>x[0].name===list[0].name).length>1?' ｜ '+contextOf(list)+' ｜ '+rosterDisplay(list[0]):'');
  const titleOf=g=>{
   const person=visiblePeople.get(g.opponent_id||g.roster_id),same=canonicalGroups.get(displayGroupKey(g,g.roster_id));
   const multiple=new Set(person.map(x=>displayGroupKey(x,x.roster_id))).size>1;
   return identityOf(person)+(multiple?' ｜ '+contextOf(same)+' ｜ '+rosterDisplay(g):'');
  };
  const counts=Array.isArray(data.frequencies)?data.frequencies:[];
  const frequency=(seen,known)=>counts.filter(r=>r[known]>0&&r[seen]>0).sort((a,b)=>b[seen]-a[seen]||a.species.localeCompare(b.species));
  const leaders=frequency('lead_seen','lead_known'),picks=frequency('trio_seen','trio_known');
  const intro=node('section');intro.append(node('h4','最初に見ること'));
  const lead=leaders[0];
  intro.append(node('p',lead?'警戒候補（観測）：'+partyDisplay(lead.species)+'の先発 '+lead.lead_seen+'/'+lead.lead_known+'試合。':'警戒候補（観測）：先発を判定できる記録がありません。'),
   node('p',picks.length?'相手の傾向（観測）：'+partyDisplay(picks[0].species)+'の採用 '+picks[0].trio_seen+'/'+picks[0].trio_known+'試合。':'相手の傾向（観測）：選出3体が判明した試合がありません。'),
   node('p',tasks.length?'次の練習：最初の1枠を変え、同じ相手にどんな勝ち筋が残るか比べる。':'次の練習：先発・選出・勝敗が明らかな試合から記録する。'),
   node('p','見えた試合の件数です。意図、交代・シールドの使い方、次回の選出や勝率は断定できません。','note'));
  facts.prepend(intro);
  if(matches.length)facts.append(node('h4','観測 ｜ 自分の試合結果'),resultBar(matches));
  function consecutiveChanges(games){
   const seen=new Map();let total=0,changed=0;
   for(const m of games.filter(m=>m.series&&m.selected?.length===3&&Number.isInteger(m.game)).sort((a,b)=>a.game-b.game)){
    const prior=seen.get(m.series);
    if(prior&&prior.game+1===m.game){
     total++;if(JSON.stringify([...prior.selected].sort())!==JSON.stringify([...m.selected].sort()))changed++;
    }
    seen.set(m.series,m);
   }
   return total?changed+'/'+total:'不明';
  }
  if(groups.length){
   const table=eventTable('相手ごとの観測比較',['相手','試合','自分の結果','前戦から3体変更'],[...visiblePeople.values()].map(gs=>{
    const games=gs.flatMap(g=>g.matches||[]),versions=new Set(gs.map(g=>displayGroupKey(g,g.roster_id))).size;
    return [identityOf(gs)+(versions>1?'（編成'+versions+'版）':''),String(games.length),
     games.length?games.filter(m=>m.outcome==='win').length+'勝 '+games.filter(m=>m.outcome==='loss').length+'敗 '+games.filter(m=>m.outcome==='draw').length+'分':'不明',consecutiveChanges(games)];
   }));
   const wrap=node('div');Object.assign(wrap.style,{overflowX:'auto',maxWidth:'100%'});wrap.tabIndex=0;
   wrap.setAttribute('aria-label','相手ごとの観測比較。横にスクロールできます。');wrap.append(table);facts.append(wrap);
  }
  for(const [entries,seen,known,label] of [[leaders,'lead_seen','lead_known','確認できた相手の先発'],[picks,'trio_seen','trio_known','確認できた相手の選出']]){
   const detail=node('details');detail.append(node('summary',label));
   for(const f of entries.slice(0,6)){
    const num=node('p',partyDisplay(f.species)+' ｜ '+f[seen]+'/'+f[known]+'試合');
    const meter=node('progress');meter.value=f[seen];meter.max=f[known];meter.setAttribute('aria-label',num.textContent);
    detail.append(num,meter);
   }
   if(!entries.length)detail.append(node('p','不明の試合を分母に含めていません。観測した先発・選出はありません。'));
   facts.append(detail);
  }
  const timeline=node('details');timeline.id='tourRecordTimeline';
  timeline.append(node('summary','観測・分析根拠 ｜ 編成と試合のタイムライン'),node('p','控えの順番、技の回数、シールド、交代時刻は記録のない場合は不明です。','note'));
  facts.append(timeline);
  if(data.unassigned)facts.append(node('p','セット・試合番号を特定できない '+numeric(data.unassigned)+'件も、分かっている内容を集計しています。'));
  if(data.unverified)facts.prepend(node('p',(picking()?'選択 '+selectedRefs.size+'件のうち、':'対象のうち、')+'照合できた '+numeric(data.games)+'件だけを集計しました。未照合 '+numeric(data.unverified)+'件は出力に含みません。','note'));
  const missing=Math.max(0,opponents.length-new Set(groups.map(r=>r.opponent_id).filter(Boolean)).size);
  if(mode.value==='event'&&missing)facts.append(node('p','この集計に含まれない登録済み相手：'+missing+'人。他大会・大会未設定・試合未記録の相手を含みます。'));
  if(picking())timeline.before(editRecords);
  practiceAdvice.replaceChildren(node('h4','仮説 ｜ 先発を変えるとどうなるか'));
  const lines=node('ul');
  if(tasks.length){
   for(const task of tasks.slice(0,3)){
    const group=groups.find(g=>g.roster_id===task.roster_id);
    const lead=task.opponent_lead?partyDisplay(task.opponent_lead)+'を先発で見た試合から、初手を1枠だけ変えて比較。':'先発が不明なので、順番を仮定した練習で選出を比較。';
    lines.append(node('li',(group?titleOf(group):'記録した相手')+'：'+lead+' 観測からの練習課題で、実戦の勝ち筋は未確認です。'));
   }
  }else{
   lines.append(node('li','敗戦が保存されていないか、練習対象を確認できません。勝敗と先発・控えの欠落を先に埋めてください。'));
  }
  practiceAdvice.append(lines);jumpPractice.hidden=!tasks.length;
  practiceCards.replaceChildren();
  const tracks=new Map();
  for(const task of tasks){
   const group=groups.find(g=>g.roster_id===task.roster_id);
   if(!group)continue;
   const title=group?titleOf(group):'記録した相手';
   const item=node('article'),context=node('p');
   item.append(node('h4',title),context);
   item.tabIndex=-1;
   const issue=node('p');issue.setAttribute('role','status');item.append(issue);
   const proof=async(snapshot,credential)=>{
    const current=()=>prepared===snapshot&&scopeValid(credential)&&eqPlan(snapshot.stamp);
    try{return current()&&(await preparePlan(JSON.parse(snapshot.stamp),credential)).digest===snapshot.payload.digest&&current();}
    catch(e){
     if(current()&&[401,403].includes(e?.status)){recordError(e);return false;}
     if(e.status===429)throw Error(rateNotice);
     throw e;
    }
   };
   const practice=async()=>{
    const snapshot=prepared,credential=registryKey();
    if(!snapshot||!eqPlan(snapshot.stamp))return;
    const current=()=>prepared===snapshot&&scopeValid(credential)&&eqPlan(snapshot.stamp);
    try{
    if(!await proof(snapshot,credential))throw Error('試合が変わりました。読み直してください。');
     if(!current())return;
     // The verified snapshot already pins this roster. Keep the game editor and
     // its unsaved picks intact, and do not import unrelated games into practice.
     clearRegistered();
     const sample=group.matches.slice(0,64),numbers=new Map();
     const history=sample.map(m=>{
      if(m.series&&!numbers.has(m.series))numbers.set(m.series,numbers.size+1);
      return [numbers.get(m.series)||'?',m.game||'?',m.lead||'?',...m.bench.map(x=>x||'?')].join(',');
     });
     registered={identity:group.roster_id,privateAlias:group.name,opponent:task.opponent_members,
      spectatorOpponent:aiSpectatorRosterSnapshot(group.slots),
      rehearsalStillCurrent:current,recordSnapshot:true,history:history.join('\n'),outcomes:sample.map(m=>m.outcome)};
     $('tourAnalysisSource').textContent=title+'の登録6体と集計中の'+sample.length+'試合を使用します。';
     $('tourClearAnalysis').hidden=false;$('tourLegacyHistory').hidden=true;
     if(openRegisteredSelectionPractice(registered))$('practicePick').scrollIntoView({block:'start'});
     else issue.textContent='選出練習を開けませんでした。自分の6体と計算状態を確認してください。';
    }catch(e){if(current()){
     if([401,403,404,409].includes(e.status))recordError(e);
     else issue.textContent=e.status===429?rateNotice:e.message;
    }}
   };
   if(task.selection_practice_ready===true&&moveKnown(task.opponent_members)){
    const action=makeButton('tourEventPractice'+practiceCards.children.length,title+'の6体で選出を練習');
    action.onclick=async()=>{
     action.disabled=true;try{await practice();}finally{action.disabled=false;}
    };item.append(action);
   }else item.append(node('p','技構成が揃っていないため、この相手の選出練習はまだできません。'));
   const trackKey=displayGroupKey(group,group.roster_id);
   let order=tracks.get(trackKey);
   if(!order){
    const track=node('article');order=node('ol');tracks.set(trackKey,order);
    order.style.paddingInlineStart='1.4em';
    const details=node('details');details.append(node('summary','登録した6体と技'),node('p',rosterCaption(group)));
    track.append(node('strong',title),details,order);timeline.append(track);
   }
   let match=group.matches.find(m=>m.id===task.evidence_id),hypothesis=null;
   const roleHost=node('details');roleHost.className='tour-roles';
   item.append(roleHost);
   const describe=()=>{
    const snapshot=prepared,credential=registryKey(),selected=match;
    const current=()=>prepared===snapshot&&scopeValid(credential)&&eqPlan(snapshot.stamp)&&match===selected;
    const line=timelineIndex.get(match.id);
    mountTournamentRoles(roleHost,{match,group,line,current,cpRule,proof:()=>proof(snapshot,credential),
      save:material=>linkSelection(null,{kind:'roles',material},line.ref)});
    context.textContent='対象の試合 ｜ '+(match.game?'第'+match.game+'試合':'セット未確定')+'・'+resultLabel(match.outcome)+'・先発 '+display(match.lead);};
   describe();
   const open=makeButton('tourOpenWinningLine'+practiceCards.children.length,'観測済みの対戦を開く');
   for(const m of group?.matches||[]){
    const t=payload.timeline?.find(x=>x.match_id===m.id);
    const entry=node('li'),stage=[t?.played_on,t?.round_label,t?.set_number?'セット '+t.set_number:'',
     m.game?'第'+m.game+'試合':'セット未確定'].filter(Boolean).join('・');
    const others=m.selected.filter(x=>x!==m.lead).map(display);
    entry.append(node('strong',stage+' ｜ '+resultLabel(m.outcome)),node('p','先発 '+display(m.lead)+' → '+
     (m.lead?'控え ':m.selected.length===3?'選出（順序不明） ':'確認できた控え ')+(others.join('・')||'不明')));
    const jump=node('button','この試合の検証・練習へ');jump.type='button';
    for(const material of t?.materials||[]){
     if(material.kind==='practice'){
      if(!practiceLinksAvailable){entry.append(node('p','練習局面は紐づけ済みですが、この環境では開けません。','note'));continue;}
      if(typeof material.battle_id==='string'&&/^[A-Za-z0-9][A-Za-z0-9_:.-]{0,79}$/.test(material.battle_id)){
       const resume=node('a','保存した練習局面を開く');
       resume.href='/app/team-battle#'+new URLSearchParams({'saved-practice-positions':'','position':material.battle_id});
       entry.append(node('p','この試合に紐づけたアプリ内練習です。実戦そのものの再現ではありません。','note'),resume);
      }
      continue;
     }
     if(material.kind!=='analysis'){entry.append(node('p',materialCaption(material),'note'));continue;}
     const view=node('details');view.append(node('summary',materialCaption(material)+'を開く'));
     const details=node('div');view.append(details);entry.append(view);
     view.ontoggle=async()=>{
      if(!view.open||view.dataset.loaded||view.dataset.busy)return;
      const credential=registryKey();
      const current=()=>prepared===snapshot&&scopeValid(credential)&&eqPlan(snapshot.stamp)&&view.isConnected;
      if(!current())return;
      view.dataset.busy='true';
      try{
       const {report}=await request('read-record-analysis',{id:material.id},credential);
       if(!current())return;
       const rows=report.observations.matches;
       details.replaceChildren(node('p','保存当時の匿名集計 ｜ 今回の分析とは別の控えです。'),resultBar(rows),
        eventTable('保存時の観測',['試合','相手先発','結果'],rows.map((m,index)=>[String(index+1),display(m.lead),resultLabel(m.outcome)])));
       view.dataset.loaded='true';
      }catch(e){if(current()){
       if([401,403].includes(e.status))recordError(e);
       else details.textContent=e.status===429?rateNotice:'控えを読み込めませんでした。閉じてから開き直してください。';
      }}finally{delete view.dataset.busy;}
     };
    }
    const drill=focus=>{
     if(prepared!==snapshot||!eqPlan(snapshot.stamp))return;
     match=m;hypothesis=focus;describe();go(item);
     if(typeof mountTournamentWinningLine==='function')open.click();
    };
    entry.tabIndex=-1;
    const compare=node('button','この試合の選出理由・3役を比較','tour-compare-roles');
    compare.type='button';
    compare.onclick=()=>{
     if(prepared!==snapshot||!eqPlan(snapshot.stamp))return;
     match=m;hypothesis=null;describe();roleHost.open=true;go(roleHost);
     const previous=item.querySelector('.tour-winning-line');
     if(previous)previous.hidden=true;
    };
    snapshot.drills.set(m.id,{drill,roles:compare.onclick,label:title+'・'+stage+'・'+resultLabel(m.outcome),show:()=>{
     if(prepared===snapshot&&eqPlan(snapshot.stamp)){timeline.open=true;go(entry);}
    }});
    jump.onclick=()=>drill(null);
    const resumeText=exactResumeNote(t?.exact_resume);
    if(resumeText)entry.append(node('p',resumeText,'note'));
    entry.append(jump);
    if(t?.ref){
     const view=node('button','振り返りを開く');view.type='button';
     view.onclick=()=>openMatchReview(t.ref,view);
     entry.append(view);
    }
    entry.append(compare);
    order.append(entry);
   }
   item.append(node('p','この局面から練習できません。途中のHP・エネルギー・盾・交代時計を復元できる正式な記録がありません。選出練習と、仮定を指定した初手からの比較ができます。'));
   if(match&&typeof mountTournamentWinningLine==='function'){
    const host=node('section');host.className='tour-winning-line';host.hidden=true;
    open.onclick=()=>{
     if(!prepared||!eqPlan(prepared.stamp))return;
     const snapshot=prepared,credential=registryKey();
     const current=()=>prepared===snapshot&&scopeValid(credential)&&eqPlan(snapshot.stamp);
     const selected=match;
     host.hidden=false;
     mountTournamentWinningLine(host,{group,match,hypothesis,isCurrent:()=>current()&&match===selected&&host.isConnected,
      verifyEvidence:()=>proof(snapshot,credential),
      snapshotDigest:snapshot.payload.digest,
      timelineEntry:payload.timeline?.find(x=>x.match_id===selected.id)||null,
      ...(task.selection_practice_ready===true?{openRegisteredPractice:practice}:{})});
    };
    item.append(open,host);
   }
   practiceCards.append(item);
  }
 };
 async function evaluateSelection(force=false){
  batch.dataset.workflowActive='1';
  if(!methodHasSelection())return null;
  const plan=wholePlan(),stamp=JSON.stringify(plan),credential=registryKey(),version=++eventRunVersion;
  const cached=prepared?.stamp===stamp?prepared:null;
  if(cached&&!force)return cached;
  eventAnalysisStatus.textContent='保存済みの編成と試合を集計中… 外部への送信はまだ行っていません。';
  try{
   const payload=await preparePlan(plan,credential);
   if(version!==eventRunVersion||!scopeValid(credential)||!eqPlan(stamp))return null;
   if(typeof payload?.digest!=='string'||typeof payload.report!=='object'||!payload.report)throw Error('大会の集計を確認できませんでした。');
   if(registered?.recordSnapshot)clearRegistered();
   prepared={payload,stamp};clearCp();rawArea.value=JSON.stringify(payload.report,null,2);raw.hidden=cpPanel.hidden=false;
   renderFacts(payload);
   eventAnalysisStatus.textContent='登録された試合の観測です。実戦勝率の予測ではありません。';
   budgetStatus.textContent=payload.vertex_eligible===true?'送信していません。':'照合できない記録またはデータ上限のためVertexには送信できません。APIなし出力は利用できます。';
   return prepared;
  }catch(e){if(version===eventRunVersion&&scopeValid(credential)){
   if(plan.refs&&[401,403,404,409].includes(e?.status))recordError(e);
   else if([401,403].includes(e?.status)){dropPrepared('大会分析の接続を確認できません。既存の集計の表示を閉じました。');}
   else eventAnalysisStatus.textContent=(e.status===429?rateNotice:e.message||'集計を更新できませんでした。')+(cached?' 前回この条件で確認したAPIなし出力は利用できます。':'');
   budgetStatus.textContent='集計できなかったため送信していません。選択と元の記録は変更していません。';
  }}
  return null;
 }
 runRecords.onclick=review.onclick=async()=>{
  if(eventWorking||recordWorking||cpWorking)return;
  eventWorking=true;consent.checked=false;paintButtons();
  try{if(await evaluateSelection(true))go(facts);}
  finally{eventWorking=false;paintButtons();}
 };
 cpStart.onclick=async()=>{
  if(cpStart.disabled||!prepared||!eqPlan(prepared.stamp))return;
  const snapshot=prepared,credential=registryKey(),stamp=cpStamp(),plan=wholePlan();
  clearCp('登録CPに一致する相手の候補を絞り、対面を計算中…');
  const version=cpVersion;cpWorking=true;paintButtons();
  const current=()=>version===cpVersion&&prepared===snapshot&&scopeValid(credential)&&eqPlan(snapshot.stamp)&&cpStamp()===stamp;
  try{
   const value=await request('prepare-cp-matchup-evidence',{...plan,digest:snapshot.payload.digest,
     own_builds:cpOwn(),ruleset:cpRule()},credential);
   if(!current())return;
   if(value?.evidence?.id!=='C004'||!Array.isArray(value.evidence.rows))throw Error('確認できる対面結果がありません。');
   snapshot.cp={stamp,token:value.sendable&&typeof value.token==='string'?value.token:null,
     report:value.sendable&&value.copy_report?.analysis?.static?.id==='C004'?value.copy_report:null};
   rawArea.value=JSON.stringify(cpCopy(),null,2);
   renderCp(value.evidence,!!snapshot.cp.report,value.local_candidates);
  }catch(e){
   if(current())cpStatus.textContent=(e.status===429?rateNotice:e.status===409?'記録が変更されました。集計からやり直してください。':'対面を計算できませんでした。')+' 集計とAPIなし版はそのまま利用できます。';
  }finally{
   if(version===cpVersion){
    cpWorking=false;
    if(prepared===snapshot&&!current())clearCp('編成または分析対象が変わりました。対面を計算し直してください。');
    paintButtons();
   }
  }
 };
 const requireCurrentCp=()=>{
  if(!prepared?.cp||prepared.cp.stamp===cpStamp())return true;
  clearCp('個体値、PL、またはルールが変わりました。対面を計算し直してください。');
  results.replaceChildren();budgetStatus.textContent='変更前の対面結果は現在の編成には使いません。';
  paintButtons();return false;
 };
 const cpInputsChanged=()=>{if(requireCurrentCp())paintButtons();};
 for(const id of ['members','partyRuleset']){
  $(id)?.addEventListener('input',cpInputsChanged);$(id)?.addEventListener('change',cpInputsChanged);
  $(id)?.addEventListener('change',()=>reviewInputs?.());
 }
 if($('members')&&typeof MutationObserver==='function')
  new MutationObserver(cpInputsChanged).observe($('members'),{childList:true});
 copy.onclick=async()=>{
  if(copy.disabled||eventWorking||!requireCurrentCp())return;
  eventWorking=true;paintButtons();
  try{
   const snapshot=await evaluateSelection();
   if(!snapshot||prepared!==snapshot||!eqPlan(snapshot.stamp))return;
   try{await navigator.clipboard.writeText(rawArea.value);eventAnalysisStatus.textContent='匿名の大会分析データをコピーしました。外部APIには送っていません。';go(facts);}
   catch{raw.open=true;rawArea.focus();rawArea.select();eventAnalysisStatus.textContent='表示した匿名データを手動でコピーしてください。外部APIには送っていません。';}
  }finally{eventWorking=false;paintButtons();}
 };
 ai.onclick=async()=>{
  if(ai.disabled||eventWorking||!consent.checked||!requireCurrentCp())return;
  const pendingPlan=JSON.stringify(wholePlan()),credential=registryKey(),agreedCp=prepared?.cp?.token||null,request_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
  let snapshot;
  eventWorking=true;consent.checked=false;paintButtons();budgetStatus.textContent='送信前の集計を確認中…';
  try{
   snapshot=await evaluateSelection();
   if(!snapshot||prepared!==snapshot||!scopeValid(credential)||!eqPlan(pendingPlan)||snapshot.stamp!==pendingPlan||snapshot.payload.vertex_eligible!==true)return;
   if((snapshot.cp?.token||null)!==agreedCp||(agreedCp&&snapshot.cp.stamp!==cpStamp())){
    budgetStatus.textContent='同意時の対面条件が変わったため送信していません。対面結果を確認し直してください。';return;
   }
   budgetStatus.textContent='匿名データをVertexに送信して分析中…';
   const detailed=snapshot.cp?.token?{cp_evidence_token:snapshot.cp.token,own_builds:cpOwn(),ruleset:cpRule()}:{};
   const plan=wholePlan();
   const result=await request(plan.refs?'run-record-vertex-review':'run-event-vertex-review',{...plan,digest:snapshot.payload.digest,request_id,consent:true,...detailed},credential);
   if(prepared!==snapshot||!scopeValid(credential)||!eqPlan(snapshot.stamp)||
      (detailed.cp_evidence_token&&(snapshot.cp?.token!==detailed.cp_evidence_token||snapshot.cp.stamp!==cpStamp())))return;
   if(result?.status!=='complete'||!result.analysis)throw Error(result?.reason==='budget_limit'?'budget_limit':'Vertexの分析結果を確認できませんでした。');
   const labels={lead_pressure:'先発への圧力',shield_draw:'シールド消費',switch_timing:'交代のタイミング',limited_evidence:'根拠不足'};
   results.replaceChildren();
   tournamentPriorityCards(results,result.priority_cards,id=>{
    const entry=snapshot.drills.get(id);
    return entry?{label:'この保存試合を見る',action:entry.show}:null;
   });
   const hypothesesDetail=node('details');hypothesesDetail.open=false;
   hypothesesDetail.append(node('summary','Vertexの仮説・根拠と反例'),node('p','根拠と反例の試合を開き、条件を指定して検証できます。推定だけでは勝敗を確定しません。'));
   results.append(hypothesesDetail);facts.prepend(results);

   if(snapshot.cp?.token&&result.analysis.calculation_facts?.includes('C004')){
    const show=makeButton('', '使われた対面計算を見る');show.onclick=()=>{cpDetail.open=true;go(cpDetail);};hypothesesDetail.append(show);
   }
   for(const h of result.analysis.hypotheses||[]){
    const label=labels[h.kind]||'仮説';
    hypothesesDetail.append(node('h4',label+'（未検証）'));
    for(const [role,ids] of [['根拠',h.evidence],['反例',h.counterexamples]]){
     const items=(ids||[]).map(id=>snapshot.drills.get(id)).filter(Boolean);
     const cpFact=ids?.includes('C004')&&snapshot.cp?.token;
     if(cpFact){const link=makeButton('',role+'の対面計算を見る');link.onclick=()=>{cpDetail.open=true;go(cpDetail);};hypothesesDetail.append(link);}
     if(!items.length&&!cpFact)hypothesesDetail.append(node('p',role+'の試合は未確認'));
     for(const entry of items){
      const button=node('button',role+'を検証 ｜ '+entry.label);button.type='button';
      button.onclick=()=>entry.drill({kind:h.kind,label,role});
      hypothesesDetail.append(button);
     }
    }
   }
   budgetStatus.textContent=(result.history_saved?'分析を履歴に保存しました。':'分析結果を表示しました。履歴保存は未確認です。')+
    (result.budgeted_output===true?' 予算内に収めるため、回答の長さを抑えました。':'');
   go(facts);
  }catch(e){if(prepared===snapshot&&scopeValid(credential)){
   const reason=e.message==='duplicate_request'?'この条件は分析済みです。履歴を確認してください。':
    (e.code==='budget_limit'||e.message==='budget_limit')?'Vertexの予算上限内で今回の送信枠を確保できませんでした。使い切ったとは限りません。今回は送信していません。':
    e.status===409?'記録や対面条件を確認できなかったため送信していません。集計し直してください。':
    e.status===429?'送信回数または利用上限に達しました。':e.message||'Vertexを利用できません。';
   budgetStatus.textContent=reason+' 保存済み記録とAPIなし版は利用できます。自動では再送しません。';
  }}
  finally{eventWorking=false;paintButtons();}
 };
 paintButtons();
 const connect=node('form');connect.id='tourRegistryReconnect';connect.hidden=true;
 const connectKey=node('input');connectKey.id='tourRegistryKey';connectKey.type='password';connectKey.autocomplete='off';connectKey.required=true;
 const connectLabel=node('label','大会記録の接続キー');connectLabel.htmlFor=connectKey.id;
 const connectButton=node('button','接続して復元');connectButton.type='submit';
 connect.append(connectLabel,connectKey,connectButton);
 notice.after(connect);
 window.addEventListener('pagehide',()=>{connectKey.value='';});


 const request=(operation,args={},credential=registryKey())=>api('tournament-analysis',{operation,...args},credential);
 resolvePgtmRegisteredRoster=async(team)=>{
  if(!team||!Array.isArray(team.cards)||team.cards.length!==6)return null;
  const NFC=x=>typeof x==='string'?x.normalize('NFC').trim():'';
  const termMap=new Map();
  for(const [id,data] of Object.entries(catalog||{})){
   // Exclude fuzzy/substring/alias matching: the exact caption must identify
   // one catalog form globally, not merely a species among this roster.
   for(const value of [id,data.name,data.name_ja,partyDisplay(id)]){
    const term=NFC(value);if(!term)continue;
    const ids=termMap.get(term)||new Set();ids.add(id);termMap.set(term,ids);
   }
  }
  const keys=team.cards.map(card=>{
   // PGTM currently provides the complete form in the visible caption.
   // A separate form field has no proven exact caption mapping; do not bind it to the base.
   if(!card||card.form!=null)return null;
   const ids=termMap.get(NFC(card.species));
   return ids?.size===1?[...ids][0]:null;
  });
  if(keys.some(x=>!x)||new Set(keys).size!==6)return null;
  const scope=registryKey();if(!scope)return null;
  const data=await request('list-opponents',{},scope);
  if(registryKey()!==scope||$('workspace')?.hidden)return null;
  const matches=[];
  for(const person of (Array.isArray(data?.opponents)?data.opponents:[])){
   if(NFC(person.name)!==team.player)continue;
   for(const version of (Array.isArray(person.rosters)?person.rosters:[])){
    if(typeof version.id!=='string'||!/^[0-9a-f]{32}$/.test(version.id)||!Array.isArray(version.slots)||version.slots.length!==6)continue;
    const ids=version.slots.map(x=>x.species);
    if(new Set(ids).size!==6)continue;
    if(keys.every((id,i)=>{
     const slot=version.slots.find(x=>x.species===id), seen=team.cards[i].cp;
     return slot&&(!Number.isInteger(slot.cp)||!Number.isInteger(seen)||slot.cp===seen);
    }))matches.push({id:version.id,keys:keys.slice()});
   }
  }
  return matches.length===1?matches[0]:null;
 };

 let pgtmNewRosterActive=false;
 guardPgtmNewRosterDraft=(value)=>{
  if(csvKind.value!=='rosters'||csv.value!==value||!value)return false;
  pgtmNewRosterActive=true;
  return true;
 };
 preparePgtmNewRoster=(team)=>{
  if(!team||!Array.isArray(team.cards)||team.cards.length!==6)return null;
  const exact=v=>typeof v==='string'?v.normalize('NFC').trim():'';
  const cells=[],seen=new Set();
  let unknownMoves=0;
  for(const card of team.cards){
   if(!card||card.form!=null)return null;
   const species=Object.entries(catalog||{}).filter(([id,c])=>
    [id,c.name,c.name_ja,partyDisplay(id)].some(term=>exact(term)===exact(card.species)));
   if(species.length!==1||seen.has(species[0][0]))return null;
   const [sid,mon]=species[0];seen.add(sid);
   const moves={fast:new Set(),charge:new Set()};
   const observed=Array.isArray(card.observedMoves)?[...new Set(card.observedMoves)]:[];
   for(const value of observed){
    const found=[];
    for(const [role,ids] of [['fast',mon.fastMoves],['charge',mon.chargedMoves]]){
     for(const id of new Set(ids||[])){
      const item=partyMoveNames[id]||{};
      if([id,item.name,item.name_ja,item.ja,item.english,item.japanese,item.moveName].some(x=>exact(x)===exact(value)))
       found.push([role,id]);
     }
    }
    if(found.length===1)moves[found[0][0]].add(found[0][1]);
    else unknownMoves++;
   }
   if(moves.fast.size>1){unknownMoves+=moves.fast.size;moves.fast.clear();}
   if(moves.charge.size>2){unknownMoves+=moves.charge.size;moves.charge.clear();}
   const [ch1='',ch2='']=[...moves.charge];
   const fast=[...moves.fast][0]||'';
   const cp=Number.isInteger(card.cp)&&card.cp>=10&&card.cp<=99999?String(card.cp):'';
   cells.push([sid,fast,ch1,ch2,cp].join('|'));
  }
  return {cells,unknownMoves};
 };
 const opponent=()=>opponents.find(x=>x.id===who.value);
 const roster=()=>opponent()?.rosters?.find(x=>x.id===rosterSelect.value);
 const selectedSeries=()=>sets.find(s=>s.id===seriesSelect.value);
 const stringId=v=>(typeof v==='string'?v:'');
 const slotSpecies=r=>r?.species||'';
 const opt=(text,value)=>new Option(text,value);
 const showError=(target,e,fallback)=>{target.textContent=e?.message||fallback;};
 const display=(sid)=>sid?partyDisplay(sid):'不明';
 const field=(el,value)=>el.value=String(value??'');
 const seriesIsClosed=series=>{
  const games=series?.games||[];
  return games.length>=3||['win','loss'].some(kind=>games.filter(x=>x.outcome===kind).length>=2);
 };
 const nextGame=()=>Array.from({length:3},(_,i)=>i+1).find(n=>!(selectedSeries()?.games||[]).some(g=>g.game===n));
 const updateScope=()=>{record.hidden=!roster();};
 const cpPreview=node('ul');cpPreview.id='tourCsvCpPreview';cpPreview.hidden=true;
 $('tourCsvStatus').after(cpPreview);
 const reconnect=node('div');reconnect.id='tourCsvReconnect';reconnect.hidden=true;
 const reconnectLabel=node('label','大会CSVの接続キー');reconnectLabel.htmlFor='tourCsvKey';
 const reconnectKey=node('input');reconnectKey.id='tourCsvKey';reconnectKey.type='password';reconnectKey.autocomplete='off';
 const reconnectHelp=node('p','普段の接続キーを入力し、「内容を確認」を押してください。CSVはそのまま残ります。');
 reconnectHelp.id='tourCsvConnectHint';reconnectKey.setAttribute('aria-describedby',reconnectHelp.id);
 reconnect.append(reconnectLabel,reconnectKey,reconnectHelp);
 $('tourCsvStatus').before(reconnect);
 let csvNeedsKey=false;
 function promptCsvReconnect(){
  csvNeedsKey=true;reconnect.hidden=false;
  reconnectKey.value='';reconnectKey.focus();
 }
 const clearCsvReconnect=()=>{reconnectKey.value='';reconnect.hidden=true;csvNeedsKey=false;};
 if(typeof window!=='undefined'&&typeof window.addEventListener==='function')window.addEventListener('pagehide',clearCsvReconnect);
 if(typeof MutationObserver==='function'&&$('workspace')){
  new MutationObserver(()=>{if($('workspace').hidden)clearCsvReconnect();}).observe($('workspace'),{attributes:true,attributeFilter:['hidden']});
 }
 const selectedCsvRosters=new Map();
 let approvedGameRosters=[];
 const invalidateCsv=()=>{approvedCsv=null;approvedGameRosters=[];commitCsv.hidden=true;cpPreview.replaceChildren();cpPreview.hidden=true;};
 function clearRegistered(){
  const wasRegistered=!!registered;
  const alias=$('tournamentPrivateOpponent');
  if(registered&&alias?.value===registered.privateAlias){alias.value='';alias.dispatchEvent(new Event('input',{bubbles:true}));}
  registered=null;$('tourClearAnalysis').hidden=true;$('tourPracticeRegistered').hidden=true;
  $('tourLegacyHistory').hidden=false;
  $('tourAnalysisSource').textContent='';
  if(wasRegistered&&typeof clearTournamentOutput==='function')clearTournamentOutput();
 }
 function rosterCaption(r){
  return (r?.slots||[]).map(slot=>{
   const moves=[slot.fast,slot.charged1,slot.charged2].filter(Boolean).map(partyMoveLabel);
   return display(slot.species)+(Number.isInteger(slot.cp)?' CP'+slot.cp:'')+(moves.length?'［'+moves.join('・')+'］':'');
  }).join('／')||'構成未記録';
 }
 function setCaption(s,index){
  const games=s?.games||[], counts=games.reduce((a,g)=>(a[g.outcome]=(a[g.outcome]||0)+1,a),{win:0,loss:0,draw:0});
  const round=s.round_label??s.round;
  const registeredEvent=[...eventSelect.options].find(option=>option.value&&option.value===s.event_id);
  const event=s.event_name||registeredEvent?.text||(s.event_id?'大会名未記録':'大会未設定');
  const date='対戦日 '+(s.played_on||s.match_date||s.date||'不明');
  const eventDay=s.event_date&&!s.played_on?'（大会日 '+s.event_date+'）':'';
  return event+'・'+(round!=null?String(round):'ラウンド不明')+'・'+date+eventDay+'・'+(s.set_number!=null?'セット '+s.set_number:'セット番号不明・登録順 '+(index+1))+
   '（'+counts.win+'勝 '+counts.loss+'敗 '+counts.draw+'分／'+games.length+'記録）';
 }
 function updateSeriesOptions(preferred){
  seriesSelect.replaceChildren(opt('新しいセット',''));
  sets.forEach((s,i)=>seriesSelect.append(opt(setCaption(s,i),stringId(s.id))));
  if(preferred&&sets.some(s=>s.id===preferred))seriesSelect.value=preferred;
  paintNewSeriesFields();
 }
 function updateOpponents(preferred,preferredRoster,keepScope=false){
  who.replaceChildren(opt('選択してください',''));
  const totals=new Map();
  opponents.forEach(p=>totals.set(p.name,(totals.get(p.name)||0)+1));
  opponents.forEach(p=>{
   const played=savedRecords.filter(r=>recordRosters.get(r.roster_id)?.opponent_id===p.id);
   const scope=[...new Set(played.map(recordEventText))].join('、')||'大会・開催日未確認';
   who.append(opt(p.name+(totals.get(p.name)>1?'（同名・別記録｜'+scope+'｜'+rosterCaption(p.rosters?.[0])+'）':''),p.id));
   if(!knownRecordPeople.has(p.id)){
    knownRecordPeople.set(p.id,p);
    recordOpponent.append(new Option(p.name+' ｜ '+scope+' ｜ '+rosterDisplay(p.rosters?.[0]),p.id));
   }
  });
  if(opponents.some(x=>x.id===preferred))who.value=preferred;
  eventConsultation.syncScope();
  if(!keepScope)return chooseOpponent(preferredRoster);
 }
 async function refreshOpponents(preferred=who.value,preferredRoster=rosterSelect.value,confirmed=null){
  const version=seriesVersion, edits=matchEditVersion, requestId=++listVersion, credential=registryKey();
  const result=confirmed||await request('list-opponents',{},credential);
  if(requestId!==listVersion||!scopeValid(credential))return null;
  const unchanged=version===seriesVersion&&edits===matchEditVersion;
  if(!unchanged){preferred=who.value;preferredRoster=rosterSelect.value;}
  opponents=Array.isArray(result.opponents)?result.opponents:[];
  if(unchanged&&!opponents.some(p=>p.id===preferred)&&opponents.length===1)preferred=opponents[0].id;
  const hasMatchDraft=lead!==null||bench.length>0||!$('tourOutcomeUnknown').checked;
  const keepScope=(!unchanged||(seriesReady&&hasMatchDraft&&preferred===who.value&&preferredRoster===rosterSelect.value))&&opponents.some(p=>p.id===preferred&&p.rosters?.some(r=>r.id===preferredRoster));
  await updateOpponents(preferred,preferredRoster,keepScope);
  return requestId===listVersion&&scopeValid(credential)?opponents.length:null;
 }
 async function chooseOpponent(preferred){
  const items=opponent()?.rosters||[];
  rosterControls.hidden=!opponent();
  rosterSelect.replaceChildren(opt('編成を選択',''));
  items.forEach(r=>{
   const labels=[...new Set(savedRecords.filter(g=>g.roster_id===r.id).map(recordEventText))].join('、');
   rosterSelect.append(opt((labels?labels+' ｜ ':'')+rosterCaption(r),r.id));
  });
  if(items.some(r=>r.id===preferred))rosterSelect.value=preferred;
  else if(items.length===1)rosterSelect.value=items[0].id;
  const saved=readSelection();
  return chooseRoster(who.value===saved.who&&rosterSelect.value===saved.roster?saved.series:'');
 }
 async function chooseRoster(preferredSeries=''){
  const id=roster()?.id, version=++seriesVersion, credential=registryKey();
  seriesReady=false;$('tourUseAnalysis').disabled=true;$('tourSaveGame').disabled=true;
  sets=[];unassigned=[];resetPicks();invalidateCsv();clearRegistered();updateScope();updateSeriesOptions('');paintGame();
  if(!id)return;
  try{
   const result=await request('list-series',{roster_id:id},credential);
   if(version!==seriesVersion||roster()?.id!==id||!scopeValid(credential))return;
   sets=Array.isArray(result.series)?result.series:[];
   unassigned=Array.isArray(result.unassigned)?result.unassigned:[];
   updateSeriesOptions(sets.some(s=>s.id===preferredSeries)?preferredSeries:(sets.filter(s=>!seriesIsClosed(s)).at(-1)?.id||sets.at(-1)?.id));
   paintGame();seriesReady=true;rememberSelection();$('tourUseAnalysis').disabled=false;$('tourSaveGame').disabled=busy;
  }catch(e){if(version===seriesVersion&&scopeValid(credential))notice.textContent=e?.status===429?'試合を読み込めませんでした。操作が集中しています。少し待ってから保存済み一覧を確認してください。':'試合の記録を読み込めませんでした。相手を読み込み直してください。';}
 }
 function resetPicks(){lead=null;bench=[];role='lead';$('tourOutcomeUnknown').checked=true;}
 function paintGame(){
  const chosen=roster()?.slots||[], games=(selectedSeries()?.games||[]).slice().sort((a,b)=>a.game-b.game);
  $('tourRosterSummary').replaceChildren(...chosen.map(slot=>{
   const known=[slot.fast,slot.charged1,slot.charged2].map(m=>m?partyMoveLabel(m):'不明');
   return node('li',display(slot.species)+(Number.isInteger(slot.cp)?'（CP '+slot.cp+'）':'')+'：'+known.join(' / '));
  }));
  const done=seriesIsClosed(selectedSeries());
  slotsStatus.textContent=[1,2,3].map(n=>'第'+n+'試合：'+(games.some(g=>g.game===n)?'保存済み':done?'不要':n===nextGame()?'入力できます':'未記録')).join(' / ');
  $('tourMatchEditor').hidden=done;$('tourClosedSeries').hidden=!done;
  $('tourGameTitle').textContent='第'+(nextGame()||3)+'試合';
  const outcomes={win:'勝ち',loss:'負け',draw:'引き分け'};
  const caption=i=>Number.isInteger(i)?display(slotSpecies(chosen[i])):'不明';
  const observedCaption=g=>{
   const picks=g.observed_picks;
   if(g.observed_source!=='imported_unordered_v1'||g.lead!==null||
      !Array.isArray(g.bench)||g.bench.length!==2||g.bench.some(i=>i!==null)||
      chosen.length!==6||!Array.isArray(picks)||picks.length!==3||
      picks.some((i,j)=>!Number.isInteger(i)||i<0||i>=chosen.length||
        (j>0&&i<=picks[j-1])||!slotSpecies(chosen[i])))return null;
   return '選出3体（順序不明）：'+picks.map(caption).join('・');
  };
  $('tourPastGames').textContent=games.map(g=>'第'+g.game+'試合：'+
   (observedCaption(g)??(caption(g.lead)+' / '+(g.bench||[]).map(caption).join('・')))+
   '（'+(outcomes[g.outcome]||'勝敗不明')+'）').join('　');
  $('tourUnassigned').hidden=!unassigned.length;
  $('tourUnassignedRows').replaceChildren(...unassigned.slice(-64).map(g=>node('li',caption(g.lead)+' / '+(g.bench||[]).map(caption).join('・')+'（'+(outcomes[g.outcome]||'勝敗不明')+'）')));
  $('tourLead').setAttribute('aria-pressed',String(role==='lead'));
  $('tourBench').setAttribute('aria-pressed',String(role==='bench'));
  pickBox.replaceChildren();
  chosen.forEach((c,i)=>{
   const selected=lead===i?'先発':bench.includes(i)?'控え':'';
   const label=display(slotSpecies(c)), b=node('button',label+(selected?'（'+selected+'）':''));
   b.type='button';b.dataset.slot=String(i);b.setAttribute('aria-pressed',String(!!selected));
   b.onclick=()=>{
    if(!seriesReady)return;
    matchEditVersion++;
    if(role==='lead'){
     bench=bench.filter(n=>n!==i);
     lead=i;role='bench';
    }else if(lead===i){
     showError(gameError,null,'先発に選んだポケモンは控えにできません。');return;
    }else if(bench.includes(i))bench=bench.filter(n=>n!==i);
    else if(bench.length<2)bench.push(i);
    else {showError(gameError,null,'控えは2体までです。変更するには選んだ控えをもう一度タップしてください。');return;}
    gameError.textContent='';paintGame();pickBox.querySelector('[data-slot="'+i+'"]')?.focus();
   };
   pickBox.append(b);
  });
  $('tourPicksStatus').textContent='先発：'+caption(lead)+' ／ 控え：'+[bench[0],bench[1]].map(caption).join('・');
 }
 function makeSlot(i){
  const model=rosterDraft[i];
  const card=node('details');card.open=i===0;
  const title=node('summary',(i+1)+'枠：'+(model.species?display(model.species):'ポケモンを選ぶ'));
  const label=node('label','ポケモン名（'+(i+1)+'枠）'),input=node('input'),suggestions=node('div',null,'tour-controls');
  input.autocomplete='off';input.id='tourSpecies'+i;input.value=model.species?display(model.species):'';label.htmlFor=input.id;label.append(input);
  card.append(title,label,suggestions);
  const warning=node('p',null,'tour-error');warning.id='tourSpeciesError'+i;warning.setAttribute('role','alert');input.setAttribute('aria-describedby',warning.id);card.append(warning);
  const moves=['fast','charged1','charged2'].map((k,j)=>{
   const l=node('label',['通常技','ゲージ技1','ゲージ技2'][j]),s=node('select');s.id='tourMove'+i+'_'+j;l.htmlFor=s.id;l.append(s);card.append(l);
   s.onchange=()=>{model[k]=s.value||null;renderMoves();};return [k,s];
  });
  const cpLabel=node('label','CP（任意）'),cpInput=node('input');
  cpInput.id='tourCp'+i;cpInput.inputMode='numeric';cpInput.maxLength=16;
  cpLabel.htmlFor=cpInput.id;cpLabel.append(cpInput);card.append(cpLabel);
  field(cpInput,model.cp);cpInput.oninput=()=>{model.cp=cpInput.value;};
  function renderMoves(){
   const p=catalog[model.species];
   for(const [k,s] of moves){
    s.replaceChildren(opt('不明',''));
    const allowed=k==='fast'?p?.fastMoves:p?.chargedMoves;
    for(const m of allowed||[]){
     const o=opt(partyMoveLabel(m),m);
     o.disabled=k!=='fast'&&m===model[k==='charged1'?'charged2':'charged1'];
     s.append(o);
    }
    s.value=model[k]||'';s.disabled=!p;
   }
  }
  function pick(id){
   if(!catalog[id])return;
   if(model.species!==id){
    if(model.species){model.cp=null;field(cpInput,'');}
    model.species=id;model.fast=null;model.charged1=null;model.charged2=null;
   }
   input.value=display(id);title.textContent=(i+1)+'枠：'+display(id);suggestions.replaceChildren();renderMoves();warning.textContent='';input.removeAttribute('aria-invalid');
  }
  let composing=false;
  input.oncompositionstart=()=>{composing=true;};
  input.oncompositionend=()=>{composing=false;input.oninput();};
  input.oninput=()=>{
   if(composing)return;
   suggestions.replaceChildren();
   partySearch(input.value).slice(0,6).forEach(({id,p})=>{
    const b=node('button',display(id)+' / '+(p.name||id));b.type='button';b.onclick=()=>{pick(id);input.focus();};suggestions.append(b);
   });
  };
  input.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();try{pick(resolvePartyName(input.value));}catch(err){showError(warning,err,'候補からポケモンを選んでください。');input.setAttribute('aria-invalid','true');}}};
  model.commit=()=>{
   if(model.species&&input.value===display(model.species))return true;
   try{const id=resolvePartyName(input.value);if(!id)throw Error('ポケモン名を入力してください。');pick(id);return true;}
   catch(e){showError(warning,e,'候補からポケモンを選んでください。');input.setAttribute('aria-invalid','true');card.open=true;input.focus();return false;}
  };
  renderMoves();
  return card;
 }
 function openEditor(p=null,reuse=[],label=''){
  editOpponent=p?.id||null;
  $('tourEditorTitle').textContent=p?'この相手の別編成を保存':'相手の6体を登録';
  field(name,p?.name||label);name.disabled=!!p;
  rosterError.textContent='';
  rosterDraft=Array.from({length:6},(_,i)=>{
   const r=reuse[i]||{};
   return {species:r.species||'',fast:r.fast||null,charged1:r.charged1||null,charged2:r.charged2||null,cp:r.cp??null};
  });
  slotsEl.replaceChildren(...rosterDraft.map((_,i)=>makeSlot(i)));
  editor.hidden=false;
  if(name.disabled)$('tourSpecies0').focus();else name.focus();
 }
 tournamentRegistryUseRoster=(items,alias='')=>{
  if(!Array.isArray(items)||items.length>6||busy||!editor.hidden)return false;
  stageRoster.insertBefore(editor,setupCsv);openEditor(null,items,alias);return true;
 };
 function applyRegistered(openExport=true){
  if(!seriesReady)return;
  const r=roster(),p=opponent();if(!r||!p)return;
  // Keep whole BO3 sets, newest first when the existing 64-game export cap applies.
  const total=sets.reduce((n,s)=>n+(s.games?.length||0),0)+unassigned.length;
  const selected=[];
  let count=0;
  for(const s of sets.slice().reverse()){
   const size=s.games?.length||0;
   if(!size)continue;
   if(count+size>64)break;
   selected.unshift(s);count+=size;
  }
  const data=selected.flatMap((s,j)=>(s.games||[]).slice().sort((a,b)=>a.game-b.game).map(g=>({s:j+1,g})));
  if(count<64)data.push(...unassigned.slice(-(64-count)).map(g=>({s:'?',g:{...g,game:'?'}})));
  const ids=r.slots.map(slotSpecies);
  const lookup=i=>i!=null&&Number.isInteger(i)?ids[i]||'?':'?';
  const spectatorOpponent=aiSpectatorRosterSnapshot(r.slots),spectatorStamp=aiSpectatorRosterStamp(r.slots),credential=registryKey();
  registered={
   spectatorOpponent,
   spectatorStillCurrent:()=>scopeValid(credential)&&roster()?.id===r.id&&aiSpectatorRosterStamp(roster().slots)===spectatorStamp,
   opponent:r.slots.map(s=>({species:s.species,fast:s.fast||null,charged1:s.charged1||null,charged2:s.charged2||null})),
   history:data.map(({s,g})=>[s,g.game,lookup(g.lead),lookup(g.bench?.[0]),lookup(g.bench?.[1])].join(',')).join('\n'),
   outcomes:data.map(({g})=>g.outcome||null),privateAlias:p.name,identity:r.id,
  };
  if(typeof clearTournamentOutput==='function')clearTournamentOutput();
  const alias=$('tournamentPrivateOpponent');
  if(alias){field(alias,p.name);alias.dispatchEvent(new Event('input',{bubbles:true}));}
  $('tourLegacyHistory').hidden=true;
  $('tourAnalysisSource').textContent=p.name+'の編成と '+data.length+' 試合を分析に使用します。'+
   (total>data.length?' 最新のセットから選択し、対象外の '+(total-data.length)+' 試合は記録に残ります。':'');
  $('tourClearAnalysis').hidden=false;$('tourPracticeRegistered').hidden=false;
  if(openExport)$('tournamentExport')?.querySelector('details')?.setAttribute('open','');
 }
 getTournamentRegisteredInput=()=>registered;
 launchTournamentRehearsalRoster=async(task,current)=>{
  if(busy||!current())return false;
  const stamp=r=>JSON.stringify(r?.slots?.map(s=>[s.species,s.fast||null,s.charged1||null,s.charged2||null]));
  const response=await request('list-opponents');
  if(!current())return false;
  const selected=response.opponents?.find(p=>p.id===task.opponent_id);
  const version=selected?.rosters?.find(r=>r.id===task.roster_id);
  if(!version||stamp(version)!==stamp({slots:task.opponent_members}))
   throw Error('登録済み編成が一致しません。大会の記録を読み直してください。');
  opponents=response.opponents;
  await updateOpponents(selected.id,version.id);
  if(!current()||opponent()?.id!==selected.id||roster()?.id!==version.id||stamp(roster())!==stamp(version))return false;
  applyRegistered();
  if(registered?.identity!==version.id)return false;
  registered.rehearsalStillCurrent=current;
  const opened=openRegisteredSelectionPractice(registered);
  if(opened)$('practicePick').scrollIntoView({block:'start'});
  return opened;
 };
 function setBusy(flag){busy=flag;root.setAttribute('aria-busy',String(flag));for(const id of ['tourLoad','tourSaveRoster','tourPreviewCsv','tourSaveCsv','tourReadEvents','tourUseEventNew','tourVerifySave'])$(id).disabled=flag;$('tourSaveGame').disabled=flag||!seriesReady;}
 async function work(f){if(busy)return;setBusy(true);try{await f();}finally{setBusy(false);}}
 async function readOpponents(confirmed=null){
  const credential=registryKey(), expected=listVersion+1;notice.textContent='保存済みの相手を読み込み中…';
  if(!credential){
   connect.hidden=false;notice.textContent='保存済みの大会記録を復元するには、いつもの接続キーを入力してください。';
   return;
  }
  try{
   const saved=readSelection();
   const n=await refreshOpponents(who.value||saved.who,rosterSelect.value||saved.roster,confirmed);
   if(n!==null)connect.hidden=true;
   if(n!==null&&!selectedEvent())await restoreVerifiedEvent(credential);
   if(!scopeValid(credential))return false;
   if(n!==null&&!notice.textContent.startsWith('試合の記録を'))notice.textContent=n
    ?n+'人の保存済みの相手。'+(who.value?'編成と試合を確認できます。':'相手を選ぶと、編成と試合を表示します。')
    :'保存済みの相手はいません。「新しい相手を登録」から始めてください。';
   return n!==null&&(!roster()||seriesReady);
  }catch(e){if(scopeValid(credential)&&listVersion===expected){
   const denied=e?.status===401||e?.status===403;
   if(denied){
    if(recordingPicker.open)return;
    hideRegistryScope();connect.hidden=false;
    notice.textContent='本人の接続を確認できません。保存済みの相手を表示するには接続し直してください。';
   }else notice.textContent='保存済みの相手を表示できませんでした。「登録済みの相手を読み込む」で再確認できます。';
  }}
 }
 function hideRegistryScope(keepRecording=false){
  closeMatchReview();
  clearRecordScope(keepRecording);
  eventListVersion++;eventSelect.replaceChildren(new Option('大会を指定しない（試合記録は大会未設定）',''));explainEvent();
  notice.after(connect);
  listVersion++;seriesVersion++;opponents=[];sets=[];unassigned=[];seriesReady=false;
  void updateOpponents('','');
 }
 connect.onsubmit=e=>{
  e.preventDefault();void work(async()=>{
   const entered=connectKey.value.trim(), previous=registryKey();
   connectKey.value='';
   if(!entered){connectKey.focus();return;}
   connectButton.disabled=true;
   try{
    if(picker.contains(connect)){await loadRecords(false,entered);return;}
    // Keep authorization identical to manual entry: a validated explicit key
    // lives in this document only, never in browser storage or a URL.
    const confirmed=await request('list-opponents',{},entered);
    if(!scopeValid(previous))return;
    adoptRegistryKey(entered);await readOpponents(confirmed);
   }catch(e){if(scopeValid(previous))notice.textContent=e?.status===429?rateNotice:e?.status===401||e?.status===403
     ?'接続キーを確認できませんでした。入力を確認してください。':'接続できませんでした。時間をおいてもう一度お試しください。';}
   finally{connectButton.disabled=false;}
  });
 };

 function resetRegistryIdentity(keepRecording,keepUnboundDraft=false){
  hideRegistryScope(keepRecording);connectKey.value='';connect.hidden=true;
  if(!keepUnboundDraft||editOpponent){
   rosterDraft=[];slotsEl.replaceChildren();name.value='';editOpponent=null;editor.hidden=true;
  }
  consultationDrafts.clear();consultationRoleSources.clear();eventConsultation.reset();
  csv.value='';clearCsvReconnect();rosterError.textContent='';csvError.textContent='';
  notice.textContent='';dropPrepared();eventListVersion++;eventSelect.value='';eventNew.value='';eventDate.value='';eventSelect.replaceChildren(new Option('大会を指定しない（試合記録は大会未設定）',''));explainEvent();
 }
 function forgetRegistrySelection(){
  try{
   sessionStorage.removeItem(selectionStore);sessionStorage.removeItem(eventSelectionStore);
  }catch{}
 }
 function adoptRegistryKey(entered){
  if(entered===registryKey())return;
  // A cookie-only page can have local inputs but has no loaded registry owner.
  // On first connection, selection hints are checked against authenticated results.
  if(registryKey()||scopeKey){
   resetRegistryIdentity(recordingPicker.open);
   forgetRegistrySelection();
  }
  rejectedRegistryKey=undefined;key=scopeKey=entered;
 }
 function autoRestore(){
  if(matchReview&&!scopeValid(scopeKey))closeMatchReview();
  reviewInputs?.();
  if(!selection?.hidden){
   paintOwn();
   eventConsultation.syncScope();
   if(prepared&&!eqPlan(prepared.stamp))dropPrepared('自分のパーティまたは分析対象が変わりました。集計し直してください。');
  }
  const active=!workspace?.hidden&&auth?.hidden===true;
  if(!active||scopeKey!==registryKey()){
   if(scopeKey!==undefined){
    const keepRecording=recordingPicker.open;
    resetRegistryIdentity(keepRecording);
    if(keepRecording){
     if(sceneDialog)retrySceneHash=location.hash;
     if(active)recordingConnectionChanged();
     else recordingAppUnconfirmed();
    }
   }
   autoStarted=false;scopeKey=active?registryKey():undefined;
  }
  if(active&&recordingWaitingForApp&&recordingPicker.open)recordingConnectionChanged();
  if(active)void openSceneLink();
  if(!selectable()||autoStarted)return;
  autoStarted=true;void readOpponents();
 }
 if(typeof MutationObserver==='function'&&selection&&workspace&&auth){
  const observer=new MutationObserver(autoRestore);
  [selection,workspace,auth].forEach(el=>observer.observe(el,{attributes:true,attributeFilter:['hidden']}));
  autoRestore();
 }
 window.addEventListener('hashchange',()=>{
  if(sceneDialog||(recordingPicker.open&&location.hash.startsWith('#scene='))){
   recordingPicker.close();sceneViewer.reset();
  }
  openedSceneHash=retrySceneHash='';
  void openSceneLink();
 });
 load.onclick=()=>work(readOpponents);
 who.onchange=()=>{void chooseOpponent();};
 rosterSelect.onchange=()=>{void chooseRoster();};
 seriesSelect.onchange=()=>{paintNewSeriesFields();matchEditVersion++;resetPicks();invalidateCsv();gameError.textContent='';paintGame();rememberSelection();};
 $('tourAdd').onclick=()=>{if(!editor.hidden){go(name);return;}stageRoster.insertBefore(editor,setupCsv);openEditor();};
 $('tourNewVersion').onclick=()=>{if(!editor.hidden){go(name);return;}stageRoster.insertBefore(editor,setupCsv);openEditor(opponent(),roster()?.slots||[]);};
 $('tourCancelRoster').onclick=()=>{editor.hidden=true;};
 $('tourSaveRoster').onclick=()=>work(async()=>{
  if(unresolvedSave){go(recovery);return;}
  rosterError.textContent='';
  const raw=name.value.trim(), credential=registryKey();
  if(!raw){showError(rosterError,null,'相手識別名を入力してください。');name.focus();return;}
  if(!rosterDraft.every(m=>m.commit()))return;
  try{
   const result=await request('save-roster',{name:raw,opponent_id:editOpponent,...(selectedEvent()?{event_id:selectedEvent()}:{}),slots:rosterDraft.map(({species,fast,charged1,charged2,cp})=>({species,fast,charged1,charged2,...(cp==null||String(cp).trim()===''?{}:{cp})}))});
   if(!scopeValid(credential))return;
   editor.hidden=true;
   try{
    if(await refreshOpponents(result.opponent_id,result.roster_id)===null)return;
    if(!seriesReady){notice.textContent='編成は保存しました。試合の表示に失敗したため、再保存せず読み込み直してください。';return;}
    notice.textContent='相手の編成を保存しました。下の6体から選出を記録できます。';dropPrepared();
    $('tourGameTitle').scrollIntoView({block:'nearest'});
   }catch{if(scopeValid(credential))notice.textContent='編成は保存しました。一覧を更新できなかったため、再保存せず読み込み直してください。';}
  }catch(e){if(scopeValid(credential)){markUncertain(e,rosterError);showError(rosterError,e,'編成を保存できませんでした。入力は残っています。');}}
 });
 $('tourLead').onclick=()=>{role='lead';paintGame();};
 $('tourBench').onclick=()=>{role='bench';paintGame();};
 $('tourClearLead').onclick=()=>{if(!seriesReady)return;matchEditVersion++;lead=null;role='bench';paintGame();};
 $('tourOutcomes').addEventListener('change',()=>{matchEditVersion++;});
 $('tourSaveGame').onclick=()=>work(async()=>{
  if(unresolvedSave){go(recovery);return;}
  const target=roster()?.id, credential=registryKey();if(!seriesReady||!target||seriesIsClosed(selectedSeries())||!nextGame())return;
  const checked=root.querySelector('input[name=tourOutcome]:checked');
  gameError.textContent='';
  try{
   const result=await request('save-game',{roster_id:target,series_id:seriesSelect.value||null,...(!seriesSelect.value&&selectedEvent()?{event_id:selectedEvent(),...(roundInput.value.trim()?{round_label:roundInput.value.trim()}:{}),...(playedInput.value?{played_on:playedInput.value}:{})}:{}),game:nextGame(),lead,bench:[bench[0]??null,bench[1]??null],outcome:checked?.value||null});
   if(roster()?.id!==target||!scopeValid(credential))return;
   await chooseRoster(result.series_id);if(!scopeValid(credential))return;
   dropPrepared();notice.textContent='第'+result.game+'試合を保存しました。'+(seriesReady?'':' 試合の一覧は「登録済みの相手を読み込む」で確認できます。');
  }catch(e){if(scopeValid(credential)){markUncertain(e,gameError);showError(gameError,e,'試合を保存できませんでした。選出と勝敗は残っています。');}}
 });
 $('tourUseAnalysis').onclick=()=>applyRegistered();
 $('tourClearAnalysis').onclick=clearRegistered;
 $('tourPracticeRegistered').onclick=()=>{
  try{
   if(openRegisteredSelectionPractice(registered))$('practicePick').scrollIntoView({block:'start'});
  }catch(e){showError(notice,e,'登録した6体で選出練習を開けませんでした。');}
 };
 let unresolvedSave=false;
 function markUncertain(e,near){
  if(e?.status&&e.status<500)return;
  unresolvedSave=true;recovery.hidden=false;near?.after(recovery,recoveryHint);
  recoveryHint.textContent='保存結果が不明です。入力は変更せず、先に保存済み一覧を確認してください。自動では再送しません。';
 }
 recovery.onclick=()=>work(async()=>{
  const draft={who:who.value,roster:rosterSelect.value,series:seriesSelect.value,lead,bench:[...bench],role,outcome:root.querySelector('input[name=tourOutcome]:checked')?.value??''};
  const checked=await readOpponents();if(!checked){recoveryHint.textContent='保存状態を確認できませんでした。入力を保ったまま、通信が回復してから確認してください。';return;}
  if(checked&&who.value===draft.who&&rosterSelect.value===draft.roster&&seriesSelect.value===draft.series&&!seriesIsClosed(selectedSeries())){
   lead=draft.lead;bench=draft.bench;role=draft.role;
   for(const field of root.querySelectorAll('input[name=tourOutcome]'))field.checked=field.value===draft.outcome;
   paintGame();
  }
  recoveryHint.textContent='一覧を読み直しました。保存済みの相手・試合を確認し、未登録の場合だけ内容を確認し直してください。';
  unresolvedSave=false;recovery.hidden=true;invalidateCsv();
 });
 const examples={
  rosters:'相手名,ポケモン1,ポケモン2,ポケモン3,ポケモン4,ポケモン5,ポケモン6\nサンプル,ヌオー|マッドショット|アクアテール|ストーンエッジ|1498,マリルリ||||1500,エアームド,ブラッキー,プクリン,オニドリル',
  games:'先発,控え1,控え2,勝敗\nヌオー,マリルリ,エアームド,勝ち\n?,マリルリ,ブラッキー,負け',
  'games-multi':'相手名,セット番号,試合番号,先発,控え1,控え2,勝敗\n見本A,1,1,ヌオー,マリルリ,エアームド,勝ち\n見本B,?, ?,?,マリルリ,ブラッキー,負け',
 };
 function showExample(){
  pgtmNewRosterActive=false;selectedCsvRosters.clear();invalidateCsv();csvError.textContent='';$('tourCsvStatus').textContent='';
  $('tourCsvExample').textContent=examples[csvKind.value];
  $('tourCsvHint').textContent=csvKind.value==='rosters'
   ?'1行に相手名と6体。「種名|通常技|ゲージ技1|ゲージ技2|CP」。末尾のCPは任意。CPだけ分かる場合は「マリルリ||||1500」、種名だけでも登録できます。'
   :csvKind.value==='games-multi'?'複数の登録済み相手をまとめて入力。同名や複数編成で判別できない行は、確認時に編成を選べます。特定できないときは保存せず保留してください。番号不明の試合も記録に残ります。'
   :'1行1試合。相手は上で選択してください。不明は「?」、勝敗は自分視点です。既存の5列形式も使えます。';
 }
 for(const [id,target] of [['tourManualLink','tournamentExport'],['tourVertexLink','tournamentVertexReview'],['tourHistoryLink','tournamentAnalysisHistory']]){
  const link=$(id), panel=$(target);if(!panel)continue;
  link.hidden=false;link.onclick=()=>{
   if(id==='tourHistoryLink'){
    const detail=picking()?null:selectedEvent()?{event_id:selectedEvent(),...(mode.value==='opponent'&&who.value?{opponent_id:who.value}:{})}:memoryId(opponent()?.id);
    panel.dispatchEvent(new CustomEvent('tournament:history-filter',{detail}));
   }else if(seriesReady&&roster()&&registered?.identity!==roster().id){
    applyRegistered(id==='tourManualLink');
   }
   panel.querySelector('details')?.setAttribute('open','');
  };
 }
 showExample();csvKind.onchange=()=>{showExample();csvModeDock();};csv.oninput=()=>{selectedCsvRosters.clear();invalidateCsv();csvError.textContent='';csv.removeAttribute('aria-invalid');$('tourCsvStatus').textContent='';};
 $('tourCopyExample').onclick=async()=>{
  try{await navigator.clipboard.writeText(examples[csvKind.value]);$('tourCsvStatus').textContent='入力例をコピーしました。';}
  catch{$('tourCsvStatus').textContent='入力例からテキストを選択してコピーしてください。';}
 };
 function csvRequest(){
  const kind=csvKind.value, shared={csv:csv.value,...(selectedEvent()?{event_id:selectedEvent()}:{}),...(kind==='rosters'&&pgtmNewRosterActive?{reject_existing_name:true}:{})};
  const bindings=kind==='games-multi'?[...selectedCsvRosters.values()].sort((a,b)=>a.row-b.row):[];
  return {kind,args:kind==='games'?{...shared,roster_id:roster()?.id||null,series_id:null}:
   bindings.length?{...shared,roster_bindings:bindings}:shared};
 }
 function showCsvErrors(errors){
  csvError.replaceChildren();
  if(!Array.isArray(errors)||!errors.length){csv.removeAttribute('aria-invalid');return false;}
  csv.setAttribute('aria-invalid','true');
  csvError.append(node('p','次の行を修正して、もう一度内容を確認してください。'));
  const list=node('ul');
  for(const e of errors){
   const row=node('li',(e.row!=null?e.row+'行目：':'')+(e.message||'項目を確認してください。'));
   const choices=Array.isArray(e.roster_choices)?e.roster_choices:[];
   if(csvKind.value==='games-multi'&&Number.isInteger(e.row)&&choices.length){
    const select=node('select');select.setAttribute('aria-label',e.row+'行目の保存済み編成');
    select.append(opt('この行の編成を選ぶ',''));
    choices.forEach((choice,i)=>{
     const summary=rosterCaption(choice);
     select.append(opt((i+1)+'：'+choice.name+'｜'+summary,String(i)));
    });
    select.onchange=()=>{
     const option=select.value===''?null:choices[Number(select.value)];
     if(option)selectedCsvRosters.set(e.row,{row:e.row,opponent_id:option.opponent_id,roster_id:option.roster_id});
     else selectedCsvRosters.delete(e.row);
     invalidateCsv();
    };
    row.append(select);
   }
   list.append(row);
  }
  csvError.append(list);
  (list.querySelector('select')||csv).focus();return true;
 }
 async function sendCsv(preview){
  const item=csvRequest(), stamp=JSON.stringify(item);
  if(unresolvedSave){go(recovery);return;}
  if(!preview&&approvedCsv!==stamp)return;
  if(!preview&&item.kind==='games-multi'&&approvedGameRosters.length){
   item.args.roster_bindings=approvedGameRosters;
  }
  if(preview)invalidateCsv();
  if(item.kind==='games'&&!item.args.roster_id){showCsvErrors([{message:'先に登録済みの相手と編成を選択してください。'}]);return;}
  const entered=reconnectKey.value.trim();
  const credential=entered||(!csvNeedsKey?registryKey():'');
  if(!credential){invalidateCsv();$('tourCsvStatus').textContent='大会CSVには接続キーが必要です。';promptCsvReconnect();return;}
  reconnectKey.value='';
  try{
   const result=await request(item.kind==='games-multi'?'import-games':'import-'+item.kind,{...item.args,preview},credential);
   if(entered){rejectedRegistryKey=undefined;key=scopeKey=credential;}
   clearCsvReconnect();
   if(stamp!==JSON.stringify(csvRequest()))return;
   if(showCsvErrors(result.errors)){invalidateCsv();return;}
   if(preview){
    approvedCsv=stamp;commitCsv.hidden=false;
    if(item.kind==='games-multi'&&Array.isArray(result.entries)){
     approvedGameRosters=result.entries.map(({row,opponent_id,roster_id})=>({row,opponent_id,roster_id}));
    }
    if(item.kind==='rosters'&&Array.isArray(result.entries)){
     const labels=result.entries.flatMap(r=>{
      const values=(r.slots||[]).filter(s=>Number.isInteger(s.cp)).map(s=>display(s.species)+'：CP '+s.cp);
      return values.length?[node('li',r.name+'：'+values.join('、'))]:[];
     });
     cpPreview.replaceChildren(...labels);cpPreview.hidden=!labels.length;
    }
    $('tourCsvStatus').textContent=result.counts?result.counts.valid+'試合を確認。セット・試合番号が不明：'+result.counts.unassigned+'件。':
     '入力内容を確認しました。登録するには「確認した内容を登録」を押してください。';
   }else{
    invalidateCsv();dropPrepared();$('tourCsvStatus').textContent='CSVの内容を登録しました。';csv.value='';selectedCsvRosters.clear();pgtmNewRosterActive=false;
    const saved=Array.isArray(result.saved)?result.saved.at(-1):null;
    try{
     if(item.kind==='rosters'){
      await refreshOpponents(saved?.opponent_id,saved?.roster_id);
      if(mainBatchStep){
       csvKind.value='games-multi';showExample();csvModeDock();globalCsv.open=true;
       $('tourCsvStatus').textContent='CSVの内容を登録しました。相手の編成を保存済みです。続けて試合CSVを貼り付けられます。';
       go(csv);
      }
     }
     else if(item.kind==='games-multi')await chooseRoster();
     else await chooseRoster(result.series_id||saved?.series_id);
    }catch{
     $('tourCsvStatus').textContent='CSVを登録しました。一覧を更新できなかったため、再登録せず「登録済みの相手を読み込む」でご確認ください。';
    }
   }
  }catch(e){
   if(stamp!==JSON.stringify(csvRequest()))return;
   if(e?.status===401){
    invalidateCsv();
    $('tourCsvStatus').textContent='入力は残っています。接続後に「内容を確認」からやり直せます。';
    showCsvErrors([{message:'大会分析の接続キーを確認できません。（HTTP 401）'}]);
    promptCsvReconnect();return;
   }
   if(!preview&&(!e?.status||e.status>=500)){
    markUncertain(e,$('tourCsvStatus'));
    $('tourCsvStatus').textContent='登録結果は未確認です。入力は残っています。保存済み一覧を確認するまで再送しません。';
   }
   showCsvErrors([{message:e?.message||'CSVを登録できませんでした。入力は残っています。'}]);
  }
 }
 reconnectKey.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();$('tourPreviewCsv').click();}};
 $('tourPreviewCsv').onclick=()=>work(()=>sendCsv(true));
 $('tourSaveCsv').onclick=()=>work(()=>sendCsv(false));
}
setupTournamentRegistry();
