/* Real Chromium and IndexedDB; server is the application on loopback only. */
const assert=require('node:assert/strict'),{spawn}=require('node:child_process');
const {once}=require('node:events'),{createInterface}=require('node:readline');
const {chromium}=require('playwright');
(async()=>{
 const server=spawn('python',['-c','import runpy; runpy.run_path("tests/flashcards_sync_fixture.py",run_name="__main__")'],{stdio:['ignore','pipe','inherit']});
 let browser;
 try{
  const rl=createInterface({input:server.stdout});
  const [line]=await Promise.race([once(rl,'line'),once(server,'exit').then(()=>{throw Error('fixture exited');})]);
  const f=JSON.parse(line),cookie=f.cookie.split('=');
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_BIN||undefined});
  async function page(width){
   const ctx=await browser.newContext({viewport:{width,height:760},hasTouch:true,isMobile:true});
   await ctx.addInitScript(()=>{Math.random=()=>0.375;});
   const errors=[],p=await ctx.newPage();
   p.on('pageerror',e=>errors.push(e.message));
   await ctx.route('**/*',route=>new URL(route.request().url()).origin===f.origin?route.continue():route.abort());
   await ctx.addCookies([{name:cookie[0],value:cookie[1],domain:'127.0.0.1',path:'/app-api',httpOnly:true,sameSite:'Strict'}]);
   await p.goto(f.origin+'/flashcards');
   await p.locator('#deck option').first().waitFor({state:'attached'});
   await p.locator('#syncPanel summary').tap();
   await p.locator('#progressEnable').tap();
   await p.waitForFunction(()=>document.querySelector('#progressSyncStatus').textContent.includes('未送信 0件'));
   return {ctx,p,errors};
  }
  async function rate(p,id){
   await p.locator('#start').tap();
   await p.waitForFunction(()=>document.querySelector('#species').textContent.trim().length>0);
   const key=await p.locator('#species').textContent();
   await p.locator('#reveal').tap();
   await p.locator(id).tap();
   await p.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('2 /'));
   return key;
  }
  async function state(p){
   return p.evaluate(()=>new Promise((resolve,reject)=>{
    const q=indexedDB.open('pokemon-move-flashcards',1);
    q.onerror=()=>reject(q.error);q.onsuccess=()=>{
     const db=q.result, t=db.transaction(['kv','reviews']);
     const r=t.objectStore('reviews').getAll(),s=t.objectStore('kv').get('studySyncV1');
     t.oncomplete=()=>{db.close();resolve({reviews:r.result,sync:s.result});};
     t.onabort=()=>{db.close();reject(t.error);};
    };
   }));
  }
  const b=await page(320),a=await page(390);
  await b.ctx.setOffline(true);
  const missed=await rate(b.p,'#again');
  const offlineMiss=(await state(b.p)).reviews[0];
  assert.equal(offlineMiss.lastCorrect,false);
  const chosen=await rate(a.p,'#correct');
  assert.equal(missed,chosen);
  await a.p.locator('#homeBtn').tap();
  await a.p.waitForFunction(()=>document.querySelector('#progressSyncStatus').textContent.includes('未送信 0件'));
  const sent=(await state(a.p)).reviews.find(x=>x.lastCorrect===true);
  assert.equal(sent?.id,offlineMiss.id,'both devices answered the same card');
  await b.p.locator('#undo').tap();
  await b.p.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('1 /'));
  assert.equal((await state(b.p)).reviews.length,0,'offline wrong was undone locally');
  assert.equal(Object.keys((await state(b.p)).sync.state.pending).length,0,'unsent wrong did not leave a tombstone');
  await b.ctx.setOffline(false);
  await b.p.locator('#homeBtn').tap();
  if(!await b.p.locator('#progressSyncNow').isVisible())await b.p.locator('#syncPanel summary').tap();
  await b.p.locator('#progressSyncNow').tap();
  await b.p.waitForFunction(id=>new Promise(done=>{
   const k=indexedDB.open('pokemon-move-flashcards',1); k.onsuccess=()=>{
    const db=k.result,t=db.transaction('reviews'), r=t.objectStore('reviews').get(id);
    t.oncomplete=()=>{db.close();done(r.result?.lastCorrect===true);};
   };
  }),sent.id);
  const received=(await state(b.p)).reviews.find(x=>x.id===sent.id);
  assert.equal(received.due,sent.due);
  // A stale second tab shares one IndexedDB; it must not use the fresh
  // server revision to silently commit a grade based on stale local state.
  const stale=await a.ctx.newPage();
  stale.on('pageerror',e=>a.errors.push(e.message));
  await stale.goto(f.origin+'/flashcards');
  await stale.locator('#deck option').first().waitFor({state:'attached'});
  await stale.locator('#start').tap();
  await stale.locator('#reveal').tap();
  const newer=await rate(a.p,'#correct');
  assert.ok(newer);
  const committed=(await state(a.p)).reviews;
  await stale.locator('#correct').tap();
  await stale.waitForFunction(()=>document.querySelector('#status').textContent.includes('記録が更新された'));
  assert.deepEqual((await state(a.p)).reviews,committed,'stale grade did not change fresh shared IndexedDB');
  await stale.close();
  assert.deepEqual([...a.errors,...b.errors],[]);
  assert.ok(await b.p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await a.ctx.close();await b.ctx.close();
  console.log('Flashcards Web 320/390: actual grading, offline Undo, online share, real server and due-time parity PASS');
 }finally{await browser?.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
