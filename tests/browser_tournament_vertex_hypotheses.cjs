'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),{spawn}=require('node:child_process'),{chromium}=require('playwright');
const code=`
import json,os,runpy,tempfile,time
from unittest.mock import patch
import pvpoke_tournament_gateway as g
now=int(time.time())
identity="runtime-review@approved-project.iam.gserviceaccount.com"
grant=dict(mode="vertex-admin-review-v1",project_id="approved-project",service_account=identity,confirmed_until=now+300)
policy=dict(confirmed_until=now+300,caps=[4_000_000,4_000_000,10_000_000,10_000_000],prices={
 "gemini-4-hydrogen":dict(input_microusd_per_million=1_500_000,output_microusd_per_million=7_500_000,
 input_token_upper_bound=1_048_576,output_tokens=300,thinking=["medium"])})
def mock(**settings):
 assert settings==dict(trusted_enable=True,project="approved-project",service_account=identity)
 rounds=0
 def analysis(**request):
  nonlocal rounds
  rounds+=1
  usage=dict(input_tokens=60,visible_output_tokens=12,thinking_tokens=26)
  if rounds==1:
   assert request["allow_functions"] and request["case_ids"]==("R001",) and not request["history"],request.keys()
   return dict(usage=usage,calls=[dict(name="compare_registered_trio",case_id="R001",reason="lead_pressure")],analysis=None)
  assert rounds==2 and not request["allow_functions"] and request["case_ids"]==()
  fact=request["history"][0]["result"]
  assert fact["method"]=="fixed_native_scenarios_not_probability" and fact["id"]=="C003"
  assert [row["candidate_id"] for row in fact["rows"]]==["A","B"]
  assert any(row["status"]=="completed" for row in fact["rows"]),fact
  assert all((row["status"]=="completed")==("outcome" in row) for row in fact["rows"]),fact
  assert not ({"owner_scope","privateReplay","opponent_members"} & set(fact))
  return dict(usage=usage,calls=[],analysis=dict(observations=["M001"],calculation_facts=["C003"],
    hypotheses=[dict(kind="lead_pressure",confidence="limited",evidence=["C003"],counterexamples=[])]))
 return analysis
with tempfile.TemporaryDirectory() as d, patch.object(g,'metadata_vertex_session',side_effect=mock), patch.object(g,'release_sdk_available',return_value=True):
 os.environ.update(PARTY_TEST_NATIVE_BATTLE="1",PVP_TEAM_BATTLE_ENABLED="1",PVP_TOURNAMENT_AI_PROVIDER="vertex",PVP_TOURNAMENT_AI_ENABLED="1",
   PVP_TOURNAMENT_AI_PROVIDER_ENABLED="1",PVP_TOURNAMENT_AI_VERTEX_PROJECT="approved-project",
   PVP_TOURNAMENT_AI_VERTEX_IDENTITY=identity,
   PVP_TOURNAMENT_AI_STORAGE_DIR=d,PVP_TOURNAMENT_AI_VERTEX_REVIEW=json.dumps(grant),
   PVP_TOURNAMENT_AI_VERIFIED_POLICY=json.dumps(policy))
 runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
(async()=>{
 const server=spawn('python',['-B','-c',code],{env:{PATH:process.env.PATH,HOME:process.env.HOME},stdio:['ignore','pipe','pipe']});
 let browser,stderr='';
 try{
  server.stderr.on('data',chunk=>stderr+=chunk);
  const conf=await new Promise((resolve,reject)=>{
   let buffer='';server.stdout.on('data',chunk=>{buffer+=chunk;const at=buffer.indexOf('\n');if(at>=0)resolve(JSON.parse(buffer.slice(0,at)));});
   server.on('exit',c=>reject(Error('fixture '+c+' '+stderr)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
  const page=await browser.newPage({viewport:{width:320,height:800}});
  const errors=[],wire=[],matrices=[],registryReads=[];
  const operations=()=>wire.map(call=>call.operation);
  page.on('response',async r=>{if(r.url().endsWith('/app-api/team-battle/party-continuity'))matrices.push({request:r.request().postDataJSON(),status:r.status(),reply:await r.json()});});
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>route.request().url().startsWith(conf.url+'/')?route.continue():route.abort());
  page.on('request',r=>{
   if(!r.url().endsWith('/app-api/tournament-analysis'))return;
   const data=r.postDataJSON();
   wire.push(data);
   if(data.operation==='list-opponents')registryReads.push(r.headers().authorization==='Bearer '+conf.key);
  });
  await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await page.locator('#login').click();
  await page.waitForSelector('#workspace:not([hidden])');
  await page.getByRole('button',{name:'切り替え・保存',exact:true}).click();
  await page.selectOption('#saved',await page.locator('#saved option').nth(1).getAttribute('value'));
  await page.locator('#load').click();
  await page.waitForFunction(()=>document.getElementById('partyLibraryMessage').textContent.includes('読み込みました'));
  await page.locator('#partyLibraryClose').click();
  await page.locator('[data-tab=selection]').click();
  const rows=JSON.parse(fs.readFileSync('tests/fixtures/strategy_rows.json'));
  const csv=rows.map(r=>[r.species,r.fast,r.charged1,r.charged2,r.atk,r.def,r.hp].join(',')).join('\n');
  const enemy=page.locator('#enemy'),enemyBox=page.locator('#selection details').filter({has:enemy});
  if(!await enemyBox.evaluate(n=>n.open))await enemyBox.locator('summary').click();
  await enemy.fill(csv);await enemy.blur();
  await page.locator('#tournamentExport summary').first().click();
  await page.locator('#tournamentHistory').fill('7,1,quagsire,azumarill,?');
  await page.locator('#tournamentHistoryPermitted').check();
  await page.locator('#tournamentBuildExport').click();
  const manual=await page.locator('#tournamentExportPreview').inputValue();
  assert(manual.includes('M001'),await page.locator('#tournamentExportStatus').textContent());
  await page.locator('#tournamentVertexReview summary').click();
  await page.locator('#tournamentVertexHypotheses').check();
  await page.locator('#tournamentVertexPrepare').click();
  assert.match(await page.locator('#tournamentVertexStatus').textContent(),/先に現在の通常GL/);
  // Selection opens the owner's empty registry as a read-only restore. No
  // Vertex settings, provider execution, analysis or write may happen here.
  assert.deepEqual(operations(),['list-opponents']);
  assert.deepEqual(registryReads,[true]);

  await page.selectOption('#practiceOpponentMode','manual');
  await page.locator('#practiceOpen').click();
  for(const i of [2,0,1])await page.locator('#practicePick .tools button').nth(i).click();
  await page.getByRole('button',{name:'選出を確定して振り返る',exact:true}).click();
  const summary=page.getByText('同じ相手でA/Bの対戦を比較',{exact:true});
  await summary.waitFor({timeout:60000});
  await page.waitForFunction(()=>activeJob===null);
  await summary.click();
  const details=summary.locator('..'),slots=details.getByRole('group',{name:'B 別の選出・順番'}).getByRole('combobox'),candidate=slots.last();
  for(const [index,slot] of [5,4,3].entries())await slots.nth(index).selectOption(String(slot));
  const compare=details.getByRole('button',{name:'同じ条件で比較',exact:true});
  const table=details.getByRole('table',{name:'同条件で比較（固定シナリオ）'});
  await compare.click();await table.waitFor();
  const initial=await candidate.inputValue();
  const selectedAlt=await candidate.locator('option').evaluateAll((options,current)=>{
   return options.map(o=>o.value).find(value=>value&&value!==current);
  },initial);
  await page.locator('#tournamentVertexPrepare').click();
  await page.waitForFunction(()=>!document.getElementById('tournamentVertexPrepare').disabled);
  assert(await page.locator('#tournamentVertexControls').isVisible(),JSON.stringify({status:await page.locator('#tournamentVertexStatus').textContent(),last:matrices.at(-1)?.request,counts:matrices.at(-1)?.reply?.counts,scope:await page.evaluate(()=>tournamentHypothesis?.case||null)}));
  await page.locator('#tournamentVertexConsent').check();
  await candidate.selectOption(selectedAlt);
  await page.locator('#tournamentVertexRun').click();
  assert.match(await page.locator('#tournamentVertexStatus').textContent(),/送信していません/);
  assert.deepEqual(operations(),['list-opponents','get-settings']);
  await candidate.selectOption(initial);
  await compare.click();await table.waitFor();
  await page.locator('#tournamentVertexPrepare').click();
  await page.waitForFunction(()=>!document.getElementById('tournamentVertexPrepare').disabled);
  assert(await page.locator('#tournamentVertexControls').isVisible(),JSON.stringify({status:await page.locator('#tournamentVertexStatus').textContent(),last:matrices.at(-1)?.request,counts:matrices.at(-1)?.reply?.counts,scope:await page.evaluate(()=>tournamentHypothesis?.case||null)}));
  assert.equal(await page.locator('#tournamentVertexRun').isDisabled(),true);
  const preview=JSON.parse(await page.locator('#tournamentVertexPreview').inputValue());
  assert.deepEqual(preview.観測データ.analysis,{static:null,dynamic:null});
  assert.deepEqual(Object.keys(preview.追加比較_サーバー内のみ).sort(),['opponent','own_a','own_b']);
  await page.locator('#tournamentVertexConsent').check();
  const pending=page.waitForResponse(r=>r.url().endsWith('/app-api/tournament-analysis')&&r.request().postDataJSON()?.operation==='run-vertex-review');
  await page.locator('#tournamentVertexRun').click();
  const response=await pending,result=await response.json();
  assert.equal(response.status(),200,JSON.stringify(result));
  assert.equal(result.status,'complete',JSON.stringify(result));
  assert.equal(result.calculations.length,1);
  assert.equal(result.calculations[0].result.id,'C003');
  assert.deepEqual(operations(),['list-opponents','get-settings','get-settings','run-vertex-review']);
  const posted=wire.at(-1);
  assert.equal(posted.action,'hypotheses');
  assert.equal(posted.consent,true);
  assert.deepEqual(posted.report,preview.観測データ);
  assert.deepEqual(posted.fixed_case,preview.追加比較_サーバー内のみ);
  await page.waitForFunction(()=>document.getElementById('tournamentVertexResult').textContent.includes('C003'));
  assert.equal(await page.locator('#tournamentVertexConsent').isChecked(),false);
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  assert.equal(errors.length,0,errors.join('\n'));
  console.log('Vertex hypotheses: Chromium 320/390, actual auth/Native R001, two mocked model rounds, consent and stale guard');
 }finally{if(browser)await browser.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
