"use strict";
const assert=require("node:assert/strict"),{spawn}=require("node:child_process");
const {mkdtempSync,rmSync}=require("node:fs"),{tmpdir}=require("node:os"),{join}=require("node:path");
const KEY="pvpoke-select-practice-transfer-v1";
const species=rows=>rows.map(row=>row.species);
const fixed=process.argv.includes("--fixed");
const httpOnly=process.argv.includes("--http-only");

(async()=>{
 const home=mkdtempSync(join(tmpdir(),"spectator-e2e-"));
 const fixture=spawn("python",["-B","tests/party_strategy_fixture_server.py"],{env:{...process.env,
  HOME:home,USERPROFILE:home,PVP_TOURNAMENT_AI_STORAGE_DIR:home,PVP_TOURNAMENT_AI_ENABLED:"0",
  PVP_TEAM_BATTLE_ENABLED:"1",PARTY_TEST_NATIVE_BATTLE:"1",PARTY_TEST_SPECTATOR_E2E:"1"},
  stdio:["ignore","pipe","pipe"]});
 let browser,stderr="";
 try{
  fixture.stderr.on("data",s=>stderr+=s);
  const conf=await new Promise((resolve,reject)=>{
   let buf="";fixture.stdout.on("data",s=>{buf+=s;const at=buf.indexOf("\n");if(at>=0)resolve(JSON.parse(buf.slice(0,at)))});
   fixture.on("exit",n=>reject(Error("fixture "+n+" "+stderr)));
  });
  const slots=conf.spectator.slots,cpById=new Map(slots.map(row=>[row.species,row.cp]));
  assert.equal(slots.length,6);
  async function call(path,data,authorized=true){
   const res=await fetch(conf.url+path,{method:"POST",headers:{"Content-Type":"application/json",Origin:conf.url,
        ...(authorized?{Authorization:"Bearer "+conf.key}:{})},body:JSON.stringify(data)});
   const raw=await res.text();const body=raw?JSON.parse(raw):{};return {status:res.status,body};
  }
  const endpoint="/app-api/tournament-analysis";
  assert.equal((await call(endpoint,{operation:"list-opponents"},false)).status,401);
  const listed=await call(endpoint,{operation:"list-opponents"});
  assert.equal(listed.status,200,JSON.stringify(listed.body));
  const stored=listed.body.opponents.find(r=>r.id===conf.spectator.opponent_id).rosters[0].slots;
  assert.deepEqual(stored.map(r=>[r.species,r.cp]),slots.map(r=>[r.species,r.cp]));
  function verifyReplay(result){
   assert.equal(result.kind,"ai_spectator");
   assert.ok(result.frames.length>10);
   assert.equal(result.practice.quick_three,true);
   assert.equal(result.selection.opponent.length,3);
   for(const row of result.selection.opponent){
    assert.equal(row.cp,cpById.get(row.species));
    assert.equal(row.iv_assumption,"cp_compatible_representative");
    assert.ok(row.cp_candidate_count>0);
   }
   for(const [i,side] of ["own","opponent"].entries()){
    assert.deepEqual(species(result.practice[side+"_members"]),species(result.selection[side]));
    assert.deepEqual(species(result.frames[0].state.sides[i].team),species(result.selection[side]));
   }
  }
  if(httpOnly){
   const parties=await call("/app-api/party/list",{});assert.equal(parties.status,200);
   const id=parties.body.items[0].id;
   const own=await call("/app-api/party/get",{id});assert.equal(own.status,200);
   const members=own.body.members.map(r=>Object.fromEntries(["species","fast","charged1","charged2","atk","def","hp","level_override"].filter(k=>r[k]!=null).map(k=>[k,r[k]])));
   const started=await call("/app-api/party/start",{mode:"select",spectator:true,ruleset:"cp1500-lv50",members,opponents:slots});
   assert.equal(started.status,200,JSON.stringify(started));
   const deadline=Date.now()+90000;
   for(;;){
    await new Promise(r=>setTimeout(r,2000));
    const done=await call("/app-api/party/status",{job_id:started.body.job_id});
    assert.equal(done.status,200,JSON.stringify(done.body));
    if(done.body.status==="running"||done.body.status==="queued"){assert.ok(Date.now()<deadline);continue}
    assert.equal(done.body.status,"done",JSON.stringify(done.body));verifyReplay(done.body.result);
    const start=await call("/app-api/team-battle/start",done.body.result.practice);
    assert.equal(start.status,200,JSON.stringify(start.body));
    assert.equal(start.body.observation.turn,1);
    await call("/app-api/team-battle/close",{battle_id:start.body.battle_id});
    console.log("PASS: real authenticated isolated registry, CP-only native replay and exact Native practice start");break;
   }
   return;
  }
  const {chromium}=require("playwright");
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||"/usr/bin/chromium",args:["--no-sandbox","--disable-dev-shm-usage"]});
  for(const width of (fixed?[320,390,720,1280]:[320,390])){
   const mobile=width<720,press=mobile?"tap":"click";
   const context=await browser.newContext({isMobile:mobile,hasTouch:mobile,viewport:{width,height:844}});
   const page=await context.newPage(),starts=[],errors=[];
   page.on("pageerror",e=>errors.push(e.message));
   page.on("request",r=>{if(r.url().endsWith("/app-api/team-battle/start"))starts.push(r.postDataJSON())});
   await page.addInitScript(key=>{if(location.pathname==="/app/team-battle")window.__spectatorEntry={hash:location.hash,packet:sessionStorage.getItem(key)}},KEY);
   await page.goto(conf.url+"/app/party");await page.locator("#key").fill(conf.key);await page.locator("#login")[press]();
   await page.waitForSelector("#workspace:not([hidden])");
   await page.getByRole("button",{name:"切り替え・保存",exact:true})[press]();
   await page.selectOption("#saved",await page.locator("#saved option").nth(1).getAttribute("value"));
   await page.locator("#load")[press]();
   await page.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent.includes("読み込みました"));
   await page.locator("#partyLibraryClose")[press]();
   await page.locator("[data-tab=selection]")[press]();
   await page.locator("#tourLoad")[press]();
   await page.locator("#tourOpponent option").filter({hasText:"合成観戦相手"}).waitFor({state:"attached"});
   await page.locator("#tourOpponent").selectOption(conf.spectator.opponent_id);
   await page.waitForFunction(()=>!document.getElementById("tourUseAnalysis").disabled);
   await page.locator("#tourUseAnalysis")[press]();
   await page.locator("#tourPracticeRegistered")[press]();
   await page.waitForSelector("#practicePick:not([hidden])");
   const completed=page.waitForResponse(async r=>r.url().endsWith("/app-api/party/status")&&r.ok()&&["done","error","cancelled"].includes((await r.json()).status),{timeout:90000});
   const started=page.waitForResponse(r=>r.url().endsWith("/app-api/party/start")&&r.request().postDataJSON().spectator===true);
   let result;
   if(fixed){
    assert.equal((await call("/app-api/party/portraits",{ids:[845]},false)).status,401);
    for(const ids of [[false],[-1],["../secret"],Array(13).fill(845)])
     assert.equal((await call("/app-api/party/portraits",{ids})).status,400);
    await page.getByRole("button",{name:"この6体で勝ち筋を比較",exact:true})[press]();
    const area=page.locator("#winningLines");
    const grids=area.locator(".line-grid");
    for(const grid of await grids.all()){
     assert.equal(await grid.locator("button").count(),6);
     assert.equal(await grid.evaluate(e=>new Set([...e.children].map(b=>b.offsetLeft)).size),mobile?3:6);
    }
    for(const [i,ids] of [[0,[1,4,0]],[1,[2,5,3]]]){
     for(const index of ids)await grids.nth(i).locator("button").nth(index)[press]();
    }
    await area.getByRole("button",{name:"この選出で勝ち筋を比べる"})[press]();
    const response=await started;
    const payload=response.request().postDataJSON();
    assert.deepEqual(payload.fixed_slots,[[1,0,4],[2,3,5]]);
    const final=await (await completed).json();assert.equal(final.status,"done",JSON.stringify(final).slice(0,256));
    const r=final.result;result=r;verifyReplay(r);
    assert.deepEqual(species(r.selection.opponent),[2,3,5].map(i=>slots[i].species));
    assert.equal(r.comparison.total.tested,49);
    await area.locator(".line-card").first().waitFor({timeout:5000});
    assert.equal(await area.locator(".line-card").count(),6);
    if(process.env.PARTY_TEST_PORTRAITS==="1"){
     await page.waitForFunction(()=>[...document.querySelectorAll(".line-card img")].filter(img=>img.naturalWidth>0).length===6);
    }
    const tabs=area.locator(".line-tabs button");
    assert.equal(await tabs.count(),r.comparison.branches.length+1);
    assert.ok(r.comparison.branches.length);
    const checkLayout=async index=>{
     assert.equal(await tabs.nth(index).getAttribute("aria-pressed"),"true");
     assert.equal(await area.locator('.line-tabs [aria-pressed=true]').count(),1);
     assert.equal(await page.locator("#aiSpectator").getByRole("button",{name:/練習/}).count(),0);
     assert(await area.evaluate(e=>[e,...e.querySelectorAll(".line-grid,.line-tabs,.line-tabs button,.line-card")].every(n=>n.scrollWidth<=n.clientWidth+1)));
     assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    };
    await checkLayout(0);
    for(const [i,trial] of r.comparison.branches.entries()){
     await area.locator(".line-tabs button").nth(i+1)[press]();
     await checkLayout(i+1);
     assert.equal(await page.locator("#aiSpectator .ai-spectator-seek").inputValue(),String(trial.change.step-1));
     const survivors=trial.frames.at(-1).state.sides.flatMap(s=>s.team.filter(m=>m.hp>0));
     assert.equal(await area.locator(".line-down").count(),6-survivors.length);
     assert.equal(await area.locator("progress").count(),survivors.length*2);
    }
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.equal(starts.length,0);
    const palette=await area.evaluate(e=>[getComputedStyle(e).backgroundColor,getComputedStyle(e).color]);
    assert.deepEqual(palette,["rgb(219, 217, 200)","rgb(48, 60, 48)"]);
    await tabs.first()[press]();await checkLayout(0);
    if(width===320){
     await grids.first().locator("button").nth(1)[press]();
     assert.equal(await area.locator(".line-card").count(),0);
     assert(await page.locator("#aiSpectator").isHidden());
     assert.deepEqual(errors,[]);
     console.log("PASS fixed selection, policy grid, branch seek and reset",width);
     await context.close();continue;
    }
    await Promise.all([page.waitForURL("**/app/team-battle"),area.getByRole("button",{name:"この3体で最初から練習",exact:true})[press]()]);
   }else{
    await page.getByRole("button",{name:"この6体でAI対AIを観戦",exact:true})[press]();
    const response=await started;
    assert.equal(response.status(),200,await response.text());
    assert.deepEqual(response.request().postDataJSON().opponents.map(r=>[r.species,r.cp]),slots.map(r=>[r.species,r.cp]));
    const final=await (await completed).json();assert.equal(final.status,"done",JSON.stringify(final));
    result=final.result;verifyReplay(result);
    const pane=page.locator("#aiSpectator");
    await pane.waitFor({state:"visible"});
    assert.equal(await pane.locator("progress").count(),12);
    await pane.getByRole("button",{name:"次へ",exact:true})[press]();
    await pane.getByRole("button",{name:"前へ",exact:true})[press]();
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.equal(starts.length,0);
    await Promise.all([page.waitForURL("**/app/team-battle"),pane.getByRole("button",{name:"この選出・個体条件で練習",exact:true})[press]()]);
   }
   await page.waitForFunction(()=>document.getElementById("status").textContent.includes("仮の相手を設定しました"));
   const incoming=await page.evaluate(k=>({entry:window.__spectatorEntry,left:sessionStorage.getItem(k),hash:location.hash}),KEY);
   assert.equal(incoming.left,null);assert.equal(incoming.hash,"");
   assert.match(incoming.entry.hash,/^#selection-practice=/);
   assert.deepEqual(JSON.parse(incoming.entry.packet).payload,result.practice);
   const form=await page.evaluate(()=>({own:validateCustomRoster(quickOwnSlots,{requireAll:true}).members,other:validateCustomRoster(quickCpuSlots,{requireAll:true}).members}));
   assert.deepEqual(form.own,result.practice.own_members);assert.deepEqual(form.other,result.practice.opponent_members);
   assert.equal(starts.length,0,"Replay transfer must never auto-start");
   const reply=page.waitForResponse(r=>r.url().endsWith("/app-api/team-battle/start"));
   await page.locator("#quick-start")[press]();
   const accepted=await reply,state=await accepted.json();
   assert.equal(accepted.status(),200,JSON.stringify(state));
   assert.deepEqual(accepted.request().postDataJSON(),result.practice);
   assert.equal(state.observation.turn,1);
   assert.deepEqual(species(state.observation.own.team),species(form.own));
   assert.equal(state.observation.opponent.active_species,form.other[0].species);
   await page.evaluate(id=>api("team-battle/close",{battle_id:id}),state.battle_id);
   assert.equal(starts.length,1);assert.deepEqual(errors,[]);
   console.log("PASS: "+width+"px actual registered CP -> authenticated Native replay -> exact editable practice -> explicit Native start");
   await context.close();
  }
 }finally{
  if(browser)await browser.close();fixture.kill();rmSync(home,{recursive:true,force:true});
 }
})().catch(e=>{console.error(e);process.exitCode=1});
