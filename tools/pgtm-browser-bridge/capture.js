function capturePgtmVisible(selfRaw){
 const normal=x=>typeof x==='string'?x.normalize('NFC').trim():'';
 const name=normal(selfRaw);
 const uuid='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}';
 if(!name||[...name].length>40||/[\p{C}@]/u.test(name)||name.includes('://'))
  return {error:'PGTMの自分の名前を表示どおりに指定してください。'};
 const matchRoute=new RegExp('^/ja/tournaments/('+uuid+')/matches/('+uuid+')/?$');
 const bracketRoute=new RegExp('^/ja/tournaments/('+uuid+')/bracket/?$');
 const route=location.pathname;
 if(location.origin!=='https://www.pg-tournament-manager.com')return {error:'PGTM公式のページを開いてください。'};
 const match=route.match(matchRoute),bracket=route.match(bracketRoute);
 if(!match&&!bracket)return {error:'PGTMのトーナメント表またはBO3の詳細ページを開いてください。'};
 const visible=e=>!!e?.getClientRects().length&&getComputedStyle(e).visibility==='visible'&&
  !e.closest('[hidden],[aria-hidden=true]');
 const txt=e=>normal(e?.innerText);
 const read=(root,sel)=>[...root.querySelectorAll(sel)].filter(visible);
 const titles=read(document,'main [data-slot="card-title"]');
 if(bracket){
  const tableRows=read(document,'main table tr');
  const matches=tableRows.filter(row=>txt(row.querySelector(':scope > th, :scope > td'))===name);
  if(matches.length!==1)return {error:matches.length?'同じ名前の行が複数あります。該当する対戦詳細を開いてください。':'トーナメント表で名前が完全一致する行を確認できません。'};
  const row=matches[0],urls=new Set();
  for(const a of read(row,'a[href]')){
   try{
    const u=new URL(a.href,location.origin),id=u.pathname.match(matchRoute);
    if(u.origin===location.origin&&id?.[1]===bracket[1])urls.add(u.pathname);
   }catch{}
  }
  if(!urls.size)return {error:'自分の行に閲覧可能な対戦リンクがありません。'};
  return {kind:'bracket',tournament:bracket[1],links:[...urls].slice(0,20)};
 }
 const pairing=titles.filter(e=>/^.+\s+vs\s+.+$/.test(txt(e)));
 const history=titles.filter(e=>txt(e)==='ゲーム履歴');
 if(pairing.length!==1||history.length!==1)return {error:'PGTMの対戦詳細を確認できません。読み込み後に試してください。'};
 const sides=txt(pairing[0]).split(/\s+vs\s+/).map(normal);
 const mine=sides.map((s,i)=>s===name?i:-1).filter(i=>i>=0);
 if(sides.length!==2||mine.length!==1)return {error:'この対戦カードに指定名が1件だけある場合に取り込めます。'};
 const opponent=sides[1-mine[0]];
 const header=pairing[0].closest('[data-slot="card-header"]');
 const badges=read(header,'[data-slot="badge"]').map(txt);
 if(!badges.includes('BO3')||!badges.includes('確定済み'))
  return {error:'この試合は確定済みBO3ではありません。'};
 const rounds=badges.map(s=>s.match(/^R\s*([1-9]\d?)\s*(?:·|$)/)).filter(Boolean);
 const series=rounds.length===1&&Number(rounds[0][1])<=64?Number(rounds[0][1]):null;
 const card=history[0].closest('[data-slot="card"]');
 if(!card)return {error:'ゲーム履歴を確認できません。'};
 const rows=[];
 for(const t of read(card,'[data-slot="card-title"]')){
  const part=txt(t).match(/^ゲーム\s+([1-3])$/);if(!part)continue;
  const head=t.closest('[data-slot="card-header"]');
  const labels=read(head,'[data-slot="badge"]').map(txt);if(!labels.includes('確定'))continue;
  const winners=labels.filter(x=>/^勝者[：:]/.test(x)).map(x=>normal(x.replace(/^勝者[：:]/,'')));
  if(winners.length>1||(winners.length&&winners[0]!==name&&winners[0]!==opponent))
   return {error:'ゲームの勝者が対戦カードと一致しません。'};
  const game=Number(part[1]);
  if(rows.some(x=>x.game===game))return {error:'同じゲーム番号が複数あり、安全に取り込めません。'};
  const outcome=winners.length?(winners[0]===name?'win':'loss'):labels.includes('引き分け')?'draw':null;
  rows.push({game,outcome});
 }
 if(!rows.length)return {error:'確定したゲームがありません。'};
 const restricted=read(document,'main [data-slot="card-content"]').some(e=>/パーティ・選出情報はプレイヤーとスタッフのみ閲覧可能です/.test(txt(e)));
 let observed=null;
 if(!restricted&&typeof globalThis.collectPgtmObservedVisible==='function'){
  try{
   const v=globalThis.collectPgtmObservedVisible(document,name);
   if(v?.rosters.length===2&&v.rosters.some(r=>r.player===opponent))observed=v;
  }catch{}
 }
 return {kind:'match',name,tournament:match[1],match:match[2],opponent,series,
   games:rows.sort((a,b)=>a.game-b.game),restricted,...(observed?{observed}:{})};
}
if(typeof module!=='undefined')module.exports={capturePgtmVisible};
