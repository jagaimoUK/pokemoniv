'use strict';
const assert=require('node:assert/strict'),{spawn}=require('node:child_process'),{chromium}=require('playwright');
(async()=>{
 const child=spawn('python',['-B','tests/party_strategy_fixture_server.py'],{stdio:['ignore','pipe','inherit']});
 let browser;
 try {
  const conf=await new Promise((resolve,reject)=>{let b='';child.stdout.on('data',d=>{b+=d;const n=b.indexOf('\n');if(n>=0)resolve(JSON.parse(b.slice(0,n)));});child.on('exit',x=>reject(Error('fixture '+x)));});
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:['--no-sandbox','--disable-dev-shm-usage']});
  for(const width of [320,390]){
   const cx=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   await cx.route('**/*',r=>r.request().url().startsWith(conf.url+'/')?r.continue():r.abort());
   const p=await cx.newPage();p.setDefaultTimeout(10000);const e=[];
   p.on('pageerror',x=>e.push(x.message));
   const tap=id=>p.locator('#'+id).tap();
   const shown=()=>p.locator('#workspace:not([hidden])').waitFor();
   async function signIn(){await p.locator('#key').fill(conf.key);await tap('login');await shown();}
   await p.goto(conf.url+'/app/party');await signIn();
   async function load(saved){
    await tap('partyLibraryOpen');await p.selectOption('#saved',saved||await p.locator('#saved option').filter({hasText:'Browser fixture'}).getAttribute('value'));
    const got=p.waitForResponse(r=>r.url().endsWith('/app-api/party/get'));
    await tap('load');const res=await got;assert.equal(res.status(),200);
    await p.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('読み込みました'));
    await tap('partyLibraryClose');return res.json();
   }
   const old=await load();
   assert.equal(await p.locator('#members [data-quality-owned-ivs]').nth(1).inputValue(),'','Legacy snapshots contain no manual draft');
   assert.equal(await p.evaluate(()=>getMon().filter(x=>x.species).length),6);
   const cards=p.locator('#members > details');
   async function openCard(i){const card=cards.nth(i);if(!await card.evaluate(e=>e.open))await card.locator(':scope > summary').tap();return card;}
   const zero=await openCard(0), one=await openCard(1);
   await zero.locator('[data-field=locked]').check();
   await one.locator('[data-quality-lock=moves]').check();
   await one.locator('[data-field=atk]').fill('7');
   await one.locator('[data-field=def]').fill('15');
   await one.locator('[data-field=hp]').fill('14');
   const text='7/15/14\n1/14/15\n2/13/15';
   await one.locator('[data-quality-owned-ivs]').fill(text);
   const before=await p.evaluate(()=>({members:getMon(),locks:locks(),quality:qualityLocks(),candidates:partyQualityOptions('individuals').owned_ivs[1]}));
   assert(before.locks.includes(0));assert.equal(before.quality[1].moves,true);assert.equal(before.candidates.length,3);
   // Give A a different persisted strategy from B, so a stale meta continuation is observable.
   await p.locator('#manualSelf').evaluate(el=>{el.value='1,1';el.dispatchEvent(new Event('input',{bubbles:true}));});
   await tap('partyLibraryOpen');await p.locator('#partyName').fill('Synthetic task 12 '+width);
   const saved=p.waitForResponse(r=>r.url().endsWith('/app-api/party/save'));await tap('saveAs');const response=await saved;
   assert.equal(response.status(),200);const wire=response.request().postDataJSON(), receipt=await response.json();assert(receipt.saved);
   assert.deepEqual(wire.manual_iv_candidates,{v:1,slots:[null,{form:before.members[1].species,ivs:before.candidates},null,null,null,null]});
   assert(!Object.hasOwn(wire.members[1],'owned_ivs'));assert(!JSON.stringify(wire.manual_iv_candidates).includes('confirmed_inventory'));
   assert(!Object.hasOwn(wire.manual_iv_candidates.slots[1],'owner_id'));
   assert.equal(wire.members[1].atk,7);assert(wire.locked_slots.includes(0));assert.equal(wire.quality_locks[1].moves,true);
   await p.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('保存しました'));
   for(const mode of ['reload','relogin']){
    if(mode==='relogin')await cx.clearCookies();
    await p.reload();
    if(mode==='relogin'){await p.locator('#auth:not([hidden])').waitFor();await signIn();}
    else await shown();
    const get=await load(receipt.id);
    const state=await p.evaluate(()=>({members:getMon(),locks:locks(),quality:qualityLocks(),candidates:partyQualityOptions('individuals').owned_ivs[1]}));
    const card=await openCard(1);
    assert.deepEqual(state.members,before.members);assert.deepEqual(state.locks,before.locks);assert.deepEqual(state.quality,before.quality);
    assert.deepEqual(state.candidates,before.candidates);
    assert.equal(await card.locator('[data-quality-owned-ivs]').inputValue(),text);
    assert.deepEqual(get.manual_iv_candidates,wire.manual_iv_candidates);
    assert.equal(get.members[1].atk,7);assert(get.locked_slots.includes(0));assert.equal(get.quality_locks[1].moves,true);
    console.log(width+'px '+mode+': adopted 7/15/14 retained, slot 1 fixed & slot 2 moves fixed retained; three candidate lines before and after load; HTTP save/get 200');
   }
   const current=await openCard(1), field=current.locator('[data-field=species]');
   const other=await p.evaluate(()=>Object.keys(catalog).find(s=>s!==getMon()[1].species));
   await field.fill(other);await field.press('Enter');
   assert.equal((await p.evaluate(()=>getMon()))[1].species,other);
   assert.equal(await current.locator('[data-quality-owned-ivs]').inputValue(),'');
   assert.equal(await p.evaluate(()=>partyManualIvSnapshot(getMon()).slots[1]),null);
   await load(receipt.id);
   assert.equal(await p.locator('#members [data-quality-owned-ivs]').nth(1).inputValue(),text);
   await load(old.id);
   assert.equal(await p.locator('#members [data-quality-owned-ivs]').nth(1).inputValue(),'','Saving as new leaves old snapshot intact');
   const partyGet='/app-api/party/get',partySave='/app-api/party/save',metaExport='/app-api/meta-preset-export';
   async function hold(path,match=()=>true,{beforeCommit=false,fail=false}={}){
    let arrive,release,first=true;
    const arrived=new Promise(r=>{arrive=r;}),gate=new Promise(r=>{release=r;});
    const pattern='**'+path;
    const handler=async route=>{
     if(!first||!match(route.request().postDataJSON()))return route.fallback();
     first=false;
     if(beforeCommit){
      arrive(route.request());await gate;
      if(fail)return route.fulfill({status:409,json:{error:'保存競合: synthetic fixture'}});
      return route.continue();
     }
     const response=await route.fetch();
     assert.equal(response.status(),200);arrive(route.request());
     await gate;await route.fulfill({response});
    };
    await p.route(pattern,handler);
    return {arrived,finish:async()=>{
     const seen=p.waitForResponse(r=>r.url().endsWith(path));
     release();await seen;await p.unroute(pattern,handler);
     await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    }};
   }
   async function beginLoad(id){
    if(!await p.locator('#partyLibrary').evaluate(d=>d.open))await tap('partyLibraryOpen');
    await p.selectOption('#saved',id);await tap('load');
   }
   const identity=()=>p.evaluate(()=>({id:partyId,revision,name:document.querySelector('#partyName').value,
    draft:document.querySelectorAll('#members [data-quality-owned-ivs]')[1].value,
    strategy:document.querySelector('#manualSelf').value}));
   const baseline=await identity();
   const changed=text+'\n3/12/14';
   const pendingA=await hold(partyGet,req=>req.id===receipt.id);
   await beginLoad(receipt.id);await pendingA.arrived;await tap('partyLibraryClose');
   await (await openCard(1)).locator('[data-quality-owned-ivs]').fill(changed);
   await pendingA.finish();
   assert.deepEqual(await identity(),{...baseline,draft:changed},'slow A may not discard edited candidate fields/identity');
   assert.match(await p.locator('#partyLibraryMessage').textContent(),/読み込み結果は反映されませんでした/);

   const earlierA=await hold(partyGet,req=>req.id===receipt.id);
   await beginLoad(receipt.id);await earlierA.arrived;
   await p.selectOption('#saved',old.id);await tap('load');
   await p.waitForFunction(id=>partyId===id&&document.querySelector('#partyLibraryMessage').textContent.includes('読み込みました'),old.id);
   await tap('partyLibraryClose');await earlierA.finish();
   assert.deepEqual(await identity(),baseline,'slow A may not rewind newer explicit load B');

   // Hold the actual meta route. Entire roster, strategy and revision must be committed before it resolves.
   await p.evaluate(()=>metaWeightCache.clear());
   const oldMeta=await hold(metaExport);
   await beginLoad(receipt.id);await oldMeta.arrived;
   assert.equal((await identity()).id,receipt.id);
   assert.equal((await identity()).draft,text);
   assert.equal((await identity()).strategy,'1,1','all strategy fields restored before asynchronous metadata');
   assert.notEqual(baseline.strategy,'1,1');
   await p.selectOption('#saved',old.id);await tap('load');
   await p.waitForFunction(id=>partyId===id,old.id);
   await tap('partyLibraryClose');
   await (await openCard(1)).locator('[data-quality-owned-ivs]').fill(changed);
   await oldMeta.finish();
   assert.deepEqual(await identity(),{...baseline,draft:changed},'old meta response may not rewrite current party or its draft');

   // Saving acknowledges exactly the submitted text; subsequent edits are visible and still dirty.
   await load(receipt.id);
   const saveLag=await hold(partySave);
   await tap('partyLibraryOpen');await tap('save');const sentBody=(await saveLag.arrived).postDataJSON();
   assert.deepEqual(sentBody.manual_iv_candidates,wire.manual_iv_candidates);
   await tap('partyLibraryClose');await (await openCard(1)).locator('[data-quality-owned-ivs]').fill(changed);
   await saveLag.finish();
   const afterSave=await identity();
   assert.equal(afterSave.id,receipt.id);assert.equal(afterSave.revision,receipt.revision+1);
   assert.equal(afterSave.draft,changed);
   assert.match(await p.locator('#status').textContent(),/送信時点の内容を保存しました。以降の編集は未保存です/);
   assert.match(await p.locator('#partyLibraryMessage').textContent(),/以降の編集は未保存です/);
   const reloaded=await load(receipt.id);
   assert.deepEqual(reloaded.manual_iv_candidates,wire.manual_iv_candidates);
   assert.equal((await identity()).draft,text);
   console.log(width+'px delayed GET A→edit, A→B, meta A→B+edit, async save→edit: current draft/identity protected, CAS revision and dirty notice correct');
   // Delay sending the POST itself, not merely its already-committed reply.
   const writes=p.locator('#partyLibraryMessage');
   const getIds=[];
   p.on('request',x=>{if(x.url().endsWith(partyGet))getIds.push(x.postDataJSON().id);});
   const precommit=await hold(partySave,undefined,{beforeCommit:true});
   await (await openCard(1)).locator('[data-quality-owned-ivs]').fill(changed);
   await tap('partyLibraryOpen');await tap('save');await precommit.arrived;
   await beginLoad(receipt.id);
   assert.match(await writes.textContent(),/このパーティを保存中/);
   assert.deepEqual(getIds,[],'same-party load must not issue a precommit GET');
   const listLag=await hold('/app-api/party/list');
   await precommit.finish();await listLag.arrived;
   assert.equal((await identity()).revision,reloaded.revision+1);
   assert.equal((await identity()).draft,changed);
   await beginLoad(receipt.id);
   await p.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('読み込みました'));
   assert.deepEqual(getIds,[receipt.id],'GET resumes before list refresh completes');
   await listLag.finish();await tap('partyLibraryClose');

   const failSave=await hold(partySave,undefined,{beforeCommit:true,fail:true});
   await tap('partyLibraryOpen');await tap('save');await failSave.arrived;
   await beginLoad(receipt.id);
   assert.match(await writes.textContent(),/このパーティを保存中/);
   await failSave.finish();
   await p.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('保存競合'));
   await beginLoad(receipt.id);
   await p.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('読み込みました'));
   assert.deepEqual(getIds,[receipt.id,receipt.id],'GET resumes even when POST fails');
   await tap('partyLibraryClose');

   const cross=await hold(partySave,undefined,{beforeCommit:true});
   await tap('partyLibraryOpen');await tap('save');await cross.arrived;
   await beginLoad(old.id);
   await p.waitForFunction(id=>partyId===id&&document.querySelector('#partyLibraryMessage').textContent.includes('読み込みました'),old.id);
   await cross.finish();await tap('partyLibraryClose');
   assert.deepEqual(await identity(),baseline,'A completing never changes newer B');
   assert.deepEqual(getIds,[receipt.id,receipt.id,old.id]);
   const afterCross=await load(receipt.id);
   assert.equal(afterCross.revision,reloaded.revision+2,'A did commit while B stayed active');
   assert.equal((await identity()).draft,changed);
   const slowB=await hold(partyGet,req=>req.id===old.id);
   const fastA=await hold(partySave,undefined,{beforeCommit:true});
   await tap('partyLibraryOpen');await tap('save');await fastA.arrived;
   await beginLoad(old.id);await slowB.arrived;
   await fastA.finish();await slowB.finish();await tap('partyLibraryClose');
   assert.deepEqual(await identity(),baseline,'A revision advancing must not cancel an unrelated pending B');
   console.log(width+'px precommit same-A save gate, success/failure release, list-pending release, different B load: no stale GET or revision rewind');
   assert.deepEqual(e,[]);await cx.close();
  }
 }finally{await browser?.close();child.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
