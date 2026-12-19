
const assert=require('node:assert/strict');
const fs=require('node:fs');
const http=require('node:http');
const {chromium}=require('playwright');
const fresh=JSON.parse(fs.readFileSync('data/flashcard_catalog.json','utf8'));
const stale=structuredClone(fresh);
stale.timestamp='2026-10-29 05:02:09';
stale.retrieved='2026-10-29';
stale.revision='legacy-revision';
stale.species.clefable.charged=stale.species.clefable.charged.filter(id=>id!=='MYSTICAL_FIRE');
const html=fs.readFileSync(process.env.FLASHCARDS_PREVIEW||'/tmp/flashcards-preview.html','utf8');
const oldHTML=html.replace(/window\.FLASHCARD_BOOTSTRAP=.*?;<\/script>/s,
  'window.FLASHCARD_BOOTSTRAP='+JSON.stringify(stale).replaceAll('<','\\u003c')+';</script>');
assert.notEqual(oldHTML,html);
let release=false, receivedETag;
const server=http.createServer((req,res)=>{
 if(req.url==='/reader-api/v1/flashcards'){
  receivedETag=req.headers['if-none-match'];
  res.setHeader('Content-Type','application/json');
  return res.end(JSON.stringify(stale));
 }
 if(req.url==='/app-api/flashcards'){res.writeHead(401);return res.end('{}');}
 res.setHeader('Content-Type','text/html; charset=UTF-8');
 return res.end(release?html:oldHTML);
});
(async()=>{
 let browser;
 try{
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const url='http://127.0.0.1:'+server.address().port+'/flashcards';
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_BIN||undefined});
  for(const width of [320,390]){
   const page=await browser.newPage({viewport:{width,height:844},hasTouch:true,isMobile:true});
   const errors=[];page.on('pageerror',error=>errors.push(error.message));
   release=false;receivedETag=undefined;
   await page.goto(url);
   await page.locator('#home').waitFor({state:'visible'});
   await page.waitForFunction(()=>document.querySelector('#syncInfo').textContent.includes('2026-10-29'));
   const state=()=>new Promise((resolve,reject)=>{
    const open=indexedDB.open('pokemon-move-flashcards',1);
    open.onsuccess=()=>{
     const db=open.result;
     const tx=db.transaction(['kv','reviews']);
     const c=tx.objectStore('kv').get('catalog'),d=tx.objectStore('kv').get('decks'),r=tx.objectStore('reviews').getAll();
     tx.oncomplete=()=>{db.close();resolve({revision:c.result?.revision,decks:d.result,reviews:r.result});};
     tx.onerror=()=>reject(tx.error);
    };
   });
   const deck={id:'local:test-catalog-refresh',name:'retained-deck',rows:[{species:'clefable',fast:['FAIRY_WIND'],charged:['MOONBLAST']}],extra:[],excluded:[]};
   const review={id:'retained-card',signature:'test',seen:1};
   await page.evaluate(({deck,review})=>new Promise((resolve,reject)=>{
    const open=indexedDB.open('pokemon-move-flashcards',1);
    open.onsuccess=()=>{const db=open.result;const tx=db.transaction(['kv','reviews'],'readwrite');
     tx.objectStore('kv').put(window.FLASHCARD_BOOTSTRAP,'catalog');
     tx.objectStore('kv').put([deck],'decks');
     tx.objectStore('reviews').put(review,review.id);
     tx.oncomplete=()=>{db.close();resolve();};tx.onerror=()=>reject(tx.error);};
   }),{deck,review});
   assert.equal((await page.evaluate(state)).revision,stale.revision);
   release=true;await page.reload();
   await page.locator('#home').waitFor({state:'visible'});
   assert.equal((await page.evaluate(state)).revision,fresh.revision);
   assert.deepEqual((await page.evaluate(state)).decks.find(d=>d.id===deck.id),deck);
   assert.deepEqual((await page.evaluate(state)).reviews,[review]);
   await page.click('#syncPanel summary');
   await page.click('#sync');
   await page.waitForFunction(()=>document.querySelector('#status').textContent.includes(String.fromCodePoint(0x66f4,0x65b0,0x3057,0x307e,0x3057,0x305f)));
   assert.equal(receivedETag,'"'+fresh.revision+'"');
   assert.equal((await page.evaluate(state)).revision,fresh.revision);
   await page.click('#create');await page.fill('#search','clefable');
   await page.locator('#results button').first().click();
   const hasMysticalFire=fresh.species.clefable.charged.includes('MYSTICAL_FIRE');
   assert.equal(await page.locator('#chargedOptions input[value="MYSTICAL_FIRE"]').count(),Number(hasMysticalFire));
   if(hasMysticalFire)assert((await page.locator('#chargedOptions').textContent()).includes(fresh.moves.MYSTICAL_FIRE.ja));
   // Reloading in-flight review keeps the same catalog and exercise until the user finishes.
   await page.evaluate(({stale,deck})=>new Promise((resolve,reject)=>{
    const open=indexedDB.open('pokemon-move-flashcards',1);
    open.onsuccess=()=>{const db=open.result;const tx=db.transaction('kv','readwrite'),kv=tx.objectStore('kv');
     const cards=Flashcards.deckCards(deck,stale).items;
     kv.put(stale,'catalog');
     kv.put({deck:deck.id,cards,index:0,cap:10},'session');
     tx.oncomplete=()=>{db.close();resolve();};tx.onerror=()=>reject(tx.error);};
   }),{stale,deck});
   await page.reload();
   await page.locator('#resume').waitFor({state:'visible'});
   assert.equal((await page.evaluate(state)).revision,stale.revision);
   await page.click('#resume');
   assert.equal(await page.locator('#charged').textContent(),stale.moves.MOONBLAST.ja);
   assert.deepEqual(errors,[]);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.close();
   console.log('Flashcard catalog refresh, old IndexedDB, stale HTTP reply, user data and Clefable editor passed:',width);
  }
 }finally{if(browser)await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
