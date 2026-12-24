const assert=require('assert'),C=require('../flashcards_core.js');
const cat={species:{a:{fast:['F','G'],charged:['X','Y','Z']}},moves:{F:{gain:9},G:{gain:7},X:{cost:40},Y:{cost:55},Z:{cost:100}}};
const card={species:'a',fast:'F',charged:'X'};
assert.deepEqual(C.counts(9,40),[5,4,5,4]);
assert.deepEqual(C.counts(7,100),[15,15,15,15]); // 100-energy cap discards overflow.
for(const invalid of [0,-1,101,NaN,Infinity])assert.throws(()=>C.counts(invalid,40));
for(const invalid of [0,-1,101,NaN,Infinity])assert.throws(()=>C.counts(9,invalid));
assert.equal(C.cards([{species:'a',fast:['F','G'],charged:['X','Y','Z']}],cat).items.length,6);
assert.equal(C.cards([{species:'missing',fast:['F'],charged:['X']}],cat).invalid,1);
const start=C.stateFor(card,null,cat.moves);let s=C.review(start,true,1000);
assert.equal(s.due,1000+C.DAY);assert.equal(s.reps,1);
const early=C.review(s,true,2000);assert.equal(early.due,s.due);assert.equal(early.reps,1);
s=C.review(s,true,s.due);assert.equal(s.interval,6);s=C.review(s,true,s.due);assert.equal(s.interval,15);
s=C.review(s,false,s.due);assert.equal(s.reps,0);assert.equal(s.lapses,1);assert.equal(s.due-s.last,600000);
assert.equal(C.stateFor(card,s,cat.moves).seen,s.seen);
assert.equal(C.stateFor(card,s,{...cat.moves,F:{gain:8}}).seen,0);
const updated=C.mergeDecks([{id:'meta:x',extra:[{species:'a',fast:['G'],charged:['Z']}],excluded:['a|F|X']}],[{id:'meta:x',rows:[{species:'a',fast:['F'],charged:['X','Y']}]}]);
assert.equal(C.deckCards(updated[0],cat).items.length,2);
assert.equal(C.mergeDecks([{id:'meta:legacy',revision:'private',rows:['saved']}],[{id:'meta:legacy',rows:['bundled']}])[0].revision,'private');
const many=Array.from({length:12000},(_,i)=>({...card,species:'a'+i}));
let records={};for(let i=0;i<60;i++)records[C.key(many[i])]={...start,id:C.key(many[i]),seen:1,due:1000,lapses:i===30?8:0};
for(const limit of [10,30])assert.equal(C.select(many,records,cat.moves,limit,2000).length,limit);
assert.equal(C.key(C.select(many,records,cat.moves,10,2000)[0]),C.key(many[30]));
const t=performance.now();for(let i=0;i<20;i++)C.select(many,records,cat.moves,30,2000);console.log('12,000 cards select30, avg ms:',((performance.now()-t)/20).toFixed(2));
assert.equal(C.dueInfo([{rows:[{species:'a',fast:['F'],charged:['X']}]}],cat,{[C.key(card)]:s},s.due).due,1);
console.log('Flashcards: counts/cap, invalid energy, multi-moves, SM-2/relearning/early practice, change invalidation, merge/history, due/hard priority and 12k-card limit: PASS');

