"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
process.env.PVP_PVPOKE_SOURCE = path.join(ROOT, "vendor/pvpoke");

const {createTeamSession, chooseTeamCpu} = require(path.join(ROOT, "pvpoke_rl_team_native.js"));
const {advance} = require(path.join(ROOT, "pvpoke_team_practice_review.js"));
const {loadMaster} = require(path.join(ROOT, "pvpoke_node_matrix.js"));

const FIXTURE_GM = path.join(__dirname, "fixtures", "strategy_gamemaster.json");
const FIXTURE_ROWS = require(path.join(__dirname, "fixtures", "strategy_rows.json"));
const FLASHCARD_CATALOG = require(path.join(ROOT, "data", "flashcard_catalog.json"));
const RECOMMENDED_MOVES = require(path.join(ROOT, "data", "pvpoke_recommended_moves.json"));

const bySpecies = Object.fromEntries(FIXTURE_ROWS.map(r => [r.species, r]));

// Build an isolated overlay GM in tmp adding 4T (CONFUSION/VOLT_SWITCH) and 5T (INCINERATE)
// test species using the exact shipped move definitions from strategy_gamemaster.json.
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "battle-cadence-test-"));
process.on("exit", () => { try { fs.rmSync(tmpDir, {recursive: true, force: true}); } catch {} });
const OVERLAY_GM = path.join(tmpDir, "overlay_gamemaster.json");
{
  const gmRaw = JSON.parse(fs.readFileSync(FIXTURE_GM, "utf8"));
  const baseFearow = gmRaw.pokemon.find(p => p.speciesId === "fearow");
  gmRaw.pokemon.push(
    {...structuredClone(baseFearow), speciesId: "test_4t", speciesName: "Test4T", fastMoves: ["CONFUSION", "VOLT_SWITCH"]},
    {...structuredClone(baseFearow), speciesId: "test_5t", speciesName: "Test5T", fastMoves: ["INCINERATE"]}
  );
  fs.writeFileSync(OVERLAY_GM, JSON.stringify(gmRaw));
}

loadMaster(OVERLAY_GM);
const gm = GameMaster.getInstance();
const movesCatalog = Object.fromEntries(gm.data.moves.map(m => [m.moveId, m]));

function mkHandoff(ownLead, oppLead) {
  const fillers = [bySpecies.azumarill, bySpecies.clodsire, bySpecies.skarmory, bySpecies.wigglytuff];
  const pickBench = (lead, side) => {
    const used = new Set([lead.species]);
    const bench = [];
    for (const f of fillers) {
      if (!used.has(f.species) && bench.length < 2) {
        used.add(f.species);
        bench.push({...f, combatant_id: `${side}_b${bench.length}`, roster_clause_id: f.species});
      }
    }
    return [{...lead, combatant_id: `${side}_0`, roster_clause_id: lead.species}, ...bench];
  };
  return {
    schema: "rl-private-3v3-handoff-v1",
    ruleset_id: "cp1500-lv50-v1",
    own_team: pickBench(ownLead, "own"),
    opponent_team: pickBench(oppLead, "opp"),
  };
}

