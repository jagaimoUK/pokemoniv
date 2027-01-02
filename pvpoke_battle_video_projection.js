// Only the server's allowlisted summary may cross the local-analysis boundary.
// Never expose the solver's per-individual states, raw OCR or exact HP.
function validateVideoReconstruction(doc,{check,int,pair,tuple}){
 const {anchors,spans}=doc.reconstruction;
 const exact=(v,names)=>v&&Object.keys(v).sort().join(',')===names;
 const move=s=>typeof s==='string'&&/^[A-Z0-9_]{1,60}$/.test(s);
 const sides=['self','opponent'];
 check(exact(doc.reconstruction,'anchors,spans')&&Array.isArray(anchors)&&anchors.length>=2&&anchors.length<=doc.points.length);
 const times=new Map();
 let pi=-1,pt=-1;
 for(const anchor of anchors){
  check(tuple(anchor,2)&&int(anchor[0],doc.points.length-1,pi+1)&&int(anchor[1],4096,pt+1));
  if(pi>=0)check(anchor[1]-pt<=Math.ceil((doc.points[anchor[0]][2]-doc.points[pi][2])/500000)+3);
  [pi,pt]=anchor;times.set(pi,pt);
 }
 check(Array.isArray(spans)&&spans.length&&spans.length<=240);
 let end=0;
 for(const span of spans){
  const {a,b,actions,result:r}=span;
  check(exact(span,'a,actions,b,result')&&int(a,pi,end)&&int(b,pi,a+1));
  end=b;
  const len=r.turns,ok=r.status==='ok';
  check(int(len,60,1)&&times.get(b)-times.get(a)===len);
  check(exact(r,ok?'opponent,rules,self,status,turns':'rules,status,turns'));
  check(['current','legacy','unknown'].includes(r.rules)&&(!ok||r.rules==='current'));
  check(['ok','unknown_rules','truncated','unsupported','conflict','unverified'].includes(r.status));
  check(Array.isArray(actions)&&actions.length<=len*4);
  const used=new Set();
  for(const x of actions){
   check(Object.keys(x).every(k=>['turn','side','type','move','shielded'].includes(k)));
   check(int(x.turn,len,1)&&sides.includes(x.side)&&['charge','fast','wait','switch','replace','post_switch'].includes(x.type));
   const key=[x.turn,x.side,['replace','post_switch'].includes(x.type)].join(':');
   check(!used.has(key));used.add(key);
   if(Object.hasOwn(x,'move'))check(['fast','charge'].includes(x.type)&&move(x.move));
   if(Object.hasOwn(x,'shielded'))check(x.type==='charge'&&typeof x.shielded==='boolean');
  }
  if(!ok)continue;
  check(doc.engine?.[2]===true&&doc.points.slice(a,b+1).every(p=>p[7]!=='excluded'));
  for(const side of sides){
   const s=r[side];
   check(exact(s,'cancelTurns,count,energy,fast,hitTurns,startTurns'));
   check(s.fast===null||tuple(s.fast,2)&&move(s.fast[0])&&int(s.fast[1],5,1));
   check(pair(s.count,len)&&pair(s.energy,100));
   for(const ts of [s.startTurns,s.cancelTurns,s.hitTurns])
    check(Array.isArray(ts)&&ts.length<=len&&ts.every((t,i)=>int(t,len,(ts[i-1]||0)+1)));
   check(s.hitTurns.length<=s.count[0]&&!s.cancelTurns.some(t=>s.hitTurns.includes(t)));
  }
 }
}

