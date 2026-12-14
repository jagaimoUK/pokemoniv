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

async function checkBankedCharge(page, origin, width) {
  assert.equal(await page.locator('#farm-down-card').count(),0);
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now()+1000));
  const start=page.waitForResponse(origin+'/app-api/team-battle/start');
  await page.getByRole('button',{name:'ゲージ技を残して交代（固定局面）'}).tap();
  const response=await start;
  assert.equal(response.status(),200,await response.text());
  const initial=await response.json();
  assert.equal(initial.mode,'fixed_banked_charge');
  assert(initial.observation.legal_actions.includes('charge_0'));
  assert(initial.observation.legal_actions.includes('switch_1'));
  await page.locator('#battle').waitFor();
  assert.match(await page.locator('#phase').innerText(),/交代して戻ってから/);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));

  const first=width===320?'switch_1':'charge_0';
  const firstResponse=page.waitForResponse(origin+'/app-api/team-battle/step');
  await page.locator('[data-action="'+first+'"]').tap();
  await page.clock.runFor(500);
  const moved=await firstResponse;
  assert.equal(moved.request().postDataJSON().action,first);
  assert.equal(moved.status(),200);
  const firstState=await moved.json();
  await page.waitForFunction(()=>!busy);
  const firstOwn=firstState.observation.own;
  if(first==='switch_1') {
    assert.equal(firstOwn.team[0].energy_points,36);
    assert(firstOwn.switch_timer_ms>0);
    assert(await page.locator('#field-switch [data-action="switch_0"]').isDisabled());
  } else {
    assert.equal(firstOwn.team[0].energy_points,1);
  }

  const finished=await page.evaluate(async ({state,banked})=>{
    stopBattleClock();
    const advance=async action=>{
      state=await api(route+'step',{battle_id:state.battle_id,revision:state.revision,action});
    };
    if(banked){
      for(let i=0;i<100&&!state.observation.legal_actions.includes('switch_0');i++){
        const {own,legal_actions:legal,phase}=state.observation;
        if(own.active_slot!==1||own.team[0].energy_points!==36||phase==='replace') throw Error('Unverified bank');
        await advance(['shield_yes','shield_no','fast','wait'].find(a=>legal.includes(a)));
      }
      if(state.observation.own.switch_timer_ms!==0) throw Error('Switch timer did not reopen');
      await advance('switch_0');
      if(state.observation.own.active_slot!==0||state.observation.own.team[0].energy_points!==36)
        throw Error('The lead did not return with 36 energy');
      await advance('charge_0');
    }
    if(state.observation.own.team[0].energy_points!==1||
        !state.observation.recent_events.some(e=>e.actor==='self'&&e.kind==='charged'&&e.move_id==='AQUA_TAIL'))
      throw Error('Aqua Tail did not fire');
    for(let i=0;i<400&&state.status==='battle';i++){
      const legal=state.observation.legal_actions;
      await advance(['shield_yes','fast','wait'].find(a=>legal.includes(a))??legal[0]);
    }
    await perform(()=>syncState(state.battle_id));
    return state;
  },{state:firstState,banked:first==='switch_1'});

  assert.equal(finished.status,'terminated');
  await page.locator('#end').waitFor();
  assert(await page.locator('#farm-observed-card').isHidden());
  assert(await page.locator('#recall-wrap').isHidden());
  const rematch=page.waitForResponse(origin+'/app-api/team-battle/rematch');
  await page.locator('#rematch').tap();
  const replayed=await rematch;
  assert.equal(replayed.status(),200);
  assert.deepEqual((await replayed.json()).observation,initial.observation);
  await page.locator('#close').tap();
  await page.locator('#setup').waitFor();
}

