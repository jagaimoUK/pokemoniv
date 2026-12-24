"use strict";
// Bounded offline worker; never returns private replay or accesses saved data.
const fs = require("node:fs");
const crypto = require("node:crypto");
const {createTeamSession, chooseTeamCpu} = require("./pvpoke_rl_team_native.js");
const {createSwitchCatchObserver} = require("./pvpoke_switch_catch_observer.js");
const RULESET = "cp1500-lv50-v1";
const STANDARD_POLICY = "native-standard-both-v1";
const HOLD_POLICY = "native-self-hold-first-charge-once-v1";
const BYTE_LIMIT = 5 * 1024 * 1024;
const MAX_DECISIONS = 300;
const MAX_MS = 12000;
const KO = new Set(["self_ko_win", "opponent_ko_win", "simultaneous_ko"]);
const KEY = /^[a-zA-Z0-9_-]{1,48}$/;
const int = (v, lo, hi) => Number.isSafeInteger(v) && v >= lo && v <= hi;
const fail = reason => { throw new ContinuityError(reason); };
class ContinuityError extends Error {
  constructor(reason) { super(reason); this.reason = reason; }
}

function boundedRows(rows, lo, hi) {
  if (!Array.isArray(rows) || rows.length < lo || rows.length > hi)
    throw new RangeError("Unexpected candidate count");
  const ids = new Set();
  return rows.map(({id, roster}) => {
    if (typeof id !== "string" || !KEY.test(id) || ids.has(id) ||
        !Array.isArray(roster) || roster.length !== 3 ||
        new Set(roster.map(row => row.combatant_id)).size !== 3 ||
        new Set(roster.map(row => row.roster_clause_id)).size !== 3)
      throw new TypeError("Invalid prepared trio");
    ids.add(id);
    // Native start revalidates the complete existing prepared card contract.
    return {id, roster: structuredClone(roster)};
  });
}

function side(view) {
  const {team, active_slot: active, shields, switch_timer_ms: clock} = view;
  if (!Array.isArray(team) || team.length !== 3 || !int(active, 0, 2) ||
      !int(shields, 0, 2) || !int(clock, 0, 45000)) fail("invalid_resource_snapshot");
  return {active_slot: active, shields, switch_clock_ms: clock, slots: team.map(member => {
    const {species, hp, max_hp, energy_points: energy, buffs, cooldown_ms: cooldown} = member;
    if (typeof species !== "string" || !int(max_hp, 1, 2000) || !int(hp, 0, max_hp) ||
        !int(energy, 0, 100) || !Array.isArray(buffs) || buffs.length !== 2 ||
        buffs.some(x => !int(x, -4, 4)) || !int(cooldown, 0, 5000))
      fail("invalid_resource_snapshot");
    return {species, hp, max_hp, energy, buffs: buffs.slice(), cooldown_ms: cooldown};
  })};
}

function visible(view, roster, limits) {
  if (!view || !int(view.turn, 0, limits.maxTurn) || !int(view.elapsed_ms, 0, limits.maxElapsedMs) ||
      view.ruleset_id !== RULESET || view.own.team.length !== 3 ||
      view.own.team.some((row, i) => row.combatant_id !== roster[i].combatant_id ||
        row.species !== roster[i].species) || !int(view.opponent.shields, 0, 2))
    fail("invalid_public_snapshot");
  const active = view.opponent.revealed.find(r => r.species === view.opponent.active_species);
  if (!active || !int(active.hp_bucket_5pct, 0, 20) || typeof active.fainted !== "boolean")
    fail("invalid_public_snapshot");
  return {turn: view.turn, elapsed_ms: view.elapsed_ms, own: side(view.own),
    opponent: {species: active.species, hp_bucket_5pct: active.hp_bucket_5pct,
      fainted: active.fainted, shields: view.opponent.shields}};
}

const seq = event => Number.isSafeInteger(event?.seq) ? event.seq : fail("missing_public_event");
function freshEvents(available, since) {
  const found = available.filter(event => seq(event) > since);
  if (found.some((event, i) => seq(event) !== since + i + 1)) fail("missing_public_event");
  return found;
}
const actors = new Map([[0, "self"], [1, "opponent"], ["self", "self"], ["opponent", "opponent"]]);
const publicEvent = event => ({seq: seq(event), turn: event.turn, side: actors.get(event.actor),
  species: event.species, ...(event.move_id ? {move: event.move_id} : {})});
