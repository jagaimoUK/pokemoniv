// Local browser + authenticated gateway + actual engine on pinned public fixtures.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');

const key = 'browser-test-' + 'x'.repeat(32);
const fixture = `
import json
import os
from pathlib import Path
import sqlite3
import sys
from pvpoke_tactical_history import HistoryStore, engine_revision
from contextlib import ExitStack
from unittest.mock import patch
from test_team_battle_http import TeamBattleHTTPTests, gateway, web
test=TeamBattleHTTPTests()
try:
    test.setUp()
    origin=f"http://127.0.0.1:{test.gateway.server_port}"
    with ExitStack() as overrides:
        overrides.enter_context(patch.object(gateway, "APP_ORIGIN", origin))
        if os.environ.get("TASK86_GENERATED_BROWSER_DATA"):
            directory = Path(os.environ["TASK86_GENERATED_BROWSER_DATA"])
            gm = json.loads((directory / "gamemaster.json").read_bytes())
            species = {row["speciesId"]:row for row in gm["pokemon"]}
            catalog = {sid: {"fastMoves": row["fastMoves"], "chargedMoves": web.engine.charged_move_pool(row)}
                       for sid, row in species.items()}
            overrides.enter_context(patch.object(web.engine, "DATA", directory))
            overrides.enter_context(patch.object(web.engine, "game_data", return_value=(gm, test.cpms, species)))
            overrides.enter_context(patch.object(web, "CATALOG", {"ready": True, "species": catalog, "presets": []}))
            overrides.enter_context(patch.object(web.team_battle.secrets, "randbits", return_value=153))
        if os.environ.get("TASK86_HISTORY_BROWSER") == "1":
            root = test.work / "pvpoke_archives"
            root.mkdir()
            overrides.enter_context(patch.dict(os.environ, {"PVP_ARCHIVE_DIR": str(test.work)}))
            with sqlite3.connect(root / "match_records.sqlite3") as legacy:
                legacy.execute("""CREATE TABLE match_records_v1 (
                    owner TEXT, battle_id TEXT, record_json TEXT, PRIMARY KEY(owner,battle_id))""")
                legacy.execute("INSERT INTO match_records_v1 VALUES (?, ?, ?)", ("instance","manual-mine","{}"))
                legacy.execute("INSERT INTO match_records_v1 VALUES (?, ?, ?)", ("oauth:"+"a"*64,"manual-other","{}"))
            saved = {"schema": "tactical-native-checkpoint-v1", "battle_id": "sim:missing-events",
                     "engine_revision": engine_revision(), "elapsed_ms": 0, "player_actions": [], "history": {}}
            HistoryStore(root).save_native("instance", json.dumps(saved).encode())

        print(origin, flush=True)
        sys.stdin.read()
finally:
    test.doCleanups()
`;

