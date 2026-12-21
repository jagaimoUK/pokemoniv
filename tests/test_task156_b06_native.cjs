"use strict";
const assert = require("node:assert/strict");
const {test} = require("node:test");
// This acceptance uses the approved snapshot and patched engine, not generic test fixtures.
const pinned = process.env.PINNED_GM;
const {applySwitch, compareFixedSwitch} = pinned ? require("../pvpoke_b06_switch_comparison.js") : {};
const {createTeamSession} = pinned ? require("../pvpoke_rl_team_native.js") : {};
test("opening always requires turn one, including selected rosters", {skip:!pinned}, () => {
 for(const selected of [false,true]){
  assert.throws(()=>applySwitch({observe:()=>({turn:2})},0,()=>{},selected),/fixture_unavailable/);
 }
});
const card=(species,fast,charged1,charged2,level,cp)=>({
 species,fast,charged1,charged2,level,cp,atk:0,def:15,hp:15,combatant_id:species,roster_clause_id:species,
});
const handoff={schema:"rl-private-3v3-handoff-v1",ruleset_id:"cp1500-lv50-v1",
 own_team:[card("quagsire","MUD_SHOT","AQUA_TAIL","STONE_EDGE",28.5,1476),
 card("clodsire","POISON_STING","STONE_EDGE","EARTHQUAKE",30,1496),
 card("azumarill","BUBBLE","ICE_BEAM","PLAY_ROUGH",45.5,1499)],
 opponent_team:[card("fearow","PECK","DRILL_PECK","DRILL_RUN",28,1476),
 card("skarmory","STEEL_WING","SKY_ATTACK","BRAVE_BIRD",27,1476),
 card("wigglytuff","CHARM","ICY_WIND","SWIFT",29.5,1481)],
};
const gamemasterPath=process.env.PINNED_GM;
const go = (stage, options={}) => compareFixedSwitch({handoff,gamemasterPath,stage,...options});
const opening="opponent-switch-opening-v1";
const one="opponent-switch-one-fast-v1";
const two="opponent-switch-two-fast-v1";
test("same exact B05 fixture, distinct timing reverses two reserve choices, 8 shared seeds", {skip: !pinned}, () => {
 for(const seeds of [[0,1,2,3],[17,31,97,289]]) {
  for(const [i,stage] of [opening,one,two].entries()){
   const r=go(stage,{seeds});
   assert.equal(r.status,"complete");
   assert.equal(r.completed_pairs,4);
   assert.equal(r.turn,2+i*5);
   assert.deepEqual(r.choices.map(c=>c.slot),[0,1,2]);
   assert.deepEqual(r.choices.map(c=>c.wins),[[4,4,0],[4,0,4],[4,4,4]][i]);
   assert(r.choices.every(c=>c.wins+c.draws+c.losses===4));
   assert(!/gamemaster_path|opponent_team|combatant_id|quagsire|decisions|randomness/.test(JSON.stringify(r)));
  }
 }
});
test("truncated/incomplete comparison does not count a loss or produce a score", {skip: !pinned}, () => {
 const r=go(opening,{decisionLimit:1});
 assert.equal(r.status,"uncomputed");
 assert.equal(r.completed_pairs,0);
 assert.equal(r.uncomputed_pairs,4);
 assert.deepEqual(r.uncomputed_reasons,{branch_uncomputed:4});
 assert(r.choices.every(c=>c.wins===null&&c.draws===null&&c.losses===null));
});
test("non-fixed stages, repeated seeds and unbounded knobs are rejected", {skip: !pinned}, () => {
 assert.throws(()=>go("opponent-switch-selected-opening-v1"),TypeError);
 for(const opts of [{seeds:[0,0]},{seeds:[0,1,2,3,4]},{decisionLimit:501},{timeLimitMs:4001}])
  assert.throws(()=>go(opening,opts),TypeError);
});

test("selected exact six preserve identities and reach three legal times", {skip: !pinned}, () => {
 const selected={...handoff,own_team:[handoff.own_team[1],handoff.own_team[0],handoff.own_team[2]]};
 const observed=[];
 for(const stage of [opening,one,two]){
  const r=compareFixedSwitch({handoff:selected,gamemasterPath,stage,selected:true});
  assert.equal(r.assumptions,"selected_rosters_same_seed_same_cpu_policy");
  assert.equal(r.status,"complete",JSON.stringify(r));
  assert.equal(r.completed_pairs,4);
  assert.deepEqual(r.choices.map(c=>[c.choice,c.slot]),[["stay_and_fast",0],["switch",1],["switch",2]]);
  assert(r.choices.every(c=>c.wins+c.draws+c.losses===4));
  assert(!/own_team|opponent_team|combatant_id|fearow|randomness|opponent_energy/.test(JSON.stringify(r)));
  assert.equal(r.public_preview.after.turn,r.public_preview.before.turn+1);
  assert(r.public_preview.before.hp>0);
  assert.equal(r.public_preview.after.shields,r.public_preview.before.shields);
  observed.push(r.turn);
 }
 assert(observed[0]<observed[1]&&observed[1]<observed[2],String(observed));
});

// An independently generated legal lineup where the best tested response
// changes even when staying and using fast is included.
test("selected timings can change the sole best tested response", {skip: !pinned}, () => {
 const selected={
  ...handoff,
  own_team:[
   card("swampert","MUD_SHOT","EARTHQUAKE","SLUDGE_WAVE",18.5,1466),
   card("fearow","PECK","AERIAL_ACE","DRILL_RUN",28,1476),
   card("altaria","DRAGON_BREATH","DAZZLING_GLEAM","DRAGON_PULSE",28.5,1475),
  ],
  opponent_team:[
   card("pelipper","WATER_GUN","BLIZZARD","HURRICANE",26.5,1483),
   card("clodsire","POISON_STING","SLUDGE_BOMB","EARTHQUAKE",30,1496),
   card("annihilape","LOW_KICK","CLOSE_COMBAT","LOW_SWEEP",17,1486),
  ],
 };
 // Water Gun takes one turn, while Mud Shot takes two. The quicker
 // opponent waits for the selected shared decision turn in this fixture.
 for(const rounds of [1,2]){
  const session=createTeamSession(selected,{gamemasterPath,seed:0,practiceCramorant:true,practiceSwipe:true});
  const result=applySwitch(session,rounds,()=>{},true);
  const events=result.observation.recent_events;
  assert.deepEqual(events.filter(e=>e.kind==="fast"&&e.actor==="opponent").map(e=>e.turn),rounds===1?[1]:[1,3]);
  assert.deepEqual(events.filter(e=>e.kind==="fast"&&e.actor==="self").map(e=>e.turn),rounds===1?[2]:[2,4]);
  assert.equal(events.at(-1).kind,"switch");
  assert.equal(events.at(-1).turn,1+2*rounds);
  assert.deepEqual(result.observation.legal_actions,["wait","switch_1","switch_2","fast"]);
 }
 const options={handoff:selected,gamemasterPath,selected:true};
 for(const [stage,winning] of [[one,[4,0,0]],[two,[0,0,4]]]){
  const r=compareFixedSwitch({...options,stage});
  assert.equal(r.completed_pairs,4);
  assert.deepEqual(r.choices.map(c=>c.wins+c.draws/2),winning);
 }
});
