'use strict';
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const assert=require('node:assert/strict');

(async()=>{
 const server=spawn(process.env.PYTHON_BIN||'python',['tests/party_strategy_fixture_server.py'],{stdio:['ignore','pipe','inherit']});
 let browser;
 try{
  const line=await new Promise((resolve,reject)=>{
   createInterface({input:server.stdout}).once('line',resolve);
   server.once('exit',code=>reject(Error('fixture exited '+code)));
  });
  const cfg=JSON.parse(line);
  browser=await chromium.launch({executablePath:process.env.STRATEGY_CHROMIUM_PATH||undefined,args:['--no-sandbox']});
  const width=Number(process.argv[2]||390);
  const page=await browser.newPage({viewport:{width,height:844},isMobile:true,hasTouch:true});
  await page.goto(cfg.url+'/app/party');
  await page.fill('#key',cfg.key);
  await page.click('#login');
  await page.waitForSelector('#workspace:not([hidden])');
  await page.locator('#saved').selectOption({label:'Browser fixture'});
  await page.click('#load');
  await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('読み込みました'));
  const labels=await page.locator('#members summary').allTextContents();
  assert.equal(labels.length,6);
  assert(labels.every(v=>!v.includes('ポケモンを選ぶ')));
  await page.locator('#members summary').first().tap();
  assert(await page.locator('#members [data-field=species]').first().isVisible());

  await page.route('**/app-api/party/meta-weights', route=>{
   if(!route.request().postDataJSON().changes)return route.continue();
   return route.fulfill({status:503,json:{error:'simulated global weights outage'}});
  });
  await page.evaluate(()=>{pendingMetaWeights={azumarill:2};});
  await page.fill('#partyName','Keep the party');
  const saved=page.waitForResponse(r=>r.url().endsWith('/app-api/party/save'));
  await page.tap('#saveAs');
  const response=await saved;
  assert.equal(response.status(),200,await response.text());
  await page.waitForFunction(()=>document.querySelector('#partySaveStatus').textContent.includes('共通の重要度は未保存'));
  assert(await page.locator('#saved option').evaluateAll(o=>o.some(x=>x.textContent==='Keep the party')));
  await page.route('**/app-api/party/save', route=>route.fulfill({status:409,json:{error:'保存競合'}}));
  await page.fill('#partyName','Still editing');
  await page.tap('#save');
  await page.waitForFunction(()=>document.querySelector('#partySaveStatus').textContent.includes('保存競合'));
  assert.equal(await page.inputValue('#partyName'),'Still editing');
  assert.deepEqual(await page.locator('#members summary').allTextContents(),labels);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  console.log('Party save: '+width+'px, names/details, real save despite weights 503, conflict feedback, data kept');
 }finally{
  if(browser)await browser.close();
  server.kill();
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
