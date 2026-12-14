"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const src=fs.readFileSync(path.join(__dirname,"..","pvpoke_team_battle_ui.py"),"utf8");
const block=(a,b)=>{const start=src.indexOf(a),end=src.indexOf(b,start+1);assert(start>=0&&end>start);return src.slice(start,end);};
assert.match(src,/data-show="lastmove"[^>]*checked/);
const mock=`
const nodes={}; const $=id=>nodes[id]??={textContent:"",dataset:{}};
const t=x=>x, move=x=>"name:"+x; let now=1000;
const performance={now:()=>now}, document={hidden:false};
const current={battle_id:"a",revision:0,status:"battle"};
let pausedAt=null,stale=false, queue=[],fastCountExercise=null; const clearTimeout=()=>{};
const setTimeout=fn=>{queue.push(fn);};
const fighterIdentity=()=>{}, showFighterEffect=()=>{};
const impacts=[];
const drawAttackImpact=(e,r)=>impacts.push([e.kind,e.actor,e.move_id,r]);
const soundEnabled=()=>true;
const tones=[];
const battleAudio={destination:{},state:"running",currentTime:0,
createOscillator(){return {frequency:{setValueAtTime:f=>tones.push(f),exponentialRampToValueAtTime(){}},
connect(){},start(){},stop(){}};},createGain(){return {gain:{setValueAtTime(){},linearRampToValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){}};}};
const moves={};
`;
const exercise=`
const active={species:"own",hp:100};
const event=(seq,kind,actor,move_id,turn)=>({seq,kind,actor,move_id,turn});
function send(rev,turn,events,{latency=0,hidden=false,timing=[]}={}){
 current.revision=rev;document.hidden=hidden;
 const v={turn,phase:"turn",opponent:{active_species:"opp"},recent_events:events,fast_timing:timing};
 current.observation=v;
 feedbackDelivery=captureFeedback("a",rev-1,now-latency,feedbackEpoch,now);
 updateFighters(v,active,{});renderLatestAttacks(v);drawFastWindup(v);
 return v;
}
send(0,0,[]);
const attacks=[event(1,"fast","self","WATER_GUN",0),event(2,"fast","opponent","PECK",0)];
send(1,1,attacks);
assert.deepEqual(impacts,[["fast","self","WATER_GUN",1],["fast","opponent","PECK",1]]);
assert.match($("last-own-move").textContent,/WATER_GUN/);
assert.match($("last-move").textContent,/PECK/);
send(2,2,[...attacks,event(3,"charge_announced","opponent","SURF",2)]);
assert.equal(impacts.length,2);
const observed=[...attacks,{...event(3,"charged","opponent","SURF",2),shielded:true}];
send(3,3,observed);
send(3,3,observed);
assert.deepEqual(impacts.at(-1),["charged","opponent","SURF",3]);
assert.equal(impacts.length,3);
const late=[...observed,event(4,"fast","self","WATER_GUN",4)];
send(4,4,late,{latency:900});
const hidden=[...late,event(5,"fast","opponent","PECK",5)];
send(5,5,hidden,{hidden:true});
send(5,5,hidden);
send(6,7,[...hidden,event(6,"fast","self","WATER_GUN",4)]);
assert.equal(impacts.length,3);
const profileKeys=new Set();
for(const [i,id] of ["WATER_GUN","PECK","BUBBLE","VOLT_SWITCH","INCINERATE"].entries()){
 const received=send(7+i,8+i,[...hidden,event(6,"fast","self","WATER_GUN",4)],{timing:[{actor:"self",started_turn:8+i,turns:i+1,left:1}]});
 assert.equal($("fighter-own").dataset.fastWindup,"true");
 assert.equal($("fighter-enemy").dataset.fastWindup,"false");
 now+=501;queue.at(-1)();drawFastWindup(received);
 assert.equal($("fighter-own").dataset.fastWindup,"false");
 const fx=fastFx(id);profileKeys.add(JSON.stringify([fx.symbol,fx.style]));
 playAttack(i%2?"opponent":"self",i+1,false,id,false);
}
assert.equal(profileKeys.size,5);assert.equal(new Set(tones).size,5);
document.hidden=true;playAttack("self",1,false,"WATER_GUN",false);assert.equal(tones.length,5);
document.hidden=false;
lastVisual=null;cueUnreliable=false;fastCountExercise={battleId:"a",collector:{acceptsCue:()=>true}};
const sequence5=[event(5,"fast","self","WATER_GUN",1)];
send(0,2,sequence5);send(1,3,[]);send(2,4,sequence5);
assert.equal(impacts.length,3,"an empty receipt cannot lower the watermark");
assert.equal(fastCountExercise.feedbackUnreliable,true);
assert.equal($("cue-possible-gap").hidden,false);
lastVisual=null;cueUnreliable=false;fastCountExercise={battleId:"a",collector:{acceptsCue:()=>true}};
const first=[event(1,"fast","self","WATER_GUN",0)];
send(0,1,first);
send(1,2,[...first,event(2,"fast","self","WATER_GUN",1),event(3,"fast","self","WATER_GUN",2),
 event(4,"fast","opponent","PECK",2)]);
assert.equal(impacts.length,4,"two events for one actor cannot turn into a plausible single hit");
assert.deepEqual(impacts.at(-1),["fast","opponent","PECK",1]);
assert.equal(fastCountExercise.feedbackUnreliable,true);
fastCountExercise={battleId:"a",collector:{acceptsCue:()=>false}};
markCueUnreliable();
assert.equal(fastCountExercise.feedbackUnreliable,undefined,"after the question seals, unrelated cue loss cannot invalidate it");
console.log("receiver and cues: two actors, five durations, frame delay, suspension, duplicate and shield PASS");
`;
vm.runInNewContext(mock+
 block("let lastVisual=null","const fighterEffects=")+
 block("function playAttack(","function clearImpact(")+
 block("// Original visual motifs","function drawAttackImpact(")+
 block("const fastWindupSides","function drawTempo(")+
 block("const isResolvedAttack=","function localPrompt(")+exercise,{assert,console});
