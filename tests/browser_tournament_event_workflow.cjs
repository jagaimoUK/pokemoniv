'use strict';
const assert=require('node:assert/strict');
const {spawn,execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {chromium}=require('playwright');
const {pokemon}=require('./fixtures/strategy_gamemaster.json');
const species=pokemon.slice(0,6);
const rounds=[3,3,3,2,2,2],alias=i=>'Synthetic entrant '+(i+1);
const rosterCsv=['opponent,P1,P2,P3,P4,P5,P6',...rounds.map((_,i)=>[alias(i),...species.map((p,j)=>[p.speciesId,p.fastMoves[0],p.chargedMoves[0],p.chargedMoves[1]||'',1480+i+j].join('|'))].join(','))].join('\n');
const gamesCsv=rounds.flatMap((n,i)=>Array.from({length:n},(_,j)=>[alias(i),i+1,j+1,species[0].speciesId,species[1].speciesId,species[2].speciesId,j?'win':'loss'].join(','))).join('\n');
const py=`
import json,os,runpy,time
from unittest.mock import patch
import pvpoke_tournament_gateway as g
now=int(time.time())
identity="workflow-test@approved-project.iam.gserviceaccount.com"
policy=dict(confirmed_until=now+180,caps=[1000]*4 if os.environ["TOUR_UI_BUDGET"]=="blocked" else [4_000_000,4_000_000,10_000_000,10_000_000],prices={
 "gemini-4-hydrogen":dict(input_microusd_per_million=1_500_000,output_microusd_per_million=7_500_000,
 input_token_upper_bound=1_048_576,output_tokens=300,thinking=["medium"])})
def preflight(**kwargs):
 def call(**kw):
  assert os.environ["TOUR_UI_BUDGET"]!="blocked"
  report=kw["report"]
  assert len(report["opponents"])==6 and len(report["observations"]["matches"])==15, report.keys()
  assert "Synthetic entrant" not in json.dumps(report) and "Synthetic Workflow Event" not in json.dumps(report)
  assert "1480" not in json.dumps(report)
  assert not kw["allow_functions"]
  return dict(usage=dict(input_tokens=50,visible_output_tokens=12,thinking_tokens=20),calls=[],
   analysis=dict(observations=["M001"],calculation_facts=[],hypotheses=[dict(kind="lead_pressure",confidence="limited",evidence=["M001"],counterexamples=[])]))
 return call
with patch.object(g,'metadata_vertex_session',side_effect=preflight),patch.object(g,'release_sdk_available',return_value=True):
 os.environ.update(PVP_TEAM_BATTLE_ENABLED="1",PVP_TOURNAMENT_AI_PROVIDER="vertex",PVP_TOURNAMENT_AI_ENABLED="1",
   PVP_TOURNAMENT_AI_PROVIDER_ENABLED="1",PVP_TOURNAMENT_AI_VERTEX_PROJECT="approved-project",PVP_TOURNAMENT_AI_VERTEX_IDENTITY=identity,
   PVP_TOURNAMENT_AI_VERTEX_REVIEW=json.dumps(dict(mode="vertex-admin-review-v1",project_id="approved-project",service_account=identity,confirmed_until=now+180)),
   PVP_TOURNAMENT_AI_VERIFIED_POLICY=json.dumps(policy))
 runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
const counters=`
import json,sqlite3,sys
from pathlib import Path
p=Path(sys.argv[1])/"tournament_analysis_history.sqlite3"
if not p.exists(): print("[0,0,0]")
else:
 with sqlite3.connect(p.as_uri()+"?mode=ro",uri=True) as db:
  print(json.dumps([db.execute("SELECT COUNT(*) FROM tournament_opponents_v1").fetchone()[0],
    db.execute("SELECT COALESCE(SUM(json_array_length(slots)),0) FROM tournament_rosters_v1").fetchone()[0],
    db.execute("SELECT COUNT(*) FROM tournament_games_v1").fetchone()[0]]))
`;
async function scenario(width,mode){
 const folder=fs.mkdtempSync(path.join(os.tmpdir(),'tournament-workflow-ui-'));
 const server=spawn('python',['-B','-c',py],{env:{...process.env,PVP_TOURNAMENT_AI_STORAGE_DIR:folder,TOUR_UI_BUDGET:mode},stdio:['ignore','pipe','inherit']});
 let browser,page;
 try{
  const conf=await new Promise((resolve,reject)=>{let b='';server.stdout.on('data',s=>{b+=s;const i=b.indexOf('\n');if(i>=0)resolve(JSON.parse(b.slice(0,i)));});server.on('exit',c=>reject(Error('fixture '+c)));});
  const counts=()=>JSON.parse(execFileSync('python',['-B','-c',counters,folder],{encoding:'utf8'}));
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
  const context=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844},permissions:['clipboard-read','clipboard-write']});
  page=await context.newPage();page.setDefaultTimeout(8000);
  const calls=[],errors=[],externals=[],http=[];
  page.on('pageerror',e=>errors.push(String(e)));
  page.on('request',r=>{if(r.url().endsWith('/app-api/tournament-analysis'))calls.push(r.postDataJSON());});
  page.on('response',r=>{if(r.url().endsWith('/app-api/tournament-analysis'))http.push([r.request().postDataJSON().operation,r.status()]);});
  await context.route('**/*',r=>{if(r.request().url().startsWith(conf.url+'/'))return r.continue();externals.push(r.request().url());return r.abort();});
  const tap=id=>page.locator('#'+id).tap();
  const ready=()=>page.waitForFunction(()=>!document.querySelector('#tourPreviewCsv').disabled);
  const quiet=()=>page.waitForFunction(()=>document.querySelector('#tournamentRegistry').getAttribute('aria-busy')!=='true');
  await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await tap('login');await page.locator('#workspace:not([hidden])').waitFor();
  await tap('partyLibraryOpen');await page.selectOption('#saved',await page.locator('#saved option').nth(1).getAttribute('value'));await tap('load');
  await page.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('読み込みました'));await tap('partyLibraryClose');
  await page.locator('.tabs [data-tab=selection]').tap();
  const stages=await page.locator('#tournamentRegistry .tour-workflow-step > h3').allTextContents();
  assert.deepEqual(stages,['1. 大会と自分のパーティ','2. 相手の編成を登録','3. 選出と勝敗を記録','4. 大会・相手を分析','5. 次に変えること','6. 相手を選んで練習']);
  const ys=await page.locator('#tournamentRegistry .tour-workflow-step').evaluateAll(es=>es.map(e=>Math.trunc(e.getBoundingClientRect().top+scrollY)));
  assert(ys.every((y,i)=>i===0||y>ys[i-1]));assert.match(await page.locator('#tourOwnParty').innerText(),/6\/6/);
  assert.equal(await page.locator('#tourAdd').isVisible(),true);assert.equal(await page.locator('#tourNextOpponent').isVisible(),true);
  assert.equal(await page.locator('#tourOpenRosterCsv').isVisible(),true);assert.equal(await page.locator('#tourOpenGameCsv').isVisible(),true);
  await page.getByText('大会を新しく指定',{exact:true}).tap();
  await page.locator('#tourWorkflowEventNew').fill('Synthetic Workflow Event');await page.locator('#tourWorkflowDate').fill('2026-12-01');await tap('tourUseEventNew');await quiet();
  const event=await page.locator('#tourWorkflowEvent').inputValue();assert.match(event,/^[0-9a-f]{32}$/);
  assert.match(await page.locator('#tourWorkflowEvent option:checked').textContent(),/Synthetic Workflow Event.*2026-12-01/);
  await tap('tourContinueRoster');
  assert.equal(await page.evaluate(()=>document.activeElement.id),'tourStepRosterTitle');
  await tap('tourOpenRosterCsv');
  assert.equal(await page.evaluate(()=>document.activeElement.id),'tourCsvText');
  const csv=page.locator('#tourCsvText');
  let pasted=0;
  async function paste(raw){
   pasted++;await page.evaluate(value=>navigator.clipboard.writeText(value),raw);
   await csv.focus();await page.keyboard.press('Control+V');assert.equal(await csv.inputValue(),raw);
   await tap('tourPreviewCsv');await ready();await page.locator('#tourSaveCsv').waitFor();
  }
  assert.deepEqual(counts(),[0,0,0]);
  await paste(rosterCsv);await tap('tourSaveCsv');await ready();
  assert.deepEqual(counts(),[6,36,0]);assert.equal(await page.locator('#tourCsvKind').inputValue(),'games-multi');
  assert.equal(await page.locator('#tourStepRecord #tourCsvText').isVisible(),true);
  assert.equal(await page.evaluate(()=>document.activeElement.id),'tourCsvText');
  await paste(gamesCsv);await tap('tourSaveCsv');await ready();
  assert.deepEqual(counts(),[6,36,15]);assert.equal(pasted,2);
  assert.match(await page.locator('#tourCsvStatus').innerText(),/登録しました/);
  await tap('tourContinueAnalysis');assert.equal(await page.evaluate(()=>document.activeElement.id),'tourStepAnalysisTitle');
  // The landing screen now defaults to choosing saved records. Exercise the
  // explicitly selected whole-event mode, preserving legacy event history.
  const scope=page.locator('#tourEventAnalysisScope');
  assert.equal(await scope.inputValue(),'records');
  await scope.selectOption('event');
  const summary=page.locator('#tourEventSummary');
  await tap('tourPrepareEventAnalysis');
  await summary.getByText(/6人・6編成・15試合/).waitFor();
  await page.locator('#tourEventMethods:not([hidden])').waitFor();
  assert.match(await page.locator('#tourEventSummary').innerText(),/6人・6編成・15試合/);
  const comparison=page.locator('#tourEventSummary').getByRole('table',{name:'相手ごとの観測比較'});
  assert.equal(await comparison.locator('tbody tr').count(),6);
  // The old frequency table is now accessible progress bars with observed denominators.
  await page.getByText('確認できた相手の先発',{exact:true}).tap();
  assert.equal(await page.getByRole('progressbar',{name:/マリルリ.*15\/15試合/}).count(),1);
  assert.equal(calls.some(x=>x.operation==='run-event-vertex-review'),false);
  await tap('tourCopyEventAnalysis');
  const out=await page.evaluate(()=>navigator.clipboard.readText()).catch(()=>page.locator('#tourEventReport').inputValue());
  const anon=JSON.parse(out);assert.equal(anon.opponents.length,6);assert.equal(anon.observations.matches.length,15);
  assert.doesNotMatch(out,/Synthetic entrant|Synthetic Workflow Event|1480/);
  assert.equal(await page.locator('#tourRunEventAnalysis').isDisabled(),true);
  await page.locator('#tourEventVertexConsent').check();await tap('tourRunEventAnalysis');
  await page.waitForFunction(()=>!document.querySelector('#tourEventVertexConsent').checked&&!document.querySelector('#tourPrepareEventAnalysis').disabled);
  const run=calls.filter(x=>x.operation==='run-event-vertex-review');
  assert.equal(run.length,1);assert.equal(run[0].event_id,event);assert.equal(run[0].consent,true);assert.match(run[0].digest,/^[a-f0-9]{64}$/);
  assert.equal(run[0].own.length,6);
  if(mode==='blocked'){
   assert.match(await page.locator('#tourEventVertexBudget').innerText(),/APIなし版/);
   assert.equal(await page.locator('#tourCopyEventAnalysis').isEnabled(),true);
   assert.equal(await page.locator('#tourEventReport').inputValue(),out);
   const matcher='**/app-api/tournament-analysis';
   const disconnect=r=>r.request().postDataJSON().operation==='prepare-event-analysis'?r.fulfill({status:502,body:'Synthetic offline fixture'}):r.continue();
   await page.route(matcher,disconnect);
   await tap('tourPrepareEventAnalysis');
   await page.waitForFunction(()=>document.querySelector('#tourEventAnalysisStatus').textContent.includes('前回この条件で確認したAPIなし出力'));
   await page.unroute(matcher,disconnect);
   assert.equal(await page.locator('#tourEventReport').inputValue(),out);
   assert.equal(calls.filter(x=>x.operation==='run-event-vertex-review').length,1);
   assert.deepEqual(counts(),[6,36,15]);
  }else{
   assert.match(await page.locator('#tourEventVertexBudget').innerText(),/履歴に保存しました/);
   await page.locator('#tourEventAnalysisResults > details > summary').tap();
   assert.match(await page.locator('#tourEventAnalysisResults').innerText(),/先発への圧力/);
   assert.match(await page.locator('#tourStepImprove').innerText(),/初手を1枠だけ変えて比較/);
   await tap('tourContinuePractice');assert.equal(await page.evaluate(()=>document.activeElement.id),'tourStepPracticeTitle');
   await page.locator('#tourEventPracticeCards button').first().tap();
   await page.locator('#practicePick:not([hidden])').waitFor();
   assert.equal(await page.locator('#practicePick .tools button').count(),6);
   const other=page.locator('#practicePick .tools button');
   for(const i of [1,0,2])await other.nth(i).tap();
   await page.getByRole('button',{name:'選出を確定して振り返る',exact:true}).tap();
   await page.waitForFunction(()=>document.querySelector('#practiceReview').textContent.includes('選出の振り返り'),undefined,{timeout:20000});
   // The cookie restores the app view, but protected records require the owner reconnect.
   await page.reload();await page.locator('#workspace:not([hidden])').waitFor();
   await page.locator('.tabs [data-tab=selection]').tap();
   await page.locator('#tourRegistryKey').fill(conf.key);await page.getByRole('button',{name:'接続して復元'}).tap();await quiet();
   await page.waitForFunction(()=>document.querySelector('#tourOpponent').options.length===7);
   await page.waitForFunction(id=>document.querySelector('#tourWorkflowEvent').value===id,event);
   await scope.selectOption('event');
   const lookup=page.waitForRequest(r=>r.url().endsWith('/app-api/tournament-analysis')&&r.postDataJSON().operation==='list-history');
   await tap('tourHistoryLink');assert.equal((await lookup).postDataJSON().event_id,event);
   await page.locator('#tournamentHistoryEntries ul button').first().tap();
   await page.waitForFunction(()=>document.querySelector('#tournamentHistoryDetail').textContent.includes('15試合'));
  }
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.deepEqual(errors,[]);assert.deepEqual(externals,[]);
  assert.equal(http.some(x=>x[1]===429),false,JSON.stringify(http));
  console.log('event workflow '+width+'px '+mode+': 2 pastes → real 6/36/15 → same anonymous data, consent, '+(mode==='blocked'?'budget guard':'private history + actual practice')+' PASS');
 }catch(e){
  if(page)console.error('workflow state',await page.evaluate(()=>Object.fromEntries(['tourNotice','tourWorkflowEventStatus','tourCsvStatus','tourCsvError','tourEventAnalysisStatus','tourEventVertexBudget','tournamentHistoryStatus','status'].map(k=>[k,document.getElementById(k)?.textContent]))).catch(()=>null));
  throw e;
 }finally{await browser?.close();server.kill();await new Promise(r=>server.once('exit',r));fs.rmSync(folder,{recursive:true,force:true});}
}
(async()=>{for(const width of [320,390])for(const mode of ['normal','blocked'])await scenario(width,mode);})().catch(e=>{console.error(e);process.exitCode=1;});
