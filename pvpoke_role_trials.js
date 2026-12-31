"use strict";
// Local synthetic audit only. One immutable master and one private cache per run.
// Results are never read by the live recommendation or training systems.
const {createHash} = require("node:crypto");
const fs = require("node:fs");
const {performance} = require("node:perf_hooks");
const {NEW, rules, start, resolution, revision} = require("./pvpoke_rules_shadow.js");
const {createPracticeCpu,PRACTICE_CPU_VERSION} = require("./pvpoke_practice_cpu.js");
const {createPartyCpu} = require("./pvpoke_party_cpu.js");
const {intentAction} = require("./pvpoke_party_continuity.js");
const digest = value => createHash("sha256").update(value).digest("hex");
const code = [__filename,require.resolve("./pvpoke_party_continuity.js"),
  require.resolve("./pvpoke_switch_catch_observer.js")].map(p=>digest(fs.readFileSync(p)));

class IntegrityError extends Error {}
function evaluator(gamemasterPath) {
  const master = digest(fs.readFileSync(gamemasterPath));
  const cache = new Map();
  function checkMaster() {
    try {
      if (digest(fs.readFileSync(gamemasterPath))===master) return;
    } catch { /* Missing data is also an integrity failure. */ }
    throw new IntegrityError("Master changed");
  }
  function trial(spec) {
    checkMaster();
    const t = performance.now();
    const {handoff,seed,policy,reply,shields,initial,maxDecisions,previews} = spec;
    const id = handoff.ruleset_id;
    const {clock} = rules(id);
    if (!["standard","hold","save_shield","catch","farm"].includes(reply) ||
        !(policy === "practice" || (policy === "party" && id === NEW)) ||
        !Number.isSafeInteger(maxDecisions) || maxDecisions<1 ||
        !Number.isSafeInteger(seed) || !Array.isArray(initial) || !Array.isArray(shields))
      throw Error("Unsupported comparison conditions");
    const key=digest(JSON.stringify(["local-roles-v2",master,revision,code,clock,PRACTICE_CPU_VERSION,spec]));
    const cached=cache.has(key);
    if (!cached) {
      const session=start(handoff,{gamemasterPath,seed,initial,shields,
        practiceCramorant:true,practiceSwipe:true});
      const cpu=side=>policy==="practice" ? createPracticeCpu(previews[side],clock) : createPartyCpu();
      const own=cpu(0), opponent=cpu(1);
      let result=session.response(), decisions=0, fork=null;
      while (result.observation && decisions<maxDecisions) {
        const a=result.observation, b=session.observe(1);
        const ours=own(a), normal=opponent(b), other=intentAction(b,reply,fork!==null,normal);
        if (!a.legal_actions.includes(ours) || !b.legal_actions.includes(other))
          throw Error("Illegal action");
        if (other!==normal) fork={turn:b.turn,normal,other};
        result=session.step([ours,other]);
        decisions++;
      }
      const log=session.privateReplay();
      const end=resolution(result.observation ? {outcome:"decision_budget",elapsed_ms:result.info.elapsed_ms} : result.info,id,log.horizon);
      if (log.game_data_sha256!==master) throw new IntegrityError("Master changed");
      // Same seed does not ensure matched events. Compare the ordered draw
      // stream and the public action prefix through the final random event.
      const last=log.randomness.at(-1)?.turn;
      const rng=last===undefined ? "none" : digest(JSON.stringify([log.randomness,
        log.events.filter(e=>e.turn<=last).map(e=>[e.turn,e.actor,e.kind,e.species,e.move_id]),
        log.decisions.filter(d=>d.turn<=last)]));
      const side=log.state.sides[0];
      const value={...end,clock,policy,previews,decisions,turns:result.info.turns,elapsed:result.info.elapsed_ms,
        shields:side.shields,active:side.active_slot,switchMs:side.switch_timer_ms,
        hp:side.team.map(x=>x.hp),energy:side.team.map(x=>x.energy_points),rng,fork};
      if (end.score!==null) cache.set(key,structuredClone(value));
      return {...value,cached,ms:performance.now()-t};
    }
    return {...structuredClone(cache.get(key)),cached,ms:performance.now()-t};
  }
  return {trial,master,revision,code,checkMaster};
}
module.exports={evaluator};
if (require.main===module) {
  const readline=require("node:readline");
  const ev=evaluator(process.argv[2]);
  const lines=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
  lines.on("line",line=>{
    const batch=JSON.parse(line);
    try {
      const results=batch.map(spec=>{
        try { return ev.trial(spec); }
        catch(error) {
          if (error instanceof IntegrityError) throw error;
          return {kind:"trial_error",score:null};
        }
      });
      ev.checkMaster();
      process.stdout.write(JSON.stringify({master:ev.master,revision,code,results})+"\n");
    } catch {
      process.stdout.write(JSON.stringify({fatal:"context_error"})+"\n");
      lines.close();
      process.exitCode=1;
    }
  });
}
