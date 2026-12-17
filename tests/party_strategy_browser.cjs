'use strict';
// Run with an installed Playwright browser, or STRATEGY_CHROMIUM_PATH.
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const server=spawn('python',['tests/party_strategy_fixture_server.py'],{stdio:['ignore','pipe','pipe'],env:{...process.env,PVP_TEAM_BATTLE_ENABLED:'1'}});
 let browser,page,lastStart;
 try{
 const config=await new Promise((resolve,reject)=>{let buffer='';server.stdout.on('data',chunk=>{buffer+=chunk;const at=buffer.indexOf('\n');if(at>=0)try{resolve(JSON.parse(buffer.slice(0,at)))}catch(e){reject(e)}});server.on('exit',c=>reject(Error('Fixture server exited '+c)));server.stderr.on('data',()=>{});});
 browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||undefined,args:['--no-sandbox','--disable-dev-shm-usage']});
 page=await browser.newPage({viewport:{width:Number(process.env.STRATEGY_TEST_WIDTH||390),height:844}});const errors=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(8000);
 page.on('request',r=>{if(r.url().endsWith('/app-api/party/start'))lastStart=r.postDataJSON()});
 async function launch(selector){
  // A previous "done" message may remain until the next start response arrives.
  // Observe this exact job before waiting for completion or editing its inputs.
  const started=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start'));
  await page.click(selector);const response=await started;
  assert.equal(response.status(),200,await response.text());const job=await response.json();
  await page.waitForFunction(id=>activeJob===id,job.job_id,{timeout:10000});
 }
 async function openStrategy(){
  await page.getByRole('button',{name:'分析',exact:true}).click();
  const advanced=page.locator('#analysisAdvanced');
  if(!await advanced.evaluate(el=>el.open))await advanced.locator(':scope > summary').click();
  await page.getByRole('button',{name:'詳細戦略を比較',exact:true}).click();
  assert(await page.locator('#strategyConfig').isVisible(),'Detailed strategy is reachable through Analysis');
 }
 async function openDisclosureFor(selector){
  const field=page.locator(selector);
  if(!await field.isVisible()){
   const ancestor=page.locator('details').filter({has:field}).last();
   await ancestor.locator(':scope > summary').click();
  }
 }
 async function done(message='計算完了'){
  await page.waitForFunction(text=>activeJob===null&&document.getElementById('status').textContent.includes(text),message,{timeout:60000});
 }
 await page.goto(config.url+'/app/party');await page.fill('#key',config.key);await page.click('#login');await page.waitForSelector('#workspace:not([hidden])');
 await page.click('[data-tab=settings]');await page.click('#partyLibraryOpen');await page.selectOption('#saved',await page.locator('#saved option').nth(1).getAttribute('value'));await page.click('#load');
 await page.waitForFunction(()=>document.getElementById('status').textContent.includes('読み込みました'));await page.click('#partyLibraryClose');
 await page.waitForSelector('#metaWeights select[data-species=quagsire]');
 assert((await page.textContent('#metaWeights')).includes('ヌオー'));
 await page.fill('#metaFilter','ぬおー');
 assert.equal(await page.locator('#metaWeights select').count(),1);
 await page.selectOption('#metaWeights select[data-species=quagsire]','4');
 await page.fill('#metaFilter','');
 assert.equal(await page.inputValue('#metaWeights select[data-species=quagsire]'),'4');
 await page.waitForFunction(()=>document.getElementById('metaWeightSaveStatus').textContent.includes('自動保存しました'));
 const originalMeta=await page.inputValue('#meta');
 const alternative=await page.locator('#meta option').filter({hasText:'Alternate fixture'}).getAttribute('value');
 await page.selectOption('#meta',alternative);
 await page.waitForSelector('#metaWeights select[data-species=quagsire]');
 assert.equal(await page.inputValue('#metaWeights select[data-species=quagsire]'),'4');
 await page.selectOption('#meta',originalMeta);
 await page.reload();await page.waitForSelector('#workspace:not([hidden])');
 await page.click('[data-tab=settings]');
 await page.waitForSelector('#metaWeights select[data-species=quagsire]');
 assert.equal(await page.inputValue('#metaWeights select[data-species=quagsire]'),'4','Shared importance survives page reload');
 await page.click('#partyLibraryOpen');await page.selectOption('#saved',await page.locator('#saved option').nth(1).getAttribute('value'));await page.click('#load');
 await page.waitForFunction(()=>document.getElementById('status').textContent.includes('読み込みました'));await page.click('#partyLibraryClose');
 const csv=JSON.parse(fs.readFileSync('tests/fixtures/strategy_rows.json')).map(x=>[x.species,x.fast,x.charged1,x.charged2,x.atk,x.def,x.hp].join(',')).join('\n');
 await page.click('[data-tab=compose]');await page.locator('#members details').first().locator('summary').click();
 const speciesInput=page.locator('#members [data-field=species]').first();await speciesInput.fill('ぬお');await page.locator('#members .suggestions button').filter({hasText:'ヌオー'}).first().click();
 assert.equal(await speciesInput.inputValue(),'ヌオー');assert.equal(await page.locator('#members [data-field=fast]').first().evaluate(el=>el.tagName),'SELECT');
 await page.click('[data-tab=selection]');await page.locator('#selection').getByRole('button',{name:'ポケモンを追加',exact:true}).click();await page.locator('#selection [data-field=species]').fill('Azumarill');await page.locator('#selection .suggestions button').first().click();assert((await page.inputValue('#enemy')).startsWith('azumarill,'));
 await page.locator('#selection details').filter({has:page.locator('#enemy')}).locator('summary').click();
 await page.fill('#enemy','ヌオー,マッドショット,アクアテール,ストーンエッジ,0,15,15');
 await page.locator('#enemy').blur();
 assert.equal(await page.locator('#selection [data-field=fast]').first().inputValue(),'MUD_SHOT');
 assert.equal(await page.locator('#selection [data-field=fast]').first().locator('option:checked').textContent(),'マッドショット');
 const previousOpponent=await page.inputValue('#enemy');
 let liveStarts=0;
 page.on('request',r=>{if(/battle.*(?:start|create)/.test(new URL(r.url()).pathname))liveStarts++;});
 // The browser fixture itself has a small synthetic ranking population.
 // Stub only the completed draw; the selected trio's review uses the real worker.
 const drawn=JSON.parse(fs.readFileSync('tests/fixtures/strategy_rows.json')).map(
  ({species,fast,charged1,charged2})=>({species,fast,charged1,charged2}));
 assert.equal(await page.inputValue('#practiceOpponentMode'),'random');
 await page.route('**/app-api/party/start',async route=>{
  if(route.request().postDataJSON().mode!=='practice_draw')return route.continue();
  await route.fulfill({json:{job_id:'isolated-draw',status:'queued'}});
 });
 await page.route('**/app-api/party/status',async route=>{
  if(route.request().postDataJSON().job_id!=='isolated-draw')return route.continue();
  await route.fulfill({json:{status:'done',result:{kind:'practice_opponent',opponents:drawn,band:null}}});
 });
 await launch('#practiceOpen');await done('相手6体が決まりました');
 assert.equal(lastStart.opponent_mode,'random');
 assert.equal(await page.inputValue('#enemy'),previousOpponent,'The draw must not edit the saved opponent fields');
 await page.locator('#practicePick .tools button').nth(0).click();
 await page.locator('#practicePick .tools button').nth(1).click();
 await page.locator('#practicePick .tools button').nth(2).click();
 await launch('#practicePick > button');await done();
 assert.deepEqual(lastStart.opponents,drawn);
 assert.equal(liveStarts,0);
 await page.unroute('**/app-api/party/start');await page.unroute('**/app-api/party/status');
 await page.fill('#enemy',csv);await page.locator('#enemy').blur();
 await page.selectOption('#practiceOpponentMode','manual');
 await page.click('#practiceOpen');
 assert.equal(await page.locator('#practiceReview').textContent(),'');
 const pick=page.locator('#practicePick .tools button');
 await pick.nth(2).click();await pick.nth(0).click();await pick.nth(1).click();
 assert.equal(await page.locator('#practiceReview').textContent(),'');
 await launch('#practicePick > button');await done();
 assert.deepEqual(lastStart.practice_slots,[2,0,1]);
 assert((await page.locator('#practiceReview').textContent()).includes('選出の振り返り'));
 const reviewPane=page.locator('#practiceReview');
 const groups=reviewPane.locator(':scope > details').nth(0), ordered=reviewPane.locator(':scope > details').nth(1);
 assert.match(await groups.locator(':scope > summary').textContent(),/20組/);
 assert.match(await ordered.locator(':scope > summary').textContent(),/120順/);
 assert.equal(await groups.locator('li').count(),0);
 assert.equal(await ordered.locator('li').count(),0,'Do not create the 120-row DOM before expanding it');
 await groups.locator(':scope > summary').click();
 await groups.locator(':scope > ol > li').first().waitFor();
 assert.equal(await groups.locator(':scope > ol > li').count(),20);
 const firstTrio=groups.locator('li details').first();
 await firstTrio.locator('summary').click();
 await firstTrio.locator('li').first().waitFor();
 assert.equal(await firstTrio.locator('li').count(),3);
 assert.equal(new Set(await firstTrio.locator('li').allTextContents()).size,3);
 await ordered.locator(':scope > summary').click();
 await ordered.locator('li').first().waitFor();
 assert.equal(await ordered.locator('li').count(),120);
 assert.equal(new Set(await ordered.locator('li').allTextContents()).size,120);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 const missing=await page.evaluate(()=>selectPracticeGroups([
  {selection:['a','b','c'],own_relative_floor:0.1},
  {selection:['a','c','b'],own_relative_floor:-0.2},
  {selection:['b','a','c'],own_relative_floor:0},
  {selection:['c','a','b'],own_relative_floor:null}]));
 assert.equal(missing.length,1);
 assert.equal(missing[0].floor,null,'Unknown and contradictory results must not become a loss');
 assert.equal(missing[0].leads.find(row=>row.selection[0]==='a').own_relative_floor,null);
 assert.equal(liveStarts,0);
 await page.fill('#enemy',previousOpponent);await page.locator('#enemy').blur();
 await openStrategy();await openDisclosureFor('#strategyEnemy');await page.fill('#strategyEnemy',csv);await page.locator('#strategyEnemy').blur();
 await page.selectOption('#strategySelf','2');await page.getByText('初手→交代→後追い（限定モデル）',{exact:true}).click();await page.selectOption('#strategyLead','1');await page.selectOption('#strategyCloser','3');
 await page.check('#includeBranch');
 await launch('#runStrategy');await done();
 assert((await page.textContent('#strategyResult')).includes('詳細条件 9/9'));
 assert((await page.textContent('#strategyResult')).includes('完全な3対3'));
 assert((await page.textContent('#strategyResult')).includes('後追い 5/5'));
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'Mobile page must not overflow horizontally');
 await page.click('[data-tab=settings]');await page.click('#partyLibraryOpen');await page.click('#save');await page.waitForFunction(()=>document.getElementById('status').textContent.includes('保存済み'));await page.click('#partyLibraryClose');
 await openStrategy();await launch('#runStrategy');
 await page.click('#partyLibraryOpen');await page.fill('#partyName','計算条件を変えない名前の変更');await page.click('#partyLibraryClose');
 await done();
 assert((await page.textContent('#strategyResult')).includes('新規条件 0'));
 // Ensure a late response cannot replace results after an edit.
 await launch('#runStrategy');await page.selectOption('#workKind','fast_damage');
 await done('以前の入力の結果は表示しません');
 // The saved text/link update before the asynchronous saved-list refresh.
 // Pin the server-issued ID before verifying the UI that arrived later.
 async function saveNamedParty(name){
  await page.click('#partyLibraryOpen');await page.fill('#partyName',name);
  const saved=page.waitForResponse(r=>r.url().endsWith('/app-api/party/save'));
  await page.click('#saveAs');
  const response=await saved;assert.equal(response.status(),200,await response.text());
  const {id,revision}=await response.json();assert(id);assert.equal(revision,1);
  await page.waitForFunction(({name,id})=>document.getElementById('partyState').textContent.includes(name)&&
   document.getElementById('saved').value===id,{name,id});
  return id;
 }
 // Save two independent named snapshots and verify restored opponent, IV and strategy.
 const partyA=await saveNamedParty('大会A');
 const savedLink=page.locator('#partyBattleLink');
 const link=new URL(await savedLink.getAttribute('href'),config.url);
 assert.equal(link.pathname,'/app/team-battle');
 assert.deepEqual(Object.fromEntries(new URLSearchParams(link.hash.slice(1))),{party:partyA,revision:'1'});
 await page.click('#partyLibraryClose');

 const aOwn=await page.locator('#members [data-field=atk]').first().inputValue();
 const aStrategy=await page.inputValue('#strategyEnemy');
 await page.click('[data-tab=compose]');
 await page.locator('#members details').first().evaluate(el=>el.open=true);
 await page.locator('#members [data-field=atk]').first().fill(aOwn==='7'?'8':'7');
 assert.equal(await savedLink.getAttribute('href'),null,'Unsaved IV changes must not link the old saved revision');

 await page.click('[data-tab=selection]');
 await page.locator('#selection details.mon').first().evaluate(el=>el.open=true);
 await page.locator('#selection [data-field=atk]').first().fill('9');
 const partyB=await saveNamedParty('大会B');assert.notEqual(partyA,partyB);
 await page.selectOption('#saved',partyA);await page.click('#load');
 await page.waitForFunction(()=>document.getElementById('partyState').textContent.includes('大会A'));
 assert.equal(await page.locator('#members [data-field=atk]').first().inputValue(),aOwn);
 assert.equal(await savedLink.getAttribute('href'),link.pathname+link.hash,'Restoring the same revision restores its exact battle link');

 assert.equal(await page.inputValue('#strategyEnemy'),aStrategy);
 assert.equal(await page.locator('#selection [data-field=atk]').first().inputValue(),'0','Restore the attack IV provided by the Japanese CSV');
 await page.selectOption('#saved',partyB);await page.click('#load');
 await page.waitForFunction(()=>document.getElementById('partyState').textContent.includes('大会B'));
 await page.click('#partyLibraryClose');
 assert.equal(await page.locator('#selection [data-field=atk]').first().inputValue(),'9');
 assert.equal(await page.locator('#members [data-field=atk]').first().inputValue(),aOwn==='7'?'8':'7');
 await page.click('[data-tab=settings]');
 assert.equal(await page.inputValue('#metaWeights select[data-species=quagsire]'),'4');
 // Real authenticated search from bundled meta; apply one suggested change if improved.
 // Autocomplete the whole party, compare endpoints and inspect a real 2-2 heatmap.
 await page.click('[data-tab=compose]');
 await launch('#autoComplete');await done();
 await page.waitForFunction(()=>{
  const r=document.getElementById('swapAdvice').getBoundingClientRect();
  return !document.getElementById('weakness').hidden&&r.top>=0&&r.top<100;
 });
 assert((await page.textContent('#swapAdvice')).includes('自動補完の最終候補'));
 assert((await page.textContent('#weakResult')).includes('構築に使った詳細戦略'));
 assert((await page.textContent('#weakResult')).includes('一次探索'));
 const detailTable=page.getByRole('table',{name:'詳細比較',exact:true});
 const shortlist=page.getByRole('dialog',{name:'候補をまとめて比較'});
 assert.equal(await detailTable.count(),0,'No advanced metrics are expanded by default');
 await page.locator('#swapAdvice').getByRole('button',{name:'候補を表で比較',exact:true}).first().click();
 await shortlist.waitFor();
 const combined=shortlist.getByRole('table',{name:/相手ごとの候補比較/});
 const count=await page.evaluate(()=>latest.optimization.finalists.length);
 assert.equal(await combined.locator('thead th').count(),count+1);
 const firstRatings=await page.evaluate(()=>{
  const id=latest.optimization.finalists[0].by_shield['2-2'][0].opponent;
  return latest.optimization.finalists.map(p=>p.by_shield['2-2'].find(x=>x.opponent===id)?.ratings||[]);
 });
 const firstRow=await combined.locator('tbody tr').first().locator('td').allTextContents();
 firstRatings.forEach((ratings,i)=>{
  if(ratings.length!==6||!ratings.every(Number.isFinite))assert.equal(firstRow[i],'未計算');
  else assert(firstRow[i].startsWith(String(Math.max(...ratings))));
 });
 for(const width of [320,390]){
  await page.setViewportSize({width,height:844});
  assert(await combined.evaluate(t=>t.getBoundingClientRect().right<=innerWidth));
 }
 await shortlist.getByLabel('自分のシールド').selectOption('0');
 assert(await combined.isVisible());
 await page.keyboard.press('Escape');await shortlist.waitFor({state:'detached'});
 assert.equal(await page.evaluate(()=>lastReportRevision),await page.evaluate(()=>inputRevision),'Table controls do not invalidate the analysis');
 // Real auto-complete fixture has one finalist. Add two labelled fixture lineups
 // to verify the same renderer compares three columns, preserving unknown cells.
 await page.evaluate(()=>{
  const prior=latest;
  const fixture=structuredClone(prior);
  const opt=fixture.optimization,seed=opt.finalists[0],id=seed.by_shield['2-2'][0].opponent;
  fixture.refinement=null;fixture.uncertainty=null;
  for(const [mark,ratings] of [['B',[610,510,500,0,20,400]],['C',[null,750,735,720,800,840]]]){
   const roster=[...seed.roster],id2=roster[0]+mark;
   fixture.labels[id2]=fixture.labels[roster[0]];roster[0]=id2;
   opt.finalists.push({...seed,roster,by_shield:{'2-2':[{opponent:id,ratings}]}});
  }
  latest=fixture;
  try{showPartyCandidateComparison(fixture);}finally{latest=prior;}
 });
 await shortlist.waitFor();
 assert.equal(await combined.locator('thead th').count(),4);
 const sideBySide=await combined.locator('tbody tr').first().locator('td').allTextContents();
 assert.match(sideBySide[1],/^610有利 2体$/);
 assert.equal(sideBySide[2],'未計算');
 await shortlist.getByLabel('表示内容').selectOption('slots');
 await shortlist.getByLabel('6枠を見る候補').selectOption('1');
 assert.equal(await shortlist.getByRole('table',{name:'6枠の相性表'}).locator('tbody tr').count(),6);
 await shortlist.getByRole('button',{name:'閉じる',exact:true}).click();
 await shortlist.waitFor({state:'detached'});
 await page.getByText('候補の順位・評価根拠',{exact:true}).click();
 assert(await detailTable.isVisible());
 assert.equal(await detailTable.locator('tbody tr').count(),5);
 const refinement=await page.evaluate(()=>latest.refinement.finalists.map(p=>p.detail));
 const displayed=await detailTable.locator('tbody tr').evaluateAll(rows=>rows.map(row=>({
  metric:row.dataset.metric, cells:Array.from(row.querySelectorAll('td')).map(td=>({text:td.textContent,hasMeter:!!td.querySelector('meter')}))
 })));
 for(const {metric,cells} of displayed)cells.forEach((cell,i)=>{
  const source=refinement[i],m=source.metrics[metric];
  const value=metric==='total'?source.score:m?.known_weight>=1-1e-9?m.coverage:null;
  assert.equal(cell.text,value==null?'未評価':value.toFixed(3));
  assert.equal(cell.hasMeter,value!=null,'Unknown must never display a zero bar');
 });
 for(const width of [320,390]){
  await page.setViewportSize({width,height:844});
  assert.equal(await detailTable.evaluate(el=>el.getBoundingClientRect().right<=innerWidth),true);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 }

 assert((await page.textContent('#weakResult')).includes('通常技の圧力'));
 assert((await page.textContent('#weakResult')).includes('ゲージ技を受ける役割'));
 const pairRoles=page.locator('#weakResult details[data-pair-roles]');
 assert.equal(await pairRoles.count(),15);
 assert.equal(await pairRoles.first().evaluate(el=>el.open),false,'Role evidence starts collapsed on mobile');
 const numericDetails=page.locator('#weakResult > details').filter({hasText:'シールド・補完ペア・3体選出の詳細数値'});
 assert.equal(await numericDetails.evaluate(el=>el.open),false,'Numeric details stay collapsed by default');
 await numericDetails.locator(':scope > summary').click();
 const summaryTable=page.getByRole('table',{name:'6体の対応力（2枚対2枚）',exact:true});
 assert(await summaryTable.isVisible());
 const actual=await summaryTable.locator('tbody td').evaluateAll(cells=>cells.map(cell=>Number(cell.querySelector('meter')?.value)));
 const expected=await page.evaluate(()=>[latest.team.d0,latest.team.d1,latest.team.unknown_weight]);
 assert.deepEqual(actual,expected);
 const guard=await page.evaluate(()=>partyCoverageRows({d0:0,d1:0,unknown_weight:1}).map(el=>[el.textContent,!!el.querySelector('meter')]));
 assert.deepEqual(guard,[['未計算',false],['未計算',false],['100.0%',true]]);
 assert.equal(await page.getByRole('table',{name:'全15ペアの相互補完',exact:true}).locator('tbody tr').count(),15);
 assert(await page.getByRole('table',{name:'シールド条件別の未対応',exact:true}).isVisible());
 for(const width of [320,390]){
  await page.setViewportSize({width,height:844});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 }

 await pairRoles.first().locator('summary').click();
 assert.equal(await pairRoles.first().evaluate(el=>el.open),true);
 await pairRoles.first().locator('summary').click();
 assert(await page.locator('#swapAdvice .completion-card').count()>=1);
 assert(await page.locator('#swapAdvice .completion-card').count()<=3);
 const firstPlan=page.locator('#swapAdvice .completion-card').first();
 await firstPlan.getByRole('button',{name:'相性表',exact:true}).click();
 const comparison=page.locator('.party-comparison');
 assert(await comparison.locator('table.heatmap tbody tr').count()>=1,'comparison must include real meta opponents');
 assert(await comparison.locator('table.heatmap tbody tr').count()<=8,'page remains compact');
 for(const [own,enemy] of [['0','0'],['1','1'],['2','2'],['0','2'],['2','0']]){
  await comparison.getByLabel('自分のシールド',{exact:true}).selectOption(own);
  await comparison.getByLabel('相手のシールド',{exact:true}).selectOption(enemy);
  assert.equal(await comparison.locator('table').getAttribute('data-shields'),own+'-'+enemy);
  assert(!(await comparison.locator('tbody').textContent()).includes('未計算'));
 }
 await comparison.getByLabel('比較表示',{exact:true}).selectOption('slots');
 assert.equal(await comparison.evaluate(el=>el.open),true);
 assert.equal(await comparison.locator('table tbody tr').count(),6);
 assert.equal(await comparison.locator('table tbody tr').first().locator('td').count(),2);
 assert.equal(await comparison.locator('table tbody tr').first().locator('td strong').count(),2);
 assert(!/初 |案 |[1-6]枠/.test(await comparison.locator('table').textContent()));
 for(const width of [360,390]){
  await page.setViewportSize({width,height:844});
  assert(await comparison.evaluate(el=>el.getBoundingClientRect().width>=innerWidth-2),'comparison uses full viewport');
  assert(await comparison.locator('td strong').first().evaluate(el=>parseFloat(getComputedStyle(el).fontSize)>=18),'Pokemon names remain readable');
  assert(await comparison.locator('td span').first().evaluate(el=>parseFloat(getComputedStyle(el).fontSize)>=22),'ratings remain readable');
  assert.equal(await comparison.evaluate(el=>el.scrollWidth<=el.clientWidth+1),true);
 }
 await comparison.getByRole('button',{name:'次の相手'}).click();
 assert((await comparison.locator('.compare-paging').textContent()).includes('2–2'));
 await comparison.getByLabel('自分のシールド',{exact:true}).selectOption('1');
 assert((await comparison.locator('.compare-paging').textContent()).includes('2–2'),'shield change keeps opponent');
 await comparison.getByLabel('比較表示',{exact:true}).selectOption('summary');
 assert(await comparison.locator('tbody tr').count()<=8);
 await comparison.getByLabel('比較表示',{exact:true}).selectOption('slots');
 assert.equal(await comparison.locator('.compare-scroll').evaluate(el=>el.scrollWidth<=el.clientWidth+1),true,'comparison fits mobile width without horizontal scrolling');
 const rowCount=await comparison.locator('tbody tr').count();assert(rowCount<=8);
 await comparison.getByLabel('比較する提案',{exact:true}).selectOption('0');
 await page.keyboard.press('Escape');
 await page.waitForFunction(()=>!document.querySelector('.party-comparison').open&&document.body.style.overflow==='');
 assert.equal(await comparison.evaluate(el=>el.open),false);
 assert.equal(await page.evaluate(()=>document.body.style.overflow),'');
 await firstPlan.getByRole('button',{name:'相性表',exact:true}).click();
 await comparison.getByRole('button',{name:'比較を閉じる'}).click();
 await page.waitForFunction(()=>!document.querySelector('.party-comparison').open&&document.body.style.overflow==='');
 assert.equal(await comparison.evaluate(el=>el.open),false);
 assert.equal(await page.evaluate(()=>document.body.style.overflow),'');
 const history=firstPlan.locator('details').filter({has:page.getByText('入れ替え履歴',{exact:true})}).last();
 if(await history.count()){
  await firstPlan.getByText('入れ替えの効果と理由',{exact:true}).click();
  await history.locator('summary').click();
  assert((await history.textContent()).includes('交換直前の6体・2枚対2枚'));
  assert((await history.textContent()).includes('改善した相手'));
 }
 // Visual controls must not invalidate the proposal before applying it.

 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'Heatmap must fit mobile viewport with own scrolling');
 const applyFirst=firstPlan.getByRole('button',{name:'この6体を反映',exact:true});
 if(await applyFirst.count()){
  await applyFirst.click();
  assert((await page.textContent('#partyState')).includes('未保存の変更あり'));
  assert((await page.textContent('#status')).includes('再分析'));
 }else assert(await firstPlan.getByRole('button',{name:'採用中の6体',exact:true}).isDisabled());
 await page.click('[data-tab=compose]');
 await launch('#recommend');await done();
 assert((await page.textContent('#swapAdvice')).includes('次に何をすればよい？'));
 assert((await page.textContent('#swapAdvice')).includes('仮候補'));
 const proposals=page.locator('#swapAdvice').getByRole('button',{name:/案を6体に反映/});
 if(await proposals.count()){
  const old=await page.locator('#members [data-field=species]').allTextContents();
  await proposals.first().click();
  assert((await page.textContent('#status')).includes('まだ保存していません'));
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.equal(await page.textContent('#partyState'),'未保存の変更あり（右上の「パーティ」から保存）');
 }
 // This legacy candidate build uses a hypothetical CSV pool, not the owned
 // ledger. The default owned path has a separate authenticated browser test.
 await page.click('[data-tab=compose]');
 await page.selectOption('#partyBuildSource','theory');
 await page.evaluate(text=>{const el=document.getElementById('pool');el.value=text;
  el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));},csv+'\nprimeape,COUNTER,ICE_PUNCH,CLOSE_COMBAT');
 const fixedCard=page.locator('#members details').first();
 if(!await fixedCard.evaluate(el=>el.open))await fixedCard.locator('summary').first().click();
 await fixedCard.locator('[data-field=locked]').check();
 const fullSlots=await page.evaluate(()=>({members:getMon(),locks:locks()}));
 assert(fullSlots.locks.includes(0));
 await launch('#build');await done();
 assert.equal(lastStart.build_source,'theory');
 assert(lastStart.candidate_pool.some(row=>row.species==='primeape'));
 assert.deepEqual(await page.evaluate(()=>latest.search.filled_slots),[]);
 assert.deepEqual(await page.evaluate(()=>({members:getMon(),locks:locks()})),fullSlots);
 assert((await page.textContent('#weakResult')).includes('構築に使った詳細戦略'));
 await page.getByRole('button',{name:'分析',exact:true}).click();
 assert(await page.locator('#weakResult .completion-card').count()<=3);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 await page.getByText('候補の順位・評価根拠',{exact:true}).click();
 const refinedApply=page.locator('#weakResult .completion-card button:not([disabled])').filter({hasText:'この6体を反映'}).first();
 if(await refinedApply.count()){
  await refinedApply.click();
  assert((await page.textContent('#status')).includes('再分析'));
 }
 await page.click('[data-tab=compose]');
 await page.getByText('探索・評価オプション',{exact:true}).click();
 await page.uncheck('#strategyRefinement');
 await page.click('#partyLibraryOpen');await page.click('#save');await page.waitForFunction(()=>document.getElementById('status').textContent.includes('保存済み'));await page.click('#partyLibraryClose');
 await page.check('#strategyRefinement');await page.click('#partyLibraryOpen');await page.click('#load');
 await page.waitForFunction(()=>document.getElementById('status').textContent.includes('読み込みました'));await page.click('#partyLibraryClose');
 assert.equal(await page.isChecked('#strategyRefinement'),false);
 await launch('#build');await done();
 assert(!(await page.textContent('#weakResult')).includes('構築に使った詳細戦略'));
 assert((await page.textContent('#weakResult')).includes('通常技の圧力：未評価'));
 // Optional bounded opponent sensitivity: Japanese legal moves, persisted
 // settings, exact-job completion, cached rerun and mobile report.
 await page.click('[data-tab=compose]');
 const exploration=page.getByText('探索・評価オプション',{exact:true});
 if(!await exploration.evaluate(el=>el.parentElement.open))await exploration.click();
 await page.getByText('相手の技・個体値が不明なときの比較',{exact:true}).click();
 assert.equal(await page.isChecked('#opponentUncertainty'),false);
 await page.check('#opponentUncertainty');await page.check('#strategyRefinement');
 await openDisclosureFor('#hypotheses');
 await page.fill('#hypotheses','ヌオー,マッドショット,アクアテール,ヘドロばくだん,0,15,15');
 await page.locator('#hypotheses').blur();
 await page.click('#partyLibraryOpen');await page.click('#save');await page.waitForFunction(()=>document.getElementById('status').textContent.includes('保存済み'));await page.click('#partyLibraryClose');
 await page.uncheck('#opponentUncertainty');
 await page.click('#partyLibraryOpen');await page.click('#load');await page.waitForFunction(()=>document.getElementById('status').textContent.includes('読み込みました'));await page.click('#partyLibraryClose');
 assert.equal(await page.isChecked('#opponentUncertainty'),true);
 assert((await page.inputValue('#hypotheses')).includes('SLUDGE_BOMB'));
 await launch('#build');await done();
 await page.getByRole('button',{name:'分析',exact:true}).click();
 const previousComparison=page.getByRole('table',{name:'詳細比較（技・IV感度比較前）',exact:true});
 assert.equal(await previousComparison.count(),0,'Intermediate ranking is not displayed until requested');
 await page.getByText('候補の順位・評価根拠',{exact:true}).click();
 await page.getByText('技・IV感度比較前の詳細戦略の順位',{exact:true}).click();
 assert(await previousComparison.isVisible(),'Intermediate ranking is still available');
 const syntheticUnknown=await page.evaluate(()=>{
  const example=structuredClone(latest.refinement);
  example.finalists[0].detail.score=null;
  example.finalists[0].detail.metrics.pressure={coverage:0,known_weight:0.6};
  const root=document.createElement('div');
  showRefinementTable(example,root,false);
  return [...root.querySelectorAll('[data-metric=total] td:first-of-type,[data-metric=pressure] td:first-of-type')]
    .map(el=>[el.textContent,el.querySelector('meter')!==null]);
 });
 assert.deepEqual(syntheticUnknown,[['未評価',false],['未評価',false]]);
 const sensitivity=page.locator('#weakResult [data-uncertainty]');
 assert.equal(await sensitivity.count(),1);
 assert((await sensitivity.textContent()).includes('最大2グループ・各2技構成'));
 assert((await sensitivity.textContent()).includes('担当を固定した評価変動'));
 assert((await sensitivity.textContent()).includes('勝率ではありません'));
 const report=await page.evaluate(()=>latest.uncertainty);
 assert(report.requested_cells<=report.budget.max_cells);
 assert(report.groups.some(g=>g.available_movesets===2));
 assert(report.groups.every(g=>g.hypotheses.every(h=>h.combatant.cp<=1500)));
 assert.equal(await sensitivity.locator('.result button:disabled').count(),1,'Exactly the selected final party is marked active');
 for(const width of [360,390]){
  await page.setViewportSize({width,height:844});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'Sensitivity report fits mobile width');
 }
 await page.click('[data-tab=compose]');await launch('#build');await done();
 assert.equal(await page.evaluate(()=>latest.uncertainty.cache.computed),0,'Same normalized hypotheses reuse the detail cache');
 await page.getByRole('button',{name:'分析',exact:true}).click();
 await page.getByText('候補の順位・評価根拠',{exact:true}).click();
 const chooseSensitivity=page.locator('#weakResult [data-uncertainty] button:not([disabled])').filter({hasText:'この6体を反映'}).first();
 if(await chooseSensitivity.count()){
  await chooseSensitivity.click();assert((await page.textContent('#status')).includes('再分析'));
 }
 assert.equal(errors.length,0,errors.join('\n'));
 const out=process.env.STRATEGY_SCREENSHOT_DIR;
 if(out){fs.mkdirSync(out,{recursive:true});await page.screenshot({path:out+'/strategy-mobile.png',fullPage:true});}
 console.log('Mobile 360/390px: real authenticated gateway/worker/engine, strategy, branches, save/restore, Japanese moves and weights, bounded move/IV sensitivity, actionable swaps, completion and heatmap, cache reuse and stale-response guard passed');
 }catch(e){if(page){console.error('Final app status:',await page.locator('#status').textContent());
  if(lastStart){const current=await page.evaluate(x=>partyCalculationRequest(x.mode,!!x.auto_replacements,!!x.auto_complete),lastStart).catch(()=>null);
   for(const k of Object.keys(lastStart))if(JSON.stringify(lastStart[k])!==JSON.stringify(current?.[k]))console.error('Changed calculation field:',k,JSON.stringify(lastStart[k]),JSON.stringify(current?.[k]));}}
 throw e;
 }finally{if(browser)await browser.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1});
