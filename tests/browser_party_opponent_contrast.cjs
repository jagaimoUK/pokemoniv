"use strict";
// Opt-in browser acceptance using previously approved exact PvPoke assets.
const assert=require("node:assert/strict"),fs=require("node:fs"),{spawn}=require("node:child_process"),{chromium}=require("playwright");
(async()=>{
 assert(process.env.TASK34_APPROVED_DATA_DIR,"An already approved GameMaster directory is required");
 const server=spawn("python",["tests/party_strategy_fixture_server.py"],{
  env:{...process.env,PVP_TEAM_BATTLE_ENABLED:"1",PARTY_TEST_NATIVE_BATTLE:"1"},stdio:["ignore","pipe","pipe"]});
 let browser,stderr="";
 try{
  server.stderr.on("data",c=>stderr+=c);
  const conf=await new Promise((resolve,reject)=>{
   let buf="";
   server.stdout.on("data",c=>{buf+=c;const n=buf.indexOf("\n");if(n>=0)resolve(JSON.parse(buf.slice(0,n)));});
   server.on("exit",c=>reject(Error(c+" "+stderr)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,
                                  args:["--no-sandbox","--disable-dev-shm-usage"]});
  const page=await browser.newPage({viewport:{width:390,height:844}});
  const errors=[],wire=[],writes=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
   if(r.url().endsWith("/team-battle/party-continuity"))wire.push(r.postDataJSON());
   if(r.url().endsWith("/party/save")||r.url().endsWith("/team-battle/start"))writes.push(r.url());
  });
  await page.goto(conf.url+"/app/party");
  await page.locator("#key").fill(conf.key);await page.locator("#login").click();
  await page.waitForSelector("#workspace:not([hidden])");
  await page.getByRole("button",{name:"切り替え・保存",exact:true}).click();
  await page.selectOption("#saved",await page.locator("#saved option").nth(1).getAttribute("value"));
  await page.locator("#load").click();
  await page.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent.includes("読み込みました"));
  await page.getByRole("dialog",{name:"パーティを保存・切り替え"}).getByRole("button",{name:"閉じる",exact:true}).click();
  await page.locator("[data-tab=selection]").click();
  const box=page.locator("#selection details").filter({has:page.locator("#enemy")});
  if(!await box.evaluate(n=>n.open))await box.locator("summary").click();
  const rows=JSON.parse(fs.readFileSync("tests/fixtures/strategy_rows.json"));
  const csv=rows.map(r=>[r.species,r.fast,r.charged1,r.charged2,r.atk,r.def,r.hp].join(",")).join("\n");
  await page.locator("#enemy").fill(csv);await page.locator("#enemy").blur();
  await page.selectOption("#practiceOpponentMode","manual");
  await page.locator("#practiceOpen").click();
  const choose=page.locator("#practicePick .tools button");
  for(const i of [2,0,1])await choose.nth(i).click();
  await page.getByRole("button",{name:"選出を確定して振り返る",exact:true}).click();
  const summary=page.getByText("相手のゲージ技を1回変えて比べる",{exact:true});
  try{await summary.waitFor({timeout:18000});}catch(error){
   console.error(JSON.stringify({review:await page.locator("#practiceReview").textContent(),
    dock:await page.locator("#practicePick").textContent(),errors,serverTail:stderr.slice(-1800)}));
   throw error;
  }
  const panel=summary.locator("..");
  assert.equal(wire.length,0);
  await summary.click();
  assert.equal(wire.length,0);
  const run=panel.getByRole("button",{name:"同じ条件で技だけ比較",exact:true});
  const request=()=>{
   const reply=page.waitForResponse(r=>r.url().endsWith("/team-battle/party-continuity"));
   return run.click().then(()=>reply);
  };
  const a=await request();
  assert.equal(a.status(),200,await a.text());
  const current=await a.json();
  assert.equal(wire[0].contrast,"selected");
  assert.deepEqual(wire[0].own_members.map(r=>r.species),
                  [rows[2].species,"quagsire_shadow",rows[1].species]);
  assert.equal(wire[0].opponent_members.length,3);
  assert(["verified_comparison","uncomputed"].includes(current.status));
  await panel.getByLabel("比較する例",{exact:false}).selectOption("built_in");
  const b=await request();const example=await b.json();
  assert.equal(b.status(),200,JSON.stringify(example));
  assert.deepEqual(Object.keys(wire[1]).sort(),["contrast","mode","quick_three","ruleset_id"]);
  assert.equal(example.status,"verified_comparison",JSON.stringify(example));
  await panel.getByText(/分岐前HP 72/).waitFor();
  await panel.getByText(/直後HP 9/).waitFor();
  await panel.getByText(/直後HP 20/).waitFor();
  await panel.getByText(/実戦の勝率・選出率ではありません/).waitFor();
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  await page.locator("#enemy").fill(csv.split("\n").reverse().join("\n"));
  await page.locator("#enemy").blur();
  await run.click();
  await panel.getByText(/編成や条件が変わりました。/).waitFor();
  assert.equal(wire.length,2,"A genuine roster edit blocks previously computed results from being rerun");
  const waitSummary=page.getByText("待ってからの交代と今すぐ交代を比べる",{exact:true});
  const waitPanel=waitSummary.locator("..");
  await waitSummary.click();
  assert.equal(wire.length,2,"Opening the fixed example does not calculate");
  const waitReply=page.waitForResponse(r=>r.url().endsWith("/team-battle/party-continuity"));
  await waitPanel.getByRole("button",{name:"固定の例で比べる",exact:true}).click();
  const waitResponse=await waitReply, exampleWait=await waitResponse.json();
  assert.equal(waitResponse.status(),200,JSON.stringify(exampleWait));
  assert.deepEqual(wire[2],{quick_three:true,ruleset_id:"cp1500-lv50-v1",
    wait_comparison:"quagsire-hold-or-swap-fixed-gl-v1"});
  assert.equal(exampleWait.status,"verified_comparison",JSON.stringify(exampleWait));
  const waitTable=waitPanel.getByRole("table",{name:"自分側に残ったもの"});
  await waitTable.waitFor();
  assert.match(await waitTable.getByRole("row",{name:/残す/}).innerText(),/123 ／ 0/);
  assert.match(await waitTable.getByRole("row",{name:/今すぐ交代/}).innerText(),/117 ／ 10.*43秒/s);
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  assert.equal(wire.length,3);
  assert(writes.length===0);
  assert.deepEqual(errors,[]);
  console.log("Party Chrome action current ordered picks + fixed example, 2-layer auth, Native HP72→9/20, 320/390, never mutate or auto-start: PASS (current="+current.status+")");
 }finally{
  if(browser)await browser.close();
  server.kill();
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
