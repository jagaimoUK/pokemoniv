// Play the saved-party flow through the real gateway and native worker.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');

const key = 'browser-test-' + 'x'.repeat(32);
const fixture = String.raw`
import sys
from unittest.mock import patch
from test_team_battle_http import TeamBattleHTTPTests, gateway, battle

test = TeamBattleHTTPTests()
try:
    test.setUp()
    # Synthetic species and loadouts; exercise the real gateway/native path
    # without asserting the live GO stats, movesets or timing of either species.
    import json
    for sid, dex, fast, charge1, charge2 in [
        ("cramorant", 845, "PECK", "SURF", "DRILL_PECK"),
        ("mimikyu", 778, "SHADOW_CLAW", "SHADOW_SNEAK", "PLAY_ROUGH"),
    ]:
        row = {**test.species["azumarill"], "speciesId": sid, "speciesName": sid,
               "dex": dex, "fastMoves": [fast], "chargedMoves": [charge1, charge2],
               "family": {"id": sid}}
        test.gm["pokemon"].append(row)
        if sid == "mimikyu":
            row.update(originalFormId=sid, formChange={
                "type": "set", "trigger": "charged_move_damage", "effect": "protect",
                "moveId": "ANY", "alternativeFormId": "mimikyu_busted", "resetOnSwitch": False,
            })
            test.gm["pokemon"].append({**row, "speciesId": "mimikyu_busted",
                "released": False, "nativeStatBuffs": [0, -1],
                "formChange": {"type": "set", "trigger": "none", "resetOnSwitch": False}})
        test.species[sid] = row
        test.catalog[sid] = {"name": sid, "fastMoves": [fast], "chargedMoves": [charge1, charge2],
                             "default_moves": {"fast": fast, "charged1": charge1, "charged2": charge2}}
    test.master.write_text(json.dumps(test.gm))
    opponent = test.store.save_party({"name": "Opponent", "members": test.enemy})
    origin = f"http://127.0.0.1:{test.gateway.server_port}"
    ranks = {row["species"]: 95 - i for i, row in enumerate(test.rows)}
    for row in test.rows:
        test.catalog[row["species"]]["default_moves"] = {k: row[k] for k in battle.MOVE_FIELDS}
    import pvpoke_web as web
    web.CATALOG["moves"] = {row["moveId"]: row for row in test.gm["moves"]}
    with patch.object(gateway, "APP_ORIGIN", origin), patch.object(battle, "load_gl_import_rankings", return_value=(ranks, {})):
        print(origin, test.party["id"], opponent["id"], flush=True)
        sys.stdin.read()
finally:
    test.doCleanups()
`;

