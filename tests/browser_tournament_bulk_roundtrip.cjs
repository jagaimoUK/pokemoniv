'use strict';
const assert = require('node:assert/strict');
const { spawn, execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium } = require('playwright');
const { pokemon } = require('./fixtures/strategy_gamemaster.json');
const species = pokemon.slice(0, 6);
const rounds = [3, 3, 3, 2, 2, 2];
const alias = i => 'Synthetic player ' + (i + 1);
const inputRosters = ['opponent,P1,P2,P3,P4,P5,P6', ...rounds.map((_,r) =>
 [alias(r), ...species.map((m,i)=>[m.speciesId,m.fastMoves[0],m.chargedMoves[0],'',1490+r+i].join('|'))].join(',')
)].join('\n');
const games = ['opponent,event,series,game,lead,bench1,bench2,outcome', ...rounds.flatMap((n,r) =>
 Array.from({length:n},(_,g)=>[alias(r),'synthetic-event',r+1,g+1,'?',species[1].speciesId,species[2].speciesId,n===2?(r%2===0?'loss':'win'):g===0?'loss':'win'].join(','))
)].join('\n');
const counters = `
import json,sqlite3,sys
from pathlib import Path
path=Path(sys.argv[1])/"tournament_analysis_history.sqlite3"
if not path.exists():
 print(json.dumps([0,0,0,0]))
else:
 with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as db:
  result = [db.execute("SELECT COUNT(*) FROM tournament_opponents_v1").fetchone()[0],
            db.execute("SELECT COALESCE(SUM(json_array_length(slots)),0) FROM tournament_rosters_v1").fetchone()[0],
            db.execute("SELECT COUNT(*) FROM tournament_series_v1").fetchone()[0],
            db.execute("SELECT COUNT(*) FROM tournament_games_v1").fetchone()[0]]
  print(json.dumps(result))
`;
(async()=>{
 const widths=process.env.BULK_IMPORT_BASELINE==='1'?[[320,'replay'],[390,'replay']]:
  [[320,'replay'],[390,'replay'],[320,'choice'],[390,'choice']];
 for(const [width,mode] of widths){
  const folder=fs.mkdtempSync(path.join(os.tmpdir(),'tournament-bulk-ui-'));
  const fixture=spawn('python',['-B','tests/party_strategy_fixture_server.py'],{
   env:{...process.env,PVP_TOURNAMENT_AI_STORAGE_DIR:folder,PVP_TOURNAMENT_AI_ENABLED:'0'},
   stdio:['ignore','pipe','inherit']
  });
  let browser;
  try{
   const conf=await new Promise((resolve,reject)=>{
    let line='';fixture.stdout.on('data',x=>{line+=x;const i=line.indexOf('\n');if(i>=0)resolve(JSON.parse(line.slice(0,i)));});
    fixture.on('exit',code=>reject(Error('fixture '+code)));
   });
   const counts=()=>JSON.parse(execFileSync('python',['-Bc',counters,folder],{encoding:'utf8'}));
   browser=await chromium.launch({executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
   const ctx=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   const page=await ctx.newPage();
   const ops=[],errors=[];
   page.on('pageerror',error=>errors.push(error.message));
   page.on('request',req=>{if(req.url().endsWith('/app-api/tournament-analysis'))ops.push(req.postDataJSON());});
   await ctx.route('**/*',r=>r.request().url().startsWith(conf.url+'/')?r.continue():r.abort());
   await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
   await page.waitForSelector('#workspace:not([hidden])');await page.locator('[data-tab=selection]').tap();
   await page.locator('#tourCsv summary').tap();
   const select=page.locator('#tourCsvKind'),input=page.locator('#tourCsvText'), preview=page.locator('#tourPreviewCsv'),save=page.locator('#tourSaveCsv');
   const complete=page.locator('#tourCsvStatus');
   const stable=()=>page.waitForFunction(()=>!document.querySelector('#tourPreviewCsv').disabled);
   async function stage(kind,raw){
    await select.selectOption(kind);await input.fill(raw);await preview.tap();await stable();
   }
   async function commit(){
    await save.waitFor();await save.tap();await stable();
    assert.match(await complete.textContent(),/内容を登録しました/,await page.locator('#tourCsvError').textContent());
   }
   assert.deepEqual(counts(),[0,0,0,0]);
   // Drop the first reply *after* the server committed it; UI leaves input intact
   // and requires a new user tap. This is a local controlled fault only.
   const drop=async route=>{
    const body=route.request().postDataJSON();
    if(body?.operation==='import-rosters'&&body.preview===false){
     assert.equal((await route.fetch()).status(),200);
     return route.fulfill({status:502,body:'fixture dropped response'});
    }
    return route.continue();
   };
   const matcher='**/app-api/tournament-analysis';
   if(process.env.BULK_IMPORT_BASELINE!=='1')await page.route(matcher,drop);
   await stage('rosters',inputRosters);await save.tap();await stable();
   assert.deepEqual(counts(),[6,36,0,0]);
   if(process.env.BULK_IMPORT_BASELINE!=='1'){
    await page.unroute(matcher,drop);
    assert.equal(await input.inputValue(),inputRosters);
    assert.equal(ops.filter(o=>o.operation==='import-rosters'&&!o.preview).length,1);
    await page.locator('#tourVerifySave').tap();await stable();
    assert.match(await page.locator('#tourSaveRecoveryHint').textContent(),/一覧を読み直しました/);
    assert.equal(ops.filter(o=>o.operation==='import-rosters'&&!o.preview).length,1,'No implicit resend on reconnect/read');
    assert.equal(await input.inputValue(),inputRosters);
    assert.equal(await save.isVisible(),false,'A new explicit preview is required after checking saved records');
    // Intentional replay in this fixture proves idempotency. The user should not
    // repeat a batch they just found in the list.
    await preview.tap();await stable();await commit();
   }else{
    await stage('rosters',inputRosters);await commit();
    assert.deepEqual(counts(),[12,72,0,0]);
    await stage('games-multi',games);
    assert.match(await page.locator('#tourCsvError').textContent(),/同名の相手または複数の編成/);
    assert.equal(await save.isVisible(),false);
    console.log('baseline '+width+'px: 6/36 → 12/72, 15 wins/losses blocked by ambiguous names');
    continue;
   }
   assert.deepEqual(counts(),[6,36,0,0]);
   await stage('games-multi',games);assert.match(await complete.textContent(),/15試合を確認/);
   await commit();assert.deepEqual(counts(),[6,36,6,15]);
   assert.equal(ops.filter(o=>o.operation==='import-games'&&!o.preview).at(-1).roster_bindings.length,15);
   if(mode==='replay'){
    await stage('rosters',inputRosters);await commit();
    await stage('games-multi',games);await commit();
    assert.deepEqual(counts(),[6,36,6,15]);
    assert.equal(ops.filter(o=>o.operation==='import-rosters'&&!o.preview).length,3);
    assert.equal(ops.filter(o=>o.operation==='import-games'&&!o.preview).length,2);
    assert.deepEqual(errors,[]);
    assert(!ops.some(o=>o.operation.includes('vertex')||o.operation.includes('delete')));
    console.log('bulk UI '+width+'px: 0/0/0 → 6/36/15, explicit replay stable after a lost reply');
    continue;
   }
   const clinchedId=ops.find(o=>o.operation==='import-games'&&!o.preview).roster_bindings[9].opponent_id;
   await page.locator('#tourOpponent').selectOption(clinchedId);
   await page.waitForFunction(()=>document.querySelector('#tourSeries').options.length===2);
   const closed=await page.locator('#tourSeries option').last().getAttribute('value');
   await page.locator('#tourSeries').selectOption(closed);
   await page.locator('#tourClosedSeries:not([hidden])').waitFor();
   assert.equal(await page.locator('#tourSaveGame').isVisible(),false);
   assert.match(await page.locator('#tourPastGames').textContent(),/第2試合/);
   assert(!((await page.locator('#tourPastGames').textContent()).includes('第3試合')));
   const original=ops.find(o=>o.operation==='import-games'&&!o.preview).roster_bindings[0];
   const alternative=await page.evaluate(async({key,opponent_id,slots})=>{
    const result=await fetch('/app-api/tournament-analysis',{
     method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+key},
     body:JSON.stringify({operation:'save-roster',opponent_id,name:'Synthetic player 1',slots})
    });
    return [result.status,await result.json()];
   },{key:conf.key,opponent_id:original.opponent_id,slots:species.map(m=>({species:m.speciesId,cp:1450}))});
   assert.equal(alternative[0],200);
   const alternativeRoster=alternative[1].roster_id;
   const legacy=games.split('\n').slice(0,4).join('\n');
   await stage('games-multi',legacy);
   assert.equal(await save.isVisible(),false);
   const rowChoices=page.locator('#tourCsvError select');
   assert.equal(await rowChoices.count(),3);
   assert.deepEqual(counts(),[6,42,6,15]);
   for(const option of await rowChoices.all()){
    const idx=await option.locator('option').evaluateAll(choices=>choices.find(o=>o.textContent.includes('CP1450')).value);
    await option.selectOption(idx);
   }
   await preview.tap();await stable();
   assert.match(await complete.textContent(),/3試合を確認/);
   await commit();
   const thisCommit=ops.filter(o=>o.operation==='import-games'&&!o.preview).at(-1);
   assert(thisCommit.roster_bindings.every(o=>o.roster_id===alternativeRoster&&o.opponent_id===original.opponent_id));
   assert.deepEqual(counts(),[6,42,7,18]);
   assert.deepEqual(errors,[]);
   assert(!ops.some(o=>o.operation.includes('vertex')||o.operation.includes('delete')));
   console.log('bulk UI '+width+'px: explicit ambiguous rows resolved to selected alternate version only');
  }finally{
   await browser?.close();fixture.kill();
   await new Promise(resolve=>fixture.once('exit',resolve));
   fs.rmSync(folder,{recursive:true,force:true});
  }
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
