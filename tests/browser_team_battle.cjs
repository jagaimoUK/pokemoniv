// Play the saved-party flow through the real gateway and native worker.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');

const key = 'browser-test-' + 'x'.repeat(32);
const fixture = String.raw`
import os, sys
from contextlib import ExitStack
from unittest.mock import patch
from test_team_battle_http import TeamBattleHTTPTests, gateway, battle, candidate, candidate_test_files

test = TeamBattleHTTPTests()
try:
    test.setUp()
    opponent = test.store.save_party({"name": "Opponent", "members": test.enemy})
    origin = f"http://127.0.0.1:{test.gateway.server_port}"
    ranks = {row["species"]: 95 - i for i, row in enumerate(test.rows)}
    for row in test.rows:
        test.catalog[row["species"]]["default_moves"] = {k: row[k] for k in battle.MOVE_FIELDS}
    import pvpoke_web as web
    web.CATALOG["moves"] = {row["moveId"]: row for row in test.gm["moves"]}
    with ExitStack() as stack:
        stack.enter_context(patch.object(gateway, "APP_ORIGIN", origin))
        stack.enter_context(patch.object(battle, "load_gl_import_rankings", return_value=(ranks, {})))
        if os.getenv("TACTICAL_BROWSER_SUITE") == "generated":
            snapshot = {"retrieved": "2026-10-27", "upstream_commit": "a" * 40,
                        "items": [{"id": "pvpoke:great", "cp": 1500, "source": "pvpoke",
                                   "csv": "\n".join(",".join(row[k] for k in ("species", "fast", "charged1", "charged2"))
                                                     for row in test.rows[3:])}]}
            stack.enter_context(patch.object(battle.meta_presets, "bundled", return_value=snapshot))
        if os.getenv("TACTICAL_BROWSER_SUITE") == "candidate":
            directory = test.work / "candidate"
            pins = candidate_test_files(directory, test.gm, test.rows[3:])
            stack.enter_context(patch.dict(os.environ, {candidate.SERVER_SNAPSHOT_DIRECTORY: str(directory)}))
            stack.enter_context(patch.object(candidate, "PINS", pins))
        print(origin, test.party["id"], opponent["id"], flush=True)
        sys.stdin.read()
finally:
    test.doCleanups()
`;

