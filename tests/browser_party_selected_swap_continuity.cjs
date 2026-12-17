"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),{spawn}=require("node:child_process");
const {chromium}=require("playwright");
const opts={...process.env,PVP_TEAM_BATTLE_ENABLED:"1",PARTY_TEST_NATIVE_BATTLE:"1"};
const selectedMode="same-selected-slot-swap-v1";
const spectrum=["atk","def","hp","level_override"];
const cardFields=["species","fast","charged1","charged2",...spectrum];
const cards=rows=>rows.map(row=>Object.fromEntries(cardFields.map(field=>[field,row[field]])));
(async()=>{
 const fixture=spawn("python",["tests/party_strategy_fixture_server.py"],{stdio:["ignore","pipe","pipe"],env:opts});
 let browser,stderr="";
 try{
  const cfg=await new Promise((resolve,reject)=>{
   let raw="";
   fixture.stdout.on("data",chunk=>{raw+=chunk;const index=raw.indexOf("\n");if(index>=0)try{resolve(JSON.parse(raw.slice(0,index)));}catch(e){reject(e);}});
   fixture.stderr.on("data",bytes=>stderr=(stderr+bytes).slice(-2800));
   fixture.on("exit",code=>reject(Error("fixture left: "+code+" "+stderr)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:["--no-sandbox","--disable-dev-shm-usage"]});
  const page=await browser.newPage({viewport:{width:390,height:844}});
  page.setDefaultTimeout(18000);
  const rawDynamic=[],staticSent=[],writes=[],javascript=[];
  page.on("pageerror",e=>javascript.push(e.message));
  page.on("request",r=>{
   const path=new URL(r.url()).pathname;
   if(path==="/app-api/team-battle/party-continuity")rawDynamic.push(r.postDataJSON());
   if(path==="/app-api/party/compare-swap")staticSent.push(r.postDataJSON());
   if(path==="/app-api/team-battle/start"||path==="/app-api/party/save")writes.push(path);
  });
  const rows=JSON.parse(fs.readFileSync("tests/fixtures/strategy_rows.json"));
  const ownIndex=[2,0,1];
  await page.goto(cfg.url+"/app/party");
  await page.locator("#key").fill(cfg.key);
  await page.locator("#login").click();
  await page.locator("#workspace:not([hidden])").waitFor();
  await page.locator("#partyLibraryOpen").click();
  const stored=page.locator("#saved option").nth(1);
  await page.selectOption("#saved",await stored.getAttribute("value"));
  await page.locator("#load").click();
  await page.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent.includes("読み込みました"));
  await page.locator("#partyLibraryClose").click();
  const writeLevels=async(list)=>{
   assert.equal(await list.count(),6);
   for(const [i,row] of rows.entries()){
    const card=list.nth(i);
    if(!await card.evaluate(n=>n.open))await card.locator("summary").click();
    const input=card.locator("[data-field=level_override]");
    await input.fill(String(row.level));await input.blur();
   }
  };
  await writeLevels(page.locator("#members details.mon"));
  await page.locator("[data-tab=selection]").click();
  await page.locator("#selection details").filter({has:page.locator("#enemy")}).locator("summary").click();
  await page.locator("#enemy").fill(rows.map(r=>[r.species,r.fast,r.charged1,r.charged2,r.atk,r.def,r.hp].join(",")).join("\n"));
  await page.locator("#enemy").blur();
  await writeLevels(page.locator("#selection details.mon"));
  await page.selectOption("#practiceOpponentMode","manual");
  await page.locator("#practiceOpen").click();
  const choose=page.locator("#practicePick .tools button");
  for(const i of ownIndex)await choose.nth(i).click();
  assert.equal(rawDynamic.length,0);
  const staticTicket=page.waitForResponse(r=>r.url().endsWith("/app-api/party/start"));
  await page.locator("#practicePick > button").click();
  const submitted=await staticTicket;
  assert.equal(submitted.status(),200);
  assert.deepEqual(submitted.request().postDataJSON().practice_slots,ownIndex);
  await page.locator("#practiceReview").getByRole("button",{name:"選んだ3体で最初から練習",exact:true}).waitFor({timeout:50000});
  assert.equal(rawDynamic.length,0,"Selecting from review must not independently start a swap comparison");
  const explicit=await page.evaluate(()=>({
    own:getMon(), foe:partyRosterRows("enemy"),
    label:document.getElementById("practiceReview").textContent
  }));
  assert.match(explicit.label,/練習の相手（仮の候補・順番指定）/);
  await page.locator("[data-tab=weakness]").click();
  await page.locator("#analysisAdvanced summary").click();
  await page.selectOption("#manualSwapSlot","0");
  await page.locator("#manualSwapSearch").fill("quagsire");
  const dialog=page.locator("dialog.manual-swap-dialog");
  const dynamic=page.locator("#manualSwapDynamic");
  const open=async()=>{
   await page.locator("#runManualSwap").click();
   await dialog.locator(".compare-heatmap").waitFor();
   assert(await dialog.locator(".completion-card").isVisible());
  };
  const close=async()=>{await dialog.getByRole("button",{name:"比較を閉じる",exact:true}).click();await dialog.waitFor({state:"hidden"});};
  const seenState=async state=>await page.waitForFunction(state=>document.querySelector("#manualSwapDynamic")?.dataset.state===state,state);

  await open();await seenState("uncomputed");
  assert.equal(rawDynamic.length,0,"Blank optional fields preserve the former static flow");
  assert.equal(Object.hasOwn(staticSent.at(-1).replacement,"level_override"),false);
  await close();

  const opt=page.locator("#dynamicSwapStatFields");
  const fill=async values=>{
   if(!await opt.evaluate(n=>n.open))await opt.locator("summary").click();
   for(const [i,val] of values.entries())await opt.locator('[data-dynamic-stat="'+spectrum[i]+'"]').fill(String(val));
  };
  await fill([0]);await open();await seenState("uncomputed");
  assert.equal(rawDynamic.length,0,"Partial optional input preserves the former static flow");
  assert.equal(Object.hasOwn(staticSent.at(-1).replacement,"level_override"),false);
  await close();

  // Simulate the quick form switch through the same programmatic updater and
  // check that even a partially entered stat never follows the prior species.
  await page.evaluate(()=>{$("manualSwapSearch").value="wigglytuff";renderManualSwapMoveEditor();});
  await opt.locator("summary").click();
  assert.equal(await opt.locator('[data-dynamic-stat="atk"]').inputValue(),"");
  await page.locator("#manualSwapSearch").fill("quagsire");
  await fill([1,15,15,28]);
  let gateReached,release;
  const atGate=new Promise(ok=>{gateReached=ok;});
  const waitBeforeReply=new Promise(ok=>{release=ok;});
  const routePattern="**/app-api/team-battle/party-continuity";
  await page.route(routePattern,async route=>{
   if(route.request().postDataJSON()?.mode!==selectedMode)return route.continue();
   assert.equal(await dialog.locator(".compare-heatmap").isVisible(),true,"Static table visible at the actual dynamic POST");
   gateReached();
   const downstream=await route.fetch();await waitBeforeReply;
   await route.fulfill({response:downstream});
  });
  await open();
  await Promise.race([atGate, page.waitForFunction(()=>document.querySelector("#manualSwapDynamic")?.dataset.state==="uncomputed").then(async()=>{
    throw Error("Expected actual background Native request: "+await dynamic.textContent()+" / "+JSON.stringify(staticSent.at(-1)));
  })]);
  await seenState("running");
  const sent=rawDynamic[0];
  assert.equal(rawDynamic.length,1);
  assert.equal(sent.mode,selectedMode);assert.equal(sent.selected_index,1);
  assert.deepEqual(cards(sent.own),cards(ownIndex.map(i=>explicit.own[i])));
  assert.equal(sent.replacement.species,"quagsire");
  assert.deepEqual(sent.replacement,staticSent.at(-1).replacement);
  const foeIndex=Object.fromEntries(explicit.foe.map(r=>[r.species,r]));
  assert.deepEqual(cards(sent.opponent),cards(sent.opponent.map(r=>foeIndex[r.species])));
  assert(new Set(sent.opponent.map(r=>r.species)).size===3);
  const response=page.waitForResponse(r=>r.url().endsWith("/app-api/team-battle/party-continuity"));
  release();
  const result=await response;
  assert.equal(result.status(),200);
  const body=await result.json();
  assert.equal(body.counts.requested,2);
  assert.deepEqual(body.rows.map(r=>[r.candidate_id,r.case_id]),[["A","X"],["B","X"]]);
  await seenState("done");
  assert.match(await dynamic.textContent(),/実戦勝率ではありません/);
  if(body.counts.uncomputed>0)assert.match(await dynamic.textContent(),/勝敗差は判定しません/);
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert(await dialog.locator(".compare-content").evaluate(el=>el.scrollWidth<=el.clientWidth));
  }
  await page.unroute(routePattern);
  await close();

  // While a real Native response is held after the static table is painted,
  // exercise the live roster's input event (the modal prevents user clicks on
  // the underlying roster). The same route must not draw stale advice.
  let sawHeld,allowHeld;
  const held=new Promise(ok=>{sawHeld=ok;});
  const hold=new Promise(ok=>{allowHeld=ok;});
  await page.route(routePattern,async route=>{
   if(route.request().postDataJSON()?.mode!==selectedMode)return route.continue();
   assert.equal(await dialog.locator(".compare-heatmap").isVisible(),true);
   sawHeld();
   const downstream=await route.fetch();await hold;
   await route.fulfill({response:downstream});
  });
  await open();
  await seenState("running");
  await held;
  assert.equal(rawDynamic.length,2);
  const original=page.locator("#members [data-field=atk]").first();
  const changed=await original.evaluate(input=>{
   const before=getMon()[0].atk;
   input.value=String(before===2?3:2);
   input.dispatchEvent(new Event("input",{bubbles:true}));
   return {before,after:getMon()[0].atk};
  });
  assert.notEqual(changed.before,changed.after);
  await seenState("stale");
  const staleResponse=page.waitForResponse(r=>r.url().endsWith("/app-api/team-battle/party-continuity"));
  allowHeld();
  assert.equal((await staleResponse).status(),200);
  await page.waitForLoadState("networkidle");
  assert.equal(await dynamic.getAttribute("data-state"),"stale");
  assert.equal(await dynamic.getByRole("table").count(),0);
  assert.equal(await dialog.locator(".compare-heatmap").isVisible(),true);
  await page.unroute(routePattern);
  await close();

  // The previous selected trio cannot be used for the next comparison either.
  await page.locator("[data-tab=compose]").click();
  const fixed = page.locator("#members [data-field=locked]").nth(4);
  const fixedCard = page.locator("#members details.mon").nth(4);
  if(!await fixedCard.evaluate(el=>el.open))await fixedCard.locator("summary").click();
  await fixed.check();
  await page.locator("[data-tab=weakness]").click();
  await fill([1,15,15,28]);
  await open();await seenState("uncomputed");
  assert.equal(rawDynamic.length,2);
  assert.equal(await dialog.locator(".compare-heatmap").isVisible(),true);
  assert.deepEqual(javascript,[]);
  assert.deepEqual(writes,[]);
  const priorRows=await page.evaluate(()=>getMon());
  await dialog.getByRole("button",{name:/この交換をパーティに反映/}).click();
  assert.equal(await fixed.isChecked(),true,"Unrelated fixed slot must survive explicit comparison apply");
  const edited=await page.evaluate(()=>getMon());
  assert.deepEqual(cards(edited.slice(1)),cards(priorRows.slice(1)));
  assert.equal(edited[0].species,"quagsire");
  assert.equal(edited[0].level_override,28);
  assert.deepEqual(writes,[],"Applying the change must not silently save");
  await page.locator("#partyLibraryOpen").click();
  const save=page.waitForResponse(q=>q.url().endsWith("/app-api/party/save"));
  await page.locator("#save").click();
  const saved=await save;
  assert.equal(saved.status(),200);
  assert.deepEqual(saved.request().postDataJSON().locked_slots,[4]);
  await page.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent==="保存しました。");
  await page.locator("#load").click();
  await page.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent.includes("読み込みました"));
  assert.equal(await fixed.isChecked(),true);
  assert.deepEqual(cards(await page.evaluate(()=>getMon())),cards(edited));
  console.log("PASS real browser 320/390: blank/partial static-only, programmatic stat reset, visible static-first, exact selected-slot Native 2×1, live roster edited during held response drops stale result, old input not reused, no writes/normal battle");
 }finally{if(browser)await browser.close();fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
