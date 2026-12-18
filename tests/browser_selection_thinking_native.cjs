"use strict";
// No external traffic. Use the same approved GameMaster/CPM and synthetic
// card fixture as browser_tournament_winning_line.cjs, through the 6→3 UI.
const assert=require("node:assert/strict"),{spawn}=require("node:child_process"),{chromium}=require("playwright"), rows=require('./fixtures/strategy_rows.json');
assert(process.env.TASK34_APPROVED_DATA_DIR,'Approved fixed GameMaster and CPM required');
const fields=['species','fast','charged1','charged2','atk','def','hp'];
const project=row=>({...Object.fromEntries(fields.map(k=>[k,row[k]])),level_override:row.level});
(async()=>{
 const proc=spawn("python",["-B","tests/party_strategy_fixture_server.py"],{env:{...process.env,PVP_TEAM_BATTLE_ENABLED:"1",PARTY_TEST_NATIVE_BATTLE:"1"},stdio:["ignore","pipe","inherit"]});
 let browser;
 try{
  const conf=await new Promise((resolve,reject)=>{let bytes='';proc.stdout.on('data',buf=>{bytes+=buf;if(bytes.includes('\n'))resolve(JSON.parse(bytes.split('\n')[0]));});proc.on('exit',reject);});
  browser=await chromium.launch({executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:['--no-sandbox','--disable-dev-shm-usage']});
  for(const width of [320,390]){
  const context=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
  await context.route('**/*',r=>r.request().url().startsWith(conf.url+'/')?r.continue():r.abort());
  const page=await context.newPage(),errors=[],starts=[];page.on('pageerror',error=>errors.push(error.message));
  page.on('request',req=>{if(req.url().endsWith('/app-api/team-battle/start'))starts.push(req.url());});
  await page.addInitScript(()=>{
   if(location.pathname==='/app/team-battle')window.selectionThinkingTransfer=sessionStorage.getItem('pvpoke-select-practice-transfer-v1');
  });
  await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
  await page.waitForSelector('#workspace:not([hidden])');
  const own=rows.map(project);
  const saved=await page.evaluate(async members=>{const party=await api('party/save',{name:'Native exact fixture A/B',members,ruleset:'cp1500-lv50'});populateSaved((await api('party/list')).items);return party;},own);
  await page.getByRole('button',{name:'パーティ',exact:true}).tap();await page.locator('#saved').selectOption(saved.id);await page.locator('#load').tap();
  await page.waitForFunction(()=>document.getElementById('partyLibraryMessage').textContent.includes('読み込みました'));
  await page.getByRole('dialog',{name:'パーティを保存・切り替え'}).getByRole('button',{name:'閉じる',exact:true}).tap();
  await page.locator('[data-tab=selection]').tap();await page.locator('#selection details').filter({has:page.locator('#enemy')}).locator('summary').tap();
  await page.locator('#enemy').fill(rows.map(r=>fields.map(k=>r[k]).join(',')).join('\n'));await page.locator('#enemy').blur();
  for(const [i,r] of rows.entries()){
   const slot=page.locator('#selection details.mon').nth(i);
   if(!await slot.evaluate(n=>n.open))await slot.locator('summary').tap();
   await slot.locator('[data-field=level_override]').fill(String(r.level));await slot.locator('[data-field=level_override]').blur();
  }
  await page.selectOption('#practiceOpponentMode','manual');await page.locator('#practiceOpen').tap();
  const p=page.locator('#practicePick'),n=page.locator('#selectionThinkingComparison');
  for(const i of [0,2,3])await p.locator('.tools button').nth(i).tap();
  await p.getByRole('button',{name:'選出を確定して振り返る'}).tap();
  await n.getByRole('heading').waitFor({timeout:45000});
  await n.getByText('動的3対3試算（自分の回答と推薦A）',{exact:true}).tap();
  const reply=page.waitForResponse(r=>r.url().endsWith('/app-api/team-battle/party-continuity'));
  await n.getByRole('button',{name:'この条件で3対3を試算',exact:true}).tap();
  const response=await reply,b=await response.json(),wire=response.request().postDataJSON();
  assert.equal(response.status(),200);
  assert.equal(b.comparison,'fixed_native_scenarios_not_probability');
  assert.equal(b.counts.requested,4);
  assert.equal(wire.policy,'native-standard-both-v1');
  assert.deepEqual(wire.candidates[0].members,[0,2,3].map(i=>own[i]));
  assert.deepEqual(wire.cases.map(x=>x.members),[[2,1,4],[3,1,4]].map(indices=>indices.map(i=>own[i])));
  assert(b.counts.completed>0);
  assert(b.rows.some(x=>x.reason==='timeout'),'fixture includes a genuine incomplete battle');
  assert(b.rows.some(x=>x.status==='completed'&&x.first_ko?.after?.own),'completed case carries actual KO resources');
  console.log('6→3 native',width,'px',b.counts,b.rows.map(x=>[x.status,x.outcome||x.reason,x.decisions]));
  const accepted=n.getByText('完走 '+b.counts.completed+'/'+b.counts.requested+'件。未完走は負けに含めません。',{exact:true});await accepted.waitFor();
  await n.getByText(/未完走（対戦が時間切れ）/).first().waitFor();
  await n.getByText(/推薦A：勝ち/).first().waitFor();
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  if(process.env.PARTY_THINKING_SCREENSHOTS)
    await n.screenshot({path:process.env.PARTY_THINKING_SCREENSHOTS+"/native-"+width+".png"});
  await n.getByText('相手3体・数値・未計算の理由',{exact:true}).tap();
  await n.getByRole('button',{name:'自分の選出で練習：計算上厳しい',exact:true}).tap();
  await page.waitForURL(url=>url.pathname==='/app/team-battle');
  await page.getByText(/選出の仮の相手を設定しました/).first().waitFor();
  const transfer=await page.evaluate(()=>JSON.parse(window.selectionThinkingTransfer));
  assert.deepEqual(transfer.payload.own_members,wire.candidates[0].members);
  assert.deepEqual(transfer.payload.opponent_members,wire.cases[0].members);
  assert.deepEqual(starts,[],"a practice shortcut pre-fills the existing battle entry; user still starts it");
  assert.deepEqual(errors,[]);
  await context.close();
  }
 }finally{await browser?.close();proc.kill();}
})().catch(e=>{console.error(e);process.exitCode=1});
