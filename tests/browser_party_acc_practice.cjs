"use strict";

const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const readline = require("node:readline");
const { chromium } = require("playwright");
const fixtureRows = require("./fixtures/strategy_rows.json");

const transferKey = "pvpoke-select-practice-transfer-v1";
const startPath = "/app-api/team-battle/start";

function toCard(row, level) {
  const { species, fast, charged1, charged2, atk, def, hp } = row;
  return { species, fast, charged1, charged2, atk, def, hp, level_override: level };
}

function comparisonFixture(members) {
  const own = members.map((row, i) => toCard(row, row.level_override ?? fixtureRows[i].level));
  const enemy = fixtureRows.map((row, i) => toCard(
    { ...row, atk: i + 1, def: 14 - i, hp: 12 - i }, row.level - 1.5,
  ));
  const ownIds = own.map((_, i) => "own-" + i);
  const foeIds = enemy.map((_, i) => "foe-" + i);
  const cardIds = [...ownIds, ...foeIds];
  const labels = Object.fromEntries([...own, ...enemy].map((row, i) => [
    cardIds[i], {
      species: row.species, moves: [row.fast, row.charged1, row.charged2],
      ivs: [row.atk, row.def, row.hp], level: row.level_override, cp: 1400,
    },
  ]));
  const basic = [2, 0, 1];
  const alternative = [3, 5, 4];
  const enemyOrders = [[5, 2, 3], [4, 1, 0], [3, 0, 2]];
  const outcome = (role, roster, outcomes) => ({
    role, order: roster.map(i => ownIds[i]), outcomes, draws: 0, uncomputed: 0,
    wins: outcomes.filter(x => x === "W").length,
    losses: outcomes.filter(x => x === "L").length,
  });
  const primary = outcome("standard", basic, ["L", "L", "W"]);
  const alternate = outcome("alternative", alternative, ["L", "W", "W"]);
  const reference = [0, 2, 1];
  return {
    own, enemy, basic, alternative, reference, enemyOrders,
    result: {
      kind: "strategic_preview", labels, teams: [ownIds],
      origins: [{ source: "input", pairs: [] }],
      aggregate: { environments: [primary] },
      fields: [{
        id: "selected", meta_total: 6, meta_used: 6, shadow_meta: 0, eligible: 6,
        matches: [{
          source: "meta", foe: foeIds, panel: enemyOrders.map(order => order.map(i => foeIds[i])),
          plans: [{
            results: [primary, alternate, primary, alternate],
            extra: outcome("standard", reference, ["L", "W", "W"]),
            structures: {}, remedies: ["remaining", "selection", "other"],
            tags: [["ABB"], ["ABX"], ["XAB"]],
          }],
        }],
      }],
    },
  };
}