async function checkSwitchCatch(page, origin, width) {
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now()+1000));
  const response=async (op, act) => {
    const pending=page.waitForResponse(origin+'/app-api/team-battle/'+op);
    await act();
    const reply=await pending;
    assert.equal(reply.status(),200,await reply.text());
    return reply.json();
  };
  const initial=await response('start',()=>page.getByRole('button',{name:'交代受け（固定局面）'}).tap());
  const feedback=page.locator('#switch-catch-result');
  assert.equal(initial.mode,'fixed_switch_catch');
  assert(!initial.observation.opponent.revealed[0].seen_moves.includes('DRILL_PECK'));
  assert(!initial.exercise_result);
  await feedback.waitFor();
  const first=width===320?'switch_2':'wait';
  const begin=()=>response('step',async()=>{
    await page.locator(first==='wait'?'#wait-once':'#field-switch [data-action="switch_2"]').tap();
    await page.clock.runFor(500);
  });
  const prompt=await begin();
  assert.equal(prompt.observation.phase,'shield');
  assert(!prompt.exercise_result);
  const hit=await response('step',()=>page.locator('[data-action="shield_no"]').tap());
  const expected=width===320?'caught':'lead_hit';
  assert.equal(hit.exercise_result.status,expected);
  assert.equal(hit.exercise_result.hp_lost,width===320?52:63);
  await feedback.getByText(width===320?/交代受け成功.*52減りました/:/先発で受けました.*63減りました/).waitFor();
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.waitForFunction(()=>!busy);
  await page.evaluate(async state=>{
    stopBattleClock();
    const evaluated=state.exercise_result;
    for(let i=0;i<400&&state.status==='battle';i++){
      const legal=state.observation.legal_actions;
      const action=['shield_yes','fast','wait'].find(choice=>legal.includes(choice))??legal[0];
      state=await api(route+'step',{battle_id:state.battle_id,revision:state.revision,action});
    }
    if(state.status!=='terminated'||state.exercise_result?.status!==evaluated.status)
      throw Error('The completed battle did not retain the verified decision');
    await perform(()=>syncState(state.battle_id));
  },hit);
  const again=await response('rematch',()=>page.locator('#rematch').tap());
  assert.deepEqual(again.observation,initial.observation);
  assert(!again.exercise_result);
  await feedback.getByText(/控えに交代して受けて/).waitFor();
  const againPrompt=await begin();
  assert.equal(againPrompt.observation.phase,'shield');
  await response('close',()=>page.locator('#close').tap());
  await page.locator('#setup').waitFor();
  assert(await feedback.isHidden());
}

async function checkSwitchWindow(page, origin, width) {
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now()+1000));
  const request=async (op, trigger)=>{
    const pending=page.waitForResponse(origin+'/app-api/team-battle/'+op);
    await trigger();
    const response=await pending;
    assert.equal(response.status(),200,await response.text());
    return response.json();
  };
  const initial=await request('start',()=>page.getByRole('button',{name:'交代時計と通常技（固定局面）'}).tap());
  const panel=page.locator('#switch-window-result');
  await panel.waitFor();
  const selector='#field-switch [data-action="switch_0"]';
  assert(await page.locator(selector).isDisabled());
  assert.equal(initial.mode,'fixed_switch_window');
  const press=(selector)=>request('step',async()=>{
    if(selector) await page.locator(selector).tap();
    await page.clock.runFor(500);
  });
  const wait=width===320;
  const before=await press(wait?'#wait-once':'#battle-tap');
  assert.equal(before.observation.own.switch_timer_ms,500);
  assert(!before.exercise_result);
  await page.waitForFunction(()=>!busy);
  assert.equal(await page.locator(selector).isDisabled(),!wait);
  const after=await press(wait?selector:null);
  assert.deepEqual(after.exercise_result,{status:wait?'switched':'fast_delay'});
  assert.equal(after.observation.own.switch_timer_ms,wait?45000:0);
  await panel.getByText(wait?/待機したあと、交代できました/:/通常技の動作中で交代できませんでした/).waitFor();
  if(!wait) assert(await page.locator(selector).isDisabled());
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await request('close',()=>page.locator('#close').tap());
  await page.locator('#setup').waitFor();
  assert(await panel.isHidden());
}

