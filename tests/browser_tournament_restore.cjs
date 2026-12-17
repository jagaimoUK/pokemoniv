'use strict';
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {chromium}=require('playwright');
const fixtures=require('./fixtures/strategy_gamemaster.json');
const slots=fixtures.pokemon.slice(0,6).map(m=>({species:m.speciesId,fast:m.fastMoves[0],charged1:m.chargedMoves[0],charged2:null}));
const fixtureCode=`
import os,runpy,tempfile
with tempfile.TemporaryDirectory() as folder:
 os.environ["PVP_TOURNAMENT_AI_STORAGE_DIR"]=folder
 os.environ["PVP_TOURNAMENT_AI_ENABLED"]="0"
 runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
(async()=>{
 for(const width of [320,390]){
  const fixture=spawn('python',['-B','-c',fixtureCode],{stdio:['ignore','pipe','inherit']});
  let browser;
  try{
   const conf=await new Promise((resolve,reject)=>{
    let line='';fixture.stdout.on('data',x=>{line+=x;const i=line.indexOf('\n');if(i>=0)resolve(JSON.parse(line.slice(0,i)));});
    fixture.on('exit',code=>reject(Error('fixture '+code)));
   });
   browser=await chromium.launch({executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
   const context=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   const page=await context.newPage();
   const ops=[];const browserErrors=[];
   page.on('pageerror',err=>browserErrors.push(err.message));
   page.on('request',req=>{if(req.url().endsWith('/app-api/tournament-analysis'))ops.push(req.postDataJSON().operation);});
   await context.route('**/*',route=>route.request().url().startsWith(conf.url+'/')?route.continue():route.abort());
   const endpoint='/app-api/tournament-analysis';
   async function post(data,credential=conf.key){
    return page.evaluate(async({endpoint,data,credential})=>{
     const response=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json',...(credential?{Authorization:'Bearer '+credential}:{})},body:JSON.stringify(data)});
     return [response.status,await response.json().catch(()=>null)];
    },{endpoint,data,credential});
   }
   await page.goto(conf.url+'/app/party');
   await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
   await page.waitForSelector('#workspace:not([hidden])');
   const [s1,one]=await post({operation:'save-roster',name:'保存済み見本A',slots});assert.equal(s1,200,JSON.stringify(one));
   const [s2,two]=await post({operation:'save-roster',name:'保存済み見本B',slots});assert.equal(s2,200);
   const [sg]=await post({operation:'save-game',roster_id:one.roster_id,series_id:null,game:1,lead:0,bench:[1,2],outcome:'loss'});assert.equal(sg,200);
   await page.locator('[data-tab=selection]').tap();
   if(process.env.REGISTRY_RESTORE_BASELINE==='1'){
    assert.equal(await page.locator('#tourOpponent option').count(),1);
    assert.equal(ops.filter(op=>op==='list-opponents').length,0);
    await page.locator('#tourLoad').tap();
    await page.waitForFunction(()=>document.querySelector('#tourOpponent').options.length===3);
    await page.reload();await page.waitForSelector('#workspace:not([hidden])');
    await page.locator('[data-tab=selection]').tap();await page.locator('#tourLoad').tap();
    await page.waitForFunction(()=>document.querySelector('#tourNotice').textContent.includes('HTTP 401'));
    console.log('baseline reproduced '+width+'px: committed SQLite records hidden on open; cookie-only refresh cannot reconnect');
    continue;
   }
   await page.waitForFunction(()=>document.querySelector('#tourOpponent').options.length===3);
   assert.equal(await page.locator('#tourOpponent').inputValue(),'');
   await page.locator('#tourOpponent').selectOption(one.opponent_id);
   await page.waitForFunction(()=>document.querySelector('#tourPastGames').textContent.includes('負け'));
   assert.match(await page.locator('#tourBo3Slots').textContent(),/第1試合：保存済み.*第2試合：入力できます.*第3試合：未記録/);
   await page.locator('#tourUseAnalysis').tap();
   assert.deepEqual(await page.evaluate(()=>getTournamentRegisteredInput().outcomes),['loss']);
   await page.locator('#tourManualLink').tap();
   await page.locator('#tournamentExport details[open]').waitFor();
   const before=ops.length;
   await page.reload();
   await page.waitForSelector('#workspace:not([hidden])');
   await page.locator('[data-tab=selection]').tap();
   await page.locator('#tourRegistryReconnect').waitFor();
   assert.equal(await page.locator('#tourOpponent option').count(),1);
   // Cookie continued to unlock Party, not the protected registry.
   assert.equal((await post({operation:'list-opponents'},''))[0],401);
   await page.locator('#tourRegistryKey').fill('unrelated-credential');
   await page.getByRole('button',{name:'接続して復元'}).tap();
   await page.waitForFunction(()=>document.querySelector('#tourNotice').textContent.includes('キーを確認できません'));
   assert.equal(await page.locator('#tourOpponent option').count(),1);
   // Verify an unsubmitted draft is not overwritten on reconnect.
   await page.locator('#tourAdd').tap();await page.locator('#tourName').fill('未保存の下書き');
   await page.locator('#tourRegistryKey').fill(conf.key);
   await page.getByRole('button',{name:'接続して復元'}).tap();
   await page.waitForFunction(()=>document.querySelector('#tourOpponent').options.length===3);
   assert.equal(await page.locator('#tourName').inputValue(),'未保存の下書き');
   await page.waitForFunction(id=>document.querySelector('#tourOpponent').value===id,one.opponent_id);
   await page.waitForFunction(()=>document.querySelector('#tourPastGames').textContent.includes('負け'));
   assert.equal(await page.locator('#tourRegistryKey').inputValue(),'');
   await page.locator('#tourCancelRoster').tap();
   await page.locator('#tourOpponent').selectOption(two.opponent_id);
   await page.waitForFunction(()=>!document.querySelector('#tourSaveGame').disabled);
   assert.match(await page.locator('#tourBo3Slots').textContent(),/第1試合：入力できます/);
   await page.locator('#tourOpponent').selectOption(one.opponent_id);
   await page.waitForFunction(()=>document.querySelector('#tourPastGames').textContent.includes('負け'));
   const filtered=page.waitForRequest(req=>req.url().endsWith(endpoint)&&req.postDataJSON().operation==='list-history');
   await page.locator('#tourHistoryLink').tap();
   assert.equal((await filtered).postDataJSON().opponent_id,one.opponent_id);
   await page.waitForFunction(()=>document.querySelector('#tournamentHistoryStatus').textContent.includes('まだありません'));
   assert(ops.slice(before).every(op=>['list-opponents','list-series','list-history'].includes(op)));
   await context.clearCookies();
   await page.reload();
   await page.locator('#auth:not([hidden])').waitFor();
   assert.equal(await page.locator('#tourOpponent option').count(),1);
   await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
   await page.waitForSelector('#workspace:not([hidden])');
   await page.locator('[data-tab=selection]').tap();
   await page.waitForFunction(()=>document.querySelector('#tourPastGames').textContent.includes('負け'));
   assert.deepEqual(browserErrors,[]);
   const mem=await page.evaluate(()=>Object.entries(sessionStorage).filter(([k])=>k==='tour-registry-selection-v1'));
   assert.equal(mem.length,1);
   assert(!mem[0][1].includes(conf.key));
   assert.deepEqual(Object.keys(JSON.parse(mem[0][1])).sort(),['roster','series','who']);
   process.stdout.write('registry restore on real HTTP and sqlite '+width+'px PASS\n');
  }finally{await browser?.close();fixture.kill();}
 }
})().catch(err=>{console.error(err);process.exitCode=1;});
