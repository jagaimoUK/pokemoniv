"use strict";
// Real mobile browser (320px / 390px) regression for Fearow vs Quagsire cadence,
// 502/duplicate-revision recovery with in-flight taps, cooldown charge queuing,
// and mid-battle reload safety against the real pvpoke_team_battle_ui.py page
// and real pvpoke_rl_team_native.js engine.
const assert = require("node:assert/strict");
const {spawn, execFileSync} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..");
process.env.PVP_PVPOKE_SOURCE = path.join(ROOT, "vendor/pvpoke");

const {createTeamSession} = require(path.join(ROOT, "pvpoke_rl_team_native.js"));
const {advance} = require(path.join(ROOT, "pvpoke_team_practice_review.js"));
const {loadMaster} = require(path.join(ROOT, "pvpoke_node_matrix.js"));

const FIXTURE_GM = path.join(__dirname, "fixtures", "strategy_gamemaster.json");
const FIXTURE_ROWS = require(path.join(__dirname, "fixtures", "strategy_rows.json"));
const bySpecies = Object.fromEntries(FIXTURE_ROWS.map(r => [r.species, r]));

loadMaster(FIXTURE_GM);
const gm = GameMaster.getInstance();

const HTML = execFileSync("python", ["-B", "-c",
  "import sys,pvpoke_team_battle_ui as ui;sys.stdout.buffer.write(ui.HTML.encode())"],
  {cwd: ROOT, encoding: "utf8"});

const sleep = ms => new Promise(r => setTimeout(r, ms));

function findBrowser() {
  const candidates = [
    process.env.CHROME_BIN,
    process.env.BROWSER_BIN,
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
  ].filter(Boolean);
  for (const bin of candidates) {
    if (fs.existsSync(bin)) return bin;
  }
  throw new Error("No Chromium/Chrome/Edge binary found; set CHROME_BIN");
}

