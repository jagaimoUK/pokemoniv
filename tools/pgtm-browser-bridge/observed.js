// Selector adapter for the observed PGTM layout; local DOM only. Do not use
// battle-card order as lead/bench or move-row order as fast/charged evidence.
function collectPgtmObservedVisible(root, expectedName) {
 const canon=v=>typeof v==='string'?v.normalize('NFC').trim():'';
 const shown=e=>!!e?.getClientRects().length&&getComputedStyle(e).visibility==='visible'&&!e.closest('[hidden],[aria-hidden=true]');
 const q=(e,sel)=>[...(e?.querySelectorAll(sel)??[])].filter(shown);
 const only=(e,sel)=>{const a=q(e,sel);return a.length===1?a[0]:null;};
 const heading=s=>q(root,'main [data-slot="card-title"]').filter(e=>canon(e.innerText)===s);
 const children=e=>Array.from(e?.children??[]).filter(shown);
 const rosterTitles=heading('両プレイヤーのパーティ'), gameTitles=heading('ゲーム履歴');
 if(rosterTitles.length!==1||gameTitles.length>1)return null;
 const partyBox=rosterTitles[0].closest('[data-slot="card"]');
 const partyWrap=only(partyBox,':scope > [data-slot="card-content"] > div');
 const groups=children(partyWrap);
 if(groups.length!==2)return null;
 const rosters=groups.map(group=>{
  const [title,grid]=children(group);
  if(children(group).length!==2||title?.tagName!=='H4'||grid?.tagName!=='DIV')return null;
  const player=canon(title.innerText), elements=children(grid);
  if(!player||elements.length!==6)return null;
  const cards=elements.map(e=>{
   const [identity,moves]=children(e);
   if(children(e).length!==2||!identity?.matches('div.flex.items-center')||moves?.tagName!=='DIV')return null;
   const [icon,text]=children(identity);
   if(children(identity).length!==2||!text)return null;
   const iconTag=only(icon,'img[alt]');
   const [species,cp]=children(text);
   if(children(text).length!==2||species?.tagName!=='DIV'||cp?.tagName!=='DIV'||!iconTag)return null;
   const cpLabel=canon(cp.innerText);
   if(cpLabel&&!/^CP\s*[1-9]\d{0,4}$/i.test(cpLabel))return null;
   const observedMoves=[];
   for(const row of children(moves)){
    const [marker,name]=children(row);
    if(children(row).length!==2||marker.tagName!=='SPAN'||name.tagName!=='SPAN')return null;
    const move=canon(name.innerText);if(move&&move!=='—'&&move!=='-')observedMoves.push(move);
   }
   if(observedMoves.length>3)return null;
   return {species:canon(species.innerText),form:null,iconIdentity:canon(iconTag.alt),cpLabel,observedMoves};
  });
  return cards.every(Boolean)?{player,cards}:null;
 });
 if(rosters.some(x=>!x)||rosters.filter(x=>x.player===canon(expectedName)).length!==1||new Set(rosters.map(x=>x.player)).size!==2)return null;
 const history=gameTitles[0]?.closest('[data-slot="card"]');
 const games=[], absent=[];
 for(const title of q(history,'[data-slot="card-title"]')){
  const m=canon(title.innerText).match(/^ゲーム ([1-3])$/);if(!m)continue;
  const game=Number(m[1]),card=title.closest('[data-slot="card"]');
  const wrap=only(card,':scope > [data-slot="card-content"] > div');
  const blocks=children(wrap);
  if(blocks.length!==2){absent.push(game);continue;}
  const gameGroups=blocks.map(block=>{
   const [label,grid]=children(block);
   if(children(block).length!==2||label?.tagName!=='DIV'||grid?.tagName!=='DIV')return null;
   const exact=[...label.childNodes].filter(n=>n.nodeType===3).map(n=>canon(n.textContent)).filter(t=>rosters.some(r=>r.player===t));
   if(exact.length!==1)return null;
   const player=exact[0], roster=rosters.find(r=>r.player===player), cards=children(grid).map(e=>{
    const icon=only(e,':scope > img[alt]'), cp=only(e,':scope > span');
    if(!icon||!cp)return null;
    const iconIdentity=canon(icon.alt),cpLabel=canon(cp.innerText);
    if(!iconIdentity||!/^CP\s*[1-9]\d{0,4}$/i.test(cpLabel))return null;
    const same=roster.cards.filter(p=>p.iconIdentity===iconIdentity&&canon(p.cpLabel).replace(/\s/g,'')===cpLabel.replace(/\s/g,''));
    if(same.length!==1)return null;
    return {species:same[0].species,form:null,iconIdentity,cpLabel};
   });
   return {player,cards:cards.length===3&&cards.every(Boolean)?cards:[]};
  });
  if(gameGroups.some(x=>!x)||new Set(gameGroups.map(g=>g.player)).size!==2){absent.push(game);continue;}
  games.push({game,groups:gameGroups});
 }
 if(new Set([...games.map(g=>g.game),...absent]).size!==games.length+absent.length)return null;
 return {rosters,games,unavailableGames:absent};
}
globalThis.collectPgtmObservedVisible=collectPgtmObservedVisible;
if(typeof module!=='undefined')module.exports={collectPgtmObservedVisible};
