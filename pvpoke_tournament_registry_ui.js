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
 const nav=$('tourManualLink').closest('nav'), flow=node('section');
 const selectionStore='tour-registry-selection-v1';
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
 const analysisTitle=node('h3','3. 分析する');
 const analysisHint=node('p','保存した編成と試合を使い、分析方法を選びます。');
 const recordTitle=node('h3','2. 選出と勝敗を記録');
 const slotsStatus=node('p');slotsStatus.id='tourBo3Slots';
 const proceed=node('h3','1. 相手と6体を選ぶ');
 root.querySelector('.tour-controls').before(proceed);
 nav.before(flow);flow.append(analysisTitle,analysisHint,nav);
 const controls=rosterSelect.closest('.tour-controls');
 const rosterControls=node('div');rosterControls.className='tour-controls';rosterControls.hidden=true;
 rosterControls.append(rosterSelect.closest('label'),$('tourNewVersion'));
 notice.before(rosterControls);
 record.prepend(recordTitle);
 recordTitle.after(controls);
 $('tourPastGames').before(slotsStatus);
 // Keep analysis methods together after the record, above optional CSV.
 $('tourCsv').before(flow);
 analysisHint.after($('tourUseAnalysis'),nav);
 $('tourUseAnalysis').disabled=true;
 $('tourUseAnalysis').after($('tourAnalysisSource'),$('tourPracticeRegistered'),$('tourClearAnalysis'));
 const historyTitle=node('h3','4. 保存済みの分析を見る');
 const history=$('tournamentAnalysisHistory');history?.prepend(historyTitle);
 const historyLink=$('tourHistoryLink');flow.append(historyLink);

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
 function updateSeriesOptions(preferred){
  seriesSelect.replaceChildren(opt('新しいセット',''));
  sets.forEach((s,i)=>seriesSelect.append(opt('セット '+(i+1)+'（'+(s.games?.length||0)+'試合）',stringId(s.id))));
  if(preferred&&sets.some(s=>s.id===preferred))seriesSelect.value=preferred;
 }
 function updateOpponents(preferred,preferredRoster,keepScope=false){
  who.replaceChildren(opt('選択してください',''));
  const totals=new Map(),seen=new Map();
  opponents.forEach(p=>totals.set(p.name,(totals.get(p.name)||0)+1));
  opponents.forEach(p=>{
   const n=(seen.get(p.name)||0)+1;seen.set(p.name,n);
   who.append(opt(p.name+(totals.get(p.name)>1?'（同名 '+n+'）':''),p.id));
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
  items.forEach((r,i)=>rosterSelect.append(opt('編成 '+(i+1),r.id)));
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
  }catch(e){if(version===seriesVersion&&scopeValid(credential))notice.textContent='試合の記録を読み込めませんでした。相手を読み込み直してください。';}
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
  $('tourEditorTitle').textContent=p?'新しい編成を保存':'相手の6体を登録';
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
  if(!Array.isArray(items)||items.length>6||busy)return false;
  openEditor(null,items,alias);return true;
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
 function setBusy(flag){busy=flag;root.setAttribute('aria-busy',String(flag));for(const id of ['tourLoad','tourSaveRoster','tourPreviewCsv','tourSaveCsv'])$(id).disabled=flag;$('tourSaveGame').disabled=flag||!seriesReady;}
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
   if(n!==null&&!notice.textContent.startsWith('試合の記録を'))notice.textContent=n
    ?n+'人の保存済みの相手。'+(who.value?'編成と試合を確認できます。':'相手を選ぶと、編成と試合を表示します。')
    :'保存済みの相手はいません。「新しい相手を登録」から始めてください。';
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
  const active=!workspace?.hidden&&auth?.hidden===true;
  if(!active||scopeKey!==key){
   if(scopeKey!==undefined){
    hideRegistryScope();connectKey.value='';connect.hidden=true;
    rosterDraft=[];slotsEl.replaceChildren();name.value='';editOpponent=null;editor.hidden=true;
    csv.value='';clearCsvReconnect();rosterError.textContent='';csvError.textContent='';
    notice.textContent='';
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
 seriesSelect.onchange=()=>{matchEditVersion++;resetPicks();invalidateCsv();gameError.textContent='';paintGame();rememberSelection();};
 $('tourAdd').onclick=()=>openEditor();
 $('tourNewVersion').onclick=()=>openEditor(opponent(),roster()?.slots||[]);
 $('tourCancelRoster').onclick=()=>{editor.hidden=true;};
 $('tourSaveRoster').onclick=()=>work(async()=>{
  rosterError.textContent='';
  const raw=name.value.trim(), credential=key;
  if(!raw){showError(rosterError,null,'相手識別名を入力してください。');name.focus();return;}
  if(!rosterDraft.every(m=>m.commit()))return;
  try{
   const result=await request('save-roster',{name:raw,opponent_id:editOpponent,slots:rosterDraft.map(({species,fast,charged1,charged2,cp})=>({species,fast,charged1,charged2,...(cp==null||String(cp).trim()===''?{}:{cp})}))});
   if(!scopeValid(credential))return;
   editor.hidden=true;
   try{
    if(await refreshOpponents(result.opponent_id,result.roster_id)===null)return;
    if(!seriesReady){notice.textContent='編成は保存しました。試合の表示に失敗したため、再保存せず読み込み直してください。';return;}
    notice.textContent='相手の編成を保存しました。下の6体から選出を記録できます。';
    $('tourGameTitle').scrollIntoView({block:'nearest'});
   }catch{if(scopeValid(credential))notice.textContent='編成は保存しました。一覧を更新できなかったため、再保存せず読み込み直してください。';}
  }catch(e){if(scopeValid(credential))showError(rosterError,e,'編成を保存できませんでした。入力は残っています。');}
 });
 $('tourLead').onclick=()=>{role='lead';paintGame();};
 $('tourBench').onclick=()=>{role='bench';paintGame();};
 $('tourClearLead').onclick=()=>{if(!seriesReady)return;matchEditVersion++;lead=null;role='bench';paintGame();};
 $('tourOutcomes').addEventListener('change',()=>{matchEditVersion++;});
 $('tourSaveGame').onclick=()=>work(async()=>{
  const target=roster()?.id, credential=key;if(!seriesReady||!target||seriesIsClosed(selectedSeries())||!nextGame())return;
  const checked=root.querySelector('input[name=tourOutcome]:checked');
  gameError.textContent='';
  try{
   const result=await request('save-game',{roster_id:target,series_id:seriesSelect.value||null,game:nextGame(),lead,bench:[bench[0]??null,bench[1]??null],outcome:checked?.value||null});
   if(roster()?.id!==target||!scopeValid(credential))return;
   await chooseRoster(result.series_id);if(!scopeValid(credential))return;
   notice.textContent='第'+result.game+'試合を保存しました。'+(seriesReady?'':' 試合の一覧は「登録済みの相手を読み込む」で確認できます。');
  }catch(e){if(scopeValid(credential))showError(gameError,e,'試合を保存できませんでした。選出と勝敗は残っています。');}
 });
 $('tourUseAnalysis').onclick=()=>applyRegistered();
 $('tourClearAnalysis').onclick=clearRegistered;
 $('tourPracticeRegistered').onclick=()=>{
  try{
   if(openRegisteredSelectionPractice(registered))$('practicePick').scrollIntoView({block:'start'});
  }catch(e){showError(notice,e,'登録した6体で選出練習を開けませんでした。');}
 };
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
    panel.dispatchEvent(new CustomEvent('tournament:history-filter',{detail:memoryId(opponent()?.id)}));
   }else if(seriesReady&&roster()&&registered?.identity!==roster().id){
    applyRegistered(id==='tourManualLink');
   }
   panel.querySelector('details')?.setAttribute('open','');
  };
 }
 showExample();csvKind.onchange=showExample;csv.oninput=()=>{selectedCsvRosters.clear();invalidateCsv();csvError.textContent='';csv.removeAttribute('aria-invalid');$('tourCsvStatus').textContent='';};
 $('tourCopyExample').onclick=async()=>{
  try{await navigator.clipboard.writeText(examples[csvKind.value]);$('tourCsvStatus').textContent='入力例をコピーしました。';}
  catch{$('tourCsvStatus').textContent='入力例からテキストを選択してコピーしてください。';}
 };
 function csvRequest(){
  const kind=csvKind.value, shared={csv:csv.value,...(kind==='rosters'&&pgtmNewRosterActive?{reject_existing_name:true}:{})};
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
     const summary=(choice.slots||[]).map(slot=>display(slot.species)+(slot.cp?' CP'+slot.cp:'')).join('／');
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
    invalidateCsv();$('tourCsvStatus').textContent='CSVの内容を登録しました。';csv.value='';selectedCsvRosters.clear();pgtmNewRosterActive=false;
    const saved=Array.isArray(result.saved)?result.saved.at(-1):null;
    try{
     if(item.kind==='rosters')await refreshOpponents(saved?.opponent_id,saved?.roster_id);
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
   if(!preview&&item.kind!=='games'&&(!e?.status||e.status>=500)){
    $('tourCsvStatus').textContent='登録結果は未確認です。自動では再送していません。再実行する場合は、同じ入力と編成で登録ボタンを押してください。';
   }
   showCsvErrors([{message:e?.message||'CSVを登録できませんでした。入力は残っています。'}]);
  }
 }
 reconnectKey.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();$('tourPreviewCsv').click();}};
 $('tourPreviewCsv').onclick=()=>work(()=>sendCsv(true));
 $('tourSaveCsv').onclick=()=>work(()=>sendCsv(false));
}
setupTournamentRegistry();
