// Local browser + authenticated gateway + actual engine on pinned public fixtures.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');

const key = 'browser-test-' + 'x'.repeat(32);
const fixture = `
import sys
from unittest.mock import patch
from test_team_battle_http import TeamBattleHTTPTests, gateway
test=TeamBattleHTTPTests()
try:
    test.setUp()
    origin=f"http://127.0.0.1:{test.gateway.server_port}"
    with patch.object(gateway, "APP_ORIGIN", origin):
        print(origin, flush=True)
        sys.stdin.read()
finally:
    test.doCleanups()
`;

async function check(browser, width, enabled) {
  const gateway = spawn(process.env.PYTHON_BIN || 'python', ['-B','-c',fixture], {
    env:{...process.env, PYTHONPATH:'.:tests', PVP_API_KEY:key, AUTH0_DOMAIN:'',
      PVP_TACTICAL_TRIAL_ENABLED:enabled?'1':'0', PVP_TACTICAL_FARM_DOWN_ENABLED:enabled?'1':'0',
      PVP_TACTICAL_FARM_REPLAY_ENABLED:enabled?'1':'0'},
    stdio:['pipe','pipe','pipe'],
  });
  let log='';
  gateway.stderr.on('data', part => { log=(log+part).slice(-8000); });
  const lines=createInterface({input:gateway.stdout});
  const context=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true});
  try {
    const ready=await lines[Symbol.asyncIterator]().next();
    assert(!ready.done,log);
    const origin=ready.value;
    const page=await context.newPage(), errors=[];
    page.on('pageerror', error=>errors.push(error.message));
    if(width===320) {
      const cookie=await context.request.post(origin+'/app-api/session',{headers:{Authorization:'Bearer '+key},data:{}});
      assert.equal(cookie.status(),200);
    }
    await page.goto(origin+'/app/party');
    await page.getByRole('link',{name:'練習対戦'}).click();
    if(width===390) {
      await page.locator('#key').fill(key);
      await page.getByRole('button',{name:'接続',exact:true}).click();
    }
    await page.locator('#setup').waitFor();
    await page.locator('#practice-format').selectOption('quick');
    await page.locator('#quick-start').waitFor();
    if(!enabled) {
      assert.equal(await page.locator('#farm-down-card').count(),0);
      assert(await page.locator('#farm-observed-card').isHidden());
      return;
    }
    await page.locator('#farm-down-card summary').click();
    for(const [id,energies] of [['wigglytuff-pangoro-v1',[80,27]],['wigglytuff-scrafty-v1',[88,35]]]) {
      await page.locator('#farm-down-case').selectOption(id);
      assert(await page.locator('#farm-down-result').isHidden());
      const response=page.waitForResponse(origin+'/app-api/team-battle/farm-down-compare');
      await page.getByRole('button',{name:'2つの行動を比較する'}).click();
      assert.equal((await response).status(),200);
      await page.locator('#farm-down-result').waitFor();
      assert.match(await page.locator('#farm-down-fast').innerText(),new RegExp('残りゲージ '+energies[0]));
      assert.match(await page.locator('#farm-down-charge').innerText(),new RegExp('残りゲージ '+energies[1]));
      assert.match(await page.locator('#farm-down-summary').innerText(), /2ターン/);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    const target=width===320?'pangoro':'scrafty';
    await page.locator('#farm-down-case').selectOption('wigglytuff-'+target+'-v1');
    await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now()+1000));
    const start=page.waitForResponse(origin+'/app-api/team-battle/start');
    await page.getByRole('button',{name:'この局面から操作する（試験）'}).click();
    const started=await start;
    assert.equal(started.status(),200,await started.text());
    const session=await started.json();
    assert.equal(session.status,'battle');
    assert.equal(session.observation.opponent.active_species,target);
    assert.equal(session.mode,'fixed_farm');
    assert(session.observation.legal_actions.includes('fast'));
    assert(session.observation.legal_actions.some(x=>x.startsWith('charge_')));
    assert.equal(session.tactical_source,'synthetic_meta_snapshot');
    assert.deepEqual(Object.keys(session.observation.opponent).sort(), ['active_species','revealed','shields']);
    assert(!('seed' in session) && !('prefix' in session));
    await page.locator('#battle').waitFor();
    const card=page.locator('#farm-observed-card');
    assert(await card.isHidden());
    const first=width===320?'fast':session.observation.legal_actions.find(a=>a.startsWith('charge_'));
    const moved=page.waitForResponse(origin+'/app-api/team-battle/step');
    const control=first==='fast'?'#battle-tap':'[data-action="'+first+'"]';
    await page.locator(control).tap();
    await page.clock.runFor(500);
    const firstStep=await moved;
    assert.equal(firstStep.request().postDataJSON().action,first);
    assert.equal(firstStep.status(),200);
    const afterFirst=await firstStep.json();
    assert.equal(afterFirst.revision,1);
    const terminal=await page.evaluate(async initial=>{
      stopBattleClock();
      let state=initial;
      for(let i=0;i<400&&state.status==='battle';i++){
        const legal=state.observation.legal_actions;
        const action=['shield_yes','fast','wait'].find(choice=>legal.includes(choice))??legal[0];
        state=await api(route+'step',{battle_id:state.battle_id,revision:state.revision,action});
      }
      await perform(()=>syncState(state.battle_id));
      return state.result;
    },afterFirst);
    assert.equal(terminal.farm_review.status,'observed');
    assert.equal(terminal.farm_review.first_action,first);
    await card.waitFor();
    const actual=await card.innerText();
    assert.match(actual,/今回の操作結果.*固定局面/);
    assert.match(actual,width===320?/局面からの初手：通常技/:/局面からの初手：ゲージ技/);
    assert(await page.locator('#recall-wrap').isHidden());
    assert(await page.locator('#review-wrap').isHidden());
    assert.match(actual,/終了時の場：.*HP.*残ゲージ/);
    assert.match(actual,/KO：.*ターン目/);
    assert.match(actual,/固定シミュレーションの参考値/);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const rematch=page.waitForResponse(origin+'/app-api/team-battle/rematch');
    await page.locator('#rematch').tap();
    const replayed=await rematch;
    assert.equal(replayed.status(),200);
    const next=await replayed.json();
    assert.deepEqual(next.observation,session.observation);
    assert.equal(next.result,null);
    await page.locator('#battle').waitFor();
    assert(await card.isHidden());
    await page.locator('#close').click();
    await page.locator('#setup').waitFor();
    assert(await card.isHidden());
    assert.deepEqual(errors,[]);
  } catch(error) {
    console.error(log);
    throw error;
  } finally {
    await context.close();
    gateway.stdin.end();
    lines.close();
  }
}

async function main() {
  assert(process.env.PVP_TACTICAL_CANDIDATE_DIR, 'Supply the pinned snapshot directory for both comparisons');
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--no-sandbox']});
  try {
    for(const width of [320,390]) {
      for(const enabled of [false,true]) await check(browser,width,enabled);
      console.log(width+'px: opt-out, two native engine comparisons, playable fixed case, and fit verified');
    }
  } finally {await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