async function checkFixedLessons(page, origin, width) {
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now()+1000));
  const request=async (op, trigger)=>{
    const pending=page.waitForResponse(origin+'/app-api/team-battle/'+op);
    await trigger();
    const response=await pending;
    assert.equal(response.status(),200,await response.text());
    return response.json();
  };
  const tap=(selector,turn=false)=>request('step',async()=>{
    await page.locator(selector).tap();
    if(turn) await page.clock.runFor(500);
  });
  const menu=page.locator('#fixed-lesson-select');
  const start=page.getByRole('button',{name:'固定局面を始める'});
  const cases=[
    ['shield-choice-v1',11,width===320?'shield_yes':'shield_no'],
    ['charge-timing-v1',115,width===320?'charge_0':'fast'],
    ['comeback-v1',117,width===320?'wait':'fast'],
    ['hold-lead-v1',87,width===320?'switch_0':'switch_2'],
    ['faint-replacement-v1',23,width===320?'wait':'switch_1'],
  ];
  for(const [id,turn,action] of cases){
    await menu.selectOption(id);
    const initial=await request('start',()=>start.tap());
    assert.equal(initial.exercise_id,id);
    assert.equal(initial.observation.turn,turn);
    assert(initial.observation.legal_actions.includes(action));
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const selector={wait:'#wait-once',fast:'#battle-tap'}[action]??
      '[data-action="'+action+'"]';
    let after=await tap(selector,initial.observation.phase==='turn');
    assert.equal(after.revision,initial.revision+1);
    if(id==='shield-choice-v1'){
      assert.equal(after.exercise_result.actual,width===320?'used':'saved');
      assert.equal(after.exercise_result.used.hp_lost,1);
      assert.equal(after.exercise_result.saved.hp_lost,63);
      await page.locator('#fixed-lesson-result').getByText(/HP −1・盾 −1.*HP −63/).waitFor();
      await page.waitForFunction(()=>!busy);
      await page.evaluate(async state=>{
        stopBattleClock();
        for(let i=0;i<400&&state.status==='battle';i++){
          const legal=state.observation.legal_actions;
          const action=['shield_yes','fast','wait'].find(choice=>legal.includes(choice))??legal[0];
          state=await api(route+'step',{battle_id:state.battle_id,revision:state.revision,action});
        }
        if(state.status!=='terminated') throw Error('No KO result for the shield lesson');
        await perform(()=>syncState(state.battle_id));
      },after);
      const replay=await request('rematch',()=>page.locator('#rematch').tap());
      assert.deepEqual(replay.observation,initial.observation);
      assert(!replay.exercise_result);
    }
    if(id==='faint-replacement-v1'){
      assert.equal(after.observation.phase,'shield');
      after=await tap('[data-action="shield_no"]');
      assert.equal(after.observation.phase,width===320?'replace':'turn');
      if(width===320){
        const revived=await tap('#field-switch [data-action="switch_1"]');
        assert.equal(revived.observation.own.switch_timer_ms,0);
        assert(revived.observation.recent_events.some(e=>e.kind==='switch'&&e.actor==='self'&&e.forced===true));
      } else {
        assert(after.observation.own.switch_timer_ms>0);
      }
    }
    await request('close',()=>page.locator('#close').tap());
    await page.locator('#setup').waitFor();
    assert(await page.locator('#fixed-lesson-result').isHidden());
  }
}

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
  await page.getByText('保存済みの対戦局面',{exact:true}).tap();
  const rows=await request('history',()=>page.getByRole('button',{name:'自分の記録を表示'}).tap());
  assert.deepEqual(rows.items.map(row=>row.battle_id).sort(),[saved.saved.battle_id,'manual-mine','sim:missing-events'].sort());
  const list=page.locator('#history-select');
  const play=page.getByRole('button',{name:'局面を再現する'});
  const favorite=page.getByRole('button',{name:'お気に入り'});
  const progress=page.locator('#history-results');
  await list.selectOption('legacy:manual-mine');
  assert(await favorite.isHidden());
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
  await progress.getByText('練習実績 0勝 0敗 0分',{exact:true}).waitFor();
  assert.deepEqual(await request('history',()=>favorite.tap()),{favorite:true});
  await page.getByRole('button',{name:'お気に入り',pressed:true}).waitFor();
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const accepted=await request('history',()=>play.tap());
  assert.equal(accepted.status,'verified_native_exact');
  assert.equal(accepted.session.mode,'saved_tactical_replay');
  assert.deepEqual(accepted.session.observation,start.observation);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const acted=await request('step',()=>page.locator('[data-action="shield_no"]').tap());
  assert.equal(acted.revision,1);
  const outcome=await page.evaluate(async state=>{
    stopBattleClock();
    for(let i=0;i<400&&state.status==='battle';i++){
      const choices=state.observation.legal_actions;
      const action=['shield_yes','fast','wait'].find(choice=>choices.includes(choice))??choices[0];
      state=await api(route+'step',{battle_id:state.battle_id,revision:state.revision,action});
    }
    if(state.status!=='terminated') throw Error('Saved replay did not reach a KO result');
    await perform(()=>syncState(state.battle_id));
    return state.result.outcome;
  },acted);
  await page.locator('#practice-save').getByText('練習実績に記録しました。',{exact:true}).waitFor();
  const rematch=await request('rematch',()=>page.locator('#rematch').tap());
  assert.deepEqual(rematch.observation,start.observation);
  await request('close',()=>page.locator('#close').tap());
  await page.locator('#setup').waitFor();
  await progress.getByText('練習実績 '+Number(outcome==='self_ko_win')+'勝 '
    +Number(outcome==='opponent_ko_win')+'敗 '+Number(outcome==='simultaneous_ko')+'分',{exact:true}).waitFor();
  await page.getByRole('button',{name:'お気に入り',pressed:true}).waitFor();
  assert.deepEqual(await request('history',()=>favorite.tap()),{favorite:false});
  await page.getByRole('button',{name:'お気に入り',pressed:false}).waitFor();
}

