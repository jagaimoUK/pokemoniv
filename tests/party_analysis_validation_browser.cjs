'use strict';
// Isolated real-Chromium party validation test. Synthetic Mega lives only in the fixture.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict');

(async()=>{
 const server=spawn('python',['tests/party_strategy_fixture_server.py'],{
  stdio:['ignore','pipe','pipe'],
  env:{...process.env,PARTY_TEST_SYNTHETIC_MEGA:'1'}
 });
 let browser;
 try{
  const config=await new Promise((resolve,reject)=>{
   let buffer='',stderr='';
   server.stdout.on('data',chunk=>{
    buffer+=chunk;
    const at=buffer.indexOf('\n');
    if(at>=0){try{resolve(JSON.parse(buffer.slice(0,at)))}catch(e){reject(e)}}
   });
   server.stderr.on('data',chunk=>{stderr+=chunk.toString().slice(-500)});
   server.on('exit',code=>reject(Error('Fixture exited '+code+': '+stderr.slice(-1000))));
  });
  browser=await chromium.launch({
   headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||undefined,
   args:['--no-sandbox','--disable-dev-shm-usage']
  });
  const page=await browser.newPage({viewport:{width:390,height:844}});
  page.setDefaultTimeout(10000);
  const errors=[];let requests=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',request=>{
   if(request.url().endsWith('/app-api/party/start')) requests.push(request.postDataJSON());
  });

  await page.goto(config.url+'/app/party');
  await page.fill('#key',config.key);
  await page.click('#login');
  await page.waitForSelector('#workspace:not([hidden])');

  // An entirely blank party builds and analyzes six from the selected meta.
  const blankStarted=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start'));
  await page.click('#analyze');
  const blankResponse=await blankStarted;
  assert.equal(blankResponse.status(),200);
  assert.equal(requests.length,1);
  assert.equal(requests[0].mode,'build');
  assert(requests[0].members.every(p=>!p.species));
  assert.deepEqual(requests[0].candidate_pool,[]);
  await page.waitForFunction(()=>activeJob===null&&document.getElementById('status').textContent.includes('計算完了'),null,{timeout:90000});
  const built=await page.evaluate(()=>getMon().map(p=>p.species));
  assert.equal(new Set(built).size,6);
  assert(built.every(Boolean));
  assert.match(await page.textContent('#weakResult'),/メタから仮の6体/);

  // The analyzed six can be saved from the visible result, without overriding
  // the existing saved party. Read back the exact six through the real gateway.
  const resultSave=page.locator('#saveBuiltParty');
  await resultSave.locator('input').fill('');
  await resultSave.getByRole('button',{name:'この6体を新しいパーティとして保存'}).click();
  await page.waitForFunction(()=>document.querySelector('#saveBuiltParty [role=status]').textContent.includes('パーティ名を入力してください。'));
  await resultSave.locator('input').fill('分析から保存・テスト');
  const savedResponse=page.waitForResponse(r=>r.url().endsWith('/app-api/party/save'));
  await resultSave.getByRole('button',{name:'この6体を新しいパーティとして保存'}).click();
  const saved=await savedResponse;
  assert.equal(saved.status(),200);
  assert.equal(saved.request().postDataJSON().id,null);
  const record=await saved.json();
  await page.waitForFunction(()=>document.querySelector('#saveBuiltParty [role=status]').textContent.includes('保存しました。'));
  const stored=await page.evaluate(id=>api('party/get',{id}),record.id);
  assert.equal(stored.name,'分析から保存・テスト');
  assert.deepEqual(stored.members.map(p=>p.species),built);
  assert.equal((await page.evaluate(()=>api('party/list'))).items.length,2);
  requests=[];
  await page.click("[data-tab=compose]");

  // Load a real fixture party so the next checks use the actual UI and engine.
  await page.selectOption('#saved',{label:'Browser fixture'});
  await page.click('#load');
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('読み込みました'));
  const speciesInputs=page.locator('#members [data-field=species]');
  assert.equal(await speciesInputs.count(),6);
  const original=await page.evaluate(()=>getMon());

  // Case 1b: editing the fourth card to blank must identify slot 4.
  await page.locator('#members details.mon').nth(3).evaluate(e=>e.open=true);
  await speciesInputs.nth(3).fill('');
  await page.click('#analyze');
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('4枠目のポケモンが未選択'));
  assert.equal(requests.length,0,'Fourth blank must not call party/start');

  // Case 1c: typing an unresolvable mega name into slot 2 must identify slot 2.
  await page.locator('#members details.mon').nth(1).evaluate(e=>e.open=true);
  await speciesInputs.nth(1).fill('メガ存在しないポケモン');
  await page.click('#analyze');
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('2枠目'));
  assert.equal(requests.length,0,'Invalid name in slot 2 must suppress POST');

  // Restore the original six via the existing saved-party UI.
  await page.click('#load');
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('読み込みました'));
  await page.waitForFunction(ids=>{try{return getMon().every((p,i)=>p.species===ids[i])}catch(_){return false}},original.map(p=>p.species));
  const restored=await page.evaluate(()=>getMon());
  assert.deepEqual(restored.map(p=>p.species),original.map(p=>p.species));

  // Case A: regular six, visible input IDs and server request match, evaluation completes.
  async function startAndInspect(){
   const before=requests.length;
   const visible=await page.locator('#members [data-field=species]').evaluateAll(
    inputs=>inputs.map(x=>({display:x.value,id:x.dataset.species}))
   );
   const started=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start'));
   await page.click('#analyze');
   const response=await started;
   assert.equal(response.status(),200,await response.text());
   const result=await response.json();
   assert.equal(result.status,'queued');
   await page.waitForFunction(id=>activeJob===id,result.job_id,{timeout:10000});
   assert.equal(requests.length,before+1);
   const sent=requests[before].members;
   assert.deepEqual(sent.map(x=>x.species),visible.map(x=>x.id));
   assert(visible.every(x=>x.id&&x.display),'Every sent ID has a visible name');
   return {result,visible,sent};
  }
  const regular=await startAndInspect();
  assert.equal(regular.sent.length,6);
  // Await the exact job to finish; a 200/queued response alone is not success.
  await page.waitForFunction(()=>activeJob===null,null,{timeout:90000});
  assert((await page.textContent('#status')).includes('計算完了'),'Regular six must finish');
  assert(!/未登録ポケモン/.test(await page.textContent('#status')));

  // Case B: real Mega species (Mega Sableye / sableye_mega) under great_mega ruleset.
  await page.click('[data-tab=compose]');
  await page.locator('#members details.mon').nth(0).evaluate(e=>e.open=true);
  await speciesInputs.nth(0).fill('メガヤミラミ');
  const sableyeBtn=page.locator('#members details.mon').nth(0)
   .locator('.suggestions button').filter({hasText:/ヤミラミ\(メガ\)|Sableye \(Mega\)|メガヤミラミ/}).first();
  await sableyeBtn.waitFor({state:'visible'});
  await sableyeBtn.click();
  assert.equal(await speciesInputs.nth(0).getAttribute('data-species'),'sableye_mega');
  await page.selectOption('#partyRuleset','great_mega');
  const realMega=await startAndInspect();
  assert.equal(realMega.sent[0].species,'sableye_mega');
  assert.equal(realMega.sent[0].mega_level,3,'Mega level must remain in its own field');
  assert.equal(realMega.sent.length,6);
  await page.waitForFunction(()=>activeJob===null,null,{timeout:90000});
  assert((await page.textContent('#status')).includes('計算完了'),'Real Mega six must finish evaluation');
  assert(!/未登録ポケモン/.test(await page.textContent('#status')));

  assert.deepEqual(errors,[],'No page errors');
  console.log('Party browser validation PASS: Case A normal six, Case B real Mega Sableye, Case C invalid/unselected slot identification passed');
 }finally{
  if(browser)await browser.close();
  server.kill();
 }
})().catch(err=>{console.error(err);process.exitCode=1;});
