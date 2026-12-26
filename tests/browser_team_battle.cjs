// Play the saved-party flow through the real gateway and native worker.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
require('./test_battle_move_feedback.js');
require('./test_fast_hit_packets.js');

const key = 'browser-test-' + 'x'.repeat(32);
const otherPracticeToken='synthetic-other-practice-owner';
const fixture = String.raw`
import os, sys
from unittest.mock import patch
from test_team_battle_http import TeamBattleHTTPTests, gateway, battle

test = TeamBattleHTTPTests()
try:
    test.setUp()
    if charged := os.environ.get("TEST_SWIPE_MOVE"):
        test.allow_swipe_move_fixture(charged)
        if charged == "DRAGON_PULSE":
            next(m for m in test.gm["moves"] if m["moveId"] == charged)["energy"] = 35
            import json
            test.master.write_text(json.dumps(test.gm))
    if os.environ.get("TEST_DISGUISE_BANNER") == "1":
        import json
        from test_mimikyu_disguise_phase3 import _mimikyu_gamemaster
        test.gm.update(json.loads(_mimikyu_gamemaster(test.work).read_bytes()))
        mimi = next(row for row in test.gm["pokemon"] if row["speciesId"] == "mimikyu")
        test.species["mimikyu"] = mimi
        test.catalog["mimikyu"] = {key: mimi[key] for key in ("fastMoves", "chargedMoves")}
        test.master.write_text(json.dumps(test.gm))
        test.enterContext(patch.object(battle.secrets, "randbits", return_value=0))
    if os.environ.get("TEST_MANUAL_ROSTERS") == "1":
        import json
        test.enterContext(patch.object(gateway, "AUTH0_ENABLED", True))
        test.enterContext(patch.object(gateway, "AUTH0_ISSUER", "https://fixture.invalid/"))
        test.enterContext(patch.object(gateway, "AUTH0_ALLOWED_SUB", "synthetic-other"))
        test.enterContext(patch.object(gateway, "oauth_token_valid",
                          side_effect=lambda bearer, **_: bearer == "Bearer synthetic-other-practice-owner"))
        original = test.species["quagsire"]
        shadow = {**original, "speciesId": "quagsire_shadow", "speciesName": "Quagsire (Shadow)",
                  "tags": [*original.get("tags", []), "shadow"]}
        test.species[shadow["speciesId"]] = shadow
        test.gm["pokemon"].append(shadow)
        test.catalog["quagsire"].update(name="Quagsire", name_ja="ヌオー")
        test.catalog["quagsire_shadow"] = {**test.catalog["quagsire"], "name": "Quagsire (Shadow)",
                                          "name_ja": "ヌオー（シャドウ）"}
        test.catalog["farfetchd"] = {**test.catalog["quagsire"], "name": "Farfetch'd", "name_ja": "カモネギ"}
        test.catalog["farfetchd_galarian"] = {**test.catalog["quagsire"], "name": "Farfetch'd (Galarian)",
                                             "name_ja": "カモネギ（ガラル）"}
        test.master.write_text(json.dumps(test.gm))
    opponent = test.store.save_party({"name": "Opponent", "members": test.enemy})
    test.store.save_party({"name": "Saved three A", "members": test.enemy[:3]})
    test.store.save_party({"name": "Saved three B", "members": test.rows[:3]})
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

async function checkFullscreenBattle(page,context,prefix,mode){
  const menu=page.locator('#settings-open'),toggle=page.locator('#fullscreen-toggle');
  const sent=[];
  page.on('request',r=>{if(r.url().endsWith(prefix+'step'))sent.push(r.postDataJSON().action);});
  if(mode==='fallback')await page.evaluate(()=>Object.defineProperty(document,'fullscreenEnabled',{value:false}));
  await menu.click();
  assert(await page.evaluate(()=>settings.matches(':modal')&&pausedAt!==null));
  await page.clock.fastForward(1200);
  assert.equal(sent.length,0,'the settings dialog pauses the live match');
  await toggle.click();
  await page.waitForFunction(()=>shell.dataset.immersive==='true');
  const native=mode==='native';
  const state=await page.evaluate(()=>({
    target:document.fullscreenElement?.id??null,open:settings.open,paused:pausedAt!==null,
    recoveryInside:$('refresh').closest('#battle')!==null,settingsInside:settings.closest('#battle')!==null
  }));
  assert.deepEqual(state,{target:native?'battle':null,open:false,paused:false,recoveryInside:true,settingsInside:true});
  assert(await page.locator('.practice-head').isHidden());
  assert(await page.locator('#practice-shell>nav').isHidden());
  assert(await page.locator('#battle>.battle-top').isHidden(),'hide the extra phase/turn header in both fullscreen paths');
  assert(await page.locator('.arena.own #settings-open').isVisible());
  const where=await page.evaluate(()=>{
    const f=$('battle-tap').getBoundingClientRect();
    const x=f.left+f.width*.5,y=f.top+Math.min(f.height*.35,innerHeight*.3);
    return {x,y,hit:document.elementFromPoint(x,y)?.closest('button')?.id};
  });
  assert.equal(where.hit,'battle-tap');
  const cdp=await context.newCDPSession(page),touch={x:where.x,y:where.y};
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[touch]});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  assert(await page.evaluate(()=>queuedInput?.action==='fast'));
  async function advance(ms){
    const response=page.waitForResponse(url=>url.url().endsWith(prefix+'step'));
    await page.clock.fastForward(ms);
    const r=await response;assert.equal(r.status(),200);
    const {revision}=await r.json();
    await page.waitForFunction(rev=>current.revision===rev&&!busy,revision);
  }
  await advance(2001);
  assert.equal(sent.at(-1),'fast','the tapped legal move reached the authenticated engine in full screen');
  await menu.click();
  assert(await page.evaluate(()=>settings.matches(':modal')&&pausedAt!==null));
  if(!native)assert(await page.locator('#fullscreen-note').isVisible());
  const frozen=sent.length;
  await page.clock.fastForward(800);
  assert.equal(sent.length,frozen,'reopening settings still pauses');
  await page.locator('#settings-close').click();
  assert(await page.evaluate(()=>!settings.open&&pausedAt===null));
  await advance(510);
  assert(sent.length>frozen,'closing settings resumes actions');
  if(native){
    await page.locator('#autotap').check();
    let shield=false;
    for(let i=0;i<40;i++){
      const legal=await page.evaluate(()=>current.observation.legal_actions);
      if(legal.includes('shield_yes')){
        assert(await page.locator('#prompt').isVisible(),'shield timer remains visible without the extra header');
        const response=page.waitForResponse(url=>url.url().endsWith(prefix+'step'));
        await page.locator('[data-action=shield_yes]').tap();
        assert.equal((await response).status(),200);
        await page.waitForFunction(()=>!busy);
        assert.equal(sent.at(-1),'shield_yes');shield=true;break;
      }
      if(!legal.includes('wait'))break;
      await advance(510);
    }
    assert(shield,'the existing shield action is operable in full screen');
  }
  await menu.click();
  assert.match(await toggle.textContent(),/解除/);
  await toggle.click();
  await page.waitForFunction(()=>shell.dataset.immersive==='false');
  assert(await page.evaluate(()=>!document.fullscreenElement&&!settings.open&&pausedAt===null&&
    $('refresh').closest('#battle')===null));
  assert(await page.locator('.practice-head').isVisible());
  assert(await page.locator('#practice-shell>nav').isVisible());
  assert(await page.locator('#battle>.battle-top').isVisible(),'restore the ordinary phase/turn header on exit');
  console.log('Fullscreen '+mode+': actual fast input, settings pause/resume and exit PASS');
}

async function checkWidth(browser, origin, party, opponent, width, fullscreenMode='') {
  const context = await browser.newContext({viewport: {width, height: 844}, isMobile: true, hasTouch: true,
    reducedMotion: width===320?'reduce':'no-preference'});
  const page = await context.newPage();
  // This legacy queue/timing flow deliberately selects immediate charged moves.
  // The separate swipe flow verifies the real default and saved overrides.
  await page.addInitScript(()=>localStorage.setItem('battle-ui-swipe-default','off'));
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
    OscillatorNode.prototype.start=function(...args){
      if(this.type!=='triangle')window.hitAudio++;
      return start.apply(this,args);
    };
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
    if(width===320){
      const link=origin+'/app/team-battle#party='+encodeURIComponent(party);
      await page.goto(link+'&revision=99');
      await page.reload();
      await page.locator('#status').filter({hasText:'保存パーティが更新されました'}).waitFor();
      assert.equal(await page.locator('#own').inputValue(),'');
      assert(await page.locator('#battle').isHidden());
      await page.goto(link+'&revision=1');
      await page.reload();
      await page.waitForFunction(id=>document.querySelector('#own').value===id,party);
      assert.equal(await page.locator('#own-source').inputValue(),'saved');
      assert(await page.locator('#battle').isHidden());
    }
    await page.locator('#own').selectOption(party);
    assert.equal(await page.locator('#timer-seconds').inputValue(), '90');
    assert.equal(await page.locator('#cpu-mode').inputValue(),'random');
    if(width===320){
      await page.evaluate(id=>localStorage.setItem('pokemoniv-practice-party-recent-v1',
        JSON.stringify([{id,at:Date.now()}])),party);
      await page.goto(origin+'/app/team-battle');
      await page.waitForFunction(id=>document.querySelector('#own').value===id,party);
    }
    await page.locator('#settings-open').click();
    await page.locator('#scene-sound').uncheck(); // Isolate fast-hit counts from countdown and other sounds.
    await page.locator('#settings-close').click();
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
      const [preview, startRequest, saved] = await Promise.all([
        clickAndRead('#start', 'start'),
        page.waitForRequest(origin + prefix + 'start'),
        context.request.post(origin + '/app-api/party/get', {data:{id:party}}),
      ]);
      assert.equal(saved.status(), 200);
      const {members} = await saved.json();
      const keys=['species','fast','charged1','charged2','atk','def','hp','level_override'];
      const project = rows => rows.map(row=>Object.fromEntries(keys.filter(k=>row[k]!=null).map(k=>[k,row[k]])));
      assert.deepEqual(project(startRequest.postDataJSON().own_members), project(members));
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

    await page.locator('#cpu-mode').selectOption('manual'); // Fixed opposing roster for the existing battle fixture.
    const initial = await clickAndRead('#start', 'start');
    assert.equal(initial.status, 'select_three');
    await page.locator('#preview-enemy li').last().waitFor();
    assert.equal(await page.locator('#picks li').count(),6);
    assert.equal(await page.locator('#preview-enemy li').count(),6);
    assert(await page.evaluate(()=>{
      const own=[...document.querySelectorAll('#picks li')],cpu=[...document.querySelectorAll('#preview-enemy li')];
      return own.every((row,i)=>Math.abs(row.getBoundingClientRect().top-cpu[i].getBoundingClientRect().top)<1);
    }),'Both parties share the corresponding row even with unequal move disclosure');
    assert.deepEqual(await page.evaluate(()=>{
      const n=1900000000000,known=new Map([['a',1],['b',1]]);
      const mk=(id,at)=>({id,at});
      return [recentPartyId([mk('a',n-10),mk('b',n-20),mk('b',n-30)],known,n),
        recentPartyId([mk('gone',n),mk('a',n-3600000000),mk('b',n+1)],known,n),
        recentPartyId([mk('a',n-20),mk('b',n-10)],known,n)];
    }),['b','','b']);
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
    const field=await page.locator('.field-plane').boundingBox();
    assert(actionsBox.y>ownBox.y && actionsBox.y+actionsBox.height<=field.y+field.height+1,'Charge actions remain inside the lower battle field');
    const ring=page.locator('#actions .move-gauge:visible').first();
    const ringBox=await ring.boundingBox();
    assert(Math.abs(ringBox.width-ringBox.height)<=2 && ringBox.width>=54,'Charge gauge keeps the reference circular silhouette');
    assert.equal(await ring.evaluate(el=>getComputedStyle(el).borderTopLeftRadius),'50%');
    const meters=await Promise.all(['#own-hp','#enemy-hp'].map(id=>page.locator(id).boundingBox()));
    assert(meters[0].y>meters[1].y && meters[0].x<meters[1].x,'HP in front of the two fighters, not in the top team cards');
    assert(meters.every(x=>x.width>70&&x.height>=8),'visible mobile HP tracks are not hairlines');
    if(fullscreenMode){await checkFullscreenBattle(page,context,prefix,fullscreenMode);return;}
    assert.equal(await page.locator('.arena.own #settings-in-battle #settings-open').count(),1);
    await page.locator('#settings-open').click();
    const canFullscreen=await page.evaluate(()=>document.fullscreenEnabled);
    await page.locator('#fullscreen-toggle').click();
    await page.waitForFunction(()=>document.querySelector('#practice-shell').dataset.immersive==='true');
    if(canFullscreen)assert.equal(await page.evaluate(()=>document.fullscreenElement?.id),'battle');
    assert(await page.evaluate(()=>!settings.open&&pausedAt===null));
    assert(await page.locator('.practice-head').isHidden());
    await page.locator('#settings-open').click();
    await page.locator('#menu-end-battle').waitFor();
    await page.locator('#fullscreen-toggle').click();
    await page.waitForFunction(()=>document.querySelector('#practice-shell').dataset.immersive==='false');
    assert(await page.evaluate(()=>!settings.open&&pausedAt===null));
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
    // Exiting fullscreen can change viewport and scroll offsets. Compare all
    // bounds from the same restored layout rather than mixing samples.
    const switchBox=await switchRail.boundingBox();
    const restoredEnemy=await enemyFighter.boundingBox();
    const restoredActions=await page.locator('#actions').boundingBox();
    assert(switchBox.x>restoredEnemy.x+restoredEnemy.width/2&&switchBox.y<restoredActions.y,
      'switch rail sits on the right of the field after fullscreen exit');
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
    const center=page.locator('#battle-center');
    assert.equal(await center.textContent(),'2');
    assert.equal(await center.getAttribute('data-cue'),'countdown');
    const middle=await center.boundingBox(),stage=await page.locator('.arena-stage').boundingBox();
    assert(Math.abs((middle.x+middle.width/2)-(stage.x+stage.width/2))<2);
    assert(Math.abs((middle.y+middle.height/2)-(stage.y+stage.height/2))<2);
    await page.clock.fastForward(1850);
    assert.equal(stepActions.length,0,'opening must not send a tactical action');
    assert.equal(await center.textContent(),'1');
    state=await advanceClock(151);
    assert.equal(await center.textContent(),'GO');
    assert.equal(state.revision,firstRevision+1);
    assert.equal(stepActions.at(-1),'wait');
    assert.equal(await page.locator('#autotap').isChecked(),false);
    assert.equal(await page.locator('#actions button[data-action=wait]').count(),0);
    await page.locator('#settings-open').click();
    await page.locator('#battle-sound').uncheck();
    await page.locator('#settings-close').click();
    state=await advanceClock(510);
    assert.equal(stepActions.at(-1),'wait');
    const midRevision=state.revision;
    state=await clickAndRead('#restart-battle','restart');
    assert.equal(state.revision,midRevision+1);
    assert.deepEqual(state.observation.own.team.map(row=>row.species),
      [4,1,0].map(i=>initial.observation.own_six[i].species));
    await page.locator('#battle-center[data-cue=countdown]').filter({hasText:/^2$/}).waitFor();
    const beforeRestartTick=stepActions.length;
    await page.clock.fastForward(1850);
    assert.equal(stepActions.length,beforeRestartTick);
    state=await advanceClock(151);
    const beforeInfo=(await motion()).length;
    const countsOpt=page.locator('[data-show=counts]');
    await page.locator('#settings-open').click();
    const beforeLanguage=stepActions.length;
    await page.locator('#practice-language').selectOption('en');
    assert.match(await page.locator('#settings-title').textContent(),/Battle Settings/);
    assert.match(await page.locator('#recall-title').textContent(),/Recall the bench Pokémon/);
    assert.match(await page.locator('#fast-count-title').textContent(),/One-turn fast attack counting result/);
    assert.equal(await page.locator('html').getAttribute('lang'),'en');
    await page.clock.fastForward(1000);
    assert.equal(stepActions.length,beforeLanguage,'settings must pause the battle');
    await page.locator('#practice-language').selectOption('ja');
    assert.equal(await page.locator('html').getAttribute('lang'),'ja');
    assert.match(await page.locator('#recall-title').textContent(),/控えのゲージとHP/);
    assert.match(await page.locator('#fast-count-title').textContent(),/1ターン技のカウント結果/);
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

    const activeEnemy=frame=>frame.observation?.opponent.revealed.find(r=>r.species===frame.observation.opponent.active_species);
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
      if(prior.observation.opponent.active_species===state.observation?.opponent.active_species&&activeEnemy(state)?.hp_bucket_5pct<activeEnemy(prior)?.hp_bucket_5pct){
        await page.waitForFunction(({hp_bucket_5pct:hp,fainted})=>{
          const value=document.getElementById('enemy-hp').value;
          return hp===0&&!fainted?value>0&&value<5:value===hp*5;
        },activeEnemy(state));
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
      assert(observations.some(row=>row[1]==='hit'),'fast damage animates');
      assert(!observations.some(row=>row[1]==='charge'),'charged moves do not animate');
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
    for(const [i,row] of initial.observation.own_six.slice(0,3).entries()){
      const slot=page.locator('#quick-own-slots .slot-species').nth(i);
      await slot.fill(row.species);
      await slot.dispatchEvent('change');
    }
    await page.locator('#quick-opponent').selectOption('saved');
    assert.equal(await page.locator('#quick-source-note strong').textContent(),'実戦の遭遇率：不明');
    const pick=page.locator('#quick-saved');
    await pick.selectOption({label:'Saved three A'});
    assert(!(await page.locator('#quick-start').isDisabled()));
    await page.locator('#quick-opponent').selectOption('saved-random');
    const draw=page.locator('#quick-draw');
    await draw.getByLabel('Saved three A',{exact:true}).check();
    await draw.getByLabel('Saved three B',{exact:true}).check();
    await page.locator('#quick-draw-seed').fill('123');
    assert(!(await page.locator('#quick-start').isDisabled()));
    if(width===320){
      const study=await clickAndRead('#quick-start','start');
      assert.equal(study.observation.opponent.revealed.length,1);
      assert(await page.locator('#quick-source-note').isHidden());
      await clickAndRead('#close','close');
      await page.locator('#setup').waitFor({state:'visible'});
    }
    await page.locator('#quick-opponent').selectOption('mirror');
    if (width === 390) {
      await page.locator('#practice-format').selectOption('quick');
      assert(await page.locator('#six-setup').isHidden());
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
      await page.locator('#battle-center[data-cue=countdown]').filter({hasText:/^2$/}).waitFor();
      const switched=await advanceClock(2001);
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
        resetRecall();
        sample(recall,0,a,[],[]);
        sample(recall,2,a,events.slice(0,3),visible);
        sample(recall,3,b,events,visible);
        if(recall.question) throw Error('a skipped revision must not produce a question');
        resetRecall();
        sample(recall,0,a,[],[]);
        sample(recall,1,a,events.slice(0,3),visible);
        sample(recall,0,a,[],[]);
        sample(recall,2,b,events,visible);
        if(recall.question?.energy!==1) throw Error('out-of-order duplicate must not invalidate proven observation');
        recall.question=question;
        current={battle_id:'synthetic-recall',mode:'quick_three',status:'terminated',
          result:{outcome:'self_ko_win',turns:9,elapsed_ms:4500}};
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
    assert.deepEqual(errors, []);
    console.log(width + 'px: ' + state.result.outcome + ' after ' + state.revision + ' revisions');
  } finally {
    await context.close();
  }
}

// Run the opt-in path through the same authenticated gateway and native engine.
async function checkFastCount(browser, origin, width, fault = null) {
  const context=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true});
  const page=await context.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const prefix='/app-api/team-battle/';
  const responseFor=op=>page.waitForResponse(r=>r.url()===origin+prefix+op);
  async function respond(op,action) {
    const [response]=await Promise.all([responseFor(op),action()]);
    assert.equal(response.status(),200);
    return response.json();
  }
  const click=(selector,operation)=>respond(operation,()=>page.locator(selector).click());
  try {
    const session=await context.request.post(origin+'/app-api/session',
      {headers:{Authorization:'Bearer '+key},data:{}});
    assert.equal(session.status(),200);
    await page.goto(origin+'/app/party');
    await page.getByRole('link',{name:'練習対戦'}).click();
    await page.locator('#setup').waitFor();
    await page.locator('#practice-format').selectOption('quick');
    const target=page.locator('#fast-count-side');
    await page.locator('#fast-count-setup summary').click();
    assert.equal(await target.inputValue(),'','exercise must default off');
    const soloLink=page.locator('#fast-count-solo');
    assert.equal(await soloLink.getAttribute('href'),'/practice/fast-count/');
    const [solo]=await Promise.all([context.waitForEvent('page'),soloLink.click()]);
    await solo.getByRole('heading',{name:'1ターン技を数える',exact:true}).waitFor();
    assert.equal(new URL(solo.url()).pathname,'/practice/fast-count/');
    await solo.close();
    assert.equal(await target.inputValue(),'','standalone drill must not change the battle setup');
    for(const [i,species] of ['quagsire','clodsire','azumarill'].entries()){
      const slot=page.locator('#quick-own-slots .slot-species').nth(i);
      await slot.fill(species);
      await slot.dispatchEvent('change');
    }
    const side=width===320?'self':'opponent';
    await target.selectOption(side);
    let starts=0;
    page.on('request',request=>{if(request.url()===origin+prefix+'start') starts++;});
    const fast=page.locator('#quick-own-slots .slot-fast').first();
    await fast.selectOption('MUD_SHOT');
    await page.locator('#quick-start').click();
    await page.getByText(/練習対象の先発には1ターン/).waitFor();
    assert.equal(starts,0,'invalid choice must not start a match');
    await fast.selectOption('WATER_GUN');
    await page.locator('#settings-open').click();
    await page.locator('[data-show=counts]').check();
    await page.locator('#settings-close').click();
    await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now()+10000));
    let state=await click('#quick-start','start');
    assert.equal(starts,1);
    assert.equal(state.status,'battle');
    await page.locator('#battle').waitFor();
    assert(await page.locator('#fast-count-result').isHidden(),'never show an answer during play');
    assert(await page.locator('#enemy-count').isHidden(),'existing numeric counters do not reveal the quiz');
    assert(await page.locator('.move-remaining').first().isHidden());
    await page.locator('#battle-center[data-cue=countdown]').filter({hasText:/^2$/}).waitFor();
    const restarted=await click('#restart-battle','restart');
    assert.equal(restarted.battle_id,state.battle_id);
    assert.equal(restarted.revision,state.revision+1);
    state=restarted;
    await page.locator('#battle-center[data-cue=countdown]').filter({hasText:/^2$/}).waitFor();
    await page.clock.fastForward(1500);
    await page.locator('#autotap').check();
    let cursor=0,hits=0,sealed=false;
    if(fault){
      let accepted;
      if(fault==='hidden'){
        await page.evaluate(()=>{
          Object.defineProperty(document,'hidden',{configurable:true,get:()=>Boolean(window.testBackgrounded)});
        });
      }
      await page.route(origin+prefix+'step',async route=>{
        const upstream=await route.fetch();
        assert.equal(upstream.status(),200);
        accepted=await upstream.json();
        if(fault==='lost-reply') await route.abort('failed');
        else {
          await page.evaluate(()=>{window.testBackgrounded=true;});
          await route.fulfill({response:upstream});
        }
      },{times:1});
      const recovered=await respond(fault==='lost-reply'?'state':'step',()=>page.clock.fastForward(510));
      assert.equal(recovered.revision,state.revision+1);
      assert.deepEqual(recovered,accepted);
      await page.locator('#close:enabled').waitFor();
      const first=recovered.observation.recent_events;
      assert(first.every(e=>e.kind==='fast'));
      assert.equal(first.filter(e=>e.actor===side&&e.move_id==='WATER_GUN'&&e.species==='quagsire').length,1);
      assert.equal(await page.locator('.hit-spark[data-visible="true"]').count(),0);
      assert(await page.locator('#fast-count-result').isHidden());
      cursor=Math.max(...first.map(e=>e.seq));
      hits=1;
      state=recovered;
      if(fault==='hidden'){
        await page.evaluate(()=>{
          delete document.hidden;
          document.dispatchEvent(new Event('visibilitychange'));
        });
      }
    }
    for(let i=0;i<220&&state.status==='battle';i++){
      await page.locator('#close:enabled').waitFor();
      const {phase,legal_actions:legal}=state.observation;
      const replace=legal.find(action=>action.startsWith('switch_'));
      const charge=legal.find(action=>action.startsWith('charge_'));
      if(phase==='shield'&&legal.includes('shield_no')){
        state=await click('#actions button[data-action="shield_no"]','step');
      }else if(phase==='replace'&&replace){
        state=await click('#field-switch button[data-action="'+replace+'"]','step');
      }else{
        if(!sealed&&hits>=(fault?2:1)&&replace) await page.locator('#field-switch button[data-action="'+replace+'"]').click();
        else if(charge) await page.locator('#actions button[data-action="'+charge+'"]').click();
        state=await respond('step',()=>page.clock.fastForward(510));
      }
      if(!sealed&&state.observation){
        for(const e of state.observation.recent_events.filter(e=>e.seq>cursor)){
          cursor=e.seq;
          if(e.kind!=='fast'){sealed=true;break;}
          if(e.actor===side&&e.species==='quagsire'&&e.move_id==='WATER_GUN') hits++;
        }
        if(['shield','replace'].includes(state.observation.phase)) sealed=true;
      }
    }
    assert.equal(state.status,'terminated');
    assert(sealed&&hits>0,'the test must encounter both hits and a public boundary');
    const form=page.locator('#fast-count-form');
    await page.locator('#fast-count-result').waitFor();
    if(fault){
      assert.equal(hits,2);
      await page.locator('#fast-count-feedback').filter({hasText:'採点しません'}).waitFor();
      assert(await form.isHidden());
      assert(!/実際の命中|誤差/.test(await page.locator('#fast-count-feedback').textContent()));
      const again=await click('#rematch','rematch');
      assert.equal(again.status,'battle');
      assert(await page.locator('#fast-count-result').isHidden());
      await click('#close','close');
      assert.deepEqual(errors,[]);
      console.log(width+'px '+side+' count '+fault+': match continues, hidden hit not graded');
      return;
    }
    await form.waitFor();
    assert(await page.getByRole('button',{name:'勝ち方・もっと楽に勝つ手を調べる'}).isVisible());
    assert.equal(await page.locator('#fast-count-feedback').textContent(),'');
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.locator('#fast-count-guess').fill(String(hits+(width===390?2:0)));
    await page.locator('#fast-count-submit').click();
    const feedback=page.locator('#fast-count-feedback');
    assert.equal(await feedback.textContent(),
      (width===320?'正解！':'')+'実際の命中：'+hits+'回 · 誤差：'+(width===390?'+2':'0')+'回');
    assert(await form.isHidden());
    const again=await click('#rematch','rematch');
    assert.equal(again.status,'battle');
    assert(await page.locator('#fast-count-result').isHidden(),'rematch returns to normal battle');
    await click('#close','close');
    assert.equal(await target.inputValue(),'');
    assert.deepEqual(errors,[]);
    console.log(width+'px count '+side+': '+hits+' confirmed one-turn hits');
  }finally{await context.close();}
}

async function checkChargeSwipe(browser,origin,profile='normal',fullscreen=false){
  const charged={normal:'SWIFT',steel:'DOUBLE_IRON_BASH',dragon:'DRAGON_PULSE',fairy:'MOONBLAST'}[profile];
  const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const page=await context.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const prefix=origin+'/app-api/team-battle/';
  let sent=[];
  page.on('request',r=>{if(r.url()===prefix+'step')sent.push(r.postDataJSON().action);});
  try{
    assert.equal((await context.request.post(origin+'/app-api/session',
      {headers:{Authorization:'Bearer '+key},data:{}})).status(),200);
    await page.goto(origin+'/app/team-battle');
    await page.locator('#setup').waitFor();
    assert.equal(await page.locator('#swipe-opt').isChecked(),true);
    if(profile==='normal'){
      await page.click('#settings-open');await page.uncheck('#swipe-default');
      assert.equal(await page.locator('#swipe-opt').isChecked(),false);
      await page.reload();await page.locator('#setup').waitFor();
      assert.equal(await page.locator('#swipe-opt').isChecked(),false);
      await page.click('#settings-open');await page.check('#swipe-default');
      assert.equal(await page.locator('#swipe-opt').isChecked(),true);
      await page.click('#settings-close');
      await page.reload();await page.locator('#setup').waitFor();
      assert.equal(await page.locator('#swipe-opt').isChecked(),true);
    }
    await page.locator('#practice-format').selectOption('quick');
    for(const [i,species] of ['wigglytuff','clodsire','fearow'].entries()){
      const slot=page.locator('#quick-own-slots .slot-species').nth(i);
      await slot.fill(species);await slot.dispatchEvent('change');
    }
    await page.locator('#quick-opponent').selectOption('custom');
    for(const [i,species] of ['azumarill','quagsire','skarmory'].entries()){
      const slot=page.locator('#quick-cpu-slots .slot-species').nth(i);
      await slot.fill(species);await slot.dispatchEvent('change');
    }
    await page.locator('#quick-own-slots .slot-c2').first().selectOption(charged);
    await page.clock.install();await page.clock.pauseAt(new Date(Date.now()+10000));
    await page.locator('#quick-start').click();
    await page.locator('#battle').waitFor();
    assert.equal(await page.locator('#swipe-opt').isChecked(),true);
    if(fullscreen){
      await page.locator('#settings-open').click();
      await page.locator('#fullscreen-toggle').click();
      await page.waitForFunction(()=>document.fullscreenElement?.id==='battle'&&!settings.open&&pausedAt===null);
    }
    assert.deepEqual(await page.evaluate(()=>[0,39,40,60,80,100].map(e=>chargeRounds(e,40))),
      [{rounds:0,nextPercent:0},{rounds:0,nextPercent:97.5},{rounds:1,nextPercent:0},
       {rounds:1,nextPercent:50},{rounds:2,nextPercent:0},{rounds:2,nextPercent:50}]);
    await page.locator('#autotap').check();
    for(let i=0;i<36;i++){
      const legal=await page.evaluate(()=>current.observation?.legal_actions||[]);
      if(legal.includes('charge_1'))break;
      const reply=page.waitForResponse(prefix+'step');
      if(legal.includes('shield_yes'))await page.locator('[data-action=shield_yes]').click();
      else await page.clock.fastForward(i===0?2001:510);
      const got=await reply;assert.equal(got.status(),200);
      const st=await got.json();await page.waitForFunction(r=>current.revision===r&&!busy,st.revision);
    }
    await page.locator('[data-action=charge_1]').click();
    const before=sent.length;
    await page.clock.fastForward(510);
    const board=page.locator('#swipe-board');
    await board.waitFor();
    assert.equal(sent.length,before,'no turn or damage is sent before the timed gesture');
    await board.scrollIntoViewIfNeeded();
    assert.equal(await board.getAttribute('data-profile'),profile);
    if(profile==='normal'){
      const got=await page.evaluate(()=>{
        const result={};
        for(const k of Object.keys(swipeTraits)){
          const samples=[];
          for(let i=0;i<24;i++){
            const arc=[];
            for(let t=0;t<4750;t+=10){
              const v=swipeTarget(i,t,320,440,k);
              if(v)arc.push([v.x,v.y,v.radius]);
            }
            if(!arc.length||arc.some(([x,y,r])=>![x,y,r].every(Number.isFinite)||x<0||y<0||x>320||y>440||r*360/320<(k==='fairy'?7.9:23.9)||r*360/320>55))return null;
            samples.push([arc[0],arc.at(-1)]);
          }
          result[k]=samples;
        }
        return result;
      });
      assert.equal(Object.keys(got).length,18);
      assert.equal(new Set(Object.values(got).map(v=>JSON.stringify(v))).size,18);
    }
    assert.deepEqual(await page.evaluate(()=>{
      const c={x:100,y:100,radius:24}, at=(x,y,time)=>({x,y,time});
      const held=[{stamp:10,targets:[c]}], appeared=[{stamp:10,targets:[null]},{stamp:70,targets:[c]}];
      function hit(frames,before,next){
        const svp={frames,hits:new Set()};hitDrawnSwipe(svp,before,next,8);return svp.hits.size;
      }
      return [
        hit(held,at(100,131,270),at(100,131,271)), // actually visible during a held frame
        hit(held,at(100,133,270),at(100,133,271)), // same 8px tolerance
        hit(held,at(60,100,40),at(140,100,55)), // movement crossing, no tap inside
        hit(appeared,at(50,100,40),at(170,100,75)), // do not hit before first rendered interval
        hit([...held,{stamp:70,targets:[null]}],at(50,100,71),at(170,100,90)), // no hit once removed
      ];
    }),[1,0,1,0,0]);
    if(profile==='fairy'){
      const pulse=await page.evaluate(()=>{
        const states=[0,310,620].map(t=>swipeTarget(0,t,360,520,'fairy'));
        return {sameCentre:states.every(s=>s.x===states[0].x&&s.y===states[0].y),
          diameters:states.map(s=>s.radius*2), retires:swipeTarget(0,621,360,520,'fairy')===null,
          lastTime:fairySwipeStart(23)+FAIRY_SWIPE_LIFE_MS};
      });
      assert.deepEqual(pulse,{sameCentre:true,diameters:[16,79,21],retires:true,lastTime:4712});
    }
    await page.evaluate(()=>{
      window.swipeAudioAccepted=0;
      const original=battleSfx.play.bind(battleSfx);
      battleSfx.play=(context,kind,options)=>{
        const accepted=original(context,kind,options);
        if(accepted&&kind==='swipe')window.swipeAudioAccepted++;
        return accepted;
      };
    });
    await page.clock.runFor(profile==='normal'?910:profile==='fairy'?1140:875);
    const target=page.locator('.swipe-target:visible').first();
    const position=await target.boundingBox();
    assert(position.width>=(profile==='steel'?30:40)&&position.width<=100);
    const cdp=await context.newCDPSession(page);
    const x=position.x+position.width/2,y=position.y+position.height/2;
    // Normal: stay just outside the visible disk but inside the touch allowance.
    const touchY=profile==='normal'?y+position.width/2+3:y;
    await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:x-4,y:touchY}]});
    if(profile!=='normal')await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x+4,y:touchY}]});
    await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await page.clock.runFor(35);
    const hitCount=Number(await board.getAttribute('data-hit-count'));
    assert(profile==='dragon'?hitCount>=1&&hitCount<=3:hitCount===1);
    if(profile==='normal')assert.equal(await page.evaluate(()=>window.swipeAudioAccepted),1,'one audible cue for the accepted touch, no replay on touchend');
    const result=page.waitForResponse(prefix+'step');
    await page.clock.fastForward(5000);
    assert.equal((await result).status(),200);
    await board.waitFor({state:'hidden'});
    assert.equal(sent[before],'charge_1:'+hitCount,'the gesture score reaches the real engine only after the timer');
    assert.deepEqual(errors,[]);
    if(fullscreen){
      assert.equal(await page.evaluate(()=>document.fullscreenElement?.id),'battle');
      await page.locator('#settings-open').click();
      await page.locator('#fullscreen-toggle').click();
      await page.waitForFunction(()=>!document.fullscreenElement&&!settings.open&&pausedAt===null);
    }
    console.log('390px '+profile+'-type swipe'+(fullscreen?' in full screen':'')+': touch, dedupe, timer freeze and authenticated engine submission PASS');
  }finally{await context.close();}
}

async function checkChargedCenter(browser,origin,width,swipe,full){
 const route=origin+'/app-api/team-battle/';
 const ctx=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true,reducedMotion:'reduce'}),p=await ctx.newPage();
 const errs=[],sent=[];
 p.on('pageerror',e=>errs.push(e.message)); p.on('request',r=>{if(r.url()===route+'step')sent.push(r.postDataJSON().action);});
 try {
  if(!swipe)await p.addInitScript(()=>localStorage.setItem('battle-ui-swipe-default','off'));
  const signed=await ctx.request.post(origin+'/app-api/session',{headers:{Authorization:'Bearer '+key},data:{}});assert.equal(signed.status(),200);
  await p.goto(origin+'/app/team-battle');await p.locator('#setup').waitFor();await p.locator('#practice-format').selectOption('quick');
  for(const [selector,ids] of [['#quick-own-slots',['wigglytuff','clodsire','fearow']],['#quick-cpu-slots',['azumarill','quagsire','skarmory']]]){
   if(selector==='#quick-cpu-slots')await p.locator('#quick-opponent').selectOption('custom');
   for(const [i,species] of ids.entries()){const slot=p.locator(selector+' .slot-species').nth(i);await slot.fill(species);await slot.dispatchEvent('change');}
  }
  await p.locator('#quick-own-slots .slot-c2').first().selectOption('SWIFT');
  await p.clock.install();await p.clock.pauseAt(new Date(Date.now()+10000));
  await p.locator('#quick-start').click();await p.locator('#battle').waitFor();
  const live=()=>p.evaluate(()=>structuredClone(current));
  const box=()=>p.evaluate(()=>{
   const center=$('battle-center'),board=$('swipe-board'),r=$('.not-an-id'),z=center.getBoundingClientRect(),
     stage=document.querySelector('.arena-stage').getBoundingClientRect();
   const topLayers=document.elementsFromPoint(stage.x+stage.width/2,stage.y+stage.height/2).slice(0,5).map(el=>el.id||el.className);
   return {center:center.textContent,show:!center.hidden,cue:center.dataset.cue,board:!board.hidden,swipeName:$('swipe-status').textContent,
     stacking:[getComputedStyle(center).zIndex,getComputedStyle(board).zIndex],topLayers,box:[z.x,z.y,z.width,z.height],stage:[stage.x,stage.y,stage.width,stage.height],pointer:getComputedStyle(center).pointerEvents,
     enemy:Math.round($('enemy-hp').value),own:Math.round($('own-hp').value),fs:document.fullscreenElement?.id??null};
  });
  const advanced=async(act)=>{
   const wait=p.waitForResponse(r=>r.url()===route+'step');
   await act();const got=await wait;
   assert.equal(got.status(),200,await got.text());
   const value=await got.json();await p.waitForFunction(rev=>current.revision===rev&&!busy,value.revision);
   return value;
  };
  await p.locator('#settings-open').click();
  await p.locator('[data-show="lastmove"]').uncheck();
  await p.locator('#diagnostics-capture').check();
  if(full){await p.locator('#fullscreen-toggle').click();await p.waitForFunction(()=>document.fullscreenElement?.id==='battle'&&!settings.open);}
  else await p.locator('#settings-close').click();
  assert.equal(await p.locator('#swipe-opt').isChecked(),swipe);
  await p.locator('#autotap').check();
  let self=null,enemy=null,state=await live(),chargeLeads=null,oldRender=null;
  for(let i=0;i<36&&(!self||!enemy);i++){
   const view=state.observation;if(!view)break;
   const maxSeq=view.recent_events.filter(x=>x.kind!=='charge_announced').at(-1)?.seq??0;
   const legal=view.legal_actions;let after,rawBefore=await box();
   if(legal.includes('shield_yes')){
    assert.match(await p.locator('#prompt').textContent(),/相手がスペシャル技/);
    if(rawBefore.cue==='charged'){
      // An own settlement and an opponent shield prompt may share a revision.
      assert.match(rawBefore.center,/自分：.*Swift/);
      await p.clock.runFor(900);
      assert.equal((await live()).revision,state.revision,'shield and ordinary turn remain distinct');
      rawBefore=await box();
    }
    const announce=view.recent_events.filter(x=>x.kind==='charge_announced').at(-1);
    assert(announce&&!('move_id'in announce));
    oldRender=await p.evaluate(()=>structuredClone(lastVisual));
    after=await advanced(()=>p.locator('[data-action='+((width===320)?'shield_no':'shield_yes')+']').tap());
    const settled=after.observation?.recent_events.find(e=>e.seq>maxSeq&&e.kind==='charged'&&e.actor==='opponent');
    if(settled&&!enemy)enemy={phase:rawBefore,seq:announce.seq,outcome:await box(),
      observed: {seq:settled.seq,move:settled.move_id,shielded:settled.shielded,
       ownBefore:view.own.team[view.own.active_slot].hp,ownAfter:after.observation.own.team[after.observation.own.active_slot].hp}};
   }else if(!self&&legal.includes('charge_1')){
    const pre=view.opponent.revealed.find(e=>e.species===view.opponent.active_species)?.hp_bucket_5pct;
    await p.locator('[data-action=charge_1]').tap();
    if(swipe){
     const before=sent.length,rev=state.revision;
     await p.clock.runFor(530);await p.locator('#swipe-board').waitFor();
     await p.clock.runFor(50);chargeLeads={lead:await box(),actionsDuringLead:sent.length-before};
     assert.equal((await live()).revision,rev);assert.equal(sent.length,before);
     await p.clock.runFor(920);chargeLeads.active=await box();assert.equal((await live()).revision,rev);
     after=await advanced(()=>p.clock.runFor(4780));
     assert(/^charge_1:[0-9]+$/.test(sent.at(-1)),JSON.stringify(sent.slice(-5)));
    }else{after=await advanced(()=>p.clock.runFor(510));assert.equal(sent.at(-1),'charge_1');}
    const committed=after.observation?.recent_events.find(e=>e.seq>maxSeq&&e.kind==='charged'&&e.actor==='self');
    if(committed){
      const post=after.observation.opponent.revealed.find(e=>e.species===view.opponent.active_species)?.hp_bucket_5pct;
      self={outcome:await box(),observed:{seq:committed.seq,move:committed.move_id,shielded:committed.shielded,enemyBefore:pre,enemyAfter:post}};
    }else assert(after.observation?.phase==='shield'||after.status!=='battle','charge was not settled or interrupted by a public prompt');
   }else if(view.phase==='replace'){
    const action=legal.find(x=>x.startsWith('switch_'));assert(action);
    after=await advanced(()=>p.locator('[data-action='+action+']').tap());
   }else after=await advanced(()=>p.clock.runFor(i===0?2010:510));
   state=after;
  }
  assert(self?.observed?.move==='SWIFT',JSON.stringify({self,actions:sent.slice(-20),status:state.status,turn:state.observation?.turn}));
  assert(enemy?.observed?.move,JSON.stringify({enemy,actions:sent.slice(-20),status:state.status,turn:state.observation?.turn}));
  assert.deepEqual(errs,[]);
  const diagnostics=await p.evaluate(()=>{
   const data=diag?.copyText()??'';
   return {length:data.length,chargeButton:data.includes('charge_button'),settled:data.includes('charged'),hasGameId:data.includes(current.battle_id)};
  });
  assert(diagnostics.length>0&&!diagnostics.hasGameId);
  assert.equal(enemy.phase.cue,'incoming');
  assert.match(enemy.phase.center,/^相手がスペシャル技！$/,'do not reveal the opposing move before shielding');
  assert.match(self.outcome.center,/自分：.*Swift/);
  assert.match(enemy.outcome.center,/相手：.*Ice Beam/);
  for(const result of [self,enemy]){
   assert(result.outcome.show&&result.outcome.cue==='charged');
   assert.equal(result.outcome.center.includes('シールド'),result.observed.shielded);
   assert.equal(result.outcome.pointer,'none');
   const [x,y,w,h]=result.outcome.box,[sx,sy,sw,sh]=result.outcome.stage;
   assert(Math.abs(x+w/2-sx-sw/2)<2);
   assert(Math.abs(y+h/2-sy-Math.max(.23*sh,116))<3);
   if(full)assert(x>=0&&x+w<=width&&y>=0&&y+h<=844);
  }
  if(swipe){
   assert.equal(chargeLeads.actionsDuringLead,0);
   assert.equal(chargeLeads.lead.swipeName,'Swift');
   assert.equal(chargeLeads.active.swipeName,'');
   assert.equal(chargeLeads.active.show,false,'no caption overlapping active swipe targets');
   assert.equal(chargeLeads.active.topLayers[0],'swipe-board');
  }
  assert.equal(enemy.observed.shielded,full);
  assert(enemy.observed.ownBefore-enemy.observed.ownAfter>(full?0:1));
  // Rendering a settled name is independent of tactical pacing.
  await p.evaluate(()=>stopBattleClock());
  await p.clock.runFor(1000);
  assert.equal((await box()).center,enemy.outcome.center,'bounded caption not replaced by mid-frame passive render');
  await p.clock.runFor(720);
  assert.equal((await box()).show,false);
  await p.evaluate(async before=>{
   // Restore only the previous displayed cursor to model a lost response;
   // state() itself comes from the original authenticated engine session.
   lastVisual=before;centerChargeSeq=null;
   await syncState(current.battle_id);render();stopBattleClock();
  },oldRender);
  assert.equal((await box()).show,false,'recovery must not replay a prior charged caption');
  console.log(width+'px '+(full?'native fullscreen, swipe on':'normal, swipe off')+
   ': both confirmed names, incoming secrecy, shield result, position, hold, expiry and recovery PASS');
 }finally{await ctx.close();}
}

async function withNativeGateway(check,charged='',disguise=false,manual=false) {
  const server = spawn(process.env.PYTHON_BIN || 'python', ['-B', '-c', fixture], {
    env: {...process.env, PYTHONPATH: ['.', 'tests'].join(require('node:path').delimiter), PVP_API_KEY: key, AUTH0_DOMAIN: '', TEST_SWIPE_MOVE: charged,
      TEST_DISGUISE_BANNER: disguise?'1':'',TEST_MANUAL_ROSTERS:manual?'1':''},
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  let log = '';
  server.stderr.on('data', chunk => { log = (log + chunk).slice(-8000); });
  const lines = createInterface({input: server.stdout});
  try {
    const ready = await lines[Symbol.asyncIterator]().next();
    assert(!ready.done, log);
    await check(...ready.value.split(' '));
  } catch (error) {
    console.error(log);
    throw error;
  } finally {
    server.stdin.end();
    lines.close();
    if(server.exitCode===null) await new Promise(resolve=>server.once('close',resolve));
  }
}

async function checkPacketImpactDom(browser, width) {
  const context=await browser.newContext({viewport:{width,height:800},reducedMotion:'no-preference'});
  const page=await context.newPage();
const raw=readFileSync(join(__dirname,'..','pvpoke_team_battle_ui.py'),'utf8');
const cut=(a,b)=>raw.slice(raw.indexOf(a),raw.indexOf(b,raw.indexOf(a)));
const motifCode=readFileSync(join(__dirname,"..","practice","fast-count","fast-hit-visual.mjs"),"utf8")
  .replace("export function selectFastHitVisual(","function selectFastHitVisual(");
const actual=motifCode+"\n"+cut("function clearImpact(id)","function drawCenter()")+"\n"+cut("function packetFastImpacts(","function localPrompt(");
const css=cut(".hit-spark{","#hint-steps li");
const fixture=`
const $=id=>document.getElementById(id),impacts=new Map(),pendingSounds=new Map(),
  moves={A:{cooldown:500},BUBBLE:{cooldown:1500},CHARM:{cooldown:1500}};
