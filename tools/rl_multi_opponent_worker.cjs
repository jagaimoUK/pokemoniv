#!/usr/bin/env node
"use strict";
/* Bounded JSONL worker reusing createTeamSession with selectable public-only
 * opponent tactical policies and multi-episode worker process reuse.
 *
 * All opponent policies receive ONLY team.observe(1) (public opponent view)
 * and never inspect privateReplay or side 0's hidden bench/IVs/unseen moves.
 */
const readline = require("node:readline");
const {createTeamSession, chooseTeamCpu} = require("../pvpoke_rl_team_native.js");

const MAX_INPUT = 128 * 1024;
const MAX_OUTPUT = 1024 * 1024;
const OPPONENT_POLICIES = Object.freeze([
  "standard",
  "shield_conserve",
  "aggressive_switch",
  "exploratory_mix",
]);
const TRAIN_ONLY_OPPONENT_POLICIES = Object.freeze([
  "bait_pressure",
  "swap_pressure",
]);

let session = null;
let activePolicy = "standard";
let policyRng = null;

function exact(value, allowed) {
  return value !== null && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).every(k => allowed.includes(k));
}

function respond(value) {
  const line = JSON.stringify(value);
  if (Buffer.byteLength(line) > MAX_OUTPUT) throw Error("Output budget exceeded");
  process.stdout.write(line + "\n");
}

function makeSeededRandom(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6D2B79F5) >>> 0;
    let n = Math.imul(state ^ (state >>> 15), state | 1);
    n ^= n + Math.imul(n ^ (n >>> 7), n | 61);
    return ((n ^ (n >>> 14)) >>> 0) / 4294967296;
  };
}

function pickCheapestCharge(oppView, charges) {
  const active = oppView.own.team[oppView.own.active_slot];
  const chargedMoves = Array.isArray(active.charged_moves) ? active.charged_moves : [];
  let best = charges[0];
  let bestCost = Infinity;
  for (const act of charges) {
    const idx = Number(act.split("_")[1]);
    const cost = chargedMoves[idx]?.energy_cost;
    const effCost = Number.isFinite(cost) ? cost : 50;
    if (effCost < bestCost) {
      bestCost = effCost;
      best = act;
    }
  }
  return best;
}

function chooseOpponentAction(oppView, policyName = "standard", rng = Math.random) {
  if (!oppView || !Array.isArray(oppView.legal_actions) || oppView.legal_actions.length === 0) {
    throw Error("Invalid public opponent observation");
  }
  const legal = oppView.legal_actions;
  if (policyName === "standard") {
    return chooseTeamCpu(oppView);
  }
  const active = oppView.own.team[oppView.own.active_slot];
  const fraction = active.hp / active.max_hp;
  const switches = legal.filter(action => action.startsWith("switch_"));
  const charges = legal.filter(action => action.startsWith("charge_"));

  if (policyName === "shield_conserve") {
    if (legal.includes("shield_yes")) {
      const threshold = oppView.own.shields >= 2 ? 0.65 : 0.35;
      return fraction >= threshold ? "shield_yes" : "shield_no";
    }
    if (oppView.phase === "replace") {
      return switches[switches.length - 1] ?? "wait";
    }
    if (charges.length > 0) {
      return charges[charges.length - 1];
    }
    if (fraction < 0.20 && switches.length > 0) {
      return switches[0];
    }
    return legal.includes("fast") ? "fast" : "wait";
  }

  if (policyName === "aggressive_switch") {
    if (legal.includes("shield_yes")) {
      return fraction >= 0.40 ? "shield_yes" : "shield_no";
    }
    if (oppView.phase === "replace") {
      return switches[0] ?? "wait";
    }
    if (fraction < 0.50 && switches.length > 0) {
      return switches[0];
    }
    if (charges.length > 0) {
      return charges[0];
    }
    return legal.includes("fast") ? "fast" : "wait";
  }

  if (policyName === "exploratory_mix") {
    if (legal.includes("shield_yes")) {
      return rng() < 0.5 ? "shield_yes" : "shield_no";
    }
    if (oppView.phase === "replace") {
      return switches.length > 0 ? switches[Math.floor(rng() * switches.length)] : "wait";
    }
    if (switches.length > 0 && fraction < 0.65 && rng() < 0.30) {
      return switches[Math.floor(rng() * switches.length)];
    }
    if (charges.length > 0 && rng() < 0.75) {
      return charges[Math.floor(rng() * charges.length)];
    }
    if (legal.includes("fast")) {
      return rng() < 0.92 ? "fast" : "wait";
    }
    return legal[Math.floor(rng() * legal.length)];
  }

  if (policyName === "bait_pressure") {
    if (legal.includes("shield_yes")) {
      return fraction >= 0.50 ? "shield_yes" : "shield_no";
    }
    if (oppView.phase === "replace") {
      return switches[0] ?? "wait";
    }
    if (charges.length > 0) {
      return rng() < 0.80 ? pickCheapestCharge(oppView, charges) : charges[0];
    }
    if (fraction < 0.35 && switches.length > 0) {
      return switches[0];
    }
    return legal.includes("fast") ? "fast" : "wait";
  }

  if (policyName === "swap_pressure") {
    if (legal.includes("shield_yes")) {
      return fraction >= 0.35 ? "shield_yes" : "shield_no";
    }
    if (oppView.phase === "replace") {
      return switches[switches.length - 1] ?? "wait";
    }
    if (switches.length > 0 && fraction < 0.75 && rng() < 0.35) {
      return switches[Math.floor(rng() * switches.length)];
    }
    if (charges.length > 0) {
      return charges[0];
    }
    return legal.includes("fast") ? "fast" : "wait";
  }

  throw Error("Unsupported opponent policy");
}

