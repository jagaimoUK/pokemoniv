'use strict';
const assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs');
process.env.PVP_PVPOKE_SOURCE=path.resolve(__dirname,'../vendor/pvpoke');
const adapter=require('../pvpoke_node_matrix.js');
adapter.loadMaster(path.join(__dirname,'fixtures/strategy_gamemaster.json'));
const rows=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/strategy_rows.json')));
const {decideShield}=require('../pvpoke_battle_policy.js');
const p={kind:'conserve',danger_ratio:.95,reserve:1};
const o={self:{hp:100,shields:2},incoming_number:1,possible_charged:[{damage_upper:50}]};
assert.equal(decideShield(o,p),false);assert.equal(decideShield({...o,possible_charged:[{damage_upper:100}]},p),true);
assert.equal(decideShield({...o,incoming_number:2},p),true);
assert.equal(decideShield({...o,self:{hp:100,shields:1},incoming_number:2},p),false);
assert.equal(decideShield(o,{kind:'manual',decisions:[true]}),true);
// Two real engine runs: force a DIFFERENT hidden move on turn 1. Same public
// species, fast history, own state, and unknown starting enemy energy.
function experiment(slot,policy){
 const logic={decideAction(b,poke){return {type:poke.index===1&&poke.energy>=poke.chargedMoves[slot].energy?'charged':'fast',actor:poke.index,turn:b.getTurns(),value:slot,settings:{priority:poke.priority},valid:false,processed:false}}};
 const runner=adapter.strategyRunner({ActionLogic:logic});
 return runner.run({self:rows[2],opponent:rows[1],shields:[2,0],initial:[{},{energy_points:100}],
   public_moves:false,shield_policies:[policy,{kind:'standard'}]});
}
for(const policy of [p,{kind:'manual',decisions:[false,true]}]){
 const a=experiment(0,policy),b=experiment(1,policy);
 assert.notEqual(a.events.find(e=>e.actor===1&&e.kind==='charged').move_id,b.events.find(e=>e.actor===1&&e.kind==='charged').move_id);
 assert.deepEqual(a.decisions[0].observation,b.decisions[0].observation);
 assert.equal(a.decisions[0].shield,b.decisions[0].shield);
 const text=JSON.stringify(a.decisions[0].observation);
 for(const key of ['incoming_move','exact_damage','opponent_energy','chargedMoves','ivs','level'])assert(!text.includes('"'+key+'"'));
 assert(Object.isFrozen(a.decisions[0].observation));
}
// Request-level attack policy cannot leak into the next run.
const runner=adapter.strategyRunner();
const base={self:rows[0],opponent:rows[1],shields:[2,2]};
const a=runner.run(base);runner.run({...base,attack_policies:['fast_only','standard']});const b=runner.run(base);
assert.deepEqual(a,b);

