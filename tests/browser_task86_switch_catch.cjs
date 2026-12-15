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
async function test(browser,width,on){
 const child=spawn('python',['-B','-c',fixture],{env:{...process.env,PYTHONPATH:'.:tests',PVP_API_KEY:key,AUTH0_DOMAIN:'',PVP_TACTICAL_SWITCH_CATCH_ENABLED:on?'1':'0'}});
 let stderr=''; child.stderr.on('data',d=>{stderr=(stderr+d).slice(-5000);});
 const lines=createInterface({input:child.stdout});
 const context=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true});
 try{
  const ready=await lines[Symbol.asyncIterator]().next();
  assert(!ready.done,stderr);
  const url=ready.value;
  const api=url+'/app-api/team-battle/';
  const payload={tactical_problem:'switch-catch-v1'};
  const unauth=await context.request.post(api+'start',{data:payload});
  assert.equal(unauth.status(),401);
  const page=await context.newPage(),errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto(url+'/app/team-battle');
  await page.locator('#key').fill(key);
  await page.getByRole('button',{name:'接続',exact:true}).tap();
  await page.locator('#setup').waitFor();
  await page.locator('#practice-format').selectOption('quick');
  if(!on){
   assert.equal(await page.locator('#switch-catch-start').count(),0);
   assert.equal((await context.request.post(api+'start',{headers:{Authorization:'Bearer '+key},data:payload})).status(),404);
   assert.equal(await page.locator('#banked-charge-start').count(),1);
   return;
  }
  assert.equal((await context.request.post(api+'start',{headers:{Authorization:'Bearer '+key},data:{...payload,seed:13}})).status(),400);
  assert.equal(await page.locator('#banked-charge-start').count(),1);
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now()+1000));
  const response=async (operation,act)=>{
   const pending=page.waitForResponse(x=>x.url()===api+operation&&x.request().method()==='POST');
   await act();
   const reply=await pending;
   assert.equal(reply.status(),200,await reply.text());
   return reply.json();
  };
  const initial=await response('start',()=>page.locator('#switch-catch-start').tap());
  assert.equal(initial.exercise_id,'switch-catch-v1');
  assert.equal(initial.observation.turn,11);
  assert(!('exercise_result' in initial)&&!('seed' in initial)&&!('comparison' in initial));
  assert.deepEqual(Object.keys(initial.observation.opponent).sort(),['active_species','revealed','shields']);
  const first=await response('step',async ()=>{
   await page.locator(width===320?'#field-switch [data-action="switch_2"]':'#wait-once').tap();
   await page.clock.runFor(2200);
  });
  assert.equal(first.observation.phase,'shield');
  assert(!first.exercise_result);
  const result=await response('step',()=>page.locator('[data-action="shield_no"]').tap());
  assert.equal(result.exercise_result.actual,width===320?'caught':'lead_hit');
  assert.equal(result.exercise_result.caught.move_id,result.exercise_result.lead_hit.move_id);
  assert.equal(result.exercise_result.caught.hp_lost,52);
  assert.equal(result.exercise_result.lead_hit.hp_lost,63);
  const verdict=page.locator('#fixed-lesson-result').filter({hasText:'この固定局面の同じ攻撃'});
  await verdict.waitFor();
  if(width===320) assert((await verdict.innerText()).includes('先発のHPを残しました'));
  assert(!(await verdict.innerText()).includes('勝率'));
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const reset=await response('restart',()=>page.locator('#restart-battle').tap());
  assert.deepEqual(reset.observation,initial.observation);
  assert(!reset.exercise_result);
  assert.deepEqual(errors,[]);
 } catch(err){console.error(stderr);throw err;} finally {
  await context.close(); child.stdin.end(); lines.close();
 }
}
(async()=>{
 assert(process.env.TASK86_APPROVED_DATA_DIR);
 for(const [width,on] of [[320,false],[320,true],[390,true]]){
  // The available single-process Chromium exits when its last context closes.
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--no-sandbox']});
  try{
   await test(browser,width,on);
   console.log(width+'px '+(on?'approved gateway + native catch exercise':'disabled and authenticated rejection')+' passed');
  }finally{await browser.close();}
 }
})().catch(error=>{console.error(error);process.exitCode=1;});
