'use strict';
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {chromium}=require('playwright');
const fs=require('node:fs');
const path=require('node:path');
// Real Party HTML, browser login and catalog; registry requests intercepted so no provider is configured.
const code=`
import importlib.util,os,runpy,sys
candidate=os.environ.get("TOURNAMENT_UI_CANDIDATE")
if candidate:
 sys.path.insert(0,os.getcwd())
 spec=importlib.util.spec_from_file_location("pvpoke_party_ui",os.path.join(candidate,"pvpoke_party_ui.py"))
 m=importlib.util.module_from_spec(spec)
 sys.modules[spec.name]=m
 import pathlib
 orig=pathlib.Path.read_text
 def read(self,*args,**kw):
  if str(self).startswith(candidate) and not self.exists():return orig(pathlib.Path.cwd()/self.name,*args,**kw)
  return orig(self,*args,**kw)
 pathlib.Path.read_text=read
 spec.loader.exec_module(m)
 pathlib.Path.read_text=orig
runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
(async()=>{
 const fixture=spawn('python',['-B','-c',code],{env:{PATH:process.env.PATH,HOME:process.env.HOME,TOURNAMENT_UI_CANDIDATE:process.env.TOURNAMENT_UI_CANDIDATE||''},stdio:['ignore','pipe','pipe']});
 let browser,err='';
 try{
  fixture.stderr.on('data',s=>err+=s);
  const conf=await new Promise((resolve,reject)=>{
   let b='';fixture.stdout.on('data',x=>{b+=x;const i=b.indexOf('\n');if(i>=0)resolve(JSON.parse(b.slice(0,i)));});
   fixture.on('exit',c=>reject(Error('fixture '+c+' '+err)));
  });
  const gm=JSON.parse(fs.readFileSync(path.join('tests','fixtures','strategy_gamemaster.json'))).pokemon;
  const rows=gm.slice(0,6).map(m=>({species:m.speciesId,fast:m.fastMoves[0],charged1:m.chargedMoves[0],charged2:null}));
  for(const width of [320,390]){
   browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
   const context=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   const page=await context.newPage();
   const wire=[],errors=[],games=[];let bulkSaved=false,holdList=null,seriesOverride=null;
   const saved=[{id:'synthetic-a',name:'見本選手',rosters:[{id:'synthetic-r1',slots:rows.map((r,i)=>i===0?{...r,cp:1497}:r)}]}];
   const realError=[];
   page.on('pageerror',e=>realError.push(e.message));
   await page.route('**/*',async route=>{
    const req=route.request(),url=req.url();
    if(!url.startsWith(conf.url+'/')){errors.push(url);return route.abort();}
    if(!url.endsWith('/app-api/tournament-analysis'))return route.continue();
    assert(req.headers().authorization?.startsWith('Bearer '));
    const data=req.postDataJSON();wire.push(data);
    if(req.headers().authorization!=='Bearer '+conf.key)return route.fulfill({status:401,body:''});
    let reply;
    if(data.operation==='list-opponents'){
     if(holdList)await holdList;
     reply={opponents:saved};
    }
    else if(data.operation==='list-series')reply={series:seriesOverride??(games.length?[{id:'synthetic-series',games}]:[]),unassigned:bulkSaved?[{lead:null,bench:[2,3],outcome:'loss'}]:[]};
    else if(data.operation==='import-games'){
     assert.equal(data.roster_id,undefined);
     if(!data.preview)bulkSaved=true;
     reply={errors:[],counts:{valid:1,invalid:0,unassigned:1},saved:bulkSaved?[{unassigned:true}]:[]};
    }
    else if(data.operation==='save-roster'){
     assert.equal(data.slots.length,6);assert.equal(data.slots[0].charged2,null);assert.equal(data.slots[0].cp,'1498');
     // list-opponents returns the registry's parsed CP, not the editor's text.
     const slots=data.slots.map((slot,i)=>i===0?{...slot,cp:Number(slot.cp)}:slot);
     saved.push({id:'synthetic-b',name:data.name,rosters:[{id:'synthetic-r2',slots}]});
     reply={opponent_id:'synthetic-b',roster_id:'synthetic-r2'};
    }else if(data.operation==='save-game'){
     assert.equal(data.roster_id,'synthetic-r1');
     const n=games.length+1;
     games.push({game:n,lead:data.lead,bench:data.bench,outcome:data.outcome});
     reply={game:n,series_id:'synthetic-series'};
    }else if(data.operation==='import-rosters'){
     const statuses={'expired':401,'limited':429,'proxy':502,'html-ok':200,'too-large':413};
     if(statuses[data.csv])return route.fulfill({status:statuses[data.csv],contentType:'text/html',body:data.csv==='html-ok'||data.csv==='proxy'?'<html>Proxy or login</html>':''});
     reply=data.csv==='broken'?{errors:[{row:2,message:'6体を指定してください。'}]}:{errors:[],entries:[{name:'見本CSV',slots:[{...rows[0],cp:1498}]}],saved:[]};
    }
    else if(data.operation==='list-history')reply={entries:[],has_more:false};
    else throw Error('Unexpected '+data.operation);
    return route.fulfill({json:reply});
   });
   await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
   await page.waitForSelector('#workspace:not([hidden])');
   await page.locator('[data-tab=selection]').tap();
   await page.locator('#tourLoad').tap();
   await page.waitForFunction(()=>document.querySelector('#tourOpponent option[value=synthetic-a]'));
   await page.locator('#tourOpponent').selectOption('synthetic-a');
   await page.waitForFunction(()=>!document.getElementById('tourSaveGame').disabled);
   assert.equal(await page.locator('#tourPicks button').count(),6);
   assert.match(await page.locator('#tourRosterSummary').textContent(),/CP 1497/);
   const first=page.locator('#tourPicks button[data-slot="0"]'),second=page.locator('#tourPicks button[data-slot="1"]'),third=page.locator('#tourPicks button[data-slot="2"]');
   assert((await first.boundingBox()).height>=44);
   await first.tap();await second.tap();await third.tap();
   await page.locator('#tourOutcomes input[value=win]').check();
   await page.locator('#tourSaveGame').tap();
   await page.waitForFunction(()=>document.getElementById('tourGameTitle').textContent==='第2試合');
   assert.deepEqual(games[0],{game:1,lead:0,bench:[1,2],outcome:'win'});
   await page.locator('#tourBench').tap();await second.tap();
   await page.locator('#tourOutcomes input[value=win]').check();
   await page.locator('#tourSaveGame').tap();
   await page.locator('#tourClosedSeries:not([hidden])').waitFor();
   assert.deepEqual(games[1],{game:2,lead:null,bench:[1,null],outcome:'win'});
   assert.equal(await page.locator('#tourSaveGame').isVisible(),false);
   await page.locator('#tourUseAnalysis').tap();
   const data=await page.evaluate(()=>getTournamentRegisteredInput());
   assert.deepEqual(data.outcomes,['win','win']);
   assert.equal(data.opponent[0].fast,rows[0].fast);
   assert.match(data.history,/1,2,\?,clodsire,\?/);
   await page.locator('#tourClearAnalysis').tap();
   assert.equal(await page.evaluate(()=>getTournamentRegisteredInput()),null);

   // Membership is displayed only from a matching loaded roster and known
   // evidence version. It does not change the existing AI/export input.
   const priorText=await page.locator('#tourPastGames').textContent();
   const observed={game:3,lead:null,bench:[null,null],outcome:'loss',
     observed_picks:[0,2,4],observed_source:'imported_unordered_v1'};
   seriesOverride=[{id:'synthetic-series',games:[
     {...games[0],observed_picks:[0,2,4],observed_source:'imported_unordered_v1'}, games[1], observed,
     {...observed,game:4,observed_source:'forged'},
     {...observed,game:5,observed_picks:[0,2,6]},
     {...observed,game:6,observed_picks:[0,2,2]},
   ]}];
   const refresh=async()=>{
    const read=page.waitForResponse(r=>r.url().endsWith('/app-api/tournament-analysis')&&
       r.request().postDataJSON()?.operation==='list-series');
    await page.locator('#tourOpponent').dispatchEvent('change');await read;
    await page.waitForFunction(()=>!document.getElementById('tourUseAnalysis').disabled);
    await page.locator('#tourSeries').selectOption('synthetic-series');
   };
   await refresh();
   const evidence=await page.locator('#tourPastGames').textContent();
   assert(evidence.startsWith(priorText+'　'));
   assert.equal(evidence.split('選出3体（順序不明）').length,2);
   // Exact species labels must equal the currently loaded roster's pick buttons.
   const displayed=await Promise.all([0,2,4].map(i=>page.locator('#tourPicks button[data-slot="'+i+'"]').textContent()));
   assert(evidence.includes('選出3体（順序不明）：'+displayed.join('・')+'（負け）'));
   assert(evidence.includes('第4試合：不明 / 不明・不明（負け）'));
   assert(evidence.includes('第5試合：不明 / 不明・不明（負け）'));
   assert(evidence.includes('第6試合：不明 / 不明・不明（負け）'));
   // Restore a legitimate three-game server snapshot before analysis.
   seriesOverride=[{id:'synthetic-series',games:[games[0],games[1],observed]}];
   await refresh();await page.locator('#tourUseAnalysis').tap();
   const unchanged=await page.evaluate(()=>getTournamentRegisteredInput());
   assert.equal(unchanged.history.split('\n').at(-1),'1,3,?,?,?');
   assert.equal(Object.hasOwn(unchanged,'observed_picks'),false);
   await page.locator('#tourClearAnalysis').tap();
   seriesOverride=null;await refresh();
   assert.equal(await page.locator('#tourPastGames').textContent(),priorText);
   await page.locator('#tourCsv summary').tap();await page.locator('#tourCsvText').fill('broken');
   await page.locator('#tourPreviewCsv').tap();await page.locator('#tourCsvError li').waitFor();
   assert.match(await page.locator('#tourCsvError').textContent(),/2行目/);
   assert.equal(await page.locator('#tourCsvText').inputValue(),'broken');
   await page.evaluate(()=>{key='';});
   const requestsBeforeReconnect=wire.length;
   await page.locator('#tourPreviewCsv').tap();
   await page.locator('#tourCsvReconnect:not([hidden])').waitFor();
   assert.equal(wire.length,requestsBeforeReconnect);
   assert.equal(await page.locator('#tourCsvText').inputValue(),'broken');
   await page.locator('#tourCsvKey').fill('wrong-synthetic-key');
   await page.locator('#tourPreviewCsv').tap();
   await page.waitForFunction(()=>document.getElementById('tourCsvError').textContent.includes('HTTP 401'));
   assert.equal(await page.locator('#tourCsvKey').inputValue(),'');
   for(const [input,label] of [['expired','HTTP 401'],['limited','HTTP 429'],['proxy','HTTP 502'],['html-ok','HTTP 200'],['too-large','HTTP 413']]){
    await page.locator('#tourCsvText').fill(input);
    if(await page.locator('#tourCsvReconnect').isVisible())await page.locator('#tourCsvKey').fill(conf.key);
    await page.locator('#tourPreviewCsv').tap();
    await page.waitForFunction(l=>document.getElementById('tourCsvError').textContent.includes(l),label);
    assert.equal(await page.locator('#tourCsvText').inputValue(),input);
    assert.equal(await page.locator('#tourSaveCsv').isVisible(),false);
   }
   await page.locator('#tourCsvText').fill('valid');
   if(await page.locator('#tourCsvReconnect').isVisible())await page.locator('#tourCsvKey').fill(conf.key);
   await page.locator('#tourPreviewCsv').tap();
   await page.locator('#tourSaveCsv:not([hidden])').waitFor();
   assert.match(await page.locator('#tourCsvCpPreview').textContent(),/CP 1498/);
   assert.equal(await page.locator('#tourCsvKey').inputValue(),'');
   assert.equal(await page.locator('#tourCsvReconnect').isVisible(),false);
   await page.locator('#tourCsvText').fill('changed');
   assert.equal(await page.locator('#tourSaveCsv').isVisible(),false);
   assert.equal(await page.locator('#tourCsvCpPreview').isVisible(),false);
   await page.locator('#tourCsvKind').selectOption('games-multi');
   await page.locator('#tourCsvText').fill('相手名,セット番号,試合番号,先発,控え1,控え2,勝敗\n見本選手,?,?,?,クレセリア,ヌオー,負け');
   await page.locator('#tourPreviewCsv').tap();
   await page.waitForFunction(()=>document.getElementById('tourCsvStatus').textContent.includes('不明：1件'));
   await page.locator('#tourSaveCsv').tap();
   await page.locator('#tourUnassigned:not([hidden])').waitFor();
   await page.locator('#tourUseAnalysis').tap();
   const afterBulk=await page.evaluate(()=>getTournamentRegisteredInput());
   assert.deepEqual(afterBulk.outcomes,['win','win','loss']);
   assert.match(afterBulk.history,/\?,\?,\?,/);
   await page.locator('#tourAdd').tap();
   await page.locator('#tourName').fill('見本選手');
   for(let i=0;i<6;i++){
    const input=page.locator('#tourSpecies'+i);
    if(i)await page.locator('#tourSlots details').nth(i).locator('summary').tap();
    await input.fill(rows[i].species);await input.press('Enter');
   }
   await page.locator('#tourMove0_0').selectOption(rows[0].fast);
   await page.locator('#tourCp0').fill('1498');
   await page.locator('#tourSaveRoster').tap();
   await page.waitForFunction(()=>document.querySelector('#tourOpponent option[value=synthetic-b]'));
   // Same-name players remain separate, and the visible CP/roster evidence
   // differentiates them without ordinal labels or internal IDs.
   const labelA=await page.locator('#tourOpponent option[value=synthetic-a]').textContent();
   const labelB=await page.locator('#tourOpponent option[value=synthetic-b]').textContent();
   for(const label of [labelA,labelB]){
    assert.match(label,/^見本選手（同名・別記録｜大会・開催日未確認｜/);
    assert.match(label,/マリルリ/);
    assert.doesNotMatch(label,/synthetic-/);
   }
   assert.match(labelA,/CP1497/); assert.doesNotMatch(labelA,/CP1498/);
   assert.match(labelB,/CP1498/); assert.doesNotMatch(labelB,/CP1497/);
   assert.notEqual(labelA,labelB);
   // A delayed list response must not override a newer selection among same-name opponents.
   let releaseList;
   holdList=new Promise(r=>{releaseList=r;});
   const loading=page.waitForRequest(r=>r.url().endsWith('/app-api/tournament-analysis')&&r.postDataJSON()?.operation==='list-opponents');
   await page.locator('#tourLoad').tap();await loading;
   await page.locator('#tourOpponent').selectOption('synthetic-a');
   await page.locator('#tourRoster option[value=synthetic-r1]').waitFor({state:'attached'});
   releaseList();holdList=null;
   await page.waitForFunction(()=>document.getElementById('tourNotice').textContent.includes('人の保存済みの相手'));
   assert.equal(await page.locator('#tourOpponent').inputValue(),'synthetic-a');
   assert.equal(await page.locator('#tourRoster').inputValue(),'synthetic-r1');
   await page.locator('#tourHistoryLink').tap();
   assert.equal(await page.locator('#tournamentAnalysisHistory details').evaluate(e=>e.open),true);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   assert.deepEqual(realError,[]);assert.deepEqual(errors,[]);
   assert.equal(wire.some(x=>x.operation==='run-vertex-review'),false);
   console.log('Tournament registry actual Party touchscreen '+width+'px, opponent/BO3/CSV errors/results handoff: PASS');
   await context.close();await browser.close();browser=null;
  }
 }finally{if(browser)await browser.close();fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
