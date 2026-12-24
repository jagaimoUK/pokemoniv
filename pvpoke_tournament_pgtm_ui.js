(() => {
 'use strict';
function preparePgtmObservedParty(input, expectedName) {
 const normalize = value => typeof value === 'string' ? value.normalize('NFC').trim() : '';
 const safe = (value, max=90) => {
  const t=normalize(value);
  return t && [...t].length<=max && !/[\p{C}|]/u.test(t) && !t.includes('://') ? t : null;
 };
 const trainer=v=>{const t=safe(v,40);return t&&!t.includes('@')?t:null;};
 const cpOf=v=>{
  if(v==null)return null;
  if(typeof v!=='string')return undefined;
  if(normalize(v)==='')return null;
  const m=normalize(v).match(/^CP\s*([1-9]\d{0,4})$/i);
  if(!m)return undefined;
  return Number(m[1]);
 };
 const identity=p=>{
  if(!p||typeof p!=='object'||(p.form!=null&&typeof p.form!=='string'))return null;
  const species=safe(p.species),form=p.form==null||normalize(p.form)===''?null:safe(p.form);
  if(!species||(p.form!=null&&normalize(p.form)!==''&&!form))return null;
  const cp=cpOf(p.cpLabel);
  if(cp===undefined)return null;
  const icon=p.iconIdentity==null?null:safe(p.iconIdentity);
  if(p.iconIdentity!=null&&!icon)return null;
  return {species,form,cp,icon};
 };
 const own=trainer(expectedName);
 if(!own||!Array.isArray(input?.rosters)||input.rosters.length!==2)return null;
 const rosters=input.rosters.map(row=>{
  const player=trainer(row?.player);
  if(!player||!Array.isArray(row.cards)||row.cards.length!==6)return null;
  const cards=row.cards.map(raw=>{
   const item=identity(raw);if(!item)return null;
   const fast=null,charge1=null,charge2=null;
   const observedMoves=raw.observedMoves==null?[]:Array.isArray(raw.observedMoves)&&raw.observedMoves.length<=3?raw.observedMoves.map(x=>safe(x)):null;
   if(observedMoves==null||observedMoves.some(x=>x===null))return null;
   return {...item,fast,charge1,charge2,observedMoves};
  });
  return cards.every(Boolean)?{player,cards}:null;
 });
 if(rosters.some(r=>!r)||new Set(rosters.map(r=>r.player)).size!==2||rosters.filter(r=>r.player===own).length!==1)return null;
 const games=[],nos=new Set();
 const rawGames=input.games??[];
 if(!Array.isArray(rawGames)||rawGames.length>3)return null;
 for(const game of rawGames){
  if(!Number.isSafeInteger(game?.game)||game.game<1||game.game>3||nos.has(game.game))return null;
  nos.add(game.game);
  if(!Array.isArray(game.groups)||game.groups.length!==2||
     new Set(game.groups.map(r=>trainer(r?.player))).size!==2||
     game.groups.some(g=>!rosters.some(r=>r.player===trainer(g.player))))return null;
  const groups=rosters.map(roster=>{
   const group=game.groups.find(r=>trainer(r?.player)===roster.player);
   if(!Array.isArray(group?.cards)||group.cards.length!==3)return {player:roster.player,picks:null,reason:'not-confirmed-three'};
   const indices=[];
   for(const raw of group.cards){
    const item=identity(raw);
    if(!item)return {player:roster.player,picks:null,reason:'invalid-visible-card'};
    const matches=roster.cards.flatMap((r,i)=>(item.icon!==null ? r.icon===item.icon : r.species===item.species&&(item.form==null||r.form===item.form))&&
     (item.cp==null||r.cp===item.cp)?[i]:[]);
    if(matches.length!==1||indices.includes(matches[0]))return {player:roster.player,picks:null,reason:'ambiguous-roster-match'};
    indices.push(matches[0]);
   }
   // Canonical display index is presentation, NEVER selection/lead order.
   return {player:roster.player,displayOrder:indices,picks:indices.slice().sort((a,b)=>a-b),reason:null};
  });
  games.push({game:game.game,groups});
 }
 const unavailableGames=input.unavailableGames??[];
 if(!Array.isArray(unavailableGames)||unavailableGames.length>3-games.length||
    unavailableGames.some(n=>!Number.isInteger(n)||n<1||n>3||nos.has(n))||
    new Set(unavailableGames).size!==unavailableGames.length)return null;
 return {name:own,rosters,games:games.sort((a,b)=>a.game-b.game),unavailableGames:unavailableGames.slice().sort((a,b)=>a-b),readOnly:true,selectionOrder:'unknown'};
}

// This boundary consumes already-verified, visible card groups. It does not
// query a website or assume a production DOM selector.
function showPgtmObservedPreview(container, view, expiry, onOpen, now=()=>Date.now()) {
 const text=(tag,value)=>{const e=container.ownerDocument.createElement(tag);e.textContent=String(value);return e;};
 const button=text('button','編成と選出を確認する（未保存）');button.type='button';
 const status=text('p','');status.setAttribute('role','status');
 const out=text('div','');
 container.replaceChildren(button,status,out);
 if(!view?.readOnly){button.hidden=true;status.textContent='候補を確認できません。';return;}
 button.onclick=()=>{
  out.replaceChildren();
  if(expiry<=now()){view=null;button.hidden=true;status.textContent='候補の期限が切れました。';return;}
  if(!view)return;
  status.textContent='確認用。まだ保存されていません。先発と控えの順番は特定していません。'+(view.unavailableGames.length?' 未確認のゲーム：'+view.unavailableGames.join('、')+'。':'');
  for(const team of view.rosters){
   const block=text('section','');block.append(text('h4',team.player));
   const cards=text('ul','');
   for(const card of team.cards)cards.append(text('li',[card.species,card.form,card.cp===null?null:'CP '+card.cp,card.fast,card.charge1,card.charge2,card.observedMoves.length?'技（種別未確定）：'+card.observedMoves.join('、'):null].filter(x=>x!==null).join(' ｜ ')));
   block.append(cards);out.append(block);
  }
  for(const game of view.games){
   const set=text('section','');set.append(text('h4','ゲーム '+game.game));
   for(const group of game.groups){
    const team=view.rosters.find(r=>r.player===group.player);
    const labels=group.picks?.map(i=>{const item=team.cards[i];return [item.species,item.form].filter(Boolean).join(' ');});
    set.append(text('p',group.player+'：'+(labels?.join('、')??'選出未確認')+'（順不同）'));
   }
   out.append(set);
  }
  if(typeof onOpen==='function')onOpen();
 };
}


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
   const clean=url.pathname.replace(/\/$/,'');
   const bracket=base+'/ja/tournaments/'+m[1]+'/bracket';
   const match=clean.includes('/matches/');
   return {tournament:m[1],href:match?base+clean:bracket,match};
  }catch{return null;}
 }
 const panel=node('details');panel.id='tourPgtm';
 const label=node('summary','PGTMから取り込む');
 const how=node('p','公開の対戦表から自分の行を選ぶと、次回もこのアプリに表示します。PGTMへのログインや拡張は不要です。');
 const steps=node('ol');
 const first=node('li');
 const self=node('input');self.id='tourPgtmSelf';self.maxLength=40;self.autocomplete='off';
 const selfLabel=node('label','PGTMの自分の名前（表示どおり）');selfLabel.htmlFor=self.id;selfLabel.append(self);
 const tournament=node('input');tournament.id='tourPgtmUrl';tournament.type='url';tournament.maxLength=300;tournament.autocomplete='off';
 const urlLabel=node('label','PGTMの大会または対戦URL');urlLabel.htmlFor=tournament.id;urlLabel.append(tournament);
 const login=node('a','未ログインなら、公式PGTMでログイン');login.href=base+'/ja/login';login.target='_blank';login.rel='noopener noreferrer';
 const open=node('a','PGTMの大会表を別タブで開く');open.id='tourPgtmOpen';open.hidden=true;open.target='_blank';open.rel='noopener noreferrer';
 const links=node('div',null,'tour-controls');links.append(open,login);
 first.append(node('strong','拡張を使う場合は自分の名前を入れて、PGTMを開く'),node('div',null,'tour-controls'));
 first.lastChild.append(selfLabel);
 first.append(node('p','名前を一度だけ入力するには、このタブで拡張の「この名前を一時記憶」を押します。同じブラウザ内で30分だけ使えます。'),links);
 const second=node('li');
 second.append(node('strong','大会表から自分の対戦詳細を開いて読み取る'),
  node('p','大会表を開いた場合は、自分の行から取り込みたい対戦（勝敗表示）を開きます。対戦詳細でブラウザ拡張の「開いているPGTMページを読み取る」を押します。Firefox版は対戦詳細を1件ずつ。大会表からの一括読み取りはPC Chromium版のみです。'));
 const third=node('li');
 third.append(node('strong','このタブに戻って確認する'),
  node('p','厳選アプリのパーティタブに切り替え、拡張の「厳選アプリの確認画面に渡す」を押します。候補がここに表示され、確認して保存するまでは登録されません。'));
 steps.append(first,second,third);
 const help=node('details');
 help.append(node('summary','拡張が表示されない・編成や選出が出ないとき'),
  node('p','Androidでは対応するFirefox拡張が必要です。Android Chromeではこの方法を使えません。拡張のアクセスが許可されないと読み取りは始まりません。許可する場合は、自分で開いた公式の対戦詳細で拡張を開き直してください。'),
  node('p','PGTMのログイン画面・大会表へのリンクだけでは、何も読み取りません。ログインは公式PGTM内だけで行い、このアプリはパスワードやCookieを読みません。表示されていない編成・選出や先発順は取り込めません。手元にCSVがあれば、一括取込も使えます。'));
 const status=node('p');status.id='tourPgtmStatus';status.setAttribute('role','status');
 tournament.setAttribute('aria-describedby',status.id);self.setAttribute('aria-describedby',status.id);
 const list=node('ul');list.id='tourPgtmRows';
 const stage=node('button','確認した結果を既存の大会取込へ');stage.id='tourPgtmStage';stage.type='button';stage.hidden=true;
 const lookup=node('button','公開大会表を読む');lookup.id='tourPgtmPublic';lookup.type='button';
 const participants=node('select');participants.id='tourPgtmParticipant';participants.hidden=true;
 participants.setAttribute('aria-label','自分の行を選ぶ');
 participants.style.maxWidth='100%';
 const scores=node('div');scores.id='tourPgtmScores';scores.setAttribute('role','status');
 const publicStatus=node('p');publicStatus.setAttribute('role','status');
 panel.append(label,how,urlLabel,lookup,participants,publicStatus,scores,status,list,stage,
  node('h4','編成・試合の詳細を補う'),node('p','手元のCSVを使うか、対応ブラウザの拡張で表示できる情報を取り込めます。'),steps,help);
 let generation=0,remember=Promise.resolve();
 const visible=credential=>!!credential&&key===credential&&!$('workspace')?.hidden&&$('auth')?.hidden;
 const publicRequest=(operation,args,credential)=>api('tournament-analysis',{operation,...args},credential);
 function clearPublic(){
  generation++;lookup.disabled=false;participants.hidden=true;participants.replaceChildren();
  publicStatus.textContent='';scores.replaceChildren();
 }
 function showScores(id,row){
  const known=row.matches.filter(([,score])=>score);
  const wins=known.filter(([,score])=>score.startsWith('○')).length;
  const total=index=>known.reduce((sum,[,score])=>sum+Number(score[index]),0);
  scores.replaceChildren(node('strong',row.name+' ｜ セット '+wins+'勝'+(known.length-wins)+'敗 ／ ゲーム '+total(1)+'勝'+total(3)+'敗'),
   node('p','公開表の集計です。試合順・先発は不明です。未確認 '+(row.matches.length-known.length)+'件。'));
  for(const [match,score] of row.matches){
   const link=node('a',(score||'結果不明')+'　公式の試合詳細を開く');
   link.href=base+'/ja/tournaments/'+id+'/matches/'+match;
   link.target='_blank';link.rel='noopener noreferrer';
   const line=node('p');line.append(link);scores.append(line);
  }
 }
 panel.addEventListener('toggle',async()=>{
  if(!panel.open||tournament.value||self.value||!visible(key))return;
  const stamp=generation,credential=key;
  try{
   const {recent}=await publicRequest('pgtm-recent',{},credential);
   if(!recent||!visible(credential)||stamp!==generation||tournament.value||self.value)return;
   tournament.value=base+'/ja/tournaments/'+recent.tournament+'/bracket';
   self.value=recent.name;changed();showScores(recent.tournament,recent);
   publicStatus.textContent='前回選んだ行です。最新の結果は「公開大会表を読む」で確認できます。';
  }catch{ /* Manual entry remains available. */ }
 });
 lookup.onclick=async()=>{
  if(!visible(key)){publicStatus.textContent='大会記録の接続キーで「接続して復元」を押してください。';return;}
  const u=source(tournament.value);
  if(!u){publicStatus.textContent='公式の大会URLを入力してください。';return;}
  const stamp=++generation,credential=key;
  const current=()=>stamp===generation&&visible(credential);
  participants.hidden=true;lookup.disabled=true;publicStatus.textContent='公開大会表を読み込んでいます。';
  try{
   const {rows,errors}=await publicRequest('pgtm-bracket',{tournament:u.tournament},credential);
   if(!current())return;
   if(!rows?.length){publicStatus.textContent=errors?.[0]?.message||'公開大会表を確認できません。';return;}
   participants.replaceChildren(new Option('自分の行を選ぶ',''));
   rows.forEach((row,i)=>participants.add(new Option((i+1)+' ｜ '+row.name+'（'+row.matches.length+'対戦）',String(i))));
   participants.hidden=false;publicStatus.textContent='本人の行を選ぶと、このアプリに控えを保存します。試合登録は別です。';
   let selection=0;
   participants.onchange=async()=>{
    const step=++selection;
    if(!current()||participants.value==='')return;
    const row=rows[Number(participants.value)];
    clear();self.value=row.name;showScores(u.tournament,row);
    publicStatus.textContent='選んだ行を保存中…';
    try{
     // Serialize writes so a slower first response cannot restore an older choice.
     remember=remember.catch(()=>{}).then(()=>current()&&step===selection
      ?publicRequest('pgtm-remember',{tournament:u.tournament,...row},credential):null);
     const result=await remember;
     if(!result)return;
     if(!result.remembered)throw Error();
     if(current()&&step===selection)publicStatus.textContent='自分の行を保存しました。試合は未登録です。';
    }catch{if(current()&&step===selection)publicStatus.textContent='行の保存結果を確認できません。選んだ内容を残しています。';}
   };
  }catch{if(current())publicStatus.textContent='公開大会表に接続できません。入力を残しました。';}
  finally{if(current())lookup.disabled=false;}
 };
 const csvPanel=$('tourCsv');
 ($('tourSupplementalImports')||registry).append(panel);
 let draft=null;
 function clear(){draft=null;list.replaceChildren();stage.hidden=true;}
 function changed(){
  clearPublic();
  clear();status.textContent='';
  const u=source(tournament.value);
  tournament.removeAttribute('aria-invalid');
  if(u){
   open.href=u.href;open.hidden=false;
   open.textContent=u.match?'PGTMの対戦詳細を別タブで開く':'PGTMの大会表を別タブで開く';
  }
  else{
   open.hidden=true;open.removeAttribute('href');
   if(tournament.value){status.textContent='PGTM公式の大会URLを確認してください。';tournament.setAttribute('aria-invalid','true');}
  }
 }
 function linkOpened(message){
  if(!draft)status.textContent=message+' まだ読み取っていません。このタブは閉じずに残してください。';
 }
 open.addEventListener('click',()=>linkOpened('別タブのPGTMで対戦詳細を表示し、拡張から読み取ってください。'));
 login.addEventListener('click',()=>linkOpened('別タブの公式PGTMでログイン後、自分の対戦詳細へ進んでください。'));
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
   let observed=null;
   if(m.observed){
    const candidate=preparePgtmObservedParty(m.observed,raw.name);
    if(candidate?.rosters.some(r=>r.player===trainer(m.opponent)))observed=candidate;
   }
   matches.push({match:m.match,opponent:trainer(m.opponent),series:m.series,games,observed});
  }
  return {tournament:raw.tournament,name:trainer(raw.name),matches,expires:raw.expires};
 }
 const outcome={win:'勝ち',loss:'負け',draw:'引分'};
 panel.addEventListener(incoming,event=>{
  clear();panel.open=true;
  if(typeof event.detail!=='string'||event.detail.length>180000){status.textContent='候補の形式を確認できません。';return;}
  let packet;try{packet=normalizedPacket(JSON.parse(event.detail));}catch{}
  const expected=trainer(self.value),u=source(tournament.value);
  if(!packet){
   let expired=false;try{const expires=JSON.parse(event.detail)?.expires;expired=Number.isSafeInteger(expires)&&expires<=Date.now();}catch{}
   status.textContent=expired?'候補の期限が切れました。PGTMの対戦詳細で読み取り直してください。':'候補の形式または対戦の重複を確認してください。';return;
  }
  if(!expected||expected!==packet.name){status.textContent='指定した自分の名前と一致しません。表記を確認してください。';self.focus();return;}
  if(!u||u.tournament!==packet.tournament){status.textContent='表示中の大会URLと候補が一致しません。';tournament.focus();return;}
  if($('workspace')?.hidden)return;
  draft=packet;
  // A user-triggered extension send can return while another Party tab is
  // selected. Reveal its preview without touching that tab's inputs or data.
  if($('selection')?.hidden&&typeof tab==='function')tab('selection');
  for(const row of packet.matches){
   const item=node('li',row.opponent+'｜'+(row.series===null?'ラウンド不明':'R'+row.series)+'｜'+
    row.games.map(g=>'第'+g.game+'試合 '+(outcome[g.outcome]||'勝敗不明')).join('、'));
   if(row.observed){
    const section=node('section');section.className='tour-pgtm-observation';item.append(section);
    const stageObservation=node('button','確認した選出をCSV下書きに入れる（未保存）');
    stageObservation.type='button';stageObservation.hidden=true;stageObservation.className='tour-pgtm-stage-observation';
    const stageRoster=node('button','相手の6体を新規編成の下書きに入れる（未保存）');
    stageRoster.type='button';stageRoster.hidden=true;stageRoster.className='tour-pgtm-stage-roster';
    showPgtmObservedPreview(section,row.observed,packet.expires,()=>{
     stageObservation.hidden=!canStageObserved(row);
     stageRoster.hidden=false;
    });
    stageRoster.onclick=()=>stageNewRoster(row,packet);
    stageObservation.onclick=()=>stageObserved(row,packet,stageObservation);
    section.append(stageObservation,stageRoster);
   }
   list.append(item);
  }
  const selected=packet.matches.filter(m=>m.series!==null);
  const rosterCount=packet.matches.filter(row=>row.observed).length;
  const picksCount=packet.matches.filter(row=>row.observed?.games.some(g=>g.groups.some(group=>Array.isArray(group.picks)))).length;
  const outcomeCount=packet.matches.reduce((n,row)=>n+row.games.filter(g=>g.outcome!==null).length,0);
  status.textContent=packet.matches.length+'対戦の候補を受け取りました（未保存）。確定した勝敗 '+outcomeCount+'試合、編成 '+rosterCount+'対戦、選出 '+picksCount+'対戦。'+
   (rosterCount?'各対戦の「編成と選出を確認する」から見られます。先発順は未確認です。':'編成・選出は確認できていません。')+
   (selected.length<packet.matches.length?'ラウンド不明の対戦は保存候補から除外します。':'');
  stage.hidden=!selected.length;
  panel.scrollIntoView({block:'start'});
 });
 function quote(v){const s=String(v);return /[,"\r\n]/.test(s)?'"'+s.replaceAll('"','""')+'"':s;}
 function stageNewRoster(row,packet){
  const input=$('tourCsvText'),kind=$('tourCsvKind');
  if(!input||!kind||!csvPanel||draft!==packet||packet.expires<=Date.now()||
     trainer(self.value)!==packet.name||source(tournament.value)?.tournament!==packet.tournament||
     $('workspace')?.hidden)return;
  if(input.value!==''){status.textContent='既存のCSV下書きは上書きしません。';return;}
  if(typeof preparePgtmNewRoster!=='function'||typeof guardPgtmNewRosterDraft!=='function')return;
  const team=row.observed.rosters.find(r=>r.player===row.opponent);
  const mapped=preparePgtmNewRoster(team);
  if(!mapped){status.textContent='相手の6体の種・形態を一意に確認できません。プレビューの表示を参照してください。';return;}
  const csv='相手名,枠1,枠2,枠3,枠4,枠5,枠6\n'+[row.opponent,...mapped.cells].map(quote).join(',');
  kind.value='rosters';if(kind.value!=='rosters')return;
  kind.dispatchEvent(new Event('change',{bubbles:true}));
  input.value=csv;
  input.dispatchEvent(new Event('input',{bubbles:true}));
  if(!guardPgtmNewRosterDraft(csv)){input.value='';return;}
  csvPanel.open=true;input.focus();
  status.textContent='相手の新規編成を下書きに入れました。「内容を確認」から進めてください。既存の同名相手は追加できません。未保存です。'+
   (mapped.unknownMoves?' 種別または技を特定できなかった項目は空欄です。':'');
 }
 function canStageObserved(row){
  return row.series!==null&&idRE.test(row.match)&&row.observed.games.some(g=>
   row.games.some(formal=>formal.game===g.game)&&
   g.groups.some(group=>group.player===row.opponent&&Array.isArray(group.picks)));
 }
 async function stageObserved(row,packet,button){
  const input=$('tourCsvText'),kind=$('tourCsvKind');
  const current=()=>draft===packet&&packet.expires>Date.now()&&
     trainer(self.value)===packet.name&&source(tournament.value)?.tournament===packet.tournament&&
     !$('workspace')?.hidden;
  if(!input||!kind||!csvPanel||!canStageObserved(row)||!current())return;
  if(input.value!==''){status.textContent='既存のCSV下書きは上書きしません。';return;}
  if(typeof resolvePgtmRegisteredRoster!=='function')return;
  button.disabled=true;
  try{
   const roster=row.observed.rosters.find(team=>team.player===row.opponent);
   const registered=await resolvePgtmRegisteredRoster(roster);
   if(!current())return;
   if(input.value!==''){status.textContent='既存のCSV下書きは上書きしません。';return;}
   if(!registered){status.textContent='相手の種・形態と確認できたCPが一致する保存済み編成を一意に確認できません。確認画面は利用できます。';return;}
   const mine=preparePgtmNewRoster(row.observed.rosters.find(team=>team.player===packet.name));
   const rows=row.observed.games.flatMap(g=>{
    const formal=row.games.find(actual=>actual.game===g.game);
    const picks=g.groups.find(group=>group.player===row.opponent)?.displayOrder;
    if(!formal||!Array.isArray(picks))return [];
    const ids=picks.map(i=>registered.keys[i]);
    if(ids.some(id=>typeof id!=='string')||new Set(ids).size!==3)return [];
    const order=g.groups.find(group=>group.player===packet.name)?.displayOrder;
    const extra=mine?[...mine.cells,...(order?.map(i=>i+1)??['?','?','?'])]:[];
    return [[row.opponent,registered.id,packet.tournament,row.series,g.game,'?','?','?',outcome[formal.outcome]||'?',...ids,row.match,'1',...extra].map(quote).join(',')];
   });
   if(!rows.length)return;
   kind.value='games-multi';if(kind.value!=='games-multi')return;
   kind.dispatchEvent(new Event('change',{bubbles:true}));
   const extra=mine?',自分枠1,自分枠2,自分枠3,自分枠4,自分枠5,自分枠6,自分表示1,自分表示2,自分表示3':'';
   input.value=['相手名,編成ID,大会ID,セット番号,試合番号,先発,控え1,控え2,勝敗,選出確認1,選出確認2,選出確認3,PGTM対戦ID,PGTM表示順'+extra,...rows].join('\n');
   input.dispatchEvent(new Event('input',{bubbles:true}));csvPanel.open=true;
   status.textContent='相手の順不同の選出をCSV下書きに入れました。先発・控えは未確認です。「内容を確認」から進めてください。未保存です。';
   status.textContent+=mine?' 自分の6体と確認できた選出を含みます。':' 自分の編成は未照合です。';
   input.focus();
  }catch{
   if(current())status.textContent='保存済み編成を確認できません。接続を確認してもう一度お試しください。下書きは変更していません。';
  }finally{button.disabled=false;}
 }

 stage.onclick=()=>{
  if(!draft||trainer(self.value)!==draft.name||source(tournament.value)?.tournament!==draft.tournament)return;
  if(draft.expires<=Date.now()){clear();status.textContent='候補の期限が切れました。PGTMから再度取り込んでください。';return;}
  const input=$('tourCsvText'),kind=$('tourCsvKind');
  if(!input||!kind||!csvPanel)return;
  if(input.value!==''){status.textContent='既存のCSV下書きは上書きしません。先に保存するか、不要な下書きを消してからやり直してください。';return;}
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
 window.addEventListener('pagehide',()=>{clear();clearPublic();});
 if(typeof MutationObserver==='function'&&$('workspace'))
  new MutationObserver(()=>{if($('workspace').hidden){clear();self.value='';tournament.value='';changed();}}).observe($('workspace'),{attributes:true,attributeFilter:['hidden']});
})();
