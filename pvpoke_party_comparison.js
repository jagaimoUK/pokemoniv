function partyComplementComparisonButton(state,index){
 const field=state.data.fields[state.field],match=field.matches[index];
 const job=state.job;
 function isCurrent(){
  return partyViews.report===state && state.job===job && state.still() &&
   state.data.fields[state.field]===field && field.matches[index]===match;
 }
 return partyButton('補完パーティ別に勝ち筋を比較',()=>{
  if(!isCurrent()){partyTip('入力が変わりました。現在の分析結果を確認してください。');return}
  partyPage('選出・対戦比較',async root=>{
   const host=node('div',null,'party-comparison');
   root.append(host);
   const view=host.attachShadow({mode:'open'});
   const selectedMatch=state.match;
   const current=()=>isCurrent()&&state.match===selectedMatch;
   const selection={field:field.id,revision:field.revision,match:index,
    foe:match.foe,version:state.data.calculation_version};
   function valid(){
    if(!host.isConnected)return false;
    if(current())return true;
    view.replaceChildren(node('p','分析条件が変わりました。戻って現在の結果を確認してください。'));
    return false;
   }
   view.append(node('p','選出を比較しています…'));
   try{
    const reply=await api('party/status',{job_id:job,selection_comparison:selection});
    if(!valid())return;
    const target=reply.selection;
    if(reply.job_id!==job||target.field!==selection.field||target.revision!==selection.revision||
       target.match!==index||JSON.stringify(target.foe)!==JSON.stringify(match.foe)||
       JSON.stringify(target.version)!==JSON.stringify(selection.version))throw Error('Comparison mismatch');
    renderPartyComparison(view,state.data,field,match,current,reply.comparison);
   }catch{
    if(valid())view.replaceChildren(node('p','比較に必要なデータが不足しています。戻って再分析してください。'));
   }
  });
 });
}