async function checkWidth(browser, origin, party, opponent, width, suite) {
  const context = await browser.newContext({viewport: {width, height: 844}, isMobile: true, hasTouch: true,
    reducedMotion: width===320?'reduce':'no-preference'});
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => {
    const animate=Element.prototype.animate;
    window.fighterMotion=[];
    window.hitAudio=0;
    window.attackAudioContexts=[];
    const Audio=window.AudioContext;
    window.AudioContext=class extends Audio {
      constructor(){super();window.attackAudioContexts.push(this);}
    };
    const start=OscillatorNode.prototype.start;
    OscillatorNode.prototype.start=function(...args){window.hitAudio++;return start.apply(this,args);};
    Element.prototype.animate=function(...args){
      if(this.classList.contains('fighter-body')){
        const {motionKind,motionRevision}=this.parentElement.dataset;
        window.fighterMotion.push([this.parentElement.id,motionKind,Number(motionRevision)]);
      }
      return animate.apply(this,args);
    };
  });
  const prefix = '/app-api/team-battle/';
  const viewportFits = async () => assert(await page.evaluate(
    () => document.documentElement.scrollWidth <= innerWidth));
  const clickAndRead = async (selector, operation) => {
    const [response] = await Promise.all([
      page.waitForResponse(origin + prefix + operation),
      page.locator(selector).click(),
    ]);
    assert.equal(response.status(), 200);
    return response.json();
  };

  try {
    if (width === 320) {
      const cookie = await context.request.post(origin + '/app-api/session', {
        headers: {Authorization: 'Bearer ' + key}, data: {},
      });
      assert.equal(cookie.status(), 200);
    }
    await page.goto(origin + '/app/party');
    await page.getByRole('link', {name: '練習対戦'}).click();
    if (width === 390) {
      await page.locator('#key').fill(key);
      await page.getByRole('button', {name: '接続', exact: true}).click();
    }
    await page.locator('#setup').waitFor({state: 'visible'});
    if (suite==='tactical') {
      const tactical=await clickAndRead('#tactical-trial-start','start');
      assert.equal(tactical.tactical_practice,true);
      assert.equal(tactical.observation.turn,19);
      assert(tactical.observation.legal_actions.includes('switch_1'));
      assert.equal(tactical.observation.opponent.revealed.length,1);
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      await viewportFits();
      const fastTrial=await clickAndRead('#tactical-fast-finish','start');
      assert.equal(fastTrial.observation.turn,78);
      assert(fastTrial.observation.legal_actions.includes('charge_0'));
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state: 'visible'});
      const shieldTrial=await clickAndRead('#tactical-shield-choice','start');
      assert.equal(shieldTrial.observation.phase,'shield');
      assert.equal(shieldTrial.observation.turn,11);
      await page.locator('[data-action=shield_yes]').waitFor({state:'visible'});
      await page.locator('[data-action=shield_no]').waitFor({state:'visible'});
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      const catchTrial=await clickAndRead('#tactical-switch-catch','start');
      assert.equal(catchTrial.observation.phase,'turn');
      assert.equal(catchTrial.observation.turn,11);
      assert(catchTrial.observation.legal_actions.includes('switch_2'));
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      const bankTrial=await clickAndRead('#tactical-banked-charge','start');
      assert.equal(bankTrial.observation.turn,9);
      assert(bankTrial.observation.legal_actions.includes('charge_0'));
      assert(bankTrial.observation.legal_actions.includes('switch_1'));
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      const clockTrial=await clickAndRead('#tactical-switch-window','start');
      assert.equal(clockTrial.observation.turn,40);
      assert.equal(clockTrial.observation.own.switch_timer_ms,1000);
      assert(!clockTrial.observation.legal_actions.includes('switch_0'));
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      const faintTrial=await clickAndRead('#tactical-faint-replacement','start');
      assert.equal(faintTrial.observation.turn,23);
      assert.equal(faintTrial.observation.own.team[0].hp,41);
      assert(faintTrial.observation.legal_actions.includes('switch_1'));
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      const comebackTrial=await clickAndRead('#tactical-comeback','start');
      assert.equal(comebackTrial.observation.turn,117);
      assert.deepEqual(comebackTrial.observation.legal_actions,['wait','fast']);
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      const leadTrial=await clickAndRead('#tactical-hold-lead','start');
      assert.equal(leadTrial.observation.turn,87);
      assert(leadTrial.observation.legal_actions.includes('switch_0'));
      assert(leadTrial.observation.legal_actions.includes('switch_2'));
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      const timingTrial=await clickAndRead('#tactical-charge-timing','start');
      assert.equal(timingTrial.observation.turn,115);
      assert(timingTrial.observation.legal_actions.includes('charge_0'));
      assert(timingTrial.observation.legal_actions.includes('fast'));
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      await page.clock.install();
      await page.clock.pauseAt(new Date(Date.now()+120000));
      const blind=await clickAndRead('#tactical-random','start');
      assert.equal(blind.masked_tactical,true);
      assert(blind.observation.legal_actions.length >= 2);
      assert.equal(blind.problem_id,undefined);
      assert.equal(blind.seed,undefined);
      await page.locator('#battle').waitFor({state:'visible'});
      assert(await page.locator('#hint-open').isHidden());
      await viewportFits();
      assert(await page.locator('#tactical-answer-open').isHidden());
      const terminal=await page.evaluate(async(initial)=>{
        let state=initial;
        const checkpoints={};
        for(let i=0;i<380&&state.status==='battle';i++){
          const legal=state.observation.legal_actions;
          if(legal.length>=2) checkpoints[i]=state.observation;
          const action=['shield_yes','charge_0','charge_1','fast'].find(a=>legal.includes(a))??legal[0];
          state=await api(route+'step',{battle_id:state.battle_id,revision:state.revision,action});
        }
        await perform(()=>syncState(state.battle_id));
        return {status:state.status,revision:state.revision,checkpoints};
      },blind);
      assert(['terminated','truncated'].includes(terminal.status));
      await page.locator('#tactical-answer-open').waitFor({state:'visible'});
      await page.evaluate(()=>{
        const output=document.getElementById('scenario-output');
        document.getElementById('review-wrap').hidden=false;
        const loss={outcome:'opponent_ko_win',hp_percent:0,shields:0};
        const win={outcome:'self_ko_win',hp_percent:17,shields:1};
        renderScenarioReport({status:'budget_exhausted',tactical_opening:true,
          decision:{turn:19,phase:'turn',played:{action:'wait'}},actual:loss,patterns:[
          {id:'current_cpu',evaluated:2,attempted:2,timed_out:0,
            first_choices:[{choice:{action:'switch_1',target:'clodsire'},result:win},
                           {choice:{action:'wait'},result:loss}]},
          {id:'shield_conserving',evaluated:1,attempted:2,timed_out:1,not_evaluated:1,
            first_choices:[{choice:{action:'switch_1',target:'clodsire'},result:win}]}
        ]},output);
      });
      const review=page.locator('#scenario-output');
      const models=review.locator('.scenario-card');
      assert.equal(await models.count(),2);
      assert((await models.nth(0).textContent()).includes('今のCPU'));
      assert((await models.nth(1).textContent()).includes('相手が盾を温存'));
      const choice=models.nth(0).locator('[data-picked=true]');
      assert((await choice.textContent()).includes('選んだ手：待つ敗北'));
      const alternate=models.nth(0).locator('[data-picked=false]');
      assert.equal(await alternate.locator('meter').evaluate(m=>m.value),17);
      assert((await alternate.textContent()).includes('残りシールド：1'));
      const unknown=models.nth(1).locator('[data-picked=true]');
      assert((await unknown.textContent()).includes('決着まで確認できた結果なし'));
      assert(!(await unknown.textContent()).includes('敗北'));
      assert((await models.nth(1).textContent()).includes('時間切れ 1 · 未確認 1'));
      assert((await review.textContent()).includes('勝率ではありません'));
      await viewportFits();
      await page.evaluate(()=>document.getElementById('scenario-output').replaceChildren());
      assert(await page.locator('#tactical-answer').isHidden());
      const answer=await clickAndRead('#tactical-answer-open','tactical-lesson');
      await page.locator('#tactical-answer').waitFor({state:'visible'});
      assert((await page.locator('#tactical-answer').textContent()).includes(answer.ja.title));
      await page.locator('#tactical-answer-open').click();
      await page.locator('#tactical-answer').waitFor({state:'hidden'});
      await page.locator('#tactical-answer-open').click();
      await page.locator('#tactical-answer').waitFor({state:'visible'});
      const decisions=await clickAndRead('#tactical-load-points','tactical-points');
      const later=decisions.points.find(p=>p.decision>0);
      assert(later);
      await page.locator('#tactical-point').selectOption(String(later.decision));
      const pointPreview=page.locator('#tactical-point-preview');
      await pointPreview.waitFor({state:'visible'});
      const own=terminal.checkpoints[later.decision].own;
      const active=own.team[own.active_slot];
      assert.equal(await page.locator('#point-hp').textContent(),active.hp+'/'+active.max_hp);
      assert.equal(await page.locator('#point-hp-bar').evaluate(m=>m.value),active.hp);
      const timeline=page.locator('#tactical-timeline');
      assert(await timeline.isVisible());
      const selected=timeline.locator('button[aria-pressed=true]');
      assert.equal(await selected.getAttribute('data-decision'),String(later.decision));
      assert.equal(await selected.locator('meter').first().evaluate(m=>m.value),active.hp);
      const neighbor=timeline.locator('button[aria-pressed=false]').first();
      assert(await neighbor.isVisible());
      const neighborId=await neighbor.getAttribute('data-decision');
      await neighbor.click();
      assert.equal(await page.locator('#tactical-point').inputValue(),neighborId);
      await page.locator('#tactical-point').selectOption(String(later.decision));
      assert.equal(await page.locator('#point-energy-bar').evaluate(m=>m.value),active.energy_points);
      assert.equal(await page.locator('#point-shields').textContent(),String(own.shields));
      assert((await page.locator('#point-clock').textContent()).includes((own.switch_timer_ms/1000).toFixed(1)));
      assert((await page.locator('#tactical-point option:checked').textContent()).includes('#'+(later.decision+1)));
      await viewportFits();
      const fork=await clickAndRead('#tactical-fork','tactical-fork');
      assert.equal(fork.tactical_replay,true);
      assert.notEqual(fork.battle_id,blind.battle_id);
      assert.deepEqual(fork.observation,terminal.checkpoints[later.decision]);
      await page.locator('#battle').waitFor({state:'visible'});
      assert(await page.locator('#tactical-answer').isHidden());
      assert(await pointPreview.isHidden());
      const original=await clickAndRead('#tactical-back','state');
      assert.equal(original.battle_id,blind.battle_id);
      assert.equal(original.revision,terminal.revision);
      const retry=await clickAndRead('#rematch','rematch');
      assert.deepEqual(retry.observation,blind.observation);
      await page.locator('#battle').waitFor({state:'visible'});
      assert(await page.locator('#tactical-answer').isHidden());
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      assert.deepEqual(errors, []);
      console.log(width + 'px: authenticated tactical exercises');
      return;
    }
    if(suite==='candidate'){
      const shield=page.locator('#tactical-candidate-shield');
      const banked=page.locator('#tactical-candidate-banked');
      assert(await shield.isHidden());
      assert(await banked.isHidden());
      await page.locator('#practice-format').selectOption('quick');
      assert(await shield.isVisible());
      assert(await shield.isDisabled());
      assert(await page.locator('#tactical-meta-generated').isVisible());
      const rows=require('./fixtures/strategy_rows.json');
      for(const [i,row] of rows.slice(0,3).entries()){
        const input=page.locator('#quick-own-slots .slot-species').nth(i);
        await input.fill(row.species);
        await input.dispatchEvent('change');
      }
      const note=page.locator('#tactical-source');
      for(const [button,phase] of [['#tactical-candidate-shield','shield'],['#tactical-candidate-banked','turn']]){
        const start=await clickAndRead(button,'start');
        assert.equal(start.tactical_meta.dataset,'pinned_candidate');
        assert.equal(start.observation.phase,phase);
        await note.waitFor({state:'visible'});
        assert.match(await note.textContent(), /通常スーパーリーグ.*2026-12-03.*実戦出現率やMega版ではありません/);
        await viewportFits();
        await clickAndRead('#close','close');
        await page.locator('#setup').waitFor({state:'visible'});
      }
      assert.deepEqual(errors, []);
      console.log(width + 'px: authenticated dated candidate exercises');
      return;
    }
    if(suite==='generated'){
      await page.locator('#practice-format').selectOption('quick');
      await page.locator('#quick-opponent').selectOption('custom');
      const rows=require('./fixtures/strategy_rows.json');
      for(const [selector,team] of [['#quick-own-slots',rows.slice(0,3)],['#quick-cpu-slots',rows.slice(3)]]){
        const fields=page.locator(selector+' .slot-species');
        for(const [i,member] of team.entries()){
          await fields.nth(i).fill(member.species);
          await fields.nth(i).dispatchEvent('change');
        }
      }
      const generated=await clickAndRead('#tactical-generated','start');
      assert.equal(generated.tactical_source,'synthetic_custom');
      assert.equal(generated.observation.phase,'shield');
      assert.deepEqual(generated.observation.legal_actions,['shield_yes','shield_no']);
      const note=page.locator('#tactical-source');
      await note.waitFor({state:'visible'});
      assert((await note.textContent()).includes('実戦記録や実戦出現率ではありません'));
      await viewportFits();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
      const meta=await clickAndRead('#tactical-meta-generated','start');
      assert.equal(meta.tactical_source,'synthetic_meta_snapshot');
      assert.equal(meta.tactical_meta.league,'great');
      await note.waitFor({state:'visible'});
      const text=await note.textContent();
      assert(text.includes('2026-10-27')&&text.includes('aaaaaaaaaaaa')&&text.includes('実戦出現率ではありません'));
      await viewportFits();
      await clickAndRead('#close','close');
      const banked=await clickAndRead('#tactical-meta-banked','start');
      assert.equal(banked.tactical_source,'synthetic_meta_snapshot');
      assert.equal(banked.observation.phase,'turn');
      assert(banked.observation.legal_actions.includes('charge_0'));
      assert(banked.observation.legal_actions.some(action=>action.startsWith('switch_')));
      await viewportFits();
      await clickAndRead('#close','close');
      assert.deepEqual(errors, []);
      console.log(width + 'px: authenticated custom and dated meta exercises');
      return;
    }
    assert.equal(await page.locator('#tactical-trial-start, #tactical-random, #tactical-generated, #tactical-meta-generated, #tactical-meta-banked, #tactical-candidate-shield, #tactical-candidate-banked').count(), 0);
    // Revisions restart for every session; measure motion for the next match only.
    await page.evaluate(()=>{ window.fighterMotion.length=0; });
    await page.locator('#own').selectOption(party);
    assert.equal(await page.locator('#timer-seconds').inputValue(), '90');
    assert.deepEqual(await page.locator('#cpu-mode option').evaluateAll(options => options.map(o => o.value)),
      ['manual', 'random', 'counter', 'meta', 'mirror']);
    if (width === 320) {
      await page.locator('#own-source').selectOption('custom');
      await page.locator('#copy-own-saved').click();
      const ownCards = page.locator('#own-custom-slots .slot-species');
      await ownCards.first().waitFor({state: 'visible'});
      await page.waitForFunction(()=>[...document.querySelectorAll('#own-custom-slots .slot-species')].every(input=>input.value));
      const unsavedSix = await ownCards.evaluateAll(inputs=>inputs.map(input=>input.value));
      assert.equal(unsavedSix.length, 6);
      assert(unsavedSix.every(Boolean));
      await viewportFits();
      await page.locator('#cpu-mode').selectOption('random');
      assert(await page.locator('#cpu-fixed-wrap').isVisible());
      await page.locator('#cpu-fixed-wrap summary').click();
      await page.locator('#cpu-fixed-slots .slot-species').first().fill('fearow');
      await page.locator('#cpu-fixed-slots .slot-species').first().dispatchEvent('change');
      assert.match(await page.locator('#cpu-fixed-summary').textContent(), /固定 1 体/);
      await page.locator('#cpu-mode').selectOption('meta');
      const fixed = page.locator('#cpu-fixed-slots .builder-slot').first();
      const moveFields = ['.slot-fast', '.slot-c1', '.slot-c2'];
      const fixedMoves = await Promise.all(moveFields.map(selector=>fixed.locator(selector).inputValue()));
      const preview = await clickAndRead('#start', 'start');
      const opponentSix = preview.observation.opponent_public_six;
      assert.equal(opponentSix.length, 6);
      assert.deepEqual(preview.observation.own_six.map(row=>row.species), unsavedSix);
      assert.deepEqual(opponentSix.find(row=>row.species==='fearow')?.known_moves, fixedMoves);
      assert.equal(preview.observation.opponent_selected_three_known, false);
      const badges = page.locator('#preview-enemy .roster-fixed');
      await badges.first().waitFor();
      assert.equal(await badges.count(), 1);
      assert.match(await badges.first().locator('..').textContent(), /fearow|オニドリル/i);
      await clickAndRead('#close', 'close');
      await page.locator('#setup').waitFor({state: 'visible'});
      await page.locator('#cpu-fixed-slots .slot-clear').first().click();
      assert.match(await page.locator('#cpu-fixed-summary').textContent(), /固定 0 体/);
      await page.locator('#own-source').selectOption('saved');
      await page.locator('#cpu-mode').selectOption('mirror');
      assert(await page.locator('#manual-opponent').isHidden());
      assert(await page.locator('#cpu-fixed-wrap').isHidden());
      await page.locator('#cpu-mode').selectOption('manual');
      await page.locator('#opponent').selectOption(opponent);
      await page.locator('#timer-seconds').fill('1');
      await page.clock.install();
    }

    const initial = await clickAndRead('#start', 'start');
    assert.equal(initial.status, 'select_three');
    await page.locator('#preview-enemy li').last().waitFor();
    assert.equal(await page.locator('#preview-enemy li').count(), 6);
    assert.equal(await page.locator('#preview-enemy .roster-fixed').count(), 0);
    assert.equal(await page.locator('#picks li').count(), 6);
    for (const selector of ['#picks', '#preview-enemy']) {
      assert.equal(await page.locator(selector).getByText('通常技', {exact: false}).count(), 6);
      assert.equal(await page.locator(selector).getByText('ゲージ技', {exact: false}).count(), 6);
    }
    assert.equal(initial.observation.opponent_selected_three_known, false);
    assert.equal(await page.locator('#lead').count(), 0);
    const inputs = page.locator('#picks input');
    const positions = page.locator('#picks .pick-order');
    await inputs.nth(1).check();
    await inputs.nth(4).check();
    await inputs.nth(1).uncheck();
    assert.equal(await positions.nth(4).textContent(), '1 先発');
    await inputs.nth(1).check();
    assert(await page.locator('#select-three').isDisabled());
    await inputs.nth(0).check();
    assert.deepEqual([await positions.nth(1).textContent(), await positions.nth(0).textContent()], ['2番手', '3番手']);
    if (width === 320) {
      await page.clock.fastForward(1250);
      await page.locator('#selection-expired').filter({hasText: '引き続き選出できます。'}).waitFor({state: 'visible'});
      assert(await page.locator('#battle').isHidden());
      assert(await page.locator('#select-three').isEnabled());
      const fresh = await context.request.post(origin + prefix + 'state', {data: {battle_id: initial.battle_id}});
      assert.equal((await fresh.json()).revision, 0);
    }
    await viewportFits();

    if (width === 390) {
      await page.route(origin + prefix + 'step', async route => {
        // Commit the action before the browser's request reaches the server.
        const first = await route.fetch();
        const conflict = await route.fetch();
        assert.equal(first.status(), 200);
        assert.equal(conflict.status(), 409);
        await route.fulfill({response: conflict});
      }, {times: 1});
    }
    if (width === 390) await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now()+120000));
    let state = await clickAndRead('#select-three', width === 390 ? 'state' : 'step');
    assert.equal(state.revision, 1);
    assert.equal(state.status, 'battle');
    assert.deepEqual(state.observation.own.team.map(row => row.species),
      [4, 1, 0].map(i => initial.observation.own_six[i].species));
    await page.locator('#battle').waitFor();
    await viewportFits();
    const ownFighter=page.locator('#fighter-own'), enemyFighter=page.locator('#fighter-enemy');
    const [ownBox,enemyBox,hudBox,actionsBox]=await Promise.all([
      ownFighter.boundingBox(),enemyFighter.boundingBox(),
      page.locator('.battle-hud').boundingBox(),page.locator('#actions').boundingBox(),
    ]);
    assert(ownBox.y>enemyBox.y && ownBox.x<enemyBox.x && ownBox.width>enemyBox.width);
    assert(hudBox.y+hudBox.height<=enemyBox.y+4);
    assert(actionsBox.y>ownBox.y);
    assert.equal(await ownFighter.getAttribute('data-species'),state.observation.own.team[0].species);
    assert.equal(await enemyFighter.getAttribute('data-species'),state.observation.opponent.active_species);
    assert.equal(await page.locator('#own-remaining i[data-live=true]').count(),3);
    assert.equal(await page.locator('#enemy-shields i[data-live=true]').count(),2);
    await page.locator('#fighter-own[data-motion-kind=enter]').waitFor();
    const motion = () => page.evaluate(() => window.fighterMotion);
    if(width===390) assert((await motion()).some(row=>row[0]==='fighter-own'&&row[1]==='enter'));
    else assert.deepEqual(await motion(),[]);
    assert(await page.getByRole('group',{name:'ゲージ技',exact:true}).isVisible());
    const switchRail=page.getByRole('group',{name:'交代',exact:true});
    assert(await switchRail.isVisible());
    const switchBox=await switchRail.boundingBox();
    assert(switchBox.x>enemyBox.x+enemyBox.width/2&&switchBox.y<actionsBox.y,'switch rail sits on the right of the field');
    assert.equal(await switchRail.locator('button:visible').count(),2);
    assert.equal(await switchRail.locator('button[data-switch-state=ready]:visible').count(),2);

    const stepActions = [];
    page.on('request', req => {if(req.url().endsWith(prefix+'step')) stepActions.push(req.postDataJSON().action);});
    async function advanceClock(ms) {
      const response = page.waitForResponse(url => url.url().endsWith(prefix+'step'));
      await page.clock.fastForward(ms);
      const got = await response;
      assert.equal(got.status(),200);
      return got.json();
    }
    // The clock advances without a click, from the timer rather than a next-turn button.
    const firstRevision=state.revision;
    state=await advanceClock(510);
    assert.equal(state.revision,firstRevision+1);
    assert.equal(stepActions.at(-1),'wait');
    assert.equal(await page.locator('#autotap').isChecked(),false);
    assert.equal(await page.locator('#actions button[data-action=wait]').count(),0);
    await page.locator('#settings-open').click();
    await page.locator('#battle-sound').uncheck();
    await page.locator('#settings-close').click();
    state=await advanceClock(510);
    assert.equal(stepActions.at(-1),'wait');
    const beforeInfo=(await motion()).length;
    const countsOpt=page.locator('[data-show=counts]');
    await page.locator('#settings-open').click();
    const beforeLanguage=stepActions.length;
    await page.locator('#practice-language').selectOption('en');
    assert.match(await page.locator('#settings-title').textContent(),/Battle Settings/);
    assert.equal(await page.locator('html').getAttribute('lang'),'en');
    await page.clock.fastForward(1000);
    assert.equal(stepActions.length,beforeLanguage,'settings must pause the battle');
    await page.locator('#practice-language').selectOption('ja');
    assert.equal(await page.locator('html').getAttribute('lang'),'ja');
    const hpOpt=page.locator('[data-show=hp]'), energyOpt=page.locator('[data-show=energy]');
    const charge=page.locator('[data-action=charge_0]');
    assert(await page.locator('#own-hp-number').isHidden());
    assert(await page.locator('#enemy-count').isHidden());
    assert(await charge.locator('.move-energy').isHidden());
    assert(await charge.locator('.move-remaining').isHidden());
    assert(await charge.locator('.move-gauge').isVisible());
    await countsOpt.check();
    await hpOpt.check();
    await energyOpt.check();
    assert.match(await page.locator('#enemy-count').textContent(),/直近に見えた通常技/);
    assert(await page.locator('#enemy-count').isVisible());
    assert(await page.locator('#own-hp-number').isVisible());
    assert(await page.locator('#enemy-hp-number').isVisible());
    assert(await charge.locator('.move-energy').isVisible());
    assert(await charge.locator('.move-remaining').isVisible());
    await hpOpt.uncheck();
    assert(await page.locator('#own-hp-number').isHidden());
    assert(await page.locator('#enemy-count').isVisible());
    await energyOpt.uncheck();
    await countsOpt.uncheck();
    assert(await charge.locator('.move-energy').isHidden());
    await page.locator('#settings-close').click();
    assert.equal((await motion()).length,beforeInfo,'display settings must not replay combat events');
    const tap=page.getByRole('button',{name:'対戦フィールドをタップして通常技'});
    const gauge=page.locator('[data-action=charge_0] .move-energy');
    const initialGauge=await gauge.textContent();
    await tap.tap();
    assert.match(await page.locator('#tap-caption').textContent(),/入力済み/);
    // Preserve the queued manual tap if a fast move is still on cooldown.
    for(let i=0;i<6;i++){
      if(!state.observation.legal_actions.includes('fast')) assert(state.observation.legal_actions.includes('wait'));
      state=await advanceClock(510);
      if(stepActions.at(-1)==='fast') break;
    }
    assert.equal(stepActions.at(-1),'fast');
    for(let i=0;i<6&&!(await page.locator("#hit-spark").getAttribute("data-revision"));i++) state=await advanceClock(510);
    assert(await page.locator("#hit-spark").getAttribute("data-revision"),"confirmed fast move displays impact");
    assert.notEqual(await gauge.textContent(),initialGauge,'confirmed fast move increases the gauge');
    assert.match(await page.locator('[data-action=charge_0] .move-remaining').textContent(),/技1あと[0-9]+回|充填済み|発動可/);
    assert.equal(await page.evaluate(()=>window.hitAudio),0,'mute skips synthesized hit');
    await page.locator('#settings-open').click();
    await page.locator('#battle-sound').check();
    assert.equal(await page.locator('#enemy-sound').isChecked(),false);
    await page.locator('#settings-close').click();
    await page.locator('#autotap').check();
    for(let i=0;i<10&&!(await page.evaluate(()=>window.hitAudio));i++) state=await advanceClock(510);
    await page.waitForFunction(()=>window.hitAudio===1);
    assert.equal(await page.evaluate(()=>window.attackAudioContexts.length),1);
    if(width===390){
      await page.evaluate(async()=>{await window.attackAudioContexts[0].suspend();});
      const resume=page.locator('#audio-resume');
      await resume.waitFor({state:'visible'});
      await resume.tap();
      await resume.waitFor({state:'hidden'});
      assert.equal(await page.evaluate(()=>window.attackAudioContexts[0].state),'running');
      assert.equal(await page.evaluate(()=>window.hitAudio),1,'old attacks must not replay after audio recovery');
    }
    const requestCount=stepActions.length, clock=await page.locator('#clock').textContent();
    await page.getByRole('button',{name:'技のカウント',exact:true}).click();
    await page.getByRole('dialog').waitFor();
    assert((await page.locator('#hint-choice').textContent()).length>0);
    assert(await page.locator('#hint-steps li').count()>=2);
    assert.match(await page.locator('#hint-steps li').first().textContent(),/技1 ×|今押せる|次に動けるとき/);
    await page.getByText(/最善手や勝敗は計算していません/).waitFor();
    const beforeHint=(await motion()).length;
    await page.clock.fastForward(20000);
    assert.equal(stepActions.length,requestCount);
    assert.equal(await page.evaluate(()=>window.hitAudio),1,'pausing does not replay hit audio');
    assert.equal((await motion()).length,beforeHint,'pause must not replay motion');
    assert.equal(await page.locator('#clock').textContent(),clock);
    const paused=await context.request.post(origin+prefix+'state',{
      headers: width===390?{Authorization:'Bearer '+key}:{}, data:{battle_id:state.battle_id},
    });
    assert.equal(paused.status(),200);
    assert.equal((await paused.json()).revision,state.revision);
    await page.getByRole('button',{name:'閉じて対戦を再開'}).click();
    await page.getByRole('dialog').waitFor({state:'hidden'});
    state=await advanceClock(510);
    if(width===390){
      await page.locator('#settings-open').click();
      await page.locator('#battle-sound').uncheck();
      await page.locator('#enemy-sound').check();
      await page.locator('#settings-close').click();
      const beforeEnemySound=await page.evaluate(()=>window.hitAudio);
      for(let i=0;i<8&&state.observation.phase==='turn'&&(await page.evaluate(()=>window.hitAudio))===beforeEnemySound;i++){
        state=await advanceClock(510);
      }
      assert((await page.evaluate(()=>window.hitAudio))>beforeEnemySound,'opponent-only audio plays on confirmed opponent attack');
    }

    const hpOf=frame=>frame.observation?.opponent.revealed.find(r=>r.species===frame.observation.opponent.active_species)?.hp_bucket_5pct;
    let sawPrompt=false, sawCharge=false, pausedPrompt=false, sawFastDamage=false, sawChargedDamage=false;
    let sawOwnTempo=false, sawEnemyTempo=false;
    for (let i = 0; i < 220 && state.status === 'battle'; i++) {
      const legal = state.observation.legal_actions;
      const revision = state.revision;
      const prior=state;
      const maxSeq=Math.max(-1,...prior.observation.recent_events.map(e=>e.seq));
      const action = legal.find(a => a==='shield_yes') || (state.observation.phase==='replace' && legal.find(a=>a.startsWith('switch_')));
      if(action) {
        await page.locator('#prompt').getByText(/残り/).waitFor();
        sawPrompt=true;
        if(!pausedPrompt){
          pausedPrompt=true;
          const countdown=await page.locator('#prompt').textContent();
          const beforePrompt=stepActions.length;
          await page.locator('#hint-open').click();
          await page.clock.fastForward(12000);
          assert.equal(await page.locator('#prompt').textContent(),countdown);
          assert.equal(stepActions.length,beforePrompt);
          await page.locator('#hint-close').click();
          await page.getByRole('dialog').waitFor({state:'hidden'});
        }
        state=await clickAndRead('button[data-action="'+action+'"]','step');
      } else {
        const charge=legal.find(a=>a.startsWith('charge_'));
        if(charge) {
          const control=page.locator('#actions button[data-action="'+charge+'"]');
          await control.click();
          assert.equal(await control.getAttribute('data-queued'),'true');
          sawCharge=true;
        }
        state=await advanceClock(510);
        if(charge) assert.equal(stepActions.at(-1),charge);
      }
      assert.equal(state.revision, revision + 1);
      for(const timing of state.observation?.fast_timing??[]){
        assert.deepEqual(Object.keys(timing).sort(),['actor','left','started_turn','turns']);
        assert(timing.turns>=1&&timing.turns<=5&&timing.left>=1&&timing.left<=timing.turns);
        if(timing.actor==='self') sawOwnTempo=true;
        if(timing.actor==='opponent') sawEnemyTempo=true;
      }
      const events=state.observation?.recent_events.filter(e=>e.seq>maxSeq&&e.actor==='self')??[];
      if(prior.observation.opponent.active_species===state.observation?.opponent.active_species&&hpOf(state)<hpOf(prior)){
        await page.waitForFunction(hp=>document.getElementById('enemy-hp').value===hp,hpOf(state)*5);
        sawFastDamage||=events.some(e=>e.kind==='fast');
        sawChargedDamage||=events.some(e=>e.kind==='charged');
      }
    }
    assert(sawPrompt && sawCharge && pausedPrompt);
    assert(sawFastDamage&&sawChargedDamage,'engine logs both attack types reducing opponent HP');
    assert(sawOwnTempo&&sawEnemyTempo,'ongoing attacks expose both sides without moveset data');
    assert.equal(state.status, 'terminated', JSON.stringify(state));
    const observations=await motion();
    if(width===390){
      assert(observations.some(row=>row[1]==='fast'),'new attack from public events animates');
      assert(observations.some(row=>row[1]==='charge'||row[1]==='hit'),'charge or damage animates');
      const keys=observations.map(row=>row.join(':'));
      assert.equal(new Set(keys).size,keys.length,'do not repeat effects for a rendered revision');
    }else assert.deepEqual(observations,[],'reduced motion keeps static cues');
    const labels = {self_ko_win: '勝利', opponent_ko_win: '敗北', simultaneous_ko: '引き分け（同時KO）'};
    await page.locator('#result').waitFor();
    assert.equal(await page.locator('#result').textContent(), labels[state.result.outcome]);
    assert.equal(state.result.farm_review,undefined);
    assert(await page.locator('#farm-observed-card').isHidden());
    assert(await page.locator('#actions').isHidden());
    await viewportFits();
    const report=await clickAndRead('#review','review');
    assert.equal(report.status,'complete');
    assert.equal(report.actual.outcome,state.result.outcome);
    assert(report.tested>0);
    await page.locator('#review-output').getByText(/同じCPUと乱数/).waitFor();
    assert(!Object.hasOwn(report,'handoff'));
    const scenario=await clickAndRead('#scenario-review','scenario-review');
    assert.equal(scenario.actual.outcome,state.result.outcome);
    assert.equal(scenario.patterns.length,2);
    await page.locator('#scenario-output').getByRole('heading',{name:'相手が盾を温存'}).waitFor();
    assert.equal(await page.locator('#scenario-output .scenario-card').count(),2);
    assert(await page.locator('#scenario-output .scenario-card li').count()>0);
    await viewportFits();
    const again=await clickAndRead('#rematch','rematch');
    assert.equal(again.battle_id,state.battle_id);
    assert.equal(again.revision,state.revision+1);
    assert.equal(again.status,'select_three');
    assert.equal(again.result,null);
    assert.deepEqual(again.observation.opponent_public_six,initial.observation.opponent_public_six);
    assert.equal(again.observation.opponent_selected_three_known,false);
    assert.equal(await page.locator('#picks input:checked').count(),0);
    await clickAndRead('#close', 'close');
    await page.locator('#setup').waitFor({state: 'visible'});
    if (width === 390) {
      await page.locator('#practice-format').selectOption('quick');
      assert(await page.locator('#six-setup').isHidden());
      assert(await page.locator('#quick-start').isDisabled());
      const quick = page.locator('#quick-own-slots .slot-species');
      assert.equal(await quick.count(),3);
      for(const [i,row] of initial.observation.own_six.slice(0,3).entries()){
        await quick.nth(i).fill(row.species);
        await quick.nth(i).dispatchEvent('change');
      }
      const started = await clickAndRead('#quick-start','start');
      assert.equal(started.mode,'quick_three');
      assert.equal(started.status,'battle');
      assert(await page.locator('#preview').isHidden());
      await page.getByRole('img',{name:/自分の残りシールド/}).waitFor({state:'visible'});
      assert.match(await page.locator('#own-shields').getAttribute('aria-label'),/残りシールド/);
      await viewportFits();
      const next=started.observation.legal_actions.find(action=>action.startsWith('switch_'));
      assert(next);
      const target=page.locator('#field-switch button[data-action="'+next+'"]');
      await target.click();
      const switched=await advanceClock(510);
      assert.equal(switched.observation.own.active_slot,Number(next.at(-1)));
      const previous=page.locator('#field-switch button[data-action="switch_0"]');
      await previous.and(page.locator('[data-switch-state=cooldown]')).waitFor({state:'visible'});
      assert(await previous.isDisabled());
      const fill=()=>previous.evaluate(btn=>parseFloat(btn.style.getPropertyValue('--switch-fill')));
      const justSwitched=await fill();
      await advanceClock(510);
      await page.waitForFunction(last=>parseFloat(document.querySelector('#field-switch [data-action="switch_0"]').style.getPropertyValue('--switch-fill'))>last,justSwitched);
      await page.locator('#hint-open').click();
      const pausedFill=await fill();
      await page.clock.fastForward(3000);
      assert.equal(await fill(),pausedFill,'pause freezes the switch ring');
      await page.locator('#hint-close').click();
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
    }
    assert.deepEqual(errors, []);
    console.log(width + 'px: ' + state.result.outcome + ' after ' + state.revision + ' revisions');
  } finally {
    await context.close();
  }
}

