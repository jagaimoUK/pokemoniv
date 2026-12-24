'use strict';
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict');
(async()=>{
 const fixture=spawn('python',['tests/party_strategy_fixture_server.py'],{stdio:['ignore','pipe','pipe']});
 let browser,stderr='';
 try{
  const cfg=await new Promise((resolve,reject)=>{
   let buf='';fixture.stdout.on('data',c=>{buf+=c;if(buf.includes('\n'))resolve(JSON.parse(buf.split('\n')[0]));});
   fixture.stderr.on('data',c=>stderr=(stderr+c).slice(-2000));
   fixture.on('exit',c=>reject(Error('fixture '+c+' '+stderr)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
  for(const width of [320,390]){
   const page=await browser.newPage({viewport:{width,height:844}});
   page.setDefaultTimeout(30000);
   const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));
   page.on('request',r=>{if(/\/app-api\/party\/save|\/app-api\/team-battle\/start/.test(r.url()))writes.push(r.url());});
   await page.goto(cfg.url+'/app/party');await page.fill('#key',cfg.key);await page.click('#login');await page.waitForSelector('#workspace:not([hidden])');
   await page.click('#partyLibraryOpen');await page.selectOption('#saved',await page.locator('#saved option').nth(1).getAttribute('value'));
   await page.click('#load');await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('読み込みました'));await page.click('#partyLibraryClose');
   const cards=page.locator('#members details.mon');
   const first=cards.first();if(!await first.evaluate(n=>n.open))await first.locator('summary').click();
   const fine=first.locator('[data-quality-lock=species]');
   if(!await fine.isVisible())await first.evaluate(n=>{for(const d of n.querySelectorAll('details'))d.open=true});
   await fine.check();
   await page.click('button[data-tab=weakness]');await page.locator('#analysisAdvanced > summary').click();
   await page.selectOption('#manualSwapSlot','-1');await page.fill('#manualSwapSearch','primeape');await page.waitForSelector('#manualSwapMovesWrap:not([hidden])');
   const response=page.waitForResponse(r=>r.url().endsWith('/app-api/party/compare-swap'));
   await page.click('#runManualSwap');const r=await response;const json=await r.json();
   assert.equal(r.status(),200,JSON.stringify(json));assert.equal(json.kind,'swap_rank');assert.equal(json.rows.length,6);assert.equal(json.rows.find(x=>x.slot===0).reason,'locked');
   const computed=json.rows.filter(x=>x.comparison);assert.equal(computed.length,5);
   for(const row of computed){assert.equal(Object.keys(row.comparison.by_shield).length,9);assert.equal(row.comparison.after_roster[row.slot],row.comparison.new);}
   await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('全枠を比較しました'));
   await page.waitForSelector('#manualSwapResult .result');
   assert.equal(await page.locator('#manualSwapResult .result').count(),6);
   const snapshot=()=>page.evaluate(()=>getMon().map(m=>m.species));
   const initial=await snapshot();
   const firstDetail=()=>page.getByRole('button',{name:'全9シールドの詳細'}).first();
   const dialog=page.locator('dialog.manual-swap-dialog[open]');
   // Change the incoming candidate without recalculation. Existing detail
   // must not be reused, even though the result remains visible.
   await page.fill('#manualSwapSearch','sableye');await firstDetail().click();
   assert.equal(await dialog.count(),0);
   await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('再比較してください'));
   await page.fill('#manualSwapSearch','primeape');
   const fresh=page.waitForResponse(r=>r.url().endsWith('/app-api/party/compare-swap'));
   await page.click('#runManualSwap');const freshResult=await (await fresh).json();
   await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('全枠を比較しました'));
   await page.waitForSelector('#manualSwapResult .result');
   await firstDetail().click();await dialog.waitFor();
   assert.match(await dialog.innerText(),/指定相手.*相性表のみ/);
   const candidate=freshResult.rows.find(x=>x.comparison).slot;
   // As in the ordinary manual-swap regression, force a concurrent input edit
   // while the modal is open; stale results must not edit even on an apply click.
   await cards.nth(candidate).locator('[data-quality-lock=species]').evaluate(n=>{
    n.checked=true;n.dispatchEvent(new Event('input',{bubbles:true}));
   });
   await dialog.getByRole('button',{name:/この交換をパーティに反映/}).click();
   assert.deepEqual(await snapshot(),initial);
   await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('交換は反映していません'));
   // Refresh the rank against changed locks. Pick the first legal outcome
   // and prove the one slot only, with no save or Native battle start.
   await page.selectOption('#manualSwapSlot','-1');await page.fill('#manualSwapSearch','primeape');
   const refresh=page.waitForResponse(r=>r.url().endsWith('/app-api/party/compare-swap'));
   await page.click('#runManualSwap');const rerank=await (await refresh).json();
   assert.equal(rerank.rows.find(x=>x.slot===candidate).reason,'locked');
   const chosen=rerank.rows.find(x=>x.comparison);
   await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('全枠を比較しました'));
   await page.waitForSelector('#manualSwapResult .result');
   await firstDetail().click();await dialog.waitFor();
   await dialog.getByRole('button',{name:/この交換をパーティに反映/}).click();
   const expect=initial.slice();expect[chosen.slot]='primeape';
   assert.deepEqual(await snapshot(),expect);
   assert.deepEqual(writes,[]);assert.deepEqual(errors,[]);
   console.log('incoming-first browser HTTP '+width+'px PASS');
   await page.close();
  }
 } finally {if(browser)await browser.close();fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1});