assert.deepEqual(C.afterHeavy(9,40,55),{first:7,remaining:8,counts:[7,4,4,5]});
assert.deepEqual(C.alternatives({...card,heavy:['Y','Z']},cat.moves)[0].counts,[7,4,4,5]);
assert.deepEqual(C.alternatives({fast:'F',charged:'X',heavy:['Y']},{F:{gain:8},X:{cost:40},Y:{cost:55}}),[]);
assert.deepEqual(C.afterHeavy(7,35,100).counts,[15,5,5,5]);
for(let gain=1;gain<=20;gain++)for(const cost of [35,40,55,70])for(const heavy of [75,90,100]){
 let energy=0,n=0;while(energy<heavy){energy=Math.min(100,energy+gain);n++;}energy-=heavy;
 const expected=[n];for(let i=1;i<4;i++){let count=0;while(energy<cost){energy=Math.min(100,energy+gain);count++;}energy-=cost;expected.push(count);}
 assert.deepEqual(C.afterHeavy(gain,cost,heavy),{first:n,remaining:Math.min(100,n*gain)-heavy,counts:expected});
}
const shadowCat={...cat,species:{...cat.species,a_shadow:cat.species.a,a_galarian:cat.species.a}};
const duplicates={rows:[{species:'a_shadow',fast:['F','G'],charged:['X','Y']},{species:'a',fast:['F'],charged:['X']},{species:'a_galarian',fast:['F'],charged:['X']}]};
const unique=C.deckCards(duplicates,shadowCat).items;
assert.equal(unique.length,6);assert(unique.some(c=>c.species==='a'&&c.fast==='F'&&c.charged==='X'));assert(unique.some(c=>c.species==='a_shadow'&&c.fast==='G'));assert(unique.some(c=>c.species==='a_galarian'));
const shadowReview={...start,id:'a_shadow|F|X',seen:8,last:200,due:400};assert.equal(C.reviewState(card,{'a_shadow|F|X':shadowReview},cat.moves).seen,8);assert.equal(C.reviewState(card,{'a_shadow|F|X':shadowReview},cat.moves).id,'a|F|X');
const original=[card,{...card,charged:'Y'},{...card,charged:'Z'}];const mixed=C.shuffle(original,()=>.999);assert.notDeepEqual(mixed,original);assert.deepEqual(new Set(mixed.map(C.key)),new Set(original.map(C.key)));assert.equal(original[0],card);
console.log('4 counts, heavy-first residual/cap (240 scenarios), unchanged paths, shadow dedup/forms/history and replay shuffle: PASS');

// Compare the same charged-attack positions, not target-use indices after the opener.
const catalog=require('../data/flashcard_catalog.json');
const ape={species:'annihilape',fast:'COUNTER',charged:'ICE_PUNCH',heavy:['CLOSE_COMBAT','SHADOW_BALL']};
assert.deepEqual(C.counts(6,40),[7,7,6,7]);
assert.deepEqual(C.afterHeavy(6,40,45).counts,[8,7,6,7]);
assert.deepEqual(C.alternatives({...ape,heavy:['CLOSE_COMBAT']},catalog.moves),[]);
assert.deepEqual(C.alternatives(ape,catalog.moves).map(a=>({moves:a.moves,counts:a.counts})),
 [{moves:['SHADOW_BALL'],counts:[9,6,7,7]}]);
for(let gain=1;gain<=20;gain++)for(const cost of [35,40,55,70])for(const heavy of [75,90,100]){
 const moves={F:{gain},X:{cost},Y:{cost:heavy}},normal=C.counts(gain,cost);
 const mixed=C.afterHeavy(gain,cost,heavy).counts;
 const changed=mixed.slice(1).some((v,i)=>v!==normal[i+1]);
 assert.equal(C.alternatives({fast:'F',charged:'X',heavy:['Y']},moves).length,Number(changed));
}
console.log('Annihilape Counter/Ice Punch/Close Combat: omit unchanged attacks 2–4; Shadow Ball mixed sequence; 240 positional comparisons: PASS');

