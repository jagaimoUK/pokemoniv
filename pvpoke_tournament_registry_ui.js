let tournamentRegistryUseRoster=()=>false;
let getTournamentRegisteredInput=()=>null;
let launchTournamentRehearsalRoster=async()=>false;
let resolvePgtmRegisteredRoster=async()=>null;
let preparePgtmNewRoster=()=>null;
let guardPgtmNewRosterDraft=()=>false;
function setupTournamentRegistry(){
 const root=$('tournamentRegistry');
 if(!root||typeof root.querySelector!=='function')return;
 const load=$('tourLoad'),who=$('tourOpponent'),rosterSelect=$('tourRoster'),seriesSelect=$('tourSeries');
 const editor=$('tourEditor'),slotsEl=$('tourSlots'),name=$('tourName'),notice=$('tourNotice');
 const rosterError=$('tourRosterError'),gameError=$('tourGameError'),csvError=$('tourCsvError');
 const record=$('tourRecords'),pickBox=$('tourPicks'),csv=$('tourCsvText'),csvKind=$('tourCsvKind'),commitCsv=$('tourSaveCsv');
 let opponents=[],sets=[],unassigned=[],rosterDraft=[],editOpponent=null,seriesVersion=0,approvedCsv=null,registered=null;
 let busy=false,lead=null,bench=[],role='lead',seriesReady=false;
 let scopeKey,autoStarted=false,listVersion=0,matchEditVersion=0;
 const selection=$('selection'),workspace=$('workspace'),auth=$('auth');
 const scopeValid=credential=>key===credential&&!workspace?.hidden&&auth?.hidden===true;
 const selectable=()=>!selection?.hidden&&!workspace?.hidden&&auth?.hidden===true;
 const nav=$('tourManualLink').closest('nav');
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
  if(!seriesReady||!scopeValid(key))return;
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
 const analysisHint=node('p','対象を選ぶと、同じ登録データをAPIなし版とVertex版で使えます。');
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
 function addEvent(id,label=id){const prior=[...eventSelect.options].find(x=>x.value===id);if(prior)prior.text=label;else eventSelect.append(new Option(label,id));}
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
  const credential=key,version=++eventListVersion;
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
    for(const id of old.event_ids||[])if(typeof id==='string'&&!savedIds.has(id))addEvent(id,'大会名未記録（'+id+'）');
   }catch(e){if(!scopeValid(credential)||version!==eventListVersion)return;eventStatus.textContent='登録済み大会を表示しました。一部の旧大会は読み込めませんでした。';return;}
   eventStatus.textContent=eventSelect.options.length>1?'対象大会を選んでください。':'名前付きの大会記録がまだありません。';
  }catch(e){if(scopeValid(credential))eventStatus.textContent=e.message;}
 });
 eventUse.onclick=()=>work(async()=>{
  const name=eventNew.value.trim(),date=eventDate.value,credential=key;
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
  try{if(scopeValid(key)&&id)sessionStorage.setItem(eventSelectionStore,id);else if(scopeValid(key))sessionStorage.removeItem(eventSelectionStore);}catch{}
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
 const modeLabel=node('label','集計する範囲'),mode=node('select');mode.id='tourEventAnalysisScope';modeLabel.htmlFor=mode.id;modeLabel.append(mode);
 mode.append(new Option('大会全体','event'),new Option('選択中の相手だけ','opponent'));
 const review=makeButton('tourPrepareEventAnalysis','登録済みの試合を集計');
 const eventAnalysisStatus=node('p');eventAnalysisStatus.id='tourEventAnalysisStatus';eventAnalysisStatus.setAttribute('role','status');
 const facts=node('div');facts.id='tourEventSummary';
 const raw=node('details');raw.id='tourEventExport';raw.hidden=true;raw.append(node('summary','APIなし版：匿名の分析データを確認・コピー'));
 const rawLabel=node('label','コピーする匿名データ'),rawArea=node('textarea');rawArea.id='tourEventReport';rawArea.rows=4;rawArea.readOnly=true;rawLabel.htmlFor=rawArea.id;
 const copy=makeButton('tourCopyEventAnalysis','匿名の分析データをまとめてコピー');raw.append(rawLabel,rawArea);
 const results=node('div');results.id='tourEventAnalysisResults';results.setAttribute('aria-live','polite');
 const optGroup=node('div');optGroup.className='tour-controls';
 const ai=makeButton('tourRunEventAnalysis','同意したデータをVertexで分析（1回）');
 const consentLabel=node('label','匿名の大会データをVertexに送ることに同意'),consent=node('input');consent.id='tourEventVertexConsent';consent.type='checkbox';consentLabel.htmlFor=consent.id;consentLabel.prepend(consent);
 const budgetStatus=node('p');budgetStatus.id='tourEventVertexBudget';budgetStatus.setAttribute('role','status');
 const methods=node('div');methods.id='tourEventMethods';methods.hidden=true;
 methods.append(copy,raw,consentLabel,ai,budgetStatus,results);optGroup.append(modeLabel,review);
 batch.append(optGroup,eventAnalysisStatus,facts,methods);stageAnalysis.insertBefore(batch,historyLink);
 const practiceCards=node('div');practiceCards.id='tourEventPracticeCards';stagePractice.append(practiceCards);
 let prepared=null,eventRunVersion=0,eventWorking=false;
 const wholePlan=()=>({event_id:selectedEvent(),...(mode.value==='opponent'&&who.value?{opponent_id:who.value}:{}),
  own:Array.from({length:6},(_,i)=>{const m=getMon()[i];return m?.species?{species:m.species,fast:m.fast||null,charged1:m.charged1||null,charged2:m.charged2||null}:null;})});
 const eqPlan=state=>state===JSON.stringify(wholePlan());
 const paintButtons=()=>{
  const eligibility=prepared?.payload.vertex_eligible===true;
  ai.disabled=eventWorking||!prepared||!consent.checked||!eligibility;
  consent.disabled=eventWorking||!eligibility;review.disabled=eventWorking;copy.disabled=!prepared;
 };
 function dropPrepared(message=''){
  ++eventRunVersion;prepared=null;methods.hidden=true;raw.hidden=true;rawArea.value='';
  consent.checked=false;results.replaceChildren();facts.replaceChildren();practiceCards.replaceChildren();
  practiceAdvice.textContent='相手・試合を集計すると、ここに練習への入口が出ます。';
  if(message)eventAnalysisStatus.textContent=message;paintButtons();
 }
 eventSelect.addEventListener('change',()=>dropPrepared('対象大会を変更しました。必要なときに集計してください。'));
 mode.addEventListener('change',()=>dropPrepared('集計範囲を変更しました。'));
 who.addEventListener('change',()=>{if(mode.value==='opponent')dropPrepared('集計する相手を変更しました。');});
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
 const moveKnown=(rows)=>Array.isArray(rows)&&rows.length===6&&rows.every(x=>!!x?.fast&&!!x?.charged1);
 const renderFacts=(payload)=>{
  const data=payload.summary||{},groups=Array.isArray(payload.groups)?payload.groups:[],tasks=Array.isArray(payload.practice)?payload.practice:[];
  facts.replaceChildren(node('p',numeric(data.opponents)+'人・'+numeric(data.roster_versions)+'編成・'+numeric(data.games)+'試合。結果不明 '+numeric(data.outcome_unknown)+'、観測できた先発 '+numeric(data.lead_known)+'。'));
  if(groups.length)facts.append(eventTable('相手ごとの記録',['相手と編成','試合','自分の結果'],groups.map(g=>[(g.name||'相手名未記録')+(groups.filter(x=>x.name===g.name).length>1?'（'+rosterCaption(g)+'）':''),g.sample?.games===0?'未記録':numeric(g.sample?.games),g.sample?.games===0?'不明':outcomeText(g.sample)])));
  const counts=Array.isArray(data.frequencies)?data.frequencies:[];
  for(const [seen,known,label] of [['lead_seen','lead_known','確認できた相手の先発'],['trio_seen','trio_known','確認できた相手の選出']]){
   const entries=counts.filter(r=>r[known]>0).sort((a,b)=>b[seen]-a[seen]).slice(0,6);
   if(entries.length)facts.append(eventTable(label,['ポケモン','観測された試合／判明した試合'],entries.map(r=>[partyDisplay(r.species),numeric(r[seen])+'／'+numeric(r[known])])));
   else facts.append(node('p',label+'：記録なし。観測できた控えだけの試合を、先発や3体の確定に使っていません。'));
  }
  if(data.unassigned)facts.append(node('p','セット・試合番号を特定できない '+numeric(data.unassigned)+'件も、この大会に属すると確認できたため、分かっている内容を集計しています。'));
  if(data.unverified)facts.append(node('p','記録を照合できなかった '+numeric(data.unverified)+'件は集計していません。'));
  const missing=Math.max(0,opponents.length-new Set(groups.map(r=>r.opponent_id).filter(Boolean)).size);
  if(mode.value==='event'&&missing)facts.append(node('p','この集計に含まれない登録済み相手：'+missing+'人。他大会・大会未設定・試合未記録の相手を含みます。'));
  practiceAdvice.replaceChildren();
  const lines=node('ul');
  if(tasks.length){
   for(const task of tasks.slice(0,3)){
    const group=groups.find(g=>g.id===task.evidence_id||g.roster_id===task.roster_id);
    const lead=task.opponent_lead?partyDisplay(task.opponent_lead)+'を先発で見た試合から、初手を1枠だけ変えて比較。':'先発が不明なので、まず選出順が確認できる試合を1件記録。';
    lines.append(node('li',(group?.name||'負けを記録した相手')+'：'+lead+' 観測からの練習課題で、実戦の勝ち筋は未確認です。'));
   }
  }else{
   lines.append(node('li','敗戦が保存されていないか、練習対象を確認できません。勝敗と先発・控えの欠落を先に埋めてください。'));
  }
  practiceAdvice.append(lines);jumpPractice.hidden=!tasks.length;
  practiceCards.replaceChildren();
  for(const task of tasks.slice(0,8)){
   const group=groups.find(g=>g.id===task.evidence_id||g.roster_id===task.roster_id);
   const title=(group?.name||'記録した相手');
   const item=node('article');item.append(node('h4',title),node('p',outcomeText(task.sample)+'。'+(task.opponent_lead?'先発：'+partyDisplay(task.opponent_lead):'先発は未確認')));
   if(task.selection_practice_ready===true&&moveKnown(task.opponent_members)){
    const action=makeButton('tourEventPractice'+practiceCards.children.length,title+'の6体で選出を練習');
    action.onclick=async()=>{
     if(!prepared||!eqPlan(prepared.stamp))return;
     const snapshot=prepared;action.disabled=true;
     try{
      if(!await launchTournamentRehearsalRoster(task,()=>prepared===snapshot&&eqPlan(snapshot.stamp)))budgetStatus.textContent='選出練習を開けませんでした。';
     }catch(e){if(prepared===snapshot)budgetStatus.textContent=e.message;}
     finally{action.disabled=false;}
    };item.append(action);
   }else item.append(node('p','技構成が揃っていないため、この相手の選出練習はまだできません。'));
   const match=group?.matches?.find(m=>m.id===task.evidence_id);
   if(match&&typeof mountTournamentWinningLine==='function'){
    const open=makeButton('tourOpenWinningLine'+practiceCards.children.length,'観測済みの対戦を開く');
    const host=node('section');host.className='tour-winning-line';host.hidden=true;
    open.onclick=()=>{
     if(!prepared||!eqPlan(prepared.stamp))return;
     const snapshot=prepared,credential=key;
     const current=()=>prepared===snapshot&&scopeValid(credential)&&eqPlan(snapshot.stamp);
     host.hidden=false;
     mountTournamentWinningLine(host,{group,match,isCurrent:current,
      verifyEvidence:async()=>current()&&(await request('prepare-event-analysis',JSON.parse(snapshot.stamp),credential)).digest===snapshot.payload.digest&&current(),
      ...(task.selection_practice_ready===true?{openRegisteredPractice:async()=>{
       try{if(current()&&!await launchTournamentRehearsalRoster(task,current)&&current())budgetStatus.textContent='選出練習を開けませんでした。';}
       catch(e){if(current())budgetStatus.textContent=e.message;}
      }}:{})});
    };
    item.append(open,host);
   }
   practiceCards.append(item);
  }
 };
 review.onclick=async()=>{
  const plan=wholePlan(),stamp=JSON.stringify(plan),credential=key;
  if(!plan.event_id){eventAnalysisStatus.textContent='最初に分析対象の大会を選んでください。';return;}
  if(mode.value==='opponent'&&!plan.opponent_id){eventAnalysisStatus.textContent='選出を記録する相手を選んでください。';return;}
  const cached=prepared?.stamp===stamp;
  if(!cached)dropPrepared();else{++eventRunVersion;consent.checked=false;}
  const version=eventRunVersion;eventWorking=true;eventAnalysisStatus.textContent='保存済みの編成と試合を集計中…';paintButtons();
  try{
   const payload=await request('prepare-event-analysis',plan,credential);
   if(version!==eventRunVersion||!scopeValid(credential)||!eqPlan(stamp))return;
   if(typeof payload?.digest!=='string'||typeof payload.report!=='object'||!payload.report)throw Error('大会の集計を確認できませんでした。');
   prepared={payload,stamp};rawArea.value=JSON.stringify(payload.report,null,2);raw.hidden=false;methods.hidden=false;
   renderFacts(payload);
   eventAnalysisStatus.textContent='この集計は登録された試合だけが対象です。勝率の予測ではありません。';
   budgetStatus.textContent=payload.vertex_eligible===true?'Vertexは同意して押したときだけ送信します。':'この集計はVertexで送信できません。APIなし版は引き続き使えます。';
  }catch(e){if(version===eventRunVersion&&scopeValid(credential)){
   if([401,403].includes(e?.status)){dropPrepared('大会分析の接続を確認できません。既存の集計の表示を閉じました。');}
   else eventAnalysisStatus.textContent=(e.message||'集計を更新できませんでした。')+(cached?' 前回この条件で確認したAPIなし出力は利用できます。':'');
  }}
  finally{eventWorking=false;paintButtons();}
 };
 copy.onclick=async()=>{
  if(!prepared||!eqPlan(prepared.stamp)){dropPrepared('自分のパーティ・大会・相手が変わりました。集計し直してください。');return;}
  try{await navigator.clipboard.writeText(rawArea.value);eventAnalysisStatus.textContent='匿名の大会分析データをコピーしました。';}
  catch{raw.open=true;rawArea.focus();rawArea.select();eventAnalysisStatus.textContent='表示した匿名データを手動でコピーしてください。';}
 };
 ai.onclick=async()=>{
  if(ai.disabled||!prepared||!consent.checked)return;
  if(!eqPlan(prepared.stamp)){dropPrepared('自分のパーティ・大会・相手が変わりました。送信していません。');return;}
  const snapshot=prepared,credential=key,request_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
  eventWorking=true;consent.checked=false;paintButtons();budgetStatus.textContent='同意したデータを1回分析中…';
  try{
   const result=await request('run-event-vertex-review',{...wholePlan(),digest:snapshot.payload.digest,request_id,consent:true},credential);
   if(prepared!==snapshot||!scopeValid(credential)||!eqPlan(snapshot.stamp))return;
   if(result?.status!=='complete'||!result.analysis)throw Error(result?.reason==='budget_limit'?'Vertexの予算上限に達しました。':'Vertexの分析結果を確認できませんでした。');
   const labels={lead_pressure:'先発への圧力',shield_draw:'シールド消費',switch_timing:'交代のタイミング',limited_evidence:'根拠不足'};
   const rows=(result.analysis.hypotheses||[]).map(h=>[labels[h.kind]||'仮説',(h.evidence||[]).join('、')||'なし',(h.counterexamples||[]).join('、')||'なし']);
   results.replaceChildren(node('p','以下は観測に基づく仮説です。勝率ではありません。'),eventTable('Vertexの仮説',['観点','根拠','反例'],rows));
   budgetStatus.textContent=result.history_saved?'分析を履歴に保存しました。':'分析結果を表示しました。履歴保存は未確認です。';
  }catch(e){if(prepared===snapshot&&scopeValid(credential))budgetStatus.textContent=(e.message||'Vertexを利用できません。')+' 保存済み記録とAPIなし版は利用できます。自動では再送しません。';}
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


 const request=(operation,args={},credential=key)=>api('tournament-analysis',{operation,...args},credential);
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
  const scope=key;if(!scope)return null;
  const data=await request('list-opponents',{},scope);
  if(key!==scope||$('workspace')?.hidden)return null;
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
  const totals=new Map(),seen=new Map();
  opponents.forEach(p=>totals.set(p.name,(totals.get(p.name)||0)+1));
  opponents.forEach(p=>{
   const n=(seen.get(p.name)||0)+1;seen.set(p.name,n);
   who.append(opt(p.name+(totals.get(p.name)>1?'（同名 '+n+'｜'+rosterCaption(p.rosters?.[0])+'）':''),p.id));
  });
  if(opponents.some(x=>x.id===preferred))who.value=preferred;
  if(!keepScope)return chooseOpponent(preferredRoster);
 }
 async function refreshOpponents(preferred=who.value,preferredRoster=rosterSelect.value,confirmed=null){
  const version=seriesVersion, edits=matchEditVersion, requestId=++listVersion, credential=key;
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
  items.forEach((r,i)=>rosterSelect.append(opt('編成 '+(i+1)+'：'+rosterCaption(r),r.id)));
  if(items.some(r=>r.id===preferred))rosterSelect.value=preferred;
  else if(items.length===1)rosterSelect.value=items[0].id;
  const saved=readSelection();
  return chooseRoster(who.value===saved.who&&rosterSelect.value===saved.roster?saved.series:'');
 }
 async function chooseRoster(preferredSeries=''){
  const id=roster()?.id, version=++seriesVersion, credential=key;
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
  registered={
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
  const credential=key, expected=listVersion+1;notice.textContent='保存済みの相手を読み込み中…';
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
    hideRegistryScope();connect.hidden=false;
    notice.textContent='本人の接続を確認できません。保存済みの相手を表示するには接続し直してください。';
   }else notice.textContent='保存済みの相手を表示できませんでした。「登録済みの相手を読み込む」で再確認できます。';
  }}
 }
 function hideRegistryScope(){
  listVersion++;seriesVersion++;opponents=[];sets=[];unassigned=[];seriesReady=false;
  void updateOpponents('','');
 }
 connect.onsubmit=e=>{
  e.preventDefault();void work(async()=>{
   const entered=connectKey.value.trim(), previous=key;
   connectKey.value='';
   if(!entered){connectKey.focus();return;}
   connectButton.disabled=true;
   try{
    // Keep authorization identical to manual entry: a validated explicit key
    // lives in this document only, never in browser storage or a URL.
    const confirmed=await request('list-opponents',{},entered);
    if(!scopeValid(previous))return;
    key=entered;scopeKey=key;await readOpponents(confirmed);
   }catch(e){if(scopeValid(previous))notice.textContent=e?.status===401||e?.status===403
     ?'接続キーを確認できませんでした。入力を確認してください。':'接続できませんでした。時間をおいてもう一度お試しください。';}
   finally{connectButton.disabled=false;}
  });
 };

 function autoRestore(){
  if(!selection?.hidden){
   paintOwn();
   if(prepared&&!eqPlan(prepared.stamp))dropPrepared('自分のパーティまたは分析対象が変わりました。集計し直してください。');
  }
  const active=!workspace?.hidden&&auth?.hidden===true;
  if(!active||scopeKey!==key){
   if(scopeKey!==undefined){
    hideRegistryScope();connectKey.value='';connect.hidden=true;
    rosterDraft=[];slotsEl.replaceChildren();name.value='';editOpponent=null;editor.hidden=true;
    csv.value='';clearCsvReconnect();rosterError.textContent='';csvError.textContent='';
    notice.textContent='';dropPrepared();eventListVersion++;eventSelect.value='';eventNew.value='';eventDate.value='';eventSelect.replaceChildren(new Option('大会を指定しない（試合記録は大会未設定）',''));explainEvent();
   }
   autoStarted=false;scopeKey=active?key:undefined;
  }
  if(!selectable()||autoStarted)return;
  autoStarted=true;void readOpponents();
 }
 if(typeof MutationObserver==='function'&&selection&&workspace&&auth){
  const observer=new MutationObserver(autoRestore);
  [selection,workspace,auth].forEach(el=>observer.observe(el,{attributes:true,attributeFilter:['hidden']}));
  autoRestore();
 }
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
  const raw=name.value.trim(), credential=key;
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
  const target=roster()?.id, credential=key;if(!seriesReady||!target||seriesIsClosed(selectedSeries())||!nextGame())return;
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
    panel.dispatchEvent(new CustomEvent('tournament:history-filter',{detail:selectedEvent()?{event_id:selectedEvent(),...(mode.value==='opponent'&&who.value?{opponent_id:who.value}:{})}:memoryId(opponent()?.id)}));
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
  const credential=entered||(!csvNeedsKey?key:'');
  if(!credential){invalidateCsv();$('tourCsvStatus').textContent='大会CSVには接続キーが必要です。';promptCsvReconnect();return;}
  reconnectKey.value='';
  try{
   const result=await request(item.kind==='games-multi'?'import-games':'import-'+item.kind,{...item.args,preview},credential);
   if(entered){key=credential;scopeKey=key;}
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