// Generate only public responses for the browser from the actual offline worker.
function miniorStudyObservations() {
  const fs = require('node:fs');
  const os = require('node:os');
  const path = require('node:path');
  process.env.PVP_PVPOKE_SOURCE = path.join(__dirname, '../vendor/pvpoke');
  const {createMiniorStudySession, createTeamSession} = require('../pvpoke_rl_team_native.js');
  const rows = require('./fixtures/strategy_rows.json');
  const gm = structuredClone(require('./fixtures/strategy_gamemaster.json'));
  const donor = gm.pokemon.find(p => p.speciesId === rows[0].species);
  const meteor = 'minior_meteor', core = 'minior_core';
  gm.pokemon.push({...donor, speciesId: meteor, speciesName: 'Minior Meteor'},
    {...donor, speciesId: core, speciesName: 'Minior Core',
      baseStats:{...donor.baseStats,atk:donor.baseStats.atk+40,def:donor.baseStats.def-40}});
  const wrap = (team, prefix) => team.map((row,i) => ({...row,combatant_id:prefix+i,roster_clause_id:row.species}));
  const request = {schema:'rl-private-3v3-handoff-v1',ruleset_id:'great-league-v1',
    own_team:wrap([rows[2],rows[3],rows[5]],'own'),
    opponent_team:wrap([{...rows[0],species:meteor},rows[1],rows[4]],'opp')};
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),'minior-browser-'));
  const gamemasterPath = path.join(dir,'master.json');
  try {
    fs.writeFileSync(gamemasterPath, JSON.stringify(gm));
    const options = {gamemasterPath,seed:8,shields:[0,1]};
    assert.equal(createTeamSession(request,options).response().info.outcome,'unsupported');
    const max = createMiniorStudySession(request,options).response().observation.opponent.revealed[0].hp_bucket_5pct;
    assert.equal(max,20);
    // Read the fixture HP by swapping perspective
    // in a separate fixture, not by forwarding a private replay to the browser.
    const reversed = {...request,own_team:request.opponent_team,opponent_team:request.own_team};
    const maxHp = createMiniorStudySession(reversed,options).response().observation.own.team[0].max_hp;
    assert.equal(maxHp%2,0);
    const session = createMiniorStudySession(request,{...options,
      initial:[[{energy_points:100}],[{hp_points:maxHp/2}]]});
    const steps = [session.response(),session.step(['charge_0','wait']),session.step(['wait','shield_yes'])];
    assert.deepEqual(steps.map(({observation:v}) => [v.phase,v.opponent.form]),
      [['turn',meteor],['shield',meteor],['turn',core]]);
    // Take a real decision at the Core observation before reviewing that index.
    session.step(['wait','wait']);
    const decisions=session.privateReplay().decisions.map(({turn,phase},index)=>({index,turn,phase}));
    for(const {observation,info} of steps){
      assert.equal(info.training_eligible,false);
      assert.deepEqual(observation.opponent.revealed.map(p=>p.species),[meteor]);
      const [revealed]=observation.opponent.revealed;
      assert.deepEqual(revealed.seen_moves,[]);
      for(const key of ['energy_points','hp','charged_moves','combatant_id']) assert(!(key in revealed));
    }
    return {steps,decisions,catalogMoves:Object.fromEntries(gm.moves.map(m=>[m.moveId,m]))};
  } finally {
    fs.unlinkSync(gamemasterPath);
    fs.rmdirSync(dir);
  }
}

