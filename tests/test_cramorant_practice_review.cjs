"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
process.env.PVP_PVPOKE_SOURCE ||= path.resolve(__dirname, "../vendor/pvpoke");

const {createTeamSession, chooseTeamCpu} = require("../pvpoke_rl_team_native.js");
const {review, advance} = require("../pvpoke_team_practice_review.js");
const cramData = require("./fixtures/cramorant_snapshot.json"); // approved GM 551be0e Cramorant forms/moves
const rows = require("./fixtures/strategy_rows.json");
const cram = {species:"cramorant",fast:"WATER_GUN",charged1:"SURF",charged2:"DIVE",atk:5,def:15,hp:13,level:26,cp:1498};
const make = (roster, id) => roster.map((row,i) => ({...row,combatant_id:id+i,roster_clause_id:row.species}));

test("review compares both legal exits from the same loaded Cramorant charge decision", t => {
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "cram-practice-review-"));
  t.after(() => fs.rmSync(work, {recursive:true,force:true}));
  const master = structuredClone(require("./fixtures/strategy_gamemaster.json"));
  for (const [key, id] of [["moves","moveId"], ["pokemon","speciesId"]]) {
    const ids = new Set(cramData[key].map(row => row[id]));
    master[key] = master[key].filter(row => !ids.has(row[id])).concat(cramData[key]);
  }
  const gamemasterPath = path.join(work, "gamemaster.json");
  fs.writeFileSync(gamemasterPath, JSON.stringify(master));
  const seed = 3, practiceCramorant = true, practiceSwipe = true;
  const handoff = {schema:"rl-private-3v3-handoff-v1",ruleset_id:"cp1500-lv50-v1",
    own_team:make([rows[0],rows[4],rows[5]],"a"),opponent_team:make([cram,rows[3],rows[2]],"b")};
  const session = createTeamSession(handoff,{gamemasterPath,seed,practiceCramorant,practiceSwipe});
  const actions = [];
  let state = session.response();
  for (let n = 0; n < 900 && state.observation; n++) {
    const view = state.observation;
    const action = chooseTeamCpu(view);
    if (n === 20) {
      assert.equal(view.turn, 20);
      assert.equal(view.opponent.active_gulp_form, "cramorant_gulping");
      assert.equal(action, "charge_0");
      assert.deepEqual(view.legal_actions.filter(x => x.startsWith("switch_")), ["switch_1","switch_2"]);
    }
    actions.push(action);
    state = advance(session, action);
  }
  assert.equal(state.terminated,true);
  assert.equal(state.truncated,false);
  const input = {handoff,gamemasterPath,seed,actions,expected:state.info,practiceCramorant,practiceSwipe};
  const pinned = {...input, allowLoadedCramorantSwitches: true};
  const plain = review(input);
  assert.equal(plain.status, "complete");
  assert.equal(plain.recommendation?.opponent_gulp_form, undefined);
  const got = review(pinned);
  assert.equal(got.status,"complete");
  assert.equal(got.actual.outcome,"opponent_ko_win");
  assert(got.proposed <= 10);
  assert.equal(got.recommendation?.target, "wigglytuff");
  assert.equal(got.recommendation.turn,20);
  assert.equal(got.recommendation.opponent_gulp_form,"cramorant_gulping");
  assert.equal(got.recommendation.result.outcome,"simultaneous_ko");
  assert.equal(got.recommendation.move_id,undefined);
  assert.deepEqual(review({...pinned,expected:{...state.info,elapsed_ms:state.info.elapsed_ms+1}}),{status:"unverified"});
});
