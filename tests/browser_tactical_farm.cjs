// Local synthetic authenticated browser check. Requires verified PINNED_* fixtures.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const playwright = require(process.env.PLAYWRIGHT || 'playwright');
const key = 'farm-browser-test-' + 'x'.repeat(32);
const route = '/app-api/team-battle/';
const fixture = String.raw`
import sys
from unittest.mock import patch
from test_tactical_farm_http import FarmHTTPTests, real
t=FarmHTTPTests()
try:
    t.setUp()
    origin=f'http://127.0.0.1:{t.gateway.server_port}'
    with patch.object(real.gateway,'APP_ORIGIN',origin):
        print(origin,flush=True)
        sys.stdin.read()
finally:
    t.doCleanups()
`;
async function check(browser, origin, width, choice) {
  const context = await browser.newContext({viewport:{width,height:760},isMobile:true,hasTouch:true});
  try {
    const page = await context.newPage();
    const errors=[], traffic=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(r.url().startsWith(origin+route))traffic.push(r.url().slice((origin+route).length));});
    const login = await context.request.post(origin+'/app-api/session',{headers:{Authorization:'Bearer '+key},data:{}});
    assert.equal(login.status(),200);
    const response = await page.goto(origin+'/app/team-battle');
    assert.match(response.headers()['content-security-policy'],/script-src 'sha256-/);
    await page.locator('#practice-format').selectOption('quick');
    async function tap(name, operation) {
      const pending = page.waitForResponse(r=>r.url()===origin+route+operation);
      await page.locator('#farm-'+name).tap();
      const r=await pending;
      assert.equal(r.status(),200,await r.text());
      return r.json();
    }
    const opening=await tap('start','start');
    assert.equal(opening.exercise_result,undefined);
    await page.locator('#farm-'+(choice==='farm'?'fast':'charge')).waitFor({state:'visible'});
    await new Promise(resolve=>setTimeout(resolve,650));
    assert.deepEqual(traffic,['start']);
    const path=choice==='farm'?['fast','wait','fast','wait','fast','wait','fast','wait','wait']:['charge','wait'];
    for (const [i,action] of path.entries()) {
      const next=await tap(action,'step');
      if(i+1<path.length)assert.equal(next.exercise_result,undefined);
      else assert.equal(next.exercise_result.actual,choice);
    }
    await page.waitForFunction(()=>document.querySelector('#farm-status').textContent.includes('ゲージ 70'));
    assert.match(await page.locator('#farm-status').textContent(),/53.*70.*2.*65.*0.*0/);
    assert.equal(await page.locator('#farm-lesson').evaluate(el=>el.scrollWidth<=el.clientWidth&&el.getBoundingClientRect().width<=innerWidth),true);
    const replay=await tap('retry','start');
    assert.notEqual(replay.battle_id,opening.battle_id);
    assert.deepEqual(replay.observation,opening.observation);
    await tap('close','close');
    await page.locator('#farm-lesson').waitFor({state:'hidden'});
    assert.deepEqual(traffic,['start',...path.map(()=> 'step'),'close','start','close']);
    assert.deepEqual(errors,[]);
    console.log(width+'px: authenticated '+choice+' branch, verified trade-off, repeat, close');
  } finally { await context.close(); }
}
(async()=>{
  const server = spawn(process.env.PYTHON_BIN||'python3',['-B','-c',fixture],{
    env:{...process.env,PVP_API_KEY:key,PYTHONPATH:'.:tests',PYTHONDONTWRITEBYTECODE:'1'},stdio:['pipe','pipe','pipe']});
  server.stderr.pipe(process.stderr);
  const exited = new Promise(resolve=>server.once('exit',resolve));
  try{
    const {value:origin}=await createInterface({input:server.stdout})[Symbol.asyncIterator]().next();
    assert.match(origin||'',/^http:\/\/127\.0\.0\.1:\d+$/);
    for(const [width, choice] of [[320,'farm'],[390,'spend']]){
      const browser=await playwright.chromium.launch({executablePath:process.env.CHROME_BIN||'/usr/bin/chromium',args:['--no-sandbox']});
      try{await check(browser,origin,width,choice);}
      finally{await browser.close();}
    }
  }finally{server.stdin.end();await exited;}
})().catch(error=>{console.error(error);process.exitCode=1;});