const audio=[];const playAttack=(...args)=>audio.push(args);const openingAudioCycle=1;
let current={battle_id:'test',revision:0},lastVisual=null,pausedAt=null,fastSyncBoundary=null;
const showFighterEffect=()=>{},fighterIdentity=()=>{},showCenterMoves=()=>{},playBattleCue=()=>{},settleFastCount=()=>{};
const moveset=['A','BUBBLE','CHARM'].map((move_id,i)=>({kind:'fast',actor:'self',species:'own',move_id,seq:i+1,turn:i+1}));
function call(revision,turn,recent_events,enemy='enemy'){
  current.revision=revision;
  updateFighters({turn,recent_events,opponent:{active_species:enemy}},{species:'own',hp:100},{hp_bucket_5pct:100});
}
const visible=()=>Array.from(document.querySelectorAll('.hit-spark[data-visible="true"]'));
call(0,0,[]);call(1,3,[moveset[2],moveset[0],moveset[1]]);
`;
  try {
    await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now()+5000));
    await page.setContent('<!doctype html><style>.field{position:relative;width:100vw;height:600px}'+css+
      '</style><body><div class="field"><span id="hit-spark" class="hit-spark">✴</span>'+
      '<span id="hit-own" class="hit-spark" data-target="own">✴</span>'+
      '<span id="fighter-own"></span><span id="fighter-enemy"></span>'+
      '<span id="own-hit-label" hidden></span><span id="enemy-hit-label" hidden></span></div>'+
      '<script>'+actual+'\n'+fixture+'</script></body>');
    assert.equal(await page.evaluate(()=>visible().length),0);
    await page.evaluate(()=>call(1,3,moveset));
    const windup=await page.evaluate(()=>FAST_WINDUP_MS);
    for(const [symbol,trail,turns,duration] of [['✴',null,'1',180],['◯°','◦','3',240],['♥','♡','3',240]]){
      await page.clock.runFor(windup);
      assert.deepEqual(await page.evaluate(()=>visible().map(node=>[node.textContent,node.dataset.fastTrail??null,
        node.dataset.turns,node.getAnimations().length,node.getBoundingClientRect().width>0])),[[symbol,trail,turns,1,true]]);
      await page.clock.runFor(duration);
    }
    assert.equal(await page.evaluate(()=>audio.length),3);
    await page.evaluate(()=>{
      clearFastImpact();fastSyncBoundary={battle:'test',revision:2};
      call(2,4,[{...moveset[2],seq:4,turn:4}]);
    });
    await page.clock.runFor(500);
    assert.equal(await page.evaluate(()=>audio.length),3);
    await page.evaluate(()=>{
      const hit={...moveset[0],seq:5,turn:5};
      call(3,6,[hit,{...hit,seq:6,turn:6,actor:'opponent',kind:'faint'}]);
    });
    await page.clock.runFor(windup);
    assert(await page.evaluate(()=>$('hit-spark').textContent==='✴'&&!$('hit-spark').dataset.fastTrail&&
      !$('hit-spark').style.color&&audio.length===4));
    await page.evaluate(()=>call(4,7,[{...moveset[0],seq:7,turn:7},{seq:8,turn:7,kind:'switch',actor:'opponent'}],'replacement'));
    await page.clock.runFor(500);
    assert(await page.evaluate(()=>visible().length===0&&audio.length===4));
    console.log(width+'px sequential fast impacts PASS');
  } finally {await context.close();}
}

async function checkFastHitMotifsNative(browser,origin,width,reduced) {
  const ctx=await browser.newContext({viewport:{width,height:800},isMobile:true,hasTouch:true,
    reducedMotion:reduced?'reduce':'no-preference'});
  const page=await ctx.newPage(),route='/app-api/team-battle/';
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  try{
    const login=await ctx.request.post(origin+'/app-api/session',{headers:{Authorization:'Bearer '+key},data:{}});
    assert.equal(login.status(),200);
    await page.goto(origin+'/app/team-battle');await page.waitForFunction(()=>loaded&&!busy);
    await page.clock.install();await page.clock.pauseAt(new Date(Date.now()+5000));
    const rows=require('./fixtures/strategy_rows.json').map(({cp,level,...row})=>({...row,level_override:level}));
    const playerMembers=(reduced?[2,0,4]:[5,0,4]).map(i=>rows[i]);
    const cpuMembers=(reduced?[5,1,3]:[2,1,3]).map(i=>rows[i]);
    const created=await ctx.request.post(origin+route+'start',{headers:{Origin:origin},
      data:{quick_three:true,own_members:playerMembers,opponent_members:cpuMembers}});
    assert.equal(created.status(),200,await created.text());const opening=await created.json();
    await page.evaluate(async id=>{await syncState(id);beginOpening();render();},opening.battle_id);
    const pure=await page.evaluate(()=>typeof selectFastHitVisual==='function'&&!('motifs' in window));
    assert.equal(pure,true,'production HTML must include the private-scope visual adapter');
    const field=page.locator('#battle-tap');await field.scrollIntoViewIfNeeded();await field.tap();
    assert.equal(await page.locator('.hit-spark[data-visible="true"]').count(),0,'local press is not a hit');
    let state;let beforeResolve;
    for(let turn=1;turn<=3;turn++){
      if(turn===3)beforeResolve=await page.evaluate(()=>structuredClone(lastVisual));
      const next=page.waitForResponse(r=>r.url()===origin+route+'step');
      await page.clock.runFor(turn===1?2010:500);
      const res=await next;assert.equal(res.status(),200,await res.text());state=await res.json();
      await page.waitForFunction(revision=>!busy&&current.revision===revision,state.revision);
      if(turn<3)assert.equal(await page.locator('.hit-spark[data-visible="true"]').count(),0,'cannot render windup as hit');
    }
    const confirmed=state.observation.recent_events.filter(e=>e.kind==='fast');
    assert.deepEqual(confirmed.map(e=>[e.actor,e.move_id,e.turn]),
      [['self',playerMembers[0].fast,3],['opponent',cpuMembers[0].fast,3]]);
    const got=await page.evaluate(()=>['hit-spark','hit-own'].map(id=>{
      const hit=$(id),r=hit.getBoundingClientRect();
      return {visible:hit.dataset.visible,text:hit.textContent,trail:hit.dataset.fastTrail,turns:hit.dataset.turns,
        color:getComputedStyle(hit).color,trailGlyph:getComputedStyle(hit,'::after').content,
        anime:hit.getAnimations().length,
        inFrame:r.width>0&&r.height>0&&r.right>0&&r.x<innerWidth&&r.bottom>0&&r.y<innerHeight};
    }));
    const charm={visible:'true',text:'♥',trail:'♡',turns:'3',color:'rgb(255, 175, 225)',
      trailGlyph:'"♡"',anime:reduced?0:1,inFrame:true};
    const bubble={visible:'true',text:'◯°',trail:'◦',turns:'3',color:'rgb(139, 219, 255)',
      trailGlyph:'"◦"',anime:reduced?0:1,inFrame:true};
    assert.deepEqual(got,reduced?[bubble,charm]:[charm,bubble]);
    await page.clock.runFor(250);
    assert.equal(await page.locator('.hit-spark[data-visible="true"]').count(),0,'expiry unchanged');
    await page.evaluate(async previous=>{
      lastVisual=previous;await syncState(current.battle_id);render();stopBattleClock();
    },beforeResolve);
    assert.equal(await page.locator('.hit-spark[data-visible="true"]').count(),0,'state refresh must not re-animate old motifs');
    assert.deepEqual(errors,[]);
    const closed=await ctx.request.post(origin+route+'close',{headers:{Origin:origin},data:{battle_id:opening.battle_id}});
    assert.equal(closed.status(),200);
    console.log(width+'px real native confirmed CHARM/BUBBLE turn 3 with '+(reduced?'static reduced-motion ':'native animation ')+
      ': both sides, visibility, expiry and no recovery replay PASS');
  }finally{await ctx.close();}
}

async function checkFastInputAndHitFeedback(browser, origin, width, hold) {
  const context=await browser.newContext({viewport:{width,height:800},isMobile:true,hasTouch:true});
  const page=await context.newPage();
  const route='/app-api/team-battle/';
  try {
    const login=await context.request.post(origin+'/app-api/session',{
      headers:{Authorization:'Bearer '+key},data:{},
    });
    assert.equal(login.status(),200);
    await page.goto(origin+'/app/team-battle');
    await page.waitForFunction(()=>loaded&&!busy);
    await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now()+5000));
    const rows=require('./fixtures/strategy_rows.json').map(({cp,level,...row})=>({...row,level_override:level}));
    const created=await context.request.post(origin+route+'start',{headers:{Origin:origin},
      data:{quick_three:true,own_members:[0,2,3].map(i=>rows[i]),opponent_members:[1,4,5].map(i=>rows[i])}});
    assert.equal(created.status(),200);
    const opening=await created.json();
    await page.evaluate(async id=>{await syncState(id);beginOpening();render();},opening.battle_id);
    assert.equal(await page.locator('#autotap').isChecked(),false);
    const field=page.locator('#battle-tap');await field.scrollIntoViewIfNeeded();
    const p=await field.boundingBox(), x=p.x+p.width*.5,y=p.y+p.height*.34;
    assert.equal(await page.evaluate(([x,y])=>document.elementFromPoint(x,y)?.closest('button')?.id,[x,y]),'battle-tap');
    const cdp=await context.newCDPSession(page);
    const touch=async(type,point)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:point?[point]:[]});
    let state;
    for(let turn=1;turn<=8;turn++){
      if(hold){
        if(turn===1)await touch('touchStart',{x,y});
        if(turn===3){
          await touch('touchEnd');
          // This legacy compatibility event has neither pointerType nor device
          // metadata. It follows a completed press after that turn was sent.
          await field.evaluate(el=>el.dispatchEvent(new MouseEvent('click',{bubbles:true,detail:1})));
          assert(await page.evaluate(()=>queuedInput===null),'an untyped compatibility click cannot queue a second move');
        }
      }else if(turn%2){
        await touch('touchStart',{x,y});
        if(turn>=5)await touch('touchMove',{x:x+25,y:y+29});
        await touch('touchEnd');
      }
      const next=page.waitForResponse(r=>r.url()===origin+route+'step');
      await page.clock.runFor(turn===1?2010:500);
      const response=await next;
      assert.equal(response.status(),200);
      state=await response.json();
      await page.waitForFunction(r=>!busy&&current.revision===r,state.revision);
      if(turn===2){
        const hit=state.observation.recent_events.filter(e=>e.kind==='fast');
        assert.deepEqual(hit.map(e=>[e.actor,e.ui_hit_effect]), [
          ['self',{target_species:'clodsire',kind:'super'}],
          ['opponent',{target_species:'quagsire',kind:'resisted'}],
        ]);
        const pos=await page.evaluate(()=>['own','enemy'].map(side=>{
          const label=$(`${side}-hit-label`),a=label.getBoundingClientRect(),b=$(`${side}-hp`).getBoundingClientRect();
          return {text:label.textContent,hidden:label.hidden,gap:b.y-a.bottom,offset:Math.abs(a.x+a.width/2-b.x-b.width/2)};
        }));
        assert.deepEqual(pos.map(d=>d.text),['いまひとつ…','効果ばつぐん！']);
        assert(pos.every(d=>!d.hidden&&d.gap>=2&&d.gap<=4&&d.offset<.1),JSON.stringify(pos));
      }
    }
    const hits=state.observation.recent_events.filter(e=>e.kind==='fast');
    assert.equal(hits.filter(e=>e.actor==='self').length,hold?1:4);
    assert.equal(hits.filter(e=>e.actor==='opponent').length,4);
    await page.evaluate(()=>{pausedAt=performance.now();stopBattleClock();});
    await page.clock.runFor(1300);
    assert(await page.evaluate(()=>$('own-hit-label').hidden&&$('enemy-hit-label').hidden));
    const closed=await context.request.post(origin+route+'close',{headers:{Origin:origin},data:{battle_id:opening.battle_id}});
    assert.equal(closed.status(),200);
    console.log(width+'px '+(hold?'long touch':'moving touch')+': exactly one/turn & target health feedback PASS');
  }finally{await context.close();}
}

// Drive real native decisions through the production browser step handler.
// Keep the clock paused, since this regression concerns published rule metadata,
// not animation/touch timing (covered by the other tests in this file).
async function checkDisguiseBanner(browser,origin,width) {
  const context=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true,reducedMotion:'reduce'});
  const page=await context.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const route='/app-api/team-battle/', model='practice-disguise-v1';
  const banner=page.locator('#disguise-model'), enemy=page.locator('#active-enemy'), team=page.locator('#enemy-team');
  const member={species:'mimikyu',fast:'SHADOW_CLAW',charged1:'SHADOW_SNEAK',charged2:'PLAY_ROUGH',
    atk:4,def:14,hp:15,level_override:25};
  const rows=require('./fixtures/strategy_rows.json').map(({cp,level,...row})=>({...row,level_override:level}));
  const fit=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  async function uiResponse(op,action){
    const [response]=await Promise.all([page.waitForResponse(r=>r.url()===origin+route+op),action()]);
    assert.equal(response.status(),200,await response.text());
    const state=await response.json();
    await page.waitForFunction(revision=>!busy&&current?.revision===revision,state.revision);
    return state;
  }
  async function notRevealed(state){
    assert(!Object.hasOwn(state,'disguise_model'));
    assert(!/mimikyu/i.test(JSON.stringify(state.observation)));
    assert(await banner.isHidden());
    if(state.observation){
      assert(!/mimikyu|ミミッキュ|ばけのかわ/i.test(await enemy.textContent()));
      assert(!/mimikyu|ミミッキュ|ばけのかわ/i.test(await team.textContent()));
    }
  }
  async function publiclyRevealed(state){
    assert.equal(state.disguise_model,model);
    await banner.waitFor({state:'visible'});
    assert.match(await banner.textContent(),/練習ルール.*盾でばけのかわを温存.*残りHP1ならひんし.*交代後/);
    await fit();
  }
  try{
    const login=await context.request.post(origin+'/app-api/session',{headers:{Authorization:'Bearer '+key},data:{}});
    assert.equal(login.status(),200);
    await page.goto(origin+'/app/team-battle');
    await page.waitForFunction(()=>loaded&&!busy);
    await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now()+5000));
    const created=await context.request.post(origin+route+'start',{headers:{Origin:origin},
      data:{quick_three:true,own_members:rows.slice(0,3),opponent_members:[rows[3],rows[4],member]}});
    assert.equal(created.status(),200,await created.text());
    let state=await created.json();
    const id=state.battle_id;
    // No fixture-generated observation: attach only by the actual state endpoint.
    await page.evaluate(async id=>{await syncState(id);beginOpening();pausedAt=performance.now();render();stopBattleClock();},id);
    await notRevealed(state);
    let revealed=false;
    for(let i=0;i<300&&state.status==='battle';i++){
      const legal=state.observation.legal_actions;
      const action=['shield_yes','charge_1','charge_0','fast','wait'].find(x=>legal.includes(x))||legal[0];
      state=await uiResponse('step',()=>page.evaluate(action=>step(action),action));
      if(state.observation?.opponent.revealed.some(row=>row.species==='mimikyu'))revealed=true;
      if(!revealed){await notRevealed(state);continue;}
      await publiclyRevealed(state);
      if(state.observation?.opponent.active_species==='mimikyu'){
        const label=state.observation.opponent.active_disguise==='intact'?'ばけのかわ未発動':'ばけのかわ発動済';
        assert.match(await enemy.textContent(),new RegExp(label));
      }
    }
    assert(revealed,'must actually encounter the hidden Mimikyu before KO');
    assert.equal(state.status,'terminated');
    assert.equal(state.observation,null);
    await page.locator('#end').waitFor({state:'visible'});
    const labels={self_ko_win:'勝利',opponent_ko_win:'敗北',simultaneous_ko:'引き分け（同時KO）'};
    assert.equal(await page.locator('#result').textContent(),labels[state.result.outcome]);
    await publiclyRevealed(state);
    // Show the actual refresh control as after an uncertain response. No
    // synthetic server reply or manual overwrite of the public observation.
    await page.evaluate(()=>{stale=true;render();});
    const fetched=await uiResponse('state',()=>page.locator('#refresh').click());
    assert.deepEqual(fetched,state);
    await publiclyRevealed(fetched);
    const rematch=await uiResponse('rematch',()=>page.locator('#rematch').click());
    assert.equal(rematch.revision,state.revision+1);
    assert.equal(rematch.status,'battle');
    assert.equal(rematch.result,null);
    assert.equal(rematch.battle_id,id);
    await notRevealed(rematch);
    await fit();
    const [closed]=await Promise.all([page.waitForResponse(r=>r.url()===origin+route+'close'),page.locator('#close').click()]);
    assert.equal(closed.status(),200);
    await page.locator('#setup').waitFor({state:'visible'});
    assert.deepEqual(errors,[]);
    console.log(width+'px: public Disguise banner survives real KO/state, hidden at opening/rematch PASS');
  }finally{await context.close();}
}

// Play from full health. The same public bucket can describe a fainted teammate
// and a living active opponent with a choice of actions.
async function checkOpponentHealth(browser,origin){
  const context=await browser.newContext({viewport:{width:320,height:790},isMobile:true,hasTouch:true});
  try{
    const login=await context.request.post(origin+'/app-api/session',{headers:{Authorization:'Bearer '+key},data:{}});
    assert.equal(login.status(),200);
    const page=await context.newPage();
    await page.goto(origin+'/app/team-battle');
    await page.waitForFunction(()=>loaded&&!busy);
    const rows=require('./fixtures/strategy_rows.json').map(({cp,level,...r})=>({...r,level_override:level}));
    const frame=await page.evaluate(async rows=>{
      let state=await api(route+'start',{quick_three:true,own_members:rows.slice(1,4),opponent_members:[rows[4],rows[5],rows[0]]});
      for(let i=0;i<300&&state.status==='battle';i++){
        const {battle_id,revision,observation:{opponent,legal_actions:legal}}=state;
        const active=opponent.revealed.find(r=>r.species===opponent.active_species);
        if(active?.hp_bucket_5pct===0&&active.fainted===false&&legal.length>1){
          await syncState(battle_id);
          pausedAt=performance.now();
          render();
          return current.observation;
        }
        const action=['shield_yes','charge_1','charge_0','fast','wait'].find(a=>legal.includes(a))||legal[0];
        state=await api(route+'step',{battle_id,revision,action});
      }
    },rows);
    assert(frame,'expected a living opponent rounded to zero');
    const {active_species,revealed}=frame.opponent;
    const fainted=revealed.find(r=>r.fainted&&r.hp_bucket_5pct===0);
    assert(fainted);
    assert.deepEqual(Object.keys(revealed.find(r=>r.species===active_species)).sort(),
      ['fainted','hp_bucket_5pct','seen_moves','species']);
    const bar=page.locator('#enemy-hp'),label=page.locator('#enemy-hp-number');
    for(const width of [320,390]){
      await page.setViewportSize({width,height:790});
      for(const show of [true,false]){
        for(const [state,text] of [['alive','HP 残りわずか'],['fainted','ひんし'],['missing','HP 不明'],['absent','HP 不明'],['normal','HP 約5%']]){
          await page.evaluate(({frame,show,state,ko})=>{
            const foe=frame.opponent,active=foe.revealed.find(r=>r.species===foe.active_species);
            if(state==='fainted') foe.active_species=ko;
            if(state==='missing') delete active.hp_bucket_5pct;
            if(state==='absent') foe.revealed=foe.revealed.filter(r=>r!==active);
            if(state==='normal') active.hp_bucket_5pct=1;
            document.querySelector('[data-show=hp]').checked=show;
            renderBattle(frame);
          },{frame,show,state,ko:fainted.species});
          assert.equal(await label.isVisible(),show);
          assert.equal(await label.textContent(),text);
          assert.equal(await bar.getAttribute('aria-valuetext'),text);
          const team=await page.locator('#enemy-team').textContent();
          if(show&&state!=='absent') assert(team.includes(text),team);
          if(!show) assert(!team.includes('HP'));
          const paint=await bar.evaluate(el=>({fill:parseFloat(el.style.getPropertyValue('--hp-fill')),
            color:getComputedStyle(el).getPropertyValue('--hp-color'),striped:getComputedStyle(el).backgroundImage.includes('repeating-linear-gradient')}));
          assert.equal(paint.striped,state==='missing'||state==='absent');
          if(state==='alive'){
            assert(paint.fill>0&&paint.fill<5);
            assert.equal(paint.color.trim(),'#ef786a');
          }else assert.equal(paint.fill,state==='normal'?5:0);
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
        }
      }
      console.log(width+'px T'+frame.turn+' '+active_species+': public HP, fainted, unknown and aids on/off PASS');
    }
  }finally{await context.close();}
}

async function checkManualRosters(browser,origin,party,other,width){
  const context=await browser.newContext({viewport:{width,height:790},isMobile:true,hasTouch:true});
  const page=await context.newPage();
  page.on("pageerror",error=>console.error(error));
  page.setDefaultTimeout(8000);
  try{
    const rows=JSON.parse(readFileSync(join(__dirname,'fixtures','strategy_rows.json'),'utf8'));
    const base=JSON.parse(readFileSync(join(__dirname,'fixtures','strategy_gamemaster.json'),'utf8')).pokemon;
    const enemyCp=rows.map(({species})=>{
      const stats=base.find(p=>p.speciesId===species).baseStats;
      return Math.max(10,Math.floor(stats.atk*Math.sqrt(stats.def)*Math.sqrt(stats.hp)*0.29024988**2/10));
    });
    const connect=async(credential=key)=>{
      await page.locator('#key').fill(credential);
      await page.getByRole('button',{name:'接続',exact:true}).click();
    };
    await page.goto(origin+'/app/team-battle');
    await connect();
    await page.locator('#setup').waitFor();
    const cookie=await context.request.post(origin+'/app-api/session',{
      headers:{Authorization:'Bearer '+key},data:{}
    });
    assert.equal(cookie.status(),200);
    const original=await page.evaluate(id=>api('party/get',{id}),other);
    await page.selectOption('#own',party);
    await page.selectOption('#own-source','custom');
    await page.selectOption('#cpu-mode','manual');
    await page.selectOption('#opponent',other);
    await page.selectOption('#opponent-source','custom');
    const own=page.locator('#own-custom-slots .builder-slot'), cpu=page.locator('#cpu-custom-slots .builder-slot');
    const species=own.first().locator('.slot-species');
    await species.tap();
    await species.fill('Ｓぬおー');
    await page.evaluate(()=>{
      const viewport=window.visualViewport;
      Object.defineProperty(viewport,'height',{configurable:true,get:()=>330});
      viewport.dispatchEvent(new Event('resize'));
    });
    const shadow=page.getByRole('option',{name:/シャドウ.*quagsire_shadow/});
    assert.equal(await shadow.count(),1);
    assert.equal(await page.getByRole('option',{name:'ヌオー · quagsire',exact:true}).count(),0);
    await page.waitForFunction(()=>{
      const row=document.querySelector('#own-custom-slots .slot-species-results button');
      return row&&row.getBoundingClientRect().top>=0&&row.getBoundingClientRect().bottom<=330;
    });
    await shadow.tap();
    assert.equal(await species.inputValue(),'quagsire_shadow');
    assert(await species.evaluate(e=>document.activeElement===e));
    await page.evaluate(()=>delete window.visualViewport.height);
    await species.fill('ガラカモ');
    await page.getByRole('option',{name:/ガラル.*farfetchd_galarian/}).tap();
    assert.equal(await species.inputValue(),'farfetchd_galarian');

    for(const [index,row] of rows.entries()){
      const card=own.nth(index), raw=card.locator('.slot-species');
      await raw.fill(row.species);
      await card.locator('[data-stat=cp]').fill(String(row.cp));
      for(const field of ['atk','def','hp']) await card.locator('[data-stat='+field+']').fill(String(row[field]));
      const opponent=cpu.nth(rows.length-1-index);
      await opponent.locator('.slot-species').fill(row.species);
      await opponent.locator('[data-stat=cp]').fill(String(enemyCp[index]));
    }
    assert.equal(await own.first().locator('[data-stat=atk]').inputValue(),'0');
    assert((await own.first().locator('[data-stat=cp]').boundingBox()).width>=80);
    assert((await own.first().locator('[data-stat=atk]').boundingBox()).width>=36);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
    await own.first().locator('[data-stat=cp]').fill(String(rows[0].cp+1));
    await page.locator('#start').tap();
    await page.waitForFunction(()=>/指定CP/.test(document.querySelector('#status').textContent));
    await own.first().locator('[data-stat=cp]').fill(String(rows[0].cp));

    const save=page.locator('#save-opponent'), name=page.locator('#opponent-save-name');
    await name.fill('Manual practice opponent');
    const writes=[];
    page.on('request',request=>{
      if(request.url().endsWith('/app-api/party/save')) writes.push(request.postDataJSON());
    });
    for(const status of [401,403,'network',502]){
      await page.route('**/app-api/party/save',async route=>{
        if(status===502) assert((await route.fetch()).ok(),'save committed before the reply was lost');
        if(status==='network') await route.abort();
        else await route.fulfill({status,json:{error:'fixture '+status}});
      },{times:1});
      await save.tap();
      await page.locator('#login').waitFor({state:'visible'});
      assert(await page.locator('#setup').isHidden());
      assert.equal(await page.locator('#opponent option').count(),1);
      assert.equal(await name.inputValue(),'Manual practice opponent');
      assert.equal(await cpu.first().locator('[data-stat=cp]').inputValue(),String(enemyCp.at(-1)));

      if(status===401){
        const before=writes.length;
        let release, reached;
        const received=new Promise(resolve=>{reached=resolve;});
        const pause=new Promise(resolve=>{release=resolve;});
        await page.route('**/app-api/party/list',async route=>{
          reached();
          await pause;
          await route.continue();
        },{times:1});
        try{
          await connect(otherPracticeToken);
          await received;
          assert(await page.locator('#setup').isHidden());
          assert(await save.isDisabled());
          assert.equal(await page.locator('#opponent option').count(),1);
        }finally{release();}
        await page.waitForFunction(()=>/所有者/.test(document.querySelector('#status').textContent));
        assert(await page.locator('#setup').isHidden());
        assert.equal(await page.locator('#opponent option').count(),1);
        const list=await context.request.post(origin+'/app-api/party/list',{
          headers:{Authorization:'Bearer '+otherPracticeToken},data:{}
        });
        assert.equal(list.status(),200);
        assert(!(await list.json()).items.some(p=>p.name==='Manual practice opponent'));
        assert.equal(writes.length,before);
        const denied=page.waitForResponse(response=>response.url().endsWith('/app-api/party/list')&&response.status()===401);
        await connect('invalid-synthetic-credential');
        await denied;
        await page.waitForFunction(()=>!document.querySelector('#login button').disabled);
        assert(await page.locator('#setup').isHidden());
        assert.equal(await page.locator('#opponent option').count(),1);
        assert.equal(writes.length,before);
        await connect();
      }else await page.locator('#reconnect-opponent-owner').tap();
      await page.locator('#login').waitFor({state:'hidden'});
      assert.equal(await own.first().locator('[data-stat=atk]').inputValue(),'0');
      assert.equal(await name.inputValue(),'Manual practice opponent');
      assert.equal(await page.locator('#own').inputValue(),party);
      assert.equal(await page.locator('#opponent').inputValue(),other);
    }
    await save.tap();
    await page.waitForFunction(()=>document.querySelector('#opponent-save-status').textContent.includes('新しいパーティとして保存しました'));
    const id=await page.locator('#opponent').inputValue();
    assert(id&&id!==other&&id!==party);
    assert.equal(new Set(writes.map(r=>r.id)).size,1);
    assert.equal(new Set(writes.map(r=>r.practice_owner)).size,1);
    assert.deepEqual(await page.evaluate(id=>api('party/get',{id}),other),original);
    const saved=await page.evaluate(id=>api('party/get',{id}),id);
    assert.deepEqual(saved.members.map(r=>r.observed_cp),enemyCp.slice().reverse());
    assert.equal(await page.evaluate(async()=>(await api('party/list')).items.filter(p=>p.name==='Manual practice opponent').length),1);

    await page.reload();
    await page.locator('#setup').waitFor();
    await page.selectOption('#own',party);
    await page.selectOption('#cpu-mode','manual');
    await page.selectOption('#opponent-source','saved');
    await page.selectOption('#opponent',id);
    if(width===390)await page.selectOption('#series-format','bo3');
    await page.locator('#start').tap();
    await page.locator('#preview').waitFor();
    const preview=await page.evaluate(()=>current.observation);
    assert.equal(preview.opponent_public_six[0].species,rows.at(-1).species);
    const pick=async indices=>{
      const checks=page.locator('#picks input');
      for(const index of indices)await checks.nth(index).check();
      await page.locator('#select-three').tap();
      await page.locator('#battle').waitFor();
    };
    await pick([0,1,3]);
    // Advance the real native session without waiting through every visual cue.
    const finish=()=>page.evaluate(async()=>{
      stopBattleClock();
      const opening=current.observation;
      for(let i=0;i<500&&current.status==='battle';i++){
        const {battle_id,revision,observation}=current, legal=observation.legal_actions;
        const action=['shield_yes','charge_1','charge_0','fast'].find(a=>legal.includes(a))||legal[0];
        current=await api(route+'step',{battle_id,revision,action});
      }
      render();
      return {opening,result:current.result};
    });
    const first=await finish();
    assert.equal(first.result?.outcome,'self_ko_win');
    await page.locator('#end').waitFor();
    if(width===390){
      await page.getByRole('button',{name:'次の試合へ',exact:true}).tap();
    }else{
      const repeat=page.getByRole('button',{name:'同じ相手でもう一度',exact:true});
      await repeat.tap();
      await page.locator('#battle').waitFor();
      assert.equal(await page.locator('#preview').isHidden(),true);
      const restarted=await page.evaluate(()=>current.observation);
      for(const [a,b] of [[restarted.own.team,first.opening.own.team],[restarted.opponent,first.opening.opponent]]){
        assert.deepEqual(a,b);
      }
      await finish();
      await page.getByRole('button',{name:'選出を変えてもう一度',exact:true}).tap();
      await page.locator('#preview').waitFor();
      assert.deepEqual(await page.evaluate(()=>current.observation),preview);
      await pick([0,1,4]);
      assert.notDeepEqual(await page.evaluate(()=>current.observation.own.team.map(r=>r.species)),
                          first.opening.own.team.map(r=>r.species));
      console.log(width+'px: manual CP/IV, Shadow and IME viewport, save errors, reload and both rematches PASS');
      return;
    }
    await page.locator('#preview').waitFor();
    assert.deepEqual(await page.evaluate(()=>current.observation),preview);
    assert(await page.getByText(/BO3 第2試合/).isVisible());
    await pick([0,1,4]);
    assert.notDeepEqual(await page.evaluate(()=>current.observation.own.team.map(r=>r.species)),
                        first.opening.own.team.map(r=>r.species));
    await finish();
    assert(await page.getByText(/BO3終了.*2–0/).isVisible());
    assert(await page.locator('#next-series-game').isHidden());
    await page.reload();
    await page.locator('#end').waitFor();
    assert.equal(await page.locator('#series-games li').count(),2);
    console.log(width+'px: manual CP/IV, Shadow and IME viewport, save errors, reload and next-game reselection PASS');
  }finally{await context.close();}
}

async function main() {
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--no-sandbox']});
  try{
    const hpOnly=process.argv.includes('--hp-only');
    if(hpOnly||!process.argv.some(arg=>arg.endsWith('-only')))
      await withNativeGateway(origin=>checkOpponentHealth(browser,origin));
    if(hpOnly)return;
    const manualOnly=process.argv.includes('--manual-only');
    if(manualOnly||!process.argv.some(arg=>arg.endsWith('-only'))){
      for(const width of [320,390])await withNativeGateway((origin,party,opponent)=>
        checkManualRosters(browser,origin,party,opponent,width),'',false,true);
    }
    if(manualOnly)return;
    const disguiseOnly=process.argv.includes('--disguise-only');
    if(disguiseOnly||!process.argv.some(arg=>arg.endsWith('-only'))){
      for(const width of [320,390])await withNativeGateway(origin=>checkDisguiseBanner(browser,origin,width),'',true);
    }
    if(disguiseOnly)return;
    const chargeCueOnly=process.argv.includes('--charge-cue-only');
    const motifsOnly=process.argv.includes('--fast-motifs-only');
    if(motifsOnly){
      for(const width of [320,390]){
        await checkPacketImpactDom(browser,width);
        await withNativeGateway(origin=>checkFastHitMotifsNative(browser,origin,width,width===390));
      }
      return;
    }
    if(chargeCueOnly||(!process.argv.includes('--swipe-only')&&!process.argv.includes('--fast-count-only')
         &&!process.argv.includes('--packet-impact-only'))){
      await withNativeGateway(origin=>checkChargedCenter(browser,origin,320,false,false),'SWIFT');
      await withNativeGateway(origin=>checkChargedCenter(browser,origin,390,true,true),'SWIFT');
    }
    if(chargeCueOnly)return;
    if(!process.argv.includes('--swipe-only')){
      for(const width of [320,390])await checkPacketImpactDom(browser,width);
    }
    if(process.argv.includes('--packet-impact-only'))return;
    // Keep production-like rate limits intact. Each rapidly simulated match
    // needs a fresh isolated gateway budget, not a looser production limit.
    if(!process.argv.includes('--fast-count-only')){
      await withNativeGateway(origin=>checkChargeSwipe(browser,origin));
      await withNativeGateway(origin=>checkChargeSwipe(browser,origin,'steel'),'DOUBLE_IRON_BASH');
      await withNativeGateway(origin=>checkChargeSwipe(browser,origin,'dragon'),'DRAGON_PULSE');
      await withNativeGateway(origin=>checkChargeSwipe(browser,origin,'fairy'),'MOONBLAST');
    }
    if(process.argv.includes('--swipe-only'))return;
    if(!process.argv.includes('--fast-count-only')){
      for(const width of [320,390])
        await withNativeGateway(origin=>checkFastHitMotifsNative(browser,origin,width,width===390));
      await withNativeGateway(origin=>checkFastInputAndHitFeedback(browser,origin,390,false));
      await withNativeGateway(origin=>checkFastInputAndHitFeedback(browser,origin,320,true));
    }
    if(!process.argv.includes('--fast-count-only')){
      await withNativeGateway((origin,party,opponent)=>checkWidth(browser,origin,party,opponent,390,'native'));
      await withNativeGateway((origin,party,opponent)=>checkWidth(browser,origin,party,opponent,390,'fallback'));
      await withNativeGateway(origin=>checkChargeSwipe(browser,origin,'normal',true));
    }
    for(const width of [390,320]){
      if(!process.argv.includes('--fast-count-only')){
        await withNativeGateway((origin,party,opponent)=>checkWidth(browser,origin,party,opponent,width));
      }
      await withNativeGateway(origin=>checkFastCount(browser,origin,width));
      await withNativeGateway(origin=>checkFastCount(browser,origin,width,'lost-reply'));
      if(width===320) await withNativeGateway(origin=>checkFastCount(browser,origin,width,'hidden'));
    }
  }finally{await browser.close();}
}

main().catch(error => {console.error(error); process.exitCode = 1;});
