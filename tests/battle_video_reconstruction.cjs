"use strict";
const assert = require("node:assert/strict");
const {reconstruct,hpRatio} = require("../pvpoke_battle_video_reconstruction.js");
const mud = {id:"MUD_SHOT",turns:2,gain:9};
const water = {id:"WATER_GUN",turns:1,gain:3};
const mon = (fast=mud,extra={}) => ({fast,phase:"ready",energy:0,
  charged:{AQUA_TAIL:{cost:35,damage:12}},...extra});
const wait = (side,turn) => ({side,turn,type:"wait"});
const fast = (side,turn) => ({side,turn,type:"fast"});
const charge = (turn,side="self",shielded=true) => ({side,turn,type:"charge",move:"AQUA_TAIL",shielded});
const spec = (turns, opts={}) => ({turns,gmVersion:"synthetic",rules:"current",
  sides:{self:mon(),opponent:mon()},...opts});
const evidence = (turn,energy) => ({turn,self:{energy}});
const run = (input,adapter) => {
  const baseline = JSON.stringify(input);
  const r = reconstruct(input,adapter);
  assert.equal(JSON.stringify(input),baseline);
  return r;
};
const current = spec(10,{actions:[charge(9),fast("opponent",9)],
  observations:[evidence(6,27),evidence(10,1)]});
const r = run(current);
assert.equal(r.status,"ok");
assert.deepEqual(r.self.hitTurns,[2,4,6,8]);
assert.deepEqual(r.self.startTurns,[1,3,5,7]);
assert.deepEqual(r.self.energy,[1,1]);
assert.ok(r.opponent.hitTurns.includes(10));
assert.ok(!r.opponent.startTurns.includes(10));
assert.equal(run({...current,actions:[charge(8)]}).status,"conflict");
assert.equal(run({...current,actions:[charge(9),fast("opponent",10)]}).status,"conflict");
for (const [change,status] of [[{rules:"legacy"},"unsupported"],[{rules:"unknown"},"unknown_rules"],
  [{gmVersion:null},"unverified"],[{limit:2},"truncated"]]) {
  const x = run({...current,...change});
  assert.equal(x.status,status);
  assert.equal(x.self,undefined);
}
// A unique count need not imply a unique hit or start time.
const gap = run(spec(3,{observations:[evidence(3,9)]}));
assert.deepEqual(gap.self.count,[1,1]);
assert.deepEqual(gap.self.hitTurns,[]);
assert.deepEqual(gap.self.startTurns,[]);
const saturation = run(spec(2,{sides:{self:mon(mud,{energy:100}),opponent:mon()}}));
assert.deepEqual(saturation.self.count,[0,1]);
const partial = run(spec(1,{sides:{self:mon(mud,{phase:"unknown"}),opponent:mon()},
  observations:[evidence(1,9)]}));
assert.deepEqual(partial.self.hitTurns,[1]);
assert.deepEqual(partial.self.startTurns,[]);
for (let t=1;t<=5;t++) {
  const result = run(spec(t,{sides:{self:mon({...mud,turns:t}),opponent:mon()},
    observations:[evidence(t,9)]}));
  assert.deepEqual(result.self.hitTurns,[t]);
}
assert.deepEqual(hpRatio(50,100,1,2),[49/102,51/98]);
function hpExample(secondDamage,ratio) {
  const privateHp = {};
  const variants = [[120,7],[124,secondDamage]].map(([maxHp,fastDamage]) => ({
    self:mon(water,{maxHp}),opponent:mon(water,{fastDamage})}));
  const result = run(spec(1,{observations:[{turn:0,self:{hpRatio:[.5,.5]}},
    {turn:1,self:{hpRatio:ratio}}],actions:[fast("opponent",1)]}),{variants,privateHp});
  assert.equal(result.status,"ok");
  return privateHp;
}
assert.deepEqual(hpExample(10,[.41,.45])[1].self,[52,53]);
const narrowed = hpExample(10,[.43,.45]);
assert.deepEqual(narrowed[0].self,[60]);
assert.deepEqual(narrowed[1].self,[53]);
assert.deepEqual(hpExample(9,[.41,.45])[1].self,[53]);
const unit = (opt={}) => mon(water,{maxHp:10,hp:10,fastDamage:5,...opt});
const both = {self:unit({hp:[1,10]}),opponent:unit({hp:2})};
const hp = {};
const tie = run(spec(1,{sides:both,observations:[{turn:1,self:{alive:false},opponent:{alive:false}}]}),
  {privateHp:hp});
