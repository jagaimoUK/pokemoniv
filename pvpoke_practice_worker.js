#!/usr/bin/env node
"use strict";
// Versioned Web 6-to-3 transport. No RL, Quick or saved sessions.
const readline = require("node:readline");
const {createPracticeSession, advance, review} = require("./pvpoke_practice_review.js");
const {PRACTICE_CPU_VERSION, LEGACY_CPU_VERSION} = require("./pvpoke_practice_cpu.js");
const MAX_INPUT = 128 * 1024;
const MAX_OUTPUT = 1024 * 1024;
let team = null;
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
      const cpuVersion = input.cpu_version;
      if (input.op !== "close" && (![PRACTICE_CPU_VERSION, LEGACY_CPU_VERSION].includes(cpuVersion) ||
          (team && team.cpuVersion !== cpuVersion))) throw Error("Invalid CPU version");
      delete input.cpu_version;
      if (["team_reset", "team_review"].includes(input.op) &&
          (!Array.isArray(input.public_species) || input.public_species.length !== 6))
        throw Error("Missing public preview");
      if (input.op === "team_reset") {
        if (!exact(input, ["op", "handoff", "gamemaster_path", "seed", "horizon", "web_ui", "public_species"]) ||
            input.web_ui !== true ||
            typeof input.gamemaster_path !== "string") throw Error("Invalid team reset");
        team = createPracticeSession(input.handoff, {cpuVersion,
          gamemasterPath: input.gamemaster_path, seed: input.seed, horizon: input.horizon,
          practiceCramorant: true, practiceSwipe: true, publicSpecies: input.public_species,
        });
        respond({ok: true, result: teamResult(team.response())});
      } else if (input.op === "team_step") {
        if (!team || !exact(input, ["op", "action"]) || typeof input.action !== "string") {
          throw Error("Invalid team step");
        }
        respond({ok: true, result: teamResult(advance(team, input.action))});
      } else if (input.op === "team_review") {
        if (!exact(input, ["op", "handoff", "gamemaster_path", "seed", "actions", "expected", "web_ui", "public_species", "allow_loaded_cramorant_switches"]) ||
            (input.allow_loaded_cramorant_switches !== undefined && typeof input.allow_loaded_cramorant_switches !== "boolean") ||
            input.web_ui !== true ||
            typeof input.gamemaster_path !== "string") throw Error("Invalid review request");
        respond({ok: true, review: review({cpuVersion, handoff: input.handoff, gamemasterPath: input.gamemaster_path,
          seed: input.seed, publicSpecies: input.public_species, actions: input.actions, expected: input.expected,
          practiceCramorant: input.web_ui === true, practiceSwipe: input.web_ui === true,
          allowLoadedCramorantSwitches: input.allow_loaded_cramorant_switches === true})});
      } else if (input.op === "team_replay") {
        if (!team || !exact(input, ["op"])) throw Error("Invalid team replay");
        respond({ok: true, replay: {...team.privateReplay(), public_species: team.preview, cpu_version: team.cpuVersion}});
      } else if (input.op === "stats") {
        if (!team || !exact(input, ["op"])) throw Error("Invalid stats request");
        respond({ok: true, rss_bytes: process.memoryUsage().rss,
          peak_rss_kib: process.resourceUsage().maxRSS});
      } else if (input.op === "close") {
        if (!exact(input, ["op"])) throw Error("Invalid close request");
        respond({ok: true});
        return;
      } else {
        throw Error("Unsupported operation");
      }
    } catch (error) {
      // Do not leak local paths, private battle state or JS stack traces.
      respond({ok: false, error: "invalid_or_unsupported_request"});
      process.exitCode = 1;
      return; // Fail closed; native battle may have partially advanced.
    }
  }
}
main().catch(() => { process.exitCode = 1; });
