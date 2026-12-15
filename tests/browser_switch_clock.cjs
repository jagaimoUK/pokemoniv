// Real local authenticated gateway, production-type native worker, frozen practice data.
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const playwright=require(process.env.PLAYWRIGHT||'playwright');
const key='switch-clock-browser-test-'+'x'.repeat(32);
const fixture=String.raw`
import sys
from unittest.mock import patch
from test_switch_clock_http import SwitchClockHTTPTests, real

t=SwitchClockHTTPTests()
try:
    t.setUp()
    origin=f'http://127.0.0.1:{t.gateway.server_port}'
    with patch.object(real.gateway,'APP_ORIGIN',origin):
        print(origin,flush=True)
        sys.stdin.read()
finally:
    t.doCleanups()
`;
const ID=s=>'#switch-clock-'+s;
const route='/app-api/team-battle/';
const checkWidth=async(origin,width)=>{
  const b=await playwright.chromium.launch(process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN,args:['--no-sandbox']}:{});
  const context=await b.newContext({viewport:{width,height:780},isMobile:true,hasTouch:true});
  const page=await context.newPage(), errors=[],requests=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(r.url().startsWith(origin+route))requests.push(r.url().slice((origin+route).length));});
  async function action(selector,operation){
    const got=page.waitForResponse(r=>r.url()===origin+route+operation);
    await page.locator(selector).tap();
    const response=await got;
    assert.equal(response.status(),200,await response.text());
    return response.json();
  }
  async function status(label) {
    await page.waitForFunction(([selector,expected])=>document.querySelector(selector).textContent.includes(expected),[ID('status'),label]);
    assert.equal(await page.locator(ID('lesson')).evaluate(e=>e.scrollWidth<=e.clientWidth&&e.getBoundingClientRect().width<=innerWidth),true);
  }
  try{
    const login=await context.request.post(origin+'/app-api/session',{headers:{Authorization:'Bearer '+key},data:{}});
    assert.equal(login.status(),200);
    const response=await page.goto(origin+'/app/team-battle');
    assert.match(response.headers()['content-security-policy'],/script-src 'sha256-/);
    await page.locator('#practice-format').selectOption('quick');
    const s=await action(ID('start'),'start');
    assert.equal(s.exercise_id,'switch-window-v1');
    assert.equal(s.exercise_result,undefined);
    assert.equal(await page.getByRole('dialog').getAttribute('aria-labelledby'),'switch-clock-title');
    await status('1.0秒 ／ 交代できない');
    assert.equal(await page.evaluate(selector=>document.activeElement.matches(selector),ID('wait')),true);
    await new Promise(resolve=>setTimeout(resolve,680)); // Detect accidental normal 500 ms auto-step.
    assert.deepEqual(requests,['start']);
    assert.equal(await page.locator(ID('swap')).isVisible(),false);
    if(width===320){
      const a=await action(ID('wait'),'step');
      assert.equal(a.exercise_result,undefined);
      await status('0.5秒 ／ 交代できる');
      const done=await action(ID('swap'),'step');
      assert.equal(done.exercise_result.status,'switch_clock_wait_verified');
      await status('45.0秒 ／ 交代済み');
      const retry=await action(ID('retry'),'start');
      assert.notEqual(retry.battle_id,s.battle_id);
      assert.deepEqual(retry.observation,s.observation);
      assert.equal(retry.exercise_result,undefined);
      await status('1.0秒 ／ 交代できない');
      assert.deepEqual(requests,['start','step','step','close','start']);
    }else{
      assert.equal((await action(ID('bubble'),'step')).exercise_result,undefined);
      await status('0.5秒 ／ 交代できない');
      const locked=await action(ID('wait'),'step');
      assert.equal(locked.exercise_result,undefined);
      await status('0.0秒 ／ 交代できない');
      assert.match(await page.locator(ID('feedback')).textContent(),/あと1ターン/);
      const count=requests.length;
      await new Promise(resolve=>setTimeout(resolve,680));
      assert.equal(requests.length,count);
      assert.equal(await page.locator(ID('swap')).isVisible(),false);
      assert.equal((await action(ID('wait'),'step')).exercise_result,undefined);
      await status('0.0秒 ／ 交代できる');
      const done=await action(ID('swap'),'step');
      assert.equal(done.exercise_result.status,'switch_clock_bubble_verified');
      await status('45.0秒 ／ 交代済み');
      assert.deepEqual(requests,['start','step','step','step','step']);
    }
    assert.equal(requests.includes('restart')||requests.includes('rematch'),false);
    await action(ID('close'),'close');
    await page.locator(ID('lesson')).waitFor({state:'hidden'});
    if(width===390){
      let release, admitted;
      const held=new Promise(resolve=>{release=resolve;});
      const serverStarted=new Promise(resolve=>{admitted=resolve;});
      await page.route(origin+route+'start',async intercept=>{
        const response=await intercept.fetch();
        admitted();
        await held;
        await intercept.fulfill({response});
      },{times:1});
      const started=page.waitForResponse(origin+route+'start');
      await page.locator(ID('start')).tap();
      await serverStarted;
      try{
        await page.keyboard.press('Escape');
        assert.equal(await page.locator(ID('lesson')).isVisible(),true);
        assert.equal(await page.locator(ID('close')).isDisabled(),true);
      }finally{release();}
      const beforeFailure=await (await started).json();
      await status('1.0秒 ／ 交代できない');
      const old=beforeFailure.battle_id;
      const stateOf=id=>context.request.post(origin+route+'state',{data:{battle_id:id}});
      await page.route(origin+route+'close',r=>r.fulfill({status:503,json:{error:'synthetic close error'}}),{times:1});
      await page.locator(ID('close')).tap();
      await page.waitForFunction(selector=>document.querySelector(selector).textContent.includes('終了を確認できません'),ID('feedback'));
      assert.equal(await page.locator(ID('lesson')).isVisible(),true);
      assert.equal((await stateOf(old)).status(),200);
      assert.equal(requests.at(-1),'close');
      const afterFailure=await action(ID('retry'),'start');
      assert.notEqual(afterFailure.battle_id,old);
      assert.deepEqual(afterFailure.observation,beforeFailure.observation);
      assert.deepEqual(requests.slice(-2),['close','start']);
      assert.equal((await stateOf(old)).status(),404);
      await action(ID('close'),'close');
      assert.equal((await stateOf(afterFailure.battle_id)).status(),404);
      await page.locator(ID('lesson')).waitFor({state:'hidden'});
      const ordinary=await context.request.post(origin+route+'start',{data:{tactical_problem:'banked-charge-v1'}});
      assert.equal(ordinary.status(),200);
      const unaffected=await ordinary.json();
      await page.route(origin+route+'start',r=>r.fulfill({status:200,json:unaffected}),{times:1});
      await action(ID('start'),'start');
      await page.waitForFunction(selector=>document.querySelector(selector).textContent.includes('採点しません'),ID('feedback'));
      assert.equal(await page.locator(ID('lesson')).isVisible(),true);
      const count=requests.length;
      await page.locator(ID('close')).tap();
      await page.locator(ID('lesson')).waitFor({state:'hidden'});
      assert.equal(requests.length,count); // An unrelated authenticated session is not this dialog's lease.
      assert.equal((await stateOf(unaffected.battle_id)).status(),200);
      assert.equal((await context.request.post(origin+route+'close',{data:{battle_id:unaffected.battle_id}})).status(),200);
    }
    assert.deepEqual(errors,[]);
    console.log(width+'px: authentic fixed lesson, no unexpected auto-step, viewport fits');
  }finally{await b.close();}
};
(async()=>{
  const server=spawn(process.env.PYTHON_BIN||'python3',['-B','-c',fixture],{
    env:{...process.env,PVP_API_KEY:key,PYTHONPATH:'.:tests',PYTHONDONTWRITEBYTECODE:'1'},
    stdio:['pipe','pipe','pipe']});
  server.stderr.pipe(process.stderr);
  const exited=new Promise(resolve=>server.once('exit',resolve));
  try{
    const setup=createInterface({input:server.stdout});
    const {value:ready}=await setup[Symbol.asyncIterator]().next();
    assert.match(ready||'',/^http:\/\/127\.0\.0\.1:\d+$/);
    await checkWidth(ready,320);
    await checkWidth(ready,390);
  }finally{server.stdin.end();await exited;}
})().catch(error=>{console.error(error);process.exitCode=1;});

