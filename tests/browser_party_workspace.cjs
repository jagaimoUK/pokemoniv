'use strict';
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict');
const path=require('node:path');
const readline=require('node:readline');

(async()=>{
 const server=spawn('python',['tests/party_strategy_fixture_server.py'],{env:{...process.env,
  PVP_TEAM_BATTLE_ENABLED:'1',PARTY_TEST_NATIVE_BATTLE:'1',PARTY_TEST_OWNED_BUILD:'1',PARTY_TEST_QUALITY_VARIANTS:'1'}});
 let browser;
 server.stderr.on('data',()=>{});
 try{
  const conf=await new Promise((resolve,reject)=>{
   readline.createInterface({input:server.stdout}).once('line',line=>resolve(JSON.parse(line)));
   server.on('exit',()=>reject(Error('fixture stopped')));
  });
  browser=await chromium.launch({executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:['--no-sandbox']});
  const p=await browser.newPage({viewport:{width:390,height:844}}),errors=[],writes=[];
  const shot=async id=>{
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'overflow '+id);
   if(process.env.PARTY_SHOT_DIR)await p.screenshot({path:path.join(process.env.PARTY_SHOT_DIR,id+'.png')});
  };
  const loc=q=>p.locator(q),click=q=>loc(q).first().click();
  p.on('pageerror',e=>{console.error(e.message);errors.push(e.message)});
  p.on('request',r=>{if(r.url().endsWith('/party/save'))writes.push(r.url())});
  let report;
  p.on('response',async r=>{
   if(r.url().endsWith('/party/status')){
    const data=await r.json().catch(()=>({}));
    if(data.status==='done')report=data.result;
    if(data.status==='error')console.error(data.message);
   }
  });
  p.setDefaultTimeout(16000);
  await p.goto(conf.url+'/app/party');await p.fill('#key',conf.key);await click('#login');
  await loc('#workspace').waitFor();await shot('empty');
  await click('#partyLibraryOpen');await p.selectOption('#saved',await loc('#saved option').nth(1).getAttribute('value'));
  await click('#load');await loc('#partyLibraryMessage').filter({hasText:'読み込みました'}).waitFor();await click('#partyLibraryClose');
  await shot('s01');
  const atk=loc('#members [data-field=atk]').first(),originalAtk=await atk.inputValue();
  await click('[data-tab=settings]');await click('#partyReviewNumbers');await click('[data-tab=compose]');
  assert.ok(await p.evaluate(()=>document.body.classList.contains('party-numbered')));
  await click('[data-tab=settings]');await click('#partyReviewNumbers');await click('[data-tab=compose]');
  const cards=loc('#members>details');
  for(let i=0;i<6;i++){
   const card=cards.nth(i),header=card.locator(':scope > summary');
   await header.click();
   await p.waitForFunction(i=>document.querySelectorAll('#members>details')[i].classList.contains('party-editing'),i);
   assert.ok(await card.evaluate(el=>Math.abs(el.getBoundingClientRect().top-el.parentNode.getBoundingClientRect().top)<2&&el.scrollHeight<=el.clientHeight+1));
   await header.click();assert.equal(await card.evaluate(el=>el.open),false);
  }
  assert.equal(await atk.inputValue(),originalAtk);
  const summary=loc('#members>details>summary').first();
  async function drag(dx){
   const box=await summary.boundingBox(),x=box.x+box.width/2,y=box.y+box.height/2;
   await p.mouse.move(x,y);await p.mouse.down();
   if(dx)await p.mouse.move(x+dx,y,{steps:7});else await p.waitForTimeout(540);
   await p.mouse.up();
  }
  for(const count of [1,5,0]){await drag(0);assert.equal(await loc('#members [data-field=locked]:checked').count(),count)}
  const snapshot=()=>p.evaluate(()=>JSON.stringify(getMon()));
  const before=await snapshot();
  await drag(-75);await loc('#partyTip button').click();assert.equal(await snapshot(),before);
  p.once('dialog',d=>d.dismiss());await drag(75);assert.equal(await snapshot(),before);
  p.once('dialog',d=>d.accept());await drag(75);assert.match(await loc('#partyCount').textContent(),/^0/);
  await loc('#partyTip button').click();assert.equal(await snapshot(),before);
  await click('#gestureOpen');await loc('#partyGestures').waitFor();await click('#gestureClose');
  await click('#ownedOnly');assert.equal(await loc('#partyBuildSource').inputValue(),'theory');await click('#ownedOnly');
  // Lose the first poll after a successful start, then retry that same job.
  let starts=0;const jobs=[];
  p.on('request',r=>{
   if(r.url().endsWith('/party/start'))starts++;
   if(r.url().endsWith('/party/status'))jobs.push(r.postDataJSON().job_id);
  });
  await p.route('**/app-api/party/status',r=>r.fulfill({status:401,json:{error:'Unauthorized'}}),{times:1});
  await click('#analyze');
  await loc('#calcDockMsg').getByRole('button',{name:'結果を再取得',exact:true}).waitFor();
  await click('#openStock');
  await loc('#partyPages').getByText('手入力で確認',{exact:true}).first().click();
  const species=loc('#partyPages form input').first();
  await species.fill('未確定入力');
  await loc('#calcDockMsg').getByRole('button',{name:'結果を再取得',exact:true}).click();
  await p.waitForFunction(()=>!startPending,null,{timeout:105000});
  assert.equal(await species.inputValue(),'未確定入力');assert.equal(starts,1);
  assert.equal(new Set(jobs).size,1);assert.ok(jobs.length>1);
  await click('#partyPages>div:not([hidden]) .party-back');await click('.party-back');
  await loc('#partyOverview .party-report').waitFor({timeout:105000});
  await p.waitForFunction(()=>!startPending);
  await p.waitForTimeout(200);await shot('s02');
  assert.ok(report.workspace.fields[0].matches.length>0);
  const analysis=report,matches=report.workspace.fields[0].matches;
  assert.equal(matches[0].panel.length,60);
  const common=matches.flatMap(m=>m.panel.map((_,i)=>[0,1,3].map(j=>m.plans[0].results[j].outcomes[i]))).filter(a=>a.every(v=>'WLD'.includes(v)));
  const scores=[0,1,2].map(i=>common.filter(a=>a[i]==='W').length);
  assert.ok((await loc('#partyOverview').textContent()).includes(scores.join(' → ')+'勝'));
  console.log('S02',scores,common.length,matches.length);
  await loc('#partyOverview').getByText('相性表・ほかの組み合わせ').click();
  assert.ok(await loc('#partyPages table').count()>=18);await click('.party-back');
  await loc('#partyOverview').getByText(/^相手構築の一覧/).click();
  await loc('#partyPages').getByText('このパーティの選出・対戦結果').first().click();
  await click('#partyPages>div:not([hidden]) .party-back');await click('.party-back');
  await click('[data-tab=selection]');await shot('s05');
  // Explicit AI spectator mode reuses the same job, but is isolated from
  // ordinary report results. This is a synthetic response contract check.
  // Native selection/trace parity is covered separately by test_party_spectator.py.
  const observedMatch=analysis.workspace.fields[0].matches[0];
  const simTeam=analysis.workspace.teams[0].slice(0,3),simEnemy=observedMatch.foe.slice(0,3);
  const makeCards=ids=>ids.map(id=>analysis.workspace.labels[id].species);
  const sides=[makeCards(simTeam),makeCards(simEnemy)];
  const frame=(i,elapsed,dead=false,events=[])=>({step:i,turn:i+1,elapsed_ms:elapsed,phase:'turn',events,
    state:{sides:sides.map((row,side)=>({team:row.map(species=>({species,hp:dead&&side===0?0:10,max_hp:10,energy_points:0,buffs:[0,0],cooldown_ms:0})),
      shields:2,active_slot:0,switch_timer_ms:0}))}});
  const fixture={kind:'ai_spectator',seed:1225,policy:'synthetic-test',outcome:'opponent_ko_win',
   selection:{own:[],opponent:[]},practice:null,frames:[
    frame(0,0),frame(1,500,true,[{seq:1,turn:1,kind:'fast',actor:1,species:sides[1][0],move_id:'TACKLE'}])]};
  let watchRequest;
  await p.route('**/app-api/party/start',async route=>{
   watchRequest=route.request().postDataJSON();return route.fulfill({json:{job_id:'spectator-fixture'}});
  },{times:1});
  await p.route('**/app-api/party/status',route=>route.fulfill({json:{status:'done',result:fixture}}),{times:1});
  await loc('#partyLineup').getByText('この相手6体でAI対AIを観戦',{exact:true}).click();
  await loc('#aiSpectator').waitFor();await p.waitForFunction(()=>!startPending);
  assert.equal(watchRequest.spectator,true);
  assert.deepEqual(Object.keys(watchRequest).sort(),['members','mode','opponents','ruleset','spectator']);
  assert.deepEqual(watchRequest.opponents.map(row=>row.species),makeCards(observedMatch.foe));
  assert.equal(await loc('#aiSpectator progress').count(),12);
  await loc('#aiSpectator').getByRole('button',{name:'次へ',exact:true}).click();
  await loc('#aiSpectator').getByText('相手側AIの勝ち（KO）',{exact:true}).waitFor();
  await loc('#aiSpectator').getByRole('button',{name:'前へ',exact:true}).click();
  await loc('#aiSpectator').getByRole('combobox',{name:'再生速度'}).selectOption('2');
  await loc('#aiSpectator').getByRole('button',{name:'再生',exact:true}).click();
  await loc('#aiSpectator').getByText('相手側AIの勝ち（KO）',{exact:true}).waitFor();
  for(const w of [320,390]){
    await p.setViewportSize({width:w,height:844});await shot('ai-spectator-'+w);
  }
  assert.equal(await snapshot(),before);
  assert.ok(await loc('#partyLineup .party-work-panel').count()>0);
  // Resume the original S05 workflow without changing its selected cards.
  const choices=loc('#partyLineup .party-work-panel').nth(2).locator('button');
  await choices.nth(2).click();assert.equal(await choices.nth(2).getAttribute('aria-pressed'),'true');
  const row=loc('#partyLineup .party-work-panel').nth(3).locator('button').first();
  await row.scrollIntoViewIfNeeded();const position=await p.evaluate(()=>scrollY);
  await row.click();await shot('trace');
  await loc('#partyPages').getByText('この組み合わせを練習',{exact:true}).click();
  await loc('#partyPages').getByText('この組み合わせで対戦を練習',{exact:true}).waitFor();
  await click('#partyPages>div:not([hidden]) .party-back');await click('.party-back');
  console.log('return',position,await p.evaluate(()=>scrollY));assert.ok(Math.abs(await p.evaluate(()=>scrollY)-position)<4);
  await loc('#partyLineup').getByText('相手の選出を隠して練習').click();
  assert.equal(await loc('#partyPages .party-work-cards').count(),2);
  await click('.party-back');
  await click('[data-tab=weakness]');
  await loc('#partyOverview').getByText('ポケモンを入れ替える',{exact:true}).click();
  await p.waitForFunction(()=>!startPending&&!!document.querySelector('#partyOverview [aria-pressed]'),null,{timeout:90000});
  await shot('s03');await loc('#partyOverview').getByText(/^対戦結果 /).first().click();
  await loc('#partyPages').getByText(/変更後　/).first().waitFor();await click('.party-back');
  await loc('#partyOverview').getByText('手持ち・育成候補').first().click();
  await p.waitForTimeout(350);await shot('s04');await click('.party-back');
  await click('[data-tab=compose]');await summary.click();
  await loc('#members [data-field=atk]').first().fill('7');await click('[data-tab=weakness]');
  assert.equal(await loc('.party-report').count(),0);
  await click('[data-tab=compose]');await atk.fill(originalAtk);assert.equal(await snapshot(),before);
  const fixed=cards.first().locator('[data-field=locked]');
  await fixed.check();
  const fixedRoster=await snapshot();
  for(const [owned,source] of [[true,'confirmed_inventory'],[false,'theory']]){
   await loc('#ownedOnly').setChecked(owned);
   await click('[data-tab=weakness]');
   const started=p.waitForRequest(r=>r.url().endsWith('/party/start'));
   const finished=p.waitForResponse(async r=>r.url().endsWith('/party/status')&&
    (await r.json()).status==='done',{timeout:140000});
   await loc('#partyOverview').getByText('同じポケモンで個体値・技を比較',{exact:true}).click();
   const request=(await started).postDataJSON();
   assert.equal(request.quality.source,source);
   assert.deepEqual(request.locked_slots,[0]);
   const {result}=await (await finished).json(),q=result.quality;
   await p.waitForFunction(()=>!startPending);
   assert.equal(q.source,source);
   assert.equal(q.intent,'individuals');
   assert.equal(q.keep_species,true);
   assert.ok(q.plans.length>1);
   for(const {roster} of q.plans){
    assert.equal(roster[0],result.roster[0]);
    assert.deepEqual(roster.map(id=>result.labels[id].species),result.roster.map(id=>result.labels[id].species));
   }
   const ideals=Object.keys(q.provenance).filter(id=>q.provenance[id]==='theory_ideal');
   if(owned){
    assert.deepEqual(ideals,[]);
   }else{
    assert.ok(ideals.some(id=>{
     const original=result.labels[q.variants[id]?.current];
     return original&&original.species===result.labels[id].species&&
      original.ivs.some((value,i)=>value!==result.labels[id].ivs[i]);
    }),'expected a theoretical IV alternative for the same species');
    const choices=q.ranking.filter(i=>i!==0&&q.plans[i].roster.some((id,j)=>id!==result.roster[j]));
    const choice=choices.findIndex(i=>q.plans[i].roster.some(id=>ideals.includes(id)));
    assert.ok(choice>=0,'expected a theory plan in the comparison');
    const plan=q.plans[choices[choice]];
    assert.ok(plan.roster.every((id,i)=>!ideals.includes(id)||plan.unowned_slots.includes(i)));
    await loc('#partyOverview .party-work-panel').first().locator('button[aria-pressed]').nth(choice).click();
    await loc('#partyOverview').getByText('未確認・未所持または要育成の候補は、この画面から反映できません。',{exact:true}).waitFor();
    assert.equal(await loc('#partyOverview [data-quality-apply]').count(),0);
   }
   assert.equal(await snapshot(),fixedRoster);
   await click('[data-tab=compose]');
  }
  await loc('#ownedOnly').check();
  await fixed.uncheck();
  // The blind entry uses only the previously captured synthetic response.
  await p.route('**/app-api/party/status',r=>r.fulfill({json:{job_id:'blind-fixture',status:'done',result:analysis}}));
  await p.route('**/app-api/party/start',r=>r.fulfill({json:{job_id:'blind-fixture'}}));
  await click('#analyze');await loc('#partyOverview .party-report').waitFor();
  await click('[data-tab=selection]');await loc('#partyLineup').getByText('相手の選出を隠して練習').click();
  const battle=p.waitForResponse(r=>r.url().endsWith('/app-api/team-battle/start'));
  await loc('#partyPages').getByText('相手の選出を隠して対戦開始').click();
  const response=await battle;assert.equal(response.status(),200);
  const data=response.request().postDataJSON();
  assert.ok(matches[0].panel.some(line=>line.every((id,i)=>analysis.workspace.labels[id].species===data.opponent_members[i].species)));
  assert.equal(await loc('#quick-cpu-slots').isVisible(),false);
  assert.deepEqual(errors,[]);assert.equal(writes.length,0);console.log('party screens PASS');
 }finally{await browser?.close();server.kill()}
})().catch(err=>{console.error(err);process.exitCode=1});