const active = s => s.own.slots[s.own.active_slot];

function traceEvidence(evidence, before, after, events, action, legal) {
  const current = active(after), ownBefore = active(before);
  const sameOwn = before.own.active_slot === after.own.active_slot;
  for (const e of events) {
    if (e.kind !== "charged") continue;
    if (e.shielded === false) evidence.first_unshielded_charge ??= publicEvent(e);
    const loss = e.actor === "self" ? before.opponent.shields - after.opponent.shields :
      before.own.shields - after.own.shields;
    if (e.shielded === true && loss === 1 &&
        events.filter(x => x.kind === "charged" && x.actor === e.actor && x.shielded === true).length === 1)
      evidence.shield_trade ??= publicEvent(e);
  }
  if (!sameOwn) {
    const replacement = events.find(e => e.kind === "switch" && e.actor === "self" &&
      e.forced === true && e.previous_species === ownBefore.species && e.species === current.species);
    if (replacement && evidence.pending_let_faint === ownBefore.species)
      evidence.let_faint_then_replace ??= publicEvent(replacement);
  }
  const foeFaint = events.find(e => e.kind === "faint" && e.actor === "opponent" &&
    e.species === before.opponent.species);
  if (foeFaint && sameOwn && before.opponent.hp_bucket_5pct <= 4 && current.hp > 0 &&
      current.energy > ownBefore.energy && !events.some(e => e.kind === "switch" && e.actor === "opponent") &&
      !events.some(e => e.kind === "charged" && e.actor === "self")) {
    // A normal hit resolves on the decision turn; Native appends the
    // corresponding faint at the post-decision turn. Both must come from
    // this single observation transition, never from adjacent observations.
    const fast = events.find(e => e.seq < foeFaint.seq &&
      (e.turn === before.turn || e.turn === after.turn) && foeFaint.turn === after.turn &&
      e.kind === "fast" && e.actor === "self" && e.species === current.species);
    if (fast) evidence.farm_down_finish ??= {...publicEvent(fast), target: foeFaint.species,
      retained_energy: current.energy, faint_turn:foeFaint.turn};
  }
  if (action === "wait" && legal.some(move => move.startsWith("switch_")) &&
      events.some(e => e.kind === "faint" && e.actor === "self" && e.species === ownBefore.species))
    evidence.pending_let_faint = ownBefore.species;
}

function terminal(team, result, expectedSha, own) {
  // Only the terminal own snapshot and the preexisting public KO result leave
  // this scope. The authoritative native trace itself never travels to the caller.
  const proof = team.privateReplay(), native = proof.state;
  if (proof.game_data_sha256 !== expectedSha || proof.ruleset_id !== RULESET ||
      proof.result?.outcome !== result.info.outcome ||
      native.sides[0].team.some((row, i) => row.species !== own[i].species))
    fail("terminal_unverified");
  if (result.truncated || !result.terminated || !KO.has(result.info.outcome)) return null;
  const alive = native.sides.map(s => s.team.some(row => row.hp > 0));
  const expected = alive[0] && !alive[1] ? "self_ko_win" :
    (!alive[0] && alive[1] ? "opponent_ko_win" : (!alive[0] && !alive[1] ? "simultaneous_ko" : null));
  if (expected !== result.info.outcome) fail("terminal_unverified");
  return {status: "completed", outcome: expected, turns: result.info.turns, elapsed_ms: result.info.elapsed_ms,
    own: side(native.sides[0])};
}

