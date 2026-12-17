'use strict';
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {chromium}=require('playwright');
const path=require('node:path');
const fs=require('node:fs');
const injected=process.env.TOURNAMENT_DOC_UI_FILE||'';
const code=`
import importlib.util,os,runpy,sys
candidate=os.environ.get("TOURNAMENT_REGISTRY_FIXTURE")
if candidate:
 sys.path.insert(0,os.getcwd())
 spec=importlib.util.spec_from_file_location("pvpoke_party_ui",os.path.join(candidate,"pvpoke_party_ui.py"))
 m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m
 import pathlib
 orig=pathlib.Path.read_text
 def read(self,*args,**kw):
  if str(self).startswith(candidate) and not self.exists():return orig(pathlib.Path.cwd()/self.name,*args,**kw)
  return orig(self,*args,**kw)
 pathlib.Path.read_text=read;spec.loader.exec_module(m);pathlib.Path.read_text=orig
runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
(async()=>{
 const child=spawn('python',['-B','-c',code],{env:process.env,stdio:['ignore','pipe','pipe']});
 let browser,stderr='';
 try{
  child.stderr.on('data',s=>stderr+=s);
  const conf=await new Promise((resolve,reject)=>{
   let b='';child.stdout.on('data',x=>{b+=x;const i=b.indexOf('\n');if(i>=0)resolve(JSON.parse(b.slice(0,i)));});
   child.on('exit',c=>reject(Error('fixture '+c+' '+stderr)));
  });
  for(const width of [320,390]){
   browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
   const context=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   const page=await context.newPage();
   const reads=[],sends=[],registryReads=[],external=[],jsErrors=[];let denied=0;
   page.on('pageerror',e=>jsErrors.push(e.message));
   const a={species:'azumarill',fast:'BUBBLE',charged1:null,charged2:null,cp:1489};
   const sk={species:'skarmory',fast:'AIR_SLASH',charged1:null,charged2:null};
   const mk=(name,slot,pages)=>({name,slots:[slot,null,null,null,null,null],pages,issues:[{slot:2,reason:'unrecognized_cp'},{slot:3,reason:'conflicting_cp'}]});
   const pending=(drafts)=>({drafts,candidates:{schema:'pokemoniv-tournament-document-candidates-v1',
    untrusted_text:'DO NOT SEND THIS KEY',opponents:drafts.map((x,i)=>({opponent:i+1,slots:x.slots.map(y=>y?[y.species,y.fast,y.charged1,y.charged2]:null),name:x.name}))}});
   await page.route('**/*',async route=>{
    const req=route.request(),url=req.url();
    if(!url.startsWith(conf.url+'/')){external.push(url);return route.abort();}
    if(url.endsWith('/app-api/tournament-documents')){
     const headers=req.headers();assert.match(headers.authorization,/^Bearer /);
     if(headers.authorization!=='Bearer '+conf.key){denied++;return route.fulfill({status:401,body:''});}
     assert.equal(headers['content-disposition'],undefined);
     const body=req.postDataBuffer().toString('base64');
     reads.push({mime:headers['content-type'],body});
     if(headers['content-type']==='application/pdf')return route.fulfill({json:pending([mk('資料の相手A',a,[1,2]),mk('資料の相手B',sk,[3])])});
     return route.fulfill({json:pending([mk('写真の相手C',sk,[1])])});
    }
    if(url.endsWith('/app-api/tournament-analysis')){
     const out=req.postDataJSON();
     if(out.operation==='list-opponents'){
      assert.equal(req.headers().authorization,'Bearer '+conf.key);
      registryReads.push(out);
      return route.fulfill({json:{opponents:[]}});
     }
     sends.push(out);
     if(out.operation==='review-document-candidates')return route.fulfill({json:{schema:'pokemoniv-tournament-document-review-v1',status:'complete',flags:[{opponent:1,slot:1}]}});
     return route.fulfill({status:500,json:{error:'unexpected'}});
    }
    return route.continue();
   });
   await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
   await page.waitForSelector('#workspace:not([hidden])');
   await page.locator('[data-tab=selection]').tap();
   if(injected){
    const script=fs.readFileSync(injected,'utf8');
    // Browser fixture only, bypassing local CSP for an as-yet unhooked module.
    await page.evaluate(source=>{(0,eval)(source);},script);
   }
   await page.locator('#tourDocs summary').first().tap();
   const pdf=Buffer.from('%PDF-1.4 synthetic fixture');
   const image=Buffer.from('synthetic-image');
   await page.locator('#tourDocsFiles').setInputFiles([{name:'PRIVATE-FILE-A.pdf',mimeType:'application/pdf',buffer:pdf},{name:'PRIVATE-NAME-B.png',mimeType:'image/png',buffer:image}]);
   // A valid remembered application session can open Party without a root key in memory.
   await page.evaluate(()=>{key='';});
   await page.locator('#tourDocsScan').tap();
   await page.locator('#tourDocsReconnect:not([hidden])').waitFor();
   assert.equal(reads.length,0);
   assert.equal(denied,0);
   assert.equal(await page.locator('#tourDocsFiles').evaluate(n=>n.files.length),2);
   await page.locator('#tourDocsKey').fill('wrong-synthetic-key');
   await page.locator('#tourDocsScan').tap();
   await page.waitForFunction(()=>document.getElementById('tourDocsErrors').textContent.includes('接続キーを確認できません'));
   assert.equal(denied,1);
   assert.equal(await page.locator('#tourDocsFiles').evaluate(n=>n.files.length),2);
   assert.equal(await page.locator('#tourDocsKey').inputValue(),'');
   await page.locator('#tourDocsKey').fill(conf.key);
   await page.locator('#tourDocsScan').tap();
   await page.waitForFunction(()=>document.querySelectorAll('#tourDocsDrafts details').length===3);
   assert.deepEqual(registryReads,[{operation:'list-opponents'}]);
   assert.equal(sends.length,0);
   assert.equal(await page.locator('#tourDocsKey').inputValue(),'');
   assert.equal(await page.locator('#tourDocsReconnect').isVisible(),false);
   assert.deepEqual(reads,[{mime:'application/pdf',body:pdf.toString('base64')},{mime:'image/png',body:image.toString('base64')}]);
   await page.locator('#tourDocsDrafts details').first().locator('summary').tap();
   assert.match(await page.locator('#tourDocsDrafts details').first().textContent(),/認識 1\/6体/);
   assert.match(await page.locator('#tourDocsDrafts details').first().textContent(),/CP 1489/);
   assert.match(await page.locator('#tourDocsDrafts details').first().textContent(),/2枠目：CPを確認できませんでした/);
   assert.match(await page.locator('#tourDocsDrafts details').first().textContent(),/3枠目：CPの記載が一致しません/);
   await page.locator('#tourDocsDrafts button[data-draft="1"]').tap();
   assert.equal(await page.locator('#tourCp0').inputValue(),'1489');
   assert.equal(await page.locator('#tourName').inputValue(),'資料の相手A');
   await page.locator('#tourDocsDrafts details').nth(1).locator('summary').tap();
   await page.locator('#tourDocsDrafts button[data-draft="2"]').tap();
   assert.equal(await page.locator('#tourName').inputValue(),'資料の相手A');
   assert.match(await page.locator('#tourDocsStatus').textContent(),/入力中の編成/);
   assert.equal(sends.length,0);
   await page.locator('#tourCancelRoster').tap();
   await page.locator('#tourDocsVertex summary').tap();
   assert.equal(await page.locator('#tourDocsReview').isDisabled(),true);
   assert.doesNotMatch(await page.locator('#tourDocsCandidates').textContent(),/1489/);
   await page.locator('#tourDocsConsent').check();
   await page.locator('#tourDocsReview').tap();
   await page.waitForFunction(()=>document.getElementById('tourDocsVertexStatus').textContent.includes('1枠'));
   assert.equal(sends.length,1);
   assert.equal(sends[0].operation,'review-document-candidates');
   assert.match(sends[0].request_id,/^[a-f0-9]{32}$/);
   assert.equal(sends[0].consent,true);
   assert.deepEqual(sends[0].candidates,{schema:'pokemoniv-tournament-document-candidates-v1',opponents:[
    {opponent:1,slots:[['azumarill','BUBBLE',null,null],null,null,null,null,null]},
    {opponent:2,slots:[['skarmory','AIR_SLASH',null,null],null,null,null,null,null]},
   ]});
   assert.match(await page.locator('#tourDocsDrafts details').first().textContent(),/Vertexの要確認/);
   assert.doesNotMatch(await page.locator('#tourDocsDrafts details').nth(2).textContent(),/Vertexの要確認/);
   await page.locator('#tourDocsReviewFile').selectOption('2');
   assert.equal(await page.locator('#tourDocsReview').isDisabled(),true);
   assert.equal(await page.locator('#tourDocsConsent').isChecked(),false);
   await page.evaluate(()=>{document.getElementById('workspace').hidden=true;});
   await page.waitForFunction(()=>document.querySelectorAll('#tourDocsDrafts details').length===0);
   assert.equal(await page.locator('#tourDocsFiles').evaluate(n=>n.files.length),0);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   assert.deepEqual(external,[]);assert.deepEqual(jsErrors,[]);
   console.log('Tournament document review, synthetic PDF + image, touch '+width+'px: PASS');
   await context.close();await browser.close();browser=null;
  }
 }finally{if(browser)await browser.close();child.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
