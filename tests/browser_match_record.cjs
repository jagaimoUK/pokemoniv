const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');

const key = 'browser-test-' + 'x'.repeat(40);
const fixture = String.raw`
import os
import sys
from http.server import ThreadingHTTPServer
from tempfile import TemporaryDirectory
from threading import Thread
import pvpoke_mcp_remote as gateway

with TemporaryDirectory() as directory, ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler) as server:
    os.environ["PVP_ARCHIVE_DIR"] = directory
    gateway.APP_ORIGIN = f"http://127.0.0.1:{server.server_port}"
    Thread(target=server.serve_forever, daemon=True).start()
    print(server.server_port, flush=True)
    sys.stdin.read()
    server.shutdown()
`;

async function main() {
  const server = spawn(process.env.PYTHON_BIN || 'python', ['-B', '-c', fixture], {
    env: {...process.env, PVP_API_KEY: key, AUTH0_ISSUER: '', PVP_MATCH_RECORD_ENABLED: '1'},
  });
  let log = '';
  server.stderr.on('data', chunk => { log = (log + chunk).slice(-4000); });
  const lines = createInterface({input: server.stdout});
  let browser;
  try {
    const item = await lines[Symbol.asyncIterator]().next();
    assert.match(item.value ?? log, /^\d+$/);
    const origin = 'http://127.0.0.1:' + item.value;
    browser = await chromium.launch({executablePath: process.env.CHROME_BIN, args: ['--no-sandbox']});
    const page = await browser.newPage({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/app/party');
    await Promise.all([
      page.waitForURL(origin + '/app/match-record'),
      page.getByRole('link', {name: '対戦記録', exact: true}).tap(),
    ]);
    const save = page.getByRole('button', {name: '保存', exact: true});
    const notes = page.getByLabel('メモ', {exact: true});
    const result = text => page.getByText(text, {exact: true}).waitFor();
    const sample = '<img src=x> 合成メモ';
    await save.tap();
    await result('接続キーまたは認証トークンを入力してください。');
    await page.getByLabel('接続キーまたは認証トークン').fill(key);
    await page.getByLabel('対戦日', {exact: true}).fill('2026-12-08');
    await page.getByLabel('結果', {exact: true}).selectOption('win');
    await notes.fill(sample);
    const [created] = await Promise.all([
      page.waitForResponse(origin + '/app-api/match-record'),
      save.tap(),
    ]);
    assert.equal(created.status(), 201);
    await result('保存しました。');
    assert.equal(await page.locator('#record-key').inputValue(), '');
    await save.tap();
    await result('同じ内容が保存済みです。');
    await notes.fill('別内容');
    await save.tap();
    await result('同じIDに異なる対戦記録があります');
    await page.getByRole('button', {name: 'このIDの記録を確認'}).tap();
    await result('記録を取得しました。');
    assert.equal(await page.locator('#stored-outcome').textContent(), '勝ち');
    assert.equal(await page.locator('#stored-date').textContent(), '2026-12-08');
    assert.equal(await page.locator('#stored-notes').textContent(), sample);
    assert.equal(await page.locator('#stored-record img').count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    const seed = async (record) => {
      const response = await page.request.post(origin + '/app-api/match-record', {
        headers: {Authorization: 'Bearer ' + key},
        data: {record: {source: 'manual', ...record}},
      });
      assert.equal(response.status(), 201);
    };
    await seed({battle_id: 'undated-test', outcome: 'loss'});
    await seed({battle_id: 'before-test', played_at: '2026-12-07', outcome: 'loss',
      set_id: 'fixture-set', set_position: 1});
    await seed({battle_id: 'inside-test', played_at: '2026-12-08', outcome: 'draw',
      set_id: 'fixture-set', set_position: 2, set_status: 'complete'});
    await page.getByText('期間・セット別集計', {exact: true}).tap();
    const current = page.locator('#statistics-result');
    const collect = page.getByRole('button', {name: '集計する', exact: true});
    const start = page.getByLabel('開始日（含む）');
    const end = page.getByLabel('終了日（含まない）');
    await start.fill('2026-12-08');
    await end.fill('2026-12-08');
    await collect.tap();
    await result('終了日は開始日より後にしてください。');
    assert.equal(await current.isVisible(), false);
    await end.fill('2026-12-09');
    await collect.tap();
    await result('集計しました。');
    assert.match(await page.locator('#statistics-observed').innerText(), /2件（1勝・0敗・1分）。勝率：50%/);
    assert.match(await page.locator('#statistics-observed').innerText(), /日付不明：1件/);
    assert.match(await page.locator('#statistics-observed').innerText(), /fixture-set：未完（期間内の一部のみ）/);
    assert.match(await page.locator('#statistics-simulated').innerText(), /データなし（分母 0件）/);
    assert.doesNotMatch(await current.innerText(), /合成メモ/);
    await page.setViewportSize({width: 320, height: 800});
    await start.fill('2026-12-09');
    await end.fill('2026-12-10');
    await collect.tap();
    await result('集計しました。');
    assert.match(await page.locator('#statistics-observed').innerText(), /期間内：0件.*データなし/);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
    assert.equal(await page.evaluate(value =>
      [localStorage, sessionStorage].some(storage => JSON.stringify(storage).includes(value)), key), false);
    assert.deepEqual(errors, []);
    console.log('match record: mobile navigation, authentication, save, retry, conflict and readback PASS');
  } finally {
    if (browser) await browser.close();
    lines.close();
    if (server.exitCode === null && server.signalCode === null) {
      const closed = once(server, 'close');
      server.stdin.end();
      await closed;
    }
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