function advanceShieldWait(result) {
  while (result.observation?.phase === "shield" &&
      result.observation.legal_actions.length === 1 &&
      result.observation.legal_actions[0] === "wait") {
    const oppAction = chooseOpponentAction(session.observe(1), activePolicy, policyRng);
    result = session.step(["wait", oppAction]);
  }
  return result;
}

async function main() {
  const reader = readline.createInterface({input: process.stdin, crlfDelay: Infinity});
  for await (const line of reader) {
    try {
      if (Buffer.byteLength(line) > MAX_INPUT) throw Error("Input budget exceeded");
      const input = JSON.parse(line);
      if (!input || typeof input.op !== "string") throw Error("Missing operation");
      if (input.op === "team_reset") {
        if (!exact(input, [
          "op", "handoff", "gamemaster_path", "seed", "horizon",
          "opponent_policy", "opponent_policy_seed",
        ]) || typeof input.gamemaster_path !== "string") {
          throw Error("Invalid team reset");
        }
        const policyName = input.opponent_policy ?? "standard";
        if (!OPPONENT_POLICIES.includes(policyName) && !TRAIN_ONLY_OPPONENT_POLICIES.includes(policyName)) {
          throw Error("Invalid opponent policy");
        }
        const policySeed = input.opponent_policy_seed ?? input.seed;
        if (!Number.isSafeInteger(policySeed) || policySeed < 0 || policySeed > 0xffffffff) {
          throw Error("Invalid opponent policy seed");
        }
        activePolicy = policyName;
        policyRng = makeSeededRandom(policySeed);
        session = createTeamSession(input.handoff, {
          gamemasterPath: input.gamemaster_path,
          seed: input.seed,
          horizon: input.horizon,
        });
        respond({ok: true, result: session.response()});
      } else if (input.op === "team_step") {
        if (!session || !exact(input, ["op", "action"]) || typeof input.action !== "string") {
          throw Error("Invalid team step");
        }
        const oppView = session.observe(1);
        if (!oppView) throw Error("No active team episode");
        const oppAction = chooseOpponentAction(oppView, activePolicy, policyRng);
        let result = session.step([input.action, oppAction]);
        result = advanceShieldWait(result);
        respond({ok: true, result});
      } else if (input.op === "team_replay") {
        if (!session || !exact(input, ["op"])) throw Error("Invalid team replay");
        respond({ok: true, replay: session.privateReplay()});
      } else if (input.op === "stats") {
        if (!session || !exact(input, ["op"])) throw Error("Invalid stats request");
        respond({
          ok: true,
          rss_bytes: process.memoryUsage().rss,
          peak_rss_kib: process.resourceUsage().maxRSS,
        });
      } else if (input.op === "close") {
        if (!exact(input, ["op"])) throw Error("Invalid close request");
        respond({ok: true});
        return;
      } else {
        throw Error("Unsupported operation");
      }
    } catch (error) {
      respond({ok: false, error: "invalid_or_unsupported_request"});
      process.exitCode = 1;
      return;
    }
  }
}

if (require.main === module) {
  main().catch(() => { process.exitCode = 1; });
}

module.exports = {
  OPPONENT_POLICIES,
  TRAIN_ONLY_OPPONENT_POLICIES,
  chooseOpponentAction,
  makeSeededRandom,
};
