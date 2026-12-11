'use strict';

const assert = require('node:assert/strict');
const {spawnSync} = require('node:child_process');
const http = require('node:http');
const {chromium} = require('playwright');

const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const pageHtml = spawnSync(python, ['-c',
  'from pvpoke_meta_investment_ui import HTML; import sys; sys.stdout.buffer.write(HTML.encode())'
], {encoding: 'utf8'});
assert.equal(pageHtml.status, 0, pageHtml.stderr);

const key = 'local-investment-test';
const builds = {
  a: {species: 'sableye_mega', moves: ['SHADOW_CLAW', 'FOUL_PLAY', 'POWER_GEM'], ivs: [0, 15, 15], level: 24.5, cp: 1499, mega_level: 3},
  b: {species: 'sableye', moves: ['SHADOW_CLAW', 'FOUL_PLAY', 'POWER_GEM'], ivs: [0, 15, 15], level: 48, cp: 1499},
  c: {species: 'newcomer', moves: ['SHADOW_CLAW', 'FOUL_PLAY', 'POWER_GEM'], ivs: [0, 15, 15], level: 35, cp: 1492},
};
const row = {fastMoves: ['SHADOW_CLAW'], chargedMoves: ['FOUL_PLAY', 'POWER_GEM']};
const species = {
  sableye_mega: {...row, name_ja: 'メガヤミラミ', base_species: 'sableye', extraChargedMoves: ['NIGHT_SHADE_PLUS']},
  sableye: {...row, name_ja: 'ヤミラミ'},
  newcomer: {...row, name_ja: '新規サンプル'},
};
const submitted = [];
let metaSHA = 'a'.repeat(64);
let jobId = 0;
let cancelled = false;
let hold = false;

function send(response, status, body) {
  response.writeHead(status, {'Content-Type': 'application/json'});
  response.end(JSON.stringify(body));
}

const server = http.createServer(async (request, response) => {
  if (request.url === '/app/meta-investment') {
    response.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'});
    return response.end(pageHtml.stdout);
  }
  if (request.headers.authorization !== 'Bearer ' + key) {
    return send(response, 401, {error: 'Unauthorized'});
  }
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  const body = JSON.parse(Buffer.concat(chunks).toString());
  switch (request.url) {
    case '/app-api/meta-investment/catalog':
      return send(response, 200, {species, moves: {}, limits: {targets: 8, opponents: 60},
        meta: [
          {id: 'investment-reference:great_mega', league: 'great_mega', current: true, cp: 1500,
            name: '参照メガGL', rows: 1, sha256: metaSHA},
          {id: 'investment-reference:great', league: 'great', current: true, cp: 1500,
            name: '通常GL', rows: 1, sha256: 'c'.repeat(64)},
        ]});
    case '/app-api/meta-investment/start':
      submitted.push(body);
      cancelled = false;
      return send(response, 200, {job_id: String(++jobId)});
    case '/app-api/meta-investment/cancel':
      cancelled = true;
      return send(response, 200, {cancel_requested: true});
    case '/app-api/meta-investment/status':
      if (cancelled) return send(response, 200, {status: 'cancelled'});
      if (hold) return send(response, 200, {status: 'running', progress: 42});
      return send(response, 200, {status: 'done', progress: 100, result: {
        league: 'great_mega', version: 'meta-investment-v1', calculation_version: 'd'.repeat(64),
        calculated_at: '2026-12-05T00:00:00Z',
        meta: {name: '参照メガGL', id: 'investment-reference:great_mega', sha256: metaSHA,
          updated_at: '2026-12-01', freshness: '現行シーズンの参照メタ', rows_used: 1, rows_total: 1,
          selection: '全掲載技構成', source_url: 'https://example.com/meta'},
        weighting: {label: '暫定（シミュレーション・等重み）'},
        labels: builds,
        items: [
          {kind: 'mega', species: 'sableye_mega', status: 'evaluated', need_percent: 32.5, baseline: 'b',
            comparisons: ['b'], points: {coverage: 20, unique: 7.5, improvement: 5},
            rating_delta: 29, win_rate_delta: 0.2, weighted_win_rate: 0.4, baseline_win_rate: 0.2,
            unfavorable_improvement: 0.25, matchups: [{opponent: 'c', shields: [1, 1], weight: 1,
              rating: 550, comparison_ratings: {b: 401}}],
            build: {id: 'a', species: 'sableye_mega', fast: 'SHADOW_CLAW', charged1: 'FOUL_PLAY', charged2: 'POWER_GEM'}},
          {kind: 'new_species', species: 'newcomer', status: 'unavailable', need_percent: null, reason: '対面結果が不足しています'},
        ],
      }});
    case '/app-api/meta-investment/personal':
      return send(response, 200, {items: [{index: 0, acquire_percent: 0, train_percent: 32.5,
        reason: '目標個体を所持'}]});
    default:
      return send(response, 404, {});
  }
});

