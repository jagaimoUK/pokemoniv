
const assert=require('node:assert/strict');
const fs=require('node:fs');
const http=require('node:http');
const {chromium}=require('playwright');
const fresh=JSON.parse(fs.readFileSync('data/flashcard_catalog.json','utf8'));
const stale=process.env.FLASHCARDS_PRIOR?JSON.parse(fs.readFileSync(process.env.FLASHCARDS_PRIOR,'utf8')):structuredClone(fresh);
if(!process.env.FLASHCARDS_PRIOR){
 stale.timestamp='2026-10-29 05:02:09';
 stale.retrieved='2026-10-29';
 stale.revision='1'.repeat(64);
 const replacement=stale.species.clefable.charged.find(id=>id!=='MYSTICAL_FIRE');
 for(const league of stale.leagues)for(const row of league.rows){
  if(row.species==='clefable')row.charged=row.charged.map(id=>id==='MYSTICAL_FIRE'?replacement:id);
 }
 stale.species.clefable.charged=stale.species.clefable.charged.filter(id=>id!=='MYSTICAL_FIRE');
}
const html=fs.readFileSync(process.env.FLASHCARDS_PREVIEW||'/tmp/flashcards-preview.html','utf8');
const oldHTML=html.replace(/window\.FLASHCARD_BOOTSTRAP=.*?;<\/script>/s,
  'window.FLASHCARD_BOOTSTRAP='+JSON.stringify(stale).replaceAll('<','\\u003c')+';</script>');
assert.notEqual(oldHTML,html);
let release=false, receivedETag, catalogResponse=stale;
const server=http.createServer((req,res)=>{
 if(req.url==='/reader-api/v1/flashcards'){
  receivedETag=req.headers['if-none-match'];
  res.setHeader('Content-Type','application/json');
  return res.end(JSON.stringify(catalogResponse));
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
   release=false;receivedETag=undefined;catalogResponse=stale;
   await page.goto(url);
   await page.locator('#home').waitFor({state:'visible'});
   await page.waitForFunction(()=>document.querySelector('#syncInfo').textContent.includes('2026-10-29'));
   const state=()=>new Promise((resolve,reject)=>{
    const open=indexedDB.open('pokemon-move-flashcards',1);
    open.onsuccess=()=>{
     const db=open.result;
     const tx=db.transaction(['kv','reviews']);
     const kv=tx.objectStore('kv'),c=kv.get('catalog'),d=kv.get('decks'),r=tx.objectStore('reviews').getAll(),checked=kv.get('catalogChecked'),updated=kv.get('updated');
     tx.oncomplete=()=>{db.close();resolve({revision:c.result?.revision,decks:d.result,reviews:r.result,checked:checked.result,updated:updated.result});};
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
   const beforeReload=await page.evaluate(state);
   assert.equal(beforeReload.revision,stale.revision);
   release=true;await page.reload();
   await page.locator('#home').waitFor({state:'visible'});
   // The home appears before the first background update completes. A real manual
   // click in this test must follow it, not accidentally be coalesced with it.
   await page.waitForFunction(async ({retrieved,before})=>{
    if(!document.querySelector('#syncInfo').textContent.includes(retrieved))return false;
    const stored=await new Promise((resolve,reject)=>{
     const open=indexedDB.open('pokemon-move-flashcards',1);
     open.onerror=()=>reject(open.error);
     open.onsuccess=()=>{const db=open.result,tx=db.transaction('kv'),req=tx.objectStore('kv').get('updated');
      req.onsuccess=()=>{db.close();resolve(req.result);};req.onerror=()=>reject(req.error);};
    });
    return stored>before;
   },{retrieved:fresh.retrieved,before:beforeReload.updated||0});
   assert.equal((await page.evaluate(state)).revision,fresh.revision);
   assert.deepEqual((await page.evaluate(state)).decks.find(d=>d.id===deck.id),deck);
   assert.deepEqual((await page.evaluate(state)).reviews,[review]);
   await page.click('#syncPanel summary');
   await page.click('#sync');
   await page.waitForFunction(()=>document.querySelector('#status').textContent.includes(String.fromCodePoint(0x66f4,0x65b0,0x3057,0x307e,0x3057,0x305f)));
   assert.equal(receivedETag,'"'+fresh.revision+'"');
   assert.equal((await page.evaluate(state)).revision,fresh.revision);
   const goodState=await page.evaluate(state);
   const future={...fresh,revision:'2'.repeat(64),timestamp:'2099-01-01 00:00:00',retrieved:'2099-01-01'};
   for(const invalid of [
    {...future,species:{},moves:{},leagues:[],decks:[]},
    {...future,species:[]},
    {...future,decks:[{...fresh.decks[0],rows:[null]}]},
    {...future,leagues:fresh.leagues.slice(0,2)},
    {...future,timestamp:'2099-02-30 00:00:00'},
    {...future,timestamp:'2099-01-01 25:00:00'},
    {...future,retrieved:'2099-02-30'},
   ]){
    catalogResponse=invalid;
    await page.evaluate(()=>{document.querySelector('#status').className='';});
    const response=page.waitForResponse(r=>r.url().endsWith('/reader-api/v1/flashcards'));
    await page.click('#sync');await response;
    await page.waitForFunction(()=>document.querySelector('#status').classList.contains('error'));
    assert.deepEqual(await page.evaluate(state),goodState);
   }
   // A complete newer payload with full production rows is accepted, not silently ignored.
   catalogResponse={...fresh,revision:'3'.repeat(64),timestamp:'2099-01-01 00:00:00',retrieved:'2099-01-01'};
   await page.evaluate(()=>{document.querySelector('#status').className='';});
   await page.click('#sync');
   await page.waitForFunction(()=>document.querySelector('#status').classList.contains('quiet'));
   assert.equal((await page.evaluate(state)).revision,catalogResponse.revision);
   assert.deepEqual((await page.evaluate(state)).decks,goodState.decks);
   assert.deepEqual((await page.evaluate(state)).reviews,goodState.reviews);
   catalogResponse=stale;
   await page.click('#create');await page.fill('#search','clefable');
   await page.locator('#results button').first().click();
   const hasMysticalFire=fresh.species.clefable.charged.includes('MYSTICAL_FIRE');
   assert.equal(await page.locator('#chargedOptions input[value="MYSTICAL_FIRE"]').count(),Number(hasMysticalFire));
   if(hasMysticalFire)assert((await page.locator('#chargedOptions').textContent()).includes(fresh.moves.MYSTICAL_FIRE.ja));
   // Reloading in-flight review keeps the same catalog and exercise until the user finishes.
   await page.evaluate(async deck=>{
    const prior=await fetch('/reader-api/v1/flashcards').then(response=>response.json());
    return new Promise((resolve,reject)=>{
     const open=indexedDB.open('pokemon-move-flashcards',1);
     open.onerror=()=>reject(open.error);
     open.onsuccess=()=>{
      const db=open.result;
      try{
       const cards=Flashcards.deckCards(deck,prior).items;
       if(!cards.length)throw Error('Missing valid test exercise');
       const tx=db.transaction('kv','readwrite'),kv=tx.objectStore('kv');
       kv.put(prior,'catalog');
       kv.put({deck:deck.id,cards,index:0,cap:10},'session');
       tx.oncomplete=()=>{db.close();resolve();};tx.onerror=()=>reject(tx.error);
      }catch(error){db.close();reject(error);}
     };
    });
   },deck);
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
