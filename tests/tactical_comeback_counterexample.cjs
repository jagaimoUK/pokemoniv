"use strict";
// Test-only: same native engine, explicit alternative to the current CPU's
// low-HP voluntary switch; nothing here changes that CPU or the web worker.
const fs = require("node:fs");
const assert = require("node:assert/strict");
const {createTeamSession, chooseTeamCpu} = require("../pvpoke_rl_team_native.js");
const {case: fixture, handoff, prefix, seed, gamemasterPath} = JSON.parse(fs.readFileSync(0, "utf8"));

function run(first, declineSwitch) {
  const team = createTeamSession(handoff, {gamemasterPath, seed});
  let changed = 0;
  function advance(action, alternate) {
    function step(input) {
      const enemy = team.observe(1);
      let reply = chooseTeamCpu(enemy);
      if (alternate && enemy.phase === "turn" && reply.startsWith("switch_") &&
          enemy.legal_actions.includes("fast")) {
        reply = "fast";
        changed++;
      }
      if (alternate && fixture === "hold-lead" && enemy.phase === "replace") {
        const reserves = enemy.legal_actions.filter(x => x.startsWith("switch_"));
        if (reserves.length > 1) {
          reply = reserves.at(-1);
          changed++;
        }
      }
      return team.step([input, reply]);
    }
    let out = step(action);
    while (out.observation?.phase === "shield" &&
           out.observation.legal_actions.length === 1 && out.observation.legal_actions[0] === "wait") {
      out = step("wait");
    }
    return out;
  }

  let out = team.response();
  for (const action of prefix) out = advance(action, false);
  assert.equal(out.observation.turn, fixture === "hold-lead" ? 87 : 117);
  out = advance(first, declineSwitch);
  for (let i = 0; i < 64 && out.observation; i++) {
    out = advance(chooseTeamCpu(out.observation), declineSwitch);
  }
  assert.equal(out.terminated, true);
  assert.equal(out.truncated, false);
  return [out.info.outcome, changed];
}

if (fixture === "hold-lead") {
  assert.deepEqual(run("switch_0", false), ["self_ko_win", 0]);
  assert.deepEqual(run("switch_2", false), ["opponent_ko_win", 0]);
  assert.deepEqual(run("fast", false), ["self_ko_win", 0]);
  assert.deepEqual(run("switch_0", true), ["self_ko_win", 0]);
  assert.deepEqual(run("switch_2", true), ["self_ko_win", 4]);
} else {
  assert.deepEqual(run("wait", false), ["self_ko_win", 0]);
  assert.deepEqual(run("fast", false), ["opponent_ko_win", 0]);
  assert.deepEqual(run("wait", true), ["self_ko_win", 0]);
  assert.deepEqual(run("fast", true), ["self_ko_win", 1]);
}
