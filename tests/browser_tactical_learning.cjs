'use strict';
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const {chromium}=require('playwright');
const code=`
import json,sys
from unittest.mock import patch
from test_tactical_history import SavedHistoryTests, gateway
t=SavedHistoryTests()
try:
    t.setUp()
    app=t.app
    origin=f'http://127.0.0.1:{app.gateway.server_port}'
    with patch.object(gateway,'APP_ORIGIN',origin):
        print(json.dumps(dict(origin=origin,key=gateway.API_KEY,**t.generated.payload)),flush=True)
        sys.stdin.read()
    assert not t.store.path.exists(), "Learning panel never writes history"
finally:
    t.doCleanups()
`;
(async()=>{
 const server=spawn('python',['-B','-c',code],{env:{...process.env,PYTHONPATH:'.:tests',PYTHONDONTWRITEBYTECODE:'1'},stdio:['pipe','pipe','pipe']});
 let browser;
 const exited=new Promise(resolve=>server.once('exit',resolve));
 const prefix='/app-api/team-battle/';
 server.stderr.pipe(process.stderr);
 try{
  const {value}=await createInterface({input:server.stdout})[Symbol.asyncIterator]().next();
  const {origin,key,own_members,opponent_members}=JSON.parse(value);
  browser=await chromium.launch({headless:true,
    executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
  const ctx=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const page=await ctx.newPage(), calls=[], errors=[];
  page.on('request',req=>{if(req.url().startsWith(origin+prefix))calls.push(req.postDataJSON())});
  page.on('pageerror',err=>errors.push(err.message));
  await page.goto(origin+'/app/team-battle');
  await page.locator('#key').fill(key);
  await page.getByRole('button',{name:'接続',exact:true}).tap();
  await page.locator('#setup').waitFor();
  await page.selectOption('#practice-format','quick');
  await page.locator('#tactical-learning summary').tap();
  assert.match(await page.locator('#learn-summary').textContent(),/対人・大会の観測：この画面では未集計/);
  await page.locator('#learn-spend').tap();
  assert.match(await page.locator('#learn-explain').textContent(),/どちらも候補/);
  await page.locator('#learn-bank').tap();
  assert.match(await page.locator('#learn-explain').textContent(),/ゲージを後で使え/);
  assert.equal(calls.length,0);
  for(const width of [390,320]){
    await page.setViewportSize({width,height:844});
    assert(await page.locator('#tactical-learning').evaluate(el=>el.scrollWidth<=el.clientWidth&&el.getBoundingClientRect().width<=innerWidth));
  }
  await page.locator('#practice-history summary').tap();
  const history=page.waitForResponse(r=>r.url()===origin+prefix+'history');
  await page.locator('#history-load').tap();
  assert.equal((await history).status(),200);
  await page.waitForFunction(()=>document.querySelector('#learn-summary').textContent.includes('表示中 0件'));
  assert.deepEqual(calls,[{action:'list'}]);
  const start=page.waitForResponse(r=>r.url()===origin+prefix+'start');
  await page.locator('#learn-replay').tap();
  const response=await start; assert.equal(response.status(),200,await response.text());
  const replay=await response.json();
  assert.equal(replay.exercise_id,'banked-charge-v1');
  assert.equal(replay.tactical_source,'synthetic_fixed');
  assert.deepEqual(calls[1],{tactical_problem:'banked-charge-v1'});
  // End the actual visible fixed exercise before the independent native match;
  // in-flight animations/automatic waits must never race the next HTTP step.
  const closed=page.waitForResponse(r=>r.url()===origin+prefix+'close');
  await page.locator('#close').tap(); assert.equal((await closed).status(),200);
  await page.waitForFunction(()=>current===null);

  // Native standard Quick result through the same authorized browser route.
  // The app's render hook consumes the actual response, not a mock outcome.
  async function post(operation,data){
    const r=await ctx.request.post(origin+prefix+operation,{headers:{Authorization:'Bearer '+key},data});
    assert.equal(r.status(),200,await r.text());
    return r.json();
  }
  let state=await post('start',{quick_three:true,own_members,opponent_members});
  for(let i=0;i<400&&state.status==='battle';i++){
    const legal=state.observation.legal_actions, decision=legal.includes('fast')?'fast':legal[0];
    state=await post('step',{battle_id:state.battle_id,revision:state.revision,action:decision});
  }
  assert.equal(state.status,'terminated');
  await page.evaluate(snapshot=>{
    const active=current;
    try{current=snapshot;render();render()}finally{current=active}
  },state);
  assert.match(await page.locator('#learn-summary').textContent(),/勝敗が確定 1／1試合/);
  await post('close',{battle_id:state.battle_id});
  assert.equal(errors.length,0);
  console.log('320/390: actual authenticated practice panel, explicit fixed replay and owner-list only');
 }finally{
  if(browser)await browser.close();
  server.stdin.end();
  assert.equal(await exited,0);
 }
})().catch(err=>{console.error(err);process.exitCode=1});
