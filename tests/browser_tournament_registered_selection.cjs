'use strict';
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {chromium}=require('playwright');
const fs=require('node:fs');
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
 const fixture=spawn('python',['-B','-c',code],{env:process.env,stdio:['ignore','pipe','pipe']});
 let browser,stderr='';
 try{
  fixture.stderr.on('data',s=>stderr+=s);
  const conf=await new Promise((resolve,reject)=>{
   let b='';fixture.stdout.on('data',x=>{b+=x;const i=b.indexOf('\n');if(i>=0)resolve(JSON.parse(b.slice(0,i)));});
   fixture.on('exit',c=>reject(Error('fixture '+c+' '+stderr)));
  });
  const gm=JSON.parse(fs.readFileSync('tests/fixtures/strategy_gamemaster.json')).pokemon.slice(0,6);
  const roster=gm.map((m,i)=>({species:m.speciesId,fast:m.fastMoves.at(-1),charged1:m.chargedMoves.at(-1),
   charged2:m.chargedMoves.length>1?m.chargedMoves[0]:null}));
  const saved={opponents:[
   {id:'r-foe',name:'登録練習相手',rosters:[{id:'r-full',slots:roster.map((r,i)=>({...r,cp:1400+i}))}]},
   {id:'r-unknown',name:'未確認相手',rosters:[{id:'r-unknown6',slots:roster.map((r,i)=>i?{...r}:{...r,fast:null})}]},
  ]};
  for(const width of [320,390]){
   browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
   const context=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   const page=await context.newPage();
   const starts=[],spectatorStarts=[],sends=[],errors=[];
   page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*',async route=>{
    const req=route.request();
    if(!req.url().startsWith(conf.url+'/'))return route.abort();
    if(req.url().endsWith('/app-api/party/start')){
     const value=req.postDataJSON();
     if(value.spectator){spectatorStarts.push(value);return route.fulfill({status:400,json:{error:'spectator CP request captured'}});}
     starts.push(value);
    }
    if(!req.url().endsWith('/app-api/tournament-analysis'))return route.continue();
    const data=req.postDataJSON();sends.push(data.operation);
    if(data.operation==='list-opponents')return route.fulfill({json:saved});
    if(data.operation==='list-series')return route.fulfill({json:{series:[],unassigned:[]}});
    throw Error('Unexpected '+data.operation);
   });
   await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
   await page.waitForSelector('#workspace:not([hidden])');
   await page.getByRole('button',{name:'切り替え・保存',exact:true}).tap();
   await page.selectOption('#saved',await page.locator('#saved option').nth(1).getAttribute('value'));
   await page.locator('#load').tap();
   await page.waitForFunction(()=>document.getElementById('partyLibraryMessage').textContent.includes('読み込みました'));
   await page.locator('#partyLibraryClose').tap();
   await page.locator('[data-tab=selection]').tap();
   const enemy=page.locator('#enemy');
   const enemyDetails=page.locator('#selection details').filter({has:enemy});
   if(!await enemyDetails.evaluate(n=>n.open))await enemyDetails.locator('summary').tap();
   const unsaved='THIS UNFINISHED MANUAL INPUT MUST STAY';
   await enemy.fill(unsaved);await enemy.blur();
   assert.equal(await enemy.inputValue(),unsaved);
   await page.locator('#tourLoad').tap();
   await page.waitForSelector('#tourOpponent option[value="r-foe"]',{state:'attached'});
   async function use(id){
    await page.locator('#tourOpponent').selectOption(id);
    await page.waitForFunction(()=>!document.getElementById('tourUseAnalysis').disabled);
    await page.locator('#tourUseAnalysis').tap();
   }
   const pick=()=>page.locator('#practicePick div.tools > button');
   const submit=page.getByRole('button',{name:'選出を確定して振り返る'});
   async function choose(){
    await page.locator('#tourPracticeRegistered').tap();
    await page.waitForSelector('#practicePick:not([hidden])');
    assert.equal(await page.locator('#practicePick > button').count(),1,'Only the explicit selection submission is the primary practice action');
    assert.equal(await page.locator('#practicePick > button').textContent(),'選出を確定して振り返る');
    for(let i=0;i<3;i++)await pick().nth(i).tap();
   }
   await use('r-unknown');
   await page.locator('#tourPracticeRegistered').tap();
   await page.waitForFunction(()=>document.getElementById('tourNotice').textContent.includes('技構成が未確定'));
   assert.equal(starts.length,0);
   await use('r-foe');await choose();
   const watchResponse=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start')&&r.request().postDataJSON().spectator===true);
   await page.getByRole('button',{name:'この6体でAI対AIを観戦',exact:true}).tap();
   assert.equal((await watchResponse).status(),400);
   await page.waitForFunction(()=>!document.getElementById('analyze').disabled);
   assert.deepEqual(spectatorStarts[0].opponents.map(r=>r.cp),[1400,1401,1402,1403,1404,1405]);
   assert.equal(starts.length,0);assert.equal(await enemy.inputValue(),unsaved);
   await page.locator('#tourClearAnalysis').tap();
   await submit.tap();
   await page.waitForFunction(()=>Array.from(document.querySelectorAll('[role=status],#status')).some(n=>n.textContent.includes('登録編成が変わりました')));
   assert.equal(starts.length,0);
   await page.locator('#tourUseAnalysis').tap();
   await choose();
   const start=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start'));
   await submit.tap();
   const response=await start;assert.equal(response.status(),200,await response.text());
   assert.equal(starts[0].mode,'select');assert.deepEqual(starts[0].opponents,roster);
   assert.deepEqual(starts[0].practice_slots,[0,1,2]);
   await page.getByRole('heading',{name:'選出の振り返り'}).waitFor({timeout:90000});
   assert.equal(await enemy.inputValue(),unsaved);
   assert.equal(await page.evaluate(()=>Boolean(tournamentInput().staticReview)),true);
   // After a new real job is accepted, changing the source before its poll
   // completes must suppress that late result and preserve the manual draft.
   await choose();
   const pending=page.waitForResponse(r=>r.url().endsWith('/app-api/party/start'));
   await submit.tap();
   assert.equal((await pending).status(),200);
   await page.locator('#tourClearAnalysis').tap();
   await page.waitForFunction(()=>document.getElementById('status').textContent.includes('以前の入力の結果は表示しません'),{},{timeout:90000});
   assert.equal(await page.getByRole('heading',{name:'選出の振り返り'}).count(),0);
   assert.equal(await enemy.inputValue(),unsaved);
   assert.equal(starts.length,2);
   assert.deepEqual(errors,[]);assert(!sends.some(x=>x.startsWith('run')||x.startsWith('save')));
   console.log('Registered six → actual existing static selection, exact moves, temporary manual draft preserved, stale source rejected, touchscreen '+width+'px: PASS');
   await context.close();await browser.close();browser=null;
  }
 }finally{if(browser)await browser.close();fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