function battleReviewRows(doc,manual,viewer){
 const times=doc.points.map((_,i)=>videoSourceUs(doc,i));
 const moments=[],checks=[],turns=[],actions=[],matchups=[];
 const sideName={self:'自分',opponent:'相手'};
 const sides=Object.keys(sideName);
 const moveName=id=>{
  const catalog=typeof partyMoveNames==='undefined'?null:partyMoveNames;
  const value=catalog&&Object.hasOwn(catalog,id)?catalog[id]:null;
  return typeof value?.name_ja==='string'&&value.name_ja.trim()?value.name_ja:'技名不明';
 };
 const events=doc.events.map(([i,side,kind])=>[times[i],side,kind]).concat(manual);
 const addMoment=(t,title,detail='')=>{
  const id=t+':'+title;
  if(!moments.some(m=>m.id===id))moments.push({sourceUs:t,title,detail,id});
 };
 for(const [t,side,kind] of events){
  if(kind==='shield'||kind==='switch')addMoment(t,sideName[side]+(kind==='shield'?'のシールド':'の交代'));
  if(side==='result')addMoment(t,'試合結果',({win:'勝ち',loss:'負け',draw:'引き分け',interrupt:'中断',unknown:'不明'})[kind]);
 }
 const corrected=new Map();
 for(const [t,side,value] of viewer.edits)corrected.set(t+':'+side,value);
 const checkAt=(sourceUs,side,detail)=>{
  const id=sourceUs+':'+side;
  const existing=checks.find(c=>c.id===id);
  if(existing){
   if(!existing.detail.includes(detail))existing.detail+=' '+detail;
   return;
  }
  checks.push({sourceUs,side,id,detail,energy:corrected.get(id)??null,
   ...(corrected.has(id)?{energyStatus:'corrected'}:{})});
 };
 const warnings={gap:'映像が途切れています。',excluded:'演出中の残量を確認できません。'};
 for(let i=0;i<doc.points.length;i++){
  const p=doc.points[i],prev=doc.points[i-1];
  if(warnings[p[7]]&&prev?.[7]!==p[7])checkAt(times[i],'self',warnings[p[7]]+' ゲージ残量は不明です。');
  if(!prev||p[3]===null||prev[3]===null||warnings[p[7]]||warnings[prev[7]]||times[i]-times[i-1]>2000000)continue;
  if(prev[3]-p[3]>=100&&!events.some(([t,s,k])=>s==='self'&&k==='switch'&&t>=times[i-1]&&t<=times[i]))
   addMoment(times[i],'自分のHP表示が大きく下がった場面','交代と受けた技を確認');
 }
 const info=doc.reconstruction;
 for(const [,b,,own,foe] of doc.windows){
  if(info?.spans.some(span=>span.b===b))continue;
  for(const [i,s] of [own,foe].entries()){
   if(s[0]!=='conditional_unique'||!s[2]||s[2][0]!==s[2][1])
    checkAt(times[b],sides[i],sideName[sides[i]]+'のゲージ残量を確認してください。');
  }
 }
 // The fill of a charge button is not an energy reading. Let a reviewer
 // enter the value only at a moment they explicitly chose to revisit.
 if(!info&&!doc.windows.length)for(const t of viewer.marks)for(const side of sides)
  checkAt(t,side,sideName[side]+'のゲージ残量は未確認です。');
 for(const [t,side] of viewer.edits)checkAt(t,side,sideName[side]+'のゲージ残量を見直す');
 if(info){
  const anchored=new Map(info.anchors);
  const indices=new Map(info.anchors.map(([i,t])=>[t,i]));
  const first=anchored.get(info.spans[0].a),last=info.anchors.at(-1)[1];
  const cuts=new Map();
  function add(side,turn,label,kind,end=turn,note=''){
   if(turn<first||turn>last)return;
   const row={id:side+'-'+turn+'-'+kind+'-'+actions.length,side,startTurn:turn,endTurn:Math.min(last,end),kind,label,note,points:[]};
   actions.push(row);return row;
  }
  function boundary(t,side){
   if(!cuts.has(t))cuts.set(t,new Set());
   cuts.get(t).add(side);
  }
  const energy=new Map(),covered=new Set(),restarts=new Set();
  let previousEnd,dirty=false;
  for(const {a,b,result:r,actions:inputs} of info.spans){
   const origin=anchored.get(a);
   if(previousEnd!==undefined&&origin>previousEnd){
    dirty=false;
    restarts.add(origin);
    addMoment(times[a],'解析を再開','T'+previousEnd+'の後からT'+origin+'までの行動は未確認です。');
   }
   previousEnd=anchored.get(b);
   if(origin>=first)covered.add(origin);
   for(let t=origin+1;t<=previousEnd;t++)covered.add(t);
   // A changed premise can invalidate downstream state at a shared anchor.
   // A gap starts an independently anchored span.
   dirty=dirty||viewer.edits.some(([t])=>t>=times[a]&&t<=times[b])||
    manual.some(([t,s,k])=>t>=times[a]&&t<=times[b]&&!doc.events.some(([i,x,y])=>t===times[i]&&x===s&&y===k));
   if(r.status!=='ok'||dirty){
    const reason={unsupported:'対応していない規則または技です。',unknown_rules:'対戦規則の版が未確認です。',
     unverified:'技データの版が未確認です。',truncated:'探索の上限に達しました。',
     conflict:'観測と入力条件が一致しません。'}[r.status];
    for(const side of sides)checkAt(times[b],side,dirty?'修正した区間の推定を保留しています。':reason);
    continue;
   }
   for(const side of sides){
    const s=r[side];
    const accounted=new Set();
    for(const n of s.startTurns){
     const d=s.fast?.[1]||1;
     const cancel=s.cancelTurns.find(t=>t>=n&&t<n+d);
     const hit=s.hitTurns.find(t=>t>=n&&t<n+d);
     const end=cancel??hit??Math.min(r.turns,n+d-1);
     if(cancel||hit)accounted.add(end);
     add(side,origin+n,s.fast?moveName(s.fast[0]):'通常技','fast',origin+end,
      cancel?'取消':hit?'':'命中未確定');
    }
    for(const n of s.hitTurns)if(!accounted.has(n))add(side,origin+n,'通常技命中','fast',origin+n,'開始時刻不明');
    for(const n of s.cancelTurns)if(!accounted.has(n))add(side,origin+n,'通常技取消','fast',origin+n,'開始時刻不明');
    if(s.count[1]>s.hitTurns.length){
     const text=s.count[0]===s.count[1]?s.count[0]:s.count.join('〜');
     addMoment(times[b],sideName[side]+'の通常技 '+text+'回',
      'T'+(origin+1)+'〜'+(origin+r.turns)+'。命中したターンをすべては特定できません。');
    }
    energy.set(anchored.get(b)+':'+side,s.energy);
    if(s.energy[0]!==s.energy[1])checkAt(times[b],side,sideName[side]+'のゲージ残量を確認してください。');
   }
   for(const x of inputs){
    const t=origin+x.turn,side=x.side;
    if(x.type==='charge'){
     add(side,t,'ゲージ技の入力','charge');
     if(x.turn===r.turns)continue;
     const label=x.move?moveName(x.move):'ゲージ技';
     const simultaneous=inputs.some(y=>y.type==='charge'&&y.turn===x.turn&&y.side!==side);
     add(side,t+1,label,'charge',t+1,simultaneous?'発動順と消費は未確認':'ゲージ消費');
     if(x.shielded)add(side==='self'?'opponent':'self',t+1,'シールド','shield');
     if(!simultaneous&&indices.has(t+1))addMoment(times[indices.get(t+1)],sideName[side]+'の'+label);
    }else if(['switch','replace','post_switch'].includes(x.type)){
     boundary(t,side);add(side,t,'交代','switch');
    }else if(x.type==='wait')add(side,t,'待機','wait');
   }
  }
  for(const [us,side,kind] of events){
   const t=anchored.get(times.indexOf(us));
   if(t==null||side==='result')continue;
   if(kind==='switch')boundary(t,side);
   if(['switch','shield'].includes(kind)&&!actions.some(x=>x.startTurn===t&&x.side===side&&x.kind===kind))
    add(side,t,kind==='shield'?'シールド':'交代',kind);
  }
  const names=sides.map((_,i)=>{
   const id=doc.team?.teams[i][0][0];
   return id&&doc.team.start===info.anchors[0][0]?'仮定 '+(typeof partyDisplay==='function'?partyDisplay(id):id):'不明';
  });
  let priorTurn=null;
  function stateAt(t){
   const i=indices.get(t);
   if(i==null)return '';
   const readings=[];
   for(const [k,side] of sides.entries()){
    const hp=doc.points[i][3+k],key=times[i]+':'+side;
    const e=corrected.has(key)?corrected.get(key):energy.get(t+':'+side);
    const values=[];
    if(hp!=null)values.push('HP '+hp/10+'%');
    if(e!=null)values.push('E '+(Array.isArray(e)?(e[0]===e[1]?e[0]:e.join('〜')):e)+(corrected.has(key)?'（修正）':'（推定）'));
    if(values.length)readings.push(sideName[side]+' '+values.join(' '));
   }
   return readings.join(' ／ ');
  }
  for(const t of covered){
   if(restarts.has(t))names.fill('不明');
   if(cuts.has(t))for(const side of cuts.get(t))names[sides.indexOf(side)]='不明';
   if(t===first||cuts.has(t)||restarts.has(t)){
    if(matchups.length)matchups.at(-1).endText=stateAt(priorTurn);
    matchups.push({id:matchups.length+1,self:names[0],opponent:names[1],startText:stateAt(t)});
   }
   priorTurn=t;
   const i=indices.get(t),sourceUs=times[i]??null;
   turns.push({turn:t,sourceUs,matchupId:matchups.length});
   for(const [k,side] of sides.entries()){
    const hp=doc.points[i]?.[3+k],key=sourceUs+':'+side;
    const e=corrected.has(key)?corrected.get(key):energy.get(t+':'+side);
    const hpChange=hp!=null&&(t===first||restarts.has(t)||cuts.get(t)?.has(side)||doc.points[i-1]?.[3+k]!==hp);
    if(!hpChange&&e==null)continue;
    // The endpoint belongs to the incoming slot, even when the outgoing
    // Pokémon used a charged move or completed a fast move on the same T.
    const incoming=cuts.get(t)?.has(side)&&actions.find(x=>x.side===side&&x.startTurn===t&&x.kind==='switch');
    const act=incoming||actions.find(x=>x.side===side&&x.startTurn<=t&&x.endTurn>=t)||add(side,t,'','unknown');
    const shield=hpChange&&!incoming&&actions.find(x=>x.side===side&&x.startTurn===t&&x.kind==='shield');
    const energyStatus=corrected.has(key)?'corrected':'estimated';
    if(shield&&shield!==act)shield.points.push({turn:t,hpPercent:hp/10});
    if(!shield||shield===act||e!=null)
     act.points.push({turn:t,hpPercent:hpChange&&(!shield||shield===act)?hp/10:null,energy:e,energyStatus});
   }
  }
  if(matchups.length)matchups.at(-1).endText=stateAt(priorTurn);
 }
 return {turns,actions,matchups,moments:moments.sort((a,b)=>a.sourceUs-b.sourceUs),checks:checks.sort((a,b)=>a.sourceUs-b.sourceUs)};
}
