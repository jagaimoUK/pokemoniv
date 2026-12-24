'use strict';
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {chromium}=require('playwright');
const rows=require('./fixtures/strategy_rows.json');
const fields=['species','fast','charged1','charged2','atk','def','hp'];
const project=row=>({...Object.fromEntries(fields.map(k=>[k,row[k]])),level_override:row.level});
const kind='owner_fixture_fixed_event';
(async()=>{
 assert(process.env.TASK34_APPROVED_DATA_DIR,'requires approved fixed GameMaster');
 for(const width of [320,390]){
  const storage=fs.mkdtempSync(path.join(os.tmpdir(),'pvpoke-win-ui-'));
  const proc=spawn('python',['-B','tests/party_strategy_fixture_server.py'],{env:{...process.env,
   PVP_TEAM_BATTLE_ENABLED:'1',PARTY_TEST_NATIVE_BATTLE:'1',PVP_TOURNAMENT_AI_STORAGE_DIR:storage,
   PVP_TOURNAMENT_AI_ENABLED:'0'},stdio:['ignore','pipe','inherit']});
  let browser;
  try{
   const conf=await new Promise((resolve,reject)=>{
    let buffer='';proc.stdout.on('data',chunk=>{buffer+=chunk;const i=buffer.indexOf('\n');if(i>=0)resolve(JSON.parse(buffer.slice(0,i)));});
    proc.on('exit',reject);
   });
   browser=await chromium.launch({executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
   const context=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   const page=await context.newPage(),comparisons=[],starts=[],errors=[];
   page.on('pageerror',error=>errors.push(error.message));
   page.on('request',q=>{
    if(q.url().endsWith('/team-battle/party-continuity'))comparisons.push(q.postDataJSON());
    if(q.url().endsWith('/team-battle/start'))starts.push(q.postDataJSON());
   });
   await context.route('**/*',r=>r.request().url().startsWith(conf.url+'/')?r.continue():r.abort());
   await page.goto(conf.url+'/app/party');
   await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
   await page.waitForSelector('#workspace:not([hidden])');
   const request=(name,payload)=>page.evaluate(([n,p])=>api(n,p),[name,payload]);
   const own=rows.map(project);
   assert.equal(own.length,6);
   const saved=await request('party/save',{name:'Native exact fixture A/B',members:own,ruleset:'cp1500-lv50'});
   await page.evaluate(async()=>populateSaved((await api('party/list')).items));
   await page.getByRole('button',{name:'切り替え・保存',exact:true}).tap();
   await page.locator('#saved option').filter({hasText:'Native exact fixture A/B'}).waitFor({state:'attached'});
   await page.locator('#saved').selectOption(saved.id);await page.locator('#load').tap();
   await page.waitForFunction(()=>document.getElementById('partyLibraryMessage').textContent.includes('読み込みました'));
   await page.getByRole('dialog',{name:'パーティを保存・切り替え'}).getByRole('button',{name:'閉じる',exact:true}).tap();
   const slots=own.map(row=>Object.fromEntries(fields.slice(0,4).map(k=>[k,row[k]])));
   const seeded=await request('tournament-analysis',{operation:'save-roster',name:'Synthetic known opponent',slots});
   const csv='opponent,roster_id,event,series,game,lead,bench1,bench2,outcome\n'+
    ['Synthetic known opponent',seeded.roster_id,kind,1,1,rows[3].species,rows[1].species,rows[0].species,'loss'].join(',');
   const games=await request('tournament-analysis',{operation:'import-games',csv,preview:false});
   assert.equal(games.counts.valid,1);
   await page.locator('[data-tab=selection]').tap();
   // Use the published whole-event mode, not the default record chooser or
   // a fixture-only opener.
   await page.locator('#tourReadEvents').tap();
   await page.waitForFunction(value=>[...document.getElementById('tourWorkflowEvent').options].some(o=>o.value===value),kind);
   await page.locator('#tourWorkflowEvent').selectOption(kind);
   await page.locator('#tourEventAnalysisScope').selectOption('event');
   await page.locator('#tourPrepareEventAnalysis').tap();
   await page.getByRole('button',{name:'観測済みの対戦を開く'}).tap();
   const panel=page.locator('#tourEventPracticeCards .tour-winning-line'),a=panel.getByRole('group',{name:'A 今回比べる自分の3体'}).getByRole('combobox'),
    b=panel.getByRole('group',{name:'B 別の自分の3体・順番'}).getByRole('combobox'),
    foe=panel.getByRole('group',{name:/相手の順番（先発は観測済み/}).getByRole('combobox');
   await a.first().waitFor();
   const run=panel.getByRole('button',{name:'仮定条件を固定して比較'});
   assert.equal(await foe.first().isDisabled(),true);
   await run.tap();assert.equal(comparisons.length,0);
   for(const [i,j] of [0,2,3].entries())await a.nth(i).selectOption(String(j));
   for(const [i,j] of [3,0,1].entries())await b.nth(i).selectOption(String(j));
   // The event report's membership is sorted alphabetically; layout never supplies order.
   await foe.nth(1).selectOption('0');
   await foe.nth(2).selectOption('2');
   const known=[rows[3],rows[1],rows[0]];
   const positions=[...known].sort((x,y)=>x.species.localeCompare(y.species));
   for(const [i,row] of positions.entries()){
    for(const [j,field] of ['atk','def','hp','level'].entries())
     await panel.getByRole('group',{name:/相手の耐久条件/}).getByRole('spinbutton').nth(i*4+j).fill(String(row[field]));
   }
   await run.tap();assert.equal(comparisons.length,0);
   const consent=panel.getByRole('checkbox',{name:/仮定で固定する/});
   await consent.check();
   const replay=async()=>{
    const response=page.waitForResponse(r=>r.url().endsWith('/team-battle/party-continuity'));
    await run.tap();return (await response).json();
   };
   let reply=await replay();
   assert.deepEqual(reply.rows.map(r=>r.outcome),['opponent_ko_win','self_ko_win'],JSON.stringify(reply.rows));
   assert.deepEqual(comparisons[0].cases[0].members,known.map(project));
   const table=panel.getByRole('table');
   await table.waitFor();
   assert.match(await table.textContent(),/A.*負け.*B.*勝ち/s);
   const train=panel.getByRole('button',{name:'この勝った順番で最初から練習'});
   await train.waitFor();
   await consent.uncheck();assert.equal(await train.count(),0);
   await consent.check();
   for(const [i,j] of [2,0,1].entries())await a.nth(i).selectOption(String(j));
   reply=await replay();
   assert.equal(reply.rows[0].status,'uncomputed');
   await panel.getByText(/片方以上が未計算のため、勝ち筋は未検証/).waitFor();
   assert.equal(await train.count(),0,'a native uncomputed row is never a losing baseline');
   for(const [i,j] of [0,2,3].entries())await a.nth(i).selectOption(String(j));
   reply=await replay();
   await train.waitFor();
   assert.equal(starts.length,0,'comparison does not start battle');
   await train.tap();
   await page.waitForURL(url=>url.pathname==='/app/team-battle');
   await page.getByText(/選出の仮の相手を設定しました/).first().waitFor();
   const load=await page.evaluate(()=>({mine:quickOwnSlots,theirs:quickCpuSlots,
    nonceAbsent:sessionStorage.getItem('pvpoke-select-practice-transfer-v1')===null}));
   for(const [i,row] of load.mine.entries())assert.equal(row.species,comparisons[2].candidates[1].members[i].species);
   for(const [i,row] of load.theirs.entries())assert.equal(row.species,comparisons[2].cases[0].members[i].species);
   assert(load.nonceAbsent);
   assert.equal(starts.length,0);
   assert.deepEqual(errors,[]);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   console.log('native verified B win vs A loss, exact assumptions, no auto-start, one-use practice '+width+'px PASS');
  }finally{
   await browser?.close();proc.kill();
   if(proc.exitCode===null&&proc.signalCode===null)await new Promise(resolve=>proc.once('exit',resolve));
   fs.rmSync(storage,{recursive:true,force:true});
  }
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
