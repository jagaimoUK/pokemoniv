"use strict";
// Trusted hypothetical replay only; policy never receives private audit state.
const fs = require("node:fs");
const crypto = require("node:crypto");
const {createTeamSession} = require("./pvpoke_party_native.js");
const {createPartyCpu, PARTY_CPU_VERSION} = require("./pvpoke_party_cpu.js");
const MAX_DECISIONS = 2000, MAX_BYTES = 4 * 1024 * 1024;

const {intentAction} = require("./pvpoke_party_continuity.js");
const INTENTS = ["standard", "hold", "save_shield", "stay", "catch", "sacrifice", "farm"];
const WIN = "self_ko_win", LOSS = "opponent_ko_win", DRAW = "simultaneous_ko";

function verifyEnding(outcome, state) {
  const alive = state.sides.map(side => side.team.some(m => m.hp > 0));
  if ([WIN, LOSS, DRAW].includes(outcome) &&
      (alive[0] !== (outcome === WIN) || alive[1] !== (outcome === LOSS))) throw Error("Contradictory ending");
}

// The comparison never feeds the private replay back to the chooser. For a
// deviation we replay from the start and check the exact public decision again.
function simulate(input, plan, record, exploreSide = -1, after = 0, prior = null) {
  const {gamemasterPath, seed, handoff} = input;
  const session = createTeamSession(handoff, {gamemasterPath, seed, practiceCramorant:true});
  const cpus = [createPartyCpu(), createPartyCpu()];
  const used = [false,false], changes = [], options = [], path = [], frames = [];
  const observations = [];
  let visible = !prior;
  let result = session.response(), cursor = 0, size = 0, step = 0, applied = 0;
  if (record) {
    const initial = session.privateReplay().initial;
    frames.push({turn:initial.turn, elapsed_ms:0, step:0, phase:"initial", state:initial, events:[]});
    size = Buffer.byteLength(JSON.stringify(frames[0]));
  }
  while (result.observation && step < MAX_DECISIONS) {
    const views = [session.observe(0), session.observe(1)];
    step++;
    if (exploreSide >= 0 && step > after) {
      // Delay a reply until this player can distinguish the changed history.
      // An unobservable wait, hidden bench or opponent input is not a signal.
      observations[step] = JSON.stringify(views[exploreSide]);
      const priorView = prior?.observations?.[step];
      if (priorView !== undefined && priorView !== observations[step]) visible = true;
      // Continued play is observable after a verified KO ended the parent.
      // A missing observation or a truncated parent is insufficient.
      if (prior?.endedAt !== undefined && step > prior.endedAt) visible = true;
    }
    const actions = [];
    for (const [i, view] of views.entries()) {
      const standard = cpus[i](view);
      const normal = intentAction(view, plan.intents[i], used[i], standard);
      const change = plan.edits.find(c => c.side === i && c.step === step);
      if (change) {
        // An inapplicable edit invalidates only this hypothetical line.
        if (change.before !== normal || change.turn !== view.turn || !view.legal_actions.includes(change.action)) return null;
        applied++;
      }
      const choice = change ? change.action : normal;
      if (!view.legal_actions.includes(choice)) throw Error("Illegal policy action");
      if (i === exploreSide && visible && step > after && view.opponent.active_species) {
        for (const action of view.legal_actions) if (action !== normal)
          options.push({side:i, step, turn:view.turn, before:normal, action});
      }
      if (choice !== standard || change) {
        const actor = view.own.team[view.own.active_slot];
        changes.push({side:i, step, turn:view.turn, before:change ? normal : standard, action:choice,
          actor:actor.species, target:view.opponent.active_species, legal:view.legal_actions,
          hp:actor.hp, energy:actor.energy_points, shields:view.own.shields});
      }
      if (normal !== standard) used[i] = true;
      actions.push(choice);
    }
    path.push(actions.join("/"));
    result = session.step(actions);
    if (!record) continue;
    const audit = session.privateReplay(), events = audit.events.slice(cursor);
    if (!events.every((e,i) => e.seq === cursor+i+1)) throw Error("Missing replay events");
    cursor += events.length;
    const frame = {turn:audit.state.turn, elapsed_ms:result.info.elapsed_ms, step,
      phase:views[0].phase, state:audit.state, events};
    if (frame.turn < frames.at(-1).turn || frame.elapsed_ms < frames.at(-1).elapsed_ms) throw Error("Replay clock");
    size += Buffer.byteLength(JSON.stringify(frame))+1;
    if (size > MAX_BYTES-4096) return {frames, outcome:"output_limit", changes, options:[]};
    frames.push(frame);
  }
  // An earlier KO must not be credited to a decision that was never made.
  if (applied !== plan.edits.length) return null;
  const outcome = result.observation ? "decision_limit" : result.info.outcome;
  verifyEnding(outcome, record ? frames.at(-1).state : session.privateReplay().state);
  const signature = crypto.createHash("sha256").update(path.join(",")).digest("hex");
  const endedAt = result.terminated && [WIN, LOSS, DRAW].includes(outcome) ? step : undefined;
  return {frames, outcome, signature, changes, options, observations, endedAt};
}

function tally(expected) {
  const seen = new Set();
  const counts = {expected, tested:0, wins:0, losses:0, draws:0, unresolved:0, unique:0};
  return {counts, add({outcome,signature}) {
    counts.tested++;
    counts[outcome === WIN ? "wins" : outcome === LOSS ? "losses" : outcome === DRAW ? "draws" : "unresolved"]++;
    if (signature) seen.add(signature);
    counts.unique = seen.size;
  }};
}