// Each policy sees only its own public observation. A policy may change the
// standard action only when the alternative is available in that observation.
const INTENTS = new Set(["standard", "hold", "save_shield", "stay", "catch", "sacrifice", "farm"]);
function intentAction(view, intent, used, standard = chooseTeamCpu(view)) {
  if (used || intent === "standard" || view.phase === "replace") return standard;
  const legal = view.legal_actions, member = view.own.team[view.own.active_slot];
  const target = view.opponent.revealed.find(p => p.species === view.opponent.active_species);
  const fast = legal.includes("fast");
  const charged = standard.startsWith("charge_");
  const swap = legal.filter(a => a.startsWith("switch_")).sort((a,b) =>
    view.own.team[Number(a.slice(7))].species.localeCompare(view.own.team[Number(b.slice(7))].species))[0];
  if (intent === "hold" && charged && fast) return "fast";
  if (intent === "save_shield" && standard === "shield_yes" && legal.includes("shield_no"))
    return "shield_no";
  if (intent === "stay" && standard.startsWith("switch_") && fast) return "fast";
  if (intent === "sacrifice" && member.hp * 3 <= member.max_hp &&
      view.own.team.some((m,i)=>i!==view.own.active_slot && m.hp>0)) {
    // Save the last defender's shield, or take one more fast action instead
    // of switching. A sacrifice is recorded only on a confirmed faint.
    if (standard === "shield_yes" && legal.includes("shield_no")) return "shield_no";
    if (standard.startsWith("switch_") && fast) return "fast";
  }
  if (intent === "farm" && charged && fast && target?.hp_bucket_5pct <= 4 &&
      member.energy_points < 90) return "fast";
  // A public count is only a timing hypothesis. The separate catch observer
  // proves whether a charge was actually received by the replacement.
  if (intent === "catch" && swap && view.phase === "turn" &&
      view.recent_events.filter(e => e.actor === "opponent" && e.kind === "fast" &&
        e.species === view.opponent.active_species).length >= 5) return swap;
  return standard;
}

// Role hypotheses are keyed by combatant, never by the order of reserves.
// Only this side's public observation is available at the decision frontier.
function roleAction(view, [mode, pivot, closer], standard = chooseTeamCpu(view)) {
  if (mode === "standard") return standard;
  const {team, active_slot:slot, shields} = view.own;
  const legal = view.legal_actions, member = team[slot];
  const prefer = mode === "pivot" || mode === "both";
  const preserve = mode === "reserve" || mode === "both";
  const saved = preserve && team.some(p => p.combatant_id === closer && p.hp > 0);
  if (saved && legal.includes("shield_yes")) {
    if (member.combatant_id === closer) return "shield_yes";
    if (shields === 1 && legal.includes("shield_no")) return "shield_no";
  }
  const switches = legal.filter(a => a.startsWith("switch_"));
  const id = a => team[Number(a.slice(7))].combatant_id;
  const target = switches.find(a => id(a) === pivot);
  // At half HP, bank lead energy and pivot if the switch clock allows it.
  if (prefer && target && slot === 0 && member.hp * 2 <= member.max_hp) return target;
  if (!standard.startsWith("switch_")) return standard;
  if (prefer && target) return target;
  if (!saved) return standard;
  if (member.combatant_id === closer && legal.includes("fast")) return "fast";
  const other = switches.filter(a => id(a) !== closer)
    .sort((a,b) => id(a).localeCompare(id(b)));
  if (other.length) return other[0];
  // Do not volunteer the closer if staying is possible. Forced replacement
  // with just one survivor always takes precedence.
  return saved && legal.includes("fast") ? "fast" : standard;
}

