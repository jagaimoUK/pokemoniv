'use strict';
const assert=require('node:assert/strict'),{spawn}=require('node:child_process'),{chromium}=require('playwright');
async function boot(mode){
 const child=spawn('python',['tests/tournament_synthetic_browser_fixture.py'],
  {env:{...process.env,TOURNAMENT_SYNTH_TEST_MODE:mode},stdio:['ignore','pipe','pipe']});
 let stderr='',buf='';
 child.stderr.on('data',x=>stderr+=x);
 const conf=await new Promise((resolve,reject)=>{
  child.on('exit',code=>reject(Error(code+' '+stderr)));
  child.stdout.on('data',c=>{buf+=c;if(buf.includes('\n'))resolve(JSON.parse(buf.split('\n')[0]));});
 });
 return {child,conf};
}
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:['--no-sandbox','--disable-dev-shm-usage']});
 try{for(const mode of ['disabled','missing-sdk','mock']){
  const {child,conf}=await boot(mode);
  try{
   for(const width of mode==='mock'?[320,390]:[390]){
    const page=await browser.newPage({viewport:{width,height:850}}),req=[],errors=[];
    page.on('request',r=>{if(r.url().endsWith('/app-api/tournament-analysis'))req.push(r.postDataJSON());});
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto(conf.url+'/app/party');
    await page.fill('#key',conf.key);await page.click('#login');
    await page.waitForSelector('#workspace:not([hidden])');await page.locator('[data-tab=selection]').click();
    assert.equal(await page.locator('#tournamentExport').count(),1);
    assert.equal(req.length,0);
    const panel=page.locator('#tournamentSyntheticSmoke');
    if(mode!=='mock'){
     assert.equal(await panel.count(),0);
     const response=await page.request.post(conf.url+'/app-api/tournament-analysis',{headers:{Origin:conf.url,Authorization:'Bearer '+conf.key},data:{operation:'get-settings'}});
     assert.equal(response.status(),503);
    }else{
     assert.equal(await panel.count(),1);
     assert.equal(await page.locator('#tournamentSyntheticControls').isVisible(),false);
     await panel.locator('summary').click();
     await page.click('#tournamentSyntheticCheck');
     await page.waitForSelector('#tournamentSyntheticControls:not([hidden])');
     assert(await page.locator('#tournamentSyntheticExecute').isDisabled());
     await page.locator('#tournamentSyntheticConsent').check();
     await page.click('#tournamentSyntheticExecute');
     await page.waitForFunction(()=>[
      '合成試験が完了しました。',
      'Gemini試験を利用できません。上の手動出力はそのまま使えます。'
     ].includes(document.querySelector('#tournamentSyntheticStatus').textContent));
     assert.equal((await page.locator('#tournamentSyntheticStatus').textContent()).includes('完了'),width===320);
     assert.deepEqual(req[0],{operation:'get-settings'});
     assert.deepEqual(Object.keys(req[1]).sort(),['consent','operation','request_id']);
     assert.equal(req[1].operation,'run-synthetic');
     assert(await page.locator('#tournamentSyntheticExecute').isDisabled());
    }
    assert.deepEqual(errors,[]);
    console.log('PASS',mode,width);
    await page.close();
   }
  }finally{child.kill();}
 }}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