// Directly compare own policies against the same seven opponent policies.
// The one-decision probes below are counterfactuals, not a clairvoyant AI.
function compare(input, base, started) {
  const profile = [], branches = [], probes = [];
  const total = tally(INTENTS.length ** 2);
  const comparison = {profile, branches, probes, total:total.counts, limited:false, elapsed_ms:0};
  const deadline = started + 9500;
  const available = () => performance.now() < deadline;
  const standard = {intents:["standard","standard"], edits:[]};
  let winning = null, winningScore = -1;
  for (const mine of INTENTS) {
    const group = tally(INTENTS.length);
    let first;
    for (const other of INTENTS) {
      if (!available()) { comparison.limited = true; break; }
      const plan = {intents:[mine,other], edits:[]};
      const trial = mine === "standard" && other === "standard" ? base : simulate(input, plan, false);
      group.add(trial);
      total.add(trial);
      if (other === "standard") first = trial;
    }
    profile.push({intent:mine, ...group.counts});
    // Prefer a distinct win against standard, then the most wins on the common grid.
    if (first?.outcome === WIN && first.signature !== base.signature &&
        group.counts.tested === INTENTS.length && group.counts.wins > winningScore) {
      winning = {intents:[mine,"standard"], edits:[]};
      winningScore = group.counts.wins;
    }
    if (comparison.limited) break;
  }

  let bytes = Buffer.byteLength(JSON.stringify(base.frames));
  function keep(plan, kind, trial, split) {
    const replay = simulate(input, plan, true);
    if (!replay || replay.outcome === "output_limit" || (trial && replay.signature !== trial.signature)) {
      comparison.limited = true;
      return false;
    }
    const change = split ? replay.changes.find(c=>c.step===split.step && c.side===split.side) : replay.changes[0];
    if (!change) { comparison.limited = true; return false; }
    const extra = Buffer.byteLength(JSON.stringify(replay.frames));
    if (bytes + extra > MAX_BYTES - 65536) { comparison.limited = true; return false; }
    bytes += extra;
    branches.push({kind, intent:plan.intents[0], change, outcome:replay.outcome, frames:replay.frames});
    return true;
  }
  function probe(plan, side, kind) {
    // A grid win changes one decision via its intent, with no explicit edit.
    // Compare that first reply to standard. Later replies remove only the last edit.
    const last = plan.edits.at(-1);
    const after = last?.step ?? branches.at(-1)?.change.step ?? 0;
    const parent = last ? {...plan, edits:plan.edits.slice(0,-1)} : standard;
    const prior = after ? simulate(input, parent, false, side, after) : null;
    if (after && !prior) { comparison.limited = true; return null; }
    const source = simulate(input, plan, false, side, after, prior);
    if (!source) { comparison.limited = true; return null; }
    const group = tally(source.options.length);
    probes.push({kind, counts:group.counts});
    let picked = null;
    for (const edit of source.options) {
      if (!available() || group.counts.tested >= 160) { comparison.limited = true; break; }
      const candidate = {...plan, edits:[...plan.edits,edit]};
      const trial = simulate(input, candidate, false);
      group.add(trial ?? {outcome:"branch_mismatch"});
      if (!trial) continue;
      // Prefer an explicit decision over changing a cooldown wait on the same turn.
      if (trial.outcome === (side ? LOSS : WIN) &&
          (!picked || picked.edit.before === "wait" && edit.before !== "wait")) picked = {candidate,trial,edit};
    }
    if (!picked || !keep(picked.candidate, kind, picked.trial, picked.edit)) return null;
    return picked.candidate;
  }
  if (winning && available()) {
    if (!keep(winning,"alternative")) winning = null;
  } else {
    winning = available() ? probe(standard,0,"alternative") : null;
  }
  if (!winning && base.outcome === WIN) winning = standard;
  if (winning && available()) {
    const counter = probe(winning,1,"counter");
    if (counter && available()) {
      // A reply starts strictly after the opponent's changed decision.
      const answer = probe(counter,0,"answer");
      if (answer && available()) probe(answer,1,"recounter");
    }
  }
  comparison.limited ||= !available();
  comparison.elapsed_ms = Math.round(performance.now() - started);
  return comparison;
}

function run(input) {
  const {gamemasterPath, expectedSha256} = input;
  if (fs.statSync(gamemasterPath).size > 5 * 1024 * 1024 ||
      crypto.createHash("sha256").update(fs.readFileSync(gamemasterPath)).digest("hex") !== expectedSha256)
    throw Error("Game data mismatch");
  const started = performance.now();
  const base = simulate(input, {intents:["standard","standard"], edits:[]}, true);
  const result = {frames:base.frames, outcome:base.outcome, policy:PARTY_CPU_VERSION};
  if (input.fixed) result.comparison = compare(input, base, started);
  return result;
}

if (require.main === module) {
  try {
    const text = fs.readFileSync(0, "utf8");
    if (Buffer.byteLength(text) > 20000) throw Error("Input limit");
    process.stdout.write(JSON.stringify(run(JSON.parse(text))));
  } catch (_) {
    process.exitCode = 1; // no traces/rosters/internal paths in logs
  }
}
module.exports = {run, simulate};
