"use strict";
// One deterministic continuation per line, with the existing public-view CPU.
// No model/provider requests, training, or access to a real opponent's plans.
const {chooseTeamCpu} = require("./pvpoke_rl_team_native.js");
const {advance} = require("./pvpoke_team_practice_review.js");

function finish(game) {
  for (let i=0;game.observe() && i<1024;i++) advance(game,chooseTeamCpu(game.observe()));
  const {outcome,turns} = game.response().info;
  if (!outcome || outcome==="unsupported") return ["unsupported",null];
  return [outcome,turns];
}

function lineupComparison(spec,master,sessionFactory) {
  if (!spec.reserves.length) return {status:"missing_six"};
  // All 20 triples, each possible lead. The other two remain in roster order.
  // Opening simulations always use fresh HP, no boosts/energy and two shields.
  const fresh = r => [...r.slice(0,9),null,0,[0,0]];
  const pool = [...spec.teams[0],...spec.reserves].map(fresh);
  const opponent = spec.teams[1].map(fresh);
  const lines = [];
  try {
    for (let lead=0;lead<6;lead++) for (let b=0;b<6;b++) for (let c=b+1;c<6;c++) {
      if (lead===b || lead===c) continue;
      const order = [lead,b,c];
      const teams = [order.map(i=>pool[i]),opponent];
      const game = sessionFactory({teams,shields:[2,2]},master)([],0);
      lines.push([order,...finish(game)]);
    }
  } catch {
    // A bad reserve cannot turn a partial set of comparisons into a ranking.
    return {status:"invalid_team"};
  }
  return {status:"ok",pool:pool.map(r=>r[0]),opponent:opponent.map(r=>r[0]),lines};
}

function compare({chosen, make, consult, spec, master, sessionFactory, simulate, playerView}) {
  const state = playerView(chosen.game);
  if (!state) return {status:"finished"};
  const actions = chosen.actions;
  let previous = null;
  if (actions.length) {
    const prefix = actions.slice(0,-1), pair = actions.at(-1);
    const before = playerView(make(prefix,chosen.seed));
    // Preserve the simultaneous opponent action for this decision. Later
    // decisions are recomputed from each side's legal public observations.
    const lines = before.legal.map(a=>{
      const game = make(prefix,chosen.seed);
      game.step([a,pair[1]]);
      return [a,...finish(game)];
    });
    previous = {point:chosen.trace.at(-2).point, pair, before, lines};
  }
  const lines = state.legal.map(a=>{
    const game = make(actions,chosen.seed);
    advance(game,a);
    return [a,...finish(game)];
  });
  let trial = null;
  if (consult.actions.length) {
    const result = simulate(chosen,make,{actions:consult.actions,finish:consult.finish});
    if (result.status!=="ok" || result.outcome!==consult.outcome || result.turns!==consult.turns) {
      return {status:"stale"};
    }
    trial = {actions:consult.actions,finish:consult.finish,outcome:result.outcome,turns:result.turns};
  }
  return {status:"ok",state,previous,lines,trial,
    selection:lineupComparison(spec,master,sessionFactory)};
}

module.exports = {compare};
