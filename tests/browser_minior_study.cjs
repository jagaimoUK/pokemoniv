"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

(async () => {
  assert(process.argv[2], "Provide a generated study HTML");
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN, args: ["--no-sandbox"]});
  try {
    for (const width of [320, 390]) {
      const page = await browser.newPage({viewport: {width, height: 844}, isMobile: true});
      const errors = [], external = [];
      page.on("pageerror", error => errors.push(error.message));
      page.on("request", request => {if (/^https?:/.test(request.url())) external.push(request.url());});
      await page.route(/^https?:/, route => route.abort());
      await page.goto(pathToFileURL(path.resolve(process.argv[2])).href);
      const start = page.locator("#study-start"), next = page.locator("#study-next");
      const scene = page.locator("#study-scene"), select = page.locator("#study-review");
      const now = page.locator("#study-now .matchup-card"), then = page.locator("#study-then .matchup-card");
      assert(!await scene.isVisible());
      assert.equal(await page.locator("main:visible").count(), 1);
      await start.click();
      const compare = async regex => {
        assert(await now.isVisible() && await then.isVisible());
        assert.match(await now.textContent(), regex);
        assert.equal(await now.textContent(), await then.textContent());
      };
      await compare(/流星フォルム.*回数は不明/s);
      await next.click();
      await compare(/流星フォルム.*回数は不明/s);
      await next.click();
      await compare(/コアフォルム.*回数は不明/s);
      let steps = 3;
      while (await next.isEnabled() && steps < 40) {
        await next.click();
        steps++;
        await compare(/コアフォルム/);
      }
      assert(!await next.isEnabled());
      await compare(/Power Gem|パワージェム/);
      assert.doesNotMatch(await now.textContent(), /Ancient Power|げんしのちから|Skarmory|Wigglytuff/);
      await select.selectOption("1");
      assert.match(await then.textContent(), /流星フォルム.*回数は不明/s);
      assert.match(await now.textContent(), /コアフォルム/);
      await start.click();
      assert.equal(await select.locator("option").count(), 1);
      await compare(/流星フォルム.*回数は不明/s);
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      assert.deepEqual(errors, []);
      assert.deepEqual(external, []);
      console.log(width + "px: " + steps + " scenes, same review card, hidden observations excluded, zero HTTP");
      await page.close();
    }
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
