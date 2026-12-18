/* Shared pure logic. The APK bundles these exact bytes; no engine/network dependency. */
(function(root,factory){const api=factory();if(typeof module==='object')module.exports=api;else root.Flashcards=factory();})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const DAY=86400000;
  const sequence=c=>c.sequence||Array(4).fill(c.charged);
  const path=c=>{if(!c.sequence)return c.charged;const ids=c.sequence;return ids.every(id=>id===ids[0])?ids[0]:'sequence:'+ids.join('>');};
  const key=c=>[c.species,c.fast,path(c)].join('|');
  function counts(gain,cost,n=4,initial=0){
    if(!Number.isFinite(gain)||gain<=0||gain>100||!Number.isFinite(cost)||cost<=0||cost>100)throw Error('技のエネルギーが不正です');
    if(!Number.isFinite(initial)||initial<0||initial>100)throw Error('開始エネルギーが不正です');
    let energy=initial;const result=[];
    for(let i=0;i<n;i++){let count=0;while(energy<cost){energy=Math.min(100,energy+gain);count++;}energy-=cost;result.push(count);}
    return result;
  }
  function afterHeavy(gain,cost,heavyCost){
    const first=counts(gain,heavyCost,1)[0];
    const remaining=Math.min(100,first*gain)-heavyCost;
    // Four charged attacks total: heavy opener, then three target attacks.
    return {first,remaining,counts:[first,...counts(gain,cost,3,remaining)]};
  }
  function sequenceCounts(gain,costs){
    if(!Array.isArray(costs)||costs.length!==4)throw Error('ゲージ技を4つ指定してください');
    let energy=0;
    return costs.map(cost=>{const count=counts(gain,cost,1,energy)[0];energy=Math.min(100,energy+count*gain)-cost;return count;});
  }
  function answer(c,moves){return sequenceCounts(moves[c.fast]?.gain,sequence(c).map(id=>moves[id]?.cost));}
  function relativeCounts(values,turns){
    if(!Array.isArray(values)||values.length!==4||values.some(v=>!Number.isInteger(v)||v<0)||![2,3,4,5].includes(turns))throw Error('ターン数が不正です');
    let total=0,previous=0;
    return values.map(v=>{total+=v;const completed=Math.floor(total/turns),delta=completed-previous;previous=completed;return delta;});
  }
  function alternatives(card,moves){
    const gain=moves[card.fast].gain,cost=moves[card.charged].cost,normal=counts(gain,cost);
    const groups=new Map();
    for(const id of card.heavy||[]){const heavyCost=moves[id]?.cost;if(!(heavyCost>cost))continue;
      const result=afterHeavy(gain,cost,heavyCost);
      // A slower opener alone is not an alternative target cadence.
      if(result.counts.slice(1).every((v,i)=>v===normal[i+1]))continue;
      const k=JSON.stringify([result.first,result.counts]);
      if(!groups.has(k))groups.set(k,{...result,moves:[]});groups.get(k).moves.push(id);
    }
    return [...groups.values()];
  }
  const baseSpecies=id=>id.replace(/_shadow$/,'');
  const studyKey=(c,moves)=>[baseSpecies(c.species),c.fast,path(c),signature(c,moves)].join('|');
  function deduplicate(items,moves){
    const map=new Map();for(const c of items){
      const k=studyKey(c,moves);
      const old=map.get(k);if(!old||old.species.endsWith('_shadow')&&!c.species.endsWith('_shadow'))map.set(k,c);
    }return [...map.values()];
  }
  function shuffle(items,random=Math.random){
    const a=items.slice();for(let i=a.length-1;i>0;i--){const j=Math.floor(random()*(i+1));[a[i],a[j]]=[a[j],a[i]];}
    if(a.length>1&&a.every((c,i)=>key(c)===key(items[i])))[a[0],a[1]]=[a[1],a[0]];
    return a;
  }
  function signature(c,moves){const f=moves[c.fast];return JSON.stringify([f?.gain,...(path(c).startsWith('sequence:')?sequence(c).map(id=>moves[id]?.cost):[moves[c.charged]?.cost])]);}
  function cards(rows,catalog){
    const result=new Map();let invalid=0;
    for(const row of rows||[]){
      const p=catalog.species[row.species];
      if(row.sequences!==undefined){
        if(!Array.isArray(row.sequences)||!row.sequences.length){invalid++;continue;}
        for(const fast of row.fast||[])for(const ids of row.sequences){
          if(!p||!p.fast.includes(fast)||!Array.isArray(ids)||ids.length!==4||!ids.every(id=>p.charged.includes(id))){invalid++;continue;}
          const c={species:row.species,fast,charged:ids[0],sequence:ids.slice()};
          try{answer(c,catalog.moves);result.set(key(c),c);}catch(_){invalid++;}
        }
        continue;
      }
      for(const fast of row.fast||[])for(const charged of row.charged||[]){
        const c={species:row.species,fast,charged};
        if(!p||!p.fast.includes(fast)||!p.charged.includes(charged)){invalid++;continue;}
        try{counts(catalog.moves[fast]?.gain,catalog.moves[charged]?.cost);result.set(key(c),c);}catch(_){invalid++;}
      }
    }
    return {items:[...result.values()],invalid};
  }
  function deckCards(deck,catalog){
    const compiled=cards([...(deck.rows||[]),...(deck.extra||[])],catalog);
    const excluded=new Set(deck.excluded||[]);
    const available=compiled.items.filter(c=>!excluded.has(key(c)));
    const pools=new Map();
    for(const c of available){const k=baseSpecies(c.species)+'|'+c.fast;if(!pools.has(k))pools.set(k,new Set());pools.get(k).add(c.charged);}
    const enriched=available.map(c=>({...c,heavy:[...pools.get(baseSpecies(c.species)+'|'+c.fast)].filter(id=>
      catalog.moves[id].cost>catalog.moves[c.charged].cost)}));
    const questions=[];
    for(const c of enriched){questions.push(c);if(c.sequence)continue;
      for(const alt of alternatives(c,catalog.moves))for(const opener of alt.moves){
        const mixed={species:c.species,fast:c.fast,charged:opener,sequence:[opener,c.charged,c.charged,c.charged]};
        if(!excluded.has(key(mixed)))questions.push(mixed);
      }
    }
    return {...compiled,items:deduplicate(questions,catalog.moves)};
  }
  function stateFor(card,stored,moves){
    const answer=signature(card,moves);
    // Names/rank changes keep history. Energy changes invalidate just that answer.
    if(!stored||stored.signature!==answer)return {id:key(card),signature:answer,reps:0,ease:2.5,interval:0,due:0,lapses:0,seen:0};
    return {...stored,id:key(card)};
  }
  function reviewState(card,stored,moves){
    const paired={...card,species:card.species.endsWith('_shadow')?baseSpecies(card.species):card.species+'_shadow'};
    const valid=[stored[key(card)],stored[key(paired)]].filter(s=>s&&s.signature===signature(card,moves));
    valid.sort((a,b)=>(b.last||0)-(a.last||0));
    return stateFor(card,valid[0],moves);
  }
  function latestMissed(state,knownGrade){
    // Before lastCorrect existed, a recorded miss reset reps and incremented lapses.
    if(!state.seen)return false;
    if(typeof state.lastCorrect==='boolean')return !state.lastCorrect;
    if(typeof knownGrade==='boolean')return !knownGrade;
    return state.reps===0&&state.lapses>0;
  }
  function review(state,correct,now=Date.now()){
    if(typeof correct!=='boolean'||!Number.isFinite(now))throw Error('評価が不正です');
    const s={...state,seen:state.seen+1,last:now,lastCorrect:correct};
    // Two-button adaptation of SM-2: correct=q4, review=q2, plus a 10min relearning step.
    const q=correct?4:2;
    s.ease=Math.max(1.3,state.ease+0.1-(5-q)*(0.08+(5-q)*0.02));
    if(correct&&state.seen&&state.due>now&&!latestMissed(state))return s; // Early practice never postpones a scheduled review.
    if(correct){s.reps++;s.interval=s.reps===1?1:s.reps===2?6:Math.ceil(state.interval*state.ease);s.due=now+s.interval*DAY;}
    else{s.reps=0;s.interval=0;s.lapses++;s.due=now+600000;}
    return s;
  }
  const MAX_WEAK_SPECIES=256;
  function normalizeWeakSpecies(values){
    if(!Array.isArray(values))return [];
    const ids=new Set();
    for(const id of values){
      if(typeof id==='string'&&/^[a-z0-9_-]{1,100}$/.test(id))ids.add(id);
      if(ids.size===MAX_WEAK_SPECIES)break;
    }
    return [...ids];
  }
  function planStudy(items,stored,moves,now=Date.now(),{weakSpecies=[],weakOnly=false,previousSession=null}={}){
    // Old results could mark an early retry correct without changing the review's reps/due.
    // Use the last retained session grade when present; never rewrite stored histories on load.
    const knownGrades=new Map();
    for(let i=0;i<Math.min(previousSession?.index||0,previousSession?.cards?.length||0);i++){
      const grade=previousSession.grades?.[i];
      if(typeof grade==='boolean')knownGrades.set(studyKey(previousSession.cards[i],moves),grade);
    }
    const weak=new Set(normalizeWeakSpecies(weakSpecies));
    const weakFirst=(a,b)=>Number(weak.has(b.c.species))-Number(weak.has(a.c.species));
    const groups=['missed','learning','due','new'];
    const counts={missed:0,learning:0,due:0,new:0};
    const buckets=groups.map(()=>[]),reasons=Object.create(null);
    let nextDue=null;
    const scoped=weakOnly?items.filter(c=>weak.has(c.species)):items;
    for(const c of deduplicate(scoped,moves)){
      const id=key(c);
      const s=reviewState(c,stored,moves);
      const group=latestMissed(s,knownGrades.get(studyKey(c,moves)))?0:!s.seen?3:s.due>now?-1:s.reps<2?1:2;
      if(group<0){
        // Capacity is an upper bound; early correct cards never fill it.
        if(nextDue===null||s.due<nextDue)nextDue=s.due;
        continue;
      }
      buckets[group].push({c,s,id});
      counts[groups[group]]++;
      reasons[id]=groups[group];
    }
    for(const bucket of buckets)bucket.sort((a,b)=>weakFirst(a,b)||
      b.s.lapses-a.s.lapses||a.s.due-b.s.due||a.id.localeCompare(b.id));
    return {cards:buckets.flat().map(x=>x.c),counts,reasons,nextDue};
  }
  function select(items,stored,moves,limit,now=Date.now(),options={}){
    if(![10,30].includes(limit))throw Error('10・30問から選択してください');
    return planStudy(items,stored,moves,now,options).cards.slice(0,limit);
  }
  function retryMissed(session,items,stored,moves,now=Date.now()){
    const offered=new Set((session?.cards||[]).map(c=>studyKey(c,moves)));
    const plan=planStudy(items,stored,moves,now,{previousSession:session});
    const cards=plan.cards.filter(c=>offered.has(studyKey(c,moves))&&plan.reasons[key(c)]==='missed');
    const last=session?.cards[Math.min(session.index,session.cards.length)-1];
    if(last&&cards[0]&&studyKey(last,moves)===studyKey(cards[0],moves)){
      if(cards.length>1)cards.push(cards.shift());
      else {
        const state=reviewState(cards[0],stored,moves);
        if(state.due>now)return {cards:[],waitUntil:state.due};
      }
    }
    return {cards,waitUntil:null};
  }
  function dueInfo(decks,catalog,stored,now=Date.now()){
    const all=new Map();for(const d of decks)for(const c of deckCards(d,catalog).items)all.set(key(c),c);
    let next=null,due=0;
    for(const c of all.values()){const s=reviewState(c,stored,catalog.moves);if(!s.seen)continue;if(s.due<=now)due++;if(next===null||s.due<next)next=s.due;}
    return {next,due};
  }
  function mergeDecks(local,remote){
    const existing=new Map(local.map(d=>[d.id,d]));const result=[];
    for(const d of remote){const old=existing.get(d.id);if(d.id==='meta:legacy'&&old?.revision&&!d.revision){result.push(old);existing.delete(d.id);continue;}result.push({...d,extra:old?.extra||[],excluded:old?.excluded||[]});existing.delete(d.id);}
    // A private source is retained offline until an authenticated refresh confirms its removal.
    for(const d of existing.values())result.push(d);
    return result;
  }
  function gradeSession(session,correct){
    const grades=Array.isArray(session.grades)?session.grades.slice():[];
    // Earlier answers in a legacy session are unknown, not incorrect.
    while(grades.length<session.index)grades.push(null);
    grades[session.index]=correct;
    return {...session,index:session.index+1,grades};
  }
  function sessionResult(session){
    let correct=0,answered=0;const missed=[];
    for(let i=0;i<Math.min(session.index,session.cards.length);i++){
      const grade=session.grades?.[i];
      if(grade===true){correct++;answered++;}
      else if(grade===false){missed.push(session.cards[i]);answered++;}
    }
    return {correct,answered,missed,percent:answered?Math.round(100*correct/answered):null};
  }
  const RECALL_MIN_MS=200,RECALL_MAX_MS=120000,RECALL_STEP_MS=100;
  const RECALL_WINDOW=9,RECALL_MIN_SAMPLES=5;
  // Attempt IDs are ephemeral render tokens, not card IDs. A rerender never restarts
  // the same attempt, or turns a hidden/discarded attempt into a fresh measurement.
  function recallClock(state,{type,token,now,visible=false}){
    if(typeof token!=='string'||!token)return state;
    const validTime=Number.isFinite(now)&&now>=0;
    if(type==='show'&&state?.token!==token)
      return {token,start:visible&&validTime?now:null,revealMs:null};
    if(state?.token!==token)return state;
    if(type==='discard')return {token,start:null,revealMs:null};
    if(type!=='reveal'||state.start===null)return state;
    const elapsed=now-state.start;
    return {
      token,start:null,
      revealMs:visible&&validTime&&elapsed>=RECALL_MIN_MS&&elapsed<=RECALL_MAX_MS
        ?Math.round(elapsed/RECALL_STEP_MS)*RECALL_STEP_MS:null,
    };
  }
  function recallSample(state,token,correct){
    return state&&state.token===token&&correct===true?state.revealMs:null;
  }
  function validRecallSample(ms){
    return Number.isInteger(ms)&&ms>=RECALL_MIN_MS&&ms<=RECALL_MAX_MS&&ms%RECALL_STEP_MS===0;
  }
  function appendRecallSample(history,ms){
    const recent=Array.isArray(history)?history.slice(-RECALL_WINDOW).filter(validRecallSample):[];
    if(validRecallSample(ms))recent.push(ms);
    return recent.slice(-RECALL_WINDOW);
  }
  function summarizeRecall(history){
    const recent=appendRecallSample(history,null);
    if(recent.length<RECALL_MIN_SAMPLES)return {samples:recent.length,medianMs:null};
    const sorted=recent.slice().sort((a,b)=>a-b),mid=Math.floor(sorted.length/2);
    const medianMs=sorted.length%2?sorted[mid]:(sorted[mid-1]+sorted[mid])/2;
    return {samples:sorted.length,medianMs};
  }
  return {DAY,key,studyKey,sequence,sequenceCounts,answer,relativeCounts,counts,afterHeavy,alternatives,deduplicate,shuffle,cards,deckCards,signature,stateFor,reviewState,review,planStudy,select,retryMissed,dueInfo,mergeDecks,gradeSession,sessionResult,normalizeWeakSpecies,MAX_WEAK_SPECIES,recallClock,recallSample,appendRecallSample,summarizeRecall};
});
