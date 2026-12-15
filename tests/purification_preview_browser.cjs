"use strict";
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {chromium}=require("playwright");
(async()=>{
 const server=spawn("python",["tests/purification_preview_fixture_server.py"],{stdio:["ignore","pipe","pipe"],env:process.env});
 let browser, errors="";
 try {
  server.stderr.on("data",c=>errors+=String(c));
  const conf=await new Promise((resolve,reject)=>{
   let lines="";
   server.stdout.on("data",c=>{lines+=c;if(lines.includes("\n"))resolve(JSON.parse(lines.split("\n",1)[0]));});
   server.on("exit",n=>reject(Error(String(n)+" "+errors)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||"/usr/bin/chromium",
                                 args:["--no-sandbox","--disable-dev-shm-usage"]});
  const context=await browser.newContext({viewport:{width:390,height:844},permissions:["clipboard-write","clipboard-read"]});
  const page=await context.newPage();
  const routes=[], pageErrors=[];
  page.on("pageerror",e=>pageErrors.push(e.message));
  page.on("request",r=>{
   const u=new URL(r.url()); assert.equal(u.origin,conf.url);
   routes.push(u.pathname);
   assert.equal(u.search.includes("purify_preview"),false);
  });
  const hash="#purify_preview="+conf.packet.payload+"&purify_preview_sha256="+conf.packet.sha256;
  // Outstanding ordinary session state is deliberately left untouched;
  // opening a review must not resume nor materialize its ordinary queue.
  await page.addInitScript(()=>{
   sessionStorage.setItem("pvpoke-app-run","prior-ordinary-ticket");
   sessionStorage.setItem("pvpoke-app-batch",JSON.stringify({jobs:[{unchanged:true}],server_id:"prior-ordinary-job"}));
   sessionStorage.setItem("pokemoniv-reader-automation",JSON.stringify({nonce:"9".repeat(64),digest:"8".repeat(64)}));
  });
  await page.goto(conf.url+"/app"+hash);
  await page.waitForFunction(()=>location.hash==="");
  await page.locator("#credential").fill(conf.key);
  await page.locator("#remember").check();
  await page.locator("#connect").click();
  await page.locator("#workspace:not([hidden])").waitFor();
  await page.locator("#purifyPreviewTarget option[value=quagsire]").waitFor({state:"attached"});
  assert(!routes.includes("/app-api/purification-preview"));
  const before=await page.evaluate(()=>Object.fromEntries(Object.entries(sessionStorage).sort()));
  await page.selectOption("#purifyPreviewTarget","quagsire");
  await page.selectOption("#purifyPreviewFast","MUD_SHOT");
  await page.selectOption("#purifyPreviewCharge1","AQUA_TAIL");
  await page.selectOption("#purifyPreviewCharge2","STONE_EDGE");
  const response=page.waitForResponse(r=>r.url().endsWith("/app-api/purification-preview"));
  await page.locator("#purifyPreviewRun").click();
  const res=await response;
  assert.equal(res.status(),200,(await res.text()).slice(0,220));
  const payload=await res.json();
  assert.equal(payload.condition_count,6);
  assert.equal(payload.preview_only,true);
  assert.deepEqual(payload.automatic_actions,[]);
  assert.equal(payload.rows[0].evaluation.post_purification_evolved_cp,1500);
  assert.equal(payload.rows[1].evaluation.post_purification_evolved_cp,1501);
  assert.equal(payload.rows[1].original_search_handoff,null);
  assert.deepEqual(payload.rows[3].evaluation.ivs,[15,15,15]);
  assert.deepEqual(payload.rows[4].evaluation.ivs,[15,15,15]);
  assert.notDeepEqual(payload.rows[3].observed.ivs,payload.rows[4].observed.ivs);
  const copied=page.locator("#purifyPreviewResult section").nth(2);
  await copied.getByText("元の個体値：13/14/12",{exact:false}).waitFor();
  await copied.getByText("試算用個体値：15/15/14",{exact:false}).waitFor();
  await copied.getByRole("button",{name:"元の検索式をコピー"}).click();
  assert.equal(await page.evaluate(()=>navigator.clipboard.readText()),payload.rows[2].original_search_handoff.query);
  assert.match(payload.rows[2].original_search_handoff.query,/3attack&3defense&3hp&shadow&cp/);
  assert.match(await page.locator("#purifyPreviewStatus").textContent(),/未評価。対照24 \/ 登録87/);
  const after=await page.evaluate(()=>Object.fromEntries(Object.entries(sessionStorage).sort()));
  assert.deepEqual(after,before);
  assert.deepEqual(routes.filter(r=>r==="/app-api/purification-preview"),["/app-api/purification-preview"]);
  assert.equal(routes.some(r=>["/app-api/import","/app-api/batch-start","/app-api/batch-latest","/app-api/batch-resume","/app-api/run","/app-api/result","/app-api/party/save"].includes(r)),false);
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  await page.evaluate(h=>location.hash=h,hash);
  await page.getByText("試算データを確認できません。",{exact:false}).waitFor();
  await page.waitForFunction(()=>location.hash==="");
  assert.equal(routes.filter(r=>r==="/app-api/purification-preview").length,1);
  assert.deepEqual(pageErrors,[]);
  console.log("BOX fragment cleared, auth gate, user-trigger, Native 6×24, actual CP/IV clipboard, collision, 1500/1501, 320/390, single-consume and no ordinary writes PASS");
 } finally {
  if(browser)await browser.close();
  server.kill();
 }
})().catch(err=>{console.error(err);process.exitCode=1;});