function createNativeBattleServer() {
  let session = null;
  let battleSeq = 0;
  let activeBattleId = null;
  let rev = 0;
  let stepCounter = 0;
  let stateCounter = 0;
  let serverLog = [];
  let cfg = {delayMs: 25, catalogDelayMs: 0, failStep: null, duplicateStep: null};

  const catalogSpecies = {};
  for (const p of gm.data.pokemon) {
    catalogSpecies[p.speciesId] = {
      name: p.speciesName, name_ja: p.speciesName,
      fastMoves: p.fastMoves, chargedMoves: p.chargedMoves,
      tags: p.tags || [], dex: p.dex,
    };
  }
  const catalogMoves = {};
  for (const m of gm.data.moves) {
    catalogMoves[m.moveId] = {
      name: m.name, name_ja: m.name, type: m.type, power: m.power,
      energy: m.energy, energyGain: m.energyGain, cooldown: m.cooldown,
    };
  }

  function publicObs() {
    const view = session?.observe(0);
    return view ? {...view, fast_timing: session.fastTiming()} : null;
  }

  function buildHandoff(ownLead, oppLead) {
    const fillers = [bySpecies.azumarill, bySpecies.clodsire, bySpecies.skarmory, bySpecies.wigglytuff];
    const pick = (lead, side) => {
      const used = new Set([lead.species]);
      const bench = [];
      for (const f of fillers) {
        if (!used.has(f.species) && bench.length < 2) {
          used.add(f.species);
          bench.push({...f, combatant_id: `${side}_b${bench.length}`, roster_clause_id: f.species});
        }
      }
      return [{...bySpecies[lead.species], ...lead, combatant_id: `${side}_0`, roster_clause_id: lead.species}, ...bench];
    };
    return {
      schema: "rl-private-3v3-handoff-v1", ruleset_id: "cp1500-lv50-v1",
      own_team: pick(ownLead, "own"), opponent_team: pick(oppLead, "opp"),
    };
  }

  const server = http.createServer((req, res) => {
    const pathname = new URL(req.url, "http://127.0.0.1").pathname;
    if (req.method === "GET" && pathname === "/app/team-battle") {
      res.writeHead(200, {"Content-Type": "text/html; charset=utf-8"});
      res.end(HTML);
      return;
    }
    let body = "";
    req.on("data", c => body += c);
    req.on("end", async () => {
      const data = body ? JSON.parse(body) : {};
      const sendJson = (code, obj) => {
        res.writeHead(code, {"Content-Type": "application/json"});
        res.end(JSON.stringify(obj));
      };
      if (req.url === "/app-api/party/list") return sendJson(200, {items: []});
      if (req.url === "/app-api/catalog") {
        if (cfg.catalogDelayMs > 0) await sleep(cfg.catalogDelayMs);
        return sendJson(200, {species: catalogSpecies, moves: catalogMoves});
      }
      if (req.url === "/app-api/team-battle/close") {
        if (!data.battle_id || data.battle_id === activeBattleId) { session = null; activeBattleId = null; }
        return sendJson(200, {ok: true});
      }
      if (req.url === "/app-api/team-battle/start") {
        session = createTeamSession(buildHandoff(data.own_members[0], data.opponent_members[0]), {
          gamemasterPath: FIXTURE_GM, seed: 1, practiceCramorant: true, practiceSwipe: true,
        });
        activeBattleId = "c".repeat(28) + String(++battleSeq).padStart(4, "0");
        rev = 0; stepCounter = 0; stateCounter = 0; serverLog = [];
        return sendJson(200, {
          schema: "team-battle-v1", battle_id: activeBattleId, revision: rev,
          mode: "quick_three", status: "battle", observation: publicObs(), result: null,
        });
      }
      if (req.url === "/app-api/team-battle/state") {
        if (!session || !activeBattleId || data.battle_id !== activeBattleId) {
          return sendJson(404, {error: "stale battle_id"});
        }
        stateCounter++;
        const obs = publicObs();
        return sendJson(200, {
          schema: "team-battle-v1", battle_id: activeBattleId, revision: rev,
          mode: "quick_three", status: obs ? "battle" : "terminated",
          observation: obs, result: obs ? null : session.response().info,
        });
      }
      if (req.url === "/app-api/team-battle/step") {
        if (!session || !activeBattleId || data.battle_id !== activeBattleId) {
          return sendJson(404, {error: "stale battle_id"});
        }
        const reqSession = session;
        const reqBattleId = activeBattleId;
        const reqCfg = cfg;
        const stepNum = stepCounter + 1;
        stepCounter = stepNum;
        const waitMs = typeof reqCfg.delayMs === "function" ? reqCfg.delayMs(stepNum, data.action) : reqCfg.delayMs;
        if (waitMs > 0) await sleep(waitMs);
        if (session !== reqSession || activeBattleId !== reqBattleId) {
          return sendJson(404, {error: "battle reset while step in flight"});
        }
        if (data.revision !== rev) return sendJson(409, {error: "Battle revision has changed"});
        const beforeT = session.observe(0)?.turn;
        const fail = reqCfg.failStep && reqCfg.failStep.at === stepNum ? reqCfg.failStep : null;
        if (fail && !fail.applyOnServer) {
          serverLog.push({stepCounter: stepNum, turnBefore: beforeT, action: data.action, status: fail.status, applied: false});
          return sendJson(fail.status, {error: "synthetic pre-apply error"});
        }
        const result = advance(session, data.action);
        rev++;
        const obs = publicObs();
        const rep = session.privateReplay();
        const p0 = rep.state.sides[0].team[rep.state.sides[0].active_slot];
        const p1 = rep.state.sides[1].team[rep.state.sides[1].active_slot];
        serverLog.push({
          stepCounter: stepNum, turnBefore: beforeT, turnAfter: obs?.turn ?? null, rev,
          action: data.action, phase: obs?.phase ?? "end",
          p0E: p0.energy_points, p1E: p1.energy_points,
        });
        if (fail && fail.applyOnServer) {
          return sendJson(fail.status, {error: "synthetic lost reply"});
        }
        const payloadRev = reqCfg.duplicateStep === stepNum ? data.revision : rev;
        return sendJson(200, {
          schema: "team-battle-v1", battle_id: reqBattleId, revision: payloadRev,
          mode: "quick_three", status: obs ? "battle" : "terminated",
          observation: obs, result: obs ? null : result.info,
        });
      }
      sendJson(404, {error: "not found"});
    });
  });

  return {
    server,
    resetCase(next = {}) {
      session = null;
      activeBattleId = null;
      rev = 0;
      stepCounter = 0;
      stateCounter = 0;
      serverLog = [];
      cfg = {delayMs: 25, catalogDelayMs: 0, failStep: null, duplicateStep: null, ...next};
    },
    inspect() {
      return {
        battleId: activeBattleId, rev, stepCounter, stateCounter,
        log: serverLog.slice(), replay: session?.privateReplay() ?? null,
      };
    },
  };
}