function renderPartyComparison(view,data,field,match,isCurrent,info){
 const plan=match.plans[0];
 if(!info||match.panel.length!==60||info.pairs.length!==15)throw Error('Incomplete preview');
 const slots=[...data.teams[0],...match.foe], cards=slots.map(id=>data.labels[id]);
 const indices=(team,side)=>team.map(id=>{
  const index=slots.slice(side,side+6).indexOf(id);
  if(index<0)throw Error('Missing member');
  return side+index;
 });
 const rows=match.panel.map(row=>indices(row,6));
 const active=new Set(info.active);
 const options=[...plan.results.slice(0,2)];
 if(plan.extra)options.push(plan.extra);
 options.push(...plan.results.slice(2).filter(r=>/[WLDT]/.test(r.outcomes)));
 const teams=options.map(t=>indices(t.order,0)),codes=options.map(t=>t.outcomes);
 if(codes.some(s=>!/^[WLDT?]{60}$/.test(s)))throw Error('Incomplete results');
 const held=k=>options[k].policy==='save_shield';
 const policies=k=>held(k)?'・盾温存':'';
 const roles=['先発','控え1','控え2'],own=teams[0];
 const pairs=info.pairs.map(g=>({...g,positions:g.members.map(id=>6+match.foe.findIndex(k=>data.labels[k].species===id))}));
 // Preserve enemy roster order. Never pick the pair or candidate by outcome.
 for(const p of pairs){
  p.positions.sort((x,y)=>x-y);
  if(p.roles)p.roles=[...p.roles].sort((a,b)=>{
   const rank=r=>r.lead===null?2:p.positions.findIndex(i=>cards[i].species===r.lead);
   return rank(a)-rank(b);
  });
 }
 pairs.sort((a,b)=>a.positions[0]-b.positions[0]||a.positions[1]-b.positions[1]);
 const firstAvailable=pairs.findIndex(g=>g.active);
 let pair=Math.max(0,firstAvailable),current=1,scope=1,filter=1,example,visible=[];
 const $=id=>view.getElementById(id);
 const caption=i=>lineName(cards[i].species).replace(/^\s*S (.+)$/,'$1S').replace(/\(S\)$/,'S').replace(/^(.*)\(G\)$/,'G$1');
 const portrait=i=>lineArtId(cards[i].species);
 const pictures=new Map();
 const labels=['全選出','2体が一緒','両方が控え'];
 const layout=`<div id="view" class="wide">
<section class="party-work-panel"><h2><b>1</b>比べる6体<small>分析の条件</small></h2>
<div class="two" id="rosters"></div>
<div class="sub copy">G はガラル、S はシャドウ。</div>
<details class="detail"><summary>計算に使う個体　CPと個体値</summary><div class="sub">今回の試算で使用した値です。</div><div id="ivs" class="ivlist"></div></details>
</section>
<section class="party-work-panel"><h2><b>2</b>相手のどの2体に注目する？</h2>
<div class="box"><div class="line"><strong>登録と選出</strong><small><span id="observed"></span></small></div><div class="flex" id="seen"></div></div>
<label class="rowselect">注目する組<select id="pair"></select></label>
<div class="calc"><strong>仮の対戦</strong><div class="line"><span>相手の6体</span>→<span>3体の組<br><strong>20</strong> 通り</span>×<span>先発<br><strong>3</strong> 通り</span>＝<strong>60通り</strong></div><small>相手の先発と控えは試算上の仮定です。</small></div></section>
<section class="party-work-panel" id="choose"><h2><b>3</b>自分の3体を替える</h2>
<label class="rowselect">候補<select id="choice"></select></label>
<div id="mine" class="box"></div><div class="sub copy">先発が最初に対戦。控え1・控え2は画面上の位置です。</div>
</section>
<section class="party-work-panel"><h2><b>4</b>勝てる相手はどう変わる？</h2>
<div id="scopes" class="buttons" role="group" aria-label="相手の選出を絞る"></div>
<div id="barpanel" class="box" aria-live="polite"></div>
<details class="detail" id="trade"><summary id="reason"></summary><div id="cost"></div></details>
<div id="examples" class="buttons" role="group" aria-label="結果が変わる例"></div>
<div id="match" aria-live="polite"></div>
<div class="buttons"><button id="prev">‹ 前の例</button><button id="next">次の例 ›</button></div>
<div id="rescue"></div><details class="detail" id="full"><summary>全60通りの勝敗と、自分の候補を見る</summary><div id="all"></div></details>
<details class="detail"><summary>出典と計算条件を見る</summary><div id="source"></div></details>
</section></div>
`;
 view.innerHTML=layout;
 const style=node('style',`:host{display:block;font:14px/1.5 system-ui,sans-serif}
[hidden]{display:none!important}
.party-work-panel{color-scheme:light;background:#dbd9c8;color:#303c30;border-radius:5px;padding:10px;overflow-wrap:anywhere;font-size:13px}
@media(min-width:720px){.party-work-panel{font-size:14px;padding:14px}}
@media(max-width:359px){:host{margin-inline:-3px}}
button{border:1px solid #a8b098;background:#c9cebb;color:#303c30;border-radius:4px;padding:7px 10px}
button[aria-pressed=true]{background:#3e5140;color:#fffdf3;border-color:#3e5140}
*{box-sizing:border-box;min-width:0}
button,select{font:inherit;cursor:pointer}
select,button,summary{min-height:44px;touch-action:manipulation}
select{border-radius:5px;border:1px solid #a8b098;background:#fffdf3;color:#303c30;padding:5px;max-width:100%;width:100%}
:focus-visible{outline:3px solid #803e29;outline-offset:2px}
.flex,.line,.buttons{display:flex;align-items:center;gap:6px}
.line{justify-content:space-between}
.buttons button{flex:1;padding:6px 1px;line-height:1.22}
section{margin-bottom:8px}
h2{display:flex;align-items:center;gap:7px}
h2 b{font-size:13px;border-radius:50%;display:inline-grid;place-items:center;background:#3e5140;color:#fffdf3;width:23px;height:23px}
h2 small{margin-left:auto;font-weight:400}
small,.sub,summary{font-size:13px}
.sub{color:#475245}
summary{cursor:pointer;padding:11px 1px;font-weight:600}
.two,.wide,.team,.slots,.roster,.pair{display:grid;gap:6px}
.tile,.box{background:#ebe8da;border-radius:5px;padding:8px}
.tile{padding:5px 4px}
.roster{grid-template-columns:repeat(6,1fr);gap:1px}
.roster .mon{font-size:clamp(10px,2.92vw,12px)}
.mon{text-align:center;font-size:13px;font-weight:550;line-height:1.25;display:flex;align-items:center;flex-direction:column;justify-content:center;position:relative}
.mon img{width:100%;height:var(--size,66px);object-fit:contain;display:block;filter:saturate(.8) contrast(.91) sepia(.12)}
.mon span{display:block;max-width:100%}
.roster .mon img{height:clamp(39px,12vw,56px)}
.roster .mon span{display:grid;place-items:center;min-height:2.5em}
.tile strong{padding-left:3px}
.pair{grid-template-columns:1fr 20px 1fr;place-items:center;flex:1.4;--size:46px}
.fact{text-align:center;flex:1;border-left:1px solid #b3b7a0}
.fact b,.big{font-size:22px;font-variant-numeric:tabular-nums;line-height:1.2}
.calc{margin-top:6px;background:#c9cebb;padding:8px;border-radius:4px}
.calc .line{justify-content:space-evenly;text-align:center}
.calc .line strong{font-size:17px}
.calc small{display:block;text-align:center}
.rowselect{display:grid;grid-template-columns:auto 1fr;gap:7px;align-items:center;margin:5px 0}
.copy{margin:3px 0}
.slots,.team{grid-template-columns:repeat(3,1fr);text-align:center;gap:4px}
.slots{border-bottom:1px solid #b3b7a0;padding:3px 0;font-weight:600;font-size:13px}
.slots>*:first-child{color:#345b3d}
.team .mon{padding:4px 1px}
.team .mon.new,.new{background:#c9cebb;border-radius:4px}
.team .mon.moved{outline:1px solid #3e5140;outline-offset:-1px;border-radius:4px}
.tag{font-size:12px;margin-top:3px;font-weight:500}
.bar{height:9px;background:#dbd9c8;border-radius:2px;overflow:hidden;display:flex;margin:4px 0}
.bar i{background:#3e5140}
.bar em{background:#803e29}
.bar u{background:#a8b098}
.W{color:#345b3d}
.L{color:#803e29}
.result{display:grid;grid-template-columns:1fr auto 1fr;gap:6px;text-align:center;align-items:center;font-weight:700;margin:6px 0}
.result>div{background:#ebe8da;padding:5px;border-radius:5px}
.result b{display:block;font-size:19px}
.result .mon{--size:40px}
.numbers{display:grid;grid-template-columns:auto 1fr auto;gap:6px;align-items:center}
.numbers b{font-size:16px;white-space:nowrap}
.numbers .bar{height:11px}
.buttons{gap:4px;margin:6px 0}
.buttons button{font-size:13px}
.buttons button:disabled{opacity:.68;cursor:default}
.detail{margin-top:6px;border-top:1px solid #b3b7a0}
.ivlist{display:grid;grid-template-columns:1fr 1fr;gap:4px}
.iv{font-size:12px;text-align:center;background:#ebe8da;border-radius:4px;padding:5px}
.iv .mon{--size:43px}
.iv b{display:block}
.ivlist strong{grid-column:1/-1}
table{width:100%;border-collapse:collapse;table-layout:fixed;font-size:12px;text-align:center}
th,td{border-bottom:1px solid #b3b7a0;padding:5px 1px}
table .mon{--size:31px;font-size:11px}
td button{min-width:42px}
th:first-child{width:45%}
td button{width:100%}

@media(min-width:700px){
.wide,.two{grid-template-columns:1fr 1fr}
.wide{align-items:start;gap:9px}
.two{gap:9px}
.roster .mon{font-size:12px}
.roster .mon img{height:56px}
.roster .mon span{min-height:2.5em}
.ivlist{grid-template-columns:repeat(3,1fr)}
}

@media(max-width:699px){
.roster{grid-template-columns:repeat(3,1fr);gap:4px}
.roster .mon{font-size:12px}
.roster .mon span{min-height:1.25em}
.roster .mon img{height:49px}
.two{grid-template-columns:1fr 1fr;gap:5px}
.tile .mon span{min-height:2.5em}
.wide{gap:0}
.pair .mon{font-size:12px}
}

@media(max-width:359px){
.party-work-panel{padding:7px}
.roster .mon{font-size:11px}
.mon{font-size:12px}
.pair{gap:1px}
.box{padding:6px}
.sub,small{font-size:12px}
.buttons button{font-size:12px}
.team .mon{--size:54px}
.tag{font-size:11px}
}
.wide>section{margin:0}
.wide{gap:8px}
.roster .mon span{min-height:1.35em;white-space:nowrap}
.roster .mon{font-size:11px}
.tile .mon img{height:54px}
.tile{padding:6px}
.roster{gap:3px}
.tile strong{font-size:14px}
.two{grid-template-columns:1fr;gap:5px}
.detail{padding-top:3px}
.box .line.detail{margin-top:8px;padding-top:7px}
.barpanel .sub{font-size:12px}

@media(min-width:700px){
.wide{align-items:stretch}
.wide #choose{align-self:start}
.wide #mine{padding:11px}
.wide #mine .team{padding:5px 0}
.wide #choose .rowselect{margin-bottom:11px}
.wide #choose .copy{margin-top:11px}
.two .tile{padding:3px}
.roster{gap:1px}
.roster .mon img{height:48px}
}

@media(max-width:699px){
.two{grid-template-columns:1fr 1fr}
.roster{grid-template-columns:repeat(2,1fr)}
.tile .mon img{height:46px}
}

@media(min-width:500px) and (max-width:699px){
.roster{grid-template-columns:repeat(3,1fr)}
}

@media(min-width:700px) and (max-width:868px){
.roster{grid-template-columns:repeat(3,1fr)}
.two{grid-template-columns:1fr 1fr}
.roster{grid-template-columns:1fr 1fr}
.tile .mon img{height:46px}
}

@media(max-width:355px){
.tile{padding:4px 1px}
.roster{gap:1px}
.roster .mon{font-size:10.5px;letter-spacing:-.2px}
}

@media(min-width:869px) and (max-width:901px){
.roster .mon{font-size:10.5px;letter-spacing:-.25px}
}
td button{padding:4px 0}
.party-work-panel button{min-height:44px}
#rescue:not(:empty){padding-top:8px;margin-top:8px;border-top:1px solid #b3b7a0}
#rescue .team{--size:46px}
#rescue button{width:100%;padding:6px;margin-top:7px}
#rescue .box{margin-top:5px}

@media(min-width:869px){
.roster .mon{letter-spacing:-.45px}
.roster{gap:2px}
}

@media(max-width:355px){
.pair{grid-template-columns:1fr 12px 1fr;flex:1.65}
.pair .mon{font-size:11px}
.pair .mon span{white-space:nowrap}
.fact{font-size:12px}
}

@media(min-width:356px) and (max-width:410px){
.pair{gap:2px;grid-template-columns:1fr 14px 1fr}
}

@media(min-width:700px) and (max-width:770px){
.pair{gap:2px;grid-template-columns:1fr 14px 1fr}
.pair .mon{font-size:12px}
}
.position-row{display:grid;grid-template-columns:3.2em minmax(0,1fr) 24px minmax(0,1fr);gap:5px;align-items:center;text-align:center;padding:5px 0;border-bottom:1px solid #b3b7a0}
.position-row:last-child{border-bottom:0}
.position-row>strong{font-size:13px}
.position-head{color:#43523e}
.position-row>.mon{--size:51px;min-height:80px;padding:3px 1px}
.position-row>.mon.new{background:#c9cebb;border-radius:4px}
.position-row>.mon.moved{outline:1px solid #3e5140;outline-offset:-1px;border-radius:4px}
.position-arrow{font-size:19px;font-weight:700;color:#3e5140}

@media(min-width:700px){
.position-row>.mon{--size:60px;min-height:90px}
}
.party-work-panel h2{margin:0 0 6px;font-size:16px;color:#43523e}
.example-count{text-align:center;font-size:13px}
#barpanel>.line:nth-child(4){margin-top:8px;border-top:1px solid #b3b7a0;padding-top:6px}
.result .mon>span{display:none}
.mon img{min-width:0;max-width:100%}
.mon small{font-size:11px}
.roster .mon span{white-space:normal}
.position-row .mon span{max-width:100%}
#all .team{gap:2px}
#all button{min-width:0}
#trade .mates{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:3px;padding:3px 0}
#trade .mon{--size:37px;font-size:11px}
#trade .tag{margin-top:1px}
#trade .role-table th:first-child,#trade .role-table td:nth-child(2){width:26%}
#trade .role-table th:last-child{width:48%}
#trade button{min-width:0;min-height:44px;padding:4px 2px}
#trade select{min-width:0;width:100%;font-size:13px}
#trade .line{border-top:1px solid #b3b7a0;margin-top:4px;padding:5px 0}
#reason>*+*{display:block;margin-top:2px}
#trade[open]{padding:6px;background:#ebe8da;border-radius:4px}
`);
 view.prepend(style);
 function panel(id,...children){$(id).replaceChildren(...children)}
 function box(cls,...children){
  const el=node('div',null,cls);el.append(...children);return el;
 }
 function mon(i,tag='',cls=''){
  const name=node('span',caption(i));
  name.setAttribute('aria-label',partyDisplay(cards[i].species));
  const img=node('img');
  img.alt='';img.dataset.slot=i;
  const fallback=node('small','画像なし');
  function load(){
   const src=pictures.get(portrait(i));
   img.onerror=()=>{img.hidden=true;fallback.hidden=false};
   if(!src){img.hidden=true;return}
   fallback.hidden=true;img.hidden=false;img.src=src;
  }
  load();
  const cell=box('mon '+cls,img,fallback,name);
  if(tag)cell.append(node('span',tag,'tag'));
  return cell;
 }
 const lineup=(team,highlight=[])=>box('team',...team.map(i=>mon(i,'',highlight.includes(i)?'new':'')));
 const roleLabels=()=>box('slots',...roles.map(role=>node('span',role)));
 const metric=count=>count?count.join(' / '):'未確認';
 function row(...values){return box('line',...values)}
 function renderPosition(i,j){
  const from=own.indexOf(i);
  const tag=from<0?'入れ替え':from===j?'そのまま':roles[from]+'から';
  const cls=from<0?'new':from===j?'':'moved';
  return box('position-row',node('strong',roles[j]),mon(own[j]),
   node('span',from===j?'＝':'→','position-arrow'),mon(i,tag,cls));
 }
 function summary(k,ids){
  const count=c=>ids.filter(i=>codes[k][i]===c).length;
  const w=count('W'),l=count('L'),d=count('D'),unknown=ids.length-w-l-d;
  const bar=box('bar');
  for(const [type,value] of [['i',w],['em',l],['u',d]]){
   const segment=node(type);segment.style.width=(value*100/(ids.length||1))+'%';bar.append(segment);
  }
  const detail=node('div',`${l}敗　${d}分　未判定 ${unknown}`,'sub');
  detail.style.textAlign='right';
  return box('',box('numbers',node('strong',k?'候補':'現在'),bar,
   node('b',ids.length?`${w}勝 / ${ids.length}`:'対象なし')),detail);
 }
 function subset(which){
  const {positions,active:enabled}=pairs[pair];
  if(which&&!enabled)return [];
  return rows.map((_,i)=>i).filter(i=>active.has(i)&&
    (!which||positions.every(id=>rows[i].slice(which-1).includes(id))));
 }
 function wins(k,ids){return ids.filter(i=>codes[k][i]==='W').length}
 function change(i,k=current){
  const a=codes[0][i],b=codes[k][i];
  if(!'WLD'.includes(a)||!'WLD'.includes(b))return 3;
  if(a==='W'&&b!=='W')return 1;
  return b==='W'&&a!=='W'?2:0;
 }
 function comparableWins(ids){
  if(!ids.length)return '対象なし';
  const known=ids.filter(i=>change(i)!==3);
  const pending=ids.length-known.length;
  if(!known.length)return '判定済み 0・未判定 '+pending;
  const counts=`${wins(0,known)}勝 → ${wins(current,known)}勝`;
  return pending?`${counts} / 判定済み ${known.length}・未判定 ${pending}`:`${counts} / ${known.length}`;
 }
 function outcome(k,i){
  const c=codes[k][i],mark={W:'○',L:'×',D:'△',T:'？','?':'？'};
  return node('b',mark[c]+' '+partyOutcome[c],c);
 }
 function renderExample(){
  const i=example;
  panel('rescue');panel('match');
  $('prev').parentElement.hidden=visible.length<2;
  if(i===undefined){
   $('match').textContent='この条件で比較できる選出がありません。';
   return;
  }
  const result=k=>box('',node('strong',k?'候補'+policies(k):'現在'),lineup(teams[k]),outcome(k,i));
  panel('match',box('box',row(node('strong','相手の仮の3体'),node('small',`例 ${i+1} / 60`)),
   roleLabels(),lineup(rows[i],pairs[pair].positions)),box('result',result(0),'→',result(current)),
   box('example-count',`${visible.indexOf(i)+1} / ${visible.length}`));
  // Keep all losses eligible and include a draw only when it costs a win.
  if(codes[current][i]!=='L'&&change(i)!==1)return;
  const other=teams.findIndex((t,k)=>k>0&&k!==current&&codes[k][i]==='W');
  if(other<0)return;
  const button=partyButton('同じ相手でこの条件を比べる',()=>{
   current=other;$('choice').value=String(other);render(i);$('choice').focus();
  },'');
  panel('rescue',row(node('strong',`例 ${i+1}・${caption(rows[i][0])}先発に勝つ別案${policies(other)}`),
   outcome(other,i)),box('box',roleLabels(),lineup(teams[other])),button);
 }
 function renderExamples(target){
  const ids=subset(scope);
  const groups=[ids,...[1,2,3].map(k=>ids.filter(i=>change(i)===k))];
  if(target!==undefined&&ids.includes(target))filter=change(target);
  if(!groups[filter].length)filter=groups[1].length?1:groups[2].length?2:0;
  visible=groups[filter];
  example=visible.includes(target)?target:visible[0];
  for(const [index,b] of Array.from($('examples').children).entries()){
   b.hidden=index===3&&!groups[3].length;
   b.disabled=!groups[index].length;
   b.setAttribute('aria-pressed',String(index===filter));
   b.lastChild.textContent=groups[index].length+'通り';
  }
  renderExample();
 }
 function table(headers,body){
  const el=node('table');
  for(const [n,cells] of [headers,...body].entries()){
   const tr=node('tr');
   for(const [col,value] of cells.entries()){
    const cell=node(!n||!col?'th':'td');cell.append(value);tr.append(cell);
   }
   el.append(tr);
  }
  return el;
 }
 // Role rows partition a pair's joint selections, never the entire preview.
 function roleChange(role,k){
  const ids=role.active, known=ids.filter(i=>change(i,k)!==3);
  const before=wins(0,known),after=wins(k,known);
  return {before,after,known:known.length,missing:ids.length-known.length,
   lost:known.filter(i=>change(i,k)===1),
   gained:known.filter(i=>change(i,k)===2),
   last:before>0&&!after&&known.length===ids.length};
 }
 function tradeoffs(g){
  const section=$('trade');
  section.hidden=!g.roles||!g.active;
  if(section.hidden){panel('cost');return}
  const slot=(s,start)=>cards.findIndex((c,i)=>i>=start&&i<start+6&&c.species===s);
  const name=r=>r.lead?caption(slot(r.lead,6))+'先発':'両方が控え';
  const changes=g.roles.map(r=>roleChange(r,current));
  const missing=changes.reduce((n,c)=>n+c.missing,0);
  const lost=changes.reduce((n,c)=>n+c.lost.length,0),gain=changes.reduce((n,c)=>n+c.gained.length,0);
  const x=g.positions[0],y=g.positions[1],reverse=cards[x].species!==g.members[0];
  const order=teams[current];
  const index=teams.findIndex((t,k)=>!held(k)&&t.every(id=>order.includes(id))&&t[0]===order[0]);
  const splits=info.shield_splits.map(([a,b],i)=>{
   const answer=k=>g.answers[k][i]?.map(([p,q,u,v])=>reverse?[q,p,v,u]:[p,q,u,v]);
   const from=answer(0),to=answer(index);
   return {split:reverse?[b,a]:[a,b],from,to,drop:!!(from&&to&&from.length>to.length)};
  });
  const drop=splits.filter(s=>s.drop).length;
  const tally=missing===g.active?'':`獲得 ${gain}・喪失 ${lost}`;
  panel('reason',node('b','注目の2体の先発・控えと盾配分'),
   node('span',tally+(missing?' 未判定 '+missing:'')));
  changes.forEach((c,i)=>{
   if(c.last)$('reason').append(node('b',name(g.roles[i])+'で対象内の勝ちが消えます','L'));
  });
  if(drop)$('reason').append(node('span',`対応できる組が減る盾配分　${drop}通り`,'L'));
  if(!section.open){panel('cost');return}
  function jump(j,i){
   pair=j;$('pair').value=String(pair);scope=1;section.open=false;render(i);$('match').focus();
  }
  const body=g.roles.map((r,j)=>{
   const c=changes[j];
   const detail=box('',node('b',c.known?`${c.before}勝 → ${c.after}勝 / ${c.known}`:'比較なし',c.last?'L':''),
    node('div',c.known?`獲得 ${c.gained.length}・喪失 ${c.lost.length}`:''));
   if(c.last)detail.append(node('b','残る勝ちなし','L'));
   if(c.missing)detail.append(node('div','未判定 '+c.missing));
   if(r.active.length!==r.raw.length)detail.append(node('div','対象外 '+(r.raw.length-r.active.length)));
   if(c.lost.length)detail.append(partyButton('失う例を見る',()=>jump(pair,c.lost[0]),''));
   return [mon(x,r.lead===cards[x].species?'先発':'控え'),mon(y,r.lead===cards[y].species?'先発':'控え'),detail];
  });
  const roleTable=table(['相手①','相手②','現在 → 候補'],body);
  roleTable.className='role-table';
  const more=node('details');more.append(node('summary','ほかの候補・相棒でも比べる'));
  const optionsTable=teams.slice(1).map((t,j)=>{
   const k=j+1,c=roleChange({active:subset(1)},k);
   const gone=g.roles.filter(r=>roleChange(r,k).last).map(name);
   const b=partyButton(k===current?'表示中':'比べる',()=>{
    section.open=false;current=k;$('choice').value=String(k);filter=1;render();$('choice').focus();
   },'');
   b.disabled=k===current;
   return [box('',lineup(t),held(k)?'盾温存':'通常'),box('',c.known?`＋${c.gained.length} / −${c.lost.length}`:'判定なし',
     c.missing?node('div','未判定 '+c.missing):'',...gone.map(n=>node('div',n+'で0勝','L'))),b];
  });
  more.append(table(['選出・盾方針','獲得 / 喪失','比較'],optionsTable));
  const alerts=[];
  pairs.forEach((p,j)=>{
   if(j===pair||!p.active)return;
   for(const r of p.roles){
    const c=roleChange(r,current);
    if(c.last)alerts.push([box('mates',...p.positions.map(id=>mon(id,r.lead===cards[id].species?'先発':'控え'))),
     c.before+'勝 → 0勝 / '+c.known,partyButton('例',()=>jump(j,c.lost[0]),'')]);
   }
  });
  if(alerts.length)more.append(node('p','ほかの組で勝ちが消える条件です。同じ試合が重なるため合算しません。'),
   table(['相手の2体','現在 → 候補','確認'],alerts));
  const shields=node('details');
  shields.append(node('summary','盾の配分と対応できる組を見る'),node('small','静的な相性の目安です。各側の盾は合計2枚まで。実戦で誰が盾を使ったかは未記録です。'));
  const count=v=>v?v.length+'組':'不明';
  const menu=node('select');menu.setAttribute('aria-label','相手の盾配分');
  splits.forEach((s,i)=>menu.add(new Option(s.split.join(' / ')+'枚　'+count(s.from)+' → '+count(s.to)+(s.drop?' ↓':''),i)));
  const result=box('');
  function draw(){
   const s=splits[Number(menu.value)];
   const one=(label,answers)=>{
    if(!answers?.length)return row(label,answers?'該当なし':'未判定');
    return box('',row(node('strong',label+'・'+count(answers)),node('span','最少 '+(answers[0][2]+answers[0][3])+'枚')),
     ...answers.map(([p,q,u,v])=>box('mates',mon(slot(p,0),'盾 '+u+'枚'),mon(slot(q,0),'盾 '+v+'枚'))));
   };
   result.replaceChildren(one('現在',s.from),one('候補',s.to));
  }
  menu.onchange=draw;menu.value=String(Math.max(0,splits.findIndex(s=>s.drop)));draw();
  shields.append(box('mates',mon(x),mon(y)),box('rowselect','相手の盾',menu),result,
   node('small','左右それぞれに、相性値が500を超える別の1体を割り当てます。盾は必要な最少枚数です。'));
  panel('cost',roleTable,node('small','双方で判定できた対戦だけを比較。未判定がある役割では勝ちが消えたと断定しません。'),shields,more);
 }
 function full(){
  const sets=[0,1,2].map(subset);
  function count(k,ids){
   if(!ids.length)return '—';
   const pending=ids.filter(i=>'T?'.includes(codes[k][i])).length;
   return `${wins(k,ids)}/${ids.length}`+(pending?' 未判定 '+pending:'');
  }
  const stats=teams.map((t,k)=>[box('',lineup(t),held(k)?'盾温存':''),...sets.map(ids=>count(k,ids))]);
  const details=rows.map((t,i)=>{
   const b=partyButton(String(i+1),()=>{
    scope=0;$('full').open=false;render(i);$('match').focus();
   },'');
   b.disabled=!active.has(i);
   return [lineup(t),...([0,current].map(k=>b.disabled?'対象外':outcome(k,i))),b];
  });
  panel('all',node('p',`勝ち数 / 対象数。自分の通常選出60通りのうち未検査 ${info.unchecked}通り。`),
   table(['先発・控え1・控え2','全体','一緒','控え'],stats),
   node('p','相手の番号で対戦例を表示します。'),table(['相手（先発が左）','現在','候補','例'],details));
 }
 function render(target){
  const g=pairs[pair],[x,y]=g.positions;
  panel('seen',box('pair',mon(x),node('b','＋'),mon(y)),
   box('fact',node('small','一緒に登録'),node('div',metric(g.registered),g.registered?'big':'')));
  $('observed').textContent='実選出の記録　'+metric(g.selected);
  panel('mine',box('position-row position-head',node('span'),node('b','変更前'),node('span'),node('b',held(current)?'変更後・盾温存':'変更後')),
   ...teams[current].map(renderPosition));
  const ids=subset(scope);
  for(const [n,b] of Array.from($('scopes').children).entries()){
   b.setAttribute('aria-pressed',String(n===scope));
   b.lastChild.textContent=subset(n).length+'通り';
  }
  const legend=box('',node('b','■ 勝ち　','W'),node('b','■ 負け','L'));
  panel('barpanel',row(node('b',labels[scope]+'の試算'),legend),summary(0,ids),summary(current,ids));
  for(const n of (scope===0?[1,2]:[scope===1?2:1,0])){
   const alt=subset(n);
   const changeText=comparableWins(alt);
   $('barpanel').append(row(node('b',labels[n]+'なら'),node('strong',changeText)));
  }
  tradeoffs(g);
  const signal=g.static_known?(g.static_signal>0?'補完の兆候あり':'補完の兆候なし'):'未判定';
  panel('source',node('p',`${partyAreas[field.id]}・${info.hypothetical?'仮説を含む構築':'指定した相手'}。静的な相性は${signal}。`),
   node('p',`相手60通り中、集計対象 ${active.size}通り。対象外 ${60-active.size}通り。${g.locked?'この組の重要度は固定。':''}`),
   node('p','勝敗は3対3の計算結果です。時計終了と未計算は未判定に含め、勝ちの増減から外します。'));
  if($('full').open)full();
  renderExamples(target);
 }
 function buttons(id,names,select){
  names.forEach((name,k)=>{
   const b=partyButton(name,()=>select(k),'');
   b.append(node('br'),node('span'));$(id).append(b);
  });
 }
 let resize,expired=false;
 function valid(){
  if(expired)return false;
  if(view.host.isConnected&&isCurrent())return true;
  expired=true;
  resize?.disconnect();
  if(view.host.isConnected){
   view.replaceChildren(node('p','分析条件が変わりました。戻って現在の結果を確認してください。'));
  }
  return false;
 }
 function start(){
  const sides=['自分側','相手側'];
  sides.forEach((side,k)=>{
   const team=Array.from({length:6},(_,i)=>6*k+i);
   $('rosters').append(box('tile',node('strong',side),box('roster',...team.map(i=>mon(i)))));
   $('ivs').append(node('strong',side+'　攻撃 / 防御 / HP'));
   for(const i of team){
    const c=cards[i];
    $('ivs').append(box('iv',mon(i),node('b','CP '+(c.cp??'不明')),c.ivs?.join(' / ')||'個体値不明',node('br'),'Lv '+(c.level??'不明')));
   }
  });
  pairs.forEach((g,i)=>{
   const label=g.positions.map(caption).join(' ＋ ')+(g.active?'':'（対象外）');
   $('pair').add(new Option(label,i,false,i===pair));
  });
  teams.slice(1).forEach((t,j)=>{
   $('choice').add(new Option(caption(t[0])+'先発・'+t.slice(1).map(caption).join('・')+policies(j+1),j+1));
  });
  $('pair').onchange=()=>{if(!valid())return;pair=Number($('pair').value);filter=1;render()};
  $('choice').onchange=()=>{if(!valid())return;current=Number($('choice').value);filter=1;render()};
  buttons('scopes',labels,k=>{scope=k;filter=1;render()});
  buttons('examples',['すべて','勝ちを失う','新たに勝つ','未判定'],k=>{filter=k;renderExamples()});
  for(const [id,offset] of [['prev',-1],['next',1]]){
   $(id).onclick=()=>{
    example=visible[(visible.indexOf(example)+offset+visible.length)%visible.length];
    renderExample();
   };
  }
  $('match').tabIndex=-1;
  $('trade').ontoggle=()=>{if(valid())tradeoffs(pairs[pair])};
  $('full').ontoggle=()=>{
   if(!valid())return;
   if($('full').open)full();else panel('all');
  };
  resize=new ResizeObserver(()=>{
   if(!valid())return;
   const rescue=$('rescue'),choose=$('choose'),details=$('full');
   if(!rescue||!choose||!details){resize.disconnect();return}
   if(innerWidth>=700){
    if(rescue.parentNode!==choose)choose.append(rescue);
   }else if(rescue.nextElementSibling!==details)details.before(rescue);
  });
  resize.observe(view.host);
  for(const eventName of ['click','input','change','toggle']){
   view.addEventListener(eventName,event=>{
    if(valid())return;
    event.stopPropagation();
    event.preventDefault();
   },true);
  }
  render();
 }
 const ids=[...new Set(cards.map((_,i)=>portrait(i)).filter(Number.isInteger))];
 start();
 if(ids.length)api('party/portraits',{ids}).then(response=>{
  if(!valid())return;
  for(const id of ids){
   const src=response.pictures?.[id];
   if(typeof src==='string'&&src.startsWith('data:image/webp;base64,'))pictures.set(id,src);
  }
  for(const img of view.querySelectorAll('img[data-slot]')){
   const src=pictures.get(portrait(Number(img.dataset.slot)));
   if(!src)continue;
   img.hidden=false;img.nextElementSibling.hidden=true;img.src=src;
  }
 }).catch(()=>{}); // The species labels and missing-image messages remain visible.
}
