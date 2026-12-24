"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),{spawn}=require("node:child_process");
const {chromium}=require("playwright");
const keys=["species","fast","charged1","charged2","atk","def","hp","level_override"];
const project=row=>Object.fromEntries(keys.filter(k=>row[k]!=null).map(k=>[k,row[k]]));
const summaryName="同じ相手でA/Bの対戦を比較";
const route=path=>"/app-api/"+path;
(async()=>{
 const proc=spawn("python",["tests/party_strategy_fixture_server.py"],{
  stdio:["ignore","pipe","pipe"],env:{...process.env,PVP_TEAM_BATTLE_ENABLED:"1",PARTY_TEST_NATIVE_BATTLE:"1",PARTY_TEST_SAVED_PAIR:"1"}
 });
 let browser;
 try{
  const cfg=await new Promise((resolve,reject)=>{
   let buf="";
   proc.stdout.on("data",c=>{buf+=c;const at=buf.indexOf("\n");if(at>=0)try{resolve(JSON.parse(buf.slice(0,at)))}catch(e){reject(e);}});
   proc.stderr.on("data",()=>{});proc.on("exit",reject);
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:["--no-sandbox","--disable-dev-shm-usage"]});
  const ctx=await browser.newContext({viewport:{width:390,height:844}}),p=await ctx.newPage(),requests=[],errors=[];
  p.on("request",q=>{if(q.method()==="POST")requests.push([new URL(q.url()).pathname,q.postDataJSON()]);});
  p.on("pageerror",e=>errors.push(e.message));
  const calls=name=>requests.filter(([u])=>u===route(name)).map(([,args])=>args);
  const rows=JSON.parse(fs.readFileSync("tests/fixtures/strategy_rows.json"));
  const csv=rows.map(r=>[r.species,r.fast,r.charged1,r.charged2,r.atk,r.def,r.hp].join(",")).join("\n");
  const api=(page,path,args)=>page.evaluate(([path,args])=>api(path,args),[path,args]);
  await p.goto(cfg.url+"/app/party");
  await p.locator("#key").fill(cfg.key);await p.locator("#login").click();
  await p.waitForSelector("#workspace:not([hidden])");
  const unauth=await browser.newContext();
  const denied=await unauth.request.post(cfg.url+route("party/get"),{data:{id:cfg.saved.B}});
  assert.equal(denied.status(),401);await unauth.close();
  const visible=await api(p,"party/list",{});
  assert(!visible.items.some(x=>x.id===cfg.saved.foreign));
  const scoped=await p.evaluate(async id=>{
   try{return {found:true,result:await api("party/get",{id})};}
   catch(e){return {found:false,error:e.message};}
  },cfg.saved.foreign);
  assert.equal(scoped.found,false);assert.match(scoped.error,/見つかりません/);
  assert(!JSON.stringify(scoped).includes("Foreign owner"));
  await p.getByRole("button",{name:"切り替え・保存",exact:true}).click();
  await p.locator("#saved").selectOption({label:"Browser fixture"});
  await p.locator("#load").click();
  const lib=p.getByRole("dialog",{name:"パーティを保存・切り替え"});
  await p.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent.includes("読み込みました"));
  // First real save records explicit ruleset and current meta provenance on A.
  const recorded=p.waitForResponse(q=>q.url().endsWith(route("party/save")));
  await lib.locator("#save").click();
  const recording=await recorded;
  const own=await recording.json();assert.equal(recording.status(),200);assert.equal(own.revision,2);
  await p.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent==="保存しました。");
  await lib.getByRole("button",{name:"閉じる",exact:true}).click();
  async function prepare(){
   await p.locator("[data-tab=selection]").click();
   const enemy=p.locator("#selection details").filter({has:p.locator("#enemy")});
   if(!await enemy.evaluate(el=>el.open))await enemy.locator("summary").click();
   await p.locator("#enemy").fill(csv);await p.locator("#enemy").blur();
   await p.selectOption("#practiceOpponentMode","manual");await p.locator("#practiceOpen").click();
   const picker=p.locator("#practicePick .tools button");
   for(const i of [2,0,1])await picker.nth(i).click();
   await p.locator("#practicePick > button").click();
   const summary=p.getByText(summaryName,{exact:true});await summary.click({timeout:50000});
   return summary.locator("..");
  }
  const panel=await prepare(), initialReads=calls("party/get").length, initialPairs=calls("team-battle/party-continuity").length;
  const useSaved=panel.getByRole("checkbox",{name:"Bを別の保存パーティから選ぶ"});
  const selector=panel.getByLabel("Bの保存パーティ");
  await useSaved.check();
  await selector.locator("option").filter({hasText:"Stored B"}).waitFor({state:"attached"});
  assert.equal(calls("party/get").length,initialReads);
  assert.equal(await selector.inputValue(),"");
  assert(!await selector.locator('option[value="'+cfg.saved.foreign+'"]').count());
  assert(!await selector.locator('option[value="'+own.id+'"]').count());
  const press=panel.getByRole("button",{name:"同じ条件で比較",exact:true});
  for(const badId of [cfg.saved.cup,cfg.saved.stale]){
   await selector.selectOption(badId);
   await panel.getByText(/Bは保存版・メタ・リーグまたは編成の条件が一致しません/).waitFor();
   assert.equal(await panel.getByRole("group",{name:"保存したBから3体を選ぶ"}).count(),0);
   await press.click();
   assert.equal(calls("team-battle/party-continuity").length,initialPairs);
  }
  await selector.selectOption(cfg.saved.B);
  const b=panel.getByRole("group",{name:"保存したBから3体を選ぶ"}).getByRole("combobox");
  const x=panel.getByRole("group",{name:"比較する相手Xを3体選ぶ（仮）"}).getByRole("combobox");
  await b.first().waitFor();
  assert.deepEqual(await b.evaluateAll(nodes=>nodes.map(n=>n.value)),["","",""]);
  assert.deepEqual(await x.evaluateAll(nodes=>nodes.map(n=>n.value)),["","",""]);
  await press.click();assert.equal(calls("team-battle/party-continuity").length,initialPairs);
  for(const [i,n] of [0,2,3].entries())await b.nth(i).selectOption(String(n));
  for(const [i,n] of [3,1,0].entries())await x.nth(i).selectOption(String(n));
  const metaRoute="**/app-api/meta-presets";
  const wrongLiveMeta=async req=>{
   const actual=await req.fetch(),body=await actual.json();
   for(const item of body.items)item.sha256="f".repeat(64);
   await req.fulfill({response:actual,json:body});
  };
  await p.route(metaRoute,wrongLiveMeta);
  await press.click();
  await panel.getByText(/保存版・技・IV\/PL・通常GLまたはメタが変わりました/).first().waitFor();
  assert.equal(calls("team-battle/party-continuity").length,initialPairs);
  await p.unroute(metaRoute,wrongLiveMeta);
  const awaited=p.waitForResponse(r=>r.url().endsWith(route("team-battle/party-continuity")));
  await press.click();
  const response=await awaited, data=await response.json();assert.equal(response.status(),200,JSON.stringify(data));
  assert.deepEqual(data.counts,{requested:2,completed:2,uncomputed:0});
  assert.deepEqual(data.rows.map(x=>x.outcome),['self_ko_win','opponent_ko_win']);
  await panel.getByRole("table").waitFor();
  assert.match(await panel.getByRole('table').locator('tr').last().locator('td').last().textContent(),/この条件ではAが上/);
  const seen=calls("team-battle/party-continuity").at(-1);
  const stored=await api(p,"party/get",{id:cfg.saved.B});
  const original=await api(p,"party/get",{id:own.id});
  assert.deepEqual(seen.candidates[0].members,[2,0,1].map(i=>project(original.members[i])));
  assert.deepEqual(seen.candidates[1].members,[0,2,3].map(i=>project(stored.members[i])));
  assert.equal(seen.candidates[1].members[0].level_override,27.5);
  assert.equal(seen.candidates[1].members[0].atk,1);
  assert.deepEqual(seen.cases[0].members,[3,1,0].map(i=>project(rows[i])));
  assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.equal(calls("party/save").length,1,"Only the user's original A save");
  assert.equal(calls("team-battle/start").length,0);
  // Rendering control only: the Native catch observer is independently tested
  // against real multi-turn traces. This response-layer injection proves that
  // the UI names a verified recipient, not that the chosen CPU did catch here.
  const catchRoute="**/app-api/team-battle/party-continuity";
  const forcedFact=async request=>{
   const actual=await request.fetch(),body=await actual.json();
   const fact={seq:13,turn:11,side:"opponent",species:"fearow",move:"DRILL_PECK",into:"azumarill"};
   body.rows[0].evidence={...body.rows[0].evidence,switch_catch:fact};
   body.rows[1].evidence={...body.rows[1].evidence,switch_catch:{...fact,into:"unobserved_target"}};
   await request.fulfill({response:actual,json:body});
  };
  await p.route(catchRoute,forcedFact);
  await press.click();
  const catchCopy=panel.getByText(/交代受けを観測：/);
  await catchCopy.waitFor({state:"attached"});
  assert.equal(await catchCopy.count(),1);
  assert.match(await catchCopy.textContent(),/マリルリが交代後に相手のゲージ技を受けた（11ターン目）/);
  assert.doesNotMatch(await catchCopy.textContent(),/軽減|有利|最適|勝率/);
  await p.unroute(catchRoute,forcedFact);
  const comparableRequests=calls("team-battle/party-continuity").length;
  await p.setViewportSize({width:320,height:844});
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  // Another tab explicitly saves B. The existing result must not launch the stale B.
  const other=await ctx.newPage();await other.goto(cfg.url+"/app/party");await other.waitForSelector("#workspace:not([hidden])");
  const changed={...stored,members:stored.members.map((row,i)=>i===0?{...row,level_override:27}:row)};
  const newB=await api(other,"party/save",changed);assert.equal(newB.revision,2);
  await panel.getByRole("button",{name:"練習：B/X",exact:true}).click();
  await p.getByText(/保存版・技・IV\/PL・通常GLまたはメタが変わりました/).first().waitFor({timeout:10000});
  assert.equal(new URL(p.url()).pathname,"/app/party");
  await press.click();await panel.getByText(/保存版・技・IV\/PL・通常GLまたはメタが変わりました/).first().waitFor();
  assert.equal(calls("team-battle/party-continuity").length,comparableRequests);
  // Repair only by starting a new manual choice from the refreshed list.
  await useSaved.uncheck();await useSaved.check();
  await selector.selectOption(cfg.saved.B);
  await b.first().waitFor();
  for(const [i,n] of [0,2,3].entries())await b.nth(i).selectOption(String(n));
  for(const [i,n] of [3,1,0].entries())await x.nth(i).selectOption(String(n));
  await press.click();await panel.getByRole("table").waitFor();
  const practice=panel.getByRole("button",{name:"練習：B/X",exact:true});
  await Promise.all([p.waitForURL("**/app/team-battle"),practice.click()]);
  await p.waitForFunction(()=>document.getElementById("status").textContent.includes("仮の相手を設定しました"));
  assert.equal(calls("team-battle/start").length,0);
  const setup=await p.evaluate(()=>validateCustomRoster(quickOwnSlots,{requireAll:true}).members);
  assert.deepEqual(setup,[0,2,3].map(i=>project(changed.members[i])));
  const didStart=p.waitForResponse(r=>r.url().endsWith(route("team-battle/start")));
  await p.locator("#quick-start").click();
  const genuine=await didStart,state=await genuine.json();
  assert.equal(genuine.status(),200);
  assert.equal(state.observation.opponent.revealed.length,1);
  assert.equal(state.observation.turn,1);
  assert.deepEqual(errors,[]);
  console.log("PASS: saved A/B, manually selected X, stale/cup/foreign denied, exact current rules/Shadow/IV/PL/moves, no auto-save or auto-start, real Chromium 320/390, steady Native and B handoff",data.counts);
 }finally{if(browser)await browser.close();proc.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
