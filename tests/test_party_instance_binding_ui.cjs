'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require('node:path').join(__dirname,'../pvpoke_party_ui.py'),'utf8');
const begin=source.indexOf('function partyOwnedChoiceValue(');
const end=source.indexOf("$('partyOwnedBindingLoad').onclick=",begin);
assert(begin>=0&&end>begin);
const c=vm.createContext({});
vm.runInContext(source.slice(begin,end),c);
const actualDefer={instance_id:'defer',revision:1,current_cp:1498};
const actualPrior={instance_id:'prior',revision:2,current_cp:1499};
const prior={instance_id:'previous',revision:3,current_cp:1500};
const records=new Map([['defer',actualDefer],['prior',actualPrior],['absent',null]]);
assert.equal(c.partyOwnedChoiceValue('defer',records,prior),'defer');
assert.equal(c.partyOwnedChoiceValue('',records,prior),null);
assert.equal(c.partyOwnedChoiceValue('prior',records,prior),prior);
assert.equal(c.partyOwnedChoiceValue('record:defer',records,prior),actualDefer);
assert.equal(c.partyOwnedChoiceValue('record:prior',records,prior),actualPrior);
for(const malformed of ['record:','record:absent','record:unknown','unknown']){
 assert.throws(()=>c.partyOwnedChoiceValue(malformed,records,prior));
}
console.log('Physical identity picker: literal sentinel IDs and explicit deferred/prior/unlink are distinct');

// Run the actual workspace revision handler, not a reimplementation.
const inputBegin=source.indexOf("$('workspace').addEventListener('input',e=>{");
const inputEnd=source.indexOf('function baseSpeciesForSwap(',inputBegin);
assert(inputBegin>=0&&inputEnd>inputBegin);
const handlers={input:[],change:[],click:[]},checkedRevisions=[];
let closedLines=0;
const dummy={replaceChildren(){},dataset:{},hidden:false};
const env=vm.createContext({inputRevision:7,megaFormOverrides:{},manualSwapEditedRow:null,
 $:id=>id==='workspace'?{addEventListener:(kind,fn)=>handlers[kind].push(fn)}:dummy,
 document:{querySelectorAll(selector){
  assert.equal(selector,'.opp-plans');
  return [{checkPatterns(){checkedRevisions.push(env.inputRevision)}}];
 }},
 closeWinningLines(){closedLines++},clearQualityResult(){},partyResetView(){},updatePartyBattleLink(){},refreshManualSwapControls(){}});
vm.runInContext(source.slice(inputBegin,inputEnd),env);
const fire=(id,kind='input')=>{
 const event={target:{closest:list=>list.split(',').includes(id)}};
 for(const fn of handlers[kind])fn(event);
};
for(const id of ['#partyOwnedBindingPanel','#partyProtection','#partyName']){fire(id);assert.equal(env.inputRevision,7,id);}
assert.equal(closedLines,0,'metadata edits preserve the comparison');
fire('#members');assert.equal(closedLines,1,'a team edit closes the stale comparison');assert.equal(env.inputRevision,8,'actual member edit must invalidate prior stamp');
for(const kind of ['change','click'])fire('#members',kind);
assert.deepEqual(checkedRevisions,[7,7,7,8,8,8],'check patterns after revision handling, also on change and click');
assert.equal(env.inputRevision,8);assert.equal(closedLines,1);
console.log('Workspace input handler: only actual battle edits invalidate identity stamp');
