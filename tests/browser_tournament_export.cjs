'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),{spawn}=require('node:child_process'),{chromium}=require('playwright');
(async()=>{
 const server=spawn('python',['tests/party_strategy_fixture_server.py'],{
  env:{...process.env,PVP_TEAM_BATTLE_ENABLED:'1'},stdio:['ignore','pipe','pipe']});
 let browser,stderr='';
 try{
  server.stderr.on('data',chunk=>stderr+=chunk);
  const conf=await new Promise((resolve,reject)=>{
   let buffer='';server.stdout.on('data',chunk=>{buffer+=chunk;const at=buffer.indexOf('\n');if(at>=0)resolve(JSON.parse(buffer.slice(0,at)));});
   server.on('exit',c=>reject(Error('fixture '+c+' '+stderr)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:['--no-sandbox','--disable-dev-shm-usage']});
  const context=await browser.newContext({viewport:{width:320,height:800},acceptDownloads:true});
  await context.grantPermissions(['clipboard-read','clipboard-write'],{origin:conf.url});
  const page=await context.newPage(),errors=[],wire=[];
  page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(/^https?:/.test(r.url()))wire.push(r);});
  await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await page.locator('#login').click();
  await page.waitForSelector('#workspace:not([hidden])');
  await page.getByRole('button',{name:'パーティ',exact:true}).click();
  await page.selectOption('#saved',await page.locator('#saved option').nth(1).getAttribute('value'));
  await page.locator('#load').click();
  await page.waitForFunction(()=>document.getElementById('partyLibraryMessage').textContent.includes('読み込みました'));
  await page.locator('#partyLibraryClose').click();
  await page.locator('[data-tab=selection]').click();
  const enemy=page.locator('#enemy');
  const box=page.locator('#selection details').filter({has:enemy});
  if(!await box.evaluate(n=>n.open))await box.locator('summary').click();
  const rows=JSON.parse(fs.readFileSync('tests/fixtures/strategy_rows.json'));
  const csv=rows.map(r=>[r.species,r.fast,r.charged1,r.charged2,r.atk,r.def,r.hp].join(',')).join('\n');
  await enemy.fill(csv);await enemy.blur();
  await page.selectOption('#practiceOpponentMode','manual');
  await page.locator('#practiceOpen').click();
  const choose=page.locator('#practicePick .tools button');
  for(const i of [2,0,1])await choose.nth(i).click();
  await page.getByRole('button',{name:'選出を確定して振り返る',exact:true}).click();
  await page.locator('#practiceReview').getByText('選出の振り返り',{exact:true}).waitFor({timeout:60000});
  await page.waitForFunction(()=>activeJob===null);
  assert(wire.some(r=>r.url().endsWith('/app-api/party/start')));
  const prior=wire.length;
  await page.evaluate(()=>{
   window.observedTournamentPackets=[];
   document.addEventListener('pvpoke:tournament-report',event=>window.observedTournamentPackets.push(event.detail));
  });
  const exportPanel=page.locator('#tournamentExport');
  await exportPanel.locator('summary').first().click();
  const make=page.getByRole('button',{name:'匿名の出力を作る',exact:true});
  const history=page.locator('#tournamentHistory'),feedback=page.locator('#tournamentExportStatus'),out=page.locator('#tournamentOutput');
  await history.fill('7,1,ヌオー,マリルリ,?\n7,2,オニドリル,マリルリ,ヌオー\n7,3,?,?,?');
  await make.click();assert.match(await feedback.textContent(),/許諾/);assert.equal(await out.isVisible(),false);
  await page.locator('#tournamentHistoryPermitted').check();
  await make.click();assert.equal(await out.isVisible(),true);
  assert.match(await feedback.textContent(),/履歴 3試合（先発確認 2・3体確認 1）。静的比較 あり、動的比較 未計算/);
  const combined=await page.locator('#tournamentExportPreview').inputValue();
  const report=JSON.parse(combined.split('\n\n[JSON]\n')[1].split('\n\n[CSV]\n')[0]);
  assert.equal(report.observations.matches[0].id,'M001');
  assert.equal(report.observations.matches[0].series,'S01');
  assert.deepEqual(report.observations.matches[0].bench,['azumarill',null]);
  assert.deepEqual(report.observations.matches[2].bench,[null,null]);
  assert.equal(report.analysis.static.id,'C001');assert.equal(report.analysis.static.opponent_patterns.length,60);
  assert.deepEqual(report.analysis.static.selected.selection,['azumarill','clodsire','quagsire']);
  assert.equal(report.analysis.dynamic,null);
  assert.deepEqual(await page.evaluate(()=>window.observedTournamentPackets),[report]);
  assert(!combined.includes(conf.key)&&!combined.includes('Browser fixture'));
  await page.locator('#tournamentCopy').click();
  await feedback.getByText(/コピーしました|外部には送っていません/).waitFor();
  assert.equal(await page.evaluate(()=>navigator.clipboard.readText()),combined);
  for(const [suffix,selector] of [['json','#tournamentSaveJSON'],['csv','#tournamentSaveCSV']]){
   const pending=page.waitForEvent('download');await page.locator(selector).click();const download=await pending;
   assert.equal(download.suggestedFilename(),'tournament-analysis.'+suffix);
   const contents=fs.readFileSync(await download.path(),'utf8');
   if(suffix==='json')assert.deepEqual(JSON.parse(contents),report);
   else assert(contents.startsWith('"kind","id"')&&contents.includes('"M003"')&&contents.includes('"C001"'));
  }
  assert.equal(wire.length,prior,'Building, copying or saving the report must cause zero network requests');
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   assert(await make.evaluate(el=>el.getBoundingClientRect().height>=44));
  }
  await history.fill('7,1,ヌオー,=https://secret.example,?');assert.equal(await out.isVisible(),false);
  assert.equal(await page.evaluate(()=>window.observedTournamentPackets.at(-1)),null);
  await make.click();assert.equal(await out.isVisible(),false);
  assert(!(await feedback.textContent()).includes('secret.example'));
  await history.fill('');await page.locator('#tournamentHistoryPermitted').uncheck();
  await enemy.fill(csv.split('\n').slice(1).join('\n'));await enemy.blur();
  await make.click();assert.match(await feedback.textContent(),/静的比較 未計算/);
  assert.equal(errors.length,0,errors.join('\n'));
  assert.equal(wire.slice(prior).filter(r=>r.method()==='POST').length,0);
  // Independent of HTTP-handler tests: check actual DOM/transport requests with
  // a mocked optional backend, never an external Gemini API or account.
  const paid=[];let releaseRun;
  await page.route('**/app-api/tournament-analysis',async route=>{
   const body=route.request().postDataJSON();paid.push(body);
   if(body.operation==='run'){
    await new Promise(resolve=>{releaseRun=resolve;});
    await route.fulfill({json:{analysis:{observations:['M001'],calculation_facts:[],hypotheses:[
      {kind:'lead_pressure',evidence:['M001'],counterexamples:[]}]},calculations:[]}});return;
   }
   await route.fulfill({json:{model:'gemini-4-hydrogen',thinking:'medium',choices:{'gemini-4-hydrogen':['low','medium','high']}}});
  });
  const manager=page.locator('#tournamentManager');
  await manager.locator('summary').click();
  assert.equal(paid.length,0);
  await manager.getByRole('button',{name:'管理者設定を確認'}).click();
  const run=manager.getByRole('button',{name:'この条件でGemini分析'});
  const consent=manager.getByRole('checkbox');
  await consent.waitFor();
  assert.equal(await run.isDisabled(),true);
  await history.fill('7,1,ヌオー,マリルリ,?');await page.locator('#tournamentHistoryPermitted').check();await make.click();
  await consent.check();await run.click();
  await manager.getByText('分析中。',{exact:true}).waitFor();
  await history.fill('7,1,マリルリ,ヌオー,?');
  await manager.getByText('入力が変わったため、以前の応答は表示しません。',{exact:true}).waitFor();
  while(!releaseRun)await new Promise(resolve=>setTimeout(resolve,20));
  releaseRun();
  await page.waitForFunction(()=>[...document.querySelectorAll('#tournamentManager button')].find(b=>b.textContent==='分析を中止').disabled);
  assert.equal(await manager.getByText('考察の概要').count(),0);
  assert.equal(paid.length,2);
  assert.equal(paid[1].consent,true);
  assert.deepEqual(paid[1].report.analysis,{static:null,dynamic:null});
  assert(!JSON.stringify(paid[1]).includes(conf.key));
  assert.equal(errors.length,0,errors.join('\n'));
  console.log('Tournament export: authentic #34 static comparison, true nulls, portable JSON/CSV, clipboard, zero requests, stale suppress, 320/390px verified');
 }finally{if(browser)await browser.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