// An independent cumulative-energy oracle for arbitrary four-attack orders.
let scenarios=0;
for(let gain=1;gain<=20;gain++)for(const a of [35,50,100])for(const b of [40,45,100])for(const c of [35,60])for(const d of [45,100]){
 const costs=[a,b,c,d];let energy=0;const expected=[];
 for(const cost of costs){let used=0;while(energy<cost){energy=Math.min(100,energy+gain);used++;}energy-=cost;expected.push(used);}
 assert.deepEqual(C.sequenceCounts(gain,costs),expected);scenarios++;
}
for(const costs of [[],[40],[40,40,40,0],[40,40,40,101],null])assert.throws(()=>C.sequenceCounts(6,costs));
const forward={species:'a',fast:'F',charged:'X',sequence:['X','X','Y','Y']},reverse={...forward,charged:'Y',sequence:['Y','Y','X','X']};
assert.notEqual(C.key(forward),C.key(reverse));assert.notEqual(C.key(forward),C.key(card));
assert.equal(C.key({...card,sequence:['X','X','X','X']}),C.key(card));
assert.equal(C.signature({...card,sequence:['X','X','X','X']},cat.moves),C.signature(card,cat.moves));
assert.equal(C.reviewState(reverse,{[C.key(forward)]:{...start,signature:C.signature(forward,cat.moves),seen:9}},cat.moves).seen,0);
const learnedPath={...C.stateFor(forward,null,cat.moves),seen:5};
assert.equal(C.stateFor(forward,learnedPath,{...cat.moves,Y:{cost:60}}).seen,0);
const sequences={id:'meta:x',rows:[],extra:[{species:'a',fast:['F'],charged:['X','Y'],sequences:[forward.sequence,reverse.sequence]}],excluded:[]};
assert.equal(C.deckCards(sequences,cat).items.length,2);
assert.equal(C.deckCards({...sequences,excluded:[C.key(forward)]},cat).items.length,1);
assert.equal(C.deckCards(C.mergeDecks([sequences],[{id:'meta:x',rows:[]}])[0],cat).items.length,2);
assert.equal(C.cards([{species:'a',fast:['F'],charged:['X'],sequences:[['X','X','X','missing']]}],cat).invalid,1);
assert.deepEqual(C.relativeCounts([9,9,9,8],2),[4,5,4,4]);
assert.deepEqual(C.relativeCounts([9,9,9,8],3),[3,3,3,2]);
assert.deepEqual(C.relativeCounts([9,9,9,8],4),[2,2,2,2]);
assert.deepEqual(C.relativeCounts([9,9,9,8],5),[1,2,2,2]);
for(const turns of [2,3,4,5])assert.equal(C.relativeCounts([9,9,9,8],turns).reduce((a,b)=>a+b),Math.floor(35/turns));
const sandshrew={species:'sandshrew',fast:'SAND_ATTACK',charged:'ROCK_TOMB',sequence:['ROCK_TOMB','ROCK_TOMB','SAND_TOMB','SAND_TOMB']};
assert.deepEqual(C.answer(sandshrew,catalog.moves),[13,12,12,11]);
const apeQuestions=C.deckCards({rows:[{species:'annihilape',fast:['COUNTER'],charged:['ICE_PUNCH','CLOSE_COMBAT','SHADOW_BALL']}]},catalog).items;
assert(apeQuestions.some(c=>c.sequence?.join('>')==='SHADOW_BALL>ICE_PUNCH>ICE_PUNCH>ICE_PUNCH'));
assert(!apeQuestions.some(c=>c.sequence?.join('>')==='CLOSE_COMBAT>ICE_PUNCH>ICE_PUNCH>ICE_PUNCH'));
console.log('Explicit four-move orders, '+scenarios+' cap/residual cases, independent history, restore/sync/exclusion, turns with carried remainder: PASS');
// Session bookkeeping is immutable so the previous transaction can be undone.
{
 const assert=require('node:assert/strict'), C=require('../flashcards_core');
 const cards=[{species:'one'},{species:'two'},{species:'three'}];
 const initial={cards,index:0,grades:[]};
 const a=C.gradeSession(initial,true), b=C.gradeSession(a,false), c=C.gradeSession(b,true);
 assert.deepEqual(C.sessionResult(c),{correct:2,answered:3,missed:[cards[1]],percent:67});
 assert.deepEqual(initial.grades,[]);
 assert.deepEqual(b.grades,[true,false]);
 const retry={cards:C.sessionResult(c).missed,index:0,grades:[]};
 assert.deepEqual(C.sessionResult(C.gradeSession(retry,false)).missed,retry.cards);
 assert.deepEqual(C.sessionResult(C.gradeSession(retry,true)),{correct:1,answered:1,missed:[],percent:100});
 const legacy={cards,index:2};
 assert.equal(C.sessionResult(legacy).percent,null);
 assert.deepEqual(C.sessionResult(C.gradeSession(legacy,false)),{correct:0,answered:1,missed:[cards[2]],percent:0});
}

{
 const due={...card,species:'a'}, hard={...card,species:'z'}, regular={...card,species:'b'};
 const state={...start,seen:1,due:1000};
 const order=(rows,saved,options)=>C.select(rows,saved,cat.moves,10,2000,options).map(c=>c.species);
 assert.deepEqual(order([regular,hard,due],{[C.key(due)]:state},{weakSpecies:['z']}),['a','z','b']);
 assert.deepEqual(order([regular,hard,due],{[C.key(due)]:state,[C.key(hard)]:state},{weakSpecies:['z']}),['z','a','b']);
 assert.deepEqual(order([regular,hard,due],{[C.key(due)]:state},{weakSpecies:['z'],weakOnly:true}),['z']);
 assert.deepEqual(order([regular,hard],{},{weakSpecies:['missing'],weakOnly:true}),[]);
 assert.deepEqual(C.normalizeWeakSpecies(['a_shadow','a_shadow','a',{},'bad id','<img>']),['a_shadow','a']);
 assert.equal(C.normalizeWeakSpecies(Array.from({length:300},(_,i)=>'a'+i)).length,C.MAX_WEAK_SPECIES);
}

