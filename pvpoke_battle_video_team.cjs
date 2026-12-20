"use strict";
// Replay the native decision prefix. Reconstructing only the visible HP would
// lose queued fast moves, shield prompts, CMP order and the switch clock.
const fs = require("node:fs");
const crypto = require("node:crypto");
const {createTeamSession, chooseTeamCpu} = require("./pvpoke_rl_team_native.js");
const {advance} = require("./pvpoke_team_practice_review.js");

const ACTORS = ["self", "opponent"];
const LIMIT = 24;
const hash = value => crypto.createHash("sha256").update(JSON.stringify(value)).digest("hex");

function sessionFactory(team, master) {
  const roster = team.teams.map((entries, side) => entries.map((row, slot) => {
    const [species, fast, charged1, charged2, atk, defense, hp, level2, cp] = row;
    return {species, fast, charged1, charged2, atk, def:defense, hp, level:level2/2, cp,
      combatant_id:ACTORS[side]+slot, roster_clause_id:species};
  }));
  const handoff = {schema:"rl-private-3v3-handoff-v1", ruleset_id:"cp1500-lv50-v1",
    own_team:roster[0], opponent_team:roster[1]};
  const initial = team.teams.map(entries => entries.map(row =>
    ({hp_points:row[9], energy_points:row[10], buffs:row[11]})));
  return (prefix, seed) => {
    const game = createTeamSession(handoff, {gamemasterPath:master, initial, shields:team.shields, seed});
    for (const pair of prefix) game.step(pair);
    return game;
  };
}

function hpMatches(point, state) {
  return state.sides.every((side, index) => {
    const active = side.team[side.active_slot], visible = point[3+index];
    return visible === null || Math.abs(1000*active.hp-visible*active.max_hp) <= 30*active.max_hp;
  });
}

// Between two decisions a recorded HP bar may still be animating. Bound it
// by the HP values actually reachable at the two sides of this step.
function withinStep(point, before, after) {
  return before.sides.every((side,i)=>{
    const value = point[3+i];
    if (value===null) return true;
    const next = after.sides[i];
    const hp = s=>1000*s.team[s.active_slot].hp/s.team[s.active_slot].max_hp;
    const a = hp(side), b = hp(next);
    if (side.active_slot!==next.active_slot) return Math.min(Math.abs(a-value),Math.abs(b-value))<=30;
    return value>=Math.min(a,b)-30 && value<=Math.max(a,b)+30;
  });
}

function eventMatches([, who, kind], pair, before, after, events, queued) {
  const side = ACTORS.indexOf(who);
  const hit = events.some(e => e.actor === side && e.kind === "fast");
  switch (kind) {
    case "fast_start": return pair[side] === "fast";
    case "fast_hit": return hit;
    case "fast_cancel": {
      const prior = queued.some(q => q.actor === who) || pair[side] === "fast";
      const member = before.sides[side].active_slot;
      return prior && !hit && (after.state.sides[side].active_slot !== member ||
        after.state.sides[side].team[member].hp === 0);
    }
    case "switch": return events.some(e => e.kind === "switch" && e.actor === side);
    case "shield": return events.some(e => e.kind === "charged" && e.actor !== side && e.shielded);
    default: return false;
  }
}

function windowMatches(window, trace, after) {
  const [from, , turns, ...sides] = window;
  const start = trace.find(entry => entry.point === from);
  if (!start || !turns) return false;
  const elapsed = after.state.turn - start.turn;
  if (elapsed < turns[0] || elapsed > turns[1]) return false;
  const events = after.events.slice(start.events);
  if (events.some(e => e.kind === "switch")) return false;
  return sides.every(([status, counts, energy, moves], index) => {
    const hits = events.filter(e => e.kind === "fast" && e.actor === index);
    const side = after.state.sides[index];
    const active = side.team[side.active_slot];
    return status !== "contradiction" && counts.includes(hits.length) &&
      hits.every(hit => moves.some(move => move[0] === hit.move_id)) &&
      (!energy || (energy[0] <= active.energy_points && active.energy_points <= energy[1]));
  });
}

// Prune only paths that cannot possibly satisfy the *already selected*
// window. Before its end is selected, never consult later measurements.
function windowPossible(window, trace, after, remaining) {
  const start = trace.find(entry=>entry.point===window[0]);
  if (!start || !window[2]) return false;
  const events = after.events.slice(start.events);
  if (events.some(e=>e.kind==="switch")) return false;
  return window.slice(3).every(([,counts,,moves],side)=>{
    const hits = events.filter(e=>e.kind==="fast" && e.actor===side);
    return counts.some(c=>c>=hits.length && c<=hits.length+remaining) &&
      hits.every(hit=>moves.some(move=>move[0]===hit.move_id));
  });
}

function frame(game, point, replay) {
  const {state,events} = replay;
  return {point, turn:state.turn, events:events.length, elapsed:game.response().info.elapsed_ms,
    phase:game.observe()?.phase ?? "done"};
}

