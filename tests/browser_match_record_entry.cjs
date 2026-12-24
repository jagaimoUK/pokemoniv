const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {execFileSync}=require('node:child_process'),{chromium}=require('playwright');
const html=()=>execFileSync('python3',['-c','from pvpoke_match_record_ui import HTML; print(HTML)'],{encoding:'utf8'});
const marker='const OWNER_TRANSPORT = null;';
function fixture(){const text=html();assert.equal(text.split(marker).length,2);return text.replace(marker,`const OWNER_TRANSPORT=async(path,payload,signal)=>{
 window.fixtureCalls??=[];window.fixtureCalls.push({path,payload:payload instanceof Blob?{csvBytes:payload.size,csvText:await payload.text()}:payload});
 if(window.fixtureFail){const status=window.fixtureFail;window.fixtureFail=0;return new Response('{}',{status,headers:{'Content-Type':'application/json'}});}
 if(path.endsWith('/import-preview')){const conflict=(await payload.text()).includes('conflict-fixture');return new Response(JSON.stringify({schema:'match-record-import-preflight-v1',status:conflict?'blocked':'ready',would_insert:conflict?0:1,new_candidates:conflict?0:1,unchanged:0,conflicts:conflict?1:0,non_manual:0,writes:0}),{headers:{'Content-Type':'application/json'}});}
 if(path.endsWith('/import'))return new Response('{"inserted":1,"unchanged":0}',{headers:{'Content-Type':'application/json'}});
 if(payload.set_records)return new Response(JSON.stringify({inserted:payload.set_records.length,unchanged:0}),{headers:{'Content-Type':'application/json'}});
 if(path.endsWith('/export'))return new Response('schema,battle_id,source\\r\\n',{headers:{'Content-Type':'text/csv; charset=utf-8'}});
 if(path.endsWith('/report-csv'))return new Response('schema,raw_schema,time_zone\\r\\n',{headers:{'Content-Type':'text/csv; charset=utf-8'}});
 if(path.endsWith('/report-print'))return new Response('<!doctype html><title>fixture</title>',{headers:{'Content-Type':'text/html; charset=utf-8'}});
 if(payload.record){window.savedFixture=payload.record;return new Response('{"created":true}',{status:201,headers:{'Content-Type':'application/json'}});}
 if(payload.battle_id===window.savedFixture?.battle_id)return new Response(JSON.stringify({record:window.savedFixture}),{headers:{'Content-Type':'application/json'}});
 return new Response('{}',{status:404,headers:{'Content-Type':'application/json'}});
};`);}
const controls=['raw-export','summary-export','print-export','save','load','next-record','csv-file','csv-preview','csv-import','set-save','set-partial-save','set-next'];
let browser;
test.before(async()=>{const exe=process.env.CHROMIUM_PATH||process.env.CHROME_BIN||process.env.STRATEGY_CHROMIUM_PATH;browser=await chromium.launch({headless:true,...(exe?{executablePath:exe}:{})});});
test.after(async()=>browser?.close());
async function withPage(content,width,fn){const page=await browser.newPage({viewport:{width,height:800},acceptDownloads:true});let network=0;try{await page.route('**/*',route=>{network++;return route.abort()});await page.setContent(content);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);await fn(page);assert.equal(network,0);}finally{await page.close();}}
async function dl(page,id,filename,prefix){const [file]=await Promise.all([page.waitForEvent('download'),page.locator('#'+id).click()]);assert.equal(file.suggestedFilename(),filename);assert(fs.readFileSync(await file.path(),'utf8').startsWith(prefix));}
test('no approved owner transport: disabled, no password or required ID, no external request',async()=>{for(const width of [320,390])await withPage(html(),width,async page=>{for(const id of controls)assert(await page.locator('#'+id).isDisabled());assert.equal(await page.locator('input[type=password]').count(),0);assert.equal(await page.locator('#record-id').count(),0);assert((await page.locator('#owner-state').innerText()).includes('本人確認済み'));await page.locator('#notes').fill('keep');await page.evaluate(()=>document.querySelector('#record-form').dispatchEvent(new Event('submit',{cancelable:true})));assert.equal(await page.locator('#notes').inputValue(),'keep');assert.equal(await page.evaluate(()=>window.fixtureCalls),undefined);});});
test('isolated fixture transport: raw all-time, report JST bounds, invalid window, private downloads',async()=>{await withPage(fixture(),390,async page=>{
 await page.locator('#statistics-start').fill('2026-12-24');await page.locator('#statistics-end').fill('2026-12-24');await page.locator('#summary-export').click();assert((await page.locator('#result').innerText()).includes('終了日'));assert.equal(await page.evaluate(()=>window.fixtureCalls),undefined);
 await page.locator('#statistics-end').fill('2026-12-25');await dl(page,'raw-export','match-records.csv','schema,battle_id,');await dl(page,'summary-export','match-records-summary.csv','schema,raw_schema,');await dl(page,'print-export','match-records-print.html','<!doctype html>');
 const calls=await page.evaluate(()=>window.fixtureCalls);assert.deepEqual(calls[0].payload,{});assert.deepEqual(calls[1].payload,{start_day:'2026-12-24',end_day:'2026-12-25'});assert.deepEqual(calls[2].payload,calls[1].payload);
 });});
