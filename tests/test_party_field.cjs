const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = vm.createContext({});
vm.runInContext(fs.readFileSync(require.resolve('../pvpoke_party_field.js'),'utf8'),context);
const {trainingEstimate,fieldRisk,referenceOpponent} = context;

test('reference practice first uses an opponent whose lead warning is shown',()=>{
 const panel=[['a','b','c'],['b','a','c'],['c','a','b']];
 const ref={lead_drops:[{lead:'b',before:5,after:0}],
  difference:{worse:[0,1],draws_lost:[],improved:[2]}};
 assert.equal(referenceOpponent(ref,panel),1);
 assert.equal(referenceOpponent({...ref,lead_drops:[]},panel),0);
 assert.equal(referenceOpponent({...ref,difference:{...ref.difference,worse:[]}},panel),2);
});

test('IV preview checks next step, actual level, floors and unknown values',()=>{
 const cpms = Array.from({length:101},(_,i)=>.01*(i+1));
 const base = {atk:200,def:120,hp:160};
 const iv=[0,15,15];
 const top=trainingEstimate(base,iv,null,cpms);
 assert.ok(top.cp<=1500&&top.next>1500);
 assert.equal(top.hp,Math.floor(175*cpms[2*top.level-2]));
 assert.equal(trainingEstimate(base,iv,top.level+.5,cpms).over,top.next);
 assert.equal(trainingEstimate(base,iv,top.level,cpms).current.cp,top.cp);
 assert.equal(trainingEstimate(base,iv,null,cpms,top.level+.5).ineligible,true);
 assert.equal(trainingEstimate(base,iv,null,cpms,1,10).level,10);
 assert.equal(trainingEstimate(base,iv,null,[]),null);
 assert.equal(trainingEstimate(base,[0,16,15],null,cpms),null);
 assert.equal(trainingEstimate(base,iv,12.25,cpms),null);
});

test('scenario risk retains the worst environment even with zero weight and bounds unknowns',()=>{
 const bounds=[{low:0,high:0},{low:.1,high:.1},{low:.8,high:1}];
 assert.equal(fieldRisk(bounds,[0,0,0],.5),null);
 assert.equal(fieldRisk(bounds,[1,-1,1],.5),null);
 assert.equal(fieldRisk(bounds,[1,1,1],NaN),null);
 const partial=fieldRisk(bounds,[10,0,0],.5);
 assert.equal(partial[0].risk,.4);
 assert.equal(partial[1].risk,.5);
 assert.equal(fieldRisk(bounds,[1,1,1],1)[0].risk,.8);
 assert.equal(fieldRisk(bounds,[1,1,1],0)[1].risk,fieldRisk(bounds,[2,2,2],0)[1].risk);
});