async function checkGeneratedShield(page, origin, width, historyMode=false) {
  const fillSlots=async (parent, members)=>{
    for(const [i,[species,fast,first,second]] of members.entries()){
      const row=page.locator(parent+' .builder-slot').nth(i);
      const input=row.locator('.slot-species');
      await input.fill(species);
      await input.dispatchEvent('change');
      await row.locator('.slot-fast').selectOption(fast);
      await row.locator('.slot-c1').selectOption(first);
      await row.locator('.slot-c2').selectOption(second);
    }
  };
  await page.locator('#generated-shield-panel summary').tap();
  await fillSlots('#quick-own-slots',[
    ['quagsire','MUD_SHOT','AQUA_TAIL','STONE_EDGE'],
    ['clodsire','POISON_STING','STONE_EDGE','EARTHQUAKE'],
    ['azumarill','BUBBLE','ICE_BEAM','PLAY_ROUGH'],
  ]);
  await page.locator('#quick-opponent').selectOption('custom');
  const fearow=['fearow','PECK','DRILL_PECK','DRILL_RUN'];
  const skarmory=['skarmory','STEEL_WING','SKY_ATTACK','BRAVE_BIRD'];
  await fillSlots('#quick-cpu-slots',[
    ...(width===320?[fearow,skarmory]:[skarmory,fearow]),
    ['wigglytuff','CHARM','ICY_WIND','SWIFT'],
  ]);
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now()+1000));
  const open=page.waitForResponse(origin+'/app-api/team-battle/start');
  await page.getByRole('button',{name:'指定した編成で盾の局面を作る'}).tap();
  const initial=await open;
  assert.equal(initial.status(),200,await initial.text());
  const start=await initial.json();
  assert.equal(start.mode,'generated_shield');
  assert.equal(start.observation.phase,'shield');
  assert.equal(start.observation.opponent.active_species,width===320?'fearow':'skarmory');
  assert.equal(start.tactical_data.source_commit,'551be0ea72262a7902443c76a31bfe6677c71525');
  assert.deepEqual(Object.keys(start.observation.opponent).sort(),['active_species','revealed','shields']);
  assert(!('seed' in start) && !('exercise_result' in start));
  if(historyMode) return checkSavedHistory(page,origin,start);
  const decision=page.waitForResponse(origin+'/app-api/team-battle/step');
  await page.locator('[data-action="'+(width===320?'shield_yes':'shield_no')+'"]').tap();
  const after=await (await decision).json();
  assert.equal(after.exercise_result.status,'shield_compared');
  assert.equal(after.exercise_result.actual,width===320?'used':'saved');
  assert(after.exercise_result.used.hp_lost<after.exercise_result.saved.hp_lost);
  await page.locator('#fixed-lesson-result').getByText(/同じ攻撃/).waitFor();
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.evaluate(async state=>{
    stopBattleClock();
    for(let i=0;i<400&&state.status==='battle';i++){
      const legal=state.observation.legal_actions;
      const action=['shield_yes','fast','wait'].find(choice=>legal.includes(choice))??legal[0];
      state=await api(route+'step',{battle_id:state.battle_id,revision:state.revision,action});
    }
    if(state.status!=='terminated') throw Error('Generated match did not reach a KO result');
    await perform(()=>syncState(state.battle_id));
  },after);
  const rematch=page.waitForResponse(origin+'/app-api/team-battle/rematch');
  await page.locator('#rematch').tap();
  const rematchResponse=await rematch;
  assert.equal(rematchResponse.status(),200,await rematchResponse.text());
  const again=await rematchResponse.json();
  assert.deepEqual(again.observation,start.observation);
  assert(!again.exercise_result);
  await page.locator('#close').tap();
  await page.locator('#setup').waitFor();
}

async function checkSavedHistory(page, origin, start) {
  const request=async (route, trigger)=>{
    const pending=page.waitForResponse(origin+'/app-api/team-battle/'+route);
    await trigger();
    const result=await pending;
    assert.equal(result.status(),200,await result.text());
    return result.json();
  };
  const saved=await request('history',()=>page.getByRole('button',{name:'この局面を保存'}).tap());
  await request('close',()=>page.locator('#close').tap());
  await page.locator('#setup').waitFor();
  await page.reload();
  await page.locator('#key').fill(key);
  await page.getByRole('button',{name:'接続',exact:true}).click();
  await page.locator('#practice-format').selectOption('quick');
  await page.getByText('保存済みの対戦局面',{exact:true}).tap();
  const rows=await request('history',()=>page.getByRole('button',{name:'自分の記録を表示'}).tap());
  assert.deepEqual(rows.items.map(row=>row.battle_id).sort(),[saved.saved.battle_id,'manual-mine','sim:missing-events'].sort());
  const list=page.locator('#history-select');
  const play=page.getByRole('button',{name:'局面を再現する'});
  await list.selectOption('legacy:manual-mine');
  const refused=await request('history',()=>play.tap());
  assert.equal(refused.status,'not_native_source');
  assert(!refused.session);
  await page.locator('#history-status').getByText(/手入力の記録からは/).waitFor();
  assert(await page.locator('#battle').isHidden());
  await list.selectOption('native:sim:missing-events');
  const missing=await request('history',()=>play.tap());
  assert.equal(missing.status,'missing_data');
  assert(!missing.session);
  await page.locator('#history-status').getByText(/連続したイベント/).waitFor();
  assert(await page.locator('#battle').isHidden());
  await list.selectOption('native:'+saved.saved.battle_id);
  const star=page.locator('#history-favorite');
  await request('history',()=>star.tap());
  await page.waitForFunction(()=>document.querySelector('#history-favorite').getAttribute('aria-pressed')==='true');
  const accepted=await request('history',()=>play.tap());
  assert.equal(accepted.status,'verified_native_exact');
  assert.equal(accepted.session.mode,'saved_tactical_replay');
  assert.deepEqual(accepted.session.observation,start.observation);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const counts={wins:0,losses:0,draws:0};
  let revision=accepted.session.revision;
  for(let round=0;round<2;round++){
    const acted=await request('step',()=>page.locator('[data-action="shield_no"]').tap());
    assert.equal(acted.revision,revision+1);
    await page.evaluate(async state=>{
      stopBattleClock();
      for(let i=0;i<400&&state.status==='battle';i++){
        const choices=state.observation.legal_actions;
        const action=['shield_yes','fast','wait'].find(choice=>choices.includes(choice))??choices[0];
        state=await api(route+'step',{battle_id:state.battle_id,revision:state.revision,action});
      }
      if(state.status!=='terminated') throw Error('Saved replay did not reach a KO result');
      await perform(()=>syncState(state.battle_id));
    },acted);
    const ended=await page.evaluate(()=>({outcome:current.result.outcome,save:current.practice_save}));
    assert.equal(ended.save,'saved');
    const counter={self_ko_win:'wins',opponent_ko_win:'losses',simultaneous_ko:'draws'}[ended.outcome];
    assert.ok(counter);
    counts[counter]++;
    if(round===1)break;
    const rematch=await request('rematch',()=>page.locator('#rematch').tap());
    assert.deepEqual(rematch.observation,start.observation);
    revision=rematch.revision;
    assert(!rematch.practice_save);
  }
  await request('close',()=>page.locator('#close').tap());
  await page.locator('#setup').waitFor();
  const updated=await request('history',()=>page.locator('#history-load').tap());
  const record=updated.items.find(row=>row.battle_id===saved.saved.battle_id);
  assert.deepEqual(record.results,counts);
  assert.equal(record.favorite,true);
  await list.selectOption('native:'+saved.saved.battle_id);
  assert.match(await list.locator('option:checked').innerText(),/^★/);
  const totals=(await page.locator('#history-position-results').innerText()).match(/\d+/g);
  assert.deepEqual(totals.map(Number),[counts.wins,counts.losses,counts.draws]);
}