test('failed save keeps fields and draft ID; retry, read, explicit next, owner auth loss locks action',async()=>{await withPage(fixture(),320,async page=>{
 await page.locator('#notes').fill('<b>private fixture</b>');await page.locator('#played-at').fill('2026-12-24');await page.locator('#outcome').selectOption('win');await page.evaluate(()=>window.fixtureFail=503);await page.locator('#save').click();await page.waitForFunction(()=>document.querySelector('#result').textContent.includes('保持'));assert.equal(await page.locator('#notes').inputValue(),'<b>private fixture</b>');assert(!await page.locator('#save').isDisabled());
 await page.locator('#save').click();await page.waitForFunction(()=>document.querySelector('#result').textContent==='保存しました。');const calls=await page.evaluate(()=>window.fixtureCalls);assert.equal(calls[0].payload.record.battle_id,calls[1].payload.record.battle_id);assert(/^[0-9a-f]{32}$/.test(calls[0].payload.record.battle_id));assert(await page.locator('#save').isDisabled());await page.locator('#load').click();await page.waitForFunction(()=>!document.querySelector('#stored-record').hidden);assert.equal(await page.locator('#stored-notes').innerText(),'<b>private fixture</b>');assert.equal(await page.locator('#stored-notes b').count(),0);
 await page.locator('#next-record').click();assert.equal(await page.locator('#notes').inputValue(),'');await page.locator('#notes').fill('new record');await page.locator('#statistics-start').fill('2026-12-24');await page.evaluate(()=>window.fixtureFail=401);await page.locator('#raw-export').click();await page.waitForFunction(()=>!document.querySelector('#owner-state').hidden);for(const id of controls)assert(await page.locator('#'+id).isDisabled());assert.equal(await page.locator('#notes').inputValue(),'new record');assert.equal(await page.locator('#statistics-start').inputValue(),'2026-12-24');
 });});

