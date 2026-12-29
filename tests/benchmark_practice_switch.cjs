// Synthetic paired switch responses. Never give a policy the other side's choice.
// Read opponent resource deltas only in the scorer AFTER both actions resolve.
"use strict";
const path = require("node:path");
const assert = require("node:assert/strict");
process.env.PVP_PVPOKE_SOURCE = path.resolve(__dirname, "../vendor/pvpoke");
const {createTeamSession, chooseTeamCpu} = require("../pvpoke_rl_team_native.js");
const {createPracticeCpu} = require("../pvpoke_practice_cpu.js");
const {createPublicEvaluator} = require("../pvpoke_party_cpu.js");
const rows = require("./fixtures/strategy_rows.json");
const gamemasterPath = path.resolve(__dirname,"fixtures/strategy_gamemaster.json");
const team = i => [0,1,2].map(j => {
  const r = rows[(i+j)%6];
  return {...r,combatant_id:"test-"+r.species,roster_clause_id:r.species};
});
const preview = rows.map(r => r.species).sort();
function game(i) {
  return createTeamSession({schema:"rl-private-3v3-handoff-v1",ruleset_id:"cp1500-lv50-v1",
    own_team:team(i%6),opponent_team:team((i+3)%6)},{
    gamemasterPath,seed:89101+i,practiceSwipe:true,practiceCramorant:true,
    shields:[(i+Math.floor(i/6))%3,Math.floor(i/3)%3],
    initial:[[{hp_points:[7,46,86][Math.floor(i/6)%3],energy_points:(i+Math.floor(i/6))%4===0?0:60}],
      [{energy_points:Math.floor(i/4)%2*36}]]});
}
function reply(view, evaluator, reverse) {
  const {own,opponent,legal_actions} = view;
  const target = evaluator.publicTarget({...opponent,active_buffs:[0,0]});
  const options = own.team.flatMap((p,j) => {
    if (!legal_actions.includes("switch_"+j)) return [];
    const h = evaluator.matchup(evaluator.estimateOwn(p),target);
    return [{action:"switch_"+j,score:evaluator.reserve(h,target).score}];
  });
  options.sort((a,b) => b.score-a.score);
  return (reverse ? options.at(-1) : options[0])?.action;
}
function run(i,first,mode) {
  const t = game(i);
  const decide = createPracticeCpu(preview), evaluator = createPublicEvaluator();
  let state=t.response(), n=0, firstSeen, reaction, target, snapshot;
  while (state.observation) {
    const v=t.observe(), w=t.observe(1);
    const selected=decide(v);
    const a=n===0 ? first : selected;
    if (n===0) assert.ok(v.legal_actions.includes(first));
    let b=chooseTeamCpu(w);
    evaluator.update(w.recent_events);
    if (w.phase==="turn" && b.startsWith("switch_") && w.legal_actions.includes("fast")) b="fast";
    if (firstSeen===undefined && w.recent_events.some(e =>
        e.actor==="opponent" && e.kind==="switch" && !e.forced)) firstSeen=w.turn;
    if (first.startsWith("switch_") && firstSeen!==undefined && mode!=="stay" &&
        reaction===undefined && w.phase==="turn" && w.turn-firstSeen >= (mode==="delayed"?2:0)) {
      const response = reply(w,evaluator,mode==="reverse");
      if (response) { b=response; target=response; reaction=w.turn-firstSeen; }
    }
    assert.ok(v.legal_actions.includes(a) && w.legal_actions.includes(b));
    state=t.step([a,b]);
    n++;
    if (!snapshot && state.observation && t.observe().turn>=6) {
      const us=t.observe().own,them=t.observe(1).own;
      snapshot={enemyEnergy:them.team.reduce((s,p)=>s+p.energy_points,0)-Math.floor(i/4)%2*36,
        hp:us.team.reduce((s,p)=>s+p.hp,0),lock:us.switch_timer_ms,enemyLock:them.switch_timer_ms};
    }
  }
  return {result:state.truncated?"T":state.reward>0?"W":state.reward<0?"L":"D",reaction,target,snapshot};
}
const totals={}, senses=[], flips=[], replies={};
let same=0, later=0;
for(let i=0;i<36;i++) {
  const v=game(i).observe(), pick=createPracticeCpu(preview)(v);
  const base=run(i,"fast","stay");
  for (const first of v.legal_actions.filter(a=>a.startsWith("charge_")||a.startsWith("switch_"))) {
    const switched=first.startsWith("switch_");
    const variants={};
    for(const mode of switched ? ["stay","immediate","delayed","reverse"] : ["throw"]) {
      const r=run(i,first,mode);
      const group=totals[mode]??={};
      const key=base.result+"/"+r.result;
      group[key]=(group[key]||0)+1;
      if (r.reaction!==undefined) group.replies=(group.replies||0)+1;
      variants[mode]=r;
    }
    if(switched) {
      const row={i,first,pick,base,variants};
      const {immediate,delayed}=variants;
      if(immediate.target && immediate.target===delayed.target) {
        same++;
        if(immediate.reaction<delayed.reaction) {
          later++;
          const outcome=immediate.result+"/"+delayed.result;
          replies[outcome]=(replies[outcome]||0)+1;
          if(immediate.result!==delayed.result) senses.push(row);
        }
      }
      if(new Set(Object.values(variants).map(v=>v.result)).has("W") &&
         new Set(Object.values(variants).map(v=>v.result)).has("L")) flips.push(row);
    }
  }
}
console.log(JSON.stringify({totals,same,later,replies,timingChanges:senses.length,flips:flips.length,
  timingExample:senses[0],flipExample:flips[0]}));
