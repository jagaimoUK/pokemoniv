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
