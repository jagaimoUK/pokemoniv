'use strict';

const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright');

const fixture = execFileSync('python', ['-B','-c',
 'import sys; from make_visual_review_fixture import make_mp4; sys.stdout.buffer.write(make_mp4())'], {
 cwd:__dirname, maxBuffer:48 * 1024 * 1024,
});

async function verifyLayout(page, width) {
 const errors = await page.evaluate(() => {
  const problems = [];
  const root = document.querySelector('.video-review-timeline');
  const {left,right} = root.getBoundingClientRect();
  for (const item of root.querySelectorAll('button,.vr-action,.vr-metric,.vr-move')) {
   const box = item.getBoundingClientRect();
   if (box.width && (box.left < left - 1 || box.right > right + 1 || item.scrollWidth > item.clientWidth + 1)) {
    problems.push(item.textContent);
   }
  }
  return problems;
 });
 assert.deepEqual(errors, [], `${width}px: timeline content overflows`);
}

async function verify(browser, width, height) {
 const page = await browser.newPage({viewport:{width,height},hasTouch:width < 800});
 const pageErrors = [];
 page.on('pageerror', error => pageErrors.push(String(error)));
 await page.route('https://video-timeline.test/source.mp4', async route => {
  const range = route.request().headers().range?.match(/^bytes=(\d+)-(\d*)$/);
  if (!range) return route.fulfill({contentType:'video/mp4',body:fixture});
  const start = Number(range[1]);
  const end = range[2] ? Number(range[2]) : fixture.length - 1;
  await route.fulfill({status:206,contentType:'video/mp4',body:fixture.subarray(start,end + 1),headers:{
   'accept-ranges':'bytes','content-range':`bytes ${start}-${end}/${fixture.length}`,
  }});
 });
 await page.setContent('<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><main id="host"></main><video muted playsinline hidden></video>');
 await page.addScriptTag({path:path.resolve(__dirname, '../pvpoke_battle_video_timeline.js')});
 await page.evaluate(() => {
  const firstUs = 71000000;
  const source = turn => firstUs + (turn - 1) * 400000;
  const doc = {asset:'synthetic-media', clock:[1,10,0,11000000],
   points:[
    [0,110,0,810,930,null,null,'ok'],
    [4,114,400000,770,922,null,null,'ok'],
    [50,160,5000000,530,0,null,null,'ok'],
   ], events:[[1,'opponent','shield'],[2,'result','win']],
   stream:{offset_us:60000000,end_us:16500000},
  };
  const rows = {
   turns: Array.from({length:13}, (_, index) => ({turn:index+1, sourceUs:index === 9 ? null : source(index+1),
    matchupId:index < 8 ? 'first' : 'second'})),
   matchups:[
    {id:'first',self:'自分側の長い名前のポケモン',opponent:'相手Ａ',startText:'盾 各2枚',endText:'盾 自分1枚'},
    {id:'second',self:'自分Ｂ',opponent:'相手Ｃ',startText:'交代して再開',endText:'勝ち'},
   ],
   actions:[
    {id:'own5',side:'self',startTurn:1,endTurn:5,label:'とても長い日本語の通常技名',kind:'fast',points:[
     {turn:1,hpPercent:81}, {turn:3,hpPercent:73},{turn:5,energy:27},
    ]},
    {id:'enemy4',side:'opponent',startTurn:1,endTurn:4,label:'相手の四ターン技',kind:'fast',points:[
     {turn:4,energy:[11,23],energyStatus:'estimated'},
    ]},
    {id:'enemy1',side:'opponent',startTurn:5,endTurn:5,label:'短い技',kind:'fast',points:[{turn:5,energy:38}]},
    {id:'own3',side:'self',startTurn:6,endTurn:8,label:'自分の三ターン技',kind:'fast'},
    {id:'enemy2',side:'opponent',startTurn:7,endTurn:8,label:'相手の二ターン技',kind:'fast'},
    {id:'cross',side:'self',startTurn:8,endTurn:9,label:'区間をまたぐ技',kind:'charge',
     points:[{turn:8,energy:0,energyStatus:'corrected'}]},
    {id:'shield',side:'opponent',startTurn:8,endTurn:8,label:'シールド',kind:'shield',points:[{turn:8,hpPercent:33}]},
    {id:'swap',side:'opponent',startTurn:9,endTurn:9,label:'交代',kind:'switch'},
    {id:'defense',side:'self',startTurn:12,endTurn:12,label:'能力変化',kind:'unknown',note:'防御が下がった'},
   ],
   moments:[{id:'scene',sourceUs:source(8),title:'確認したシールド'}],
   checks:[{sourceUs:source(8),side:'opponent',energy:null,detail:'相手のゲージ残量を確認してください。'}],
  };
  const media = document.querySelector('video');
  window.received = {times:[],edits:[],drills:[],marks:[],back:0};
  window.r01 = battleVideoTimeline.mount(document.querySelector('#host'), {
   media, onBack(){ received.back++; },
   onSeek(us){
    received.times.push(us);
    if (media.readyState) media.currentTime = (us - 60000000) / 1000000;
   },
   onEdit(value){ received.edits.push(value); },
   onPractice(value){ received.drills.push(value); },
   onBookmark(value, marked){ received.marks.push({...value,marked}); },
  });
  window.testDoc = doc;
  window.testRows = rows;
  r01.update({doc,sourceUs:firstUs,canEdit:true,canPractice:choice => choice.turn === 8});
 });

 const timeline = page.locator('.video-review-timeline');
 const timeCells = timeline.locator('.vr-time-button');
 assert.equal(await timeCells.count(), 3);
 assert.equal(await timeline.getByRole('button', {name:'対面別'}).isVisible(), false);
 assert.match(await timeline.locator('.vr-observation').first().textContent(), /HP 81%/);
 assert.match(await timeline.locator('.vr-summary').textContent(), /分析結果を確認できます/);
 await page.evaluate(() => r01.update({rows:testRows}));
 assert.equal(await timeCells.count(), 13);
 assert.equal(await timeline.getByText('区間をまたぐ技',{exact:true}).count(), 1);
 assert.equal(await timeline.locator('[data-action=own5]').count(), 5);
 assert.equal(await timeline.locator('[data-action=enemy4]').count(), 4);
 const metricOrder = await timeline.locator('[data-action=own5]').nth(2).evaluate(node => {
  const hp = node.querySelector('.vr-hp').getBoundingClientRect();
  const name = node.querySelector('.vr-move').getBoundingClientRect();
  return hp.right <= name.left;
 });
 assert.ok(metricOrder);
 assert.match(await timeline.locator('[data-action=enemy4]').last().textContent(), /11〜23推定/);
 assert.match(await timeline.locator('[data-action=cross]').first().textContent(), /0修正/);
 await verifyLayout(page,width);

 await timeline.getByRole('button',{name:'T10 元時刻不明'}).click();
 assert.equal(await page.evaluate(() => received.times.length), 0);
 assert.equal(await timeline.getByRole('button',{name:'この局面を練習'}).isDisabled(), true);
 await timeline.getByRole('button',{name:'対面別'}).click();
 await timeline.getByRole('button',{name:/自分Ｂ × 相手Ｃ/}).click();
 assert.equal(await timeCells.count(), 5);
 await timeline.getByRole('button',{name:/確認したシールド/}).click();
 assert.equal(await timeCells.count(), 8);
 assert.equal(await timeCells.last().getAttribute('aria-current'), 'true');
 await timeline.getByRole('button',{name:'この局面を練習'}).click();
 assert.deepEqual(await page.evaluate(() => received.drills), [{sourceUs:73800000,turn:8,momentId:'scene'}]);

 await timeline.getByRole('button',{name:'場面を記録',exact:false}).click();
 assert.equal(await page.evaluate(() => received.marks[0].sourceUs), 73800000);
 assert.equal(await page.evaluate(() => received.marks[0].marked), true);
 await timeline.getByRole('button',{name:/記録した場面/}).click();
 await timeline.getByRole('button',{name:/場面の記録を外す/}).click();
 assert.equal(await timeline.getByRole('button',{name:/記録した場面/}).count(), 0);

 await timeline.getByRole('button',{name:'確認・修正'}).click();
 const edit = timeline.getByRole('dialog',{name:'確認・修正'});
 const energy = edit.getByLabel('ゲージ残量（0〜100）');
 assert.equal(await energy.inputValue(), '');
 await energy.fill('101');
 await edit.getByRole('button',{name:'修正を保存'}).click();
 assert.match(await edit.getByRole('status').textContent(), /0〜100/);
 await energy.fill('0');
 await edit.getByRole('button',{name:'修正を保存'}).click();
 assert.equal(await page.evaluate(() => received.edits[0].energy), 0);
 await timeline.getByRole('button',{name:'確認・修正'}).click();
 await edit.getByRole('button',{name:'修正を保存'}).click();
 assert.equal(await page.evaluate(() => received.edits[1].energy), null);
 assert.equal(await page.evaluate(() => received.edits[1].side), 'opponent');

 const gear = timeline.getByRole('button',{name:'録画の設定'});
 await gear.click();
 const prefs = timeline.getByRole('dialog',{name:'録画の設定'});
 await prefs.getByLabel('戻る秒数').fill('3');
 await prefs.getByRole('button',{name:'取消'}).click();
 assert.equal(await timeline.getByRole('button',{name:'5秒戻る'}).count(), 1);
 await gear.click();
 await prefs.getByLabel('戻る秒数').fill('4');
 await prefs.getByLabel('進む秒数').fill('2');
 await prefs.getByRole('button',{name:'適用'}).click();
 assert.equal(await timeline.getByRole('button',{name:'4秒戻る'}).count(), 1);
 await timeline.getByRole('button',{name:'2秒進む'}).click();
 assert.equal(await page.evaluate(() => received.times.at(-1)), 75800000);
 await timeline.getByRole('button',{name:'2秒進む'}).click();
 assert.equal(await page.evaluate(() => received.times.at(-1)), 76499999);

 if (width === 390) {
  await page.evaluate(async () => {
   const media = document.querySelector('video');
   media.hidden = false;
   media.src = 'https://video-timeline.test/source.mp4';
   await new Promise((resolve, reject) => {
    media.addEventListener('loadedmetadata', resolve, {once:true});
    media.addEventListener('error', reject, {once:true});
   });
   r01.update({mediaReady:true});
  });
  await timeline.getByRole('button',{name:/確認したシールド/}).click();
  await page.waitForFunction(() => Math.abs(document.querySelector('video').currentTime - 13.8) < 0.001);
  const speed = timeline.getByLabel('再生速度');
  assert.deepEqual(await speed.locator('option').evaluateAll(options => options.map(option => option.value)),
   ['0.5','0.75','1','1.25','1.5','2']);
  await speed.selectOption('2');
  assert.equal(await page.locator('video').evaluate(media => media.playbackRate), 2);
  await speed.selectOption('0.5');
  await timeCells.nth(2).click();
  await timeline.getByRole('button',{name:'▶ 再生'}).click();
  await page.waitForFunction(() => document.querySelector('.vr-time-button[data-playing]')?.innerText.startsWith('T4'));
  await page.evaluate(() => document.querySelector('video').pause());
  assert.equal(await timeCells.nth(2).getAttribute('aria-current'),'true');
  await timeline.getByRole('button',{name:/確認したシールド/}).click();
  await speed.selectOption('2');
  const selected = await timeCells.last().elementHandle();
  await timeline.getByRole('button',{name:'▶ 再生'}).click();
  await page.waitForFunction(() => document.querySelector('video').currentTime > 13.9);
  const frame = await timeCells.last().elementHandle();
  assert.ok(await selected.evaluate((node, live) => node === live, frame));
  assert.equal(await timeCells.last().getAttribute('aria-current'), 'true');
  await page.waitForFunction(() => document.querySelector('video').paused);
  assert.ok(await page.locator('video').evaluate(media => Math.abs(media.currentTime - 16.5) < 0.001));
 }
 await verifyLayout(page,width);
 await timeline.getByRole('button',{name:/試合へ戻る/}).click();
 assert.equal(await page.evaluate(() => received.back), 1);
 await page.evaluate(() => r01.destroy());
 assert.equal(await timeline.count(), 0);
 assert.equal(await page.locator('video').count(), 1);
 assert.deepEqual(pageErrors, []);
 await page.close();
}

(async () => {
 const browser = await chromium.launch({channel:'chrome',headless:true});
 try {
  for (const [width,height] of [[320,800],[390,800],[720,800],[740,390],[1280,800]]) {
   await verify(browser,width,height);
   console.log(`R01 Chrome ${width}×${height} passed`);
  }
 } finally {
  await browser.close();
 }
})().catch(error => {console.error(error);process.exitCode=1;});