(async () => {
  server.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  let browser;
  try {
    browser = await chromium.launch({headless: true,
      executablePath: process.env.STRATEGY_CHROMIUM_PATH || '/usr/bin/google-chrome',
      args: ['--no-sandbox', '--disable-dev-shm-usage']});
    const width = Number(process.argv[2] || 390);
    const page = await browser.newPage({viewport: {width, height: 844}, isMobile: true, hasTouch: true, deviceScaleFactor: 1});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('http://127.0.0.1:' + server.address().port + '/app/meta-investment');
    await page.fill('#key', key);
    await page.locator('#login button').click();
    await page.locator('#workspace').waitFor({state: 'visible'});
    await page.selectOption('#league', 'great');
    assert.equal(await page.locator('#meta').inputValue(), 'investment-reference:great');
    await page.selectOption('#league', 'great_mega');
    assert.equal(await page.locator('#meta').inputValue(), 'investment-reference:great_mega');
    const candidate = page.getByLabel('評価する種族・フォルム').first();
    await candidate.fill('メガヤミラミ (sableye_mega)');
    await candidate.blur();
    assert.equal(await page.getByLabel('基準候補').first().inputValue(), 'sableye');
    await page.getByRole('button', {name: '評価候補を追加'}).click();
    await page.getByLabel('変更種別').nth(1).selectOption('new_species');
    await page.getByLabel('評価する種族・フォルム').nth(1).fill('newcomer');
    await page.getByLabel('基準候補').nth(1).fill('sableye');
    await page.getByRole('button', {name: '必要度を計算'}).click();
    await page.getByText('一般 32.5%').waitFor();
    await page.getByText('個人　確保 0.0% / 育成 32.5% · 目標個体を所持').waitFor();
    await page.getByText('算出不可', {exact: true}).waitFor();
    await page.getByText('暫定（シミュレーション・等重み）', {exact: false}).waitFor();
    await page.getByText('内訳・比較条件・対面を見る').click();
    await page.getByText('対面勝率差').waitFor();
    const link = await page.getByText('この構成を個体値厳選で開く').getAttribute('href');
    assert.match(link, /investment_species=sableye_mega/);
    assert.match(link, /investment_league=great_mega/);
    assert.equal(submitted[0].targets.length, 2);
    assert.equal(submitted[0].meta_sha256, 'a'.repeat(64));
    if (process.env.INVESTMENT_TEST_SCREENSHOT) {
      await page.screenshot({path: process.env.INVESTMENT_TEST_SCREENSHOT, fullPage: true});
    }
    await candidate.fill('sableye_mega');
    await candidate.blur();
    await page.locator('#stale').waitFor({state: 'visible'});
    metaSHA = 'b'.repeat(64);
    hold = true;
    await page.getByRole('button', {name: '必要度を計算'}).click();
    await page.getByRole('button', {name: '計算を中止'}).click();
    await page.getByText('計算を中止しました。').waitFor();
    assert.equal(submitted[1].meta_sha256, metaSHA);
    assert.equal(await page.evaluate(() => document.body.scrollWidth <= window.innerWidth), true);
    assert.deepEqual(errors, []);
    console.log('Mobile investment browser contract PASS (' + width + 'px)');
  } finally {
    if (browser) await browser.close();
    server.close();
  }
})().catch(error => {console.error(error);process.exitCode = 1;});
