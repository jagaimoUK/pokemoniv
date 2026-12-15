"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const source=fs.readFileSync(path.join(__dirname,"..","pvpoke_team_battle_ui.py"),"utf8");
const section=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
const profile=fs.readFileSync(path.join(__dirname,"..","practice","fast-count","fast-hit-visual.mjs"),"utf8")
  .replace("export function selectFastHitVisual(","function selectFastHitVisual(");
const impl=profile+"\n"+section("function clearImpact(id)","function drawCenter()")+"\n"+section("function packetFastImpacts(","function localPrompt(");
const fixture=`
const timed=new Map(),fx=[],sounds=[],activity=[],nodes={}, impacts=new Map();
let nextTimer=0,reduced=false;
function setTimeout(fn){timed.set(++nextTimer,fn);return nextTimer;}
function clearTimeout(id){timed.delete(id);}
function make(id,spinoff=false){
  return {id,style:{},dataset:{},spinoff,
    cloneNode(){return make(id,true);},removeAttribute(){},after(){},
    remove(){this.removed=true;},
    animate(){fx.push(this);return {cancel(){}};}
  };
}
const $=id=>nodes[id]??=make(id);
const matchMedia=()=>({matches:reduced});
const moves={A:{cooldown:500},B:{cooldown:1000}};
const playAttack=(...args)=>sounds.push(args),pendingSounds=new Map(),openingAudioCycle=4;
let current={battle_id:'b',revision:0},lastVisual=null,fastSyncBoundary=null,pausedAt=null;
let document={hidden:false};
const fighterIdentity=()=>{},showFighterEffect=(...args)=>activity.push(args);
const showCenterMoves=()=>{},playBattleCue=()=>{};
const e=(seq,turn,actor='self',kind='fast',move_id='A')=>({seq,turn,actor,kind,move_id,species:actor});
function v(revision,turn,events,{own='own',foe='foe',hp=100}={}){
   current.revision=revision;
   return updateFighters({turn,recent_events:events,opponent:{active_species:foe}},{species:own,hp},{hp_bucket_5pct:100});
}
v(0,0,[]);
const three=[e(3,3),e(1,1),e(2,2),e(2,2)];
assert.deepEqual([...v(1,3,three)], [3,2,1]);
assert.equal(fx.length,3); // three separate nodes/current confirmed hits
assert.equal(new Set(fx).size,3);
assert.equal(fx[0],$('hit-spark')); // latest delivered instantly, not behind old hits
assert.equal(fx.filter(x=>x.spinoff).length,2);
assert.equal(sounds.length,1); assert.match(sounds[0][3],/:3$/); // do not replay audio
const prior=fx.slice(1);
v(1,3,three);v(0,2,[e(1,1),e(2,2)]);v(40,2,[e(1,1),e(2,2)]); // repeated or reordered revision
v(2,4,[...three,e(4,4,'opponent'),e(5,4,'self')]); // overlapping rolling history, both fresh actors
assert.equal(fx.length,5);assert.equal(sounds.length,3);
v(3,9,[...three,e(6,5),e(7,9,'observer'),e(8,9,'self','passive'),
   e(9,9,'self','fast',''),e(10,9,'self','fast','A'),e(10,9,'opponent','fast','B'),e(11,10)]);
assert.equal(fx.length,5); // stale, future, malformed, passive, and conflicted seq
v(4,10,[e(12,10),e(13,10,'opponent','switch'),e(14,10,'opponent')],{foe:'switched'});
assert.equal(fx.length,6);assert.equal(fx.at(-1),$('hit-own')); // do not render old target
assert(prior.every(x=>x.removed));
fastSyncBoundary={battle:'b',revision:5};
assert.deepEqual([...v(5,11,[e(15,11)],{foe:'switched'})], []);assert.equal(fx.length,6); // state-sync backlog
v(6,12,[e(15,11),e(16,12)],{foe:'switched'});assert.equal(fx.length,7);
v(7,13,[e(17,13,'self','charge_announced'),e(18,13,'opponent','passive')],{foe:'switched',hp:55});
assert(!activity.some(([side,kind,rev])=>kind==='hit'&&rev===7));
document.hidden=true;assert.equal(v(8,14,[e(19,14)],{foe:'switched'}),undefined);document.hidden=false;
v(9,15,[e(19,14),e(20,15)],{foe:'switched'});assert.equal(fx.length,8);
pausedAt=1;assert.equal(v(10,16,[e(21,16)],{foe:'switched'}),undefined);pausedAt=null;
v(11,17,[e(21,16),e(22,17)],{foe:'switched'});assert.equal(fx.length,9);
reduced=true;v(12,18,[e(23,17),e(24,18)],{foe:'switched'});assert.equal(fx.length,9);
assert.equal(bundledImpacts.size,1); // reduced-motion still shows both static marks
clearFastImpact();assert.equal(bundledImpacts.size,0);assert.equal(timed.size,0);
reduced=false;
const beforeKo=fx.length,audioBeforeKo=sounds.length;
v(13,19,[e(25,18),e(26,19,'opponent','faint')],{foe:'switched'});
assert.equal(fx.length,beforeKo+1);assert.equal(fx.at(-1),$('hit-spark'));
assert.equal(sounds.length,audioBeforeKo+1);assert.match(sounds.at(-1)[3],/:25$/);
v(14,20,[e(27,20),e(28,20,'opponent','faint'),e(29,20,'opponent','switch')],{foe:'replacement'});
assert.equal(fx.length,beforeKo+1);assert.equal(sounds.length,audioBeforeKo+1);
v(15,21,[e(30,21),e(31,21,'opponent','faint')],{foe:'unknown replacement'});
assert.equal(fx.length,beforeKo+1); // never attach a KO to an unidentified target

console.log("bundled hit sprites, overlap/reorder, boundaries, reconnect, pause and reduced motion: PASS");
`;
vm.runInNewContext(impl+fixture,{assert,console});
