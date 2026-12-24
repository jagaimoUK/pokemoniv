const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {execFileSync}=require('node:child_process'),{chromium}=require('playwright');
const html=()=>execFileSync('python3',['-c','from pvpoke_match_record_ui import HTML; print(HTML)'],{encoding:'utf8'});
const marker='const OWNER_TRANSPORT = null;';
function fixture(){const text=html();assert.equal(text.split(marker).length,2);return text.replace(marker,`const OWNER_TRANSPORT=async(path,payload,signal)=>{
 window.fixtureCalls??=[];window.fixtureCalls.push({path,payload});
 if(window.fixtureFail){const status=window.fixtureFail;window.fixtureFail=0;return new Response('{}',{status,headers:{'Content-Type':'application/json'}});}
 if(path.endsWith('/export'))return new Response('schema,battle_id,source\\r\\n',{headers:{'Content-Type':'text/csv; charset=utf-8'}});
 if(path.endsWith('/report-csv'))return new Response('schema,raw_schema,time_zone\\r\\n',{headers:{'Content-Type':'text/csv; charset=utf-8'}});
 if(path.endsWith('/report-print'))return new Response('<!doctype html><title>fixture</title>',{headers:{'Content-Type':'text/html; charset=utf-8'}});
 if(payload.record){window.savedFixture=payload.record;return new Response('{"created":true}',{status:201,headers:{'Content-Type':'application/json'}});}
 if(payload.battle_id===window.savedFixture?.battle_id)return new Response(JSON.stringify({record:window.savedFixture}),{headers:{'Content-Type':'application/json'}});
 return new Response('{}',{status:404,headers:{'Content-Type':'application/json'}});
};`);}
const controls=['raw-export','summary-export','print-export','save','load','next-record'];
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
