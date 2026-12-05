"use strict";
const assert = require("node:assert/strict");
const {spawnSync} = require("node:child_process");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
process.env.PVP_PVPOKE_SOURCE = path.join(root, "vendor/pvpoke");

const {createTeamSession} = require("../pvpoke_rl_team_native.js");
const {
  OPPONENT_POLICIES,
  TRAIN_ONLY_OPPONENT_POLICIES,
  chooseOpponentAction,
  makeSeededRandom,
} = require("../tools/rl_multi_opponent_worker.cjs");
const rows = require("./fixtures/strategy_rows.json");
const gamemasterPath = path.join(__dirname, "fixtures", "strategy_gamemaster.json");
const workerPath = path.join(root, "tools", "rl_multi_opponent_worker.cjs");

function makeHandoff(leftSlots, rightSlots) {
  const pick = (slots, side) => slots.map(i => ({
    ...rows[i], combatant_id: side + i, roster_clause_id: rows[i].species,
  }));
  return {
    schema: "rl-private-3v3-handoff-v1",
    ruleset_id: "great-league-v1",
    own_team: pick(leftSlots, "self"),
    opponent_team: pick(rightSlots, "enemy"),
  };
}

// 1. All opponent policies select legal actions only and ignore hidden side-0 bench/IVs.
{
  const sessionA = createTeamSession(makeHandoff([0, 1, 4], [2, 3, 5]), {
    gamemasterPath, seed: 101,
  });
  // Different hidden bench on side 0 (slots 2 and 5 instead of 1 and 4), same lead (slot 0).
  const hiddenBenchDiff = makeHandoff([0, 2, 5], [2, 3, 5]);
  // Also alter side-0 lead IVs/moves? Keep active lead identical species, test hidden bench isolation.
  const sessionB = createTeamSession(hiddenBenchDiff, {
    gamemasterPath, seed: 101,
  });
  const viewA = sessionA.observe(1);
  const viewB = sessionB.observe(1);
  assert.deepEqual(viewA, viewB);

  const injected = structuredClone(viewA);
  injected.private_replay = {own_team: ["secret_bench"]};
  injected.opponent.unseen_ivs = [15, 15, 15];

  for (const policyName of [...OPPONENT_POLICIES, ...TRAIN_ONLY_OPPONENT_POLICIES]) {
    const rngA = makeSeededRandom(777);
    const rngB = makeSeededRandom(777);
    const rngC = makeSeededRandom(777);
    const actA = chooseOpponentAction(viewA, policyName, rngA);
    const actB = chooseOpponentAction(viewB, policyName, rngB);
    const actC = chooseOpponentAction(injected, policyName, rngC);
    assert.ok(viewA.legal_actions.includes(actA), `${policyName} produced illegal action ${actA}`);
    assert.equal(actA, actB, `${policyName} leaked hidden side-0 bench`);
    assert.equal(actA, actC, `${policyName} used injected non-public fields`);
  }
}

// 2. Policies differ meaningfully in shield/switch/exploratory situations.
{
  const shieldView = {
    schema: "rl-native-3v3-v1",
    phase: "shield",
    legal_actions: ["shield_yes", "shield_no"],
    own: {
      active_slot: 0,
      shields: 2,
      team: [
        {species: "azumarill", hp: 80, max_hp: 160},
        {species: "clodsire", hp: 160, max_hp: 160},
        {species: "skarmory", hp: 120, max_hp: 120},
      ],
    },
  };
  assert.equal(chooseOpponentAction(shieldView, "standard"), "shield_yes");
  assert.equal(chooseOpponentAction(shieldView, "shield_conserve"), "shield_no");
  assert.equal(chooseOpponentAction(shieldView, "aggressive_switch"), "shield_yes");

  const lowHpTurnView = {
    schema: "rl-native-3v3-v1",
    phase: "turn",
    legal_actions: ["wait", "fast", "switch_1", "switch_2"],
    own: {
      active_slot: 0,
      shields: 1,
      team: [
        {species: "azumarill", hp: 60, max_hp: 160},
        {species: "clodsire", hp: 160, max_hp: 160},
        {species: "skarmory", hp: 120, max_hp: 120},
      ],
    },
  };
  assert.equal(chooseOpponentAction(lowHpTurnView, "standard"), "fast");
  assert.equal(chooseOpponentAction(lowHpTurnView, "aggressive_switch"), "switch_1");
}

