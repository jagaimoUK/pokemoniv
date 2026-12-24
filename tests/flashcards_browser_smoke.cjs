const {chromium}=require('playwright'),assert=require('assert'),http=require('http'),fs=require('fs');
const html=fs.readFileSync(process.env.FLASHCARDS_PREVIEW||'/tmp/flashcards-preview.html','utf8'),data=JSON.parse(fs.readFileSync('data/flashcard_catalog.json','utf8'));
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
  for(let i=2;i<10;i++){await page.click('#card');assert.equal((await page.locator('#answer').textContent()).split(' → ').length,4);await page.click('#correct');await page.waitForFunction(index=>document.querySelector('#progress').textContent.startsWith(index<10?`${index+1} /`:'10問'),i+1);}
  await page.locator('#completed').waitFor({state:'visible'});assert(await page.locator('#finishHome').isVisible());assert(await page.locator('#replay').isHidden());
  assert.equal(await page.locator('#sessionScore').textContent(),'初回正答率 100%（10問：正解 10・不正解 0）');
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
 // Acceptance fixture: exactly 32 valid cards in a separate deck. Start with
 // 30 unseen and 2 future correct cards; make these 2 due only after answering.
 for(const width of [320,390]){
  const page=await browser.newPage({viewport:{width,height:780},hasTouch:true,isMobile:true});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(12000);
  const url=`http://127.0.0.1:${server.address().port}/flashcards`;
  await page.goto(url);await page.waitForFunction(()=>document.querySelector('#deck option'));
  const seeded=await page.evaluate(()=>new Promise((resolve,reject)=>{
   const req=indexedDB.open('pokemon-move-flashcards',1);req.onerror=()=>reject(req.error);
   req.onsuccess=()=>{const db=req.result,C=Flashcards,cat=FLASHCARD_BOOTSTRAP;
    const rows=Object.entries(cat.species).filter(([id])=>!id.endsWith('_shadow')).map(([species,p])=>({species,fast:p.fast.slice(0,1),charged:p.charged.slice(0,1)})).filter(row=>C.cards([row],cat).items.length===1).slice(0,32);
    const deck={id:'custom:accept-32',name:'合成32カード',source:'custom',rows,excluded:[],extra:[]};
    const cards=C.deckCards(deck,cat).items;
    if(cards.length!==32){db.close();reject(new Error('fixture must produce 32 canonical cards'));return;}
    const tx=db.transaction(['kv','reviews'],'readwrite');const store=tx.objectStore('kv'),get=store.get('decks');
    get.onsuccess=()=>{store.put([deck,...get.result],'decks');store.put(Date.now(),'catalogChecked');};
    const now=Date.now();
    for(const card of cards.slice(-2)){const next=C.review(C.reviewState(card,{},cat.moves),true,now);next.due=now+86400000;tx.objectStore('reviews').put(next,C.key(card));}
    tx.oncomplete=()=>{db.close();resolve(cards.slice(-2).map(C.key));};tx.onerror=()=>reject(tx.error);
   };
  }));
  console.log('Seeded acceptance deck',width);
  await page.reload();await page.selectOption('#deck','custom:accept-32');
  await page.locator('[data-size="30"]').tap();await page.locator('#start').tap();
  await page.waitForFunction(()=>document.querySelector('#progress').textContent==='1 / 30');
  const getState=()=>page.evaluate(()=>new Promise((resolve,reject)=>{const req=indexedDB.open('pokemon-move-flashcards',1);req.onerror=()=>reject(req.error);req.onsuccess=()=>{const db=req.result,tx=db.transaction(['kv','reviews']),a=tx.objectStore('kv').get('session'),b=tx.objectStore('reviews').getAll();tx.oncomplete=()=>{const session=a.result;resolve({cards:session.cards.map(Flashcards.key),grades:session.grades,index:session.index,reviews:b.result});db.close();};};}));
  const answer=async(count,wrong=[])=>{for(let i=0;i<count;i++){
    await page.locator('#reveal').tap();await page.locator(wrong.includes(i)?'#again':'#correct').tap();
    await page.waitForFunction(([i,n])=>document.querySelector('#progress').textContent.startsWith(i+1===n?`${n}問`:`${i+2} / ${n}`),[i,count]);
   }};
  const baseline=await getState();assert.equal(new Set(baseline.cards).size,30);assert(!baseline.cards.some(k=>seeded.includes(k)));
  const wrong=[0,1,2,3,4,29],wrongIDs=wrong.map(i=>baseline.cards[i]);
  await answer(30,wrong);
  assert.equal(await page.locator('#sessionScore').textContent(),'初回正答率 80%（30問：正解 24・不正解 6）');
  assert.equal(await page.locator('#retryMissed').textContent(),'誤答だけ復習（6問）');
  assert.equal(await page.locator('#next10').textContent(),'次の10問（6問出題）');assert.equal(await page.locator('#next30').textContent(),'次の30問（6問出題）');
  await page.evaluate(ids=>new Promise((resolve,reject)=>{const req=indexedDB.open('pokemon-move-flashcards',1);req.onerror=()=>reject(req.error);req.onsuccess=()=>{const db=req.result,tx=db.transaction('reviews','readwrite'),store=tx.objectStore('reviews');
   for(const id of ids){const get=store.get(id);get.onsuccess=()=>store.put({...get.result,due:Date.now()-1000},id);}
   tx.oncomplete=()=>{db.close();resolve();};tx.onerror=()=>reject(tx.error);
  };}),seeded);
  await page.reload();await page.locator('#resume').tap();await page.locator('#completed').waitFor();
  assert.equal(await page.locator('#next10').textContent(),'次の10問（8問出題）');assert.equal(await page.locator('#next30').textContent(),'次の30問（8問出題）');
  assert.equal(await page.locator('#eligibleCount').textContent(),'不正解 6問・復習期限到達 2問・未学習 0問');
  assert(await page.locator('#replay').isHidden());assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.locator(width===320?'#next10':'#next30').tap();await page.waitForFunction(()=>document.querySelector('#progress').textContent==='1 / 8');
  const next=await getState();assert.deepEqual(next.cards.slice(0,6).sort(),[...wrongIDs].sort());assert.deepEqual(next.cards.slice(6).sort(),[...seeded].sort());
  await answer(8,[0,1,2,3,4,5]);
  await page.locator('#retryMissed').tap();await page.waitForFunction(()=>document.querySelector('#progress').textContent==='1 / 6');
  assert.deepEqual((await getState()).cards.sort(),[...wrongIDs].sort());
  await answer(6,[0,5]);
  await page.reload();await page.locator('#resume').tap();await page.locator('#completed').waitFor();
  assert.equal(await page.locator('#sessionScore').textContent(),'初回正答率 25%（8問：正解 2・不正解 6）');
  assert.equal(await page.locator('#retryScore').textContent(),'今回の誤答復習 67%（4 / 6問）');
  assert.equal(await page.locator('#retryMissed').textContent(),'誤答だけ復習（2問）');
  const remaining=await getState();const left=[remaining.cards[0],remaining.cards[5]];
  await page.locator('#retryMissed').tap();await page.waitForFunction(()=>document.querySelector('#progress').textContent==='1 / 2');
  const retry=await getState();assert.deepEqual([...retry.cards].sort(),[...left].sort());assert.notEqual(retry.cards[0],remaining.cards[5]);
  await answer(2,[1]);
  assert(await page.locator('#retryWait').isVisible());assert(await page.locator('#retryMissed').isHidden());assert(await page.locator('#next10').isHidden());assert(await page.locator('#next30').isHidden());
  await page.locator('#finishHome').tap();await page.selectOption('#deck','custom:accept-32');
  assert(await page.locator('#start').isDisabled());assert(await page.locator('#homeWait').isVisible());
  await page.locator('#resume').tap();await page.locator('#completed').waitFor();
  // Clear retry miss by undoing it once and grading it correct. Normal decks
  // are now empty; only the explicitly labelled whole-deck override replays.
  await page.locator('#undo').tap();await page.locator('#correct').tap();await page.locator('#completed').waitFor();
  assert.equal(await page.locator('#eligibleCount').textContent(),'今日のおすすめ学習は完了です。');
  assert(await page.locator('#next10').isHidden());assert(await page.locator('#next30').isHidden());
  await page.locator('#completed details summary').tap();await page.locator('#replay').tap();
  await page.waitForFunction(()=>document.querySelector('#progress').textContent.startsWith('1 / '));
  const all=await getState();assert(all.cards.length<=30);assert(all.cards.every(id=>all.reviews.find(row=>row.id===id).due>Date.now()));
  assert.equal(await page.locator('#reason').textContent(),'全問シャッフル');
  assert.deepEqual(errors,[]);
  console.log('Bounded study 30/6/8/2, scores/persistence, retry cooldown and explicit all-deck override: PASS',width);
  await page.close();
 }
 // Local-only timing; keep wall-clock review scheduling untouched.
 for(const width of [320,390]){
  const page=await browser.newPage({viewport:{width,height:780},hasTouch:true,isMobile:true});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(12000);
  await page.addInitScript(()=>{window.testMonotonic=1000;Object.defineProperty(performance,'now',{value:()=>window.testMonotonic});});
  await page.goto(`http://127.0.0.1:${server.address().port}/flashcards`);
  await page.waitForFunction(()=>document.querySelector('#deck option'));
  await page.evaluate(()=>new Promise((resolve,reject)=>{
   const req=indexedDB.open('pokemon-move-flashcards',1);req.onerror=()=>reject(req.error);req.onsuccess=()=>{
    const db=req.result,tx=db.transaction('kv','readwrite'),store=tx.objectStore('kv'),get=store.get('decks');
    const deck={id:'custom:timer-one',name:'タイマー試験',source:'custom',rows:[{species:'annihilape',fast:['COUNTER'],charged:['ICE_PUNCH']}],extra:[],excluded:[]};
    get.onsuccess=()=>{store.put([...get.result,deck],'decks');store.put(Date.now(),'catalogChecked');};
    tx.oncomplete=()=>{db.close();resolve();};tx.onerror=()=>reject(tx.error);
   };
  }));
  const key='reveal-time:annihilape|COUNTER|ICE_PUNCH';
  const timing=()=>page.evaluate(key=>new Promise((resolve,reject)=>{
   const req=indexedDB.open('pokemon-move-flashcards',1);req.onerror=()=>reject(req.error);req.onsuccess=()=>{
    const db=req.result,r=db.transaction('kv').objectStore('kv').get(key);r.onsuccess=()=>{db.close();resolve(r.result?.samples||[]);};r.onerror=()=>reject(r.error);
   };
  }),key);
  const go=async()=>{const details=page.locator('#completed details');if(!await details.getAttribute('open')&&await page.locator('#replay').isHidden())await details.locator('summary').tap();
   await page.locator('#replay').tap();await page.locator('#reveal').waitFor();};
  const reveal=async(ms)=>{await page.locator('#reveal').waitFor();await page.evaluate(n=>window.testMonotonic+=n,ms);await page.locator('#reveal').tap();};
  const grade=async(correct=true)=>{await page.locator(correct?'#correct':'#again').tap();await page.locator('#completed').waitFor();};
  const hide=async()=>page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));});
  await page.reload();await page.bringToFront();await page.selectOption('#deck','custom:timer-one');
  await page.locator('#syncPanel summary').tap();assert(!await page.locator('#recallEnabled').isChecked());
  await page.locator('#start').tap();await reveal(1000);await grade();assert.deepEqual(await timing(),[]); // Default: opt-out.
  await page.locator('#finishHome').tap();
  await page.locator('#recallEnabled').check();await page.waitForFunction(()=>!document.getElementById('recallEnabled').disabled);
  await page.reload();await page.locator('#syncPanel summary').tap();assert(await page.locator('#recallEnabled').isChecked());
  await page.locator('#resume').tap();await go();
  await reveal(1000);assert(await page.locator('#recallSummary').isHidden());await grade();
  assert.deepEqual(await timing(),[1000]);
  await go();await hide();await reveal(3000);await grade();assert.deepEqual(await timing(),[1000]);
  await go();await reveal(3000);await hide();await grade();assert.deepEqual(await timing(),[1000]);
  await go();await reveal(3000);await grade(false);assert.deepEqual(await timing(),[1000]);
  await go();await page.reload();await page.locator('#resume').tap();await reveal(8000);await grade();assert.deepEqual(await timing(),[1000]);
  await go();await reveal(120100);await grade();assert.deepEqual(await timing(),[1000]); // Long idle is not sampled.
  for(const ms of [600,800,900,1100]){await go();await reveal(ms);assert(await page.locator('#recallSummary').isHidden());await grade();}
  let expected=[1000,600,800,900,1100];assert.deepEqual(await timing(),expected);
  await go();await reveal(1300);
  await page.waitForFunction(()=>document.getElementById('recallSummary').textContent.includes('0.9秒'));
  await grade();assert.deepEqual(await timing(),[...expected,1300]);
  await page.reload();await page.locator('#resume').tap();
  await page.locator('#undo').tap();await page.locator('#answer').waitFor();assert.deepEqual(await timing(),expected);
  await grade();assert.deepEqual(await timing(),expected); // Undo exposes an answer, not a fresh study attempt.
  await page.locator('#finishHome').tap();await page.locator('#syncPanel summary').tap();
  const downloadWait=page.waitForEvent('download');await page.locator('#export').tap();const download=await downloadWait;
  const backup=JSON.parse(fs.readFileSync(await download.path(),'utf8'));assert(!JSON.stringify(backup).includes('reveal-time'));assert(backup.reviews.every(r=>!Object.hasOwn(r,'samples')));
  await page.locator('#recallEnabled').uncheck();await page.waitForFunction(()=>!document.getElementById('recallEnabled').disabled);
  await page.reload();await page.locator('#syncPanel summary').tap();assert(!await page.locator('#recallEnabled').isChecked());
  await page.locator('#resume').tap();await go();await reveal(1000);
  assert(await page.locator('#recallSummary').isHidden());await grade();assert.deepEqual(await timing(),expected); // Old samples preserved, none added.
  assert.deepEqual(errors,[]);
  console.log('Foreground reveal timing: sampling, hidden/idle/reload, undo, local-only backups and median threshold: PASS',width);
  await page.close();
 }
 console.log({privateCalls,publicCalls});
}finally{if(browser)await browser.close();await new Promise(r=>server.close(r));}})().catch(e=>{console.error(e);process.exitCode=1});
