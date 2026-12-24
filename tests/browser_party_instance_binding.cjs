'use strict';
const assert=require('node:assert/strict'),{spawn}=require('node:child_process'),{chromium}=require('playwright');
(async()=>{
 const child=spawn('python',['-B','tests/party_strategy_fixture_server.py'],{env:{...process.env,PARTY_TEST_INSTANCE_BINDING:'1'},stdio:['ignore','pipe','inherit']});
 let browser;
 try {
  const conf=await new Promise((resolve,reject)=>{let b='';child.stdout.on('data',d=>{b+=d;const i=b.indexOf('\n');if(i>=0)resolve(JSON.parse(b.slice(0,i)));});child.on('exit',x=>reject(Error('fixture '+x)));});
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:['--no-sandbox','--disable-dev-shm-usage']});
  for(const width of [320,390]){
   const cx=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   await cx.route('**/*',r=>r.request().url().startsWith(conf.url+'/')?r.continue():r.abort());
   const p=await cx.newPage();p.setDefaultTimeout(10000);const errors=[];p.on('pageerror',e=>errors.push(e.message));
   const tap=id=>p.locator('#'+id).tap();
   const signIn=async()=>{await p.locator('#key').fill(conf.key);await tap('login');await p.locator('#workspace:not([hidden])').waitFor();};
   const load=async id=>{await tap('partyLibraryOpen');await p.selectOption('#saved',id);await tap('load');await p.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('読み込みました'));};
   await p.goto(conf.url+'/app/party');await signIn();
   const fixture=await p.locator('#saved option').filter({hasText:'Browser fixture'}).getAttribute('value');
   await load(fixture);
   assert(await p.locator('#partyProtection').isChecked());
   await p.locator('#partyOwnedBindingPanel summary').tap();await tap('partyOwnedBindingLoad');
   const selects=p.locator('#partyOwnedBindingSlots select');await selects.nth(2).waitFor();
   const azu=p.locator('#partyOwnedBindingSlots .party-owned-slot').nth(2);
   assert.equal(await selects.nth(2).locator('option').count(),2,'defer and unlink before loading');
   await azu.getByRole('button',{name:'この枠の手持ちを確認'}).tap();
   await selects.nth(2).locator('option[value="record:copy-b"]').waitFor({state:'attached'});
   assert.equal(await selects.nth(2).locator('option').count(),6,'four distinct IDs plus explicit defer and unlink');
   assert.equal(await selects.nth(2).locator('option[value="record:defer"]').count(),1);
   assert.equal(await selects.nth(2).locator('option[value="record:prior"]').count(),1);
   const chosenId=width===320?'defer':'prior';
   const stamp=await p.evaluate(()=>partyOwnedStamp());
   await selects.nth(2).selectOption('record:'+chosenId);
   await p.locator('#partyName').fill('Synthetic binding '+width);
   assert.equal(await p.evaluate(()=>partyOwnedStamp()),stamp,'identity picker/name must not invalidate its own stamp');
   const got=p.waitForResponse(r=>r.url().endsWith('/app-api/party/save'));
   await tap('saveAs');const reply=await got;assert.equal(reply.status(),200);
   const wire=reply.request().postDataJSON();assert(wire.owned_bindings.slots[2].instance_id===chosenId);assert.equal(wire.owned_bindings.slots[1],'defer');
   assert(!JSON.stringify(wire.members).includes('instance_id'));
   const receipt=await reply.json();await p.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('保存しました'));
   await cx.clearCookies();await p.reload();await signIn();await load(receipt.id);
   assert((await p.locator('#partyOwnedBindingMessage').textContent()).includes('1件確認済み'));
   assert(await p.locator('#partyProtection').isChecked());
   const beforeProtection=await p.evaluate(()=>partyOwnedStamp());
   await p.locator('#partyProtection').uncheck();
   assert.equal(await p.evaluate(()=>partyOwnedStamp()),beforeProtection,'protection checkbox must not invalidate identity stamp');
   const update=p.waitForResponse(r=>r.url().endsWith('/app-api/party/save'));await tap('save');const off=await update;
   assert.equal(off.status(),200);assert.equal(off.request().postDataJSON().protection_enabled,false);
   assert.equal(off.request().postDataJSON().owned_bindings.slots[2].instance_id,chosenId);
   assert.deepEqual(errors,[]);await cx.close();
  }
  console.log('Owned physical choice, save-as, relogin, explicit protection OFF at 320/390px PASS');
 }finally{if(browser)await browser.close();child.kill();}
})().catch(e=>{console.error(e);process.exitCode=1});