async function check(browser, width, variant) {
  const enabled=variant==='farm';
  const banked=variant==='banked';
  const catchEnabled=variant==='catch';
  const windowEnabled=variant==='window';
  const lessonsEnabled=variant==='lessons';
  const historyMode=variant==='history';
  const generatedEnabled=variant==='generated'||historyMode;
  const gateway = spawn(process.env.PYTHON_BIN || 'python', ['-B','-c',fixture], {
    env:{...process.env, PYTHONPATH:'.:tests', PVP_API_KEY:key, AUTH0_DOMAIN:'',
      PVP_TACTICAL_TRIAL_ENABLED:variant==='off'?'0':'1', PVP_TACTICAL_FARM_DOWN_ENABLED:enabled?'1':'0',
      PVP_TACTICAL_FARM_REPLAY_ENABLED:enabled?'1':'0', PVP_TACTICAL_BANKED_CHARGE_ENABLED:banked?'1':'0',
      PVP_TACTICAL_SWITCH_CATCH_ENABLED:catchEnabled?'1':'0',
      PVP_TACTICAL_SWITCH_WINDOW_ENABLED:windowEnabled?'1':'0',
      PVP_TACTICAL_FIXED_LESSONS_ENABLED:lessonsEnabled||generatedEnabled?'1':'0',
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
    if(generatedEnabled){
      await checkGeneratedShield(page,origin,width,historyMode);
      assert.deepEqual(errors,[]);
      return;
    }
    if(lessonsEnabled){
      await checkFixedLessons(page,origin,width);
      assert.deepEqual(errors,[]);
      return;
    }
    assert.equal(await page.locator('#fixed-lesson-menu').count(),0);
    if(windowEnabled){
      await checkSwitchWindow(page,origin,width);
      assert.deepEqual(errors,[]);
      return;
    }
    assert.equal(await page.locator('#switch-window-start').count(),0);
    if(catchEnabled){
      await checkSwitchCatch(page,origin,width);
      assert.deepEqual(errors,[]);
      return;
    }
    assert.equal(await page.locator('#switch-catch-start').count(),0);
    if(banked){
      await checkBankedCharge(page,origin,width);
      assert.deepEqual(errors,[]);
      return;
    }
    assert.equal(await page.locator('#banked-charge-start').count(),0);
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
  const options=['banked','catch','window','lessons'];
  const only=options.find(name=>process.argv.includes('--'+name+'-only'));
  const generatedOnly=process.argv.includes('--generated-only');
  const historyOnly=process.argv.includes('--history-only');
  const variants=historyOnly?['history']:generatedOnly?['generated']:only?[only]:
    process.argv.includes('--without-pinned')?['off',...options]:['off','farm',...options];
  if(generatedOnly||historyOnly) assert(process.env.TASK86_APPROVED_DATA_DIR,'Supply the approved local GameMaster');
  if(variants.includes('farm'))
    assert(process.env.PVP_TACTICAL_CANDIDATE_DIR, 'Supply the pinned snapshot directory for both comparisons');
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