// Only confirmed public hits are counted. Gross potential energy is not the
// opponent's stored energy (caps, spending and unknown starting state differ).
function observeHandoff(log, before, now, events, view) {
  for (const hit of events) {
    if (hit.actor !== "opponent" || !["charged","fast"].includes(hit.kind)) continue;
    const m = GameMaster.getInstance().getMoveById(hit.move_id);
    const counter = log.seen.get(hit.species) ?? {hits:0, gross:0, estimate:0};
    if (hit.kind === "fast") {
      counter.hits++;
      if (counter.gross !== null)
        counter.gross = int(m?.energyGain,0,100) ? counter.gross + m.energyGain : null;
      if (counter.estimate !== null)
        counter.estimate = counter.gross === null ? null : Math.min(100,counter.estimate + m.energyGain);
    } else if (counter.estimate !== null) {
      counter.estimate = int(m?.energy,1,counter.estimate) ? counter.estimate - m.energy : null;
    }
    log.seen.set(hit.species, counter);
  }
  const switched = before.own.active_slot !== now.own.active_slot;
  const change = events.find(x=>x.kind==="switch" && x.actor==="self" && x.species===active(now).species);
  if (log.entry && !log.entry.closed) {
    const e = log.entry;
    const hit = events.find(x=>x.actor==="self" && x.kind==="charged" && x.species===e.species);
    if (switched || now.opponent.species!==e.against || now.opponent.fainted || active(now).hp===0 || hit) {
      e.closed = hit ? "charge" : switched ? "switch" : active(now).hp===0 ? "fainted" : now.opponent.fainted ? "opponent_fainted" : "opponent_changed";
      e.turns = (hit?.turn ?? change?.turn ?? now.turn) - e.turn;
      if (hit && int(hit.own_hp_at_charge,0,e.hp)) e.hp_spent = e.hp - hit.own_hp_at_charge;
      else if (!hit && !switched) e.hp_spent = e.hp - active(now).hp;
      if (hit) e.charge = hit.move_id;
    }
  }
  if (switched && change && !log.entry) {
    // Use the incoming reserve *before* the switch. An immediate hit can
    // already have landed by the time the next observation is delivered.
    const incoming=before.own.slots[now.own.active_slot];
    log.entry = {turn:change.turn, species:incoming.species, hp:incoming.hp,
      energy:incoming.energy, against:now.opponent.species, forced:change.forced};
    if (!active(now).hp || now.opponent.fainted) {
      log.entry.closed = active(now).hp ? "opponent_fainted" : "fainted";
      log.entry.hp_spent = incoming.hp-active(now).hp;
      log.entry.turns = 0;
    }
  }
  if (log.checkpoints.length >= 5 || !(switched || events.some(x=>x.kind==="faint" || x.kind==="switch"))) return;
  const mon=active(now), own=view.own.team[now.own.active_slot];
  const gain=GameMaster.getInstance().getMoveById(own.fast_move)?.energyGain;
  const cost=Math.min(...own.charged_moves.map(x=>x.energy_cost));
  const seen=log.seen.get(now.opponent.species);
  log.checkpoints.push({turn:now.turn, species:mon.species, hp:mon.hp, max_hp:mon.max_hp,
    energy:mon.energy, shields:now.own.shields, clock:now.own.switch_clock_ms,
    bench:now.own.slots.filter((p,i)=>i!==now.own.active_slot && p.hp>0)
      .map(({species,hp,energy})=>({species,hp,energy})),
    fast_to_charge:mon.hp && gain>0 && Number.isFinite(cost) ? Math.ceil(Math.max(0,cost-mon.energy)/gain) : null,
    opponent:now.opponent.species, opponent_hp_bucket:now.opponent.hp_bucket_5pct,
    opponent_shields:now.opponent.shields, observed_fast_hits:seen?.hits??0,
    estimated_energy:seen ? seen.estimate : 0, gross_energy:seen ? seen.gross : 0});
}