async function check(browser, width, variant) {
  const historyMode=variant==='history';
  const generatedEnabled=variant!=='off';
  const config={...process.env};
  if(variant==='interactive'){
    delete config.PVP_TACTICAL_TRIAL_ENABLED;
    delete config.PVP_TACTICAL_FIXED_LESSONS_ENABLED;
  }else{
    config.PVP_TACTICAL_TRIAL_ENABLED=generatedEnabled?'1':'0';
    config.PVP_TACTICAL_FIXED_LESSONS_ENABLED=generatedEnabled?'1':'0';
  }
  const gateway = spawn(process.env.PYTHON_BIN || 'python', ['-B','-c',fixture], {
    env:{...config, PYTHONPATH:['.','tests'].join(require('node:path').delimiter), PVP_API_KEY:key, AUTH0_DOMAIN:'',
      TASK86_GENERATED_BROWSER_DATA:generatedEnabled?process.env.TASK86_APPROVED_DATA_DIR:'',
      TASK86_HISTORY_BROWSER:historyMode?'1':'0'},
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
    if(width===320&&!historyMode) {
      const cookie=await context.request.post(origin+'/app-api/session',{headers:{Authorization:'Bearer '+key},data:{}});
      assert.equal(cookie.status(),200);
    }
    await page.goto(origin+'/app/party');
    await page.getByRole('link',{name:'練習対戦'}).click();
    if(width===390||historyMode) {
      await page.locator('#key').fill(key);
      await page.getByRole('button',{name:'接続',exact:true}).click();
    }
    await page.locator('#setup').waitFor();
    await page.locator('#practice-format').selectOption('quick');
    await page.locator('#quick-start').waitFor();
    if(variant==='interactive') assert(await page.locator('#practice-history').isHidden());
    if(generatedEnabled){
      await checkGeneratedShield(page,origin,width,historyMode);
      assert.deepEqual(errors,[]);
      return;
    }
    assert.equal(await page.locator('#generated-shield-start').count(),0);
    assert(await page.locator('#practice-history').isHidden());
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
  assert(process.env.TASK86_APPROVED_DATA_DIR,'Supply the approved local GameMaster');
  const variants=['off','interactive','history'];
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--no-sandbox']});
  try {
    for(const width of [320,390]) {
      for(const variant of variants) {
        await check(browser,width,variant);
        console.log(width+'px: '+variant+' passed');
      }
    }
  } finally {await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