{
 const now=Date.UTC(2026,11,18,6), items=Array.from({length:30},(_,i)=>({...card,species:'deck'+i}));
 const stored=Object.create(null), fresh=c=>C.stateFor(c,null,cat.moves);
 const grades=items.map((_,i)=>i>=6);
 const deck={deck:'test',cards:items,index:30,grades};
 for(const [i,c] of items.entries())stored[C.key(c)]=C.review(fresh(c),grades[i],now);
 const pick=(limit,clock=now,options={})=>C.select(items,stored,cat.moves,limit,clock,options);
 const retry=(session=deck,scope=items,clock=now)=>C.retryMissed(session,scope,stored,cat.moves,clock);
 assert.equal(C.sessionResult(deck).percent,80);
 assert.deepEqual(retry().cards,items.slice(0,6));
 assert.deepEqual(pick(10),items.slice(0,6));
 assert.deepEqual(pick(30),items.slice(0,6));
 for(const c of items.slice(6,8))stored[C.key(c)].due=now;
 for(const cap of [10,30])assert.deepEqual(pick(cap),items.slice(0,8));
 assert.equal(C.planStudy(items,stored,cat.moves,now).counts.learning,2);
 assert.equal(pick(10,now-1).length,6);
 assert.equal(pick(10,now+1).length,8);
 assert.deepEqual(pick(10,now,{weakSpecies:['deck1'],weakOnly:true}),[items[1]]);
 assert.equal(C.planStudy([items[0],items[0]],stored,cat.moves,now).cards.length,1);
 assert.deepEqual(C.select([{...card,species:'elsewhere'}],stored,cat.moves,10,now),[{...card,species:'elsewhere'}]);
 assert.deepEqual(retry(deck,[items[3],{...card,species:'elsewhere'}]).cards,[items[3]]);
 assert.equal(C.sessionResult({...deck,grades:grades.map(()=>true)}).missed.length,0);
 assert.deepEqual(C.select(items.slice(8),stored,cat.moves,10,now),[]);
 const shuffled=C.shuffle(pick(30),()=>0);
 assert.deepEqual(shuffled.map(C.key).sort(),pick(30).map(C.key).sort());
 assert.notDeepEqual(shuffled,pick(30));
 const repeat={...deck,cards:retry().cards,index:6};
 for(const c of items.slice(0,4)){
   const id=C.key(c),previous=stored[id];
   stored[id]=C.review(previous,true,now+1);
   assert.equal(stored[id].due,now+1+C.DAY);
   assert.equal(stored[id].reps,1);
   assert.equal(stored[id].lastCorrect,true);
 }
 assert.deepEqual(retry(repeat,items,now+1).cards,items.slice(4,6));
 const [one,two]=items.slice(4,6);
 assert.deepEqual(retry({...repeat,cards:[two,one],index:2}).cards,[two,one]);
 const single={...repeat,cards:[one],index:1};
 assert.deepEqual(retry(single,items,now+599999),{cards:[],waitUntil:now+600000});
 assert.deepEqual(retry(single,items,now+600000),{cards:[one],waitUntil:null});
 const before=stored[C.key(one)];
 stored[C.key(one)]=C.review(before,true,now+100);
 assert.deepEqual(retry(single).cards,[]);
 stored[C.key(one)]=before; // Restored review record on undo.
 assert.deepEqual(retry(single),{cards:[],waitUntil:now+600000});
 const legacy={...before};delete legacy.lastCorrect;
 assert.deepEqual(C.select([one],{[C.key(one)]:legacy},cat.moves,10,now),[one]);
 const legacyCorrect={...single,grades:[true]}, legacyStored={[C.key(one)]:legacy};
 assert.deepEqual(C.select([one],legacyStored,cat.moves,10,now,{previousSession:legacyCorrect}),[]);
 assert.deepEqual(C.retryMissed(legacyCorrect,[one],legacyStored,cat.moves,now),{cards:[],waitUntil:null});
 assert.equal(legacyStored[C.key(one)].lastCorrect,undefined); // Read-only compatibility.
 assert.equal(C.select([one],stored,cat.moves,10,now,{previousSession:legacyCorrect}).length,1); // New explicit latest record wins.
 assert.deepEqual(C.review(legacy,true,now+10).due,now+10+C.DAY);
 assert.deepEqual(C.select([one],JSON.parse(JSON.stringify(stored)),cat.moves,10,now),[one]);
 assert.throws(()=>pick(50),/10・30/);
 const allWrong=Object.fromEntries(items.map(c=>[C.key(c),C.review(fresh(c),false,now)]));
 assert.equal(C.select(items,allWrong,cat.moves,10,now).length,10);
 assert(C.select(items,allWrong,cat.moves,10,now).every(c=>!allWrong[C.key(c)].lastCorrect));
 const mature=items[8], unseen={...card,species:'never-seen'};
 stored[C.key(mature)]={...stored[C.key(mature)],reps:2,due:now};
 const p=C.planStudy([unseen,mature,items[6],one],stored,cat.moves,now);
 assert.deepEqual(p.cards,[one,items[6],mature,unseen]);
 assert.deepEqual(p.counts,{missed:1,learning:1,due:1,new:1});
 assert.deepEqual(p.cards.map(c=>p.reasons[C.key(c)]),['missed','learning','due','new']);
 const shadow={...one,species:one.species+'_shadow'};
 const transformed={...single,cards:[shadow]};
 const oldShadow={[C.key(shadow)]:legacy};
 assert.deepEqual(C.retryMissed(transformed,[one],oldShadow,cat.moves,now),{cards:[],waitUntil:before.due});
 assert.deepEqual(C.retryMissed(transformed,[one],oldShadow,cat.moves,before.due).cards,[one]);
 assert.deepEqual(C.planStudy([one],oldShadow,cat.moves,now,{previousSession:{...transformed,grades:[true]}}).cards,[]);
 assert.equal(C.planStudy([items[9],items[6]],stored,cat.moves,now).nextDue,now+C.DAY);
 assert.equal(C.planStudy([items[6]],stored,cat.moves,now).nextDue,null);
 assert.deepEqual(C.planStudy([shadow,one],oldShadow,cat.moves,now).cards,[one]);
}
console.log('Flashcards: scoped missed/retry, 10/30 cap, zero/one, exact clock boundary, no padding and legacy/undo compatibility: PASS');