function runCell(master, sha, seed, own, opponent, deadline, maxDecisions, policy,
                 ownIntent = policy === HOLD_POLICY ? "hold" : "standard", foeIntent = "standard", construction = false) {
  // Quick practice and role traces use the pinned legacy coordinator.
  const {createTeamSession: start, BATTLE_MS, MAX_TURNS} = construction
    ? require("./pvpoke_party_native.js") : {createTeamSession, BATTLE_MS:240000, MAX_TURNS:500};
  const limits = {maxTurn:MAX_TURNS + 1, maxElapsedMs:BATTLE_MS};
  const team = start({schema:"rl-private-3v3-handoff-v1", ruleset_id:RULESET,
    own_team:own, opponent_team:opponent}, {gamemasterPath:master, seed, practiceCramorant:true, practiceSwipe:true});
  const cpuPolicy = construction ? require("./pvpoke_party_cpu.js").createPartyCpu : () => chooseTeamCpu;
  const ownPolicy = cpuPolicy(), foePolicy = cpuPolicy();
  const handoff = {seen:new Map(), checkpoints:[]};
  const opening = team.observe(0);
  if (!opening) return {status:"uncomputed", reason:team.response().info.outcome === "unsupported" ?
    "unsupported" : "opening_unverified", decisions:0};
  const initial = visible(opening, own, limits), proof = team.privateReplay();
  // Verify that the exact bound inputs were consumed; never use this object
  // as policy input or emit its contents.
  if (proof.game_data_sha256 !== sha || proof.ruleset_id !== RULESET || proof.seed !== seed ||
      JSON.stringify(proof.handoff.own_team) !== JSON.stringify(own) ||
      JSON.stringify(proof.handoff.opponent_team) !== JSON.stringify(opponent) ||
      JSON.stringify(side(proof.initial.sides[0])) !== JSON.stringify(initial.own))
    fail("opening_unverified");
  let view = opening, prior = initial, firstKo = null, firstReplacement = null, firstOwnSwitch = null,
    contributionTarget = null, last = 0, decisions = 0;
  let result = {status:"uncomputed",reason:"decision_budget"}, alternative = null;
  const evidence = {};
  const roles = Array.isArray(ownIntent);
  const changes = [];
  let divergence = null;
  let foeChanged = false;
  // The observer belongs to exactly this cell and cannot consume another
  // candidate, case, or process's pending prompt. Feed only public views.
  const switchCatch = createSwitchCatchObserver(limits);
  for (; decisions < maxDecisions; ) {
    if (performance.now() >= deadline) {result.reason="time_budget";break;}
    const standard = ownPolicy(view);
    const action = roles ? roleAction(view, ownIntent, standard) :
      ownIntent === "standard" ? standard : intentAction(view, ownIntent, alternative, standard);
    const opposing = team.observe(1);
    if (action !== standard) {
      alternative = {turn:view.turn, species:active(prior).species,
        available:standard, chosen:action};
    }
    // The opponent policy uses only its *own* ordinary observation; the
    // selector and returned exercise summary never receive that observation.
    const cpuStandard = foePolicy(opposing);
    const cpu = foeIntent === "standard" ? cpuStandard : intentAction(opposing, foeIntent, foeChanged, cpuStandard);
    if (cpu !== cpuStandard) foeChanged = true;
    if (!view.legal_actions.includes(action) || !opposing.legal_actions.includes(cpu)) fail("illegal_native_action");
    const move = team.step([action,cpu]);decisions++;
    if (roles) {
      // Until the first different action the two policies share this exact state.
      const [mode, pivot, closer] = ownIntent;
      const other = divergence ? action : roleAction(view, mode === "both" ?
        ["both", closer, pivot] : ["both", pivot, closer], standard);
      if (action !== standard || action !== other) {
        const label = a => a.startsWith("switch_") ? view.own.team[Number(a.slice(7))].species : a;
        const step = {turn:view.turn, phase:view.phase, chosen:label(action), before:prior.own,
          after:move.observation ? side(move.observation.own) : side(team.privateReplay().state.sides[0])};
        if (action !== other) divergence = {...step, other:label(other)};
        if (action !== standard) changes.push({...step, standard:label(standard)});
      }
    }
    if (!move.observation) {
      result = terminal(team, move, sha, own) ?? {status:"uncomputed",
        reason:["timeout", "turn_limit"].includes(move.info.outcome) ? move.info.outcome : "unsupported",
        turns:move.info.turns,elapsed_ms:move.info.elapsed_ms};
      break;
    }
    const now = visible(move.observation, own, limits);
    if (now.turn < prior.turn || now.turn > prior.turn + 1 || now.elapsed_ms < prior.elapsed_ms)
      fail("inconsistent_timeline");
    const events = freshEvents(move.observation.recent_events, last);
    traceEvidence(evidence, prior, now, events, action, view.legal_actions);
    if (construction) {
      observeHandoff(handoff, prior, now, events, move.observation);
      if (ownIntent==="sacrifice" && action!==standard &&
          events.some(e=>e.kind==="faint" && e.actor==="self" && e.species===active(prior).species))
        evidence.pending_let_faint = active(prior).species;
    }
    const caught = switchCatch.observe(view, move.observation, action);
    if (caught)
      evidence.switch_catch ??= {seq:caught.seq,turn:caught.turn,side:"opponent",
        species:view.opponent.active_species,move:caught.move,into:caught.target};
    if (contributionTarget && !evidence.post_replacement_hp_drop) {
      const target = contributionTarget;
      if (prior.opponent.species !== target.opponent || now.opponent.species !== target.opponent ||
          active(prior).species !== target.own || active(now).species !== target.own ||
          events.some(event => event.kind === "switch")) {
        contributionTarget = null;
      } else if (prior.opponent.hp_bucket_5pct > now.opponent.hp_bucket_5pct) {
        const strikes = events.filter(event => event.actor === "self" &&
          (event.kind === "fast" || (event.kind === "charged" && event.shielded === false)));
        // Only attribute a public decrease when a single own confirmed hit
        // resolved into the same visible target, without a passive or switch.
        // Bucket steps are not exact damage or a percentage-point lower bound.
        if (strikes.length === 1 && strikes[0].species === target.own &&
            !events.some(event => event.kind === "passive"))
          evidence.post_replacement_hp_drop = {...publicEvent(strikes[0]),target:target.opponent,
            target_kind:target.kind,bucket_before:prior.opponent.hp_bucket_5pct,
            bucket_after:now.opponent.hp_bucket_5pct};
      }
    }
    if (!firstOwnSwitch) {
      const change = events.find(event => event.kind === "switch" && event.forced === false &&
        event.actor === "self" && event.previous_species === active(prior).species &&
        event.species === active(now).species && now.own.active_slot !== prior.own.active_slot);
      if (change) firstOwnSwitch = {event:publicEvent(change),before:prior,after:now};
    }
    const fades = events.filter(event => event.kind === "faint");
    if (!firstKo && fades.length) firstKo = {events:fades.map(publicEvent),before:prior,after:now};
    if (firstKo && !firstReplacement) {
      const change = events.find(event => event.kind === "switch" && event.forced === true &&
        firstKo.events.some(faint => faint.seq < event.seq && faint.species === event.previous_species &&
          faint.side === actors.get(event.actor)));
      if (change) {
        firstReplacement = {event:publicEvent(change),before:prior,after:now};
        if (construction) {
          const seen = handoff.seen.get(now.opponent.species);
          firstReplacement.estimated_energy = seen ? seen.estimate : 0;
        }
        if (!now.opponent.fainted && active(now).hp > 0)
          contributionTarget = {own:active(now).species,opponent:now.opponent.species,
            kind:change.actor === "opponent" ? "next_opponent" : "existing_opponent"};
      }
    }
    if (events.length) last = seq(events.at(-1));
    view = move.observation;prior=now;
  }
  delete evidence.pending_let_faint;
  if (construction) {
    evidence.checkpoints = handoff.checkpoints;
    // No action, hidden move, energy, or private prompt is exported.
    evidence.foe_policy_changed = foeChanged;
    if (handoff.entry) evidence.entry = handoff.entry;
    if (result.reason==="timeout") {
      const own = side(team.privateReplay().state.sides[0]);
      evidence.clock_end = {elapsed_ms:result.elapsed_ms, shields:own.shields,
        clock:own.switch_clock_ms, survivors:own.slots.filter(p=>p.hp>0)
          .map(({species,hp,energy})=>({species,hp,energy}))};
    }
  }
  if (roles) {
    const first = [firstKo,firstOwnSwitch].filter(Boolean).sort((a,b)=>a.after.turn-b.after.turn)[0];
    result.role_trace = {count:changes.length, divergence, changes:changes.slice(0,6),
      opening_end:first?.after.own, final:result.own};
  }
  return {...result, decisions, opening:initial, first_ko:firstKo, first_replacement:firstReplacement,
    first_voluntary_switch:firstOwnSwitch, alternate_action:alternative, evidence};
}