// 3. Seeded exploratory_mix is deterministic for identical seed.
{
  const turnView = {
    schema: "rl-native-3v3-v1",
    phase: "turn",
    legal_actions: ["wait", "fast", "charge_0", "charge_1", "switch_1"],
    own: {
      active_slot: 0,
      shields: 1,
      team: [
        {species: "azumarill", hp: 70, max_hp: 160},
        {species: "clodsire", hp: 160, max_hp: 160},
        {species: "skarmory", hp: 120, max_hp: 120},
      ],
    },
  };
  const seq1 = [];
  const seq2 = [];
  const rng1 = makeSeededRandom(2026);
  const rng2 = makeSeededRandom(2026);
  for (let i = 0; i < 25; i++) {
    seq1.push(chooseOpponentAction(turnView, "exploratory_mix", rng1));
    seq2.push(chooseOpponentAction(turnView, "exploratory_mix", rng2));
  }
  assert.deepEqual(seq1, seq2);
  assert.ok(new Set(seq1).size >= 2, "exploratory_mix should explore multiple legal actions");
}

// 4. Persistent worker process handles multiple resets across different policies.
{
  const h = makeHandoff([0, 1, 4], [2, 3, 5]);
  const lines = [
    JSON.stringify({
      op: "team_reset",
      handoff: h,
      gamemaster_path: gamemasterPath,
      seed: 12,
      horizon: 500,
      opponent_policy: "shield_conserve",
      opponent_policy_seed: 12,
    }),
    JSON.stringify({op: "team_step", action: "fast"}),
    JSON.stringify({
      op: "team_reset",
      handoff: h,
      gamemaster_path: gamemasterPath,
      seed: 13,
      horizon: 500,
      opponent_policy: "exploratory_mix",
      opponent_policy_seed: 99,
    }),
    JSON.stringify({op: "team_step", action: "fast"}),
    JSON.stringify({op: "stats"}),
    JSON.stringify({op: "close"}),
  ].join("\n") + "\n";
  const run = spawnSync("node", [workerPath], {
    input: lines,
    encoding: "utf8",
    env: {...process.env, PVP_PVPOKE_SOURCE: path.join(root, "vendor/pvpoke")},
  });
  assert.equal(run.status, 0, run.stderr);
  const responses = run.stdout.trim().split("\n").map(line => JSON.parse(line));
  assert.equal(responses.length, 6);
  assert.ok(responses.every(r => r.ok === true));
  assert.ok(responses[1].result.observation || responses[1].result.terminated || responses[1].result.truncated);
  assert.ok(responses[4].rss_bytes > 0);
}

// 5. Worker fails closed on unsupported opponent policy.
{
  const h = makeHandoff([0, 1, 4], [2, 3, 5]);
  const run = spawnSync("node", [workerPath], {
    input: JSON.stringify({
      op: "team_reset",
      handoff: h,
      gamemaster_path: gamemasterPath,
      seed: 12,
      horizon: 500,
      opponent_policy: "oracle_cheater",
    }) + "\n",
    encoding: "utf8",
    env: {...process.env, PVP_PVPOKE_SOURCE: path.join(root, "vendor/pvpoke")},
  });
  assert.notEqual(run.status, 0);
  const reply = JSON.parse(run.stdout.trim());
  assert.equal(reply.ok, false);
}

// 6. Train-only bait_pressure prioritizes lower-cost charged moves from public view.
{
  const baitView = {
    schema: "rl-native-3v3-v1",
    phase: "turn",
    legal_actions: ["wait", "fast", "charge_0", "charge_1"],
    own: {
      active_slot: 0,
      shields: 1,
      team: [
        {
          species: "quagsire",
          hp: 100,
          max_hp: 150,
          charged_moves: [
            {move_id: "EARTHQUAKE", energy_cost: 65},
            {move_id: "AQUA_TAIL", energy_cost: 35},
          ],
        },
      ],
    },
  };
  assert.equal(chooseOpponentAction(baitView, "bait_pressure", () => 0.1), "charge_1");
  assert.equal(chooseOpponentAction(baitView, "bait_pressure", () => 0.9), "charge_0");
}

console.log("test_rl_multi_opponent_worker: OK");
