"""Match record entry candidate; production owner transport intentionally absent."""
MATCH_RECORD_PAGE = '/app/match-record'
HTML = r'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>対戦記録</title><style>
*{box-sizing:border-box}body{margin:0;color:#203833;background:#f2f6f5;font:16px/1.5 system-ui,sans-serif}main{max-width:36rem;margin:auto;padding:12px}h1{font-size:1.5rem}h2{font-size:1.2rem}.card{background:white;padding:12px;border-radius:12px;margin:12px 0}p{margin:6px 0}label{display:grid;gap:4px}input,textarea,select,button{min-height:44px;width:100%;padding:8px;font:inherit}input,select,textarea{min-width:0}button{cursor:pointer}button:disabled{cursor:not-allowed;opacity:.65}.fields,.actions{display:grid;gap:8px}.period{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px;margin:12px 0}.period input{padding:4px}.note{font-size:.9rem;color:#435653}#result:not(:empty){background:#e5eee7;padding:8px;border-radius:6px}.warning{border:1px solid #a36a00;background:#fff9eb;padding:10px;border-radius:6px}[hidden]{display:none!important}dd{white-space:pre-wrap;overflow-wrap:anywhere;margin:0 0 8px}@media(max-width:340px){.period{grid-template-columns:1fr}}
</style></head><body><main><a href="/app/party">← パーティ作成</a><h1>対戦記録</h1>
<p id="owner-state" class="warning" role="status">本人確認済みの接続がないため保存・出力は利用できません。通常の接続キーやブラウザログインでは代替できません。入力はこの画面内のみです。</p><p id="result" role="status" aria-live="polite"></p>
<section class="card" aria-labelledby="raw-title"><h2 id="raw-title">元データを保存</h2><p>全期間の記録を原本CSVで保存します。日時が不明な記録も含みます。原本の変更・再登録はしません。</p><button id="raw-export" type="button" disabled>原本CSVを保存</button></section>
<section class="card" aria-labelledby="csv-title"><h2 id="csv-title">原本CSVから取り込む</h2><p>以前保存した原本CSVを選択します。集計CSVは登録できません。</p><label>原本CSV（1 MiBまで）<input id="csv-file" type="file" accept=".csv,text/csv" disabled></label><div class="actions"><button id="csv-preview" type="button" disabled>内容を確認</button><p id="csv-preview-summary" role="status"></p><button id="csv-import" type="button" disabled>確認した原本を一括登録</button></div><p class="note">同じIDの別内容がある場合は全件中止。確認後も登録時に再照合します。</p></section>
<section class="card" aria-labelledby="report-title"><h2 id="report-title">期間別の集計・印刷</h2><p>日本時間（JST）の集計です。勝敗が確定した記録の割合であり、対戦計算・推定勝率ではありません。</p><div class="period"><label>開始日（含む）<input id="statistics-start" type="date"></label><label>終了日（含まない）<input id="statistics-end" type="date"></label></div><p class="note">空欄は範囲指定なし。期間指定では日時不明の記録を除外します。全期間でも日時不明は勝率の分母に入れません。</p><div class="actions"><button id="summary-export" type="button" disabled>集計CSVを保存</button><button id="print-export" type="button" disabled>印刷用HTMLを保存</button></div><p class="note">印刷用HTMLを開き、ブラウザの印刷メニューからPDFとして保存できます。集計CSVは原本再取込には使えません。</p></section>
<section class="card" aria-labelledby="record-title"><h2 id="record-title">対戦を1戦記録</h2><form id="record-form" class="fields"><label>対戦日<input id="played-at" type="date"></label><label>結果<select id="outcome"><option value="">未入力</option><option value="win">勝ち</option><option value="loss">負け</option><option value="draw">引き分け</option><option value="interrupted">中断</option><option value="unknown">不明</option></select></label><label>メモ<textarea id="notes" maxlength="4000" rows="3"></textarea></label><div class="actions"><button id="save" type="submit" disabled>保存</button><button id="next-record" type="button" disabled>次の記録を入力</button><button id="load" type="button" disabled>保存した記録を確認</button></div><details><summary>詳細：既知の記録をIDで確認</summary><label>記録ID（任意）<input id="lookup-id" maxlength="80" autocomplete="off"></label></details></form><dl id="stored-record" hidden><dt>記録ID</dt><dd id="stored-id"></dd><dt>対戦日</dt><dd id="stored-date"></dd><dt>結果</dt><dd id="stored-outcome"></dd><dt>メモ</dt><dd id="stored-notes"></dd></dl></section>
<section class="card" aria-labelledby="set-title"><h2 id="set-title">対戦を5戦セットで記録</h2><p>実施した試合だけ結果を選びます。未記録は追加されません。実施したが結果が不明なら「不明」を選んでください。</p><p class="note">継続中は入力を保持したまま保存せず進めます。画面を閉じると未保存の入力は消えます。</p><form id="set-form" class="fields" novalidate><label>対戦日（任意）<input id="set-day" type="date"></label><details id="set-common-details"><summary>リーグ・シーズン（任意）</summary><div class="fields"><label>リーグ<input id="set-league" maxlength="100" placeholder="例：スーパーリーグ"></label><label>シーズン<input id="set-season" maxlength="100" placeholder="例：2026年12月"></label></div></details><div id="set-games" class="fields"></div><details id="set-rating-details"><summary>各戦のレート（任意）</summary><p class="note">実際に確認した数値だけ入力します。空欄は不明のままです。セット後の数値を各戦にコピーしません。</p><div id="set-ratings" class="fields"></div></details><div class="actions"><button id="set-save" type="submit" disabled>5戦完了として保存</button><details id="set-partial-details"><summary>終了・中断した未完了セット</summary><p>ここまでの結果を確定します。保存後の追記・完了への変更は未対応です。継続中なら確定せず次の結果を入力してください。</p><button id="set-partial-save" type="button" disabled>未完了記録として確定</button></details><button id="set-next" type="button" disabled>次のセットを入力</button></div></form></section>
</main><script>
'use strict';
// Never acquire credentials from URL fragments, cookies, input fields, storage or globals.
// A separately reviewed first-party auth integration must provide this closure.
const OWNER_TRANSPORT = null;
const field=id=>document.getElementById(id);
const actionIds=['raw-export','summary-export','print-export'];
const PATH='/app-api/match-record';
let ownerReady=typeof OWNER_TRANSPORT==='function', busy=false, active=null, seq=0;
let draftId=makeId(), savedDraft=false;
let setDraftId=newSetId(),savedSet=false,selectedCSV=null,previewFile=null,previewReady=false;
function newSetId(){const id=makeId();return id?'gbl-set-'+id:null;}
const setOutcomeIds=[],setRatingIds=[];
for(let i=1;i<=5;i++){
 const label=document.createElement('label');label.textContent='第'+i+'戦';const select=document.createElement('select');select.id='set-outcome-'+i;setOutcomeIds.push(select.id);
 for(const [value,text] of [['','未記録'],['win','勝ち'],['loss','負け'],['draw','引き分け'],['interrupted','中断'],['unknown','不明']]){const opt=document.createElement('option');opt.value=value;opt.textContent=text;select.append(opt);}
 label.append(select);field('set-games').append(label);
 const ratingLabel=document.createElement('label');ratingLabel.textContent='第'+i+'戦の確認レート';const rating=document.createElement('input');rating.id='set-rating-'+i;rating.type='number';rating.min='0';rating.max='99999';rating.step='1';rating.inputMode='numeric';setRatingIds.push(rating.id);ratingLabel.append(rating);field('set-ratings').append(ratingLabel);
}
const setFields=['set-day','set-league','set-season',...setOutcomeIds,...setRatingIds];
function fileReady(){return !!selectedCSV&&selectedCSV.size>0&&selectedCSV.size<=1048576;}
function invalidatePreview(){previewFile=null;previewReady=false;field('csv-preview-summary').textContent='';}

const urls=new Set();
function makeId(){try{return Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');}catch{return null;}}
function validId(value){return /^[A-Za-z0-9][A-Za-z0-9_:.-]{0,79}$/.test(value);}
function buttons(){
 for(const id of actionIds)field(id).disabled=!ownerReady||busy;
 field('save').disabled=!ownerReady||busy||savedDraft||!draftId;
 field('next-record').disabled=!ownerReady||busy||!savedDraft;
 field('load').disabled=!ownerReady||busy||!(savedDraft||validId(field('lookup-id').value));
 for(const id of ['played-at','outcome','notes'])field(id).disabled=busy||savedDraft;
 field('lookup-id').disabled=busy;
 field('csv-file').disabled=!ownerReady||busy;
 field('csv-preview').disabled=!ownerReady||busy||!fileReady();
 field('csv-import').disabled=!ownerReady||busy||!previewReady||previewFile!==selectedCSV;
 const n=setOutcomeIds.filter(id=>field(id).value).length;
 field('set-save').disabled=!ownerReady||busy||savedSet||!setDraftId||n!==5;
 field('set-partial-save').disabled=!ownerReady||busy||savedSet||!setDraftId||n===0;
 field('set-next').disabled=!ownerReady||busy||!savedSet;
 for(const id of setFields)field(id).disabled=busy||savedSet;

}
function status(text,anchor=null){const el=field('result');if(anchor?.closest('section')&&anchor.tagName==='BUTTON')anchor.insertAdjacentElement('afterend',el);el.textContent=text;}
function hideStored(){field('stored-record').hidden=true;for(const id of ['stored-id','stored-date','stored-outcome','stored-notes'])field(id).textContent='';}
function disableOwner(){ownerReady=false;hideStored();invalidatePreview();buttons();field('owner-state').hidden=false;}
if(ownerReady)field('owner-state').hidden=true;
buttons();
function bounds(){
 const a=field('statistics-start'),b=field('statistics-end');
 if(!a.reportValidity()||!b.reportValidity()||[a.value,b.value].some(v=>v&&!/^\d{4}-\d{2}-\d{2}$/.test(v))||a.value&&b.value&&a.value>=b.value){status('終了日は開始日より後にしてください。');return null;}
 return {start_day:a.value||null,end_day:b.value||null};
}
async function bounded(response,type,cap){
 if(response.redirected)throw Error('response');
 if(!response.ok){const err=Error('http');err.status=response.status;throw err;}
 const mime=response.headers.get('content-type')||'';
 if(mime.split(';')[0].trim().toLowerCase()!==type)throw Error('response');
 const size=response.headers.get('content-length'),encoding=response.headers.get('content-encoding');
 if(size!==null&&(!/^\d+$/.test(size)||Number(size)>cap))throw Error('response');
 if(!response.body)throw Error('response');
 const reader=response.body.getReader();let count=0;const chunks=[];
 try{while(true){const {done,value}=await reader.read();if(done)break;count+=value.byteLength;if(count>cap){await reader.cancel();throw Error('response');}chunks.push(value);}}
 finally{reader.releaseLock();}
 if(count===0||size!==null&&(!encoding||encoding==='identity')&&count!==Number(size))throw Error('response');
 return new Blob(chunks,{type:mime});
}
function saveBlob(blob,name){
 const url=URL.createObjectURL(blob);urls.add(url);
 const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();
 setTimeout(()=>{URL.revokeObjectURL(url);urls.delete(url);},30000);
}
const downloads={raw:{path:PATH+'/export',type:'text/csv',name:'match-records.csv',prefix:'schema,battle_id,',cap:1048576},summary:{path:PATH+'/report-csv',type:'text/csv',name:'match-records-summary.csv',prefix:'schema,raw_schema,',cap:65536},print:{path:PATH+'/report-print',type:'text/html',name:'match-records-print.html',prefix:'<!doctype html>',cap:131072}};
function messageFor(error){switch(error.status){case 401:case 403:disableOwner();return '本人確認済みの接続がありません。入力内容は保持しています。';case 404:disableOwner();return '対戦記録機能を利用できません。入力内容は保持しています。';case 409:return '同じIDに異なる記録があるため保存しませんでした。';case 413:return '対象が大きすぎます。集計の期間を狭めてください。原本は変更しません。';case 429:return '処理が混み合っています。時間を置いて再試行してください。';default:return '通信または出力を確認できません。入力内容や前の記録は保持しています。';}}
async function request(path,payload,consume,onFailure=()=>{}){
 if(!ownerReady||busy||!OWNER_TRANSPORT){status('本人確認済みの接続がありません。');return;}
 const current=++seq;const ctl=new AbortController();active=ctl;const anchor=document.activeElement;busy=true;status('処理中…',anchor);buttons();
 const timer=setTimeout(()=>ctl.abort(),25000);
 try{
  const response=await OWNER_TRANSPORT(path,payload,ctl.signal);
  if(current!==seq||ctl.signal.aborted)return;
  await consume(response,current);
 }catch(error){if(current===seq){onFailure();status(messageFor(error));}}
 finally{clearTimeout(timer);if(current===seq){if(ctl.signal.aborted){onFailure();status('処理時間を超えました。入力内容は保持しています。');}busy=false;active=null;buttons();}}
}
function download(kind){
 const spec=downloads[kind],payload=kind==='raw'?{}:bounds();if(!payload)return;
 request(spec.path,payload,async(response,current)=>{
  const blob=await bounded(response,spec.type,spec.cap);
  if(!(await blob.slice(0,256).text()).startsWith(spec.prefix))throw Error('response');
  if(current!==seq||active?.signal.aborted)return;
  saveBlob(blob,spec.name);
  status(kind==='print'?'印刷用HTMLを保存しました。開いて印刷してください。':kind==='raw'?'全期間の原本CSVを保存しました。':'指定した日本時間の集計CSVを保存しました。');
 });
}
field('raw-export').onclick=()=>download('raw');field('summary-export').onclick=()=>download('summary');field('print-export').onclick=()=>download('print');
field('lookup-id').addEventListener('input',buttons);
field('next-record').onclick=()=>{
 if(!ownerReady||busy||!savedDraft)return;
 draftId=makeId();savedDraft=false;for(const k of ['played-at','outcome','notes','lookup-id'])field(k).value='';
 hideStored();buttons();status('次の記録を入力できます。');
};
field('record-form').addEventListener('submit',event=>{
 event.preventDefault();if(!ownerReady||busy||savedDraft||!draftId)return;
 const record={battle_id:draftId,source:'manual',played_at:field('played-at').value||null,outcome:field('outcome').value||null,notes:field('notes').value.trim()||null};
 request(PATH,{record},async(response,current)=>{
 const data=JSON.parse(await (await bounded(response,'application/json',65536)).text());if(typeof data.created!=='boolean')throw Error('response');
 if(current===seq&&!active?.signal.aborted){savedDraft=true;status(data.created?'保存しました。':'同じ内容が保存済みです。');}});
});
field('load').onclick=()=>{
 const typed=field('lookup-id').value,id=typed||(savedDraft?draftId:null);
 if(!id||!validId(id)){status('記録を確認できません。');return;}
 request(PATH,{battle_id:id},async(response,current)=>{
 if(response.status===404){hideStored();status('このIDの記録は見つかりません。');return;}
 const data=JSON.parse(await (await bounded(response,'application/json',65536)).text()),r=data.record;if(!r||r.battle_id!==id)throw Error('response');if(current!==seq||active?.signal.aborted)return;
 field('stored-id').textContent=r.battle_id;field('stored-date').textContent=r.played_at||'不明';field('stored-outcome').textContent=({win:'勝ち',loss:'負け',draw:'引き分け',interrupted:'中断',unknown:'不明'})[r.outcome]||'不明';field('stored-notes').textContent=r.notes||'未入力';field('stored-record').hidden=false;status('記録を取得しました。');});
};

function verifiedCount(data,expected=null){if(!Number.isSafeInteger(data?.inserted)||data.inserted<0||!Number.isSafeInteger(data?.unchanged)||data.unchanged<0||expected!==null&&data.inserted+data.unchanged!==expected)throw Error('response');return data;}
field('csv-file').addEventListener('change',()=>{selectedCSV=field('csv-file').files?.[0]||null;invalidatePreview();buttons();if(selectedCSV&&!fileReady())status('原本CSVは1 MiB以内のファイルを選択してください。');});
field('csv-preview').onclick=()=>{
 if(!ownerReady||busy||!fileReady())return;const f=selectedCSV;invalidatePreview();
 request(PATH+'/import-preview',f,async(response,current)=>{
  const d=JSON.parse(await (await bounded(response,'application/json',65536)).text());
  const names=['would_insert','new_candidates','unchanged','conflicts','non_manual'];
  if(d.schema!=='match-record-import-preflight-v1'||!['ready','blocked'].includes(d.status)||d.writes!==0||names.some(k=>!Number.isSafeInteger(d[k])||d[k]<0||d[k]>5000)||d.status==='ready'&&(d.conflicts!==0||d.non_manual!==0||d.would_insert!==d.new_candidates)||d.status==='blocked'&&d.would_insert!==0)throw Error('response');
  if(current!==seq||active?.signal.aborted||selectedCSV!==f)return;
  previewFile=f;previewReady=d.status==='ready';field('csv-preview-summary').textContent=`新規候補 ${d.new_candidates}件、保存済み ${d.unchanged}件、競合 ${d.conflicts}件、非手動 ${d.non_manual}件。${previewReady?'登録内容を確認してください。':'競合等があるため登録できません。'}`;status('事前確認のみ。記録は変更していません。');
 },invalidatePreview);
};
field('csv-import').onclick=()=>{
 if(!ownerReady||busy||!fileReady()||!previewReady||previewFile!==selectedCSV)return;
 const f=selectedCSV;
 // A separately reviewed owner transport must send the original Blob as text/csv.
 request(PATH+'/import',f,async(response,current)=>{const data=verifiedCount(JSON.parse(await (await bounded(response,'application/json',65536)).text()));if(current!==seq||active?.signal.aborted)return;invalidatePreview();status('新規 '+data.inserted+'件、保存済み '+data.unchanged+'件。原本は変更していません。');},invalidatePreview);
};
for(const id of setFields)field(id).addEventListener('change',buttons);
field('set-next').onclick=()=>{if(!ownerReady||busy||!savedSet)return;setDraftId=newSetId();savedSet=false;for(const id of setFields)field(id).value='';buttons();status('次のセットを入力できます。');};
function submitSet(state){
 if(!ownerReady||busy||savedSet||!setDraftId)return;
 const day=field('set-day');if(!day.reportValidity())return;
 const anchor=document.activeElement;
 for(let i=0;i<5;i++){const r=field(setRatingIds[i]);if(r.validity.badInput||r.value!==''&&(!r.checkValidity()||!field(setOutcomeIds[i]).value)){r.closest('details').open=true;status('第'+(i+1)+'戦のレートを確認してください。結果未記録の場合はレートも空欄にします。',anchor);return;}}
 const league=field('set-league').value.trim()||null,season=field('set-season').value.trim()||null;
 const records=setOutcomeIds.flatMap((id,i)=>{const outcome=field(id).value,r=field(setRatingIds[i]);return outcome?[{battle_id:setDraftId+':'+(i+1),source:'manual',played_at:day.value||null,league,season,rating:r.value===''?null:Number(r.value),set_id:setDraftId,set_position:i+1,set_status:state,outcome}]:[];});
 if(!records.length||state==='complete'&&records.length!==5||!['complete','incomplete'].includes(state))return;
 request(PATH,{set_records:records},async(response,current)=>{const data=verifiedCount(JSON.parse(await (await bounded(response,'application/json',65536)).text()),records.length);if(current!==seq||active?.signal.aborted)return;savedSet=true;status((state==='complete'?'完了セットとして保存しました。':'未完了記録として保存しました。後からの追記・完了変更は未対応です。')+' 新規 '+data.inserted+'戦、保存済み '+data.unchanged+'戦。');});
}
field('set-form').addEventListener('submit',event=>{event.preventDefault();submitSet('complete');});
field('set-partial-save').onclick=()=>submitSet('incomplete');
window.addEventListener('pagehide',()=>{seq++;active?.abort();active=null;busy=false;disableOwner();for(const url of urls)URL.revokeObjectURL(url);urls.clear();});
</script></body></html>'''