function evaluatePartyContinuity({gamemasterPath, expectedSha256, rulesetId, seed, candidates, cases,
  policy = STANDARD_POLICY, maxDecisions = MAX_DECISIONS, budgetMs = MAX_MS}) {
  const own = boundedRows(candidates, 1, 2), opponents = boundedRows(cases, 1, 2);
  if (![STANDARD_POLICY,HOLD_POLICY].includes(policy) || rulesetId !== RULESET || !int(seed, 0, 0xffffffff) || !int(maxDecisions, 1, MAX_DECISIONS) ||
      !int(budgetMs, 1, MAX_MS) || typeof expectedSha256 !== "string" || !/^[0-9a-f]{64}$/.test(expectedSha256))
    throw new RangeError("Invalid server rehearsal settings");
  const pending = own.flatMap(candidate => opponents.map(opponent => [candidate,opponent]));
  const open = {ruleset_id:RULESET, policy, practice_start:"from_full_health",
    comparison:"fixed_native_scenarios_not_probability"};
  const uncomputed = reason => pending.map(([a,b]) =>
    ({candidate_id:a.id,case_id:b.id,status:"uncomputed",reason,decisions:0}));
  let fd;
  try {
    fd=fs.openSync(gamemasterPath,"r");
    const stat=fs.fstatSync(fd);
    if (!stat.isFile() || stat.size < 1 || stat.size > BYTE_LIMIT) fail("game_data_unverified");
    const data=Buffer.allocUnsafe(stat.size+1);
    let bytes=0;
    while (bytes < data.length) {
      const found=fs.readSync(fd,data,bytes,data.length-bytes,null);
      if (!found) break;
      bytes+=found;
    }
    if (bytes !== stat.size ||
        crypto.createHash("sha256").update(data.subarray(0,bytes)).digest("hex") !== expectedSha256)
      fail("game_data_unverified");
  } catch {return summary(open, uncomputed("game_data_unverified"));}
  finally {if (fd !== undefined) fs.closeSync(fd);}
  // This path comes from a private read-only stage owned/removed by the
  // synchronous parent even when the hard subprocess deadline terminates us.
  // Native must prove the same digest before exposing any trace.
  const deadline = performance.now() + budgetMs;
  const rows = pending.map(([a,b]) => {
    const key = {candidate_id:a.id,case_id:b.id};
    if (performance.now() >= deadline) return {...key,status:"uncomputed",reason:"time_budget",decisions:0};
    try {
      return {...key,...runCell(gamemasterPath,expectedSha256,seed,a.roster,b.roster,deadline,maxDecisions,policy)};
    } catch (error) {
      return {...key,status:"uncomputed",reason:error instanceof ContinuityError ? error.reason : "native_unavailable",
        decisions:0};
    }
  });
  return summary(open,rows);
}
function summary(settings,rows) {
  const completed = rows.filter(row => row.status === "completed").length;
  return {...settings, counts:{requested:rows.length,completed,uncomputed:rows.length-completed},rows};
}

