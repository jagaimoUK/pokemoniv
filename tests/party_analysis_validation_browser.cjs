'use strict';
// Isolated real-Chromium party validation test. Synthetic Mega lives only in the fixture.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict');

(async()=>{
 const server=spawn('python',['tests/party_strategy_fixture_server.py'],{
  stdio:['ignore','pipe','pipe'],
  env:{...process.env,PARTY_TEST_SYNTHETIC_MEGA:'1',PARTY_TEST_OWNED_BUILD:'1'}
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

  // Save/switch is out of the document flow and keyboard-operable.
  const libraryButton=page.getByRole('button',{name:'切り替え・保存',exact:true});
  const library=page.getByRole('dialog',{name:'パーティを保存・切り替え'});
  for(const width of [320,390,1200]){
   await page.setViewportSize({width,height:844});
   await page.evaluate(()=>window.scrollTo(0,0));
   assert.equal(await library.isVisible(),false);
   assert.equal(await page.locator('#members details.mon').count(),6);
   const position=await page.evaluate(()=>{
    const rect=id=>$(id).getBoundingClientRect();
    const first=$('members').querySelector('details.mon').getBoundingClientRect();
    const title=document.querySelector('.party-page-heading h1').getBoundingClientRect();
    const trigger=rect('partyLibraryOpen'),env=rect('partyEnvironment'),banner=rect('partyBanner');
    return {firstY:Math.round(first.top),fitsBanner:trigger.right<=env.left&&trigger.left>=banner.left&&trigger.bottom<=banner.bottom,buttonWidth:Math.round(trigger.width),
     titleY:Math.round(title.top),buttonY:Math.round(trigger.top),headingRight:Math.round(document.querySelector('.party-page-heading').getBoundingClientRect().right),
     fits:document.documentElement.scrollWidth<=innerWidth,touchHeight:trigger.height};
   });
   assert(position.fits&&position.touchHeight>=44&&position.buttonWidth<=135);
   assert(position.fitsBanner);
   assert(position.buttonY>position.titleY&&position.buttonY<position.firstY);
   assert(position.firstY>=0&&position.firstY<844);
   console.log('Compact party entry',width,JSON.stringify(position));
   await libraryButton.focus();
   await page.keyboard.press('Enter');
   await library.waitFor({state:'visible'});
   assert.equal(await page.evaluate(()=>document.activeElement.id),'partyLibraryClose');
   const modal=await library.boundingBox();
   assert(modal.x>=0&&modal.x+modal.width<=width&&modal.y>=0&&modal.y+modal.height<=844);
   await page.click('#load');
   assert.match(await page.textContent('#partyLibraryMessage'),/読み込むパーティを選んでください/);
   assert.equal(await library.isVisible(),true);
   await page.keyboard.press('Escape');
   await library.waitFor({state:'hidden'});
   await page.waitForFunction(()=>document.activeElement.id==='partyLibraryOpen');
  }
  await page.setViewportSize({width:390,height:844});

  // Default real candidates go to an isolated owned view. Simply calculating
  // does not apply, overwrite a saved party, or fall back to hypothetical meta.
  assert.equal(await page.inputValue('#partyBuildSource'),'confirmed_inventory');
  const startedOwned=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start'));
  await page.click('#analyze');
  assert.equal((await startedOwned).status(),200);
  assert.equal(requests[0].build_source,'confirmed_inventory');
  assert.deepEqual(requests[0].candidate_pool,[]);
  const ownedPanel=page.locator('#ownedBuildResult');
  await ownedPanel.getByText('保有個体から空き枠を補う案',{exact:true}).waitFor({timeout:90000});
  assert.match(await ownedPanel.textContent(),/条件の合う台帳候補 6種/);
  assert((await page.evaluate(()=>getMon())).every(x=>!x.species),'Computing a real owned proposal must not apply it');
  await ownedPanel.getByRole('button',{name:'提案の詳しい分析',exact:true}).click();
  const ownedReport=page.locator('#weakResult');
  await ownedReport.getByText('提案中の6体（未反映）',{exact:true}).waitFor();
  assert.match(await ownedReport.textContent(),/構築に使った詳細戦略/);
  assert.equal(await ownedReport.locator('button').filter({hasText:/^(この6体を反映|採用中の6体)$/}).count(),0);
  assert.equal(await page.locator('#saveBuiltParty').count(),0);
  assert.equal(await page.locator('#partyCurrentTable').isVisible(),false);
  await page.click('[data-tab=compose]');
  const applyOwned=ownedPanel.getByRole('button',{name:'この案で空き枠を埋める（未保存）',exact:true}).first();
  const apiOwned=/\/app-api\/party\/owned-candidates$/;
  await page.route(apiOwned,async route=>{
   const reply=await route.fetch(),value=await reply.json();
   await route.fulfill({response:reply,json:{...value,ledger_revision:value.ledger_revision+1}});
  });
  await applyOwned.click();
  await ownedPanel.getByText('手持ち台帳が更新されました。再分析してください。',{exact:true}).waitFor();
  assert((await page.evaluate(()=>getMon())).every(x=>!x.species),'Stale ledger results must not apply');
  await page.unroute(apiOwned);
  await applyOwned.click();
  await ownedPanel.getByText(/空き枠に反映しました。/).waitFor();
  const ownedGot=await page.evaluate(()=>getMon());
  assert.equal(ownedGot.filter(p=>p.species).length,6);
  const listBefore=await page.evaluate(()=>api('party/list'));
  assert.equal(listBefore.items.length,1,'Applying an owned build must not save');
  // Reset only the isolated fixture editor to exercise the other zero-input entry.
  await page.evaluate(()=>{renderMon();++inputRevision;});
  requests=[];
  // Explicit hypothetical mode exercises the familiar meta/9-shield path.
  await page.selectOption('#partyBuildSource','theory');
  const blankStarted=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start'));
  await page.click('#analyze');
  const blankResponse=await blankStarted;
  assert.equal(blankResponse.status(),200);
  assert.equal(requests.length,1);
  assert.equal(requests[0].mode,'build');
  assert(requests[0].members.every(p=>!p.species));
  assert.deepEqual(requests[0].candidate_pool,[]);
  assert.equal(requests[0].complete_partial,true);
  assert.equal(requests[0].completion_heatmap,true);
  await page.waitForFunction(()=>activeJob===null&&document.getElementById('status').textContent.includes('計算完了'),null,{timeout:90000});
  assert((await page.evaluate(()=>getMon())).every(x=>!x.species),'A theoretical proposal must not change the editor');
  assert.match(await page.textContent('#weakResult'),/メタから仮の6体/);
  const brief=page.locator('#weakResult [data-matchup-brief]');
  assert.match(await brief.textContent(),/メタの想定技.*相手の実際の技が不明なら結果は変わります/);
  assert.match(await brief.textContent(),/担当候補|比較上の最善|互角の候補/);
  assert.match(await brief.textContent(),/シールド2対2/);
  const matchups=page.locator('#build-matchups');
  await matchups.locator('summary').click();
  await matchups.locator('table').waitFor({state:'visible'});
  assert.match(await page.textContent('#build-matchup-summary'),/有利.*互角.*不利.*未計算/);
  const requestsBeforeSwitch=requests.length;
  for(let own=0;own<3;own++)for(let enemy=0;enemy<3;enemy++){
   await page.selectOption('#build-matchup-own',String(own));
   await page.selectOption('#build-matchup-enemy',String(enemy));
   assert.equal(await matchups.locator('table').getAttribute('data-shields'),own+'-'+enemy);
   assert.equal(await matchups.locator('tbody tr').count(),6);
  }
  assert.equal(requests.length,requestsBeforeSwitch,'Shield selectors do not start calculations');
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }


  await page.locator('#ownedBuildResult').getByRole('button',{name:'この案で空き枠を埋める（未保存）',exact:true}).first().click();
  const built=await page.evaluate(()=>getMon().map(p=>p.species));
  assert.equal(new Set(built).size,6);
  assert(built.every(Boolean));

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
  await page.click('#partyLibraryOpen');
  await page.selectOption('#saved',{label:'Browser fixture'});
  await page.click('#load');
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('読み込みました'));
  const original=await page.evaluate(()=>getMon());
  // A rapid move into the next field can precede the browser's deferred close notification.
  // Transfer focus at that exact boundary, then use a real keyboard edit and the normal POST.
  await page.evaluate(()=>{
   const panel=document.getElementById('partyLibrary');
   const slot=document.querySelectorAll('#members details.mon')[3];
   panel.addEventListener('close',()=>{
    slot.open=true;
    const input=slot.querySelector('[data-field=species]');
    input.focus();
    input.select();
    window.__partyNextFieldFocused=document.activeElement===input;
   },{capture:true,once:true});
  });
  await page.click('#partyLibraryClose');
  await library.waitFor({state:'hidden'});
  await page.waitForFunction(()=>window.__partyNextFieldFocused===true);
  const speciesInputs=page.locator('#members [data-field=species]');
  assert.equal(await speciesInputs.count(),6);
  const fourth=speciesInputs.nth(3);
  assert.equal(await fourth.evaluate(input=>document.activeElement===input),true,'Dismissal must preserve a newer input focus');

  // Clearing slot four fills only that position. Original visible entries do not change.
  await page.keyboard.press('Delete');
  assert.equal(await fourth.inputValue(),'');
  const partialStarted=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start'));
  await page.click('#analyze');
  const partial=await partialStarted;
  assert.equal(partial.status(),200);
  assert.equal(requests.length,1);
  const submitted=partial.request().postDataJSON();
  assert.deepEqual(submitted,requests[0]);
  assert.equal(submitted.mode,'build');
  assert.equal(submitted.complete_partial,true);
  assert(!submitted.members[3].species);
  await page.waitForFunction(()=>activeJob===null&&document.getElementById('status').textContent.includes('計算完了'),null,{timeout:90000});
  assert.equal((await page.evaluate(()=>getMon()))[3].species,undefined);
  await page.locator('#ownedBuildResult').getByRole('button',{name:'この案で空き枠を埋める（未保存）',exact:true}).first().click();
  const completed=await page.evaluate(()=>getMon());
  assert(completed[3].species);
  for(const i of [0,1,2,4,5])assert.deepEqual(completed[i],original[i]);
  assert.match(await page.textContent('#swapAdvice'),/補完した枠：4/);
  requests=[];
  await page.click('[data-tab=compose]');

  // Case 1c: typing an unresolvable mega name into slot 2 must identify slot 2.
  await page.locator('#members details.mon').nth(1).evaluate(e=>e.open=true);
  await speciesInputs.nth(1).fill('メガ存在しないポケモン');
  await page.click('#analyze');
  const invalidSpecies=speciesInputs.nth(1);
  const inlineError=invalidSpecies.locator('..').locator('.party-field-error');
  await inlineError.waitFor({state:'visible'});
  await page.waitForFunction(()=>{
    const species=document.querySelectorAll('#members [data-field=species]')[1];
    return species.parentElement.querySelector('.party-field-error').textContent.includes('2枠目');
  });
  assert.match(await inlineError.textContent(),/メガ形態IDの変換に失敗/);
  assert.equal(await invalidSpecies.evaluate(el=>document.activeElement===el),true);
  assert.equal(requests.length,0,'Invalid name in slot 2 must suppress POST');

  // Restore the original six via the existing saved-party UI.
  await page.click('#partyLibraryOpen');
  await page.click('#load');
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('読み込みました'));
  await page.click('#partyLibraryClose');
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
  const sixTable=page.locator('#build-matchups');
  assert.match(await sixTable.locator('summary').textContent(),/現在の6体/);
  await sixTable.locator('summary').click();
  await page.selectOption('#build-matchup-own','2');
  await page.selectOption('#build-matchup-enemy','0');
  assert.equal(await sixTable.locator('table').getAttribute('data-shields'),'2-0');
  assert.equal(await sixTable.locator('tbody tr').count(),6);
  assert.deepEqual(await page.evaluate(()=>getMon()),restored);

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
  await page.click('.tabs [data-tab=settings]');
  await page.selectOption('#partyRuleset','great_mega');
  await page.click('.tabs [data-tab=compose]');
  const realMega=await startAndInspect();
  assert.equal(realMega.sent[0].species,'sableye_mega');
  assert.equal(realMega.sent[0].mega_level,3,'Mega level must remain in its own field');
  assert.equal(realMega.sent.length,6);
  await page.waitForFunction(()=>activeJob===null,null,{timeout:90000});
  assert((await page.textContent('#status')).includes('計算完了'),'Real Mega six must finish evaluation');
  assert(!/未登録ポケモン/.test(await page.textContent('#status')));
  await page.locator('.tabs [data-tab=settings]').click();
  await page.selectOption('#partyRuleset','custom');
  await page.fill('#customCupId','fixture_custom_megas');
  await page.selectOption('#maxMegasInThree','1');
  await page.locator('.tabs [data-tab=compose]').click();
  await startAndInspect();
  await page.waitForFunction(()=>activeJob===null,null,{timeout:90000});
  assert.equal(requests.at(-1).ruleset,'cp1500-lv50');
  assert.deepEqual(requests.at(-1).mega_rules,{cup_id:'fixture_custom_megas',max_megas_in_three:1,max_megas_in_six:6});
  await page.locator('#partyQualityResult').getByText('このルール・形態は3対3の対象外です',{exact:true}).waitFor();
  const customTable=page.locator('#build-matchups');
  await customTable.locator('summary').click();
  await page.selectOption('#build-matchup-own','0');
  await page.selectOption('#build-matchup-enemy','1');
  assert.equal(await customTable.locator('table').getAttribute('data-shields'),'0-1');
  assert.equal(await customTable.locator('tbody tr').count(),6);

  // A second action while start is pending cannot open another job. An edit
  // reverted before the response is still a new input revision.
  await page.click('[data-tab=compose]');
  let letStartFinish,markStartRequested;
  const startGate=new Promise(resolve=>{letStartFinish=resolve;});
  const startRequested=new Promise(resolve=>{markStartRequested=resolve;});
  const routeStart='**/app-api/party/start';
  await page.route(routeStart,async route=>{
   markStartRequested();
   const reply=await route.fetch();
   await startGate;
   await route.fulfill({response:reply});
  });
  const beforeStart=requests.length;
  await page.click('#analyze');
  await startRequested;
  await page.evaluate(()=>{
   const atk=document.querySelector('#members [data-field=atk]'),original=atk.value;
   atk.value=original==='14'?'15':'14';atk.dispatchEvent(new Event('input',{bubbles:true}));
   atk.value=original;atk.dispatchEvent(new Event('input',{bubbles:true}));
   document.querySelector('#build').click();
  });
  letStartFinish();
  await page.waitForFunction(()=>!startPending&&document.getElementById('status').textContent.includes('以前の入力の結果は表示しません'),null,{timeout:90000});
  assert.equal(requests.length,beforeStart+1);
  await page.unroute(routeStart);
  // Clear one occupied own slot, not its neighbors or any saved revision.
  await page.click('[data-tab=compose]');
  await page.setViewportSize({width:320,height:844});
  await page.click('#partyLibraryOpen');
  await page.selectOption('#saved',{label:'Browser fixture'});
  const originalId=await page.locator('#saved').inputValue();
  const readSaved=id=>page.evaluate(pid=>api('party/get',{id:pid}),id);
  const originalSaved=await readSaved(originalId);
  await page.click('#load');
  await page.waitForFunction(()=>$('status').textContent.includes('読み込みました'));
  await page.click('#partyLibraryClose');
  const slot=page.locator('#members details.mon').nth(1);
  await slot.locator('summary').click();
  await slot.locator('[data-field=locked]').check();
  assert.deepEqual(await page.evaluate(()=>locks()),[1]);
  const beforeClear=await page.evaluate(()=>getMon());
  assert(beforeClear[1].species);
  await slot.getByRole('button',{name:'この枠を空にする（2枠目）',exact:true}).click();
  await page.waitForFunction(()=>$('status').textContent.includes('2枠目を空にしました'));
  const expected=beforeClear.map((row,i)=>i===1?{}:row);
  assert.deepEqual(await page.evaluate(()=>getMon()),expected);
  assert.deepEqual(await page.evaluate(()=>locks()),[]);
  assert.equal(await slot.locator('summary').textContent(),'ポケモンを選ぶ');
  assert.deepEqual(await readSaved(originalId),originalSaved);
  await page.click('#partyLibraryOpen');
  await page.fill('#partyName','空の枠を残す別名保存・テスト');
  const saveClear=page.waitForResponse(r=>r.url().endsWith('/app-api/party/save'));
  await page.click('#saveAs');
  const clearSaved=await saveClear;
  assert.equal(clearSaved.status(),200);
  const copy=await clearSaved.json();
  assert.notEqual(copy.id,originalId);
  await page.waitForFunction(id=>[...$('saved').options].some(o=>o.value===id),copy.id);
  await page.selectOption('#saved',copy.id);
  await page.click('#load');
  await page.waitForFunction(()=>$('status').textContent.includes('読み込みました'));
  await page.click('#partyLibraryClose');
  assert.deepEqual(await page.evaluate(()=>getMon()),expected);
  assert.deepEqual(await page.evaluate(()=>locks()),[]);
  assert.deepEqual(await readSaved(originalId),originalSaved);
  assert.deepEqual(errors,[],'No page errors');
  console.log('Party browser validation PASS: Case A normal six, Case B real Mega Sableye, Case C invalid/unselected slot identification passed');
 }finally{
  if(browser)await browser.close();
  server.kill();
 }
})().catch(err=>{console.error(err);process.exitCode=1;});