{
 const show=(state,token,now,visible=true)=>C.recallClock(state,{type:'show',token,now,visible});
 const reveal=(state,token,now,visible=true)=>C.recallClock(state,{type:'reveal',token,now,visible});
 const discard=(state,token)=>C.recallClock(state,{type:'discard',token});
 let c=show(null,'a-1',1000);
 assert.strictEqual(show(c,'a-1',1800),c);
 c=reveal(c,'a-1',3225);
 assert.equal(C.recallSample(c,'a-1',true),2200);
 assert.strictEqual(reveal(c,'a-1',4700),c); // The first reveal wins; double taps cannot restart it.
 for(const [token,correct] of [['a-1',false],['wrong-token',true]])assert.equal(C.recallSample(c,token,correct),null);
 assert.equal(C.recallSample(discard(c,'a-1'),'a-1',true),null); // Navigating away before grading discards.
 c=discard(show(c,'a-2',4000),'a-2'); // Page hidden, even if it later becomes visible.
 c=show(c,'a-2',5000);
 assert.equal(C.recallSample(reveal(c,'a-2',6000),'a-2',true),null);
 const attempt=show(c,'a-3',8500);
 assert.equal(C.recallSample(reveal(attempt,'a-3',8499),'a-3',true),null);
 assert.equal(C.recallSample(reveal(attempt,'a-3',8501),'a-3',true),null);
 assert.equal(C.recallSample(reveal(attempt,'a-3',8700,false),'a-3',true),null);
 assert.equal(C.recallSample(reveal(attempt,'a-3',128501),'a-3',true),null);
 assert.equal(C.recallSample(reveal(show(null,'restored',2,false),'restored',2000),'restored',true),null);
 assert.equal(C.recallSample(reveal(null,'a-3',9500),'a-3',true),null); // Reload has no active clock.
 assert.deepEqual(C.summarizeRecall([600,5000,700]),{samples:3,medianMs:null});
 assert.deepEqual(C.summarizeRecall([120000,700,600,900,800]),{samples:5,medianMs:800});
 assert.deepEqual(C.summarizeRecall([600,700,800,900,1000,1100]),{samples:6,medianMs:850});
 let history=[];
 for(let i=1;i<=20;i++)history=C.appendRecallSample(history,(i+1)*100);
 assert.equal(history.length,9);
 assert.equal(history[0],1300);
 assert.deepEqual(C.summarizeRecall(JSON.parse(JSON.stringify(history))),{samples:9,medianMs:1700});
 assert.deepEqual(C.appendRecallSample([null,'1000',999,200,120000,NaN],Infinity),[200,120000]);
}
console.log('Flashcards: opt-in foreground reveal clock and bounded robust recall summary: PASS');
