"use strict";
// Trusted hypothetical replay only; policy never receives private audit state.
const fs = require("node:fs");
const crypto = require("node:crypto");
const {createTeamSession} = require("./pvpoke_party_native.js");
const {createPartyCpu, PARTY_CPU_VERSION} = require("./pvpoke_party_cpu.js");
const MAX_DECISIONS = 2000, MAX_BYTES = 4 * 1024 * 1024;

function run(input) {
  const {gamemasterPath, expectedSha256, seed, handoff} = input;
  if (fs.statSync(gamemasterPath).size > 5 * 1024 * 1024 ||
      crypto.createHash("sha256").update(fs.readFileSync(gamemasterPath)).digest("hex") !== expectedSha256) {
    throw Error("Game data mismatch");
  }
  const session = createTeamSession(handoff, {gamemasterPath, seed, practiceCramorant:true});
  const cpus = [createPartyCpu(), createPartyCpu()];
  const initial = session.privateReplay().initial;
  const frames = [{turn:initial.turn, elapsed_ms:0, step:0, phase:"initial", state:initial, events:[]}];
  let result = session.response(), cursor = 0, size = Buffer.byteLength(JSON.stringify(frames[0]));
  while (result.observation && frames.length <= MAX_DECISIONS) {
    const views = [session.observe(0), session.observe(1)];
    const actions = views.map((view,i) => {
      const choice = cpus[i](view);
      if (!view.legal_actions.includes(choice)) throw Error("Illegal policy action");
      return choice;
    });
    result = session.step(actions);
    const audit = session.privateReplay(), events = audit.events.slice(cursor);
    if (!events.every((e,i) => e.seq === cursor+i+1)) throw Error("Missing replay events");
    cursor += events.length;
    const frame = {turn:audit.state.turn, elapsed_ms:result.info.elapsed_ms, step:frames.length,
      phase:views[0].phase, state:audit.state, events};
    if (frame.turn < frames.at(-1).turn || frame.elapsed_ms < frames.at(-1).elapsed_ms) throw Error("Replay clock");
    size += Buffer.byteLength(JSON.stringify(frame))+1;
    if (size > MAX_BYTES-4096) return {frames, outcome:"output_limit", policy:PARTY_CPU_VERSION};
    frames.push(frame);
  }
  const outcome = result.observation ? "decision_limit" : result.info.outcome;
  return {frames, outcome, policy:PARTY_CPU_VERSION};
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
module.exports = {run};
