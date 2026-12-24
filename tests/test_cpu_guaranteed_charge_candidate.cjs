"use strict";
const assert=require("node:assert/strict");
const {integerPublicHpRange:hp,publicStatEnvelope:envelope,chargedDamageBounds:damage,chooseGuaranteedCharge:choose}=require("../pvpoke_cpu_guaranteed_charge_candidate.cjs");
const state={phase:"turn",legal_actions:["fast","charge_0","charge_1"],own:{active_slot:0,team:[{species:"attacker",buffs:[0,0],charged_moves:[{move_id:"one"},{move_id:"two"}]}]},opponent:{active_species:"visible",shields:0,revealed:[{species:"visible",fainted:false,hp_bucket_5pct:12}]}};
const trusted={possibleMaxHp:[100],assessDamage:({candidateMove})=>candidateMove==="one"?[40,57]:[62,90]};
assert.deepEqual(hp(12,[100]),[58,62]);
assert.deepEqual(hp(0,[100]),[1,2]);
assert.deepEqual(hp(20,[100]),[98,100]);
assert.deepEqual(hp(12,[100,120]),[58,74]);
assert.equal(choose(state,trusted),"charge_1");
assert.equal(choose(state,{...trusted,possibleMaxHp:[100,110]}),"charge_0");
assert.equal(choose(state,{...trusted,assessDamage:({candidateMove})=>candidateMove==="one"?[40,58]:[61,90]}),"charge_0");
assert.equal(choose({...state,opponent:{...state.opponent,shields:1}},trusted),"charge_0");
assert.equal(choose(state,{...trusted,assessDamage:()=>{throw Error("unknown defense");}}),"charge_0");
assert.equal(choose(state,{...trusted,assessDamage:(inp)=>{assert.deepEqual(Object.keys(inp),["ownSpecies","attackStage","candidateMove","opponentSpecies"]);return trusted.assessDamage(inp)}}),"charge_1");
assert.equal(choose({...state,opponent:{...state.opponent,private_move:"not allowed",hidden_defense:999}},trusted),"charge_1");
const pub=envelope(160,102,[.094,.7978,.8403]);
assert.deepEqual(pub.baseDefense,[9.588,98.3151]);
assert(pub.possibleMaxHp.includes(134));
const params={attack:130,ownAttackStage:0,defense:[90,100],power:80,stab:1.2,effectiveness:1.6};
const broad=damage(params), narrow=damage({...params,defenderStages:[0,0]});
assert(broad[0]<narrow[0]&&broad[1]>narrow[1]);
assert.equal(damage({...params,classic:false}),null);
for(let max=10;max<220;max++)for(let actual=1;actual<=max;actual++){
 const [a,b]=hp(Math.round(actual/max*20),[max]);assert(a<=actual&&b>=actual);
}
console.log("Charge guard: exact integer HP bucket coverage, IV and buff bounds, near-edge, shields and private-field safety pass");