async function checkWidth(browser, origin, party, opponent, width) {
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
    await viewportFits();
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
    assert.equal(await switchRail.locator('button[data-switch-state=ready]').count(),2);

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
    await page.locator('#practice-format').selectOption('quick');
    const lead = width === 320 ? 'mimikyu' : 'cramorant';
    const slots = page.locator('#quick-own-slots .slot-species');
    for(const [i,species] of [lead, 'azumarill', 'clodsire'].entries()){
      await slots.nth(i).fill(species);
      await slots.nth(i).dispatchEvent('change');
    }
    const cramorantNote=page.locator('#quick-cramorant-note');
    assert.equal(await cramorantNote.isVisible(),lead==='cramorant');
    if(lead==='cramorant') assert.match(await cramorantNote.textContent(),/フォルム変化は練習3対3に未対応/);
    const targetStart=await clickAndRead('#quick-start','start');
    assert.equal(targetStart.status,'battle');
    assert.equal(targetStart.observation.opponent.active_species,lead);
    const targetCard=page.locator('#hint-matchup');
    await page.locator('#hint-open').click();
    await targetCard.waitFor({state:'visible'});
    assert.match(await targetCard.textContent(),/技1：0 回命中.*残り回数は不明/s);
    if(lead==='mimikyu') assert.match(await targetCard.textContent(),/ばけのかわあり（暫定モデル）/);
    assert.match(await targetCard.textContent(),/技1でためる.*まであと [1-9] 回命中.*待つ.*交代/s);
    await viewportFits();
    assert(await targetCard.evaluate(el=>el.closest('dialog').scrollWidth<=el.closest('dialog').clientWidth+1));
    await page.locator('#hint-close').click();
    let sampled=targetStart;
    for(let i=0;i<8&&!sampled.observation.recent_events.some(e=>e.kind==='fast'&&e.actor==='opponent');i++)
      sampled=await advanceClock(510);
    assert(sampled.observation.recent_events.some(e=>e.kind==='fast'&&e.actor==='opponent'));
    await page.locator('#hint-open').click();
    assert.match(await targetCard.textContent(),/技1：[1-9] 回命中.*残り回数は不明/s);
    await page.locator('#hint-close').click();
    for(let i=0;i<24&&sampled.status==='battle'&&sampled.observation.phase==='turn';i++)
      sampled=await advanceClock(510);
    assert.equal(sampled.observation.phase,'shield');
    await page.locator('#hint-open').click();
    assert.match(await targetCard.textContent(),/処理中.*回数は不明.*盾を使う.*盾を温存/s);
    await page.locator('#hint-close').click();
    sampled=await clickAndRead('#actions button[data-action="shield_yes"]','step');
    assert(sampled.observation.recent_events.some(e=>e.kind==='charged'&&e.actor==='opponent'));
    await page.locator('#hint-open').click();
    assert.match(await targetCard.textContent(),/ターン技.*あと [1-9] 回命中.*未使用の技/s);
    await page.locator('#hint-close').click();
    await clickAndRead('#close','close');
    await page.locator('#setup').waitFor({state: 'visible'});
    if (width === 390) {
      for(const clear of await page.locator('#quick-own-slots .slot-clear').all()) await clear.click();
      assert(await cramorantNote.isHidden());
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
      assert(await page.locator('#recall-wrap').isHidden());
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
      await page.evaluate(() => {
        // Synthetic public snapshots. Private opponent energy/HP is never supplied.
        const a='quagsire', b='lanturn';
        const localMoves={demo_fast:{energyGain:8},demo_charge:{energy:20}};
        const hit=(seq,kind,move_id)=>({seq,kind,move_id,actor:'opponent',species:a});
        const events=[hit(1,'fast','demo_fast'),hit(2,'fast','demo_fast'),hit(3,'fast','demo_fast'),
          hit(4,'charged','demo_charge'),hit(5,'fast','demo_fast'),
          {seq:6,turn:8,kind:'switch',actor:'opponent',species:b,previous_species:a,forced:false}];
        function sample(tracker, revision, active, recent, revealed){
          recordRecall({mode:'quick_three',status:'battle',revision,
            observation:{recent_events:recent,opponent:{active_species:active,revealed}}},localMoves,tracker);
        }
        const visible=[{species:a,seen_moves:['demo_fast','demo_charge'],hp_bucket_5pct:9,fainted:false}];
        resetRecall();
        sample(recall,0,a,[],[]);
        sample(recall,1,a,events.slice(0,3),visible);
        sample(recall,1,a,events.slice(0,3),visible);
        sample(recall,2,b,events,visible);
        const question=recall.question;
        if(question?.energy!==1||question.hp!==9||question.moves.includes('unknown')) throw Error('wrong public recall');
        for(const [sequence,shown] of [
          [events.slice(1),visible],
          [[...events.slice(0,3),hit(4,'charged','unknown'),...events.slice(4)],visible],
          [events,[]],
        ]){
          resetRecall();
          sample(recall,0,a,[],[]);
          sample(recall,1,b,sequence,shown);
          if(recall.question) throw Error('unknown information must not produce a question');
        }
        recall.question=question;
        current={mode:'quick_three',status:'terminated',result:{outcome:'self_ko_win',turns:9,elapsed_ms:4500}};
        render();
      });
      const drill=page.locator('#recall-wrap');
      await drill.locator('summary').click();
      // The browser dispatches the details toggle after updating its open state.
      await page.locator('#recall-pokemon').filter({hasText:/8ターン目/}).waitFor({state:'visible'});
      await page.locator('#recall-energy').fill('1');
      await page.locator('#recall-hp').selectOption('2');
      await page.locator('#recall-submit').click();
      assert.match(await page.locator('#recall-feedback').textContent(), /正解.*1回分.*45%/);
      assert.equal(await page.locator('#recall-hp-bar').getAttribute('value'), '45');
      assert(await page.locator('#review').isVisible());
      assert(await page.locator('#rematch').isVisible());
      await page.locator('#recall-skip').click();
      assert.equal(await drill.getAttribute('open'),null);
    }
    await page.evaluate(() => {
      const localMoves={PECK:{energyGain:8,cooldown:1000},SURF:{energy:40},
        SHADOW_CLAW:{energyGain:7,cooldown:1500},SHADOW_SNEAK:{energy:35},secret:{energy:15}};
      const ally={species:'lanturn',fast_move:'PECK',
        charged_moves:[{move_id:'SURF',energy_cost:40},{move_id:'ICE_BEAM',energy_cost:56}],energy_points:40,hp:20,max_hp:30};
      const bench={species:'quagsire'};
      const event=(seq,species,kind,move_id)=>({seq,species,kind,move_id,actor:'opponent'});
      function record(index,turn,species,revealed,events,{phase='turn',disguise,legal=['fast','wait','switch_1']}={}){
        const observation={turn,phase,recent_events:events,legal_actions:legal,
          own:{team:[ally,bench],active_slot:0,shields:1},
          opponent:{active_species:species,active_disguise:disguise,energy_points:100,revealed}};
        recordPracticeObservation({mode:'quick_three',status:'battle',revision:12+index,observation},localMoves,recall);
        return observation;
      }
      const visible=(species,...seen_moves)=>({species,seen_moves,hidden_moves:['secret'],fainted:false});
      const require=(value,message)=>{if(!value) throw Error(message);};
      const bird='cramorant', ghost='mimikyu';
      const birdMoves=visible(bird,'PECK','SURF');
      resetRecall(12);
      record(0,1,bird,[visible(bird)],[]);
      require(recall.currentMatchup.charges.length===0,'the opening move count must be unknown');
      const birdEvents=Array.from({length:5},(_,i)=>event(i+1,bird,'fast','PECK'));
      birdEvents.push(event(6,bird,'charged','SURF'),event(7,bird,'fast','PECK'));
      const birdView=record(1,8,bird,[birdMoves],birdEvents);
      updateHint(birdView,ally);
      const hint=document.getElementById('hint-matchup');
      const during=hint.innerHTML;
      const cards=()=>[...hint.querySelectorAll('.matchup-choices b')].map(el=>el.textContent);
      const show=()=>showMatchup(hint,recall.currentMatchup);
      require(/技1：6 回命中.*2ターン技.*あと 4 回命中/s.test(hint.textContent)&&!hint.textContent.includes('secret'),
        'observation differs from hits to known charge; do not guess private Cramorant moves');
      require(cards().join('/')==='技1でためる/待つ/交代'&&hint.textContent.includes(move('ICE_BEAM')+'まであと 2 回'),
        'show only legal timing options and how many of your own attacks are needed');
      record(1,8,bird,[birdMoves],birdEvents);
      require(recall.currentMatchup.observedHits===6,'redraw must not count the same events twice');

      const ghostEvents=Array.from({length:5},(_,i)=>event(i+8,ghost,'fast','SHADOW_CLAW'));
      ghostEvents.push(event(13,ghost,'charged','SHADOW_SNEAK'));
      const ghostMoves=visible(ghost,'SHADOW_CLAW','SHADOW_SNEAK');
      record(2,16,ghost,[birdMoves,ghostMoves],[...birdEvents,...ghostEvents],{
        disguise:'intact',legal:['fast','wait','charge_0','switch_1']});
      require(recall.currentMatchup.turnsPerHit===3&&recall.currentMatchup.charges[0].hits===5,'three-turn fast attack and energy debt');
      show();
      require(cards().includes('今撃つ')&&/暫定モデル.*相手が盾を使うとばけのかわは残る/s.test(hint.textContent),
        'compare an available charge against waiting under the provisional Disguise model');
      const ghostDuring=hint.innerHTML;
      record(3,17,ghost,[ghostMoves],ghostEvents,{phase:'shield',disguise:'busted',legal:['shield_yes','shield_no']});
      show();
      require(recall.currentMatchup.disguise==='busted'&&recall.currentMatchup.charges.length===0&&
        cards().join('/')==='盾を使う/盾を温存','shield decision shows only actual shield choices and public disguise');
      const recharge=Array.from({length:5},(_,i)=>event(i+14,ghost,'fast','SHADOW_CLAW'));
      record(4,33,ghost,[ghostMoves],recharge,{disguise:'busted',legal:['wait']});
      show();
      require(recall.currentMatchup.charges[0].hits===0&&cards().join('/')==='待つ'&&
        /追加の命中なしで届く目安.*相手が届くかもしれない/s.test(hint.textContent),
        'zero further hits is not a claim that the opponent will/must move next');
      record(5,34,bird,[birdMoves],recharge);
      require(recall.currentMatchup.charges[0].hits===4,'switching back preserves tracked energy');
      record(6,35,bird,[birdMoves],[event(20,bird,'fast','PECK')]);
      show();
      require(recall.currentMatchup.charges.length===0&&/技1：7 回命中.*観測に抜け.*不明/s.test(hint.textContent),
        'lost event makes remaining hits unknown without hiding known hits');
      record(7,36,'minior_meteor',[],[],{phase:'replace',legal:['switch_1']});
      require(recall.currentMatchup===null,'unseen Minior must stay hidden');
      record(8,37,'minior_meteor',[visible('minior_meteor','secret')],[]);
      require(recall.currentMatchup.unsupported&&recall.currentMatchup.charges.length===0,'no estimates for unsupported Minior');

      const output=document.getElementById('scenario-output');
      const pattern={id:'current',evaluated:0};
      const decision={index:1,turn:8,phase:'turn'};
      renderScenarioReport({decision,patterns:[pattern]},output);
      require(output.querySelector('.matchup-card')?.innerHTML===during,'review must show the exact Cramorant in-battle card');
      renderScenarioReport({decision:{index:2,turn:16,phase:'turn'},patterns:[pattern]},output);
      require(output.querySelector('.matchup-card')?.innerHTML===ghostDuring,'review must show the exact Mimikyu in-battle card');
      for(const mismatched of [{...decision,index:0},{...decision,phase:'shield'},{...decision,turn:9}]){
        renderScenarioReport({decision:mismatched,patterns:[pattern]},output);
        require(!output.querySelector('.matchup-card'),'different action, turn or phase must not attach a card');
      }
        const meteor='minior_meteor', core='minior_core';
        const miniorMoves={ROLLOUT:{energyGain:8,cooldown:1500},POWER_GEM:{energy:40},secret:{energy:12}};
        const model='experimental-after-turn-v1';
        const hits=Array.from({length:5},(_,i)=>event(i+1,meteor,'fast','ROLLOUT'));
        hits.push(event(6,meteor,'charged','POWER_GEM'));
        const second=Array.from({length:5},(_,i)=>event(i+7,meteor,'fast','ROLLOUT'));
        function minior(index,form,{flag=model,visibleForm=form,hide=false,events=[],phase='turn',legal,shields=1}={}){
          const observation={turn:20+index,phase,recent_events:events,
            legal_actions:legal??(phase==='turn'?['fast','charge_0','switch_1']:['shield_yes','shield_no']),
            own:{team:[ally,bench],active_slot:0,shields},
            opponent:{active_species:meteor,form,hidden_energy:100,
              revealed:hide?[]:[{...visible(meteor,'ROLLOUT','POWER_GEM'),form:visibleForm}]}};
          recordPracticeObservation({mode:'quick_three',status:'battle',revision:30+index,
            info:{minior_model:flag},observation},miniorMoves,recall);
          return observation;
        }
        resetRecall(30);
        minior(0,meteor,{hide:true});
        require(!recall.currentMatchup,'do not display a hidden Minior');
        minior(1,meteor,{flag:null,events:hits});
        require(recall.currentMatchup.unsupported,'ordinary battles remain unsupported');
        const meteorView=minior(2,meteor,{events:hits});
        updateHint(meteorView,ally);
        const meteorText=document.getElementById('hint-matchup').textContent;
        require(/流星フォルム（試験モデル）.*変身をまたいで.*あと 5 回命中/.test(meteorText)
          &&!meteorText.includes('secret'),'use only public move counts in Meteor Form');
        renderScenarioReport({decision:{index:2,turn:22,phase:'turn'},patterns:[pattern]},output);
        require(output.querySelector('.matchup-card')?.textContent===meteorText,
          'use the identical experimental card in review');
        const coreView=minior(3,core,{events:second});
        updateHint(coreView,ally);
        const coreText=document.getElementById('hint-matchup').textContent;
        require(/コアフォルム（試験モデル）.*観測済みのゲージ技.*追加の命中なし/.test(coreText)
          &&!coreText.includes('secret'),'carry banked energy into the observed Core Form');
        require(coreText.includes('交代で受ける')&&coreText.includes('盾の判断が出たら'),
          'only present legal switching now and distinguish a future shield choice');
        const limited=minior(4,core,{legal:['fast'],shields:0});
        updateHint(limited,ally);
        const limitedText=document.getElementById('hint-matchup').textContent;
        require(limitedText.includes('撃てる見込み')&&!/交代で受ける|盾の判断が出たら/.test(limitedText),
          'keep the known threat, but do not recommend unavailable switching or shielding');
        renderScenarioReport({decision:{index:4,turn:24,phase:'turn'},patterns:[pattern]},output);
        require(output.querySelector('.matchup-card')?.textContent===limitedText,
          'review uses the original shield and switch availability');
        renderScenarioReport({decision:{index:4,turn:24,phase:'shield'},patterns:[pattern]},output);
        require(!output.textContent.includes('試験モデル'),'do not reuse a card from another phase');
        minior(5,core,{visibleForm:meteor});
        require(recall.currentMatchup.unsupported,'disagreeing public form fields fail closed');
        renderScenarioReport({decision:{index:5,turn:25,phase:'turn'},patterns:[pattern]},output);
        require(output.textContent.includes('未対応')&&!/コアフォルム|撃てる見込み/.test(output.textContent),
          'review must not borrow a valid form or threat from adjacent public observations');
        minior(6,core,{phase:'shield'});
        require(recall.currentMatchup.charges.length===0,'do not infer extra moves during the shield decision');
        renderScenarioReport({decision:{index:6,turn:26,phase:'shield'},patterns:[pattern]},output);
        require(output.textContent.includes('コアフォルム')&&!/撃てる見込み|交代で受ける/.test(output.textContent),
          'review uses observations from the shield decision without turn-only advice');
        resetRecall(37);
        const lockedMeteor=minior(7,meteor,{legal:['charge_0']});
        updateHint(lockedMeteor,ally);
        require(!document.getElementById('hint-matchup').textContent.includes('変身をまたいで'),
          'do not compare with a fast attack if that input is unavailable');

      resetRecall();
      require(recall.matchups.size===0&&recall.latestMatchup===null,'rematch clears previous observations');
    });
    await page.evaluate(({steps,decisions,catalogMoves}) => {
      const check=(ok,message)=>{if(!ok) throw Error(message);};
      const output=document.getElementById('scenario-output');
      const hint=document.getElementById('hint-matchup');
      resetRecall(0);
      const cards=steps.map(({observation,info},revision)=>{
        recordPracticeObservation({mode:'quick_three',status:'battle',revision,observation,info},catalogMoves,recall);
        updateHint(observation,observation.own.team[observation.own.active_slot]);
        return hint.textContent;
      });
      check(cards[0].includes('流星フォルム')&&cards[1].includes('流星フォルム')&&cards[2].includes('コアフォルム'),
        'experimental card must follow the worker form, not the rounded HP');
      check(cards.every(text=>text.includes('回数は不明')),'unrevealed opponent moves must remain unknown');
      for(const {index,turn,phase} of decisions){
        renderScenarioReport({decision:{index,turn,phase},patterns:[{id:'current',evaluated:0}]},output);
        check(output.querySelector('.matchup-card')?.textContent===cards[index],
          'review must match the card captured from the actual worker at the selected decision');
      }
      const {index,turn,phase}=decisions[1];
      renderScenarioReport({decision:{index,turn,phase:phase==='shield'?'turn':'shield'},
        patterns:[{id:'current',evaluated:0}]},output);
      check(!output.textContent.includes('試験モデル'),'a different phase must not reuse the shield card');
      resetRecall();
    }, miniorStudyObservations());
    assert.deepEqual(errors, []);
    console.log(width + 'px: ' + state.result.outcome + ' after ' + state.revision + ' revisions');
  } finally {
    await context.close();
  }
}

async function main() {
  const server = spawn(process.env.PYTHON_BIN || 'python', ['-B', '-c', fixture], {
    env: {...process.env, PYTHONPATH: '.:tests', PVP_API_KEY: key, AUTH0_DOMAIN: ''},
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  let log = '';
  server.stderr.on('data', chunk => { log = (log + chunk).slice(-8000); });
  const lines = createInterface({input: server.stdout});
  let browser;
  try {
    const ready = await lines[Symbol.asyncIterator]().next();
    assert(!ready.done, log);
    const [origin, party, opponent] = ready.value.split(' ');
    browser = await chromium.launch({executablePath: process.env.CHROME_BIN, args: ['--no-sandbox']});
    for (const width of [390, 320]) await checkWidth(browser, origin, party, opponent, width);
  } catch (error) {
    console.error(log);
    throw error;
  } finally {
    if (browser) await browser.close();
    server.stdin.end();
    lines.close();
  }
}

main().catch(error => {console.error(error); process.exitCode = 1;});
