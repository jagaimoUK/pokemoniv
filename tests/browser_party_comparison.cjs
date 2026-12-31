'use strict';
// Render the product HTML with synthetic job responses. No engine or network.
const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');

const {html,data,comparison}=JSON.parse(execFileSync('python3',['-B','-c',`
import json, sys
sys.path.insert(0, "tests")
from test_party_diagnostic import fixture, selection, diag
from pvpoke_party_ui import HTML
data, request = fixture()
view = diag.projection(data, request, run_key="job", selection=selection(data))
print(json.dumps(dict(html=HTML, data=data, comparison=view), ensure_ascii=False))
`],{maxBuffer:8*1024*1024}));

(async()=>{
 const browser=await chromium.launch({executablePath:process.env.STRATEGY_CHROMIUM_PATH});
 try{
  const page=await browser.newPage({viewport:{width:390,height:850}});
  page.setDefaultTimeout(3000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',r=>r.abort());
  await page.setContent(html);
  await page.evaluate(({data,comparison})=>{
   document.getElementById('workspace').hidden=false;
   window.queue=[];
   lineArtId=()=>1;
   api=(path,args)=>new Promise(resolve=>{
    if(path==='party/portraits')window.finishPictures=()=>resolve({pictures:{}});
    else if(path==='party/status'&&args.selection_comparison){
     queue.push(overrides=>resolve({job_id:args.job_id,selection:args.selection_comparison,comparison,...overrides}));
    }else throw Error('Unexpected request');
   });
   window.openComparison=(codes,all)=>{
    const rev=++inputRevision,report=structuredClone(data);
    const match=report.fields[0].matches[0];
    for(let i=0;i<2;i++)match.plans[0].results[i].outcomes=all?codes[i].repeat(60):'L'.repeat(13)+codes[i]+'L'.repeat(46);
    const state=partyViews.report={job:'job',data:report,field:0,match:0,still:()=>rev===inputRevision};
    const button=partyComplementComparisonButton(state,0);
    const count=queue.length;
    button.click();
    if(queue.length!==count+1)throw Error('Expected one comparison request');
   };
  },{data,comparison});
  const host=page.locator('.party-comparison'),pair=host.locator('#pair');
  const back=()=>page.locator('#partyPages .party-back').click();
  const ready=async(codes='WL',all=false)=>{
   await page.evaluate(([c,a])=>{openComparison(c,a);queue.shift()()},[codes,all]);
   await pair.waitFor();
   await pair.selectOption('2');
  };
  const bar=()=>host.locator('#barpanel').innerText();
  for(const codes of ['WT','W?','TW','?W']){
   await ready(codes);
   assert.match(await bar(),/0勝 → 0勝 \/ 判定済み 3・未判定 1/);
   assert.match(await bar(),/0勝 → 0勝 \/ 判定済み 59・未判定 1/);
   assert.deepEqual(await host.locator('#examples button span').allTextContents(),['12通り','0通り','0通り','1通り']);
   await host.locator('#scopes button:last-child').click();
   assert.match(await bar(),/0勝 → 0勝 \/ 判定済み 11・未判定 1/);
   await host.locator('#full summary').click();
   await host.locator('#all table').first().waitFor();
   assert.match(await host.locator('#all table').first().innerText(),/未判定 1/);
   await back();
  }
  for(const codes of ['WD','WL']){
   await ready(codes);
   assert.match(await host.locator('#match').innerText(),/例 14 \/ 60/);
   const rescue=host.locator('#rescue button');
   assert.equal(await rescue.count(),1,codes);
   await rescue.click();
   assert.match(await host.locator('#match').innerText(),/例 14 \/ 60/);
   assert.deepEqual(await host.locator('#match .result b').allTextContents(),['○ 勝ち','○ 勝ち']);
   assert.equal(await rescue.count(),0);
   await back();
  }
  await ready('W?',true);
  assert.doesNotMatch(await bar(),/→/);
  assert.match(await bar(),/判定済み 0・未判定 60/);
  await back();
  for(const action of ['keyboard','change','toggle','click','images','resize']){
   await ready();
   assert.match(await bar(),/1勝 → 0勝 \/ 4/);
   assert.match(await host.locator('#match').innerText(),/例 14 \/ 60/);
   await pair.focus();
   await page.evaluate(()=>++inputRevision);
   if(action==='keyboard')await pair.press('ArrowDown');
   if(action==='change')await host.locator('#choice').dispatchEvent('change');
   if(action==='toggle')await host.locator('#full').evaluate(e=>e.open=true);
   if(action==='click')await host.locator('#scopes button').first().dispatchEvent('click');
   if(action==='images')await page.evaluate(()=>finishPictures());
   if(action==='resize')await page.setViewportSize({width:740,height:850});
   await host.getByText('分析条件が変わりました',{exact:false}).waitFor();
   for(const width of [1280,390]){
    await page.setViewportSize({width,height:850});
    await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r()))));
   }
   assert.equal(await pair.count(),0);
   await back();
  }
  for(const key of ['match','field','job','input']){
   await page.evaluate(k=>{
    openComparison('WL');
    if(k==='input')++inputRevision;
    else partyViews.report[k]=1;
    queue.shift()();
   },key);
   await host.getByText('分析条件が変わりました',{exact:false}).waitFor();
   await back();
  }
  await page.evaluate(()=>{openComparison('WL');queue.shift()({job_id:'other'})});
  await host.getByText('比較に必要なデータが不足',{exact:false}).waitFor();
  await back();
  await page.evaluate(()=>openComparison('WL'));
  await back();
  await page.evaluate(()=>{openComparison('LW');queue.pop()()});
  await pair.waitFor();
  await pair.selectOption('2');
  await page.evaluate(()=>queue.shift()());
  assert.match(await bar(),/0勝 → 1勝 \/ 4/);
  assert.equal(await host.count(),1);
  assert.deepEqual(errors,[]);
  console.log('PASS pending in both directions, confirmed loss, expiry, resize and late replies');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
