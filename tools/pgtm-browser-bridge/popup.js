'use strict';
const el=id=>document.getElementById(id), origin='https://www.pg-tournament-manager.com', party='https://pokemoniv-web.duckdns.org', storageKey='pgtm_session_v1', ttl=30*60*1000;
const configKey='pgtm_config_v1';
const tabs=chrome.tabs, session=chrome.storage.session;
const exactPath=u=>u.origin===party&&u.pathname==='/app/party';
let current=null, memory=null, running=false, bracket=null;
const message=s=>{el('status').textContent=s;};
function captureCoverage(matches){
 const visible=matches.filter(m=>m.observed?.rosters?.length===2);
 const picks=visible.filter(m=>m.observed.games?.some(g=>
  m.games.some(row=>row.game===g.game)&&g.groups?.some(group=>group.cards?.length===3)));
 if(!visible.length)return '確定した勝敗のみ。編成・選出を確認できる表示は取り込めませんでした。';
 return visible.length+'対戦に編成の確認候補あり。'+
   (picks.length?picks.length+'対戦に選出の確認候補あり（順序不明）。':'選出を確認できる表示はありません。')+
   (visible.length<matches.length?'その他は確認できた勝敗のみ。':'');
}
function setControls(value){
 running=value;el('scan').disabled=value||!current||current.origin!==origin;
 el('bulk').disabled=value||!bracket;el('send').disabled=value||!current||!exactPath(current)||!memory?.matches?.length;
 el('clear').disabled=value;el('name').disabled=value;el('config').disabled=value||!el('name').value.trim();
}
async function setMemory(next){memory=next;await session.set({[storageKey]:next});setControls(running);}
async function clear(){memory=null;bracket=null;await session.remove(storageKey);setControls(running);}
async function init(){
 const [tab]=await tabs.query({active:true,currentWindow:true});
 if(!tab?.id)return;currentId=tab.id;
 try{current=new URL(tab.url);}catch{}
 if(!session){message('このブラウザでは一時保管が利用できません。');return;}
 const values=await session.get([storageKey,configKey]);
 const record=values[storageKey];
 if(values[configKey]?.expires>Date.now())el('name').value=values[configKey].name;
 if(record?.expires>Date.now()){memory=record;el('name').value=record.name;}
 else await session.remove(storageKey);
 if(current&&exactPath(current)){
  const results=await chrome.scripting.executeScript({target:{tabId:currentId},func:()=>document.getElementById('tourPgtmSelf')?.value||''});
  if(results[0]?.result)el('name').value=results[0].result;
 }
 const count=memory?.matches.length||0;
 if(count)message(count+'対戦を一時保管中。記録を転送しても確定保存は行いません。');
 else message(current?.origin===origin?'PGTMのトーナメント表か対戦詳細が対象です。':'公式のPGTMタブで取り込んでから厳選アプリに戻ってください。');
 setControls(false);
}
let currentId;
const scoped=p=>p?.origin===origin&&/^\/ja\/tournaments\/.+/.test(p.pathname);
async function capture(name){
 const t=await tabs.get(currentId);if(!scoped(new URL(t.url)))throw Error('PGTMの対戦ページを開き直してください。');
 // Reuse activeTab and the isolated world; no host or persistent content-script permission.
 await chrome.scripting.executeScript({target:{tabId:currentId},files:['observed.js']});
 const r=await chrome.scripting.executeScript({target:{tabId:currentId},func:capturePgtmVisible,args:[name]});
 if(r.length!==1||!r[0].result)throw Error('PGTMの表示を確認できません。');
 return r[0].result;
}
async function remember(value){
 const old=memory;
 const matches=old?.expires>Date.now()&&old.name===value.name&&old.tournament===value.tournament?old.matches.slice():[];
 const previous=matches.find(m=>m.match===value.match);
 if(previous&&JSON.stringify(previous)!==JSON.stringify(value))
  throw Error('保存中の対戦と表示が変わりました。確認してから一時保管を消してください。');
 if(!previous&&value.series!==null&&matches.some(m=>m.series===value.series&&m.opponent===value.opponent))
  throw Error('同じ相手とラウンドの別対戦があり、自動で同一のセットにできません。');
 if(!previous&&matches.length>=20)throw Error('一時保管は20対戦までです。厳選アプリで確認してください。');
 if(!previous)matches.push(value);
 const packet={name:value.name,tournament:value.tournament,matches,expires:Date.now()+ttl};
 if(JSON.stringify(packet).length>180000)throw Error('一時保管の容量を超えました。読み取り済みの候補は残しています。');
 await setMemory(packet);
}
async function scan(){
 const value=await capture(el('name').value);
 if(value.error)throw Error(value.error);
 if(value.kind==='bracket'){
  bracket=value;el('bulk').hidden=false;
  message(value.links.length+'対戦リンクを確認しました。下のボタンでこのタブを順に開き、見える結果だけ読み取れます。');
 }else{
  await remember(value);
  message(memory.matches.length+'対戦を一時保管しました。'+captureCoverage(memory.matches));
 }
}
// Bounded wait for the active tab to render the visible match card. The user
// selected this tab and this exact link via the earlier browser action.
async function waitForExistingPage(path){
 const expected=new URL(path,origin);
 const ready=await chrome.scripting.executeScript({target:{tabId:currentId},func:(expect)=>new Promise(resolve=>{
  const check=()=>location.origin+location.pathname===expect&&[...document.querySelectorAll('main [data-slot="card-title"]')]
   .some(e=>e.getClientRects().length&&e.innerText.trim()==='ゲーム履歴');
  if(check())return resolve(true);
  const observer=new MutationObserver(()=>{if(check()){observer.disconnect();clearTimeout(timer);resolve(true);}});
  const timer=setTimeout(()=>{observer.disconnect();resolve(false);},4500);
  observer.observe(document.documentElement,{childList:true,subtree:true,attributes:true});
 }),args:[expected.origin+expected.pathname]});
 return ready.length===1&&ready[0].result===true;
}
async function openMatch(path){
 const expected=new URL(path,origin),id=currentId;
 let listener,timer;
 try{
  const loaded=new Promise(resolve=>{
   listener=(changed,info,tab)=>{if(changed===id&&info.status==='complete'){tabs.onUpdated.removeListener(listener);clearTimeout(timer);resolve(tab.url===expected.href);}};
   timer=setTimeout(()=>{tabs.onUpdated.removeListener(listener);resolve(false);},12000);tabs.onUpdated.addListener(listener);
  });
  await tabs.update(id,{url:expected.href});
  return await loaded&&await waitForExistingPage(path);
 }finally{clearTimeout(timer);if(listener)tabs.onUpdated.removeListener(listener);}
}
async function batch(){
 const savedBracket=bracket, name=el('name').value;
 if(!savedBracket)return;
 const t=await tabs.get(currentId);
 if(!scoped(new URL(t.url))||!new URL(t.url).pathname.endsWith('/bracket'))throw Error('対象のトーナメント表をもう一度読み込んでください。');
 for(const [i,path] of savedBracket.links.entries()){
  message((i+1)+' / '+savedBracket.links.length+'：PGTMの表示を読み取り中…');
  if(!await openMatch(path))throw Error('途中の対戦を開けませんでした。読み取り済みの結果は残っています。');
  const value=await capture(name);if(value.error)throw Error(value.error+' 読み取り済みの結果は残っています。');
  if(value.kind!=='match'||value.tournament!==savedBracket.tournament)throw Error('別のページに移動したため停止しました。');
  await remember(value);
 }
 bracket=null;el('bulk').hidden=true;
 message(memory.matches.length+'対戦を一時保管しました。'+captureCoverage(memory.matches)+'厳選アプリへ戻り、拡張から確認画面に渡してください。');
}
async function send(){
 if(!memory||memory.expires<=Date.now())throw Error('一時保管の期限が切れています。');
 const t=await tabs.get(currentId);
 if(!exactPath(new URL(t.url)))throw Error('転送先は厳選アプリのパーティ画面だけです。');
 const result=await chrome.scripting.executeScript({target:{tabId:currentId},func:data=>{
  if(location.origin!=='https://pokemoniv-web.duckdns.org'||location.pathname!=='/app/party')return false;
  const endpoint=document.getElementById('tourPgtm');
  if(!endpoint||document.getElementById('workspace')?.hidden)return false;
  endpoint.dispatchEvent(new CustomEvent('pokemoniv:pgtm-preview',{detail:JSON.stringify(data)}));return true;
 },args:[memory]});
 if(!result[0]?.result)throw Error('厳選アプリが未対応か未接続です。結果はまだ一時保管されています。');
 message('厳選アプリに確認用の候補を送りました。画面で内容を確認してください。');
}
async function act(f){if(running)return;setControls(true);try{await f();}catch(e){message(e.message||'読み取れませんでした。');}finally{setControls(false);}}
el('config').onclick=()=>act(async()=>{
 const name=el('name').value.normalize('NFC').trim();
 if(!name||[...name].length>40||/[\p{C}@]/u.test(name)||name.includes('://'))throw Error('自分の名前を確認してください。');
 await session.set({[configKey]:{name,expires:Date.now()+ttl}});
 message('この名前をこのブラウザ内に30分だけ記憶しました。PGTM公式ページで拡張を開いてください。');
});
el('scan').onclick=()=>act(scan);
el('bulk').onclick=()=>act(batch);
el('send').onclick=()=>act(send);
el('clear').onclick=()=>act(async()=>{await clear();message('一時保管を消しました。');});
el('name').oninput=()=>{bracket=null;el('bulk').hidden=true;setControls(running);};
init().catch(()=>message('拡張の初期化に失敗しました。タブを開き直してください。'));