async function testWidth(browser, width, suite) {
  // Each distinct suite and width gets the normal, unconsumed rate budget.
  const server = spawn(process.env.PYTHON_BIN || 'python', ['-B', '-c', fixture], {
    env: {...process.env, PYTHONPATH: '.:tests', PVP_API_KEY: key, AUTH0_DOMAIN: '', PVP_TACTICAL_TRIAL_ENABLED: suite==='normal' ? '0' : '1', TACTICAL_BROWSER_SUITE: suite},
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  let log = '';
  server.stderr.on('data', chunk => { log = (log + chunk).slice(-8000); });
  const lines = createInterface({input: server.stdout});
  try {
    const ready = await lines[Symbol.asyncIterator]().next();
    assert(!ready.done, log);
    const [origin, party, opponent] = ready.value.split(' ');
    await checkWidth(browser, origin, party, opponent, width, suite);
  } catch (error) {
    console.error(log);
    throw error;
  } finally {
    server.stdin.end();
    lines.close();
  }
}

async function main() {
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN, args: ['--no-sandbox']});
  try {
    for (const width of [390, 320]) {
      const suites=process.env.TEAM_BATTLE_BROWSER_SUITES?.split(',')??['tactical','generated','candidate','normal'];
      for(const suite of suites) await testWidth(browser, width, suite);
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => {console.error(error); process.exitCode = 1;});
