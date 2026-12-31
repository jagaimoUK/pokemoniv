"use strict";
process.env.PVP_PVPOKE_SOURCE = require("node:path").resolve(__dirname, "../vendor/pvpoke");
const test = require("node:test");
const assert = require("node:assert/strict");
const rows = require("./fixtures/strategy_rows.json");
const gamemasterPath = require.resolve("./fixtures/strategy_gamemaster.json");
const {OLD, NEW, start, restore, resolution} = require("../pvpoke_rules_shadow.js");
const {createPracticeSession, advance} = require("../pvpoke_practice_review.js");
const {createPartyCpu} = require("../pvpoke_party_cpu.js");
const team = slots => slots.map(i=>({...rows[i], combatant_id:"test-"+i,roster_clause_id:rows[i].species}));
const input = id => ({schema:"rl-private-3v3-handoff-v1",ruleset_id:id,
  own_team:team([5,1,4]), opponent_team:team([0,2,3])});
const opts = {seed:31,gamemasterPath,practiceCramorant:true,practiceSwipe:true};
const save = s => JSON.parse(JSON.stringify(s.checkpoint()));

for (const id of [OLD,NEW]) {
  test(id+" pending hit, forced/voluntary switch, simultaneous swap",()=>{
    for(const hp_points of [3,50]) for(const both of [true,false]) {
      const options = {...opts,shields:[0,0],initial:[[{hp_points,energy_points:100}],[]]};
      const construction = start(input(id),options);
      const practice = createPracticeSession(input(id),{...options,compareRules:true});
      for(const pair of [["charge_0","fast"],["switch_1",both?"switch_1":"wait"]]){
        for(const side of [0,1]) {
          assert.deepEqual(practice.observe(side),construction.observe(side));
          assert.ok(practice.observe(side).legal_actions.includes(pair[side]));
        }
        assert.deepEqual(practice.step(pair),construction.step(pair));
      }
      const v=practice.observe(), old=id===OLD;
      assert.equal(v.own.team[0].hp,old?hp_points-3:hp_points);
      assert.equal(v.own.team[1].hp,old?213:210);
      assert.equal(v.own.team[0].energy_points,55);
      assert.deepEqual(practice.observe(1).own.team.map(x=>x.energy_points),[9,0,0]);
      assert.equal(v.elapsed_ms,old?10500:10000);
      assert.equal(v.phase,old && hp_points===3?"replace":"turn");
      assert.equal(v.own.switch_timer_ms,v.phase==="replace"?0:45000);
      assert.deepEqual(restore(save(practice),gamemasterPath).observe(),v);
    }
  });

  test(id+" game clock and search budget stay unscored",()=>{
    for(const short of [true,false]) {
      const s=start(input(id),{...opts,...(short?{horizon:2}:{})});
      let result;
      do {result=s.step(["wait","wait"]);} while(result.observation);
      assert.equal(result.info.elapsed_ms,short?1000:id===NEW?270000:240000);
      assert.deepEqual(resolution(result.info,id,s.privateReplay().horizon),{kind:short?"search_cutoff":"clock_unresolved",score:null});
    }
  });
  test(id+" reachable trajectories, public actions and exact replay",()=>{
    const results=new Set();
    for(const seed of [1,31,98]){
      const a=start(input(id),{...opts,seed});
      const b=createPracticeSession(input(id),{...opts,seed,compareRules:true});
      const cpu=id===OLD ? require("../pvpoke_practice_cpu.js").createPracticeCpu() : createPartyCpu();
      let decisions=0;
      while(a.observe()){
        assert.ok(++decisions < 1000);
        assert.deepEqual(a.observe(1),b.observe(1));
        const pair=[cpu(a.observe()),b.decide(b.observe(1))];
        assert.deepEqual(a.step(pair),b.step(pair));
        results.add(a.observe()?.phase);
      }
      const archive=save(a);
      assert.deepEqual(save(restore(archive,gamemasterPath)),archive);
      archive.replay.events.pop();
      assert.throws(()=>restore(archive,gamemasterPath),/diverged/);
    }
    assert.ok(results.has("shield") && results.has("replace"));
  });
}
test("plain practice stays historical; unknown recordings and rules fail closed",()=>{
  const plain=createPracticeSession(input(OLD),opts);
  assert.equal(plain.checkpoint,undefined);
  assert.equal(advance(plain,"fast").observation.own.team.length,3);
  assert.throws(()=>start(input("unspecified"),opts));
  assert.throws(()=>restore({},gamemasterPath));
  const s=start(input(NEW),opts);
  s.step(["switch_1","wait"]);
  assert.equal(s.observe().elapsed_ms,500);
  const record=save(s);
  record.replay.ruleset_id=OLD;
  assert.throws(()=>restore(record,gamemasterPath));
  assert.equal(resolution({outcome:"simultaneous_ko",elapsed_ms:500},NEW).score,0);
  assert.equal(resolution({outcome:"self_ko_win",elapsed_ms:270000},NEW).score,1);
  assert.equal(resolution({outcome:"unsupported"},NEW).kind,"unsupported");
});