assert.deepEqual(tie.opponent.hitTurns,[1]);
assert.deepEqual(tie.self.hitTurns,[1]);
assert.deepEqual(hp[0].self,[1,2,3,4,5]); // overkill is not an equality
const ko = run(spec(2,{sides:{self:unit({hp:2,energy:35}),opponent:unit()},
  actions:[charge(1),fast("opponent",1)]}));
assert.deepEqual(ko.self.energy,[0,0]); // queued charge succeeds despite fast KO
const cancelled = run(spec(2,{sides:{self:unit({energy:35}),opponent:unit({fast:mud})},
  actions:[charge(1,"self",false),fast("opponent",1)]}));
assert.deepEqual(cancelled.opponent.cancelTurns,[2]);
assert.deepEqual(cancelled.opponent.hitTurns,[]);
const swapHp = {};
const switched = run(spec(1,{sides:{self:unit({bench:[unit({hp:8,energy:30})]}),opponent:unit()},
  actions:[{turn:1,side:"self",type:"switch",slot:1,cooldown:90},fast("opponent",1)]}),{privateHp:swapHp});
assert.deepEqual(switched.self.energy,[30,30]);
assert.deepEqual(swapHp[1].self,[3]);
const force = run(spec(1,{sides:{self:unit({hp:2,bench:[unit({energy:26})]}),opponent:unit()},
  actions:[{turn:1,side:"self",type:"replace",slot:1},fast("opponent",1)]}));
assert.deepEqual(force.self.energy,[26,26]);
const buffHP = {};
const buffed = run(spec(2,{sides:{self:unit({energy:35,
  charged:{AQUA_TAIL:{cost:35,effect:{self:[0,1]},chance:1}}}),opponent:unit({fast:mud})},
  actions:[charge(1),fast("opponent",1)]}),{privateHp:buffHP,
  damage:(from,to,m,a,b) => b[1] === 1 ? 2 : 4});
assert.equal(buffed.status,"ok");
assert.deepEqual(buffHP[2].self,[8]);
const noShield = run(spec(2,{sides:{self:unit({energy:35}),opponent:unit({shields:0})},
  actions:[charge(1)]}));
assert.equal(noShield.status,"conflict");
const cmp = spec(2,{sides:{self:unit({energy:35,attack:120}),opponent:unit({energy:35,attack:120})},
  actions:[charge(1,"self",false),charge(1,"opponent",false)]});
const tieOrder = run(cmp);
assert.deepEqual(tieOrder.self.energy,[0,35]);
assert.deepEqual(tieOrder.opponent.energy,[0,35]);
const priority = run({...cmp,sides:{...cmp.sides,self:unit({energy:35,attack:121})}});
assert.deepEqual(priority.self.energy,[0,0]);
assert.deepEqual(priority.opponent.energy,[35,35]);
const shieldProof = run({...cmp,actions:[charge(1,"self",false),charge(1,"opponent",true)]});
assert.deepEqual(shieldProof.self.energy,[0,0]);
assert.deepEqual(shieldProof.opponent.energy,[0,0]);
const post = run(spec(2,{sides:{self:unit({energy:35,bench:[unit({energy:41})]}),opponent:unit()},
  actions:[charge(1),wait("opponent",1),{turn:2,type:"post_switch",slot:1,cooldown:90,side:"self"}]}));
