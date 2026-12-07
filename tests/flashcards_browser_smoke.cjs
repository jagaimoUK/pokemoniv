const {chromium}=require('playwright'),assert=require('assert'),http=require('http'),fs=require('fs');
const html=fs.readFileSync('/tmp/flashcards-preview.html','utf8'),data=JSON.parse(fs.readFileSync('data/flashcard_catalog.json','utf8'));
let privateCalls=0,publicCalls=0;
const server=http.createServer((req,res)=>{
 if(req.url==='/reader-api/v1/flashcards'){publicCalls++;res.writeHead(304);res.end();return;}
 if(req.url==='/app-api/flashcards'){privateCalls++;res.writeHead(401);res.end('{}');return;}
 res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});res.end(html);
});
(async()=>{await new Promise(r=>server.listen(0,'127.0.0.1',r));let browser;try{
 browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_BIN||undefined});
 for(const viewport of [{width:390,height:844},{width:320,height:640},{width:1280,height:900}]){
  const page=await browser.newPage({viewport,hasTouch:viewport.width<600,isMobile:viewport.width<600});const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const start=performance.now();await page.goto(`http://127.0.0.1:${server.address().port}/flashcards`);await page.locator('#home').waitFor({state:'visible'});
  console.log('Fresh home ms',viewport.width,Math.round(performance.now()-start));
  assert.equal(await page.locator('#deck option').count(),10);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.click('#start');await page.locator('#card').waitFor({state:'visible'});assert(await page.locator('#correct').isDisabled());
  const tapHalf=async(x,y=.5)=>{const b=await page.locator('#card').boundingBox();if(viewport.width<600)await page.touchscreen.tap(b.x+b.width*x,b.y+b.height*y);else await page.mouse.click(b.x+b.width*x,b.y+b.height*y);};
  assert(await page.locator('#grades').isHidden());await tapHalf(.2);
  assert((await page.locator('#progress').textContent()).startsWith('1 /'));assert(await page.locator('#answer').isVisible());assert(await page.locator('#reveal').isHidden());
  assert.deepEqual(await page.evaluate(()=>['again','correct'].map(id=>getComputedStyle(document.getElementById(id)).backgroundColor)),['rgba(0, 0, 0, 0)','rgba(0, 0, 0, 0)']);
  assert.deepEqual(await page.evaluate(()=>['again','correct'].map(id=>getComputedStyle(document.getElementById(id)).backgroundImage.includes('72px'))),[true,true]);
  assert((await page.locator('#fast').textContent()).includes('ターン'));assert.equal(await page.locator('#hint').textContent(),'');
  const cardBox=await page.locator('#card').boundingBox(),leftBox=await page.locator('#again').boundingBox(),rightBox=await page.locator('#correct').boundingBox();
  assert(Math.abs(leftBox.width-cardBox.width/2)<1);assert.equal(leftBox.height,cardBox.height);assert.equal(rightBox.height,cardBox.height);assert.equal(rightBox.x,leftBox.x+leftBox.width);
  if(viewport.width===390)await page.screenshot({path:'/tmp/flashcards-tap-card.png'});
  // Hit test the edges, centre boundary and text area, then undo each real save.
  for(const [x,y] of [[.03,.08],[.49,.5],[.51,.5],[.97,.9]]){await tapHalf(x,y);await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('2 /'));assert((await page.locator('#status').textContent()).includes(x<.5?'見直し':'正解'));assert(await page.locator('#grades').isHidden());await page.click('#undo');await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('1 /'));}
  const scrollBox=await page.locator('#card').boundingBox();await page.mouse.move(scrollBox.x+scrollBox.width*.2,scrollBox.y+scrollBox.height*.4);await page.mouse.down();await page.mouse.move(scrollBox.x+scrollBox.width*.2,scrollBox.y+scrollBox.height*.4+45);await page.mouse.up();assert((await page.locator('#progress').textContent()).startsWith('1 /'));
  await page.focus('#again');await page.keyboard.press('Enter');await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('2 /'));await page.click('#undo');await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('1 /'));
  await page.evaluate(()=>{document.getElementById('again').click();document.getElementById('again').click();});await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('2 /'));

  assert((await page.locator('#status').textContent()).includes('見直し'));await page.click('#undo');await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('1 /'));assert(await page.locator('#answer').isVisible());
  await tapHalf(.8);await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('2 /'));
  await page.reload();await page.locator('#home').waitFor({state:'visible'});await page.click('#resume');await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('2 /'));
  await page.click('#card');const box=await page.locator('#card').boundingBox();await page.mouse.move(box.x+box.width*.35,box.y+box.height*.5);await page.mouse.down();await page.mouse.move(box.x+box.width*.8,box.y+box.height*.5);await page.mouse.up();await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('3 /'));
  assert((await page.locator('#status').textContent()).includes('正解'));
  const before=await page.evaluate(()=>new Promise(resolve=>{const req=indexedDB.open('pokemon-move-flashcards',1);req.onsuccess=()=>{const q=req.result.transaction('kv').objectStore('kv').get('session');q.onsuccess=()=>{resolve(q.result.cards.map(c=>[c.species,c.fast,c.charged].join('|')));req.result.close();};};}));
  for(let i=2;i<10;i++){await page.click('#card');assert.equal((await page.locator('#answer').textContent()).split(' → ').length,4);await page.click('#correct');await page.waitForFunction(index=>document.querySelector('#progress').textContent.startsWith(index<10?`${index+1} /`:'10問'),i+1);}
  await page.locator('#completed').waitFor({state:'visible'});assert(await page.locator('#finishHome').isVisible());assert(await page.locator('#replay').isVisible());
  assert.equal(await page.locator('#sessionScore').textContent(),'正答率 100%（10 / 10問）');
  assert(await page.locator('#retryMissed').isHidden());
  await page.click('#replay');await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('1 /'));
  const after=await page.evaluate(()=>new Promise(resolve=>{const req=indexedDB.open('pokemon-move-flashcards',1);req.onsuccess=()=>{const q=req.result.transaction('kv').objectStore('kv').get('session');q.onsuccess=()=>{resolve(q.result.cards.map(c=>[c.species,c.fast,c.charged].join('|')));req.result.close();};};}));
  assert.deepEqual([...before].sort(),[...after].sort());assert.notDeepEqual(before,after);
  for(let i=0;i<10;i++){
   await page.click('#card');await page.click(i===0?'#again':'#correct');
   await page.waitForFunction(index=>document.querySelector('#progress').textContent.startsWith(index<10?`${index+1} /`:'10問'),i+1);
  }
  await page.reload();await page.click('#resume');
  assert.equal(await page.locator('#sessionScore').textContent(),'正答率 90%（9 / 10問）');
  await page.click('#retryMissed');await page.waitForFunction(()=>document.querySelector('#progress').textContent==='1 / 1');
  await page.click('#card');await page.click('#again');await page.locator('#retryMissed').waitFor({state:'visible'});
  assert.equal(await page.locator('#sessionScore').textContent(),'正答率 0%（0 / 1問）');
  await page.click('#undo');await page.locator('#answer').waitFor({state:'visible'});await page.click('#correct');
  await page.locator('#completed').waitFor({state:'visible'});
  assert.equal(await page.locator('#sessionScore').textContent(),'正答率 100%（1 / 1問）');
  assert(await page.locator('#retryMissed').isHidden());
  await page.click('#homeBtn');await page.click('#create');await page.fill('#deckName','技の練習');await page.fill('#search','nidoqueen');await page.locator('#results button').first().click();assert(await page.locator('#fastOptions input').count()>1);assert(await page.locator('#chargedOptions input').count()>2);
  await page.locator('#fastOptions input').first().check();await page.locator('#chargedOptions input').last().check();await page.click('#addMon');await page.click('#saveDeck');await page.locator('#home').waitFor({state:'visible'});assert(await page.locator('#deck option').count()===11);
  await page.reload();await page.locator('#home').waitFor({state:'visible'});assert(await page.locator('#deck option').count()===11);
  await page.click('#create');await page.fill('#search','ニドクイン');assert(await page.locator('#results button').count()>0);await page.click('#cancelEdit');
  const geometry=await page.locator('#start').boundingBox();assert(geometry.height>=48);assert.deepEqual(errors,[]);
  await page.evaluate(()=>new Promise((resolve,reject)=>{const open=indexedDB.open('pokemon-move-flashcards',1);open.onsuccess=()=>{const db=open.result,read=db.transaction('kv').objectStore('kv').get('decks');read.onsuccess=()=>{const deck={id:'test:annihilape',name:'コノヨザル',rows:[{species:'annihilape',fast:['COUNTER'],charged:['ICE_PUNCH','CLOSE_COMBAT','SHADOW_BALL']}]};const chosen=Flashcards.deckCards(deck,FLASHCARD_BOOTSTRAP).items.find(c=>c.charged==='ICE_PUNCH');const tx=db.transaction('kv','readwrite');tx.objectStore('kv').put([...read.result,deck],'decks');tx.objectStore('kv').put({deck:deck.id,cards:[chosen],index:0},'session');tx.objectStore('kv').put(null,'undo');tx.oncomplete=()=>{db.close();resolve();};};};}));
  await page.reload();await page.locator('#home').waitFor({state:'visible'});await page.click('#resume');await page.click('#card');
  assert.equal(await page.locator('#answer').textContent(),'7 → 7 → 6 → 7');assert.equal(await page.locator('#turnAnswers').isHidden(),true);assert.equal(await page.locator('#charged').textContent(),'れいとうパンチ');assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.click('#correct');await page.locator('#completed').waitFor({state:'visible'});await page.click('#finishHome');await page.locator('#home').waitFor({state:'visible'});
  // Explicit paths persist as independent questions and retain their review state.
  await page.click('#create');await page.fill('#deckName','使用順テスト');await page.fill('#search','サンド');await page.getByRole('button',{name:'サンド · Sandshrew',exact:true}).click();
  for(const checkbox of await page.locator('#fastOptions input').all())await checkbox.uncheck();await page.locator('#fastOptions input[value="SAND_ATTACK"]').check();
  const seq=['ROCK_TOMB','ROCK_TOMB','SAND_TOMB','SAND_TOMB'];
  for(let i=0;i<4;i++)await page.locator('#sequenceOptions select').nth(i).selectOption(seq[i]);
  await page.click('#addSequence');assert.equal(await page.locator('#editCount').textContent(),'1枚');
  for(let i=0;i<4;i++)await page.locator('#sequenceOptions select').nth(i).selectOption(seq[3-i]);
  await page.click('#addSequence');assert.equal(await page.locator('#editCount').textContent(),'2枚');await page.click('#saveDeck');await page.click('#start');await page.click('#card');
  const charged=await page.locator('#charged').textContent();assert.equal(charged.split(' → ').length,4);assert((await page.locator('#fast').textContent()).includes('1ターン'));
  assert.equal(await page.locator('#turnAnswers .turn-row').count(),4);assert(!await page.locator('#hint').textContent());
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  if(viewport.width===390)await page.screenshot({path:'/tmp/flashcards-sequence.png',fullPage:true});
  const pathAnswer=await page.locator('#answer').textContent();await tapHalf(.8,.3);await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('2 /'));await page.click('#undo');await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('1 /'));assert.equal(await page.locator('#answer').textContent(),pathAnswer);
  await page.reload();await page.locator('#home').waitFor({state:'visible'});await page.click('#resume');await page.click('#card');assert.equal(await page.locator('#charged').textContent(),charged);
  // Simulate a catalog stored by 1.5.4: duration hydration preserves reviews.
  const historyBefore=await page.evaluate(()=>new Promise(resolve=>{const req=indexedDB.open('pokemon-move-flashcards',1);req.onsuccess=()=>{const db=req.result,q=db.transaction('reviews').objectStore('reviews').getAll();q.onsuccess=()=>{resolve(q.result);db.close();};};}));
  await page.evaluate(()=>new Promise(resolve=>{const req=indexedDB.open('pokemon-move-flashcards',1);req.onsuccess=()=>{const db=req.result,old=structuredClone(FLASHCARD_BOOTSTRAP);for(const move of Object.values(old.moves))delete move.turns;const tx=db.transaction('kv','readwrite');tx.objectStore('kv').put(old,'catalog');tx.oncomplete=()=>{db.close();resolve();};};}));
  await page.reload();await page.locator('#home').waitFor({state:'visible'});await page.click('#resume');assert((await page.locator('#fast').textContent()).includes('1ターン'));
  assert.deepEqual(await page.evaluate(()=>new Promise(resolve=>{const req=indexedDB.open('pokemon-move-flashcards',1);req.onsuccess=()=>{const db=req.result,q=db.transaction('reviews').objectStore('reviews').getAll();q.onsuccess=()=>{resolve(q.result);db.close();};};})),historyBefore);
  await page.click('#homeBtn');await page.selectOption('#deck',{label:'使用順テスト'});await page.click('#edit');assert.equal(await page.locator('#editCount').textContent(),'2枚');await page.locator('#entries button').first().click();assert.equal(await page.locator('#editCount').textContent(),'1枚');await page.click('#saveDeck');
  // Register a species by name, use the dedicated practice filter, then unregister.
  await page.locator('#weakPanel summary').click();
  await page.fill('#weakSearch','サンド');
  await page.locator('#weakResults').getByRole('button',{name:'サンド · Sandshrew',exact:true}).click();
  await page.getByRole('button',{name:'サンドを苦手から解除',exact:true}).waitFor();
  await page.reload();await page.locator('#home').waitFor({state:'visible'});
  await page.selectOption('#deck',{label:'使用順テスト'});
  assert(await page.locator('#weakStart').isVisible());
  await page.click('#weakStart');await page.locator('#card').waitFor({state:'visible'});
  assert.equal(await page.locator('#species').textContent(),'サンド');
  assert.equal(await page.locator('#markWeak').getAttribute('aria-pressed'),'true');
  await page.click('#markWeak');await page.waitForFunction(()=>document.querySelector('#markWeak').getAttribute('aria-pressed')==='false');
  await page.click('#markWeak');await page.waitForFunction(()=>document.querySelector('#markWeak').getAttribute('aria-pressed')==='true');
  await page.click('#homeBtn');
  await page.locator('#syncPanel summary').click();const downloadWait=page.waitForEvent('download');await page.click('#export');const download=await downloadWait;const backupPath=await download.path();const backup=JSON.parse(fs.readFileSync(backupPath,'utf8'));assert(backup.decks.find(d=>d.name==='使用順テスト').extra.some(r=>r.sequences?.length));assert.deepEqual(backup.weakSpecies,['sandshrew']);
  await page.locator('#weakPanel summary').click();
  await page.getByRole('button',{name:'サンドを苦手から解除',exact:true}).click();
  await page.getByRole('button',{name:'サンドを苦手から解除',exact:true}).waitFor({state:'detached'});
  // Older backups do not erase current markings; this backup can restore its own.
  page.once('dialog',dialog=>dialog.accept());await page.setInputFiles('#restore',backupPath);await page.waitForFunction(()=>document.querySelector('#status').textContent==='復元しました');await page.selectOption('#deck',{label:'使用順テスト'});assert(await page.locator('#weakStart').isVisible());await page.click('#edit');assert.equal(await page.locator('#editCount').textContent(),'1枚');await page.click('#cancelEdit');
  if(viewport.width===390)await page.screenshot({path:'/tmp/flashcards-home.png'});
  console.log('Half-card taps/colors/reveal-only/drag/keyboard/single save, persistence/undo/swipe/resume, bilingual search and no overflow: PASS',viewport.width);
  await page.close();
 }
 console.log({privateCalls,publicCalls});
}finally{if(browser)await browser.close();await new Promise(r=>server.close(r));}})().catch(e=>{console.error(e);process.exitCode=1});
