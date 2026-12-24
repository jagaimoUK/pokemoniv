"use strict";
const assert=require("node:assert/strict"),{spawn,spawnSync}=require("node:child_process"),{chromium}=require("playwright");
const python=`
import csv,io,json,os,runpy,sys,tempfile
from pathlib import Path
sys.path.insert(0,os.getcwd())
from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_registry import TournamentRegistry
storage=tempfile.TemporaryDirectory()
os.environ.update(PVP_TOURNAMENT_AI_STORAGE_DIR=storage.name,PVP_TOURNAMENT_AI_ENABLED="0",
                  PVP_TEAM_BATTLE_ENABLED="1")
gm=json.loads(Path("tests/fixtures/strategy_gamemaster.json").read_text())
if os.environ.get("PARTY_TEST_SINGLE_CHARGED") == "1":
 mono=json.loads(Path("tests/fixtures/strategy_pyukumuku.json").read_bytes())
 gm["pokemon"][1]=mono["pokemon"]
catalog={"ready":True,"species":{m["speciesId"]:m for m in gm["pokemon"]}}
slots=[{"species":m["speciesId"],"fast":m["fastMoves"][-1],"charged1":m["chargedMoves"][-1],
        "charged2":m["chargedMoves"][0] if len(m["chargedMoves"])>1 else None} for m in gm["pokemon"][:6]]
if os.environ.get("PARTY_TEST_SINGLE_CHARGED") == "1":
 slots[1]["fast"]=mono["member"]["fast"]
registry=TournamentRegistry(Path(storage.name),lambda:catalog)
actor=server_actor(private_root_key=True)
def call(op,**args):return registry.request(actor,{"operation":op,**args})
first=call("save-roster",name="合成相手",slots=slots)
rid=first["roster_id"]
second=call("save-roster",name="合成相手",opponent_id=first["opponent_id"],slots=slots[1:]+slots[:1])
other=call("save-roster",name="合成相手",slots=[{**slots[0],"fast":None},*slots[1:]])
buf=io.StringIO();writer=csv.writer(buf)
writer.writerow(["相手名","編成ID","大会ID","セット番号","試合番号","先発","控え1","控え2","勝敗"])
for event,lead in [("Fixture_A",slots[0]["species"]),("Fixture_B","?")]:
 writer.writerow(["合成相手",rid,event,1,1,lead,slots[1]["species"],slots[2]["species"],"負け"])
writer.writerow(["合成相手",second["roster_id"],"Fixture_C",1,1,slots[0]["species"],slots[1]["species"],slots[2]["species"],"負け"])
writer.writerow(["合成相手",other["roster_id"],"Fixture_C",1,1,"?",slots[1]["species"],"?", "負け"])
assert not call("import-games",csv=buf.getvalue(),preview=False)["errors"]
bad=call("import-rosters",csv="検証用,not_a_form",preview=True)
assert bad.get("errors")
bad=call("save-roster",name="検証用",slots=[{**slots[0],"fast":"NOT_A_MOVE"},*slots[1:]])
assert bad.get("errors")
runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
if(!process.env.TOURNAMENT_REHEARSAL_TEST_WIDTH){
 for(const width of ["320","390"]){
  const result=spawnSync(process.execPath,[__filename],{stdio:"inherit",
   env:{...process.env,TOURNAMENT_REHEARSAL_TEST_WIDTH:width}});
  if(result.status!==0)process.exit(result.status||1);
 }
}else (async()=>{
 const fixture=spawn("python",["-B","-c",python],{env:process.env,stdio:["ignore","pipe","pipe"]});
 let browser,stderr="";
 try{
  fixture.stderr.on("data",s=>stderr+=s);
  const conf=await new Promise((resolve,reject)=>{
   let raw="";fixture.stdout.on("data",x=>{raw+=x;const i=raw.indexOf("\n");if(i>=0)resolve(JSON.parse(raw.slice(0,i)));});
   fixture.on("exit",n=>reject(Error(n+" "+stderr)));
  });
  const endpoint="/app-api/tournament-analysis";
  async function list(headers){return fetch(conf.url+endpoint,{method:"POST",headers:{"Content-Type":"application/json",...headers},body:'{"operation":"rehearsal-events"}'});}
  assert.equal((await list({Origin:conf.url})).status,401);
  assert.equal((await list({Origin:"https://else.invalid",Authorization:"Bearer "+conf.key})).status,403);
  for(const width of [Number(process.env.TOURNAMENT_REHEARSAL_TEST_WIDTH)]){
   browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||"/usr/bin/chromium",args:["--no-sandbox","--disable-dev-shm-usage"]});
   const ctx=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   const page=await ctx.newPage(),ops=[],calls=[],errors=[];
   page.on("pageerror",e=>errors.push(e.message));
   page.on("request",r=>{if(r.url().endsWith(endpoint))ops.push(r.postDataJSON().operation);
                        if(r.url().endsWith("/app-api/party/start"))calls.push(r.postDataJSON());});
   await page.goto(conf.url+"/app/party");await page.locator("#key").fill(conf.key);await page.locator("#login").tap();
   await page.waitForSelector("#workspace:not([hidden])");
   await page.getByRole("button",{name:"切り替え・保存",exact:true}).tap();
   await page.selectOption("#saved",await page.locator("#saved option").nth(1).getAttribute("value"));
   await page.locator("#load").tap();
   await page.waitForFunction(()=>document.getElementById("partyLibraryMessage").textContent.includes("読み込みました"));
   await page.locator("#partyLibraryClose").tap();
   await page.locator("[data-tab=selection]").tap();
   const panel=page.getByRole("region",{name:"大会のおすすめ練習"});
   const load=panel.getByRole("button",{name:"大会一覧を読む"});
   if(width===320){
    await page.route("**"+endpoint,async r=>{
     const headers=await r.request().allHeaders();delete headers.authorization;
     const unauth=await r.fetch({headers});assert.equal(unauth.status(),401);
     await r.fulfill({response:unauth});
    },{times:1});
    await load.tap();
    await panel.getByText(/大会記録の認証を確認できません/).waitFor();
    assert.equal(await panel.getByRole("textbox").count(),0,"A never asks for a second password field");
   }
   await load.tap();
   const select=panel.getByRole("combobox",{name:"大会："});
   await select.locator('option[value="Fixture_A"]').waitFor({state:"attached"});
   let release,seen,err;const prior=new Promise(r=>seen=r), until=new Promise(r=>release=r);
   const matcher="**"+endpoint, intercepted=async route=>{
    if(route.request().postDataJSON().event_id!=="Fixture_A")return route.continue();
    try{
     const res=await route.fetch(), row=await res.json();
     assert.equal(res.status(),200);assert(row.tasks[0].opponent_lead);seen();await until;
     await route.fulfill({response:res,json:row});
    }catch(e){err=e;seen();await route.abort().catch(()=>{});}
   };
   const response=id=>page.waitForResponse(r=>r.url().endsWith(endpoint)&&r.request().postDataJSON().event_id===id);
   await page.route(matcher,intercepted);
   try{
    await select.selectOption("Fixture_A");await prior;if(err)throw err;
    const pending=response("Fixture_B");
    await select.selectOption("Fixture_B");
    const result=await pending, body=await result.json();
    assert.equal(result.status(),200);
    assert.deepEqual([body.event_id,body.sample.games,body.sample.losses],["Fixture_B",1,1]);
    await panel.getByText("先発・控えの順番は不明です。",{exact:true}).waitFor();
    const old=response("Fixture_A");release();await (await old).finished();
    await panel.getByText("先発・控えの順番は不明です。",{exact:true}).waitFor();
    assert.equal(await panel.getByText(/観測された先発/).count(),0);
    assert.match(await panel.textContent(),/結果判明 1\/1.*改善選出：未計算/s);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(width===320){
     await panel.getByRole("button",{name:"この相手で選出を練習"}).tap();
     await page.waitForSelector("#practicePick:not([hidden])");
     for(let i=0;i<3;i++)await page.locator("#practicePick div.tools > button").nth(i).tap();
     await select.selectOption("");
     await page.getByRole("button",{name:"選出を確定して振り返る"}).tap();
     await page.waitForFunction(()=>Array.from(document.querySelectorAll("[role=status],#status")).some(
       n=>/登録編成が変わりました|編成が変更されました/.test(n.textContent)), null, {timeout:5000}).catch(async e=>{
       console.error(await page.locator("#status").textContent());throw e;
     });
     assert.equal(calls.length,0,"Changing tournament invalidates opened practice");
     await select.selectOption("Fixture_B");
    }
    await panel.getByRole("button",{name:"この相手で選出を練習"}).tap();
    await page.waitForSelector("#practicePick:not([hidden])");
    assert.equal(calls.length,0);
    const thinking=page.locator("#practicePick"), cards=thinking.locator("div.tools > button");
    assert.equal(await thinking.locator(".think-card").count(),12);
    assert.equal(await thinking.locator(".think-card .think-types [title]").count()>12,true);
    assert.equal(await thinking.getByRole("button",{name:"ヒントを見る"}).count(),0);
    assert.equal(await thinking.getByText(/記録で最多|計算上厳しい/).count(),0);
    assert.equal(await page.locator("#selectionThinkingComparison").count(),0);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(width===320){
     await thinking.getByRole("button",{name:"学習モード"}).tap();
     await thinking.getByRole("button",{name:"ヒントを見る"}).tap();
     await thinking.getByText("🎯 相手と自分の軸",{exact:true}).waitFor();
     await thinking.getByRole("button",{name:"選出へスキップ"}).tap();
     await thinking.getByRole("button",{name:"戻る"}).tap();
     await thinking.getByRole("button",{name:"戻る"}).tap();
     await thinking.locator(".think-board").first().getByRole("button").first().tap();
     await cards.first().tap();
     await thinking.getByRole("button",{name:"次へ：裏の狙い"}).tap();
     await thinking.getByRole("button",{name:"誘い出し",exact:true}).tap();
     await thinking.getByText(/誘い役① → 誘い役② → .*（切り札）/).waitFor();
     if(process.env.PARTY_THINKING_SCREENSHOTS)
       await thinking.screenshot({path:process.env.PARTY_THINKING_SCREENSHOTS+"/lure-"+width+".png"});
     await thinking.getByRole("button",{name:"次へ：自分の選出"}).tap();
     await thinking.getByRole("button",{name:"ヒントを見る"}).tap();
     await thinking.getByText("↔ 読み外しにも備える",{exact:true}).waitFor();
     assert.equal(calls.length,0,"Hints and hypotheses do not submit a calculation");
    }else{
     await thinking.getByRole("button",{name:"学習モード"}).tap();
     await thinking.locator(".think-board").first().getByRole("button").first().tap();
     await thinking.getByRole("button",{name:"次へ：裏の狙い"}).tap();
     await thinking.getByRole("button",{name:"軸と補完",exact:true}).tap();
     await thinking.getByText(/→ 補完① → 補完②/).waitFor();
     await thinking.getByRole("button",{name:"別の選出",exact:true}).tap();
     await thinking.getByText("別の先発 → 別の控え → 別の軸",{exact:true}).waitFor();
     await thinking.getByRole("button",{name:"実戦モード"}).tap();
     assert.equal(await thinking.getByRole("button",{name:"ヒントを見る"}).count(),0);
     assert.equal(await thinking.getByText(/→ 別の控え →/).isVisible(),false);
    }
    for(let i=0;i<3;i++)await cards.nth(i).tap();
    await cards.nth(2).tap();
    assert(await thinking.getByRole("button",{name:"選出を確定して振り返る"}).isDisabled());
    await cards.nth(2).tap();
    await thinking.getByText("3/3体を選択。もう一度タップすると解除。",{exact:true}).waitFor();
    if(process.env.PARTY_THINKING_SCREENSHOTS)
      await thinking.screenshot({path:process.env.PARTY_THINKING_SCREENSHOTS+"/selection-"+width+".png"});
    const started=page.waitForResponse(r=>r.url().endsWith("/app-api/party/start"));
    await page.getByRole("button",{name:"選出を確定して振り返る"}).tap();
    assert.equal((await started).status(),200);
    assert.deepEqual(calls[0].opponents,body.tasks[0].opponent_members);
    assert.deepEqual(calls[0].practice_slots,[0,1,2]);
    if(process.env.PARTY_TEST_SINGLE_CHARGED==="1"){
      const mono=calls[0].opponents.find(row=>row.species==="pyukumuku");
      assert.equal(mono.fast,"COUNTER");assert.equal(mono.charged1,"MIRROR_COAT");assert.equal(mono.charged2,null);
      assert.equal(calls[0].members.find(row=>row.species==="pyukumuku").charged2||"", "");
    }
    await page.getByRole("heading",{name:"選出の振り返り"}).waitFor({timeout:50000}).catch(async e=>{
      console.error("selection status",await page.locator("#status").textContent(),errors);
      throw e;
    });
    const comparison=page.locator("#selectionThinkingComparison");
    await comparison.getByRole("heading",{name:"想定した相手ごとの選出比較"}).waitFor();
    assert.equal(await comparison.locator("table tbody tr").count(),3);
    const headers=await comparison.locator("table thead th").count();
    assert(headers>=3);
    assert.deepEqual(await comparison.locator("table tbody tr").evaluateAll(rows=>rows.map(r=>r.cells.length)),[headers,headers,headers]);
    assert.match(await comparison.textContent(),/実戦勝率ではありません/);
    assert.match(await comparison.textContent(),/確認できた先発・3体の記録：1\/2試合（不明 1/);
    if(width===320)assert.match(await comparison.textContent(),/誘い出しの仮説/);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(process.env.PARTY_THINKING_SCREENSHOTS)
      await comparison.screenshot({path:process.env.PARTY_THINKING_SCREENSHOTS+"/comparison-"+width+".png"});
    if(process.env.PARTY_TEST_SINGLE_CHARGED==="1"){
      const review=page.locator("#practiceReview");
      assert.equal(await review.getByRole("button",{name:"選んだ3体で最初から練習",exact:true}).count(),1);
    }
    await page.locator("#practiceReview").getByRole("button",{name:"大会の別の相手を選ぶ",exact:true}).tap();
    assert.equal(await page.evaluate(()=>document.activeElement?.id),"selectionTournamentSources");
    assert.equal(calls.length,1,"returning to the tournament chooser must not start a job");
    const changed=response("Fixture_C");
    await select.selectOption("Fixture_C");
    const combined=await (await changed).json();
    assert.equal(combined.sample.games,2);
    assert.equal(combined.verified_opponents,2);
    const complete=combined.tasks.find(c=>c.selection_practice_ready);
    const incomplete=combined.tasks.find(c=>!c.selection_practice_ready);
    assert(complete&&incomplete);
    assert.notEqual(complete.roster_id,body.tasks[0].roster_id);
    assert.equal(complete.opponent_id,body.tasks[0].opponent_id);
    assert.notEqual(incomplete.opponent_id,complete.opponent_id);
    assert.equal(complete.opponent_bench_unordered.length,2);
    assert.equal(incomplete.opponent_lead,null);
    assert(incomplete.opponent_bench_unordered.includes(null));
    await panel.getByText("選出練習に必要な技構成が未確定です。",{exact:true}).waitFor();
    assert.equal(await panel.getByRole("button",{name:"この相手で選出を練習"}).count(),1);
    await panel.getByRole("button",{name:"この相手で選出を練習"}).tap();
    await page.waitForSelector("#practicePick:not([hidden])");
    await page.waitForFunction(id=>getTournamentRegisteredInput()?.identity===id,complete.roster_id);
    assert.deepEqual(await page.evaluate(()=>getTournamentRegisteredInput().opponent),complete.opponent_members);
    assert.equal(calls.length,1,"Opening verified second roster does not run a job");
    assert(!ops.some(o=>o.startsWith("save-")||o.startsWith("run-")));
    assert.deepEqual(errors,[]);
   }finally{release();await page.unroute(matcher,intercepted);}
   await ctx.close();
   await browser.close();browser=null;
  }
  console.log("PASS: real authorized registry, 320/390, origin gate, stale response, exact handoff");
 }finally{if(browser)await browser.close();fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
