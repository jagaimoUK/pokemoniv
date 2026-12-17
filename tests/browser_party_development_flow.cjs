'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const fs=require('node:fs');
(async()=>{
 const srv=spawn('python',['tests/party_strategy_fixture_server.py'],{stdio:['ignore','pipe','inherit'],
  env:{...process.env,PVP_TEAM_BATTLE_ENABLED:'1',PARTY_TEST_NATIVE_BATTLE:'1',PARTY_TEST_OWNED_BUILD:'1',PARTY_TEST_QUALITY_LOW_CP:'1'}});
 let browser;
 try {
  const conf=await new Promise((resolve,reject)=>{srv.stdout.once('data',x=>resolve(JSON.parse(x)));srv.once('exit',x=>reject(Error('fixture '+x)));});
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:['--no-sandbox','--disable-dev-shm-usage']});
  const page=await browser.newPage({viewport:{width:390,height:844}});
  page.setDefaultTimeout(25000);
  const rows=JSON.parse(fs.readFileSync('tests/fixtures/strategy_rows.json','utf8')).slice(0,6);
  const slot=rows.findIndex(r=>r.species==='quagsire');
  rows[slot]={species:'wooper',fast:'MUD_SHOT',charged1:'STONE_EDGE',charged2:'MUD_BOMB',atk:1,def:14,hp:13,level_override:10};
  const results=[];let writes=0;
  page.on('response',async r=>{if(r.url().endsWith('/party/status')){const v=await r.json().catch(()=>null);if(v?.status==='done')results.push(v.result);}});
  page.on('request',r=>{if(r.url().endsWith('/party/save'))writes++;});
  await page.goto(conf.url+'/app/party');
  await page.fill('#key',conf.key);await page.click('#login');
  await page.waitForSelector('#workspace:not([hidden])');
  await page.evaluate(v=>renderMon(v),rows);
  await page.locator('.tabs [data-tab=weakness]').click();
  const detail=page.getByText('育成・技構成の比較候補（詳細）',{exact:true});
  for(const [button,title,canEvolve] of [
   ['#compareIndividuals','個体改善：同じ6種族',false],
   ['#compareReplacements','入れ替え提案：種族を含めて比較',true]]){
   await page.locator(button).click();
   const pane=page.locator('#partyQualityResult');
   await pane.getByText(title,{exact:true}).waitFor();
   await detail.click();
   const rendered=await detail.locator('..').textContent();
   const {quality:q,labels}=results.at(-1);
   const entries=Object.entries(q.variants);
   assert.ok(entries.some(([id,v])=>v.kind==='power_up'&&labels[v.current].cp<labels[id].cp&&labels[id].cp<=1500&&labels[v.current].species==='wooper'));
   assert.equal(entries.some(([id,v])=>v.kind==='evolve'&&labels[id].species==='quagsire'),canEvolve);
   assert.equal(rendered.includes('進化・技選択'),canEvolve);
   const power=detail.locator('..').getByText(/^強化 ／.+CP/).first();
   await power.click();
   assert.equal(await power.locator('..').getByText('育成費用：未確認（すな・アメ・アメXL）',{exact:true}).isVisible(),true);
   if(canEvolve){
    const evolved=detail.locator('..').getByText(/^進化・技選択 ／.+CP/).first();
    await evolved.click();
    assert.equal(await evolved.locator('..').getByText(/図鑑データの経路のみ照合/).isVisible(),true);
    assert.equal(await evolved.locator('..').getByText(/技の取得可否：未確認/).isVisible(),true);
   }
   assert.ok(entries.every(([id,v])=>v.requires_training&&q.provenance[id]==='development_hypothesis'&&q.provenance[v.current]==='confirmed_inventory'));
   console.log(q.intent,entries.map(([id,v])=>[v.kind,labels[v.current].cp,labels[id].cp]),q.requested,q.total_seconds,q.counts.completed,q.counts.timeouts);
  }
  assert.equal((await page.evaluate(()=>getMon()))[slot].species,'wooper');
  assert.equal(writes,0);
 }finally{await browser?.close();srv.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
