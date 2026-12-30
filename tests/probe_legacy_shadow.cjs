// Deterministic synthetic historical session. No recording or account access.
const {createHash}=require("node:crypto");
const {createPracticeSession,advance}=require("../pvpoke_practice_review");
const {createPracticeCpu}=require("../pvpoke_practice_cpu");
const rows=require("./fixtures/strategy_rows.json");
const gamemasterPath=require.resolve("./fixtures/strategy_gamemaster.json");
const team=start=>rows.slice(start,start+3).map(p=>({...p,combatant_id:p.species,roster_clause_id:p.species}));
const handoff={schema:"rl-private-3v3-handoff-v1",ruleset_id:"cp1500-lv50-v1",
  own_team:team(0),opponent_team:team(3)};
function probe(seed) {
  const game=createPracticeSession(handoff,{seed,gamemasterPath,publicSpecies:rows.map(r=>r.species),
    practiceSwipe:true,practiceCramorant:true});
  const cpu=createPracticeCpu(rows.map(r=>r.species));
  while(game.observe()) advance(game,cpu(game.observe()));
  return createHash("sha256").update(JSON.stringify(game.privateReplay())).digest("hex");
}
for(const seed of process.argv.slice(2)) console.log(seed,probe(Number(seed)));