async function verifyWidth(browser, conf, width) {
  const context = await browser.newContext({ viewport: { width, height: 844 } });
  try {
    const page = await context.newPage();
    const starts = [];
    const writes = [];
    const requests = [];
    const errors = [];
    let fixture;
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => {
      const path = new URL(request.url()).pathname;
      if (path === startPath) starts.push(request.postDataJSON());
      if (path === "/app-api/party/save") writes.push(path);
    });
    await page.addInitScript(key => {
      if (location.pathname === "/app/team-battle") {
        window.accIncomingTransfer = { hash: location.hash, packet: sessionStorage.getItem(key) };
      }
    }, transferKey);
    // Only the comparison computation is synthetic. The UI job lifecycle,
    // handoff, destination editor and explicit battle start use the real app.
    await page.route("**/app-api/party/start", async route => {
      const request = route.request().postDataJSON();
      assert.equal(request.strategic_preview, true);
      assert.equal(request.mode, "analyze");
      assert.equal(request.members.length, 6);
      requests.push(request);
      fixture = comparisonFixture(request.members);
      const result = fixture.result;
      const match = result.fields[0].matches[0];
      if (width === 390) {
        // A second roster with distinct levels must not inherit the saved party reference.
        fixture.own = fixture.own.map(row => ({ ...row, level_override: row.level_override - 0.5 }));
        result.teams.push(result.teams[0].map((id, i) => {
          result.labels[id+"-alt"] = { ...result.labels[id], level: fixture.own[i].level_override };
          return id+"-alt";
        }));
        result.origins.push({source: "comparison", pairs: []});
        const alt = structuredClone(match.plans[0]);
        for (const row of [...new Set([...alt.results, alt.extra])]) row.order = row.order.map(id => id+"-alt");
        alt.difference = alt.results.map(() => ({ improved: [], worse: [], draws_lost: [], unresolved: 0 }));
        alt.results[0].outcomes = ["L", "D", "W"];
        alt.results[0].draws = 1;
        alt.results[0].losses = 1;
        alt.extra.outcomes = ["W", "W", "L"];
        alt.extra.wins = 2;
        alt.extra.losses = 1;
        alt.practice_references = [
          { index: 1, clocks: [1, 0], lead_drops: [],
            difference: { improved: [1], worse: [], draws_lost: [] } },
          { index: 2, clocks: [0, 0], lead_drops: [{ lead: match.panel[2][0], before: 5, after: 0 }],
            difference: { improved: [0, 1], worse: [2], draws_lost: [] } },
        ];
        match.plans.push(alt);
        const field = result.fields[0];
        result.labels.meta_only = { ...result.labels[match.foe[1]] };
        field.lost_answers = [{ target: "meta_only", members: result.teams[0].slice(0, 2), shields: [1] }];
        field.sole_answers = [{ target: "meta_only", members: result.teams[0].slice(0, 2),
          sole: result.teams[1][0], shields: [2] }];
      }
      result.fields[0].trials = {unique: 15, executed: 10, cached: 5, completed: 14, pending: 1};
      if (requests.length > 1) result.fields[0].trials = {unique: 15, executed: 1, cached: 14, completed: 15, pending: 0};
      await route.fulfill({ json: { job_id: "acc-practice-fixture" } });
    });
    await page.route("**/app-api/party/status", async route => {
      assert.equal(route.request().postDataJSON().job_id, "acc-practice-fixture");
      await route.fulfill({ json: { job_id: "acc-practice-fixture", status: "done", result: fixture.result } });
    });

    await page.goto(conf.url + "/app/party");
    await page.locator("#key").fill(conf.key);
    await page.locator("#login").click();
    await page.waitForSelector("#workspace:not([hidden])");
    await page.getByRole("button", { name: "切り替え・保存", exact: true }).click();
    await page.selectOption("#saved", await page.locator("#saved option").nth(1).getAttribute("value"));
    await page.locator("#load").click();
    await page.getByText("読み込みました", { exact: false }).first().waitFor();
    await page.getByRole("dialog", { name: "パーティを保存・切り替え" })
      .getByRole("button", { name: "閉じる", exact: true }).click();
    await page.locator("#fieldJump").click();
    await page.getByText("入力済みの6体で選出を比較します。", {exact:true}).waitFor();
    await page.locator("#fieldRun").click();
    await page.locator("#partyFieldResult .field-summary").filter({hasText:"決着・引分 14件"}).waitFor();
    assert(await page.locator("#calcDock").isHidden());
    await page.getByRole("button", {name:"未計算の対戦を再開"}).click();
    await page.locator("#partyFieldResult .field-summary").filter({hasText:"決着・引分 15件"}).waitFor();
    await page.locator("#partyFieldResult").getByText(/再利用 14件/).waitFor();
    assert.equal(requests.length, 2);
    assert.deepEqual(requests[0], requests[1]);
    if (width === 390) {
      await page.getByText(/②では勝てる担当がいません/).waitFor();
      await page.getByText(/①の複数の対策/).waitFor();
    }
    await page.getByRole("button", {name:"この相手6体で選出練習"}).click();
    await page.locator("#practicePick").getByText(/補完比較で選んだ相手6体/).waitFor();
    await page.locator('[data-tab="compose"]').first().click();

    const useReference = width === 390;
    const summary = page.getByText("苦手な相手の3体を指定して練習", { exact: true }).last();
    if (useReference) {
      const referenceSummary = page.getByText("参考（相手が標準戦術の場合）", { exact: true });
      const reference = referenceSummary.locator("..");
      const buttons = reference.getByRole("button", { name: "この参考選出で試す", includeHidden: true });
      assert.equal(await buttons.count(), 2);
      assert(await buttons.last().isHidden());
      await referenceSummary.click();
      const risk = reference.locator(".field-line").filter({ hasText: /相手先発 .*5勝 → 0勝/ });
      await risk.getByRole("button", { name: "この参考選出で試す" }).click();
    } else await summary.click();
    const training = summary.locator("..");
    const ownChoice = training.getByRole("combobox", { name: "練習する自分の選出", exact: true });
    const enemyChoice = training.getByRole("combobox", { name: "練習する相手の選出", exact: true });
    assert.equal(await enemyChoice.locator("option").count(), useReference ? 3 : 2);
    if (useReference) assert.match(await enemyChoice.locator("option").nth(1).innerText(), /基本で引分/);
    assert.equal(await ownChoice.inputValue(), useReference ? "2" : "0");
    assert.equal(await enemyChoice.inputValue(), useReference ? "2" : "0");
    const ownOrder = useReference ? fixture.reference : fixture.basic;
    const foeOrder = fixture.enemyOrders[useReference ? 2 : 0];
    const payload = {
      quick_three: true,
      own_members: ownOrder.map(i => fixture.own[i]),
      opponent_members: foeOrder.map(i => fixture.enemy[i]),
    };
    assert.deepEqual(starts, []);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await Promise.all([
      page.waitForURL(url => url.pathname === "/app/team-battle"),
      training.getByRole("button", { name: "この組み合わせで対戦を練習", exact: true }).click(),
    ]);
    await page.getByText("選出の仮の相手を設定しました。通常GLを最初から練習します。", { exact: true }).waitFor();
    assert.deepEqual(starts, [], "Entering the prefilled editor must not start a battle");

    const entry = await page.evaluate(key => ({
      ...window.accIncomingTransfer, consumed: sessionStorage.getItem(key), currentHash: location.hash,
    }), transferKey);
    assert.match(entry.hash, /^#selection-practice=[0-9a-f-]{36}$/);
    assert.equal(entry.consumed, null);
    assert.equal(entry.currentHash, "");
    assert.deepEqual(JSON.parse(entry.packet).payload, payload);
    if (useReference) assert.equal(JSON.parse(entry.packet).source, null);
    assert.equal(await page.locator("#practice-format").inputValue(), "quick");
    assert.equal(await page.locator("#quick-opponent").inputValue(), "custom");
    const editor = await page.evaluate(() => ({
      own: validateCustomRoster(quickOwnSlots, { requireAll: true }),
      opponent: validateCustomRoster(quickCpuSlots, { requireAll: true }),
    }));
    for (const [side, selector, expected] of [
      ["own", "#quick-own-slots", payload.own_members],
      ["opponent", "#quick-cpu-slots", payload.opponent_members],
    ]) {
      assert.equal(editor[side].ok, true);
      assert.deepEqual(editor[side].members, expected, side + " species, moves, IVs and levels");
      const slots = page.locator(selector + " .builder-slot");
      assert.equal(await slots.count(), 3);
      for (const [i, row] of expected.entries()) {
        const slot = slots.nth(i);
        assert(await slot.locator(".slot-species").isEditable());
        assert.equal(await slot.locator(".slot-fast").inputValue(), row.fast);
        assert.equal(await slot.locator(".slot-c1").inputValue(), row.charged1);
        assert.equal(await slot.locator(".slot-c2").inputValue(), row.charged2);
      }
    }
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));

    const start = page.locator("#quick-start");
    assert(await start.isEnabled());
    const [response] = await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === startPath), start.click(),
    ]);
    const battle = await response.json();
    assert.equal(response.status(), 200, JSON.stringify(battle));
    assert.deepEqual(starts, [payload]);
    assert.equal(battle.status, "battle");
    assert.equal(battle.observation.turn, 1);
    assert.deepEqual(battle.observation.own.team.map(row => row.species), payload.own_members.map(row => row.species));
    assert.equal(battle.observation.opponent.active_species, payload.opponent_members[0].species);
    const [closed] = await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === "/app-api/team-battle/close"),
      page.locator("#close").click(),
    ]);
    assert.equal(closed.status(), 200);
    assert.deepEqual(writes, []);
    assert.deepEqual(errors, []);
    console.log(width, "PASS ACC practice", useReference ? "reference selection" : "basic selection");
  } finally {
    await context.close();
  }
}

async function main() {
  const env = {
    ...process.env, PVP_TEAM_BATTLE_ENABLED: "1", PARTY_TEST_NATIVE_BATTLE: "1", PYTHONUTF8: "1",
  };
  delete env.TASK34_APPROVED_DATA_DIR;
  const server = spawn("python", ["tests/party_strategy_fixture_server.py"], {
    env, stdio: ["ignore", "pipe", "pipe"],
  });
  const logs = [];
  server.stderr.on("data", chunk => logs.push(String(chunk)));
  const output = readline.createInterface({ input: server.stdout });
  let browser;
  try {
    const conf = await Promise.race([
      once(output, "line").then(([line]) => JSON.parse(line)),
      once(server, "exit").then(([code]) => { throw Error("Fixture exited with " + code); }),
    ]);
    browser = await chromium.launch(process.env.STRATEGY_CHROMIUM_PATH
      ? { headless: true, executablePath: process.env.STRATEGY_CHROMIUM_PATH }
      : { headless: true, channel: "msedge" });
    for (const width of [320, 390]) await verifyWidth(browser, conf, width);
  } catch (error) {
    console.error(logs.join("").slice(-3500));
    throw error;
  } finally {
    output.close();
    await browser?.close();
    server.kill();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