// Mimikyu Disguise observable shield policies & hidden-input invariance.
const os=require('node:os');
const tmpDir=fs.mkdtempSync(path.join(os.tmpdir(),'pvpoke-policy-mimikyu-'));
try{
 const gmPath=path.join(tmpDir,'gm.json');
 const gmData=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/strategy_gamemaster.json'),'utf8'));
 gmData.moves.push(
  {moveId:'SHADOW_SNEAK',name:'Shadow Sneak',type:'ghost',power:50,energy:45,energyGain:0,cooldown:500,turns:1},
  {moveId:'PLAY_ROUGH',name:'Play Rough',type:'fairy',power:90,energy:60,energyGain:0,cooldown:500,turns:1}
 );
 const mimikyuEntry={
  dex:778,speciesName:'Mimikyu',speciesId:'mimikyu',originalFormId:'mimikyu',
  baseStats:{atk:177,def:199,hp:146},types:['ghost','fairy'],
  fastMoves:['SHADOW_CLAW'],chargedMoves:['SHADOW_SNEAK','PLAY_ROUGH'],
  nativeStatBuffs:[0,0],released:true,
  formChange:{type:'set',trigger:'charged_move_damage',effect:'protect',
   moveId:'ANY',alternativeFormId:'mimikyu_busted',resetOnSwitch:false}
 };
 gmData.pokemon.push(mimikyuEntry,{
  ...mimikyuEntry,speciesName:'Mimikyu (Busted)',speciesId:'mimikyu_busted',
  nativeStatBuffs:[0,-1],released:false,formChange:{type:'set',trigger:'none',resetOnSwitch:false}
 });
 fs.writeFileSync(gmPath,JSON.stringify(gmData));
 adapter.loadMaster(gmPath);
 const mimikyuRow={species:'mimikyu',fast:'SHADOW_CLAW',charged1:'SHADOW_SNEAK',charged2:'PLAY_ROUGH',
  atk:4,def:14,hp:15,level:25,cp:1495};

 // Unit checks for intact vs busted vs HP=1 vs preserve/dynamic policies.
 assert.equal(decideShield({self:{hp:90,shields:2,disguise:'intact'},incoming_number:1,
  possible_charged:[{damage_upper:95,disguise_damage_upper:1}]},{kind:'conserve',danger_ratio:.95,reserve:0}),false);
 assert.equal(decideShield({self:{hp:1,shields:1,disguise:'intact'},incoming_number:1,
  possible_charged:[{damage_upper:95,disguise_damage_upper:1}]},{kind:'conserve',danger_ratio:.95,reserve:0}),true);
 assert.equal(decideShield({self:{hp:90,shields:2,disguise:'intact'},incoming_number:1,
  possible_charged:[{damage_upper:95,disguise_damage_upper:1}]},{kind:'conserve',danger_ratio:.95,reserve:0,disguise_mode:'preserve_1'}),true);
 assert.equal(decideShield({self:{hp:40,shields:1,disguise:'intact'},incoming_number:1,
  observed_fast:{move_id:'WATER_GUN',count:2,turns:1,damage_upper:3,busted_damage_upper:4,bleed_delta_upper:1},
  possible_charged:[{damage_upper:80,disguise_damage_upper:1}],backline_shield_value:0},
  {kind:'conserve',danger_ratio:.95,reserve:0,disguise_mode:'dynamic'}),true);
 assert.equal(decideShield({self:{hp:40,shields:1,disguise:'intact'},incoming_number:1,
  observed_fast:{move_id:'WATER_GUN',count:2,turns:1,damage_upper:3,busted_damage_upper:4,bleed_delta_upper:1},
  possible_charged:[{damage_upper:80,disguise_damage_upper:1}],backline_shield_value:1},
  {kind:'conserve',danger_ratio:.95,reserve:0,disguise_mode:'dynamic'}),false);

 // Engine invariance: swapping hidden opponent charged move, IV/level, and future turns
 // yields the EXACT SAME observation and shield choice while Disguise is intact or busted.
 function mimikyuExperiment({slot,oppRow,disguise,policy,bankTurns=1}){
  const logic={decideAction(b,poke){
   if(poke.index===1){
    if(b.getTurns()>bankTurns&&poke.energy>=poke.chargedMoves[slot].energy){
     return {type:'charged',actor:1,turn:b.getTurns(),value:slot,settings:{priority:poke.priority},valid:false,processed:false};
    }
    return {type:'fast',actor:1,turn:b.getTurns(),value:0,settings:{priority:poke.priority},valid:false,processed:false};
   }
   return {type:'fast',actor:0,turn:b.getTurns(),value:0,settings:{priority:poke.priority},valid:false,processed:false};
  }};
  return adapter.strategyRunner({ActionLogic:logic}).run({
   self:mimikyuRow,opponent:oppRow,shields:[1,0],
   initial:[{hp_points:80,disguise},{energy_points:80}],
   public_moves:false,backline_shield_value:0.25,
   shield_policies:[policy,{kind:'standard'}]
  });
 }
 const altQuagsire={...rows[0],atk:15,def:0,hp:0,level:28.5,cp:1492};
 for(const disguise of ['intact','busted']){
  const policy={kind:'conserve',danger_ratio:.95,reserve:0,disguise_mode:'dynamic'};
  const r1=mimikyuExperiment({slot:0,oppRow:rows[0],disguise,policy});
  const r2=mimikyuExperiment({slot:1,oppRow:altQuagsire,disguise,policy});
  assert.notEqual(
   r1.events.find(e=>e.actor===1&&e.kind==='charged').move_id,
   r2.events.find(e=>e.actor===1&&e.kind==='charged').move_id
  );
  assert.deepEqual(r1.decisions[0].observation,r2.decisions[0].observation);
  assert.equal(r1.decisions[0].shield,r2.decisions[0].shield);
  assert.equal(r1.decisions[0].observation.self.disguise,disguise);
  assert.ok(r1.decisions[0].observation.observed_fast.count>=1);
  assert.ok(r1.decisions[0].observation.observed_fast.damage_upper>0);
  if(disguise==='intact'){
   assert.ok(r1.decisions[0].observation.observed_fast.busted_damage_upper>=r1.decisions[0].observation.observed_fast.damage_upper);
  }
 }
 const swBranch=runner.branch({
  lead:rows[0],safe:mimikyuRow,opponent_lead:rows[1],chaser:altQuagsire,
  shields:[2,2],bait:[true,true],lead_turns:2,chase_delay_turns:2,
 });
 assert.equal(swBranch.status,'calculated');
 assert.equal(swBranch.disguise_model,'provisional-v1');
 assert.equal(swBranch.realized.safe_disguise,'intact');

 const aquaticRunner=adapter.strategyRunner({ActionLogic:{decideAction(b,poke){
  const charged=poke.speciesId==='quagsire'&&poke.energy>=poke.chargedMoves[0].energy;
  return {type:charged?'charged':'fast',actor:poke.index,turn:b.getTurns(),value:0,
   settings:{priority:poke.priority},valid:false,processed:false};
 }}});
 const openingRequest={
  lead:rows[0],safe:rows[2],opponent_lead:mimikyuRow,shields:[0,0],
  initial_lead:{energy_points:35},lead_turns:1,chase_delay_turns:0,
 };
 const continuation=aquaticRunner.switchPrefix(openingRequest);
 assert.equal(continuation.status,'calculated',continuation.reason);
 assert.deepEqual(continuation.opening.events.filter(e=>e.kind==='charged').map(e=>e.move_id),['AQUA_TAIL']);
 assert.equal(continuation.opening.terminal[1].disguise,'busted');
 assert.deepEqual(continuation.opening.terminal[1].buffs,[0,-1]);
 assert.equal(continuation.delay.turns,0);
 assert.equal(continuation.delay.initial[1].disguise,'busted');
 assert.deepEqual(continuation.delay.initial[1].buffs,[0,-1]);
 assert.deepEqual(continuation.delay.terminal[1].buffs,[0,-1]);

 // A normal debuff remains when the affected Pokémon stays on the field.
 const debuffed=aquaticRunner.switchPrefix({...openingRequest,initial_opponent:{buffs:[0,-1]}});
 assert.deepEqual(debuffed.opening.terminal[1].buffs,[0,-2]);
 assert.deepEqual(debuffed.delay.initial[1].buffs,[0,-2]);

 const chase=aquaticRunner.branch({
  lead:rows[1],safe:mimikyuRow,opponent_lead:rows[0],chaser:rows[3],shields:[0,0],
  initial_lead:{},initial_opponent:{energy_points:35},lead_turns:0,chase_delay_turns:2,
 });
 assert.equal(chase.status,'calculated',chase.reason);
 assert.equal(chase.delay.terminal[0].disguise,'busted');
 assert.deepEqual(chase.delay.terminal[0].buffs,[0,-1]);
 assert.equal(chase.chase.initial[0].disguise,'busted');
 assert.deepEqual(chase.chase.initial[0].buffs,[0,-1]);
}finally{
 fs.rmSync(tmpDir,{recursive:true,force:true});
}
console.log('Observable shield invariance, manual policy and policy isolation passed');
