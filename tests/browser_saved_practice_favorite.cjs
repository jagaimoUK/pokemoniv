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
    _,record=t.save_native()
    t.store.save_result("instance",record["battle_id"],"synthetic-practice-result",1,"self_ko_win")
    origin=f'http://127.0.0.1:{t.app.gateway.server_port}'
    with patch.object(gateway,'APP_ORIGIN',origin):
        print(origin,flush=True)
        sys.stdin.read()
finally:
    t.doCleanups()
`;
async function check(width){
 const s=spawn("python",["-B","-c",fixture],{stdio:["pipe","pipe","pipe"],env:{...process.env,PYTHONPATH:[".","tests"].join(require("node:path").delimiter),PVP_API_KEY:key}});
 const ended=new Promise(r=>s.once("exit",r));let browser;
 s.stderr.pipe(process.stderr);
 try{
  const {value:origin}=await createInterface({input:s.stdout})[Symbol.asyncIterator]().next();
  assert.match(origin||"",/^http:\/\/127\.0\.0\.1:\d+$/);
  assert.notEqual(process.getuid?.(),0,"Sandboxed browser fixtures require a non-root runner");
  browser=await chromium.launch({headless:true,chromiumSandbox:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,
    args:["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]});
  {
   const c=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true,serviceWorkers:"block"});
   await c.route("**/*", r=>new URL(r.request().url()).origin===origin?r.fallback():r.abort());
   try{
    const p=await c.newPage(), errors=[];
    p.setDefaultTimeout(8000);
    const session=await c.request.post(origin+"/app-api/session",{headers:{Authorization:"Bearer "+key},data:{}});
    assert.equal(session.status(),200,await session.text());
    async function openHistory(){
      const title=p.locator("#history-title");
      await p.locator("#practice-format").selectOption("quick");
      await title.waitFor({state:"visible"});
      if(!await p.locator("#practice-history").evaluate(e=>e.open))await title.tap();
    }
    p.on("pageerror",e=>errors.push(e.message));
    const star=p.locator("#history-favorite"), select=p.locator("#history-select");
    await p.goto(origin+"/app/team-battle#saved-practice-positions");
    await openHistory();
    await p.locator("#history-key").fill(key);
    await p.locator("#history-load").tap();
    await star.waitFor({state:"visible"});
    const before=await select.inputValue();
    async function state(value){await p.waitForFunction(v=>document.querySelector("#history-favorite").getAttribute("aria-pressed")===v,String(value));}
    await state(false);
    const result=p.locator("#history-position-results");
    await result.waitFor({state:"visible"});
    assert.match(await result.innerText(),/勝 1／敗 0／引分 0|W 1 \/ L 0 \/ D 0/);
    await p.route("**/app-api/team-battle/history",r=>r.request().postDataJSON().action==="favorite"?r.abort():r.continue());
    await star.tap();
    await p.locator("#history-status").filter({hasText:/確認できません|Could not confirm/}).waitFor();
    await state(false);
    assert.equal(await select.inputValue(),before);
    await p.unroute("**/app-api/team-battle/history");
    await star.tap();
    await state(true);
    assert.match(await select.locator("option:checked").innerText(),/^★/);
    await p.reload();
    await openHistory();
    await p.locator("#history-key").fill(key);
    await p.locator("#history-load").tap();
    await star.waitFor({state:"visible"});
    await state(true);
    assert.match(await select.locator("option:checked").innerText(),/^★/);
    assert.match(await result.innerText(),/勝 1／敗 0／引分 0|W 1 \/ L 0 \/ D 0/);
    assert.equal(await select.inputValue(),before);
    await p.route("**/app-api/team-battle/history",r=>r.fulfill({status:429,json:{error:"limited"}}));
    await p.locator("#history-load").tap();
    await p.locator("#history-status").filter({hasText:"limited"}).waitFor();
    assert.equal(await select.inputValue(),before);
    await state(true);
    await p.unroute("**/app-api/team-battle/history");
    // Hold the write response, change credentials, and verify the old DOM cannot be restored.
    let release, notified;
    const seen=new Promise(resolve=>{notified=resolve;});
    const gate=new Promise(resolve=>{release=resolve;});
    await p.route("**/app-api/team-battle/history",async r=>{
      if(r.request().postDataJSON().action!=="favorite")return r.continue();
      notified();await gate;await r.continue();
    });
    await star.tap(); await seen;
    await p.locator("#history-key").fill("wrong-test-credential");
    await star.waitFor({state:"hidden"});
    await result.waitFor({state:"hidden"});
    const completed=p.waitForResponse(r=>r.request().postDataJSON()?.action==="favorite");
    release(); await completed;
    await p.locator("#history-load").tap();
    await p.locator("#history-status").filter({hasText:/接続|auth|Unauthorized/i}).waitFor();
    assert.equal(await select.inputValue(),"");
    assert.equal(await star.isVisible(),false);
    await p.unroute("**/app-api/team-battle/history");
    await p.locator("#history-key").fill(key);
    await p.locator("#history-load").tap();
    await star.waitFor({state:"visible"});
    // A verified replay may already be on its way when the user switches accounts.
    let resume, ready;
    const paused=new Promise(resolve=>{ready=resolve;});
    const delayed=new Promise(resolve=>{resume=resolve;});
    await p.route("**/app-api/team-battle/history",async r=>{
      const response=await r.fetch();
      const data=await response.json();
      assert.equal(data.status,"verified_native_exact");
      ready();
      await delayed;
      await r.fulfill({response});
    });
    await p.locator("#history-replay").tap();
    await paused;
    await p.locator("#history-key").fill("different-test-credential");
    resume();
    await p.locator("#history-load:enabled").waitFor();
    assert.equal(await p.locator("#battle").isVisible(),false);
    assert.equal(await select.inputValue(),"");
    assert.equal(await result.isVisible(),false);
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    assert.deepEqual(errors,[]);
    console.log(width+"px: HTTP favorite, reload, failed write retains selection, delayed response and wrong credential isolated");
   }finally{await c.close();}
  }
 }finally{if(browser)await browser.close();s.stdin.end();await ended;}
}
(async()=>{for(const width of [320,390])await check(width);})().catch(e=>{console.error(e);process.exitCode=1;});
