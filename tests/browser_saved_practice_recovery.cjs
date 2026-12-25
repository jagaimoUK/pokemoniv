"use strict";
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const {chromium}=require("playwright");
const key="favorite-browser-test-"+"x".repeat(32);
const fixture=String.raw`
import sys
from unittest.mock import patch
from test_tactical_history import SavedHistoryTests, gateway
t=SavedHistoryTests()
try:
    t.setUp()
    t.save_native()
    origin=f'http://127.0.0.1:{t.app.gateway.server_port}'
    with patch.object(gateway,'APP_ORIGIN',origin):
        print(origin,flush=True)
        sys.stdin.read()
finally:
    t.doCleanups()
`;
(async()=>{
 const s=spawn("python",["-B","-c",fixture],{stdio:["pipe","pipe","pipe"],env:{...process.env,PYTHONPATH:[".","tests"].join(require("node:path").delimiter),PVP_API_KEY:key}});
 const ended=new Promise(r=>s.once("exit",r));let browser;
 s.stderr.pipe(process.stderr);
 try{
  const {value:origin}=await createInterface({input:s.stdout})[Symbol.asyncIterator]().next();
  assert.match(origin||"",/^http:\/\/127\.0\.0\.1:\d+$/);
  assert.notEqual(process.getuid?.(),0,"Sandboxed browser fixtures require a non-root runner");
  browser=await chromium.launch({headless:true,chromiumSandbox:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,
    args:["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]});
  // UI-only fault fixture: real authenticated replay supplies the position and
  // session; the browser receives a synthetic terminal/storage status. The
  // Python HTTP suite exercises the true terminal KO and SQLite failure.
  for(const width of [320,390]){
  const c=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true,serviceWorkers:"block"});
   await c.route("**/*", r=>new URL(r.request().url()).origin===origin?r.fallback():r.abort());
  try{
   const p=await c.newPage();p.setDefaultTimeout(8000);
   const errors=[];p.on("pageerror",e=>errors.push(e.message));
   let terminal, retries=0, conflict=false;
   const session=await c.request.post(origin+"/app-api/session",{headers:{Authorization:"Bearer "+key},data:{}});
   assert.equal(session.status(),200,await session.text());
   const catalog=p.waitForResponse(r=>r.url().includes("/app-api/catalog"));
   await p.goto(origin+"/app/team-battle#saved-practice-positions");
   await catalog;
   await p.locator("#practice-format").selectOption("quick");
   if(!await p.locator("#practice-history").evaluate(e=>e.open))await p.locator("#history-title").tap();
   await p.locator("#history-key").fill(key);
   await p.locator("#history-load").tap();
   await p.locator("#history-favorite").waitFor({state:"visible"});
   await p.route("**/app-api/team-battle/history",async r=>{
    if(r.request().postDataJSON().action!=="replay")return r.continue();
    const response=await r.fetch(), data=await response.json();
    assert.equal(response.status(),200,JSON.stringify(data));
    assert.equal(data.status,"verified_native_exact");
    terminal={...data.session,status:"terminated",practice_save:conflict?"conflict":"unavailable",
      result:{outcome:"self_ko_win",turns:12,elapsed_ms:6000}};
    await r.fulfill({response,json:{...data,session:terminal}});
   });
   await p.route("**/app-api/team-battle/state",async r=>{
    if(!terminal)return r.continue();
    assert.equal(r.request().postDataJSON().battle_id,terminal.battle_id);
    retries++;
    await r.fulfill({json:{...terminal,practice_save:retries===1?"unavailable":"saved"}});
   });
   await p.locator("#history-replay").tap();
   const retry=p.locator("#practice-save-retry"), notice=p.locator("#practice-save-status");
   await notice.waitFor({state:"visible"});
   assert.match(await notice.innerText(),/保存できません|was not saved/);
   assert.equal(await p.locator("#rematch").isDisabled(),true);
   assert.equal(await p.locator("#close").isDisabled(),true);
   for(let i=1;i<=2;i++){
    const stateResponse=p.waitForResponse(r=>r.url()===origin+"/app-api/team-battle/state");
    await retry.tap(); await stateResponse;
    await p.waitForFunction(n=>document.querySelector("#practice-save-status").hidden===n,i===2);
    assert.equal(retries,i);
   }
   assert.equal(await p.locator("#rematch").isEnabled(),true);
   assert.equal(await p.locator("#close").isEnabled(),true);
   const closed=p.waitForResponse(r=>r.url()===origin+"/app-api/team-battle/close");
   await p.locator("#close").tap(); assert.equal((await closed).status(),200);
   await p.locator("#close").waitFor({state:"hidden"});
   // A conflicting durable result must not silently overwrite the first row,
   // enable rematch, or let a retry pretend the conflict has settled.
   conflict=true;
   await p.locator("#history-replay").tap();
   await notice.waitFor({state:"visible"});
   assert.match(await notice.innerText(),/異なる練習結果|conflicts with/);
   assert.equal(await retry.isVisible(),false);
   assert.equal(await p.locator("#rematch").isDisabled(),true);
   assert.equal(await p.locator("#close").isDisabled(),true);
   assert.equal(retries,2);
   assert.deepEqual(errors,[]);
   console.log(width+"px: staged terminal response shows save failure, retries keep then clear warning, rematch and close unlocked");
  }finally{await c.close();}
  }
 }finally{if(browser)await browser.close();s.stdin.end();await ended;}
})().catch(e=>{console.error(e);process.exitCode=1;});