function choices(input, legal) {
  if (input === null) return legal;
  const allowed = Array.isArray(input) ? input : [input];
  return legal.filter(value => allowed.includes(value));
}

function inspectPath(doc, focus, make, seed, draws) {
  const {team, points} = doc;
  if (["gap","excluded"].includes(points[team.start][7])) return {status:"gap",at:team.start};
  if (doc.events.some(([i,who]) => i<=focus && who==="result")) return {status:"finished",at:focus};
  // The native initial state has no running attack, switch timer or elapsed
  // battle clock. A mid-fight checkpoint must be reached by replaying it.
  if (team.start!==0 || doc.events.some(([i])=>i<=team.start)) {
    return {status:"origin_unknown",at:team.start};
  }
  const anchors = new Set([team.start,...team.steps.map(step=>step[0])]);
  if (!anchors.has(focus)) return {status:"stale"};
  for (const [a,b] of doc.windows) {
    if (b>team.start && b<=focus && (!anchors.has(a) || !anchors.has(b))) {
      return {status:"window_conflict",at:b};
    }
  }
  const opening = make([],seed);
  const initial = opening.privateReplay();
  if (initial.result) return {status:"unsupported", at:team.start};
  if (!hpMatches(points[team.start],initial.state)) return {status:"hp_conflict", at:team.start};
  let paths = [{game:opening, actions:[], trace:[frame(opening,team.start,initial)]}];
  let previous = team.start, branches = 0;
  for (const [point, left, right] of team.steps) {
    if (point > focus) break;
    const witnesses = doc.events.filter(([i]) => i > previous && i <= point);
    // The native adapter permits only one resolution of each kind per
    // combatant in a decision. Never reuse that one event for two labels.
    const tags = new Set(witnesses.map(([,who,k])=>who+":"+k));
    if (tags.size!==witnesses.length) return {status:"event_conflict",at:point};
    const gap = points.slice(previous+1,point+1).findIndex(p => ["gap","excluded"].includes(p[7]));
    if (gap >= 0) return {status:"gap",at:previous+1+gap};
    const windows = doc.windows.filter(w => w[0] >= team.start && w[1] === point);
    const pending = doc.windows.find(w=>w[0]<point && point<w[1] && w[1]<=focus);
    const remaining = pending && team.steps.filter(([i])=>i>point && i<=pending[1]).length;
    if (windows.some(w => !w[2] || w.slice(3).some(s => s[0] === "contradiction"))) {
      return {status:"window_conflict",at:point};
    }
    const next = [];
    const reasons = new Set();
    for (const path of paths) {
      const views = ACTORS.map((_,i) => path.game.observe(i));
      if (!views[0]) { reasons.add("finished"); continue; }
      const own = choices(left, views[0].legal_actions);
      const foe = choices(right, views[1].legal_actions);
      const before = path.game.privateReplay().state;
      const queued = path.game.fastTiming();
      const last = path.trace.at(-1);
      if (!own.length || !foe.length) reasons.add("illegal");
      let first = true;
      for (const a of own) for (const b of foe) {
        if (!first && ++branches > 64) return {status:"too_many",at:point};
        const game = first ? path.game : make(path.actions,seed);
        first = false;
        const pair = [a,b];
        const result = game.step(pair);
        if (result.info.outcome === "unsupported") return {status:"unsupported",at:point};
        const after = game.privateReplay();
        if (after.randomness.length > 1 || after.randomness.some(x=>x.kind!=="cmp_tie")) {
          return {status:"random_unknown",at:point};
        }
        draws.cmp ||= !!after.randomness.length;
        const current = frame(game,point,after);
        const events = after.events.slice(last.events);
        const delta = points[point][2]-points[previous][2];
        // A charge animation or forced replacement is an explicitly timed anchor.
        // Never invent a number of ordinary turns from a long video interval.
        const charged = events.filter(e=>e.kind==="charged").length;
        const ordinary = last.phase==="turn" && current.phase!=="shield" && !charged;
        const sinceAnnouncement = delta+(last.announcement||0);
        current.drift = ordinary ? (last.drift||0)+delta-500000 : 0;
        if (current.phase==="shield") current.announcement = charged ? 0 : delta;
        if ((ordinary && (Math.abs(delta-500000)>150000 || Math.abs(current.drift)>150000)) ||
            (charged && Math.abs(sinceAnnouncement-charged*10000000)>3000000*charged) ||
            (!charged && !ordinary && delta>15000000)) {
          reasons.add("clock_conflict"); continue;
        }
        if (!hpMatches(points[point],after.state) ||
            !points.slice(previous+1,point).every(p=>withinStep(p,before,after.state))) {
          reasons.add("hp_conflict"); continue;
        }
        if (!witnesses.every(e => eventMatches(e,pair,before,after,events,queued))) {
          reasons.add("event_conflict"); continue;
        }
        if (!windows.every(w => windowMatches(w,path.trace,after)) ||
            (pending && !windowPossible(pending,path.trace,after,remaining))) {
          reasons.add("window_conflict"); continue;
        }
        next.push({game,actions:[...path.actions,pair],trace:[...path.trace,current]});
        if (next.length > LIMIT) return {status:"too_many",at:point};
      }
    }
    if (!next.length) return {status:reasons.size === 1 ? [...reasons][0] : "conflict",at:point};
    previous = point;
    paths = next;
  }
  return {status:"ok", paths};
}

