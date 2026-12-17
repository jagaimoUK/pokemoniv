(() => {
 'use strict';
 const registry=$('tournamentRegistry');
 if(!registry||$('tourPgtm'))return;
 const base='https://www.pg-tournament-manager.com', incoming='pokemoniv:pgtm-preview';
 const idPattern='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}';
 const idRE=new RegExp('^'+idPattern+'$');
 const urlRE=new RegExp('^/ja/tournaments/('+idPattern+')(?:/bracket|/matches/'+idPattern+')?/?$');
 const text=v=>typeof v==='string'?v.normalize('NFC').trim():'';
 function trainer(v){const s=text(v);return s&&[...s].length<=40&&!/[\p{C}@]/u.test(s)&&!s.includes('://')?s:null;}
 function source(raw){
  try{
   const url=new URL(raw);if(url.origin!==base||url.username||url.password)return null;
   const m=url.pathname.match(urlRE);if(!m)return null;
   return {tournament:m[1],href:base+'/ja/tournaments/'+m[1]+'/bracket'};
  }catch{return null;}
 }
 const panel=node('details');panel.id='tourPgtm';
 const label=node('summary','PGTMから結果を取り込む（PC Chromium試験版）');
 const how=node('p','PGTMへのログインは公式サイトで行います。この画面はパスワードやCookieを読みません。Android Chromeには対応しません。ブラウザ拡張で読み取った確定勝敗を確認し、既存の大会取込に渡せます。');
 const self=node('input');self.id='tourPgtmSelf';self.maxLength=40;self.autocomplete='off';
 const selfLabel=node('label','PGTMの自分の名前（表示どおり）');selfLabel.htmlFor=self.id;selfLabel.append(self);
 const tournament=node('input');tournament.id='tourPgtmUrl';tournament.type='url';tournament.maxLength=300;tournament.autocomplete='off';
 const urlLabel=node('label','PGTMの大会または対戦URL');urlLabel.htmlFor=tournament.id;urlLabel.append(tournament);
 const login=node('a','公式PGTMでログイン');login.href=base+'/ja/login';login.target='_blank';login.rel='noopener noreferrer';
 const open=node('a','公式のトーナメント表を開く');open.id='tourPgtmOpen';open.hidden=true;open.target='_blank';open.rel='noopener noreferrer';
 const links=node('div',null,'tour-controls');links.append(login,open);
 const status=node('p');status.id='tourPgtmStatus';status.setAttribute('role','status');
 tournament.setAttribute('aria-describedby',status.id);self.setAttribute('aria-describedby',status.id);
 const list=node('ul');list.id='tourPgtmRows';
 const stage=node('button','確認した結果を既存の大会取込へ');stage.id='tourPgtmStage';stage.type='button';stage.hidden=true;
 panel.append(label,how,selfLabel,urlLabel,links,status,list,stage);
 const csvPanel=$('tourCsv');if(csvPanel?.parentNode===registry)registry.insertBefore(panel,csvPanel);else registry.append(panel);
 let draft=null;
 function clear(){draft=null;list.replaceChildren();stage.hidden=true;}
 function changed(){
  clear();status.textContent='';
  const u=source(tournament.value);
  if(u){open.href=u.href;open.hidden=false;tournament.removeAttribute('aria-invalid');}
  else{
   open.hidden=true;open.removeAttribute('href');
   if(tournament.value){status.textContent='PGTM公式の大会URLを確認してください。';tournament.setAttribute('aria-invalid','true');}
  }
 }
 function normalizedPacket(raw){
  if(!raw||!Number.isSafeInteger(raw.expires)||raw.expires<=Date.now()||raw.expires>Date.now()+30*60*1000||!trainer(raw.name)||!idRE.test(raw.tournament)||!Array.isArray(raw.matches)||!raw.matches.length||raw.matches.length>20)return null;
  const matches=[],ids=new Set(),seriesKeys=new Set();
  for(const m of raw.matches){
   if(!m||m.kind!=='match'||m.name!==raw.name||m.tournament!==raw.tournament||!idRE.test(m.match)||ids.has(m.match)||
      !trainer(m.opponent)||m.opponent===raw.name||!(m.series===null||(Number.isInteger(m.series)&&m.series>=1&&m.series<=64))||
      !Array.isArray(m.games)||!m.games.length||m.games.length>3)return null;
   ids.add(m.match);
   if(m.series!==null){
    const k=trainer(m.opponent)+'|'+m.series;
    if(seriesKeys.has(k))return null;
    seriesKeys.add(k);
   }
   const seen=new Set(),games=[];
   for(const g of m.games){
    if(!g||!Number.isInteger(g.game)||g.game<1||g.game>3||seen.has(g.game)||![null,'win','loss','draw'].includes(g.outcome))return null;
    seen.add(g.game);games.push({game:g.game,outcome:g.outcome});
   }
   matches.push({opponent:trainer(m.opponent),series:m.series,games});
  }
  return {tournament:raw.tournament,name:trainer(raw.name),matches,expires:raw.expires};
 }
 const outcome={win:'勝ち',loss:'負け',draw:'引分'};
 panel.addEventListener(incoming,event=>{
  clear();panel.open=true;
  if(typeof event.detail!=='string'||event.detail.length>36000){status.textContent='候補の形式を確認できません。';return;}
  let packet;try{packet=normalizedPacket(JSON.parse(event.detail));}catch{}
  const expected=trainer(self.value),u=source(tournament.value);
  if(!packet){status.textContent='候補の形式または対戦の重複を確認してください。';return;}
  if(!expected||expected!==packet.name){status.textContent='指定した自分の名前と一致しません。表記を確認してください。';self.focus();return;}
  if(!u||u.tournament!==packet.tournament){status.textContent='表示中の大会URLと候補が一致しません。';tournament.focus();return;}
  draft=packet;
  for(const row of packet.matches){
   list.append(node('li',row.opponent+'｜'+(row.series===null?'ラウンド不明':'R'+row.series)+'｜'+
    row.games.map(g=>'第'+g.game+'試合 '+(outcome[g.outcome]||'勝敗不明')).join('、')));
  }
  const selected=packet.matches.filter(m=>m.series!==null);
  status.textContent=packet.matches.length+'対戦。編成・先発・控えは今回の取込で確定しません。'+
   (selected.length<packet.matches.length?'ラウンド不明の対戦は保存候補から除外します。':'')+
   '先に相手の6体を登録し、一括取込で内容を確認してください。まだ保存されていません。';
  stage.hidden=!selected.length;
  panel.scrollIntoView({block:'start'});
 });
 function quote(v){const s=String(v);return /[,"\r\n]/.test(s)?'"'+s.replaceAll('"','""')+'"':s;}
 stage.onclick=()=>{
  if(!draft||trainer(self.value)!==draft.name||source(tournament.value)?.tournament!==draft.tournament)return;
  if(draft.expires<=Date.now()){clear();status.textContent='候補の期限が切れました。PGTMから再度取り込んでください。';return;}
  const input=$('tourCsvText'),kind=$('tourCsvKind');
  if(!input||!kind||!csvPanel)return;
  if(input.value.trim()){status.textContent='既存のCSV下書きは上書きしません。先に保存するか、不要な下書きを消してからやり直してください。';return;}
  const rows=draft.matches.filter(m=>m.series!==null).flatMap(m=>m.games.map(g=>[m.opponent,draft.tournament,m.series,g.game,'?','?','?',outcome[g.outcome]||'?'].map(quote).join(',')));
  if(rows.length>64||!rows.length){status.textContent='対象が0件、または一括取込の64試合を超えています。';return;}
  kind.value='games-multi';if(kind.value!=='games-multi')return;
  kind.dispatchEvent(new Event('change',{bubbles:true}));
  input.value=['相手名,大会ID,セット番号,試合番号,先発,控え1,控え2,勝敗',...rows].join('\n');
  input.dispatchEvent(new Event('input',{bubbles:true}));
  csvPanel.open=true;
  status.textContent='確認用CSVを下書きに入れました。「内容を確認」で、登録済みの相手と一致するか確認してください。未保存です。';
  input.focus();
 };
 self.oninput=changed;tournament.oninput=changed;changed();
 window.addEventListener('pagehide',clear);
 if(typeof MutationObserver==='function'&&$('workspace'))
  new MutationObserver(()=>{if($('workspace').hidden){clear();self.value='';tournament.value='';changed();}}).observe($('workspace'),{attributes:true,attributeFilter:['hidden']});
})();
