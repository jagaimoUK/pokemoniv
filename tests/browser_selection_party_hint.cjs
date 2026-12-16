'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs');
const {chromium}=require('playwright');
const src=fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0];
const render=src.slice(src.indexOf('function renderSaveSelection('),src.indexOf('function rankingScoreBand('));
const fixture=JSON.parse(process.env.Q11_BROWSER_FIXTURE);

const token=process.env.Q11_TEST_TOKEN, base=process.env.Q11_TEST_ORIGIN;
(async()=>{
 for(const width of [320,390]){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage({viewport:{width,height:800}});
  page.setDefaultTimeout(6000);
  const errors=[],network=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('response',r=>{if(r.url()===base+'/api/missing-analysis')network.push([JSON.parse(r.request().postData()).action,r.status()]);});
  await page.goto(base+'/q11-fixture');
  await page.evaluate(({f,t,source})=>{
   document.body.replaceChildren();
   const root=document.createElement('main');document.body.append(root);
   const node=(tag,text='',parent,classes)=>{const e=document.createElement(tag);e.textContent=text;if(classes)e.className=classes;if(parent)parent.append(e);return e};
   const savedSelectionsEnabled=()=>true,isOrdinarySelectionForm=()=>true,summaryEvidence=()=>[],nicknameGrade=()=>'',nicknameFor=()=>null,savedBuildText=()=>'',nicknameSettings={},activeSelectionContext=f.context;
   const message=text=>node('p',text,root);
   const api=async(path,payload)=>{
    const resp=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-PvPoke-Token':t},body:JSON.stringify(payload)});
    if(!resp.ok)throw Error('HTTP '+resp.status+' '+(await resp.json()).error);
    const value=await resp.json();
    if(payload.action==='selection_party_hint')window.q11ParsedHintRevision=value.revision;
    return value;
   };
   eval(source+'\nrenderSaveSelection(f.result, root);');
  },{f:fixture,t:token,source:render});
  await page.getByText('この厳選結果を保存',{exact:true}).click();
  await page.getByText(/の登録個体ID（任意）/).locator('input').fill(fixture.instance);
  const save=page.getByRole('button',{name:'最新結果として保存',exact:true});
  const link=page.getByRole('link',{name:'パーティで比較する'});
  const goal=page.getByText('育成目標（任意）',{exact:true}).locator('input');
  const isAction=(r,a)=>r.url()===base+'/api/missing-analysis'&&JSON.parse(r.request().postData()).action===a;
  let armed=false,release,queued,holdNext=true;
  await page.route('**/api/missing-analysis',async route=>{
   const req=route.request(), body=JSON.parse(req.postData());
   if(body.action==='selection_save'&&armed){
    const invalid={...body,request_id:''};
    return route.continue({postData:JSON.stringify(invalid)});
   }
   if(body.action==='selection_party_hint'&&holdNext){
    holdNext=false;
    const response=await route.fetch();
    await new Promise(resolve=>{release=resolve;queued=true;});
    return route.fulfill({response});
   }
   return route.continue();
  });
  const first=page.waitForResponse(r=>isAction(r,'selection_save'));await save.click();
  assert.equal((await first).status(),200);
  for(let i=0;!queued&&i<40;i++)await new Promise(r=>setTimeout(r,50));
  assert.ok(queued);assert.equal(await link.count(),0);
  await goal.fill('newer synthetic selection '+width);
  const second=page.waitForResponse(r=>isAction(r,'selection_save'));await save.click();
  assert.equal((await second).status(),200); await link.waitFor();
  assert.equal(await link.getAttribute('href'),'/app/party');
  assert.equal(await page.getByText(/確認済みの個体が1体/).count(),1);
  const hintReply=page.waitForResponse(r=>isAction(r,'selection_party_hint'));release();
  await hintReply;assert.equal(await link.count(),1);
  // Playwright fill dispatches an input event in the actual DOM.
  const pendingGoal='held synthetic selection '+width;
  await goal.fill(pendingGoal);
  assert.equal(await link.count(),0,'an unsaved edit must hide the shown hint immediately');
  queued=false;holdNext=true;
  const third=page.waitForResponse(r=>isAction(r,'selection_save'));await save.click();
  const heldSave=await third;assert.equal(heldSave.status(),200);
  const {revision:heldRevision}=await heldSave.json();
  for(let i=0;!queued&&i<40;i++)await new Promise(r=>setTimeout(r,50));
  assert.ok(queued);
  await goal.fill('aborted unsaved edit '+width);
  await goal.fill(pendingGoal);
  release();
  await page.waitForFunction(rev=>window.q11ParsedHintRevision===rev,heldRevision);
  assert.equal(await link.count(),0,'a parsed late same-save hint must stay hidden after edit and revert');
  assert.equal(await goal.inputValue(),pendingGoal);
  assert.equal(network.filter(row=>row[0]==='selection_save').length,3,'edits must not save');
  await goal.fill('fresh explicit save '+width);
  const fourth=page.waitForResponse(r=>isAction(r,'selection_save'));await save.click();
  assert.equal((await fourth).status(),200);await link.waitFor();
  armed=true;await goal.fill('reject synthetic selection '+width);
  const failed=page.waitForResponse(r=>isAction(r,'selection_save'));await save.click();
  assert.equal((await failed).status(),400);
  await page.getByText(/HTTP 400/).waitFor();
  assert.equal(await link.count(),0);
  assert.deepEqual(network.map(row=>row.slice(0,2)).sort(),[...Array(4).fill(['selection_save',200]),['selection_save',400],...Array(4).fill(['selection_party_hint',200])].sort());
  assert.deepEqual(errors,[]);
  console.log(width+'px: authenticated successful saves, verified count/link, stale hint, immediate edit hide, delayed edit/revert, fresh Save, rejected save');
 }finally{await browser.close()}
 }
})().catch(e=>{console.error(e);process.exitCode=1});
