"use strict";

// Follow-up only: confirms an observed catch across exactly three sequential
// native public views. Does not choose actions or infer counterfactual benefit.
const token = value => typeof value === "string" && /^[A-Za-z0-9_:-]{1,100}$/.test(value);
const int = (n,lo,hi) => Number.isSafeInteger(n) && n>=lo && n<=hi;
const same = (a,b) => JSON.stringify(a)===JSON.stringify(b);

function snapshot(view, limits) {
  if (!view || !["turn","shield"].includes(view.phase) || !int(view.turn,1,limits.maxTurn) ||
      !int(view.elapsed_ms,0,limits.maxElapsedMs) || !token(view.opponent?.active_species) ||
      !Array.isArray(view.legal_actions) || view.legal_actions.length>32 ||
      view.legal_actions.some(action=>!token(action)) ||
      !Array.isArray(view.own?.team) || view.own.team.length!==3 ||
      !int(view.own.active_slot,0,2) || !int(view.own.shields,0,2) ||
      !int(view.own.switch_timer_ms,0,45000) || !Array.isArray(view.recent_events) ||
      view.recent_events.length>128) return null;
  const team=view.own.team.map(row=>[row?.combatant_id,row?.species,row?.hp,row?.max_hp]);
  if (team.some(([id,species,hp,max])=>!token(id)||!token(species)||!int(max,1,2000)||!int(hp,0,max)) ||
       new Set(team.map(row=>row[0])).size!==3 || new Set(team.map(row=>row[1])).size!==3) return null;
  const events=view.recent_events.map(event=>event && ({
    seq:event.seq, turn:event.turn, kind:event.kind, actor:event.actor,
    species:event.species, previous_species:event.previous_species,
    forced:event.forced, move_id:event.move_id, shielded:event.shielded,
  }));
  if (events.some((event,i)=>!event||!int(event.seq,1,10000)||
    (i>0&&event.seq!==events[i-1].seq+1))) return null;
  return {phase:view.phase, turn:view.turn, elapsed:view.elapsed_ms, foe:view.opponent.active_species,
    own:{slot:view.own.active_slot,shields:view.own.shields,clock:view.own.switch_timer_ms,team},
    legal:view.legal_actions.slice(),events};
}
const identities = v => v.own.team.map(([id,species,,max])=>[id,species,max]);
const hp = view => view.own.team.map(([, ,n])=>n);
function fresh(before,after) {
  const anchor=before.events.at(-1);
  if (!anchor) return after.events[0]?.seq===1 ? after.events : [];
  const i=after.events.findIndex(event=>event.seq===anchor.seq);
  return i>=0&&same(anchor,after.events[i]) ? after.events.slice(i+1) : [];
}
const enemy = (event,view) => event.actor==="opponent" && event.species===view.foe && event.turn===view.turn;
function arm(opening,prompt,action) {
  if (!opening || !prompt || opening.phase!=="turn" || prompt.phase!=="shield" ||
      typeof action!=="string" || !/^switch_[0-2]$/.test(action) || !opening.legal.includes(action) ||
      !prompt.legal.includes("shield_no") || prompt.turn!==opening.turn || prompt.foe!==opening.foe ||
      prompt.elapsed<opening.elapsed || opening.own.clock!==0 || prompt.own.clock<=0 ||
      opening.own.shields!==prompt.own.shields || !same(identities(opening),identities(prompt)) ||
      !same(hp(opening),hp(prompt))) return null;
  const target=Number(action.at(-1)), old=opening.own.slot;
  if (target===old || target!==prompt.own.slot || opening.own.team[old][2]<=0 ||
      prompt.own.team[target][2]<=0) return null;
  const events=fresh(opening,prompt);
  if (events.length!==2) return null;
  const [swap,announce]=events;
  if (swap.kind!=="switch" || swap.actor!=="self" || swap.turn!==opening.turn || swap.forced!==false ||
      swap.previous_species!==opening.own.team[old][1] || swap.species!==prompt.own.team[target][1] ||
      announce.kind!=="charge_announced" || !enemy(announce,opening)) return null;
  return {prompt,target};
}
function resolve(state,prior,final,action) {
  const {prompt,target}=state;
  if (action!=="shield_no" || !prior || !final || !same(prior,prompt) ||
      final.phase!=="turn" || final.turn!==prompt.turn+1 || final.foe!==prompt.foe ||
      final.elapsed<=prompt.elapsed || final.own.slot!==target ||
      final.own.shields!==prompt.own.shields || final.own.clock<=0 || final.own.clock>=prompt.own.clock ||
      !same(identities(prompt),identities(final))) return null;
  const events=fresh(prompt,final), hit=events[0];
  if (events.length!==1 || hit.kind!=="charged" || !enemy(hit,prompt) ||
      hit.shielded!==false || !token(hit.move_id)) return null;
  const diffs=hp(prompt).map((before,i)=>before-hp(final)[i]);
  if (diffs[target]<=0 || diffs.some((loss,i)=>i!==target&&loss!==0)) return null;
  return {kind:"observed_switch_catch",turn:hit.turn,seq:hit.seq,target:final.own.team[target][1],
    move:hit.move_id,own_hp_lost:diffs[target]};
}

function createSwitchCatchObserver(limits = {maxTurn:501, maxElapsedMs:240000}) {
  let pending=null;
  return Object.freeze({
    reset() { pending=null; },
    observe(previous,current,action) {
      // A pending prompt is valid for its single matching transition only.
      // Never carry an abandoned one into a later charge/restart.
      const state=pending;pending=null;
      const from=snapshot(previous,limits),to=snapshot(current,limits);
      if (state) return resolve(state,from,to,action);
      pending=arm(from,to,action);
      return null;
    }
  });
}
module.exports={createSwitchCatchObserver};
