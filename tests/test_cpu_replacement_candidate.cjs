"use strict";
const assert=require("node:assert/strict");
const {chooseReplacementCandidate: choose}=require("../pvpoke_cpu_replacement_candidate.cjs");
function view(h1,h2, order=["switch_1","switch_2"]) {
 const own=(species,hp)=>({species,fast_move:"TACKLE",hp,max_hp:100});
 return {phase:"replace",legal_actions:order,
   own:{team:[own("fainted",0),own("injured",h1),own("healthy",h2)]},
   opponent:{active_species:"known"}};
}
const bands=(a,b)=>(species)=>({injured:a,healthy:b})[species];
assert.equal(choose(view(10,90),bands("neutral","unfavorable")),"switch_1");
assert.equal(choose(view(10,90),bands("favorable","neutral")),"switch_1");
assert.equal(choose(view(25,95),bands(undefined,"favorable")),"switch_1");
assert.equal(choose(view(10,90),bands("neutral","neutral")),"switch_2");
assert.equal(choose(view(10,90),undefined),"switch_1");
assert.equal(choose(view(10,90,["switch_1"]),bands("neutral","neutral")),"switch_1");
const observer=(species,move,foe)=>{
 assert.equal(move,"TACKLE");assert.equal(foe,"known");
 assert.ok(["injured","healthy"].includes(species));return "neutral";
};
const baseline=view(10,90);
assert.equal(choose({...baseline,opponent:{...baseline.opponent,private_next:"charge_2"}},observer),choose(baseline,observer));
let seed=39173, changed=0;
for(let i=0;i<1000;i++){
 const rand=()=>{seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed;};
 const hp1=rand()%100+1,hp2=rand()%100+1;
 const caseView=view(hp1,hp2);
 const selected=choose(caseView,observer);
 assert.ok(caseView.legal_actions.includes(selected));
 if(selected==="switch_2"){
  assert.ok(hp2/100>=hp1/100+.25);changed++;
 }
}
assert.ok(changed>0);console.log("1000 held-out synthetic replacement observations; "+changed+" guarded overrides; counterexample, privacy envelope and legality pass");
