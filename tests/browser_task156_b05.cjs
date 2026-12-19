// Isolated authenticated Web gateway + native engine; no production calls.
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const {chromium}=require('playwright');
const key='browser-test-'+ 'x'.repeat(32);
const fixture=`
import json,os,sys
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
from test_team_battle_http import TeamBattleHTTPTests,gateway,web
test=TeamBattleHTTPTests()
try:
    test.setUp()
    origin=f"http://127.0.0.1:{test.gateway.server_port}"
    directory=Path(os.environ["TASK86_APPROVED_DATA_DIR"])
    gm=json.loads((directory/"gamemaster.json").read_bytes())
    species={r["speciesId"]:r for r in gm["pokemon"]}
    catalog={sid:{"fastMoves":r["fastMoves"],"chargedMoves":web.engine.charged_move_pool(r)} for sid,r in species.items()}
    with ExitStack() as p:
        p.enter_context(patch.object(gateway,"APP_ORIGIN",origin))
        p.enter_context(patch.object(web.engine,"DATA",directory))
        p.enter_context(patch.object(web.engine,"game_data",return_value=(gm,test.cpms,species)))
        p.enter_context(patch.object(web,"CATALOG",{"ready":True,"species":catalog,"presets":[]}))
        print(origin,flush=True)
        sys.stdin.read()
finally:test.doCleanups()
`;
const labels=['opponent-switch-opening-v1','opponent-switch-one-fast-v1','opponent-switch-two-fast-v1'];
async function check(browser,width,on){
 const child=spawn('python',['-B','-c',fixture],{env:{...process.env,PYTHONPATH:'.:tests',PVP_API_KEY:key,AUTH0_DOMAIN:'',
   PVP_TACTICAL_B05_ENABLED:on?'1':'0',PVP_TACTICAL_B06_ENABLED:'1'}});
 let stderr='';child.stderr.on('data',d=>{stderr=(stderr+d).slice(-4000);});
 const lines=createInterface({input:child.stdout});
 const context=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true});
 try{
  const ready=await lines[Symbol.asyncIterator]().next();assert(!ready.done,stderr);
  const url=ready.value,api=url+'/app-api/team-battle/';
  const page=await context.newPage(),errors=[];let starts=0,compares=0;
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(r.url()===api+'start')starts++;if(r.url()===api+'switch-compare')compares++;});
  await page.goto(url+'/app/team-battle');
  await page.locator('#key').fill(key);
  await page.getByRole('button',{name:'接続',exact:true}).tap();
  await page.locator('#setup').waitFor();
  await page.locator('#practice-format').selectOption('quick');
  assert.equal(starts,0);
  assert.equal(await page.locator('[data-b05-start]').count(),on?3:0);
  assert.equal(await page.locator('#b05-selected-start').count(),on?1:0);
  assert.equal(await page.locator('#b05-selected-start').isVisible(),false);
  const partyHTML=await (await page.request.get(url+'/app/party')).text();
  assert.equal(partyHTML.includes('<a data-b05-selection="1"'),on);
  assert.equal(await page.locator('#b06-compare').count(),on?1:0);
  assert.equal(compares,0);
  if(!on)return;
  const compareResponse=page.waitForResponse(r=>r.url()===api+'switch-compare');
  await page.locator('#b06-compare').tap();
  const compare=await compareResponse;
  assert.equal(compare.status(),200);
  assert.deepEqual(compare.request().postDataJSON(),{stage:labels[0]});
  await page.locator('#b06-result').filter({hasText:'完走 4 / 4 組'}).waitFor();
  assert.match(await page.locator('#b06-result').innerText(),/適切度 100.0点/);
  assert.match(await page.locator('#b06-result').innerText(),/適切度 0.0点/);
  assert.equal(compares,1);
  assert.equal(starts,0);
  await page.locator('#b06-stage').selectOption(labels[1]);
  assert.equal(await page.locator('#b06-result').textContent(),'');
  assert.equal(compares,1);
  assert.deepEqual((await page.locator('[data-b05-start]').allTextContents()).map(x=>x.trim()), ['開幕直後','通常技1回のあと','通常技2回のあと']);
  await page.clock.install();await page.clock.pauseAt(new Date(Date.now()+1000));
  let expectedRevision;
  const waitFor=async (op,action)=>{
   const next=page.waitForResponse(r=>r.url()===api+op&&r.request().method()==='POST');
   await action();
   const response=await next;
   assert.equal(response.status(),200,await response.text());
   if(op==='step'){
    const input=response.request().postDataJSON();
    assert.equal(input.action,'wait');
    assert.equal(input.revision,expectedRevision);
   }
   return response.json();
  };
  const format=await page.locator('#practice-format').inputValue();
  const quickOpponent=await page.locator('#quick-opponent').inputValue();
  for(const [i,stage] of labels.entries()){
   const state=await waitFor('start',()=>page.locator('[data-b05-start="'+stage+'"]').tap());
   assert.equal(state.exercise_id,stage);
   assert.equal(state.tactical_source,'synthetic_fixed');
   assert(state.observation.recent_events.some(e=>e.kind==='switch'&&e.actor==='opponent'&&e.turn===[1,6,11][i]));
   await page.locator('#fixed-lesson-result').filter({hasText:'仮想局面'}).waitFor();
   assert(!(await page.locator('#restart-battle').isVisible()));
   assert(!(await page.locator('#review-wrap').isVisible()));
   assert(!(await page.locator('#rematch').isVisible()));
   assert(!(await page.locator('#save-practice-position').isVisible()));
   assert.equal(state.observation.opponent.active_species,'skarmory');
   assert((await page.locator('#active-enemy').textContent()).trim());
   if(i===0){
    expectedRevision=state.revision;
    const advanced=await waitFor('step',async()=>{
     await page.locator('#wait-once').tap();
     assert.equal(await page.locator('#wait-once').getAttribute('data-queued'),'true');
     await page.clock.runFor(2300);
    });
    assert.equal(advanced.revision,state.revision+1);
   }
   await waitFor('close',()=>page.locator('#close').tap());
   await page.locator('#setup').waitFor();
   assert.equal(await page.locator('#practice-format').inputValue(),format);
   assert.equal(await page.locator('#quick-opponent').inputValue(),quickOpponent);
  }
  assert.equal(starts,3);
  assert.deepEqual(errors,[]);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  console.log(width+'px B05 passed: 3 stages and confirmed first action');
 } catch(error){console.error(stderr);throw error;} finally {
  await context.close();child.stdin.end();lines.close();
 }
}
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{for(const width of [320,390]){await check(browser,width,false);await check(browser,width,true);}}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
