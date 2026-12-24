"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),{spawn}=require("node:child_process");
const {chromium}=require("playwright");
const KEY="pvpoke-select-practice-transfer-v1";
const altName=/別の先発で最初から練習/;
const ownName="選んだ3体で最初から練習";
const fieldKeys=["species","fast","charged1","charged2","atk","def","hp","level_override"];
const project=row=>Object.fromEntries(fieldKeys.filter(k=>row[k]!=null).map(k=>[k,row[k]]));
function ids(rows){return rows.map(r=>r.species)}
(async()=>{
 const server=spawn("python",["tests/party_strategy_fixture_server.py"],{
   stdio:["ignore","pipe","pipe"],env:{...process.env,PVP_TEAM_BATTLE_ENABLED:"1",PARTY_TEST_NATIVE_BATTLE:"1",PARTY_TEST_B05_SELECTED:"1",PVP_TACTICAL_B05_ENABLED:"1",PVP_TACTICAL_B06_ENABLED:process.argv.includes("--b05")?"1":"0"}
 });
 let browser;
 try {
  const conf=await new Promise((resolve,reject)=>{
   let buf="";
   server.stdout.on("data",c=>{buf+=c;const at=buf.indexOf("\n");if(at>=0)try{resolve(JSON.parse(buf.slice(0,at)))}catch(e){reject(e)}});
   server.stderr.on("data",()=>{});server.on("exit",code=>reject(Error("fixture exited "+code)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:["--no-sandbox","--disable-dev-shm-usage"]});
  const context=await browser.newContext({viewport:{width:390,height:844}}), page=await context.newPage();
  const started=[],partyWrites=[],pageErrors=[],paired=[];
  page.on("pageerror",e=>pageErrors.push(e.message));
  page.on("request",r=>{
   const path=new URL(r.url()).pathname;
   if(path==="/app-api/team-battle/start")started.push(r.postDataJSON());
   if(path==="/app-api/team-battle/party-continuity")paired.push(r.postDataJSON());
   if(path==="/app-api/party/save"||path==="/app-api/party/cancel")partyWrites.push(path);
  });
  await page.addInitScript(storageKey=>{
    if(location.pathname==="/app/team-battle")window.__selectionEntry={
      hash:location.hash,search:location.search,
      packet:sessionStorage.getItem(storageKey)
    };
  },KEY);
  const rows=JSON.parse(fs.readFileSync("tests/fixtures/strategy_rows.json"));
  const csv=rows.map(r=>[r.species,r.fast,r.charged1,r.charged2,r.atk,r.def,r.hp].join(",")).join("\n");
  async function reviewed(width,logIn=false,exact=false){
   await page.setViewportSize({width,height:844});
   await page.goto(conf.url+"/app/party");
   if(logIn){await page.locator("#key").fill(conf.key);await page.locator("#login").click();}
   await page.waitForSelector("#workspace:not([hidden])");
   await page.getByRole("button",{name:"切り替え・保存",exact:true}).click();
   await page.selectOption("#saved",await page.locator("#saved option").nth(1).getAttribute("value"));
   await page.locator("#load").click();
   await page.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent.includes("読み込みました"));
   await page.getByRole("dialog",{name:"パーティを保存・切り替え"}).getByRole("button",{name:"閉じる",exact:true}).click();
   await page.waitForFunction(()=>document.activeElement.id==="partyLibraryOpen");
   if(exact){
    const cards=page.locator("#members > details");
    for(const [i,row] of rows.entries()){
     const card=cards.nth(i);
     if(!await card.evaluate(n=>n.open))await card.locator("summary").click();
     const field=card.locator("[data-field=level_override]");
     await field.fill(String(row.species==="azumarill"?44.5:row.level));
     await field.blur();
    }
   }
   await page.locator("[data-tab=selection]").click();
   await page.locator("#selection details").filter({has:page.locator("#enemy")}).locator("summary").click();
   await page.locator("#enemy").fill(csv);await page.locator("#enemy").blur();
   const enemy=page.locator("#selection details.mon").first();
   if(!await enemy.evaluate(node=>node.open)) await enemy.locator("summary").click();
   await enemy.locator("[data-field=level_override]").fill("28");await enemy.locator("[data-field=level_override]").blur();
   if(exact){
    const cards=page.locator("#selection details.mon");
    for(const [i,row] of rows.entries()){
     const card=cards.nth(i);
     if(!await card.evaluate(n=>n.open))await card.locator("summary").click();
     const field=card.locator("[data-field=level_override]");
     await field.fill(String(row.level));await field.blur();
    }
   }
   await page.selectOption("#practiceOpponentMode","manual");
   await page.locator("#practiceOpen").click();
   assert.equal(await page.locator("#practiceReview").textContent(),"");
   const choose=page.locator("#practicePick .tools button");
   for(const i of [2,0,1]) await choose.nth(i).click();
   assert.equal(await page.locator("#practiceReview").textContent(),"","No opposing order before choice");
   const pending=page.waitForResponse(r=>r.url().endsWith("/app-api/party/start"));
   await page.locator("#practicePick > button").click();
   const sent=await pending,request=sent.request().postDataJSON(),ticket=await sent.json();
   assert.equal(sent.status(),200,ticket.message);
   await page.locator("#practiceReview").getByRole("button",{name:ownName,exact:true}).waitFor({timeout:50000});
   assert.match(await page.locator("#practiceReview").textContent(),/仮の候補.*実際の選出ではありません.*最初から.*同じ乱数/);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   const {result}=await page.evaluate(async jid=>api("party/status",{job_id:jid}),ticket.job_id);
   assert.equal(result.review.opponent_patterns.length,120);
   return {request,result};
  }
  if(process.argv.includes("--b05")){
   // Start with a fresh fixture gateway, not an already used compute-rate window.
   const switchEntry=page.getByRole("button",{name:"相手の交代直後を練習",exact:true});
   for(const width of [320,390]){
    const before=started.length,selection=await reviewed(width,width===320,true);
    await Promise.all([page.waitForURL("**/app/team-battle"),switchEntry.click()]);
    const start=page.getByRole("button",{name:"この3体で交代直後から開始",exact:true});
    await start.waitFor();
    assert.equal(started.length,before,"No automatic battle on arrival");
    if(width===320){
     const field=page.locator("#quick-own-slots .slot-c1").first();
     assert.equal(await field.isVisible(),false,"Lineup settings start collapsed");
     await page.getByText("両チームの編成・技を確認、変更",{exact:true}).click();
     await field.waitFor({state:"visible"});
     const original=await field.inputValue();
     const replacement=await field.evaluate(select=>Array.from(select.options).find(o=>o.value&&o.value!==select.value&&o.value!==select.closest(".builder-slot").querySelector(".slot-c2").value&&!o.disabled)?.value);
     assert(replacement,"Fixture must support a different legal charged move");
     await field.selectOption(replacement);
     assert(await start.isDisabled(),"Edited lineup cannot start a stale switch fixture");
     assert.equal(started.length,before);
     await field.selectOption(original);
     assert(await start.isEnabled());
    }
    const incoming=await page.evaluate(k=>({incoming:window.__selectionEntry,left:sessionStorage.getItem(k),hash:location.hash}),KEY);
    assert.equal(incoming.left,null);assert.equal(incoming.hash,"");
    const {payload,intent}=JSON.parse(incoming.incoming.packet);
    assert.equal(intent,"switch-opening");
    assert.deepEqual(payload.own_members,selection.request.practice_slots.map(i=>project(selection.request.members[i])));
    const stage=width===320?"opponent-switch-opening-v1":"opponent-switch-one-fast-v1";
    await page.locator("#b05-selected-stage").selectOption(stage);
    const finalCompare=page.waitForResponse(r=>r.url().endsWith("/app-api/team-battle/switch-compare"));
    await page.locator("#b06-selected-compare").click();
    const comparison=await finalCompare;
    assert.equal(comparison.status(),200,await comparison.text());
    assert.deepEqual(comparison.request().postDataJSON(),{stage,own_members:payload.own_members,opponent_members:payload.opponent_members});
    const data=await comparison.json();
    assert.equal(data.assumptions,"selected_rosters_same_seed_same_cpu_policy");
    assert.equal(data.requested_pairs,4);
    assert(data.completed_pairs>=0&&data.completed_pairs<=4,JSON.stringify(data));
    assert.notEqual(data.uncomputed_reasons.version_mismatch,4,JSON.stringify(data));
    if(data.completed_pairs===0)assert(data.choices.every(c=>c.wins===null),JSON.stringify(data));
    console.log(width,'selected switch comparison',data.turn,data.completed_pairs,data.uncomputed_reasons);
    await page.locator("#b06-selected-result").getByText(new RegExp("共通完走 "+data.completed_pairs+" / 4")).waitFor();
    assert.equal(started.length,before);
    const reply=page.waitForResponse(r=>r.url().endsWith("/app-api/team-battle/start"));
    await start.click();
    const received=await reply,body=await received.text();
    assert.equal(received.status(),200,'Selected B05 start: HTTP '+received.status()+' '+body.slice(0,300));
    const state=JSON.parse(body);
    assert.deepEqual(started.at(-1),{tactical_problem:"opponent-switch-selected-opening-v1",stage,own_members:payload.own_members,opponent_members:payload.opponent_members});
    assert.deepEqual(state.observation.own.team.map(x=>x.species),ids(payload.own_members));
    assert.equal(state.observation.opponent.active_species,payload.opponent_members[1].species);
    assert(state.observation.recent_events.some(e=>e.actor==="opponent"&&e.kind==="switch"&&e.turn===data.turn-1&&!e.forced));
    assert.equal(await page.locator("#save-practice-position").isVisible(),false);
    await page.locator("#close").click();
    await start.waitFor();
    await page.reload();
    await page.locator("#setup").waitFor();
    assert.equal(await start.isVisible(),false,"Handoff cannot be reused after reload");
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   }
   assert.equal(started.length,2);
   assert.deepEqual(partyWrites,[]);
   assert.deepEqual(pageErrors,[]);
   console.log("PASS: 320/390 selection to B05, exact rosters, explicit start, editing guard and one-use transfer");
   return;
  }
  const initial=await reviewed(390,true);
  assert.equal(await page.getByRole("button",{name:"相手の交代直後を練習",exact:true}).count(),0);
  assert.match(await page.locator("#practiceReview").textContent(),/双方3体の個体値とレベルが必要/);

  const summary=page.getByText("同じ相手でA/Bの対戦を比較",{exact:true});
  await summary.waitFor();
  const details=summary.locator("..");
  assert.equal(await details.evaluate(el=>el.open),false);
  assert.deepEqual(paired,[]);
  await summary.click();assert.deepEqual(paired,[],"Opening details is not an expensive request");
  const button=details.getByRole("button",{name:"同じ条件で比較",exact:true});
  const other=details.getByRole("group",{name:"B 別の選出・順番"}).getByRole("combobox");
  for(const [i,n] of [5,4,3].entries())await other.nth(i).selectOption(String(n));
  await details.getByRole("checkbox",{name:"相手Yも比較する"}).check();
  const y=details.getByRole("group",{name:"相手Y（仮）"}).getByRole("combobox");
  for(const [i,n] of [1,2,3].entries())await y.nth(i).selectOption(String(n));
  const pairedPolicy=details.getByLabel("CPU方針");
  await pairedPolicy.selectOption("native-self-hold-first-charge-once-v1");
  const observed=page.waitForResponse(r=>r.url().endsWith("/app-api/team-battle/party-continuity"));
  await button.click();
  const response=await observed;
  const native=await response.json();
  assert.equal(response.status(),200,JSON.stringify(native).slice(0,400));
  assert.equal(response.headers()["cache-control"],"no-store");
  assert.equal(native.policy,"native-self-hold-first-charge-once-v1");
  assert.deepEqual(native.counts.requested,4);
  assert.deepEqual(native.rows.map(r=>[r.candidate_id,r.case_id]),[["A","X"],["A","Y"],["B","X"],["B","Y"]]);
  assert.equal(paired.length,1);
  assert.deepEqual(paired[0].candidates[1].members,[5,4,3].map(i=>project(initial.request.members[i])));
  assert.deepEqual(paired[0].cases[1].members,[1,2,3].map(i=>project(initial.request.opponents[i])));
  const table=details.getByRole("table",{name:"同条件で比較（固定シナリオ）"});
  await table.waitFor();
  assert.equal(await table.locator("tbody tr").count(),2);
  assert.match(await details.getByRole("status").textContent(),new RegExp(native.counts.completed+"件計算済み・"+native.counts.uncomputed+"件未計算"));
  const outcome={self_ko_win:"勝ち",opponent_ko_win:"負け",simultaneous_ko:"同時KO"};
  const rank={opponent_ko_win:0,simultaneous_ko:1,self_ko_win:2};
  assert.notDeepEqual(ids(paired[0].cases[0].members),ids(paired[0].cases[1].members));
  for(const [i,id] of ["X","Y"].entries()){
   const tr=table.locator("tbody tr").nth(i);
   for(const [j,arm] of ["A","B"].entries()){
    const row=native.rows.find(r=>r.case_id===id&&r.candidate_id===arm);
    const cell=tr.locator("td").nth(j);
    assert.match(await cell.textContent(),new RegExp(row.status==="completed"?outcome[row.outcome]:"未計算"));
   }
   const matched=native.rows.filter(r=>r.case_id===id);
   assert.equal(await tr.getByRole("rowheader").count(),1);
   const delta=matched.every(r=>r.status==="completed")?
     rank[matched[1].outcome]-rank[matched[0].outcome]:null;
   const wording=await tr.locator("td").last().textContent();
   if(delta===null)assert.equal(wording,"判定なし");
   else if(delta===0)assert.equal(wording,"この条件では同じ");
   else{
    const winner=delta>0?"B":"A";
    assert.equal(wording,"この条件では"+winner+"が上。"+winner+"の先発から練習");
    assert.equal(await tr.getByRole("button",{name:"練習："+winner+"/"+id,exact:true}).count(),1);
   }
   assert.doesNotMatch(wording,/実戦勝率|選出率|確率/);
  }
  assert(native.counts.completed>0,"At least one genuine calculated row");
  const firstResource=table.getByText(/^最初のKO前→後（自分）：/).first();
  assert(await firstResource.count(),"A genuine first-KO resource snapshot is rendered");
  const resourceCell=firstResource.locator("..");
  await resourceCell.locator(":scope > summary").click();
  assert(await firstResource.isVisible());
  assert.match(await firstResource.textContent(),/HP \d+\/\d+、ゲージ \d+、盾 \d+枚 → .*HP \d+\/\d+、ゲージ \d+、盾 \d+枚/);
  const shielding=native.rows.filter(r=>r.evidence?.shield_trade).length;
  if(shielding)assert.equal(await table.getByText(/の盾が消費されたゲージ技を確認/).count(),shielding);

  await page.setViewportSize({width:320,height:844});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert(await details.getByRole("region",{name:"同じ相手で比較した表"}).evaluate(r=>r.scrollWidth>r.clientWidth));
  await page.setViewportSize({width:390,height:844});
  const firstButton=table.getByRole("button",{name:"練習：A/X",exact:true});
  async function enterExplicit(button, expectedOwn){
   const before=started.length;
   await Promise.all([page.waitForURL("**/app/team-battle"),button.click()]);
   await page.waitForFunction(()=>document.getElementById("status").textContent.includes("仮の相手を設定しました"));
   const entry=await page.evaluate(k=>({historySearch:location.search,hashAfter:location.hash,left:sessionStorage.getItem(k),incoming:window.__selectionEntry}),KEY);
   assert.equal(entry.hashAfter,"");assert.equal(entry.historySearch,"");assert.equal(entry.left,null);
   assert.equal(entry.incoming.search,"");
   assert.match(entry.incoming.hash,/^#selection-practice=[0-9a-f-]{36}$/);
   const packet=JSON.parse(entry.incoming.packet);
   assert.deepEqual(packet.payload.own_members,expectedOwn);
   assert.equal(typeof packet.source?.revision,"number","reuse the real saved revision gate when original rows match");
   assert.equal(started.length,before,"prefilling an editable form is not a match");
   const form=await page.evaluate(()=>({
    own:validateCustomRoster(quickOwnSlots,{requireAll:true}).members,
    other:validateCustomRoster(quickCpuSlots,{requireAll:true}).members,
    editable:[...document.querySelectorAll("#quick-own-slots .slot-species")].every(node=>!node.disabled)
   }));
   assert(form.editable);
   assert.deepEqual(form.own,packet.payload.own_members);
   assert.deepEqual(form.other,packet.payload.opponent_members);
   const reply=page.waitForResponse(r=>r.url().endsWith("/app-api/team-battle/start"));
   await page.locator("#quick-start").click();
   const accepted=await reply, state=await accepted.json();
   assert.equal(accepted.status(),200,JSON.stringify(state));
   assert.deepEqual(accepted.request().postDataJSON(),packet.payload);
   assert.equal(state.observation.turn,1);
   assert.equal(state.observation.opponent.revealed.length,1);
   assert.deepEqual(state.observation.own.team.map(r=>r.species),ids(form.own));
   assert.equal(state.observation.opponent.active_species,form.other[0].species);
   assert.equal(state.observation.own.shields,2);
   assert.equal(state.observation.opponent.shields,2);
   await page.evaluate(id=>api("team-battle/close",{battle_id:id}),state.battle_id);
   assert.equal(started.length,before+1);
   return packet;
  }
  const primary=await enterExplicit(firstButton,initial.request.practice_slots.map(i=>project(initial.request.members[i])));
  assert.equal(primary.payload.own_members[0].level_override,44.5);
  assert.equal(primary.payload.own_members[1].species,"quagsire_shadow");
  await page.reload();
  await page.waitForSelector("#quick-own-slots .slot-species",{state:"attached"});
  assert.equal(await page.locator("#quick-own-slots .slot-species").first().inputValue(),"");
  assert.equal(started.length,1);
  const alternative=await reviewed(320);
  const selectedAlt=alternative.result.review.alternatives.find(row=>row.source==="same_trio_other_lead"&&row.complete);
  const except=await enterExplicit(page.getByRole("button",{name:altName}),selectedAlt.selection.map(i=>project(
   alternative.request.members.find(r=>r.species===alternative.result.labels[i])
  )));
  assert.notEqual(primary.payload.own_members[0].species,except.payload.own_members[0].species);

  assert.deepEqual(primary.payload.opponent_members,except.payload.opponent_members);
  assert.deepEqual(primary.payload.own_members,paired[0].candidates[0].members);
  assert.deepEqual(primary.payload.opponent_members,paired[0].cases[0].members);
  const routed=async(mode)=>{
   const out=page.locator("#practiceReview").getByText("同じ相手でA/Bの対戦を比較",{exact:true});
   const section=out.locator("..");
   if(!await section.evaluate(el=>el.open))await out.click();
   const press=section.getByRole("button",{name:"同じ条件で比較",exact:true});
   let entered,release,err;
   const requested=new Promise(ok=>{entered=ok}), defer=new Promise(ok=>{release=ok});
   const matcher="**/app-api/team-battle/party-continuity";
   const interceptor=async route=>{
    try{
     const actual=await route.fetch();
     assert.equal(actual.status(),200);
     const json=await actual.json();
     entered();
     await defer;
     if(["win","doubleLoss","draw","reverseWin"].includes(mode)){
      const outcomes={win:["opponent_ko_win","self_ko_win"],doubleLoss:["opponent_ko_win","opponent_ko_win"],
       draw:["opponent_ko_win","simultaneous_ko"],reverseWin:["self_ko_win","opponent_ko_win"]}[mode];
      json.rows=json.rows.map((row,i)=>({...row,status:"completed",outcome:outcomes[i]}));
      json.counts={requested:2,completed:2,uncomputed:0};
     }
     if(mode==="unknown"){
      json.rows[1]={candidate_id:"B",case_id:"X",status:"uncomputed",reason:"timeout"};
      json.counts={requested:2,completed:json.rows[0].status==="completed"?1:0,uncomputed:json.rows[0].status==="completed"?1:2};
     }
     await route.fulfill({response:actual,json});
    }catch(error){err=error;entered();await route.abort().catch(()=>{});}
   };
   await page.route(matcher,interceptor);
   try{
    await press.click();await requested;if(err)throw err;
    if(mode==="stale")await section.getByLabel("CPU方針").selectOption("native-self-hold-first-charge-once-v1");
    release();
    if(mode==="stale"){
     await section.getByText("条件が変わったため、前の結果は表示しません。",{exact:true}).waitFor();
     assert.equal(await section.getByRole("table").count(),0);
    }else{
     const matrix=section.getByRole("table",{name:"同条件で比較（固定シナリオ）"});
     await matrix.waitFor();
     const danger=section.getByRole("region",{name:"警戒する相手順と対処"});
     if(mode==="unknown"){
      await section.getByText("判定なし",{exact:true}).waitFor();
      assert.match(await matrix.locator("tbody tr").first().locator("td").nth(1).textContent(),/未計算/);
     }
     if(mode==="unknown"||mode==="draw")assert.equal(await danger.count(),0);
     else{
      await danger.waitFor();
      const line=await danger.getByRole("listitem").textContent();
      assert.match(line,/^X：.+ → .+ → .+。/);
      const opponent=await matrix.getByRole("rowheader").textContent();
      assert(line.startsWith("X："+opponent.slice(2)+"。"));
      if(mode==="doubleLoss")assert.match(line,/A・Bともに敗北。対処は未確認/);
      else{
       const winner=mode==="win"?"B":"A", loser=mode==="win"?"A":"B";
       assert.match(line,new RegExp(loser+"は敗北。試算で勝った順番は"+winner+"：.+ → .+ → .+。"));
       assert.equal(await matrix.getByRole("button",{name:"練習："+winner+"/X",exact:true}).count(),1);
      }
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
     }
    }
   }finally{release();await page.unroute(matcher,interceptor);}
  };
  await reviewed(320);await routed("stale");
  await reviewed(390);await routed("unknown");
  for(const [i,mode] of ["win","doubleLoss","draw","reverseWin"].entries()){
   await page.setViewportSize({width:i%2?390:320,height:844});
   await routed(mode);
  }
  await reviewed(390);
  await page.getByRole("button",{name:"共通設定",exact:true}).click();
  const rules=page.locator("#partyRuleset");
  await rules.selectOption("mega_edition");await rules.selectOption("cp1500-lv50");
  await page.locator("[data-tab=selection]").click();
  await page.getByRole("button",{name:ownName,exact:true}).click();
  assert.match(await page.locator("#status").textContent(),/変更されました/);
  assert.equal(new URL(page.url()).pathname,"/app/party");
  assert.equal(await page.evaluate(k=>sessionStorage.getItem(k),KEY),null);
  async function bad(packet, mismatch=false){
   await page.goto(conf.url+"/app/party");
   await page.evaluate(({key,packet})=>sessionStorage.setItem(key,JSON.stringify(packet)),{key:KEY,packet});
   const frag=encodeURIComponent(mismatch?"ffffffff-ffff-ffff-ffff-ffffffffffff":packet.nonce);
   await page.goto(conf.url+"/app/team-battle#selection-practice="+frag);
   await page.waitForFunction(()=>document.getElementById("status").textContent.includes("選出の編成を確認できません"));
   assert.equal(await page.locator("#quick-own-slots .slot-species").first().inputValue(),"");
   assert.equal(await page.evaluate(k=>sessionStorage.getItem(k),KEY),null);
   assert.equal(new URL(page.url()).hash,"");
  }
  await bad({...primary,at:Date.now()-121000});
  await bad({...primary,at:Date.now()},true);
  await bad({...primary,at:Date.now(),source:{...primary.source,revision:primary.source.revision+1}});
  const badMoves=structuredClone(primary);
  badMoves.at=Date.now();badMoves.payload.own_members[0].fast="DO_NOT_FALL_BACK";
  await bad(badMoves);
  assert.equal(started.length,2);
  assert.deepEqual(partyWrites,[]);
  assert.deepEqual(pageErrors,[]);
  console.log("Native scenarios: "+native.counts.completed+"/4; uncomputed "+native.counts.uncomputed+"/4. Stale and explicit timeout controls passed.");
  console.log("PASS: actual click from 390/320 two different leads, same explicit hypothetical opponent, fresh standard GL; exact forms/IV/PL/moves, no auto-start or transfer reuse, stale saved version, expired packet, unknown move or save.");
 }finally{if(browser)await browser.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
