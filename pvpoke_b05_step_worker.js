#!/usr/bin/env node
"use strict";
// Private transport for unsaved B05 fixtures; existing practice stays on the original worker.
const readline = require("node:readline");
const {createTeamSession} = require("./pvpoke_rl_team_native.js");
const {advance} = require("./pvpoke_team_practice_review.js");
const MAX_INPUT = 128 * 1024;
const MAX_OUTPUT = 1024 * 1024;
let team = null;
let b05Fresh = false;
const B05_OPENINGS = new Map([
  ["opponent-switch-opening-v1", 0],
  ["opponent-switch-one-fast-v1", 1],
  ["opponent-switch-two-fast-v1", 2],
]);
function teamResult(result) {
  return result.observation ? {...result, ui_fast_timing: team.fastTiming(), ui_hit_effects: team.hitEffects()} : result;
}

function exact(value, allowed) {
  return value !== null && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).every(k => allowed.includes(k));
}
function respond(value) {
  const line = JSON.stringify(value);
  if (Buffer.byteLength(line) > MAX_OUTPUT) throw Error("Output budget exceeded");
  process.stdout.write(line + "\n");
}
async function main() {
  const reader = readline.createInterface({input: process.stdin, crlfDelay: Infinity});
  for await (const line of reader) {
    try {
      if (Buffer.byteLength(line) > MAX_INPUT) throw Error("Input budget exceeded");
      const input = JSON.parse(line);
      if (!input || typeof input.op !== "string") throw Error("Missing operation");
      if (input.op === "team_reset") {
        if (team || !exact(input, ["op", "handoff", "gamemaster_path", "seed", "horizon", "web_ui"]) ||
            input.web_ui !== true || typeof input.gamemaster_path !== "string") throw Error("Invalid reset");
        team = createTeamSession(input.handoff, {
          gamemasterPath: input.gamemaster_path, seed: input.seed, horizon: input.horizon,
          practiceCramorant: true, practiceSwipe: true,
        });
        b05Fresh = true;
        respond({ok: true, result: teamResult(team.response())});
      } else if (input.op === "team_step") {
        if (!team || b05Fresh || !exact(input, ["op", "action"]) || typeof input.action !== "string") {
          throw Error("Invalid team step");
        }
        respond({ok: true, result: teamResult(advance(team, input.action))});
      } else if (input.op === "team_b05_open") {
        const rounds = B05_OPENINGS.get(input.stage);
        if (!team || !b05Fresh || !exact(input, ["op", "stage"]) || rounds === undefined) {
          throw Error("Invalid B05 opening");
        }
        // Internal synthetic bootstrap. Never accept a caller-supplied action list.
        b05Fresh = false;
        for (let i = 0; i < rounds; i++) {
          team.step(["fast", "fast"]);
          for (let j = 0; j < 4; j++) team.step(["wait", "wait"]);
        }
        const before = team.observe(0);
        if (before?.turn !== [1, 6, 11][rounds] || !team.observe(1)?.legal_actions.includes("switch_1")) {
          throw Error("B05 timing unavailable");
        }
        const result = team.step(["wait", "switch_1"]);
        const observed = result.observation?.recent_events.some(event =>
          event.kind === "switch" && event.actor === "opponent" && event.turn === before.turn && event.forced === false);
        if (result.terminated || result.truncated || !observed) throw Error("B05 opening unverified");
        respond({ok: true, result: teamResult(result)});
      } else if (input.op === "close") {
        if (!exact(input, ["op"])) throw Error("Invalid close request");
        respond({ok: true});
        return;
      } else {
        throw Error("Unsupported operation");
      }
    } catch {
      respond({ok: false, error: "invalid_or_unsupported_request"});
      process.exitCode = 1;
      return;
    }
  }
}
main().catch(() => { process.exitCode = 1; });
