(() => {
 'use strict';
 const registry=$('tournamentRegistry');
 if(!registry||typeof registry.querySelector!=='function'||$('tourDocs'))return;
 const build=(tag,label='',cls)=>node(tag,label||null,cls);
 const section=build('details');section.id='tourDocs';
 const top=build('summary','PDF・写真から相手を追加（任意）');
 const help=build('p','本人が利用を許可された資料のみ。PDF・PNG・JPEGを読み取ります。元資料をVertexには送信しません。');
 const file=build('input');file.type='file';file.id='tourDocsFiles';
 file.accept='.pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg';file.multiple=true;
 const label=build('label','大会資料を選ぶ');label.htmlFor=file.id;
 const actions=build('div',null,'tour-controls');
 const scan=build('button','資料を読み取る');scan.type='button';scan.id='tourDocsScan';
 const status=build('p');status.id='tourDocsStatus';status.setAttribute('role','status');
 const reconnect=build('div');reconnect.id='tourDocsReconnect';reconnect.hidden=true;
 const reconnectLabel=build('label','大会資料の接続キー');reconnectLabel.htmlFor='tourDocsKey';
 const reconnectKey=build('input');reconnectKey.id='tourDocsKey';reconnectKey.type='password';reconnectKey.autocomplete='off';
 reconnectKey.setAttribute('aria-describedby','tourDocsConnectHint');
 const reconnectHint=build('p','アプリに接続するときと同じキーを入力して「資料を読み取る」を押してください。選択したファイルはそのままです。');
 reconnectHint.id='tourDocsConnectHint';
 reconnect.append(reconnectLabel,reconnectKey,reconnectHint);
 let needsKey=false;
 function promptReconnect(){
  needsKey=true;reconnect.hidden=false;reconnectKey.value='';
  status.textContent='PDF・画像の読み取りには接続キーが必要です。';
 }
 const errors=build('div',null,'tour-error');errors.id='tourDocsErrors';errors.setAttribute('role','alert');
 file.setAttribute('aria-describedby',help.id='tourDocsHelp');
 const list=build('div');list.id='tourDocsDrafts';
 const paid=build('details');paid.id='tourDocsVertex';paid.hidden=true;
 const paidSummary=build('summary','Vertexで候補の見直し（任意・API利用料あり）');
 const reviewFileLabel=build('label','Vertexで見直す資料');
 const reviewFile=build('select');reviewFile.id='tourDocsReviewFile';reviewFileLabel.htmlFor=reviewFile.id;reviewFileLabel.append(reviewFile);
 const paidHint=build('p','下に表示したポケモン・技の候補だけを1回送信します。相手名、ファイル名、画像、PDFは送信しません。結果は要確認箇所の目印で、下書きや保存済み記録は変えません。既存の累計API上限に含まれます。');
 const candidateDisplay=build('ol');candidateDisplay.id='tourDocsCandidates';
 const consent=build('input');consent.id='tourDocsConsent';consent.type='checkbox';
 const consentLabel=build('label');consentLabel.append(consent,document.createTextNode(' この候補だけをVertexに送ってよい'));
 const paidControls=build('div',null,'tour-controls');
 const review=build('button','候補を1回送信');review.id='tourDocsReview';review.type='button';
 const paidStatus=build('p');paidStatus.id='tourDocsVertexStatus';paidStatus.setAttribute('role','status');
 file.id='tourDocsFiles';section.setAttribute('aria-labelledby','tourDocsTitle');top.id='tourDocsTitle';
 actions.append(scan);paidControls.append(review);
 paid.append(paidSummary,reviewFileLabel,paidHint,candidateDisplay,consentLabel,paidControls,paidStatus);
 section.append(top,help,label,file,reconnect,actions,status,errors,list,paid);
 const csv=$('tourCsv');if(csv&&csv.parentNode===registry)registry.insertBefore(section,csv);else registry.append(section);
 paidHint.setAttribute('aria-live','off');

 const schema='pokemoniv-tournament-document-candidates-v1', resultSchema='pokemoniv-tournament-document-review-v1';
 const filesMax=4, bytesMax=5*1024*1024, maxSlots=6, maxOpponents=24;
 const knownTypes=new Map([['pdf','application/pdf'],['png','image/png'],['jpg','image/jpeg'],['jpeg','image/jpeg']]);
 const moveFields=['fast','charged1','charged2'];
 const captions=['通常技','ゲージ技1','ゲージ技2'];
 let epoch=0, controller=null, localBusy=false, paidBusy=false, entries=[], flags=new Set(), batch=null, compared=new Set();
 function actionState(){
  scan.disabled=localBusy||!file.files?.length;
  reviewFile.disabled=paidBusy;
  review.disabled=paidBusy||localBusy||!batch||compared.has(reviewFile.value)||!consent.checked;
 }
 function normalizedError(code){
  const labels={
   invalid_input:'指定した内容を確認できませんでした。',
   document_type:'PDF・PNG・JPEGのいずれかを選んでください。',
   document_too_large:'資料を分割するか、解像度を下げてください。',
   document_page_limit:'ページ数が多いため、PDFを分割してください。',
   document_empty:'候補を読み取れませんでした。手入力かCSVを使用してください。',
   document_candidate_unverified:'安全に照合できる候補がありません。手入力かCSVを使用してください。',
   duplicate_request:'同じ候補は送信済みです。もう一度送信していません。',
   disabled:'現在Vertexを利用できません。下書きの確認・登録は続けられます。',
   over_budget:'Vertexの利用上限に達したため送信できません。下書きの確認・登録は続けられます。',
  };
  return labels[code]||'処理を完了できませんでした。手入力かCSVを使用できます。';
 }
 function reportErrors(messages){
  errors.replaceChildren();
  if(!messages.length){file.removeAttribute('aria-invalid');file.setAttribute('aria-describedby','tourDocsHelp');return;}
  file.setAttribute('aria-invalid','true');
  file.setAttribute('aria-describedby','tourDocsHelp tourDocsErrors');
  errors.append(build('p','読み取れなかった資料があります。'));
  const ul=build('ul');for(const msg of messages)ul.append(build('li',msg));
  errors.append(ul);
 }
 function knownSpecies(id){return typeof id==='string'&&Object.hasOwn(catalog,id)?id:null;}
 function usableSlot(input){
  if(!input||!knownSpecies(input.species))return null;
  const data=catalog[input.species], r={species:input.species};
  for(const k of moveFields){const allowed=k==='fast'?data.fastMoves:data.chargedMoves;r[k]=allowed?.includes(input[k])?input[k]:null;}
  if(r.charged2&&r.charged1===r.charged2)r.charged2=null;
  r.cp=Number.isInteger(input.cp)&&input.cp>=10&&input.cp<=99999?input.cp:null;
  return r;
 }
 function shapeCandidate(raw,drafts){
  if(!raw||raw.schema!==schema||!Array.isArray(raw.opponents)||!raw.opponents.length||
     raw.opponents.length!==drafts.length)return null;
  const verified=[];
  for(const [i,item] of raw.opponents.entries()){
   if(item?.opponent!==i+1||!Array.isArray(item.slots)||item.slots.length!==maxSlots)return null;
   const slots=[];
   for(const [j,p] of item.slots.entries()){
    const expected=drafts[i].slots[j];
    if(p===null&&expected===null){slots.push(null);continue;}
    if(!expected||!Array.isArray(p)||p.length!==4||p[0]!==expected.species||
       p[1]!==expected.fast||p[2]!==expected.charged1||p[3]!==expected.charged2)return null;
    slots.push([expected.species,expected.fast,expected.charged1,expected.charged2]);
   }
   verified.push({opponent:i+1,slots});
  }
  return verified;
 }
 function buildBatch(){
  const group=entries.filter(x=>String(x.fileNumber)===reviewFile.value);
  if(!group.length||group.length>maxOpponents||group.some(i=>!i.verified))return null;
  const candidates={schema,opponents:group.map((x,i)=>({opponent:i+1,slots:x.verified.slots}))};
  return candidates.opponents.some(p=>p.slots.some(Boolean))?{candidates,group}:null;
 }
 function describe(row){
  if(!row)return 'ポケモン不明・技は未確定';
  const speciesName=partyDisplay(row.species), values=moveFields.map((k,i)=>captions[i]+'：'+(row[k]?partyMoveLabel(row[k]):'不明'));
  return speciesName+(Number.isInteger(row.cp)?' / CP '+row.cp:'')+' / '+values.join(' / ');
 }
 function paintDrafts(){
  list.replaceChildren();
  for(const [i,draft] of entries.entries()){
   const card=build('details');card.open=entries.length===1;
   card.append(build('summary','候補 '+(i+1)+'：'+(draft.name||'相手名は不明')));
   const pages=draft.pages.length?'・ページ '+draft.pages.join('、'):'';
   card.append(build('p','資料 '+draft.fileNumber+pages+'／認識 '+draft.slots.filter(Boolean).length+'/6体'));
   if(draft.issues.length){
    const warning=build('ul');for(const message of draft.issues)warning.append(build('li',message));
    card.append(warning);
   }
   const body=build('ol');
   for(const [j,slot] of draft.slots.entries()){
    const badge=flags.has((i+1)+':'+(j+1))?'【Vertexの要確認】':'';
    body.append(build('li',badge+describe(slot)));
   }
   card.append(body);
   const handoff=build('button','この候補を編集画面で確認');handoff.type='button';handoff.dataset.draft=String(i+1);
   handoff.onclick=()=>{
    if(!$('tourEditor')?.hidden){status.textContent='入力中の編成があります。先に保存するか閉じてください。この資料の候補は残っています。';return;}
    if(typeof tournamentRegistryUseRoster!=='function'||!tournamentRegistryUseRoster(draft.slots,draft.name)){
     status.textContent='編集画面を開けませんでした。資料の候補は残っています。';return;
    }
    status.textContent='候補 '+(i+1)+' を編集画面に記入しました。未保存です。';
   };
   card.append(handoff);list.append(card);
  }
 }
 function rebuildPaid(resetMenu=false){
  if(resetMenu){
   const ids=[...new Set(entries.map(x=>x.fileNumber))];
   reviewFile.replaceChildren();
   for(const n of ids){
    const group=entries.filter(x=>x.fileNumber===n);
    if(group.every(d=>d.verified)&&group.some(d=>d.slots.some(Boolean)))reviewFile.append(new Option('資料 '+n,String(n)));
   }
   paid.open=false;
  }
  batch=buildBatch();consent.checked=false;paid.hidden=!batch;
  paidStatus.textContent=compared.has(reviewFile.value)?'この資料は確認済みです。':'';
  candidateDisplay.replaceChildren();
  if(batch)for(const [i,p] of batch.candidates.opponents.entries()){
   const row=build('li','匿名の相手 '+(i+1)), candidates=build('ul');
   for(const slot of p.slots)candidates.append(build('li',slot?describe({species:slot[0],fast:slot[1],charged1:slot[2],charged2:slot[3]}):'不明'));
   row.append(candidates);candidateDisplay.append(row);
  }
  actionState();
 }
 function clearAll(){
  epoch++;controller?.abort();
  entries=[];flags=new Set();compared=new Set();reportErrors([]);status.textContent='';
  paintDrafts();rebuildPaid(true);
 }
 function safeDraft(raw,fileNumber){
  const localName=typeof raw?.name==='string'?raw.name.normalize('NFC').trim():'';
  const name=Array.from(localName).length<=40&&!/[\p{C}@]|:\/\//u.test(localName)?localName:'';
  const pages=Array.isArray(raw?.pages)?[...new Set(raw.pages.filter(p=>Number.isInteger(p)&&p>0&&p<=100))].slice(0,20):[];
  const issueLabels={unrecognized_cp:'CPを確認できませんでした。',conflicting_cp:'CPの記載が一致しません。',ambiguous_cp_column:'先頭の数字がCPか確認できないため空欄にしました。'};
  const issues=Array.isArray(raw?.issues)?raw.issues.flatMap(i=>{
   if(typeof i==='string')return [i.slice(0,140)];
   if(!i||!Number.isInteger(i.slot)||i.slot<1||i.slot>maxSlots||!Object.hasOwn(issueLabels,i.reason))return [];
   return [i.slot+'枠目：'+issueLabels[i.reason]+' 必要なら編集画面で入力してください。'];
  }).slice(0,8):[];
  if(!raw||!Array.isArray(raw.slots)||!raw.slots.length||raw.slots.length>maxSlots)return null;
  const slots=Array.from({length:maxSlots},(_,j)=>usableSlot(raw.slots[j]));
  return {name,slots,pages,issues,fileNumber,verified:null};
 }
 async function localExtraction(source,mime,signal,credential){
  const h={'Content-Type':mime,'Authorization':'Bearer '+credential};
  // Same-origin backend only; do not include the filename as a multipart header.
  const response=await fetch('/app-api/tournament-documents',{method:'POST',headers:h,body:source,credentials:'same-origin',signal});
  const payload=await response.json().catch(()=>({}));
  if(!response.ok)throw Object.assign(Error(payload.error||''),{status:response.status});
  return payload;
 }
 function localError(error){
  if(error.status===401)return '接続キーを確認できません。「大会資料の接続キー」欄からやり直してください。';
  if(error.status===403)return '接続先を確認できません。正式なパーティ画面から開いてください。';
  if(error.status===404||error.status===501||error.status===503)return '資料の読み取りは現在使えません。手入力かCSVを使用してください。';
  if(error.status===413)return normalizedError('document_too_large');
  if(error.status===429)return '短時間に操作が重なりました。入力は残っています。';
  return normalizedError(error.message);
 }
 file.onchange=()=>{clearAll();actionState();};
 scan.onclick=async()=>{
  if(localBusy)return;
  const sources=Array.from(file.files||[]);
  if(!sources.length)return;
  if(sources.length>filesMax){reportErrors(['同時に選べるのは '+filesMax+' 件までです。分けて選んでください。']);return;}
  const entered=reconnectKey.value.trim();
  const credential=entered||(!needsKey?key:'');
  if(!credential){promptReconnect();reconnectKey.focus();return;}
  reconnectKey.value='';
  clearAll();
  const stamp=epoch;controller=new AbortController();const pending=controller;
  localBusy=true;status.textContent='資料を読み取っています…';actionState();
  const failures=[];
  try{
   for(const [i,source] of sources.entries()){
    if(stamp!==epoch)break;
    const n=i+1, extension=source.name.toLowerCase().split('.').at(-1), mime=knownTypes.get(extension);
    if(!mime||(source.type&&source.type!==mime)){failures.push('資料 '+n+'：'+normalizedError('document_type'));continue;}
    if(!source.size||source.size>bytesMax){failures.push('資料 '+n+'：空の資料、または5 MiBを超えています。');continue;}
    try{
     const result=await localExtraction(source,mime,pending.signal,credential);
     if(stamp!==epoch)break;
     if(entered)key=credential;
     needsKey=false;reconnect.hidden=true;
     const sourceDrafts=Array.isArray(result.drafts)?result.drafts:[];
     if(sourceDrafts.length>maxOpponents){failures.push('資料 '+n+'：候補が多いため、ページを分割してください。');continue;}
     const parsed=sourceDrafts.map(d=>safeDraft(d,n));
     if(!parsed.length||parsed.some(d=>!d)){failures.push('資料 '+n+'：'+normalizedError('document_empty'));continue;}
     const vetted=shapeCandidate(result.candidates,parsed);
     if(vetted)parsed.forEach((d,j)=>{d.verified=vetted[j];});
     if(entries.length+parsed.length>maxOpponents){failures.push('資料 '+n+'：この回に表示できる相手数を超えました。残りは分けて読み取ってください。');continue;}
     entries.push(...parsed);
    }catch(error){
     if(stamp!==epoch||error.name==='AbortError')continue;
     failures.push('資料 '+n+'：'+localError(error));
     if(error.status===401){promptReconnect();break;}
     if(error.status===403)break;
    }
   }
   if(stamp!==epoch)return;
   reportErrors(failures);paintDrafts();rebuildPaid(true);
   if(needsKey)reconnectKey.focus();
   else status.textContent=entries.length?entries.length+'件の候補を読み取りました。未保存です。':'候補を読み取れませんでした。手入力かCSVを使用できます。';
  }finally{
   if(controller===pending){controller=null;localBusy=false;actionState();}
  }
 };
 reconnectKey.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();scan.click();}};
 const clearPrivate=()=>{file.value='';reconnectKey.value='';needsKey=false;reconnect.hidden=true;clearAll();};
 reviewFile.onchange=()=>rebuildPaid();
 window.addEventListener('pagehide',clearPrivate);
 if(typeof MutationObserver==='function'&&$('workspace')){
  new MutationObserver(()=>{if($('workspace').hidden)clearPrivate();}).observe($('workspace'),{attributes:true,attributeFilter:['hidden']});
 }
 consent.onchange=actionState;
 review.onclick=async()=>{
  if(review.disabled||!batch||!consent.checked)return;
  const stamp=epoch, approved=batch, group=approved.group, source=reviewFile.value, candidates=approved.candidates;
  paidBusy=true;consent.checked=false;paintDrafts();actionState();
  paidStatus.textContent='同意した候補だけを送信しています。';
  try{
   const requestId=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
   const data=await api('tournament-analysis',{operation:'review-document-candidates',request_id:requestId,consent:true,candidates});
   if(stamp!==epoch||batch!==approved)return;
   if(data?.schema!==resultSchema||!['complete','partial'].includes(data.status))throw Error('invalid_input');
   for(const item of Array.isArray(data.flags)?data.flags:[]){
    if(Number.isInteger(item.opponent)&&item.opponent>0&&item.opponent<=group.length&&
       Number.isInteger(item.slot)&&item.slot>0&&item.slot<=maxSlots){
     const displayIndex=entries.indexOf(group[item.opponent-1]);
     if(displayIndex>=0)flags.add((displayIndex+1)+':'+item.slot);
    }
   }
   compared.add(source);paintDrafts();
   paidStatus.textContent=data.status==='partial'?normalizedError(data.reason):flags.size?flags.size+'枠に要確認の目印を付けました。元の候補は変更していません。':'追加の確認箇所は返りませんでした。候補は保存前に確認してください。';
  }catch(error){if(stamp===epoch&&batch===approved)paidStatus.textContent=localError(error);}
  finally{paidBusy=false;actionState();}
 };
 actionState();
})();
