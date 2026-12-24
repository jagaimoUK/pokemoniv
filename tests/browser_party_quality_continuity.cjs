"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),{spawn}=require("node:child_process");
const {chromium}=require("playwright");
const path=require("node:path");
(async()=>{
 const server=spawn("python",["tests/party_strategy_fixture_server.py"],{
   stdio:["ignore","pipe","pipe"],env:{...process.env,PVP_TEAM_BATTLE_ENABLED:"1",PARTY_TEST_NATIVE_BATTLE:"1",PARTY_TEST_OWNED_BUILD:"1",PARTY_TEST_QUALITY_VARIANTS:"1"}
 });
 let browser;
 try {
  const conf=await new Promise((resolve,reject)=>{
   let buf="";
   server.stdout.on("data",c=>{buf+=c;const at=buf.indexOf("\n");if(at>=0)try{resolve(JSON.parse(buf.slice(0,at)))}catch(e){reject(e)}});
   server.stderr.on("data",()=>{});server.on("exit",code=>reject(Error("fixture exited "+code)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH,args:["--no-sandbox","--disable-dev-shm-usage"]});
  const context=await browser.newContext({viewport:{width:390,height:844}}), page=await context.newPage();
  const started=[],partyWrites=[],pageErrors=[],paired=[],requests=[];
  page.on("pageerror",e=>pageErrors.push(e.message));
  page.on("request",r=>{
   const path=new URL(r.url()).pathname;
   if(path==="/app-api/team-battle/start")started.push(r.postDataJSON());
   if(path==="/app-api/party/start")requests.push(r.postDataJSON());
   if(path==="/app-api/team-battle/party-continuity")paired.push(r.postDataJSON());
   if(path==="/app-api/party/save"||path==="/app-api/party/cancel")partyWrites.push(path);
  });
  page.setDefaultTimeout(50000);
  page.on('pageerror',e=>console.error(e.message));
  const pane=page.locator('#partyQualityResult');
  let last;
  page.on('response',async res=>{
   if(res.url().endsWith('/party/status')){
    const data=await res.json().catch(()=>({}));
    if(data.status==='done'){last=data.result;console.log('done',last.quality?.status,last.quality?.counts);}
    if(data.status==='error')console.log(data.message);
   }
  });
  for(const width of [320,390]){
   await page.setViewportSize({width,height:844});
   await page.goto(conf.url+'/app/party');
   if(width===320){await page.fill('#key',conf.key);await page.click('#login');}
   await page.waitForSelector('#workspace:not([hidden])');
   assert.deepEqual(await page.locator('.tabs button').allTextContents(),['構築','分析','相手・選出','共通設定']);
   assert.equal(await page.locator('#qualityDevelopment').count(),0);
   assert.equal(await page.locator('#compose #qualityUseSelectionHistory').count(),1);
   assert.equal(await page.locator('#selection #qualityOrder').count(),1);
   assert.equal(await page.locator('#settings #partyRuleset').count(),1);
   await page.click('#analyze');
   try{await page.locator('[data-quality-apply]').first().waitFor();}
   catch(e){console.error((await page.locator('body').innerText()).slice(-750));throw e;}
   assert.equal(last.quality.status,'evaluated');
   if(process.env.PARTY_POLICY_COMPARISON==='1'){
    const policy=last.quality.policy_comparison;
    assert.ok(policy?.requested_pairs>0,'missing final existing-policy comparison');
    assert.equal(policy.completed_pairs+policy.excluded_pairs,policy.requested_pairs);
    const summary=pane.locator('.quality-policy-comparison');
    assert.equal(await summary.count(),1);
    assert.match(await summary.textContent(),new RegExp(policy.completed_pairs+' / '+policy.requested_pairs+' 組'));
    assert.match(await summary.textContent(),/最初にゲージ技を打てる場面で、1回だけ通常技に替えます/);
    const result=summary.getByRole('table',{name:'同条件の3対3結果'});
    assert.equal(await result.count(),policy.completed_pairs?1:0);
    if(policy.completed_pairs){
     const rows=await result.locator('tbody tr').allTextContents();
     assert.equal(rows.length,2);
     assert.match(rows[1],/ゲージ温存/);
    }
    assert.equal(await summary.evaluate(el=>el.scrollWidth<=el.clientWidth+2),true);
   }
   assert.equal(requests.at(-1).quality.intent,'build');
   assert.ok(requests.at(-1).quality.development);
   const plans=last.quality.plans;
   assert.ok(plans.some(p=>p.paired.common>0&&p.paired.win_gain!==0));
   assert.ok(plans.some(p=>p.roster.filter((id,i)=>id!==last.roster[i]).length===2));
   assert.ok(plans.every(p=>p.roster.every((id,i)=>last.labels[id].species===last.labels[last.roster[i]].species)));
   assert.ok(!JSON.stringify(last).includes('quality-test-instance'));
   assert.equal(Object.keys(last.quality.plans[0].by_shield).length,9);
   assert.equal(last.quality.plans[0].selection.orders,120);
   assert.equal(last.quality.plans[0].selection.groups,20);
   assert.equal(last.quality.policy_version,'party-public-v2');
   assert.equal(last.quality.battle_clock_ms,270000);
   assert.equal(new Set(last.quality.cases.map(group=>group[0])).size,6);
   assert.equal(last.quality.boundary_status,'profiled');
   assert.ok(plans.some(p=>p.boundaries.some(v=>v.changes.length)));
   assert.ok(plans.some(p=>p.best?.validation.requested===6));
   assert.ok(last.quality.cells.some(c=>c.facts.checkpoints?.some(x=>
    x.bench.length && x.estimated_energy!=null && x.observed_fast_hits>0)));
   assert.match(await pane.textContent(),/共通の完走/);
   assert.match(await pane.textContent(),/別の相手順/);
   if(last.quality.counts.timeouts)assert.match(await pane.textContent(),/試合の時間切れ（270秒）/);
   assert.doesNotMatch(await pane.textContent(),/試合の時間切れ（240秒）/);
   if((await pane.textContent()).includes('練習では初手が不利な場合'))
    assert.match(await pane.textContent(),/構築比較は270秒、通常CPUの練習は240秒/);
   assert.equal(await page.evaluate(()=>getMon().filter(x=>x.species).length),0);
   assert.equal(await pane.evaluate(p=>p.scrollWidth<=p.clientWidth+2),true);
   assert.ok(plans.length>=3);
   const comparison=pane.getByRole('table',{name:'現在の構築との相対比較'});
   assert.equal(await comparison.locator('thead th').count(),plans.length+1);
   const best=last.quality.recommended;
   const alternative=last.quality.ranking.find(i=>i!==0&&i!==best);
   await pane.locator('[data-plan-choice="'+alternative+'"]').click();
   assert.equal(await pane.locator('.quality-change').count(),plans[alternative].roster.filter((id,i)=>id!==last.roster[i]).length);
   const shield=pane.locator('.quality-shields button');
   assert.equal(await shield.count(),9);
   for(const cell of await shield.all()){
    await cell.click();
    assert.equal(await cell.getAttribute('aria-pressed'),'true');
   }
   assert.equal(await pane.locator('img').count(),0);
   // Choose a held IV from the visible alternatives for a shieldless matchup priority.
   const priorities=[];
   for(const i of last.quality.ranking.filter(i=>i!==0)){
    await pane.locator('[data-plan-choice="'+i+'"]').click();
    const evidence=await pane.locator('[data-quality-shield="0-0"]').getAttribute('aria-label');
    const [,up,down]=evidence.match(/改善(\d+)件、悪化(\d+)件/);
    priorities.push({i,up:Number(up),down:Number(down)});
   }
   priorities.sort((a,b)=>(b.up-b.down)-(a.up-a.down)||a.down-b.down);
   const choice=priorities[0].i;
   assert.ok(priorities[0].up>priorities[0].down);
   await pane.locator('[data-plan-choice="'+choice+'"]').click();
   await pane.locator('[data-quality-shield="0-0"]').click();
   await page.locator('#calcDockClose').click();
   if(process.env.PARTY_SHOT_DIR){
    const shot=(target,file)=>target.evaluate(el=>el.scrollIntoView({block:'start'}))
     .then(()=>page.screenshot({path:path.join(process.env.PARTY_SHOT_DIR,file)}));
    await shot(pane,'party-comparison-'+width+'.png');
    if(width===390){
     await shot(pane.locator('.quality-plan-choices'),'party-iv-change-390.png');
     await shot(pane.locator('.quality-shields'),'party-shields-390.png');
     await page.setViewportSize({width:980,height:850});
     await shot(pane,'party-comparison-desktop.png');
     await page.setViewportSize({width,height:844});
    }
   }
   await page.locator('[data-quality-apply]').first().click();
   await page.waitForFunction(()=>getMon().every(x=>x.species));
   const evaluated=last.quality.plans[choice].roster.map(id=>last.labels[id]);
   assert.deepEqual(await page.evaluate(()=>getMon().map(m=>[m.species,m.atk,m.def,m.hp])),
    evaluated.map(c=>[c.species,...c.ivs]));
   console.log('selected',width,JSON.stringify({recommended:best,priorities,choice,paired:plans[choice].paired,
     changes:plans[choice].roster.flatMap((id,i)=>id===last.roster[i]?[]:[{slot:i+1,before:last.labels[last.roster[i]],after:last.labels[id]}]),
     reasons:last.quality.reasons}));
   const old=await page.evaluate(()=>getMon());
   await page.locator('#members summary').first().click();
   const manyIvs=Array.from({length:8},(_,i)=>i+'/15/14').join('\n');
   await page.locator('#members [data-quality-owned-ivs]').first().fill('0/16/14');
   await page.locator('#partyLibraryOpen').click();
   await page.click('#saveAs');
   const inline=page.locator('#ownedIvError0');
   await inline.waitFor();
   assert.match(await inline.textContent(),/0〜15/);
   assert.equal(await inline.evaluate(e=>e.previousElementSibling.dataset.qualityOwnedIvs),'true');
   await page.locator('#members [data-quality-owned-ivs]').first().fill(manyIvs);
   await page.locator('[data-quality-lock=individual]').first().check();
   await page.locator('[data-quality-lock=moves]').first().check();
   await page.locator('#partyLibraryOpen').click();
   await page.fill('#partyName','QA '+width);
   await page.click('#saveAs');
   await page.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('保存しました'));
   await page.waitForFunction(()=>document.querySelector('#saved').selectedOptions[0]?.textContent.includes('QA '+innerWidth));
   await page.click('#load');
   await page.waitForFunction(()=>document.querySelector('#partyLibraryMessage').textContent.includes('読み込みました'));
   await page.click('#partyLibraryClose');
   assert.deepEqual(await page.evaluate(()=>getMon()),old);
   assert.deepEqual(await page.evaluate(()=>qualityLocks()[0]),{species:true,individual:true,moves:true});
   await page.locator('#members summary').first().click();
   const iv=page.locator('#members [data-quality-owned-ivs]').first();
   assert.equal(await iv.inputValue(),manyIvs);
   assert.equal((await page.evaluate(()=>partyQualityOptions())).owned_ivs[0].length,8);
   await iv.fill('0/15/14; 1/14/15');
   assert.equal((await page.evaluate(()=>partyQualityOptions())).owned_ivs[0].length,2);
   await page.evaluate(()=>renderSwapPreservingLocks(getMon()));
   assert.equal((await page.evaluate(()=>partyQualityOptions())).owned_ivs[0].length,2);
   // Synthetic comparison response through the actual apply button; alternate form is intentional.
   await page.evaluate(()=>{
    const [current]=getMon();
    const other=current.species==='azumarill'?'skarmory':'azumarill';
    const configured=partyDefaultMoves(catalog[other],other).moves;
    const proposed={species:other,ivs:[0,15,15],level:20,
                     moves:[configured.fast,configured.charged1,configured.charged2]};
    const result={roster:['old','1','2','3','4','5'],labels:{replace:proposed},
                  quality:{source:'theory',plans:[]}};
    const baseline={roster:result.roster}, plan={roster:['replace','1','2','3','4','5']};
    result.quality.plans=[baseline,plan];
    tab('weakness');const pane=qualityPane(result);
    // The ordinary test above already verifies that saved fine locks survive reload.
    for(const ck of $('members').firstElementChild.querySelectorAll('[data-quality-lock]'))ck.checked=false;
    latest=result;
    qualityApply(pane,result,plan,()=>true);
   });
   await page.locator('#partyQualityResult [data-quality-apply]').click();
   assert.notEqual((await page.evaluate(()=>getMon()))[0].species,old[0].species);
   assert.deepEqual((await page.evaluate(()=>partyQualityOptions())).owned_ivs[0],[]);
   await page.getByRole('button',{name:'反映前の入力に戻す'}).click();
   assert.deepEqual(await page.evaluate(()=>getMon()),old);
   assert.equal((await page.evaluate(()=>partyQualityOptions())).owned_ivs[0].length,2);
   await page.locator('#members summary').first().click();
   const form=page.locator('#members [data-field=species]').first();
   const distinct=await page.evaluate(()=>{
    const used=getMon().map(x=>x.species);
    return Object.keys(catalog).find(k=>k==='azumarill'&&!used.includes(k))||'skarmory';
   });
   assert.notEqual(old[0].species,distinct);
   await form.fill(distinct);
   await form.press('Enter');
   assert.equal((await page.evaluate(()=>getMon()))[0].species,distinct);
   assert.equal(await iv.inputValue(),'');
   assert.deepEqual((await page.evaluate(()=>partyQualityOptions())).owned_ivs[0],[]);
   await iv.fill('1/14/15');
   await page.evaluate(rows=>renderSwapPreservingLocks(rows),old);
   assert.deepEqual((await page.evaluate(()=>partyQualityOptions())).owned_ivs[0],[]);
   await page.click('#analyze');
   await pane.getByText('現在の6体：動的3対3',{exact:true}).waitFor();
   await page.locator('#partyQualityResult[data-quality-running=false]').waitFor();
   assert.equal(requests.at(-1).quality.intent,'current');
   assert.equal(last.quality.recommended,0);
   assert.equal(await pane.locator("[data-quality-apply]").count(),0);
   let releaseStatus, statusEntered;
   const hold=new Promise(resolve=>{releaseStatus=resolve;});
   const entered=new Promise(resolve=>{statusEntered=resolve;});
   await page.route('**/app-api/party/status',async route=>{statusEntered();await hold;await route.continue();});
   await page.locator('#compareIndividuals').click();
   await entered;
   await page.locator('.tabs [data-tab=compose]').click();
   await page.locator('#compose').getByText('候補個体の設定',{exact:true}).click();
   await page.locator('#qualityUseSelectionHistory').check();
   releaseStatus();
   await page.locator('#status').getByText('計算中に入力が変更されました。',{exact:false}).waitFor();
   assert.equal(await pane.isVisible(),false);
   await page.unroute('**/app-api/party/status');
   await page.locator('.tabs [data-tab=weakness]').click();
   await page.locator('#compareIndividuals').click();
   await pane.getByText('個体改善：同じ6種族',{exact:true}).waitFor();
   await page.locator('#partyQualityResult[data-quality-running=false]').waitFor();
   assert.equal(requests.at(-1).quality.intent,'individuals');
   assert.equal(requests.at(-1).quality.keep_species,true);
   assert.ok(last.quality.plans.every(p=>p.roster.every((id,i)=>last.labels[id].species===last.labels[last.roster[i]].species)));
   await page.locator('#compareReplacements').click();
   await pane.getByText('入れ替え提案：種族を含めて比較',{exact:true}).waitFor();
   await page.locator('#partyQualityResult[data-quality-running=false]').waitFor();
   assert.ok(last.quality.cached>0);
   console.log('reused',width,last.quality.cached,last.quality.executed);
   assert.equal(requests.at(-1).quality.intent,'replacements');
   assert.equal(requests.at(-1).quality.keep_species,false);
   await pane.getByText('選出・方針別の経過と練習',{exact:true}).first().click();
   const practice=pane.getByRole('button',{name:/この順番で最初から練習/,includeHidden:true}).first();
   await practice.evaluate(b=>b.closest('details').open=true);
   let clickedWin=false;
   if(width===390){
    for(const i of last.quality.ranking){
     await pane.locator('[data-plan-choice="'+i+'"]').click();
     const win=pane.getByRole('button',{name:/勝てた選出で練習/});
     if(await win.count()){
      assert.match(await pane.textContent(),/立ち回り · 勝敗が変わる条件/);
      await win.click();
      clickedWin=true;
      break;
     }
    }
    assert.ok(clickedWin,'expected a verified change in outcome');
   }else await practice.click();
   await page.waitForURL(/\/app\/team-battle(?:#|$)/);
   await page.waitForFunction(()=>document.body.textContent.includes('練習'));
   console.log('verified',width);
  }
  assert.deepEqual(pageErrors,[]);
  assert.equal(partyWrites.length,2);
 }finally{await browser?.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1});