test('CSV preflight and explicit import, blocked/reselected/stale import, no automatic request',async()=>withPage(fixture(),320,async page=>{
 const choose=txt=>page.locator('#csv-file').setInputFiles({name:'fixture.csv',mimeType:'text/csv',buffer:Buffer.from(txt)});
 await choose('ready-fixture');assert(await page.locator('#csv-import').isDisabled());assert.equal(await page.evaluate(()=>window.fixtureCalls),undefined);
 await page.locator('#csv-preview').click();await page.waitForFunction(()=>!document.querySelector('#csv-import').disabled);assert((await page.locator('#csv-preview-summary').innerText()).includes('新規候補 1件'));
 await choose('conflict-fixture');assert(await page.locator('#csv-import').isDisabled());await page.locator('#csv-preview').click();await page.waitForFunction(()=>document.querySelector('#csv-preview-summary').textContent.includes('競合 1件'));assert(await page.locator('#csv-import').isDisabled());
 await choose('ready-fixture');await page.locator('#csv-preview').click();await page.waitForFunction(()=>!document.querySelector('#csv-import').disabled);await page.evaluate(()=>window.fixtureFail=409);await page.locator('#csv-import').click();await page.waitForFunction(()=>document.querySelector('#result').textContent.includes('保存しません'));assert.equal(await page.locator('#csv-file').evaluate(e=>e.files.length),1);assert(await page.locator('#csv-import').isDisabled());
 await page.locator('#csv-preview').click();await page.waitForFunction(()=>!document.querySelector('#csv-import').disabled);await page.locator('#csv-import').click();await page.waitForFunction(()=>document.querySelector('#result').textContent.includes('新規 1件'));assert(await page.locator('#csv-import').isDisabled());
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
}));
test('five-game draft only; explicit terminal partial vs complete; failed save preserves same IDs',async()=>withPage(fixture(),390,async page=>{
 await page.locator('#set-outcome-1').selectOption('unknown');await page.locator('#set-outcome-3').selectOption('interrupted');assert(await page.locator('#set-save').isDisabled());assert.equal(await page.evaluate(()=>window.fixtureCalls),undefined);
 await page.locator('#set-common-details summary').click();await page.locator('#set-league').fill('スーパーリーグ');await page.locator('#set-season').fill('2026-12 fixture');
 await page.locator('#set-rating-details summary').click();await page.locator('#set-rating-1').fill('0');await page.locator('#set-rating-2').fill('1234');await page.locator('#set-rating-3').fill('2000');
 await page.locator('#set-partial-details summary').click();assert(!await page.locator('#set-partial-save').isDisabled());
 await page.locator('#set-partial-save').click();assert((await page.locator('#result').innerText()).includes('第2戦'));assert.equal(await page.evaluate(()=>window.fixtureCalls),undefined);await page.locator('#set-rating-2').fill('');
 await page.evaluate(()=>window.fixtureFail=503);await page.locator('#set-partial-save').click();await page.waitForFunction(()=>document.querySelector('#result').textContent.includes('保持'));assert.equal(await page.locator('#set-outcome-1').inputValue(),'unknown');assert.equal(await page.locator('#set-rating-1').inputValue(),'0');assert.equal(await page.locator('#set-league').inputValue(),'スーパーリーグ');
 await page.locator('#set-partial-save').click();await page.waitForFunction(()=>document.querySelector('#result').textContent.includes('未完了記録として保存'));let calls=await page.evaluate(()=>window.fixtureCalls);assert.deepEqual(calls[0].payload.set_records,calls[1].payload.set_records);const first=calls[1].payload.set_records;assert.deepEqual(first.map(r=>r.set_position),[1,3]);assert.deepEqual(first.map(r=>r.outcome),['unknown','interrupted']);assert(first.every(r=>r.set_status==='incomplete'&&r.league==='スーパーリーグ'&&r.season==='2026-12 fixture'));assert.deepEqual(first.map(r=>r.rating),[0,2000]);assert(await page.locator('#set-save').isDisabled());
 await page.locator('#set-next').click();assert.equal(await page.locator('#set-rating-1').inputValue(),'');assert.equal(await page.locator('#set-league').inputValue(),'');for(let i=1;i<=5;i++)await page.locator('#set-outcome-'+i).selectOption('win');assert(!await page.locator('#set-save').isDisabled());await page.locator('#set-save').click();await page.waitForFunction(()=>document.querySelector('#result').textContent.includes('完了セットとして保存'));calls=await page.evaluate(()=>window.fixtureCalls);const complete=calls.at(-1).payload.set_records;assert.equal(complete.length,5);assert(complete.every(r=>r.set_status==='complete'&&r.battle_id===r.set_id+':'+r.set_position&&r.league===null&&r.season===null&&r.rating===null));assert.notEqual(complete[0].set_id,first[0].set_id);
}));
test('capture synthetic mobile entry layouts for review',async()=>{
 for(const width of [320,390])await withPage(fixture(),width,async page=>{
  await page.locator('#csv-file').setInputFiles({name:'synthetic.csv',mimeType:'text/csv',buffer:Buffer.from('ready-fixture')});
  await page.locator('#csv-preview').click();await page.waitForFunction(()=>!document.querySelector('#csv-import').disabled);
  await page.locator('#set-outcome-1').selectOption('win');await page.locator('#set-outcome-2').selectOption('loss');
  assert.equal(await page.locator('#result').evaluate(e=>e.closest('section').getAttribute('aria-labelledby')),'csv-title');assert.equal(await page.locator('#result').evaluate(e=>getComputedStyle(e).position),'static');
  if(process.env.MATCH_REPORT_ARTIFACTS){fs.mkdirSync(process.env.MATCH_REPORT_ARTIFACTS,{recursive:true});for(const [id,label] of [['csv-title','import'],['set-title','set']]){
    await page.locator('#'+id).scrollIntoViewIfNeeded();
    await page.locator('section[aria-labelledby="'+id+'"]').screenshot({path:process.env.MATCH_REPORT_ARTIFACTS+'/entry-'+label+'-'+width+'.png'});
  }}
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 });
});