// Server-internal only. The two-candidate Quick endpoint and its limits stay
// unchanged. Roster references are resolved from validated cards in one stage.
function evaluateConstruction({gamemasterPath, expectedSha256, rulesetId, seed, cards, trials,
                               budgetMs = MAX_MS}, onRow = () => {}) {
  if (rulesetId !== RULESET || !int(seed,1,2147483647) || !int(budgetMs, 1, MAX_MS) ||
      !Array.isArray(trials) || !int(trials.length, 1, 192) ||
      !Array.isArray(cards) || !int(cards.length, 1, 64) ||
      fs.statSync(gamemasterPath).size > BYTE_LIMIT ||
      crypto.createHash("sha256").update(fs.readFileSync(gamemasterPath)).digest("hex") !== expectedSha256)
    throw new RangeError("Invalid construction batch");
  const deadline = performance.now() + budgetMs;
  function resolve(indices) {
    if (!Array.isArray(indices) || indices.length !== 3 || !indices.every(i => int(i,0,cards.length-1)))
      throw new TypeError("Invalid selection");
    const roster = indices.map(i => cards[i]);
    return boundedRows([{id:"team",roster}],1,1)[0].roster;
  }
  function evaluateTrial([ours, theirs, self, foe], index) {
    const roles = Array.isArray(self) && self.length === 3 &&
      ["standard","pivot","reserve","both"].includes(self[0]) && self[1] !== self[2] &&
      self.slice(1).every(id => ours.slice(1).some(i => cards[i].combatant_id === id));
    if ((!roles && !INTENTS.has(self)) || !INTENTS.has(foe)) throw new TypeError("Invalid policy");
    if (performance.now() >= deadline) return {index,status:"uncomputed",reason:"time_budget"};
    try {
      const row = runCell(gamemasterPath, expectedSha256, seed, resolve(ours), resolve(theirs),
        deadline, MAX_DECISIONS, STANDARD_POLICY, self, foe, !roles);
      const {opening, ...report} = row;
      return {index,...report};
    } catch (error) {
      return {index,status:"uncomputed",reason:error instanceof ContinuityError ? error.reason : "native_unavailable"};
    }
  }
  return trials.map((trial,index)=>{
    const row=evaluateTrial(trial,index);
    onRow(row);
    return row;
  });
}

if (require.main === module) {
  const stream = process.argv[2] === "--construction-stream";
  const construction = stream || process.argv[2] === "--construction";
  const chunks=[];
  let size=0;
  process.stdin.on("data", part => {
    size+=part.length;
    if (size>(construction ? 131072 : 32768)) {process.exit(2);return;}
    chunks.push(part);
  });
  process.stdin.on("end", () => {
    try {
      const input = JSON.parse(Buffer.concat(chunks).toString("utf8"));
      if (stream) evaluateConstruction(input,row=>process.stdout.write(JSON.stringify(row)+"\n"));
      else process.stdout.write(JSON.stringify(construction ? evaluateConstruction(input) : evaluatePartyContinuity(input)));
    }
    catch {process.exitCode=2;}
  });
}
module.exports={evaluatePartyContinuity, evaluateConstruction, intentAction, roleAction};