const fearowTeam = [
  {species: "fearow", fast: "PECK", charged1: "DRILL_PECK", charged2: "DRILL_RUN"},
  {species: "azumarill", fast: "BUBBLE", charged1: "ICE_BEAM", charged2: "PLAY_ROUGH"},
  {species: "clodsire", fast: "POISON_STING", charged1: "STONE_EDGE", charged2: "EARTHQUAKE"},
];
const quagsireTeam = [
  {species: "quagsire", fast: "MUD_SHOT", charged1: "AQUA_TAIL", charged2: "STONE_EDGE"},
  {species: "skarmory", fast: "AIR_SLASH", charged1: "SKY_ATTACK", charged2: "BRAVE_BIRD"},
  {species: "wigglytuff", fast: "CHARM", charged1: "ICY_WIND", charged2: "SWIFT"},
];

async function runWidth(width, url, backend) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), `battle-cadence-cdp-${width}-`));
  const child = spawn(findBrowser(), [
    "--headless=new", "--no-sandbox", "--disable-gpu", "--mute-audio", "--disable-background-networking",
    "--disable-sync", "--disable-extensions", "--disable-component-update",
    "--no-first-run", "--no-default-browser-check",
    "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
    "--disable-background-timer-throttling",
    "--remote-debugging-port=0", `--user-data-dir=${dir}`, "about:blank",
  ], {windowsHide: true, stdio: ["ignore", "ignore", "pipe"]});
  const exited = once(child, "exit");
  let socket, send;
  try {
    const wsUrl = await new Promise((done, fail) => {
      const timeout = setTimeout(() => fail(new Error("browser startup timeout")), 15000);
      child.stderr.on("data", chunk => {
        const m = chunk.toString().match(/DevTools listening on (ws:\/\/127\.0\.0\.1:\d+\/devtools\/browser\/[^\s]+)/);
        if (m) { clearTimeout(timeout); done(m[1]); }
      });
      exited.then(() => { clearTimeout(timeout); fail(new Error("browser exited early")); }, fail);
    });
    socket = new WebSocket(wsUrl);
    await once(socket, "open");
    let id = 0;
    const pending = new Map();
    socket.onmessage = e => {
      const msg = JSON.parse(e.data);
      if (msg.method === "Inspector.targetCrashed" || msg.method === "Target.targetCrashed") {
        console.error(`${width}px CDP target crashed:`, msg);
      }
      pending.get(msg.id)?.(msg);
      pending.delete(msg.id);
    };
    send = (method, params = {}, sessionId) => new Promise((done, fail) => {
      const transportMs = method === "Input.dispatchTouchEvent" ? 65000 : 20000;
      const timeout = setTimeout(() => fail(new Error(`${method} timeout ${(params.expression || params.type || "").slice(0, 90)}`)), transportMs);
      pending.set(++id, msg => {
        clearTimeout(timeout);
        if (msg.error) fail(new Error(msg.error.message));
        else done(msg.result);
      });
      socket.send(JSON.stringify({id, method, params, ...(sessionId ? {sessionId} : {})}));
    });

    const product = (await send("Browser.getVersion")).product;
    const {targetId} = await send("Target.createTarget", {url: "about:blank"});
    const {sessionId} = await send("Target.attachToTarget", {targetId, flatten: true});
    const call = (m, p) => send(m, p, sessionId);
    await call("Page.enable");
    await call("Runtime.enable");
    await call("Page.bringToFront");
    await call("Emulation.setDeviceMetricsOverride", {width, height: 844, deviceScaleFactor: 1, mobile: true});
    await call("Emulation.setTouchEmulationEnabled", {enabled: true, maxTouchPoints: 5});

    const evalJs = async expr => {
      const r = await call("Runtime.evaluate", {expression: expr, returnByValue: true, awaitPromise: true});
      if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
      return r.result.value;
    };
    const tapSelector = async selector => {
      const pt = await evalJs(`(() => {
        const el = document.querySelector(${JSON.stringify(selector)});
        el.scrollIntoView({block: 'center', behavior: 'instant'});
        const r = el.getBoundingClientRect();
        return {x: Math.round(r.left + r.width * 0.5), y: Math.round(r.top + r.height * 0.35)};
      })()`);
      await call("Input.dispatchTouchEvent", {type: "touchStart", touchPoints: [pt]});
      await call("Input.dispatchTouchEvent", {type: "touchEnd", touchPoints: []});
      await sleep(30);
    };

    const waitEvent = (method, ms = 25000) => new Promise((done, fail) => {
      const timeout = setTimeout(() => fail(new Error(`${method} event timeout`)), ms);
      const onMsg = e => {
        const msg = JSON.parse(e.data);
        if (msg.method === method && (!msg.sessionId || msg.sessionId === sessionId)) {
          clearTimeout(timeout);
          socket.removeEventListener("message", onMsg);
          done(msg.params);
        }
      };
      socket.addEventListener("message", onMsg);
    });

    async function waitForCondition(label, predicate, timeoutMs = 10000, intervalMs = 20) {
      const deadline = Date.now() + timeoutMs;
      let last = null;
      while (Date.now() < deadline) {
        last = await predicate();
        if (last?.ok) return last;
        await sleep(intervalMs);
      }
      assert.fail(`${width}px ${label} timed out: ${JSON.stringify(last)}`);
    }

    let navSeq = 0;
    async function startBattle(caseName, own, opp, autotap = false, serverCfg = {}) {
      // 1. Stop any running battle timers and tear down the previous document before
      // resetting server state so no in-flight response from a prior case can bleed over.
      const curHref = await evalJs("location.href").catch(() => "about:blank");
      if (curHref !== "about:blank") {
        await evalJs("try { if (typeof stopBattleClock === 'function') stopBattleClock({reset: true}); } catch {}").catch(() => {});
        const blankEv = waitEvent("Page.loadEventFired");
        await call("Page.navigate", {url: "about:blank"});
        await blankEv;
        await waitForCondition(`${caseName} teardown to about:blank`, async () => {
          const href = await evalJs("location.href").catch(() => null);
          return {ok: href === "about:blank", href};
        }, 5000, 15);
      }

      backend.resetCase(serverCfg);

      // 2. Navigate to a unique per-case URL and wait for the new document + full
      // loadParties/catalog completion (loaded && !busy && setup visible && editors built).
      const expectedUrl = `${url}?case=${++navSeq}&name=${encodeURIComponent(caseName)}`;
      const loadedEv = waitEvent("Page.loadEventFired");
      await call("Page.navigate", {url: expectedUrl});
      await loadedEv;
      await waitForCondition(`${caseName} setup readiness`, async () => {
        return await evalJs(`(() => {
          const setup = typeof $ === 'function' ? $('setup') : null;
          const ok = location.href === ${JSON.stringify(expectedUrl)}
            && document.readyState === 'complete'
            && typeof loaded !== 'undefined' && loaded === true
            && typeof busy !== 'undefined' && busy === false
            && typeof catalog === 'object' && catalog !== null && Object.keys(catalog).length > 0
            && typeof moves === 'object' && moves !== null && Object.keys(moves).length > 0
            && Boolean(setup) && !setup.hidden
            && Array.isArray(quickOwnSlots) && quickOwnSlots.length === 3
            && Array.isArray(quickCpuSlots) && quickCpuSlots.length === 3;
          return {
            ok, href: location.href, readyState: document.readyState,
            loaded: typeof loaded !== 'undefined' ? loaded : null,
            busy: typeof busy !== 'undefined' ? busy : null,
            catalogCount: typeof catalog === 'object' && catalog ? Object.keys(catalog).length : 0,
            setupHidden: setup ? setup.hidden : null,
          };
        })()`).catch(e => ({ok: false, err: e.message}));
      }, 10000, 20);

      // 3. Configure synthetic teams, instrument impacts/errors, and wait until #quick-start is enabled.
      await evalJs(`(() => {
        localStorage.setItem('battle-ui-swipe-default', 'off');
        window.__impacts = [];
        window.__pageErrors = [];
        window.addEventListener('error', e => window.__pageErrors.push(e.message));
        const _orig = drawAttackImpact;
        drawAttackImpact = function(ev, rev) {
          window.__impacts.push({actor: ev.actor, move: ev.move_id, turn: ev.turn, seq: ev.seq, rev});
          return _orig.apply(this, arguments);
        };
        $('practice-format').value = 'quick';
        $('quick-opponent').value = 'custom';
        updateSetupControls();
        applyRowsToEditor('quick-own-slots', quickOwnSlots, ${JSON.stringify(own)}, false);
        applyRowsToEditor('quick-cpu-slots', quickCpuSlots, ${JSON.stringify(opp)}, false);
        updateSetupControls();
        $('autotap').checked = ${Boolean(autotap)};
        $('swipe-opt').checked = false;
      })()`);

      await waitForCondition(`${caseName} quick-start enabled`, async () => {
        return await evalJs(`(() => {
          const btn = $('quick-start');
          return {
            ok: Boolean(btn) && !btn.disabled && !busy && !$('setup').hidden,
            disabled: btn?.disabled ?? null,
            busy,
            setupHidden: $('setup')?.hidden ?? null,
            status: $('status')?.textContent ?? '',
          };
        })()`).catch(e => ({ok: false, err: e.message}));
      }, 5000, 15);

      // 4. Start the battle and explicitly assert that THIS case's fresh battle started.
      await evalJs("$('quick-start').click()");
      const started = await waitForCondition(`${caseName} battle started`, async () => {
        const srv = backend.inspect();
        const ui = await evalJs(`(() => ({
          status: current?.status ?? null,
          battleId: current?.battle_id ?? null,
          revision: current?.revision ?? null,
          turn: current?.observation?.turn ?? null,
          phase: current?.observation?.phase ?? null,
          busy,
          battleHidden: $('battle')?.hidden ?? null,
          setupHidden: $('setup')?.hidden ?? null,
          statusText: $('status')?.textContent ?? '',
          errors: window.__pageErrors || [],
        }))()`).catch(e => ({err: e.message}));
        const ok = Boolean(srv.battleId)
          && ui.status === "battle"
          && ui.battleId === srv.battleId
          && ui.revision === 0
          && ui.turn === 1
          && !ui.busy
          && ui.battleHidden === false
          && ui.setupHidden === true
          && Array.isArray(ui.errors) && ui.errors.length === 0;
        return {ok, ui, srvBattleId: srv.battleId, srvRev: srv.rev, srvStep: srv.stepCounter};
      }, 6000, 15);
      assert.deepEqual(started.ui.errors, [], `${width}px ${caseName} page errors at start`);
      assert.equal(started.ui.battleId, started.srvBattleId, `${width}px ${caseName} fresh battle_id matches backend`);
      assert.equal(started.ui.battleHidden, false, `${width}px ${caseName} battle surface visible`);

      const fits = await evalJs("document.documentElement.scrollWidth <= innerWidth");
      assert.equal(fits, true, `${width}px ${caseName} viewport horizontal overflow`);
      return started.srvBattleId;
    }

    // Case 0: Rapid touch pointer input during OPENING_MS sends zero early steps
    // and produces zero CPU-only opening turns (both Fearow and Quagsire start on T1).
    await startBattle("case0-opening", fearowTeam, quagsireTeam, false, {delayMs: 25});
    await sleep(200);
    await tapSelector("#battle-tap");
    await sleep(250);
    await tapSelector("#battle-tap");
    await sleep(250);
    await tapSelector("#battle-tap");
    assert.equal(backend.inspect().stepCounter, 0, `${width}px case0 no step before OPENING_MS`);
    for (let i = 0; i < 35; i++) {
      await sleep(120);
      if (backend.inspect().rev >= 2) break;
    }
    const c0 = backend.inspect();
    assert.equal(c0.log.length >= 2, true, `${width}px case0 reached Turn 2 resolve`);
    assert.equal(c0.log[0].action, "fast", `${width}px case0 Turn 1 action is fast via opening touch pointer`);
    assert.equal(c0.log[0].turnBefore, 1, `${width}px case0 first step is Turn 1`);
    assert.deepEqual([c0.log[1].p0E, c0.log[1].p1E], [8, 9], `${width}px case0 symmetric Turn 2 resolve (no CPU-only opening step)`);

    // Case 1: Fearow vs Quagsire with 502 lost reply (applied on server) on Turn 1 + fresh mobile tap in-flight
    await startBattle("case1-502", fearowTeam, quagsireTeam, false, {
      delayMs: n => n === 1 ? 220 : 25,
      failStep: {at: 1, status: 502, applyOnServer: true},
    });
    await sleep(900);
    await tapSelector("#battle-tap"); // pre-tap during countdown -> Turn 1 'fast'
    // Wait for the exact moment Turn 1 step arrives at server (still sleeping 220ms before returning 502)
    await waitForCondition("case1 Turn 1 in-flight", async () => {
      const srv = backend.inspect();
      return {ok: srv.stepCounter === 1, stepCounter: srv.stepCounter, rev: srv.rev};
    }, 4000, 10);
    await tapSelector("#battle-tap"); // fresh tap while Turn 1 is guaranteed in flight!
    // Continue tapping through Turn 9 (shield prompt for Quagsire Aqua Tail)
    for (let i = 0; i < 22; i++) {
      await sleep(320);
      const st = await evalJs("({phase: current?.observation?.phase, turn: current?.observation?.turn})");
      if (st.phase === "shield") break;
      await tapSelector("#battle-tap");
    }
    const c1 = backend.inspect();
    const c1Ui = await evalJs("({rev: current.revision, turn: current.observation.turn, phase: current.observation.phase, energy: current.observation.own.team[0].energy_points, impacts: window.__impacts, errors: window.__pageErrors})");
    assert.deepEqual(c1Ui.errors, [], `${width}px case1 page errors`);
    assert.equal(c1.stateCounter >= 1, true, `${width}px case1 recovered via /state`);
    assert.equal(c1Ui.phase, "shield", `${width}px case1 reached Quagsire Aqua Tail shield prompt`);
    assert.equal(c1Ui.turn, 9, `${width}px case1 Aqua Tail arrived at Turn 9 (never premature)`);
    assert.equal(c1Ui.energy, 32, `${width}px case1 Fearow landed all 4 Pecks (32e) with zero dropped turn after 502`);
    assert.equal(c1.log[2].action, "fast", `${width}px case1 Turn 3 fired fast after 502 recovery`);
    assert.equal(new Set(c1Ui.impacts.map(x => x.seq)).size, c1Ui.impacts.length, `${width}px case1 no duplicate impact seq`);

    // Case 2: Duplicate step revision response triggers syncState and keeps HUD authoritative with zero phantom energy
    await startBattle("case2-dup-rev", fearowTeam, quagsireTeam, true, {delayMs: 25, duplicateStep: 2});
    for (let i = 0; i < 25; i++) {
      await sleep(300);
      const phase = await evalJs("current?.observation?.phase");
      if (phase === "shield") break;
    }
    const c2 = backend.inspect();
    const c2Ui = await evalJs("({rev: current.revision, turn: current.observation.turn, energy: current.observation.own.team[0].energy_points, errors: window.__pageErrors})");
    assert.deepEqual(c2Ui.errors, [], `${width}px case2 page errors`);
    assert.equal(c2.stateCounter >= 1, true, `${width}px case2 duplicate revision triggered syncState`);
    assert.equal(c2Ui.turn, 9, `${width}px case2 Aqua Tail on Turn 9`);
    assert.equal(c2Ui.energy, 32, `${width}px case2 authoritative Fearow energy 32 (no phantom energy)`);

    // Case 3: Reversed sides — Player Quagsire (MUD_SHOT, AQUA_TAIL) queues Aqua Tail during 2T cooldown,
    // with catalog delayed 30ms (proving setup readiness never races loadParties) and Turn 10 reply
    // intentionally arriving LATE (650ms > TURN_MS=500ms) while user taps #battle-tap!
    await startBattle("case3-late-charge", quagsireTeam, fearowTeam, true, {
      catalogDelayMs: 30,
      delayMs: n => n === 10 ? 650 : 20,
    });
    let saw36 = false, queuedDuringCooldown = false, tappedFastDuringLateReply = false, spentAfter = null, sawCmpShield = false;
    for (let i = 0; i < 60; i++) {
      await sleep(200);
      const st = await evalJs(`(() => {
        const obs = current?.observation;
        const own = obs?.own?.team?.[obs.own.active_slot];
        const btn = document.querySelector('[data-action=charge_0]');
        return {phase: obs?.phase, turn: obs?.turn, energy: own?.energy_points, legal: obs?.legal_actions || [], disabled: btn?.disabled, queued: queuedInput?.action ?? null, busy};
      })()`);
      if (st.phase === "shield" && st.legal.includes("shield_yes")) {
        sawCmpShield = true;
        await evalJs("document.querySelector('[data-action=shield_yes]').click()");
        continue;
      }
      if (st.phase === "turn" && st.energy < 35) assert.equal(st.disabled, true, `${width}px Aqua Tail disabled below 35e`);
      if (st.energy === 36) saw36 = true;
      // Wait for Turn 10 (cooldown turn of 5th Mud Shot, legal=['wait'], energy=36 >= 35)
      if (saw36 && st.phase === "turn" && st.legal.length === 1 && st.legal[0] === "wait" && !queuedDuringCooldown) {
        assert.equal(st.disabled, false, `${width}px ready Aqua Tail stays enabled during 2T cooldown`);
        await evalJs("document.querySelector('[data-action=charge_0]').click()");
        queuedDuringCooldown = true;
      } else if (queuedDuringCooldown && st.busy && !tappedFastDuringLateReply) {
        // Rapid touch during the 650ms late T10 reply must not overwrite queued charge_0.
        await tapSelector("#battle-tap");
        tappedFastDuringLateReply = true;
      }
      if (queuedDuringCooldown && st.energy < 35) {
        spentAfter = st;
        break;
      }
    }
    const c3 = backend.inspect();
    assert.equal(queuedDuringCooldown, true, `${width}px queued Aqua Tail during 2T cooldown`);
    assert.equal(tappedFastDuringLateReply, true, `${width}px rapid tap occurred while 650ms late T10 reply was in flight`);
    assert.equal(sawCmpShield, true, `${width}px Fearow won Turn-11 CMP before Quagsire Aqua Tail`);
    assert.equal(c3.log[10].action, "charge_0", `${width}px queued charge_0 consumed on Turn 11 (first eligible tick after 650ms late T10 reply)`);
    assert.ok(spentAfter && spentAfter.energy === 10, `${width}px Aqua Tail fired on T11 after 5th Mud Shot (45-35=10), got ${JSON.stringify(spentAfter)}`);

    // Case 4: Reload mid-battle does not double-step server revision
    const beforeReload = backend.inspect().rev;
    const reloadedEv = waitEvent("Page.loadEventFired");
    await call("Page.reload");
    await reloadedEv;
    await waitForCondition("case4 reload readiness", async () => {
      return await evalJs(`(() => ({
        ok: document.readyState === 'complete' && typeof loaded !== 'undefined' && loaded === true && typeof busy !== 'undefined' && busy === false && !$('setup').hidden && $('battle').hidden,
        readyState: document.readyState,
        loaded: typeof loaded !== 'undefined' ? loaded : null,
        busy: typeof busy !== 'undefined' ? busy : null,
        setupHidden: $('setup')?.hidden ?? null,
        battleHidden: $('battle')?.hidden ?? null,
      }))()`).catch(e => ({ok: false, err: e.message}));
    }, 10000, 20);
    const afterReload = backend.inspect().rev;
    assert.equal(afterReload, beforeReload, `${width}px reload must not emit stray steps`);

    console.log(`${product} ${width}px mobile cadence regression PASS (opening pointer, 502 recovery, duplicate-rev guard, late-reply cooldown charge queue, reload safety)`);
    await send("Target.closeTarget", {targetId});
  } finally {
    if (send) await send("Browser.close").catch(() => {});
    else child.kill();
    socket?.close();
    await exited;
    try { fs.rmSync(dir, {recursive: true, force: true}); } catch {}
  }
}

(async () => {
  const backend = createNativeBattleServer();
  await new Promise(r => backend.server.listen(0, "127.0.0.1", r));
  const url = `http://127.0.0.1:${backend.server.address().port}/app/team-battle`;
  try {
    const arg = process.argv.find(a => a.startsWith("--width="));
    const widths = arg ? [Number(arg.slice(8))] : [320, 390];
    for (const width of widths) await runWidth(width, url, backend);
  } finally {
    backend.server.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
