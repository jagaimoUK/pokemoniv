"use strict";
const assert = require("node:assert/strict");
const {test} = require("node:test");
// This acceptance uses the approved snapshot and patched engine, not generic test fixtures.
const pinned = process.env.PINNED_GM;
const {compareFixedSwitch} = pinned ? require("../pvpoke_b06_switch_comparison.js") : {};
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