assert.deepEqual(post.self.energy,[41,41]);
const postSwap = (side,slot=1) => ({turn:2,type:"post_switch",slot,cooldown:1,side});
function pendingAfterCharge({hp=10,reserve=8,observed=true,hit=false,swapAttacker=false}={}) {
  const privateHp = {};
  const result = run(spec(2,{
    sides:{self:unit({hp,energy:35,bench:[unit({hp:reserve})]}),
      opponent:unit({fast:mud,bench:[unit({fastDamage:1,energy:44})]})},
    actions:[charge(1),...(hit?[fast("opponent",1)]:[]),postSwap("self"),
      ...(swapAttacker?[postSwap("opponent")]:[])],
    observations:observed?[{turn:2,self:{hp:3}}]:[]
  }),{privateHp});
  return {result,privateHp};
}
for (const swapAttacker of [false,true]) {
  const {result,privateHp} = pendingAfterCharge({hit:true,observed:false,swapAttacker});
  assert.equal(result.status,"ok");
  assert.deepEqual(privateHp[2].self,[3]);
  assert.deepEqual(result.opponent.hitTurns,[2]);
  assert.deepEqual(result.opponent.energy,swapAttacker?[44,44]:[9,9]);
}
const inferred = pendingAfterCharge().result;
assert.equal(inferred.status,"ok");
assert.deepEqual(inferred.opponent.count,[1,1]);
assert.deepEqual(inferred.opponent.hitTurns,[2]);
const uncertain = pendingAfterCharge({hp:3,reserve:[3,8]}).result;
assert.equal(uncertain.status,"ok");
assert.deepEqual(uncertain.opponent.count,[0,1]);
assert.deepEqual(uncertain.opponent.hitTurns,[]);
// Both sides switch. Attack stages apply to the pending hit, then reset on
// the bench. Switching the original attacker back reveals its banked energy.
const returnedHp = {};
const returned = run(spec(4,{
  sides:{self:unit({energy:35,bench:[unit({hp:8})],
    charged:{AQUA_TAIL:{cost:35,effect:{opponent:[-1,0]},chance:1}}}),
    opponent:unit({fast:mud,bench:[unit({energy:44})]})},
  actions:[charge(1),fast("opponent",1),postSwap("self"),postSwap("opponent"),
    wait("self",3),wait("opponent",3),wait("self",4),
    {turn:4,type:"switch",slot:0,cooldown:90,side:"opponent"}],
  observations:[{turn:2,opponent:{energy:44}},{turn:4,opponent:{stages:[0,0]}}]
}),{privateHp:returnedHp,damage:(from,to,move,attack)=>{
  assert.equal(move.id,"MUD_SHOT");
  assert.equal(attack[0],-1);
  assert.equal(to.hp,8);
  return 5;
}});
assert.equal(returned.status,"ok");
assert.deepEqual(returned.opponent.energy,[9,9]);
assert.deepEqual(returned.opponent.hitTurns,[2]);
assert.deepEqual(returnedHp[2].self,[3]);
const caught = {};
const caughtCharge = run(spec(2,{sides:{self:unit({energy:35}),opponent:unit({bench:[unit({hp:8})]})},
  actions:[charge(1),wait("opponent",1),{turn:2,type:"switch",slot:1,cooldown:90,side:"opponent"}]}),
  {privateHp:caught});
assert.equal(caughtCharge.status,"ok");
assert.deepEqual(caught[2].opponent,[7]);
console.log("Battle video connected reconstruction OK");

// Browser projection runs against the same positive schema as server intake.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ui = vm.createContext({});
for (const suffix of ["stream","projection","review_ui"]) {
  vm.runInContext(fs.readFileSync(path.join(__dirname,"../pvpoke_battle_video_"+suffix+".js"),"utf8"),ui);
}
const view = {marks:[],edits:[]};
const doc = {schema:"battle_video_review_v2",engine:["b".repeat(64),"c".repeat(64),true],
  asset:"a".repeat(64),method:"profile",sampled:false,clock:[1,1000,0,0],events:[],
  points:[0,3,153,156].map((t,i)=>[i,t*500,t*500000,500,500,null,null,"partial"]),
  windows:[[0,1],[2,3]].map(([a,b])=>[a,b,[3,3],...[0,1].map(()=>["unresolved",[0,1],[0,100],
    [["MUD_SHOT",2,9,[3,4]]]])]),
  reconstruction:{anchors:[[0,0],[1,3],[2,153],[3,156]],
    spans:[{a:0,b:1,result:gap,actions:[]},{a:2,b:3,result:gap,actions:[]}]}};
