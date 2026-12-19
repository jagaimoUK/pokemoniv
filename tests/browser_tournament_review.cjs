'use strict';
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const baseOnly=process.argv.includes('--base-only');
const seed=String.raw`
import json,os,runpy
from pathlib import Path
from pvpoke_tournament_registry import TournamentRegistry
from pvpoke_tournament_ai import server_actor
gm=json.loads(Path("tests/fixtures/strategy_gamemaster.json").read_text(encoding="utf8"))
cat=dict(ready=True,species={p["speciesId"]:p for p in gm["pokemon"]})
db=TournamentRegistry(Path(os.environ["PVP_TOURNAMENT_AI_STORAGE_DIR"]),lambda:cat)
actor=server_actor(private_root_key=True)
rows=json.loads(Path("tests/fixtures/strategy_rows.json").read_text())
r=db.request(actor,dict(operation="save-roster",name="Synthetic",slots=[{k:v for k,v in r.items() if k in ("species","fast","charged1","charged2")} for r in rows]))
csv="Synthetic,1,1,fearow,skarmory,azumarill,loss\nSynthetic,1,2,azumarill,quagsire,skarmory,win\nSynthetic,1,3,fearow,skarmory,azumarill,win"
assert db.request(actor,dict(operation="import-games",csv=csv,preview=False))["counts"]["valid"]==3
runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
async function check(width,browser){
 const folder=fs.mkdtempSync(path.join(os.tmpdir(),'review-ui-'));
 const server=spawn('python',['-B','-c',seed],{env:{...process.env,PVP_TOURNAMENT_AI_STORAGE_DIR:folder,
  PVP_TOURNAMENT_AI_ENABLED:'0',PVP_TEAM_BATTLE_ENABLED:'1',PARTY_TEST_NATIVE_BATTLE:'1',
  PARTY_TEST_B05_SELECTED:baseOnly?'0':'1',PVP_TACTICAL_B05_ENABLED:baseOnly?'0':'1'},stdio:['ignore','pipe','inherit']});
 let context,page;
 const errors=[],calls=[],starts=[];
 try{
  const conf=await new Promise((resolve,reject)=>{
   let s='';server.stdout.on('data',buf=>{s+=buf;if(s.includes('\n'))resolve(JSON.parse(s.split('\n')[0]));});
   server.on('exit',c=>reject(Error('fixture '+c)));
  });
  context=await browser.newContext({viewport:{width,height:Math.round(width*2.16)},isMobile:true,hasTouch:true});
  page=await context.newPage();page.setDefaultTimeout(7000);
  page.on('pageerror',e=>{errors.push(e.message);console.error(e);});
  page.on('request',r=>{
   if(r.url().endsWith('/tournament-analysis'))calls.push(r.postDataJSON());
   if(r.url().endsWith('/team-battle/start'))starts.push(r.postDataJSON());
  });
  await context.route('**/*',r=>r.request().url().startsWith(conf.url+'/')?r.continue():r.abort());
  const tap=id=>page.locator('#'+id).tap();
  const dialog=page.locator('#tourReview[open]');
  const shot=async name=>{
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   if(await dialog.count())assert(await dialog.locator('.tr-scroll').evaluate(e=>e.scrollWidth<=e.clientWidth));
   if(process.env.TOUR_SHOTS)await page.screenshot({path:path.join(process.env.TOUR_SHOTS,width+'-'+name+'.png')});
  };
  const button=name=>dialog.getByRole('button',{name});
  const load=async()=>{
   await tap('tourReadRecords');
   await page.locator('#tourRecordList input').first().waitFor();
   await tap('tourSelectAllRecords');await page.locator('#tourAnalyzeRecords:enabled').waitFor();
   await tap('tourAnalyzeRecords');await tap('tourOpenReview');
   await dialog.locator('.tr-game').nth(1).press('Enter');
   assert.match(await dialog.locator('.tr-primary').innerText(),/2戦目/);
  };
  await page.goto(conf.url+'/app/party');
  await page.locator('#key').fill(conf.key);await tap('login');
  await tap('partyLibraryOpen');await page.selectOption('#saved',await page.locator('#saved option').nth(1).getAttribute('value'));
  await tap('load');await page.locator('#partyLibraryMessage').filter({hasText:'読み込みました'}).waitFor();await tap('partyLibraryClose');
  const rows=require('./fixtures/strategy_rows.json');
  for(const [i,r] of rows.entries()){
   const card=page.locator('#members > details').nth(i);
   if(!await card.evaluate(n=>n.open))await card.locator('summary').click();
   await card.locator('[data-field=level_override]').fill(String(i===2?44.5:r.level));
  }
  await page.locator('.tabs [data-tab=selection]').tap();await load();
  assert.equal(await dialog.locator('.tr-game[aria-pressed=true]').count(),1);
  await shot('review');await dialog.locator('.tr-primary').tap();
  assert.match(await dialog.locator('.tr-brief').innerText(),/2戦目/);
  assert.match(await dialog.locator('.tr-brief').innerText(),/マリルリ/);
  await shot('consult');
  const note=dialog.getByLabel('振り返りメモ');await note.fill('private test note');
  await context.setOffline(true);await button('振り返りに残す').tap();
  await dialog.locator('.tr-status').filter({hasText:'未確認'}).waitFor();
  assert.equal(await note.inputValue(),'private test note');
  await button('相談文を作る').tap();
  assert.doesNotMatch(await dialog.getByLabel('APIなしの相談文').inputValue(),/private|Synthetic/);
  await context.setOffline(false);
  await button('振り返りに残す').tap();
  const saved=dialog.locator('.tr-saved');await saved.waitFor();
  assert.equal(await saved.innerText(),'private test note');
  await button('試合を編集').tap();
  for(const [i,role] of ['先発','控え1','控え2'].entries())await dialog.getByLabel('自分の'+role).selectOption(['azumarill','quagsire_shadow','clodsire'][i]);
  await button('この試合を保存').tap();await saved.waitFor();
  assert.match(await dialog.locator('.tr-line').first().innerText(),/マリルリ.*シャドウヌオー.*ドオー/s);
  await page.keyboard.press('Escape');await tap('tourOpenReview');
  assert.match(await dialog.locator('.tr-primary').innerText(),/2戦目/);
  await dialog.locator('.tr-primary').tap();await button('Vertex送信設定へ').tap();
  await page.locator('#tourEventAnalysisStatus').filter({hasText:'選択した1試合だけ'}).waitFor();
  assert.equal(await page.locator('#tourEventVertexConsent').isChecked(),false);
  assert.equal(await page.locator('#tourRunEventAnalysis').isDisabled(),true);
  const matches=JSON.parse(await page.locator('#tourEventReport').inputValue()).observations.matches;
  assert.deepEqual(matches.map(m=>[m.game,m.lead,m.outcome]),[[2,'azumarill','win']]);
  await load();
  assert.equal(await saved.innerText(),'private test note');
  assert.doesNotMatch(await page.locator('#tourEventReport').inputValue(),/private|Synthetic/);
  await dialog.locator('.tr-primary').tap();await button('選出練習へ').tap();
  await page.locator('#practicePick:not([hidden])').waitFor();
  assert.match(await page.locator('#practicePick').innerText(),/2戦目/);
  assert.equal(await page.locator('#practiceReview').textContent(),'');
  await shot('selection');
  const pending=page.waitForRequest(r=>r.url().endsWith('/party/start'));
  await page.getByRole('button',{name:'選出を確定して振り返る'}).tap();
  assert.deepEqual((await pending).postDataJSON().practice_slots,[2,0,1]);
  await page.locator('#practiceReview').filter({hasText:'選出の振り返り'}).waitFor({timeout:40000});
  assert(!calls.some(x=>x.operation.includes('vertex')));
  if(baseOnly){
   assert.deepEqual(errors,[]);assert.equal(starts.length,0);
   assert.equal(await page.locator('#tourSwitchAssumptions').count(),0);
   console.log(width,'review/consult/offline/edit/restore/registered selection PASS');return;
  }
  const form=page.locator('#tourSwitchAssumptions');
  await form.locator('summary').tap();
  await form.locator('select').selectOption('skarmory');
  for(const id of ['azumarill','quagsire','skarmory']){
   const row=rows.find(x=>x.species===id);
   for(const stat of ['atk','def','hp','level_override']){
    const field=form.locator('[data-species='+id+'] [data-stat='+stat+']');
    await field.fill(String(stat==='level_override'?row.level:row[stat]));
   }
  }
  const enter=form.getByRole('button',{name:'仮定を確認して交代練習へ'});
  await Promise.all([page.waitForURL('**/app/team-battle',{timeout:15000}),enter.tap()]);
  const start=page.locator('#b05-selected-start');await start.waitFor();
  assert.equal(starts.length,0);
  await start.scrollIntoViewIfNeeded();await shot('switch');
  const opening=page.waitForResponse(r=>r.url().endsWith('/team-battle/start'));
  await start.tap();const response=await opening;assert.equal(response.status(),200,await response.text());
  assert.equal(starts.length,1);
  assert.deepEqual(starts[0].opponent_members.map(r=>r.species),['azumarill','skarmory','quagsire']);
  assert.deepEqual(starts[0].own_members.map(r=>r.species),['azumarill','quagsire_shadow','clodsire']);
  assert.deepEqual(starts[0].own_members.map(r=>r.level_override),[44.5,28.5,30]);
  assert.equal((await response.json()).observation.opponent.active_species,'skarmory');
  assert.deepEqual(errors,[]);
  assert(!calls.some(x=>x.operation.includes('vertex')));
  console.log(width,'review/consult/offline/edit/restore/registered selection → switch PASS');
 }catch(e){
  if(page)console.error(await page.evaluate(()=>['tourRecordStatus','tourEventAnalysisStatus','tourReview','status'].map(id=>document.getElementById(id)?.innerText.slice(-280))).catch(()=>null));
  throw e;
 }finally{await context?.close();server.kill();if(server.exitCode==null&&server.signalCode==null)await new Promise(r=>server.once('exit',r));fs.rmSync(folder,{recursive:true,force:true});}
}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
 try{for(const width of [320,390])await check(width,browser);}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