function createFrontendHarness(session, {autotap = false, rttMs = 20, failPlan = {}, corruptStep = null, corruptState = null} = {}) {
  let now = 0, nextTimerId = 0, rev = 0, stepNum = 0, stateNum = 0;
  const timers = new Map();
  const log = [];

  function setTimeoutFn(fn, ms) {
    const id = ++nextTimerId;
    timers.set(id, {fn, at: now + Math.max(0, ms || 0), interval: null});
    return id;
  }
  function setIntervalFn(fn, ms) {
    const id = ++nextTimerId;
    const period = Math.max(1, ms || 1);
    timers.set(id, {fn, at: now + period, interval: period});
    return id;
  }
  function clearTimerFn(id) { timers.delete(id); }

  function publicObs() {
    const v = session.observe(0);
    return v ? {...v, fast_timing: session.fastTiming()} : null;
  }
  function snapshotObj(overrideRev = rev) {
    const obs = publicObs();
    return {
      schema: "team-battle-v1", battle_id: "b".repeat(32), revision: overrideRev,
      mode: "quick_three", status: obs ? "battle" : "terminated",
      observation: obs, result: obs ? null : session.response().info,
    };
  }

  const uiSrc = fs.readFileSync(path.join(ROOT, "pvpoke_team_battle_ui.py"), "utf8");
  const sliceBetween = (a, b) => {
    const i = uiSrc.indexOf(a);
    const j = uiSrc.indexOf(b, i);
    if (i < 0 || j <= i) throw new Error(`Missing UI slice ${a} .. ${b}`);
    return uiSrc.slice(i, j);
  };
  const visualMod = fs.readFileSync(path.join(ROOT, "practice/fast-count/fast-hit-visual.mjs"), "utf8")
    .replace("export function selectFastHitVisual(", "function selectFastHitVisual(");
  const code = [
    visualMod,
    sliceBetween("function activeKey(view)", "function shownShape("),
    sliceBetween("function clearImpact(id)", "function localPrompt("),
    sliceBetween("function localPrompt(view)", "const SWIPE_TARGET_COUNT="),
    sliceBetween("let queuedInputSeq=0;", "document.addEventListener('visibilitychange'"),
    sliceBetween("function chargeRounds(", "function updateHint("),
    sliceBetween("let reviewOwner=null;", "function isReviewOwner("),
    sliceBetween("async function syncState(", "$('login-form').addEventListener"),
  ].join("\n");

  const nodes = {};
  const mkNode = id => ({
    id, textContent: "", hidden: false, disabled: false, checked: false,
    dataset: {}, style: {setProperty() {}},
    querySelector: () => mkNode(id + ".child"),
    setAttribute() {}, replaceChildren() {},
    animate() { return {cancel() {}}; },
  });
  const $ = id => (nodes[id] ??= mkNode(id));
  $("autotap").checked = autotap;
  const actionButtons = new Map();
  for (const a of ["charge_0", "charge_1", "charge_2", "shield_yes", "shield_no", "switch_0", "switch_1", "switch_2"]) {
    actionButtons.set(a, mkNode("btn-" + a));
  }

  const ctx = {
    performance: {now: () => now},
    setTimeout: setTimeoutFn, clearTimeout: clearTimerFn,
    setInterval: setIntervalFn, clearInterval: clearTimerFn,
    matchMedia: () => ({matches: false}),
    document: {
      hidden: false,
      querySelector: sel => sel === '[data-show="lastmove"]' ? {checked: true} : {checked: false},
      createElement: tag => mkNode(tag),
    },
    language: "ja",
    $, t: ja => ja, move: id => id, moves: movesCatalog,
    TURN_MS: 500, OPENING_MS: 2000, SHIELD_PROMPT_MS: 5000, REPLACE_PROMPT_MS: 8000, SWITCH_MS: 45000,
    openingPending: false, openingAudioCycle: 0,
    centerGoUntil: 0, centerMove: null, centerTimer: null, centerChargeSeq: null,
    battleTimer: null, promptUntil: 0, promptTimer: null, promptKind: "", nextTickAt: 0, queuedInput: null, pausedAt: null,
    current: null, busy: false, stale: false, swipeSession: null, route: "team-battle/",
    diag: null, diagEpoch: null, diagnosticGuard: fn => fn(),
    diagnosticOutcome: e => e?.status === 409 ? "conflict" : !e?.status ? "transport_error" : e.status >= 500 ? "server_error" : "rejected",
    beginDiagnostics() {}, observeDiagnostics() {}, projectDiagnosticState() { return null; },
    actionButtons, impacts: new Map(), pendingSounds: new Map(),
    fighterIdentity() {},
    showFighterEffect(side, kind, r) { log.push({at: now, ev: "fighter_fx", side, kind, rev: r}); },
    cancelFighterEffect() {},
    playBattleCue(kind, actor, key) { log.push({at: now, ev: "cue_" + kind, actor, key}); },
    playAttack(who, turns, mv, key) { log.push({at: now, ev: "audio_fast", actor: who, turns, move: mv, key}); },
    settleFastCount() {},
    beginChargeSwipe() { return false; },
    recordPartyUsage() {},
    clearBattle() { ctx.current = null; },
    message(m) { log.push({at: now, ev: "msg", text: m}); },
    async api(endpoint, payload) {
      const delay = typeof rttMs === "function" ? rttMs(stepNum + 1, endpoint) : rttMs;
      await new Promise(resolve => setTimeoutFn(resolve, delay));
      if (endpoint === "team-battle/state") {
        stateNum++;
        const snap = corruptState ? corruptState(stateNum, snapshotObj()) : snapshotObj();
        log.push({at: now, ev: "api_state", stateNum, rev: snap.revision, turn: snap.observation?.turn});
        return snap;
      }
      if (endpoint === "team-battle/step") {
        stepNum++;
        const plan = failPlan[stepNum];
        if (payload.revision !== rev) {
          const e = new Error("409"); e.status = 409; throw e;
        }
        if (plan && !plan.applyOnServer) {
          const e = new Error("err"); e.status = plan.status; throw e;
        }
        const beforeT = session.observe(0)?.turn;
        advance(session, payload.action);
        rev++;
        const snap = snapshotObj();
        const rep = session.privateReplay();
        const p0 = rep.state.sides[0].team[rep.state.sides[0].active_slot];
        const p1 = rep.state.sides[1].team[rep.state.sides[1].active_slot];
        log.push({
          at: now, ev: "server_step", stepNum, turnBefore: beforeT, turnAfter: snap.observation?.turn,
          rev, action: payload.action, phase: snap.observation?.phase ?? "end",
          E: [p0.energy_points, p1.energy_points],
        });
        if (plan && plan.applyOnServer) {
          const e = new Error("err"); e.status = plan.status; throw e;
        }
        return corruptStep ? corruptStep(stepNum, snap, payload) : snap;
      }
      throw new Error("unexpected endpoint " + endpoint);
    },
    render() {
      const view = ctx.current?.observation;
      if (ctx.current?.status === "battle" && view) {
        const active = view.own.team[view.own.active_slot];
        const seen = view.opponent.revealed.find(r => r.species === view.opponent.active_species);
        ctx.updateFighters(view, active, seen);
        ctx.drawTempo(view);
        const kind = ctx.localPrompt(view);
        const queueable = typeof ctx.canQueueDuringTurn === "function"
          ? a => ctx.canQueueDuringTurn(view, a)
          : a => a === "fast" || view.legal_actions.includes(a);
        for (const [action, btn] of actionButtons) {
          btn.disabled = ctx.stale || (kind ? ctx.busy || !view.legal_actions.includes(action) : !queueable(action));
          btn.dataset.queued = String(ctx.queuedInput?.action === action);
        }
      }
      ctx.scheduleBattle();
    },
    async perform(task) {
      if (ctx.busy) return;
      ctx.busy = true;
      ctx.render();
      try { await task(); }
      catch (e) { ctx.message(e.message); }
      finally { ctx.busy = false; ctx.render(); }
    },
    console,
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  vm.runInContext(`
    const _origImpact = drawAttackImpact;
    drawAttackImpact = function(ev, r) {
      _logPush({ev: 'impact', actor: ev.actor, move: ev.move_id, turn: ev.turn, seq: ev.seq, rev: r});
      return _origImpact.apply(this, arguments);
    };
  `, Object.assign(ctx, {_logPush: row => log.push({at: now, ...row})}));

  ctx.current = snapshotObj();
  ctx.beginOpening();
  ctx.render();

  async function advanceTime(ms) {
    const end = now + ms;
    while (true) {
      for (let k = 0; k < 25; k++) await Promise.resolve();
      let soonest = null;
      for (const [id, t] of timers) {
        if (t.at <= end && (!soonest || t.at < soonest.t.at)) soonest = {id, t};
      }
      if (!soonest) break;
      now = soonest.t.at;
      if (soonest.t.interval) soonest.t.at += soonest.t.interval;
      else timers.delete(soonest.id);
      soonest.t.fn();
    }
    now = end;
    for (let k = 0; k < 25; k++) await Promise.resolve();
  }
  return {ctx, log, advanceTime, getNow: () => now};
}

test("authoritative shipped catalog confirms Fearow and Quagsire move timings and energy", () => {
  const fearow = gm.getPokemonById("fearow");
  const quag = gm.getPokemonById("quagsire");
  assert.deepEqual(RECOMMENDED_MOVES.moves.fearow, ["PECK", "DRILL_PECK", "DRILL_RUN"]);
  assert.deepEqual(RECOMMENDED_MOVES.moves.quagsire, ["MUD_SHOT", "AQUA_TAIL", "STONE_EDGE"]);
  assert.deepEqual(fearow.fastMoves, ["PECK", "STEEL_WING"]);
  assert.deepEqual(quag.fastMoves, ["MUD_SHOT", "WATER_GUN"]);
  for (const [id, cooldown, turns, energyGain, energy] of [
    ["PECK", 1000, 2, 8, 0],
    ["STEEL_WING", 1000, 2, 5, 0],
    ["MUD_SHOT", 1000, 2, 9, 0],
    ["WATER_GUN", 500, 1, 3, 0],
    ["AQUA_TAIL", 500, 1, 0, 35],
    ["DRILL_PECK", 500, 1, 0, 40],
    ["DRILL_RUN", 500, 1, 0, 40],
    ["STONE_EDGE", 500, 1, 0, 55],
  ]) {
    const m = gm.getMoveDataById(id);
    assert.equal(m.cooldown, cooldown, id);
    assert.equal(m.turns, turns, id);
    assert.equal(m.energyGain, energyGain, id);
    assert.equal(m.energy, energy, id);
    const fc = FLASHCARD_CATALOG.moves[id];
    assert.equal(fc.turns, turns, `flashcard ${id}`);
    assert.equal(fc.gain, energyGain, `flashcard ${id}`);
    assert.equal(fc.cost, energy, `flashcard ${id}`);
  }
});

test("native 3v3 Fearow vs Quagsire: both sides, all legal fast moves, no premature Aqua Tail or phantom energy", () => {
  const setups = [
    {label: "Fearow(PECK) vs Quagsire(MUD_SHOT)", p0: {...bySpecies.fearow, fast: "PECK"}, p1: {...bySpecies.quagsire, fast: "MUD_SHOT"}, expAquaTurn: 9, expFastBeforeAqua: 4},
    {label: "Fearow(STEEL_WING) vs Quagsire(MUD_SHOT)", p0: {...bySpecies.fearow, fast: "STEEL_WING"}, p1: {...bySpecies.quagsire, fast: "MUD_SHOT"}, expAquaTurn: 9, expFastBeforeAqua: 4},
    {label: "Fearow(PECK) vs Quagsire(WATER_GUN)", p0: {...bySpecies.fearow, fast: "PECK"}, p1: {...bySpecies.quagsire, fast: "WATER_GUN"}, expAquaTurn: 13, expFastBeforeAqua: 12},
    {label: "Fearow(STEEL_WING) vs Quagsire(WATER_GUN)", p0: {...bySpecies.fearow, fast: "STEEL_WING"}, p1: {...bySpecies.quagsire, fast: "WATER_GUN"}, expAquaTurn: 13, expFastBeforeAqua: 12},
  ];
  for (const cfg of setups) {
    // Side A: Player = Fearow, CPU = Quagsire
    const sA = createTeamSession(mkHandoff(cfg.p0, cfg.p1), {gamemasterPath: OVERLAY_GM, seed: 1});
    let aquaTurn = null, mudBefore = 0;
    for (let i = 0; i < 30; i++) {
      const v0 = sA.observe(0), v1 = sA.observe(1);
      if (!v0) break;
      const a0 = v0.phase === "shield" ? "shield_no" : v0.legal_actions.includes("fast") ? "fast" : "wait";
      const a1 = chooseTeamCpu(v1);
      if (a1 === "charge_0") {
        aquaTurn = v1.turn;
        mudBefore = sA.privateReplay().events.filter(e => e.actor === 1 && e.kind === "fast").length;
        assert.equal(v1.own.team[0].energy_points, 36, `${cfg.label} Quagsire energy at Aqua Tail`);
        sA.step([a0, a1]);
        sA.step(["shield_no", "wait"]);
        assert.equal(sA.observe(1).own.team[0].energy_points, 1, `${cfg.label} residual energy after Aqua Tail`);
        break;
      }
      assert.equal(v1.legal_actions.includes("charge_0"), false, `${cfg.label} no premature Aqua Tail at T${v1.turn}`);
      sA.step([a0, a1]);
    }
    assert.equal(aquaTurn, cfg.expAquaTurn, cfg.label);
    assert.equal(mudBefore, cfg.expFastBeforeAqua, cfg.label);

    // Side B: Player = Quagsire, CPU = Fearow
    const sB = createTeamSession(mkHandoff(cfg.p1, cfg.p0), {gamemasterPath: OVERLAY_GM, seed: 1});
    let p0AquaTurn = null;
    for (let i = 0; i < 30; i++) {
      const v0 = sB.observe(0), v1 = sB.observe(1);
      if (!v0) break;
      if (v0.phase === "shield") {
        sB.step(["shield_no", chooseTeamCpu(v1)]);
        continue;
      }
      if (v0.legal_actions.includes("charge_0")) {
        p0AquaTurn = v0.turn;
        assert.equal(v0.own.team[0].energy_points, 36);
        sB.step(["charge_0", chooseTeamCpu(v1)]);
        if (sB.observe(0)?.phase === "shield") sB.step(["wait", "shield_no"]);
        assert.equal(sB.observe(0).own.team[0].energy_points, 1);
        break;
      }
      sB.step([v0.legal_actions.includes("fast") ? "fast" : "wait", chooseTeamCpu(v1)]);
    }
    // When Fearow reaches Drill Peck (40e at T11) before Water Gun Quagsire (36e at T13),
    // the 1-turn post-charge lock (T12) shifts Quagsire's 12th Water Gun to T13 and Aqua Tail to T14.
    const expectedSideBAquaTurn = cfg.p1.fast === "WATER_GUN" && cfg.p0.fast === "PECK" ? 14 : cfg.expAquaTurn;
    assert.equal(p0AquaTurn, expectedSideBAquaTurn, `reversed ${cfg.label}`);
  }
});

test("all 25 pairings of 1T-5T fast moves preserve exact cadence, legality, energy cap, cost boundary, and switch persistence", () => {
  const members = {
    1: {...bySpecies.quagsire, fast: "WATER_GUN"},
    2: {...bySpecies.fearow, fast: "PECK"},
    3: {...bySpecies.azumarill, fast: "BUBBLE"},
    4: {...bySpecies.fearow, species: "test_4t", fast: "CONFUSION"},
    5: {...bySpecies.fearow, species: "test_5t", fast: "INCINERATE"},
  };
  for (const t0 of [1, 2, 3, 4, 5]) {
    for (const t1 of [1, 2, 3, 4, 5]) {
      const s = createTeamSession(mkHandoff(members[t0], members[t1]), {
        gamemasterPath: OVERLAY_GM, seed: 1, initial: [[{hp_points: 100}], [{hp_points: 100}]],
      });
      const hits = [[], []], expE = [0, 0];
      let lastSeq = 0;
      for (let step = 1; step <= 12; step++) {
        const v0 = s.observe(0), v1 = s.observe(1);
        if (!v0 || v0.phase !== "turn") break;
        assert.equal(v0.legal_actions.includes("fast"), (v0.turn - 1) % t0 === 0, `${t0}v${t1} P0 T${v0.turn}`);
        assert.equal(v1.legal_actions.includes("fast"), (v1.turn - 1) % t1 === 0, `${t0}v${t1} P1 T${v1.turn}`);
        const res = s.step([v0.legal_actions.includes("fast") ? "fast" : "wait", v1.legal_actions.includes("fast") ? "fast" : "wait"]);
        const fresh = s.privateReplay().events.filter(e => e.seq > lastSeq);
        if (fresh.length) lastSeq = fresh.at(-1).seq;
        for (const e of fresh) {
          if (e.kind === "fast") {
            hits[e.actor].push(e.turn);
            expE[e.actor] = Math.min(100, expE[e.actor] + gm.getMoveDataById(e.move_id).energyGain);
          }
        }
        if (!res.terminated && !res.truncated) {
          assert.equal(s.observe(0).own.team[0].energy_points, expE[0]);
          assert.equal(s.observe(1).own.team[0].energy_points, expE[1]);
        }
      }
      hits[0].forEach((turn, k) => assert.equal(turn, (k + 1) * t0, `${t0}v${t1} P0 hit ${k + 1}`));
      hits[1].forEach((turn, k) => assert.equal(turn, (k + 1) * t1, `${t0}v${t1} P1 hit ${k + 1}`));
    }
  }

  // Exact cost (35) vs one below (34), cap at 100, and energy persistence across switch
  const s34 = createTeamSession(mkHandoff(bySpecies.fearow, bySpecies.quagsire), {
    gamemasterPath: OVERLAY_GM, seed: 1, initial: [[], [{energy_points: 34}]],
  });
  assert.equal(s34.observe(1).legal_actions.includes("charge_0"), false);
  const s35 = createTeamSession(mkHandoff(bySpecies.fearow, bySpecies.quagsire), {
    gamemasterPath: OVERLAY_GM, seed: 1, initial: [[], [{energy_points: 35}]],
  });
  assert.equal(s35.observe(1).legal_actions.includes("charge_0"), true);
  const sCap = createTeamSession(mkHandoff(bySpecies.fearow, bySpecies.quagsire), {
    gamemasterPath: OVERLAY_GM, seed: 1, initial: [[{energy_points: 96}], [{energy_points: 96}]],
  });
  sCap.step(["fast", "fast"]);
  sCap.step(["wait", "wait"]);
  assert.equal(sCap.observe(0).own.team[0].energy_points, 100);
  assert.equal(sCap.observe(1).own.team[0].energy_points, 100);
  // Switch out preserves capped energy on bench
  sCap.step(["switch_1", "wait"]);
  assert.equal(sCap.observe(0).own.team[0].energy_points, 100);
});

test("public_observation corrects floating 2T-5T fast left=1 on post-charge turn without carryover", () => {
  const members = {
    2: {...bySpecies.fearow, fast: "PECK"},
    3: {...bySpecies.azumarill, fast: "BUBBLE"},
    4: {...bySpecies.fearow, species: "test_4t", fast: "CONFUSION"},
    5: {...bySpecies.fearow, species: "test_5t", fast: "INCINERATE"},
  };
  const projectPublic = (view, ft) => JSON.parse(execFileSync("python", ["-B", "-c",
    "import json, sys, pvpoke_team_battle as b; p=json.loads(sys.stdin.read()); print(json.dumps(b.public_observation(p['view'], p['ft'])))",
  ], {cwd: ROOT, input: JSON.stringify({view, ft}), encoding: "utf8"}));

  for (const t0 of [2, 3, 4, 5]) {
    for (const shieldAction of ["shield_no", "shield_yes"]) {
      const s = createTeamSession(mkHandoff(members[t0], bySpecies.quagsire), {
        gamemasterPath: OVERLAY_GM, seed: 1, shields: [2, 2], initial: [[], [{energy_points: 35}]],
      });
      s.step(["fast", "charge_0"]);
      // During shield phase, no floating fast_timing is exposed.
      const shieldPub = projectPublic(s.observe(0), s.fastTiming());
      assert.equal(shieldPub.phase, "shield");
      assert.deepEqual(shieldPub.fast_timing, []);

      s.step([shieldAction, "wait"]);
      const rawFt = s.fastTiming();
      assert.equal(rawFt.length, 1, `${t0}T (${shieldAction}) floating fast timing present`);
      const pubPost = projectPublic(s.observe(0), rawFt);
      assert.equal(pubPost.turn, 2);
      assert.equal(pubPost.fast_timing.length, 1);
      assert.equal(pubPost.fast_timing[0].turns, t0);
      assert.equal(pubPost.fast_timing[0].left, 1, `${t0}T (${shieldAction}) floating fast resolves on T2 so public_observation left must be 1`);

      // T2 resolves the floating fast move.
      s.step(["wait", "wait"]);
      assert.ok(s.privateReplay().events.some(e => e.actor === 0 && e.kind === "fast" && e.turn === 2), `${t0}T resolved on T2`);

      // T3 starts a fresh fast move -> on T4 (old charge was on T1, not T3) NO carryover clamping!
      s.step(["fast", "wait"]);
      const pubAfter = projectPublic(s.observe(0), s.fastTiming());
      assert.equal(pubAfter.turn, 4);
      assert.equal(pubAfter.fast_timing[0].turns, t0);
      assert.equal(pubAfter.fast_timing[0].left, t0 - 1, `${t0}T (${shieldAction}) must not inherit old T1 charge on T4`);
    }
  }
});

test("frontend preserves fresh mobile taps made during an in-flight step across 502/409 recovery", async () => {
  const fearow = {...bySpecies.fearow, fast: "PECK"};
  const quag = {...bySpecies.quagsire, fast: "MUD_SHOT"};

  // Case A: 502 after server applied Turn 1; user tapped fast while Turn 1 was in flight.
  {
    const s = createTeamSession(mkHandoff(fearow, quag), {gamemasterPath: OVERLAY_GM, seed: 1, practiceSwipe: true});
    const h = createFrontendHarness(s, {autotap: false, rttMs: 120, failPlan: {1: {status: 502, applyOnServer: true}}});
    await h.advanceTime(1500);
    h.ctx.chooseBattleAction("fast"); // Turn 1 pre-tap
    await h.advanceTime(560); // t=2060ms: Turn 1 request in flight (returns 502 at 2120ms)
    h.ctx.chooseBattleAction("fast"); // fresh mobile tap during in-flight request!
    await h.advanceTime(1600);
    const steps = h.log.filter(x => x.ev === "server_step");
    assert.equal(steps[0].action, "fast");
    assert.equal(steps[1].action, "wait");
    assert.equal(steps[2].action, "fast", "fresh tap during 502 must survive recovery and fire Peck #2 on Turn 3");
  }

  // Case B: 502 BEFORE server applied Turn 1; user tapped fast while Turn 1 was in flight.
  {
    const s = createTeamSession(mkHandoff(fearow, quag), {gamemasterPath: OVERLAY_GM, seed: 1, practiceSwipe: true});
    const h = createFrontendHarness(s, {autotap: false, rttMs: 120, failPlan: {1: {status: 502, applyOnServer: false}}});
    await h.advanceTime(1500);
    h.ctx.chooseBattleAction("fast");
    await h.advanceTime(560);
    h.ctx.chooseBattleAction("fast");
    await h.advanceTime(1100);
    const steps = h.log.filter(x => x.ev === "server_step");
    assert.equal(steps[0].action, "fast", "fresh tap during unapplied 502 must fire Peck #1 on recovered Turn 1");
  }
});

test("frontend rejects duplicate or regressing-revision step and state responses without HUD drift", async () => {
  const fearow = {...bySpecies.fearow, fast: "PECK"};
  const quag = {...bySpecies.quagsire, fast: "MUD_SHOT"};

  // Duplicate/non-advancing revision returned by step must trigger recovery instead of overwriting HUD
  {
    const s = createTeamSession(mkHandoff(fearow, quag), {gamemasterPath: OVERLAY_GM, seed: 1, practiceSwipe: true});
    const h = createFrontendHarness(s, {
      autotap: true, rttMs: 20,
      corruptStep: (n, snap, req) => n === 2 ? {...snap, revision: req.revision} : snap,
    });
    await h.advanceTime(2700);
    assert.ok(h.log.some(x => x.ev === "api_state"), "non-advancing step revision must trigger syncState recovery");
    assert.equal(h.ctx.current.revision, 2, "recovered authoritative revision");
    assert.equal(h.ctx.current.observation.own.team[0].energy_points, 8, "authoritative energy without phantom gain");
  }

  // Regressing revision returned by syncState must never roll back current HUD state
  {
    const s = createTeamSession(mkHandoff(fearow, quag), {gamemasterPath: OVERLAY_GM, seed: 1, practiceSwipe: true});
    const h = createFrontendHarness(s, {
      autotap: true, rttMs: 20,
      corruptState: (n, snap) => ({...snap, revision: 0}),
    });
    await h.advanceTime(2600);
    assert.equal(h.ctx.current.revision, 2);
    const pending = h.ctx.syncState(h.ctx.current.battle_id, "manual");
    const caught = pending.then(() => null, err => err);
    await h.advanceTime(50);
    const err = await caught;
    assert.ok(err && typeof err.message === "string", "regressing syncState must reject");
    assert.equal(h.ctx.current.revision, 2, "stale state response must not regress revision");
    assert.equal(h.ctx.stale, true, "remains stale after rejected regression");
  }
});

test("frontend queues ready charged move (not 1 energy below) and ready switch during 2T-5T cooldown", async () => {
  const fearow = {...bySpecies.fearow, fast: "PECK"};
  const quag = {...bySpecies.quagsire, fast: "MUD_SHOT"};

  // Full charged move (energy = 40 == cost 40) queued during 2T Peck cooldown fires on Turn 3
  {
    const s = createTeamSession(mkHandoff(fearow, quag), {
      gamemasterPath: OVERLAY_GM, seed: 1, initial: [[{energy_points: 40}], []], practiceSwipe: true,
    });
    const h = createFrontendHarness(s, {autotap: false, rttMs: 20});
    await h.advanceTime(1500);
    h.ctx.chooseBattleAction("fast"); // T1 starts Peck
    await h.advanceTime(700); // T2 cooldown (legal=['wait'], energy=40)
    assert.equal(h.ctx.actionButtons.get("charge_0").disabled, false, "ready charge button must stay enabled during cooldown");
    assert.equal(h.ctx.actionButtons.get("switch_1").disabled, false, "ready switch button must stay enabled during cooldown");
    h.ctx.chooseBattleAction("charge_0");
    await h.advanceTime(1200);
    const steps = h.log.filter(x => x.ev === "server_step");
    assert.equal(steps[2].action, "charge_0", "queued charge_0 during cooldown must execute on Turn 3");
  }

  // One energy below cost (34 < 35 for Aqua Tail) must remain disabled and unqueueable during cooldown
  {
    const s = createTeamSession(mkHandoff(quag, fearow), {
      gamemasterPath: OVERLAY_GM, seed: 1, initial: [[{energy_points: 34}], []], practiceSwipe: true,
    });
    const h = createFrontendHarness(s, {autotap: false, rttMs: 20});
    await h.advanceTime(1500);
    h.ctx.chooseBattleAction("fast"); // T1 starts Mud Shot (energy still 34 on T2 until resolve)
    await h.advanceTime(700); // T2 cooldown (energy=34 < 35)
    assert.equal(h.ctx.actionButtons.get("charge_0").disabled, true, "34 energy must keep Aqua Tail (35) disabled");
    h.ctx.chooseBattleAction("charge_0");
    assert.equal(h.ctx.queuedInput, null, "unaffordable Aqua Tail must not queue");
  }
});

test("updateFighters tracks latest charge_announced and clears stale fast start across switches", () => {
  const uiSrc = fs.readFileSync(path.join(ROOT, "pvpoke_team_battle_ui.py"), "utf8");
  const visualMod = fs.readFileSync(path.join(ROOT, "practice/fast-count/fast-hit-visual.mjs"), "utf8")
    .replace("export function selectFastHitVisual(", "function selectFastHitVisual(");
  const start = uiSrc.indexOf("function clearImpact(id)");
  const end = uiSrc.indexOf("function localPrompt(", start);
  const nodes = {};
  const launches = [], impacts = [], centers = [];
  const ctx = {
    performance: {now: () => 0}, setTimeout: () => 1, clearTimeout() {},
    matchMedia: () => ({matches: false}), document: {hidden: false},
    $: id => (nodes[id] ??= {style: {}, dataset: {}, animate: () => ({cancel() {}})}),
    t: ja => ja, move: id => id, moves: movesCatalog,
    current: {battle_id: "b", revision: 0}, lastVisual: null, fastSyncBoundary: null, pausedAt: null,
    impacts: new Map(), pendingSounds: new Map(), openingAudioCycle: 1,
    centerGoUntil: 0, centerMove: null, centerTimer: null, centerChargeSeq: null,
    fighterIdentity() {}, showFighterEffect() {}, cancelFighterEffect() {},
    playBattleCue(kind, actor, key) { if (kind === "windup") launches.push([actor, key]); },
    playAttack() {}, settleFastCount() {},
  };
  vm.createContext(ctx);
  vm.runInContext(visualMod + "\n" + uiSrc.slice(start, end), ctx);
  ctx.showCenterMoves = fresh => centers.push(fresh.map(e => [e.seq, e.kind]));
  const origImpact = ctx.drawAttackImpact;
  ctx.drawAttackImpact = (ev, r) => { impacts.push([ev.actor, ev.seq, ev.move_id]); return origImpact(ev, r); };

  const view = (rev, turn, events, fast_timing, ownSpecies = "azumarill", oppSpecies = "quagsire") => {
    ctx.current.revision = rev;
    return ctx.updateFighters(
      {turn, recent_events: events, fast_timing, opponent: {active_species: oppSpecies}},
      {species: ownSpecies, combatant_id: ownSpecies, hp: 100},
      {hp_bucket_5pct: 20},
    );
  };
  // Opening
  view(0, 1, [], []);
  // T1: Azumarill starts 3T Bubble (started_turn=1, turns=3 -> covers T1..T3)
  view(1, 2, [], [{actor: "self", turns: 3, left: 2, started_turn: 1}], "azumarill");
  const launchesBeforeSwitch = launches.length;
  // T2: Switch to Skarmory (also 3T AIR_SLASH)
  const sw = {seq: 1, turn: 2, kind: "switch", actor: "self", species: "skarmory", previous_species: "azumarill", forced: false};
  view(2, 3, [sw], [], "skarmory");
  // T3: Skarmory lands a fast hit on turn 3 (inside old Azumarill's [1, 4) window!)
  const hit = {seq: 2, turn: 3, kind: "fast", actor: "self", species: "skarmory", move_id: "AIR_SLASH", shielded: false};
  view(3, 3, [sw, hit], [], "skarmory");
  assert.equal(launches.length, launchesBeforeSwitch + 1, "switched-in Pokemon must not inherit outgoing fast-start launch");

  // Two charge_announced events in same 24-event window: second announcement tracked as announcedSeq
  const ann1 = {seq: 3, turn: 4, kind: "charge_announced", actor: "opponent", species: "quagsire"};
  const chg1 = {seq: 4, turn: 4, kind: "charged", actor: "opponent", species: "quagsire", move_id: "AQUA_TAIL", shielded: true};
  const ann2 = {seq: 5, turn: 10, kind: "charge_announced", actor: "opponent", species: "quagsire"};
  view(4, 5, [sw, hit, ann1, chg1], [], "skarmory");
  view(5, 10, [sw, hit, ann1, chg1, ann2], [], "skarmory");
  assert.equal(ctx.lastVisual.announcedSeq, 5, "announcedSeq must track latest charge_announced, not first");
});

test("queued charge is consumed on the first eligible tick even when server replies arrive after scheduled tick", async () => {
  const fearow = {...bySpecies.fearow, fast: "PECK"};
  const quag = {...bySpecies.quagsire, fast: "MUD_SHOT"};

  // Case A: RTT=650ms (> TURN_MS=500ms) on both T1 and T2; charge_0 queued during T2 cooldown
  // and followed by a rapid #battle-tap ('fast') during the slow T2 reply.
  {
    const s = createTeamSession(mkHandoff(fearow, quag), {
      gamemasterPath: OVERLAY_GM, seed: 1, initial: [[{energy_points: 40}], []], practiceSwipe: true,
    });
    const h = createFrontendHarness(s, {autotap: false, rttMs: 650});
    await h.advanceTime(1500);
    h.ctx.chooseBattleAction("fast"); // T1 pre-tap
    await h.advanceTime(1250); // t=2750ms: T1 sent at 2000ms, reply arrived late at 2650ms (>2500ms); now on T2 cooldown
    assert.equal(h.ctx.current.observation.turn, 2);
    assert.deepEqual(h.ctx.current.observation.legal_actions, ["wait"]);
    h.ctx.chooseBattleAction("charge_0"); // queue Drill Peck during cooldown
    assert.equal(h.ctx.queuedInput?.action, "charge_0");
    await h.advanceTime(650); // t=3400ms: T2 sent at 3150ms, still in flight (arrives late at 3800ms > 3650ms)
    h.ctx.chooseBattleAction("fast"); // rapid tap during slow reply must NOT overwrite queued charge_0
    assert.equal(h.ctx.queuedInput?.action, "charge_0");
    await h.advanceTime(1700); // T2 reply at 3800ms -> next eligible tick at 4300ms -> T3 reply at 4950ms
    const steps = h.log.filter(x => x.ev === "server_step");
    assert.deepEqual(steps.slice(0, 3).map(x => [x.turnBefore, x.action]), [
      [1, "fast"], [2, "wait"], [3, "charge_0"],
    ], "queued charge_0 must fire on Turn 3 (first eligible tick) after late replies");
  }

  // Case B: charge_0 queued while T1 is in flight (RTT=650ms), retained through late T2 cooldown (RTT=650ms),
  // and exact RTT=500ms tie boundary also consumes charge_0 on Turn 3.
  for (const rtt of [650, 500]) {
    const s = createTeamSession(mkHandoff(fearow, quag), {
      gamemasterPath: OVERLAY_GM, seed: 1, initial: [[{energy_points: 40}], []], practiceSwipe: true,
    });
    const h = createFrontendHarness(s, {autotap: false, rttMs: rtt});
    await h.advanceTime(1500);
    h.ctx.chooseBattleAction("fast"); // T1 pre-tap
    await h.advanceTime(700); // t=2200ms: T1 request in flight (sent at 2000ms)
    h.ctx.chooseBattleAction("charge_0"); // queue while T1 in flight
    await h.advanceTime(3200);
    const steps = h.log.filter(x => x.ev === "server_step");
    assert.deepEqual(steps.slice(0, 3).map(x => [x.turnBefore, x.action]), [
      [1, "fast"], [2, "wait"], [3, "charge_0"],
    ], `RTT=${rtt}ms must consume queued charge_0 on Turn 3 (first eligible tick)`);
  }
});

test("rapid opening taps before OPENING_MS emit zero early steps and zero CPU-only opening turns", async () => {
  const fearow = {...bySpecies.fearow, fast: "PECK"};
  const quag = {...bySpecies.quagsire, fast: "MUD_SHOT"};
  const s = createTeamSession(mkHandoff(fearow, quag), {gamemasterPath: OVERLAY_GM, seed: 1, practiceSwipe: true});
  const h = createFrontendHarness(s, {autotap: false, rttMs: 20});

  for (const tMs of [200, 500, 900, 1400, 1950]) {
    await h.advanceTime(tMs - h.getNow());
    h.ctx.chooseBattleAction("fast");
  }
  assert.equal(h.log.filter(x => x.ev === "server_step").length, 0, "zero steps before OPENING_MS=2000ms");
  assert.equal(h.ctx.current.revision, 0);

  await h.advanceTime(100); // t=2050ms: Turn 1 sent at 2000ms, reply at 2020ms
  const stepsAfterT1 = h.log.filter(x => x.ev === "server_step");
  assert.equal(stepsAfterT1.length, 1, "exactly one Turn 1 step at OPENING_MS");
  assert.equal(stepsAfterT1[0].action, "fast", "player Turn 1 action is fast");
  assert.deepEqual(h.ctx.current.observation.fast_timing, [
    {actor: "self", turns: 2, left: 1, started_turn: 1},
    {actor: "opponent", turns: 2, left: 1, started_turn: 1},
  ], "both Fearow and Quagsire start Fast #1 symmetrically on Turn 1 (no CPU-only opening step)");

  await h.advanceTime(550); // t=2600ms: Turn 2 resolves both Fast #1s symmetrically
  assert.deepEqual(h.log.filter(x => x.ev === "server_step")[1].E, [8, 9], "both land Fast #1 on Turn 2");
});