ui.validateLocalBattleReview(doc);
const captionRow=[0, "charged_caption_candidate", "dewgong", "DRILL_RUN"];
ui.validateLocalBattleReview({...doc,caption_candidates:[captionRow]});
assert.throws(()=>ui.validateLocalBattleReview({...doc,caption_candidates:[[-1,...captionRow.slice(1)]]}));
const rows = ui.battleReviewRows(doc,[],view);
assert.deepEqual(Array.from(rows.turns,x=>x.turn),[0,1,2,3,153,154,155,156]);
assert.equal(rows.matchups.length,2);
assert.equal(rows.turns[0].sourceUs,0);
assert.match(rows.matchups[0].startText,/自分 HP 50%.*相手 HP 50%/);
assert.equal(rows.turns[1].sourceUs,null);
assert.ok(rows.moments.some(x=>x.title.includes("1回")));
const dirty = ui.battleReviewRows(doc,[],{marks:[],edits:[[1500000,"self",0]]});
assert.ok(dirty.checks.some(c=>c.energyStatus==="corrected"&&c.energy===0&&c.detail.includes("保留")));
assert.ok(!dirty.actions.some(x=>x.startTurn<=3&&x.points.some(p=>p.energyStatus==="estimated"&&p.energy!=null)));
assert.ok(dirty.moments.some(x=>x.sourceUs===78000000&&x.title.includes("1回")));
const raw = {...doc};
delete raw.reconstruction;
const noted=ui.battleReviewRows(raw,[],{marks:[],edits:[[1500000,"opponent",50],[1500000,"opponent",null]]});
assert.ok(noted.checks.some(c=>c.side==="opponent"&&c.energyStatus==="corrected"&&c.energy===null));
for (const change of [d=>d.engine[2]=false,d=>d.points[2][1]=2000,
  d=>d.reconstruction.spans[0].result.self.privateHp=[25],
  d=>d.reconstruction.spans[0].actions=[charge(1),fast("self",1)]]) {
  const bad=structuredClone(doc);
  change(bad);
  assert.throws(()=>ui.validateLocalBattleReview(bad));
}
const incomingDoc = {...doc,points:[[0,0,0,1000,1000,null,null,"partial"],[2,1000,1000000,375,900,null,null,"partial"]],
  windows:[[0,1,[2,2],...doc.windows[0].slice(3)]],
  reconstruction:{anchors:[[0,0],[1,2]],spans:[{a:0,b:1,result:inferred,actions:[
   {turn:1,side:"self",type:"charge",shielded:true},{turn:2,side:"self",type:"post_switch"}]}]}};
ui.validateLocalBattleReview(incomingDoc);
const afterSwitch=ui.battleReviewRows(incomingDoc,[],view);
const owner=afterSwitch.actions.find(x=>x.kind==="switch"&&x.side==="self");
assert.equal(owner.points[0].hpPercent,37.5);
assert.deepEqual(Array.from(owner.points[0].energy),inferred.self.energy);
assert.ok(afterSwitch.actions.filter(x=>x.kind==="charge").every(x=>!x.points.length));
const cmpDoc = structuredClone(incomingDoc);
cmpDoc.reconstruction.spans[0].actions = [charge(1),charge(1,"opponent",false)];
const cmpView = ui.battleReviewRows(cmpDoc,[],view);
const shield = cmpView.actions.find(x=>x.side==="opponent"&&x.kind==="shield");
assert.equal(shield.startTurn,2);
assert.equal(shield.points[0].hpPercent,90);
assert.equal(cmpView.actions.find(x=>x.side==="opponent"&&x.startTurn===2&&x.kind==="charge").note,"発動順と消費は未確認");

const adjacent = structuredClone(doc);
adjacent.points.splice(2,0,[2,3000,3000000,480,480,null,null,"partial"]);
adjacent.points.forEach((p,i)=>{p[0]=i;});
adjacent.windows.splice(1,0,[1,2,[3,3],...doc.windows[0].slice(3)]);
adjacent.windows[2].splice(0,2,3,4);
adjacent.reconstruction.anchors = [[0,0],[1,3],[2,6],[3,153],[4,156]];
adjacent.reconstruction.spans.splice(1,0,{a:1,b:2,result:gap,actions:[]});
adjacent.reconstruction.spans[2] = {a:3,b:4,result:gap,actions:[]};
ui.validateLocalBattleReview(adjacent);
const consecutive = ui.battleReviewRows(adjacent,[],{marks:[],edits:[[500000,"self",0]]});
assert.ok(consecutive.checks.some(c=>c.sourceUs===3000000&&c.detail.includes("保留")));
assert.ok(!consecutive.actions.some(x=>x.startTurn<=6&&x.points.some(p=>p.energyStatus==="estimated"&&p.energy!=null)));
assert.ok(consecutive.moments.some(x=>x.sourceUs===78000000&&x.title.includes("1回")));
console.log("Battle video source-bound projection OK");
