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
 def analysis(**request):
  assert not request["allow_functions"]
  return dict(usage=dict(input_tokens=60,visible_output_tokens=12,thinking_tokens=26),calls=[],
    analysis=dict(observations=["M001"],calculation_facts=[],hypotheses=[]))
 return analysis
with tempfile.TemporaryDirectory() as d, patch.object(g,'metadata_vertex_session',side_effect=mock), patch.object(g,'release_sdk_available',return_value=True):
 os.environ.update(PVP_TOURNAMENT_AI_PROVIDER="vertex",PVP_TOURNAMENT_AI_ENABLED="1",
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
  const errors=[],wire=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>route.request().url().startsWith(conf.url+'/')?route.continue():route.abort());
  const registryReads=[];
  page.on('request',r=>{
   if(!r.url().endsWith('/app-api/tournament-analysis'))return;
   const payload=r.postDataJSON();
   if(payload.operation==='list-opponents')registryReads.push(payload);
   else wire.push(payload);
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
  await page.locator('#tournamentHistory').fill('7,1,ヌオー,マリルリ,?');
  await page.locator('#tournamentHistoryPermitted').check();
  await page.locator('#tournamentBuildExport').click();
  const manual=await page.locator('#tournamentExportPreview').inputValue();
  assert(manual.includes('M001'));
  await page.locator('#tournamentVertexReview summary').click();
  const privateAlias='対戦相手A';
  await page.locator('#tournamentPrivateOpponent').fill(privateAlias);
  assert.equal(await page.locator('#tournamentSyntheticSmoke').count(),0);
  assert.deepEqual(registryReads,[{operation:'list-opponents'}]);
  assert.equal(wire.length,0);
  await page.locator('#tournamentVertexPrepare').click();
  await page.locator('#tournamentVertexControls:not([hidden])').waitFor();
  assert.equal(wire.length,1);
  assert.deepEqual(wire[0],{operation:'get-settings'});
  assert.equal(await page.locator('#tournamentVertexRun').isDisabled(),true);
  let preview=JSON.parse(await page.locator('#tournamentVertexPreview').inputValue());
  assert.deepEqual(preview.analysis,{static:null,dynamic:null});
  assert.equal(preview.observations.matches[0].series,'S01');
  await page.locator('#tournamentVertexConsent').check();
  assert.equal(await page.locator('#tournamentExportPreview').inputValue(),manual);
  await page.locator('#tournamentHistory').fill('7,1,オニドリル,マリルリ,?');
  await page.locator('#tournamentVertexRun').click();
  assert.match(await page.locator('#tournamentVertexStatus').textContent(),/送信していません/);
  assert.equal(wire.length,1);
  await page.locator('#tournamentVertexPrepare').click();
  await page.locator('#tournamentVertexControls:not([hidden])').waitFor();
  preview=JSON.parse(await page.locator('#tournamentVertexPreview').inputValue());
  assert.equal(preview.observations.matches[0].lead,'fearow');
  await page.locator('#tournamentVertexConsent').check();
  const pending=page.waitForResponse(r=>r.url().endsWith('/app-api/tournament-analysis')&&r.request().postDataJSON()?.operation==='run-vertex-review');
  await page.locator('#tournamentVertexRun').click();
  const response=await pending, result=await response.json();
  assert.equal(response.status(),200,JSON.stringify(result));
  assert.equal(result.status,'complete',JSON.stringify(result));
  await page.waitForFunction(()=>document.getElementById('tournamentVertexResult').textContent.includes('M001'));
  assert.equal(wire.length,3);
  assert.equal(wire[2].operation,'run-vertex-review');
  assert.equal(wire[2].consent,true);
  assert.deepEqual(wire[2].report,preview);
  assert.equal(wire[2].private_opponent_alias,privateAlias);
  assert.equal(JSON.stringify(wire[2].report).includes(privateAlias),false);
  assert.equal(result.history_saved,true);
  await page.locator('#tournamentAnalysisHistory summary').click();
  await page.locator('#tournamentHistoryLoad').click();
  await page.locator('#tournamentHistoryEntries').getByRole('button',{name:privateAlias+' の履歴に絞る'}).waitFor();
  await page.locator('#tournamentHistoryEntries ul button').first().click();
  await page.waitForFunction(expected=>document.getElementById('tournamentHistoryDetail').textContent.includes(expected),privateAlias);
  assert.match(await page.locator('#tournamentHistoryDetail').textContent(),/M001/);
  assert.equal(wire.filter(x=>x.operation==='run-vertex-review').length,1);
  assert.equal(await page.locator('#tournamentVertexConsent').isChecked(),false);
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  assert.equal(errors.length,0,errors.join('\n'));
  console.log('Vertex administrator review via actual local authenticated HTTP: 320/390, explicit consent, stale guard, no provider I/O');
 }finally{if(browser)await browser.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
