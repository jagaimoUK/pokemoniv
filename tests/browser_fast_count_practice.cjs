const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const { readFile } = require("node:fs/promises");
const path = require("node:path");
const { test } = require("node:test");
const { chromium } = require("playwright");

const root = path.join(__dirname, "..");
const entry = "/practice/fast-count/";
const catalog = "/data/flashcard_catalog.json";
const types = new Map([
  [entry, ["practice/fast-count/index.html", "text/html"]],
  [entry + "practice.js", ["practice/fast-count/practice.js", "text/javascript"]],
  [entry + "practice.css", ["practice/fast-count/practice.css", "text/css"]],
  [catalog, ["data/flashcard_catalog.json", "application/json"]],
]);

async function fixture(context) {
  const server = createServer(async (req, res) => {
    const asset = types.get(req.url);
    if (!asset) return res.writeHead(404).end();
    try {
      const data = await readFile(path.join(root, asset[0]));
      res.writeHead(200, { "Content-Type": asset[1] }).end(data);
    } catch {
      res.writeHead(500).end();
    }
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  context.after(() => server.closeAllConnections());
  context.after(() => new Promise((resolve) => server.close(resolve)));
  const browser = await chromium.launch({
    executablePath: process.env.BROWSER_BIN || undefined,
    args: ["--no-sandbox"],
  });
  context.after(() => browser.close());
  return { browser, url: "http://127.0.0.1:" + server.address().port + entry };
}

async function testPage(fx, screen) {
  const page = await fx.browser.newPage({
    viewport: { width: screen, height: 780 }, reducedMotion: "reduce",
  });
  await page.addInitScript(() => {
    Math.random = () => .4; // Seven pulses, not part of the app API.
    window.practiceSounds = 0;
    class TestAudioContext {
      state = "suspended";
      currentTime = 0;
      destination = {};
      resume() { this.state = "running"; return Promise.resolve(); }
      createOscillator() {
        return {
          frequency: {}, connect: (volume) => volume,
          start: () => { window.practiceSounds++; }, stop() {}, disconnect() {},
        };
      }
      createGain() {
        return {
          connect() {}, disconnect() {},
          gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} },
        };
      }
    }
    window.AudioContext = TestAudioContext;
  });
  await page.clock.install();
  await page.goto(fx.url);
  return page;
}

test("narrow mobile layout, actual move catalog, pulse cadence and error/score", async (t) => {
  const fx = await fixture(t);
  const page = await testPage(fx, 320);
  const start = page.locator("#start");
  const answer = page.locator("#answer");
  const button = page.getByRole("button", { name: "答え合わせ" });
  await page.locator("#move option").first().waitFor({ state: "attached" });
  await page.waitForFunction(() => !document.querySelector("#start").disabled);
  const inputCatalog = JSON.parse(await readFile(path.join(root, catalog), "utf8"));
  const expected = Object.entries(inputCatalog.moves)
    .filter(([, m]) => m.turns === 1 && m.cost === 0 && m.gain > 0)
    .map(([id]) => id).sort();
  assert.ok(expected.length > 1);
  const actual = await page.locator("#move option").evaluateAll((opts) => opts.map((o) => o.value).sort());
  assert.deepEqual(actual, expected);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  await page.evaluate(() => {
    window.pulseTimes = [];
    const cue = document.querySelector("#signal");
    new MutationObserver(() => {
      if (cue.hasAttribute("data-active")) window.pulseTimes.push(performance.now());
    }).observe(cue, { attributeFilter: ["data-active"] });
  });
  assert.equal(await page.locator("#sound").isChecked(), false);
  await start.click();
  assert.equal(await answer.isVisible(), false);
  await page.clock.runFor(4000);
  assert.equal(await answer.isVisible(), false);
  await page.clock.runFor(650);
  assert.equal(await answer.isVisible(), true);
  const timings = await page.evaluate(() => pulseTimes);
  assert.equal(timings.length, 7);
  assert.ok(timings.slice(1).every((ms, n) => ms - timings[n] === 500));
  assert.equal(await page.evaluate(() => practiceSounds), 0);
  await button.click();
  assert.match(await page.locator("#result").textContent(), /整数/);
  await answer.fill("5");
  await button.click();
  assert.match(await page.locator("#result").textContent(), /正解は7回.*−2回/);
  assert.match(await page.locator("#score").textContent(), /0 \/ 1問/);

  await page.locator("#sound").check();
  await page.locator("#speed").selectOption("800");
  await start.click();
  await page.clock.runFor(6600);
  await answer.fill("7");
  await button.click();
  assert.match(await page.locator("#score").textContent(), /1 \/ 2問.*50%/);
  const [slow, soundCount, animations] = await page.evaluate(() =>
    [pulseTimes.slice(7), practiceSounds, document.querySelector("#signal").getAnimations().length]);
  assert.equal(slow.length, 7);
  assert.ok(slow.slice(1).every((ms, n) => ms - slow[n] === 800));
  assert.equal(soundCount, 7); // Web Audio API calls; speaker output is an on-device check.
  assert.equal(animations, 0);
});

test("interrupted rounds do not reveal or count; missing catalog fails visibly", async (t) => {
  const fx = await fixture(t);
  const page = await testPage(fx, 390);
  const start = page.locator("#start");
  await start.click();
  await page.clock.runFor(1000);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await page.clock.runFor(10000);
  assert.match(await page.locator("#status").textContent(), /中断/);
  assert.equal(await page.locator("#answer").isVisible(), false);
  assert.match(await page.locator("#score").textContent(), /まだ回答はありません/);
  assert.equal(await start.isEnabled(), true);

  await page.route("**/flashcard_catalog.json", (route) => route.fulfill({ status: 503, body: "" }));
  await page.reload();
  await page.waitForFunction(() => document.querySelector("#status").textContent.includes("読み込めません"));
  assert.equal(await start.isEnabled(), false);
});