function playerView(game) {
  const view = game.observe();
  if (!view) return null;
  return {turn:view.turn, elapsed:view.elapsed_ms, phase:view.phase,
    active:view.own.active_slot, switch_ms:view.own.switch_timer_ms, shields:view.own.shields,
    own:view.own.team.map(m => ({species:m.species,hp:m.hp,max_hp:m.max_hp,energy:m.energy_points,
      buffs:m.buffs,cooldown:m.cooldown_ms,fast:m.fast_move,charged:m.charged_moves.map(c=>c.move_id)})),
    opponent:view.opponent.active_species, opponent_shields:view.opponent.shields,
    opponent_hp_bucket:view.opponent.revealed.find(m=>m.species===view.opponent.active_species)?.hp_bucket_5pct,
    queued:game.fastTiming(), legal:view.legal_actions};
}

function simulate(path, make, input) {
  const game = make(path.actions,path.seed);
  const start = playerView(game);
  if (!start) return {status:"finished"};
  const steps = [];
  for (const action of input.actions) {
    const view = game.observe();
    if (!view?.legal_actions.includes(action)) return {status:"illegal"};
    const previous = view.recent_events.at(-1)?.seq ?? 0;
    const result = advance(game,action);
    if (result.info.outcome === "unsupported") return {status:"unsupported"};
    const events = game.privateReplay().events.slice(previous).map(event =>
      [event.turn, ACTORS[event.actor], event.kind, event.move_id ?? event.species, !!event.shielded]);
    steps.push({turn:view.turn,phase:view.phase,action,events});
  }
  const state = playerView(game);
  if (input.finish) {
    for (let i=0;game.observe() && i<1024;i++) advance(game,chooseTeamCpu(game.observe()));
  }
  const terminal = game.response();
  if (terminal.info.outcome === "unsupported" || (input.finish && terminal.observation)) {
    return {status:"unsupported"};
  }
  return {status:"ok",start,state,steps, outcome:terminal.info.outcome,
    turns:terminal.info.turns,elapsed:terminal.info.elapsed_ms};
}

function run({doc, master, focus, candidate, actions, finish, scope="", consult}) {
  const make = sessionFactory(doc.team,master);
  const answers = new Map();
  let problem;
  // Opposite initial CMP orders are explored. Multiple independent hidden draws
  // cannot be exhausted by two runs, so stop instead of selecting one outcome.
  for (const seed of [0,1]) {
    const draws = {cmp:false};
    const result = inspectPath(doc,focus,make,seed,draws);
    if (result.status !== "ok") {
      if (!draws.cmp || ["too_many","gap","unsupported","random_unknown"].includes(result.status)) return result;
      problem = result;
      continue;
    }
    for (const path of result.paths) {
      const replay = path.game.privateReplay();
      const id = hash([scope,doc.asset,focus,path.actions,replay.events,replay.state]);
      if (!answers.has(id)) answers.set(id,{...path,seed,id});
    }
    if (!draws.cmp) break;
  }
  if (!answers.size) return problem;
  const paths = [...answers.values()];
  if (paths.length>LIMIT) return {status:"too_many",at:focus};
  const options = paths.map(path => {
    const {state,events,randomness} = path.game.privateReplay();
    const sides = state.sides.map(side=>({
      active:side.active_slot,shields:side.shields,switch_ms:side.switch_timer_ms,
      team:side.team.map(m=>[m.species,m.hp,m.max_hp,m.energy_points,m.cooldown_ms,...m.buffs])}));
    const trace=path.trace.map(f=>[f.point,f.turn,f.phase,f.elapsed]);
    const cmp = events.find(e=>e.kind==="charge_announced" && randomness.some(draw=>draw.turn===e.turn));
    return {id:path.id,turn:state.turn,phase:path.trace.at(-1).phase, sides, trace,
      initial:playerView(path.game),
      first_cmp:cmp?ACTORS[cmp.actor]:null,
      actions:path.actions, hits:ACTORS.map((_,i)=>events.filter(e=>e.kind==="fast"&&e.actor===i).length),
      queued:path.game.fastTiming()};
  });
  if (candidate===null) return {status:"ok",options};
  const chosen = answers.get(candidate);
  if (!chosen) return {status:"stale"};
  if (consult) {
    return require("./pvpoke_battle_video_consult.cjs").compare({
      chosen, make, consult, spec:doc.team, master, sessionFactory, simulate, playerView,
    });
  }
  return simulate(chosen,make,{actions,finish});
}

if (require.main === module) {
  try {
    const request = JSON.parse(fs.readFileSync(0,"utf8"));
    process.stdout.write(JSON.stringify(run(request)));
  } catch {
    process.stdout.write(JSON.stringify({status:"invalid_team"}));
  }
}
module.exports = {run};
